"""North Carolina public permit collector — evidence-first, conservative discovery.

A service's schema may be confirmed from its published REST layer while its live
queries still need validation. Do not equate a screened permit with a certified lead.
"""
from __future__ import annotations

import datetime as dt
from email.utils import format_datetime
from collections import Counter
import hashlib
import json
import pathlib
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / 'public' / 'data'
MAX_PAGES = 40
DAYS_TO_KEEP = 365
RECENT_FEED_DAYS = 90
SITE_URL = "https://destrynielsen-maker.github.io/North-Carolina-Permit-/"
HISTORICAL_ROLES = json.loads((ROOT / 'reviews' / 'historical-contractor-roles.json').read_text(encoding='utf-8'))
RALEIGH_ARCHIVE = 'https://services.arcgis.com/v400IkDOw1ad7Yad/arcgis/rest/services/Building_Permits/FeatureServer/0'

CIVIC_ACCESS_FIELDS = {
    'enabled': True, 'date': 'issued', 'number': 'permit', 'status': 'status',
    'type_fields': ['type'], 'work_fields': ['work'], 'description_fields': ['description'],
    'address_fields': ['address'], 'contractor': None, 'valuation': 'amount', 'square_feet_field': 'area',
    'units': None, 'applied': 'applied', 'completion': 'completion', 'days': 30, 'freshness_days': 14,
    'check_interval_hours': 22, 'collector': 'civic_access',
    'validation': 'County Civic Access search by individual building permit issue date',
}

PUBLISHER_ACCESS_HOLD = ('Publisher policy excludes automated report and permit lookup. '
                         'Previously verified permits remain available under the normal feed limits.')

