// Feux FIRMS du panneau satellite au niveau de /map (static/js/satellite.js) : node --test static/js/tests/satellite_firms_panel.test.js
// Audit satellite de décembre 2026, 3.6 (constats D2 et F1). Sur l'ancien code (0d476ea), le panneau demandait les
// détections de l'emprise du moment, une fois, sans les recharger au déplacement ; aucune grille aux petits zooms, d'où
// un départ au zoom 5 ; couleur selon la confiance, sans la table de puissances de /map ; points en SVG.
//
// Doublures : une carte Leaflet réduite à ce que le panneau appelle (un zoom ou un déplacement finit par « zoomend » puis
// « moveend », comme dans Leaflet), des réponses aux formes de /satellite/api/firms/grid et /firms/active
// (test_firms_grid.py et test_firms_service.py vérifient le serveur), la vraie table firms_style.js. Elles prouvent la
// logique, pas l'affichage ni les données réelles : essai du navigateur sur le site, § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');
const FIRMS_STYLE = fs.readFileSync(path.join(ROOT, 'static/js/firms_style.js'), 'utf8');
const Style = require(path.join(ROOT, 'static/js/firms_style.js'));

// Champs du catalogue Python (test_layer_catalog_zoom.py vérifie les vraies valeurs)
const LAYERS = {
  geopol_local: { name: 'GEOPOL — fond local sombre', type: 'basemap', category: 'basemap', provider: 'GEOPOL (local)',
    pmtiles_url: '/static/data/basemap.pmtiles', flavor: 'dark', default: true, min_zoom: 0, native_zoom: null },
  nasa_firms_viirs: { name: 'NASA FIRMS VIIRS Active Fires', type: 'firms_api', category: 'thematic',
    firms_api_source: 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT', firms_days: 1, firms_grid: true, firms_points_min_zoom: 7,
    min_zoom: 3, native_zoom: null },
  nasa_firms_viirs_5d: { name: 'NASA FIRMS VIIRS Active Fires (5 jours)', type: 'firms_api', category: 'thematic',
    firms_api_source: 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT', firms_days: 5, min_zoom: 5, native_zoom: null },
  gebco_bathymetry: { name: 'GEBCO Bathymetry', type: 'wms', category: 'thematic', wms_url: 'https://wms.gebco.net/mapserv',
    wms_layers: 'GEBCO_LATEST', min_zoom: 2, native_zoom: 8 },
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
  const map = {
    opts: opts || {}, zoom: null, center: null, layers: [],
    setView(center, zoom) { this.center = center; this.zoom = zoom; return this; },
    createPane() { return { style: {} }; },
    getZoom() { return this.zoom; },
    getCenter() { return this.center; },
    getMinZoom() { return 0; },
    getMaxZoom() { return 18; },
    setZoom(z) {                 // comme Leaflet : « zoomend » puis « moveend » à la fin de l'animation
      if (this.animating) return this;
      this.animating = true;
      setTimeout(() => { this.animating = false; this.zoom = z; fire('zoomend'); fire('moveend'); }, 5);
      return this;
    },
    /** Déplacement ou zoom de l'utilisateur, déjà fini */
    moveTo(center, zoom) {
      const zoomed = zoom !== undefined && zoom !== this.zoom;
      this.center = center || this.center;
      if (zoom !== undefined) this.zoom = zoom;
      if (zoomed) fire('zoomend');
      fire('moveend');
    },
    getBounds() {                // fenêtre de 1024 × 512 px autour du centre (sans Mercator : la logique suffit)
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
  return map;
}

const wait = ms => new Promise(r => setTimeout(r, ms));
const MOVE_MS = 5;               // délai de regroupement des déplacements, raccourci pour les tests (300 ms sur le site)

/**
 * Charge satellite.js. `grid` : réponse de /firms/grid ({status, body}) ; `active(params)` : réponse de /firms/active.
 * Les attentes longues (nouvel essai de la grille, 45 s) sont retenues dans `later` au lieu d'être programmées.
 */
async function load({ zoom = 6, center = [5, 20], grid, active } = {}) {
  const fetches = [], markers = [], popups = [], geojsons = [], toasts = [], later = [];
  const elements = {};
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'firesLegend', 'firesLegendNote', 'fires-legend-items']) {
    elements[id] = element('div', id);
  }
  elements.firesLegend.style.display = 'none';
  const layer = (kind, url, opts) => {
    const l = { kind, url, opts: opts || {}, addTo(m) { m.addLayer(l); return l; }, setOpacity() {}, bringToBack() {},
      on() { return l; } };
    return l;
  };
  let map;
  const L = {
    map: (id, opts) => (map = fakeMap(opts)),
    tileLayer: Object.assign((url, opts) => layer('tile', url, opts), { wms: (url, opts) => layer('wms', url, opts) }),
    geoJSON: (data, opts) => {
      const own = [];
      (data.features || []).forEach(f => {
        const m = opts.pointToLayer(f, { lat: f.geometry.coordinates[1], lng: f.geometry.coordinates[0] });
        markers.push(m); own.push(m);
        if (opts.onEachFeature) opts.onEachFeature(f, { bindPopup: html => popups.push(html) });
      });
      const l = layer('geojson', null, opts);
      l.markers = own;
      delete l.setOpacity;                                   // comme L.GeoJSON : setStyle, pas de setOpacity
      l.setStyle = style => own.forEach(m => Object.assign(m.opts, style));
      geojsons.push(l);
      return l;
    },
    circleMarker: (latlng, opts) => ({ latlng, opts }),
    canvas: () => ({ kind: 'canvas' }),
  };
  const protomapsL = { leafletLayer: opts => layer('pmtiles', opts.url, opts) };
  const json = (body, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: false });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/firms/grid')) {
      const a = typeof grid === 'function' ? grid() : grid;
      return json(a.body, a.status || 200);
    }
    if (url.includes('/firms/active')) {
      const a = active(new URL(url, 'http://x').searchParams);
      return json(a.body, a.status || 200);
    }
    return { ok: false, status: 404, json: async () => ({ success: false }) };
  };
  const ctx = {
    window: {}, document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => escapingElement(tag), createTextNode: text => ({ text }), addEventListener() {},
    },
    L, protomapsL, fetch, URLSearchParams,
    setTimeout: (fn, ms) => {
      if (ms >= 1000) { later.push({ fn, ms, cleared: false }); return later.length; }
      return setTimeout(fn, ms);
    },
    clearTimeout: id => {
      if (typeof id === 'number') { if (later[id - 1]) later[id - 1].cleared = true; return; }
      clearTimeout(id);
    },
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  vm.createContext(ctx);
  vm.runInContext(FIRMS_STYLE, ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: zoom, defaultCenter: center, firmsMoveDelayMs: MOVE_MS });
  await panel.init();
  panel.showToast = (message, type) => toasts.push({ message, type });
  return { panel, map, fetches, markers, popups, geojsons, toasts, elements, later };
}

