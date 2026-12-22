// Lot 9 (audit du site en ligne, 21/12/2026) : affichage d'une variation absente, préférences d'un visiteur anonyme.
// Les fonctions sont extraites du fichier servi et évaluées avec des doublures (fetch, window) : elles prouvent la
// logique, pas l'affichage réel. Contrôle réel : seconde passe de l'audit en ligne après déploiement.
// Lancer : node --test static/js/tests/*.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..', '..', '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');

// Source d'une fonction déclarée au premier niveau (« function nom(...){ ... } » jusqu'à l'accolade fermante appariée)
function extract(src, name) {
  const i = src.indexOf('function ' + name + '(');
  assert.ok(i >= 0, `fonction ${name} absente`);
  let depth = 0;
  for (let j = src.indexOf('{', i); j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}' && --depth === 0) return src.slice(i, j + 1);
  }
  throw new Error('accolades non appariées');
}

test('bandeau économie : une variation absente s\'affiche « — », pas +0,00 %', () => {
  const src = extract(read('static/economic/dashboard-main.js'), 'tickerItemHTML');
  const escH = s => String(s);
  const fmtNum = n => String(n);
  const tickerItemHTML = new Function('escH', 'fmtNum', src + '; return tickerItemHTML;')(escH, fmtNum);
  const vix = tickerItemHTML({ name: 'VIX', price: 17.39, change_pct: null });
  assert.match(vix, /\u2014/);
  assert.doesNotMatch(vix, /0\.00%/);
  assert.match(tickerItemHTML({ name: 'US 30', price: 49574.63, change_pct: 1.23 }), /\u25B2 \+1\.23%/);
  assert.match(tickerItemHTML({ name: 'Or', price: 3677.9, change_pct: 0 }), /\+0\.00%/);     // un 0 mesuré reste 0
});

test('Investo-mètre : pas d\'appel des préférences pour un visiteur non connecté (pas de 401)', () => {
  const src = extract(read('static/js/investo_meter.js'), '_loadServerPrefs');
  const calls = [];
  const fetch = url => { calls.push(url); return { then: () => ({ then: () => ({ catch: () => {} }) }) }; };
  const run = user => {
    const window = { GEOPOL_USER: user };
    new Function('window', 'fetch', 'API', src + '; _loadServerPrefs();')(window, fetch, '/investo-meter/api');
  };
  run({ authenticated: false });
  assert.deepEqual(calls, []);
  run({ authenticated: true });
  assert.deepEqual(calls, ['/investo-meter/api/user/prefs']);
});
