// Lots et profils de couches : fonctions pures de layer_batches.js. node --test static/js/tests/layer_batches.test.js
// Un profil personnalisé (réservé aux comptes) = des clés de couches LOGIQUES : enregistré dans un mode, il doit
// s'appliquer dans l'autre (OSoME → flux en 3D, météo → stations, feux → FIRMS 3D).
const test = require('node:test');
const assert = require('node:assert/strict');
const L = require('../layer_batches.js');

const idsTrue = plan => new Set(Object.keys(plan).filter(id => plan[id]));

test('plan(lot) et planLayers(couches du lot) sont identiques, dans les deux modes', () => {
  for (const b of L.BATCHES) for (const mode of ['2d', '3d'])
    assert.deepEqual(L.plan(b.key, mode), L.planLayers(b.layers, mode), `${b.key} ${mode}`);
});

test('plan(null) décoche tout ; un lot inconnu est une erreur franche', () => {
  for (const mode of ['2d', '3d']) assert.equal(idsTrue(L.plan(null, mode)).size, 0);
  assert.throws(() => L.plan('inexistant', '2d'), /Lot inconnu/);
});

test('planLayers ignore une couche inconnue (profil enregistré avec une version antérieure) sans échouer', () => {
  const p = L.planLayers(['osome', 'couche_disparue'], '2d');
  assert.deepEqual([...idsTrue(p)], ['toggle-osome']);
  assert.equal(idsTrue(L.planLayers(undefined, '2d')).size, 0);
});

test('un profil enregistré en 2D s\'applique en 3D sous sa forme 3D', () => {
  const on3d = idsTrue(L.planLayers(['osome', 'climate', 'fires', 'cables'], '3d'));
  for (const id of ['toggle-osome-flows', 'toggle-weather-3d', 'toggle-fires-3d', 'toggle-cables', 'toggle-cable-landings'])
    assert.ok(on3d.has(id), id);
  const on2d = idsTrue(L.planLayers(['osome', 'climate', 'fires'], '2d'));
  for (const id of ['toggle-osome', 'toggle-climate', 'toggle-fires']) assert.ok(on2d.has(id), id);
});

test('selectionFrom relit exactement ce que planLayers a coché (aller-retour, tous les lots, deux modes)', () => {
  for (const b of L.BATCHES) for (const mode of ['2d', '3d']) {
    const checked = idsTrue(L.planLayers(b.layers, mode));
    const got = L.selectionFrom(id => checked.has(id), mode);
    const expected = b.layers.filter(l => (L.LAYERS[l][mode] || []).length > 0);
    assert.deepEqual([...got].sort(), [...expected].sort(), `${b.key} ${mode}`);
  }
});

test('selectionFrom : une couche sans case dans le mode (imagerie lourde en 3D) n\'est jamais « cochée »', () => {
  const all = id => true;
  assert.ok(!L.selectionFrom(all, '3d').includes('nightlights'));
  assert.ok(!L.selectionFrom(all, '3d').includes('modis'));
  assert.ok(L.selectionFrom(all, '2d').includes('nightlights'));
});

test('selectionFrom : une couche à deux cases (câbles en 3D) exige les deux', () => {
  assert.ok(!L.selectionFrom(id => id === 'toggle-cables', '3d').includes('cables'));
  assert.ok(L.selectionFrom(id => id === 'toggle-cables' || id === 'toggle-cable-landings', '3d').includes('cables'));
});

test('chaque couche logique est définie pour les deux modes', () => {
  for (const [key, def] of Object.entries(L.LAYERS)) {
    assert.ok(Array.isArray(def['2d']) && Array.isArray(def['3d']), key);
  }
});
