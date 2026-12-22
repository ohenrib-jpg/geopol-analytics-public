/**
 * Pages à lien secret reçu par e-mail : /reset-password (nouveau mot de passe) et /confirm-email (confirmation ou changement
 * d'adresse). Lot 4d (audit « compte », 7 octobre 2026).
 *
 *   - le jeton est lu dans l'adresse, puis RETIRÉ de la barre d'adresse (historique, copier-coller, capture d'écran) ;
 *   - la confirmation n'est jamais automatique : un clic humain est nécessaire (les logiciels de sécurité des messageries
 *     ouvrent les liens à la place du destinataire et consommeraient le lien) ;
 *   - aucun texte du serveur n'est affiché tel quel : les codes d'erreur sont traduits (5 langues) ;
 *   - le jeton ne part que dans le corps d'une requête POST vers /auth/… (jamais dans une adresse de requête).
 * Les fonctions pures sont exportées et testées sous Node.
 */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.GeopolAuthLinks = api;
})(typeof window !== 'undefined' ? window : null, function (root) {
  'use strict';

  // Mêmes bornes que le serveur (Flask/modules/auth/account_service.py) : un test vérifie qu'elles restent identiques
  const MIN_PASSWORD_LEN = 8;
  const MAX_PASSWORD_LEN = 200;
  const MAX_TOKEN_LEN = 1500;                                // idem tokens.MAX_TOKEN_LEN

  function format(text, vars) {
    return String(text).replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] !== undefined && vars[k] !== null ? vars[k] : m));
  }
  function tr(key, fallback, vars) {
    if (root && root.MapI18n) return root.MapI18n.tr(key, fallback, vars);
    return format(fallback, vars);
  }

  /** Jeton de l'adresse (`?token=…`), ou null s'il manque, est vide ou démesuré. */
  function readToken(search) {
    const m = /[?&]token=([^&#]*)/.exec(String(search || ''));
    if (!m) return null;
    let t;
    try { t = decodeURIComponent(m[1]); } catch (e) { return null; }
    t = t.trim();
    return t && t.length <= MAX_TOKEN_LEN ? t : null;
  }

  /** Adresse sans le paramètre `token` (pour `history.replaceState`). */
  function withoutToken(pathname, search) {
    const rest = String(search || '').replace(/^\?/, '').split('&').filter(p => p && !/^token=/.test(p));
    return String(pathname || '/') + (rest.length ? '?' + rest.join('&') : '');
  }

  /** Clé de texte (suffixe) d'une saisie de nouveau mot de passe incorrecte, ou null. Mêmes messages que la page de compte. */
  function validateNewPassword(next, confirm) {
    const n = String(next == null ? '' : next).trim();
    const k = String(confirm == null ? '' : confirm).trim();
    if (!n || !k) return 'err_empty';
    if (n.length < MIN_PASSWORD_LEN) return 'err_short';
    if (n.length > MAX_PASSWORD_LEN) return 'err_long';
    if (n !== k) return 'err_mismatch';
    return null;
  }

  /** Réponse d'erreur de /auth/reset-password et /auth/confirm-email → clé de traduction (jamais le texte du serveur). */
  function errorKey(status, body) {
    const code = body && body.code;
    if (code === 'TOKEN_INVALID') return 'authlinks.link_invalid';
    if (code === 'EMAIL_TAKEN') return 'authlinks.link_taken';
    if (code === 'PASSWORD_TOO_SHORT') return 'account.err_short';
    if (code === 'PASSWORD_TOO_LONG') return 'account.err_long';
    if (status === 429) return 'account.err_rate';
    return 'account.err_server';
  }

  const FALLBACK = {
    'authlinks.link_invalid': "Ce lien est invalide ou a expiré (1 heure pour la réinitialisation, 48 heures pour la confirmation, 24 heures pour un changement d'adresse ; chaque lien ne sert qu'une fois). Refaites la demande.",
    'authlinks.link_taken': "Cette adresse est utilisée entre-temps par un autre compte : le changement n'a pas eu lieu.",
    'authlinks.link_missing': "Aucun lien reconnu : ouvrez le lien reçu par e-mail en entier.",
    'account.err_short': 'Le nouveau mot de passe est trop court (8 caractères minimum).',
    'account.err_long': 'Le nouveau mot de passe est trop long (200 caractères maximum).',
    'account.err_rate': 'Trop de tentatives : réessayez dans {min} min.',
    'account.err_server': "Une erreur est survenue : rien n'a été modifié. Réessayez.",
    'account.err_empty': 'Remplissez tous les champs.',
    'account.err_mismatch': 'Les deux mots de passe ne correspondent pas.',
  };

  // ── Réseau et DOM ───────────────────────────────────────────────────────────
  async function post(url, body) {
    const res = await fetch(url, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) });
    let data = null;
    try { data = await res.json(); } catch (e) { /* corps vide */ }
    return { status: res.status, ok: res.ok, body: data || {} };
  }
  const lang = () => (root && root.MapI18n && root.MapI18n.lang()) || 'fr';
  const $ = id => document.getElementById(id);
  function say(kind, text) {
    const el = $(document.getElementById('reset-page') ? 'rst-msg' : 'cfm-msg');
    el.className = 'lnk-msg' + (kind ? ' ' + kind : '');
    el.textContent = text || '';
  }
  function sayKey(key, vars) {
    say('err', tr(key, FALLBACK[key] || '', vars));
  }

  function takeToken() {
    const token = readToken(root.location.search);
    // Le jeton quitte la barre d'adresse tout de suite (historique, partage d'écran) ; il reste en mémoire pour l'envoi
    try { root.history.replaceState(null, '', withoutToken(root.location.pathname, root.location.search)); } catch (e) { /* ancien navigateur */ }
    return token;
  }

  function initReset() {
    const token = takeToken();
    if (!token) { $('rst-form-box').hidden = true; return sayKey('authlinks.link_missing'); }
    $('rst-form').addEventListener('submit', async ev => {
      ev.preventDefault();
      const next = $('rst-new').value, confirm = $('rst-confirm').value;
      const bad = validateNewPassword(next, confirm);
      if (bad) return sayKey('account.' + bad);
      $('rst-submit').disabled = true;
      try {
        const r = await post('/auth/reset-password', { token, new_password: next.trim(), lang: lang() });
        if (r.ok) {
          $('rst-form-box').hidden = true;
          $('rst-after').hidden = false;
          say('ok', tr('authlinks.reset_done', '✓ Mot de passe modifié. Vous pouvez maintenant vous connecter.'));
          return;
        }
        sayKey(errorKey(r.status, r.body), { min: Math.max(1, Math.ceil(Number(r.body.retry_after) / 60) || 1) });
        if (r.body.code === 'TOKEN_INVALID') $('rst-form-box').hidden = true;     // inutile de réessayer avec un lien mort
      } catch (e) { sayKey('account.err_server'); } finally { $('rst-submit').disabled = false; }
    });
    $('rst-login').addEventListener('click', ev => {
      ev.preventDefault();
      if (typeof root.openAuthModal === 'function') root.openAuthModal('login'); else root.location.href = '/';
    });
  }

  function initConfirm() {
    const token = takeToken();
    if (!token) { $('cfm-box').hidden = true; return sayKey('authlinks.link_missing'); }
    $('cfm-btn').addEventListener('click', async () => {
      $('cfm-btn').disabled = true;
      say('', tr('authlinks.working', 'Un instant…'));
      try {
        const r = await post('/auth/confirm-email', { token, lang: lang() });
        if (r.ok) {
          $('cfm-box').hidden = true;
          $('cfm-after').hidden = false;
          const key = r.body.kind === 'changed' ? 'authlinks.confirm_changed' : 'authlinks.confirm_verified';
          const fb = r.body.kind === 'changed' ? "✓ L'adresse de votre compte est maintenant {email}." : '✓ Votre adresse {email} est confirmée.';
          say('ok', tr(key, fb, { email: r.body.email || '' }));
          return;
        }
        sayKey(errorKey(r.status, r.body));
        if (r.body.code === 'TOKEN_INVALID' || r.body.code === 'EMAIL_TAKEN') $('cfm-box').hidden = true;
        else $('cfm-btn').disabled = false;
      } catch (e) { sayKey('account.err_server'); $('cfm-btn').disabled = false; }
    });
  }

  if (typeof document !== 'undefined' && document.getElementById) {
    const start = () => { if ($('reset-page')) initReset(); else if ($('confirm-page')) initConfirm(); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  }

  return { MIN_PASSWORD_LEN, MAX_PASSWORD_LEN, MAX_TOKEN_LEN, readToken, withoutToken, validateNewPassword, errorKey, format };
});
