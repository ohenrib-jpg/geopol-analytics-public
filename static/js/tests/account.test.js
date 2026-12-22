// Page « Mon compte » (lot 4c) : fonctions pures, accord gabarit ↔ JS ↔ serveur, dictionnaires, échappement.
// Lancer : node --test static/js/tests/*.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..', '..', '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const A = require('../account.js');

const TPL = read('templates/account.html');
const JS = read('static/js/account.js');
const BASE = read('templates/base_emma.html');
const SERVICE = read('Flask/modules/auth/account_service.py');
const LANGS = ['fr', 'en', 'es', 'ru', 'zh'];
const dict = Object.fromEntries(LANGS.map(l => [l, JSON.parse(read(`static/i18n/${l}.json`))]));
const lookup = (d, key) => key.split('.').reduce((o, p) => (o && o[p] !== undefined ? o[p] : undefined), d);

// ── Bornes du mot de passe : identiques côté serveur ────────────────────────────────────────────
test('mot de passe : les bornes du navigateur sont celles du serveur', () => {
  const min = Number(SERVICE.match(/MIN_PASSWORD_LEN\s*=\s*(\d+)/)[1]);
  const max = Number(SERVICE.match(/MAX_PASSWORD_LEN\s*=\s*(\d+)/)[1]);
  assert.equal(A.MIN_PASSWORD_LEN, min);
  assert.equal(A.MAX_PASSWORD_LEN, max);
  assert.match(TPL, new RegExp(`maxlength="${max}"`));
});

test('validatePasswordChange : un cas par message', () => {
  assert.equal(A.validatePasswordChange('', 'nouveau-mdp', 'nouveau-mdp'), 'err_empty');
  assert.equal(A.validatePasswordChange('ancien-mdp', '', ''), 'err_empty');
  assert.equal(A.validatePasswordChange('ancien-mdp', '1234567', '1234567'), 'err_short');
  assert.equal(A.validatePasswordChange('ancien-mdp', 'x'.repeat(201), 'x'.repeat(201)), 'err_long');
  assert.equal(A.validatePasswordChange('ancien-mdp', 'nouveau-mdp', 'autre-chose'), 'err_mismatch');
  assert.equal(A.validatePasswordChange('meme-mdp-1', 'meme-mdp-1', 'meme-mdp-1'), 'err_same');
  assert.equal(A.validatePasswordChange('ancien-mdp', 'nouveau-mdp', 'nouveau-mdp'), null);
  assert.equal(A.validatePasswordChange('ancien-mdp', '12345678', '12345678'), null);          // 8 = borne incluse
  assert.equal(A.validatePasswordChange('ancien-mdp', 'x'.repeat(200), 'x'.repeat(200)), null);  // 200 = borne incluse
  // espaces de bord ignorés (le serveur fait .strip() : un mot de passe d'espaces n'en est pas un)
  assert.equal(A.validatePasswordChange('ancien-mdp', '        ', '        '), 'err_empty');
  assert.equal(A.validatePasswordChange(null, undefined, null), 'err_empty');
});

test('deleteReady : mot de passe ET case cochée', () => {
  assert.equal(A.deleteReady('secret', true), true);
  assert.equal(A.deleteReady('secret', false), false);
  assert.equal(A.deleteReady('', true), false);
  assert.equal(A.deleteReady('   ', true), false);
  assert.equal(A.deleteReady('secret', 'true'), false);     // seule la valeur booléenne d'une case cochée compte
  assert.equal(A.deleteReady(null, null), false);
});

