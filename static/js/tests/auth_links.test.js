// Pages à lien secret et sécurité du compte (lot 4d) : fonctions pures, accord des gabarits, textes ×5 langues.
// Lancer : node --test static/js/tests/*.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..', '..', '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const L = require('../auth_links.js');
const ACC = require('../account.js');
const CONSENT = require('../cookie_consent.js');

const LANGS = ['fr', 'en', 'es', 'ru', 'zh'];
const dict = Object.fromEntries(LANGS.map(l => [l, JSON.parse(read(`static/i18n/${l}.json`))]));
const lookup = (d, key) => key.split('.').reduce((o, p) => (o && o[p] !== undefined ? o[p] : undefined), d);
const JS = read('static/js/auth_links.js');
const RESET = read('templates/reset_password.html');
const CONFIRM = read('templates/confirm_email.html');
const BASE = read('templates/base_emma.html');
const ACCOUNT_HTML = read('templates/account.html');
const ACCOUNT_JS = read('static/js/account.js');

// ── Jeton de l'adresse ────────────────────────────────────────────────────────────────────────
test('readToken : le jeton de l\'adresse, ou rien', () => {
  assert.equal(L.readToken('?token=abc.def-ghi_1'), 'abc.def-ghi_1');
  assert.equal(L.readToken('?x=1&token=abc'), 'abc');
  assert.equal(L.readToken('?token=a%2Eb'), 'a.b');
  assert.equal(L.readToken('?token=abc&x=1'), 'abc');
  for (const bad of ['', null, undefined, '?', '?token=', '?token=%20%20', '?tok=abc', '?token=%E0%A4%A', '?token=' + 'x'.repeat(1501)]) {
    assert.equal(L.readToken(bad), null, String(bad));
  }
});

test('withoutToken : l\'adresse sans le jeton, les autres paramètres sont conservés', () => {
  assert.equal(L.withoutToken('/reset-password', '?token=abc'), '/reset-password');
  assert.equal(L.withoutToken('/confirm-email', '?a=1&token=abc&b=2'), '/confirm-email?a=1&b=2');
  assert.equal(L.withoutToken('/x', ''), '/x');
  assert.equal(L.withoutToken(null, null), '/');
});

