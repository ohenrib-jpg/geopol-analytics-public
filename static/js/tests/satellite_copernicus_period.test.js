// Images Copernicus datées dans le panneau satellite (static/js/satellite.js) :
// node --test static/js/tests/satellite_copernicus_period.test.js
// Audit satellite de décembre 2026, feuille de route 3.1 (S22, § 30). Constat sur l'ancien code (11947c5) : les tuiles
// Sentinel-2 étaient demandées sans période ni plafond de nuages, et Copernicus rendait « la dernière image valide »,
// sans date ; le panneau ne disait aucune date d'acquisition. Les huit tests y échouent.
//
// Doublures : réponses aux formes de /satellite/api/layer-url/copernicus_*, de la route des tuiles et de
// /satellite/api/copernicus/acquisitions (test_copernicus_period.py vérifie le service et les routes, sur des réponses
// réelles du catalogue STAC public de CDSE du 09/12/2026), une carte réduite à ce que le code appelle. Elles prouvent la
// logique, pas l'affichage ni Copernicus réel : essai du navigateur et commandes au § 30.4 et au § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'satellite.js'), 'utf8');
const TILE_URL = '/satellite/api/copernicus/tile/copernicus_s2_truecolor/{z}/{x}/{y}';
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  copernicus_s2_truecolor: { name: 'Sentinel-2 L2A True Color', type: 'wms', category: 'satellite', requires_auth: true,
    wms_layers: 'TRUE_COLOR', resolution: '10m', min_zoom: 10, native_zoom: 14, attribution: '© Copernicus Sentinel Data' },
  gibs_viirs_truecolor: { name: 'VIIRS NOAA-20 True Color', type: 'gibs_wmts', category: 'satellite', date_support: true,
    gibs_product: 'VIIRS_NOAA20_CorrectedReflectance_TrueColor', min_zoom: 3, native_zoom: 9 },
};
const SERVED = { success: true, type: 'copernicus_tiles', url: TILE_URL, tile_size: 512, zoom_offset: -1, min_zoom: 10,
  native_zoom: 14, attribution: '© Copernicus Sentinel Data', requires_auth: true, date_support: false,
  period_required: true, acquisitions_url: '/satellite/api/copernicus/acquisitions' };
// Réponse de /copernicus/acquisitions tirée du catalogue réel du 09/12/2026 (Paris, nuages ≤ 30 % puis ≤ 40 %)
const ACQ = { success: true, products: 4, truncated: false, acquisitions: [
  { datetime: '2026-11-27T10:53:21Z', date: '2026-11-27', platform: 'sentinel-2a',
    tiles: [{ tile: 'MGRS-31UDQ', cloud_cover: 33.24 }] },
  { datetime: '2026-11-13T11:02:19Z', date: '2026-11-13', platform: 'sentinel-2b',
    tiles: [{ tile: 'MGRS-31UDQ', cloud_cover: 3.52 }, { tile: 'MGRS-31UDP', cloud_cover: 2.89 }] },
] };
const TODAY = new Date().toISOString().slice(0, 10);
const minusDays = (iso, n) => { const d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() - n); return d.toISOString().slice(0, 10); };

function element(tag, id) {
  const classes = new Set();
  return {
    tag, id, children: [], dataset: {}, style: {}, textContent: '', title: '', className: '', value: '', max: '',
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    appendChild(c) { this.children.push(c); return c; },
    append(...xs) { this.children.push(...xs); },
    replaceChildren(...xs) { this.children = xs; this.textContent = ''; },
    setAttribute() {}, addEventListener() {},
  };
}
const shownText = el => el.textContent || el.children.map(c => c.textContent).join('');