const pick = async (panel, id) => { await panel.selectLayer(id); await wait(30); };
const settle = () => wait(MOVE_MS + 25);
const firmsCalls = fetches => fetches.filter(u => u.includes('/firms/'));
const shownFirms = map => map.layers.filter(l => l.kind === 'geojson');
const lastToast = toasts => toasts[toasts.length - 1] || {};
const bboxOf = url => new URL(url, 'http://x').searchParams.get('bbox').split(',').map(Number);

const cell = (lng, lat, props) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lng, lat] },
  properties: Object.assign({ count: 4, frp_total: 61.5, frp_max: 30.2, high_confidence: 1, acq_date: '2026-12-08',
    acq_time: '133' }, props) });
const gridOk = (cells, meta) => ({ status: 200, body: { success: true, mode: 'api', count: cells.length,
  data: { type: 'FeatureCollection', features: cells },
  metadata: Object.assign({ cell_deg: 0.5, detections_total: 9, low_confidence_dropped: 2, generated_at: '2026-12-08T09:30:12',
    by_satellite: { 'NOAA-20': 5, 'NOAA-21': 4 },
    sources: { VIIRS_NOAA20_NRT: { satellite: 'NOAA-20', success: true }, VIIRS_NOAA21_NRT: { satellite: 'NOAA-21', success: true } } },
  meta) } });
const fire = (lng, lat, props) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lng, lat] },
  properties: Object.assign({ confidence: 'n', acq_date: '2026-12-08', acq_time: '133', satellite: 'N21', frp: 3.1 }, props) });
const activeOk = features => ({ status: 200, body: { success: true, count: features.length,
  data: { type: 'FeatureCollection', features }, metadata: { window_hours: 24, sources: {} } } });

// ── Grille aux petits zooms ──────────────────────────────────────────────────────────────────────────────────────

