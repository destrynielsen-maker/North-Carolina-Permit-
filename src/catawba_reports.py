"""Read Catawba County's one-day issued residential permit reports."""

from datetime import timedelta
from itertools import takewhile
import re

from smartgov_pdf import download_report, report_pages

REPORT_URL = 'https://co-catawba-nc.smartgovcommunity.com/Public/ReportsView'
NUMBER = re.compile(r'BLDR-\d{6}-\d{2,5}')
SINGLE_FAMILY = 'Residential New Single Family Permit'


def issued_rows(xml, day):
    records = []
    scanned = 0
    display = day.strftime('%m/%d/%Y')
    pages = report_pages(xml)
    if not pages:
        raise RuntimeError('Catawba permit report contained no pages')
    for words in pages:
        report_text = ' '.join(word for _, word in words)
        expected = f'Catawba County, NC Residential Building Permits Issued by Date Range {display} thru {display}'
        if expected not in report_text:
            raise RuntimeError('Catawba permit report did not confirm the requested single issuance date')
        if 'Permit Type Permit Number Project Description Total Project Cost Total Square Feet' not in report_text:
            raise RuntimeError('Catawba permit report columns changed')

        starts = [i for i, (x, word) in enumerate(words) if 105 <= x < 175 and NUMBER.fullmatch(word)]
        scanned += len(starts)
        for index, end in zip(starts, starts[1:] + [len(words)]):
            start = index
            while start and words[start - 1][0] < 105:
                start -= 1
            permit_type = ' '.join(word for _, word in words[start:index])
            if permit_type != SINGLE_FAMILY:
                continue
            block = list(takewhile(lambda token: token[0] >= 105, words[index + 1:end]))
            address = ' '.join(word for x, word in block if 610 <= x < 682)
            if not re.fullmatch(r'\d+\s+\S.*\bNC\s+\d{5}(?:-\d{4})?', address):
                continue
            description = ' '.join(word for x, word in block if 180 <= x < 396)
            valuation = ' '.join(word for x, word in block if 396 <= x < 475)
            area = ' '.join(word for x, word in block if 475 <= x < 536)
            subdivision = ' '.join(word for x, word in block if 682 <= x < 754)
            contractor = ' '.join(word for x, word in block if 754 <= x < 825)
            if contractor.upper() in ('SAME AS OWNER', 'NOT KNOWN AT TIME OF ENTRY'):
                contractor = ''
            records.append({
                'permit': words[index][1], 'issued': day.isoformat(), 'address': address,
                'description': description, 'contractor': contractor, 'work': permit_type,
                'amount': valuation if re.fullmatch(r'\$[\d,]+(?:\.\d{2})?', valuation) else '',
                'area': area.replace(',', '') if re.fullmatch(r'[\d,]+', area) else '',
                'subdivision': subdivision if subdivision.upper() not in ('N/A', 'NONE', 'UNRECORDED') else '',
                'record_evidence': REPORT_URL,
            })
    return records, scanned


def collect_catawba(today):
    workdays = [today - timedelta(days=offset) for offset in range(1, 6)
                if (today.weekday() - offset) % 7 < 5][:2]
    candidates = {}
    conflicts = set()
    checked = []
    problems = []
    scanned = 0
    for day in workdays:
        try:
            records, count = issued_rows(download_report('catawba', day.strftime('%m/%d/%Y')), day)
        except (OSError, ValueError, RuntimeError) as exc:
            problems.append(f'{day}: {exc}')
            continue
        checked.append(day.isoformat())
        scanned += count
        for row in records:
            number = row['permit']
            if number in candidates and candidates[number] != row:
                conflicts.add(number)
            candidates[number] = row
    if not checked:
        raise RuntimeError('Catawba single-day reports could not be confirmed. ' + '; '.join(problems))
    records = [row for key, row in candidates.items() if key not in conflicts]
    return records, scanned, {
        'report_mode': 'County SmartGov reports restricted to one issue date each',
        'report_note': 'Reports checked for ' + ', '.join(checked) +
                       ('. Some reporting days were unavailable.' if problems else '.'),
        'newest_raw_issue_date': max((row['issued'] for row in records), default=None),
        'report_days_checked': checked, 'report_errors': problems, 'conflicting_permit_numbers': len(conflicts),
    }
