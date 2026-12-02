"""Collect county building records from the public Civic Access issue-date search."""

from collections import Counter
from copy import deepcopy
from datetime import timedelta
import json
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

ORIGIN = 'https://citizenaccess.guilfordcountync.gov'
PORTAL = ORIGIN + '/energov_prod/selfservice'
TENANT = 'GuilfordCountyNC_Prod'
APP = f'{PORTAL}/{TENANT}'
API = PORTAL + '/api/energov'
PAGE_SIZE = 50
RESIDENTIAL = 'd69c5ca6-243f-4b65-9179-f7cc54f6b384'
HOME_TYPES = {
    'Residential Building Single Family Detached':
        ('1b14a4c5-765b-455f-8f76-4977b58bc5ac', 'New Single Family - Detached'),
    'Residential Building Single Family Attached':
        ('0c1decf5-b650-4bb0-937f-b5a56e9f9973', 'New Single Family - Attached'),
    'Residential Building Townhouse Attached':
        ('984e938b-d302-48a3-ae13-9f5dd496c59c', 'Townhouse - Attached'),
    'Residential Building Townhouse Detached':
        ('9fa41238-bc0e-4071-a3bc-400b0647741d', 'Townhouse - Detached'),
}
STATUSES = {'Issued', 'Complete', 'Closed'}
PERMIT_NUMBER = re.compile(r'\d{2}-\d{2}-BLDR-\d{4,8}')
GUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', re.I)


def request(endpoint, payload=None):
    headers = {
        'Accept': 'application/json', 'Content-Type': 'application/json',
        'Origin': ORIGIN, 'Referer': APP, 'TenantId': '1', 'TenantName': TENANT,
        'Tyler-Tenant-Culture': 'en-US', 'Tyler-TenantURL': TENANT,
        'User-Agent': 'NCConstructionIntelligence/0.4',
    }
    body = json.dumps(payload).encode() if payload is not None else None
    with urlopen(Request(API + endpoint, data=body, headers=headers), timeout=12) as response:
        data = json.load(response)
        if data.get('Success') is not True or not isinstance(data.get('Result'), dict):
            raise RuntimeError('Guilford public permit search or detail returned an unsuccessful result')
        return data['Result']


def issued_search(profile, classification, start, today):
    payload = deepcopy(profile)
    payload.update(SearchModule=2, FilterModule=1, SortBy='PermitNumber.keyword', SortAscending=True,
                   PageNumber=1, PageSize=PAGE_SIZE)
    criteria = payload['PermitCriteria']
    criteria.update(
        PermitTypeId=f'{RESIDENTIAL}_{classification}', PermitStatusId='none',
        IssueDateFrom=f'{start.isoformat()}T00:00:00Z', IssueDateTo=f'{today.isoformat()}T23:59:59Z',
        SortBy='PermitNumber.keyword', SortAscending=True, PageSize=PAGE_SIZE,
    )
    rows = {}
    total = None
    for page in range(1, 5):
        criteria['PageNumber'] = payload['PageNumber'] = page
        result = request('/search/search', payload)
        found = result.get('TotalFound')
        items = result.get('EntityResults')
        if (type(found) is not int or found < 0 or found > 4 * PAGE_SIZE
                or not isinstance(items, list) or (total is not None and total != found)):
            raise RuntimeError('Guilford public search returned an inconsistent page count')
        total = found
        for row in items:
            guid = str(row.get('CaseId') or '')
            if not GUID.fullmatch(guid) or guid in rows:
                raise RuntimeError('Guilford public search returned a duplicate or invalid record ID')
            rows[guid] = row
        if len(rows) >= total:
            break
        if not items:
            raise RuntimeError('Guilford public search ended before the stated result count')
    if len(rows) != total:
        raise RuntimeError('Guilford public search did not return every record in the issue window')
    return rows.values()


def address_key(value):
    return re.sub(r'[^A-Z0-9]', '', str(value or '').upper())


