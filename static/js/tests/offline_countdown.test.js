// Accueil : compte à rebours de la mise hors ligne (static/js/offline_countdown.js, encart .hp-countdown de
// templates/index.html). Fonctions pures, accord gabarit ↔ JS ↔ dictionnaires, branchement sur un DOM factice.
// Lancer : node --test static/js/tests/*.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..', '..', '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const C = require('../offline_countdown.js');

const TPL = read('templates/index.html');
const LANGS = ['fr', 'en', 'es', 'ru', 'zh'];
const dict = Object.fromEntries(LANGS.map(l => [l, JSON.parse(read(`static/i18n/${l}.json`))]));
const lookup = (d, key) => key.split('.').reduce((o, p) => (o && o[p] !== undefined ? o[p] : undefined), d);
const decode = s => s.replace(/&nbsp;/g, ' ').replace(/&eacute;/g, 'é').replace(/&agrave;/g, 'à')
  .replace(/&mdash;/g, '—');
const NB = ' ';

const SEC = 1000, MIN = 60 * SEC, HOUR = 60 * MIN, DAY = 24 * HOUR;
const TARGET = Date.UTC(2026, 11, 20, 23, 0, 0);          // 21/12/2026 00:00, heure de Paris (CET, UTC+1)

// ── Date de la cible ────────────────────────────────────────────────────────────────────────────
test('parseTarget : date ISO avec fuseau lue ; sans fuseau ou illisible, rien', () => {
  assert.equal(C.parseTarget('2026-12-21T00:00:00+01:00'), TARGET);
  assert.equal(C.parseTarget('2026-12-20T23:00:00Z'), TARGET);
  assert.equal(C.parseTarget('2026-12-21T00:00:00'), null);      // heure locale du visiteur : ambiguë, refusée
  assert.equal(C.parseTarget('2026-12-21'), null);
  assert.equal(C.parseTarget('21/12/2026'), null);
  assert.equal(C.parseTarget(''), null);
  assert.equal(C.parseTarget(null), null);
});

// ── Temps restant ───────────────────────────────────────────────────────────────────────────────
test('remaining : jours, heures, minutes, secondes jusqu\'à la cible', () => {
  const now = TARGET - (5 * DAY + 19 * HOUR + 17 * MIN + 20 * SEC);
  assert.deepEqual(C.remaining(TARGET, now), { state: 'rest', d: 5, h: 19, m: 17, s: 20 });
  assert.deepEqual(C.remaining(TARGET, TARGET - 3 * HOUR), { state: 'rest', d: 0, h: 3, m: 0, s: 0 });
  // fraction de seconde : arrondi vers le bas, jamais une seconde de trop
  assert.deepEqual(C.remaining(TARGET, TARGET - 1500), { state: 'rest', d: 0, h: 0, m: 0, s: 1 });
});

test('remaining : échéance atteinte ou passée, plus de décompte (« à tout moment », aucune heure inventée)', () => {
  assert.deepEqual(C.remaining(TARGET, TARGET), { state: 'now' });
  assert.deepEqual(C.remaining(TARGET, TARGET - 400), { state: 'now' });     // moins d'une seconde entière
  assert.deepEqual(C.remaining(TARGET, TARGET + 7 * DAY), { state: 'now' }); // serveur encore en ligne après le 21/12
});

// ── Mise en forme ───────────────────────────────────────────────────────────────────────────────
test('formatRemaining : jours omis à zéro, deux chiffres pour h/min/s, espace insécable', () => {
  assert.equal(C.formatRemaining({ d: 5, h: 3, m: 4, s: 9 }), `5${NB}j 03${NB}h 04${NB}min 09${NB}s`);
  assert.equal(C.formatRemaining({ d: 0, h: 19, m: 17, s: 20 }), `19${NB}h 17${NB}min 20${NB}s`);
  assert.equal(C.formatRemaining({ d: 0, h: 0, m: 0, s: 1 }, { d: 'd', h: 'h', m: 'min', s: 's' }),
    `00${NB}h 00${NB}min 01${NB}s`);
  assert.equal(C.formatRemaining({ d: 2, h: 0, m: 0, s: 0 }, { d: '天', h: '小时', m: '分', s: '秒' }),
    `2${NB}天 00${NB}小时 00${NB}分 00${NB}秒`);
});

// ── Gabarit ↔ dictionnaires ↔ JS ────────────────────────────────────────────────────────────────
const BOX = TPL.slice(TPL.indexOf('<div class="hp-countdown"'), TPL.indexOf('</div>', TPL.indexOf('<div class="hp-countdown"')));

