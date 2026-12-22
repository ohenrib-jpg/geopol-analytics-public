// Date de l'image servie par GIBS, dans le panneau satellite (static/js/satellite.js) et sur /map
// (static/js/satellite_intelligence.js) : node --test static/js/tests/satellite_gibs_served.test.js
// Audit satellite du 07/12/2026, constats B1 et B7 ; PR S5. Sur l'ancien code (00e4636) : le panneau affichait la date
// demandée en message de succès, quelle que soit l'image servie (« MODIS Terra True Color — 2026-12-06 » alors que GIBS
// répondait 404) ; une date sans image laissait affichée la couche de la date précédente ; /map chargeait l'imagerie de
// MODIS Terra (arrêté le 01/12/2026) et la mosaïque Black Marble sans dire son année. Les huit tests y échouent.
//
// Doublures : des réponses de /satellite/api/layer-url aux formes de la route (test_gibs_live_products.py en vérifie la
// logique côté serveur), une carte réduite à ce que le code appelle. Elles prouvent la logique, pas ce que GIBS sert :
// contrôle au § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const PANEL = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');
const MAP = fs.readFileSync(path.join(ROOT, 'static/js/satellite_intelligence.js'), 'utf8');

const AQUA_NDVI = { name: 'MODIS Aqua NDVI (16 jours)', type: 'gibs_wmts', category: 'thematic',
  gibs_product: 'MODIS_Aqua_L3_NDVI_16Day', date_support: true, min_zoom: 3, native_zoom: 9 };
const GOES = { name: 'GOES-Est Fire Temperature (dernière image)', type: 'gibs_wmts', category: 'thematic',
  gibs_product: 'GOES-East_ABI_FireTemp', date_support: false, gibs_time_step: 'PT10M', min_zoom: 2, native_zoom: 7 };
const URL_OF = (product, t) => `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/${product}/default/${t}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.png`;

function panelWith(answer) {
  const toasts = [], elements = { dateLabel: { textContent: '' }, dateInput: { value: '' } };
  const map = { layers: [], addLayer(l) { this.layers.push(l); return this; },
    removeLayer(l) { this.layers = this.layers.filter(x => x !== l); return this; } };
  const L = { tileLayer: (url, opts) => { const l = { url, opts, addTo(m) { m.addLayer(l); return l; } }; return l; } };
  const ctx = {
    window: {}, document: { getElementById: id => elements[id] || null, querySelectorAll: () => [] },
    L, URLSearchParams, setTimeout, clearTimeout, localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
    fetch: async () => ({ ok: answer.success !== false, status: answer.success === false ? 404 : 200, json: async () => answer }),
  };
  vm.createContext(ctx);
  vm.runInContext(PANEL, ctx);
  const panel = new ctx.window.SatellitePanel({});
  panel.map = map;
  panel.showToast = (message, type) => toasts.push([message, type]);
  panel.allLayersData = { gibs_aqua_ndvi: AQUA_NDVI, gibs_goes_east_firetemp: GOES };
  return { panel, map, toasts, elements };
}

test('panneau : la date de l\'image servie, et la date demandée quand elles diffèrent', async () => {
  const { panel, map, toasts, elements } = panelWith({ success: true, type: 'gibs_wmts', date: '2026-11-09',
    requested_date: '2026-12-07', latest_date: '2026-11-09', served_check: 'verified', stale_series: false,
    max_zoom: 9, url: URL_OF('MODIS_Aqua_L3_NDVI_16Day', '2026-11-09') });
  panel.currentDate = '2026-12-07';
  await panel.loadGIBSLayer('gibs_aqua_ndvi', '2026-12-07');
  assert.equal(map.layers.length, 1);
  const [text, type] = toasts.at(-1);
  assert.match(text, /image du 09\/11\/2026/);                 // avant : « … - 2026-11-09 », sans dire ce que c'est
  assert.match(text, /demandée : 07\/12\/2026/);
  assert.equal(type, 'info');
  assert.match(elements.dateLabel.textContent, /image du 9 novembre 2026/);
});

test('panneau : aucune image pour la date, la couche précédente est retirée et l\'échec est dit', async () => {
  const { panel, map, toasts } = panelWith({ success: false, error_code: 'no_data_for_date', type: 'gibs_wmts',
    error: 'Aucune image GIBS pour le 01/06/2022 (dernière date servie : 09/11/2026)',
    requested_date: '2022-06-01', latest_date: '2026-11-09' });
  const previous = { url: 'couche de la date précédente' };
  map.addLayer(previous);
  panel.activeLayerObject = previous;
  await panel.loadGIBSLayer('gibs_aqua_ndvi', '2022-06-01');
  assert.deepEqual(map.layers, []);                           // avant : la couche du 07/12 restait sous la date du 01/06
  assert.equal(panel.activeLayerObject, null);
  const [text, type] = toasts.at(-1);
  assert.match(text, /Aucune image GIBS pour le 01\/06\/2022/);
  assert.equal(type, 'warning');
});

