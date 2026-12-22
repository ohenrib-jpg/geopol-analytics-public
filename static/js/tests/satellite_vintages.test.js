// Millésimes Sentinel-2 cloudless du panneau satellite (static/js/satellite.js) :
// node --test static/js/tests/satellite_vintages.test.js
// Audit satellite de décembre 2026, 3.3. Sur l'ancien code (f44129d), le panneau n'offrait qu'une mosaïque (2023), sans
// dire son année ; aucun choix d'année, ni dans les contrôles ni dans un lien.
//
// Doublures : celles des permaliens (satellite_permalink.test.js) : carte Leaflet réduite, adresse de la page, réponses aux
// formes de /satellite/api. Elles prouvent la logique, pas l'affichage ni ce qu'EOX sert : essai du navigateur, § 28.4 de
// l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');
const FIRMS_STYLE = fs.readFileSync(path.join(ROOT, 'static/js/firms_style.js'), 'utf8');

const PMTILES = '/static/data/basemap.pmtiles';
// Millésimes aux formes du catalogue Python (test_s2cloudless_vintages.py vérifie les vraies valeurs)
const VINTAGES = [2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2017, 2016].map(year => {
  const nc = year >= 2018;
  const license = nc ? 'CC BY-NC-SA 4.0' : 'CC BY 4.0';
  const data_years = year === 2018 ? '2017 & 2018' : String(year);
  return { year, data_years, license,
    url_template: `https://tiles.maps.eox.at/wmts/1.0.0/${year === 2016 ? 's2cloudless' : `s2cloudless-${year}`}_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg`,
    attribution: `EOxCloudless ${year} by EOX IT Services GmbH (contains modified Copernicus Sentinel data ${data_years}), ${license}` };
});
// Champs du catalogue Python (test_layer_catalog_zoom.py vérifie les vraies valeurs)
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: PMTILES, flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  geopol_local_light: { name: 'GEOPOL — fond local clair', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: PMTILES, flavor: 'light', min_zoom: 0, native_zoom: null },
  gibs_viirs_truecolor: { name: 'VIIRS Corrected Reflectance True Color', type: 'gibs_wmts', category: 'satellite',
    gibs_product: 'VIIRS_NOAA20_CorrectedReflectance_TrueColor', date_support: true, min_zoom: 3, native_zoom: 9 },
  s2cloudless: { name: 'Sentinel-2 cloudless (EOX), mosaïque annuelle', type: 'xyz', category: 'satellite',
    resolution: '10m', vintages: VINTAGES, vintage: 2025, url_template: VINTAGES[0].url_template,
    attribution: VINTAGES[0].attribution, min_zoom: 5, native_zoom: 15 },
};
const PAGE = 'https://geopolanalytics.fr/satellite/';
const tilesOf = map => map.layers.filter(l => l.kind === 'tile');

function element(tag, id) {
  const classes = new Set();
  return {
    tag, id, children: [], dataset: {}, style: {}, textContent: '', title: '', className: '', value: '', checked: true,
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    appendChild(c) { this.children.push(c); return c; },
    replaceChildren(...xs) { this.children = xs; },
    append(...xs) { this.children.push(...xs); },
    setAttribute() {}, addEventListener() {},
  };
}