def collect_guilford(source, today, issue_date):
    profile = request('/search/criteria')
    start = today - timedelta(days=source['days'])
    candidates, issued_dates, scanned = [], [], 0
    for permit_type, (class_id, work) in HOME_TYPES.items():
        rows = issued_search(profile, class_id, start, today)
        scanned += len(rows)
        for entry in rows:
            number = str(entry.get('CaseNumber') or '')
            issued = issue_date(entry.get('IssueDate'))
            address = str(entry.get('AddressDisplay') or '').strip()
            status = entry.get('CaseStatus')
            if (entry.get('CaseType') != permit_type or entry.get('CaseWorkclass') != work
                    or status not in STATUSES or not issued or not start <= issued <= today
                    or not PERMIT_NUMBER.fullmatch(number) or not re.match(r'^\d+\s+\S', address)):
                continue
            guid = entry['CaseId']
            issued_dates.append(issued)
            candidates.append({
                'guid': guid, 'permit': number, 'address': address, 'issued': issued.isoformat(),
                'type': permit_type, 'work': work, 'status': status, 'applied': entry.get('ApplyDate'),
                'completion': (entry.get('CompleteDate') or entry.get('FinalDate')) if status == 'Complete' else None,
                'report_parcel': entry.get('MainParcel') or '',
                'project': entry.get('ProjectName') or '',
                'record_evidence': APP + '#/permit/' + guid,
            })

    counts = Counter(row['permit'] for row in candidates)
    rows, checked, conflicts, unavailable = [], 0, 0, 0
    prior = source.get('prior_records', {})
    for row in sorted(candidates, key=lambda item: (item['issued'], item['permit']), reverse=True):
        if counts[row['permit']] > 1:
            conflicts += 1
            continue
        previous = prior.get(f"guilford_county:{row['permit']}", {})
        last_check = issue_date(previous.get('detail_checked_on'))
        if (last_check and 0 <= (today - last_check).days < 7
                and previous.get('issued_date') == row['issued'] and previous.get('address') == row['address']
                and previous.get('status') == row['status'] and previous.get('permit_detail_url') == row['record_evidence']):
            row.update(amount=previous.get('valuation'), area=previous.get('square_feet'),
                       description=previous.get('description'), lot=previous.get('lot'),
                       detail_checked_on=last_check.isoformat())
        elif checked < 12 and unavailable < 3:
            checked += 1
            try:
                detail = request('/permits/permitdetail', {'EntityId': row['guid'], 'ModuleId': 1})
            except (URLError, TimeoutError, RuntimeError):
                unavailable += 1
                rows.append(row)
                continue
            district = str(detail.get('DistrictName') or '').upper().strip()
            if (detail.get('PermitId') != row['guid'] or detail.get('PermitNumber') != row['permit']
                    or detail.get('PermitType') != row['type'] or detail.get('WorkClassName') != row['work']
                    or detail.get('PermitStatus') != row['status']
                    or issue_date(detail.get('IssueDate')) != issue_date(row['issued'])
                    or address_key(detail.get('MainAddress')) != address_key(row['address'])
                    or district in ('GREENSBORO', 'HIGH POINT', 'CITY OF GREENSBORO', 'CITY OF HIGH POINT')
                    or detail.get('HoldExist') is True):
                conflicts += 1
                continue
            description = str(detail.get('Description') or '').strip()
            lot = re.search(r'\bLot\s*#\s*([0-9][A-Z0-9-]*)\b', description, re.I)
            row.update(amount=detail.get('Value') if detail.get('ShowValue') else None,
                       area=detail.get('SquareFeet') if detail.get('ShowSquareFeet') else None,
                       description=description, lot=lot[1] if lot else '',
                       detail_checked_on=today.isoformat())
        rows.append(row)
    return rows, scanned, {
        'newest_raw_issue_date': max(issued_dates).isoformat() if issued_dates else None,
        'report_mode': 'County issue-date search with individual permit details',
        'report_note': f'{checked} numbered detail checks, {conflicts} conflicts held, {unavailable} detail lookups unavailable.',
    }
