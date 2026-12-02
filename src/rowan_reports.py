"""Match Rowan County's monthly new-building report to its permit GIS."""

from calendar import monthrange
from datetime import datetime
import json
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from pdf_layout import page_lines, pdf_words


COUNTY = 'https://www.rowancountync.gov'
INDEX = COUNTY + '/DocumentCenter/Index/5188'
DOCUMENT_LIST = COUNTY + '/Admin/DocumentCenter/Home/Document_AjaxBinding?renderMode=0&loadSource=7'
REPORT_NAME = re.compile(r'Monthly Permit Report - ([A-Za-z]+ \d{4}) \(PDF\)')
REPORT_PATH = re.compile(r'/DocumentCenter/View/\d+/Monthly-Permit-Report---[A-Za-z]+-\d{4}-PDF')
GIS = 'https://gis.rowancountync.gov/arcgis/rest/services/Public/Building_Permits/MapServer/6/query'
ADDRESS_FIELDS = ('sAddress1', 'sPreDirection', 'sAddress2', 'sStreetT')
FIELDS = ','.join(('sPermitNum', 'AppDate', 'dIssued', 'dtFinaled', 'sName', 'sPacelNum', 'TypeName',
                   'PermitType', 'sName_Workclass', *ADDRESS_FIELDS))
NUMBER = re.compile(r'RES-\d{2}-\d{2}-\d{6,8}')
STATUSES = {'Active': 'Active', 'Final': 'Finaled'}


def county_request(url, data=None):
    request = Request(url, data=data, headers={'User-Agent': 'NCConstructionIntelligence/0.4',
                                               'Content-Type': 'application/json; charset=utf-8'})
    with urlopen(request, timeout=18) as response:
        if urlsplit(response.geturl()).netloc != urlsplit(COUNTY).netloc:
            raise RuntimeError('Rowan county request redirected to another host')
        body = response.read(4 * 1024 * 1024 + 1)
    if len(body) > 4 * 1024 * 1024:
        raise RuntimeError('Rowan county file exceeded the download limit')
    return body


def latest_report(today):
    # Request the same public results shown in the county's Monthly Permit Reports folder.
    data = json.dumps({'folderId': 5188, 'getDocuments': 1, 'imageRepo': False, 'renderMode': 0,
                       'loadSource': 7, 'requestingModuleID': 75, 'searchString': '', 'pageNumber': 1,
                       'rowsPerPage': 25, 'sortColumn': 'DisplayName', 'sortOrder': 0}).encode()
    documents = json.loads(county_request(DOCUMENT_LIST, data)).get('Documents', [])
    reports = []
    for document in documents:
        name, path = REPORT_NAME.fullmatch(document.get('DisplayName') or ''), document.get('URL') or ''
        if name and REPORT_PATH.fullmatch(path):
            month = datetime.strptime(name[1], '%B %Y').date()
            if month < today.replace(day=1):
                reports.append((month, COUNTY + path))
    if not reports:
        raise RuntimeError('Rowan county has no completed monthly permit report')
    return max(reports)


def pdf_candidates(pdf, start):
    end = start.replace(day=monthrange(start.year, start.month)[1])
    rows, addresses = {}, []
    inside, expected_count = False, None
    for page_no, page in enumerate(pdf_words(pdf)):
        lines = page_lines(page)
        headings = ' '.join(word for y, line in lines if y < 109 for _, word in line)
        if 'Permit Location Address Contractor Name Owner Name Issued Valuation Feet' not in headings:
            raise RuntimeError('Rowan permit report columns changed')
        if page_no == 0:
            period = f'Permits Issued From {start:%A, %B} {start.day}, {start.year} through {end:%A, %B} {end.day}, {end.year}'
            if 'Permits Issued (By Work Class)' not in headings or period not in headings:
                raise RuntimeError('Rowan PDF does not confirm the selected report month')
        for y, line in lines:
            if not (106 if page_no == 0 else 42) <= y < float(page.attrib['height']) - 45:
                continue
            words = ' '.join(word for _, word in line)
            if words == 'Residential .New':
                inside = True
                continue
            if not inside:
                continue
            total = re.match(r'Totals For Residential \.New: (\d+) Permit\(s\)', words)
            if total:
                expected_count = int(total[1])
                inside = False
                break
            if NUMBER.fullmatch(line[0][1]) and line[0][0] < 45:
                permit = line[0][1]
                if permit in rows:
                    raise RuntimeError('Rowan PDF repeats a new residential permit number')
                issue = ' '.join(word for x, word in line if 415 <= x < 469)
                issued = datetime.strptime(issue, '%m/%d/%y').date()
                if not start <= issued <= end:
                    raise RuntimeError('Rowan PDF contains issuance outside the report month')
                amount = ' '.join(word for x, word in line if 469 <= x < 545)
                area = ' '.join(word for x, word in line if x >= 545)
                addresses = []
                rows[permit] = {'permit': permit, 'issued': issued.isoformat(), 'address_parts': addresses,
                                'amount': amount, 'area': area.replace(',', '')}
            addresses.extend(word for x, word in line if 99 <= x < 213)
    if expected_count != len(rows) or not 0 < len(rows) <= 150:
        raise RuntimeError('Rowan new residential section is incomplete or exceeded the query limit')
    return rows


def collect_rowan(get, today, issue_date):
    month, url = latest_report(today)
    candidates = pdf_candidates(county_request(url), month)
    ids = ','.join(f"'{number}'" for number in candidates)
    options = {'outFields': FIELDS, 'returnGeometry': 'false'}
    result = get(GIS, {'f': 'json', 'where': f'sPermitNum IN ({ids})', **options})
    if result.get('error') or result.get('exceededTransferLimit') or not isinstance(result.get('features'), list):
        raise RuntimeError('Rowan GIS did not return a complete permit lookup')
    matches, conflicts = {}, set()
    for feature in result['features']:
        row = feature['attributes']
        number = row['sPermitNum']
        permit = candidates.get(number)
        address = ' '.join(str(row.get(key) or '').strip() for key in ADDRESS_FIELDS)
        address = ' '.join(address.split())
        status = STATUSES.get(row['sName'])
        issued = issue_date(row['dIssued'])
        work = (row['TypeName'], row['PermitType'], row['sName_Workclass'])
        if not permit or not issued or not status or work != ('Permit', 'Residential', '.New'):
            continue
        if (issued.isoformat() != permit['issued'] or address.upper() != ' '.join(permit['address_parts']).upper()
                or not re.match(r'^\d+\s+\S', address)):
            continue
        record = {'permit': number, 'issued': permit['issued'], 'work': 'New residential building',
                  'status': status, 'address': address, 'applied': row['AppDate'], 'completion': row['dtFinaled'],
                  'report_parcel': str(row.get('sPacelNum') or '').strip(), 'amount': permit['amount'], 'area': permit['area'],
                  'record_evidence': GIS + '?' + urlencode({'f': 'pjson', 'where': f"sPermitNum = '{number}'", **options}),
                  'report_url': url}
        if number in matches and matches[number] != record:
            conflicts.add(number)
        matches[number] = record
    rows = [row for number, row in matches.items() if number not in conflicts]
    return rows, len(candidates), {
        'newest_raw_issue_date': max((row['issued'] for row in rows), default=None),
        'report_mode': 'County monthly issuance report matched to current permit GIS',
        'report_note': f'{len(rows)} of {len(candidates)} new residential permits matched the {month:%B %Y} report.',
    }
