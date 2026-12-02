"""Read Holly Springs monthly issuance workbooks and check individual building permits."""

from datetime import date, datetime
from html import unescape
from http.cookiejar import CookieJar
from io import BytesIO
import json
from pathlib import Path
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener

TOWN = 'https://www.hollyspringsnc.gov'
INDEX = TOWN + '/760/Monthly-Reporting'
PORTAL = 'https://cityview.hollyspringsnc.us'
LOCATOR = PORTAL + '/Portal/Permit/Locator'
REPORT_LINK = re.compile(r'<a\b[^>]*\bhref="([^"]+)"[^>]*>\s*([A-Za-z]+ \d{4})\s*</a>', re.I)
REPORT_PATH = re.compile(r'/DocumentCenter/View/\d+')
DETAIL_PATH = re.compile(r'/Portal/Permit/Status\?permitId=\d+')
APP_NUMBER = re.compile(r'PRSF\d{9}')
HOME = 'New Home Construction'
APPLICATION = 'New Home Construction: Single Family/Duplex/Townhomes'
AREA = 'New Home - Total Improved Area'
USES = {'Single Family': 'New single-family dwelling', 'Townhouse': 'New townhome'}
ADDRESS = re.compile(r'^\d+\s+[^,]+,\s*[^,]+,\s*NC\s+\d{5}(?:-\d{4})?$', re.I)
FIELDS = ('Permit Application Type', 'Permit Type', 'Work Item', 'Work Class', 'Building Use',
          'Permit Number', 'Date Issued', 'LotTrack', 'Location', 'Total Improved Square Footage',
          'Total Valuation', 'Unit', 'Quantity', 'Description', 'Name')
SAVED_REPORT = Path(__file__).resolve().parents[1] / 'sources' / 'holly-springs-report.json'


def request(opener, url):
    req = Request(url, headers={'User-Agent': 'NCConstructionIntelligence/0.4'})
    with opener.open(req, timeout=15) as response:
        if urlsplit(response.geturl()).netloc != urlsplit(url).netloc:
            raise RuntimeError('Holly Springs source redirected to another host')
        data = response.read(3 * 1024 * 1024 + 1)
        if len(data) > 3 * 1024 * 1024:
            raise RuntimeError('Holly Springs source exceeded the download limit')
        return data


def latest_report(body, today):
    section = re.search(r'Building Permits Issued by Month</div>(.*?)</section>', body, re.S | re.I)
    reports = []
    for path, title in REPORT_LINK.findall(section[1] if section else ''):
        url = urljoin(INDEX, unescape(path))
        parsed = urlsplit(url)
        month = datetime.strptime(title.title(), '%B %Y').date()
        if (parsed.scheme == 'https' and parsed.netloc == urlsplit(TOWN).netloc
                and REPORT_PATH.fullmatch(parsed.path) and not parsed.query and month < today.replace(day=1)):
            reports.append((month, url))
    if not reports:
        raise RuntimeError('Holly Springs issued-permit workbook is missing from the report index')
    return max(reports)


