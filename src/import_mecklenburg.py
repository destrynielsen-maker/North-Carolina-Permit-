"""Import the City/County open-data CSV from disk without querying live GIS."""

import argparse
import csv
import datetime as dt
import json
from pathlib import Path
import re

from collect import OUT, ROOT, SOURCES, normalize

DOWNLOAD_URL = (
    'https://data.charlottenc.gov/api/download/v1/items/'
    '645eba06f0af44e5ac5d40ffc69d81e6/csv?layers=0'
)
DOWNLOAD_FILE = ROOT / 'sources' / 'mecklenburg-download.json'
REPORT_FILE = OUT / 'mecklenburg_download_check.json'
FIELDS = {'permitnum', 'issuedate', 'permitstat', 'permittype', 'projadd', 'bldgcost'}


def offline_import(path, published_at, today):
    source = next(source for source in SOURCES if source['id'] == 'mecklenburg')
    source = dict(source, completion='compldate')
    candidate_records = {}
    total = 0
    latest = None
    with path.open(encoding='utf-8-sig', newline='') as handle:
        data = csv.DictReader(handle)
        columns = {column.lower(): column for column in data.fieldnames or []}
        missing = FIELDS - set(columns)
        if missing:
            raise ValueError(f'Download does not match the official building permit CSV schema: {sorted(missing)}')
        for row in data:
            total += 1
            raw_date = row[columns['issuedate']] or ''
            if not re.match(r'^\d{4}[-/]\d{2}[-/]\d{2}(?:\s|T|$)', raw_date):
                continue
            issued = dt.date.fromisoformat(raw_date[:10].replace('/', '-'))
            if issued > published_at.date():
                continue
            latest = max(issued, latest or issued)
            if not 0 <= (today - issued).days <= 365:
                continue
            attrs = {column: row[original] for column, original in columns.items()
                     if column not in ('ownname', 'owncity', 'ownstate', 'ownzipcode')}
            attrs['issuedate'] = issued.isoformat()
            attrs['compldate'] = (attrs.get('compldate') or '')[:10].replace('/', '-')
            if record := normalize(attrs, source, today):
                candidate_records[record['id']] = record
    if not latest:
        raise ValueError('No usable issuance dates found in the official download')
    return list(candidate_records.values()), {
        'download_url': DOWNLOAD_URL, 'export_published_at_utc': published_at.isoformat(),
        'latest_official_issue_date': latest.isoformat(), 'scanned': total,
        'qualified': len(candidate_records),
    }


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    file = path.with_suffix('.tmp')
    file.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    file.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path, help='Official downloaded CSV on local disk')
    parser.add_argument('--published-at', required=True, help='UTC date or timestamp from official export metadata')
    args = parser.parse_args()
    published_at = dt.datetime.fromisoformat(args.published_at)
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=dt.timezone.utc)
    published_at = published_at.astimezone(dt.timezone.utc)
    now = dt.datetime.now(dt.timezone.utc)
    if published_at > now:
        parser.error('Official export timestamp is in the future')
    records, report = offline_import(args.file, published_at, now.date())
    baseline = json.loads((OUT / 'mecklenburg_snapshot.json').read_text(encoding='utf-8'))
    if DOWNLOAD_FILE.exists():
        baseline += json.loads(DOWNLOAD_FILE.read_text(encoding='utf-8'))['records']
    baseline_issued = max((row['issued_date'] for row in baseline), default='')
    report.update(checked_utc=now.isoformat(), baseline_latest_issue_date=baseline_issued)
    if report['latest_official_issue_date'] <= baseline_issued:
        report.update(state='older_than_published_snapshot',
                      detail='Official download has no issuance newer than the preserved snapshot')
    elif not records or max(row['issued_date'] for row in records) <= baseline_issued:
        report.update(state='no_newer_qualified_records',
                      detail='Download contains newer dates but no newer qualifying ground-up permits')
    else:
        report.update(state='downloaded_snapshot_ready', detail='Locally processed official download')
        write_json(DOWNLOAD_FILE, {**report, 'records': sorted(records, key=lambda row: row['id'])})
    write_json(REPORT_FILE, report)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
