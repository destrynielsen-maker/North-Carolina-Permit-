"""Read Johnston County's published date-of-issuance building reports."""

import csv
from datetime import timedelta
from io import StringIO
from html.parser import HTMLParser
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

PERMIT_DETAIL = 'https://www.johnstonnc.gov/insp/permit_by_apno.cfm'
EXPORT_URL = 'https://www.johnstonnc.gov/insp/worktypelookupbydate.cfm'
REPORT_URL = 'https://www.johnstonnc.gov/insp/permitbydateonly.cfm'
HEADINGS = (
    ('Date', 'COO Issued', 'Type of Construction', 'Square Feet', 'Applicant'),
    ('Property Address', 'Subdivision', 'State Route'),
    ('Application (Permit) Number', 'Construction Cost', 'Township', 'Contractor'),
)
NEW_TYPES = ('RESIDENTIAL NEW', 'APARTMENT BUILDING', 'DUPLEX', 'TRIPLEX', 'TOWN HOME')
REQUIRED_CSV_FIELDS = {
    'Permit Number', 'Permit Date', 'Property Address', 'Subdivision', 'Lot', 'Permit Issued',
}
MAX_ENRICHMENT_DATES = 6


class PermitTables(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tables = []
        self.table = self.row = self.cell = None
        self.feed(html)

    def handle_starttag(self, tag, _attributes):
        if tag == 'table':
            self.table = []
        elif tag == 'tr' and self.table is not None:
            self.row = []
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.cell is not None:
            self.row.append(' '.join(''.join(self.cell).split()))
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.table.append(tuple(self.row))
            self.row = None
        elif tag == 'table' and self.table is not None:
            self.tables.append(self.table)
            self.table = self.row = self.cell = None


def fetch_report(url, params):
    request = Request(url, data=urlencode(params).encode(),
                      headers={'User-Agent': 'NCConstructionIntelligence/0.3'})
    with urlopen(request, timeout=18) as response:
        size_limit = 3 * 1024 * 1024
        html = response.read(size_limit + 1)
    if len(html) > size_limit:
        raise RuntimeError('Johnston date report exceeds the expected response size')
    return html.decode('utf-8', errors='replace')


def parse_daily_report(html, day, issue_date):
    parsed = {}
    conflicts = set()
    scanned = 0
    for table in PermitTables(html).tables:
        if len(table) != 6 or tuple(table[::2]) != HEADINGS:
            continue
        issued, completion, work, area, _applicant = table[1]
        address, _subdivision, _route = table[3]
        number, amount, _township, _contractor = table[5]
        if issue_date(issued) != day or not re.fullmatch(r'\d{5,9}', number):
            raise RuntimeError('Johnston report contains a mismatched date or permit identifier')
        scanned += 1
        if work not in NEW_TYPES:
            continue
        record = {'address': address, 'work': work, 'completion': completion,
                  'area': area, 'amount': amount}
        if number in parsed and parsed[number] != record:
            conflicts.add(number)
        parsed[number] = record
    if not scanned and not re.search(r'(?:no records|no permits)\b', html, re.I):
        raise RuntimeError('Johnston report tables or expected no-results message were missing')
    return {number: row for number, row in parsed.items() if number not in conflicts}


def collect_johnston(today, issue_date, days, prior_records):
    start = today - timedelta(days=days)
    candidates = {}
    conflicts = set()
    scanned = 0
    for work in NEW_TYPES:
        body = fetch_report(EXPORT_URL, {
            'WorkTypeList': work, 'BeginDate': start.strftime('%m/%d/%Y'),
            'endDate': (today + timedelta(days=1)).strftime('%m/%d/%Y'),
            'noshow': 'noshow', 'Download': 'Download Data as CSV (opens in Excel)',
        })
        if re.search(r'no records matching your search', body, re.I):
            continue
        rows = csv.DictReader(StringIO(body.lstrip('\ufeff')))
        if not rows.fieldnames or not REQUIRED_CSV_FIELDS.issubset(rows.fieldnames):
            raise RuntimeError(f'Unexpected Johnston issued CSV format for work type {work}')
        for row in rows:
            scanned += 1
            day = issue_date(row['Permit Date'])
            number = str(row['Permit Number'] or '').strip()
            address = str(row['Property Address'] or '').strip()
            if (row['Permit Issued'] != 'Yes' or not day or not start <= day <= today
                    or not re.fullmatch(r'\d{5,9}', number)
                    or not re.match(r'^\d+\s+\S.*,\s*[A-Za-z]', address)):
                continue
            subdivision = str(row['Subdivision'] or '').strip()
            lot = str(row['Lot'] or '').strip()
            candidate = {
                'permit': number, 'issued': day.isoformat(), 'work': work,
                'construction_type': 'New Construction', 'address': address,
                'subdivision': '' if subdivision.upper() in ('N/A', 'NONE', 'NA') else subdivision,
                'lot': lot if re.fullmatch(r'\d+[A-Za-z]?', lot) else '',
                'record_evidence': PERMIT_DETAIL + '?' + urlencode({'PermitNum': number}),
                'report_url': REPORT_URL + '?' + urlencode({'PermitDate': day.isoformat()}),
            }
            if number in candidates and candidates[number] != candidate:
                conflicts.add(number)
            candidates[number] = candidate
    candidates = {number: row for number, row in candidates.items() if number not in conflicts}
    needs_details = set()
    for number, row in candidates.items():
        previous = prior_records.get(f'johnston:{number}', {})
        if (previous.get('issued_date') == row['issued'] and previous.get('address') == row['address']
                and previous.get('valuation')):
            row.update(amount=previous['valuation'], area=previous.get('square_feet'), completion=previous.get('completion_date'))
        else:
            needs_details.add(row['issued'])
    enrichment_errors = []
    details = 0
    for issued in sorted(needs_details, reverse=True)[:MAX_ENRICHMENT_DATES]:
        try:
            report = parse_daily_report(
                fetch_report(REPORT_URL, {'PermitDate': issued}), issue_date(issued), issue_date)
        except (OSError, ValueError, RuntimeError) as exc:
            enrichment_errors.append(f'{issued}: {exc}')
            continue
        for number, exact in report.items():
            row = candidates.get(number)
            if row and row['issued'] == issued and all(row[key] == exact[key] for key in ('address', 'work')):
                row.update({key: exact[key] for key in ('amount', 'area', 'completion')})
                details += 1
    newest = max((row['issued'] for row in candidates.values()), default=None)
    return list(candidates.values()), scanned, {
        'newest_raw_issue_date': newest, 'ambiguous_permit_rows': len(conflicts),
        'detail_rows_matched': details, 'detail_report_errors': enrichment_errors,
    }
