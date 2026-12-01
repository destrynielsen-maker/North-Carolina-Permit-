"""Collect Apex development actions and occupancy certificates as separate stages."""

from datetime import timedelta
import re
from urllib.parse import urlencode, urlsplit

from collect import get, issue_date, optional_number

BASE = 'https://services1.arcgis.com/nry3yyvaEfskMEXA/arcgis/rest/services/'
DEVELOPMENTS = BASE + 'Development/FeatureServer/0'
CERTIFICATES = BASE + 'CO_Layer_FY2122/FeatureServer/0'
DEVELOPMENT_FIELDS = 'Id,Name,Type,Status,More_Info,Submittal_Date,Action_Date,Action_Taken'
CERTIFICATE_FIELDS = 'PermitNumb,Service_Ad,Date_Issue,Type,Lot__,Units'


def dated_rows(layer, where, fields):
    result = get(layer + '/query', {
        'f': 'json', 'where': where, 'outFields': fields, 'returnGeometry': 'false',
        'resultRecordCount': 1000,
    })
    if result.get('error') or result.get('exceededTransferLimit') or not isinstance(result.get('features'), list):
        raise RuntimeError('Apex town layer did not return a complete dated result')
    return [feature['attributes'] for feature in result['features']]


def evidence(layer, where, fields):
    return layer + '/query?' + urlencode({
        'f': 'pjson', 'where': where, 'outFields': fields, 'returnGeometry': 'false',
    })


def normalize_plan(row, today, cutoff):
    doc_id = row.get('Id')
    title = str(row.get('Name') or '').strip()
    applied = issue_date(row.get('Submittal_Date'))
    approved = issue_date(row.get('Action_Date'))
    status = str(row.get('Status') or '').strip()
    action = str(row.get('Action_Taken') or '').strip()
    url = urlsplit(row.get('More_Info') or '')
    if (type(doc_id) is not int or doc_id <= 0 or not title
            or url.hostname not in ('apexnc.org', 'www.apexnc.org')
            or not re.fullmatch(fr'/DocumentCenter/View/{doc_id}(?:/[A-Za-z0-9_-]+)?', url.path)):
        return None
    if status == 'Approved' and approved and cutoff <= approved <= today and 'approved' in action.casefold():
        stage = 'approved_subdivision' if 'subdivision' in row['Name'].lower() else 'approved_development_plan'
    elif status in ('Proposed', 'In Review', 'Under Review') and applied and cutoff <= applied <= today:
        stage = 'planning_application'
    else:
        return None
    return {
        'id': f'apex-plan:{doc_id}', 'title': title,
        'jurisdiction': 'Apex', 'record_stage': stage, 'source_status': action if stage != 'planning_application' else status,
        'category': row.get('Type'), 'application_date': applied.isoformat() if applied and applied <= today else None,
        'action_date': approved.isoformat() if stage != 'planning_application' else None,
        'source_record_url': evidence(DEVELOPMENTS, f'Id = {doc_id}', DEVELOPMENT_FIELDS),
        'official_action_url': 'https://www.apexnc.org' + url.path,
    }


def normalize_certificate(row, today, cutoff):
    permit = str(row.get('PermitNumb') or '').strip()
    completed = issue_date(row.get('Date_Issue'))
    address = str(row.get('Service_Ad') or '').strip()
    use = str(row.get('Type') or '').strip()
    if (not re.fullmatch(r'[A-Za-z0-9-]{4,32}', permit) or not completed or not cutoff <= completed <= today
            or not re.match(r'^\d+\s+\S', address) or not use):
        return None
    lot = optional_number(row.get('Lot__'))
    return {
        'id': f'apex-co:{permit}', 'number': permit, 'title': address, 'address': address,
        'record_stage': 'occupancy_certificate', 'jurisdiction': 'Apex', 'category': use,
        'source_status': 'Residential certificate of occupancy issued',
        'certificate_date': completed.isoformat(), 'certified_units': optional_number(row.get('Units')),
        'reported_lot': str(int(lot)) if lot and lot.is_integer() else '',
        'source_record_url': evidence(CERTIFICATES, f"PermitNumb = '{permit}'", CERTIFICATE_FIELDS),
    }


def collect_apex(today):
    plan_cutoff = today - timedelta(days=365)
    cert_cutoff = today - timedelta(days=120)
    plans = dated_rows(DEVELOPMENTS,
                       f"(Submittal_Date >= DATE '{plan_cutoff}' OR Action_Date >= DATE '{plan_cutoff}')",
                       DEVELOPMENT_FIELDS)
    certificates = dated_rows(CERTIFICATES, f"Date_Issue >= DATE '{cert_cutoff}'", CERTIFICATE_FIELDS)
    if not certificates:
        raise RuntimeError('Apex occupancy certificate layer returned no dated records')
    by_id = {}
    conflicts = set()
    for raw_rows, normalize, cutoff in (
        (plans, normalize_plan, plan_cutoff), (certificates, normalize_certificate, cert_cutoff),
    ):
        for row in raw_rows:
            record = normalize(row, today, cutoff)
            if record:
                key = record['id']
                if key in by_id and by_id[key] != record:
                    conflicts.add(key)
                by_id[key] = record
    return [record for key, record in by_id.items() if key not in conflicts]
