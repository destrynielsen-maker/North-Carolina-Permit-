import datetime as dt
import unittest
from unittest.mock import patch

from src import civic_access
from src.collect import SOURCES, issue_date


class GreenvilleDetailTests(unittest.TestCase):
    def test_only_matching_individual_permits_enter_the_feed(self):
        source = next(source for source in SOURCES if source['id'] == 'greenville')
        today = dt.date(2026, 12, 2)
        permit_type = 'Residential Townhome (3 or More Units)'
        work_class = 'Townhome (3 or More Units)'
        search = []
        details = {}
        for index, unit in enumerate(('E 7', 'E 8', 'E 9', 'E 10'), 1):
            guid = f'aaaaaaaa-0000-0000-0000-{index:012d}'
            number = f'BLD-RES-2026-{index:04d} '
            search.append({'CaseId': guid, 'CaseNumber': number, 'CaseType': permit_type,
                           'CaseWorkclass': work_class, 'CaseStatus': 'Issued',
                           'IssueDate': '2026-12-01T09:30:00',
                           'AddressDisplay': f'123 SAMPLE ST Unit: {unit} GREENVILLE NC'})
            if index != 4:
                details[guid] = {'PermitId': guid, 'PermitNumber': number, 'PermitType': permit_type,
                                 'WorkClassName': work_class, 'PermitStatus': 'Issued',
                                 'IssueDate': '2026-12-01T14:30:00Z', 'HoldExist': index == 2,
                                 'MainAddress': f'123 SAMPLE ST Unit/Suite: {unit if index != 3 else "F 9"}\nGREENVILLE, NC'}

        def request(_, endpoint, payload=None):
            if endpoint == '/search/criteria':
                return {}
            if payload['EntityId'] not in details:
                raise RuntimeError('detail unavailable')
            return details[payload['EntityId']]

        with (patch.object(civic_access, 'issued_search', side_effect=([], search, [])),
              patch.object(civic_access, 'request', side_effect=request),
              patch.object(civic_access, 'general_contractor', return_value='')):
            records, scanned, health = civic_access.collect_civic_access(source, today, issue_date)

        self.assertEqual(scanned, 4)
        self.assertEqual([record['permit'] for record in records], ['BLD-RES-2026-0001'])
        self.assertEqual(health['report_mode'], 'Partial Civic Access detail checks')
