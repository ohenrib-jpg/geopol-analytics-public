// Consentement aux cookies (lot 5a) : fonctions pures, absence de Google avant le « oui », polices locales, textes ×5 langues.
// Lancer : node --test static/js/tests/*.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..', '..', '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const C = require('../cookie_consent.js');
const DAY = 86400000;
const NOW = Date.UTC(2026, 9, 7, 12, 0, 0);
const LANGS = ['fr', 'en', 'es', 'ru', 'zh'];
const dict = Object.fromEntries(LANGS.map(l => [l, JSON.parse(read(`static/i18n/${l}.json`))]));

// ── Lecture du choix ────────────────────────────────────────────────────────────────────────────
test('parseConsent : rien, ou une valeur douteuse = pas de choix (on redemande, jamais un « oui » par défaut)', () => {
  for (const raw of [null, undefined, '', 'oui', '{}', '[]', 'null', '{"v":2,"analytics":true,"ts":1}', '{"v":1,"analytics":"true","ts":1}',
    '{"v":1,"analytics":true}', '{"v":1,"analytics":true,"ts":"x"}', '{"v":1,"analytics":1,"ts":' + NOW + '}']) {
    assert.deepEqual(C.parseConsent(raw, NOW), { status: 'unset', analytics: false }, String(raw));
  }
});

test('parseConsent : un choix valide est restitué tel quel, accepté comme refusé', () => {
  assert.deepEqual(C.parseConsent(C.serializeConsent(true, NOW), NOW), { status: 'set', analytics: true });
  assert.deepEqual(C.parseConsent(C.serializeConsent(false, NOW), NOW), { status: 'set', analytics: false });
});

test('parseConsent : valable 6 mois (182 jours) puis redemandé ; un refus expire aussi', () => {
  assert.equal(C.MAX_AGE_DAYS, 182);
  assert.equal(C.parseConsent(C.serializeConsent(true, NOW - 182 * DAY), NOW).status, 'set');
  assert.deepEqual(C.parseConsent(C.serializeConsent(true, NOW - 183 * DAY), NOW), { status: 'expired', analytics: false });
  assert.deepEqual(C.parseConsent(C.serializeConsent(false, NOW - 400 * DAY), NOW), { status: 'expired', analytics: false });
});

test('parseConsent : une date dans le futur lointain (horloge fausse, valeur forgée) ne vaut pas accord', () => {
  assert.equal(C.parseConsent(C.serializeConsent(true, NOW + 2 * DAY), NOW).status, 'unset');
  assert.equal(C.parseConsent(C.serializeConsent(true, NOW + DAY / 2), NOW).status, 'set');       // petit décalage d'horloge toléré
});

test('serializeConsent : seul « true » exact vaut accord', () => {
  for (const v of ['true', 1, 'yes', {}, null, undefined, 'on']) assert.equal(JSON.parse(C.serializeConsent(v, NOW)).analytics, false);
  assert.equal(JSON.parse(C.serializeConsent(true, NOW)).analytics, true);
  assert.equal(JSON.parse(C.serializeConsent(true, NOW)).v, C.VERSION);
});

// ── Quand la mesure d'audience peut se charger ─────────────────────────────────────────────────────
test('pages à jeton : jamais de mesure d\'audience (l\'adresse complète irait chez Google)', () => {
  for (const p of ['/reset-password', '/reset-password/', '/RESET-PASSWORD', '/reset-password?token=abc', '/confirm-email', '/verify-email/']) {
    assert.equal(C.isTokenPath(p), true, p);
  }
  for (const p of ['/', '/privacy', '/account', '/reset-passwords', '/x/reset-password', '', null]) assert.equal(C.isTokenPath(p), false, String(p));
  const yes = { status: 'set', analytics: true };
  assert.equal(C.canLoadAnalytics(yes, '/map'), true);
  assert.equal(C.canLoadAnalytics(yes, '/reset-password'), false);
  assert.equal(C.canLoadAnalytics(yes, '/confirm-email'), false);
});