SOURCES = [
    {
        'id': 'raleigh', 'name': 'Raleigh', 'enabled': True,
        'url': 'https://services.arcgis.com/v400IkDOw1ad7Yad/arcgis/rest/services/Building_Permits_Issued_Past_180_Days/FeatureServer/0',
        'date': 'issueddate', 'number': 'permitnum', 'status': 'statuscurrent',
        'type_fields': ['permittypemapped', 'permitclassmapped', 'permitclass', 'permittype', 'censuslanduse', 'occupancyclass'],
        'work_fields': ['workclassmapped', 'workclass'],
        'description_fields': ['proposedworkdescription', 'description', 'perm_comments', 'proposeduse'],
        'contractor': 'contractorcompanyname', 'valuation': 'estprojectcost',
        'address_fields': ['originaladdress1', 'originalcity', 'originalstate'],
        'units': 'housingunitstotal', 'days': 180, 'freshness_days': 14,
        'applied': 'applieddate', 'completion': 'coissueddate',
        'contractor_role': 'Contractor company (Raleigh permit)',
        'validation': 'City of Raleigh issued-building permit layer',
    },
    {
        'id': 'new_hanover', 'name': 'New Hanover County', 'enabled': True,
        'url': 'https://gisport.nhcgov.com/server/rest/services/Thematic/BuildingPermits/FeatureServer/0',
        'date': 'ISSUE_DATE', 'number': 'PERMIT_NUMBER', 'status': 'PERMIT_STATUS',
        'type_fields': ['PERMIT_TYPE'], 'work_fields': ['WORK_CLASS'],
        'description_fields': ['DESCRIPTION', 'PROJECT'], 'contractor': 'GENERAL_CONTRACTOR',
        'valuation': 'VALUATION', 'address_fields': ['NUMBER', 'SUBNUM', 'STREET', 'TYPE', 'DIR', 'UNIT', 'CITY', 'STATE', 'ZIPCODE'],
        'units': None, 'days': 365, 'freshness_days': 45,
        'applied': 'APPLICATION_DATE', 'inspection': 'LAST_INSPECTION_DATE', 'completion': 'FINALED_DATE',
        'contractor_role': 'General contractor (county permit)',
        'validation': 'New Hanover County building permit layer; monthly refresh',
    },
    {
        'id': 'mecklenburg', 'name': 'Mecklenburg County / Charlotte', 'enabled': False, 'snapshot_only': True,
        'snapshot_as_of_utc': '2026-11-12T22:34:56.402783+00:00',
        'url': 'https://meckgis.mecklenburgcountync.gov/server/rest/services/BuildingPermits/FeatureServer/0',
        'date': 'issuedate', 'number': 'permitnum', 'status': 'permitstat',
        'type_fields': ['permittype', 'typeofbldg', 'occupancy', 'usdcdesc'],
        'work_fields': ['worktype', 'constrtype'],
        'description_fields': ['permitdesc', 'projdesc', 'workdesc'],
        'contractor': None, 'valuation': 'bldgcost', 'address_fields': ['projadd'],
        'units': 'numunits', 'days': 365,
        'reason': 'Historic downloaded/published GIS snapshot only; commercial continuous API use is prohibited by Mecklenburg County reuse policy. Use approved open-data downloads and host our own copy.',
        'validation': 'historic snapshot from the last pre-pause government GIS scan; not refreshed; builder not provided',
    },
    {
        'id': 'greensboro', 'name': 'Greensboro', 'enabled': True,
        'url': 'https://gis.greensboro-nc.gov/arcgis/rest/services/EngineeringInspections/BuildingPermits_MS/MapServer/6',
        'date': 'IssuedDate', 'number': 'PermitNum', 'status': 'StatusCurrent',
        'type_fields': ['ApplicationType', 'OccupancyDesc'],
        'work_fields': ['ApplicationType'],
        'description_fields': ['Description'], 'contractor': 'Contractor',
        'valuation': 'TotalCost', 'address_fields': ['FullAddress', 'City', 'State'],
        'units': 'NumUnits', 'days': 365, 'freshness_days': 14,
        'completion': 'FinalCODate', 'contractor_role': 'Building contractor (city permit)',
        'validation': 'City of Greensboro building permit layer',
    },
    {
        'id': 'durham', 'name': 'Durham City and County', 'enabled': True,
        'url': 'https://webgis.durhamnc.gov/server/rest/services/PublicServices/Inspections/MapServer/12',
        'date': 'ISSUE_DATE', 'number': 'PermitNum', 'status': 'PmtStatus',
        'type_fields': ['Occupancy', 'BLD_Type'], 'work_fields': ['BLDB_ACTIVITY_1'],
        'description_fields': ['DESCRIPTION'], 'contractor': 'report_contractor',
        'valuation': 'BLD_Cost', 'address_fields': ['report_address'],
        'units': 'DWELLING_UNITS', 'square_feet_field': 'SQFT_FLOOR',
        'completion': 'CO_SIGNOFF_DATE', 'contractor_role': 'Contractor (Durham issued-building report)',
        'days': 120, 'freshness_days': 62, 'check_interval_hours': 22, 'report_source': True,
        'collector': 'durham_reports', 'report_issue_status': 'Issued in monthly report',
        'validation': 'Monthly City-County issued-building reports matched by permit and issue date to Durham GIS',
    },
    {
        'id': 'fayetteville', 'name': 'Fayetteville', 'enabled': False,
        'url': 'https://www.fayettevillenc.gov/City-Departments/Development-Services/Permitting-Inspections',
        'reason': 'The planning view includes official weekly building reports. Individual issuance dates remain unavailable.',
    },
    {
        'id': 'brunswick', 'name': 'Brunswick County', 'enabled': True,
        'url': 'https://services1.arcgis.com/W6gamXPYQeLXrdAd/arcgis/rest/services/Permit_Locations/FeatureServer/0',
        'date': 'DateIssued', 'text_issue_date': True, 'number': 'PermitNumber', 'status': 'PermitStatus',
        'type_fields': ['ProjectType', 'PermitType'], 'work_fields': ['ProjectCategory'],
        'description_fields': ['Description'], 'contractor': None,
        'valuation': 'EstimatedRetailValue', 'address_fields': ['ParcelAddress'],
        'units': None, 'days': 120, 'freshness_days': 22, 'check_interval_hours': 22,
        'filter': ("Jurisdiction = 'BRUNSWICK COUNTY' AND PemitProjectStatus = 'Current' "
                   "AND PermitStatus = 'Active' AND ProjectType = 'Residential' "
                   "AND PermitType IN ('NEW HOME','TOWNHOME','RESIDENTIAL MODULAR')"),
        'qualified_release_basis': 'county_issued_residential',
        'validation': 'County-issued residential new construction screened from official active permit data; GC unavailable',
    },
    {
        'id': 'wake', 'name': 'Wake County', 'enabled': True,
        'url': 'https://services1.arcgis.com/a7CWfuGP5ZnLYE7I/arcgis/rest/services/BuildingPermits/FeatureServer/0',
        'date': 'ISSUE_DATE', 'number': 'PERMIT_NUMBER', 'status': 'PERMIT_STATUS',
        'type_fields': ['PERMIT_TYPE'], 'work_fields': ['WORK_CLASS'],
        'description_fields': ['DESCRIPTION'], 'contractor': None,
        'valuation': 'VALUATION', 'address_fields': ['MAILING_ADDRESS', 'MAILING_CITY', 'MAILING_STATE', 'MAILING_POSTAL_CODE'],
        'applied': 'APPLICATION_DATE', 'completion': 'FINALED_DATE', 'square_feet_field': 'SQUARE_FEET',
        'units': None, 'days': 120, 'freshness_days': 14, 'check_interval_hours': 22,
        'filter': ("DISTRICT = 'Wake County' AND PERMIT_TYPE = 'Residential Building' "
                   "AND WORK_CLASS = 'New One- and Two-Family Dwelling'"),
        'qualified_release_basis': 'county_district_new_dwelling',
        'validation': 'County district new dwellings from the current Wake open-data catalog; contract municipalities excluded',
    },
    {
        'id': 'johnston', 'name': 'Johnston County', 'enabled': True,
        'url': 'https://www.johnstonnc.gov/insp/Worktypelookup.cfm',
        'date': 'issued', 'number': 'permit', 'status': 'status',
        'type_fields': ['work'], 'work_fields': ['construction_type'],
        'description_fields': ['work'], 'contractor': None,
        'valuation': 'amount', 'address_fields': ['address'],
        'units': None, 'square_feet_field': 'area', 'completion': 'completion',
        'days': 75, 'freshness_days': 30, 'check_interval_hours': 22,
        'report_source': True, 'collector': 'johnston_reports',
        'report_issue_status': 'Issued in county date report',
        'validation': 'Official issued-by-work-type exports with bounded detail checks; GC role unavailable',
    },
    {
        'id': 'high_point', 'name': 'High Point', 'enabled': True,
        'url': 'https://gisentapp01.highpointnc.gov/server/rest/services/Accela2GIS/MapServer/3',
        'date': 'Permit_Issued_Date', 'number': 'RECNO', 'status': 'Record_Status',
        'type_fields': ['Record_Type', 'Occupancy_Classification'],
        'work_fields': ['Type_of_Work'], 'description_fields': ['Project_Name'],
        'contractor': None, 'valuation': 'Job_Value', 'address_fields': ['Project_Address'],
        'units': 'New_Dwelling_Units', 'square_feet_field': 'New_Construction_Area',
        'applied': 'Open_Date', 'completion': 'CO_CC_Issued_Date',
        'days': 180, 'freshness_days': 21, 'check_interval_hours': 22,
        'filter': ("Record_Type IN ('Residential Construction Permit','Commercial Construction Permit') "
                   "AND Type_of_Work = 'New Structure'"),
        'validation': 'City Accela construction permits with explicit new-structure work and an issue date',
    },
    {
        'id': 'harnett', 'name': 'Harnett County', 'enabled': True,
        'url': 'https://gis.harnett.org/arcgis/rest/services/Planning/Permits/MapServer/0',
        'date': 'Issued_Date', 'number': 'PERMIT_NO', 'status': 'STATUS',
        'type_fields': ['PermitType'], 'work_fields': ['PermitSubType'],
        'description_fields': ['DESCRIPTION'], 'contractor': 'CONTRACTOR_NAME',
        'valuation': 'JOBVALUE2', 'address_fields': ['FullAddress'], 'units': 'NO_UNITS',
        'square_feet_field': 'SQFT', 'applied': 'Applied_Date', 'completion': 'Finaled_Date',
        'contractor_role': 'Contractor (county permit field)',
        'days': 120, 'freshness_days': 14, 'check_interval_hours': 22,
        'filter': ("STATUS IN ('ISSUED','FINALED') AND "
                   "(PermitType = 'SINGLE FAMILY DWELLING' OR "
                   "(PermitType = 'BUILDING RESIDENTIAL' AND PermitSubType = 'TOWNHOUSE'))"),
        'validation': 'County-issued single-family and townhouse permits; county-reported contractor role',
    },
    {
        'id': 'leland', 'name': 'Leland', 'enabled': True,
        'url': 'https://evolve-public.infovisionsoftware.com/leland/',
        'date': 'issued', 'number': 'permit', 'status': 'status',
        'type_fields': ['work'], 'work_fields': [], 'description_fields': ['description'],
        'contractor': 'contractor', 'contractor_role': 'General contractor (town permit contact role)',
        'valuation': 'amount', 'address_fields': ['address'], 'inspection': 'inspection',
        'units': None, 'days': 45, 'freshness_days': 14, 'check_interval_hours': 22,
        'collector': 'evolve_reports', 'evolve_permit_number': r'\d{8}',
        'evolve_new_homes': ('101 - New Single Family Dwelling', '102 - Townhouse'),
        'validation': 'Town-issued residential permits matched to numbered permit details and status',
    },
    {
        'id': 'union_county', 'name': 'Union County', 'enabled': True,
        'url': 'https://ucinspect.unioncountync.gov/evolvepublic/',
        'date': 'issued', 'number': 'permit', 'status': 'status',
        'type_fields': ['work'], 'work_fields': [], 'description_fields': ['description'],
        'contractor': 'contractor', 'contractor_role': 'General contractor (county permit contact role)',
        'valuation': 'amount', 'address_fields': ['address'], 'inspection': 'inspection',
        'units': None, 'days': 30, 'freshness_days': 14, 'check_interval_hours': 22,
        'collector': 'evolve_reports', 'evolve_permit_number': r'\d{9}',
        'evolve_new_homes': ('500 - New Single Family',), 'report_source': True,
        'report_issue_status': 'Issued in county permit index',
        'validation': 'County Evolve new-home records matched by permit number, work code and issue date',
    },
    {
        'id': 'asheville', 'name': 'Asheville', 'enabled': True,
        'url': 'https://gis.ashevillenc.gov/server/rest/services/Permits/AccelaPermitsView/MapServer/2',
        'date': 'issued', 'number': 'permit', 'status': 'status',
        'type_fields': ['work'], 'work_fields': [], 'description_fields': ['description'],
        'contractor': None, 'valuation': 'amount', 'address_fields': ['address'], 'applied': 'applied',
        'units': None, 'square_feet_field': 'area', 'days': 21, 'freshness_days': 14,
        'check_interval_hours': 22, 'collector': 'asheville_reports',
        'validation': 'City-issued new homes and individual townhomes matched to current city GIS records',
    },
    {
        'id': 'burlington', 'name': 'Burlington', 'enabled': False,
        'url': 'https://ci-burlington-nc.smartgovcommunity.com/Public/ReportsView',
        'access_policy_url': 'https://ci-burlington-nc.smartgovcommunity.com/robots.txt',
        'date': 'issued', 'number': 'permit', 'status': 'status',
        'type_fields': ['work'], 'work_fields': ['work'], 'description_fields': ['description'],
        'contractor': 'contractor', 'contractor_role': 'Primary contractor (city permit report)',
        'valuation': 'amount', 'address_fields': ['address'], 'units': None,
        'days': 30, 'freshness_days': 14, 'check_interval_hours': 22,
        'report_source': True, 'collector': 'burlington_reports',
        'report_issue_status': 'Issued in city residential permit report',
        'validation': 'City-issued residential permits with explicit new dwelling scope and issue date',
    },
    {
        'id': 'catawba', 'name': 'Catawba County / Hickory', 'enabled': False,
        'url': 'https://co-catawba-nc.smartgovcommunity.com/Public/ReportsView',
        'access_policy_url': 'https://co-catawba-nc.smartgovcommunity.com/robots.txt',
        'date': 'issued', 'number': 'permit', 'status': 'status',
        'type_fields': ['work'], 'work_fields': ['work'], 'description_fields': ['description'],
        'contractor': 'contractor', 'contractor_role': 'Primary contractor (county permit report)',
        'valuation': 'amount', 'address_fields': ['address'], 'units': None,
        'square_feet_field': 'area', 'days': 5, 'freshness_days': 14, 'check_interval_hours': 22,
        'report_source': True, 'collector': 'catawba_reports',
        'report_issue_status': 'Issued in county residential permit report',
        'validation': 'County single-family permits from reports restricted to a single issue date',
    },
    {
        'id': 'garner', 'name': 'Garner', 'enabled': False,
        'url': 'https://twn-garner-nc.smartgovcommunity.com/Public/ReportsView',
        'access_policy_url': 'https://twn-garner-nc.smartgovcommunity.com/robots.txt',
        'date': 'issued', 'number': 'permit', 'status': 'status',
        'type_fields': ['type'], 'work_fields': ['work'], 'description_fields': ['description'],
        'contractor': 'contractor', 'contractor_role': 'Primary contractor (town permit detail)',
        'valuation': None, 'address_fields': ['address'], 'units': None, 'square_feet_field': 'area',
        'applied': 'applied', 'inspection': 'inspection', 'days': 30, 'freshness_days': 14, 'check_interval_hours': 22,
        'collector': 'garner_reports',
        'validation': 'Town issued-permit entries matched to exact records with explicit new single-family structures',
    },
    {
        'id': 'henderson', 'name': 'Henderson County', 'enabled': False,
        'url': 'https://co-henderson-nc.smartgovcommunity.com/Public/ReportsView',
        'access_policy_url': 'https://co-henderson-nc.smartgovcommunity.com/robots.txt',
        'date': 'issued', 'number': 'permit', 'status': 'status',
        'type_fields': ['type'], 'work_fields': ['work'], 'description_fields': ['description'],
        'contractor': 'contractor', 'contractor_role': 'Primary contractor (county permit detail)',
        'valuation': 'amount', 'address_fields': ['address'], 'square_feet_field': 'area', 'units': None,
        'applied': 'applied', 'inspection': 'inspection', 'days': 14, 'freshness_days': 14,
        'check_interval_hours': 22, 'collector': 'henderson_reports',
        'validation': 'County-issued single-family homes matched to numbered permits with explicit issue dates',
    },
    {
        'id': 'onslow', 'name': 'Onslow County', 'enabled': True,
        'url': 'https://www.onslowcountync.gov/1222/Statistical-Information',
        'date': 'issued', 'number': 'permit', 'status': 'status', 'type_fields': ['work'],
        'work_fields': ['work'], 'description_fields': ['description'], 'address_fields': ['address'],
        'contractor': 'contractor', 'contractor_role': 'General contractor (county contractor report)',
        'valuation': 'amount', 'square_feet_field': 'area', 'units': None,
        'applied': 'applied', 'inspection': 'inspection', 'completion': 'completion',
        'days': 14, 'freshness_days': 14, 'check_interval_hours': 22, 'collector': 'onslow_reports',
        'validation': 'County district new single-family and townhome permits matched across weekly issuance and contractor reports',
    },
    {
        'id': 'rowan', 'name': 'Rowan County', 'enabled': True,
        'url': 'https://gis.rowancountync.gov/arcgis/rest/services/Public/Building_Permits/MapServer/6',
        'date': 'issued', 'number': 'permit', 'status': 'status', 'type_fields': ['work'],
        'work_fields': [], 'description_fields': ['work'], 'address_fields': ['address'],
        'contractor': None, 'valuation': 'amount', 'square_feet_field': 'area', 'units': None,
        'applied': 'applied', 'completion': 'completion', 'days': 40, 'freshness_days': 35,
        'check_interval_hours': 22, 'collector': 'rowan_reports',
        'validation': 'County-issued new residential buildings matched to the monthly issue report and current GIS status',
    },
    {
        'id': 'holly_springs', 'name': 'Holly Springs', 'enabled': True,
        'url': 'https://www.hollyspringsnc.gov/760/Monthly-Reporting',
        'date': 'issued', 'number': 'permit', 'status': 'status', 'type_fields': ['work'],
        'work_fields': [], 'description_fields': ['description'], 'address_fields': ['address'],
        'contractor': None, 'valuation': 'amount', 'square_feet_field': 'area', 'units': 'units',
        'applied': 'applied', 'inspection': 'inspection', 'days': 45, 'freshness_days': 45,
        'check_interval_hours': 22, 'collector': 'holly_springs_reports',
        'validation': 'Town-issued new homes matched to the workbook and individual building permits',
    },
    {
        'id': 'alamance', 'name': 'Alamance County', 'enabled': True,
        'url': 'https://apps.alamance-nc.com/arcgis/rest/services/BuildingInspections/InspectionPermits/FeatureServer/0',
        'date': 'Date_Issued', 'number': 'FullPermitNumber', 'status': 'Status_1',
        'type_fields': ['Type'], 'work_fields': [], 'description_fields': ['Description'],
        'address_fields': ['FullAddress'], 'contractor': None, 'valuation': 'Construction_Cost',
        'square_feet_field': 'Total_SQ_Feet', 'units': None, 'days': 120, 'freshness_days': 14,
        'check_interval_hours': 22,
        'filter': "Type = 'RESIDENTIAL PERMIT' AND Trade = 'RB' AND Status_1 IN ('ACTIVE','CLOSED')",
        'validation': 'County-issued residential permits with explicit new-home scope and issue dates',
    },
    {
        **CIVIC_ACCESS_FIELDS,
        'id': 'guilford_county', 'name': 'Guilford County',
        'url': 'https://citizenaccess.guilfordcountync.gov/energov_prod/selfservice/GuilfordCountyNC_Prod#/search',
        'civic_portal': 'https://citizenaccess.guilfordcountync.gov/energov_prod/selfservice',
        'civic_tenant': 'GuilfordCountyNC_Prod',
        'excluded_civic_districts': ('GREENSBORO', 'HIGH POINT', 'CITY OF GREENSBORO', 'CITY OF HIGH POINT'),
    },
    {
        **CIVIC_ACCESS_FIELDS,
        'id': 'pitt_county', 'name': 'Pitt County',
        'url': 'https://pittcountync-energovweb.tylerhost.net/apps/selfservice#/search',
        'civic_tenant': 'PittCountyNCProd', 'civic_tenant_url': 'Home',
        'civic_builder_role': 'Licensed General Contractor',
        'contractor': 'contractor', 'contractor_role': 'General contractor listed on county permit',
        'excluded_civic_districts': ('GREENVILLE', 'CITY OF GREENVILLE'),
    },
    {
        **CIVIC_ACCESS_FIELDS,
        'id': 'pender_county', 'name': 'Pender County',
        'url': 'https://eplselfservice.pendercountync.gov/energovprod/selfservice#/search',
        'civic_tenant': 'PenderCountyNCprod',
        'civic_builder_role': 'General Contractor',
        'contractor': 'contractor', 'contractor_role': 'General contractor listed on county permit',
    },
    {
        **CIVIC_ACCESS_FIELDS,
        'id': 'greenville', 'name': 'Greenville',
        'url': 'https://cityofgreenvillenc-energovweb.tylerhost.net/apps/selfservice#/search',
        'civic_tenant': 'GreenvilleNCPROD', 'civic_builder_role': 'General Contractor',
        'civic_require_detail': True, 'civic_detail_limit': 32,
        'contractor': 'contractor', 'contractor_role': 'General contractor listed on city permit',
        'validation': 'City Civic Access issue-date search confirmed against individual permit details',
    },
    {
        'id': 'gaston_county', 'name': 'Gaston County / Gastonia', 'enabled': False,
        'url': 'https://selfservice.gastongov.com/energov_prod/selfservice#/search',
        'reason': 'The county lookup has not returned usable date-filtered results. The published permit dataset ends in December 2025.',
    },
    {
        'id': 'cabarrus', 'name': 'Cabarrus County / Concord', 'enabled': False,
        'url': 'https://apps.cabarruscounty.us/CAR/ViewReport.aspx?WhichReport=CensusDodge',
        'reason': 'The county report shows totals by construction type. The individual permit portal is inaccessible from the collector.',
    },
]

