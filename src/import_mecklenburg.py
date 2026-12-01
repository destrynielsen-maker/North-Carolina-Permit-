"""Import the City/County open-data CSV from disk without querying live GIS."""

import argparse
import csv
import datetime as dt
from email.utils import format_datetime, parsedate_to_datetime
import json
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from collect import OUT, ROOT, SOURCES, normalize

DOWNLOAD_URL = (
    'https://data.charlottenc.gov/api/download/v1/items/'
    '645eba06f0af44e5ac5d40ffc69d81e6/csv?layers=0'
)
DOWNLOAD_FILE = ROOT / 'sources' / 'mecklenburg-download.json'
REPORT_FILE = OUT / 'mecklenburg_download_check.json'
FIELDS = {'permitnum', 'issuedate', 'permitstat', 'permittype', 'projadd', 'bldgcost'}
MAX_DOWNLOAD_SIZE = 512 * 1024 * 1024
DOWNLOAD_INTERVAL = dt.timedelta(days=28)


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


def publish_import(path, published_at, now):
    records, report = offline_import(path, published_at, now.date())
    baseline = json.loads((OUT / 'mecklenburg_snapshot.json').read_text(encoding='utf-8'))
    previous_import = json.loads(DOWNLOAD_FILE.read_text(encoding='utf-8')) if DOWNLOAD_FILE.exists() else {}
    held = previous_import.get('records', [])
    baseline_issued = max((row['issued_date'] for row in baseline + held), default='')
    report.update(checked_utc=now.isoformat(), baseline_latest_issue_date=baseline_issued)
    if report['latest_official_issue_date'] <= baseline_issued:
        report.update(state='older_than_published_snapshot',
                      detail='Official download has no issuance newer than the preserved snapshot')
    elif not records or max(row['issued_date'] for row in records) <= baseline_issued:
        report.update(state='no_newer_qualified_records',
                      detail='Download contains newer dates but no newer qualifying ground-up permits')
    else:
        report.update(state='downloaded_snapshot_ready', detail='Locally processed official download')
        newest = [dict(row, snapshot_as_of_utc=published_at.isoformat()) for row in records]
        combined = {row['id']: row for row in held + newest}
        write_json(DOWNLOAD_FILE, {**report, 'records': sorted(combined.values(), key=lambda row: row['id'])})
    write_json(REPORT_FILE, report)
    print(json.dumps(report, indent=2))


def refresh_official_download(now):
    prior = json.loads(REPORT_FILE.read_text(encoding='utf-8')) if REPORT_FILE.exists() else {}
    last_checked = prior.get('checked_utc')
    interval = dt.timedelta(days=1) if prior.get('transport_status') == 'download_error' else DOWNLOAD_INTERVAL
    if last_checked and now - dt.datetime.fromisoformat(last_checked) < interval:
        print('Official Mecklenburg file check is current')
        return
    headers = {'User-Agent': 'NCConstructionIntelligence/0.3'}
    previous_publication = prior.get('export_published_at_utc')
    if previous_publication:
        headers['If-Modified-Since'] = format_datetime(dt.datetime.fromisoformat(previous_publication), usegmt=True)
    try:
        request = Request(DOWNLOAD_URL, headers=headers)
        with urlopen(request, timeout=60) as response, tempfile.TemporaryDirectory() as folder:
            final = urlsplit(response.geturl())
            if final.scheme != 'https' or final.hostname not in ('data.charlottenc.gov', 'hub.arcgis.com'):
                raise ValueError('Official CSV download redirected to an unexpected file host')
            if response.headers.get_content_type() != 'text/csv':
                raise ValueError('Official download did not return CSV')
            published = parsedate_to_datetime(response.headers.get('Last-Modified', ''))
            if published > now:
                raise ValueError('Official export publication timestamp is in the future')
            if previous_publication and published <= dt.datetime.fromisoformat(previous_publication):
                write_json(REPORT_FILE, {**prior, 'checked_utc': now.isoformat(), 'transport_status': 'not_modified'})
                return
            path = Path(folder) / 'official-download.csv'
            with path.open('wb') as target:
                for chunk in iter(lambda: response.read(1024 * 1024), b''):
                    target.write(chunk)
                    if target.tell() > MAX_DOWNLOAD_SIZE:
                        raise ValueError('Official CSV exceeds the configured download size limit')
            publish_import(path, published, now)
    except (OSError, ValueError, csv.Error) as exc:
        if isinstance(exc, HTTPError) and exc.code == 304:
            write_json(REPORT_FILE, {**prior, 'checked_utc': now.isoformat(), 'transport_status': 'not_modified'})
            return
        write_json(REPORT_FILE, {**prior, 'checked_utc': now.isoformat(), 'transport_status': 'download_error',
                                 'detail': str(exc)[:220]})
        print(f'Mecklenburg official download unavailable: {exc}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', nargs='?', type=Path, help='Official downloaded CSV on local disk')
    parser.add_argument('--published-at', help='UTC date or timestamp from official export metadata')
    parser.add_argument('--refresh-official-download', action='store_true',
                        help='Check the published CSV once per download interval')
    args = parser.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    if args.refresh_official_download:
        if args.file or args.published_at:
            parser.error('Use the download check or a local file import')
        refresh_official_download(now)
    else:
        if not args.file or not args.published_at:
            parser.error('Local import requires a CSV file and its official publication time')
        published_at = dt.datetime.fromisoformat(args.published_at)
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=dt.timezone.utc)
        published_at = published_at.astimezone(dt.timezone.utc)
        if published_at > now:
            parser.error('Official export timestamp is in the future')
        publish_import(args.file, published_at, now)


if __name__ == '__main__':
    main()