function fakeMap(opts) {
  const handlers = {}, onceHandlers = {};
  const fire = ev => {
    (handlers[ev] || []).slice().forEach(f => f());
    const once = onceHandlers[ev] || [];
    onceHandlers[ev] = [];
    once.forEach(f => f());
  };
  return {
    opts: opts || {}, zoom: null, center: null, layers: [], views: [], zooms: [],
    setView(center, zoom) { this.views.push([center, zoom]); this.center = center; this.zoom = zoom; return this; },
    createPane() { return { style: {} }; },
    getZoom() { return this.zoom; },
    getCenter() { return { lat: this.center[0], lng: this.center[1] }; },
    getMinZoom() { return 0; },
    getMaxZoom() { return 18; },
    setZoom(z) {
      this.zooms.push(z);
      if (this.animating) return this;
      this.animating = true;
      setTimeout(() => { this.animating = false; this.zoom = z; fire('zoomend'); fire('moveend'); }, 5);
      return this;
    },
    getBounds() {
      const w = 4 * 360 / 2 ** this.zoom, h = w / 2, [lat, lng] = this.center;
      return { getWest: () => lng - w / 2, getEast: () => lng + w / 2, getSouth: () => lat - h / 2, getNorth: () => lat + h / 2 };
    },
    on(ev, fn) { (handlers[ev] = handlers[ev] || []).push(fn); return this; },
    once(ev, fn) { (onceHandlers[ev] = onceHandlers[ev] || []).push(fn); return this; },
    off() { return this; },
    addLayer(l) { this.layers.push(l); return this; },
    removeLayer(l) { this.layers = this.layers.filter(x => x !== l); return this; },
    hasLayer(l) { return this.layers.includes(l); },
    invalidateSize() {},
  };
}

const wait = ms => new Promise(r => setTimeout(r, ms));

/** Charge satellite.js sur l'adresse `href`. `clipboard` : 'ok' ou 'refused'. */
async function load({ href = PAGE, clipboard = 'ok' } = {}) {
  const elements = {}, fetches = [], toasts = [], copied = [], prompted = [], historyCalls = [];
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'labelsToggle', 'dateInput', 'dateLabel', 'vintageControlBar', 'vintageSelect', 'vintageInfo']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts) => {
    const l = { kind, url, opts: opts || {}, addTo(m) { m.addLayer(l); return l; }, setOpacity() {}, bringToBack() {},
      on() { return l; } };
    return l;
  };
  let map;
  const L = {
    map: (id, opts) => (map = fakeMap(opts)),
    tileLayer: Object.assign((url, opts) => layer('tile', url, opts), { wms: (url, opts) => layer('wms', url, opts) }),
    geoJSON: (data, opts) => layer('geojson', null, opts),
    circleMarker: (latlng, opts) => ({ latlng, opts }),
    canvas: () => ({ kind: 'canvas' }),
  };
  const symbol = name => class { constructor(o) { this.cls = name; this.o = o; } };
  const protomapsL = {
    leafletLayer: opts => layer('pmtiles', opts.url, opts), linear: () => () => 12,
    LineLabelSymbolizer: symbol('LineLabel'), CenteredTextSymbolizer: symbol('CenteredText'),
    OffsetTextSymbolizer: symbol('OffsetText'), CircleSymbolizer: symbol('Circle'), LineSymbolizer: symbol('Line'),
    GroupSymbolizer: symbol('Group'),
  };
  const json = body => ({ ok: true, status: 200, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: false });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/layer-url/gibs_')) {
      const date = new URL(url, 'http://x').searchParams.get('date');
      return json({ success: true, type: 'gibs_wmts', date, max_zoom: 9,
        url: `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/${date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg` });
    }
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const toastContainer = element('div', 'toastContainer');
  elements.toastContainer = toastContainer;
  const ctx = {
    window: { prompt: (title, text) => { prompted.push(text); return null; } },
    document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), createTextNode: t => ({ textContent: t }), addEventListener() {},
    },
    location: { href, search: new URL(href).search },
    history: { state: null, replaceState: (...a) => historyCalls.push(['replace', ...a]),
      pushState: (...a) => historyCalls.push(['push', ...a]) },
    navigator: { clipboard: { writeText: async t => { if (clipboard !== 'ok') throw new Error('refusé'); copied.push(t); } } },
    L, protomapsL, fetch, URL, URLSearchParams, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(FIRMS_STYLE, ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 5 });
  const origToast = panel.showToast.bind(panel);
  panel.showToast = (m, t) => { toasts.push(`${t}: ${m}`); return origToast(m, t); };
  await panel.init();
  await wait(15);
  return { panel, map, fetches, toasts, copied, prompted, historyCalls, elements };
}

const gibsDates = fetches => fetches.filter(u => u.includes('/layer-url/gibs_')).map(u => new URL(u, 'http://x').searchParams.get('date'));
const linkOf = s => Object.fromEntries(new URL(s).searchParams);


