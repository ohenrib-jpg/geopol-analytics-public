// Rideau de comparaison du panneau satellite (static/js/satellite.js) :
// node --test static/js/tests/satellite_compare_curtain.test.js
// Audit satellite de décembre 2026, feuille de route 3.2 (S23, § 31). Constat sur l'ancien code (3bfe131) : la
// comparaison superposait deux images GIBS en transparence (« Fusion »), au-dessus de la couche active restée sur la
// carte, et ne valait que pour les couches GIBS datées ; rien pour Copernicus ni pour les millésimes. Les sept tests y
// échouent.
//
// Doublures : réponses aux formes de /satellite/api/layer-url (GIBS : date de l'image servie, lue par le serveur), une
// carte réduite à ce que le code appelle (taille, conversion de points, conteneur), des couches de tuiles qui gardent
// leur adresse et leur conteneur. Elles prouvent la logique (quelles images, quel découpage, quelles étiquettes), pas
// l'affichage : essai du navigateur au § 31.4 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'satellite.js'), 'utf8');
const GIBS_URL = (d) => `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/${d}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`;
const VINTAGES = [2025, 2019, 2016].map(year => ({ year, data_years: String(year), license: 'CC BY-NC-SA 4.0',
  url_template: `https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-${year}_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg`,
  attribution: `EOxCloudless ${year}` }));
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  gibs_viirs_truecolor: { name: 'VIIRS NOAA-20 True Color', type: 'gibs_wmts', category: 'satellite', date_support: true,
    gibs_product: 'VIIRS_NOAA20_CorrectedReflectance_TrueColor', min_zoom: 3, native_zoom: 9, attribution: '© NASA GIBS' },
  s2cloudless: { name: 'Sentinel-2 cloudless (EOX), mosaïque annuelle', type: 'xyz', category: 'satellite', min_zoom: 5,
    native_zoom: 15, vintages: VINTAGES, vintage: 2025, url_template: VINTAGES[0].url_template, attribution: 'EOxCloudless 2025' },
  copernicus_s2_truecolor: { name: 'Sentinel-2 L2A True Color', type: 'wms', category: 'satellite', requires_auth: true,
    wms_layers: 'TRUE_COLOR', resolution: '10m', min_zoom: 10, native_zoom: 14, attribution: '© Copernicus Sentinel Data' },
  esa_worldcover: { name: 'ESA WorldCover', type: 'pc_mosaic', category: 'thematic', min_zoom: 6, native_zoom: 14 },
};
const CDSE_URL = '/satellite/api/copernicus/tile/copernicus_s2_truecolor/{z}/{x}/{y}';

function element(tag, id) {
  const classes = new Set();
  const el = {
    tag, id, children: [], dataset: {}, style: {}, textContent: '', title: '', className: '', value: '', listeners: {},
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    appendChild(c) { c.parent = el; this.children.push(c); return c; },
    append(...xs) { this.children.push(...xs); },
    replaceChildren(...xs) { this.children = xs; },
    remove() { if (el.parent) el.parent.children = el.parent.children.filter(x => x !== el); },
    setAttribute() {}, addEventListener(ev, fn) { (el.listeners[ev] = el.listeners[ev] || []).push(fn); },
    getBoundingClientRect: () => ({ left: 100, width: 1000 }),
  };
  return el;
}