test('canLoadAnalytics : un « oui » explicite et valide, rien d\'autre', () => {
  assert.equal(C.canLoadAnalytics({ status: 'set', analytics: false }, '/'), false);
  assert.equal(C.canLoadAnalytics({ status: 'unset', analytics: false }, '/'), false);
  assert.equal(C.canLoadAnalytics({ status: 'expired', analytics: true }, '/'), false);
  assert.equal(C.canLoadAnalytics({ status: 'set', analytics: 'true' }, '/'), false);
  assert.equal(C.canLoadAnalytics(null, '/'), false);
  assert.equal(C.canLoadAnalytics(undefined, '/'), false);
});

// ── Suppression des cookies Google ────────────────────────────────────────────────────────────────────
test('gaCookieNames : les cookies Google Analytics, et eux seuls', () => {
  const jar = '_ga=GA1.1.123.456; _ga_EWX1Y69HT7=GS2.1.s1; _gid=GA1.2.9; _gat_gtag_G_EWX1Y69HT7=1; geopol_consent=%7B%7D; session=abc; _game=1; _gatekeeper=1; remember_token=x';
  assert.deepEqual(C.gaCookieNames(jar), ['_ga', '_ga_EWX1Y69HT7', '_gid', '_gat_gtag_G_EWX1Y69HT7']);
  assert.deepEqual(C.gaCookieNames(''), []);
  assert.deepEqual(C.gaCookieNames(null), []);
});

test('expireCookieStrings : l\'hôte et chaque domaine parent (GA pose « .exemple.fr »), jamais le suffixe seul', () => {
  const out = C.expireCookieStrings('_ga', 'www.geopolanalytics.fr');
  assert.ok(out.every(s => s.startsWith('_ga=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/')));
  const domains = out.map(s => (s.match(/domain=([^;]+)/) || [])[1]);
  assert.deepEqual(domains, [undefined, 'www.geopolanalytics.fr', '.www.geopolanalytics.fr', 'geopolanalytics.fr', '.geopolanalytics.fr']);
  assert.ok(!domains.includes('fr') && !domains.includes('.fr'));
  assert.equal(C.expireCookieStrings('_ga', '127.0.0.1').length, 1);          // adresse IP : pas de domaine parent
  assert.equal(C.expireCookieStrings('_ga', 'localhost').length, 1);
});

// ── Accord des pages ────────────────────────────────────────────────────────────────────────────────────────
const BASES = ['templates/base.html', 'templates/base_emma.html', 'templates/base_fullscreen.html', 'templates/base_jarvis.html'];

