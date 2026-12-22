// Tests de static/js/sentiment_stats.js — lancer avec :  node --test static/js/tests/
const test = require('node:test');
const assert = require('node:assert/strict');
const S = require('../sentiment_stats.js');

const close = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} ≠ ${b}`);

test('dayKey lit les dates ISO et RFC 822 de l\'API', () => {
  assert.equal(S.dayKey('2026-09-04'), '2026-09-04');
  assert.equal(S.dayKey('2026-09-04T12:30:00'), '2026-09-04');
  assert.equal(S.dayKey('Fri, 04 Sep 2026 00:00:00 GMT'), '2026-09-04');
  assert.equal(S.dayKey('n’importe quoi'), '');
});

test('diffOfShares : valeur et intervalle à 95 % (loi multinomiale)', () => {
  const r = S.diffOfShares(40, 20, 100);            // p+ = 0,4 ; p− = 0,2
  close(r.value, 0.2);
  close(r.se, Math.sqrt((0.4 + 0.2 - 0.04) / 100));
  close(r.lo, 0.2 - S.Z95 * r.se);
  close(r.hi, 0.2 + S.Z95 * r.se);
  assert.equal(r.reliable, true);
});

test('diffOfShares : pas d\'intervalle sous 30 observations', () => {
  const r = S.diffOfShares(10, 5, 20);
  close(r.value, 0.25);
  assert.equal(r.reliable, false);
  assert.ok(Number.isNaN(r.lo) && Number.isNaN(r.hi));
});

test('diffOfShares : bornes de l\'intervalle restent dans [−1 ; 1]', () => {
  const r = S.diffOfShares(100, 0, 100);            // tout positif
  assert.ok(r.hi <= 1 && r.lo >= -1);
  close(r.value, 1);
  close(r.se, 0);
});

test('diffOfShares : n = 0 donne NaN, jamais une division par zéro silencieuse', () => {
  assert.ok(Number.isNaN(S.diffOfShares(0, 0, 0).value));
});

test('summarize : entropie normalisée entre 0 et 1', () => {
  close(S.summarize({ neg: 25, neun: 25, neup: 25, pos: 25, n: 100 }).entropy, 1);
  close(S.summarize({ neg: 100, neun: 0, neup: 0, pos: 0, n: 100 }).entropy, 0);
  const mixed = S.summarize({ neg: 50, neun: 20, neup: 20, pos: 10, n: 100 }).entropy;
  assert.ok(mixed > 0 && mixed < 1);
});

test('summarize : les parts somment à 1', () => {
  const s = S.summarize({ neg: 7, neun: 11, neup: 13, pos: 19, n: 50 });
  close(Object.values(s.shares).reduce((a, b) => a + b, 0), 1);
});

test('buildSeries : trie, normalise les dates et calcule l\'indice net', () => {
  const rows = [
    { date: 'Sat, 05 Sep 2026 00:00:00 GMT', negative: 60, neutral_negative: 10, neutral_positive: 10, positive: 20 },
    { date: '2026-09-04', negative: 30, neutral_negative: 20, neutral_positive: 20, positive: 30 },
  ];
  const s = S.buildSeries(rows, { today: '2026-10-01' });
  assert.deepEqual(s.days.map(d => d.date), ['2026-09-04', '2026-09-05']);
  close(s.days[0].stats.net.value, 0);
  close(s.days[1].stats.net.value, -0.4);
});

test('buildSeries : le jour en cours est signalé partiel', () => {
  const rows = [1, 2, 3, 4].map(d => ({ date: `2026-10-0${d}`, negative: 500, neutral_negative: 100, neutral_positive: 100, positive: 300 }));
  const s = S.buildSeries(rows, { today: '2026-10-04' });
  assert.deepEqual(s.days.map(d => d.partial), [false, false, false, true]);
  assert.equal(s.days[3].usable, false);
});

test('buildSeries : un dernier jour à moins de 40 % des trois précédents est partiel', () => {
  const full = { negative: 500, neutral_negative: 100, neutral_positive: 100, positive: 300 };   // n = 1000
  const rows = [
    { date: '2026-09-28', ...full }, { date: '2026-09-29', ...full }, { date: '2026-09-30', ...full },
    { date: '2026-10-01', negative: 100, neutral_negative: 20, neutral_positive: 20, positive: 60 },  // n = 200
  ];
  assert.equal(S.buildSeries(rows, { today: '2026-10-05' }).days[3].partial, true);
});

test('buildSeries : un jour à effectif très faible est signalé et exclu', () => {
  const big = { negative: 5000, neutral_negative: 1000, neutral_positive: 1000, positive: 3000 };
  const rows = [
    { date: '2026-09-08', ...big },
    { date: '2026-09-09', negative: 3, neutral_negative: 0, neutral_positive: 1, positive: 2 },    // trou de collecte
    { date: '2026-09-10', ...big },
  ];
  const s = S.buildSeries(rows, { today: '2026-10-05' });
  assert.deepEqual(s.days.map(d => d.low), [false, true, false]);
  assert.deepEqual(s.days.map(d => d.usable), [true, false, true]);
});

test('rollingNet : cumule les effectifs au lieu de moyenner les ratios', () => {
  // Jour A : 3 000 articles, indice +0,5 ; jours B et C : 12 400 articles chacun, indice −0,081.
  const rows = [
    { date: '2026-09-01', negative: 300, neutral_negative: 300, neutral_positive: 600, positive: 1800 },
    { date: '2026-09-02', negative: 5500, neutral_negative: 1000, neutral_positive: 1400, positive: 4500 },
    { date: '2026-09-03', negative: 5500, neutral_negative: 1000, neutral_positive: 1400, positive: 4500 },
  ];
  const s = S.buildSeries(rows, { today: '2026-10-05' });
  const r = S.rollingNet(s, 7, 3)[2];
  // Moyenne des ratios : (0,5 − 0,081 − 0,081) / 3 ≈ +0,113 ; indice sur effectifs cumulés ≈ −0,018
  close(r.net.value, (1800 + 2 * 4500 - 300 - 2 * 5500) / (3000 + 2 * 12400), 1e-9);
  assert.ok(r.net.value < 0);
  assert.equal(r.days, 3);
});

test('rollingNet : un jour très en deçà de la médiane est exclu de la fenêtre', () => {
  const rows = [
    { date: '2026-09-01', negative: 10, neutral_negative: 10, neutral_positive: 30, positive: 60 },     // 110 articles
    { date: '2026-09-02', negative: 5500, neutral_negative: 1000, neutral_positive: 1400, positive: 4500 },
    { date: '2026-09-03', negative: 5500, neutral_negative: 1000, neutral_positive: 1400, positive: 4500 },
    { date: '2026-09-04', negative: 5500, neutral_negative: 1000, neutral_positive: 1400, positive: 4500 },
  ];
  const s = S.buildSeries(rows, { today: '2026-10-05' });
  assert.equal(s.days[0].low, true);
  const r = S.rollingNet(s, 7, 3);
  assert.equal(r[0], null);
  assert.equal(r[3].days, 3);
});

test('rollingNet : exclut les jours partiels / à faible effectif et exige un minimum de jours', () => {
  const big = { negative: 5000, neutral_negative: 1000, neutral_positive: 1000, positive: 3000 };
  const rows = [{ date: '2026-09-01', ...big }, { date: '2026-09-02', ...big }, { date: '2026-10-05', ...big }];
  const s = S.buildSeries(rows, { today: '2026-10-05' });
  const r = S.rollingNet(s, 7, 3);
  assert.equal(r[0], null);          // 1 jour dans la fenêtre < 3
  assert.equal(r[1], null);          // 2 jours < 3
  assert.equal(r[2], null);          // jour en cours : jamais interprété
});

test('median', () => {
  assert.equal(S.median([3, 1, 2]), 2);
  assert.equal(S.median([4, 1, 2, 3]), 2.5);
  assert.ok(Number.isNaN(S.median([])));
});
