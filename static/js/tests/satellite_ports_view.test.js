// Vue des ports dans le panneau satellite (static/js/satellite.js) : node --test static/js/tests/satellite_ports_view.test.js
// Protocole C des masques d'eau (Flask/modules/satellite/protocols/port_water_masks.md), demande de l'auteur du
// 10/12/2026 ; audit satellite, S35. Fonction nouvelle : sur l'ancien code, ni le choix du port ni l'encart n'existent,
// et chaque test y échoue.
//
// Doublures : une carte Leaflet réduite à ce que le panneau appelle, des réponses aux formes de /satellite/api/ports.
// Elles prouvent la logique de la vue (zones posées sur l'emprise, verdict dit, image changée sans perdre le port), pas
// l'affichage ni les masques réels : essai dans un navigateur sur le site après le premier balayage du moteur S33.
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
  s2cloudless: { name: 'Sentinel-2 cloudless', type: 'xyz', category: 'satellite', resolution: '10m',
    url_template: 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2025_3857/default/GoogleMapsCompatible/{z}/{y}/{x}.jpg',
    min_zoom: 5, native_zoom: 15 },
  gibs_nisar_gcov: { name: 'NISAR Radar bande L', type: 'gibs_wmts', category: 'satellite', date_support: true,
    gibs_product: 'NISAR_L2_Geocoded_Polarimetric_Covariance', min_zoom: 6, native_zoom: 13 },
};
const SHANGHAI = { code: 'CNSHA', name: 'Shanghai', country: 'CN', region: 'asie', bbox: [122.02, 30.60, 122.12, 30.655] };
const LEGEND = [
  { zone: 'edge', label: 'bord du bassin (0 à 20 m), écarté de la mesure', rgba: [148, 163, 184, 140] },
  { zone: 'open', label: 'rade (au-delà de 80 m du bord)', rgba: [56, 189, 248, 120] },
  { zone: 'permanent', label: 'eau permanente (aucun navire vu)', rgba: [30, 64, 175, 150] },
  { zone: 'berth', label: 'postes réels (20 à 80 m du bord)', rgba: [249, 115, 22, 190] },
];
const READY = {
  state: 'ready', built_at: '2026-12-11T05:41:00', window_days: 120, version: 3, shape: [612, 954],
  check: { validated: true, reason: null, T_p: 0.06, T_b: 0.01, T_r: 0, E_m: 0.07,
    reference: 'ESA WorldCover 2021 (v2.0.0)', checked_at: '2026-12-11T05:42:00' },
};
const ZONES = { pixel_m: [10, 10], edge: { pixels: 900, hectares: 9 }, open: { pixels: 5000, hectares: 50 },
  permanent: { pixels: 3000, hectares: 30 }, berth: { pixels: 2210, hectares: 22.1 } };

