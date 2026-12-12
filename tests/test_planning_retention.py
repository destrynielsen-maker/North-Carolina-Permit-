"""Retain published planning IDs without asserting a new government status."""

import copy
import datetime as dt
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import collect_planning as planning


CHECKED = '2026-12-12T16:43:50+00:00'
LAST_SEEN = '2026-12-11T18:30:36+00:00'


def row(identifier, **values):
    return dict(id=identifier, jurisdiction='Cary', number=identifier,
                title='Previously published application', application_date='2025-12-11',
                record_stage='building_permit_application', source_status='In Review', **values)


class PlanningRetentionTests(unittest.TestCase):
    def test_success_updates_returned_rows_retains_absent_ids_and_deduplicates(self):
        historical = row('absent', certificate_date='2026-08-13',
                         source_record_url='https://data.carync.gov/published-evidence')
        previous = planning.saved_planning_records([row('updated'), historical],
            {'state': 'collected', 'last_success_utc': LAST_SEEN})
        latest = [dict(row('updated'), title='Superseded duplicate'),
                  dict(row('updated'), title='Actual newly returned title', source_status='Approved'), row('new')]
        before = copy.deepcopy(previous)
        result = {record['id']: record for record in planning.merge_planning_records(previous, latest, CHECKED)}
        self.assertEqual(set(result), {'updated', 'absent', 'new'})
        self.assertEqual(result['updated']['title'], 'Actual newly returned title')
        self.assertEqual(result['updated']['source_status'], 'Approved')
        self.assertEqual(result['updated']['collection_mode'], 'current_scan')
        self.assertEqual(result['updated']['last_seen_utc'], CHECKED)
        self.assertIsNone(result['updated']['first_seen_utc'])
        self.assertEqual(result['new']['first_seen_utc'], CHECKED)
        self.assertEqual(result['absent']['collection_mode'], 'historical_record')
        self.assertEqual(result['absent']['last_seen_utc'], LAST_SEEN)
        self.assertEqual(result['absent']['retained_since_utc'], CHECKED)
        for field, value in historical.items():
            self.assertEqual(result['absent'][field], value, field)
        self.assertEqual(previous, before)

    def test_repeated_absence_preserves_the_last_observation_and_first_retention_time(self):
        original = planning.saved_planning_records([row('older')],
            {'state': 'collected', 'last_success_utc': LAST_SEEN})
        retained = planning.merge_planning_records(original, [], CHECKED)
        migrated = planning.saved_planning_records(retained,
            {'state': 'collected', 'last_success_utc': '2026-12-13T17:00:00+00:00'})
        again = planning.merge_planning_records(migrated, [], '2026-12-14T17:00:00+00:00')
        self.assertEqual(again, retained)

    def test_returning_history_is_replaced_by_current_source_fields(self):
        prior = dict(row('returns'), collection_mode='historical_record',
                     first_seen_utc='2026-01-01T00:00:00+00:00', last_seen_utc=LAST_SEEN,
                     retention_reason='not_in_latest_scoped_scan', retained_since_utc=CHECKED,
                     stale_field='must disappear when the source no longer reports it')
        fresh = dict(row('returns'), source_status='Permit Finaled', certificate_date='2026-12-12')
        result, = planning.merge_planning_records([prior], [fresh], CHECKED)
        self.assertEqual(result['collection_mode'], 'current_scan')
        self.assertEqual(result['source_status'], 'Permit Finaled')
        self.assertEqual(result['certificate_date'], '2026-12-12')
        self.assertEqual(result['first_seen_utc'], prior['first_seen_utc'])
        for field in ['retention_reason', 'retained_since_utc', 'stale_field']:
            self.assertNotIn(field, result)

    def test_unknown_observation_dates_remain_unknown(self):
        historical = dict(row('unknown'), collection_mode='historical_record')
        record, = planning.saved_planning_records([historical],
            {'state': 'collected', 'last_success_utc': CHECKED})
        self.assertIsNone(record['first_seen_utc'])
        self.assertIsNone(record['last_seen_utc'])

    def test_legacy_accumulated_rows_do_not_inherit_a_source_refresh_as_their_observation(self):
        legacy = dict(row('weekly-report'), jurisdiction='Fayetteville')
        saved, = planning.saved_planning_records([legacy],
            {'state': 'retained', 'last_success_utc': LAST_SEEN, 'last_attempt_utc': CHECKED})
        self.assertIsNone(saved['last_seen_utc'])
        self.assertIsNone(saved['retained_since_utc'])
        repeated, = planning.retain_planning_records([saved], '2026-12-13T17:00:00+00:00', failed=True)
        self.assertIsNone(repeated['last_seen_utc'])
        self.assertIsNone(repeated['retained_since_utc'])
        self.assertEqual(repeated['source_status'], legacy['source_status'])

    def test_legacy_accumulated_success_does_not_claim_every_row_was_returned(self):
        legacy = dict(row('weekly-report'), jurisdiction='Fayetteville')
        saved, = planning.saved_planning_records([legacy],
            {'state': 'collected', 'last_success_utc': LAST_SEEN, 'last_attempt_utc': LAST_SEEN})
        self.assertEqual(saved['collection_mode'], 'legacy_snapshot')
        self.assertIsNone(saved['last_seen_utc'])
        self.assertIsNone(saved['retained_since_utc'])
        observed, = planning.merge_planning_records([saved], [legacy], CHECKED)
        self.assertEqual(observed['collection_mode'], 'current_scan')
        self.assertEqual(observed['last_seen_utc'], CHECKED)

    def run_refresh(self, report, *, cached=False):
        class FixedDateTime(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 12, 16, 43, 50, tzinfo=dt.timezone.utc)

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)/'planning.json'
            target.write_text(json.dumps(report))
            with patch.object(planning, 'OUT', Path(directory)), \
                    patch.object(planning.dt, 'datetime', FixedDateTime), \
                    patch.object(planning, 'collect_cary', side_effect=RuntimeError('simulated source failure')) as cary, \
                    patch.object(planning, 'collect_chatham', return_value=[]), \
                    patch.object(planning, 'collect_apex', return_value=[]), \
                    patch.object(planning, 'collect_fayetteville', return_value=[]), \
                    patch.object(planning, 'collect_wake_forest', return_value=[]), redirect_stdout(io.StringIO()):
                planning.main()
                self.assertEqual(cary.call_count, 0 if cached else 1)
            return json.loads(target.read_text())

    def test_source_failure_preserves_facts_dates_and_existing_history(self):
        current = row('current')
        historical = dict(row('historical'), collection_mode='historical_record',
                          first_seen_utc=None, last_seen_utc='2026-12-01T00:00:00+00:00',
                          retained_since_utc=LAST_SEEN, retention_reason='not_in_latest_scoped_scan')
        report = {'sources': {'Cary': {'state': 'collected', 'schema_version': 3,
                   'last_success_utc': LAST_SEEN, 'last_attempt_utc': LAST_SEEN}}, 'records': [current, historical]}
        result = self.run_refresh(report)
        records = {record['id']: record for record in result['records']}
        self.assertEqual(set(records), {'current', 'historical'})
        self.assertEqual(records['historical'], historical)
        self.assertEqual(records['current']['collection_mode'], 'retained_source_error')
        self.assertEqual(records['current']['last_seen_utc'], LAST_SEEN)
        for field, value in current.items():
            self.assertEqual(records['current'][field], value, field)
        self.assertEqual(result['sources']['Cary']['last_success_utc'], LAST_SEEN)
        self.assertEqual(result['sources']['Cary']['current_count'], 0)
        self.assertEqual(result['sources']['Cary']['retained_count'], 2)
        self.assertEqual(result['sources']['Cary']['state'], 'retained')

    def test_interval_skip_does_not_advance_record_observation_times(self):
        checked = '2026-12-12T12:00:00+00:00'
        record = dict(row('cached'), collection_mode='current_scan',
                      first_seen_utc=LAST_SEEN, last_seen_utc=checked)
        report = {'sources': {'Cary': {'state': 'collected', 'schema_version': 3,
                   'last_success_utc': checked, 'last_attempt_utc': checked}}, 'records': [record]}
        result = self.run_refresh(report, cached=True)
        self.assertEqual(result['records'], [record])
        self.assertEqual(result['sources']['Cary']['last_success_utc'], checked)
        self.assertEqual(result['sources']['Cary']['current_count'], 1)
        self.assertEqual(result['sources']['Cary']['retained_count'], 0)


if __name__ == '__main__':
    unittest.main()