// ── Codes d'erreur → textes ──────────────────────────────────────────────────────────────────────
test('errorKey : le serveur ne choisit jamais le texte affiché', () => {
  assert.deepEqual(A.errorKey(401, {}), { key: 'account.err_session' });
  assert.deepEqual(A.errorKey(403, { code: 'WRONG_PASSWORD' }), { key: 'account.err_wrong' });
  assert.deepEqual(A.errorKey(403, { code: 'SUPERADMIN_PROTECTED' }), { key: 'account.delete_admin' });
  assert.deepEqual(A.errorKey(409, { code: 'LIMIT' }), { key: 'account.alert_limit' });
  assert.deepEqual(A.errorKey(400, { code: 'PASSWORD_TOO_SHORT' }), { key: 'account.err_short' });
  assert.deepEqual(A.errorKey(400, { code: 'PASSWORD_TOO_LONG' }), { key: 'account.err_long' });
  assert.deepEqual(A.errorKey(400, { code: 'PASSWORD_UNCHANGED' }), { key: 'account.err_same' });
  assert.deepEqual(A.errorKey(500, { error: 'Erreur base de données' }), { key: 'account.err_server' });
  assert.deepEqual(A.errorKey(0, null), { key: 'account.err_server' });
});

test('errorKey 429 : minutes arrondies au supérieur, jamais 0', () => {
  assert.deepEqual(A.errorKey(429, { retry_after: 61 }), { key: 'account.err_rate', vars: { min: 2 } });
  assert.deepEqual(A.errorKey(429, { retry_after: 3600 }), { key: 'account.err_rate', vars: { min: 60 } });
  assert.deepEqual(A.errorKey(429, { retry_after: 5 }), { key: 'account.err_rate', vars: { min: 1 } });
  assert.deepEqual(A.errorKey(429, {}), { key: 'account.err_rate', vars: { min: 1 } });
  assert.deepEqual(A.errorKey(429, null), { key: 'account.err_rate', vars: { min: 1 } });
});

test('conditions et statuts économiques : clés connues, inconnu → null (« condition manquante »)', () => {
  for (const [cond, key] of [['>', 'gt'], ['<', 'lt'], ['increase_pct', 'increase_pct'], ['decrease_pct', 'decrease_pct'],
    ['change_abs', 'change_abs'], ['change_pct', 'change_pct'], ['increase_abs', 'increase_abs'], ['decrease_abs', 'decrease_abs']]) {
    assert.equal(A.conditionKey(cond), 'account.eco_cond_' + key);
  }
  assert.equal(A.conditionKey(''), null);
  assert.equal(A.conditionKey(null), null);
  assert.equal(A.conditionKey('toString'), null);             // pas d'héritage d'Object.prototype
  assert.equal(A.conditionKey('__proto__'), null);
  for (const s of ['triggered', 'not_met', 'cooldown', 'no_value', 'no_reference', 'invalid']) {
    assert.equal(A.statusKey(s), 'account.eco_status_' + s);
  }
  assert.equal(A.statusKey('autre'), null);
  assert.equal(A.statusKey(undefined), null);
});

test('conditions économiques : mêmes conditions que le catalogue serveur', () => {
  const py = read('Flask/economic/alert_pipeline.py');
  const known = [...py.matchAll(/'(increase_pct|decrease_pct|change_abs|change_pct|increase_abs|decrease_abs)'/g)].map(m => m[1]);
  assert.ok(known.length >= 4, 'conditions repérées côté serveur');
  for (const c of new Set(known)) assert.ok(A.conditionKey(c), `condition « ${c} » du serveur sans traduction dans la page de compte`);
});

// ── Fichier d'export, dates, avertissements ──────────────────────────────────────────────────────
test('exportFileName : date du jour, extension .json', () => {
  assert.equal(A.exportFileName(new Date('2026-10-07T23:59:00Z')), 'geopol-export-2026-10-07.json');
  assert.match(A.exportFileName(), /^geopol-export-\d{4}-\d{2}-\d{2}\.json$/);
  assert.match(read('Flask/modules/auth/routes.py'), /geopol-export-/);     // même préfixe que l'en-tête serveur
});