test('couche de 24 h : départ au zoom 3 sur la grille du serveur, sans détection demandée à FIRMS', async () => {
  const t = await load({ zoom: 6, grid: gridOk([cell(20, 5), cell(21, 5, { frp_total: 250 })]), active: () => activeOk([]) });
  await pick(t.panel, 'nasa_firms_viirs');
  assert.equal(t.map.zoom, 3);                                        // avant : départ au zoom 5
  const calls = firmsCalls(t.fetches);
  assert.equal(calls.length, 1, calls.join(' | '));                  // une seule demande, malgré le « moveend » du départ
  assert.match(calls[0], /\/satellite\/api\/firms\/grid$/);           // avant : /firms/active sur l'emprise
  assert.equal(shownFirms(t.map).length, 1);
  assert.equal(t.markers.length, 2);
});

test('cellule : couleur et taille de la table commune selon sa puissance totale, sur un canevas', async () => {
  const t = await load({ zoom: 3, grid: gridOk([cell(20, 5, { frp_total: 61.5 }), cell(21, 5, { frp_total: 250 })]),
    active: () => activeOk([]) });
  await pick(t.panel, 'nasa_firms_viirs');
  const [a, b] = t.markers;
  assert.equal(a.opts.fillColor, Style.classify(61.5).color);         // avant : couleur selon la confiance
  assert.equal(a.opts.radius, Style.radius2d(61.5));
  assert.equal(b.opts.fillColor, Style.classify(250).color);
  assert.equal(a.opts.renderer.kind, 'canvas');                       // avant : marqueurs SVG
  assert.match(t.popups[0], /4 détections en 24 h \(dont 1 de confiance élevée\)/);
  assert.match(t.popups[0], /Puissance totale : 61\.5 MW \(max 30\.2 MW\)/);
  assert.match(t.popups[0], /Dernière acquisition : 2026-12-08 01:33 UTC/);
});

test('grille servie : cellules, détections, confiance faible écartée, satellites, heure du calcul et seuil des points dits', async () => {
  const t = await load({ zoom: 3, grid: gridOk([cell(20, 5)]), active: () => activeOk([]) });
  await pick(t.panel, 'nasa_firms_viirs');
  const msg = lastToast(t.toasts).message;
  assert.match(msg, /1 cellules de 0,5° \(9 détections, dont 2 de confiance faible écartées\)/);
  assert.match(msg, /NOAA-20 \(5\) \+ NOAA-21 \(4\) ; grille de 09:30 UTC/);
  assert.match(msg, /détections une à une à partir du zoom 7/);
  assert.equal(t.elements.firesLegend.style.display, '');             // légende affichée
  assert.match(t.elements.firesLegendNote.textContent, /cellule de 0,5°/);
});

test('grille indisponible : la raison est dite, rien n\'est dessiné, et aucune détection n\'est demandée à la place', async () => {
  const t = await load({ zoom: 3, grid: { status: 200, body: { success: false, error: 'clé NASA FIRMS absente du serveur',
    data: { type: 'FeatureCollection', features: [] }, metadata: { status: 'error', reason: 'no_map_key' } } },
  active: () => activeOk([fire(20, 5)]) });
  await pick(t.panel, 'nasa_firms_viirs');
  assert.equal(shownFirms(t.map).length, 0);
  assert.deepEqual(firmsCalls(t.fetches).filter(u => u.includes('/firms/active')), []);
  const last = lastToast(t.toasts);
  assert.equal(last.type, 'error');
  assert.match(last.message, /Feux FIRMS indisponibles : clé NASA FIRMS absente du serveur/);
});

test('grille en cours de calcul : dit, nouvel essai dans 45 s ; couche retirée : le nouvel essai n\'a pas lieu', async () => {
  let calls = 0;
  const t = await load({ zoom: 3, grid: () => (++calls === 1
    ? { status: 200, body: { success: false, error: 'grille des feux en cours de calcul', metadata: { status: 'warming' } } }
    : gridOk([cell(20, 5)])), active: () => activeOk([]) });
  await pick(t.panel, 'nasa_firms_viirs');
  assert.match(lastToast(t.toasts).message, /en cours de calcul par le serveur, nouvel essai dans 45 s/);
  const retry = t.later.find(x => x.ms === 45000);
  assert.ok(retry && !retry.cleared);
  await retry.fn(); await wait(5);
  assert.equal(shownFirms(t.map).length, 1);                           // le nouvel essai affiche la grille
  // Deuxième fois : couche retirée avant le nouvel essai
  calls = 0;
  await pick(t.panel, 'nasa_firms_viirs');
  const retry2 = t.later.filter(x => x.ms === 45000).pop();
  t.panel.clearLayer();
  assert.ok(retry2.cleared, 'nouvel essai encore programmé après le retrait de la couche');
});

