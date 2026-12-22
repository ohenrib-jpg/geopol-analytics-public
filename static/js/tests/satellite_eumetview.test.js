// Points chauds EUMETView du panneau satellite (static/js/satellite.js) : node --test static/js/tests/satellite_eumetview.test.js
// Audit satellite de décembre 2026, 0.9 : Sentinel-3 SLSTR et MTG (statut « démonstration »), source européenne servie à
// part de FIRMS. Ces tests échouent sur l'ancien code : le type de couche `eumetview_frp` n'y était pas chargé (aucune
// requête, rien d'affiché, aucun message).
//
// Doublures : une carte Leaflet réduite à ce que le panneau appelle, des réponses aux formes de
// /satellite/api/eumetview/frp (test_eumetview_frp.py en vérifie le service et la route), un catalogue réduit aux champs
// du catalogue Python. Elles prouvent la logique, pas l'affichage ni les données réelles : essai du navigateur sur le
// site, § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');
// Depuis S14 (audit 3.6), les points chauds prennent la table de puissances de FIRMS (firms_style.js, chargé par la page
// avant le panneau) : une légende pour les deux sources
const FIRMS_STYLE = fs.readFileSync(path.join(ROOT, 'static/js/firms_style.js'), 'utf8');

const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  eumetview_slstr_frp: { name: 'Sentinel-3 SLSTR — points chauds', type: 'eumetview_frp', category: 'thematic',
    frp_product: 'slstr', frp_hours: 24, product_status: 'operational', min_zoom: 3, native_zoom: null,
    attribution: 'Contains modified Copernicus Sentinel data · EUMETSAT (EUMETView)' },
  eumetview_mtg_frp: { name: 'MTG FCI — points chauds, dernière heure', type: 'eumetview_frp', category: 'thematic',
    frp_product: 'mtg', frp_hours: 1, product_status: 'demonstration', min_zoom: 5, native_zoom: null,
    attribution: 'Contains modified EUMETSAT data · MTG FRP (LSA SAF, demonstration) · EUMETView' },
};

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

/** Élément dont textContent échappe le HTML dans innerHTML, comme le DOM (escapeHtml de satellite.js s'en sert). */
function escapingElement(tag) {
  const el = element(tag);
  let txt = '';
  Object.defineProperty(el, 'textContent', {
    get: () => txt,
    set: v => { txt = String(v); el.innerHTML = txt.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); },
  });
  return el;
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
    opts: opts || {}, zoom: null, center: null, layers: [],
    setView(center, zoom) { this.center = center; this.zoom = zoom; return this; },
    createPane() { return { style: {} }; },
    getZoom() { return this.zoom; },
    getCenter() { return this.center; },
    getMinZoom() { return 0; },
    getMaxZoom() { return 18; },
    setZoom(z) {
      if (this.animating) return this;
      this.animating = true;
      setTimeout(() => { this.animating = false; this.zoom = z; fire('zoomend'); }, 5);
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

/** Charge satellite.js ; `frp` répond à /satellite/api/eumetview/frp ({status, body}). */
async function load({ zoom = 6, frp } = {}) {
  const fetches = [], markers = [], popups = [], geojsons = [], toasts = [];
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts) => {
    const l = { kind, url, opts: opts || {}, addTo(map) { map.addLayer(l); return l; }, setOpacity() {}, bringToBack() {} };
    return l;
  };
  let map;
  const L = {
    map: (id, opts) => (map = fakeMap(opts)),
    tileLayer: Object.assign((url, opts) => layer('tile', url, opts), { wms: (url, opts) => layer('wms', url, opts) }),
    geoJSON: (data, opts) => {
      (data.features || []).forEach(f => {
        const m = opts.pointToLayer(f, { lat: f.geometry.coordinates[1], lng: f.geometry.coordinates[0] });
        markers.push(m);
        if (opts.onEachFeature) opts.onEachFeature(f, { bindPopup: html => popups.push(html) });
      });
      const l = layer('geojson', null, opts);
      geojsons.push(l);
      return l;
    },
    circleMarker: (latlng, opts) => ({ latlng, opts }),
    canvas: () => ({ canvas: true }),
  };
  const protomapsL = { leafletLayer: opts => layer('pmtiles', opts.url, opts) };
  const json = (body, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: false });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/eumetview/frp')) {
      const a = frp(new URL(url, 'http://x').searchParams);
      return json(a.body, a.status || 200);
    }
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const ctx = {
    window: {}, document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => escapingElement(tag), addEventListener() {},
    },
    L, protomapsL, fetch, URLSearchParams, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(FIRMS_STYLE, ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: zoom });
  await panel.init();
  panel.showToast = (message, type) => toasts.push({ message, type });
  return { panel, map, fetches, markers, popups, geojsons, toasts, classes: ctx.window.FirmsStyle.CLASSES };
}

