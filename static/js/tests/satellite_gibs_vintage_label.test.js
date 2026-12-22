// Message d'une couche GIBS non datée dans le panneau satellite (static/js/satellite.js) :
// node --test static/js/tests/satellite_gibs_vintage_label.test.js
// Audit satellite, feuille de route 3.5 (S21, § 29). GIBS sert la densité de population GPW 2020 au temps fictif
// 2899-12-31 ; le serveur ne le donne plus pour date (test_gibs_new_products.py) et transmet le millésime du catalogue.
// Sur l'ancien code (455c8b9), le panneau écrivait « mosaïque de null » pour une mosaïque sans date, et attribuait toute
// couche GIBS à « NASA EOSDIS GIBS », sans les données Copernicus des HLS Sentinel-2 : les trois tests y échouent. Doublures : réponses de /satellite/api/layer-url aux formes de la route ; elles prouvent la logique, pas ce
// que GIBS sert (commandes au § 8.6 de l'audit).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const PANEL = fs.readFileSync(path.join(__dirname, '..', 'satellite.js'), 'utf8');
const GPW = { name: 'Densité de population 2020 (GPWv4)', type: 'gibs_wmts', category: 'thematic',
  gibs_product: 'GPW_Population_Density_2020', date_support: false, min_zoom: 2, native_zoom: 7 };
const URL = 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/GPW_Population_Density_2020/default/GoogleMapsCompatible_Level7/{z}/{y}/{x}.png';

function panel(answer) {
  const ctx = { window: {}, document: { getElementById: () => null, querySelectorAll: () => [] },
    fetch: async () => ({ ok: true, status: 200, json: async () => answer }),
    L: { tileLayer: (url, opts) => { const l = { url, opts, addTo(m) { m.layers.push(l); return l; } }; return l; } },
    URLSearchParams, setTimeout, clearTimeout, localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} } };
  vm.createContext(ctx);
  vm.runInContext(PANEL, ctx);
  return new ctx.window.SatellitePanel({});
}

test('référence millésimée : son millésime, jamais une année fictive ni « null »', () => {
  const msg = panel()._gibsServedMessage(GPW, { success: true, served_check: 'verified', date: null,
    vintage_label: 'estimation pour 2020 (GPWv4, révision 2015 des totaux de l\'ONU)', url: URL });
  assert.equal(msg.type, 'success');
  assert.match(msg.text, /^Densité de population 2020 \(GPWv4\) — estimation pour 2020/);
  assert.doesNotMatch(msg.text, /null|2899/);
});

test('mosaïque sans date lisible ni millésime : dite non datée', () => {
  const msg = panel()._gibsServedMessage({ ...GPW, name: 'Couche fixe' },
    { success: true, served_check: 'verified', date: null, vintage_label: null, url: URL });
  assert.equal(msg.text, 'Couche fixe — mosaïque non datée par GIBS');
});

test('attribution de la couche GIBS : celle du catalogue (données Copernicus des HLS Sentinel-2)', async () => {
  const HLS = { name: 'HLS Sentinel-2 couleurs naturelles (30 m)', type: 'gibs_wmts', category: 'satellite',
    gibs_product: 'HLS_S30_Nadir_BRDF_Adjusted_Reflectance', date_support: true, min_zoom: 6, native_zoom: 12,
    attribution: '© NASA GIBS / HLS ; contient des données Copernicus Sentinel modifiées' };
  const p = panel({ success: true, type: 'gibs_wmts', date: '2026-12-07', served_check: 'verified',
    url: 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/HLS_S30_Nadir_BRDF_Adjusted_Reflectance/default/2026-12-07/GoogleMapsCompatible_Level12/{z}/{y}/{x}.png' });
  p.map = { layers: [], removeLayer() {} };
  p.showToast = () => {};
  p.allLayersData = { gibs_hls_s30: HLS };
  await p.loadGIBSLayer('gibs_hls_s30', '2026-12-07');
  assert.equal(p.map.layers.at(-1).opts.attribution, HLS.attribution);    // avant : « &copy; NASA EOSDIS GIBS »
});
