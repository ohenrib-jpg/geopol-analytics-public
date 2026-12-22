// Plages de zoom du panneau satellite (static/js/satellite.js) : node --test static/js/tests/satellite_zoom.test.js
// Audit satellite du 07/12/2026, PR S2 (1.3 à 1.5). Constats sur l'ancien code : la sélection ne ramenait au niveau
// exploitable que si l'on était en dessous (depuis le zoom 12, une couche GIBS restait à 12) ; chaque couche recevait
// `maxZoom` = son niveau natif, si bien que Leaflet la retirait au-delà, ou que la carte, avec le fond local, restait
// bridée à ce niveau ; FIRMS lisait l'emprise avant la fin du zoom ; choisir un fond retirait la couche active (D3) ;
// le bandeau de zoom n'était jamais armé. Ces tests échouaient sur l'ancien code (7b35bf3).
//
// Doublures : une carte Leaflet réduite à ce que le panneau appelle (le zoom animé ne prend effet qu'à « zoomend »,
// comme dans Leaflet), des réponses d'API aux formes de /satellite/api, un catalogue réduit aux champs du catalogue
// Python (test_layer_catalog_zoom.py en vérifie les vraies valeurs). Elles prouvent la logique, pas l'affichage réel :
// essai du navigateur sur le site, § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');
const FIRMS_STYLE = fs.readFileSync(path.join(ROOT, 'static/js/firms_style.js'), 'utf8');

const PMTILES = '/static/data/basemap.pmtiles';
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: PMTILES, flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  geopol_local_light: { name: 'GEOPOL — fond local clair', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: PMTILES, flavor: 'light', min_zoom: 0, native_zoom: null },
  opentopomap: { name: 'OpenTopoMap', type: 'basemap', category: 'basemap', provider: 'OpenTopoMap',
    url_template: 'https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', subdomains: ['a', 'b', 'c'], min_zoom: 0, native_zoom: 17 },
  gibs_viirs_truecolor: { name: 'VIIRS Corrected Reflectance True Color', type: 'gibs_wmts', category: 'satellite',
    gibs_product: 'VIIRS_NOAA20_CorrectedReflectance_TrueColor', date_support: true, min_zoom: 3, native_zoom: 9 },
  s2cloudless: { name: 'Sentinel-2 Cloudless Mosaic', type: 'xyz', category: 'satellite', resolution: '10m',
    url_template: 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2023_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg',
    min_zoom: 5, native_zoom: 15 },
  google_satellite: { name: 'Google Satellite', type: 'satellite', category: 'satellite', provider: 'Google',
    url_template: 'https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}', min_zoom: 5, native_zoom: 20 },
  // Depuis S14 (audit 3.6), la couche de 24 h démarre au zoom 3 sur la grille du serveur ; celle de cinq jours, sans
  // grille, garde le départ au zoom 5 et les détections une à une
  nasa_firms_viirs: { name: 'NASA FIRMS VIIRS Active Fires', type: 'firms_api', category: 'thematic',
    firms_api_source: 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT', firms_days: 1, firms_grid: true, firms_points_min_zoom: 7,
    min_zoom: 3, native_zoom: null },
  nasa_firms_viirs_5d: { name: 'NASA FIRMS VIIRS Active Fires (5 jours)', type: 'firms_api', category: 'thematic',
    firms_api_source: 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT', firms_days: 5, min_zoom: 5, native_zoom: null },
  copernicus_s2_truecolor: { name: 'Sentinel-2 L2A True Color', type: 'wms', category: 'satellite', requires_auth: true,
    wms_layers: 'TRUE_COLOR', wms_version: '1.3.0', resolution: '10m', min_zoom: 10, native_zoom: 14 },
  gebco_bathymetry: { name: 'GEBCO Bathymetry', type: 'wms', category: 'thematic', wms_url: 'https://wms.gebco.net/mapserv',
    wms_layers: 'GEBCO_LATEST', min_zoom: 2, native_zoom: 8 },
};

// ── Doublures ────────────────────────────────────────────────────────────────────────────────────────────────────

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

/** Carte réduite : un zoom demandé ne prend effet (zoom, emprise) qu'à la fin de l'animation, qui émet « zoomend » ;
 *  comme dans Leaflet (`_tryAnimatedZoom`), un zoom demandé pendant une animation de zoom est ignoré. */
