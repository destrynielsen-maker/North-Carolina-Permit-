"""Collect Cary development and building applications as planning records."""

import datetime as dt
import json
import re
from urllib.parse import urlencode, urlsplit

from collect import OUT, get, issue_date, optional_number

CATALOG = 'https://data.carync.gov/api/explore/v2.1/catalog/datasets/'
DEVELOPMENTS = 'developments'
APPLICATIONS = 'permit-applications'
PAGE_SIZE = 100
MAX_PAGES = 12
WINDOW_DAYS = 365


def read_cary(dataset, where, fields):
    url = CATALOG + dataset + '/records'
    rows = []
    for page in range(MAX_PAGES):
        result = get(url, {
            'where': where, 'select': ','.join(fields), 'order_by': fields[0],
            'limit': PAGE_SIZE, 'offset': page * PAGE_SIZE,
        })
        records = result.get('results')
        total = result.get('total_count')
        if not isinstance(records, list) or not isinstance(total, int):
            raise RuntimeError(f'Unexpected Cary {dataset} response')
        rows.extend(records)
        if len(rows) >= total:
            if len(rows) != total:
                raise RuntimeError(f'Cary {dataset} changed during pagination')
            return rows
        if len(records) < PAGE_SIZE:
            raise RuntimeError(f'Incomplete Cary {dataset} page')
    raise RuntimeError(f'Cary {dataset} pagination limit reached')


def evidence_url(dataset, identifier_field, identifier):
    where = f"{identifier_field} = '{identifier}'"
    return CATALOG + dataset + '/records?' + urlencode({'where': where, 'limit': 5})


def approval_url(raw):
    url = urlsplit(raw or '')
    if (url.scheme == 'https' and url.netloc == 'carync.box.com'
            and re.fullmatch(r'/s/[A-Za-z0-9]+', url.path)):
        return url.geturl()
    return ''


def normalize_plan(row, today):
    number = str(row.get('applicationnumber') or '')
    applied = issue_date(row.get('applicationdate'))
    action = issue_date(row.get('actiondate'))
    title = str(row.get('applicationname') or '').strip()
    summary = str(row.get('summarydescription') or '').strip()
    status = row.get('status')
    if not re.fullmatch(r'[A-Za-z0-9-]{2,40}', number) or not title or not applied or applied > today:
        return None
    if row.get('reviewtype') != 'New plan':
        return None
    final_document = approval_url(row.get('finalactiondocumenturl'))
    if status == 'In Review':
        stage = 'planning_application'
    elif status in ('Active', 'Approved') and action and applied <= action <= today and final_document:
        stage = ('approved_subdivision' if re.search(r'\bsubdivision\b', title + ' ' + summary, re.I)
                 else 'approved_development_plan')
    else:
        return None
    lots = re.search(r'\b([1-9][0-9,]*)\s+(?:(?:single.family|detached|residential)\s+)*lots?\b', summary, re.I)
    return {
        'id': f'cary-plan:{number}', 'number': number, 'title': title,
        'record_stage': stage, 'source_status': status, 'application_date': applied.isoformat(),
        'action_date': action.isoformat() if action and action <= today else None,
        'description': summary, 'jurisdiction': 'Cary',
        'planned_units': optional_number(row.get('totalunits')),
        'planned_lots': optional_number(lots[1].replace(',', '')) if lots else None,
        'planned_square_feet': optional_number(row.get('totalsqft')),
        'source_record_url': evidence_url(DEVELOPMENTS, 'applicationnumber', number),
        'official_action_url': final_document,
    }


def normalize_application(row, today):
    number = str(row.get('permitnum') or '')
    applied = issue_date(row.get('applieddate'))
    reported_issuance = issue_date(row.get('issuedate'))
    if not re.fullmatch(r'\d{2}-\d{8}', number) or not applied or applied > today:
        return None
    if row.get('statuscurrentmapped') == 'Permit Cancelled':
        return None
    stage_status = row.get('statuscurrent') or ''
    address = ', '.join(str(row[field]).strip()
                        for field in ('originaladdress1', 'originalcity', 'originalstate', 'originalzip')
                        if row.get(field))
    return {
        'id': f'cary-application:{number}', 'number': number,
        'title': address or row.get('permittypedesc') or number,
        'record_stage': 'building_permit_application', 'source_status': stage_status,
        'application_date': applied.isoformat(), 'jurisdiction': 'Cary',
        'reported_first_issuance_date': (reported_issuance.isoformat()
                                        if reported_issuance and reported_issuance <= today else None),
        'description': str(row.get('description') or ''), 'address': address,
        'contractor': row.get('contractorcompanyname') if row.get('contractortrademapped') == 'General' else '',
        'valuation': optional_number(row.get('projectcost')),
        'planned_units': optional_number(row.get('housingunits')),
        'planned_square_feet': optional_number(row.get('totalsqft')),
        'source_record_url': evidence_url(APPLICATIONS, 'permitnum', number),
    }


def collect_cary(today):
    date_filter = f"date'{today - dt.timedelta(days=WINDOW_DAYS)}'"
    developments = read_cary(DEVELOPMENTS, (
        f"(actiondate >= {date_filter} or applicationdate >= {date_filter}) and reviewtype = 'New plan'"
    ), (
        'applicationnumber', 'applicationname', 'applicationdate', 'actiondate',
        'status', 'reviewtype', 'summarydescription', 'finalactiondocumenturl',
        'totalunits', 'totalsqft', 'last_edited_date',
    ))
    applications = read_cary(APPLICATIONS, (
        f"applieddate >= {date_filter} and permittypemapped = 'Building' and workclassmapped = 'New' "
        "and permittype IN ('B101','B102','B103','B104','B105')"
    ), (
        'permitnum', 'applieddate', 'issuedate', 'statuscurrent', 'statuscurrentmapped',
        'permittypedesc', 'description', 'originaladdress1', 'originalcity', 'originalstate', 'originalzip',
        'contractorcompanyname', 'contractortrademapped', 'projectcost', 'totalsqft', 'housingunits',
    ))
    plans = {}
    for row in sorted(developments, key=lambda r: r.get('last_edited_date') or ''):
        key = row.get('applicationnumber')
        plans[key] = normalize_plan(row, today)
    records = [row for row in plans.values() if row]
    records.extend(record for row in applications if (record := normalize_application(row, today)))
    by_id = {row['id']: row for row in records}
    return sorted(by_id.values(), key=lambda r: (r.get('action_date') or r['application_date'], r['id']), reverse=True)


def main():
    path = OUT / 'planning.json'
    previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    now = dt.datetime.now(dt.timezone.utc)
    last_attempt = previous.get('last_attempt_utc')
    if previous.get('state') == 'collected' and last_attempt:
        if now - dt.datetime.fromisoformat(last_attempt) < dt.timedelta(hours=22):
            return
    report = {**previous, 'last_attempt_utc': now.isoformat()}
    try:
        rows = collect_cary(now.date())
        report.update(state='collected', records=rows, last_success_utc=now.isoformat(), detail=None)
    except Exception as exc:
        report.update(state='retained', detail=str(exc)[:250])
        report.setdefault('records', [])
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)
    print(json.dumps({'cary_planning_rows': len(report['records']), 'state': report['state']}))


if __name__ == '__main__':
    main()
