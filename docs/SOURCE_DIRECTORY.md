# North Carolina source directory — November 12, 2026

Field schema verification does not prove live query success or record accuracy.

| Area | Official source | Collector | Caveat |
|---|---|---|---|
| Raleigh | [Issued past 180 days](https://services.arcgis.com/v400IkDOw1ad7Yad/arcgis/rest/services/Building_Permits_Issued_Past_180_Days/FeatureServer/0) | Mapped | 180-day feed; overlaps Wake |
| New Hanover County | [Issued building permits](https://gisport.nhcgov.com/server/rest/services/Thematic/BuildingPermits/FeatureServer/0) | Mapped | GIS monthly refresh; work class screening required |
| Mecklenburg / Charlotte | [Building permits](https://meckgis.mecklenburgcountync.gov/server/rest/services/BuildingPermits/FeatureServer/0) | Mapped | Contractor not in chosen layer |
| Greensboro | [Building Permits Dashboard GIS layer](https://gis.greensboro-nc.gov/arcgis/rest/services/EngineeringInspections/BuildingPermits_MS/MapServer/6) | Collector enabled; new record verification pending | `IssuedDate`, `ApplicationType`, `OccupancyDesc`, `Contractor`, `TotalCost`; conservative screening, no source-record QA yet |
| Wake County | [Replacement county data service](https://catalog.data.gov/dataset/wake-county-building-permits) | Scoped collector, degraded | County district only, with Raleigh parcel overlap held. The newest eligible issuance was November 13 on the December 1 check, so no current records were published. |
| High Point | [City Accela construction-permit GIS](https://gisentapp01.highpointnc.gov/server/rest/services/Accela2GIS/MapServer/3) | Enabled | Requires explicit city new-structure work and an actual issue date. Owner data is not contractor attribution. |
| Harnett County | [County planning permit GIS](https://gis.harnett.org/arcgis/rest/services/Planning/Permits/MapServer/0) | Enabled for single-family dwellings and townhouses | Requires an issue date, an issued or finaled status, and a site address. Contractor and job value are reported by the county. Zero values and ambiguous subdivision names are omitted. |
| Leland | [Town Evolve permit search](https://evolve-public.infovisionsoftware.com/leland/) | Enabled for town-issued single-family dwellings and townhouses | Uses the date results and matches each released permit against its numbered detail. Only an unambiguous organization listed under the town's General contact role is shown as GC. The portal reopens records through its permit-number search. |
| Burlington | [City SmartGov public reports](https://ci-burlington-nc.smartgovcommunity.com/Public/ReportsView) | Enabled for city-issued residential new construction | Uses the 30-day residential PDF and explicit scope descriptions. Reports identify a primary contractor and issuance date. Current status and inspection dates require a permit lookup. |
| Catawba County / Hickory | [County SmartGov public reports](https://co-catawba-nc.smartgovcommunity.com/Public/ReportsView) | Enabled for county-issued new single-family construction | Requests separate reports for the last two completed weekdays. Both ends of each PDF date range must match the requested issue date. The county provides permit numbers, scope, site addresses, primary contractors, area and construction cost where reported. |
| Garner | [Town SmartGov public reports](https://twn-garner-nc.smartgovcommunity.com/Public/ReportsView) | Enabled for town-issued new single-family construction | Matches report entries to numbered town permit pages and requires a confirmed new dwelling structure. Reports retain the original permit links and the detail-check date. |
| Apex | [Town development and population dashboards](https://www.apexnc.org/2119/Demographic-and-Development-Data) | Planning and occupancy certificate coverage | The town layers publish dated development actions and certificates of occupancy. The project activity view preserves each stage and links to the exact town record. |
| Wake Forest | [Town development activity dashboard](https://www.wakeforestnc.gov/planning/development-review/development-activity-dashboard) | Development map coverage | Active case entries retain the town's map category and map edit date. The edit date describes the map record. |
| Brunswick County | [County permit reports](https://brunswickcountync.gov/195/Permit-Reports) and [official active permits](https://services1.arcgis.com/W6gamXPYQeLXrdAd/arcgis/rest/services/Permit_Locations/FeatureServer/0) | Enabled for active county residential permits | Validates ISO issue dates, project and permit identifiers, county jurisdiction and active status. The older issue-backed research candidates remain held. Contractor is unreported. |
| Durham City and County | [Monthly construction activity reports](https://www.durhamnc.gov/308/Monthly-Construction-Activity-Reports) and [official permit GIS](https://webgis.durhamnc.gov/server/rest/services/PublicServices/Inspections/MapServer/12) | Enabled | Matches official report and GIS by permit number and issue date; GIS cost is labeled separately from report cost |
| Fayetteville | [City permit GIS](https://gismaps.ci.fayetteville.nc.us/opendata/rest/services/DevelopmentServices/SPA_Dashboard_Permits/MapServer/0) and [E-Development Portal](https://fayetteville.idtplans.com/secure/) | Research only | GIS exposes initiation and receipt dates, not issuance. The portal link leads to sign-in. |

Four Brunswick project/permit pairs (701993/1000, 701929/1000, 701925/1000, and 701833/1000) matched the county's [monthly archive](https://services1.arcgis.com/W6gamXPYQeLXrdAd/arcgis/rest/services/Monthly_Permit_Locations/FeatureServer/0) and active permit layer on issue date and active status. The archive and live layer share a county publisher. The `EstimatedRetailValue` field is shown as the county estimate, and size is labeled as reported area under roof. The source does not establish a prime contractor.

[Cary development plans](https://data.carync.gov/explore/assets/developments/) and [building permit applications](https://data.carync.gov/explore/assets/permit-applications/) are collected in a separate planning pipeline. The town documents that one building application can produce multiple permits. Approval of a site or subdivision plan is shown with the town's approval evidence. Proposed lots and units stay outside issuance and construction counts.

[Johnston County's issued-by-date report](https://www.johnstonnc.gov/insp/content.cfm?pageid=92) provides the issuance date, work type, site address, subdivision, cost, area and contractor role. Its [permit-number lookup](https://www.johnstonnc.gov/insp/content.cfm?pageid=86) uses a search form. The collector reads the county's published CSV exports by residential work type and uses a bounded set of date-of-issuance reports to check cost, square footage, and completion. It links to the exact permit-number results. Conflicting results are held. Contractor fields can contain trade contractors, so the collector leaves the builder role blank.

## December 1 source checks

Four Harnett records were checked by individual feature against the county layer. SFD2611-0024, SFD2610-0056, SFD2606-0046, and BRES2610-0020 matched issue date, address, permit type, contractor field, and job value. The name is shown under the county's listed contractor role.

The Leland date search returned 107 residential matches spanning the 45-day window. The collector requests up to 20 town detail pages per run, including rechecks on subsequent days. Permits 20262724, 20262729, 20262730, and 20262738 showed explicit issue dates, new-home classifications, site addresses, General contact organizations, and construction costs. Release requires a matching detail page. Permit status is dated to the last detail check.

The Burlington residential reports cover the city's own permits. BR-26-0464 and BR-26-0443 matched issue date, work description, address, and reported contractor across the city's 7-day and 30-day reports. The 30-day report also lists individual townhome permits BR-26-0483, BR-26-0485, BR-26-0486, and BR-26-0487.

The Catawba one-day pilot matched BLDR-261130-10 in the November 30 report and BLDR-261125-03, BLDR-261125-07, and BLDR-261125-13 in the November 25 report with the county's wider report on permit number, scope, site address, contractor, and cost. The narrower report establishes the issue date.

Garner permits RNBP-26-0854, RNBP-26-0928, RNBP-26-0930, and RNBP-26-0945 matched the town's report and individual parcel-linked records on issuance and address. The individual structure entries identified new single-family dwellings and provided square footage. Each run checks up to eight town records before release, with rechecks prioritized for aging records.

| Expansion area | Official source checked | Remaining validation |
|---|---|---|
| Apex, Wake Forest, and Fuquay-Varina | [Apex MyServices](https://myservices.apexnc.org/lookup-record), [Wake Forest inspections](https://www.wakeforestnc.gov/inspections), and [Fuquay-Varina public search](https://esuite.fuquay-varina.org/eSuite.Permits/AdvancedSearchPage/AdvancedSearch.aspx) | Apex MyServices permits can be browsed by added date. Wake Forest and Fuquay-Varina support searchable permit lookup. A reliable issuance inventory remains needed for the three towns. |
| Alamance County outside Burlington | [County permit search](https://apps.alamance-nc.com/inspections/public/permitsearch.aspx) | Public lookup accepts address, permit number, owner, or contractor. A recurring dated issuance report is still needed. |
| Iredell County and Mooresville | [County public records search](https://selfservice.iredellcountync.gov/energov_prod/selfservice#/search) and [town public projects portal](https://mooresvillenc.geocivix.com/) | The county permit search returned an unexpected error in the public portal. The town's public plan-review list supplies stage dates. Both authorities still need a verified issuance inventory. |
| Buncombe County | [County permit summaries](https://recordarchive.buncombenc.gov/PERMITS/) and [county permit department](https://www.buncombenc.gov/424/Permits-Inspections) | The accessible October file contains township totals. The county's numbered permit reports remain to be validated. |

Apex moved new permit submissions into [MyServices](https://apexnc.org/2165/MyServices) on November 2, 2026. The town's separate development and occupancy GIS layers are usable for project activity. RES2026-1040, RES2026-1147, RES2026-1319, and RES2026-1048 matched the individual town GIS entries on address and certificate date. Hopson Gateway and New Hill Commons matched the town's approval entries on name, action and date. Certificate dates describe occupancy approval.

[Cary's public dataset](https://data.carync.gov/explore/assets/permit-applications/) includes a certificate date for some new residential construction. The project activity view shows eligible certificates across a rolling year and preserves the application identifiers. The same dataset defines Issue Date as the first permit issued when an application covers multiple permits. Cary's individual lookup presented a human verification challenge during the source check.

The Wake Forest map lists active cases such as RZ-22-01 at Wake Union Multifamily and SP-24-31 at Firebirds, with their town categories and individual GIS records. Source notes and map update dates are shown with the entries. A comparable inventory of actual building permit issue dates is still needed.

| Area | Official source checked | Result |
|---|---|---|
| Fayetteville | [Permit GIS](https://fayetteville.maps.arcgis.com/home/item.html?id=fe54417019c749ef83aa87d011e8649b) and [city permitting department](https://www.fayettevillenc.gov/City-Departments/Development-Services/Permitting-Inspections) | The dated city CSV editions extend through November 21, 2026. They omit each record’s issue date. The department offers an anonymous guest lookup for individual projects. Weekly report entries appear in the separate planning view. |
| Chatham County | [Central Permitting](https://www.chathamcountync.gov/government/departments-programs-a-h/central-permitting-inspections) and [county OpenGov GIS](https://gisservices.chathamcountync.gov/projects/rest/services/OpenGov/Chatham_OpenGov/MapServer) | Monthly issuance reports are advertised, but a current usable report could not be retrieved. Dated major, minor, and conservation subdivision entries from the county GIS are published in the planning pipeline. Their original development dates and dwelling figures come from that layer. |
| Mecklenburg / Charlotte | [Official downloadable building permit CSV](https://data.charlottenc.gov/api/download/v1/items/645eba06f0af44e5ac5d40ffc69d81e6/csv?layers=0) | Validated a 482,251-row export on disk. Its latest issuance is October 23, earlier than November 10 in the preserved snapshot. The offline importer reported the comparison and preserved the published archive. |
| Guilford County outside Greensboro and High Point | [County building permit GIS](https://gcgis.guilfordcountync.gov/arcgis/rest/services/Deveolpment_Tracking/Building_Permits/MapServer/0) | The GIS exposes application and finalization dates. The county’s [monthly issued-permit PDF archive](https://www.guilfordcountync.gov/government/departments-and-agencies/inspections) currently ends in December 2025. |
| Winston-Salem / Forsyth | [County permits-issued layer](https://terraweb.co.forsyth.nc.us/arcgis/rest/services/Planning_Inspection/Development_And_Permits/MapServer/0) | Latest issue date returned was December 30, 2021. |
| Cabarrus / Concord | [County current Accela GIS directory](https://location.cabarruscounty.us/arcgisservices/rest/services/Current_Accela_Permits) and [official Accela lookup](https://aca-prod.accela.com/CABARRUS/Cap/CapHome.aspx?TabName=Permits&module=Permits) | Public GIS exposes plan review. The permit lookup has no validated current bulk issuance feed. |
| Union County / Monroe area | [County public Evolve search](https://ucinspect.unioncountync.gov/evolvepublic/) | County-issued new single-family permits are live. The collector confirms the numbered permit detail and issue date, uses the county's labeled general-contractor role, and preserves the reported jurisdiction and site address. Monroe's separate issuing office still needs a validated source. |
| Onslow | [County weekly permit archive](https://www.onslowcountync.gov/Archive/42) | The linked weekly report covered September 12–15, 2016. The official residential GIS feed was also checked and was stale. |
| Asheville | [City permit viewer](https://simplicity.ashevillenc.gov/permits) | The public view lists permit applications and their statuses. No authoritative issuance date was validated. |
| Gaston | [County residential permit data](https://services6.arcgis.com/qnm8JRPoNeQjgcLi/arcgis/rest/services/BuildingPermits_2026/FeatureServer/0) | Despite the dataset title, the latest issuance was December 31, 2025. |
| Pitt / Greenville | [City EnerGov permit GIS](https://gisonline.greenvillenc.gov/arcgis/rest/services/Published2/MapServer/10) | The latest issue date returned was April 29, 2026. A fresher export and separate county coverage are needed. |

The Wake county collector restricts the district to `Wake County`, uses the county-published permit ID and record link, and holds matching Raleigh parcels. The issue-backed research record remains excluded. The county describes its role in unincorporated areas and under interlocal agreements in its [county inspections budget](https://s3.us-west-1.amazonaws.com/wakegov.com.if-us-west-1/s3fs-public/documents/2022-05/Wake%20County%20FY23%20Recommended%20Budget_0.pdf#page=148).

## December 1 access rechecks

- **Union County.** Permits 202607967, 202607929, 202607952, and 202607974 matched the dated index and numbered county detail on issue date and new-home work code. The index supplies the site address and the detail supplies the general-contractor role when listed, subdivision, and heated and unheated area. Current permit status and construction cost were unavailable on the sampled details. [County permit search](https://ucinspect.unioncountync.gov/evolvepublic/)

- **Fayetteville.** The city posted eight recent weekly CSV editions containing 31 distinct ground-up building entries through the week ending November 21. The planning view preserves the reporting window. The guest portal redirected to the city landing page and presented the guest prompt again on public-project lookup, so the individual issue dates could not be corroborated. [City report index](https://www.fayettevillenc.gov/City-Departments/Development-Services/Permitting-Inspections) · [City guest lookup](https://fayetteville.idtplans.com/secure/client/public-projects)
- **Wake County.** The county district query screened 94 of 109 rows. Its newest qualifying issuance was November 13. The collector kept these rows outside the current permit feed. [Wake County permit layer](https://services1.arcgis.com/a7CWfuGP5ZnLYE7I/arcgis/rest/services/BuildingPermits/FeatureServer/0)
- **Durham.** The latest City and County reports available in the archive extended through October. The production runner continues to use the saved official report index with the live GIS match. A successful live archive scan now refreshes the stored index. [Durham reports](https://www.durhamnc.gov/308/Monthly-Construction-Activity-Reports)
- **Chatham County.** The county’s permit portal redirected to OpenGov’s service interruption page. The source for the seven recorded subdivision entries remained available. [County permit portal](https://chathamcountync.portal.opengov.com/) · [OpenGov status](https://www.opengovstatus.com/)
- **Winston-Salem / Forsyth.** BuildIT guest access requires hCaptcha. The separate county GIS reviewed earlier ends in 2021. [BuildIT guest access](https://buildit.cityofws.org/wsfcpermit/GuestAccess/Index)
- **Cabarrus / Concord.** The county’s PermitClerks GIS service exposes an APF Subdivisions layer. A current bulk issuance source is still needed. [County PermitClerks GIS](https://location.cabarruscounty.us/arcgisservices/rest/services/views/PermitClerks/MapServer)
- **Onslow.** The county’s linked Self Service addresses were both unreachable from this runtime. The public weekly archive and residential permit GIS reviewed earlier contained historical records. [County permit applications](https://www.onslowcountync.gov/171/Applications-Forms) · [Weekly archive](https://www.onslowcountync.gov/Archive/42)

## Chunk 7 investigation: additional sources (not live)

| Area | Official evidence | Status | Hold reason |
|---|---|---|---|
| Wake County | [Building Permits data catalog](https://catalog.data.gov/dataset/building-permits-ff506) and [GIS service](https://maps.wake.gov/arcgis/rest/services/Inspections/Building_Permits/MapServer/0) | Metadata probe staged | Verify issued-date field, local issuing jurisdiction, City of Raleigh overlap; service may be inaccessible from automation |
| Brunswick County | [Official permit report directory](https://brunswickcountync.gov/195/Permit-Reports) and [Permit Locations GIS](https://services1.arcgis.com/W6gamXPYQeLXrdAd/arcgis/rest/services/Permit_Locations/FeatureServer/0) | Metadata probe staged | Published `DateIssued` is **text**, not a proper GIS date. Need format and status validation; `SubContractor` is **not** a general contractor field |
| Cabarrus County | [Accela permit search](https://aca-prod.accela.com/CABARRUS/Cap/CapHome.aspx?TabName=PERMITS&module=Permits) and [GIS Plan Reviews layer](https://location.cabarruscounty.us/arcgisservices/rest/services/Current_Accela_Permits/Plan_Reviews/MapServer/0) | Metadata probe staged | Accessible GIS layer includes `B1_FILE_DD` and `B1_APPL_STATUS_DATE`, not an authoritative building-permit issue date |
| Johnston County | [County-issued permit search by work type/date](https://www.johnstonnc.gov/insp/Worktypelookup.cfm) | Manual-source candidate only | Official web form reports work type, date, contractor and valuation, but no validated API/automated feed yet |

Read-only staging probes are implemented in `src/probe_sources.py` and run without enabling any of these counties. They write `public/data/source_probes.json` once the revised workflow completes.

## Chunk 10 official release-gate sources

- **Wake planning jurisdiction polygon layer:** https://maps.wake.gov/arcgis/rest/services/Jurisdictions/Jurisdictions/MapServer/1 . Government maintained dataset explicitly includes municipal corporate limits and extra-territorial planning jurisdiction. Its `JURISDICTION` attribute distinguishes `RALEIGH` from other named city planning areas. It is not by itself proof of which office issued the building permit.
- **Raleigh ETJ explanation:** https://raleighnc.gov/planning/services/annexations/extraterritorial-jurisdiction-etj . City confirms Raleigh planning and building regulations extend outside city limits in the ETJ.
- **Brunswick county's filtered residential-new-home archive:** https://brunswickcountync.gov/195/Permit-Reports . Official site links to `Monthly Permit Locations` filtered to `ProjectType=Residential`, `PermitStatus=Active`, `PermitType` values `NEW HOME`, `RESIDENTIAL MODULAR` and `TOWNHOME`. The filter is a candidate-screening aid, not confirmation of individual permit issuance.
- **Brunswick development pipeline context:** https://brunswickcountync.gov/1008/Development-Dashboards-Maps . Official residential and commercial development dashboards are updated monthly; municipal coverage is explicitly incomplete.

`src/validate_chunk10.py` runs **read-only** bounded Wake polygon checks and Brunswick new-home record sampling. **Neither feed is enabled automatically**, regardless of pilot results. Null/ambiguous boundary results, future dates, missing GC information and records that cannot be independently checked remain blocked.

## Next integrations
Guilford County beyond Greensboro, Brunswick, Cabarrus, Johnston, Buncombe/Asheville.

## Qualification policy
- Require actual issue date; never substitute application date.
- Remove pending/void/withdrawn/expired, renovation, additions and trade permits.
- Treat published records as screened candidates until manually checked.
- Keep field-level source citations and track errors rather than silently claiming full coverage.

## Chunk 4 source-quality checks

- Current published screening baseline (November 12, 2026): Raleigh 781 of 3,005; New Hanover County 813 of 21,445; Mecklenburg 7 of 1,729. These are **candidate** records, not verified projects. Greensboro numbers are pending its first successful query.
- Mecklenburg's issue-date, work-type, permit-type and construction-type field **names exist** in its official ArcGIS layer. The seven-record result alone is insufficient to conclude low development activity or broken code. Diagnostics now record top status, work, permit-type and rejection reason counts for follow-up.
- `public/data/diagnostics.json` will contain aggregated status/type/rejection counts after the next successful collector run; it does not publish rejected permit addresses or other record-level rejection data.
- Raleigh and Wake City/County permit overlap remains a **blocker for adding Wake**. Wake and Durham remain paused.
- Independent permit-by-permit verification was not possible from the available live query interface in this session. Do not present the counts as audited leads.