// ── Points aux grands zooms, rechargés au déplacement ──────────────────────────────────────────────────────────────

test('zoom 7 : détections une à une de la vue élargie ; la grille est retirée, une seule couche de feux reste', async () => {
  const t = await load({ zoom: 3, grid: gridOk([cell(20, 5)]), active: () => activeOk([fire(20.1, 5.1)]) });
  await pick(t.panel, 'nasa_firms_viirs');
  t.map.moveTo(undefined, 7); await settle();
  const call = firmsCalls(t.fetches).filter(u => u.includes('/firms/active'));
  assert.equal(call.length, 1);                                       // avant : aucun rechargement au zoom
  const q = new URL(call[0], 'http://x').searchParams;
  assert.equal(q.get('source'), 'VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT');
  assert.equal(q.get('days'), '1');
  const w = 4 * 360 / 2 ** 7, h = w / 2;
  assert.deepEqual(bboxOf(call[0]), [20 - w, 5 - h, 20 + w, 5 + h].map(v => Number(v.toFixed(4))));   // vue + moitié de chaque côté
  const shown = shownFirms(t.map);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].markers.length, 1);
  assert.match(t.elements.firesLegendNote.textContent, /une détection/);
});

test('déplacement dans ce qui est chargé : aucune demande ; au-delà : nouvelle emprise ; retour au zoom 6 : la grille', async () => {
  const t = await load({ zoom: 3, grid: gridOk([cell(20, 5)]), active: () => activeOk([fire(20.1, 5.1)]) });
  await pick(t.panel, 'nasa_firms_viirs');
  t.map.moveTo(undefined, 8); await settle();
  const n = firmsCalls(t.fetches).length;
  const w = 4 * 360 / 2 ** 8;
  t.map.moveTo([5, 20 + w * 0.4]); await settle();                     // reste dans l'emprise élargie
  assert.equal(firmsCalls(t.fetches).length, n);
  t.map.moveTo([5, 20 + w * 2]); await settle();                       // en sort : nouvelle demande
  const calls = firmsCalls(t.fetches);
  assert.equal(calls.length, n + 1);
  const [west, , east] = bboxOf(calls[calls.length - 1]);
  assert.ok(west < 20 + w * 2 && east > 20 + w * 2);
  t.map.moveTo(undefined, 6); await settle();
  assert.match(firmsCalls(t.fetches).pop(), /\/firms\/grid$/);
  assert.equal(shownFirms(t.map).length, 1);
});

test('une rafale de déplacements ne fait qu\'une demande', async () => {
  const t = await load({ zoom: 3, grid: gridOk([cell(20, 5)]), active: () => activeOk([]) });
  await pick(t.panel, 'nasa_firms_viirs');
  const n = firmsCalls(t.fetches).length;
  for (let i = 1; i <= 5; i++) t.map.moveTo([5, 20 + i * 10], 9);
  await settle();
  assert.equal(firmsCalls(t.fetches).length, n + 1);
});

test('couche sans grille (cinq jours) : détections dès son départ au zoom 5, rechargées au déplacement', async () => {
  const t = await load({ zoom: 3, grid: gridOk([]), active: () => activeOk([fire(20.1, 5.1)]) });
  await pick(t.panel, 'nasa_firms_viirs_5d');
  assert.equal(t.map.zoom, 5);
  let calls = firmsCalls(t.fetches);
  assert.equal(calls.length, 1);
  assert.match(calls[0], /\/firms\/active\?/);
  assert.equal(new URL(calls[0], 'http://x').searchParams.get('days'), '5');
  t.map.moveTo([30, 60]); await settle();
  calls = firmsCalls(t.fetches);
  assert.equal(calls.length, 2);                                       // avant : jamais rechargées
});

// Le serveur ramène déjà l'emprise au monde (routes_firms._bbox) : l'ancien code n'avait pas de défaut ici. Le test fixe
// la tenue de compte du panneau : ce qu'il retient comme chargé est ce que le serveur sert.
test('emprise demandée bornée au monde, comme le serveur la borne, des deux côtés du 180e méridien', async () => {
  const t = await load({ zoom: 3, center: [60, 175], grid: gridOk([]), active: () => activeOk([]) });
  await pick(t.panel, 'nasa_firms_viirs_5d');                   // vue du zoom 5 à cheval sur le 180e méridien
  t.map.moveTo([-70, -170]); await settle();
  const calls = firmsCalls(t.fetches);
  for (const call of calls) {
    const [west, south, east, north] = bboxOf(call);
    assert.ok(west >= -180 && east <= 180 && south >= -90 && north <= 90, [west, south, east, north].join(','));
  }
  assert.equal(calls.length, 2);                                       // départ, puis déplacement de l'autre côté
});