function fakeMap(opts) {
  const handlers = {}, onceHandlers = {};
  const fire = ev => {
    (handlers[ev] || []).slice().forEach(f => f());
    const once = onceHandlers[ev] || [];
    onceHandlers[ev] = [];
    once.forEach(f => f());
  };
  return {
    opts: opts || {}, zoom: null, center: null, layers: [], setZoomCalls: [],
    setView(center, zoom) { this.center = center; this.zoom = zoom; return this; },
    createPane() { return { style: {} }; },
    getZoom() { return this.zoom; },
    getCenter() { return this.center; },
    getMinZoom() { return this.opts.minZoom !== undefined ? this.opts.minZoom : 0; },
    getMaxZoom() { return this.opts.maxZoom !== undefined ? this.opts.maxZoom : Infinity; },
    setZoom(z) {
      this.setZoomCalls.push(z);
      if (this.animating) return this;
      this.animating = true;
      setTimeout(() => { this.animating = false; this.zoom = z; fire('zoomend'); }, 5);
      return this;
    },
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
    fire,
  };
}

const wait = ms => new Promise(r => setTimeout(r, ms));

/** Charge satellite.js dans un bac à sable ; `delays` retarde certaines réponses (motif d'URL → ms). */
async function load({ zoom = 5, advanced = false, delays = {}, firesFeatures = [] } = {}) {
  const fetches = [], markers = [];
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue']) {
    elements[id] = element('div', id);
  }
  elements.zoomBanner.style.display = 'none';
  const layer = (kind, url, opts) => {
    const l = { kind, url, opts: opts || {}, addTo(map) { map.addLayer(l); return l; }, setOpacity() {}, bringToBack() {},
      on() { return l; } };
    return l;
  };
  let map;
  const L = {
    map: (id, opts) => (map = fakeMap(opts)),
    tileLayer: Object.assign((url, opts) => layer('tile', url, opts), { wms: (url, opts) => layer('wms', url, opts) }),
    geoJSON: (data, opts) => {
      (data.features || []).forEach(f => markers.push(opts.pointToLayer(f, { lat: f.geometry.coordinates[1], lng: f.geometry.coordinates[0] })));
      return layer('geojson', null, opts);
    },
    circleMarker: (latlng, opts) => ({ latlng, opts }),
    canvas: () => ({ kind: 'canvas' }),
  };
  const protomapsL = { leafletLayer: opts => layer('pmtiles', opts.url, opts) };
  const json = body => ({ ok: true, status: 200, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    const delay = Object.entries(delays).find(([k]) => url.includes(k));
    if (delay) await wait(delay[1]);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: advanced });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: advanced });
    if (url.includes('/layer-url/gibs_')) {
      const date = new URL(url, 'http://x').searchParams.get('date') || '2026-12-07';
      return json({ success: true, type: 'gibs_wmts', date, max_zoom: 9,
        url: `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/${date}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg` });
    }
    if (url.includes('/layer-url/copernicus_')) {        // tuiles servies par le serveur (audit satellite 2.1, S13)
      return json({ success: true, type: 'copernicus_tiles', url: '/satellite/api/copernicus/tile/copernicus_s2_truecolor/{z}/{x}/{y}',
        tile_size: 512, zoom_offset: -1, min_zoom: 10, native_zoom: 14 });
    }
    if (url.includes('/firms/active')) {
      return json({ success: true, count: firesFeatures.length, data: { type: 'FeatureCollection', features: firesFeatures },
        metadata: { window_hours: 24, sources: {} } });
    }
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const ctx = {
    window: {}, document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), addEventListener() {},
    },
    L, protomapsL, fetch, URLSearchParams, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(FIRMS_STYLE, ctx);                         // table des classes de puissance, chargée avant le panneau
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: zoom });
  await panel.init();
  return { panel, map, fetches, markers, elements };
}

/** Sélection, puis fin de toute animation de zoom en cours : l'ancien code n'attendait pas la fin du zoom, le test si. */
const pick = async (panel, id) => { await panel.selectLayer(id); await wait(15); };

const overlays = map => map.layers.filter(l => l.kind !== 'pmtiles' && !(l.opts && l.opts.pane === 'basemapPane'));
const bbox = (map, z, pad = 0) => {   // emprise attendue au zoom z, élargie de `pad` de chaque côté, bornée au monde
  const w = 4 * 360 / 2 ** z, h = w / 2, [lat, lng] = map.center;
  return [Math.max(-180, lng - w / 2 - w * pad), Math.max(-90, lat - h / 2 - h * pad),
    Math.min(180, lng + w / 2 + w * pad), Math.min(90, lat + h / 2 + h * pad)].map(v => v.toFixed(4)).join(',');
};

// ── Tests ────────────────────────────────────────────────────────────────────────────────────────────────────────

test('la carte a son propre maximum (18) : ni bridée au natif d\'une couche, ni dépendante du fond', async () => {
  const { map } = await load();
  assert.equal(map.opts.maxZoom, 18);
});

