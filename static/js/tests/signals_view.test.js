// Tests de static/js/dashboard/signals_view.js — lancer avec :  node --test static/js/tests/signals_view.test.js
// Entrées : deux relevés RÉELS de la production (fixtures oracle_events_2026-10-26.json, signals_2026-10-25.json) et des cas
// fabriqués pour les valeurs absentes.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const V = require('../dashboard/signals_view.js');
const ORACLE = require(path.join(__dirname, 'fixtures/oracle_events_2026-10-26.json'));
const SIGNALS = require(path.join(__dirname, 'fixtures/signals_2026-10-25.json'));

const byId = (id) => ORACLE.events.find(e => e.id === id);

test('familles : 19 événements radio et 1 événement d\'actualité dans le relevé réel', () => {
  const { news, radio } = V.splitEvents(ORACLE.events);
  assert.equal(radio.length, 19);
  assert.equal(news.length, 1);
  assert.equal(news[0].label, 'Attaques de drones et missiles Houthis');
  assert.equal(V.familyOf('radio_surge_military'), 'radio');
  assert.equal(V.familyOf('conflict_escalation'), 'news');
  assert.equal(V.familyOf(undefined), 'news');
});

test('signaux Oracle : lecture des paires clé:valeur', () => {
  const s = V.parseSignals(byId(7861).signals);
  assert.equal(s.freq, '4940.0kHz');
  assert.equal(s.level, 'major');
  assert.equal(s.triang_conf_km, '1215.0');
  assert.deepEqual(V.parseSignals(null), {});
  assert.deepEqual(V.parseSignals(['sans-deux-points', 'a:b:c']), { a: 'b:c' });
});

test('radio : le niveau et le rapport viennent des signaux du dernier relevé, pas du libellé figé à la création', () => {
  const v = V.radioView(byId(7847));        // libellé « ×3.33 baseline, majeure » ; signaux : ratio 2.0, level moderate
  assert.equal(v.level, 'moderate');
  assert.equal(v.ratio, 2.0);
  assert.equal(v.stations, 8);
  assert.equal(v.freqKhz, 4770);
  const w = V.radioView(byId(7849));        // libellé « ×0.0 baseline, mineure » ; signaux : ratio 3.33, level major
  assert.equal(w.level, 'major');
  assert.equal(w.ratio, 3.33);
});

test('radio : la zone et le rayon sont ceux du module SDR, sans seuil du dashboard', () => {
  const near = V.radioView(byId(7861));     // ± 1 215 km
  assert.equal(near.confKm, 1215);
  assert.equal(near.zone, 'Atlantique Nord');
  const far = V.radioView(byId(7842));      // ± 8 172 km : le SDR publie « Europe » ; le rayon est affiché à côté, rien n'est masqué
  assert.equal(far.confKm, 8172);
  assert.equal(far.zone, 'Europe');
  const none = V.radioView(byId(7849));     // pas de triangulation : lieu « Global »
  assert.equal(none.confKm, null);
  assert.equal(none.zone, null);
  assert.ok(!('ZONE_MAX_KM' in V));         // aucun seuil propre au dashboard
});

test('radio : aucune confiance en pourcentage (constante par niveau) n\'est exposée', () => {
  const v = V.radioView(byId(7861));
  assert.ok(!('confidence' in v) && !('plausibility' in v));
});

test('actualité : la confiance est une estimation de modèle, jamais une probabilité', () => {
  const v = V.newsView(byId(7832));
  assert.equal(v.plausibility, 0.8);
  assert.equal(v.kind, 'llm');
  assert.equal(v.articleCount, 8);
});

test('valeurs absentes : null, jamais 0', () => {
  const v = V.newsView({ type: 'conflict_escalation', label: 'x' });
  assert.equal(v.plausibility, null);
  assert.equal(v.articleCount, null);
  const r = V.radioView({ type: 'radio_surge_utility', location: 'Global', signals: [] });
  assert.deepEqual([r.level, r.ratio, r.freqKhz, r.stations, r.confKm, r.zone], [null, null, null, null, null, null]);
  assert.equal(V.trendOf({}), null);
  assert.equal(V.eventAge({}), null);
});

test('tendance : 24 h comparées à la moyenne quotidienne des 7 jours précédents', () => {
  assert.equal(V.trendOf(byId(7847)).state, 'new');                              // 10 en 24 h, 0 avant
  assert.equal(V.trendOf({ signals_24h: 6, signals_prev_7d: 14 }).state, 'rising');   // 3 × la moyenne
  assert.equal(V.trendOf({ signals_24h: 2, signals_prev_7d: 14 }).state, 'steady');
  assert.equal(V.trendOf({ signals_24h: 1, signals_prev_7d: 14 }).state, 'falling');
  assert.equal(V.trendOf({ signals_24h: 0, signals_prev_7d: 0 }), null);          // rien à comparer
  assert.equal(V.trendOf({ signals_24h: 3 }), null);
});

test('âge d\'un événement : lu dans age_days (pas de fuseau à deviner)', () => {
  assert.deepEqual(V.eventAge({ age_days: 0.0039 }), { n: 5, unit: 'min' });
  assert.deepEqual(V.eventAge({ age_days: 0.12 }), { n: 2, unit: 'h' });
  assert.deepEqual(V.eventAge({ age_days: 3.4 }), { n: 3, unit: 'd' });
  assert.equal(V.eventAge({ age_days: -1 }), null);
  assert.equal(V.eventAge({ age_days: 'x' }), null);
});

test('signaux faibles réels : indice dérivé et jour partiel signalés', () => {
  const [first, second, third] = SIGNALS.events.map(V.signalView);
  assert.equal(first.label, 'Divergence obligations / actions');
  assert.equal(first.derived, true);
  assert.equal(first.partial, true);
  assert.equal(first.level, 'extreme');
  assert.equal(first.z, -8.020959191520966);
  assert.equal(second.floored, true);                                            // écart plancher appliqué
  assert.equal(third.derived, false);
  assert.equal(third.subject, 'theme:nuclear');
  assert.ok(third.limits.some(t => /corpus/.test(t)));
  assert.match(third.unit, /articles/);
  assert.ok(first.method.length > 20);
});

test('signaux faibles : champs absents = null', () => {
  const v = V.signalView({ metric: 'm.x', subject: 's:y' });
  assert.equal(v.label, 'm.x');
  assert.deepEqual([v.z, v.value, v.partial, v.derived, v.floored], [null, null, false, false, false]);
  assert.deepEqual(v.limits, []);
});