test('détection sans puissance publiée : grise, hors de toute classe, dite « non publiée » (jamais < 10 MW)', async () => {
  const t = await load({ zoom: 3, grid: gridOk([]), active: () => activeOk([fire(20.1, 5.1, { frp: null, confidence: '' }),
    fire(20.2, 5.2, { frp: 3.1 })]) });
  await pick(t.panel, 'nasa_firms_viirs_5d');
  const [none, small] = t.markers;
  assert.ok(!Style.CLASSES.some(c => c.color === none.opts.fillColor), 'puissance absente rangée dans une classe');
  assert.equal(small.opts.fillColor, Style.classify(3.1).color);
  assert.match(t.popups[0], /Puissance radiative \(FRP\) : non publiée/);
  assert.match(t.popups[0], /Confiance : non publiée/);
  assert.match(t.popups[0], /Acquisition : 2026-12-08 01:33 UTC/);
  assert.match(t.popups[1], /FRP\) : 3\.1 MW/);
});

test('rechargement en échec après un déplacement : les points d\'avant sont retirés et l\'échec est dit', async () => {
  let n = 0;
  const t = await load({ zoom: 3, grid: gridOk([]), active: () => (++n === 1 ? activeOk([fire(20.1, 5.1)])
    : { status: 502, body: { success: false, error: 'NOAA-20 : HTTP 503', data: { type: 'FeatureCollection', features: [] } } }) });
  await pick(t.panel, 'nasa_firms_viirs_5d');
  assert.equal(shownFirms(t.map).length, 1);
  t.map.moveTo([40, 100]); await settle();
  assert.equal(shownFirms(t.map).length, 0);                           // pas de points d'une autre emprise
  assert.match(lastToast(t.toasts).message, /Feux FIRMS indisponibles : NOAA-20 : HTTP 503/);
});

test('autre couche choisie : un déplacement ne demande plus rien à FIRMS et la légende disparaît', async () => {
  const t = await load({ zoom: 3, grid: gridOk([cell(20, 5)]), active: () => activeOk([]) });
  await pick(t.panel, 'nasa_firms_viirs');
  await pick(t.panel, 'gebco_bathymetry');
  const n = firmsCalls(t.fetches).length;
  t.map.moveTo([40, 100], 9); await settle();
  assert.equal(firmsCalls(t.fetches).length, n);
  assert.equal(shownFirms(t.map).length, 0);
  assert.equal(t.elements.firesLegend.style.display, 'none');
});

test('la page charge la table des puissances avant le panneau', () => {
  const html = fs.readFileSync(path.join(ROOT, 'templates/satellite_panel.html'), 'utf8');
  const style = html.indexOf("filename='js/firms_style.js'"), panel = html.indexOf("filename='js/satellite.js'");
  assert.ok(style > 0 && style < panel, 'firms_style.js absent, ou chargé après satellite.js');
  assert.match(html, /id="fires-legend-items"/);
});

test('curseur d\'opacité sur une couche de points : appliqué sans erreur, et gardé par les points rechargés', async () => {
  const t = await load({ zoom: 3, grid: gridOk([]), active: () => activeOk([fire(20.1, 5.1)]) });
  await pick(t.panel, 'nasa_firms_viirs_5d');
  t.panel.changeOpacity(50);                                  // avant : « setOpacity is not a function »
  assert.equal(t.markers[0].opts.fillOpacity, 0.39);
  assert.equal(t.elements.opacityValue.textContent, 50);
  t.map.moveTo([40, 100]); await settle();
  const shown = shownFirms(t.map);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].markers[0].opts.fillOpacity, 0.39);
});

// Constat fait dans un navigateur sur les fichiers publics FIRMS du 08/12/2026 : 7 916 cellules, 6 000 servies
test('grille plafonnée par le serveur : le message dit combien de cellules ne sont pas dessinées', async () => {
  const t = await load({ zoom: 3, grid: gridOk([cell(20, 5)], { cells_total: 7916, cells_shown: 1 }), active: () => activeOk([]) });
  await pick(t.panel, 'nasa_firms_viirs');
  assert.match(lastToast(t.toasts).message, /les 1 cellules les plus puissantes sur 7916 : les autres ne sont pas dessinées/);
});
