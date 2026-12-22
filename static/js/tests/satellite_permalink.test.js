// Permaliens du panneau satellite (static/js/satellite.js) : node --test static/js/tests/satellite_permalink.test.js
// Audit satellite de décembre 2026, 3.7 (constat D7). Sur l'ancien code (6391094), une vue (couche, date, lieu, zoom) ne
// se partageait pas, et ni un rapport, ni une alerte, ni /map ne pouvaient y renvoyer : l'adresse n'était pas lue.
//
// Doublures : une carte Leaflet réduite à ce que le panneau appelle (centre en { lat, lng } comme Leaflet ; un zoom
// demandé ne prend effet qu'à la fin de l'animation), l'adresse de la page, le presse-papiers, des réponses aux formes de
// /satellite/api. Elles prouvent la logique, pas l'affichage : essai du navigateur sur le site, § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');
const FIRMS_STYLE = fs.readFileSync(path.join(ROOT, 'static/js/firms_style.js'), 'utf8');

const PMTILES = '/static/data/basemap.pmtiles';
// Champs du catalogue Python (test_layer_catalog_zoom.py vérifie les vraies valeurs)
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: PMTILES, flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  geopol_local_light: { name: 'GEOPOL — fond local clair', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: PMTILES, flavor: 'light', min_zoom: 0, native_zoom: null },
  gibs_viirs_truecolor: { name: 'VIIRS Corrected Reflectance True Color', type: 'gibs_wmts', category: 'satellite',
    gibs_product: 'VIIRS_NOAA20_CorrectedReflectance_TrueColor', date_support: true, min_zoom: 3, native_zoom: 9 },
  s2cloudless: { name: 'Sentinel-2 Cloudless Mosaic', type: 'xyz', category: 'satellite', resolution: '10m',
    url_template: 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2023_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg',
    min_zoom: 5, native_zoom: 15 },
};
const PAGE = 'https://geopolanalytics.fr/satellite/';

function element(tag, id) {
  const classes = new Set();
  return {
    tag, id, children: [], dataset: {}, style: {}, textContent: '', title: '', className: '', value: '', checked: true,
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    appendChild(c) { this.children.push(c); return c; },
    append(...xs) { this.children.push(...xs); },
    setAttribute() {}, addEventListener() {},
  };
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
    opts: opts || {}, zoom: null, center: null, layers: [], views: [], zooms: [],
    setView(center, zoom) { this.views.push([center, zoom]); this.center = center; this.zoom = zoom; return this; },
    createPane() { return { style: {} }; },
    getZoom() { return this.zoom; },
    getCenter() { return { lat: this.center[0], lng: this.center[1] }; },
    getMinZoom() { return 0; },
    getMaxZoom() { return 18; },
    setZoom(z) {
      this.zooms.push(z);
      if (this.animating) return this;
      this.animating = true;
      setTimeout(() => { this.animating = false; this.zoom = z; fire('zoomend'); fire('moveend'); }, 5);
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

/** Charge satellite.js sur l'adresse `href`. `clipboard` : 'ok' ou 'refused'. */
async function load({ href = PAGE, clipboard = 'ok' } = {}) {
  const elements = {}, fetches = [], toasts = [], copied = [], prompted = [], historyCalls = [];
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'labelsToggle', 'dateInput', 'dateLabel']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts) => {
    const l = { kind, url, opts: opts || {}, addTo(m) { m.addLayer(l); return l; }, setOpacity() {}, bringToBack() {},
      on() { return l; } };
    return l;
  };
  let map;
  const L = {
    map: (id, opts) => (map = fakeMap(opts)),
    tileLayer: Object.assign((url, opts) => layer('tile', url, opts), { wms: (url, opts) => layer('wms', url, opts) }),
    geoJSON: (data, opts) => layer('geojson', null, opts),
    circleMarker: (latlng, opts) => ({ latlng, opts }),
    canvas: () => ({ kind: 'canvas' }),
  };
  const symbol = name => class { constructor(o) { this.cls = name; this.o = o; } };
  const protomapsL = {
    leafletLayer: opts => layer('pmtiles', opts.url, opts), linear: () => () => 12,
    LineLabelSymbolizer: symbol('LineLabel'), CenteredTextSymbolizer: symbol('CenteredText'),
    OffsetTextSymbolizer: symbol('OffsetText'), CircleSymbolizer: symbol('Circle'), LineSymbolizer: symbol('Line'),
    GroupSymbolizer: symbol('Group'),
  };
  const json = body => ({ ok: true, status: 200, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: false });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/layer-url/gibs_')) {
      const date = new URL(url, 'http://x').searchParams.get('date');
      return json({ success: true, type: 'gibs_wmts', date, max_zoom: 9,
        url: `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/${date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg` });
    }
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const toastContainer = element('div', 'toastContainer');
  elements.toastContainer = toastContainer;
  const ctx = {
    window: { prompt: (title, text) => { prompted.push(text); return null; } },
    document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), createTextNode: t => ({ textContent: t }), addEventListener() {},
    },
    location: { href, search: new URL(href).search },
    history: { state: null, replaceState: (...a) => historyCalls.push(['replace', ...a]),
      pushState: (...a) => historyCalls.push(['push', ...a]) },
    navigator: { clipboard: { writeText: async t => { if (clipboard !== 'ok') throw new Error('refusé'); copied.push(t); } } },
    L, protomapsL, fetch, URL, URLSearchParams, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(FIRMS_STYLE, ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 5 });
  const origToast = panel.showToast.bind(panel);
  panel.showToast = (m, t) => { toasts.push(`${t}: ${m}`); return origToast(m, t); };
  await panel.init();
  await wait(15);
  return { panel, map, fetches, toasts, copied, prompted, historyCalls, elements };
}