BLOCKED = re.compile(
    r'\b(remodel\w*|renovat\w*|addition\w*|alteration\w*|repair\w*|replacement\w*|'
    r'reroof\w*|re-roof\w*|roofing|solar|electrical|plumbing|mechanical|hvac|'
    r'demolition|demolish|signage|sign permit|deck|pool|accessory|adu|'
    r'tenant improvement|tenant finish|tenant upfit|upfit|interior finish|retaining wall|temporary tent|'
    r'change of use|relocation|existing building|trade permit|fire alarm|'
    r'gas piping|changeout|change-out|cell tower)\b', re.I
)
NEW_BUILD = re.compile(
    r'\b(new construction|new building|new residential|new single[ -]?family|'
    r'new dwelling|new home|new residence|new sfr|new commercial|new bldg|'
    r'new multi[ -]?family|new apartment|new townhouse|new townhome|'
    r'ground.?up|construct(?:ion|ing)? (?:a |an )?new|new house|new structure)\b', re.I
)
ATTACHED = re.compile(r'\b(townhome\w*|townhouse\w*|single[ -]family attached)\b', re.I)
MULTI = re.compile(r'\b(multi[ -]?family|apartment\w*|duplex|triplex|quadplex|fourplex|(?:two|three|four|five)(?: or more)? family building|condominium\w*)\b', re.I)
COMMERCIAL = re.compile(r'\b(commercial|industrial|warehouse|office|retail|restaurant|hotel|school|educational|mercantile|mixed[ -]?use|business|factory)\b', re.I)
SINGLE = re.compile(r'\b(single[ -]?family|sfr|(?<!non-)(?<!non )residen\w*|dwelling|house|home|detached)\b', re.I)
COMPLETED = re.compile(
    r'^(?:completed?|finaled|finalized|closed - certificate issued|co issued|certificate (?:of (?:occupancy|compliance)(?: \([A-Z]+\))? )?issued)$',
    re.I,
)
FINAL_INSPECTION = re.compile(r'^final inspection made$', re.I)
CONDITIONAL_CO = re.compile(r'^(?:cond\. co issued|temporary co issued)$', re.I)
CLOSED = re.compile(r'^(?:closed|inactive)$', re.I)
BAD_STATUS = re.compile(r'\b(void\w*|cancel\w*|withdraw\w*|denied|rejected|expired|revoked|pending|applied|awaiting payment|not issued|under review|in review|incomplete|on hold|stop work(?: order)?)\b', re.I)


def value(a, key):
    if not key:
        return None
    if key in a:
        return a[key]
    return next((v for k, v in a.items() if k.lower() == key.lower()), None)


def parts(a, keys):
    return ' '.join(str(value(a, k)).strip() for k in keys if value(a, k) not in (None, ''))


def issue_date(v):
    if isinstance(v, (int, float)):
        try:
            return dt.datetime.fromtimestamp(v / 1000 if abs(v) > 1e11 else v, dt.timezone.utc).date()
        except (ValueError, OverflowError, OSError):
            return None
    if not v:
        return None
    s = str(v).strip()
    for fmt in ('%Y-%m-%d', '%m/%d/%Y', '%Y-%m-%dT%H:%M:%S'):
        try:
            if fmt == '%Y-%m-%d':
                return dt.date.fromisoformat(s[:10])
            if fmt == '%Y-%m-%dT%H:%M:%S':
                return dt.datetime.strptime(s[:19], fmt).date()
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def category(a, source):
    typ = parts(a, source['type_fields'])
    work = parts(a, source['work_fields'])
    desc = parts(a, source['description_fields'])
    if source.get('collector') == 'evolve_reports':
        return 'Single Family' if typ in source['evolve_new_homes'] else None
    if source['id'] == 'catawba':
        return 'Single Family' if typ == 'Residential New Single Family Permit' else None
    if source['id'] in ('garner', 'henderson'):
        return 'Single Family' if work == 'New single-family dwelling' else None
    if source['id'] == 'asheville':
        return 'Single Family' if typ in ('Res: New SFD', 'Res: Townhome') else None
    if source['id'] == 'onslow':
        return 'Single Family' if work in ('Residential Single Family Dwelling', 'Residential Townhome') else None
    if source['id'] == 'rowan':
        return 'Residential' if typ == 'New residential building' else None
    if source['id'] == 'holly_springs':
        return 'Single Family' if typ in ('New single-family dwelling', 'New townhome') else None
    if source['id'] == 'alamance':
        home = re.match(r'^(?:(?:[1-3]|ONE|TWO|THREE)\s+(?:STORY|STRY)\s+)?'
                        r'NEW\s+(?:SFR|SINGLE[- ]FAMILY|TH|TOWNHOME|TOWNHOUSE)\b', desc, re.I)
        if (typ == 'RESIDENTIAL PERMIT' and a.get('Trade') == 'RB' and a.get('Status_1') in ('ACTIVE', 'CLOSED')
                and home and not BLOCKED.search(desc) and re.match(r'^\d+\s+\S', parts(a, ['FullAddress']))):
            return 'Single Family'
        return None
    if source.get('collector') == 'civic_access':
        from civic_access import PERMIT_TYPES
        expected = PERMIT_TYPES[source['id']].get(typ)
        return expected[3] if expected and work == expected[2] else None
    if source['id'] == 'wake':
        # The application description template repeats unchecked scope fields.
        desc = re.sub(r'\b(?:ADU:\s*No|No Deck)\b', '', desc, flags=re.I)
    all_text = ' '.join((typ, work, desc))
    if BLOCKED.search(' '.join((typ, work))) or BLOCKED.search(desc):
        return None
    if source['id'] == 'burlington':
        return a.get('kind')
    if source['id'] == 'harnett':
        if not parts(a, ['FullAddress']) or parts(a, ['STATUS']) not in ('ISSUED', 'FINALED'):
            return None
        if typ == 'SINGLE FAMILY DWELLING' and work in ('SFD MONO', 'SFD CRAWL', 'SFD STEM WALL', 'SFD BASEMENT'):
            return 'Single Family'
        if typ == 'BUILDING RESIDENTIAL' and work == 'TOWNHOUSE':
            units = optional_number(value(a, source['units']))
            return 'Multifamily' if units and units > 1 else 'Single Family'
        return None
    if not (NEW_BUILD.search(all_text) or re.search(r'\bnew\b', work, re.I)):
        return None
    if source['id'] == 'high_point':
        if not a.get('Project_Address') or re.search(r'\b(?:footings?|foundation permit|cell dialer)\b', desc, re.I):
            return None
        use_code = str(value(a, 'Type_of_Building') or '').strip()
        units = optional_number(value(a, 'New_Dwelling_Units'))
        if use_code in ('103', '104', '105') or (units and units > 1):
            return 'Multifamily'
        if 'Residential Construction Permit' in typ:
            return 'Single Family' if use_code in ('101', '102') or units == 1 else None
        return 'Commercial' if 'Commercial Construction Permit' in typ else None
    if MULTI.search(all_text):
        return 'Multifamily' if a.get('report_kind') != 'Non-Residential' else None
    if ATTACHED.search(all_text):
        units = optional_number(value(a, source.get('units')))
        if a.get('report_kind') == 'Non-Residential':
            return None
        return 'Multifamily' if units and units > 1 else 'Single Family'
    if COMMERCIAL.search(all_text) or (
        source['id'] == 'durham'
        and re.search(r'\b(?:storage|assembly|institutional)\b', value(a, 'Occupancy') or '', re.I)
    ):
        return 'Commercial' if a.get('report_kind') != 'Residential' else None
    if SINGLE.search(all_text) and a.get('report_kind') != 'Non-Residential':
        return 'Single Family'
    return None


