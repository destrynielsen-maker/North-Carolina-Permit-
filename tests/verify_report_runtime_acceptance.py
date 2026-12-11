"""Exercise report setup and retention without contacting an issuer."""

from collections import Counter
import contextlib
from datetime import date, datetime
from importlib.metadata import version
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

import collect as nc
import holly_springs_reports as holly

WORKFLOW = '.github/workflows/permits.yml'
LEGACY = 'Prepare tools for public permit reports'
WORKBOOK = 'Prepare published workbook readers'
BROWSER = 'Prepare browser for public permit reports'
PDF = 'Prepare PDF text extraction for public permit reports'
SETUP_NAMES = (WORKBOOK, BROWSER, PDF)
FEEDS = ('all.xml', 'single-family.xml', 'multifamily.xml', 'commercial.xml', 'top.xml')
HELD_IDS = {'burlington', 'catawba', 'garner', 'henderson'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def shell_steps(text):
    steps = {}
    for block in re.split(r'(?m)^      - name: ', text)[1:]:
        name, _, body = block.partition('\n')
        if name not in (LEGACY, *SETUP_NAMES):
            continue
        step = re.search(r'(?m)^        run: (.+)$', body)
        assert step, name
        command = step[1]
        if command == '|':
            lines = []
            for line in body[step.end() + 1:].splitlines():
                if not line.startswith('          '):
                    break
                lines.append(line[10:])
            command = '\n'.join(lines)
        steps[name] = command
        assert '\n        continue-on-error: true\n' in body, name
    return steps


def shell_path(path):
    if os.name == 'nt':
        return '/' + path.drive[0].lower() + path.as_posix()[2:]
    return str(path)


def shell_case(steps, directory, *, poppler=True, chrome=True, browser_exit=0, workbook_exit=0):
    root = Path(directory).resolve()
    tools = root / 'bin'
    runner = root / 'runner'
    log = root / 'commands'
    output_env = root / 'env'
    commands = {
        'npm': 'exit 0',
        'python': f'exit {workbook_exit}',
        'sudo': 'if [[ "$2" == update ]]; then exit 0; fi\nexit 100',
    }
    if chrome:
        commands['google-chrome'] = 'exit 0'
    if poppler:
        commands['pdftotext'] = 'exit 0'
    playwright = runner / 'nc-report-tools/node_modules/.bin/playwright-core'
    for path, body in {**{tools / name: script for name, script in commands.items()},
                       playwright: f'exit {browser_exit}'}.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f'#!/bin/bash\nprintf "%s\\n" "{path.name} $*" >> "$NC_LOG"\n{body}\n',
            encoding='utf-8', newline='\n',
        )
        path.chmod(0o755)
    env = {**os.environ, 'NC_BIN': shell_path(tools), 'NC_LOG': shell_path(log),
           'RUNNER_TEMP': shell_path(runner), 'GITHUB_ENV': shell_path(output_env)}
    bash = os.environ.get('NC_ACCEPTANCE_BASH', 'bash')
    exits = []
    for command in steps.values():
        process = subprocess.run(
            [bash, '--noprofile', '--norc', '-e', '-c', 'export PATH="$NC_BIN"\n' + command],
            env=env, check=False, capture_output=True, text=True, timeout=12,
        )
        exits.append(process.returncode)
    assert log.exists(), process.stderr
    return tuple(exits), log.read_text(encoding='utf-8').splitlines(), output_env.exists()