const gibsDates = fetches => fetches.filter(u => u.includes('/layer-url/gibs_')).map(u => new URL(u, 'http://x').searchParams.get('date'));
const linkOf = s => Object.fromEntries(new URL(s).searchParams);

// ── Tests ────────────────────────────────────────────────────────────────────────────────────────────────────────

test('un lien ouvre la vue qu\'il décrit : couche, date demandée à GIBS, centre et zoom', async () => {
  const { panel, map, fetches, toasts } = await load({
    href: `${PAGE}?layer=gibs_viirs_truecolor&date=2026-11-30&lat=30.6&lon=31.2&z=7` });
  assert.equal(panel.currentLayer, 'gibs_viirs_truecolor');
  assert.deepEqual(gibsDates(fetches), ['2026-11-30']);
  assert.deepEqual([...map.views[0][0]], [30.6, 31.2]);          // la carte s'ouvre sur le lieu du lien
  assert.equal(map.zoom, 7);
  assert.deepEqual(toasts.filter(t => t.startsWith('warning: Lien')), []);
});

test('la couche d\'un lien garde son zoom : aucun départ par le zoom minimal de la couche, aucun zoom intermédiaire', async () => {
  const { map } = await load({ href: `${PAGE}?layer=s2cloudless&lat=48.86&lon=2.35&z=11` });
  assert.equal(map.zoom, 11);
  assert.deepEqual(map.zooms, [], `zooms demandés en chemin : ${map.zooms}`);   // la sélection seule partirait du zoom 5
});

test('sans lien : vue par défaut, aucune couche, aucun message', async () => {
  const { panel, map, toasts } = await load();
  assert.equal(panel.currentLayer, null);
  assert.equal(map.zoom, 5);
  assert.deepEqual(toasts.filter(t => /Lien/.test(t)), []);  // le panneau dit le nombre de couches, rien sur un lien
});