def builder_key(name):
    """Conservative contractor key: casing, punctuation and license decorations only.

    Keep legal-entity and trading-as details so different companies are not
    silently merged. Do not use fuzzy matching or drop GROUP/CORP words.
    """
    name = str(name or '').strip().upper()
    name = re.sub(r'\s*\(LIC\s*#?\s*\d+\)|\s*\(B\)', ' ', name)
    return re.sub(r'\s+', ' ', re.sub(r'[^A-Z0-9]+', ' ', name)).strip()


def cross_source_number_collisions(permits):
    """Audit only; never merge records automatically from different agencies.

    Same permit number in two feeds does not prove the same issuance. Return
    aggregated pair counts and no permit addresses or owner details.
    """
    from itertools import combinations
    by_number = {}
    for p in permits:
        number = str(p.get('permit_number') or '').strip().upper()
        if number:
            by_number.setdefault(number, []).append(p)
    tally = Counter()
    for records in by_number.values():
        for a, b in combinations(records, 2):
            names = sorted((str(a.get('jurisdiction', '')), str(b.get('jurisdiction', ''))))
            if not names[0] or names[0] == names[1]:
                continue
            key = ' | '.join(names)
            tally[(key, 'same_number')] += 1
            if a.get('issued_date') == b.get('issued_date'):
                tally[(key, 'same_number_and_issued_date')] += 1
    summary = {}
    for (pair, typ), count in tally.items():
        summary.setdefault(pair, {})[typ] = count
    return [{'jurisdictions': pair, 'same_number': v.get('same_number', 0),
             'same_number_and_issued_date': v.get('same_number_and_issued_date', 0)}
            for pair, v in sorted(summary.items())]