def verify_setup(base):
    original = subprocess.check_output(['git', 'show', f'{base}:{WORKFLOW}'], cwd=ROOT,
                                       text=True, encoding='utf-8')
    candidate = (ROOT / WORKFLOW).read_text(encoding='utf-8')
    collect_step = '      - name: Collect official municipal and county sources\n'
    assert original.split(f'      - name: {LEGACY}\n', 1)[0] == candidate.split(
        f'      - name: {WORKBOOK}\n', 1)[0]
    assert original.split(collect_step, 1)[1] == candidate.split(collect_step, 1)[1]
    steps = shell_steps(candidate)
    assert tuple(steps) == SETUP_NAMES
    with TemporaryDirectory() as directory:
        exits, commands, exports_chrome = shell_case(shell_steps(original), directory, poppler=False)
        assert exits == (100,) and not exports_chrome
        assert not any(line.startswith(('python', 'google-chrome')) for line in commands)
    fixtures = (
        ('Poppler missing', (0, 0, 100), {'poppler': False}),
        ('Chromium fallback failed', (0, 91, 0), {'chrome': False, 'browser_exit': 91}),
        ('Workbook package setup failed', (92, 0, 0), {'workbook_exit': 92}),
        ('All tools available', (0, 0, 0), {}),
    )
    for name, expected, options in fixtures:
        with TemporaryDirectory() as directory:
            exits, commands, exports_chrome = shell_case(steps, directory, **options)
        assert exits == expected, (name, exits)
        assert any('playwright-core@1.62.1' in line for line in commands)
        assert any('xlrd==2.0.2 openpyxl==3.1.5' in line for line in commands)
        assert exports_chrome == options.get('chrome', True)
        if not exports_chrome:
            assert 'playwright-core install chromium' in commands
        print(f'{name}: {exits}')


def feed_items(path):
    return {item.findtext('guid'): item.findtext('pubDate')
            for item in ElementTree.parse(path).findall('./channel/item')}


def verify_holds():
    public = ROOT / 'public'
    baseline = {row['id']: row for row in read(public / 'data/permits.json')}
    current_health = read(public / 'data/sources.json')
    prior_health = {row['id']: row for row in current_health['sources']}
    held = {row['id']: row for row in nc.SOURCES if row.get('access_policy_url')}
    assert set(held) == HELD_IDS and all(not source['enabled'] for source in held.values())
    for source in held.values():
        try:
            nc.collect(dict(source, enabled=True))
        except RuntimeError as error:
            assert str(error) == nc.PUBLISHER_ACCESS_HOLD
        else:
            raise AssertionError('Publisher access policy was not enforced')
    held_records = {key for key, row in baseline.items() if row['jurisdiction'] in {
        source['name'] for source in held.values()}}
    assert held_records

    class FrozenClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(current_health['last_checked_utc'])

    replay_sources = []
    for source in nc.SOURCES:
        state = prior_health[source['id']]
        if source['id'] in held or source.get('snapshot_only'):
            replay_sources.append(source)
        elif state['state'] == 'collected':
            replay_sources.append(dict(source, check_interval_hours=2400))
        else:
            replay_sources.append(dict(source, enabled=False, reason=state['detail']))
    before_feeds = {name: feed_items(public / name) for name in FEEDS}
    with TemporaryDirectory() as directory:
        replay = Path(directory)
        out = replay / 'public/data'
        out.mkdir(parents=True)
        for name in ('permits.json', 'sources.json', 'diagnostics.json', 'record_verifications.json',
                     'mecklenburg_snapshot.json', 'mecklenburg_download_check.json'):
            shutil.copyfile(public / 'data' / name, out / name)
        mecklenburg_download = ROOT / 'sources/mecklenburg-download.json'
        if mecklenburg_download.exists():
            (replay / 'sources').mkdir()
            shutil.copyfile(mecklenburg_download, replay / 'sources/mecklenburg-download.json')
        with (patch.object(nc, 'ROOT', replay), patch.object(nc, 'OUT', out),
              patch.object(nc, 'SOURCES', replay_sources), patch.object(nc.dt, 'datetime', FrozenClock),
              patch.object(nc, 'collect', side_effect=AssertionError('Unexpected collector call')) as collection,
              contextlib.redirect_stdout(StringIO())):
            nc.main()
            first_history = read(out / 'permits.json')
            first_health = read(out / 'sources.json')
            first_feeds = {name: feed_items(out.parent / name) for name in FEEDS}
            nc.main()
            assert read(out / 'permits.json') == first_history
            assert read(out / 'sources.json') == first_health
            assert {name: feed_items(out.parent / name) for name in FEEDS} == first_feeds
            collection.assert_not_called()
    rows = {row['id']: row for row in first_history}
    assert rows.keys() == baseline.keys()
    for key, expected in baseline.items():
        for field in ('issued_date', 'first_seen_utc', 'last_seen_utc', 'source_url', 'permit_detail_url'):
            assert rows[key].get(field) == expected.get(field), field
        if key in held_records:
            assert rows[key] == expected
    refreshed = {row['id']: row for row in first_health['sources']}
    retained_counts = Counter(rows[key]['jurisdiction'] for key in held_records)
    for key, source in held.items():
        report = refreshed[key]
        assert report['state'] == 'paused - publisher access hold'
        assert report['access_policy_url'] == source['access_policy_url']
        assert report['retained_count'] == retained_counts[source['name']]
        assert report['scanned'] == 0
        assert report['qualified'] == sum(baseline[record]['collection_mode']=='current_scan' for record in held_records
                                          if baseline[record]['jurisdiction']==source['name'])
        for value in ('last_attempt_utc', 'last_success_utc', 'newest_raw_issue_date', 'newest_qualified_issue_date'):
            assert report[value] == prior_health[key].get(value)
    assert first_feeds == before_feeds
    print(f'Preserved {len(rows)} record IDs, including {len(held_records)} held records. '
          'Confirmed the four historical source timestamps and five continuing RSS GUID/date sets.')