test('panneau : une série en retard ou arrêtée est dite, avec sa dernière date', async () => {
  const { panel, toasts } = panelWith({ success: true, date: '2026-12-02', requested_date: '2026-12-07',
    latest_date: '2026-12-02', served_check: 'verified', stale_series: true, max_age_days: 3, max_zoom: 9,
    url: URL_OF('MODIS_Aqua_L3_NDVI_16Day', '2026-12-02') });
  await panel.loadGIBSLayer('gibs_aqua_ndvi', '2026-12-07');
  const [text, type] = toasts.at(-1);
  assert.match(text, /dernière image servie le 02\/12\/2026/);
  assert.match(text, /série en retard ou arrêtée/);
  assert.equal(type, 'warning');
});

test('panneau : sans réponse de GIBS, la date n\'est pas dite vérifiée', async () => {
  const { panel, toasts, elements } = panelWith({ success: true, date: '2026-12-07', requested_date: '2026-12-07',
    served_check: 'unverified', unverified_reason: 'GIBS injoignable (Timeout)', stale_series: false, max_zoom: 9,
    url: URL_OF('MODIS_Aqua_L3_NDVI_16Day', '2026-12-07') });
  panel.currentDate = '2026-12-07';
  await panel.loadGIBSLayer('gibs_aqua_ndvi', '2026-12-07');
  const [text, type] = toasts.at(-1);
  assert.match(text, /date servie non vérifiée : GIBS injoignable/);
  assert.equal(type, 'warning');
  assert.doesNotMatch(elements.dateLabel.textContent, /image du/);
});

test('panneau : géostationnaire, l\'heure UTC de la dernière image', async () => {
  const { panel, toasts } = panelWith({ success: true, date: '2026-12-08', time: '2026-12-08T18:40:00Z',
    served_check: 'verified', stale_series: false, max_zoom: 7, url: URL_OF('GOES-East_ABI_FireTemp', '2026-12-08T18:40:00Z') });
  await panel.loadGIBSLayer('gibs_goes_east_firetemp', '2026-12-07');
  const [text, type] = toasts.at(-1);
  assert.match(text, /image du 08\/12\/2026 à 18:40 UTC/);
  assert.equal(type, 'success');
});

// ── /map ─────────────────────────────────────────────────────────────────────────────────────────────────────────

function mapWith(answers) {
  const statuses = [], fetches = [], tileLayers = [];
  const L = { tileLayer: (url, opts) => { const l = { url, opts, addTo() { return l; } }; tileLayers.push(l); return l; } };
  const ctx = {
    window: { FirmsStyle: { classify: () => ({ color: '#f00' }), radius2d: () => 3 } },
    document: { getElementById: () => null }, L, setTimeout, clearTimeout,
    console: { log() {}, error() {}, warn() {} },
    _setToggleStatus: (id, state, tip) => statuses.push([id, state, tip]),
    fetch: async url => {
      fetches.push(String(url));
      const id = String(url).split('/layer-url/')[1];
      const body = answers[id] || { success: false, error: `couche ${id} inconnue` };
      return { ok: body.success !== false, status: body.success === false ? 404 : 200, json: async () => body };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(MAP, ctx);
  const map = { getMaxZoom: () => 18, removeLayer() {}, getPane() { return null; }, createPane() { return { style: {} }; } };
  return { mgr: new ctx.window.SatelliteIntelligenceManager(map), statuses, fetches, tileLayers };
}

test('/map : imagerie du jour VIIRS NOAA-21 (MODIS Terra arrêté), datée de l\'image servie', async () => {
  const { mgr, statuses, fetches, tileLayers } = mapWith({
    gibs_viirs_n21_truecolor: { success: true, date: '2026-12-07', served_check: 'verified', stale_series: false,
      date_support: true, max_zoom: 9, url: URL_OF('VIIRS_NOAA21_CorrectedReflectance_TrueColor', '2026-12-07') } });
  await mgr.toggleDailyImagery(true);
  assert.ok(fetches.some(u => u.endsWith('/layer-url/gibs_viirs_n21_truecolor')));   // avant : gibs_modis_truecolor
  assert.equal(tileLayers.length, 1);
  assert.deepEqual(statuses.at(-1), ['status-modis', 'on', 'VIIRS NOAA-21 : image du 07/12/2026']);
});

test('/map : lumières nocturnes, l\'année de la mosaïque est dite', async () => {
  const { mgr, statuses } = mapWith({
    gibs_viirs_nightlights: { success: true, date: '2016-01-01', served_check: 'verified', stale_series: false,
      date_support: false, max_zoom: 8,
      url: 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.png' } });
  await mgr.toggleNightlights(true);
  assert.deepEqual(statuses.at(-1), ['status-nightlights', 'on', "VIIRS Black Marble : mosaïque de 2016, pas l'état actuel"]);
});

test('/map : une couche sans image dit pourquoi', async () => {
  const { mgr, statuses, tileLayers } = mapWith({
    gibs_viirs_n21_truecolor: { success: false, error_code: 'no_data_for_date',
      error: 'Aucune image GIBS pour le 07/12/2026 (dernière date servie : 05/12/2026)' } });
  await mgr.toggleDailyImagery(true);
  assert.equal(tileLayers.length, 0);
  assert.deepEqual(statuses.at(-1), ['status-modis', 'warn',
    'Aucune image GIBS pour le 07/12/2026 (dernière date servie : 05/12/2026)']);
});
