"""Check Henderson County residential issue reports against individual permit records."""

from datetime import timedelta
from itertools import takewhile
import re

from smartgov_pdf import download_report, permit_details, report_pages


REPORT_URL = 'https://co-henderson-nc.smartgovcommunity.com/Public/ReportsView'
PERMIT_TYPE = 'Residential - New Single Family Dwelling or Duplex'
WORK = 'New single-family dwelling'
NUMBER = re.compile(r'RB-\d{2}-\d{5,8}')
NEW_HOME = re.compile(r'\b(?:SFD|single[ -]family|new (?:house|home|residence))\b', re.I)
OTHER_WORK = re.compile(r'\b(?:duplex|ADU|change of use|conversion|remodel|renovation|addition)\b', re.I)
DETAIL_LIMIT = 8
RECHECK_LIMIT = 2
STATUSES = {'Issued': 'Issued', 'Permit Issued': 'Issued', 'Closed': 'Closed', 'Permit Closed': 'Closed',
            'Completed': 'Completed', 'Permit Completed': 'Completed', 'Finaled': 'Finaled'}


def report_index(xml, start, end):
    pages = report_pages(xml)
    if not pages:
        raise RuntimeError('Henderson issued-permit report contained no pages')
    candidates, conflicts = {}, set()
    scanned = 0
    for words in pages:
        title = ' '.join(word for _, word in words)
        if (f'Residential Building Permits Issued by Date Range Date Range: {start:%m/%d/%Y} - {end:%m/%d/%Y}'
                not in title or 'Total Square Feet Owner Site Address Applicant Applicant Address' not in title):
            raise RuntimeError('Henderson issue report did not confirm the requested range and columns')
        matches = [i for i, (x, word) in enumerate(words) if 145 <= x < 198 and NUMBER.fullmatch(word)]
        scanned += len(matches)
        for index, stop in zip(matches, matches[1:] + [len(words)]):
            row_start = index
            while row_start and words[row_start - 1][0] < 145:
                row_start -= 1
            if ' '.join(word for _, word in words[row_start:index]) != PERMIT_TYPE:
                continue
            body = list(takewhile(lambda cell: cell[0] >= 145, words[index + 1:stop]))
            address = ' '.join(word for x, word in body if 480 <= x < 565)
            description = ' '.join(word for x, word in body if 205 <= x < 310)
            if not (re.match(r'^\d+\s+\S', address) and NEW_HOME.search(description) and not OTHER_WORK.search(description)):
                continue
            amount = ' '.join(word for x, word in body if 310 <= x < 357)
            area = ' '.join(word for x, word in body if 357 <= x < 398)
            number = words[index][1]
            row = {'permit': number, 'address': address, 'description': description,
                   'amount': amount if re.fullmatch(r'\$[\d,]+(?:\.\d{2})?', amount) else '',
                   'area': area.replace(',', '') if re.fullmatch(r'[\d,]+', area) else ''}
            if number in candidates and candidates[number] != row:
                conflicts.add(number)
            candidates[number] = row
    return {number: row for number, row in candidates.items() if number not in conflicts}, scanned


def collect_henderson(today, issue_date, days, prior_records, normalize):
    start = today - timedelta(days=days)
    xml = download_report('henderson', start.strftime('%m/%d/%Y'), today.strftime('%m/%d/%Y'))
    candidates, scanned = report_index(xml, start, today)
    previous = {}
    checked = {}
    for number, candidate in candidates.items():
        record = prior_records.get(f'henderson:{number}', {})
        date = issue_date(record.get('detail_checked_on'))
        issued = issue_date(record.get('issued_date'))
        if (date and issued and start <= issued <= date <= today
                and record['address'].startswith(candidate['address'] + ', ')
                and record.get('collection_mode') != 'historical_permit'):
            previous[number] = record
            checked[number] = date
    rechecks = sorted((number for number, day in checked.items() if (today - day).days >= 5
                       and previous[number]['record_stage'] == 'issued'), key=lambda number: checked[number])[:RECHECK_LIMIT]
    new = sorted(candidates.keys() - previous.keys(), reverse=True)
    requested = rechecks + new[:DETAIL_LIMIT - len(rechecks)]
    details = permit_details('henderson', [dict(candidates[number], prior_url=prior_records.get(
        f'henderson:{number}', {}).get('source_record_url')) for number in requested])
    rows = {number: dict(record) for number, record in previous.items()
            if record['record_stage'] != 'issued' or (today - checked[number]).days <= 14}
    for detail in details['details']:
        number = detail['permit']
        row = candidates[number]
        rows.pop(number, None)
        issued = issue_date(detail.get('issued'))
        status = STATUSES.get(detail['status'])
        description = detail['description']
        if (not issued or not start <= issued <= today or not status or detail['type'] != PERMIT_TYPE
                or detail['address'] != row['address'] or not re.search(r', NC \d{5}(?:-\d{4})?$', detail['place'])
                or not NEW_HOME.search(description) or OTHER_WORK.search(description)):
            continue
        inspections = [day for raw in detail['inspections'] if (day := issue_date(raw)) and issued <= day <= today]
        lot = re.search(r'\blot\s*#?\s*(\d+[A-Z]?)\b', row['description'], re.I)
        record = normalize(dict(row, type=PERMIT_TYPE, work=WORK, issued=issued.isoformat(),
                                status=status, address=f"{row['address']}, {detail['place']}",
                                report_parcel=detail['parcel'], applied=detail['applied'],
                                contractor=detail['contractor'], inspection=max(inspections, default=None),
                                lot=lot[1] if lot else '', record_evidence=detail['evidence'],
                                report_url=REPORT_URL, detail_checked_on=today.isoformat()), today)
        if record:
            rows[number] = record
    return list(rows.values()), scanned, {
        'report_mode': 'County issued residential report matched to numbered public permit details',
        'report_note': f'{len(rows)} new homes confirmed from {len(candidates)} report candidates.',
        'newest_raw_issue_date': max((record['issued_date'] for record in rows.values()), default=None),
        'detail_checks_requested': len(requested), 'detail_errors': details['errors'],
    }
