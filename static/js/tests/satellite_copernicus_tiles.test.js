// Tuiles Copernicus du panneau satellite (static/js/satellite.js) : node --test static/js/tests/satellite_copernicus_tiles.test.js
// Audit satellite de décembre 2026, 2.1 et 2.2 (constats C1 et C3), PR S13. Constats sur l'ancien code : le panneau
// demandait le jeton OAuth du compte du serveur à /advanced/token et le collait dans l'adresse de chaque tuile
// (`access_token=`), demandée par le navigateur directement à Copernicus ; une tuile refusée n'était ni redemandée ni
// expliquée. Ces tests échouent sur l'ancien code (8f91750).
//
// Doublures : réponses aux formes de /satellite/api/layer-url/copernicus_* et de la route des tuiles
// (test_copernicus_tiles.py vérifie le service et les routes), une couche Leaflet qui garde ses écouteurs, une image de
// tuile réduite à `src`, `dataset` et `isConnected`. Elles prouvent la logique, pas l'affichage ni Copernicus réel :
// commande du § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');

const TILE_URL = '/satellite/api/copernicus/tile/copernicus_s2_truecolor/{z}/{x}/{y}';
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  copernicus_s2_truecolor: { name: 'Sentinel-2 L2A True Color', type: 'wms', category: 'satellite', requires_auth: true,
    wms_layers: 'TRUE_COLOR', wms_version: '1.3.0', resolution: '10m', min_zoom: 10, native_zoom: 14,
    attribution: '© Copernicus Sentinel Data' },
};
const SERVED = { status: 200, body: { success: true, type: 'copernicus_tiles', url: TILE_URL, tile_size: 512, zoom_offset: -1,
  min_zoom: 10, native_zoom: 14, attribution: '© Copernicus Sentinel Data', requires_auth: true, date_support: false } };

function element(tag, id) {
  const classes = new Set();
  return {
    tag, id, children: [], dataset: {}, style: {}, textContent: '', title: '', className: '', value: '',
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    appendChild(c) { this.children.push(c); return c; },
    append(...xs) { this.children.push(...xs); },
    setAttribute() {}, addEventListener() {},
  };
}

function fakeMap() {
  const onceHandlers = {};
  return {
    zoom: null, center: null, layers: [],
    setView(c, z) { this.center = c; this.zoom = z; return this; },
    createPane() { return { style: {} }; }, getZoom() { return this.zoom; }, getCenter() { return this.center; },
    getMinZoom() { return 0; }, getMaxZoom() { return 18; },
    setZoom(z) {
      setTimeout(() => { this.zoom = z; (onceHandlers.zoomend || []).splice(0).forEach(f => f()); }, 2);
      return this;
    },
    getBounds() { return { getWest: () => 0, getEast: () => 1, getSouth: () => 0, getNorth: () => 1 }; },
    on() { return this; },
    once(ev, fn) { (onceHandlers[ev] = onceHandlers[ev] || []).push(fn); return this; },
    off() { return this; },
    addLayer(l) { this.layers.push(l); return this; },
    removeLayer(l) { this.layers = this.layers.filter(x => x !== l); return this; },
    hasLayer(l) { return this.layers.includes(l); },
    invalidateSize() {},
  };
}

const wait = ms => new Promise(r => setTimeout(r, ms));

/** Charge satellite.js. `layerUrl` répond à /layer-url/copernicus_* ; `tile` à la route des tuiles ({status, body}).
 *  Les délais d'une seconde et plus sont ramenés à 1 ms (nouveaux essais) et consignés dans `delays`. */
async function load({ layerUrl = SERVED, tile } = {}) {
  const fetches = [], toasts = [], banners = [], quotaReads = [], delays = [];
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts) => {
    const l = { kind, url, opts: opts || {}, handlers: {}, addTo(m) { m.addLayer(l); return l; }, setOpacity() {},
      bringToBack() {}, on(ev, fn) { (l.handlers[ev] = l.handlers[ev] || []).push(fn); return l; } };
    return l;
  };
  let map;
  const L = {
    map: () => (map = fakeMap()),
    tileLayer: Object.assign((u, o) => layer('tile', u, o), { wms: (u, o) => layer('wms', u, o) }),
    geoJSON: (d, o) => layer('geojson', null, o), circleMarker: (ll, o) => ({ ll, o }), canvas: () => ({}),
  };
  const json = (body, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: true });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: true });
    if (url.includes('/layer-url/copernicus_')) return json(layerUrl.body, layerUrl.status);
    if (url.includes('/copernicus/tile/') && tile) return json(tile.body, tile.status);
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const ctx = {
    window: {}, document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), addEventListener() {},
    },
    L, protomapsL: { leafletLayer: o => layer('pmtiles', o.url, o) }, fetch, URLSearchParams, clearTimeout,
    setTimeout: (fn, ms) => { if (ms >= 1000) delays.push(ms); return setTimeout(fn, ms >= 1000 ? 1 : ms); },
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
    showQuotaExceededBanner: (msg, resetIn) => banners.push({ msg, resetIn }),
    loadQuota: () => quotaReads.push(1),
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 12 });
  await panel.init();
  panel.showToast = (message, type) => toasts.push({ message, type });
  return { panel, map: () => map, fetches, toasts, banners, quotaReads, delays };
}

