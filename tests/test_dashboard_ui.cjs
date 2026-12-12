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
    click() { this.events.click?.call(this); }
  }
  class PageURL extends URL {
    static createObjectURL(blob) { exported = blob; return 'blob:local-test'; }
    static revokeObjectURL() {}
  }
  const nodes = new Map(),get = id => { if (!nodes.has(id)) nodes.set(id, new Node()); return nodes.get(id); };
  get('freshness').value = 'current'; get('score').value = '0';
  const window = {}, geographic = {city: '', clear() { this.city = ''; }, setRecords() {}, matches: () => true};
  const context = vm.createContext({window, document: {body: new Node('body'), getElementById: get, createElement: tag => new Node(tag), querySelectorAll: () => []},
    URL: PageURL, URLSearchParams, Intl, Blob, location: {href: 'https://example.test/' + name + search, search},
    navigator: {clipboard: {writeText: async value => { copied = value; }}}, alert() {},
    Option: function(text, value) { return {text, value}; }, PermitGeography: {mount: () => geographic}, renderSourceStatus() {},
    fetch: async url => ({ok: true, json: async () => url === 'data/permits.json' ? records : {sources: [], builders: [], permits: [], issues: []}})});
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
  const b = await page('index.html', records);
  assert.equal(b.get('published').textContent, '315');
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
  assert.match(b.get('resultSummary').textContent, /0 matching permits · Showing 0–0/);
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
