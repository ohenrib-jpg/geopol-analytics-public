// ESA WorldCover du panneau satellite (static/js/satellite.js) : node --test static/js/tests/satellite_worldcover.test.js
// Audit satellite de décembre 2026, 0.7 (défaut B10). Constat sur l'ancien code : la couche passait par le proxy WMS du
// serveur vers Terrascope, source muette depuis le 07/12/2026 ; le panneau affichait « Couche chargée (proxy) » sur une
// carte vide, et aucun bandeau ne disait que la source ne sert rien sous le zoom 6. Ces tests échouent sur l'ancien code.
//
// Doublures : réponses aux formes de /satellite/api/layer-url/esa_worldcover et /satellite/api/sources/health
// (test_worldcover.py vérifie le service et les routes), un catalogue réduit aux champs du catalogue Python. Elles
// prouvent la logique, pas l'affichage ni la source réelle : commande du § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');

const TEMPLATE = 'https://planetarycomputer.microsoft.com/api/data/v1/mosaic/pc1.1796851231.abc/tiles/WebMercatorQuad/'
  + '{z}/{x}/{y}.png?collection=esa-worldcover&assets=map&colormap_name=esa-worldcover';

const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  esa_worldcover: { name: 'ESA WorldCover (10 m)', type: 'pc_mosaic', category: 'thematic', min_zoom: 6, native_zoom: 14,
    source_min_zoom: 6, vintage: 2021, attribution: '© ESA WorldCover project 2021 · CC BY 4.0 · Microsoft Planetary Computer' },
};

function element(tag, id) {
  const classes = new Set();
  const el = {
    tag, id, children: [], dataset: {}, style: {}, title: '', className: '', value: '', innerHTML: '',
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    appendChild(c) { this.children.push(c); return c; },
    append(...xs) { this.children.push(...xs); },
    setAttribute() {}, addEventListener() {},
  };
  let txt = '';
  Object.defineProperty(el, 'textContent', {
    get: () => txt,
    set: v => { txt = String(v); el.children = []; el.innerHTML = txt.replace(/&/g, '&amp;').replace(/</g, '&lt;'); },
  });
  return el;
}

function fakeMap() {
  const handlers = {}, onceHandlers = {};
  const fire = ev => {
    (handlers[ev] || []).slice().forEach(f => f());
    const once = onceHandlers[ev] || [];
    onceHandlers[ev] = [];
    once.forEach(f => f());
  };
  return {
    zoom: null, center: null, layers: [],
    setView(c, z) { this.center = c; this.zoom = z; return this; },
    createPane() { return { style: {} }; }, getZoom() { return this.zoom; }, getCenter() { return this.center; },
    getMinZoom() { return 0; }, getMaxZoom() { return 18; },
    setZoom(z) { setTimeout(() => { this.zoom = z; fire('zoomend'); }, 2); return this; },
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

/** Charge satellite.js ; `layerUrl` répond à /layer-url/esa_worldcover ({status, body}), `health` à /sources/health. */
async function load({ layerUrl, health } = {}) {
  const fetches = [], toasts = [];
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'sourceHealth']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts) => {
    const l = { kind, url, opts: opts || {}, addTo(m) { m.addLayer(l); return l; }, setOpacity() {}, bringToBack() {} };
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
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: false });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/layer-url/esa_worldcover') && layerUrl) return json(layerUrl.body, layerUrl.status || 200);
    // Ancien code : adresse du proxy WMS du serveur
    if (url.includes('/layer-url/esa_worldcover')) {
      return json({ success: true, url: '/satellite/api/proxy/wms/esa_worldcover', type: 'wms_proxy', wms_layers: 'WORLDCOVER_2021_MAP' });
    }
    if (url.includes('/sources/health') && health) return json(health);
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const ctx = {
    window: {}, document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), addEventListener() {},
    },
    L, protomapsL: { leafletLayer: o => layer('pmtiles', o.url, o) }, fetch, URLSearchParams, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 3 });
  await panel.init();
  panel.showToast = (message, type) => toasts.push({ message, type });
  return { panel, map, fetches, toasts, elements };
}