const pick = async (panel, id) => { await panel.selectLayer(id); await wait(15); };
const overlays = map => map.layers.filter(l => l.kind === 'tile' || l.kind === 'wms');
const tileImg = (z = 9, x = 260, y = 180) => ({ src: `/satellite/api/copernicus/tile/copernicus_s2_truecolor/${z}/${x}/${y}`,
  dataset: {}, isConnected: true });
const fireError = (layer, img) => layer.handlers.tileerror.forEach(f => f({ tile: img, coords: {} }));

// ── Tests ────────────────────────────────────────────────────────────────────────────────────────────────────────

test('les tuiles viennent du serveur : aucun jeton demandé ni collé dans une adresse, 512 px un niveau plus haut', async () => {
  const { panel, map, fetches, toasts } = await load();
  await pick(panel, 'copernicus_s2_truecolor');
  assert.ok(!fetches.some(u => u.includes('/advanced/token')), 'jeton demandé par le navigateur');
  const shown = overlays(map());
  assert.equal(shown.length, 1);
  assert.equal(shown[0].kind, 'tile');                                     // avant : WMS direct vers Copernicus
  // S22 (audit 3.1) : l'adresse porte la période et le plafond de nuages (satellite_copernicus_period.test.js)
  assert.match(shown[0].url, new RegExp(`^${TILE_URL.replace(/[{}]/g, '\\$&')}\\?from=\\d{4}-\\d{2}-\\d{2}&to=\\d{4}-\\d{2}-\\d{2}&maxcc=30$`));
  assert.doesNotMatch(shown[0].url, /access_token|dataspace|ogc\/wms/);
  assert.equal(shown[0].opts.tileSize, 512);
  assert.equal(shown[0].opts.zoomOffset, -1);
  assert.equal(shown[0].opts.minZoom, 10);
  assert.equal(shown[0].opts.maxNativeZoom, 14);
  assert.equal(toasts[toasts.length - 1].type, 'success');
});

test('Copernicus non configuré sur le serveur : « non disponible » avec la raison, aucune couche', async () => {
  const { panel, map, toasts } = await load({ layerUrl: { status: 503, body: { success: false, error_code: 'not_configured',
    type: 'copernicus_tiles', error: 'non disponible : Copernicus non configuré sur le serveur' } } });
  await pick(panel, 'copernicus_s2_truecolor');
  assert.equal(overlays(map()).length, 0);
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'warning');
  assert.equal(last.message, 'Sentinel-2 L2A True Color : non disponible : Copernicus non configuré sur le serveur');
});

test('tuile refusée : redemandée deux fois (1 s puis 2 s), puis expliquée par la réponse du serveur', async () => {
  const tile = { status: 502, body: { success: false, error_code: 'failed', error: 'Copernicus a répondu 503' } };
  const { panel, map, fetches, toasts, delays } = await load({ tile });
  await pick(panel, 'copernicus_s2_truecolor');
  const [cop] = overlays(map());
  const img = tileImg();
  const base = img.src;
  fireError(cop, img); await wait(10);
  assert.equal(img.src, `${base}?retry=1`);
  fireError(cop, img); await wait(10);
  assert.equal(img.src, `${base}?retry=2`);
  assert.deepEqual(delays.filter(ms => ms === 1000 || ms === 2000), [1000, 2000]);
  assert.ok(!fetches.some(u => u.includes('/copernicus/tile/')), 'diagnostic avant la fin des essais');
  fireError(cop, img); await wait(10);
  assert.equal(img.src, `${base}?retry=2`);                                 // plus de troisième essai
  assert.ok(fetches.includes(base), 'raison non demandée au serveur');
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'warning');
  assert.equal(last.message, 'Sentinel-2 L2A True Color : Copernicus a répondu 503');
});

test('quota atteint : bandeau avec la raison et l\'attente, puis plus aucun nouvel essai', async () => {
  const tile = { status: 429, body: { success: false, error_code: 'refused', quota_exceeded: 'visitor', retry_after: 1800,
    error: 'quota atteint (120 tuiles Copernicus par heure)' } };
  const { panel, map, fetches, banners, quotaReads } = await load({ tile });
  await pick(panel, 'copernicus_s2_truecolor');
  const [cop] = overlays(map());
  const img = tileImg();
  img.dataset.retries = '2';                                                // essais déjà faits
  fireError(cop, img); await wait(10);
  assert.deepEqual(banners, [{ msg: 'quota atteint (120 tuiles Copernicus par heure)', resetIn: 1800 }]);
  assert.ok(quotaReads.length >= 1, 'compteur du panneau non relu');
  const other = tileImg(9, 261, 180);
  const tileFetches = fetches.filter(u => u.includes('/copernicus/tile/')).length;
  fireError(cop, other); await wait(10);
  assert.equal(other.src, tileImg(9, 261, 180).src);                        // ni redemandée…
  assert.equal(fetches.filter(u => u.includes('/copernicus/tile/')).length, tileFetches);   // … ni rediagnostiquée
});

test('une tuile retirée de la carte entre-temps n\'est pas redemandée (elle coûterait du quota)', async () => {
  const { panel, map } = await load();
  await pick(panel, 'copernicus_s2_truecolor');
  const [cop] = overlays(map());
  const img = tileImg();
  fireError(cop, img);
  img.isConnected = false;                                                  // Leaflet l'a retirée (carte déplacée)
  await wait(10);
  assert.doesNotMatch(img.src, /retry/);
});
