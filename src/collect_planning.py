"""Collect official planning, building-application, and subdivision records."""

import datetime as dt
import json
import re
from urllib.parse import urlencode, urlsplit

from collect import OUT, get, issue_date, optional_number
from apex_activity import collect_apex
from fayetteville_reports import collect_fayetteville
from wake_forest_activity import collect_wake_forest

CATALOG = 'https://data.carync.gov/api/explore/v2.1/catalog/datasets/'
DEVELOPMENTS = 'developments'
APPLICATIONS = 'permit-applications'
PAGE_SIZE = 100
MAX_PAGES = 12
WINDOW_DAYS = 365
CARY_SCHEMA_VERSION = 3
CHATHAM_SUBDIVISIONS = ('https://gisservices.chathamcountync.gov/opendataagol/rest/services/'
                        'Cadastral/Chatham_Subdivisions/MapServer/0')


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
    record = {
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
    certificate = issue_date(row.get('coissueddate'))
    if (certificate and applied <= certificate <= today
            and row.get('jurisdiction') == 'TC' and row.get('statuscurrentmapped') in ('Occupancy', 'Permit Finaled')):
        record.update(
            record_stage='construction_certificate',
            source_status='Town-reported certificate of occupancy or compliance',
            certificate_date=certificate.isoformat(),
        )
    return record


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
        f"(applieddate >= {date_filter} or coissueddate >= {date_filter}) "
        "and permittypemapped = 'Building' and workclassmapped = 'New' "
        "and permittype IN ('B101','B102','B103','B104','B105')"
    ), (
        'permitnum', 'applieddate', 'issuedate', 'coissueddate', 'jurisdiction', 'statuscurrent', 'statuscurrentmapped',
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


def collect_chatham(today):
    cutoff = (today - dt.timedelta(days=WINDOW_DAYS)).isoformat()
    result = get(CHATHAM_SUBDIVISIONS + '/query', {
        'f': 'json', 'where': f"OriginalDevelopmentDate >= DATE '{cutoff}'",
        'outFields': 'GlobalID,Subdivision_Name,SubdivisionType,OriginalDevelopmentDate,TotalDwellings',
        'returnGeometry': 'false', 'orderByFields': 'OriginalDevelopmentDate DESC,OBJECTID DESC',
        'resultRecordCount': 500,
    })
    if result.get('error') or result.get('exceededTransferLimit') or not isinstance(result.get('features'), list):
        raise RuntimeError('Chatham subdivision layer did not return a complete dated result')
    records = []
    for feature in result['features']:
        row = feature['attributes']
        guid = str(row.get('GlobalID') or '')
        developed = issue_date(row.get('OriginalDevelopmentDate'))
        title = str(row.get('Subdivision_Name') or '').strip()
        if (not re.fullmatch(r'\{[0-9A-Fa-f-]{36}\}', guid) or not developed
                or developed > today or not title
                or row.get('SubdivisionType') not in ('Major', 'Minor', 'Conservation')):
            continue
        query = urlencode({'f': 'pjson', 'where': f"GlobalID = '{guid}'",
                           'outFields': 'Subdivision_Name,SubdivisionType,OriginalDevelopmentDate,TotalDwellings',
                           'returnGeometry': 'false'})
        records.append({
            'id': f'chatham-subdivision:{guid[1:-1].lower()}', 'title': title,
            'record_stage': 'recorded_subdivision', 'jurisdiction': 'Chatham County',
            'source_status': row['SubdivisionType'] + ' subdivision',
            'original_development_date': developed.isoformat(),
            'dwellings_reported': optional_number(row.get('TotalDwellings')),
            'source_record_url': CHATHAM_SUBDIVISIONS + '/query?' + query,
        })
    return records


def saved_planning_records(records, source):
    """Add collection provenance to older public rows without inventing dates."""
    saved = {}
    for original in records:
        record = dict(original)
        legacy = not record.get('collection_mode')
        # These sources previously replaced the complete scoped snapshot. The
        # Fayetteville report archive instead accumulated rows, so its source
        # refresh time cannot establish when each older row was last observed.
        replaced_snapshot = record.get('jurisdiction') in ('Cary', 'Chatham County', 'Apex', 'Wake Forest')
        if legacy:
            record['collection_mode'] = ('retained_source_error' if source.get('state') == 'retained'
                                         else 'current_scan' if source.get('state') == 'collected' and replaced_snapshot
                                         else 'legacy_snapshot')
        record.setdefault('first_seen_utc', None)
        record.setdefault('last_seen_utc', source.get('last_success_utc') if legacy and replaced_snapshot else None)
        if record['collection_mode'] == 'retained_source_error':
            record.setdefault('retained_since_utc', None)
            record.setdefault('retention_reason', 'source_refresh_failed')
        elif record['collection_mode'] == 'legacy_snapshot':
            record.setdefault('retained_since_utc', None)
            record.setdefault('retention_reason', 'legacy_accumulated_snapshot')
        saved[record['id']] = record
    return list(saved.values())


def retain_planning_records(records, checked_at, failed=False):
    """Keep source facts intact; only the collection state can change here."""
    retained = {}
    for original in records:
        record = dict(original)
        record.setdefault('first_seen_utc', None)
        record.setdefault('last_seen_utc', None)
        # A failed refresh cannot make an already historical row current again,
        # or replace the known reason that it became historical.
        if not (failed and record.get('collection_mode') == 'historical_record'):
            record['collection_mode'] = 'retained_source_error' if failed else 'historical_record'
            record['retention_reason'] = ('source_refresh_failed' if failed
                                          else 'not_in_latest_scoped_scan')
            record.setdefault('retained_since_utc', checked_at)
        retained[record['id']] = record
    return list(retained.values())


def merge_planning_records(previous, latest, checked_at):
    """Upsert returned IDs and retain absent IDs as unverified historical rows."""
    saved = {record['id']: record for record in previous}
    observed = {record['id']: record for record in latest}
    merged = {record['id']: record for record in retain_planning_records(
        [record for key, record in saved.items() if key not in observed], checked_at)}
    for key, original in observed.items():
        prior = saved.get(key)
        record = dict(original)
        record.update(collection_mode='current_scan', last_seen_utc=checked_at,
                      first_seen_utc=prior.get('first_seen_utc') if prior else checked_at)
        record.pop('retention_reason', None)
        record.pop('retained_since_utc', None)
        merged[key] = record
    return list(merged.values())


def main():
    path = OUT / 'planning.json'
    previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    now = dt.datetime.now(dt.timezone.utc)
    previous_sources = previous.get('sources') or {'Cary': previous}
    statuses = {}
    output = []
    for jurisdiction, interval, collector in [
        ('Cary', 22, collect_cary), ('Chatham County', 7 * 24, collect_chatham),
        ('Fayetteville', 46, collect_fayetteville), ('Apex', 22, collect_apex),
        ('Wake Forest', 22, collect_wake_forest),
    ]:
        prior = previous_sources.get(jurisdiction, {})
        status = {key: prior[key] for key in ('state', 'last_attempt_utc', 'last_success_utc', 'detail', 'schema_version') if key in prior}
        records = saved_planning_records(
            [record for record in previous.get('records', []) if record.get('jurisdiction') == jurisdiction], prior)
        last_attempt = prior.get('last_attempt_utc')
        fresh_check = last_attempt and now - dt.datetime.fromisoformat(last_attempt) < dt.timedelta(hours=interval)
        schema_current = jurisdiction != 'Cary' or prior.get('schema_version') == CARY_SCHEMA_VERSION
        if not (prior.get('state') == 'collected' and fresh_check and schema_current):
            status['last_attempt_utc'] = now.isoformat()
            try:
                latest = collector(now.date())
                records = merge_planning_records(records, latest, now.isoformat())
                status.update(state='collected', last_success_utc=now.isoformat(), detail=None)
                if jurisdiction == 'Cary':
                    status['schema_version'] = CARY_SCHEMA_VERSION
            except Exception as exc:
                records = retain_planning_records(records, now.isoformat(), failed=True)
                status.update(state='retained', detail=str(exc)[:250])
        period_ends = [record['report_period_end'] for record in records if record.get('report_period_end')]
        if period_ends:
            status['latest_report_period_end'] = max(period_ends)
        certificate_dates = [record['certificate_date'] for record in records if record.get('certificate_date')]
        if certificate_dates:
            status['latest_certificate_date'] = max(certificate_dates)
        map_dates = [record['map_updated_date'] for record in records if record.get('map_updated_date')]
        if map_dates:
            status['latest_map_update_date'] = max(map_dates)
        current_count = sum(record['collection_mode'] == 'current_scan' for record in records)
        statuses[jurisdiction] = dict(status, record_count=len(records), current_count=current_count,
                                      retained_count=len(records) - current_count)
        output.extend(records)
    output.sort(key=lambda record: (
        record.get('certificate_date') or record.get('action_date') or record.get('application_date')
        or record.get('report_period_end') or record.get('map_updated_date') or record['original_development_date'],
        record['id']), reverse=True)
    report = {
        'state': 'collected' if all(status['state'] == 'collected' for status in statuses.values()) else 'partial',
        'sources': statuses, 'records': output,
    }
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)
    print(json.dumps({'planning_records': len(output), 'sources': statuses}))


if __name__ == '__main__':
    main()
