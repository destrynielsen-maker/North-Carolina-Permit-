"""Read Fayetteville's public weekly building reports with their actual report periods."""

import csv
import datetime as dt
from html.parser import HTMLParser
from io import StringIO
import re
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from collect import optional_number

CITY = 'https://www.fayettevillenc.gov'
REPORT_INDEX = CITY + '/City-Departments/Development-Services/Permitting-Inspections'
WEEKLY_TITLE = re.compile(r'^weekly[ -]+building[ -]+(?:permit[ -]+)?report', re.I)
DATE_TOKEN = re.compile(r'\b(\d{1,2}-\d{1,2}-(?:\d{4}|\d{2}))\b')
REQUIRED_COLUMNS = {'Type', 'SubType', 'ProjectName', 'Property'}
MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
MAX_REPORTS = 8


class WeeklyReportLinks(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.reports = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag != 'a':
            return
        link = dict(attrs)
        title = link.get('title') or ''
        if not WEEKLY_TITLE.match(title):
            return
        parsed = urlsplit(urljoin(REPORT_INDEX, link.get('href') or ''))
        if (parsed.scheme != 'https' or parsed.netloc != urlsplit(CITY).netloc
                or not parsed.path.startswith('/files/sharedassets/')
                or not parsed.path.lower().endswith('.csv')):
            return
        dates = DATE_TOKEN.findall(title)
        if len(dates) != 2:
            return
        try:
            start, end = (dt.datetime.strptime(value, '%m-%d-%Y' if len(value.rsplit('-', 1)[-1]) == 4
                                              else '%m-%d-%y').date() for value in dates)
        except ValueError:
            return
        if 0 <= (end - start).days <= 7:
            self.reports[parsed.geturl()] = (start, end)


def download(url):
    request = Request(url, headers={'User-Agent': 'NCConstructionIntelligence/0.4'})
    with urlopen(request, timeout=18) as response:
        target = urlsplit(response.geturl())
        if target.scheme != 'https' or target.netloc != urlsplit(CITY).netloc:
            raise ValueError('Fayetteville report redirected outside the city website')
        content = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(content) > MAX_DOWNLOAD_BYTES:
        raise ValueError('Fayetteville report exceeded the download size limit')
    return content.decode('utf-8-sig')


def construction_category(permit_type, subtype):
    work = subtype.split('/')[-1].strip().casefold()
    if work in ('new duplex', 'new triplex', 'new multifamily', 'new multi-family'):
        return 'Multifamily'
    if work in ('new detached single family home construction', 'new townhome', 'new townhouse'):
        return 'Single Family'
    if permit_type.casefold() == 'new commercial construction':
        return 'Commercial'
    return None


def parse_report(contents, url, start, end):
    source = csv.DictReader(StringIO(contents))
    columns = set(source.fieldnames or ())
    permit_column = 'PemitNumber' if 'PemitNumber' in columns else 'PermitNumber'
    if not REQUIRED_COLUMNS.issubset(columns) or permit_column not in columns:
        raise ValueError('Fayetteville weekly CSV is missing required permit columns')
    for row in source:
        raw_number = str(row.get(permit_column) or '').strip()
        match = re.fullmatch(r'BLDG[ -]+(\d{4}-\d{4,8})', raw_number, re.I)
        if not match:
            continue
        permit_type = str(row.get('Type') or '').strip()
        subtype = str(row.get('SubType') or '').strip()
        category = construction_category(permit_type, subtype)
        address = str(row.get('Property') or '').strip()
        if not category or not address:
            continue
        number = 'BLDG-' + match[1]
        contractor = str(row.get('Contractor') or '').strip()
        yield {
            'id': f'fayetteville-report:{number}',
            'number': number,
            'title': str(row.get('ProjectName') or '').strip()[:180] or address,
            'address': address[:180],
            'description': ' · '.join(filter(None, (permit_type, subtype))),
            'category': category,
            'record_stage': 'building_report_entry',
            'source_status': 'Listed in city report · issue date unavailable',
            'jurisdiction': 'Fayetteville',
            'report_period_start': start.isoformat(),
            'report_period_end': end.isoformat(),
            'reported_lot': str(row.get('LotNumber') or '').strip()[:50],
            'reported_units': optional_number(row.get('Units')),
            'reported_square_feet': optional_number(str(row.get('SquareFeet') or '').replace(',', '')),
            'contractor': contractor[:200],
            'contractor_role': 'City report contractor entry' if contractor else '',
            'valuation': optional_number(str(row.get('EstimatedTotal') or '').replace(',', '').replace('$', '')),
            'source_record_url': url,
        }


def collect_fayetteville(today):
    reports = WeeklyReportLinks(download(REPORT_INDEX)).reports
    recent = sorted(((start, end, url) for url, (start, end) in reports.items() if end <= today),
                    key=lambda report: (report[1], report[2]), reverse=True)[:MAX_REPORTS]
    if not recent:
        raise ValueError('No dated weekly building report links found on the Fayetteville city website')
    records = {}
    for start, end, url in reversed(recent):
        for record in parse_report(download(url), url, start, end):
            records[record['id']] = record
    return list(records.values())