function fakeMap(host) {
  const onceHandlers = {}, handlers = {};
  return {
    zoom: null, center: null, layers: [], handlers, offset: [0, 0], dragging: { on: true, enable() { this.on = true; }, disable() { this.on = false; } },
    setView(c, z) { this.center = c; this.zoom = z; return this; },
    createPane() { return { style: {} }; }, getZoom() { return this.zoom; },
    getCenter() { return { lat: this.center[0], lng: this.center[1] }; },
    getMinZoom() { return 0; }, getMaxZoom() { return 18; }, getContainer: () => host,
    getSize: () => ({ x: 1000, y: 600 }),
    containerPointToLayerPoint(p) { const [x, y] = Array.isArray(p) ? p : [p.x, p.y]; return { x: x + this.offset[0], y: y + this.offset[1] }; },
    setZoom(z) { setTimeout(() => { this.zoom = z; (onceHandlers.zoomend || []).splice(0).forEach(f => f()); }, 2); return this; },
    getBounds() {
      const w = 4 * 360 / 2 ** this.zoom, h = w / 2, [lat, lng] = this.center;
      return { getWest: () => lng - w / 2, getEast: () => lng + w / 2, getSouth: () => lat - h / 2, getNorth: () => lat + h / 2 };
    },
    on(ev, fn) { (handlers[ev] = handlers[ev] || []).push(fn); return this; },
    once(ev, fn) { (onceHandlers[ev] = onceHandlers[ev] || []).push(fn); return this; },
    off(ev, fn) { handlers[ev] = (handlers[ev] || []).filter(f => f !== fn); return this; },
    fire(ev) { (handlers[ev] || []).slice().forEach(f => f()); },
    addLayer(l) { this.layers.push(l); return this; },
    removeLayer(l) { this.layers = this.layers.filter(x => x !== l); return this; },
    hasLayer(l) { return this.layers.includes(l); },
    invalidateSize() {},
  };
}

const wait = ms => new Promise(r => setTimeout(r, ms));

async function load({ gibs = {} } = {}) {
  const fetches = [], toasts = [], docListeners = {};
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'cdsePeriodBar', 'cdseTo', 'cdseDays', 'cdseMaxcc', 'cdseAcqInfo', 'vintageControlBar', 'vintageSelect', 'vintageInfo',
    'compareControl', 'compareModeBtn', 'compareModeContent', 'compareLayerLabel', 'compareDates', 'compareYears',
    'compareDateA', 'compareDateB', 'compareYearA', 'compareYearB', 'compareSlider', 'dateControlBar', 'dateInput', 'dateLabel']) {
    elements[id] = element('div', id);
  }
  const host = element('div', 'map');
  const layer = (kind, url, opts) => {
    const container = element('div');
    const l = { kind, url, opts: opts || {}, handlers: {}, addTo(m) { m.addLayer(l); return l; }, getContainer: () => container,
      setOpacity() {}, bringToBack() {}, setUrl(u) { l.url = u; return l; },
      on(ev, fn) { (l.handlers[ev] = l.handlers[ev] || []).push(fn); return l; } };
    return l;
  };
  let map;
  const L = {
    map: () => (map = fakeMap(host)),
    tileLayer: Object.assign((u, o) => layer('tile', u, o), { wms: (u, o) => layer('wms', u, o) }),
    geoJSON: (d, o) => layer('geojson', null, o), circleMarker: (ll, o) => ({ ll, o }), canvas: () => ({}),
  };
  const json = (body, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: true });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: true });
    if (url.includes('/layer-url/copernicus_')) return json({ success: true, type: 'copernicus_tiles', url: CDSE_URL, tile_size: 512,
      zoom_offset: -1, min_zoom: 10, native_zoom: 14, period_required: true });
    if (url.includes('/layer-url/gibs_viirs_truecolor')) {
      const d = new URL(url, 'https://x').searchParams.get('date');
      const answer = gibs[d] || { success: true, type: 'gibs_wmts', date: d, served_check: 'verified', url: GIBS_URL(d) };
      return json(answer, answer.success === false ? 404 : 200);
    }
    if (url.includes('/copernicus/acquisitions')) return json({ success: true, acquisitions: [], products: 0, truncated: false });
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const ctx = {
    window: {}, document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag),
      addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); },
      removeEventListener: (ev, fn) => { docListeners[ev] = (docListeners[ev] || []).filter(f => f !== fn); },
    },
    location: { href: 'https://geopolanalytics.fr/satellite/', search: '' }, URL,
    L, protomapsL: { leafletLayer: o => layer('pmtiles', o.url, o) }, fetch, URLSearchParams, clearTimeout,
    setTimeout: (fn, ms) => setTimeout(fn, ms >= 700 ? 1 : ms),
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
    showQuotaExceededBanner() {}, loadQuota() {},
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 11, defaultCenter: [11.1, 35.15] });
  await panel.init();
  panel.showToast = (message, type) => toasts.push({ message, type });
  return { panel, map: () => map, host, fetches, toasts, elements, docListeners };
}