const pick = async (panel, id) => { await panel.selectLayer(id); await wait(15); };
const tiles = map => map.layers.filter(l => l.kind === 'tile' || l.kind === 'wms');
const VERIFIED = { status: 200, body: { success: true, url: TEMPLATE, type: 'xyz', min_zoom: 6, native_zoom: 14, source_min_zoom: 6,
  vintage: 2021, attribution: '© ESA WorldCover project 2021 · CC BY 4.0 · Microsoft Planetary Computer',
  checked_at: '2026-12-08T21:24:00Z', date_support: false } };

// ── Tests ────────────────────────────────────────────────────────────────────────────────────────────────────────

test('source vérifiée : tuiles lues par le navigateur à l\'adresse servie, jamais sous le zoom 6, millésime dit', async () => {
  const { panel, map, toasts } = await load({ layerUrl: VERIFIED });
  await pick(panel, 'esa_worldcover');
  const shown = tiles(map);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].kind, 'tile');                                   // avant : WMS par le proxy du serveur
  assert.equal(shown[0].url, TEMPLATE);
  assert.equal(shown[0].opts.minZoom, 6);
  assert.equal(shown[0].opts.maxNativeZoom, 14);
  assert.match(shown[0].opts.attribution, /CC BY 4\.0/);
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'success');
  assert.equal(last.message, 'ESA WorldCover (10 m) : carte de 2021, source vérifiée');
});

test('source en échec : « non disponible » avec sa raison, aucune couche affichée', async () => {
  const { panel, map, toasts } = await load({ layerUrl: { status: 503, body: { success: false, error_code: 'source_unavailable',
    error: 'non disponible : tuile témoin refusée (HTTP 503)', type: 'pc_mosaic', layer_id: 'esa_worldcover' } } });
  await pick(panel, 'esa_worldcover');
  assert.equal(tiles(map).length, 0);                                    // avant : couche proxy ajoutée, « chargée »
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'warning');
  assert.equal(last.message, 'ESA WorldCover (10 m) : non disponible : tuile témoin refusée (HTTP 503)');
  assert.doesNotMatch(toasts.map(t => t.message).join(' '), /chargee|vérifiée/);
});

test('sous le zoom 6, le bandeau dit que la source ne sert aucune tuile, pas « peu lisible »', async () => {
  const { panel, map, elements } = await load({ layerUrl: VERIFIED });
  await pick(panel, 'esa_worldcover');
  map.zoom = 4;
  panel._updateZoomBanner();
  assert.equal(elements.zoomBanner.style.display, 'flex');
  assert.equal(elements.zoomBannerText.textContent, '« ESA WorldCover (10 m) » : la source ne sert aucune tuile sous le zoom 6');
  assert.equal(elements.zoomBannerBtn.textContent, 'Zoom 6');
});

test('santé : WorldCover dit son millésime et sa tuile témoin, ou sa raison d\'échec', async () => {
  const health = { success: true, checked_at: '2026-12-08T21:24:00Z', sources: {
    worldcover: { label: 'ESA WorldCover', state: 'ok', reason: null, vintage: 2021,
      source: 'Microsoft Planetary Computer (collection esa-worldcover)', checked_at: '2026-12-08T21:24:00Z' } } };
  const { panel, elements } = await load({ health });
  await panel.loadSourceHealth();
  const item = elements.sourceHealth.children.find(c => c.dataset && c.dataset.source === 'worldcover');
  assert.ok(item, 'WorldCover absent de la santé des sources');
  assert.equal(item.dataset.state, 'ok');
  assert.match(item.title, /Carte de 2021 \(pas l'état présent\), Microsoft Planetary Computer/);
  assert.match(item.title, /Tuile témoin servie aux couleurs de la légende officielle/);

  health.sources.worldcover = { label: 'ESA WorldCover', state: 'failed', reason: 'source injoignable (ConnectionError)' };
  await panel.loadSourceHealth();
  const failed = elements.sourceHealth.children.find(c => c.dataset && c.dataset.source === 'worldcover');
  assert.equal(failed.dataset.state, 'failed');
  assert.match(failed.title, /source injoignable \(ConnectionError\)/);
  assert.doesNotMatch(failed.title, /Tuile témoin servie/);
});
