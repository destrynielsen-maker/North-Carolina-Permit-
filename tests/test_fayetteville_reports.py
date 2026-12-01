import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from fayetteville_reports import CITY, WeeklyReportLinks, parse_report


class FayettevilleReportsTest(unittest.TestCase):
    def test_discovery_reads_published_dates_and_requires_city_csv(self):
        html = '''
        <a title="Weekly Building-Report-10-05-2026-thru-10-09-26.csv"
           href="/files/sharedassets/main/v/1/weekly-building-report-10-5-2026-thru-10-10-26.csv">Report</a>
        <a title="Weekly Building Report 10-12-26 thru 10-16-26.csv"
           href="https://example.com/files/sharedassets/report.csv">External</a>
        '''
        periods = WeeklyReportLinks(html).reports
        self.assertEqual(list(periods.values()), [(dt.date(2026, 10, 5), dt.date(2026, 10, 9))])

    def test_only_explicit_new_builds_keep_the_report_period(self):
        contents = (
            'Type,SubType,ProjectName,PemitNumber,Property,PropertyOwner,EstimatedTotal\n'
            'Single-Family Dwelling,Monolithic Slab/New Detached Single Family Home Construction,'
            'New house,BLDG -2026-01116,413 COPPERLEAF DR,Example Owner,523846.29\n'
            'Single-Family Dwelling,Crawlspace/RE-ROOF,Roof work,BLDG 2026-01122,2096 BROADMAN AVE,,25\n'
        )
        result, = parse_report(contents, CITY + '/files/sharedassets/report.csv',
                               dt.date(2026, 11, 15), dt.date(2026, 11, 21))
        self.assertEqual(result['id'], 'fayetteville-report:BLDG-2026-01116')
        self.assertEqual(result['valuation'], 523846.29)
        self.assertEqual(result['record_stage'], 'building_report_entry')
        self.assertEqual(result['report_period_end'], '2026-11-21')
        self.assertNotIn('issued_date', result)
        self.assertNotIn('property_owner', result)
