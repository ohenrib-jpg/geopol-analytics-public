// Santé des sources du panneau satellite (static/js/satellite.js) : node --test static/js/tests/satellite_source_health.test.js
// Audit satellite de décembre 2026, 0.6 (défaut B6). Constat sur l'ancien code : « NASA GIBS (18) · NASA FIRMS (✓) ·
// Copernicus (5) » comptait des couches déclarées, sans aucune requête ; le ✓ de FIRMS s'affichait dès qu'une couche NASA
// existait, vert pendant que FIRMS ne renvoyait rien. Ces tests échouent sur l'ancien code.
//
// Doublures : réponses aux formes de /satellite/api/sources/health (test_source_health.py vérifie la route et les
// diagnostics). Elles prouvent la logique, pas l'état réel des sources : commande du § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');

const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  gibs_viirs_truecolor: { name: 'VIIRS True Color', type: 'gibs_wmts', category: 'satellite',
    gibs_product: 'VIIRS_NOAA20_CorrectedReflectance_TrueColor', date_support: true, min_zoom: 3, native_zoom: 9 },
  nasa_firms_viirs: { name: 'NASA FIRMS VIIRS Active Fires', type: 'firms_api', category: 'thematic',
    firms_api_source: 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT', firms_days: 1, min_zoom: 5, native_zoom: null },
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

/** Texte visible d'un élément : son texte, ou celui de ses enfants, ou son HTML (ancien code : innerHTML). */
const text = el => (typeof el === 'string' ? el
  : (el.textContent || '') + el.children.map(text).join('') + (el.children.length || el.textContent ? '' : el.innerHTML || ''));

function fakeMap() {
  return {
    zoom: 5, center: [20, 10], layers: [],
    setView(c, z) { this.center = c; this.zoom = z; return this; },
    createPane() { return { style: {} }; }, getZoom() { return this.zoom; }, getCenter() { return this.center; },
    getMinZoom() { return 0; }, getMaxZoom() { return 18; }, setZoom() { return this; },
    on() { return this; }, once() { return this; }, off() { return this; },
    addLayer(l) { this.layers.push(l); return this; }, removeLayer() { return this; }, hasLayer() { return false; },
    invalidateSize() {},
  };
}

async function load(health) {
  const fetches = [];
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'sourceHealth']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts) => ({ kind, url, opts: opts || {}, addTo(m) { m.addLayer(this); return this; },
    setOpacity() {}, bringToBack() {} });
  const L = {
    map: () => fakeMap(),
    tileLayer: Object.assign((u, o) => layer('tile', u, o), { wms: (u, o) => layer('wms', u, o) }),
    geoJSON: (d, o) => layer('geojson', null, o), circleMarker: (ll, o) => ({ ll, o }),
  };
  const json = (body, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: false });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/sources/health')) return json(health.body, health.status || 200);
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
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 5 });
  await panel.init();
  await panel.loadSourceHealth();
  return { panel, fetches, div: elements.sourceHealth };
}

const HEALTH = {
  success: true, checked_at: '2026-12-08T21:00:00Z',
  sources: {
    firms: { label: 'NASA FIRMS', state: 'failed', reason: 'calcul de la grille en échec : empty (sources muettes)',
      satellites: {}, grid_generated_at: null, grid_age_minutes: null },
    eumetview: { label: 'EUMETView (Sentinel-3, MTG)', state: 'ok', reason: null, layers: {
      S3A: { satellite: 'Sentinel-3A', success: true, latest_observation: '2026-12-08T17:30:56Z', age_minutes: 206 },
      MTG: { satellite: 'MTG FCI (0°)', success: true, latest_observation: '2026-12-08T20:38:30Z', age_minutes: 18 } } },
    gibs: { label: 'NASA GIBS', state: 'partial', reason: '1 série(s) en retard ou arrêtée(s)', layers_checked: 22, verified: 22,
      stale: [{ layer: 'gibs_aqua_truecolor', latest_date: '2026-11-30' }], no_data: [], unverified: [] },
    copernicus: { label: 'Copernicus', state: 'ok', reason: null, token_age_minutes: 20, token_expires_in_minutes: 39,
      last_tile: { success: false, at: '2026-12-08T20:56:00Z', age_minutes: 4, error: 'Copernicus a répondu 503' },
      tiles: null },
  },
};

const items = div => div.children.filter(c => c && c.dataset && c.dataset.source);