test('depuis le zoom 2 : une couche GIBS démarre au zoom 3, tuiles servies jusqu\'au 9 puis agrandies jusqu\'au 18', async () => {
  const { panel, map } = await load({ zoom: 2 });
  await pick(panel, 'gibs_viirs_truecolor');
  assert.equal(map.zoom, 3);
  const [gibs] = overlays(map);
  assert.equal(gibs.kind, 'tile');
  assert.equal(gibs.opts.maxNativeZoom, 9);                  // avant : maxZoom 9, la couche disparaissait au-delà
  assert.equal(gibs.opts.maxZoom, 18);
});

test('depuis le zoom 12 : la sélection ramène toujours au niveau le plus large exploitable, centre conservé', async () => {
  const { panel, map } = await load({ zoom: 12 });
  const center = map.center;
  await pick(panel, 'gibs_viirs_truecolor');
  assert.equal(map.zoom, 3);                                 // avant : restait à 12
  assert.equal(map.center, center);
  await pick(panel, 's2cloudless');
  assert.equal(map.zoom, 5);
  assert.equal(overlays(map)[0].opts.maxNativeZoom, 15);
});

test('fond puis couche, couche puis fond : un fond ne retire pas la couche active et ne change pas le zoom (D3)', async () => {
  const { panel, map, elements } = await load({ zoom: 6 });
  await pick(panel, 'geopol_local_light');
  assert.equal(map.zoom, 6);
  await pick(panel, 'gibs_viirs_truecolor');
  const gibs = overlays(map)[0];
  await pick(panel, 'opentopomap');
  await pick(panel, 'geopol_local_light');
  assert.ok(map.layers.includes(gibs), 'la couche GIBS a été retirée par le choix du fond');
  assert.equal(map.zoom, 3);
  assert.equal(panel.currentLayer, 'gibs_viirs_truecolor');
  assert.equal(elements.activeLayerSelect.value, 'gibs_viirs_truecolor');
  // Le calque des noms et frontières (audit 3.4) vient du même PMTiles, dans son propre volet : ce n'est pas un fond
  const bases = map.layers.filter(l => (l.kind === 'pmtiles' && l.opts.pane !== 'labelsPane')
    || (l.opts && l.opts.pane === 'basemapPane'));
  assert.equal(bases.length, 1);                             // un seul fond à la fois
  assert.equal(bases[0].opts.flavor, 'light');
  assert.equal(bases[0].url, PMTILES);
});

test('sélection pendant un zoom en cours (molette, double clic) : la couche démarre quand même à son départ', async () => {
  const { panel, map } = await load({ zoom: 12 });
  map.setZoom(13);                                           // zoom de l'utilisateur, pas encore fini
  await pick(panel, 'gibs_viirs_truecolor');                 // Leaflet ignore le zoom demandé pendant cette animation
  assert.equal(map.zoom, 3);
  assert.equal(overlays(map).length, 1);
});

test('un fond extérieur garde ses tuiles au-delà de son natif (OpenTopoMap : 17) au lieu de disparaître', async () => {
  const { panel, map } = await load();
  await pick(panel, 'opentopomap');
  const base = map.layers.find(l => l.url && l.url.includes('opentopomap'));
  assert.equal(base.opts.maxNativeZoom, 17);
  assert.equal(base.opts.maxZoom, 18);
});

test('le menu « Couche active » ne propose que les couches, pas les fonds', async () => {
  const { elements } = await load();
  const values = elements.activeLayerSelect.children.map(o => o.value);
  assert.ok(values.includes('gibs_viirs_truecolor'));
  assert.deepEqual(values.filter(v => LAYERS[v] && LAYERS[v].category === 'basemap'), []);
});

// Depuis S14 (audit 3.6), l'emprise demandée est celle de la vue élargie de moitié de chaque côté (rechargée quand la vue
// en sort) : l'exigence de S2 est inchangée, c'est l'emprise du zoom de départ, pas celle d'avant l'animation.
test('FIRMS lit l\'emprise une fois le zoom de départ atteint', async () => {
  const fire = { type: 'Feature', geometry: { type: 'Point', coordinates: [2.4, 48.9] },
    properties: { confidence: 'nominal', acq_date: '2026-12-08', acq_time: '0130', satellite: 'N20', frp: 3.1 } };
  const { panel, map, fetches, markers } = await load({ zoom: 2, firesFeatures: [fire] });
  await pick(panel, 'nasa_firms_viirs_5d');
  assert.equal(map.zoom, 5);
  const call = fetches.find(u => u.includes('/firms/active'));
  assert.equal(new URL(call, 'http://x').searchParams.get('bbox'), bbox(map, 5, 0.5));   // avant : l'emprise du zoom 2
  assert.equal(markers.length, 1);
});

