# North Carolina Construction Intelligence

Public permit-intelligence dashboard for screened **newly issued** single-family, multifamily, and commercial construction opportunities.

## Current market coverage

| Jurisdiction | Status | Note |
|---|---|---|
| Raleigh | Collector configured | Issued-past-180-days GIS service |
| New Hanover County | Collector configured | Published issue-date/work-class schema; GIS monthly refresh |
| Mecklenburg County / Charlotte | **Historical snapshot only — live API polling disabled** | 701 preserved records as of Nov 12, 2026; County commercial open-data policy requires locally hosted downloads |
| Greensboro | Collecting | 879 screened candidates from the November 12 refresh |
| Wake County | Scoped county collector with freshness hold | Uses the replacement official feed. Current source cutoff determines publication |
| Durham City and County | Monthly reports plus GIS | Issued-building reports joined to the current Durham GIS by date and permit number |
| Fayetteville | Weekly building report view | City CSV scope, cost, and report periods. Individual issue dates are unavailable |
| Cary | Planning and application collector | Approved plans and applications have a separate pipeline view |
| Chatham County | Recorded subdivision GIS entries | Shown in the planning pipeline. Building issuance data is still unavailable |
| Johnston County | Published issuance exports | Recent residential permits with bounded details from county reports |
| High Point | City-issued construction permits | Published new-structure records and certificate dates |
| Brunswick County | Official active-building permits | County-issued residential scope. The published name is not a verified GC field |
| Holly Springs | Monthly issued-permit workbook and CityView | Individual town-issued single-family homes and townhomes, including sites with Apex mailing addresses |
| Alamance County | County building-inspections GIS | County-issued detached homes and townhomes. The City of Burlington has its own collector |
| Guilford County | Public Civic Access issue-date search | County-issued single-family homes and townhouses. Greensboro and High Point city permits have separate collectors |
| Pitt County | Public Civic Access issue-date search | County-issued new detached homes. The City of Greenville is a separate issuer |
| Pender County | Public PORT issue-date search | Explicit new single-family and commercial building permits with county-listed general contractors where the role identifies one business |
| Greenville | City Civic Access issue-date search | New single-family homes, individually numbered townhomes and qualifying commercial starts. The city source lists general contractors and area when available |

