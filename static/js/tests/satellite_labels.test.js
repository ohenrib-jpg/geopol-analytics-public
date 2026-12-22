// Noms et frontières au-dessus de l'imagerie dans le panneau satellite (static/js/satellite.js) :
// node --test static/js/tests/satellite_labels.test.js
// Audit satellite de décembre 2026, 3.4 (constat D1). Sur l'ancien code (ef33060), une couche d'imagerie recouvrait le
// fond local, donc ses noms et ses frontières : une vue VIIRS au zoom 9 ne disait plus où l'on était.
//
// Doublures : une carte Leaflet réduite à ce que le panneau appelle, des réponses aux formes de /satellite/api, et une
// protomaps-leaflet dont les classes de symboles (les noms exportés par la version servie, relevés sur le site le
// 09/12/2026) retiennent leurs options. Elles prouvent la logique, pas le rendu : essai du navigateur sur le site avec
// la vraie bibliothèque, § 8.6 de l'audit.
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
  gebco_bathymetry: { name: 'GEBCO Bathymetry', type: 'wms', category: 'thematic', wms_url: 'https://wms.gebco.net/mapserv',
    wms_layers: 'GEBCO_LATEST', min_zoom: 2, native_zoom: 8 },
  nasa_firms_viirs_5d: { name: 'NASA FIRMS VIIRS Active Fires (5 jours)', type: 'firms_api', category: 'thematic',
    firms_api_source: 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT', firms_days: 5, min_zoom: 5, native_zoom: null },
};

// Classes de symboles de protomaps-leaflet : chacune retient ses options
const SYMBOLIZERS = ['LineLabelSymbolizer', 'CenteredTextSymbolizer', 'OffsetTextSymbolizer', 'CircleSymbolizer',
  'LineSymbolizer', 'PolygonSymbolizer'];
function symbolizerClasses() {
  const out = {};
  for (const name of SYMBOLIZERS) out[name] = class { constructor(o) { this.cls = name; this.o = o; } };
  out.GroupSymbolizer = class { constructor(list) { this.cls = 'GroupSymbolizer'; this.list = list; } };
  out.linear = () => () => 12;           // taille du texte selon le zoom : pas l'objet de ces tests
  return out;
}
/** Symboles de texte d'une règle (un groupe en contient plusieurs) */
const textSymbols = s => (s.cls === 'GroupSymbolizer' ? s.list.flatMap(textSymbols)
  : (/Text|LineLabel/.test(s.cls) ? [s] : []));
const feature = (props, geomType = 1) => ({ props, geomType });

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
    opts: opts || {}, zoom: null, center: null, layers: [], panes: {},
    setView(center, zoom) { this.center = center; this.zoom = zoom; return this; },
    createPane(name) { return (this.panes[name] = { style: {} }); },
    getZoom() { return this.zoom; },
    getCenter() { return this.center; },
    getMinZoom() { return 0; },
    getMaxZoom() { return 18; },
    setZoom(z) {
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

/** Charge satellite.js. `stored` : contenu initial du localStorage ; `noImage` : dates sans image GIBS. */
async function load({ zoom = 5, stored = {}, noImage = [] } = {}) {
  const elements = {}, created = [];
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'labelsToggle', 'firesLegend', 'firesLegendNote', 'fires-legend-items']) {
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
    geoJSON: (data, opts) => { const l = layer('geojson', null, opts); delete l.setOpacity; l.setStyle = () => {}; return l; },
    circleMarker: (latlng, opts) => ({ latlng, opts }),
    canvas: () => ({ kind: 'canvas' }),
  };
  const protomapsL = {
    ...symbolizerClasses(),
    leafletLayer: opts => {
      const l = layer('pmtiles', opts.url, opts);
      created.push(l);
      return l;
    },
  };
  const json = body => ({ ok: true, status: 200, json: async () => body });
  const fetch = async url => {
    url = String(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: false });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/layer-url/gibs_')) {
      const date = new URL(url, 'http://x').searchParams.get('date') || '2026-12-07';
      if (noImage.includes(date)) {
        return json({ success: false, error_code: 'no_image', error: `aucune image le ${date}` });
      }
      return json({ success: true, type: 'gibs_wmts', date, max_zoom: 9,
        url: `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/${date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg` });
    }
    if (url.includes('/firms/active')) {
      return json({ success: true, count: 0, data: { type: 'FeatureCollection', features: [] }, metadata: { window_hours: 120, sources: {} } });
    }
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const store = new Map(Object.entries(stored));
  const ctx = {
    window: {}, document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), createTextNode: t => ({ textContent: t }), addEventListener() {},
    },
    L, protomapsL, fetch, URLSearchParams, setTimeout, clearTimeout,
    localStorage: { getItem: k => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(FIRMS_STYLE, ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: zoom });
  await panel.init();
  return { panel, map, elements, store, created };
}

