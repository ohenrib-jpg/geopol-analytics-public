// Confiance des liens OSoME sur la carte. node --test static/js/tests/osome_confidence.test.js
// Audit /map, A5 : sur 941 liens réels du 6 octobre 2026, 439 sont de confiance faible (47 %) ; la carte les traçait tous pareil.
const test = require('node:test');
const assert = require('node:assert/strict');
const OC = require('../osome_confidence.js');
const CONSTELLATION = require('../osome_constellation.js');

test('bandes : seuils à 0,50 et 0,70 (bornes incluses), valeurs absentes ou invalides = inconnues', () => {
  assert.equal(OC.band(0.70), 'high'); assert.equal(OC.band(0.6999), 'medium');
  assert.equal(OC.band(0.50), 'medium'); assert.equal(OC.band(0.4999), 'low');
  assert.equal(OC.band(1), 'high'); assert.equal(OC.band(0.3), 'low'); assert.equal(OC.band(0), 'low');
  for (const v of [null, undefined, '', 'abc', NaN, Infinity]) assert.equal(OC.band(v), 'unknown', String(v));
  assert.equal(OC.band('0.62'), 'medium');
});

test('les bandes de la carte sont celles de la page /osome (aucune dérive entre les deux écrans)', () => {
  assert.equal(typeof CONSTELLATION.confidenceBand, 'function');
  for (let i = -5; i <= 110; i++) {
    const v = i / 100;
    assert.equal(OC.band(v), CONSTELLATION.confidenceBand(v), `confiance ${v}`);
  }
  for (const v of [null, undefined, '', 'x']) assert.equal(OC.band(v), CONSTELLATION.confidenceBand(v));
});

test('filtre : un lien sans confiance connue n\'est jamais masqué ; sinon seuil inclus', () => {
  assert.equal(OC.visible({ confidence: 0.49 }, 0.5), false);
  assert.equal(OC.visible({ confidence: 0.5 }, 0.5), true);
  assert.equal(OC.visible({ confidence: 0.69 }, 0.7), false);
  assert.equal(OC.visible({}, 0.7), true); assert.equal(OC.visible({ confidence: null }, 0.7), true);
  assert.equal(OC.visible({ confidence: 0.1 }, 0), true); assert.equal(OC.visible({ confidence: 0.1 }), true);
});

test('filtre sur les 941 liens réels : 47 % de liens faibles masqués à 0,50, 69 % à 0,70', () => {
  // répartition mesurée en production le 6 octobre 2026 : 439 faibles, 208 moyens, 294 élevés
  const edges = [].concat(Array(439).fill({ confidence: 0.42 }), Array(208).fill({ confidence: 0.6 }), Array(294).fill({ confidence: 0.85 }));
  assert.equal(edges.length, 941);
  assert.equal(edges.filter(e => OC.visible(e, 0.5)).length, 502);
  assert.equal(edges.filter(e => OC.visible(e, 0.7)).length, 294);
});

test('style : un lien faible est pâle ET en pointillé (la forme porte l\'information, pas seulement la couleur)', () => {
  assert.deepEqual(OC.style('high'), { alpha: 1, dash: null });
  assert.ok(OC.style('medium').alpha < 1 && OC.style('medium').dash === null);
  assert.ok(OC.style('low').alpha < OC.style('medium').alpha && OC.style('low').dash);
  assert.deepEqual(OC.style('nimporte quoi'), OC.style('unknown'));
});

test('les niveaux du sélecteur correspondent aux bandes (0, 0,50, 0,70)', () => {
  assert.deepEqual(OC.LEVELS.map(l => l.value), [0, OC.BANDS.medium, OC.BANDS.high]);
});