// ── Tests ────────────────────────────────────────────────────────────────────────────────────────────────────────

test('la mosaïque s\'ouvre sur le millésime le plus récent, dont l\'année, les données et la licence sont dites', async () => {
  const { panel, map, toasts, elements } = await load();
  await panel.selectLayer('s2cloudless');
  await wait(15);
  const [tile] = tilesOf(map);
  assert.match(tile.url, /s2cloudless-2025_3857/);
  assert.match(tile.opts.attribution, /EOxCloudless 2025/);
  assert.ok(elements.vintageControlBar.classList.contains('visible'), 'aucun choix d\'année affiché');
  assert.deepEqual(elements.vintageSelect.children.map(o => o.value),
    ['2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017', '2016']);
  assert.equal(elements.vintageSelect.value, '2025');
  assert.equal(elements.vintageInfo.textContent, 'mosaïque 2025');
  assert.match(elements.vintageInfo.title, /CC BY-NC-SA 4\.0 : usage non commercial/);
  assert.ok(toasts.some(t => /mosaïque 2025/.test(t)));
});

test('changer d\'année remplace les tuiles, garde la vue et l\'opacité, et dit les années des données', async () => {
  const { panel, map, elements } = await load({ href: `${PAGE}?layer=s2cloudless&lat=48.86&lon=2.35&z=11` });
  panel.changeOpacity(60);
  panel.setVintage('2018');
  await wait(15);
  const tiles = tilesOf(map);
  assert.equal(tiles.length, 1, 'l\'ancien millésime reste sous le nouveau');
  assert.match(tiles[0].url, /s2cloudless-2018_3857/);
  assert.match(tiles[0].opts.attribution, /Copernicus Sentinel data 2017 & 2018/);
  assert.equal(tiles[0].opts.opacity, 0.6);
  assert.equal(map.zoom, 11);
  assert.deepEqual(map.zooms, []);
  assert.equal(elements.vintageInfo.textContent, 'mosaïque 2018 (données 2017 et 2018)');
  panel.setVintage('2016');
  assert.match(tilesOf(map)[0].url, /\/s2cloudless_3857\//);
  assert.match(elements.vintageInfo.title, /CC BY 4\.0 : libre, avec attribution/);
});

test('le lien porte le millésime, et le rouvre ; une autre couche n\'en porte pas et masque le choix', async () => {
  const first = await load();
  await first.panel.selectLayer('s2cloudless');
  await wait(15);
  first.panel.setVintage('2020');
  const link = first.panel.permalink();
  assert.equal(new URL(link).searchParams.get('year'), '2020');
  const again = await load({ href: link });
  assert.match(tilesOf(again.map)[0].url, /s2cloudless-2020_3857/);
  assert.equal(again.elements.vintageSelect.value, '2020');

  await first.panel.selectLayer('gibs_viirs_truecolor');
  await wait(15);
  assert.equal(new URL(first.panel.permalink()).searchParams.get('year'), null);
  assert.ok(!first.elements.vintageControlBar.classList.contains('visible'));
});

test('année invalide ou absente : ignorée et dite, le millésime par défaut reste', async () => {
  const absent = await load({ href: `${PAGE}?layer=s2cloudless&year=2012&lat=48.86&lon=2.35&z=11` });
  assert.match(tilesOf(absent.map)[0].url, /s2cloudless-2025_3857/);
  assert.ok(absent.toasts.some(t => /année 2012 ignorée : millésimes de 2016 à 2025, 2025 affiché/.test(t)));

  const bad = await load({ href: `${PAGE}?layer=s2cloudless&year=20x9&lat=48.86&lon=2.35&z=11` });
  assert.ok(bad.toasts.some(t => /année « 20x9 » invalide/.test(t)));

  const other = await load({ href: `${PAGE}?layer=gibs_viirs_truecolor&year=2019&lat=30&lon=31&z=6` });
  assert.ok(other.toasts.some(t => /année 2019 ignorée : la couche n'a pas de millésimes/.test(t)));
});
