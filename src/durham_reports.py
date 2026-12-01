"""Combine Durham's issued-building reports with its current permit GIS."""

from collections import defaultdict
from datetime import datetime
from html.parser import HTMLParser
import re
import subprocess
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REPORTS = 'https://www.durhamnc.gov'
ARCHIVES = {44: ('City', 'Non-Residential'), 45: ('City', 'Residential'),
            50: ('County', 'Non-Residential'), 51: ('County', 'Residential')}
MAX_DOWNLOAD = 12 * 1024 * 1024
GIS_FIELDS = (
    'PermitNum,ISSUE_DATE,CO_SIGNOFF_DATE,DESCRIPTION,PROJECT_NAME,BLDB_ACTIVITY,'
    'BLDB_ACTIVITY_1,BLD_Cost,DWELLING_UNITS,SQFT_FLOOR,BLD_Type,Occupancy,PmtStatus'
)
REPORT_PATH = re.compile(r'/Archive/ViewFile/Item/[0-9]+', re.I)
DATE_LINE = re.compile(r'^\s*([0-9]{1,2}/[0-9]{1,2}/[0-9]{4})\s')
PERMIT_LINE = re.compile(r'^\s*([0-9]{8})\s')
COLUMNS = re.compile(r'(?P<address>Address)\s+(?P<owner>Owner)\s+(?P<contractor>Contractor)')
COST_SUFFIX = re.compile(r'\s{2,}(?:[0-9,]+\s{2,})?[0-9,]+\.[0-9]{2}\s*$')


class ReportLinks(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.paths = []
        self.feed(html)

    def handle_starttag(self, tag, attributes):
        if tag == 'a':
            path = dict(attributes).get('href', '')
            if REPORT_PATH.fullmatch(path) and path not in self.paths:
                self.paths.append(path)


def download(url):
    request = Request(url, headers={'User-Agent': 'NCConstructionIntelligence/0.3'})
    with urlopen(request, timeout=20) as response:
        data = response.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD:
        raise RuntimeError('Durham report exceeds the download size limit')
    return data


def parse_report(text, report_url, area, kind):
    """Read permit/address/contractor columns; ignore owner and cost-only pages."""
    rows = []
    for page, content in enumerate(text.split('\f'), 1):
        address_col = owner_col = contractor_col = None
        pending = None
        preceding_contractor = ''
        for line in content.splitlines():
            header = COLUMNS.search(line)
            if header:
                address_col, owner_col, contractor_col = (
                    header.start(key) for key in ('address', 'owner', 'contractor'))
                continue
            if address_col is None:
                continue
            issued = DATE_LINE.match(line)
            number = PERMIT_LINE.match(line)
            if issued:
                contractor = COST_SUFFIX.sub('', line[contractor_col:]).strip()
                site = line[address_col:owner_col].strip()
                if not site or not re.search(r'[0-9]', site):
                    pending = None
                    continue
                pending = {
                    'report_date': datetime.strptime(issued[1], '%m/%d/%Y').date(),
                    'report_address': site,
                    'report_contractor': ' '.join(filter(None, (preceding_contractor, contractor))),
                    'report_url': f'{report_url}#page={page}',
                    'report_area': area, 'report_kind': kind,
                }
            elif number and pending:
                pending['PermitNum'] = number[1]
                pending['report_work_class'] = line[address_col:owner_col].strip()
                pending['report_parcel'] = line[owner_col:contractor_col].strip()
                contractor = re.sub(r',?\s+(?:T/A|DBA)$', '', pending['report_contractor'], flags=re.I)
                if re.fullmatch(r'(?:inc|llc|corp|construction|design)[., ]*', contractor, re.I):
                    contractor = ''
                pending['report_contractor'] = contractor
                rows.append(pending)
                pending = None
            # The report centers wrapped text around the issuance line.
            continuation = line[contractor_col:].strip()
            preceding_contractor = continuation if (
                not issued and not number and not line[:contractor_col].strip()
                and len(continuation) >= 5 and re.search(r'[A-Za-z]', continuation)
            ) else ''
    return rows


def collect_durham(source, get, issue_date, today):
    pdf_rows = defaultdict(list)
    for archive, (area, kind) in ARCHIVES.items():
        paths = ReportLinks(download(f'{REPORTS}/Archive/{archive}').decode('utf-8')).paths
        if not paths:
            raise RuntimeError(f'No Durham building reports found in archive {archive}')
        # The archive orders its report links newest first. Three reports cover
        # the displayed opportunity window and recover when a month is delayed.
        for path in paths[:3]:
            url = REPORTS + path
            pdf = download(url)
            if not pdf.startswith(b'%PDF-'):
                raise RuntimeError(f'Durham report is not a PDF: {path}')
            output = subprocess.run(
                ['pdftotext', '-layout', '-', '-'], input=pdf, check=True,
                capture_output=True, timeout=20)
            for row in parse_report(output.stdout.decode('utf-8'), url, area, kind):
                if 0 <= (today - row['report_date']).days <= source['days']:
                    pdf_rows[row['PermitNum']].append(row)
    if not pdf_rows:
        raise RuntimeError('Durham reports returned no dated permit rows in the scan window')

    matches = []
    numbers = sorted(pdf_rows)
    for start in range(0, len(numbers), 100):
        where = "PermitNum IN (" + ','.join(f"'{number}'" for number in numbers[start:start+100]) + ')'
        payload = get(source['url'] + '/query', {
            'f': 'json', 'where': where, 'outFields': GIS_FIELDS, 'returnGeometry': 'false'})
        if payload.get('error') or payload.get('exceededTransferLimit') or not isinstance(payload.get('features'), list):
            raise RuntimeError('Durham GIS did not return a complete permit lookup')
        for feature in payload['features']:
            attributes = feature['attributes']
            number = attributes['PermitNum']
            issued = issue_date(attributes.get('ISSUE_DATE'))
            if attributes.get('BLDB_ACTIVITY') != 'NEW':
                continue
            candidates = [p for p in pdf_rows[number] if p['report_date'] == issued]
            # Repeated report rows can result from owner joins. Conflicting
            # addresses, jurisdictions or contractor names need manual review.
            distinct_sites = {(p['report_area'], p['report_address'], p['report_kind']) for p in candidates}
            distinct_contractors = {p['report_contractor'].casefold() for p in candidates if p['report_contractor']}
            if len(distinct_sites) != 1 or len(distinct_contractors) > 1:
                continue
            best = max(candidates, key=lambda p: bool(p['report_contractor']))
            evidence = source['url'] + '/query?' + urlencode({
                'f': 'pjson', 'where': f"PermitNum = '{number}'",
                'outFields': GIS_FIELDS, 'returnGeometry': 'false'})
            matches.append(dict(attributes, **{key: value for key, value in best.items() if key != 'PermitNum'},
                                record_evidence=evidence))
    if not matches:
        raise RuntimeError('No Durham report records matched GIS building permits by number and issue date')
    latest = max(row['report_date'] for candidates in pdf_rows.values() for row in candidates)
    return matches, len(numbers), latest.isoformat()
