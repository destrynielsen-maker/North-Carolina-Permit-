"""Collect status entries from the Town of Wake Forest's development map."""

from datetime import timedelta
import re
from urllib.parse import urlencode

from collect import get, issue_date

LAYER = ('https://services1.arcgis.com/gqTCvanrwF2z2HEu/arcgis/rest/services/'
         'Active_Developments_2026/FeatureServer/0')
FIELDS = 'globalid,development_name,case_number,status,developments_symbology,location,description,EditDate'


def collect_wake_forest(today):
    cutoff = today - timedelta(days=120)
    query = {'f': 'json', 'where': f"EditDate >= DATE '{cutoff}'",
             'outFields': FIELDS, 'returnGeometry': 'false', 'resultRecordCount': 500}
    result = get(LAYER + '/query', query)
    if result.get('error') or result.get('exceededTransferLimit') or not result.get('features'):
        raise RuntimeError('Wake Forest town map did not return a complete dated result')
    records = {}
    for feature in result['features']:
        row = feature['attributes']
        raw_guid = str(row.get('globalid') or '')
        guid = raw_guid.strip('{}')
        title = str(row.get('development_name') or '').strip()
        number = str(row.get('case_number') or '').strip()
        category = str(row.get('developments_symbology') or '').strip()
        state = str(row.get('status') or '').strip()
        edited = issue_date(row.get('EditDate'))
        if (not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', guid, re.I)
                or not title or not re.match(r'^[A-Z]{2,}-\d', number)
                or not edited or not cutoff <= edited <= today or state not in ('Active', 'Under Review')
                or not category.startswith(('Approved ', 'Under Review '))):
            continue
        key = 'wake-forest-map:' + guid.lower()
        where = f"globalid = '{raw_guid}'"
        records[key] = {
            'id': key, 'number': number, 'title': title, 'jurisdiction': 'Wake Forest',
            'address': str(row.get('location') or '').strip(),
            'description': str(row.get('description') or '').strip()[:700],
            'record_stage': 'development_map_entry',
            'source_status': f'{category} · map record {state.lower()}',
            'map_updated_date': edited.isoformat(),
            'source_record_url': LAYER + '/query?' + urlencode({
                **query, 'f': 'pjson', 'where': where, 'resultRecordCount': 3,
            }),
        }
    if not records:
        raise RuntimeError('Wake Forest town map returned no recognized active cases')
    return list(records.values())