test('formatDate / formatDateTime : valeur vide ou illisible sans exception', () => {
  assert.equal(A.formatDate(''), '');
  assert.equal(A.formatDate(null), '');
  assert.equal(A.formatDate('pas une date'), '');                 // illisible : rien, jamais un morceau de texte tronqué
  assert.equal(A.formatDate('2026-10-07 10:00:00.123456+00'), A.formatDate('2026-10-07 10:00:00.123456+00'));
  assert.match(A.formatDate('2026-10-07T10:00:00', 'fr'), /2026/);
  assert.equal(A.formatDateTime(undefined), '');
  assert.equal(A.formatDateTime('???'), '');
  assert.doesNotThrow(() => A.formatDate('2026-10-07', 'langue-inconnue-@@'));
});

test('warningNames : codes de service lisibles', () => {
  assert.equal(A.warningNames(['economic_alerts_not_deleted', 'redis_not_deleted']), 'economic alerts not deleted, redis not deleted');
  assert.equal(A.warningNames(null), '');
  assert.equal(A.warningNames([]), '');
});

// ── Échappement : tout ce qui vient d'un utilisateur ─────────────────────────────────────────────
test('describeAccountAlert : mot-clé, zone et libellé échappés', () => {
  const t = (key, fallback, vars) => A.format(fallback, vars);
  const d = A.describeAccountAlert({ type: 'keyword_rss', type_label: '<img src=x onerror=1>', params: { keyword: '<script>alert(1)</script>', min_articles: 3 } }, t);
  assert.ok(!/<script|<img/i.test(d.title + d.detail), 'aucune balise injectée');
  assert.match(d.detail, /&lt;script&gt;/);
  const z = A.describeAccountAlert({ type: 'zone_conflict', params: { zone: '"><b>', min_articles: 5 }, last_triggered: '2026-10-01' }, t);
  assert.ok(!/<b>/.test(z.detail));
  assert.match(z.detail, /Zone :/);
  assert.equal(z.last, null, 'déjà déclenchée : le dernier envoi est affiché avec sa date');
  assert.equal(d.last, 'Jamais déclenchée');
  assert.match(d.detail, /au moins 3 articles/);
  assert.doesNotThrow(() => A.describeAccountAlert({}, t));
  assert.doesNotThrow(() => A.describeAccountAlert(null, t));
});

test('escapeHtml : cinq caractères, null et nombres', () => {
  assert.equal(A.escapeHtml('<a href="x">\'&'), '&lt;a href=&quot;x&quot;&gt;&#39;&amp;');
  assert.equal(A.escapeHtml(null), '');
  assert.equal(A.escapeHtml(42), '42');
});

test('format : {variables} remplacées, inconnues laissées telles quelles', () => {
  assert.equal(A.format('{n} / {max}', { n: 2, max: 5 }), '2 / 5');
  assert.equal(A.format('{n} / {max}', { n: 2 }), '2 / {max}');
  assert.equal(A.format('{n}', { n: 0 }), '0');
});