test('valeurs invalides : ignorées et dites, rien de mis à leur place', async () => {
  const bad = await load({ href: `${PAGE}?layer=couche_disparue&date=2026-02-30&lat=95&lon=2&z=7` });
  assert.equal(bad.panel.currentLayer, null);
  assert.equal(bad.map.zoom, 5);                                  // vue par défaut, pas une position corrigée
  const msg = bad.toasts.find(t => t.startsWith('warning: Lien'));
  assert.ok(msg, 'aucun message pour un lien invalide');
  assert.match(msg, /couche « couche_disparue » absente du catalogue/);
  assert.match(msg, /date « 2026-02-30 » invalide/);
  assert.match(msg, /position ou zoom invalides/);

  const partial = await load({ href: `${PAGE}?lat=30&lon=31` });   // zoom manquant : la vue n'est pas devinée
  assert.equal(partial.map.zoom, 5);
  assert.ok(partial.toasts.some(t => /position ou zoom invalides/.test(t)));

  const undated = await load({ href: `${PAGE}?layer=s2cloudless&date=2026-11-30&lat=48.86&lon=2.35&z=11` });
  assert.equal(undated.panel.currentLayer, 's2cloudless');
  assert.ok(undated.toasts.some(t => /date 2026-11-30 ignorée : la couche n'a pas de date/.test(t)));
  assert.notEqual(undated.panel.currentDate, '2026-11-30');

  const base = await load({ href: `${PAGE}?layer=geopol_local_light` });
  assert.equal(base.panel.currentLayer, null);
  assert.ok(base.toasts.some(t => /fond de carte, pas une couche/.test(t)));
});

test('lien de la vue du moment : couche, date de la couche datée, centre à 5 décimales, zoom ; autres paramètres gardés', async () => {
  const { panel, map } = await load({ href: `${PAGE}?ref=rapport-42` });
  await panel.selectLayer('gibs_viirs_truecolor');
  await wait(15);
  panel.setDate('2026-12-01');
  await wait(15);
  map.center = [36.812345678, 370.25];                         // après un tour du monde vers l'est
  map.zoom = 8;
  const q = linkOf(panel.permalink());
  assert.deepEqual(q, { ref: 'rapport-42', layer: 'gibs_viirs_truecolor', date: '2026-12-01', lat: '36.81235',
    lon: '10.25000', z: '8' });

  await panel.selectLayer('s2cloudless');
  await wait(15);
  assert.equal(linkOf(panel.permalink()).date, undefined);     // couche sans date : pas de date dans le lien
  panel.clearLayer();
  const cleared = linkOf(panel.permalink());
  assert.equal(cleared.layer, undefined);
  assert.equal(cleared.lat, '36.81235');
});

test('aller-retour : le lien copié rouvre la même vue', async () => {
  const first = await load();
  await first.panel.selectLayer('gibs_viirs_truecolor');
  await wait(15);
  first.panel.setDate('2026-11-28');
  first.map.center = [-3.4, 29.1];
  first.map.zoom = 6;
  const link = first.panel.permalink();
  const again = await load({ href: link });
  assert.equal(again.panel.currentLayer, 'gibs_viirs_truecolor');
  assert.deepEqual(gibsDates(again.fetches), ['2026-11-28']);
  assert.deepEqual([...again.map.views[0][0]], [-3.4, 29.1]);
  assert.equal(again.map.zoom, 6);
});

test('copie : le lien va au presse-papiers ; refusé, il est montré pour être copié à la main', async () => {
  const ok = await load();
  await ok.panel.copyPermalink();
  assert.equal(ok.copied.length, 1);
  assert.match(ok.copied[0], /^https:\/\/geopolanalytics\.fr\/satellite\/\?lat=/);
  assert.ok(ok.toasts.includes('success: Lien de la vue copié'));

  const refused = await load({ clipboard: 'refused' });
  await refused.panel.copyPermalink();
  assert.equal(refused.prompted.length, 1);
  assert.equal(refused.prompted[0], refused.panel.permalink());
});

test('l\'adresse n\'est pas réécrite pendant la navigation (mesure d\'audience : une page vue par déplacement)', async () => {
  const { panel, map, historyCalls } = await load({ href: `${PAGE}?layer=gibs_viirs_truecolor&lat=30&lon=31&z=6` });
  map.setZoom(8);
  await wait(15);
  await panel.selectLayer('s2cloudless');
  await wait(15);
  panel.clearLayer();
  assert.deepEqual(historyCalls, []);
});
