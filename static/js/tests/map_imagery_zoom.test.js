// Imagerie GIBS de /map (static/js/satellite_intelligence.js) : node --test static/js/tests/map_imagery_zoom.test.js
// Audit satellite du 07/12/2026 (1.4) : les lumières nocturnes et l'imagerie du jour recevaient `maxZoom` = le dernier
// niveau de leur jeu de tuiles GIBS (8, 9) ; la carte de /map va jusqu'au 18, et Leaflet retirait la couche au-delà, sans
// le dire. Désormais : affichée jusqu'au maximum de la carte, tuiles du dernier niveau agrandies (maxNativeZoom). Ces
// tests échouaient sur l'ancien code (7b35bf3). La réponse de /satellite/api/layer-url est une doublure de sa forme.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite_intelligence.js'), 'utf8');

function load(maxZoomOfAnswer) {
  const tileLayers = [];
  const L = {
    tileLayer: (url, opts) => { const l = { url, opts, addTo() { return l; } }; tileLayers.push(l); return l; },
  };
  const ctx = {
    window: { FirmsStyle: { classify: () => ({ color: '#f00' }), radius2d: () => 3 } },
    document: { getElementById: () => null },
    L, console: { log() {}, error() {}, warn() {} }, setTimeout, clearTimeout,
    _setToggleStatus: () => {},
    fetch: async () => ({ ok: true, status: 200, json: async () => ({ success: true, date: '2026-12-07',
      url: 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_Black_Marble/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.png',
      ...(maxZoomOfAnswer === undefined ? {} : { max_zoom: maxZoomOfAnswer }) }) }),
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const map = { getMaxZoom: () => 18, removeLayer() {}, getPane() { return null; }, createPane() { return { style: {} }; } };
  return { mgr: new ctx.window.SatelliteIntelligenceManager(map), tileLayers };
}

test('lumières nocturnes : affichées jusqu\'au 18, tuiles du niveau 8 agrandies au-delà', async () => {
  const { mgr, tileLayers } = load(8);
  await mgr.toggleNightlights(true);
  assert.equal(tileLayers.length, 1);
  assert.equal(tileLayers[0].opts.maxZoom, 18);              // avant : 8, la couche disparaissait au zoom 9
  assert.equal(tileLayers[0].opts.maxNativeZoom, 8);
  assert.equal(tileLayers[0].opts.pane, 'satelliteImageryPane');
});

test('imagerie du jour : même règle avec le niveau 9', async () => {
  const { mgr, tileLayers } = load(9);
  await mgr.toggleDailyImagery(true);
  assert.equal(tileLayers[0].opts.maxZoom, 18);
  assert.equal(tileLayers[0].opts.maxNativeZoom, 9);
});

test('réponse sans niveau : aucun niveau inventé (avant : 8 ou 9 par défaut)', async () => {
  const { mgr, tileLayers } = load(undefined);
  await mgr.toggleNightlights(true);
  assert.equal(tileLayers[0].opts.maxNativeZoom, undefined);
  assert.equal(tileLayers[0].opts.maxZoom, 18);
});