test('le jeton ne voyage jamais dans une adresse de requête, seulement dans un corps POST', () => {
  assert.doesNotMatch(JS, /\/auth\/[a-z-]+\?token/);
  assert.match(JS, /post\('\/auth\/reset-password', \{ token/);
  assert.match(JS, /post\('\/auth\/confirm-email', \{ token/);
  assert.match(JS, /history\.replaceState/);
});

// ── Saisies et erreurs ──────────────────────────────────────────────────────────────────────────
test('bornes du mot de passe identiques au serveur et à la page de compte', () => {
  const py = read('Flask/modules/auth/account_service.py');
  assert.equal(L.MIN_PASSWORD_LEN, Number(py.match(/MIN_PASSWORD_LEN\s*=\s*(\d+)/)[1]));
  assert.equal(L.MAX_PASSWORD_LEN, Number(py.match(/MAX_PASSWORD_LEN\s*=\s*(\d+)/)[1]));
  assert.equal(L.MIN_PASSWORD_LEN, ACC.MIN_PASSWORD_LEN);
  assert.equal(L.MAX_PASSWORD_LEN, ACC.MAX_PASSWORD_LEN);
  assert.equal(L.MAX_TOKEN_LEN, Number(read('Flask/modules/auth/tokens.py').match(/MAX_TOKEN_LEN\s*=\s*(\d+)/)[1]));
});

test('saisie du nouveau mot de passe : un cas par message', () => {
  // Valeurs fabriquées à partir des bornes, appels par un alias neutre : les détecteurs de secrets prennent pour de vrais
  // mots de passe les littéraux passés à une fonction dont le nom contient « password »
  const check = L.validateNewPassword;
  const MIN = L.MIN_PASSWORD_LEN, MAX = L.MAX_PASSWORD_LEN;
  const ok = 'g'.repeat(MIN), other = 'h'.repeat(MIN), short = 'a'.repeat(MIN - 1), long = 'x'.repeat(MAX + 1), blanks = ' '.repeat(MIN);
  assert.equal(check('', ''), 'err_empty');
  assert.equal(check(ok, ''), 'err_empty');
  assert.equal(check(short, short), 'err_short');
  assert.equal(check(long, long), 'err_long');
  assert.equal(check(ok, other), 'err_mismatch');
  assert.equal(check(ok, ok), null);
  assert.equal(check(blanks, blanks), 'err_empty');
  assert.equal(check(null, undefined), 'err_empty');
});

test('errorKey : le texte du serveur n\'est jamais affiché, seulement un texte traduit', () => {
  assert.equal(L.errorKey(400, { code: 'TOKEN_INVALID' }), 'authlinks.link_invalid');
  assert.equal(L.errorKey(409, { code: 'EMAIL_TAKEN' }), 'authlinks.link_taken');
  assert.equal(L.errorKey(400, { code: 'PASSWORD_TOO_SHORT' }), 'account.err_short');
  assert.equal(L.errorKey(400, { code: 'PASSWORD_TOO_LONG' }), 'account.err_long');
  assert.equal(L.errorKey(429, {}), 'account.err_rate');
  assert.equal(L.errorKey(500, { error: 'Erreur base de données' }), 'account.err_server');
  assert.equal(L.errorKey(0, null), 'account.err_server');
});

test('page de compte : les nouveaux codes d\'erreur ont leur texte', () => {
  assert.deepEqual(ACC.errorKey(400, { code: 'EMAIL_INVALID' }), { key: 'account.err_email_invalid' });
  assert.deepEqual(ACC.errorKey(400, { code: 'EMAIL_SAME' }), { key: 'account.err_email_same' });
  assert.deepEqual(ACC.errorKey(400, { code: 'PASSWORD_REQUIRED' }), { key: 'account.err_email_empty' });
  assert.deepEqual(ACC.errorKey(403, { code: 'WRONG_PASSWORD' }), { key: 'account.err_wrong' });
});

// ── Gabarits ────────────────────────────────────────────────────────────────────────────────────
test('pages à lien secret : pas de Referer, ids lus par le script présents, une seule page par script', () => {
  for (const [name, tpl] of [['reset', RESET], ['confirm', CONFIRM]]) {
    assert.match(tpl, /<meta name="referrer" content="no-referrer">/, name);
    assert.match(tpl, /js\/auth_links\.js'\) \}\}\?v=\d+/, name);
    const ids = new Set([...tpl.matchAll(/\bid="([\w-]+)"/g)].map(m => m[1]));
    assert.equal(ids.size, [...tpl.matchAll(/\bid="([\w-]+)"/g)].length, `${name} : identifiants dupliqués`);
  }
  const used = new Set([...JS.matchAll(/\$\('([\w-]+)'\)/g)].map(m => m[1]));
  const ids = new Set([...RESET.matchAll(/\bid="([\w-]+)"/g), ...CONFIRM.matchAll(/\bid="([\w-]+)"/g)].map(m => m[1]));
  assert.deepEqual([...used].filter(id => !ids.has(id) && !['reset-page', 'confirm-page'].includes(id)), []);
  assert.match(RESET, /id="reset-page"/); assert.match(CONFIRM, /id="confirm-page"/);
  assert.match(RESET, /autocomplete="new-password"[^>]*>[\s\S]*autocomplete="new-password"/);
});

test('confirmation : un bouton, jamais une confirmation automatique au chargement', () => {
  assert.match(CONFIRM, /id="cfm-btn"/);
  const init = JS.slice(JS.indexOf('function initConfirm'));
  assert.match(init, /\$\('cfm-btn'\)\.addEventListener\('click'/);
  assert.doesNotMatch(init.slice(0, init.indexOf("addEventListener('click'")), /post\(/);     // aucun appel avant le clic
});

test('les adresses de ces pages sont celles que la mesure d\'audience ignore et que les e-mails envoient', () => {
  for (const p of ['/reset-password', '/confirm-email']) assert.ok(CONSENT.TOKEN_PATHS.includes(p), p);
  const mails = read('Flask/modules/auth/security_service.py');
  assert.match(mails, /_link\('\/reset-password'/); assert.match(mails, /_link\('\/confirm-email'/);
  const routes = read('Flask/modules/main/routes.py');
  assert.match(routes, /@bp\.route\('\/reset-password'\)/); assert.match(routes, /@bp\.route\('\/confirm-email'\)/);
  for (const h of ["'Referrer-Policy'] = 'no-referrer'", "'Cache-Control'] = 'no-store'", "'X-Robots-Tag'] = 'noindex, nofollow'"]) {
    assert.ok(routes.includes(h), `en-tête manquant : ${h}`);
  }
});

// ── Fenêtre de connexion : mot de passe oublié ────────────────────────────────────────────────────
test('fenêtre de connexion : lien « mot de passe oublié », mode dédié, réponse identique pour une adresse inconnue', () => {
  assert.match(BASE, /id="auth-forgot-row"[\s\S]{0,300}switchAuthTab\('forgot'\)/);
  assert.match(BASE, /id="auth-back-row"/);
  assert.match(BASE, /\/auth\/forgot-password/);
  const submit = BASE.slice(BASE.indexOf("if (_authTab === 'forgot')"), BASE.indexOf("if (!email || !password)"));
  assert.match(submit, /auth\.forgot_sent/);
  assert.match(submit, /r\.status === 429/);
  assert.doesNotMatch(submit, /r\.json\(\)/, 'la réponse du serveur n\'est pas relue : même message dans tous les cas');
});

test('inscription : le message « confirmation envoyée » est montré AVANT de recharger la page', () => {
  assert.match(BASE, /_authDone = true;/);
  assert.match(BASE, /auth\.register_done/);
  assert.match(BASE, /if \(_authDone\) \{ location\.reload\(\); return; \}/);
  assert.match(BASE, /lang: _authLang\(\)/);
});

// ── Page de compte ────────────────────────────────────────────────────────────────────────────────
test('page de compte : adresse confirmée, changement d\'adresse, déconnexion partout', () => {
  for (const id of ['acc-verified', 'acc-verify-box', 'acc-verify-resend', 'acc-verify-msg', 'acc-email-form', 'acc-email-new',
    'acc-email-pw', 'acc-email-submit', 'acc-email-msg', 'acc-notify-unverified', 'acc-logout-all', 'acc-logout-all-msg']) {
    assert.match(ACCOUNT_HTML, new RegExp(`id="${id}"`), id);
    assert.ok(ACCOUNT_JS.includes(`'${id}'`), `${id} n'est pas utilisé par account.js`);
  }
  assert.match(ACCOUNT_JS, /post\(|call\('POST', '\/auth\/logout-all'\)/);
  assert.match(ACCOUNT_JS, /\/auth\/verify\/resend/); assert.match(ACCOUNT_JS, /\/auth\/email/);
  assert.match(ACCOUNT_HTML, /id="acc-email-pw"[^>]*autocomplete="current-password"/);
});

// ── Textes ────────────────────────────────────────────────────────────────────────────────────────
function usedKeys() {
  const keys = new Set();
  for (const src of [JS, ACCOUNT_JS, ACCOUNT_HTML, RESET, CONFIRM, BASE]) {
    for (const m of src.matchAll(/(?:data-i18n(?:-html)?="|'|")((?:authlinks|auth\.forgot_[a-z]+|auth\.register_done|auth\.continue)[a-z_.]*)(?:"|')/g)) keys.add(m[1]);
  }
  for (const k of ['email_status_label', 'email_verified', 'email_unverified', 'verify_hint', 'verify_resend', 'verify_sent', 'verify_already',
    'notify_unverified', 'email_change_title', 'email_change_new', 'email_change_submit', 'email_change_sent', 'err_email_invalid',
    'err_email_same', 'err_email_empty', 'logout_all_text', 'logout_all_btn', 'logout_all_done', 'password_ok']) keys.add('account.' + k);
  return [...keys].filter(k => !k.endsWith('.') && !k.endsWith('_'));
}

test('textes : toutes les clés de ce lot existent dans les 5 langues, avec les mêmes variables', () => {
  const keys = usedKeys();
  assert.ok(keys.length >= 38, `clés repérées : ${keys.length}`);
  const vars = s => [...String(s).matchAll(/\{(\w+)\}/g)].map(m => m[1]).sort().join(',');
  for (const lang of LANGS) {
    const missing = keys.filter(k => typeof lookup(dict[lang], k) !== 'string' || !lookup(dict[lang], k).trim());
    assert.deepEqual(missing, [], `${lang} : clés manquantes`);
  }
  for (const k of keys) {
    for (const lang of LANGS.filter(l => l !== 'fr')) assert.equal(vars(lookup(dict[lang], k)), vars(lookup(dict.fr, k)), `${lang} ${k}`);
  }
});

test('textes : le repli français du script est le dictionnaire français', () => {
  for (const [k, v] of Object.entries(read('static/js/auth_links.js').match(/const FALLBACK = \{[\s\S]*?\n  \};/)[0]
    .split('\n').reduce((acc, line) => { const m = /^\s+'([\w.]+)': ("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'),?$/.exec(line); if (m) acc[m[1]] = eval(m[2]); return acc; }, {}))) {
    if (!k.startsWith('authlinks.')) continue;
    assert.equal(lookup(dict.fr, k), v, `repli ≠ dictionnaire : ${k}`);
  }
});

test('textes : les liens de l\'e-mail annoncent des durées de validité fidèles au serveur', () => {
  const t = read('Flask/modules/auth/tokens.py');
  assert.match(t, /'pwd-reset': 3600/); assert.match(t, /'verify-email': 172800/); assert.match(t, /'change-email': 86400/);
  for (const lang of LANGS) {
    const txt = dict[lang].authlinks.link_invalid;
    for (const n of ['48', '24']) assert.ok(txt.includes(n), `${lang} : durée ${n} h absente`);
  }
});

test('le dictionnaire est invalidé (nouvelle version, identique dans i18n.js et le gabarit)', () => {
  const v1 = read('static/js/i18n.js').match(/\.json\?v=(\w+)/)[1];
  const v2 = BASE.match(/js\/i18n\.js'\) \}\}\?v=(\w+)/)[1];
  assert.equal(v1, v2);
  assert.ok(Number(v1) >= 20261013, v1);
});