test('plus aucune requête vers Google (script de mesure, polices) écrite dans les pages : tout passe par le bandeau', () => {
  for (const f of BASES) {
    const src = read(f);
    assert.doesNotMatch(src, /googletagmanager|gtag\(/, `${f} : Google Analytics chargé sans consentement`);
    assert.doesNotMatch(src, /fonts\.googleapis|fonts\.gstatic/, `${f} : polices chargées chez Google`);
  }
  for (const f of ['templates/base.html', 'templates/base_emma.html', 'templates/base_fullscreen.html']) {
    assert.match(read(f), /js\/cookie_consent\.js'\) \}\}\?v=\d+" defer/, `${f} : bandeau absent`);
  }
  // le seul endroit qui connaît le script de mesure est le gestionnaire de consentement, et il ne s'en sert qu'après accord
  const js = read('static/js/cookie_consent.js');
  assert.equal((js.match(/googletagmanager\.com/g) || []).length, 1);
  assert.match(js, /function loadAnalytics\(\)/);
  assert.match(js, /canLoadAnalytics\(consent, root\.location\.pathname\)\) loadAnalytics\(\)/);
});

test('l\'identifiant de mesure du gestionnaire est celui que /privacy décrit (cookie _ga_<identifiant>)', () => {
  assert.equal(C.ANALYTICS_ID, 'G-EWX1Y69HT7');
  assert.match(read('templates/privacy.html'), /_ga_EWX1Y69HT7/);
});

test('polices auto-hébergées : fonts.css sans adresse externe, tous les fichiers cités existent', () => {
  const css = read('static/css/fonts.css');
  assert.doesNotMatch(css.replace(/\/\*[\s\S]*?\*\//g, ''), /https?:\/\//, 'aucune adresse externe hors commentaires');
  const files = [...css.matchAll(/url\('\.\.\/fonts\/([^']+)'\)/g)].map(m => m[1]);
  assert.ok(files.length >= 15, `blocs @font-face : ${files.length}`);
  for (const f of new Set(files)) assert.ok(fs.existsSync(path.join(ROOT, 'static/fonts', f)), `fichier manquant : ${f}`);
  for (const fam of ["'IBM Plex Mono'", "'Space Grotesk'"]) assert.ok(css.includes(`font-family: ${fam}`));
  assert.match(css, /font-display: swap/);
  // les deux polices du site, via les variables du thème, sont bien celles qu'on héberge
  assert.match(read('templates/base_emma.html'), /css\/fonts\.css'\) \}\}\?v=\d+/);
  assert.match(read('templates/base_jarvis.html'), /css\/fonts\.css'\) \}\}\?v=\d+/);
});

test('points d\'entrée pour changer son choix : en-tête, page /privacy, page de compte', () => {
  assert.match(read('templates/base_emma.html'), /<button type="button" data-cookie-settings/);
  assert.match(read('templates/privacy.html'), /<button type="button" data-cookie-settings/);
  assert.match(read('templates/account.html'), /data-cookie-settings[^>]*data-i18n="cookies\.manage"/);
  assert.match(read('static/js/cookie_consent.js'), /querySelectorAll\('\[data-cookie-settings\]'\)/);
});

test('/privacy : consentement, durée de 6 mois, polices locales, plus de « mesure anonymisée » ni de Google Fonts', () => {
  const p = read('templates/privacy.html');
  assert.match(p, /tout accepter/i); assert.match(p, /tout refuser/i); assert.match(p, /personnaliser/i);
  assert.match(p, /6&nbsp;mois/);
  assert.match(p, /h&eacute;berg&eacute;es sur notre propre serveur/);
  assert.doesNotMatch(p, /Google Fonts<\/strong>/);
  assert.doesNotMatch(p, /mesure d&rsquo;audience anonymis/);
});

// ── Textes ───────────────────────────────────────────────────────────────────────────────────────────────────────
test('textes du bandeau : le repli du script est le français du dictionnaire, et les 5 langues sont complètes', () => {
  const keys = Object.keys(C.FALLBACK);
  assert.ok(keys.length >= 14);
  for (const lang of LANGS) {
    const missing = keys.filter(k => typeof dict[lang].cookies[k] !== 'string' || !dict[lang].cookies[k].trim());
    assert.deepEqual(missing, [], `${lang} : clés manquantes`);
    assert.equal(typeof dict[lang].cookies.manage, 'string');
  }
  for (const k of keys) assert.equal(dict.fr.cookies[k], C.FALLBACK[k], `repli ≠ dictionnaire français : ${k}`);
});

test('textes du bandeau : l\'engagement « aucune publicité, aucune revente » est dit dans chaque langue', () => {
  const must = { fr: /publicité/i, en: /advertising/i, es: /publicidad/i, ru: /рекламы/i, zh: /广告/ };
  for (const lang of LANGS) assert.match(dict[lang].cookies.text, must[lang], lang);
});

test('le dictionnaire est invalidé (i18n.js et son appel dans le gabarit portent la même version)', () => {
  const v1 = read('static/js/i18n.js').match(/\.json\?v=(\w+)/)[1];
  const v2 = read('templates/base_emma.html').match(/js\/i18n\.js'\) \}\}\?v=(\w+)/)[1];
  assert.equal(v1, v2);
  assert.notEqual(v1, '20261011');
});
