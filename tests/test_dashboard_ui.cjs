const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');

async function page(name, records, search = '') {
  let exported, copied;
  class Node {
    constructor(tag = 'div') { this.tagName = tag.toUpperCase(); this.children = []; this.events = {}; this.dataset = {}; this.value = ''; this.style = {}; this.classList = {toggle() {}}; }
    set textContent(value) { this.text = String(value); this.children = []; }
    get textContent() { return (this.text || '') + this.children.map(child => typeof child === 'object' ? child.textContent : String(child)).join(''); }
    append(...children) { this.children.push(...children); }
    appendChild(child) { this.append(child); return child; }
    replaceChildren(...children) { this.text = ''; this.children = children; }
    setAttribute(name, value) { this[name] = value; }
    removeAttribute(name) { delete this[name]; }
    addEventListener(type, listener) { this.events[type] = listener; }
    add(option) { this.children.push(option); }
    insertRow() { return this.appendChild(new Node('tr')); }
    insertCell() { return this.appendChild(new Node('td')); }
    click() { this.events.click?.call(this); }
  }
  class PageURL extends URL {
    static createObjectURL(blob) { exported = blob; return 'blob:local-test'; }
    static revokeObjectURL() {}
  }
  const nodes = new Map(),get = id => { if (!nodes.has(id)) nodes.set(id, new Node()); return nodes.get(id); };
  get('freshness').value = 'all'; get('score').value = '0';
  const window = {addEventListener() {}}, geographic = {city: '', clear() { this.city = ''; }, setRecords() {}, matches: () => true};
  const context = vm.createContext({window, document: {body: new Node('body'), getElementById: get, createElement: tag => new Node(tag), querySelectorAll: () => []},
    URL: PageURL, URLSearchParams, Intl, Blob, location: {href: 'https://example.test/' + name + search, search},
    navigator: {clipboard: {writeText: async value => { copied = value; }}}, alert() {},
    Option: function(text, value) { return {text, value}; }, PermitGeography: {mount: () => geographic}, renderSourceStatus() {},
    fetch: async url => ({ok: true, json: async () => ['data/permits.json', 'data/planning.json'].includes(url) ? records : {sources: [], builders: [], permits: [], issues: []}})});
  for (const script of ['permit-ui-v1.js', 'permit-links.js']) {
    vm.runInContext(fs.readFileSync(path.join(root, 'public', script), 'utf8'), context);
    context.PermitUI = window.PermitUI; context.PermitLinks = window.PermitLinks;
  }
  for (const match of fs.readFileSync(path.join(root, 'public', name), 'utf8').matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g)) {
    vm.runInContext(match[1], context, {filename: name});
  }
  await new Promise(resolve => setImmediate(resolve));
  return {get, policy: window.PermitLinks, geographic, exported: () => exported, copied: () => copied,
    fire(id, type = 'click') { get(id).events[type].call(get(id)); }};
}

function record(index, mode = 'current_scan') {
  const number = String(202610000 + index);
  return {id: 'greensboro:' + number, permit_number: number, jurisdiction: mode === 'historic_snapshot' ? 'Mecklenburg County / Charlotte' : 'Greensboro',
    issued_date: new Date().toISOString().slice(0, 10), category: 'Single Family', address: 'Published address ' + index,
    description: '<b>Literal published description</b> '.repeat(20), score: 80, record_stage: 'issued', status: 'Issued', collection_mode: mode,
    contractor: '', contractor_phone: '', contractor_email: '', valuation: 0, housing_units: null,
    first_seen_utc: '2026-11-01T00:00:00Z', last_seen_utc: '2026-12-12T00:00:00Z',
    permit_detail_url: 'https://bisched.greensboro-nc.gov/frmBuildingPermitView.aspx?bldgPermitNumber=' + number,
    source_record_url: 'https://gis.greensboro-nc.gov/arcgis/rest/services/EngineeringInspections/BuildingPermits_MS/MapServer/6/query?' + new URLSearchParams({where: 'PermitNum = ' + number}),
    source_url: 'https://gis.greensboro-nc.gov/arcgis/rest/services/EngineeringInspections/BuildingPermits_MS/MapServer/6'};
}

