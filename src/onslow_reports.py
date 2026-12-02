"""Match Onslow County's weekly issuance and contractor reports by permit number."""

from datetime import datetime
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin, urlsplit
from urllib.error import URLError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET


ORIGIN = 'https://www.onslowcountync.gov'
INDEX = ORIGIN + '/1222/Statistical-Information'
SNAPSHOT = Path(__file__).resolve().parents[1] / 'sources' / 'onslow-report-snapshot.json'
REPORTS = {'Weekly Permit Issuance Report': 'issuance', 'Weekly Contractor Listing for Permits': 'contractors'}
PERMIT = re.compile(r'([A-Z]{2,8}-\d{4}-\d{5,7})\*?')
DATE = re.compile(r'\d{2}/\d{2}/\d{4}')
PERIOD = re.compile(r'(\d{2}/\d{2}/\d{4}) TO (\d{2}/\d{2}/\d{4})')
RESIDENTIAL = {'Residential Single Family Dwelling', 'Residential Townhome'}
STATUSES = {'Issued': 'Issued', 'Complete': 'Completed', 'Completed': 'Completed', 'Closed': 'Closed'}


def download(url, limit):
    request = Request(url, headers={'User-Agent': 'NCConstructionIntelligence/0.4'})
    with urlopen(request, timeout=18) as response:
        if not response.geturl().startswith(ORIGIN + '/'):
            raise RuntimeError('Onslow report redirected outside the county website')
        body = response.read(limit + 1)
    if len(body) > limit:
        raise RuntimeError('Onslow report exceeded the download limit')
    return body