function element(tag, id) {
  const classes = new Set();
  return {
    tag, id, children: [], dataset: {}, style: {}, textContent: '', title: '', className: '', value: '', checked: true,
    innerHTML: '', disabled: false,
    classList: { add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => ((on === undefined ? !classes.has(c) : on) ? classes.add(c) : classes.delete(c)) },
    appendChild(c) { this.children.push(c); return c; },
    append(...xs) { this.children.push(...xs); },
    setAttribute() {}, addEventListener() {},
  };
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
    zoom: null, center: null, layers: [], zooms: [], fitted: [],
    setView(center, zoom) { this.center = center; this.zoom = zoom; return this; },
    fitBounds(bounds) { this.fitted.push(bounds); this.zoom = 14; this.center = [(bounds[0][0] + bounds[1][0]) / 2, (bounds[0][1] + bounds[1][1]) / 2]; return this; },
    createPane() { return { style: {} }; },
    getZoom() { return this.zoom; },
    getCenter() { return { lat: this.center[0], lng: this.center[1] }; },
    getMinZoom() { return 0; },
    getMaxZoom() { return 18; },
    setZoom(z) { this.zooms.push(z); setTimeout(() => { this.zoom = z; fire('zoomend'); fire('moveend'); }, 5); return this; },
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

/** `answers` : réponses de /satellite/api/ports… par chemin ; une valeur absente donne une erreur 404. */
async function load(answers, href = 'https://geopolanalytics.fr/satellite/') {
  const elements = {}, fetches = [], toasts = [];
  for (const id of ['zoomBanner', 'zoomBannerText', 'zoomBannerBtn', 'activeLayerSelect', 'opacitySlider', 'opacityValue',
    'labelsToggle', 'dateInput', 'dateLabel', 'portSelect', 'portPanel']) {
    elements[id] = element('div', id);
  }
  const layer = (kind, url, opts, bounds) => {
    const l = { kind, url, opts: opts || {}, bounds, opacity: (opts || {}).opacity,
      addTo(m) { m.addLayer(l); return l; }, setOpacity(o) { l.opacity = o; }, bringToBack() {}, bringToFront() {},
      on() { return l; } };
    return l;
  };
  let map;
  const L = {
    map: () => (map = fakeMap()),
    tileLayer: Object.assign((url, opts) => layer('tile', url, opts), { wms: (url, opts) => layer('wms', url, opts) }),
    imageOverlay: (url, bounds, opts) => layer('image', url, opts, bounds),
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
  const json = (body, status = 200) => ({ ok: status < 400, status, json: async () => body });
  const fetch = async url => {
    url = String(url);
    fetches.push(url);
    if (url.includes('/layers?')) return json({ success: true, layers: JSON.parse(JSON.stringify(LAYERS)), advanced_enabled: false });
    if (url.includes('/advanced/status')) return json({ success: true, enabled: false });
    if (url.includes('/layer-url/gibs_')) {
      const date = new URL(url, 'http://x').searchParams.get('date');
      return json({ success: true, type: 'gibs_wmts', date, max_zoom: 13,
        url: `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/NISAR/default/${date}/GoogleMapsCompatible_Level13/{z}/{y}/{x}.png` });
    }
    const m = url.match(/\/satellite\/api(\/ports.*)$/);
    if (m && answers[m[1]] !== undefined) {
      const a = answers[m[1]];
      return json(a.body || a, a.status || 200);
    }
    return json({ success: false, error: 'introuvable' }, 404);
  };
  const ctx = {
    window: {},
    document: {
      getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [],
      createElement: tag => element(tag), createTextNode: t => ({ textContent: t }), addEventListener() {},
    },
    location: { href, search: new URL(href).search },
    history: { state: null, replaceState() {}, pushState() {} },
    navigator: { clipboard: { writeText: async () => {} } },
    L, protomapsL, fetch, URL, URLSearchParams, setTimeout, clearTimeout,
    localStorage: { getItem: () => null, setItem() {} },
    console: { log() {}, error() {}, warn() {} },
  };
  elements.toastContainer = element('div', 'toastContainer');
  vm.createContext(ctx);
  vm.runInContext(FIRMS_STYLE, ctx);
  vm.runInContext(SRC, ctx);
  const panel = new ctx.window.SatellitePanel({ defaultZoom: 5 });
  const origToast = panel.showToast.bind(panel);
  panel.showToast = (msg, type) => { toasts.push(`${type}: ${msg}`); return origToast(msg, type); };
  await panel.init();
  await wait(15);
  return { panel, map, fetches, toasts, elements };
}

const LIST = { '/ports': { success: true, ports: [{ ...SHANGHAI, mask: { state: 'ready' } }] } };
const overlays = map => map.layers.filter(l => l.kind === 'image');
const plain = x => JSON.parse(JSON.stringify(x));       // tableaux du contexte du script, comparables ici

// ── Tests ────────────────────────────────────────────────────────────────────────────────────────────────────────

test('la liste des ports remplit le choix ; une liste en échec le désactive et dit pourquoi', async () => {
  const ok = await load(LIST);
  assert.deepEqual(plain(ok.elements.portSelect.children.map(o => [o.value, o.textContent])), [['CNSHA', 'Shanghai (CNSHA)']]);
  assert.equal(ok.elements.portSelect.disabled, false);
  const ko = await load({ '/ports': { status: 503, body: { success: false, error: 'cache injoignable' } } });
  assert.equal(ko.elements.portSelect.disabled, true);
  assert.match(ko.elements.portSelect.title, /Liste des ports non disponible \(cache injoignable\)/);
});

test('un port au masque validé : vue sur son emprise, zones du moteur posées dessus, date et verdict dits', async () => {
  const { panel, map, elements } = await load({ ...LIST,
    '/ports/CNSHA': { success: true, ...SHANGHAI, mask: READY, legend: LEGEND, zones: ZONES } });
  await panel.selectPort('CNSHA');
  assert.deepEqual(plain(map.fitted), [[[30.60, 122.02], [30.655, 122.12]]]);
  const [zones] = overlays(map);
  assert.equal(zones.url, '/satellite/api/ports/CNSHA/zones.png?built=2026-12-11T05%3A41%3A00');
  assert.deepEqual(plain(zones.bounds), [[30.60, 122.02], [30.655, 122.12]]);           // l'emprise du masque, rien d'autre
  const html = elements.portPanel.innerHTML;
  assert.equal(elements.portPanel.style.display, '');
  assert.match(html, /Masque d'eau construit le 11 décembre 2026 05:41 UTC, sur les 120 jours précédents/);
  assert.match(html, /class="pp-ok">Contrôle contre WorldCover 2021 : validé/);
  assert.match(html, /postes 6 %, bassin 1 %, rade 0 % ; eau manquée 7 %/);
  assert.match(html, /postes réels \(20 à 80 m du bord\) · 22,1 ha/);
  assert.match(html, /showPortImage\('s2cloudless'\)/);
});

test('un masque non validé est dit, avec sa raison : le port n\'a pas de valeur', async () => {
  const bad = { ...READY, check: { ...READY.check, validated: false, reason: 'T_p 51% > 25%', T_p: 0.51 } };
  const { panel, elements } = await load({ ...LIST,
    '/ports/CNSHA': { success: true, ...SHANGHAI, mask: bad, legend: LEGEND, zones: ZONES } });
  await panel.selectPort('CNSHA');
  assert.match(elements.portPanel.innerHTML,
    /class="pp-bad">Contrôle contre WorldCover 2021 : non validé, le port n'a pas de valeur \(T_p 51% &gt; 25%\)/);
});

test('sans masque employé par le moteur : aucune zone dessinée, la raison du serveur (échappée)', async () => {
  const { panel, map, elements } = await load({ ...LIST, '/ports/CNSHA': { success: true, ...SHANGHAI, legend: LEGEND,
    mask: { state: 'outdated', reason: 'masque d\'une construction antérieure (version 2) <b>' } } });
  await panel.selectPort('CNSHA');
  assert.equal(overlays(map).length, 0);
  assert.match(elements.portPanel.innerHTML, /Zones non dessinées : masque d'une construction antérieure \(version 2\) &lt;b&gt;/);
});

test('changer d\'image garde la vue du port : aucun départ au zoom minimal de la couche, zones toujours posées', async () => {
  const { panel, map } = await load({ ...LIST,
    '/ports/CNSHA': { success: true, ...SHANGHAI, mask: READY, legend: LEGEND, zones: ZONES } });
  await panel.selectPort('CNSHA');
  await panel.showPortImage('s2cloudless');
  assert.equal(panel.currentLayer, 's2cloudless');
  assert.deepEqual(map.zooms, [], `zooms demandés : ${map.zooms}`);            // la sélection seule partirait du zoom 5
  assert.equal(map.zoom, 14);
  assert.equal(overlays(map).length, 1);
});

test('NISAR : l\'image du dernier passage au catalogue d\'ASF, sa date dite', async () => {
  const { panel, map, fetches, elements } = await load({ ...LIST,
    '/ports/CNSHA': { success: true, ...SHANGHAI, mask: READY, legend: LEGEND, zones: ZONES },
    '/ports/CNSHA/nisar': { success: true, passes: [{ at: '2026-12-08T22:14:05+00:00', date: '2026-12-08', collections: [] }] } });
  await panel.selectPort('CNSHA');
  await panel.showPortImage('nisar');
  assert.equal(panel.currentLayer, 'gibs_nisar_gcov');
  assert.equal(panel.currentDate, '2026-12-08');
  assert.ok(fetches.some(u => u.includes('/layer-url/gibs_nisar_gcov') && u.includes('date=2026-12-08')));
  assert.deepEqual(map.zooms, []);
  assert.match(elements.portPanel.innerHTML, /Dernier passage NISAR au catalogue d'ASF : 8 décembre 2026 22:14 UTC/);
});

test('NISAR sans passage lu : rien n\'est changé, la raison est dite', async () => {
  const { panel, toasts } = await load({ ...LIST,
    '/ports/CNSHA': { success: true, ...SHANGHAI, mask: READY, legend: LEGEND, zones: ZONES },
    '/ports/CNSHA/nisar': { status: 502, body: { success: false, error: "catalogue d'ASF injoignable (Timeout)", passes: [] } } });
  await panel.selectPort('CNSHA');
  const date = panel.currentDate;
  await panel.showPortImage('nisar');
  assert.equal(panel.currentLayer, null);
  assert.equal(panel.currentDate, date);
  assert.ok(toasts.some(t => t === "warning: Dernier passage NISAR non lu : catalogue d'ASF injoignable (Timeout)"));
});

test('zones masquées ou estompées à la demande ; un autre port, ou aucun, retire les zones du précédent', async () => {
  const { panel, map, elements } = await load({ ...LIST,
    '/ports/CNSHA': { success: true, ...SHANGHAI, mask: READY, legend: LEGEND, zones: ZONES } });
  await panel.selectPort('CNSHA');
  const [zones] = overlays(map);
  panel.setPortOpacity('30');
  assert.equal(zones.opacity, 0.3);
  panel.togglePortZones(false);
  assert.equal(overlays(map).length, 0);
  panel.togglePortZones(true);
  assert.equal(overlays(map).length, 1);
  await panel.selectPort('');
  assert.equal(overlays(map).length, 0);
  assert.equal(elements.portPanel.style.display, 'none');
});

test('une réponse arrivée après le choix d\'un autre port n\'est pas affichée', async () => {
  const { panel, map, elements } = await load({ ...LIST,
    '/ports/CNSHA': { success: true, ...SHANGHAI, mask: READY, legend: LEGEND, zones: ZONES } });
  const first = panel.selectPort('CNSHA');
  await panel.selectPort('');                                                  // choix retiré avant la réponse
  await first;
  assert.equal(overlays(map).length, 0);
  assert.equal(elements.portPanel.style.display, 'none');
});


// ── Lien depuis le Quant-Lab et mesure publiée (S36, points 1 et 2 de l'auteur, 11/12/2026) ───────────────────────
// Sur le code de S35 (425c57a), un lien ne désigne pas de port et l'encart ne dit pas la mesure : ces tests y échouent.

const MEASURED = { occupancy: 62.4, method: 'sar', error: null, acquired_at: '2026-12-11T09:52:13Z',
  scanned_at: '2026-12-11T13:41:02', anchorage_ships: 7,
  variation: { points: 4.1, baseline: 58.3, low: 51, high: 66, n: 4 } };
const detail = measure => ({ success: true, ...SHANGHAI, mask: READY, legend: LEGEND, zones: ZONES, measure });

test('un lien ?port= ouvre la vue du port sur l\'image demandée, sans repartir du zoom minimal', async () => {
  const { panel, map, elements, toasts } = await load({ ...LIST, '/ports/CNSHA': detail(MEASURED) },
    'https://geopolanalytics.fr/satellite/?port=CNSHA&layer=s2cloudless');
  assert.equal(panel._port.code, 'CNSHA');
  assert.deepEqual(plain(map.fitted), [[[30.60, 122.02], [30.655, 122.12]]]);
  assert.equal(panel.currentLayer, 's2cloudless');
  assert.deepEqual(map.zooms, [], `zooms demandés : ${map.zooms}`);
  assert.equal(overlays(map).length, 1);
  assert.equal(elements.portSelect.value, 'CNSHA');
  assert.deepEqual(toasts.filter(t => t.startsWith('warning')), []);
  const link = new URL(panel.permalink());
  assert.equal(link.searchParams.get('port'), 'CNSHA');                   // le lien de la vue garde le port
  await panel.selectPort('');
  assert.equal(new URL(panel.permalink()).searchParams.get('port'), null);
});

test('un code de port invalide dans un lien est ignoré et dit', async () => {
  const { panel, toasts } = await load(LIST, 'https://geopolanalytics.fr/satellite/?port=xx1');
  assert.equal(panel._port, null);
  assert.ok(toasts.some(t => /Lien : port « xx1 » invalide \(code de cinq lettres\), ignoré/.test(t)), toasts.join(' | '));
});

test('l\'encart dit la mesure publiée : occupation du passage radar et écart à ses passages précédents', async () => {
  const { panel, elements } = await load({ ...LIST, '/ports/CNSHA': detail(MEASURED) });
  await panel.selectPort('CNSHA');
  const html = elements.portPanel.innerHTML;
  assert.match(html, /Occupation publiée : 62,4 % \(radar, passage du 11 décembre 2026 09:52 UTC\)/);
  assert.match(html, /Écart à ses passages précédents : \+4,1 points \(moyenne 58,3 % sur 4 passages\)/);
  assert.match(html, /Balayage du 11 décembre 2026 13:41 UTC/);
  assert.ok(html.indexOf('Occupation publiée') < html.indexOf('Masque d'), 'la mesure vient avant le masque');
});

test('sans valeur, l\'encart dit pourquoi ; l\'estimation n\'apparaît pas quand le masque est en cause', async () => {
  const notValidated = { occupancy: null, method: null, error: 'mask_not_validated', scanned_at: '2026-12-11T13:41:02',
    estimate: { value: 64, low: 60, high: 70, n: 3 } };
  const a = await load({ ...LIST, '/ports/CNSHA': detail(notValidated) });
  await a.panel.selectPort('CNSHA');
  assert.match(a.elements.portPanel.innerHTML, /Pas de valeur publiée : masque d'eau non validé/);
  assert.doesNotMatch(a.elements.portPanel.innerHTML, /Estimation/);

  const noPass = { occupancy: null, method: null, error: 'no_acquisition', scanned_at: '2026-12-11T13:41:02',
    estimate: { value: 55, low: 50, high: 61, n: 3 },
    last_cycle: { occupancy: 57.5, acquired_at: '2026-12-02T09:52:00Z', error: null } };
  const b = await load({ ...LIST, '/ports/CNSHA': detail(noPass) });
  await b.panel.selectPort('CNSHA');
  const html = b.elements.portPanel.innerHTML;
  assert.match(html, /Pas de valeur publiée : aucun passage radar sur 7 jours/);
  assert.match(html, /Estimation par ses passages connus, hors indice : 55 % \(50 à 61 %, 3 passages\)/);
  assert.match(html, /Dernier passage du cycle radar, hors indice : 57,5 % le 2 décembre 2026 09:52 UTC/);

  const c = await load({ ...LIST, '/ports/CNSHA': detail(null) });
  await c.panel.selectPort('CNSHA');
  assert.match(c.elements.portPanel.innerHTML, /Mesure publiée : aucun balayage en cache/);
});