def build_builder_rankings(permits, today=None):
    """Rank screened permit counts, not unique construction projects or verified leads."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    groups = {}
    for p in permits:
        name = str(p.get('contractor') or '').strip()
        key = builder_key(name)
        issued = issue_date(p.get('issued_date'))
        if not key or not issued or not (0 <= (today - issued).days <= DAYS_TO_KEEP):
            continue
        b = groups.setdefault(key, {'builder': name, 'aliases': set(),
                                    'permit_count': 0, 'valuation': 0.0, 'valued_permits': 0,
                                    'jurisdictions': set(), 'categories': Counter(),
                                    'last_issued_date': '',
                                    'issued_last_30_days': 0,
                                    'issued_last_90_days': 0})
        b['aliases'].add(name)
        b['permit_count'] += 1
        if amount := optional_number(p.get('valuation')):
            b['valuation'] += amount
            b['valued_permits'] += 1
        b['jurisdictions'].add(p.get('jurisdiction', ''))
        b['categories'][p.get('category', 'Unclassified')] += 1
        b['last_issued_date'] = max(b['last_issued_date'], issued.isoformat())
        age = (today - issued).days
        b['issued_last_30_days'] += int(age <= 30)
        b['issued_last_90_days'] += int(age <= 90)
    rows = []
    for b in groups.values():
        aliases = sorted(b['aliases'], key=lambda a: (a.casefold(), a))
        rows.append({**b, 'builder': aliases[0], 'aliases': aliases,
                     'jurisdictions': sorted(b['jurisdictions']),
                     'categories': dict(sorted(b['categories'].items())),
                     'valuation': round(b['valuation'], 2),
                     'average_valuation': (round(b['valuation'] / b['valued_permits'], 2)
                                           if b['valued_permits'] else None)})
    rows.sort(key=lambda b: (-b['issued_last_90_days'], -b['issued_last_30_days'],
                             -b['permit_count'], b['builder'].casefold()))
    return [dict(b, rank=i+1) for i,b in enumerate(rows)]


def manual_qa_samples(permits, sources, failed=(), per_source=6):
    """Build a deterministic permit-level manual-review queue (never auto-verified)."""
    enabled = {s['name']: s for s in sources if s['enabled']}
    grouped = {}
    for p in permits:
        if p.get('jurisdiction') in enabled:
            grouped.setdefault(p['jurisdiction'], []).append(p)
    queue = []
    for name in sorted(grouped):
        source = enabled[name]
        ranked = sorted(grouped[name],
                        key=lambda p:(p['issued_date'],p.get('score',0),p['permit_number']),
                        reverse=True)
        picked, seen = [], set()
        for kind in ('Single Family', 'Multifamily', 'Commercial'):
            candidate = next((p for p in ranked if p['category']==kind and p['id'] not in seen), None)
            if candidate:
                picked.append(candidate)
                seen.add(candidate['id'])
        for p in ranked:
            if len(picked)>=per_source:
                break
            if p['id'] not in seen:
                picked.append(p)
                seen.add(p['id'])
        for p in picked[:per_source]:
            permit_number = str(p['permit_number']).replace("'", "''")
            literal = permit_number if source['id'] == 'greensboro' and permit_number.isdigit() else f"'{permit_number}'"
            where = f"{source['number']} = {literal}"
            query_url = (p.get('source_record_url') or source['url'] + '/query?' + urllib.parse.urlencode({
                'f':'json', 'where':where, 'outFields':'*', 'returnGeometry':'false'
            }))
            queue.append({
                'id':p['id'], 'jurisdiction':name,
                'permit_number':p['permit_number'], 'issued_date':p['issued_date'],
                'category':p['category'], 'address':p.get('address',''),
                'contractor':p.get('contractor',''), 'valuation':p.get('valuation',0),
                'status':p.get('status',''), 'source_url':source['url'],
                'source_query_url':query_url, 'permit_detail_url': public_permit_detail_url(source, p['permit_number']),
                'collection_state':'retained_from_previous_run' if name in failed else 'current_scan',
                'verification_status': p.get('verification_status')
                if p.get('verification_status') == 'official_record_spot_checked' else 'manual_review_required',
                'verification_checklist':['confirm permit number in issuing-agency record',
                    'confirm original issue date and current status',
                    'confirm ground-up classification and building use',
                    'confirm site address, contractor and valuation'],
            })
    return queue


def public_permit_detail_url(source, permit_number):
    """Link to an official permit page only for proven permit-detail URL patterns.

    Preserve the GIS source URL for provenance and as a fallback for unsupported
    jurisdictions. Greensboro's permit number must be numeric.
    """
    if source.get('id') != 'greensboro':
        return ''
    number = str(permit_number or '').strip()
    if not re.fullmatch(r'[0-9]{6,12}', number):
        return ''
    return ('https://bisched.greensboro-nc.gov/frmBuildingPermitView.aspx?'
            + urllib.parse.urlencode({'bldgPermitNumber': number}))


def apply_historical_role(source, record):
    """Fill only a previously reviewed, unchanged historical contractor field."""
    expected = HISTORICAL_ROLES.get(record['id'])
    if (not expected or record.get('collection_mode') != 'historical_permit'
            or record.get('contractor_role') or not record.get('contractor')
            or record.get('source_url') != source['url']):
        return
    fields = ('id', 'jurisdiction', 'permit_number', 'issued_date', 'address', 'contractor', 'source_url', 'status')
    facts = json.dumps([record.get(k) for k in fields], separators=(',', ':')).encode('ascii')
    if hashlib.sha256(facts).hexdigest() != expected:
        return
    if source['id'] == 'greensboro' and source['contractor'] == 'Contractor':
        record['contractor_role'] = 'Building contractor (city permit)'
    elif source['id'] == 'raleigh' and source['contractor'] == 'contractorcompanyname':
        # The rolling 180-day layer drops older rows. The archive supports a
        # permit-number lookup, unlike the original transient OBJECTID link.
        number = record['permit_number']
        if not re.fullmatch(r'BLDN?R-\d{6}-\d{4}', number):
            return
        record['source_record_url'] = RALEIGH_ARCHIVE + '/query?' + urllib.parse.urlencode({
            'f': 'pjson', 'where': f"permitnum = '{number}'", 'returnGeometry': 'false',
            'outFields': 'permitnum,issueddate,originaladdress1,originalcity,originalstate,contractorcompanyname,statuscurrent',
        })
        record['contractor_role'] = 'Contractor company (Raleigh permit)'


def public_record_query_url(source, a):
    """Link a unique GIS feature by its permit identifier when available."""
    if source['id'] == 'greensboro':
        number = source_contact(a, source['number'])
        if not re.fullmatch(r'[0-9]{6,12}', number):
            return ''
        return source['url'] + '/query?' + urllib.parse.urlencode({
            'f': 'pjson', 'where': f"PermitNum = {number}",
            'outFields': '*', 'returnGeometry': 'false'})
    if source['id'] == 'alamance':
        number = source_contact(a, source['number'])
        if re.fullmatch(r'\d+RB\d+', number):
            return source['url'] + '/query?' + urllib.parse.urlencode({
                'f': 'pjson', 'where': f"FullPermitNumber = '{number}'", 'returnGeometry': 'false',
                'outFields': 'FullPermitNumber,Date_Issued,Type,Status_1,Description,FullAddress,Subdivision,Total_SQ_Feet,Construction_Cost'})
    permit_guid = source_contact(a, 'PMPERMITID') if source['id'] in ('new_hanover', 'wake') else ''
    if re.fullmatch(r'[0-9a-f-]{36}', permit_guid, re.I):
        return source['url'] + '/query?' + urllib.parse.urlencode({
            'f': 'pjson', 'where': "PMPERMITID = '" + permit_guid + "'",
            'outFields': '*', 'returnGeometry': 'false'})
    oid_name = source.get('oid_field', 'OBJECTID')
    object_id = value(a, oid_name)
    if type(object_id) is int and 0 < object_id <= 2147483647:
        return source['url'] + '/query?' + urllib.parse.urlencode({
            'f': 'pjson', 'where': f'{oid_name} = {object_id}',
            'outFields': '*', 'returnGeometry': 'false'})
    return ''


def optional_number(v):
    """Only display genuine finite positive quantitative source values."""
    try:
        number = float(v)
        return number if 0 < number < 1e12 and number == number else None
    except (ValueError, TypeError, OverflowError):
        return None


def source_contact(a, field):
    """Public business-contact field, scoped to explicit agency metadata."""
    raw = value(a, field)
    return str(raw).strip()[:200] if raw not in (None, '') else ''


def iso_date(raw):
    parsed = issue_date(raw)
    return parsed.isoformat() if parsed else None


def opportunity(record, today):
    """Score observable permit-stage signals; purchase orders are not inferred."""
    if record.get('collection_mode') in ('retained_source_error', 'retained_source_stale', 'historical_permit'):
        return 0, 'Historical record · confirm current status'
    if record['record_stage'] == 'completed':
        return 0, 'Completion documented'
    if record['record_stage'] == 'closed':
        return 0, 'Closed · current scope unconfirmed'
    if record['record_stage'] == 'final_inspection':
        return 0, 'Final inspection reported · completion unconfirmed'
    age = (today - issue_date(record['issued_date'])).days
    recency = max(0, 38 - age // 2)
    has_inspection = bool(record.get('last_inspection_date'))
    stage_points = 10 if has_inspection else 25 if age <= 30 else 15
    if record.get('report_status_only'):
        stage_points = 5
    amount = record.get('valuation') or 0
    scope_points = 10 if amount >= 1000000 else 6 if amount >= 250000 else 2 if amount >= 100000 else 0
    scope_points += 7 if (record.get('housing_units') or 0) >= 4 or (record.get('square_feet') or 0) >= 10000 else 0
    builder_points = 15 if record.get('contractor') and record.get('contractor_role') else 0
    channels = 5 if builder_points and (record.get('contractor_phone') or record.get('contractor_email')) else 0
    if record.get('report_status_only'):
        stage = 'Issued in agency report · verify current status'
    elif has_inspection:
        stage = 'Inspection reported · confirm remaining scope'
    elif age <= 30:
        stage = 'Recently issued · confirm procurement timing'
    else:
        stage = 'Issued · verify construction progress'
    return recency + stage_points + scope_points + builder_points + channels, stage


def normalize(a, source, today=None):
    today = today or dt.datetime.now(dt.timezone.utc).date()
    number = str(value(a, source['number']) or '').strip()
    date_value = value(a, source['date'])
    if source.get('text_issue_date') and not re.fullmatch(
            r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?', str(date_value)):
        return None
    issued = issue_date(date_value)
    is_brunswick = source['id'] == 'brunswick'
    native_number = number
    if source['id'] == 'wake' and (number in source.get('held_permits', ()) or not number.startswith('RBPR-')):
        return None
    project_number = ''
    if is_brunswick:
        project_number = source_contact(a, 'ProjectNumber')
        if (not re.fullmatch(r'[0-9]{4,12}', project_number)
                or not re.fullmatch(r'[0-9]{1,8}', number)
                or project_number in source.get('held_projects', ())):
            return None
        native_number = f'{project_number}-{number}'
    if not number or issued is None or not (0 <= (today - issued).days <= DAYS_TO_KEEP):
        return None
    status = str(value(a, source['status']) or '').strip()
    report_status_only = not status and source.get('report_source', False)
    if report_status_only:
        status = source['report_issue_status']
    if BAD_STATUS.search(status):
        return None
    kind = category(a, source)
    if kind is None:
        return None
    raw = value(a, source['valuation'])
    amount = optional_number(str(raw).replace(',', '').replace('$', ''))
    contractor = source_contact(a, source['contractor'])
    owner_build = source['id'] == 'greensboro' and source_contact(a, 'OwnerDoingWork').upper() in ('Y', 'YES')
    placeholder = re.fullmatch(
        r'(?:N/?A|NONE|UNKNOWN|TBD|SELF|HOME ?OWNER|OWNER ?BUILDER|OWNER|HOME OWNER/HOMEOWNER/OWNER)(?:\s*\(B\))?',
        contractor, re.I,
    )
    if owner_build or placeholder:
        contractor = ''
    description = parts(a, source['description_fields'])[:500]
    if source['id'] == 'wake':
        description = re.split(r',?\s+Note:', description, maxsplit=1, flags=re.I)[0]
    address = parts(a, source['address_fields'])
    if source['id'] == 'wake' and not source_contact(a, 'MAILING_ADDRESS'):
        return None
    application = issue_date(value(a, source.get('applied')))
    inspection = issue_date(value(a, source.get('inspection')))
    completion = issue_date(value(a, source.get('completion')))
    inspection = inspection if inspection and issued <= inspection <= today else None
    completion = completion if completion and issued <= completion <= today else None
    stage = ('final_inspection' if CONDITIONAL_CO.fullmatch(status) else
             'completed' if completion or COMPLETED.fullmatch(status) else
             'final_inspection' if FINAL_INSPECTION.fullmatch(status) else
             'closed' if CLOSED.fullmatch(status) else 'issued')
    is_raleigh = source.get('id') == 'raleigh'
    raleigh_contractor = is_raleigh and bool(contractor)
    is_new_hanover = source.get('id') == 'new_hanover'
    is_mecklenburg = source.get('id') == 'mecklenburg'
    is_greensboro = source.get('id') == 'greensboro'
    is_harnett = source.get('id') == 'harnett'
    record = {
        'id': source['id'] + ':' + native_number, 'jurisdiction': source['name'],
        'permit_number': number, 'issued_date': issued.isoformat(), 'category': kind,
        'address': address, 'contractor': contractor, 'description': description,
        'status': status.strip(), 'valuation': amount, 'source_url': source['url'],
        'record_stage': stage,
        'application_date': application.isoformat() if application and application <= issued else None,
        'last_inspection_date': inspection.isoformat() if inspection else None,
        'completion_date': completion.isoformat() if completion else None,
        'contractor_role': (source.get('contractor_role', '') if contractor
                            else 'Owner performing work (permit field)' if owner_build else ''),
        'verification_status': 'screened_official_source',
        'verification': 'screened government record — not independently verified',
        'permit_detail_url': public_permit_detail_url(source, number),
        'source_record_url': a.get('record_evidence') or public_record_query_url(source, a),
        'source_report_url': a.get('report_url', ''),
        'valuation_basis': (
            'GIS building cost' if source['id'] == 'durham' and amount else
            'County estimated retail value' if is_brunswick and amount else
            'County-reported job value' if is_harnett and amount else
            'County permit report total project cost' if source['id'] == 'henderson' and amount else ''
        ),
        'issuing_area': a.get('report_area', ''),
        'report_status_only': bool(report_status_only),
        'project_name': (
            source_contact(a, 'projectname') if is_raleigh
            else source_contact(a, 'PROJECT') if is_new_hanover
            else source_contact(a, 'projname') if is_mecklenburg
            else source_contact(a, 'PROJECT_NAME') if source['id'] == 'durham'
            else source_contact(a, 'Project_Name') if source['id'] == 'high_point'
            else ''
        ),
        'project_contact': source_contact(a, 'PROJECT_CONTACT') if is_new_hanover else '',
        'project_number': source_contact(a, 'projnum') if is_mecklenburg else project_number,
        'permit_reference': f'{project_number} / {number}' if is_brunswick else number,
        'subdivision': source_contact(a, 'subdiv') if is_mecklenburg else source_contact(a, 'subdivision')
        if source['id'] in ('johnston', 'catawba') else '',
        'lot': source_contact(a, 'corlotid') if is_raleigh else source_contact(a, 'lot'),
        'parcel_number': (
            source_contact(a, 'parcelnum') if is_mecklenburg
            else source_contact(a, 'PID') if is_new_hanover
            else source_contact(a, 'ParcelID') if is_brunswick
            else source_contact(a, 'Parcel_Number') if source['id'] == 'high_point'
            else source_contact(a, 'PID') if is_harnett
            else source_contact(a, 'parcel') if source['id'] in ('burlington', 'garner')
            else source_contact(a, 'PIN') if source['id'] in ('raleigh', 'wake')
            else a.get('report_parcel', '')
        ),
        'tax_jurisdiction': source_contact(a, 'taxjuris') if is_mecklenburg else '',
        'project_phase': source_contact(a, 'projphase') if is_mecklenburg else '',
        'work_class': parts(a, source['work_fields'])[:200],
        'permit_type': parts(a, source['type_fields'])[:200],
        'square_feet': (
            optional_number(value(a, 'totalsqft')) if is_raleigh
            else optional_number(value(a, 'SQUARE_FEET')) if is_new_hanover
            else optional_number(value(a, 'totalsqft')) if is_mecklenburg
            else optional_number(value(a, 'BuildingSqFt')) if is_greensboro
            else optional_number(value(a, source.get('square_feet_field')))
        ),
        'heated_square_feet': optional_number(value(a, 'heatsqft')) if is_mecklenburg else None,
        'unheated_square_feet': optional_number(value(a, 'unheatsqft')) if is_mecklenburg else None,
        'stories': (optional_number(value(a, 'numberstories')) if is_raleigh
                    else optional_number(value(a, 'NumStories')) if is_greensboro
                    else None),
        'housing_units': optional_number(value(a, source.get('units'))) if source.get('units') else None,
        'contractor_phone': source_contact(a, 'contractorphone') if raleigh_contractor else '',
        'contractor_email': source_contact(a, 'contractoremail') if raleigh_contractor else '',
        'contractor_license': source_contact(a, 'contractorlicnum') if raleigh_contractor else '',
        'contractor_dba': source_contact(a, 'contractordba') if raleigh_contractor else '',
        'contractor_address': parts(a, [
            'contractoraddress1', 'contractorcity', 'contractorstate', 'contractorzip'
        ])[:260] if raleigh_contractor else '',
    }
    if is_harnett:
        # The layer prepends one or more internal development IDs to the public site name.
        subdivision = re.sub(r'^(?:DS-\d+-\d+-\d+[, ]*)+', '', source_contact(a, 'TK_Site_Subdivision')).strip()
        if subdivision and ',' not in subdivision and subdivision.upper() not in ('NONE', 'N/A', 'UNKNOWN'):
            record['subdivision'] = subdivision
        record['project_phase'] = source_contact(a, 'DevelopmentPhaseName')
    if source.get('collector') == 'evolve_reports':
        record.update(
            parcel_number=source_contact(a, 'parcel'),
            subdivision=source_contact(a, 'subdivision'),
            heated_square_feet=optional_number(value(a, 'heated')),
            unheated_square_feet=optional_number(value(a, 'unheated')),
            stories=optional_number(value(a, 'stories')),
            valuation_basis='Permit-reported cost of construction' if amount else '',
            detail_checked_on=a['detail_checked_on'],
        )
    if source['id'] in ('garner', 'henderson'):
        record.update(permit_detail_url=a['record_evidence'], detail_checked_on=a['detail_checked_on'])
    if source['id'] == 'asheville' and amount:
        record['valuation_basis'] = 'City permit report estimated value'
    if source['id'] == 'rowan' and amount:
        record['valuation_basis'] = 'County monthly permit report valuation'
    if source['id'] == 'holly_springs':
        record.update(permit_detail_url=a['record_evidence'], detail_checked_on=a['detail_checked_on'],
                      subdivision=source_contact(a, 'subdivision'),
                      valuation_basis='Town monthly permit report valuation' if amount else '')
    if source['id'] == 'alamance':
        record.update(subdivision=source_contact(a, 'Subdivision'), parcel_number=source_contact(a, 'GPIN'),
                      valuation_basis='County-reported construction cost' if amount else '',
                      square_feet_basis='County-reported total square footage' if record['square_feet'] else '')
    if source.get('collector') == 'civic_access':
        record.update(permit_detail_url=a['record_evidence'], detail_checked_on=a.get('detail_checked_on'),
                      project_name=source_contact(a, 'project'), subdivision=source_contact(a, 'subdivision'),
                      valuation_basis='City permit valuation' if amount and source['id'] == 'greenville'
                      else 'County permit valuation' if amount else '')
    if source['id'] == 'onslow':
        record.update(
            contractor_phone=source_contact(a, 'phone') if contractor else '',
            contractor_email=source_contact(a, 'email') if contractor else '',
            contractor_license=source_contact(a, 'license') if contractor else '',
            valuation_basis='County-issued permit report valuation' if amount else '',
        )
    if source['id'] == 'wake':
        link = source_contact(a, 'LINK')
        guid = source_contact(a, 'PMPERMITID')
        if re.fullmatch(r'[0-9a-f-]{36}', guid, re.I) and (
            link.lower() == f'https://wakecountync-energovpub.tylerhost.net/apps/selfservice#/permit/{guid.lower()}'
        ):
            record['permit_detail_url'] = link
        site = re.match(r'^(?P<name>[^,]{2,140}),\s*Lot (?P<lot>[A-Za-z0-9-]+)\s*-', description, re.I)
        if site:
            phase = re.search(r'\bPH(?:ASE)?\s+([0-9A-Z.-]+)$', site['name'], re.I)
            record['lot'] = site['lot']
            record['subdivision'] = site['name'][:phase.start()].strip() if phase else site['name'].strip()
            record['project_phase'] = phase[1] if phase else ''
    if is_brunswick:
        record['source_record_url'] = source['url'] + '/query?' + urllib.parse.urlencode({
            'f': 'pjson', 'where': f"ProjectNumber = '{project_number}' AND PermitNumber = '{number}'",
            'outFields': '*', 'returnGeometry': 'false',
        })
        under_roof = re.search(r'Sq\. Ft\. Under Roof:\s*([0-9,]+)', description, re.I)
        stories = re.search(r'Stories:\s*([0-9]+)', description, re.I)
        record['square_feet'] = optional_number(under_roof[1].replace(',', '')) if under_roof else None
        record['square_feet_basis'] = 'Area under roof reported in permit description' if under_roof else ''
        record['stories'] = optional_number(stories[1]) if stories else None
    record['score'], record['purchasing_stage'] = opportunity(record, today)
    return record


def get(url, params=None):
    if params:
        url += '?' + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={
        'User-Agent': 'NCConstructionIntelligence/0.3',
        'Cache-Control': 'no-cache', 'Pragma': 'no-cache',
    })
    with urllib.request.urlopen(request, timeout=35) as response:
        return json.load(response)


def check_schema(info, source):
    if 'error' in info:
        raise RuntimeError('ArcGIS service error: ' + str(info['error'])[:180])
    fields = {x['name'].lower() for x in info.get('fields', [])}
    required = [source['number'], source['date'], source['status'], source['valuation']]
    required += source['type_fields'][:1] + source['work_fields'][:1]
    missing = [x for x in required if x and x.lower() not in fields]
    if missing:
        raise RuntimeError('Service schema changed / missing fields: ' + ', '.join(missing))
    oid = info.get('objectIdField') or next((f['name'] for f in info['fields'] if f.get('type') == 'esriFieldTypeOID'), None)
    if not oid:
        raise RuntimeError('No object ID field')
    if 'Query' not in info.get('capabilities', ''):
        raise RuntimeError('Service does not advertise Query capability')
    return oid


def rejection_reason(attributes, source, today):
    """Aggregate diagnostics only; never publish raw rejected permit details."""
    if not str(value(attributes, source['number']) or '').strip():
        return 'missing_permit_number'
    issued = issue_date(value(attributes, source['date']))
    if issued is None:
        return 'missing_issued_date'
    if not 0 <= (today - issued).days <= DAYS_TO_KEEP:
        return 'outside_date_window'
    if BAD_STATUS.search(str(value(attributes, source['status']) or '')):
        return 'blocked_status'
    typ = parts(attributes, source['type_fields'])
    work = parts(attributes, source['work_fields'])
    description = parts(attributes, source['description_fields'])
    if BLOCKED.search(' '.join((typ, work))) or BLOCKED.search(description):
        return 'excluded_work_or_trade'
    if not (NEW_BUILD.search(' '.join((typ, work, description))) or re.search(r'\bnew\b', work, re.I)):
        return 'no_explicit_new_construction'
    return 'missing_building_category'


def collect(source, today=None, diagnostics=None):
    """Scan by issue date rather than object ID, with a fixed count and cutoff.

    Pagination cap errors rather than falsely claiming a complete scan.
    """
    if source.get('access_policy_url'):
        raise RuntimeError(PUBLISHER_ACCESS_HOLD)
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if source.get('collector') in ('evolve_reports', 'garner_reports', 'henderson_reports'):
        normalizer = lambda row, day: normalize(row, source, day)
        if source['collector'] == 'evolve_reports':
            from evolve_reports import collect_evolve
            rows, scanned, report_details = collect_evolve(source, today, issue_date, normalizer)
        elif source['collector'] == 'garner_reports':
            from garner_reports import collect_garner
            rows, scanned, report_details = collect_garner(
                today, issue_date, source['days'], source.get('prior_records', {}), normalizer)
        else:
            from henderson_reports import collect_henderson
            rows, scanned, report_details = collect_henderson(
                today, issue_date, source['days'], source.get('prior_records', {}), normalizer)
        if diagnostics is not None:
            diagnostics.update(scanned=scanned, qualified=len(rows), **report_details)
        return rows, scanned
    if source.get('collector') in ('durham_reports', 'johnston_reports', 'burlington_reports', 'catawba_reports',
                                   'asheville_reports', 'onslow_reports', 'rowan_reports', 'holly_springs_reports',
                                   'civic_access'):
        if source['collector'] == 'durham_reports':
            from durham_reports import collect_durham
            scanned_rows, scanned, report_details = collect_durham(source, get, issue_date, today)
        elif source['collector'] == 'johnston_reports':
            from johnston_reports import collect_johnston
            scanned_rows, scanned, report_details = collect_johnston(today, issue_date, source['days'], source.get('prior_records', {}))
        elif source['collector'] == 'burlington_reports':
            from burlington_reports import collect_burlington
            scanned_rows, scanned, report_details = collect_burlington(today, issue_date)
        elif source['collector'] == 'onslow_reports':
            from onslow_reports import collect_onslow
            scanned_rows, scanned, report_details = collect_onslow(today, issue_date)
        elif source['collector'] == 'rowan_reports':
            from rowan_reports import collect_rowan
            scanned_rows, scanned, report_details = collect_rowan(get, today, issue_date)
        elif source['collector'] == 'holly_springs_reports':
            from holly_springs_reports import collect_holly_springs
            scanned_rows, scanned, report_details = collect_holly_springs(source, today, issue_date)
        elif source['collector'] == 'civic_access':
            from civic_access import collect_civic_access
            scanned_rows, scanned, report_details = collect_civic_access(source, today, issue_date)
        elif source['collector'] == 'asheville_reports':
            from asheville_reports import collect_asheville

            def asheville_status(status):
                return (status in ('Issued', 'Reissued') or COMPLETED.fullmatch(status)
                        or CONDITIONAL_CO.fullmatch(status) or FINAL_INSPECTION.fullmatch(status)
                        or CLOSED.fullmatch(status))

            scanned_rows, scanned, report_details = collect_asheville(get, today, source['days'], asheville_status)
        else:
            from catawba_reports import collect_catawba
            scanned_rows, scanned, report_details = collect_catawba(today)
        rows = [record for attributes in scanned_rows if (record := normalize(attributes, source, today))]
        if diagnostics is not None:
            diagnostics.update(scanned=scanned, qualified=len(rows), screened_input_rows=len(scanned_rows),
                               **report_details)
        return rows, scanned
    info = get(source['url'], {'f': 'json'})
    oid = check_schema(info, source)
    count = min(2000, max(1, int(info.get('maxRecordCount') or 1000)))
    lookback = min(source['days'], DAYS_TO_KEEP)
    cutoff = today - dt.timedelta(days=lookback)
    date_keyword = '' if source.get('text_issue_date') else 'DATE '
    where = f"{source['date']} IS NOT NULL AND {source['date']} >= {date_keyword}'{cutoff.isoformat()}'"
    if source.get('filter'):
        where += ' AND (' + source['filter'] + ')'
    if source['id'] in ('brunswick', 'wake'):
        manifest = json.loads((OUT / 'verification_issues.json').read_text(encoding='utf-8'))
        source = dict(source,
            held_projects={row['project_number'] for row in manifest['entries'] if row['source'] == 'brunswick'},
            held_permits={row['permit_number'] for row in manifest['entries'] if row['source'] == 'wake'})
    rows, scanned, offset = [], 0, 0
    object_ids = set()
    newest_raw_issue_date = None
    work_types, permit_types, statuses, rejected = Counter(), Counter(), Counter(), Counter()

    def finish():
        if diagnostics is not None:
            diagnostics.update({
                'scanned': scanned, 'qualified': len(rows),
                'newest_raw_issue_date': newest_raw_issue_date,
                'upstream_data_edit_date': iso_date((info.get('editingInfo') or {}).get('dataLastEditDate')),
                'work_types': dict(work_types.most_common(15)),
                'permit_types': dict(permit_types.most_common(15)),
                'statuses': dict(statuses.most_common(15)),
                'rejection_reasons': dict(rejected.most_common()),
            })
        return rows, scanned
    for _ in range(MAX_PAGES):
        page = get(source['url'] + '/query', {
            'f': 'json', 'where': where, 'outFields': '*', 'returnGeometry': 'false',
            'orderByFields': f"{source['date']} DESC,{oid} DESC", 'resultOffset': offset,
            'resultRecordCount': count,
        })
        if 'error' in page:
            raise RuntimeError('ArcGIS query error: ' + str(page['error'])[:180])
        features = page.get('features')
        if not isinstance(features, list):
            raise RuntimeError('No features list in query response')
        scanned += len(features)
        for feature in features:
            attributes = feature.get('attributes', {})
            row_oid = value(attributes, oid)
            if row_oid is not None:
                if row_oid in object_ids:
                    raise RuntimeError('Repeated GIS object ID across paginated results; scan incomplete')
                object_ids.add(row_oid)
            raw_date = issue_date(value(attributes, source['date']))
            if raw_date and raw_date <= today:
                newest_raw_issue_date = max(newest_raw_issue_date or '', raw_date.isoformat())
            record = normalize(attributes, source, today)
            if diagnostics is not None:
                work_types[parts(attributes, source['work_fields'])[:100] or '(blank)'] += 1
                permit_types[parts(attributes, source['type_fields'])[:100] or '(blank)'] += 1
                statuses[str(value(attributes, source['status']) or '(blank)')[:80]] += 1
                if not record:
                    rejected[rejection_reason(attributes, source, today)] += 1
            if record:
                rows.append(record)
        offset += len(features)
        if len(features) < count and not page.get('exceededTransferLimit'):
            return finish()
        if len(features) == 0:
            raise RuntimeError('Pagination was truncated without progress')
    raise RuntimeError(f'Pagination cap {MAX_PAGES} reached; incomplete scan ({scanned} records)')


def opportunity_order(record):
    return (-record['score'], -issue_date(record['issued_date']).toordinal(), record['id'])


def rss(title, records, path):
    root = ET.Element('rss', version='2.0')
    channel = ET.SubElement(root, 'channel')
    ET.SubElement(channel, 'title').text = title
    ET.SubElement(channel, 'description').text = 'Recently issued new construction screened from official permit records'
    ET.SubElement(channel, 'link').text = SITE_URL
    order = opportunity_order if path == 'top.xml' else (
        lambda p: (-issue_date(p['issued_date']).toordinal(), p['id']))
    for p in sorted(records, key=order)[:100]:
        item = ET.SubElement(channel, 'item')
        ET.SubElement(item, 'title').text = f"{p['category']} · {p['jurisdiction']} · {p.get('permit_reference') or p['permit_number']}"
        evidence = p.get('permit_detail_url') or p.get('source_record_url') or p['source_url']
        valuation = f"${p['valuation']:,.0f}" if p.get('valuation') else 'Valuation unavailable'
        ET.SubElement(item, 'description').text = (
            f"{p['address']} | {p['contractor'] or 'Contractor unavailable'} | {valuation} | "
            f"score {p['score']} | {p['purchasing_stage']} | Official record: {evidence}")
        ET.SubElement(item, 'guid', isPermaLink='false').text = p['id']
        ET.SubElement(item, 'link').text = SITE_URL + 'permit.html?' + urllib.parse.urlencode({'id': p['id']})
        ET.SubElement(item, 'pubDate').text = format_datetime(
            dt.datetime.combine(issue_date(p['issued_date']), dt.time(), dt.timezone.utc), usegmt=True)
        ET.SubElement(item, 'source', url=p['source_url']).text = p['jurisdiction']
    (OUT.parent / path).write_bytes(ET.tostring(root, encoding='utf-8', xml_declaration=True))


def sales_field_coverage(permits):
    """Aggregate contact availability; no personal data in the summary."""
    buckets = {}
    keys = ('contractor', 'contractor_phone', 'contractor_email',
            'contractor_license', 'project_name', 'project_number',
            'project_contact', 'subdivision', 'parcel_number',
            'project_phase', 'square_feet', 'stories', 'heated_square_feet',
            'unheated_square_feet', 'housing_units',
            'source_record_url', 'permit_detail_url')
    for p in permits:
        market = p.get('jurisdiction') or '(unknown)'
        row = buckets.setdefault(market, {'jurisdiction': market, 'screened_permits': 0,
                                           **{k + '_available': 0 for k in keys},
                                           'phone_or_email_available': 0,
                                           'historical_snapshot_count': 0})
        row['screened_permits'] += 1
        row['historical_snapshot_count'] += int(
            p.get('collection_mode') == 'historic_snapshot')
        for k in keys:
            row[k + '_available'] += int(bool(str(p.get(k) or '').strip()))
        row['phone_or_email_available'] += int(bool(
            str(p.get('contractor_phone') or '').strip()
            or str(p.get('contractor_email') or '').strip()))
    return sorted(buckets.values(), key=lambda r:r['jurisdiction'].casefold())


def preserve_historic_mecklenburg(records, as_of):
    """Freeze already published Mecklenburg candidates, not a new service query.

    Keep the sales permit pages accessible, while forbidding these records
    from current feeds and rankings. The original government fields remain
    as collected; every record gets explicit data provenance.
    """
    preserved=[]
    for record in records:
        if not isinstance(record,dict):
            continue
        if record.get('jurisdiction') != 'Mecklenburg County / Charlotte':
            continue
        if not str(record.get('id') or '').startswith('mecklenburg:'):
            continue
        item=dict(record)
        item['collection_mode']='historic_snapshot'
        item['verification_status']='historical_snapshot'
        item['snapshot_as_of_utc']=record.get('snapshot_as_of_utc') or as_of
        item['verification']='Historic Mecklenburg government GIS snapshot — not refreshed; verify current permit status with issuer'
        preserved.append(item)
    preserved.sort(key=lambda x:(str(x.get('issued_date') or ''),str(x.get('permit_number') or '')),reverse=True)
    return preserved


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    today = now.date()
    checked_at = now.isoformat()
    diagnostics_by_source, health = [], []
    old_diagnostics_path = OUT / 'diagnostics.json'
    old_diagnostics = json.loads(old_diagnostics_path.read_text(encoding='utf-8')) if old_diagnostics_path.exists() else {}
    previous_diagnostics = {source['source']: source for source in old_diagnostics.get('sources', [])}
    old = OUT / 'permits.json'
    prior = json.loads(old.read_text(encoding='utf-8')) if old.exists() else []
    health_path = OUT / 'sources.json'
    previous_run = json.loads(health_path.read_text(encoding='utf-8')) if health_path.exists() else {}
    old_health = {source['name']: source for source in previous_run.get('sources', [])}
    audits_path = OUT / 'record_verifications.json'
    audit_rows = json.loads(audits_path.read_text(encoding='utf-8'))['records'] if audits_path.exists() else []
    audit_by_id = {row['id']: row for row in audit_rows}
    old_records = {}
    for record in prior:
        old_records.setdefault(record['jurisdiction'], {})[record['id']] = record
    archived_file = OUT / 'mecklenburg_snapshot.json'
    meck_source = next(source for source in SOURCES if source.get('snapshot_only'))
    archived = preserve_historic_mecklenburg(
        json.loads(archived_file.read_text(encoding='utf-8')) if archived_file.exists() else prior,
        meck_source['snapshot_as_of_utc'])
    if not archived_file.exists() and archived:
        archived_file.write_text(json.dumps(archived, indent=2) + '\n', encoding='utf-8')
    meck_download_path = ROOT / 'sources' / 'mecklenburg-download.json'
    meck_download = json.loads(meck_download_path.read_text(encoding='utf-8')) if meck_download_path.exists() else {}
    download_check_path = OUT / 'mecklenburg_download_check.json'
    meck_download_check = json.loads(download_check_path.read_text(encoding='utf-8')) if download_check_path.exists() else {}
    downloaded = preserve_historic_mecklenburg(
        meck_download.get('records', []), meck_download.get('export_published_at_utc'))
    if downloaded:
        # A newly downloaded report can update the same ID while all older
        # records remain available under their original links.
        archived = list({record['id']: record for record in archived + downloaded}.values())
    permits = list(archived)
    current_permits = []
    for source in SOURCES:
        name = source['name']
        status = {'id': source['id'], 'name': name, 'source_url': source['url'],
                  'scanned': 0, 'qualified': 0}
        health.append(status)
        if source.get('qualified_release_basis'):
            status['qualified_release_basis'] = source['qualified_release_basis']
        if source.get('snapshot_only'):
            status.update(state='historic snapshot - live API polling disabled', detail=source['reason'],
                          archived_count=len(archived), collection_mode='historic_snapshot',
                          snapshot_as_of_utc=meck_download.get('export_published_at_utc', source['snapshot_as_of_utc']),
                          download_check=meck_download_check or None)
            continue

        previous = old_health.get(name, {})
        saved = old_records.pop(name, {})
        if source['id'] == 'greensboro':
            for record in saved.values():
                record['source_record_url'] = public_record_query_url(
                    source, {source['number']: record.get('permit_number')},
                )
        last_success = previous.get('last_success_utc')
        if not last_success and previous.get('state', '').startswith('collected') and 'last_success_utc' not in previous:
            last_success = previous_run.get('last_checked_utc')
        latest_previous = previous.get('newest_raw_issue_date')
        last_attempt = previous.get('last_attempt_utc')
        interval = source.get('check_interval_hours', 0)
        policy_url = source.get('access_policy_url')
        waiting_for_next_check = (source['enabled'] and interval and last_attempt and previous.get('state') == 'collected'
                                  and (now - dt.datetime.fromisoformat(last_attempt)).total_seconds() < interval * 3600)
        if policy_url or waiting_for_next_check:
            if policy_url:
                status.update(state='paused - publisher access hold', detail=PUBLISHER_ACCESS_HOLD,
                              access_policy_url=policy_url, retained_count=len(saved),
                              qualified=sum(row.get('collection_mode') == 'current_scan' for row in saved.values()),
                              last_attempt_utc=last_attempt, last_success_utc=last_success,
                              newest_raw_issue_date=latest_previous,
                              newest_qualified_issue_date=previous.get('newest_qualified_issue_date'))
            else:
                status.update(previous)
                status.update(new_permits=0, new_permits_after_prior_issue_date=0, initial_backfill_count=0)
            if name in previous_diagnostics:
                diagnostics_by_source.append(previous_diagnostics[name])
            for record in saved.values():
                if record.get('collection_mode') == 'current_scan':
                    record['score'], record['purchasing_stage'] = opportunity(record, today)
                    current_permits.append(record)
                permits.append(record)
            continue
        if not source['enabled']:
            status.update(state='paused - research only', detail=source['reason'])
            observed, past_mode = {}, 'historical_permit'
        else:
            status.update(last_attempt_utc=checked_at, last_success_utc=last_success,
                          newest_raw_issue_date=latest_previous)
            try:
                source_diag = {}
                collection_source = dict(source, prior_records=saved) if source.get('collector') in (
                    'evolve_reports', 'johnston_reports', 'garner_reports', 'henderson_reports',
                    'holly_springs_reports', 'civic_access') else source
                rows, scanned = collect(collection_source, today=today, diagnostics=source_diag)
                # The first instance has the newest issue date and highest OID.
                observed = {record['id']: record for record in reversed(rows)}
                if source['id'] == 'wake':
                    raleigh_parcels = {
                        re.sub(r'[^0-9]', '', record.get('parcel_number', ''))
                        for record in current_permits if record['id'].startswith('raleigh:')
                    } - {''}
                    overlaps = {key for key, record in observed.items()
                                if re.sub(r'[^0-9]', '', record['parcel_number']) in raleigh_parcels}
                    source_diag['city_parcel_overlap_held'] = len(overlaps)
                    observed = {key: record for key, record in observed.items() if key not in overlaps}
                latest = source_diag.get('newest_raw_issue_date')
                latest_qualified = max((record['issued_date'] for record in observed.values()), default=None)
                baseline = max((record['issued_date'] for record in saved.values()), default=None)
                reported_issue_age = issue_date(latest)
                stale = reported_issue_age and (today - reported_issue_age).days > source.get('freshness_days', 14)
                regressed = latest_previous and latest and latest < latest_previous
                is_current = bool(observed and not stale and not regressed)
                observed_at = source_diag.get('report_downloaded_at_utc', checked_at)
                past_mode = 'historical_permit' if is_current else 'retained_source_stale'
                mode = 'current_scan' if is_current else 'retained_source_stale'
                first_seen = set(observed) - set(saved)
                status.update(
                    state='collected' if is_current else 'degraded - source freshness or coverage',
                    detail=('Source reported an older issue-date cutoff than the prior scan' if regressed
                            else 'Newest source issuance exceeds the expected cadence' if stale
                            else 'No qualifying permit records returned' if not observed
                            else source['validation']),
                    scanned=scanned, qualified=len(observed) if is_current else 0,
                    qualified_in_scan=len(observed),
                    duplicate_permit_rows=len(rows) - len(observed) - source_diag.get('city_parcel_overlap_held', 0),
                    last_success_utc=max(last_success or '', observed_at) if is_current else last_success,
                    newest_raw_issue_date=max(filter(None, (latest_previous, latest)), default=None),
                    scan_newest_raw_issue_date=latest, newest_qualified_issue_date=latest_qualified,
                    upstream_data_edit_date=source_diag.get('upstream_data_edit_date'),
                    new_permits=len(first_seen) if is_current and last_success else 0,
                    initial_backfill_count=len(first_seen) if is_current and not last_success else 0,
                    new_permits_after_prior_issue_date=sum(
                        observed[key]['issued_date'] > baseline for key in first_seen
                    ) if is_current and baseline else 0,
                )
                if source_diag.get('report_mode'):
                    status.update(report_mode=source_diag['report_mode'], report_note=source_diag.get('report_note'))
                diagnostics_by_source.append({'source': name, 'checked_utc': checked_at, **source_diag})
                if not is_current:
                    observed = {}
                for key, record in observed.items():
                    prior_record = saved.get(key)
                    record['collection_mode'] = mode
                    record['first_seen_utc'] = prior_record.get('first_seen_utc') if prior_record else observed_at
                    last_seen = (prior_record or {}).get('last_seen_utc')
                    record['last_seen_utc'] = max(last_seen or '', observed_at) if is_current else last_seen
                    record['score'], record['purchasing_stage'] = opportunity(record, today)
                    audit = audit_by_id.get(key)
                    if audit and all(record.get(field) == confirmed
                                     for field, confirmed in audit['fields'].items()):
                        record.update(
                            verification_status='official_record_spot_checked',
                            verification=f"Official permit fields spot-checked on {audit['checked_on']}",
                            verified_on=audit['checked_on'],
                            record_verification_url=audit['evidence_urls'][0],
                        )
                status['matched_official_spot_checks'] = sum(
                    record['verification_status'] == 'official_record_spot_checked' for record in observed.values()
                )
            except Exception as exc:
                status.update(state='error - prior records retained',
                              detail=str(exc)[:250],
                              newest_qualified_issue_date=previous.get('newest_qualified_issue_date'))
                observed, past_mode = {}, 'retained_source_error'
            current_permits.extend(record for record in observed.values()
                                   if record['collection_mode'] == 'current_scan')
            permits.extend(observed.values())

        retained = {key: record for key, record in saved.items() if key not in observed}
        status['retained_count'] = len(retained)
        for record in retained.values():
            if past_mode == 'historical_permit' and source['enabled']:
                apply_historical_role(source, record)
            record.setdefault('last_seen_utc', last_success)
            permits.append(dict(record, collection_mode=past_mode, score=0,
                                purchasing_stage='Historical record · confirm current status'))
    # Preserve identifiers even if a source is removed from the active config.
    for name, records in old_records.items():
        if name != meck_source['name']:
            permits.extend(dict(record, collection_mode='historical_permit', score=0,
                                purchasing_stage='Historical record · confirm current status')
                           for record in records.values())
    permits.sort(key=lambda record: (record['issued_date'], record['score'], record['id']), reverse=True)
    (OUT / 'permits.json').write_text(json.dumps(permits, indent=2) + '\n', encoding='utf-8')
    (OUT / 'sales_field_coverage.json').write_text(json.dumps({
        'note': 'Source-published business contact availability among screened records; not independently verified leads',
        'as_of_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'sources': sales_field_coverage(permits),
    }, indent=2) + '\n', encoding='utf-8')
    (OUT / 'builder_rankings.json').write_text(json.dumps({
        'method': 'Ranked by issued permit candidates in last 90 days, then 30 days, then all screened permits; never unique projects',
        'as_of_utc_date': dt.datetime.now(dt.timezone.utc).date().isoformat(),
        'builders': build_builder_rankings(current_permits),
    }, indent=2) + '\n', encoding='utf-8')
    (OUT / 'qa_samples.json').write_text(json.dumps({
        'method': 'Deterministic category-first and newest-date samples; manually verify with issuing agency',
        'independently_verified': False,
        'records': manual_qa_samples(current_permits, SOURCES),
    }, indent=2) + '\n', encoding='utf-8')
    collisions = cross_source_number_collisions(permits)
    (OUT / 'overlap_audit.json').write_text(json.dumps({
        'policy': 'Audit only. No cross-agency records removed based solely on addresses or permit numbers.',
        'wake_enabled': any(src['id'] == 'wake' and src['enabled'] for src in SOURCES),
        'cross_source_number_collision_pairs': collisions,
    }, indent=2) + '\n', encoding='utf-8')
    (OUT / 'diagnostics.json').write_text(json.dumps({
        'note': 'Aggregated counts from latest successful scans; no individual rejected records',
        'sources': diagnostics_by_source,
    }, indent=2) + '\n', encoding='utf-8')
    health_path.write_text(json.dumps({
        'last_checked_utc': checked_at,
        'live_verified': False, 'official_spot_checks': len(audit_rows),
        'coverage_note': 'Partial market coverage. Individual verification applies only to labeled records.',
        'sources': health}, indent=2) + '\n', encoding='utf-8')
    builders = {}
    for p in current_permits:
        name = p['contractor'].strip()
        key = builder_key(name)
        if key:
            b = builders.setdefault(key, {'builder': name, 'projects': 0,
                                          'valuation': 0, 'jurisdictions': set(),
                                          'aliases': set()})
            b['projects'] += 1
            b['valuation'] += p['valuation'] or 0
            b['jurisdictions'].add(p['jurisdiction'])
            b['aliases'].add(name)
    rolled = []
    for b in builders.values():
        aliases = sorted(b['aliases'], key=lambda name: (name.casefold(), name))
        rolled.append({**b, 'builder': aliases[0], 'aliases': aliases,
                       'jurisdictions': sorted(b['jurisdictions'])})
    (OUT / 'builders.json').write_text(json.dumps(
        sorted(rolled, key=lambda b: (-b['projects'], b['builder'].casefold())),
        indent=2) + '\n', encoding='utf-8')
    feed_permits = [p for p in current_permits if p['record_stage'] == 'issued'
                    and (today - issue_date(p['issued_date'])).days <= RECENT_FEED_DAYS]
    for filename, title, condition in [
        ('all.xml', 'NC issued new construction candidates', lambda x: True),
        ('single-family.xml', 'NC single family candidates', lambda x: x['category'] == 'Single Family'),
        ('multifamily.xml', 'NC multifamily candidates', lambda x: x['category'] == 'Multifamily'),
        ('commercial.xml', 'NC commercial candidates', lambda x: x['category'] == 'Commercial'),
        ('top.xml', 'NC top opportunity candidates', lambda x: x['score'] >= 60),
    ]:
        rss(title, [p for p in feed_permits if condition(p)], filename)
    print(json.dumps({'current_screened': len(current_permits), 'historic_mecklenburg_snapshot': len(archived), 'sources': health}, indent=2))


if __name__ == '__main__':
    main()
