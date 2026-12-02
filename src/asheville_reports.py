"""Match Asheville's explicit issue-date report to the city's Accela permit layer."""

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlencode


LAYER = 'https://gis.ashevillenc.gov/server/rest/services/Permits/AccelaPermitsView/MapServer/2'
REPORT = ('https://services.ashevillenc.gov/Citizenaccess/Report/ReportParameter.aspx'
          '?module=&reportID=43&reportType=LINK_REPORT_LIST')
HEADINGS = ('', 'Census Category', 'Permit Year', 'Permit Number', 'Issue Date', 'Street Number',
            'Street Dir.', 'Street Name', 'Street Suffix', 'Parcel', 'Parcel Number', 'Parcel Number',
            'Parcel Number', 'Estimated Value', 'Total Sq Ft', 'Application Type', '', 'Status')
NEW_HOMES = ('Res: New SFD', 'Res: Townhome')
NUMBER = re.compile(r'\d{2}-\d{5}')
FIELDS = 'record_id,record_type,record_status,date_opened,address,description'


def read_report(data, first, last):
    import xlrd

    if not data.startswith(bytes.fromhex('D0CF11E0A1B11AE1')):
        raise RuntimeError('Asheville did not return a legacy Excel report')
    with xlrd.open_workbook(file_contents=data, logfile=sys.stderr, on_demand=True) as excel:
        sheet = excel.sheet_by_name('PermitsByCensusCategory')
        heading = re.fullmatch(r'City of Asheville Permits Issued by Census Category:\s*'
                               r'(\d{1,2}/\d{1,2}/\d{4}) through (\d{1,2}/\d{1,2}/\d{4})',
                               sheet.cell_value(0, 0))
        dates = tuple(datetime.strptime(value, '%m/%d/%Y').date() for value in heading.groups()) if heading else ()
        if dates != (first, last) or tuple(' '.join(str(v).split()) for v in sheet.row_values(2)) != HEADINGS:
            raise RuntimeError('Unexpected Asheville issue-date range or workbook columns')

        candidates, counts = {}, Counter()
        census = ''
        scanned = 0
        for index in range(3, sheet.nrows):
            (_, group, _, number, date_cell, street_no, direction, street, suffix, pin1, pin2,
             pin3, pin4, amount, area, work, _, status) = sheet.row_values(index)
            if group:
                census = group
            if not isinstance(number, str) or not NUMBER.fullmatch(number):
                continue
            scanned += 1
            if status or not census.startswith('101 - ') or work not in NEW_HOMES:
                continue
            if sheet.cell_type(index, 4) != xlrd.XL_CELL_DATE:
                raise RuntimeError('Asheville workbook is missing an actual issue date for a new home')
            issued = xlrd.xldate_as_datetime(date_cell, excel.datemode).date()
            if not first <= issued <= last:
                raise RuntimeError('Asheville workbook contains issuance outside the requested window')
            counts[number] += 1
            if isinstance(street_no, float) and street_no.is_integer():
                street_no = int(street_no)
            address = ' '.join(str(part).strip() for part in (street_no, direction, street, suffix) if str(part).strip())
            if not re.match(r'^\d+\w*\s+\S', address):
                continue
            pin = ''.join(str(part).strip() for part in (pin1, pin2, pin3, pin4))
            candidates[number] = {'permit': number, 'issued': issued.isoformat(), 'street': address,
                                  'work': work, 'amount': amount, 'area': area,
                                  'report_parcel': pin if re.fullmatch(r'\d{15}', pin) else ''}
        return {number: row for number, row in candidates.items() if counts[number] == 1}, scanned


def collect_asheville(get, today, days, valid_status):
    first = today - timedelta(days=days)
    result = subprocess.run(
        ['node', str(Path(__file__).with_name('asheville_report.cjs')), REPORT, first.strftime('%m/%d/%Y'),
         today.strftime('%m/%d/%Y')], capture_output=True, check=False, timeout=72,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace').splitlines()[0][:200]
                           if result.stderr else 'Asheville public census report download failed')
    candidates, scanned = read_report(result.stdout, first, today)
    rows = []
    if candidates:
        if len(candidates) > 200:
            raise RuntimeError('Asheville workbook exceeded the bounded GIS match limit')
        ids = ','.join(f"'{number}'" for number in candidates)
        options = {'outFields': FIELDS, 'returnGeometry': 'false'}
        query = LAYER + '/query'
        gis = get(query, {'f': 'json', 'where': f'record_id IN ({ids})', **options})
        if gis.get('error') or gis.get('exceededTransferLimit') or not isinstance(gis.get('features'), list):
            raise RuntimeError('Asheville city GIS did not return a complete permit match result')
        records = [feature['attributes'] for feature in gis['features']]
        matches = Counter(record['record_id'] for record in records)
        for record in records:
            number = record['record_id']
            permit = candidates.get(number)
            if not permit or matches[number] != 1 or record['record_type'] != permit['work']:
                continue
            status = (record.get('record_status') or '').strip()
            address = (record.get('address') or '').strip()
            if not valid_status(status) or address.partition(',')[0].upper() != permit['street'].upper():
                continue
            rows.append(dict(permit, status=status, address=address, description=record.get('description'),
                             applied=record.get('date_opened'),
                             record_evidence=query + '?' + urlencode({
                                 'f': 'pjson', 'where': f"record_id = '{number}'", **options,
                             }), report_url=REPORT))
    return rows, scanned, {
        'newest_raw_issue_date': max((row['issued'] for row in candidates.values()), default=None),
        'report_mode': 'City issue-date workbook matched to the current city GIS permit record',
        'report_note': f'{len(rows)} of {len(candidates)} new-home report entries matched current city GIS records.',
        'residential_report_candidates': len(candidates),
    }