def verify_holly():
    from openpyxl import Workbook

    assert version('openpyxl') == '3.1.5' and version('xlrd') == '2.0.2'
    month, today = date(2026, 11, 1), date(2026, 12, 11)
    number, address = 'PRSF202600001', '1 EXAMPLE WAY, HOLLY SPRINGS, NC 27540'
    data = Workbook()
    sheet = data.active
    sheet.title = 'Query Results'
    sheet.append([f'Town of Holly Springs Permits Issued {month:%B %Y}'])
    sheet.append(holly.FIELDS)
    home = [holly.APPLICATION, 'Building', holly.HOME, 'New', 'Single Family', number,
            datetime(2026, 11, 17), '1', address, 0, 320000, 'EA', 1, 'Synthetic home', 'Fixture']
    sheet.append(home)
    sheet.append(home)
    area = home.copy()
    area[2], area[11], area[12] = holly.AREA, 'SQ FT', 1800
    sheet.append(area)
    trade = home.copy()
    trade[1], trade[5] = 'Plumbing', 'PRSF202600002'
    sheet.append(trade)
    contents = BytesIO()
    data.save(contents)
    candidates, scanned, latest = holly.workbook_records(contents.getvalue(), month)
    assert set(candidates) == {number} and scanned == 4 and latest == '2026-11-17'
    assert candidates[number]['area'] == 1800
    html = (
        f'<div id="permitNumber">{number}</div><div id="applicationType">{holly.APPLICATION}</div>'
        f'<div id="workclass">New</div><div id="locations">'
        f'<a href="/Portal/Property/PropertyReview?propertyId=7">{address}</a></div>'
        f'<h4>Permit Number: {number}-BD1</h4><div id="subpermitType0">Building</div>'
        f'<div id="subpermitStatus0">Issued</div><div id="dateIssued0">11/17/2026</div>{holly.HOME}'
    )
    detail = holly.permit_detail(html, number, candidates[number], nc.issue_date, today)
    assert detail and detail['permit'] == number + '-BD1' and detail['status'] == 'Issued'
    mismatch = html.replace('11/17/2026', '11/18/2026')
    assert holly.permit_detail(mismatch, number, candidates[number], nc.issue_date, today) is None
    print('Holly Springs XLSX and individual permit evidence controls passed independently.')


def deny_network(*args, **kwargs):
    raise AssertionError('Network access is disabled for permit fixtures')


def main(base):
    verify_setup(base)
    with (patch.object(socket.socket, 'connect', deny_network),
          patch.object(socket.socket, 'connect_ex', deny_network),
          patch.object(socket, 'create_connection', deny_network),
          patch.object(socket, 'getaddrinfo', deny_network)):
        verify_holds()
        verify_holly()
        with contextlib.redirect_stdout(StringIO()):
            tests = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
            result = unittest.TextTestRunner().run(tests)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1]))
