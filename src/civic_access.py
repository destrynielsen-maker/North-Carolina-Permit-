"""Collect building permits from public Civic Access issue-date searches."""

from collections import Counter
from copy import deepcopy
from datetime import timedelta
import json
import re
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

PAGE_SIZE = 50
GUILFORD_RESIDENTIAL = 'd69c5ca6-243f-4b65-9179-f7cc54f6b384'
PENDER_RESIDENTIAL = '4c208892-c3f8-48d6-9d60-b799ff0308e9'
GREENVILLE_RESIDENTIAL = '4982d598-b4f2-4b53-8ecd-7224c51f889f'
PERMIT_TYPES = {
    'guilford_county': {
        'Residential Building Single Family Detached':
            (GUILFORD_RESIDENTIAL, '1b14a4c5-765b-455f-8f76-4977b58bc5ac', 'New Single Family - Detached', 'Single Family'),
        'Residential Building Single Family Attached':
            (GUILFORD_RESIDENTIAL, '0c1decf5-b650-4bb0-937f-b5a56e9f9973', 'New Single Family - Attached', 'Single Family'),
        'Residential Building Townhouse Attached':
            (GUILFORD_RESIDENTIAL, '984e938b-d302-48a3-ae13-9f5dd496c59c', 'Townhouse - Attached', 'Single Family'),
        'Residential Building Townhouse Detached':
            (GUILFORD_RESIDENTIAL, '9fa41238-bc0e-4071-a3bc-400b0647741d', 'Townhouse - Detached', 'Single Family'),
    },
    'pitt_county': {
        'Residential New Single Family Detached':
            ('d69c5ca6-243f-4b65-9179-f7cc54f6b384', '0bc1a1ac-ec7d-6f44-008c-619a4933fb14',
             'New Single Family Detached', 'Single Family'),
    },
    'pender_county': {
        'Residential Single Family - Excludes Environmental Health Services':
            (PENDER_RESIDENTIAL, 'd13fc1f2-782c-c1d9-6b93-a1d93e151920', 'Residential Single Family Excludes EH', 'Single Family'),
        'Residential Single Family- Includes Environmental Health Services':
            (PENDER_RESIDENTIAL, 'e6f64b07-f146-4039-9943-aa79755d57fe', 'Residential Single Family', 'Single Family'),
        'Commercial New Construction':
            ('fd6b50fe-24e1-4112-bef4-c44613325a1a', 'e437846c-d9f3-452c-b187-8daa32c009a3', 'New Construction', 'Commercial'),
    },
    'greenville': {
        'Residential Single Family':
            (GREENVILLE_RESIDENTIAL, '35538f46-71fa-4610-8d72-62a184bad02e', 'Single-family', 'Single Family'),
        'Residential Townhome (3 or More Units)':
            (GREENVILLE_RESIDENTIAL, 'bc19df7d-0fdd-96b3-41ce-4580985f9c7d', 'Townhome (3 or More Units)', 'Single Family'),
        'Commercial New':
            ('288421e6-3689-4b06-9cde-aa144ecaccd2', '440ba621-461b-479d-9073-a3156f786199', 'Commercial', 'Commercial'),
    },
}
PERMIT_NUMBERS = {
    'guilford_county': re.compile(r'\d{2}-\d{2}-BLDR-\d{4,8}'),
    'pitt_county': re.compile(r'BLDR\d{4}-\d{4,8}'),
    'pender_county': re.compile(r'[RC]BLD-\d{4,8}-\d{4}'),
    'greenville': re.compile(r'BLD-(?:RES|COM)-\d{4}-\d{4,8}'),
}
STATUSES = {'Issued', 'Complete', 'Closed'}
GUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)


def request(source, endpoint, payload=None, *, result_type=dict):
    app = source['url'].split('#', 1)[0]
    portal = source.get('civic_portal', app)
    origin = urllib_origin(portal)
    tenant = source['civic_tenant']
    headers = {
        'Accept': 'application/json', 'Content-Type': 'application/json',
        'Origin': origin, 'Referer': app, 'TenantId': '1', 'TenantName': tenant,
        'Tyler-Tenant-Culture': 'en-US', 'Tyler-TenantURL': source.get('civic_tenant_url', tenant),
        'User-Agent': 'NCConstructionIntelligence/0.4',
    }
    body = json.dumps(payload).encode() if payload is not None else None
    with urlopen(Request(portal + '/api/energov' + endpoint, data=body, headers=headers), timeout=12) as response:
        if urllib_origin(response.geturl()) != origin:
            raise RuntimeError('Civic Access redirected to a different host')
        data = json.load(response)
        result = data.get('Result')
        if data.get('Success') is not True or not isinstance(result, result_type):
            raise RuntimeError('Civic Access public permit search or detail returned an unsuccessful result')
        if result_type is list and len(result) != data.get('TotalFound'):
            raise RuntimeError('Civic Access public contacts returned a partial list')
        return result