// Depuis S13, les tuiles Copernicus viennent du serveur (512 px un niveau plus haut) : les exigences de zoom de S2 sont
// inchangées (minZoom 10, maxNativeZoom 14, maxZoom 18), sur la couche de tuiles au lieu de la couche WMS.
test('Copernicus : aucune tuile demandée sous le zoom 10 (quota), natif 14, sélection depuis le zoom 12 ramenée à 10', async () => {
  const { panel, map } = await load({ zoom: 12, advanced: true });
  await pick(panel, 'copernicus_s2_truecolor');
  assert.equal(map.zoom, 10);
  const [cop] = overlays(map);
  assert.equal(cop.kind, 'tile');
  assert.equal(cop.opts.minZoom, 10);
  assert.equal(cop.opts.maxNativeZoom, 14);
  assert.equal(cop.opts.maxZoom, 18);
  await pick(panel, 'gebco_bathymetry');
  const [gebco] = overlays(map);
  assert.equal(gebco.opts.minZoom, undefined);               // une source sans quota reste affichée sous son minimum
  assert.equal(gebco.opts.maxNativeZoom, 8);
});

test('bandeau : au-delà du natif, sous le minimum, rien dans la plage ; son bouton ramène dans la plage', async () => {
  const { panel, map, elements } = await load();
  await pick(panel, 'gibs_viirs_truecolor');
  assert.equal(elements.zoomBanner.style.display, 'none');
  map.setZoom(12); await wait(10);
  assert.equal(elements.zoomBanner.style.display, 'flex');
  assert.match(elements.zoomBannerText.textContent, /au-delà de la résolution native \(zoom 9\)/i);
  assert.ok(overlays(map).length === 1, 'la couche reste affichée au-delà du natif');
  panel.zoomIntoRange(); await wait(10);
  assert.equal(map.zoom, 9);
  assert.equal(elements.zoomBanner.style.display, 'none');
  map.setZoom(2); await wait(10);
  assert.equal(elements.zoomBanner.style.display, 'flex');
  assert.match(elements.zoomBannerText.textContent, /peu lisible à cette échelle/);
  panel.zoomIntoRange(); await wait(10);
  assert.equal(map.zoom, 3);
  panel.clearLayer();
  map.setZoom(14); await wait(10);
  assert.equal(elements.zoomBanner.style.display, 'none');   // plus de couche : plus de bandeau
});

test('badge de carte : la plage « zoom 3–9 », « zoom 5+ » sans natif, aucun badge pour un fond', async () => {
  const { panel } = await load();
  const badges = id => panel.createLayerCard(id, LAYERS[id]).children[2].children.map(b => b.textContent);
  assert.ok(badges('gibs_viirs_truecolor').includes('zoom 3–9'), badges('gibs_viirs_truecolor').join(' | '));
  assert.ok(badges('nasa_firms_viirs_5d').includes('zoom 5+'));
  assert.ok(badges('copernicus_s2_truecolor').includes('zoom 10–14'));
  assert.ok(badges('google_satellite').includes('zoom 5–18'));         // source plus fine que la carte : son maximum
  assert.deepEqual(badges('geopol_local_light').filter(t => /^zoom/.test(t)), []);
});

test('dates changées coup sur coup, ou date puis autre couche : seule la dernière demande s\'affiche', async () => {
  const { panel, map } = await load({ zoom: 3, delays: { 'date=2026-12-01': 60 } });
  await pick(panel, 'gibs_viirs_truecolor');
  panel.setDate('2026-12-01');                               // réponse lente
  panel.setDate('2026-12-02');                               // réponse rapide
  await wait(90);
  assert.equal(overlays(map).length, 1);
  assert.match(overlays(map)[0].url, /\/2026-12-02\//);       // avant : la réponse lente du 01 remplaçait le 02
  panel.setDate('2026-12-01');                               // réponse lente, puis une autre couche
  await pick(panel, 's2cloudless');
  await wait(90);
  const shown = overlays(map);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].url, LAYERS.s2cloudless.url_template); // avant : la couche GIBS revenait sur s2cloudless
  assert.equal(panel.activeLayerObject, shown[0]);
});

test('deux sélections rapprochées : seule la dernière reste sur la carte', async () => {
  const { panel, map } = await load({ zoom: 5, delays: { '/firms/active': 60 } });   // déjà au zoom de départ des deux
  const first = panel.selectLayer('nasa_firms_viirs_5d');    // réponse FIRMS lente
  await wait(1);
  await panel.selectLayer('s2cloudless');
  await first;
  const shown = overlays(map);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].url, LAYERS.s2cloudless.url_template);
  assert.equal(panel.activeLayerObject, shown[0]);
});
