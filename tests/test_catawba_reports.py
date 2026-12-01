"""Regression checks for adjacent report rows and the single-day issue date."""

from datetime import date
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from catawba_reports import issued_rows
from smartgov_pdf import NAMESPACE


class CatawbaReportTests(unittest.TestCase):
    def test_adjacent_nonbuilding_row_cannot_supply_address_contractor_or_cost(self):
        page = ET.Element(NAMESPACE + 'page')
        heading = (
            'Catawba County, NC Residential Building Permits Issued by Date Range '
            '11/30/2026 thru 11/30/2026 Permit Type Permit Number Project Description '
            'Total Project Cost Total Square Feet'
        )
        words = [(200, heading), (38, 'Residential New Single Family Permit'), (109, 'BLDR-261130-01'),
                 (183, 'One new house'), (410, '$350,000.00'), (495, '1854'),
                 (613, '31 EXAMPLE RD, NEWTON NC 28658'), (756, 'Example Builders'),
                 (38, 'Residential Pool Permit'), (109, 'POOL-261130-02'),
                 (183, 'Build a pool'), (410, '$50,000.00'),
                 (613, '42 SAMPLE DR, CONOVER NC 28613'), (756, 'Example Pools')]
        for x, text in words:
            ET.SubElement(page, NAMESPACE + 'word', xMin=str(x)).text = text
        evidence = ET.tostring(page)

        records, scanned = issued_rows(evidence, date(2026, 11, 30))
        self.assertEqual(scanned, 1)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['address'], '31 EXAMPLE RD, NEWTON NC 28658')
        self.assertEqual(records[0]['contractor'], 'Example Builders')
        self.assertEqual(records[0]['amount'], '$350,000.00')
        with self.assertRaisesRegex(RuntimeError, 'single issuance date'):
            issued_rows(evidence, date(2026, 11, 29))