test('la santé est lue sur le serveur, pas déduite du catalogue', async () => {
  const { fetches } = await load({ body: HEALTH });
  assert.ok(fetches.some(u => u.includes('/satellite/api/sources/health')), 'aucune requête de santé');
});

test('FIRMS en échec est dit en échec, avec sa raison, et jamais « ✓ »', async () => {
  const { div } = await load({ body: HEALTH });
  assert.doesNotMatch(text(div), /✓/);
  const firms = items(div).find(i => i.dataset.source === 'firms');
  assert.ok(firms, 'pas d\'entrée FIRMS mesurée');
  assert.equal(firms.dataset.state, 'failed');
  assert.match(text(firms), /NASA FIRMS : en échec/);
  assert.match(firms.title, /sources muettes/);
});

test('chaque source dit son état mesuré et son détail', async () => {
  const { div } = await load({ body: HEALTH });
  const by = Object.fromEntries(items(div).map(i => [i.dataset.source, i]));
  assert.deepEqual(Object.keys(by), ['firms', 'eumetview', 'gibs', 'copernicus']);
  assert.equal(by.gibs.dataset.state, 'partial');
  assert.match(by.gibs.title, /gibs_aqua_truecolor/);
  assert.match(by.eumetview.title, /Sentinel-3A : dernière observation 2026-12-08 17:30 UTC \(il y a 3 h 26\)/);
  assert.match(by.eumetview.title, /MTG FCI \(0°\) : dernière observation 2026-12-08 20:38 UTC \(il y a 18 min\)/);
  assert.match(by.copernicus.title, /Dernière tuile demandée à Copernicus par le serveur : Copernicus a répondu 503, il y a 4 min/);
});

test('santé illisible : « non disponible » avec la raison, aucune source affichée comme saine', async () => {
  const { div } = await load({ body: { success: false, error: 'erreur interne (RuntimeError)' }, status: 500 });
  assert.match(text(div), /Santé des sources non disponible/);
  assert.equal(items(div).length, 0);
  assert.doesNotMatch(text(div), /✓|#4caf50/);
});

// Contrôle croisé FIRMS / Sentinel-3 SLSTR (audit satellite 0.6, S10) : publié tel quel, sans verdict ; absent, il le dit.
const firmsWith = cc => JSON.parse(JSON.stringify({ ...HEALTH, sources: { ...HEALTH.sources, firms: {
  label: 'NASA FIRMS', state: 'ok', reason: null, grid_generated_at: '2026-12-08T20:30:00Z', grid_age_minutes: 30,
  satellites: { 'NOAA-20': { success: true, count: 47044, latest_acquisition: '2026-12-08T18:42:00Z', age_minutes: 138 } },
  cross_check: cc } } }));

test('le contrôle croisé SLSTR est montré avec ses deux parts, ses comptes et son caractère partiel', async () => {
  const { div } = await load({ body: firmsWith({
    success: true, partial: true, incomplete: ['SLSTR Sentinel-3B en échec (délai dépassé)'], cell_deg: 0.5,
    firms: { detections: 93007 }, slstr: { detections: 7556 },
    slstr_in_firms_cells: { count: 7068, share: 0.935 }, firms_in_slstr_cells: { count: 60422, share: 0.65 } }) });
  const firms = items(div).find(i => i.dataset.source === 'firms');
  assert.match(firms.title, /Contrôle croisé avec Sentinel-3 SLSTR \(24 h, cellules de 0,5°\)/);
  assert.match(firms.title, /93,5 % des 7\s?556 détections SLSTR dans une cellule FIRMS/);
  assert.match(firms.title, /65 % des 93\s?007 détections FIRMS dans une cellule SLSTR/);
  assert.match(firms.title, /partiel : SLSTR Sentinel-3B en échec \(délai dépassé\)/);
  assert.equal(firms.dataset.state, 'ok');                       // le contrôle ne juge pas FIRMS
});

test('contrôle croisé absent : « non disponible » avec la raison, aucune part affichée', async () => {
  const { div } = await load({ body: firmsWith({ success: false, error: 'grille calculée avant le contrôle croisé' }) });
  const firms = items(div).find(i => i.dataset.source === 'firms');
  assert.match(firms.title, /Contrôle croisé avec Sentinel-3 SLSTR non disponible \(grille calculée avant le contrôle croisé\)/);
  assert.doesNotMatch(firms.title, /%/);
});