**Records are screened candidates with partial market coverage.** The live dashboard lists every production source and its current health. The scoped Wake County collector publishes when its issue dates meet the freshness threshold. Cary plans and building applications and Fayetteville weekly building reports appear on the planning and subdivision page. Fayetteville entries use the published date range and leave individual issuance dates blank. Mecklenburg records are published as a dated historical archive. [Source status](https://destrynielsen-maker.github.io/North-Carolina-Permit-/#sources) · [Planning and subdivision records](public/planning.html)

## Local development

```bash
python -m unittest discover -s tests -v
python src/collect.py
python -m http.server --directory public 8000
```

## GitHub Actions / Pages

The production workflow is scheduled every six hours at minute 17 UTC. It also runs on pushes to `main` and manual dispatch. Each successful refresh updates the dashboard, builder rankings, CSV export data, and all five RSS feeds at the existing links. Source collection follows the agencies’ reporting schedules and download limits. [Permit refresh workflow](.github/workflows/permits.yml) · [Run history](https://github.com/destrynielsen-maker/North-Carolina-Permit-/actions/workflows/permits.yml)

To run the bounded research probes, manually dispatch the same workflow with the research option enabled. The results are attached to the run as the official-source-research artifact.

**Enable Pages:** Repository → **Settings** → **Pages** → **Build and deployment** → **Source: GitHub Actions**. After enabling, use the **Actions** tab to run `North Carolina permit refresh and deploy` if the initial push didn't deploy.

Dashboard URL (after successful deployment): https://destrynielsen-maker.github.io/North-Carolina-Permit-/

Every successful refresh writes `public/data/diagnostics.json`, aggregated work types, permit types, statuses, and rejection reasons to diagnose undercounting. These aggregate diagnostics contain no rejected permit addresses.

Source health reports the last attempt, last usable scan, most recent source issuance, and counts of first-seen records. A successful HTTP request does not refresh a source's issuance date. Records missing from a scan, retained after a failure, or held in the Mecklenburg snapshot remain accessible through their permit links and historical filters. They stay out of the current opportunities and feeds.

Planning records also retain their original IDs and official dates when a successful source refresh no longer returns them. `collection_mode`, `first_seen_utc`, and `last_seen_utc` use the same collection-provenance convention as issued permits; unknown observation dates stay null. A returned planning row is `current_scan`, an absent row is `historical_record`, and rows carried through a failed refresh are `retained_source_error`. These labels describe collection, not a new government status. The planning page and matching CSV export distinguish historical or retained rows, preserve their last-reported status, and include known collection times. Legacy Fayetteville report rows accumulated across scans, so a source-level refresh time is not used as a per-row observation time. Until a later scan observes them individually, legacy accumulated rows use `legacy_snapshot` (or `retained_source_error` after a failed source refresh) and stay outside the latest-scan view. An unknown first-retention time also remains null across repeated failures.

This corrects an existing snapshot-replacement issue discovered on December 12, 2026: eight Apex certificates aged beyond the 120-day window and one Cary application aged beyond the 365-day window. Those nine public rows were recovered from Pages artifact **16615974527**, produced by [run 48974221544](https://github.com/destrynielsen-maker/North-Carolina-Permit-/actions/runs/48974221544). The artifact's `data/planning.json` is byte-identical to [data commit 6d0cf900cab796ef2426e51880f2e024ed910659](https://github.com/destrynielsen-maker/North-Carolina-Permit-/blob/6d0cf900cab796ef2426e51880f2e024ed910659/public/data/planning.json), SHA-256 `c0f79c33f7bdaaba39cc5258633ccec723575cea0a149a70975844938e092451`. Every original field, evidence URL, and official date was preserved. Their last known observation remains the preceding successful source scan, `2026-12-11T18:30:36.318768+00:00`; the later `retained_since_utc` records the first known omission, not a new observation. Source query windows, refresh schedules, issued-permit collection, and publisher access holds are unchanged.

The recent feeds use official issue dates and link to the sales detail page. Each item retains an official source reference. Top Opportunities ranks recently issued projects by recency, source-reported construction progress, project size or valuation, and listed contractor information. Completed and closed permits and records with a final inspection have their own filter. The purchasing-stage indicators describe the evidence available for outreach timing.

The Durham City-County collector uses published reports for site and contractor and checks agency GIS for issue date, status and building cost. If the reports are inaccessible from Actions, collection falls back to the [downloaded report index](sources/durham-report-index.json). Actions saves newer report indexes when its archive downloads and GIS joins succeed. If the archive is inaccessible from Actions, refresh the index with `python src/durham_reports.py` from an environment with ordinary access. Source health reports the latest report issuance date.

The [December 1 official-record spot checks](public/data/record_verifications.json) cover four permits each for Raleigh, Greensboro, and New Hanover County. The check compares permit number, issue date, construction classification, contractor field, address, issuing-agency status, and valuation. A spot-check status applies only to the labeled record fields. It does not certify a contractor license or establish purchase commitments.


Chunk 6 also adds a **non-destructive** `public/data/overlap_audit.json` for exact cross-source permit-number collisions (no automatic merges), and safely consolidates contractor spelling, punctuation and license-label variants in builder rollups while retaining original aliases. Wake County remains disabled until its issuer and duplicate coverage are confirmed.

Chunk 7 generates **[time-window builder rankings](public/data/builder_rankings.json)** (ranked by screened issued permits in the last 90/30 days, with aliases, category mix and average valuation), a **[24-permit manual QA queue](public/data/qa_samples.json)** with source-level query links, and **[read-only source schema probes](public/data/source_probes.json)** for Wake, Brunswick and Cabarrus once the next workflow run completes. The QA samples are **not independently verified**. The dashboard includes a top-20 builder leaderboard.

See [source directory](docs/SOURCE_DIRECTORY.md) and [Chunk 7 checkpoint](docs/CHUNK_7_VALIDATION.md) for government data URLs, verification evidence, and coverage caveats.

## Official permit-detail links

For Greensboro, the permit number in the dashboard now opens the city's public **Building Permit Query** page at `https://bisched.greensboro-nc.gov/frmBuildingPermitView.aspx?bldgPermitNumber=<PermitNum>`. This pattern is documented by publicly accessible city permit pages; individual new permit pages still need to be spot-checked in a browser. The original ArcGIS layer remains as `source_url` for provenance. Greensboro's GIS lookup uses the official permit number. The City can reassign internal GIS row IDs when it refreshes the layer. Retained records stay available when the City removes a row or clears a current issue-date field, so the GIS lookup can show less information than the retained snapshot. Other jurisdictions continue linking to their published source unless a supported direct-permit URL format is verified.

RSS items, CSV exports and the QA queue also use or expose the Greensboro direct-link field after a successful data refresh.

### Historical contractor roles reviewed December 17, 2026

The [review manifest](reviews/historical-contractor-roles.json) covers 120 retained permits with a contractor name already on file. The review matched each city permit number once, checked the official issue date and jobsite, and required the exact same named contractor. The [Greensboro Building Permits layer](https://gis.greensboro-nc.gov/arcgis/rest/services/EngineeringInspections/BuildingPermits_MS/MapServer/6) identified a building contractor in `Contractor` on 30 records issued November 13–26, 2025. Owner-performed work and placeholders were excluded. The [Raleigh Building Permits archive](https://data.raleighnc.gov/datasets/bdfad82b15344d37beb28d7f90b6c4be) identified a contractor company in `contractorcompanyname` on 90 records issued May 18–October 20, 2026. A permit-number query in the archive keeps the official record accessible after the 180-day layer rolls forward.

Each digest binds the permit identity, jurisdiction, date, address, contractor, original source and recorded status. The collector fills only missing historical roles on an exact match. It leaves four Raleigh contractor conflicts and 29 unconfirmed New Hanover roles unresolved. These records remain historical and do not enter current builder rankings or RSS. A contractor listing alone establishes neither the general contractor nor a purchasing relationship.

## Chunk 10 — staged jurisdiction and new-home research

The new `src/validate_chunk10.py` reads a bounded sample of Wake issued new-dwelling permits and queries the official Wake planning-jurisdiction polygons for Raleigh ETJ overlap evidence. Separately, it samples the county's own Brunswick Residential New Home permit categories while rejecting future and unparseable dates. Results are aggregate-only and should appear in `public/data/chunk10_validation.json` after a successful workflow run.

**No Wake or Brunswick records are promoted automatically.** Planning jurisdiction is not proof of building-permit issuer, and Brunswick's source does not expose a verified prime contractor. Details and release gates: [Chunk 10 checkpoint](docs/CHUNK_10_VALIDATION.md).

## Chunk 12 — Wake record links and Brunswick builder attribution

Wake's GIS permit links reference an older EnerGov host, while current county instructions use `https://wakecountync-energovpub.tylerhost.net/apps/selfservice`. The project **does not** rewrite old permit-specific URLs without independently verifying the corresponding record. The dashboard now links to the current official public search.

Brunswick's mapped source exposes `SubContractor`, not a confirmed prime/general contractor. Do not add those names to builder rankings. The dashboard links to the official Brunswick portal and new-home permit reports for manual research.

The [Chunk 12 validation report](docs/CHUNK_12_VALIDATION.md) describes the safeguards. A read-only `public/data/chunk12_validation.json` report will summarize Wake URL shapes (without permit IDs) and Brunswick GIS field evidence after a successful workflow refresh.

## Chunk 13 — research-only permit review

The dashboard includes a separate **County research queue — NOT published leads** table. It shows a bounded set of Wake and Brunswick candidate permit numbers with government GIS exact-permit queries plus the current official public search sites. It does not convert older Wake links into unverified new portal deep links or assign Brunswick subcontractors as primary homebuilders.

The queue is created in `public/data/chunk13_review_queue.json` by `src/review_chunk13.py` when the workflow runs successfully. All rows have `included_in_sales_leads=false` and require separate manual issuer, date and prime-builder verification. The production dashboard and RSS draw current permits from the enabled sources. The separate Brunswick residential collector excludes projects held in the issue-backed review queue. See [Chunk 13 notes](docs/CHUNK_13_VALIDATION.md).

## Chunk 15 — manual verification issue drafts

The **Start verification** links in the County Research Queue open a prefilled GitHub issue draft with exact official GIS feature evidence, the county's public portal search, and a reviewer checklist for actual issuer and prime builder. This is a **human-only** workflow: no issue submission, lead approval, source activation or record promotion happens automatically.

Details, limitations and release criteria are in [Chunk 15 validation](docs/CHUNK_15_VALIDATION.md). Wake and Brunswick remain research-only.

## Chunk 17 — evidence-gated human review decisions

The [manual decision ledger](reviews/decisions.json) starts with both issue-backed Wake and Brunswick records marked **pending**. Its [validation rules](src/compile_reviews.py) reject unsupported confirmation claims, including missing official record-specific evidence, issuing authority, licensed primary GC, reviewer attestations, or duplicate resolution.

GitHub Actions generates `public/data/review_status.json`. The dashboard shows these curated review states separately from GIS consistency. **No review decision automatically enables a county or publishes leads**, including a human-marked `confirmed` decision. The workflow deliberately holds every reviewed record for a separate, future explicit release decision. Details: [Chunk 17 validation](docs/CHUNK_17_VALIDATION.md).

## Chunk 18 — release-readiness audit

The [release-readiness report](public/data/release_readiness.json) lists evidence and source-approval blockers for the manually reviewed Wake and Brunswick permits. It is generated by [src/audit_release_readiness.py](src/audit_release_readiness.py) after the curated review compiler, and uses a **fail-closed** check against source records, GitHub issue IDs and evidence rules.

**No review confirmation automatically approves a lead or enables a county**. The dashboard displays the blocked reasons in its separate research queue. See [Chunk 18 checkpoint](docs/CHUNK_18_VALIDATION.md).

## Sales-ready permit details

The **Construction opportunities** table now opens our own consistent, mobile-friendly [permit detail page](public/permit.html) for each permit. It displays the site, project scope, issuance date, value, builder and official contact details (when published), followed by an **Official Permit** link when supported and a separate **Original government GIS source** link.

The collector preserves Raleigh's publicly listed contractor phone, email, license, doing-business-as, business address, project name, square footage, stories and housing units. Other jurisdictions retain their available fields without guessing missing business contacts. CSV exports now include a direct link to the formatted permit, official permit-detail URL, government record URL and business contacts when available.

The primary view is **our own permit.html**, not a generic ArcGIS layer; the agency link remains as provenance. [Implementation and source-field coverage](docs/SALES_PERMIT_DETAILS_V1.md).

## Sales rollout — field completeness and CI diagnostics

The detailed sales view now supports official **Raleigh** contractor phone/email/license/address, **New Hanover** project name/square footage and a distinctly labeled project contact, plus **Mecklenburg/Charlotte** project name and project number. Missing fields stay unavailable; a project contact must not be presumed to be a general contractor.

The [sales contact coverage report](public/data/sales_field_coverage.json) is generated on a successful permit refresh and reports counts of records with source-published contact and project details, grouped by jurisdiction. The [CI test diagnostics](public/data/ci_test_status.json) records test pass/fail results even when tests block collection. In case of a failed run, see the failing test name and correct it before relying on new data. Details: [sales rollout checkpoint](docs/SALES_DETAIL_ROLLOUT_CHUNK2.md).

## Charlotte / Mecklenburg sales-research workflow

For the **Mecklenburg County / Charlotte** permits, the selected official GIS layer does not contain an explicit building contractor field. The sales detail page therefore shows **builder not listed**, never guesses a homebuilder from a property owner. New sourced details include subdivision, parcel number, tax jurisdiction, project phase, and heated/unheated/total area when present.

To find the actual GC, the page now provides the county's [Permit and Plan Review Status Portal](https://gis.mecklenburgcountync.gov/meck-accela/) and [Building Permits Issued Daily contractor-filterable report](https://code.mecknc.gov/node/1041); the salesperson can copy the permit number and research the exact project. A separate [NC licensing-board search](https://portal.nclbgc.org/Public/Search) is available when a builder has been named in the original source; a license search is not treated as a verified GC/project match.

The main dashboard can filter **Builder missing — research** and offers direct county portal research on Charlotte rows. Contact availability and builder fields are intentionally separate. See [Mecklenburg source and implementation notes](docs/MECKLENBURG_SALES_RESEARCH.md).

## Mecklenburg historic snapshot and commercial reuse policy

Mecklenburg County's [official GIS reuse policy](https://maps.mecklenburgcountync.gov/openmapping/index.html) permits commercial reuse of downloaded copies, but prohibits commercial products from continuously querying the county's live GIS API/map services. Therefore this project's scheduled Mecklenburg API polling has been **disabled**.

**2,473 current screened permits** remain across Raleigh, New Hanover County and Greensboro; **701 Charlotte/Mecklenburg records** remain in a frozen, explicitly dated historical snapshot. The dashboard defaults to current records but lets salespeople include archived Charlotte permits for research. Archived data never enters new-permit RSS or current builder rankings.

The next Mecklenburg update must use official downloaded [Accela Building Permits](https://maps.mecklenburgcountync.gov/openmapping/data.html) files, locally hosted and processed, with source and builder-role validation. See [snapshot and compliance checkpoint](docs/MECKLENBURG_SNAPSHOT_COMPLIANCE.md). The earlier contractor-rich ArcGIS pilot was withdrawn after identifying its source as Anaheim, California, not North Carolina.

## Data quality rules

- Authoritative **issued** date required; never substitute application date.
- Reject pending/canceled/voided, renovations, trade-only and other non-ground-up permits.
- Keep permit identifiers, official source URLs and per-source errors.
- Retain previous successfully collected records if a source fails; mark failed sources accordingly.
- Do not infer builder/contractor where the government feed lacks it.
