// Valeur d'un point d'une couche GIBS, au clic, dans le panneau satellite (static/js/satellite.js) :
// node --test static/js/tests/satellite_gibs_value.test.js
// Audit satellite de décembre 2026, feuille de route 3.8 (S24, § 32). Constat sur l'ancien code (4ef2bca) : un clic sur
// la carte ne lisait rien ; aucune valeur d'une couche GIBS n'était dite. Cinq des six tests y échouent ; celui de la
// couche sans table exacte (le clic ne demande rien) y passe, puisque rien n'était lu : il garde ce comportement.
//
// Doublures : réponses aux formes de /satellite/api/gibs/value (test_gibs_colormap.py vérifie le service et la route,
// sur des extraits des tables officielles), une carte réduite à ce que le code appelle. Elles prouvent la logique, pas
// ce que GIBS sert : essai du navigateur et commande au § 32.4 et au § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'satellite.js'), 'utf8');
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  gibs_viirs_n21_i5_night: { name: 'VIIRS NOAA-21 Thermique I5 (Nuit)', type: 'gibs_wmts', category: 'thematic',
    gibs_product: 'VIIRS_NOAA21_Brightness_Temp_BandI5_Night', gibs_colormap: 'VIIRS_Brightness_Temp_BandI5',
    date_support: true, min_zoom: 3, native_zoom: 9 },
  gibs_viirs_flood_3day: { name: 'VIIRS Inondations (fenêtre de 3 jours)', type: 'gibs_wmts', category: 'thematic',
    gibs_product: 'VIIRS_Combined_Flood_3-Day', gibs_colormap: 'MODIS_Flood', date_support: true, min_zoom: 3, native_zoom: 9 },
  gibs_viirs_n20_dnb: { name: 'VIIRS NOAA-20 Day/Night Band (quotidien)', type: 'gibs_wmts', category: 'satellite',
    gibs_product: 'VIIRS_NOAA20_DayNightBand', date_support: true, min_zoom: 3, native_zoom: 7 },
};
const CM = name => ({ name, url: `https://gibs.earthdata.nasa.gov/colormaps/v1.3/${name}.xml`, read_at: '2026-12-09T13:00:00Z' });
// Réponses relevées le 09/12/2026 avec le code de la branche (Le Caire de nuit, 07/12 ; Sibérie occidentale, 08/12)
const I5 = { success: true, state: 'value', layer: 'gibs_viirs_n21_i5_night', date: '2026-12-07', served_check: 'verified',
  zoom: 9, pixel_m: 265, colormap: CM('VIIRS_Brightness_Temp_BandI5'),
  reading: { kind: 'interval', quantity: 'Brightness Temperature', units: 'K', min: 280.3, max: 281.0, min_closed: false,
    max_closed: true, label: '280.3 – 281.0' } };
const FLOOD = { success: true, state: 'value', layer: 'gibs_viirs_flood_3day', date: '2026-12-08', served_check: 'verified',
  zoom: 9, pixel_m: 166, colormap: CM('MODIS_Flood'), reading: { kind: 'class', quantity: 'Water Product', label: 'Flood' } };
const NDVI_SEA = { success: true, state: 'transparent', date: '2026-12-08', served_check: 'verified', zoom: 8, pixel_m: 521,
  colormap: CM('MODIS_NDVI'), transparent: [{ kind: 'nodata', label: 'Fill' },
    { kind: 'value', quantity: 'Vegetation Indices', units: null, label: null, interval: { min: -0.2, max: -0.0999 } },
    { kind: 'value', quantity: 'Vegetation Indices', units: null, label: null, interval: { min: -0.0999, max: 0.0001 } }] };

function element(tag, id) {
  const classes = new Set();
  return { tag, id, children: [], dataset: {}, style: {}, textContent: '', title: '', className: '', value: '',
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    appendChild(c) { this.children.push(c); return c; }, append(...xs) { this.children.push(...xs); },
    replaceChildren(...xs) { this.children = xs; }, setAttribute() {}, addEventListener() {},
    // comme le navigateur : le texte d'un élément, échappé (escapeHtml du panneau s'en sert)
    get innerHTML() { return String(this.textContent).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); } };
}

function fakeMap() {
  const onceHandlers = {}, handlers = {};
  return {
    zoom: null, center: null, layers: [], handlers,
    setView(c, z) { this.center = c; this.zoom = z; return this; },
    createPane() { return { style: {} }; }, getZoom() { return this.zoom; },
    getCenter() { return { lat: this.center[0], lng: this.center[1] }; },
    getMinZoom() { return 0; }, getMaxZoom() { return 18; },
    setZoom(z) { setTimeout(() => { this.zoom = z; (onceHandlers.zoomend || []).splice(0).forEach(f => f()); }, 2); return this; },
    getBounds() {
      const w = 4 * 360 / 2 ** this.zoom, h = w / 2, [lat, lng] = this.center;
      return { getWest: () => lng - w / 2, getEast: () => lng + w / 2, getSouth: () => lat - h / 2, getNorth: () => lat + h / 2 };
    },
    on(ev, fn) { (handlers[ev] = handlers[ev] || []).push(fn); return this; },
    once(ev, fn) { (onceHandlers[ev] = onceHandlers[ev] || []).push(fn); return this; },
    off() { return this; },
    click(lat, lng) { return Promise.all((handlers.click || []).map(f => f({ latlng: { lat, lng } }))); },
    addLayer(l) { this.layers.push(l); return this; },
    removeLayer(l) { this.layers = this.layers.filter(x => x !== l); return this; },
    hasLayer(l) { return this.layers.includes(l); },
    invalidateSize() {},
  };
}