const pick = async (panel, id) => { await panel.selectLayer(id); await wait(15); };
const bbox = (map, z) => {
  const w = 4 * 360 / 2 ** z, h = w / 2, [lat, lng] = map.center;
  return [lng - w / 2, lat - h / 2, lng + w / 2, lat + h / 2].map(v => v.toFixed(4)).join(',');
};

const hotspot = (props, coords = [25, -5]) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: coords },
  properties: Object.assign({ product: 'slstr', satellite: 'Sentinel-3A', observed_at: '2026-12-08T07:46:12Z',
    frp: 19.983934, frp_err: 4.923866, confidence: 100, channel: 'S7', sza: 40.2 }, props) });
const ok = (features, meta) => ({ status: 200, body: { success: true, count: features.length,
  data: { type: 'FeatureCollection', features },
  metadata: Object.assign({ product: 'slstr', label: 'Sentinel-3 SLSTR', status: 'operational', window_hours: 24,
    attribution: 'Contains modified Copernicus Sentinel data 2026 · EUMETSAT (EUMETView)',
    satellites: { S3A: { satellite: 'Sentinel-3A', success: true, count: features.length },
                  S3B: { satellite: 'Sentinel-3B', success: true, count: 0 } } }, meta) } });

// ── Tests ────────────────────────────────────────────────────────────────────────────────────────────────────────

test('SLSTR : requête du produit, de sa fenêtre et de l\'emprise du zoom de départ ; points affichés', async () => {
  const { panel, map, fetches, markers, toasts } = await load({ zoom: 6, frp: () => ok([hotspot({})]) });
  await pick(panel, 'eumetview_slstr_frp');
  assert.equal(map.zoom, 3);
  const call = fetches.find(u => u.includes('/satellite/api/eumetview/frp'));
  assert.ok(call, 'aucune requête EUMETView');                       // avant : la couche n'était pas chargée
  const q = new URL(call, 'http://x').searchParams;
  assert.equal(q.get('product'), 'slstr');
  assert.equal(q.get('hours'), '24');
  assert.equal(q.get('bbox'), bbox(map, 3));
  assert.equal(markers.length, 1);
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'success');
  assert.match(last.message, /1 point chaud/);
  assert.match(last.message, /24 h/);
});

test('l\'attribution servie (avec l\'année) accompagne la couche', async () => {
  const { panel, geojsons } = await load({ frp: () => ok([hotspot({})]) });
  await pick(panel, 'eumetview_slstr_frp');
  assert.equal(geojsons.length, 1);
  assert.equal(geojsons[0].opts.attribution, 'Contains modified Copernicus Sentinel data 2026 · EUMETSAT (EUMETView)');
});

test('fenêtre d\'information : puissance et son incertitude publiées, heure d\'observation UTC, canal', async () => {
  const { panel, popups } = await load({ frp: () => ok([hotspot({})]) });
  await pick(panel, 'eumetview_slstr_frp');
  assert.equal(popups.length, 1);
  assert.match(popups[0], /Sentinel-3A/);
  assert.match(popups[0], /20\.0 MW ± 4\.9 MW/);
  assert.match(popups[0], /2026-12-08 07:46 UTC/);
  assert.match(popups[0], /S7/);
});

