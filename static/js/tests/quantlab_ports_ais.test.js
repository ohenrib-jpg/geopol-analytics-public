// Suivi des ports du Quant-Lab (static/economic/quant-lab.js, renderLsiPorts) : node --test static/js/tests/quantlab_ports_ais.test.js
// Audit satellite du 07/12/2026 (§ 7.4), PR S6, décisions de l'auteur du 08/12/2026 au soir. Comptes AIS par port à
// part du radar (à quai, au mouillage), absence dite avec sa raison, total AIS qui dit sur combien de ports il repose ;
// estimation d'un port sans mesure par ses propres passages, écart d'un port mesuré à ses passages précédents ; plus
// aucune valeur « proxy » ni « AIS calibré » dans le tableau des occupations. Sur l'ancien code (S5), ces tests
// échouent.
//
// Doublure : un document réduit à l'élément du panneau, une réponse à la forme de /quant/ports/overview (celle que
// test_port_ais_estimates.py vérifie côté serveur). Elle prouve l'affichage, pas les valeurs : § 8.6 de l'audit.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ROOT = path.join(__dirname, '..', '..', '..');
const SRC = fs.readFileSync(path.join(ROOT, 'static/economic/quant-lab.js'), 'utf8');

function render(data) {
  const el = { innerHTML: '' };
  const ctx = { document: { getElementById: id => (id === 'lsi-ports' ? el : null) }, console };
  vm.createContext(ctx);
  vm.runInContext(`${SRC}\nthis.QuantLab = QuantLab;`, ctx);
  ctx.QuantLab.renderLsiPorts(data);
  return el.innerHTML;
}

const AS_OF = '2026-12-08T19:25:00.000000';
const tableOf = html => html.slice(html.indexOf('<table'), html.indexOf('</table>'));
const rotterdam = extra => ({ port: 'Rotterdam', code: 'NLRTM', region: 'europe', occupancy: 50, method: 'sar',
  acquired_at: '2026-12-07T05:49:32Z', capacity_teu: 14500,
  ais: { status: 'counted', as_of: AS_OF, moored: 5, at_anchor: 3, in_transit: 12, total: 20 }, ...extra });
const busan = { port: 'Busan', code: 'KRPUS', region: 'asie', occupancy: 41.8, method: 'sar',
  acquired_at: '2026-12-06T21:23:58Z', capacity_teu: 22000, ais: { status: 'absent', reason: 'no_positions', as_of: AS_OF } };
const khalifa = extra => ({ port: 'Khalifa', code: 'AEKHL', region: 'mena', occupancy: null, method: null,
  error: 'no_acquisition', capacity_teu: 5000, ais: { status: 'absent', reason: 'no_positions', as_of: AS_OF }, ...extra });
const overview = (ports, ais_summary) => ({ success: true,
  activity_index: { global_index: 47, regional: { europe: 50 }, ports_measured: 2 }, ports, ais_summary });
const SUMMARY = { as_of: AS_OF, ports_with_zone: 19, ports_counted: ['NLRTM'], coverage_ports: 0.053, coverage_teu: 0.056,
  ports_missing: { KRPUS: 'no_positions', AEKHL: 'no_positions' }, totals: { moored: 5, at_anchor: 3, in_transit: 12, total: 20 },
  partial: true, representative: false, min_share: 0.667 };

test('comptes AIS du port, à quai et au mouillage à part ; absence dite avec sa raison, jamais 0', () => {
  const html = render(overview({ NLRTM: rotterdam(), KRPUS: busan }, SUMMARY));
  const table = tableOf(html);
  assert.match(table, /<th[^>]*>AIS<\/th>/);
  assert.match(table, /title="AIS à 19:25 UTC : 5 à quai, 3 au mouillage, 12 en route"[^>]*>5 \/ 3</);
  assert.match(table, /title="Aucune position AIS reçue dans la zone du port : couverture des récepteurs, pas un port vide"[^>]*>—</);
  assert.doesNotMatch(table, />0 \/ 0</);
});

test('total AIS : dit sur combien de ports il repose, et qu\'il n\'est pas représentatif', () => {
  const html = render(overview({ NLRTM: rotterdam(), KRPUS: busan, AEKHL: khalifa() }, SUMMARY));
  assert.match(html, /AIS : 1 port compté sur 19 \(6 % de la capacité\) — total partiel, non représentatif/);
  assert.match(html, /sans position reçue : Busan, Khalifa/);
});

test('port sans mesure : estimation par ses propres passages, hors du tableau et de l\'indice', () => {
  const html = render(overview({ NLRTM: rotterdam(), AEKHL: khalifa({ estimate: { value: 39.3, low: 25.1, high: 47.1,
    n: 3, from: '2026-11-08T14:24:14Z', to: '2026-11-30T14:24:14Z', method: 'mean_of_recent_passes' } }) }, SUMMARY));
  assert.ok(!tableOf(html).includes('Khalifa'));
  assert.match(html, /Khalifa ≈ 39\.3\s?% \(moyenne de 3 passages radar, du 08\/11\/2026 au 30\/11\/2026 ; 25\.1–47\.1\s?%\)/);
  assert.match(html, /estimation hors indice/);
});

test('trop peu de passages : ni estimation ni valeur, le nombre est dit', () => {
  const html = render(overview({ NLRTM: rotterdam(), AEKHL: khalifa({ estimate: null, estimate_reason: 'too_few_passes',
    estimate_passes: 2 }) }, SUMMARY));
  assert.match(html, /Khalifa : 2 passages radar connus, trop peu pour une estimation/);
  assert.doesNotMatch(html, /Khalifa ≈/);
});

test('port mesuré : écart à la moyenne de ses passages précédents', () => {
  const html = render(overview({ NLRTM: rotterdam({ variation: { points: 13.5, baseline: 36.5, n: 4,
    from: '2026-10-19T05:49:32Z', to: '2026-12-03T05:49:32Z' } }) }, SUMMARY));
  assert.match(tableOf(html), /title="Écart à la moyenne de ses 4 passages radar précédents \(36\.5\s?%, du 19\/10\/2026 au 03\/12\/2026\)"[^>]*>Δ \+13\.5</);
});

test('valeur « proxy » ou « AIS calibré » (relevé d\'avant la PR, gardé 6 h) : jamais dans le tableau des occupations', () => {
  const html = render(overview({ NLRTM: rotterdam(),
    AEKHL: khalifa({ occupancy: 62.1, method: 'proxy', proxy_ref: 'AEJEA', proxy_ref_name: 'Jebel Ali' }),
    ZADUR: { port: 'Durban', code: 'ZADUR', region: 'afrique', occupancy: 80, method: 'ais_calibrated' } }, SUMMARY));
  const table = tableOf(html);
  assert.ok(!table.includes('Khalifa') && !table.includes('Durban'));
  assert.doesNotMatch(html, /proxy|AIS calibr/i);
});
