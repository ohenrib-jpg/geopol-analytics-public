// Feux actifs de /map (static/js/satellite_intelligence.js) : node --test static/js/tests/satellite_fires.test.js
// Audit satellite du 07/12/2026 (B2, 0.3) : sans grille, /map retombait sur MODIS_Terra_Thermal_Anomalies_Day (Terra
// arrêté, tuiles vectorielles que Leaflet n'affiche pas, mauvais jeu de tuiles) et disait « tuiles NASA GIBS affichées ».
// Désormais : « Feux indisponibles (raison) », et rien à la place. Ces tests échouaient sur l'ancien code. Les réponses de
// la grille sont des doublures (formes de /satellite/api/firms/grid) : elles prouvent la logique, pas les données.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/js/satellite_intelligence.js'), 'utf8');

const stripComments = src => src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1');

/** Charge le script dans un bac à sable : fetch répond par route (/firms/grid : réponses successives). */
function load(gridAnswers, { health = { success: true, map_key_configured: true } } = {}) {
  const statuses = [], tileLayers = [], added = [], timers = [];
  const L = {
    tileLayer: url => { tileLayers.push(url); return { addTo() { return this; } }; },
    geoJSON: fc => { const layer = { fc, addTo() { added.push(fc); return layer; } }; return layer; },
    canvas: () => ({}),
    circleMarker: () => ({}),
  };
  const answers = [...gridAnswers];
  const ctx = {
    window: { FirmsStyle: { classify: () => ({ color: '#f00' }), radius2d: () => 3 } },
    document: { getElementById: () => null },
    L,
    console: { log() {}, error() {}, warn() {} },
    setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
    clearTimeout: () => {},
    _setToggleStatus: (id, state, tip) => statuses.push({ id, state, tip }),
    fetch: async url => {
      if (String(url).endsWith('/firms/health')) return { ok: true, status: 200, json: async () => health };
      const a = answers.length ? answers.shift() : { status: 200, body: { success: false, metadata: { status: 'warming' } } };
      if (a.throws) throw new Error('réseau coupé');
      return { ok: a.status >= 200 && a.status < 300, status: a.status, json: async () => {
        if (a.body === null) throw new Error('pas du JSON');
        return a.body;
      } };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const M = ctx.window.SatelliteIntelligenceManager;
  const mgr = new M({ removeLayer() {}, getPane() { return null; }, createPane() { return { style: {} }; } });
  return { mgr, M, statuses, tileLayers, added, timers };
}

const last = statuses => statuses.filter(s => s.id === 'status-fires').slice(-1)[0];
const grid = (metadata, features = []) => ({ status: 200, body: { success: true, mode: 'api', count: features.length,
  metadata, data: { type: 'FeatureCollection', features, metadata } } });
const cell = () => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [2, 48] },
  properties: { count: 3, frp_total: 12, frp_max: 6, high_confidence: 1, acq_date: '2026-12-08', acq_time: '0130' } });

test('aucune couche de remplacement Terra dans le code de /map', () => {
  assert.ok(!stripComments(SRC).includes('Thermal_Anomalies'), 'MODIS_Terra_Thermal_Anomalies_Day encore employé');
  assert.ok(!/firms\/health/.test(stripComments(SRC)), 'plus de détour par /firms/health pour choisir un repli');
});

test('sans clé côté serveur : « Feux indisponibles (raison) », rien affiché à la place', async () => {
  const t = load([{ status: 200, body: { success: false, metadata: { status: 'error', reason: 'no_map_key' } } }],
    { health: { success: true, map_key_configured: false } });
  await t.mgr.toggleFires(true);
  assert.deepEqual(t.tileLayers, []);                           // avant : tuiles Terra (vides) ajoutées
  assert.equal(t.added.length, 0);
  const s = last(t.statuses);
  assert.equal(s.state, 'warn');
  assert.equal(s.tip, 'Feux indisponibles (clé NASA FIRMS absente du serveur)');
});

test('sources muettes ou en échec : la raison et son détail sont dits', async () => {
  const t = load([{ status: 200, body: { success: false, metadata: { status: 'error', reason: 'empty',
    detail: 'VIIRS_NOAA20_NRT : aucune détection' } } }]);
  await t.mgr.toggleFires(true);
  assert.deepEqual(t.tileLayers, []);
  assert.equal(last(t.statuses).tip, 'Feux indisponibles (aucune détection reçue des satellites en 24 h) — VIIRS_NOAA20_NRT : aucune détection');
});

test('serveur injoignable : dit comme tel, sans couche de remplacement', async () => {
  const t = load([{ throws: true }]);
  await t.mgr.toggleFires(true);
  assert.deepEqual(t.tileLayers, []);
  assert.equal(last(t.statuses).tip, 'Feux indisponibles (serveur injoignable)');
});