def urllib_origin(url):
    parts = urlsplit(url)
    return f'{parts.scheme}://{parts.netloc}'


def issued_search(source, profile, classification, start, today):
    payload = deepcopy(profile)
    payload.update(SearchModule=2, FilterModule=1, SortBy='PermitNumber.keyword', SortAscending=True,
                   PageNumber=1, PageSize=PAGE_SIZE)
    criteria = payload['PermitCriteria']
    criteria.update(
        PermitTypeId=classification, PermitStatusId='none',
        IssueDateFrom=f'{start.isoformat()}T00:00:00Z', IssueDateTo=f'{today.isoformat()}T23:59:59Z',
        SortBy='PermitNumber.keyword', SortAscending=True, PageSize=PAGE_SIZE,
    )
    rows = {}
    total = None
    for page in range(1, 5):
        criteria['PageNumber'] = payload['PageNumber'] = page
        result = request(source, '/search/search', payload)
        found = result.get('TotalFound')
        items = result.get('EntityResults')
        if (type(found) is not int or found < 0 or found > 4 * PAGE_SIZE
                or not isinstance(items, list) or (total is not None and total != found)):
            raise RuntimeError('Civic Access public search returned an inconsistent page count')
        total = found
        for row in items:
            guid = str(row.get('CaseId') or '')
            if not GUID.fullmatch(guid) or guid in rows:
                raise RuntimeError('Civic Access public search returned a duplicate or invalid record ID')
            rows[guid] = row
        if len(rows) >= total:
            break
        if not items:
            raise RuntimeError('Civic Access public search ended before the stated result count')
    if len(rows) != total:
        raise RuntimeError('Civic Access public search did not return every record in the issue window')
    return rows.values()


def address_key(value):
    normalized = re.sub(r'\bUNIT/SUITE:', 'UNIT:', str(value or '').upper())
    normalized = re.sub(r'\bNC(?=\s+\d{5}(?:-\d{4})?\s*$)', '', normalized)
    return re.sub(r'[^A-Z0-9]', '', normalized)


def general_contractor(source, guid):
    contacts = request(source, '/entity/contacts/search/search', {
        'PageNumber': 1, 'PageSize': 10, 'SortField': '', 'IsSortedInAscendingOrder': True,
        'ModuleId': 1, 'EntityId': guid,
    }, result_type=list)
    businesses = set()
    for contact in contacts:
        if (str(contact.get('EntityId') or '').casefold() != guid.casefold()
                or contact.get('ContactTypeName') != source['civic_builder_role']
                or str(contact.get('ContactStatus') or '').strip().lower() not in ('n/a', 'active', 'approved', 'verified')):
            continue
        business = str(contact.get('GlobalEntityName') or '').strip()
        person = ' '.join(str(contact.get(key) or '').strip() for key in ('FirstName', 'LastName')).strip()
        if business and address_key(business) != address_key(person):
            businesses.add(business)
    return next(iter(businesses)) if len(businesses) == 1 else ''