function fakeMap() {
  const onceHandlers = {}, handlers = {};
  return {
    zoom: null, center: null, layers: [], handlers,
    setView(c, z) { this.center = c; this.zoom = z; return this; },
    createPane() { return { style: {} }; }, getZoom() { return this.zoom; },
    getCenter() { return { lat: this.center[0], lng: this.center[1] }; },
    getMinZoom() { return 0; }, getMaxZoom() { return 18; },
    setZoom(z) { setTimeout(() => { this.zoom = z; (onceHandlers.zoomend || []).splice(0).forEach(f => f()); }, 2); return this; },
    getBounds() {               // fenêtre de 1024 × 512 px autour du centre (sans Mercator : la logique suffit)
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

async function load({ search = '', acq = { status: 200, body: ACQ }, tile } = {}) {
  const fetches = [], toasts = [];
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'cdsePeriodBar', 'cdseTo', 'cdseDays', 'cdseMaxcc', 'cdseAcqInfo']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts) => {
    const l = { kind, url, urls: [url], opts: opts || {}, handlers: {}, addTo(m) { m.addLayer(l); return l; },
      setOpacity() {}, bringToBack() {}, setUrl(u) { l.url = u; l.urls.push(u); return l; },
      on(ev, fn) { (l.handlers[ev] = l.handlers[ev] || []).push(fn); return l; } };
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
    if (url.includes('/layer-url/copernicus_')) return json(SERVED);
    if (url.includes('/copernicus/acquisitions')) return json(acq.body, acq.status);
    if (url.includes('/copernicus/tile/') && tile) return json(tile.body, tile.status);
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const href = `https://geopolanalytics.fr/satellite/${search}`;
  const ctx = {
    window: {}, document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), addEventListener() {},
    },
    location: { href, search: new URL(href).search }, URL,
    L, protomapsL: { leafletLayer: o => layer('pmtiles', o.url, o) }, fetch, URLSearchParams, clearTimeout,
    setTimeout: (fn, ms) => setTimeout(fn, ms >= 700 ? 1 : ms),
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
    showQuotaExceededBanner() {}, loadQuota() {},
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 11, defaultCenter: [48.85, 2.35] });
  panel.showToast = (message, type) => toasts.push({ message, type });
  await panel.init();
  await wait(20);
  return { panel, map: () => map, fetches, toasts, elements };
}

const pick = async (panel, id) => { await panel.selectLayer(id); await wait(20); };
const cdse = map => map.layers.find(l => l.kind === 'tile' && String(l.url).startsWith(TILE_URL.split('{')[0]));
const query = url => Object.fromEntries(new URL(url, 'https://x').searchParams);

test('tuiles demandées pour une période datée : 30 jours jusqu\'à aujourd\'hui, nuages ≤ 30 %, période dite', async () => {
  const { panel, map, toasts, elements } = await load();
  await pick(panel, 'copernicus_s2_truecolor');
  const layer = cdse(map());
  assert.ok(layer, 'aucune couche Copernicus');
  assert.deepEqual(query(layer.url), { from: minusDays(TODAY, 29), to: TODAY, maxcc: '30' });   // avant : sans période
  assert.ok(elements.cdsePeriodBar.classList.contains('visible'));
  assert.deepEqual([elements.cdseTo.value, elements.cdseDays.value, elements.cdseMaxcc.value], [TODAY, '30', '30']);
  const fr = iso => iso.split('-').reverse().join('/');
  assert.ok(toasts.some(t => t.message.startsWith(`Sentinel-2 L2A True Color — période du ${fr(minusDays(TODAY, 29))} au ${fr(TODAY)}, `
    + 'nuages ≤ 30 % (moyenne de chaque produit, pas de la vue)')));
});

test('dates d\'acquisition de la vue, lues pour la même période : chaque passage, son satellite, ses nuages', async () => {
  const { panel, fetches, elements } = await load();
  await pick(panel, 'copernicus_s2_truecolor');
  const asked = fetches.filter(u => u.includes('/copernicus/acquisitions'));
  assert.equal(asked.length, 1);
  const q = query(asked[0]);
  assert.deepEqual([q.from, q.to, q.maxcc], [minusDays(TODAY, 29), TODAY, '30']);
  const [w, s, e, n] = q.bbox.split(',').map(Number);
  assert.ok(w < 2.35 && e > 2.35 && s < 48.85 && n > 48.85 && e - w <= 5);
  const info = elements.cdseAcqInfo;
  assert.equal(info.children[0].textContent, 'En chaque point, la plus récente qui le couvre parmi : ');
  assert.deepEqual(info.children.slice(1).map(c => c.textContent), [
    '27/11/2026 10:53 UTC S2A (33 %)', '13/11/2026 11:02 UTC S2B (3–4 %)']);
  // Virgule décimale en français (S26, audit 3.10)
  assert.equal(info.children[2].title, 'MGRS-31UDQ : 3,52 % de nuages ; MGRS-31UDP : 2,89 % de nuages — cliquer pour n\'afficher que ce jour');
});

test('un clic sur une acquisition n\'affiche que ce jour : tuiles et dates relues pour lui seul', async () => {
  const { panel, map, fetches, elements } = await load();
  await pick(panel, 'copernicus_s2_truecolor');
  const layer = cdse(map());
  elements.cdseAcqInfo.children[2].onclick();
  await wait(20);
  assert.deepEqual(query(layer.url), { from: '2026-11-13', to: '2026-11-13', maxcc: '30' });
  assert.equal(map().layers.filter(l => l.kind === 'tile').length, 1);                      // même couche, autre adresse
  const last = fetches.filter(u => u.includes('/copernicus/acquisitions')).at(-1);
  assert.deepEqual([query(last).from, query(last).to], ['2026-11-13', '2026-11-13']);
  assert.deepEqual([elements.cdseTo.value, elements.cdseDays.value], ['2026-11-13', '1']);
  assert.equal(elements.cdseAcqInfo.children[0].textContent, 'Acquisition : ');
});