test('calcul qui ne finit pas : quatre nouveaux essais, puis « calcul toujours en cours » (plus de « chargement » éternel)', async () => {
  const warming = { status: 200, body: { success: false, metadata: { status: 'warming' } } };
  const t = load([warming, warming, warming, warming, warming]);
  await t.mgr.toggleFires(true);
  for (let i = 0; i < 4; i++) {
    assert.equal(last(t.statuses).state, 'loading');
    await t.timers.shift().fn();
  }
  assert.equal(t.timers.length, 0);
  const s = last(t.statuses);
  assert.equal(s.state, 'warn');
  assert.equal(s.tip, 'Feux indisponibles (calcul toujours en cours)');
});

test('grille servie : cellules, fenêtre de 24 h, satellites et heure du calcul ; un satellite en échec est nommé', async () => {
  const t = load([grid({ detections_total: 3, low_confidence_dropped: 1, cell_deg: 0.5, generated_at: '2026-12-08T09:30:12.5',
    by_satellite: { 'NOAA-20': 2, 'NOAA-21': 1 },
    sources: { VIIRS_NOAA20_NRT: { satellite: 'NOAA-20', success: true }, VIIRS_NOAA21_NRT: { satellite: 'NOAA-21', success: false } } },
  [cell()])]);
  await t.mgr.toggleFires(true);
  assert.equal(t.added.length, 1);
  const s = last(t.statuses);
  assert.equal(s.state, 'warn');                                // un satellite manque : pas « tout va bien »
  assert.equal(s.tip, '1 cellules (3 détections, 1 de confiance faible écartées) — 24 dernières heures : NOAA-20 (2) + NOAA-21 (1) ; grille de 09:30 UTC — en échec : NOAA-21');
});

test('grille conservée après un calcul en échec : elle reste affichée et l\'état le dit', async () => {
  const t = load([grid({ detections_total: 3, low_confidence_dropped: 0, by_satellite: { 'NOAA-20': 3 }, generated_at: '2026-12-08T07:00:00',
    refresh_error: { reason: 'sources', at: '2026-12-08T09:00:00Z' } }, [cell()])]);
  await t.mgr.toggleFires(true);
  const s = last(t.statuses);
  assert.equal(s.state, 'warn');
  assert.ok(s.tip.endsWith('dernier calcul en échec (sources FIRMS en échec) : grille précédente conservée'), s.tip);
});

test('grille complète : état « on »', async () => {
  const t = load([grid({ detections_total: 3, low_confidence_dropped: 0, by_satellite: { 'NOAA-20': 2, 'NOAA-21': 1 },
    generated_at: '2026-12-08T09:30:00', sources: { VIIRS_NOAA20_NRT: { satellite: 'NOAA-20', success: true } } }, [cell()])]);
  await t.mgr.toggleFires(true);
  assert.equal(last(t.statuses).state, 'on');
});

test('codes de raison du serveur → texte ; un code inconnu reste lisible tel quel (le globe 3D s\'en sert aussi)', () => {
  const { M } = load([]);
  assert.equal(M.firesReason('no_map_key'), 'clé NASA FIRMS absente du serveur');
  assert.equal(M.firesReason('sources'), 'sources FIRMS en échec');
  assert.equal(M.firesReason('nouvelle_raison'), 'nouvelle_raison');
  assert.equal(M.firesReason(undefined), '?');
  const MAP_JS = fs.readFileSync(path.join(ROOT, 'static/js/geopol_map.js'), 'utf8');
  assert.match(MAP_JS, /SIM\.firesReason\(meta\.reason\)/);
});

// S14 (audit satellite 3.6), constat fait dans un navigateur sur les fichiers publics FIRMS du 08/12/2026 : la grille du
// serveur porte 7 916 cellules mais n'en sert que les 6 000 plus puissantes (firms_grid.MAX_CELLS) ; l'état annonçait
// « 6000 cellules (180381 détections…) » sans le dire. Échouait sur l'ancien code (0d476ea).
test('grille plafonnée par le serveur : l\'état dit combien de cellules ne sont pas dessinées', async () => {
  const t = load([grid({ detections_total: 3, low_confidence_dropped: 0, by_satellite: { 'NOAA-20': 3 },
    generated_at: '2026-12-08T09:30:00', cells_total: 7916, cells_shown: 1 }, [cell()])]);
  await t.mgr.toggleFires(true);
  assert.match(last(t.statuses).tip, /les 1 cellules les plus puissantes sur 7916 : les autres ne sont pas dessinées/);
  const u = load([grid({ detections_total: 3, low_confidence_dropped: 0, by_satellite: { 'NOAA-20': 3 },
    generated_at: '2026-12-08T09:30:00', cells_total: 1, cells_shown: 1 }, [cell()])]);
  await u.mgr.toggleFires(true);
  assert.doesNotMatch(last(u.statuses).tip, /plus puissantes/);   // grille entière : rien à dire
});

test('la clé du plafond existe dans les cinq langues', () => {
  for (const l of ['fr', 'en', 'es', 'zh', 'ru']) {
    const d = JSON.parse(fs.readFileSync(path.join(ROOT, `static/i18n/${l}.json`), 'utf8'));
    const v = d.map && d.map.fires_capped;
    assert.ok(typeof v === 'string' && v.includes('{shown}') && v.includes('{total}'), `${l} : map.fires_capped absente`);
  }
});
