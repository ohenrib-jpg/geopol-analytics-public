// Suivi des ports du Quant-Lab (static/economic/quant-lab.js, renderLsiPorts) : node --test static/js/tests/quantlab_ports_cycle.test.js
// Audit satellite du 07/12/2026, PR S4, décision Q10 de l'auteur (option A, 08/12/2026). Un port sans passage radar sur
// 7 jours reste sans valeur ; le dernier passage du cycle de Sentinel-1 (`last_cycle`, 13 jours) est affiché à part,
// daté, avec son âge au balayage, hors du tableau des occupations et de l'indice. Sur l'ancien code (7b35bf3 ; S2 n'a
// pas changé quant-lab.js), la ligne des ports sans radar ne donnait que leurs noms : les trois tests y échouent.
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

const SCAN = '2026-12-07T21:39:00.123456';          // forme de datetime.utcnow().isoformat() : sans fuseau, en UTC
const overview = ports => ({
  success: true,
  activity_index: { global_index: 61, regional: { Europe: 55 }, ports_measured: 1 },
  ports,
});
const durban = extra => ({ port: 'Durban', code: 'ZADUR', region: 'Afrique', occupancy: null, method: null,
  error: 'no_acquisition', scanned_at: SCAN, ...extra });
const piraeus = { port: 'Le Pirée', code: 'GRPIR', region: 'Europe', occupancy: 55, method: 'sar',
  acquired_at: '2026-12-06T04:30:00Z', scanned_at: SCAN, capacity_teu: 5000 };

test('sans passage sur 7 jours : le dernier passage du cycle est affiché à part, daté, avec son âge au balayage', () => {
  const html = render(overview({
    GRPIR: piraeus,
    ZADUR: durban({ last_cycle: { occupancy: 72.4, acquired_at: '2026-11-29T16:36:00Z', window_days: 13, source: 'sentinel-1' } }),
  }));
  assert.match(html, /Sans mesure radar sur 7 jours : Durban/);
  assert.match(html, /Durban 72\.4\s?% le 29\/11\/2026 \(8 j avant le balayage\)/);
  assert.match(html, /hors indice/);
  // Le tableau des occupations ne gagne pas de ligne : Durban n'y est pas
  const table = html.slice(html.indexOf('<table'), html.indexOf('</table>'));
  assert.ok(!table.includes('Durban'), 'Durban est entré dans le tableau des occupations');
});

test('aucun passage sur tout le cycle : dit tel quel, sans valeur', () => {
  const html = render(overview({
    GRPIR: piraeus,
    ZADUR: durban({ last_cycle: { occupancy: null, error: 'no_acquisition', window_days: 13, source: 'sentinel-1' } }),
  }));
  assert.match(html, /Durban : aucun passage radar sur 13 jours/);
  assert.doesNotMatch(html, /Durban [0-9]/);
});

// Défaut de la première version de S4, vu avant le commit : toute valeur absente était dite « aucun passage radar sur
// 13 jours », même quand la requête avait échoué ou que le passage existait sans vue suffisante du bassin.
test('cycle non mesuré (requête en échec, vue insuffisante) : dit tel quel, avec sa raison, jamais « aucun passage »', () => {
  const failed = render(overview({
    GRPIR: piraeus,
    ZADUR: durban({ last_cycle: { occupancy: null, error: 'request_failed', window_days: 13, source: 'sentinel-1' } }),
  }));
  assert.match(failed, /Durban : dernier passage du cycle non mesuré \(requête en échec\)/);
  assert.doesNotMatch(failed, /aucun passage/);

  const partial = render(overview({
    GRPIR: piraeus,
    ZADUR: durban({ last_cycle: { occupancy: null, error: 'insufficient_view', acquired_at: '2026-11-29T16:36:00Z',
      window_days: 13, source: 'sentinel-1' } }),
  }));
  assert.match(partial,
    /Durban : dernier passage du cycle non mesuré \(vue du bassin insuffisante, passage du 29\/11\/2026\)/);
  assert.doesNotMatch(partial, /aucun passage/);
});
