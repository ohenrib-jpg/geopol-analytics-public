// Tests de static/js/dashboard/market_pulse.js — lancer avec :  node --test static/js/tests/market_pulse.test.js
// Entrées fabriquées : elles prouvent la logique de sélection, pas les cours réels.
const test = require('node:test');
const assert = require('node:assert/strict');
const P = require('../dashboard/market_pulse.js');

const idx = (symbol, change, price = 100, extra = {}) => Object.assign({ symbol, name: symbol, current_price: price, change_pct: change }, extra);
const syms = (a) => a.map(q => q.symbol);

test('quatre cours : les deux meilleurs et les deux pires, sans doublon, ordre décroissant puis croissant', () => {
  const items = [idx('^GSPC', 1.2), idx('^DJI', 0.4), idx('^IXIC', -0.3), idx('^FCHI', -1.5), idx('^GDAXI', 0.9), idx('^FTSE', -0.1)];
  const r = P.pickMovers(items);
  assert.deepEqual(syms(r.top), ['^GSPC', '^GDAXI']);
  assert.deepEqual(syms(r.worst), ['^FCHI', '^IXIC']);
  assert.equal(new Set(syms(r.top).concat(syms(r.worst))).size, 4);
});

test('l\'univers est la liste des grands indices : un sous-indice à +9 % n\'entre pas dans le classement', () => {
  const items = [idx('^GSPC', 0.5), idx('^DJI', -0.5), idx('sz399006', 9.0), idx('sh000045', -9.0)];
  const r = P.pickMovers(items);
  assert.deepEqual(syms(r.top).concat(syms(r.worst)).sort(), ['^DJI', '^GSPC']);
});

test('une variation absente n\'est jamais lue comme 0 : l\'indice est écarté, un vrai 0 est classé', () => {
  const items = [idx('^GSPC', null), idx('^DJI', undefined), idx('^IXIC', ''), idx('^FCHI', 0), idx('^GDAXI', -1)];
  const r = P.pickMovers(items);
  assert.equal(r.candidates, 2);
  assert.deepEqual(syms(r.top), ['^FCHI']);
  assert.deepEqual(syms(r.worst), ['^GDAXI']);
});

test('un cours absent ou nul écarte l\'indice', () => {
  const items = [idx('^GSPC', 5, null), idx('^DJI', 4, 0), idx('^IXIC', 1), idx('^FCHI', -1)];
  assert.equal(P.pickMovers(items).candidates, 2);
});

test('moins de quatre candidats : on montre ce qu\'on a, sans doublon', () => {
  const three = P.pickMovers([idx('^GSPC', 1), idx('^DJI', 0), idx('^IXIC', -1)]);
  assert.equal(three.top.length + three.worst.length, 3);
  const one = P.pickMovers([idx('^GSPC', 1)]);
  assert.deepEqual([one.top.length, one.worst.length], [1, 0]);
  const none = P.pickMovers([]);
  assert.deepEqual([none.top.length, none.worst.length, none.candidates], [0, 0, 0]);
  assert.deepEqual(P.pickMovers(null).top, []);
});

test('hystérésis : un écart inférieur au seuil ne change pas la sélection précédente', () => {
  const prev = { top: ['^GSPC', '^DJI'], worst: ['^FCHI', '^IXIC'] };
  // ^GDAXI dépasse ^DJI de 0,05 point seulement : on garde ^DJI
  const items = [idx('^GSPC', 1.2), idx('^DJI', 0.40), idx('^GDAXI', 0.45), idx('^IXIC', -0.9), idx('^FCHI', -1.0), idx('^FTSE', -0.2)];
  const r = P.pickMovers(items, { prev });
  assert.deepEqual(syms(r.top).sort(), ['^DJI', '^GSPC']);
  // ... mais un écart net change la sélection
  const items2 = items.map(i => i.symbol === '^GDAXI' ? idx('^GDAXI', 1.0) : i);
  assert.deepEqual(syms(P.pickMovers(items2, { prev }).top).sort(), ['^GDAXI', '^GSPC']);
});

test('hystérésis : un ancien membre qui change de côté ne reste jamais dans les deux groupes', () => {
  const prev = { top: ['^GSPC', '^DJI'], worst: ['^FCHI', '^IXIC'] };
  const items = [idx('^GSPC', -2), idx('^DJI', -1.9), idx('^IXIC', 1.5), idx('^FCHI', 1.4), idx('^FTSE', 0.1), idx('^GDAXI', -0.1)];
  const r = P.pickMovers(items, { prev });
  const all = syms(r.top).concat(syms(r.worst));
  assert.equal(new Set(all).size, all.length);
  assert.deepEqual(syms(r.top), ['^IXIC', '^FCHI']);
  assert.deepEqual(syms(r.worst), ['^GSPC', '^DJI']);
});

