// Traduction des textes générés par le JS de /map (audit A8). node --test static/js/tests/map_i18n.test.js
// Avant : le gabarit passait par i18n.js mais aucun popup, aucun message d'état, aucune étiquette du JS ne le faisait.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const LANGS = ['fr', 'en', 'es', 'ru', 'zh'];
const DICT = Object.fromEntries(LANGS.map(l => [l, JSON.parse(read(`static/i18n/${l}.json`))]));
const lookup = (dict, key) => key.split('.').reduce((o, p) => (o && o[p] !== undefined ? o[p] : undefined), dict);

const MapI18n = require('../map_i18n.js');
const G = require('../globe3d.js');

// Fichiers du JS de la carte et fonctions de traduction qu'ils emploient
const FILES = ['static/js/geopol_map.js', 'static/js/globe3d.js', 'static/js/satellite_intelligence.js', 'static/js/layer_batches.js'];
const TR_CALL = /(?:\b_tr|\b_T\.tr|\b_satTr|Globe3DManager\._tr|MapI18n\.tr|\b_tr)\(\s*'(map\.[\w]+)'\s*,\s*('(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)/g;

function stripComments(src) {
  return src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`\\])\/\/.*$/gm, '$1');
}

function usedCalls() {
  const out = [];
  for (const f of FILES) {
    const src = stripComments(read(f));
    for (const m of src.matchAll(TR_CALL)) out.push({ file: f, key: m[1], fallback: new Function('return ' + m[2])() });
  }
  return out;
}

test('MapI18n : repli français sans dictionnaire, {nom} remplacés, nombres selon la langue', () => {
  assert.equal(MapI18n.tr('map.x', 'Bonjour {n}', { n: 3 }), 'Bonjour 3');
  assert.equal(MapI18n.tr('map.x', 'Sans variable'), 'Sans variable');
  assert.equal(MapI18n.tr('map.x', '{a} et {b}', { a: 1 }), '1 et {b}');          // variable absente : laissée visible, pas « undefined »
  assert.equal(MapI18n.format('{n}', { n: 0 }), '0');                              // zéro est une valeur
  assert.equal(MapI18n.num(3.456, 2, true), '+3,46');
  assert.equal(MapI18n.num(-1.5, 1, true), '-1,5');
  assert.equal(MapI18n.num('abc'), '');
});

test('MapI18n : le dictionnaire de la page l\'emporte quand il est prêt, sinon repli', () => {
  const saved = global.window;
  try {
    global.window = { i18n: { ready: () => true, t: k => (k === 'map.x' ? 'Hello {n}' : k) } };
    assert.equal(MapI18n.tr('map.x', 'Bonjour {n}', { n: 2 }), 'Hello 2');
    assert.equal(MapI18n.tr('map.inconnue', 'Repli {n}', { n: 2 }), 'Repli 2');          // clé absente : t() renvoie la clé → repli
    global.window = { i18n: { ready: () => false, t: () => 'ne doit pas être lu' } };
    assert.equal(MapI18n.tr('map.x', 'Bonjour'), 'Bonjour');
    global.window = { i18n: { ready: () => { throw new Error('boom'); }, t: () => '' } };
    assert.equal(MapI18n.tr('map.x', 'Bonjour'), 'Bonjour');
  } finally { global.window = saved; if (saved === undefined) delete global.window; }
});

test('chaque clé utilisée par le JS de la carte existe dans les 5 langues', () => {
  const calls = usedCalls();
  assert.ok(calls.length > 100, `clés repérées : ${calls.length}`);
  const missing = [];
  for (const { key } of calls) for (const l of LANGS) if (typeof lookup(DICT[l], key) !== 'string') missing.push(`${l}:${key}`);
  assert.deepEqual([...new Set(missing)], [], 'clés manquantes');
});

test('le repli français du code est EXACTEMENT le texte de fr.json (aucune dérive entre les deux)', () => {
  const drift = [];
  for (const { file, key, fallback } of usedCalls()) {
    const fr = lookup(DICT.fr, key);
    if (fr !== fallback) drift.push(`${file} ${key} : code « ${fallback} » ≠ fr.json « ${fr} »`);
  }
  assert.deepEqual(drift, []);
});

test('clés construites dynamiquement : états (st_*) et noms des couches du globe (g3d_layer_*)', () => {
  const keys = ['on', 'loading', 'warn', 'err'].map(s => `map.st_${s}`);
  for (const layer of Object.keys(new G()._layerDefs)) keys.push(`map.g3d_layer_${layer}`);
  assert.ok(keys.length >= 20);
  for (const key of keys) for (const l of LANGS) assert.equal(typeof lookup(DICT[l], key), 'string', `${l}:${key}`);
});

test('le nom d\'une couche du globe suit la langue (repli : le nom français de la définition)', () => {
  const gm = new G();
  assert.equal(gm._layerName('lightning'), '⚡ Foudre');                         // sans dictionnaire : libellé d'origine
  G.i18n = { tr: (k, f) => (k === 'map.g3d_layer_lightning' ? '⚡ Lightning' : f) };
  try {
    assert.equal(gm._layerName('lightning'), '⚡ Lightning');
    assert.equal(gm._layerName('air'), '✈ Trafic Aérien');
    const items = gm._parseGeoJSON('lightning', { geojson: { features: [{ geometry: { type: 'Point', coordinates: [1, 2] }, properties: { age_minutes: 3 } }] } }, gm._layerDefs.lightning);
    assert.equal(items[0].layerLabel, '⚡ Lightning');
  } finally { delete G.i18n; }
});

test('aucun texte français visible hors des appels de traduction (popups, panneau pays, états, légendes)', () => {
  // Mots d'interface qui ne doivent apparaître que COMME REPLI d'une clé de traduction
  const WORDS = ['Chômage', 'Démographie', 'Espérance de vie', 'Militaire', 'Environnement', 'Catégorie', 'Victimes', 'Acteurs',
    'Polarité', 'Déviation', 'Statut', 'Dernier', 'Chargement', 'Prof.', 'TSUNAMI', 'Décharge EM', 'Viralité', 'Degré',
    'Puissance totale', 'Dernière acquisition', 'Aucune donnée', 'Aucun feu', 'Détails USGS', 'Transpondeur'];
  const offenders = [];
  for (const f of FILES) {
    let src = stripComments(read(f));
    src = src.replace(TR_CALL, '');                                           // les replis sont légitimes
    src = src.split('\n').filter(l => !/^\s*(label|desc): '/.test(l)).join('\n');   // libellés par défaut des tables (lots, couches du globe)
    for (const w of WORDS) if (new RegExp(w.replace('.', '\\.')).test(src)) offenders.push(`${f} : « ${w} » en dur`);
  }
  assert.deepEqual(offenders, [], 'texte français en dur : le passer par _tr / _T.tr / MapI18n.tr');
});

test('les scripts de traduction et de style sont chargés AVANT ceux qui s\'en servent', () => {
  const TPL = read('templates/geopol_data_map.html');
  const order = [...TPL.matchAll(/filename='js\/([\w.]+\.js)'\) \}\}\?v=(\d+)/g)].map(m => m[1]);
  const at = n => order.indexOf(n);
  for (const dep of ['map_i18n.js', 'firms_style.js', 'osome_confidence.js']) assert.ok(at(dep) > -1, `${dep} absent du gabarit`);
  assert.ok(at('map_i18n.js') < at('satellite_intelligence.js') && at('map_i18n.js') < at('geopol_map.js') && at('map_i18n.js') < at('layer_batches.js'));
  assert.ok(at('firms_style.js') < at('globe3d.js') && at('firms_style.js') < at('satellite_intelligence.js'));
  assert.ok(at('osome_confidence.js') < at('geopol_map.js'));
});