const pick = async (panel, id) => { await panel.selectLayer(id); await wait(20); };
const tiles = map => map.layers.filter(l => l.kind === 'tile');
const curtainEls = host => host.children.filter(c => String(c.className).startsWith('sat-curtain'));

test('GIBS : deux dates de part et d\'autre du rideau, chacune dite par la date servie ; la couche active s\'efface', async () => {
  const { panel, map, host, elements } = await load({ gibs: {
    '2026-11-08': { success: true, type: 'gibs_wmts', date: '2026-11-07', served_check: 'verified', url: GIBS_URL('2026-11-07') } } });
  panel.setDate('2026-12-08');
  await pick(panel, 'gibs_viirs_truecolor');
  const active = panel.activeLayerObject;
  panel.toggleCompareMode();
  assert.deepEqual([elements.compareDateA.value, elements.compareDateB.value], ['2026-11-08', '2026-12-08']);
  await panel.updateCompare();
  const shown = tiles(map());
  assert.equal(shown.length, 2);                                            // avant : la couche active restait dessous
  assert.ok(!map().hasLayer(active));
  assert.deepEqual(shown.map(l => l.url), [GIBS_URL('2026-11-07'), GIBS_URL('2026-12-08')]);
  assert.deepEqual(shown.map(l => l.opts.opacity), [1, 1]);                // avant : 0,5 et 0,5 (fusion)
  assert.equal(shown[0].getContainer().style.clip, 'rect(0px, 500px, 600px, 0px)');
  assert.equal(shown[1].getContainer().style.clip, 'rect(0px, 1000px, 600px, 500px)');
  const labels = curtainEls(host).filter(c => c.className.includes('label')).map(c => c.textContent);
  assert.deepEqual(labels, ['A — image du 07/11/2026 (demandée : 08/11/2026)', 'B — image du 08/12/2026']);
});

test('le rideau suit le curseur, la poignée et la carte qui glisse', async () => {
  const { panel, map, host, docListeners } = await load();
  panel.setDate('2026-12-08');
  await pick(panel, 'gibs_viirs_truecolor');
  panel.toggleCompareMode();
  await panel.updateCompare();
  const [a, b] = tiles(map());
  panel.updateCompareSlider(30);
  assert.equal(a.getContainer().style.clip, 'rect(0px, 300px, 600px, 0px)');
  assert.equal(b.getContainer().style.clip, 'rect(0px, 1000px, 600px, 300px)');
  map().offset = [-250, 40];                                                // la carte a glissé : coordonnées de calque
  map().fire('move');
  assert.equal(a.getContainer().style.clip, 'rect(40px, 50px, 640px, -250px)');
  const handle = curtainEls(host).find(c => c.className === 'sat-curtain').children[0];
  handle.listeners.pointerdown[0]({ preventDefault() {}, stopPropagation() {} });
  assert.equal(map().dragging.on, false);                                   // la carte ne bouge pas pendant ce temps
  docListeners.pointermove[0]({ clientX: 100 + 800 });
  assert.equal(b.getContainer().style.clip, 'rect(40px, 750px, 640px, 550px)');
  docListeners.pointerup[0]({});
  assert.equal(map().dragging.on, true);
});