test('aucune acquisition sous le plafond : l\'image est dite vide ; catalogue en échec : l\'image est dite non datée', async () => {
  const none = await load({ acq: { status: 200, body: { success: true, acquisitions: [], products: 0, truncated: false } } });
  await pick(none.panel, 'copernicus_s2_truecolor');
  assert.equal(shownText(none.elements.cdseAcqInfo), 'Aucune acquisition de la période sous 30 % de nuages dans la vue : '
    + 'l\'image est vide ; élargir la période ou le plafond');
  const down = await load({ acq: { status: 503, body: { success: false, error_code: 'source_unavailable',
    error: 'non disponible : catalogue Copernicus injoignable (ConnectTimeout)' } } });
  await pick(down.panel, 'copernicus_s2_truecolor');
  assert.equal(shownText(down.elements.cdseAcqInfo),
    'Dates d\'acquisition non disponible : catalogue Copernicus injoignable (ConnectTimeout) : l\'image n\'est pas datée');
});

test('vue trop large pour lire les dates : rien n\'est demandé, c\'est dit', async () => {
  const { panel, map, fetches, elements } = await load();
  await pick(panel, 'copernicus_s2_truecolor');
  const before = fetches.filter(u => u.includes('/copernicus/acquisitions')).length;
  map().zoom = 6;                                                    // 22° de large
  map().handlers.moveend.forEach(f => f());
  await wait(20);
  assert.equal(fetches.filter(u => u.includes('/copernicus/acquisitions')).length, before);
  assert.equal(elements.cdseAcqInfo.textContent, 'Dates d\'acquisition : rapprocher la vue (5° de côté au plus) pour les lire');
});

test('une tuile redemandée garde sa période (sinon le serveur la refuse)', async () => {
  const tile = { status: 502, body: { success: false, error_code: 'failed', error: 'Copernicus a répondu 503' } };
  const { panel, map, fetches } = await load({ tile });
  await pick(panel, 'copernicus_s2_truecolor');
  const layer = cdse(map());
  const base = `/satellite/api/copernicus/tile/copernicus_s2_truecolor/9/260/180?from=2026-11-09&to=2026-12-08&maxcc=30`;
  const img = { src: base, dataset: {}, isConnected: true };
  const fire = () => layer.handlers.tileerror.forEach(f => f({ tile: img, coords: {} }));
  fire(); await wait(10);
  assert.equal(img.src, `${base}&retry=1`);                          // avant : `…/180?retry=1`, période perdue
  fire(); await wait(10);
  assert.equal(img.src, `${base}&retry=2`);
  fire(); await wait(10);
  assert.ok(fetches.includes(base), 'raison demandée sans la période');
});

test('lien : la période et le plafond d\'une image Copernicus s\'ouvrent et s\'écrivent', async () => {
  const { panel, map, toasts } = await load({
    search: '?layer=copernicus_s2_truecolor&date=2026-11-13&days=1&maxcc=10&lat=48.85&lon=2.35&z=11' });
  await wait(20);
  assert.deepEqual(query(cdse(map()).url), { from: '2026-11-13', to: '2026-11-13', maxcc: '10' });
  const q = new URL(panel.permalink()).searchParams;
  assert.deepEqual([q.get('date'), q.get('days'), q.get('maxcc')], ['2026-11-13', '1', '10']);
  assert.ok(!toasts.some(t => t.message.startsWith('Lien :')));
});

test('lien : période ou plafond invalides ignorés et dits ; sur une couche sans période, ignorés et dits', async () => {
  const bad = await load({ search: '?layer=copernicus_s2_truecolor&days=12&maxcc=35&lat=48.85&lon=2.35&z=11' });
  await wait(20);
  assert.deepEqual(query(cdse(bad.map()).url), { from: minusDays(TODAY, 29), to: TODAY, maxcc: '30' });
  const warn = bad.toasts.find(t => t.message.startsWith('Lien :'));
  assert.equal(warn.message, 'Lien : période « 12 » invalide (1, 7, 30, 90, 365 jours), ignorée ; '
    + 'plafond de nuages « 35 » invalide (10, 30, 50, 100 %), ignoré');
  const gibs = await load({ search: '?layer=gibs_viirs_truecolor&days=7&lat=48.85&lon=2.35&z=6' });
  await wait(20);
  assert.ok(gibs.toasts.some(t => t.message === 'Lien : période ignorée : couche sans période'));
  assert.equal(new URL(gibs.panel.permalink()).searchParams.get('days'), null);
});