def workbook_records(data, month):
    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(data), read_only=True, data_only=True)
    try:
        rows = workbook['Query Results'].values
        title = ' '.join(str(next(rows)[0]).split())
        if title != f'Town of Holly Springs Permits Issued {month:%B %Y}' or tuple(next(rows)[:15]) != FIELDS:
            raise RuntimeError('Holly Springs workbook title or issuance columns changed')
        homes, areas, conflicts = {}, {}, set()
        dates, scanned = [], 0
        for scanned, row in enumerate(rows, start=1):
            if scanned > 10000:
                raise RuntimeError('Holly Springs issuance workbook exceeded the row limit')
            app, kind, item, work, use, number, issued, lot, address, _, amount, unit, qty, desc, subdivision = row[:15]
            if isinstance(issued, datetime) and issued.date().replace(day=1) == month:
                dates.append(issued.date())
            else:
                continue
            if (app != APPLICATION or kind != 'Building' or work != 'New' or use not in USES
                    or not APP_NUMBER.fullmatch(str(number)) or not ADDRESS.fullmatch(str(address))):
                continue
            key = (number, address, issued.date())
            if item == AREA and unit == 'SQ FT' and isinstance(qty, (int, float)) and qty > 0:
                if key in areas and areas[key] != qty:
                    conflicts.add(number)
                areas[key] = qty
            if item == HOME and unit == 'EA' and qty == 1:
                record = {'issued': issued.date().isoformat(), 'address': address, 'work': USES[use],
                          'description': desc or USES[use], 'lot': lot, 'subdivision': subdivision,
                          'amount': amount, 'units': 1}
                if number in homes and homes[number] != record:
                    conflicts.add(number)
                homes[number] = record
        if not dates:
            raise RuntimeError('Holly Springs workbook has no issuance dates in the listed month')
        homes = {number: dict(row, area=areas.get((number, row['address'], date.fromisoformat(row['issued']))))
                 for number, row in homes.items() if number not in conflicts}
        return homes, scanned, max(dates).isoformat()
    finally:
        workbook.close()


def plain(html):
    return ' '.join(unescape(re.sub(r'<[^>]+>', '', html)).split())


def value(html, field):
    return plain(value_html(html, field))


def permit_detail(html, number, row, issue_date, today):
    if value(html, 'permitNumber') != number or value(html, 'applicationType') != APPLICATION or value(html, 'workclass') != 'New':
        return None
    property_values = re.findall(r'<a\b[^>]*\bhref="/Portal/Property/PropertyReview\?[^"]+"[^>]*>([^<]+)</a>',
                                 value_html(html, 'locations'), re.I)
    addresses = {plain(link).upper() for link in property_values if ADDRESS.fullmatch(plain(link))}
    if addresses != {row['address'].upper()}:
        return None
    parcel_ids = {plain(link) for link in property_values if re.fullmatch(r'\d{10}', plain(link))}
    building = next((body for heading, body in re.findall(r'<h4\b[^>]*>(.*?)</h4>(.*?)(?=<h4\b|\Z)', html, re.S)
                     if plain(heading) == f'Permit Number: {number}-BD1'), '')
    typename = re.search(r'\bid="subpermitType(\d+)"', building)
    if not typename:
        return None
    index = typename[1]
    status = value(building, f'subpermitStatus{index}')
    issued = issue_date(value(building, f'dateIssued{index}'))
    if (value(building, f'subpermitType{index}') != 'Building' or not issued or issued.isoformat() != row['issued']
            or status not in ('Issued', 'Closed', 'Finaled', 'Completed') or HOME not in building):
        return None
    inspected = [day for cell in re.findall(r'<td class="inspectionsDateCompleted"[^>]*>(.*?)</td>', html, re.S)
                 if (day := issue_date(plain(cell))) and issued <= day <= today]
    return {'permit': number + '-BD1', 'status': status, 'applied': value(html, 'dateApplication'),
            'inspection': max(inspected, default=None),
            'report_parcel': next(iter(parcel_ids)) if len(parcel_ids) == 1 else ''}


def value_html(html, field):
    match = re.search(r'<div\b[^>]*\bid="' + re.escape(field) + r'"[^>]*>(.*?)</div>', html, re.S)
    return match[1] if match else ''


def detail_url(opener, number):
    params = urlencode({'searchValue': f'Permit Number: {number}-BD1', 'category': '',
                        'appealPeriodStatusesOnly': 'False', 'isInspectionSearch': 'False', 'pageNumber': 0})
    response = json.loads(request(opener, LOCATOR + 'Results?' + params))
    target = response.get('RedirectUrl') or ''
    return PORTAL + target if DETAIL_PATH.fullmatch(target) else ''


