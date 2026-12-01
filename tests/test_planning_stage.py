"""Keep documented certificates classified at the confirmed stage."""

from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from collect_planning import normalize_application


class CaryCertificateTests(unittest.TestCase):
    def test_older_certificate_preserves_stage_and_id(self):
        application = {
            'permitnum': '26-00000001', 'applieddate': '2026-01-08', 'coissueddate': '2026-05-20',
            'jurisdiction': 'TC', 'statuscurrentmapped': 'Occupancy',
        }
        record = normalize_application(application, date(2026, 12, 1))
        self.assertEqual(record['record_stage'], 'construction_certificate')
        self.assertEqual(record['certificate_date'], '2026-05-20')
        self.assertEqual(record['id'], 'cary-application:26-00000001')