class ReportLinks(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = {}
        self.href = ''
        self.label = ''
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.href = dict(attrs).get('href') or ''
            self.label = ''

    def handle_data(self, data):
        if self.href:
            self.label += data

    def handle_endtag(self, tag):
        if tag != 'a' or not self.href:
            return
        label = ' '.join(self.label.split())
        url = urlsplit(urljoin(INDEX, self.href))
        if (label in REPORTS and url.scheme == 'https' and url.netloc == urlsplit(ORIGIN).netloc
                and re.fullmatch(r'/DocumentCenter/View/\d+/Weekly-[A-Za-z-]+', url.path)):
            self.links[REPORTS[label]] = url.geturl()
        self.href = ''


def pdf_words(pdf):
    if not pdf.startswith(b'%PDF-'):
        raise RuntimeError('Onslow weekly report did not return a PDF')
    try:
        xml = subprocess.run(['pdftotext', '-bbox-layout', '-', '-'], input=pdf, capture_output=True,
                             timeout=12, check=True).stdout
        return ET.fromstring(xml).findall('.//{*}page')
    except (OSError, subprocess.SubprocessError, ET.ParseError) as exc:
        raise RuntimeError('Onslow PDF could not be converted to text') from exc


def page_lines(page):
    words = sorted((float(word.attrib['yMin']), float(word.attrib['xMin']), word.text or '')
                   for word in page.findall('.//{*}word'))
    lines = []
    for y, x, word in words:
        if not lines or y - lines[-1][0] > 2:
            lines.append((y, []))
        lines[-1][1].append((x, word))
    return [(y, sorted(items)) for y, items in lines]


def read_report(pdf, kind, today):
    period = None
    rows = []
    first_row = 69 if kind == 'contractors' else 94
    title = (r'CONTRACTOR LIST(?:ING)? FOR PERMITS ISSUED' if kind == 'contractors' else r'PERMITS ISSUED BY TYPE')
    columns = ('Permit # Type Workclass Status Issue Date Main Address' if kind == 'contractors'
               else 'Permit # Type Workclass Status Main Address Project District Parcel')
    for page in pdf_words(pdf):
        lines = page_lines(page)
        headings = ' '.join(word for y, line in lines if y < first_row for _, word in line)
        dates = re.search(title + r' \(' + PERIOD.pattern + r'\)', headings)
        if not dates or (not period and 'FOR ONSLOW COUNTY' not in headings):
            raise RuntimeError(f'Onslow {kind} PDF is missing its county or report period')
        if period and columns not in headings:
            raise RuntimeError(f'Onslow {kind} PDF columns changed')
        span = tuple(datetime.strptime(value, '%m/%d/%Y').date() for value in dates.groups())
        if (period and span != period) or (span[1] - span[0]).days != 6 or span[1] > today:
            raise RuntimeError(f'Onslow {kind} PDF has an inconsistent or incomplete reporting week')
        period = span
        for y, line in lines:
            if not first_row <= y < float(page.attrib['height']) - 40:
                continue
            first_x, first_word = line[0]
            number = PERMIT.fullmatch(first_word) if first_x < 40 else None
            if number:
                rows.append((number[1], []))
            if rows:
                rows[-1][1].append(line)
    if not period:
        raise RuntimeError(f'Onslow {kind} PDF contained no report pages')
    return period, rows


def cell(lines, left, right=float('inf')):
    return ' '.join(word for line in lines for x, word in line if left <= x < right)


def scope(type_name, work, status, address, issued, span):
    return (type_name == 'Residential Building' and work in RESIDENTIAL and status in STATUSES
            and issued and span[0] <= issued <= span[1]
            and re.fullmatch(r'\d+\s+\S.*\bNC\s+\d{5}(?:-\d{4})?', address, re.I))


def issuance_row(lines, span, issue_date):
    date_index = next((i for i, line in enumerate(lines) if DATE.fullmatch(cell([line], 195, 272))), None)
    if date_index is None or not date_index:
        return None
    heading, date = lines[:date_index], [lines[date_index]]
    work, status, address = cell(heading, 195, 282), cell(heading, 282, 350), cell(heading, 350, 523)
    issued = issue_date(cell(date, 195, 272))
    if (cell(heading, 599, 685) != 'Onslow County'
            or not scope(cell(heading, 105, 195), work, status, address, issued, span)):
        return None
    values = lines[date_index + 1:date_index + 2]
    area = [word for line in values for x, word in line if 195 <= x < 282 and re.fullmatch(r'[\d,]+', word)]
    amount = cell(values, 282, 350)
    description = next((cell([line], 105)[len('Description:'):].strip() for line in lines
                        if cell([line], 105).startswith('Description:')), '')
    return {'work': work, 'address': address, 'status': STATUSES[status], 'issued': issued.isoformat(),
            'applied': cell(date, 105, 195), 'inspection': cell(date, 350, 434), 'completion': cell(date, 434, 520),
            'amount': amount if re.fullmatch(r'\$[\d,]+\.\d{2}', amount) else '',
            'area': area[0].replace(',', '') if len(area) == 1 else '',
            'description': description, 'report_parcel': cell(heading, 685), 'report_area': 'Onslow County'}


def contractor_row(lines, span, issue_date):
    headline = [lines[0]]
    if len(lines) > 1 and not re.search(r'\bDescription:', cell([lines[1]], 105)):
        headline.append(lines[1])
    work = cell(headline, 207, 296)
    status, issued = cell(headline, 296, 350), issue_date(cell(headline, 350, 410))
    address = cell(headline, 410)
    if not scope(cell(headline, 105, 207), work, status, address, issued, span):
        return None
    result = {'issued': issued.isoformat(), 'address': address, 'work': work, 'status': STATUSES[status]}
    blocks = [i for i, line in enumerate(lines) if cell([line], 105).startswith('General Contractor: ')]
    if len(blocks) != 1:
        return result
    idx = blocks[0]
    name = cell([lines[idx]], 105).removeprefix('General Contractor: ')
    if idx + 1 >= len(lines) or not cell([lines[idx + 1]], 105).startswith('License Number(s)/Type(s):'):
        return result
    licenses = set(re.findall(r'\b(\d{4,10}) - General Contractor\b', cell([lines[idx + 1]], 105)))
    result['contractor'] = name
    if len(licenses) == 1:
        result['license'] = licenses.pop()
    for line in lines[idx + 2:idx + 4]:
        contact = re.fullmatch(r'(\(\d{3}\)\s*\d{3}-\d{4})(?:\s+([^\s@]+@[^\s@]+\.[^\s@]+))?', cell([line], 105))
        if contact:
            result.update(phone=contact[1], email=contact[2] or '')
    return result


def collect_official_reports(today, issue_date):
    urls = ReportLinks(download(INDEX, 512 * 1024).decode('utf-8')).links
    if set(urls) != set(REPORTS.values()):
        raise RuntimeError('Onslow county page is missing one of its weekly report links')
    periods, parsed, counts = {}, {}, {}
    for kind, parse_row in (('issuance', issuance_row), ('contractors', contractor_row)):
        span, rows = read_report(download(urls[kind], 8 * 1024 * 1024), kind, today)
        periods[kind] = span
        parsed[kind] = {}
        counts[kind] = set()
        for number, lines in rows:
            if number.startswith('RBLD-'):
                if number in parsed[kind]:
                    counts[kind].add(number)
                parsed[kind][number] = parse_row(lines, span, issue_date)
    if periods['issuance'] != periods['contractors']:
        raise RuntimeError('Onslow issuance and contractor reports cover different weeks')
    rows = []
    for number, row in parsed['issuance'].items():
        contact = parsed['contractors'].get(number)
        if (not row or not contact or number in counts['issuance'] or number in counts['contractors']
                or any(row[key] != contact[key] for key in ('issued', 'status', 'work'))
                or row['address'].upper() != contact['address'].upper()):
            continue
        rows.append({**contact, **row, 'permit': number, 'record_evidence': urls['issuance'],
                     'report_url': urls['contractors']})
    start, end = periods['issuance']
    scanned = len(parsed['issuance'])
    return rows, scanned, {
        'newest_raw_issue_date': max((row['issued'] for row in rows), default=None),
        'report_mode': 'County weekly issuance and contractor reports matched on permit number, date and address',
        'report_note': f'{len(rows)} new dwelling permits matched from {scanned} building permits for {start} through {end}.',
        'report_period_start': start.isoformat(), 'report_period_end': end.isoformat(),
    }


def collect_onslow(today, issue_date):
    try:
        return collect_official_reports(today, issue_date)
    except (URLError, TimeoutError) as exc:
        if not SNAPSHOT.exists():
            raise
        snapshot = json.loads(SNAPSHOT.read_text(encoding='utf-8'))
        diagnostics = snapshot['diagnostics']
        downloaded = datetime.fromisoformat(snapshot['downloaded_at_utc'])
        start, end = (issue_date(diagnostics[key]) for key in ('report_period_start', 'report_period_end'))
        rows = snapshot['rows']
        if (not start or not end or not start <= end <= downloaded.date() <= today
                or any(not (issued := issue_date(row['issued'])) or not start <= issued <= end for row in rows)):
            raise RuntimeError('Onslow saved reports have inconsistent dates') from exc
        diagnostics.update(report_mode='Downloaded county weekly reports', report_downloaded_at_utc=downloaded.isoformat(),
                           report_note=f"{diagnostics['report_note']} Saved county reports used because the live download failed ({exc}).")
        return rows, snapshot['scanned'], diagnostics
