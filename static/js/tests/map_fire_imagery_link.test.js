// « Voir en imagerie » depuis /map (static/js/satellite_intelligence.js) : node --test static/js/tests/map_fire_imagery_link.test.js
// Audit satellite de décembre 2026, 4.1. Sur l'ancien code (558798c), la fenêtre d'une cellule de feux n'ouvrait pas le
// panneau satellite : il fallait y retrouver le lieu et la date à la main. Le lien suit les permaliens du panneau (3.7) :
// couche VIIRS NOAA-21 en fausses couleurs (M11-I2-I1), date de la dernière acquisition de la cellule, barycentre de ses
// détections, zoom 9. Sans position ou sans date lisible, pas de lien.
//
// Doublures : Leaflet réduit à geoJSON (qui appelle onEachFeature), un document qui crée des éléments, des cellules aux
// formes de /satellite/api/firms/grid. Elles prouvent la logique, pas les données : essai du navigateur, § 26 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite_intelligence.js'), 'utf8');
const PANEL = fs.readFileSync(path.join(ROOT, 'static/js/satellite.js'), 'utf8');
const FIRMS_STYLE = fs.readFileSync(path.join(ROOT, 'static/js/firms_style.js'), 'utf8');
const CATALOG = fs.readFileSync(path.join(ROOT, 'Flask/modules/satellite/services/layer_catalog.py'), 'utf8');

function element(tag) {
  return { tag, children: [], style: {}, textContent: '', appendChild(c) { this.children.push(c); return c; } };
}
const walk = (el, out = []) => { out.push(el); (el.children || []).forEach(c => walk(c, out)); return out; };

/** Affiche une grille de cellules dans /map et rend les fenêtres attachées à chaque cellule. */
async function popupsFor(features) {
  const popups = [];
  const L = {
    tileLayer: () => ({ addTo() { return this; } }),
    canvas: () => ({}),
    circleMarker: () => ({}),
    geoJSON: (fc, opts) => {
      for (const f of fc.features) opts.onEachFeature(f, { bindPopup: p => popups.push(p) });
      return { addTo() { return this; } };
    },
  };
  const metadata = { status: 'ok', cell_deg: 0.5, detections_total: 3 };
  const ctx = {
    window: { FirmsStyle: { classify: () => ({ color: '#f00' }), radius2d: () => 3 } },
    document: { getElementById: () => null, createElement: element },
    L, console: { log() {}, error() {}, warn() {} },
    setTimeout: () => 0, clearTimeout: () => {}, _setToggleStatus: () => {},
    fetch: async () => ({ ok: true, status: 200, json: async () => ({ success: true, mode: 'api', count: features.length,
      metadata, data: { type: 'FeatureCollection', features, metadata } }) }),
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const mgr = new ctx.window.SatelliteIntelligenceManager({ removeLayer() {}, getPane() { return null; },
    createPane() { return { style: {} }; } });
  await mgr.toggleFires(true);
  return popups;
}

const cell = (coordinates, acq_date) => ({ type: 'Feature', geometry: { type: 'Point', coordinates },
  properties: { count: 3, frp_total: 12, frp_max: 6, high_confidence: 1, acq_date, acq_time: '1142' } });
const links = popup => walk(popup).filter(e => e.tag === 'a');

test('une cellule de feux datée ouvre le panneau satellite sur ses détections, au jour de la dernière acquisition', async () => {
  const [popup] = await popupsFor([cell([31.234567, 30.051234], '2026-12-08')]);
  const [a] = links(popup);                                        // avant : aucun lien dans la fenêtre
  assert.ok(a, 'lien « voir en imagerie » absent');
  assert.equal(a.href, '/satellite/?layer=gibs_viirs_n21_m11i2i1&date=2026-12-08&lat=30.05123&lon=31.23457&z=9');
  assert.equal(a.target, '_blank');                                // /map reste ouverte, avec ses couches
  assert.equal(a.textContent, 'Voir en imagerie (VIIRS du 2026-12-08)');
  assert.equal(a.title, 'VIIRS NOAA-21 en fausses couleurs (M11-I2-I1), image du 2026-12-08, dans le panneau satellite');
});

test('le panneau lit ce lien sans rien en écarter : couche, date, lieu et zoom', async () => {
  const [popup] = await popupsFor([cell([-60.5, -9.25], '2026-12-07')]);
  const [a] = links(popup);
  assert.ok(a, 'lien absent');
  const ctx = { window: {}, document: { addEventListener() {}, getElementById: () => null }, URLSearchParams, console };
  vm.createContext(ctx);
  vm.runInContext(FIRMS_STYLE + '\n' + PANEL, ctx);
  const link = JSON.parse(JSON.stringify(ctx.window.SatellitePanel._readPermalink(a.href.split('?')[1])));
  assert.deepEqual(link, { view: { center: [-9.25, -60.5], zoom: 9 }, layer: 'gibs_viirs_n21_m11i2i1',
    date: '2026-12-07', problems: [] });
});

test('garde : la couche du lien est au catalogue, datée, et le zoom 9 est son zoom natif', () => {
  const block = (CATALOG.split("'gibs_viirs_n21_m11i2i1': {")[1] || '').split('},')[0];
  assert.ok(block, 'couche gibs_viirs_n21_m11i2i1 absente du catalogue');
  assert.match(block, /'date_support': True/);
  assert.match(block, /'gibs_tilematrixset': 'GoogleMapsCompatible_Level9'/);
});

test('garde : sans date lisible ou sans position, pas de lien (rien mis à leur place)', async () => {
  const popups = await popupsFor([
    cell([2.35, 48.85], ''),                // date absente
    cell([2.35, 48.85], '2026-02-30'),      // date impossible
    cell([2.35, 48.85], '08/12/2026'),      // autre format
    { type: 'Feature', geometry: null, properties: { count: 1, frp_total: 1, frp_max: 1, acq_date: '2026-12-08' } },
  ]);
  assert.equal(popups.length, 4);
  for (const p of popups) assert.deepEqual(links(p), []);
});