def collect_holly_springs(source, today, issue_date):
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    try:
        return collect_live(opener, source, today, issue_date)
    except (URLError, TimeoutError, PortalUnavailable) as error:
        snapshot = json.loads(SAVED_REPORT.read_text(encoding='utf-8'))
        checked = issue_date(snapshot['checked_at_utc'])
        if not checked or not 0 <= (today - checked).days < 7:
            raise error
        if isinstance(error, PortalUnavailable) and error.report_url != snapshot['report_url']:
            raise error
        return snapshot['rows'], snapshot['scanned'], {
            'newest_raw_issue_date': snapshot['newest_raw_issue_date'],
            'report_mode': 'Saved town permit checks',
            'report_note': f"Saved city permit checks from {checked.isoformat()} used after a source access error.",
            'report_downloaded_at_utc': snapshot['checked_at_utc'],
        }


class PortalUnavailable(RuntimeError):
    def __init__(self, report_url):
        super().__init__('Holly Springs individual permit lookup did not return any verifiable records')
        self.report_url = report_url


def collect_live(opener, source, today, issue_date):
    month, report_url = latest_report(request(opener, INDEX).decode('utf-8', 'replace'), today)
    candidates, scanned, latest = workbook_records(request(opener, report_url), month)
    if not candidates or (today - date.fromisoformat(latest)).days > source['freshness_days']:
        return [], scanned, {'newest_raw_issue_date': latest, 'report_note': f'Last town workbook covers {month:%B %Y}.'}
    prior = source.get('prior_records', {})
    try:
        request(opener, LOCATOR)
    except (URLError, TimeoutError) as error:
        raise PortalUnavailable(report_url) from error
    rows, lookups, unavailable = [], 0, 0
    failures_in_a_row = 0
    deadline = monotonic() + 100
    deadline_reached = False
    by_date = sorted(candidates.items(), key=lambda entry: (entry[1]['issued'], entry[0]), reverse=True)
    for number, row in by_date:
        previous = prior.get(f"holly_springs:{number}-BD1", {})
        url = previous.get('permit_detail_url') or ''
        if not (url.startswith(PORTAL) and DETAIL_PATH.fullmatch(url.removeprefix(PORTAL))):
            url = ''
        verified = issue_date(previous.get('detail_checked_on'))
        reusable = (url and verified and 0 <= (today - verified).days < 7
                    and previous['issued_date'] == row['issued'] and previous['address'] == row['address']
                    and previous['permit_type'] == row['work'])
        if reusable:
            detail = {'permit': previous['permit_number'], 'status': previous['status'],
                      'applied': previous['application_date'], 'inspection': previous['last_inspection_date'],
                      'report_parcel': previous['parcel_number']}
        elif lookups < 20 and failures_in_a_row < 3:
            if monotonic() >= deadline:
                deadline_reached = True
                continue
            lookups += 1
            try:
                url = url or detail_url(opener, number)
                detail = (permit_detail(request(opener, url).decode('utf-8', 'replace'), number, row, issue_date, today)
                          if url else None)
            except (URLError, TimeoutError, json.JSONDecodeError) as error:
                unavailable += 1
                failures_in_a_row = 3 if isinstance(error, HTTPError) and error.code in (401, 403, 429) else failures_in_a_row + 1
                continue
            failures_in_a_row = 0
            if not detail:
                continue
            verified = today
        else:
            continue
        rows.append(dict(row, **detail, detail_checked_on=verified.isoformat(),
                         record_evidence=url, report_url=report_url))
    if (unavailable or deadline_reached) and not rows:
        raise PortalUnavailable(report_url)
    return rows, scanned, {
        'newest_raw_issue_date': latest,
        'report_mode': ('Partial individual permit checks' if len(rows) < len(candidates)
                        else 'Town monthly issuance workbook matched to numbered building permits'),
        'report_note': f'{len(rows)} of {len(candidates)} new homes matched the {month:%B %Y} workbook. '
                       f'{lookups} individual permit checks ran and {unavailable} could not be reached.',
    }