const wait = ms => new Promise(r => setTimeout(r, ms));

async function load(value) {
  const fetches = [], popups = [];
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts) => {
    const l = { kind, url, opts: opts || {}, addTo(m) { m.addLayer(l); return l; }, setOpacity() {}, bringToBack() {},
      on() { return l; } };
    return l;
  };
  let map;
  const L = {
    map: () => (map = fakeMap()),
    tileLayer: Object.assign((u, o) => layer('tile', u, o), { wms: (u, o) => layer('wms', u, o) }),
    geoJSON: (d, o) => layer('geojson', null, o), circleMarker: (ll, o) => ({ ll, o }), canvas: () => ({}),
    popup: opts => { const p = { opts, setLatLng(ll) { p.ll = ll; return p; }, setContent(h) { p.html = h; return p; },
      openOn(m) { popups.push(p); return p; } }; return p; },
  };
  const json = (body, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)) });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/layer-url/')) {
      const d = new URL(url, 'https://x').searchParams.get('date');
      return json({ success: true, type: 'gibs_wmts', date: d, served_check: 'verified', url: `https://gibs.example/${d}/{z}/{y}/{x}.png` });
    }
    if (url.includes('/gibs/value')) return json(value.body, value.status || 200);
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const ctx = {
    window: {}, document: { getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), addEventListener() {} },
    location: { href: 'https://geopolanalytics.fr/satellite/', search: '' }, URL,
    L, protomapsL: { leafletLayer: o => layer('pmtiles', o.url, o) }, fetch, URLSearchParams, clearTimeout,
    setTimeout: (fn, ms) => setTimeout(fn, ms >= 700 ? 1 : ms),
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 6, defaultCenter: [30.05, 31.25] });
  await panel.init();
  panel.showToast = () => {};
  return { panel, map: () => map, fetches, popups };
}

const lines = html => html.replace(/<b>|<\/b>/g, '').split('<br>')
  .map(l => l.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&'));

test('clic : intervalle de la table officielle, K et °C, date de l\'image, taille du pixel, nom de la table', async () => {
  const { panel, map, fetches, popups } = await load({ body: I5 });
  panel.setDate('2026-12-07');
  await panel.selectLayer('gibs_viirs_n21_i5_night'); await wait(20);
  await map().click(30.05, 391.25);                                        // un tour du monde plus loin
  const asked = new URL(fetches.find(u => u.includes('/gibs/value')), 'https://x').searchParams;
  assert.deepEqual([asked.get('layer'), asked.get('lat'), asked.get('lon'), asked.get('date')],
    ['gibs_viirs_n21_i5_night', '30.05000', '31.25000', '2026-12-07']);
  assert.deepEqual(lines(popups.at(-1).html), ['VIIRS NOAA-21 Thermique I5 (Nuit)', '280,3 à 281 K (7,15 à 7,85 °C)',
    'image du 07/12/2026 · pixel d\'environ 265 m · table officielle GIBS VIIRS_Brightness_Temp_BandI5']);
});

test('clic sur une couche de classes : la classe, en français', async () => {
  const { panel, map, popups } = await load({ body: FLOOD });
  await panel.selectLayer('gibs_viirs_flood_3day'); await wait(20);
  await map().click(57, 67);
  assert.equal(lines(popups.at(-1).html)[1], 'inondation');
});

test('pixel transparent : aucune valeur, ce qu\'il peut être, sans en choisir un', async () => {
  const { panel, map, popups } = await load({ body: NDVI_SEA });
  await panel.selectLayer('gibs_viirs_flood_3day'); await wait(20);
  await map().click(31.6, 31);
  assert.equal(lines(popups.at(-1).html)[1], 'Aucune valeur lisible : pas de donnée, ou -0,2 à -0,0999, ou -0,0999 à 0,0001 '
    + '(indiscernables : la table ne les colore pas)');
});

test('lecture impossible : la raison du serveur, aucune valeur', async () => {
  const { panel, map, popups } = await load({ status: 422, body: { success: false, error_code: 'unknown_color',
    error: 'couleur (12, 34, 56) absente de la table officielle MODIS_Flood : aucune valeur lue' } });
  await panel.selectLayer('gibs_viirs_flood_3day'); await wait(20);
  await map().click(57, 67);
  assert.deepEqual(lines(popups.at(-1).html), ['VIIRS Inondations (fenêtre de 3 jours)',
    'Aucune valeur lue : couleur (12, 34, 56) absente de la table officielle MODIS_Flood : aucune valeur lue']);
});

test('couche sans table exacte (bande jour/nuit) : le clic ne demande rien', async () => {
  const { panel, map, fetches, popups } = await load({ body: I5 });
  await panel.selectLayer('gibs_viirs_n20_dnb'); await wait(20);
  await map().click(30, 31);
  assert.ok(!fetches.some(u => u.includes('/gibs/value')));
  assert.equal(popups.length, 0);
});

test('le message de chargement dit qu\'un clic lit la valeur, seulement pour une couche lisible', async () => {
  const { panel } = await load({ body: I5 });
  const fn = (id, d) => panel._gibsServedMessage(LAYERS[id], { served_check: 'verified', date: d }).text;
  assert.match(fn('gibs_viirs_n21_i5_night', '2026-12-07'), / — clic sur la carte : valeur du point, en intervalle$/);
  assert.doesNotMatch(fn('gibs_viirs_n20_dnb', '2026-12-07'), /clic/);
});