test('ageOf : horodatage sans fuseau lu comme UTC ; futur ou illisible = null', () => {
  const now = Date.parse('2026-10-26T12:00:00Z');
  assert.deepEqual(P.ageOf('2026-10-26T11:30:00', now), { n: 30, unit: 'min' });
  assert.deepEqual(P.ageOf('2026-10-26T09:00:00Z', now), { n: 3, unit: 'h' });
  assert.deepEqual(P.ageOf('2026-10-24T12:00:00Z', now), { n: 2, unit: 'd' });
  assert.equal(P.ageOf('2026-10-26T13:00:00Z', now), null);       // futur : pas d'âge inventé
  assert.equal(P.ageOf('pas une date', now), null);
  assert.equal(P.ageOf(null, now), null);
  assert.deepEqual(P.ageOf('2026-10-26T11:59:30Z', now), { n: 0, unit: 'min' });
});

test('isStale : au-delà de 36 h', () => {
  assert.equal(P.isStale({ n: 35, unit: 'h' }), false);
  assert.equal(P.isStale({ n: 37, unit: 'h' }), true);
  assert.equal(P.isStale({ n: 2, unit: 'd' }), true);
  assert.equal(P.isStale(null), false);
});

test('polarityOf : mêmes seuils que le dashboard ; score absent = null', () => {
  assert.equal(P.polarityOf(0.5), 'pos');
  assert.equal(P.polarityOf(0.15), 'pos');
  assert.equal(P.polarityOf(0.05), 'neup');
  assert.equal(P.polarityOf(0), 'neun');
  assert.equal(P.polarityOf(-0.15), 'neg');
  assert.equal(P.polarityOf(null), null);
  assert.equal(P.polarityOf(undefined), null);
  assert.equal(P.polarityOf(''), null);
  assert.equal(P.polarityOf('abc'), null);
});

// ── Mini-courbes ─────────────────────────────────────────────────────────────

test('sparkGeometry : moins de deux séances numériques = pas de courbe', () => {
  assert.equal(P.sparkGeometry([{ c: 10 }], 80, 18), null);
  assert.equal(P.sparkGeometry([], 80, 18), null);
  assert.equal(P.sparkGeometry(null, 80, 18), null);
  assert.equal(P.sparkGeometry([{ c: 10 }, { c: null }, { c: 'x' }], 80, 18), null);
});

test('sparkGeometry : une série croissante va du bas à gauche au haut à droite', () => {
  const g = P.sparkGeometry([{ c: 100 }, { c: 105 }, { c: 110 }], 80, 20, 2);
  assert.equal(g.up, true);
  assert.deepEqual(g.coords[0], [2, 18]);
  assert.deepEqual(g.coords[2], [78, 2]);
  assert.equal(g.coords[1][0], 40);                         // séances espacées régulièrement
  assert.match(g.path, /^M2,18 L40,10 L78,2$/);
  assert.deepEqual([g.last.x, g.last.y, g.last.partial], [78, 2, false]);
});

test('sparkGeometry : une série décroissante est signalée à la baisse', () => {
  const g = P.sparkGeometry([{ c: 110 }, { c: 100 }], 80, 20, 2);
  assert.equal(g.up, false);
  assert.deepEqual(g.coords[0], [2, 2]);
  assert.deepEqual(g.coords[1], [78, 18]);
});

test('sparkGeometry : une série constante est tracée à mi-hauteur, sans division par zéro', () => {
  const g = P.sparkGeometry([{ c: 5 }, { c: 5 }, { c: 5 }], 80, 20, 2);
  assert.ok(g.coords.every(([, y]) => y === 10));
  assert.equal(g.up, null);                                 // ni hausse ni baisse
});

test('sparkGeometry : une séance sans clôture est écartée, jamais remplacée par 0', () => {
  const g = P.sparkGeometry([{ c: 100 }, { c: null }, { c: 120 }], 80, 20, 2);
  assert.equal(g.coords.length, 2);
  assert.equal(g.min, 100);
});

test('sparkGeometry : la dernière séance provisoire est signalée', () => {
  const g = P.sparkGeometry([{ c: 1 }, { c: 2, partial: true }], 80, 20, 2);
  assert.equal(g.last.partial, true);
});

test('sparkGeometry : un cours négatif est valide', () => {
  const g = P.sparkGeometry([{ c: 10 }, { c: -37 }], 80, 20, 2);
  assert.equal(g.min, -37);
  assert.equal(g.up, false);
});
