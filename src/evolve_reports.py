"""Collect dated residential permits from public Evolve date indexes and details."""

from collections import Counter
from datetime import timedelta
from html.parser import HTMLParser
from http.cookiejar import CookieJar
import re
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

DETAIL_LIMIT = 20
RECHECK_LIMIT = 6
RECHECK_AFTER_DAYS = 5
DETAIL_FRESHNESS_DAYS = 14


class PortalPage(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.fields = {}
        self.spans = {}
        self.detail_actions = {}
        self.span = None
        self.feed(body)

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        element_id = attrs.get('id', '')
        if tag == 'input' and attrs.get('type') == 'hidden' and attrs.get('name', '').startswith('__'):
            self.fields[attrs['name']] = attrs.get('value', '')
        elif tag == 'span' and (element_id.startswith(('ItemsList_', 'GV_Permit')) or element_id == 'LB_SearchItems'):
            self.span = element_id
            self.spans[element_id] = ''
        elif tag == 'a' and (match := re.fullmatch(r'ItemsList_BT_ResultsAction_(\d+)', element_id)):
            index = match[1]
            target = re.fullmatch(r"javascript:__doPostBack\('(ItemsList\$ctl\d+\$BT_ResultsAction)',''\)",
                                  attrs.get('href', ''))
            if target:
                self.detail_actions[index] = target[1]

    def handle_data(self, data):
        if self.span:
            self.spans[self.span] += data

    def handle_endtag(self, tag):
        if tag == 'span':
            self.span = None

    def span_values(self, prefix):
        return {key[len(prefix):]: ' '.join(text.split()) for key, text in self.spans.items()
                if key.startswith(prefix)}

    def detail_fields(self, section):
        prefix = 'GV_Permit' + section + '_LB_DetailsField'
        values = self.span_values(prefix + 'Val_')
        return {name: values.get(index, '') for index, name in self.span_values(prefix + 'Name_').items()}


def fetch(opener, portal, page=None, target='', fields=None, argument=''):
    params = (None if page is None else
              {**page.fields, '__EVENTTARGET': target, '__EVENTARGUMENT': argument, **(fields or {})})
    request = Request(portal, data=urlencode(params).encode() if params else None,
                      headers={'User-Agent': 'NCConstructionIntelligence/0.3'})
    limit = 6 * 1024 * 1024
    with opener.open(request, timeout=15) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise RuntimeError('Evolve portal response exceeded the size limit')
    return PortalPage(body.decode('utf-8', errors='replace'))


def issued_index(page, source, start, today, issue_date):
    types = page.span_values('ItemsList_LBT_ResultsLine2_')
    addresses = page.span_values('ItemsList_LBT_ResultsLine1_')
    identifiers = page.span_values('ItemsList_LBT_ResultsLine3_')
    # A mismatch means the portal may have paginated or changed its public report.
    total = re.fullmatch(r'([\d,]+) permits? listed\.', page.spans.get('LB_SearchItems', '').strip())
    if not total or int(total[1].replace(',', '')) != len(types) or types.keys() != identifiers.keys():
        raise RuntimeError('Evolve issued-date result count or format did not match')
    candidates = {}
    conflicts = set()
    for index, work in types.items():
        if work not in source['evolve_new_homes']:
            continue
        ref = re.fullmatch(fr"({source['evolve_permit_number']}) \(Issued (\d{{2}}/\d{{2}}/\d{{4}})\)", identifiers[index])
        address = addresses.get(index, '')
        if not ref or not re.match(r'^\d+\s+\S', address) or index not in page.detail_actions:
            continue
        issued = issue_date(ref[2])
        if not issued or not start <= issued <= today:
            continue
        record = {'permit': ref[1], 'issued': ref[2], 'work': work, 'address': address,
                  'action': page.detail_actions[index]}
        if ref[1] in candidates:
            conflicts.add(ref[1])
        candidates[ref[1]] = record
    return {key: row for key, row in candidates.items() if key not in conflicts}, len(types), len(conflicts)


def permit_detail(page, source, row, today, issue_date):
    detail = page.detail_fields('Details')
    if any(detail.get(field) != row[key] for field, key in (
        ('Permit Num', 'permit'), ('Issued', 'issued'), ('Report Code', 'work'),
    )):
        return None
    if detail.get('Site Address', row['address'] if source.get('report_source') else None) != row['address']:
        return None
    status = detail.get('Permit Status', '')
    if status.casefold() not in ('issued', 'active', 'closed', 'finaled', 'completed', 'co issued',
                                 'certificate of occupancy issued', 'final inspection made') and (status or not source.get('report_source')):
        return None
    roles = page.span_values('GV_PermitContacts_LBT_CreateContactType_')
    companies = page.span_values('GV_PermitContacts_LBT_CreateContactOrg_')
    general_contractors = {companies[index] for index, role in roles.items()
                           if role == 'General' and companies.get(index)}
    inspections = page.span_values('GV_PermitInspections_LB_InspectionDate_')
    results = page.span_values('GV_PermitInspections_LB_InspectionStatus_')
    checked = [day for index, raw in inspections.items()
               if results.get(index, '').casefold() in ('passed', 'failed', 'approved', 'disapproved')
               and (day := issue_date(raw)) and issue_date(row['issued']) <= day <= today]
    description = detail.get('Description', '')
    gis = page.detail_fields('GIS')
    subdivision = gis.get('Subdivision', '')
    lot = re.search(r'\blot\s*#?\s*(\d+[A-Z]?)\b', description + ' ' + subdivision, re.I)
    area = gis.get('Jurisdiction', '')
    return {**row, 'status': status, 'description': description, 'record_evidence': source['url'],
            'amount': detail.get('Cost of Construction'), 'heated': detail.get('Heated Sq. Ft.') or detail.get('Heated SF'),
            'unheated': detail.get('Unheated/Covered Sq. Ft.') or detail.get('Unheated SF'),
            'stories': detail.get('Number of Stories') or detail.get('Stories'),
            'parcel': gis.get('Parcel ID', ''), 'lot': lot[1] if lot else '', 'subdivision': subdivision,
            'report_area': area if source.get('report_source') and area != source['name'] else '',
            'inspection': max(checked).isoformat() if checked else '',
            'contractor': next(iter(general_contractors)) if len(general_contractors) == 1 else '',
            'detail_checked_on': today.isoformat()}


def collect_evolve(source, today, issue_date, normalize):
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    portal = source['url']
    start = today - timedelta(days=source['days'])
    search = fetch(opener, portal, fetch(opener, portal), 'BL_Menu1', argument='1')
    fields = {'DL_SearchType': 'Date Range'}
    search = fetch(opener, portal, search, 'DL_SearchType', fields)
    fields.update(TB_SearchText1=start.strftime('%m/%d/%Y'), TB_SearchText2=today.strftime('%m/%d/%Y'))
    search = fetch(opener, portal, search, 'BT_Search', fields)
    candidates, scanned, conflicts = issued_index(search, source, start, today, issue_date)
    prior_records = source.get('prior_records', {})
    previous = {}
    for number, row in candidates.items():
        old = prior_records.get(source['id'] + ':' + number, {})
        if (old.get('issued_date') == issue_date(row['issued']).isoformat()
                and old.get('address') == row['address']
                and old.get('permit_type') == row['work'] and issue_date(old.get('detail_checked_on'))
                and old.get('collection_mode') != 'historical_permit'):
            previous[number] = old
    new = sorted(candidates.keys() - previous.keys(),
                 key=lambda number: (issue_date(candidates[number]['issued']), number), reverse=True)
    rechecks = sorted((n for n, row in previous.items() if row['record_stage'] == 'issued'
                       and (today - issue_date(row['detail_checked_on'])).days >= RECHECK_AFTER_DAYS),
                      key=lambda n: (previous[n]['detail_checked_on'], -int(n)))
    chosen = rechecks[:RECHECK_LIMIT] + new[:DETAIL_LIMIT - min(len(rechecks), RECHECK_LIMIT)]
    rows = {number: dict(record) for number, record in previous.items()
            if record['record_stage'] != 'issued'
            or (today - issue_date(record['detail_checked_on'])).days <= DETAIL_FRESHNESS_DAYS}
    attempts = errors = held = 0
    for number in chosen:
        attempts += 1
        row = candidates[number]
        try:
            detail = permit_detail(fetch(opener, portal, search, row['action'], fields), source, row, today, issue_date)
        except (OSError, ValueError, RuntimeError):
            errors += 1
            if errors >= 3:
                break
            continue
        record = normalize(detail, today) if detail else None
        if record:
            rows[number] = record
        else:
            # A detail page with a conflicting or non-current status supersedes the date index.
            rows.pop(number, None)
            held += 1
    newest = max((issue_date(row['issued']) for row in candidates.values()), default=None)
    return list(rows.values()), scanned, {
        'newest_raw_issue_date': newest.isoformat() if newest else None,
        'report_mode': 'Public Evolve issued-date search with bounded permit detail checks',
        'report_note': f'{len(rows)} permit details released out of {len(candidates)} residential date-index matches.',
        'residential_index_matches': len(candidates), 'detail_attempts': attempts, 'detail_errors': errors,
        'detail_held': held, 'conflicting_permit_numbers': conflicts,
        'work_types': dict(Counter(row['work'] for row in candidates.values())),
    }