test('le JS n\'écrit jamais une donnée utilisateur sans l\'échapper', () => {
  // chaque insertion HTML de valeur issue du serveur passe par escapeHtml (noms d'alertes/profils, mots-clés, zones, indicateurs)
  for (const field of ['a.name', 'p.name', 'a.indicator_id', 'a.threshold']) {
    const hits = JS.split('\n').filter(l => l.includes(field) && /innerHTML|'<div|<div class/.test(l));
    for (const l of hits) assert.ok(/escapeHtml\([^)]*\b/.test(l) && !new RegExp(`\\+\\s*${field.replace('.', '\\.')}\\s*\\+`).test(l), `non échappé : ${l.trim()}`);
  }
  assert.doesNotMatch(JS, /\+\s*a\.(name|type_label|params\.\w+)\s*\+/);
  assert.doesNotMatch(JS, /\.innerHTML\s*=\s*[^;]*\b(r\.body\.error|res\.body\.error)/);   // jamais le texte brut renvoyé par l'API
});

// ── Gabarit ↔ JS : chaque identifiant lu par le script existe dans la page ─────────────────────────
test('chaque id utilisé par account.js existe dans account.html', () => {
  const used = new Set([...JS.matchAll(/\$\('(acc-[\w-]+)'\)/g)].map(m => m[1]));
  for (const m of JS.matchAll(/(?:say|sayError|failed)\('(acc-[\w-]+)'/g)) used.add(m[1]);
  for (const m of JS.matchAll(/\['(acc-[\w-]+)'(?:, '(acc-[\w-]+)')*/g)) used.add(m[1]);
  assert.ok(used.size >= 30, `ids repérés : ${used.size}`);
  const ids = new Set([...TPL.matchAll(/\bid="(acc-[\w-]+)"/g)].map(m => m[1]));
  const missing = [...used].filter(id => !ids.has(id));
  assert.deepEqual(missing, [], 'ids du script absents du gabarit');
});

test('page de compte : un seul identifiant par élément, scripts versionnés', () => {
  const ids = [...TPL.matchAll(/\bid="([\w-]+)"/g)].map(m => m[1]);
  assert.deepEqual(ids.filter((id, i) => ids.indexOf(id) !== i), [], 'identifiants dupliqués');
  assert.match(TPL, /js\/account\.js'\) \}\}\?v=\w+/);
  assert.match(TPL, /js\/map_i18n\.js'\) \}\}\?v=\w+/);
  assert.match(TPL, /\.sr-only\s*\{/, 'la classe .sr-only utilisée par la page est définie');
  // le script ne s'initialise que sur cette page (les tests Node et les autres pages ne sont pas touchés)
  assert.match(JS, /getElementById\('account-page'\)/);
});

test('page de compte : champs de mot de passe correctement déclarés (gestionnaires de mots de passe, pas de remplissage automatique)', () => {
  assert.match(TPL, /id="acc-pw-current"[^>]*autocomplete="current-password"/);
  assert.match(TPL, /id="acc-pw-new"[^>]*autocomplete="new-password"/);
  assert.match(TPL, /id="acc-pw-confirm"[^>]*autocomplete="new-password"/);
  assert.match(TPL, /id="acc-del-submit"[^>]*\bdisabled\b/, 'suppression : bouton inactif tant que la case n\'est pas cochée');
});

test('page de compte : zones annoncées aux lecteurs d\'écran et titres reliés aux sections', () => {
  for (const id of ['acc-pw-msg', 'acc-prefs-msg', 'acc-alerts-msg', 'acc-profiles-msg', 'acc-export-msg']) {
    assert.match(TPL, new RegExp(`id="${id}"[^>]*aria-live="polite"`));
  }
  assert.match(TPL, /id="acc-del-msg"[^>]*role="alert"/);
  const labelled = [...TPL.matchAll(/aria-labelledby="([\w-]+)"/g)].map(m => m[1]);
  assert.ok(labelled.length >= 7);
  for (const id of labelled) assert.match(TPL, new RegExp(`id="${id}"`), `titre ${id} introuvable`);
});

// ── Dictionnaires : toutes les clés utilisées existent dans les 5 langues, avec le même jeu de variables ─────
function usedKeys() {
  const keys = new Set();
  for (const src of [JS, TPL]) {
    for (const m of src.matchAll(/(?:data-i18n(?:-placeholder|-title|-aria-label)?="|'|")((?:account|alerts|common)\.[a-z_]+)(?:"|')/g)) {
      if (!m[1].endsWith('_')) keys.add(m[1]);      // « account.eco_cond_ » est un préfixe de clé composée : les clés complètes sont ajoutées plus bas
    }
  }
  for (const m of JS.matchAll(/'account\.' \+ bad/g)) {      // clés composées : err_empty / err_short / err_long / err_mismatch / err_same
    ['err_empty', 'err_short', 'err_long', 'err_mismatch', 'err_same'].forEach(k => keys.add('account.' + k));
  }
  for (const s of ['triggered', 'not_met', 'cooldown', 'no_value', 'no_reference', 'invalid']) keys.add('account.eco_status_' + s);
  for (const c of ['gt', 'lt', 'increase_pct', 'decrease_pct', 'change_abs', 'change_pct', 'increase_abs', 'decrease_abs']) keys.add('account.eco_cond_' + c);
  return [...keys];
}

test('dictionnaires : toutes les clés de la page de compte existent dans les 5 langues', () => {
  const keys = usedKeys();
  assert.ok(keys.length >= 60, `clés repérées : ${keys.length}`);
  for (const lang of LANGS) {
    const missing = keys.filter(k => typeof lookup(dict[lang], k) !== 'string' || !lookup(dict[lang], k).trim());
    assert.deepEqual(missing, [], `${lang} : clés manquantes ou vides`);
  }
});

test('dictionnaires : les variables {n}, {max}, {min}, {d}, {what} sont conservées dans chaque traduction', () => {
  const vars = s => [...String(s).matchAll(/\{(\w+)\}/g)].map(m => m[1]).sort().join(',');
  for (const k of usedKeys().filter(k => k.startsWith('account.'))) {
    const ref = vars(lookup(dict.fr, k));
    for (const lang of LANGS.filter(l => l !== 'fr')) {
      assert.equal(vars(lookup(dict[lang], k)), ref, `${lang} ${k} : variables différentes du français`);
    }
  }
});

test('dictionnaires : les traductions ne sont pas des copies du français (hors sigles et mots communs)', () => {
  const identical = [];
  for (const k of usedKeys().filter(k => k.startsWith('account.'))) {
    const fr = lookup(dict.fr, k);
    for (const lang of ['en', 'es', 'ru', 'zh']) if (lookup(dict[lang], k) === fr && fr.length > 14) identical.push(`${lang}:${k}`);
  }
  assert.deepEqual(identical, []);
});

test('dictionnaires : le texte de suppression annonce bien ce qui est effacé, dans chaque langue', () => {
  for (const lang of LANGS) {
    const txt = lookup(dict[lang], 'account.delete_warning');
    assert.ok(txt.length > 60, `${lang} : avertissement de suppression trop court`);
  }
  // le message de mot de passe haché cite la méthode réellement utilisée (scrypt), jamais bcrypt
  for (const lang of LANGS) assert.doesNotMatch(lookup(dict[lang], 'account.security_text'), /bcrypt/i);
});

// ── Raccordement dans la plateforme ─────────────────────────────────────────────────────────────────────
test('menu du compte : lien MON COMPTE vers /account, MES ALERTES et DÉCONNEXION conservés', () => {
  assert.match(BASE, /href="\/account"[\s\S]{0,400}data-i18n="account\.menu_account"/);
  assert.match(BASE, /openAlertsModal\(\);toggleAuthMenu\(\)/);
  assert.match(BASE, /onclick="doLogout\(\)"/);
});

test('modale MES ALERTES : plus de français « en dur » dans les messages, clés partagées avec la page de compte', () => {
  const modal = BASE.slice(BASE.indexOf('// ── Alertes modal'), BASE.indexOf('MODAL CONTACT / DEMANDE RSS'));
  // messages d'erreur et libellés générés en JS : tous passent par _alertsT
  for (const hard of ['">Erreur de chargement</div>', "'Mot-clé : <strong>'", "'Dernier envoi : '", "'Saisissez un mot-clé.'; errEl", "'Choisissez un type d\\'alerte.'; errEl",
    "'● ON'", "'○ OFF'", "title=\"Supprimer\"", "'Aucune alerte configurée.</div>'"]) {
    assert.ok(!modal.includes(hard), `français en dur restant : ${hard}`);
  }
  assert.match(modal, /function _alertsErr\(status\)/);
  assert.match(modal, /status === 409/, 'limite d\'alertes actives : message affiché, plus d\'échec silencieux');
  assert.match(modal, /r\.status !== 404/, 'suppression : une alerte déjà supprimée n\'est pas une erreur');
  const used = new Set([...modal.matchAll(/_alertsT\('((?:account|alerts|common)\.[a-z_]+)'/g)].map(m => m[1]));
  for (const m of modal.matchAll(/\['(account\.[a-z_]+)'/g)) used.add(m[1]);
  for (const m of BASE.matchAll(/data-i18n(?:-placeholder)?="((?:account|alerts)\.[a-z_]+)"/g)) used.add(m[1]);
  assert.ok(used.size >= 25, `clés repérées : ${used.size}`);
  for (const lang of LANGS) {
    const missing = [...used].filter(k => typeof lookup(dict[lang], k) !== 'string');
    assert.deepEqual(missing, [], `${lang} : clés de la modale manquantes`);
  }
});

test('page de compte : l\'attribut hidden l\'emporte sur les display de la page (grille, champs)', () => {
  // `.acc-grid { display: grid }` annulait l'attribut hidden : un visiteur voyait les formulaires du compte, vides
  assert.match(TPL, /#account-page \[hidden\]\s*\{\s*display:\s*none\s*!important/);
});

test('fenêtre de connexion : la mention « Données non collectées » (fausse : cookies, journaux, mesure d\'audience) a disparu', () => {
  for (const lang of LANGS) {
    const txt = lookup(dict[lang], 'auth.free_notice');
    assert.ok(txt && txt.length > 8, `${lang} : mention absente`);
    assert.doesNotMatch(txt, /non collect|no data collected|sin recopilaci|не собира|不收集/i, `${lang} : promesse fausse conservée`);
  }
  assert.match(BASE, /href="\/privacy"[^>]*data-i18n="account\.privacy_link"/, 'lien vers la politique de confidentialité dans la fenêtre de connexion');
});

test('/privacy : en accord avec le code (scrypt, cookie de connexion, export et suppression depuis /account)', () => {
  const PRIV = read('templates/privacy.html');
  assert.doesNotMatch(PRIV, /bcrypt/i);
  assert.match(PRIV, /scrypt/);
  assert.doesNotMatch(PRIV, /anonymize_ip/);                                  // paramètre jamais configuré dans le code
  assert.doesNotMatch(PRIV, /Aucune donn&eacute;e personnelle n&rsquo;est collect&eacute;e/);
  assert.match(PRIV, /href="\/account"/);                                     // droits d'accès, de suppression, de portabilité
  assert.match(PRIV, /365&nbsp;jours/);                                       // cookie « se souvenir de moi » (Flask-Login, durée par défaut)
  assert.doesNotMatch(PRIV, /th&egrave;mes suivis/);                          // préférence qui n'existe pas
});

test('fenêtre de connexion / inscription : texte conforme au fonctionnement actuel (lot 5b), dans les 5 langues', () => {
  for (const lang of LANGS) {
    const a = dict[lang].auth;
    for (const k of ['intro_text', 'intro_account', 'intro_dev']) assert.ok(a[k] && a[k].length > 14, `${lang} auth.${k}`);
    assert.equal(a.intro_wip, undefined, `${lang} : l'ancienne ligne « tutoriels / version Pip » doit avoir disparu`);
    const all = Object.values(a).join(' ');
    assert.doesNotMatch(all, /\bPip\b|tutoriel|tutorial|tutorial|教程|руководств/i, `${lang} : promesse de tutoriels ou de version Pip`);
    // le dépôt est privé : aucune langue ne doit annoncer un projet « open source »
    assert.doesNotMatch(a.intro_text + a.intro_account + a.intro_dev, /open[- ]source|código abierto|открыт\w* код|开源/i, `${lang} : « open source » est faux`);
    assert.match(a.intro_account, /e-?mail|correo|почт|电子邮件/i, `${lang} : les alertes par e-mail sont citées`);
  }
  assert.doesNotMatch(BASE, /auth\.intro_wip/);
  assert.match(BASE, /data-i18n="auth\.intro_account"/);
  assert.doesNotMatch(BASE, /Tutoriels d'utilisation|Version Pip/);
});
