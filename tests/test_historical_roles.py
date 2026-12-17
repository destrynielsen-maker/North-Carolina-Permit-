"""Offline checks for the December 17 reviewed agency fields."""
from collections import Counter
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('nc_role_collector', ROOT / 'src' / 'collect.py')
nc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nc)
SOURCES = {s['name']: s for s in nc.SOURCES}
ROLES = {'Raleigh': 'Contractor company (Raleigh permit)', 'Greensboro': 'Building contractor (city permit)'}


def check_reviewed_snapshot():
    """Check the exact deployment seed in PR acceptance only. Later scans may supersede prior facts."""
    permits = json.loads((ROOT / 'public/data/permits.json').read_text(encoding='utf-8'))
    reviewed = Counter()
    unresolved = Counter()
    for original in permits:
        record = dict(original)
        source = SOURCES.get(record['jurisdiction'])
        if source:
            nc.apply_historical_role(source, record)
        if record['id'] not in nc.HISTORICAL_ROLES:
            assert record == original
            if record.get('contractor') and not record.get('contractor_role'):
                unresolved[record['jurisdiction']] += 1
            continue
        city = record['jurisdiction']
        assert not original.get('contractor_role') and record['contractor_role'] == ROLES[city]
        allowed = {'contractor_role'}
        if city == 'Raleigh':
            allowed.add('source_record_url')
            assert record['source_record_url'].startswith(nc.RALEIGH_ARCHIVE + '/query?')
        assert {k for k in record if record[k] != original.get(k)} == allowed
        query = parse_qs(urlsplit(record['source_record_url']).query)
        number = record['permit_number']
        assert query['where'] == [f"permitnum = '{number}'" if city == 'Raleigh' else f'PermitNum = {number}']
        assert record['collection_mode'] == 'historical_permit' and record['score'] == 0
        replay = dict(record)
        nc.apply_historical_role(source, replay)
        assert replay == record
        reviewed[city] += 1
    assert len(nc.HISTORICAL_ROLES) == 120
    assert reviewed == {'Raleigh': 90, 'Greensboro': 30}
    assert unresolved == {'Raleigh': 4, 'New Hanover County': 29}
    print(len(permits), 'records checked. Reviewed', dict(reviewed), 'unchanged unresolved', dict(unresolved))


class HistoricalRoles(unittest.TestCase):
    def setUp(self):
        self.source = SOURCES['Raleigh']
        self.saved = dict(id='raleigh:BLDR-999999-2025', permit_number='BLDR-999999-2025',
                          jurisdiction='Raleigh', issued_date='2025-08-31', address='1 Test Street',
                          contractor='Test Company', source_url=self.source['url'], status='Complete',
                          collection_mode='historical_permit', score=0)
        fields = ('id', 'jurisdiction', 'permit_number', 'issued_date', 'address', 'contractor', 'source_url', 'status')
        encoded = json.dumps([self.saved[key] for key in fields], separators=(',', ':')).encode('ascii')
        reviews = {self.saved['id']: hashlib.sha256(encoded).hexdigest()}
        self.enterContext(patch.object(nc, 'HISTORICAL_ROLES', reviews))

    def test_no_inference_or_override(self):
        for key, value in [('id', 'raleigh:BLDR-111111-2025'), ('issued_date', '2025-09-01'),
                           ('permit_number', 'BLDR-111111-2025'), ('contractor', 'Other Company'),
                           ('contractor', ''), ('address', 'Other Site'), ('status', 'Void'),
                           ('jurisdiction', 'Greensboro'), ('contractor_role', 'Other documented role'),
                           ('collection_mode', 'current_scan'), ('collection_mode', 'retained_source_error')]:
            with self.subTest(key=key):
                original = {**self.saved, key: value}
                record = dict(original)
                nc.apply_historical_role(self.source, record)
                self.assertEqual(record, original)

    def test_repeated_success_and_failed_refresh_preserve_review(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(nc, 'OUT', pathlib.Path(tmp)), \
                patch.object(nc, 'rss') as feed, redirect_stdout(io.StringIO()):
            path = pathlib.Path(tmp) / 'permits.json'
            path.write_text(json.dumps([self.saved]), encoding='utf-8')
            # Stub a different freshly observed ID. Retained rows alone can receive a reviewed role.
            def sample(source, today, diagnostics):
                if source['id'] != 'raleigh':
                    raise OSError('unavailable')
                diagnostics['newest_raw_issue_date'] = today.isoformat()
                current = dict(self.saved, id='raleigh:BLDR-555555-2026', permit_number='BLDR-555555-2026',
                               issued_date=today.isoformat(), record_stage='issued', description='New house',
                               category='Single Family', valuation=1, verification_status='screened_official_source')
                return [current], 1

            def retained():
                return next(row for row in json.loads(path.read_text(encoding='utf-8'))
                            if row['id'] == self.saved['id'])

            with patch.object(nc, 'collect', side_effect=sample):
                nc.main()
                reviewed = retained()
                self.assertEqual(reviewed['contractor_role'], ROLES['Raleigh'])
                nc.main()
                self.assertEqual(retained(), reviewed)
            with patch.object(nc, 'collect', side_effect=OSError('unavailable')):
                nc.main()
                after = retained()
                self.assertEqual(after['collection_mode'], 'retained_source_error')
                self.assertEqual(after, dict(reviewed, collection_mode='retained_source_error'))
            for call in feed.call_args_list:
                self.assertNotIn(self.saved['id'], [r['id'] for r in call.args[1]])


if __name__ == '__main__':
    if '--review-snapshot' in sys.argv:
        check_reviewed_snapshot()
    else:
        unittest.main()
