"""Read Burlington's public residential SmartGov report without retaining the PDF."""

from datetime import timedelta
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

REPORT_URL = 'https://ci-burlington-nc.smartgovcommunity.com/Public/ReportsView'
NAMESPACE = '{http://www.w3.org/1999/xhtml}'
NUMBER = re.compile(r'[A-Z]{2,5}-\d{2}-\d{3,7}')
DATE = re.compile(r'\d{2}/\d{2}/\d{4}')
HEADER = 'Permit Number Parcel Number Site Address Date Issued Project Description Owner Primary Contractor Value'
HOME = re.compile(r'\b(?:single[ -]family|one[ -]family|sfd|townhouse|townhome|duplex)\b', re.I)
NEW_HOME = re.compile(r'\b(?:new (?:single[ -]family|one[ -]family|sfd|townhouse|townhome|duplex)|'
                      r'new construction|construct(?:ion|ing)? (?:a |an )?new)\b', re.I)


def issued_rows(xml, today, issue_date):
    records = []
    scanned = 0
    report_end = None
    permit_type = ''
    for page in ET.fromstring(xml).iter(NAMESPACE + 'page'):
        words = [(float(word.get('xMin')), word.text or '') for word in page]
        text = ' '.join(word for _x, word in words)
        window = re.search(r'Newly Issued Residential Permits (\d{2}/\d{2}/\d{4}) - (\d{2}/\d{2}/\d{4})', text)
        if not window:
            raise RuntimeError('Burlington residential report heading changed')
        earliest, latest = map(issue_date, window.groups())
        if (not earliest or not latest or not 27 <= (latest - earliest).days <= 32
                or not today - timedelta(days=2) <= latest <= today
                or (report_end and report_end != latest)):
            raise RuntimeError('Burlington residential report has an unexpected date window')
        report_end = latest
        if 'Permit Type:' in text and HEADER not in text:
            raise RuntimeError('Burlington residential report columns changed')

        breaks = [index for index, (x, word) in enumerate(words)
                  if x < 60 and (NUMBER.fullmatch(word) or ' '.join(v for _, v in words[index:index + 2]) == 'Permit Type:')]
        for begin, end in zip(breaks, breaks[1:] + [len(words)]):
            if words[begin][1] == 'Permit':
                block = ' '.join(word for _, word in words[begin:end])
                permit_type = block.removeprefix('Permit Type: ').split(HEADER, 1)[0].strip()
                continue

            cells = words[begin + 1:end]
            address = ' '.join(word for x, word in cells if 193 <= x < 278)
            dates = [word for x, word in cells if 278 <= x < 356 and DATE.fullmatch(word)]
            if len(dates) != 1:
                raise RuntimeError('Burlington permit row does not have one issue date')
            day = issue_date(dates[0])
            if not day or not earliest <= day <= latest:
                raise RuntimeError('Burlington permit issue date lies outside its report window')
            if permit_type != 'Building Residential':
                continue
            scanned += 1
            parcel = ' '.join(word for x, word in cells if 112 <= x < 193)
            description = ' '.join(word for x, word in cells if 356 <= x < 518)
            scope = re.sub(r'\bsingle\s*-\s*family\b', 'single-family', description, flags=re.I)
            if not (HOME.search(scope) and NEW_HOME.search(scope)
                    and re.match(r'^\d+\s+\S', address)):
                continue
            contractor = ' '.join(word for x, word in cells if 594 <= x < 676)
            amount = ' '.join(word for x, word in cells if 676 <= x)
            records.append({
                'permit': words[begin][1], 'issued': day.isoformat(), 'address': address,
                'description': description, 'contractor': contractor,
                'amount': amount if re.fullmatch(r'\$[\d,]+(?:\.\d{2})?', amount) else '',
                'parcel': parcel, 'work': 'New Construction', 'record_evidence': REPORT_URL,
                'kind': 'Multifamily' if re.search(r'\bduplex\b', description, re.I) else 'Single Family',
                'lot': lot[1] if (lot := re.search(r'\blot\s*#?\s*(\d+[A-Z]?)\b', description, re.I)) else '',
            })
    if not report_end:
        raise RuntimeError('Burlington report contained no pages')
    return records, report_end, scanned


def collect_burlington(today, issue_date):
    script = Path(__file__).with_name('smartgov_report.cjs')
    try:
        pdf = subprocess.run(['node', str(script), 'burlington'], capture_output=True, timeout=55, check=True).stdout
        xml = subprocess.run(['pdftotext', '-raw', '-bbox', '-', '-'], input=pdf,
                             capture_output=True, timeout=12, check=True).stdout
    except (subprocess.SubprocessError, OSError) as exc:
        raise RuntimeError('Burlington public report download or PDF conversion failed') from exc
    records, as_of, scanned = issued_rows(xml, today, issue_date)
    return records, scanned, {
        'report_mode': 'City SmartGov issued residential permit report',
        'report_note': f'Official 30-day report through {as_of}. Current inspection and completion status require a permit lookup.',
        'newest_raw_issue_date': max((row['issued'] for row in records), default=None),
    }
