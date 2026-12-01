"""Match Garner's public issued-permit index to explicit new-home structures."""

from datetime import timedelta
import json
from pathlib import Path
import re
import subprocess

from smartgov_pdf import download_report, report_pages

REPORT_URL = 'https://twn-garner-nc.smartgovcommunity.com/Public/ReportsView'
PERMIT_TYPE = 'Residential New Building or Structure Permit'
DATE = re.compile(r'\d{2}/\d{2}/\d{4}')
DETAIL_LIMIT = 8
RECHECK_LIMIT = 2


def report_index(xml, start, end, issue_date):
    candidates = {}
    conflicts = set()
    scanned = 0
    pages = report_pages(xml)
    if not pages:
        raise RuntimeError('Garner issue report contained no pages')
    for words in pages:
        text = ' '.join(word for _, word in words)
        if (f'{start:%m/%d/%Y} - {end:%m/%d/%Y}' not in text or
                'Issued Date Application Number Application Type / Site Address Parcel' not in text):
            raise RuntimeError('Garner issue report has an unexpected period or columns')
        starts = [i for i, (x, word) in enumerate(words) if x < 80 and DATE.fullmatch(word)]
        scanned += len(starts)
        for index, stop in zip(starts, starts[1:] + [len(words)]):
            day = issue_date(words[index][1])
            block = words[index + 1:stop]
            if not block or not day or not start <= day <= end:
                raise RuntimeError('Garner issue report has an invalid record date')
            number = block[0][1]
            if not re.fullmatch(r'RNBP-\d{2}-\d{3,8}', number):
                continue
            scope_address = ' '.join(word for x, word in block if 180 <= x < 331)
            address = scope_address.removeprefix('RESIDENTIAL NEW BUILDING OR STRUCTURE ')
            parcel = ' '.join(word for x, word in block if 331 <= x < 400)
            if not re.match(r'^\d+\s+\S', address) or not re.fullmatch(r'\d{8,14}', parcel):
                continue
            record = {'permit': number, 'issued': day.isoformat(), 'address': address, 'parcel': parcel}
            if number in candidates and candidates[number] != record:
                conflicts.add(number)
            candidates[number] = record
    return {key: row for key, row in candidates.items() if key not in conflicts}, scanned


def collect_garner(today, issue_date, days, prior_records, normalize):
    start = today - timedelta(days=days)
    xml = download_report('garner', start.strftime('%m/%d/%Y'), today.strftime('%m/%d/%Y'))
    candidates, scanned = report_index(xml, start, today, issue_date)
    previous = {}
    checked_days = {}
    for number, candidate in candidates.items():
        old = prior_records.get('garner:' + number, {})
        checked = issue_date(old.get('detail_checked_on'))
        if (checked and old.get('collection_mode') != 'historical_permit'
                and old['issued_date'] == candidate['issued'] and old['parcel_number'] == candidate['parcel']
                and old['address'].startswith(candidate['address'] + ', ')):
            previous[number] = old
            checked_days[number] = checked
    rechecks = sorted((n for n in previous if previous[n]['record_stage'] == 'issued'
                       and (today - checked_days[n]).days >= 5),
                      key=lambda n: checked_days[n])[:RECHECK_LIMIT]
    unverified = sorted((candidates[n] for n in candidates.keys() - previous.keys()),
                        key=lambda row: (row['issued'], row['permit']), reverse=True)
    recent = [candidates[n] for n in rechecks] + unverified[:DETAIL_LIMIT - len(rechecks)]
    for row in recent:
        row['prior_url'] = prior_records.get('garner:' + row['permit'], {}).get('source_record_url')
    details = {'details': [], 'errors': 0}
    if recent:
        script = Path(__file__).with_name('smartgov_report.cjs')
        try:
            result = subprocess.run(['node', str(script), 'garner_details'], input=json.dumps(recent).encode(),
                                    capture_output=True, timeout=115, check=True)
            details = json.loads(result.stdout)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise RuntimeError(f'Garner numbered permit details unavailable ({type(exc).__name__})') from exc

    rows = {n: dict(old) for n, old in previous.items()
            if old['record_stage'] != 'issued' or (today - checked_days[n]).days <= 14}
    for detail in details['details']:
        source = candidates[detail['permit']]
        rows.pop(detail['permit'], None)
        date = issue_date(detail.get('issued'))
        if (not date or date.isoformat() != source['issued'] or detail['parcel'] != source['parcel']
                or detail['address'] != source['address'] or detail['type'] != PERMIT_TYPE
                or detail['use'].casefold() not in ('new sfd', 'new single family dwelling')):
            continue
        status = {'Permit Issued': 'Issued', 'Permit Closed': 'Closed',
                  'Permit Completed': 'Completed'}.get(detail['status'])
        if not status:
            continue
        inspections = [day for raw in detail['inspections'] if (day := issue_date(raw)) and date <= day <= today]
        lot = re.search(r'\blot\s*#?\s*(\d+[A-Z]?)\b', detail['description'], re.I)
        raw = {
            **source, 'address': ', '.join(filter(None, (detail['address'], detail['place']))),
            'status': status, 'work': 'New single-family dwelling', 'type': PERMIT_TYPE,
            'description': detail['description'], 'contractor': detail['contractor'],
            'area': detail['area'].replace(',', ''), 'applied': detail['applied'],
            'inspection': max(inspections).isoformat() if inspections else '',
            'record_evidence': detail['evidence'], 'report_url': REPORT_URL, 'lot': lot[1] if lot else '',
            'detail_checked_on': today.isoformat(),
        }
        record = normalize(raw, today)
        if record:
            rows[detail['permit']] = record
    return list(rows.values()), scanned, {
        'newest_raw_issue_date': max((row['issued'] for row in candidates.values()), default=None),
        'report_mode': 'Town SmartGov issued-permit report matched to public permit details',
        'report_note': f'{len(rows)} new homes confirmed from {len(candidates)} dated residential structure records.',
        'detail_checks_requested': len(recent), 'detail_errors': details['errors'],
    }
