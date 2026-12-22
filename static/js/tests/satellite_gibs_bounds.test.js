// Bornes du sélecteur de dates des couches GIBS (static/js/satellite.js) :
// node --test static/js/tests/satellite_gibs_bounds.test.js
// Audit satellite de décembre 2026, reste de 0.4. Constat sur l'ancien code : aucune borne au sélecteur de dates (une
// borne inventée, le 08/05/2012, dormait dans une fonction jamais appelée) ; on pouvait choisir une date d'avant la
// série ou d'après la dernière image, et l'échec ne venait qu'après une requête à GIBS. Ces tests échouent sur l'ancien
// code.
//
// Doublures : réponses de /satellite/api/layer-url aux formes de la route (test_gibs_first_date.py en vérifie la
// logique côté serveur, sur des réponses réelles de GIBS). Elles prouvent la logique, pas ce que GIBS sert : contrôle
// au § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const PANEL = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');

const N21_TC = { name: 'VIIRS NOAA-21 couleurs naturelles', type: 'gibs_wmts', category: 'satellite',
  gibs_product: 'VIIRS_NOAA21_CorrectedReflectance_TrueColor', date_support: true, min_zoom: 3, native_zoom: 9 };
const GOES = { name: 'GOES-Est Fire Temperature (dernière image)', type: 'gibs_wmts', category: 'thematic',
  gibs_product: 'GOES-East_ABI_FireTemp', date_support: false, gibs_time_step: 'PT10M', min_zoom: 2, native_zoom: 7 };
const URL = 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA21_CorrectedReflectance_TrueColor/default/2026-12-08/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg';

function panelWith(answer) {
  const toasts = [];
  const input = () => ({ value: '', min: '', max: '', title: '' });
  const elements = { dateLabel: { textContent: '' }, dateInput: input(), compareDateA: input(), compareDateB: input() };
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
  panel.allLayersData = { gibs_viirs_n21_truecolor: N21_TC, gibs_goes_east_firetemp: GOES };
  return { panel, map, toasts, elements };
}

const SERVED = { success: true, type: 'gibs_wmts', date: '2026-12-08', requested_date: '2026-12-08',
  latest_date: '2026-12-08', first_date: '2023-02-10', first_date_reason: null, served_check: 'verified',
  stale_series: false, max_zoom: 9, url: URL };

test('les sélecteurs de dates sont bornés par le début de la série et la dernière image servie', async () => {
  const { panel, elements } = panelWith(SERVED);
  await panel.loadGIBSLayer('gibs_viirs_n21_truecolor', '2026-12-08');
  for (const id of ['dateInput', 'compareDateA', 'compareDateB']) {
    assert.equal(elements[id].min, '2023-02-10', id);           // avant : aucune borne
    assert.equal(elements[id].max, '2026-12-08', id);
    assert.equal(elements[id].title, 'Images servies du 10/02/2023 au 08/12/2026');
  }
});

test('une date d\'avant la série : l\'échec dit le début, et les bornes sont posées', async () => {
  const { panel, map, toasts, elements } = panelWith({ success: false, error_code: 'no_data_for_date', type: 'gibs_wmts',
    error: 'Aucune image GIBS pour le 01/06/2022 : la série commence le 10/02/2023', requested_date: '2022-06-01',
    latest_date: '2026-12-08', first_date: '2023-02-10' });
  await panel.loadGIBSLayer('gibs_viirs_n21_truecolor', '2022-06-01');
  assert.deepEqual(map.layers, []);
  assert.deepEqual(toasts.at(-1), ['VIIRS NOAA-21 couleurs naturelles : Aucune image GIBS pour le 01/06/2022 : la série commence le 10/02/2023', 'warning']);
  assert.equal(elements.dateInput.min, '2023-02-10');
  assert.equal(elements.dateInput.max, '2026-12-08');
});

test('un début non lu reste sans borne, jamais deviné, et l\'info-bulle dit pourquoi', async () => {
  const { panel, elements } = panelWith({ ...SERVED, first_date: null,
    first_date_reason: 'GIBS injoignable (ConnectTimeout)' });
  elements.dateInput.min = '2012-05-08';
  await panel.loadGIBSLayer('gibs_viirs_n21_truecolor', '2026-12-08');
  assert.equal(elements.dateInput.min, '');
  assert.equal(elements.dateInput.max, '2026-12-08');
  assert.equal(elements.dateInput.title,
    'Début de la série non lu (GIBS injoignable (ConnectTimeout)) ; dernière image servie le 08/12/2026');
});

test('une couche sans date (géostationnaire) ne touche pas aux bornes', async () => {
  const { panel, elements } = panelWith({ success: true, type: 'gibs_wmts', date: '2026-12-08',
    time: '2026-12-08T21:20:00Z', latest_date: '2026-12-08', first_date: null, served_check: 'verified',
    stale_series: false, max_zoom: 7, url: URL });
  Object.assign(elements.dateInput, { min: '2023-02-10', max: '2026-12-08' });
  await panel.loadGIBSLayer('gibs_goes_east_firetemp');
  assert.equal(elements.dateInput.min, '2023-02-10');
});
