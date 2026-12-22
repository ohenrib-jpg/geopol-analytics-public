// Suivi des ports du Quant-Lab (static/economic/quant-lab.js, renderLsiPorts) : node --test static/js/tests/quantlab_ports_mask.test.js
// Audit satellite, § 37.10 à 37.13 ; décision Q24 de l'auteur (10/12/2026) : un port dont le masque d'eau n'a pas passé le
// contrôle contre WorldCover n'a pas de valeur (« masque non validé »). Il n'est pas « sans mesure radar » : son passage
// existe peut-être, mais les postes où il serait mesuré sont faux. Sur l'ancien code (aaa82ed), il tombait dans la ligne
// « Sans mesure radar sur 7 jours » avec une estimation tirée de ses passages passés : les trois tests y échouent.
//
// Doublure : un document réduit à l'élément du panneau, une réponse à la forme de /quant/ports/overview. Elle prouve
// l'affichage, pas les valeurs : contrôle réel au § 8.6 de l'audit.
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

const SCAN = '2026-12-11T21:39:00.123456';
const overview = ports => ({ success: true, activity_index: { global_index: 61, ports_measured: 1 }, ports });
const piraeus = { port: 'Le Pirée', code: 'GRPIR', region: 'Europe', occupancy: 55, method: 'sar',
  acquired_at: '2026-12-10T04:30:00Z', scanned_at: SCAN, capacity_teu: 5000 };
const singapore = { port: 'Singapour', code: 'SGSIN', region: 'Asie', occupancy: null, method: null,
  error: 'mask_not_validated', scanned_at: SCAN,
  mask_check: { validated: false, reason: 'T_b 11% > 10%' },
  estimate: { value: 64.0, low: 60, high: 70, n: 3 } };

test('un masque non validé est dit à part, avec sa raison, sans estimation ni « sans mesure radar »', () => {
  const html = render(overview({ GRPIR: piraeus, SGSIN: singapore }));
  assert.match(html, /Masque d'eau non validé[^:]*: Singapour (<a [^>]*>🔍<\/a> )?\(T_b 11% &gt; 10%\)/);   // lien de S36
  assert.doesNotMatch(html, /Sans mesure radar sur 7 jours : Singapour/);
  assert.doesNotMatch(html, /Singapour [≈~]?\s?64/);
  const table = html.slice(html.indexOf('<table'), html.indexOf('</table>'));
  assert.ok(!table.includes('Singapour'), 'Singapour est entré dans le tableau des occupations');
});

test('un port sans passage reste dans sa ligne habituelle', () => {
  const durban = { port: 'Durban', code: 'ZADUR', region: 'Afrique', occupancy: null, method: null,
    error: 'no_acquisition', scanned_at: SCAN };
  const html = render(overview({ GRPIR: piraeus, ZADUR: durban, SGSIN: singapore }));
  assert.match(html, /Sans mesure radar sur 7 jours : Durban/);
  assert.match(html, /Masque d'eau non validé[^:]*: Singapour/);
});

// Port sans masque d'eau (trop peu de vues claires en 120 jours : Anvers à l'automne, essai du 10/12/2026). Le radar
// n'est pas interrogé : le port n'est pas « sans mesure radar », il est sans masque, et le dit avec sa raison. Avant ce
// correctif, le moteur rendait None (« moteur indisponible ») et le port tombait dans « Sans mesure radar sur 7 jours ».
test('un port sans masque d\'eau est dit à part, avec sa raison, hors « sans mesure radar »', () => {
  const antwerp = { port: 'Anvers', code: 'BEANR', region: 'Europe', occupancy: null, method: null,
    error: 'no_water_mask', scanned_at: SCAN,
    reason: "moins de 8 vues claires sur plus de 20 % de l'emprise en 120 jours, ou bassin trop petit",
    estimate: { value: 58.0, low: 50, high: 66, n: 3 } };
  const html = render(overview({ GRPIR: piraeus, BEANR: antwerp }));
  assert.match(html, /Sans masque d'eau[^:]*: Anvers (<a [^>]*>🔍<\/a> )?\(moins de 8 vues claires/);   // lien de S36
  assert.doesNotMatch(html, /Sans mesure radar sur 7 jours : Anvers/);
  assert.doesNotMatch(html, /Anvers [≈~]?\s?58/);
});

// Lien de chaque port vers sa vue dans le panneau satellite (S36, points 1 et 2 de l'auteur, 11/12/2026) : depuis le
// tableau et depuis les lignes des ports sans valeur. Sur le code d'avant, aucun lien : ces tests y échouent.
test('chaque port du tableau et des lignes sans valeur ouvre sa vue dans le panneau satellite', () => {
  const antwerp = { port: 'Anvers', code: 'BEANR', region: 'Europe', occupancy: null, method: null,
    error: 'no_water_mask', scanned_at: SCAN, reason: 'trop peu de vues claires' };
  const html = render(overview({ GRPIR: piraeus, SGSIN: singapore, BEANR: antwerp }));
  for (const code of ['GRPIR', 'SGSIN', 'BEANR']) {
    assert.match(html, new RegExp(`href="/satellite/\\?port=${code}&amp;layer=s2cloudless" target="_blank" rel="noopener"`));
  }
  const table = html.slice(html.indexOf('<table'), html.indexOf('</table>'));
  assert.match(table, /Le Pirée <a class="ql-port-view"/);
  assert.match(html, /Masque d'eau non validé[^:]*: Singapour <a class="ql-port-view"[^>]*>🔍<\/a> \(T_b 11% &gt; 10%\)/);
});

test('un code de port inattendu ne donne aucun lien', () => {
  const odd = { ...piraeus, code: 'GR PIR"><script>' };
  const html = render(overview({ GRPIR: odd }));
  assert.doesNotMatch(html, /ql-port-view/);
});

test('l\'attente du balayage donne ses heures dans le bon fuseau (heure de Paris, pas UTC)', () => {
  const html = render({ success: false });
  assert.match(html, /06:30, 14:30 et 22:30, heure de Paris/);
  assert.doesNotMatch(html, /UTC/);
});