const pick = async (panel, id) => { await panel.selectLayer(id); await wait(15); };
const labels = map => map.layers.filter(l => l.kind === 'pmtiles' && l.opts.pane === 'labelsPane');
const base = map => map.layers.filter(l => l.opts && l.opts.pane === 'basemapPane');

// ── Tests ────────────────────────────────────────────────────────────────────────────────────────────────────────

test('sur une couche d\'imagerie (GIBS) : un calque des noms et frontières du PMTiles local, au-dessus des tuiles', async () => {
  const { panel, map } = await load();
  await pick(panel, 'gibs_viirs_truecolor');
  const over = labels(map);
  assert.equal(over.length, 1, 'aucun calque des noms et frontières au-dessus de l\'imagerie');
  assert.equal(over[0].url, PMTILES);                        // même fichier que le fond : rien de plus à télécharger
  // Le volet : au-dessus des tuiles d'imagerie (200) et du fond (100), sous les points et les bulles (400 et plus) ;
  // il ne prend pas les clics, qui vont aux couches dessous
  const pane = map.panes.labelsPane;
  assert.ok(pane.style.zIndex > 200 && pane.style.zIndex < 400, `volet au niveau ${pane.style.zIndex}`);
  assert.equal(pane.style.pointerEvents, 'none');
});

test('le calque ne recouvre pas l\'imagerie : pas de fond, aucune surface, des traits de frontières seulement', async () => {
  const { panel, map } = await load();
  await pick(panel, 'gibs_viirs_truecolor');
  const [over] = labels(map);
  assert.equal(over.opts.flavor, undefined);                 // un style donné peindrait son fond sur toute la tuile
  assert.equal(over.opts.backgroundColor, undefined);
  assert.ok(over.opts.paintRules.length > 0);
  for (const r of over.opts.paintRules) {
    assert.equal(r.dataLayer, 'boundaries');
    assert.equal(r.symbolizer.cls, 'LineSymbolizer');
  }
});

test('chaque nom est cerné d\'un liseré : lisible sur un désert ou des nuages comme sur une forêt', async () => {
  // Le style sombre de la bibliothèque n'en met pas aux eaux, aux pays ni aux villes (largeur 0, relevé du 09/12/2026)
  const { panel, map } = await load();
  await pick(panel, 'gibs_viirs_truecolor');
  const [over] = labels(map);
  const texts = over.opts.labelRules.flatMap(r => textSymbols(r.symbolizer));
  assert.equal(texts.length, over.opts.labelRules.length);   // un texte par règle (le groupe : un point et un texte)
  for (const s of texts) {
    assert.ok(s.o.stroke, `${s.cls} sans liseré`);
    assert.ok(s.o.width >= 2, `${s.cls} : liseré de ${s.o.width}`);
    // Mêmes noms que le fond (protomaps-leaflet : « name:en » par défaut) ; tableaux du bac à sable, comparés en contenu
    const props = typeof s.o.labelProps === 'function' ? s.o.labelProps(8) : s.o.labelProps;
    assert.deepEqual([...props], ['name:en', 'name']);
  }
});