function nodesOf(node, tag) { return [node, ...node.children.filter(child => typeof child === 'object').flatMap(child => nodesOf(child, tag))].filter(child => !tag || child.tagName === tag.toUpperCase()); }

test('current, retained, archive and all totals match the displayed result; pagination and CSV expose every ID', async () => {
  const records = Array.from({length: 315}, (_, index) => record(index, index < 200 ? 'current_scan' : index < 275 ? 'historical_permit' : 'historic_snapshot'));
  records[0].valuation = 123.45;
  records[1].valuation = null;
  records[2].category = 'Residential';
  records[3].score = null;
  const b = await page('index.html', records);
  assert.equal(b.get('published').textContent, '315');
  assert.equal(b.get('total').textContent, '315');
  assert.equal(b.get('days').value, '');
  assert.equal(b.get('other-count').textContent, '1');
  assert.equal(b.get('valuation').textContent, '$123.45');
  assert.equal(b.get('valuation-coverage').textContent, 'Value reported for 314 of 315 records');
  b.get('freshness').value = 'current'; b.fire('freshness', 'input');
  assert.equal(b.get('total').textContent, '200');
  assert.match(b.get('resultSummary').textContent, /200 matching permits · Showing 1–150/);
  b.get('freshness').value = 'retained'; b.fire('freshness', 'input');
  assert.equal(b.get('total').textContent, '75');
  assert.match(b.get('totalLabel').textContent, /historical \/ retained/);
  assert.equal(b.get('rows').children.length, 75);
  b.get('freshness').value = 'historic'; b.fire('freshness', 'input');
  assert.equal(b.get('total').textContent, '40');
  b.fire('showAll');
  assert.equal(b.get('total').textContent, '315');
  assert.equal(b.get('freshness').value, 'all'); assert.equal(b.get('days').value, '');
  const ids = [];
  for (let index = 0; index < 3; index++) {
    ids.push(...nodesOf(b.get('rows'), 'a').filter(link => link.textContent === 'View details').map(link => new URL(link.href, 'https://example.test').searchParams.get('id')));
    if (index < 2) b.fire('nextPage');
  }
  assert.deepEqual(ids.sort(), records.map(item => item.id).sort());
  assert.match(b.get('resultSummary').textContent, /Showing 301–315/);
  b.fire('export');
  const csv = await b.exported().text();
  assert.equal(csv.trim().split('\r\n').length, 316);
  assert.match(csv, /HISTORIC SNAPSHOT - NOT A CURRENT LEAD/);
  assert.match(csv, /maps.mecklenburgcountync.gov\/openmapping\/data.html/);
  b.get('search').value = 'no match'; b.fire('search', 'input');
  assert.equal(b.get('total').textContent, '0');
  assert.equal(b.get('valuation').textContent, '—');
  assert.equal(b.get('export').disabled, true);
  assert.match(b.get('resultSummary').textContent, /0 matching permits · Showing 0–0/);
  b.fire('showAll');
  b.fire('top');
  assert.equal(b.get('score').value, '60');
  assert.equal(b.get('top')['aria-pressed'], 'true');
  assert.equal(b.get('totalLabel').textContent, 'Matching top opportunities');
  assert.match(b.get('dateWindow').textContent, /Minimum score: 60\+/);
  b.fire('showAll');
  assert.equal(b.get('mobile-sort').value, 'issued_date:-1');
});