test('gabarit : la date de data-offline-day, de <time datetime> et du texte écrit est la même', () => {
  const iso = BOX.match(/data-offline-day="([^"]+)"/)[1];
  const target = C.parseTarget(iso);
  assert.notEqual(target, null, 'data-offline-day illisible');
  const paris = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Paris', year: 'numeric', month: '2-digit', day: '2-digit' })
    .format(target);
  assert.equal(BOX.match(/<time id="hp-cd-date" datetime="([^"]+)"/)[1], paris);
  const written = decode(BOX.match(/<time id="hp-cd-date"[^>]*>([^<]+)<\/time>/)[1]);
  const fr = new Intl.DateTimeFormat('fr', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Europe/Paris' })
    .format(target);
  assert.equal(written, fr);
});

test('gabarit : chaque libellé index.offline_* existe dans les cinq langues ; le français est celui du gabarit', () => {
  const keys = [...BOX.matchAll(/data-i18n="(index\.offline_[a-z_]+)">([^<]*)</g)];
  assert.deepEqual(keys.map(k => k[1]).sort(), ['index.offline_in', 'index.offline_label', 'index.offline_now']);
  for (const [, key, text] of keys) {
    for (const l of LANGS) {
      const v = lookup(dict[l], key);
      assert.ok(typeof v === 'string' && v.trim(), `${key} absent en ${l}`);
    }
    assert.equal(lookup(dict.fr, key), decode(text), `${key} : le français du dictionnaire diffère du gabarit`);
  }
});

test('JS : chaque unité existe dans les cinq langues ; son repli est le français du dictionnaire', () => {
  for (const [u, key] of Object.entries(C.UNIT_KEYS)) {
    for (const l of LANGS) {
      const v = lookup(dict[l], key);
      assert.ok(typeof v === 'string' && v.trim(), `${key} absent en ${l}`);
    }
    assert.equal(lookup(dict.fr, key), C.UNIT_FALLBACK[u]);
  }
});

test('gabarit : le script est chargé et l\'ancienne annonce a disparu', () => {
  assert.match(TPL, /js\/offline_countdown\.js'\) }}\?v=\d{8}/);
  assert.doesNotMatch(TPL, /hp-notice/);
});

// ── Branchement sur un DOM factice ──────────────────────────────────────────────────────────────
function fakeDoc(iso) {
  const els = {
    'hp-cd-date': { textContent: '21 décembre 2026' },
    'hp-cd-rest': { hidden: true },
    'hp-cd-time': { textContent: '' },
    'hp-cd-now': { hidden: true },
  };
  const box = { getAttribute: name => (name === 'data-offline-day' ? iso : null) };
  return {
    els,
    querySelector: sel => (sel === '.hp-countdown' ? box : null),
    getElementById: id => els[id],
    addEventListener: () => {},
  };
}

function withNow(ms, fn) {
  const real = Date.now;
  Date.now = () => ms;
  try { return fn(); } finally { Date.now = real; }
}

test('init : avant l\'échéance, décompte affiché et « à tout moment » caché', () => {
  const doc = fakeDoc('2026-12-21T00:00:00+01:00');
  const ctl = withNow(TARGET - (5 * DAY + 19 * HOUR + 17 * MIN + 20 * SEC), () => C.init(doc));
  ctl.stop();
  assert.equal(doc.els['hp-cd-rest'].hidden, false);
  assert.equal(doc.els['hp-cd-now'].hidden, true);
  assert.equal(doc.els['hp-cd-time'].textContent, `5${NB}j 19${NB}h 17${NB}min 20${NB}s`);
  assert.equal(doc.els['hp-cd-date'].textContent, '21 décembre 2026');
});

test('init : échéance passée, « à tout moment » sans décompte', () => {
  const doc = fakeDoc('2026-12-21T00:00:00+01:00');
  const ctl = withNow(TARGET + DAY, () => C.init(doc));
  ctl.stop();
  assert.equal(doc.els['hp-cd-rest'].hidden, true);
  assert.equal(doc.els['hp-cd-now'].hidden, false);
  assert.equal(doc.els['hp-cd-time'].textContent, '');
});

test('init : date illisible, rien n\'est touché (la date écrite reste seule)', () => {
  const doc = fakeDoc('bientôt');
  assert.equal(C.init(doc), null);
  assert.equal(doc.els['hp-cd-rest'].hidden, true);
  assert.equal(doc.els['hp-cd-now'].hidden, true);
  assert.equal(doc.els['hp-cd-date'].textContent, '21 décembre 2026');
});