test('une valeur non publiée est dite telle, jamais 0, et son point n\'a pas de classe de puissance', async () => {
  const { panel, popups, markers, classes } = await load({ frp: () => ok([
    hotspot({ frp: null, frp_err: null, confidence: null }), hotspot({ frp: 250, frp_err: 12 }, [26, -4])]) });
  await pick(panel, 'eumetview_slstr_frp');
  assert.match(popups[0], /FRP[^<]*: non publiée/);
  assert.match(popups[0], /Confiance[^<]*: non publiée/);
  assert.doesNotMatch(popups[0], /\b0(\.0)? MW/);
  assert.notEqual(markers[0].opts.fillColor, markers[1].opts.fillColor);
  assert.ok(!classes.some(c => c.color === markers[0].opts.fillColor), 'puissance non publiée rangée dans une classe');
  assert.equal(markers[1].opts.fillColor, classes[classes.length - 1].color);   // 250 MW : classe « ≥ 200 MW »
});

test('un échec dit sa raison et rien n\'est affiché à la place', async () => {
  const { panel, toasts, geojsons } = await load({ frp: () => ({ status: 502, body: { success: false,
    error: 'Sentinel-3A : HTTP 503 : Service Unavailable; Sentinel-3B : ConnectTimeout : délai dépassé',
    data: { type: 'FeatureCollection', features: [] }, count: 0, metadata: {} } }) });
  await pick(panel, 'eumetview_slstr_frp');
  assert.equal(geojsons.length, 0);
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'error');
  assert.match(last.message, /HTTP 503/);
  assert.match(last.message, /ConnectTimeout/);
});

test('un satellite en échec est nommé, l\'autre reste affiché', async () => {
  const { panel, toasts, markers } = await load({ frp: () => ok([hotspot({ satellite: 'Sentinel-3B' })], {
    partial: true, satellites: { S3A: { satellite: 'Sentinel-3A', success: false, count: 0, error: 'HTTP 503' },
                                 S3B: { satellite: 'Sentinel-3B', success: true, count: 1 } } }) });
  await pick(panel, 'eumetview_slstr_frp');
  assert.equal(markers.length, 1);
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'warning');
  assert.match(last.message, /en échec : Sentinel-3A/);
});

test('MTG : statut « démonstration » dit, fenêtre d\'une heure, plafond atteint dit', async () => {
  const { panel, fetches, toasts, popups } = await load({ frp: () => ok([hotspot({ product: 'mtg', satellite: 'MTG FCI (0°)' })], {
    product: 'mtg', label: 'MTG FCI', status: 'demonstration', window_hours: 1, truncated: true,
    satellites: { MTG: { satellite: 'MTG FCI (0°)', success: true, count: 1, truncated: true } } }) });
  await pick(panel, 'eumetview_mtg_frp');
  const q = new URL(fetches.find(u => u.includes('/eumetview/frp')), 'http://x').searchParams;
  assert.equal(q.get('product'), 'mtg');
  assert.equal(q.get('hours'), '1');
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'warning');
  assert.match(last.message, /démonstration/);
  assert.match(last.message, /plafond/);
  assert.match(popups[0], /démonstration/);
});

test('emprise hors du disque de MTG : avertissement avec la raison, pas une erreur ni « aucun feu »', async () => {
  const reason = 'emprise hors du disque de MTG FCI : satellite géostationnaire à 0° de longitude';
  const { panel, toasts, geojsons } = await load({ frp: () => ({ status: 200, body: { success: false, error: reason,
    data: { type: 'FeatureCollection', features: [] }, count: 0, metadata: { outside_disk: true } } }) });
  await pick(panel, 'eumetview_mtg_frp');
  assert.equal(geojsons.length, 0);
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'warning');
  assert.match(last.message, /hors du disque/);
});

test('aucune détection : avertissement qui ne dit pas « aucun feu »', async () => {
  const { panel, toasts } = await load({ frp: () => ok([]) });
  await pick(panel, 'eumetview_slstr_frp');
  const last = toasts[toasts.length - 1];
  assert.equal(last.type, 'warning');
  assert.match(last.message, /aucune détection/i);
  assert.doesNotMatch(last.message, /aucun feu/i);
});