test('historic navigation excludes all live GIS and known permit IDs are checked in every evidence field', async () => {
  const p = record(0), b = await page('index.html', [p]);
  const historic = {...p, collection_mode: 'historic_snapshot', jurisdiction: 'Mecklenburg County / Charlotte',
    source_url: 'https://meckgis.mecklenburgcountync.gov/server/rest/services/BuildingPermits/FeatureServer/0',
    source_record_url: 'https://meckgis.mecklenburgcountync.gov/server/rest/services/BuildingPermits/FeatureServer/0/query?where=OBJECTID%3D1'};
  const links = b.policy.forRecord(historic);
  assert.equal(links[0].url, 'https://maps.mecklenburgcountync.gov/openmapping/data.html');
  assert.equal(links.some(link => /FeatureServer|MapServer|meckgis/.test(link.url)), false);
  assert.equal(links.every(link => !link.individual), true);
  const wrong = {...p, permit_detail_url: record(1).permit_detail_url, source_record_url: record(1).permit_detail_url};
  assert.equal(b.policy.forRecord(wrong).some(link => link.individual), false);
  const wrongGis = {...p, permit_detail_url: '', source_record_url: record(1).source_record_url};
  assert.equal(b.policy.forRecord(wrongGis).some(link => link.individual), false);
  const johnston = {...p, permit_number: '123456', permit_detail_url: '', source_url: '', source_record_url: 'https://www.johnstonnc.gov/insp/permit_by_apno.cfm?PermitNum=654321'};
  assert.equal(b.policy.forRecord(johnston).length, 0);
  assert.equal(b.policy.forRecord({...p, permit_detail_url: '', source_record_url: '', source_url: 'https://agency.example/?AuthToken=secret'}).length, 0);
});

test('the local detail page preserves every published field and the full description, with a working copy summary', async () => {
  const p = {...record(0), id: 'greensboro:202610000/extra?key&value', extra: {flag: false, absent: null, values: [0, 'published']}};
  const b = await page('permit.html', [p], '?id=' + encodeURIComponent(p.id));
  assert.equal(b.get('page').style.display, 'block');
  assert.equal(b.get('description').textContent, p.description);
  const all = b.get('collected-fields').textContent;
  for (const key of Object.keys(p)) assert.ok(all.includes(key), key);
  assert.match(all, /"flag": false/); assert.match(all, /"absent": null/);
  assert.equal(nodesOf(b.get('collected-fields'), 'b').length, 0);
  assert.equal(nodesOf(b.get('sourcelinks'), 'a')[0].href, p.permit_detail_url);
  b.fire('copy'); await new Promise(resolve => setImmediate(resolve));
  assert.match(b.copied(), /Source: https:\/\/bisched.greensboro-nc.gov/);
  assert.ok(b.copied().includes(p.description));
});

test('all retained published records have labelled navigation without changing their ID or source URL', async () => {
  const data = JSON.parse(fs.readFileSync(path.join(root, 'public/data/permits.json'), 'utf8'));
  const b = await page('index.html', []);
  for (const record of data) {
    const before = JSON.stringify(record), links = b.policy.forRecord(record);
    assert.ok(links.length, record.id);
    if (record.collection_mode === 'historic_snapshot') assert.equal(links.some(link => /FeatureServer|MapServer|meckgis/.test(link.url)), false, record.id);
    assert.equal(JSON.stringify(record), before);
  }
});