def collect_civic_access(source, today, issue_date):
    source_id = source['id']
    app = source['url'].split('#', 1)[0]
    profile = request(source, '/search/criteria')
    start = today - timedelta(days=source['days'])
    candidates, issued_dates, scanned = [], [], 0
    for permit_type, (type_id, class_id, work, _) in PERMIT_TYPES[source_id].items():
        rows = issued_search(source, profile, f'{type_id}_{class_id}', start, today)
        scanned += len(rows)
        for entry in rows:
            number = str(entry.get('CaseNumber') or '').strip()
            issued = issue_date(entry.get('IssueDate'))
            address = str(entry.get('AddressDisplay') or '').strip()
            status = entry.get('CaseStatus')
            if (entry.get('CaseType') != permit_type or str(entry.get('CaseWorkclass') or '').strip() != work
                    or status not in STATUSES or not issued or not start <= issued <= today
                    or not PERMIT_NUMBERS[source_id].fullmatch(number) or not re.match(r'^\d+\s+\S', address)):
                continue
            guid = entry['CaseId']
            issued_dates.append(issued)
            candidates.append({
                'guid': guid, 'permit': number, 'address': address, 'issued': issued.isoformat(),
                'type': permit_type, 'work': work, 'status': status, 'applied': entry.get('ApplyDate'),
                'completion': (entry.get('CompleteDate') or entry.get('FinalDate')) if status == 'Complete' else None,
                'report_parcel': entry.get('MainParcel') or '',
                'project': entry.get('ProjectName') or '',
                'record_evidence': app + '#/permit/' + guid,
            })

    counts = Counter(row['permit'] for row in candidates)
    rows, checked, conflicts, unavailable, deferred, contact_failures = [], 0, 0, 0, 0, 0
    prior = source.get('prior_records', {})
    require_detail = source.get('civic_require_detail', False)
    for row in sorted(candidates, key=lambda item: (item['issued'], item['permit']), reverse=True):
        if counts[row['permit']] > 1:
            conflicts += 1
            continue
        previous = prior.get(f"{source_id}:{row['permit']}", {})
        last_check = issue_date(previous.get('detail_checked_on'))
        if (last_check and 0 <= (today - last_check).days < 7
                and not (require_detail and row['type'] == 'Commercial New')
                and previous.get('issued_date') == row['issued'] and previous.get('address') == row['address']
                and previous.get('status') == row['status'] and previous.get('permit_detail_url') == row['record_evidence']):
            row.update(amount=previous.get('valuation'), area=previous.get('square_feet'),
                       description=previous.get('description'), lot=previous.get('lot'),
                       contractor=previous.get('contractor'), subdivision=previous.get('subdivision'),
                       detail_checked_on=last_check.isoformat())
        elif checked < source.get('civic_detail_limit', 12) and unavailable < 3:
            checked += 1
            try:
                detail = request(source, '/permits/permitdetail', {'EntityId': row['guid'], 'ModuleId': 1})
            except (URLError, TimeoutError, RuntimeError, json.JSONDecodeError):
                unavailable += 1
                if not require_detail:
                    rows.append(row)
                continue
            district = str(detail.get('DistrictName') or '').upper().strip()
            if (detail.get('PermitId') != row['guid'] or str(detail.get('PermitNumber') or '').strip() != row['permit']
                    or detail.get('PermitType') != row['type'] or str(detail.get('WorkClassName') or '').strip() != row['work']
                    or detail.get('PermitStatus') != row['status']
                    or issue_date(detail.get('IssueDate')) != issue_date(row['issued'])
                    or address_key(detail.get('MainAddress')) != address_key(row['address'])
                    or district in source.get('excluded_civic_districts', ())
                    or detail.get('HoldExist') is True):
                conflicts += 1
                continue
            description = str(detail.get('Description') or '').strip()
            if (require_detail and row['type'] == 'Commercial New'
                    and re.search(r'\bshell (?:only|building)\b', description, re.I)):
                conflicts += 1
                continue
            lot = re.search(r'\bLot\s*#?\s*([0-9][A-Z0-9-]*)\b', description, re.I)
            row.update(amount=detail.get('Value') if detail.get('ShowValue') else None,
                       area=detail.get('SquareFeet') if detail.get('ShowSquareFeet') else None,
                       description=description, lot=lot[1] if lot else '',
                       detail_checked_on=today.isoformat())
            if source_id == 'greenville':
                subdivision = re.search(r'\bNEW SINGLE[- ]FAMILY DETACHED HOME\s*-\s*([^\r\n]{2,100}?)\s*-\s*LOT\b',
                                        description, re.I)
                row['subdivision'] = subdivision[1].strip() if subdivision else ''
            if source.get('civic_builder_role') and contact_failures < 3:
                try:
                    row['contractor'] = general_contractor(source, row['guid'])
                except (URLError, TimeoutError, RuntimeError, json.JSONDecodeError):
                    contact_failures += 1
        elif require_detail:
            deferred += 1
            continue
        rows.append(row)
    return rows, scanned, {
        'newest_raw_issue_date': max(issued_dates).isoformat() if issued_dates else None,
        'report_mode': ('Partial Civic Access detail checks' if require_detail and (unavailable or deferred)
                        else 'Public issue-date search with individual permit details'),
        'report_note': f'Individual permit details: {checked} checked, {conflicts} held, {unavailable} unavailable.'
        + (f' {deferred} permits awaiting detail checks.' if deferred else '')
        + (f' {contact_failures} contractor lookups unavailable.' if contact_failures else ''),
    }