test('mêmes objets nommés que le fond : pays, régions, villes, mers et océans, routes ; frontières selon leur niveau', async () => {
  const { panel, map } = await load();
  await pick(panel, 'gibs_viirs_truecolor');
  const [over] = labels(map);
  const labelled = (layer, props, z, geomType) => over.opts.labelRules.filter(r => r.dataLayer === layer
    && (r.minzoom === undefined || z >= r.minzoom) && (r.maxzoom === undefined || z <= r.maxzoom)
    && r.filter(z, feature(props, geomType))).length;
  assert.equal(labelled('places', { kind: 'country' }, 4), 1);
  assert.equal(labelled('places', { kind: 'region' }, 6), 1);
  assert.equal(labelled('places', { kind: 'locality' }, 5), 1);     // point et nom jusqu'au zoom 8
  assert.equal(labelled('places', { kind: 'locality' }, 10), 1);    // nom seul dès le zoom 9
  assert.equal(labelled('places', { kind: 'neighbourhood' }, 12), 0);
  assert.equal(labelled('water', { kind: 'ocean' }, 3), 1);
  assert.equal(labelled('water', { kind: 'sea' }, 5), 1);
  assert.equal(labelled('water', { kind: 'ocean' }, 3, 3), 0);      // le nom va au point de l'océan, pas à sa surface
  assert.equal(labelled('roads', { kind: 'highway' }, 11), 0);
  assert.equal(labelled('roads', { kind: 'highway' }, 12), 1);
  assert.equal(labelled('roads', { kind: 'path' }, 15), 0);
  assert.equal(labelled('roads', { kind: 'path' }, 16), 1);
  const drawn = props => over.opts.paintRules.filter(r => r.filter(5, feature(props, 2))).map(r => r.symbolizer.o.width);
  assert.ok(drawn({ kind: 'country', kind_detail: 2 }).length >= 1);
  assert.ok(Math.max(...drawn({ kind: 'country', kind_detail: 2 })) > Math.max(...drawn({ kind: 'region', kind_detail: 4 })));
  assert.equal(drawn({ kind: 'country' }).length, 0);               // niveau absent : rien de deviné
});

test('sur d\'autres couches raster (mosaïque XYZ, WMS) aussi, et un seul calque d\'une couche à l\'autre', async () => {
  const { panel, map } = await load();
  await pick(panel, 's2cloudless');
  assert.equal(labels(map).length, 1);
  await pick(panel, 'gebco_bathymetry');
  await pick(panel, 'gibs_viirs_truecolor');
  assert.equal(labels(map).length, 1);
});

test('couche de points (FIRMS) : pas de calque, les noms du fond restent visibles ; il part quand on y passe', async () => {
  const { panel, map } = await load();
  await pick(panel, 'gibs_viirs_truecolor');
  assert.equal(labels(map).length, 1);
  await pick(panel, 'nasa_firms_viirs_5d');
  assert.equal(labels(map).length, 0);
  assert.equal(base(map).length, 1);
});

test('« Effacer » retire le calque avec la couche ; changer de fond le garde', async () => {
  const { panel, map } = await load();
  await pick(panel, 'gibs_viirs_truecolor');
  await pick(panel, 'geopol_local_light');
  assert.equal(labels(map).length, 1, 'le choix du fond a retiré les noms de la couche active');
  panel.clearLayer();
  assert.equal(labels(map).length, 0);
});

test('masquable : la case retire et remet le calque, et le choix est retenu d\'une visite à l\'autre', async () => {
  const { panel, map, elements, store } = await load();
  await pick(panel, 'gibs_viirs_truecolor');
  panel.toggleLabels(false);
  assert.equal(labels(map).length, 0);
  assert.equal(store.get('satelliteLabels'), 'false');
  panel.toggleLabels(true);
  assert.equal(labels(map).length, 1);

  const again = await load({ stored: { satelliteLabels: 'false' } });
  assert.equal(again.elements.labelsToggle.checked, false, 'case cochée au chargement malgré le choix retenu');
  await pick(again.panel, 'gibs_viirs_truecolor');
  assert.equal(labels(again.map).length, 0);
  assert.equal(again.elements.labelsToggle.checked, false);
  assert.equal(elements.labelsToggle.checked, true);
});

test('date GIBS sans image : l\'imagerie part, le calque aussi ; une date servie les remet', async () => {
  const { panel, map } = await load({ noImage: ['2026-11-30'] });
  await pick(panel, 'gibs_viirs_truecolor');
  assert.equal(labels(map).length, 1);
  panel.setDate('2026-11-30');
  await wait(15);
  assert.equal(labels(map).length, 0, 'noms en double sur le fond, sans imagerie dessous');
  panel.setDate('2026-12-01');
  await wait(15);
  assert.equal(labels(map).length, 1);
});