test('Copernicus : deux périodes de même durée et même plafond, chacune dite ; quota compté pour les deux', async () => {
  const { panel, map, host, elements, toasts } = await load();
  panel.cdsePeriod = { to: '2026-12-01', days: 1, maxcc: 10 };
  await pick(panel, 'copernicus_s2_truecolor');
  panel.toggleCompareMode();
  assert.equal(elements.compareDateB.value, '2026-12-01');
  elements.compareDateA.value = '2026-11-13';
  await panel.updateCompare();
  const urls = tiles(map()).map(l => l.url);
  assert.deepEqual(urls, [`${CDSE_URL}?from=2026-11-13&to=2026-11-13&maxcc=10`, `${CDSE_URL}?from=2026-12-01&to=2026-12-01&maxcc=10`]);
  assert.deepEqual(curtainEls(host).filter(c => c.className.includes('label')).map(c => c.textContent),
    ['A — image du 13/11/2026, nuages ≤ 10 %', 'B — image du 01/12/2026, nuages ≤ 10 %']);
  assert.match(toasts.at(-1).message, /deux images : leurs tuiles sont comptées l'une et l'autre dans le quota$/);
});

test('Sentinel-2 cloudless : deux millésimes, chacun dit', async () => {
  const { panel, map, host, elements } = await load();
  await pick(panel, 's2cloudless');
  panel.toggleCompareMode();
  assert.deepEqual([elements.compareYearA.value, elements.compareYearB.value], ['2016', '2025']);
  assert.deepEqual([elements.compareDates.style.display, elements.compareYears.style.display], ['none', '']);
  await panel.updateCompare();
  assert.deepEqual(tiles(map()).map(l => l.url), [VINTAGES[2].url_template, VINTAGES[0].url_template]);
  assert.deepEqual(curtainEls(host).filter(c => c.className.includes('label')).map(c => c.textContent),
    ['A — mosaïque 2016', 'B — mosaïque 2025']);
  assert.equal(elements.vintageControlBar.classList.contains('visible'), false);   // elle parlait de la couche retirée
  panel.toggleCompareMode();
  assert.equal(elements.vintageControlBar.classList.contains('visible'), true);    // revenue avec la couche
});

test('un côté sans image : aucune comparaison, la raison dite, la couche active reste', async () => {
  const { panel, map, toasts } = await load({ gibs: { '2026-11-08': { success: false, error_code: 'no_data_for_date',
    error: 'Aucune image GIBS pour le 08/11/2026 (dernière date servie : 08/12/2026)' } } });
  panel.setDate('2026-12-08');
  await pick(panel, 'gibs_viirs_truecolor');
  const active = panel.activeLayerObject;
  panel.toggleCompareMode();
  await panel.updateCompare();
  assert.deepEqual(tiles(map()), [active]);
  assert.equal(toasts.at(-1).message,
    'Comparaison impossible : côté A : Aucune image GIBS pour le 08/11/2026 (dernière date servie : 08/12/2026)');
});

test('sortie de la comparaison, ou nouvelle date : le rideau se retire et la couche active revient', async () => {
  const { panel, map, host } = await load();
  panel.setDate('2026-12-08');
  await pick(panel, 'gibs_viirs_truecolor');
  const active = panel.activeLayerObject;
  panel.toggleCompareMode();
  await panel.updateCompare();
  panel.toggleCompareMode();
  assert.deepEqual(tiles(map()), [active]);
  assert.equal(curtainEls(host).length, 0);
  assert.deepEqual(map().handlers.move || [], []);
  panel.toggleCompareMode();
  await panel.updateCompare();
  panel.setDate('2026-12-07');
  await wait(20);
  assert.equal(tiles(map()).length, 1);
  assert.equal(curtainEls(host).length, 0);
});

test('couche sans comparaison (WorldCover) : refus dit, rien n\'est ouvert', async () => {
  const { panel, toasts, elements } = await load();
  panel.currentLayer = 'esa_worldcover';
  panel.toggleCompareMode();
  assert.equal(panel.compareMode, false);
  assert.equal(elements.compareModeContent.style.display, undefined);
  assert.equal(toasts.at(-1).message,
    'Comparaison : choisir une couche GIBS datée, une couche Copernicus ou la mosaïque Sentinel-2 cloudless');
});