test('planning history is visible and separately filterable without presenting its last status as current', async () => {
  const common = {jurisdiction: 'Cary', record_stage: 'building_permit_application', source_status: 'In Review',
    application_date: '2025-12-11', source_record_url: 'https://data.carync.gov/api/explore/v2.1/catalog/datasets/permit-applications/records?where=permitnum%3D%2726-00005250%27'};
  const records = [
    {...common, id: 'current', title: 'Current application', collection_mode: 'current_scan'},
    {...common, id: 'historical', title: 'Archived <b>application</b>', collection_mode: 'historical_record',
      last_seen_utc: '2026-12-11T18:30:36+00:00', retained_since_utc: '2026-12-12T16:43:50+00:00'},
    {...common, id: 'error', title: 'Source error record', collection_mode: 'retained_source_error', last_seen_utc: null}
  ];
  const b = await page('planning.html', {records, sources: {Cary: {state: 'collected', last_success_utc: '2026-12-12T16:43:50+00:00'}}});
  assert.equal(b.get('rows').children.length, 3);
  assert.equal(b.get('count').textContent, 'Published 3 · Observed in latest checks 1 · Historical / retained 2 · Matching 3');
  const history = b.get('rows').children[1].textContent;
  assert.match(history, /Historical record · absent from the latest scoped scan/);
  assert.match(history, /Last reported status: In Review/);
  assert.match(history, /Current project status has not been reverified/);
  assert.match(history, /Applied 2025-12-11/);
  assert.match(history, /Last collected 2026-12-11T18:30:36\+00:00/);
  assert.equal(nodesOf(b.get('rows'), 'b').length, 0);
  assert.match(b.get('rows').children[2].textContent, /Last collection date not recorded/);
  b.get('collection').value = 'current'; b.fire('collection', 'input');
  assert.equal(b.get('rows').children.length, 1);
  assert.match(b.get('rows').textContent, /Current application/);
  b.get('collection').value = 'retained'; b.fire('collection', 'input');
  assert.equal(b.get('rows').children.length, 2);
  b.fire('export');
  const csv = await b.exported().text();
  assert.equal(csv.trim().split('\r\n').length, 3);
  assert.match(csv, /"collection_status","collection_mode","first_seen_utc","last_seen_utc","retained_since_utc"/);
  assert.match(csv, /Historical record - current project status unverified/);
  assert.match(csv, /Retained after source error - current project status unverified/);
  assert.match(csv, /"2026-12-11T18:30:36\+00:00"/);
  assert.match(csv, /"2025-12-11"/);
  assert.match(csv, /"In Review"/);
  assert.doesNotMatch(csv, /Current application/);
  b.get('search').value = 'Archived'; b.fire('search', 'input');
  assert.equal(b.get('rows').children.length, 1);
  b.get('search').value = 'no match'; b.fire('search', 'input');
  assert.match(b.get('count').textContent, /Matching 0$/);
});

test('legacy planning rows from a failed source stay out of the latest-scan view', async () => {
  const b = await page('planning.html', {records: [{id: 'legacy', jurisdiction: 'Fayetteville', title: 'Published report',
    record_stage: 'building_report_entry', source_status: 'Published weekly report', report_period_start: '2026-11-15', report_period_end: '2026-11-21'}],
    sources: {Fayetteville: {state: 'retained', last_success_utc: '2026-12-01T19:59:27+00:00'}}});
  assert.match(b.get('rows').textContent, /Retained after a source error/);
  assert.match(b.get('rows').textContent, /Last collection date not recorded/);
  assert.doesNotMatch(b.get('rows').textContent, /Last collected 2026-12-01/);
  assert.match(b.get('rows').textContent, /Report period 2026-11-15 to 2026-11-21/);
  b.get('collection').value = 'current'; b.fire('collection', 'input');
  assert.equal(b.get('rows').children.length, 0);
  assert.match(b.get('count').textContent, /Published 1 .* Historical \/ retained 1 · Matching 0/);
});

test('legacy accumulated reports are not presented or exported as latest-scan observations', async () => {
  const b = await page('planning.html', {records: [{id: 'legacy-success', jurisdiction: 'Fayetteville', title: 'Earlier published report',
    record_stage: 'building_report_entry', source_status: 'Published weekly report', report_period_start: '2026-11-15', report_period_end: '2026-11-21'}],
    sources: {Fayetteville: {state: 'collected', last_success_utc: '2026-12-12T16:43:50+00:00'}}});
  assert.match(b.get('rows').textContent, /Legacy report snapshot · latest scan inclusion unverified/);
  assert.match(b.get('rows').textContent, /Last collection date not recorded/);
  b.fire('export');
  const csv = await b.exported().text();
  assert.match(csv, /"legacy_snapshot"/);
  assert.doesNotMatch(csv, /2026-12-12T16:43:50/);
  assert.doesNotMatch(csv, /Observed in latest check/);
  b.get('collection').value = 'current'; b.fire('collection', 'input');
  assert.equal(b.get('rows').children.length, 0);
});
