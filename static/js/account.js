/**
 * Page « Mon compte » (/account) : profil, mot de passe, notifications, alertes, profils de carte, export, suppression.
 *
 * Avant (audit alertes, 7 octobre 2026) : aucune page de compte ; une modale « MES ALERTES », pas de changement de mot de
 * passe, et la politique de confidentialité promettait une suppression « via l'interface » qui n'existait pas.
 *
 * Les fonctions pures (validation, codes d'erreur → textes, nom de fichier d'export…) sont exportées et testées sous Node ;
 * le reste lit et écrit le DOM de templates/account.html. Principes :
 *   - tout texte passe par MapI18n.tr (5 langues, repli = le français d'origine) ;
 *   - tout ce qui vient du serveur et de l'utilisateur (noms d'alertes, mots-clés, noms de profils) est ÉCHAPPÉ ;
 *   - chaque section se charge seule : un échec est dit, avec « Réessayer », jamais présenté comme « aucune donnée » ;
 *   - la suppression exige le mot de passe ET une case cochée ; le serveur revérifie tout.
 */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.GeopolAccount = api;
})(typeof window !== 'undefined' ? window : null, function (root) {
  'use strict';

  // Mêmes bornes que le serveur (Flask/modules/auth/account_service.py) : un test vérifie qu'elles restent identiques
  const MIN_PASSWORD_LEN = 8;
  const MAX_PASSWORD_LEN = 200;

  // ── Texte ───────────────────────────────────────────────────────────────
  function format(text, vars) {
    return String(text).replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] !== undefined && vars[k] !== null ? vars[k] : m));
  }
  function tr(key, fallback, vars) {
    if (root && root.MapI18n) return root.MapI18n.tr(key, fallback, vars);
    return format(fallback, vars);
  }
  function escapeHtml(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // ── Fonctions pures ─────────────────────────────────────────────────────

  /** Erreur de saisie du changement de mot de passe : suffixe de clé `account.err_…`, ou null si tout est correct. */
  function validatePasswordChange(current, next, confirm) {
    const c = String(current == null ? '' : current).trim();
    const n = String(next == null ? '' : next).trim();
    const k = String(confirm == null ? '' : confirm).trim();
    if (!c || !n || !k) return 'err_empty';
    if (n.length < MIN_PASSWORD_LEN) return 'err_short';
    if (n.length > MAX_PASSWORD_LEN) return 'err_long';
    if (n !== k) return 'err_mismatch';
    if (n === c) return 'err_same';
    return null;
  }

  /** Le bouton de suppression n'est actif qu'avec un mot de passe saisi ET la case cochée. */
  function deleteReady(password, acknowledged) {
    return String(password == null ? '' : password).trim().length > 0 && acknowledged === true;
  }

  const COND_KEYS = { '>': 'gt', '<': 'lt', increase_pct: 'increase_pct', decrease_pct: 'decrease_pct', change_abs: 'change_abs',
    change_pct: 'change_pct', increase_abs: 'increase_abs', decrease_abs: 'decrease_abs' };
  const STATUS_KEYS = ['triggered', 'not_met', 'cooldown', 'no_value', 'no_reference', 'invalid'];

  /** Clé de traduction d'une condition d'alerte économique, ou null si elle est inconnue (« condition manquante »). */
  function conditionKey(condition) {
    return Object.prototype.hasOwnProperty.call(COND_KEYS, condition) ? 'account.eco_cond_' + COND_KEYS[condition] : null;
  }
  function statusKey(status) {
    return STATUS_KEYS.includes(status) ? 'account.eco_status_' + status : null;
  }

  /**
   * Texte (clé + variables) d'une réponse d'erreur du serveur, jamais le français brut renvoyé par l'API :
   * 401 → session ; 429 → trop d'essais (minutes) ; 403 mot de passe / super-admin ; 409 limite ; sinon erreur générique.
   */
  function errorKey(status, body) {
    const code = body && body.code;
    if (status === 401) return { key: 'account.err_session' };
    if (status === 429) return { key: 'account.err_rate', vars: { min: Math.max(1, Math.ceil(Number(body && body.retry_after) / 60) || 1) } };
    if (status === 403 && code === 'WRONG_PASSWORD') return { key: 'account.err_wrong' };
    if (status === 403 && code === 'SUPERADMIN_PROTECTED') return { key: 'account.delete_admin' };
    if (status === 409 && code === 'LIMIT') return { key: 'account.alert_limit' };
    if (status === 400 && code === 'PASSWORD_TOO_SHORT') return { key: 'account.err_short' };
    if (status === 400 && code === 'PASSWORD_TOO_LONG') return { key: 'account.err_long' };
    if (status === 400 && code === 'PASSWORD_UNCHANGED') return { key: 'account.err_same' };
    if (status === 400 && code === 'EMAIL_INVALID') return { key: 'account.err_email_invalid' };
    if (status === 400 && code === 'EMAIL_SAME') return { key: 'account.err_email_same' };
    if (status === 400 && code === 'PASSWORD_REQUIRED') return { key: 'account.err_email_empty' };
    return { key: 'account.err_server' };
  }

  function exportFileName(now) {
    const d = now instanceof Date ? now : new Date();
    return 'geopol-export-' + d.toISOString().slice(0, 10) + '.json';
  }

  /** Date lisible dans la langue de la page ; vide si la valeur n'est pas une date. */
  function formatDate(value, lang) {
    if (!value) return '';
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) { const m = /^\d{4}-\d{2}-\d{2}/.exec(String(value)); return m ? m[0] : ''; }   // format PostgreSQL non reconnu par le navigateur : la date seule
    try { return d.toLocaleDateString(lang || 'fr', { year: 'numeric', month: 'long', day: 'numeric' }); } catch (e) { return d.toISOString().slice(0, 10); }
  }
  function formatDateTime(value, lang) {
    if (!value) return '';
    const d = new Date(value);
    if (Number.isNaN(d.getTime())) { const m = /^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}/.exec(String(value)); return m ? m[0] : ''; }
    try { return d.toLocaleString(lang || 'fr'); } catch (e) { return d.toISOString(); }
  }

  /** Alerte de mots-clés / zone : libellé, détail (échappés) et dernier envoi. `t` = fonction de traduction. */
  function describeAccountAlert(a, t) {
    const T = t || tr;
    const params = (a && a.params) || {};
    const isZone = a && a.type === 'zone_conflict';
    return {
      title: escapeHtml(a && (a.type_label || a.type)),
      detail: escapeHtml(T(isZone ? 'alerts.zone_label' : 'alerts.keyword_label', isZone ? 'Zone :' : 'Mot-clé :')) + ' <strong>'
        + escapeHtml(isZone ? params.zone : params.keyword) + '</strong> — '
        + escapeHtml(T('account.alert_threshold', 'Seuil : au moins {n} articles en 24 h', { n: params.min_articles })),
      last: a && a.last_triggered ? null : T('alerts.never_triggered', 'Jamais déclenchée'),
    };
  }

  function warningNames(list) {
    return Array.isArray(list) ? list.map(w => String(w).replace(/_/g, ' ')).join(', ') : '';
  }

  // ── Réseau ──────────────────────────────────────────────────────────────
  async function call(method, url, body) {
    const opts = { method, credentials: 'same-origin', headers: { Accept: 'application/json' } };
    if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
    const res = await fetch(url, opts);
    let data = null;
    try { data = await res.json(); } catch (e) { /* corps vide ou non JSON */ }
    return { status: res.status, ok: res.ok, body: data || {} };
  }

  // ── DOM ─────────────────────────────────────────────────────────────────
  const $ = id => document.getElementById(id);

  function say(id, kind, text) {
    const el = $(id);
    if (!el) return;
    el.className = 'acc-msg' + (kind ? ' ' + kind : '');
    el.textContent = text || '';
  }
  function sayError(id, res) {
    const e = errorKey(res.status, res.body);
    say(id, 'err', tr(e.key, FALLBACKS[e.key] || '', e.vars));
  }
  const FALLBACKS = {
    'account.err_session': 'Votre session a expiré : reconnectez-vous.',
    'account.err_rate': 'Trop de tentatives : réessayez dans {min} min.',
    'account.err_wrong': 'Mot de passe incorrect.',
    'account.delete_admin': "Le compte administrateur ne peut pas être supprimé depuis l'interface.",
    'account.alert_limit': 'Limite atteinte : désactivez ou supprimez une alerte pour en réactiver ou en créer une autre.',
    'account.err_short': 'Le nouveau mot de passe est trop court (8 caractères minimum).',
    'account.err_long': 'Le nouveau mot de passe est trop long (200 caractères maximum).',
    'account.err_same': "Le nouveau mot de passe doit être différent de l'actuel.",
    'account.err_email_invalid': 'Adresse e-mail invalide.',
    'account.err_email_same': "C'est déjà l'adresse de votre compte.",
    'account.err_email_empty': 'Saisissez la nouvelle adresse et votre mot de passe.',
    'account.err_server': "Une erreur est survenue : rien n'a été modifié. Réessayez.",
  };

  const state = { user: null, alerts: null, maxAlerts: 5, eco: null, profiles: null };   // null = pas encore chargé (ou échec)

  function retryButton() {
    return ' <button type="button" class="acc-mini" style="color:var(--accent)">' + escapeHtml(tr('account.retry', 'Réessayer')) + '</button>';
  }
  function failed(boxId, retry) {
    const box = $(boxId);
    if (!box) return;
    box.innerHTML = '<div class="acc-msg err" role="alert">' + escapeHtml(tr('account.load_error', 'Chargement impossible.')) + retryButton() + '</div>';
    const b = box.querySelector('button');
    if (b) b.addEventListener('click', retry);
  }

  function renderProfile() {
    const u = state.user || {};
    $('acc-email').textContent = u.email || '—';
    $('acc-created').textContent = formatDate(u.created_at, MapLang()) || '—';
    $('acc-role').textContent = u.is_superadmin ? tr('account.role_admin', 'Administrateur') : tr('account.role_user', 'Compte standard');
    const ok = !!u.email_verified;
    $('acc-verified').textContent = ok ? tr('account.email_verified', '✓ confirmée') : tr('account.email_unverified', '⚠ non confirmée');
    $('acc-verified').style.color = ok ? 'var(--safe, #64f0c8)' : 'var(--warn, #f0a500)';
    $('acc-verify-box').hidden = ok;
    $('acc-notify-unverified').hidden = ok;
    $('acc-delete-form').hidden = !!u.is_superadmin;
    $('acc-delete-warning').textContent = u.is_superadmin
      ? tr('account.delete_admin', FALLBACKS['account.delete_admin'])
      : tr('account.delete_warning', 'Action définitive.');
  }
  function MapLang() { return (root && root.MapI18n && root.MapI18n.lang()) || 'fr'; }

  async function loadPrefs() {
    try {
      const r = await call('GET', '/auth/alerts/mail-prefs');
      if (!r.ok) throw new Error(r.status);
      $('acc-sub-alerts').checked = !!r.body.prefs.sub_alerts;
      $('acc-sub-weekly').checked = !!r.body.prefs.sub_weekly;
      say('acc-prefs-msg', '', '');
    } catch (e) { say('acc-prefs-msg', 'err', tr('account.load_error', 'Chargement impossible.')); }
  }

  async function savePrefs(ev) {
    const box = ev.target;
    const before = !box.checked;
    const res = await call('PATCH', '/auth/alerts/mail-prefs', { sub_alerts: $('acc-sub-alerts').checked, sub_weekly: $('acc-sub-weekly').checked });
    if (res.ok) { say('acc-prefs-msg', 'ok', tr('alerts.prefs_saved', '✓ Préférences enregistrées')); return; }
    box.checked = before;                                      // rien n'a été enregistré : la case revient à son état réel
    sayError('acc-prefs-msg', res);
  }

  function alertRow(a) {
    const d = describeAccountAlert(a);
    const color = a.is_active ? '#64f0c8' : '#7a8a86';
    const last = a.last_triggered
      ? escapeHtml(tr('alerts.last_triggered', 'Dernier envoi :')) + ' ' + escapeHtml(formatDate(a.last_triggered, MapLang()))
      : escapeHtml(d.last);
    return '<div class="acc-item" role="listitem"><div style="min-width:0"><div class="t">' + d.title + '</div><div class="d">' + d.detail
      + '</div><div class="m">' + last + '</div></div><div class="acc-btns">'
      + '<button type="button" class="acc-mini" style="color:' + color + '" data-act="toggle" data-id="' + Number(a.id) + '" aria-pressed="' + !!a.is_active + '" title="'
      + escapeHtml(tr(a.is_active ? 'alerts.deactivate' : 'alerts.activate', a.is_active ? 'Désactiver' : 'Activer')) + '">'
      + escapeHtml(tr(a.is_active ? 'account.alert_on' : 'account.alert_off', a.is_active ? '● ACTIVE' : '○ INACTIVE')) + '</button>'
      + '<button type="button" class="acc-mini" style="color:#ff5f63" data-act="delete" data-id="' + Number(a.id) + '" title="'
      + escapeHtml(tr('common.delete', 'Supprimer')) + '" aria-label="' + escapeHtml(tr('common.delete', 'Supprimer')) + '">✕</button></div></div>';
  }

  function renderAlerts() {
    if (!state.alerts) return;
    const box = $('acc-alerts-list');
    const active = state.alerts.filter(a => a.is_active).length;
    $('acc-alerts-count').textContent = tr('account.alerts_count', '{n} / {max} alertes actives', { n: active, max: state.maxAlerts });
    box.innerHTML = state.alerts.length ? state.alerts.map(alertRow).join('')
      : '<div class="acc-hint">' + escapeHtml(tr('alerts.none', 'Aucune alerte configurée.')) + '</div>';
  }

  async function loadAlerts() {
    try {
      const r = await call('GET', '/auth/alerts');
      if (!r.ok) throw new Error(r.status);
      state.alerts = r.body.alerts || [];
      state.maxAlerts = r.body.max || 5;
      renderAlerts();
    } catch (e) { failed('acc-alerts-list', loadAlerts); }
  }

  async function onAlertAction(ev) {
    const btn = ev.target.closest('button[data-act]');
    if (!btn) return;
    const id = Number(btn.dataset.id);
    if (btn.dataset.act === 'delete') {
      if (!confirm(tr('alerts.delete_confirm', 'Supprimer cette alerte ?'))) return;
      const r = await call('DELETE', '/auth/alerts/' + id);
      if (r.ok || r.status === 404) { say('acc-alerts-msg', 'ok', tr('account.alert_deleted', 'Alerte supprimée.')); return loadAlerts(); }
      return sayError('acc-alerts-msg', r);
    }
    const r = await call('PATCH', '/auth/alerts/' + id + '/toggle');
    if (r.ok) { say('acc-alerts-msg', '', ''); return loadAlerts(); }
    sayError('acc-alerts-msg', r);
  }

  function onAlertTypeChange() {
    const type = $('acc-alert-type').value;
    const isZone = type === 'zone_conflict';
    $('acc-alert-value-row').hidden = !type;
    $('acc-alert-min-row').hidden = !type;
    if (!type) return;
    $('acc-alert-value').placeholder = tr(isZone ? 'alerts.zone_placeholder' : 'alerts.keyword_placeholder',
      isZone ? 'Zone (ex : Gaza, Sahel, Taïwan…)' : 'Mot-clé (ex : Ukraine, sanctions…)');
    $('acc-alert-value-label').textContent = $('acc-alert-value').placeholder;
    $('acc-alert-min').value = isZone ? 5 : 3;
  }

  async function onAlertSubmit(ev) {
    ev.preventDefault();
    const type = $('acc-alert-type').value;
    const value = $('acc-alert-value').value.trim();
    if (!type) return say('acc-alerts-msg', 'err', tr('alerts.err_type', "Choisissez un type d'alerte."));
    if (!value) return say('acc-alerts-msg', 'err', tr(type === 'zone_conflict' ? 'alerts.err_zone' : 'alerts.err_keyword',
      type === 'zone_conflict' ? 'Saisissez une zone géographique.' : 'Saisissez un mot-clé.'));
    const min = Math.max(1, Math.min(999, parseInt($('acc-alert-min').value, 10) || 1));
    const params = { min_articles: min };
    params[type === 'zone_conflict' ? 'zone' : 'keyword'] = value;
    const r = await call('POST', '/auth/alerts', { type, params });
    if (!r.ok) return sayError('acc-alerts-msg', r.status === 409 ? { status: 409, body: { code: 'LIMIT' } } : r);
    $('acc-alert-value').value = '';
    say('acc-alerts-msg', 'ok', tr('alerts.prefs_saved', '✓ Préférences enregistrées'));
    loadAlerts();
  }

  function renderEconomic() {
    const box = $('acc-eco-list');
    const list = state.eco;
    if (!list) return;
    box.innerHTML = list.length ? list.map(a => {
      const ck = conditionKey(a.condition);
      const sk = statusKey(a.last_status);
      const cond = ck ? tr(ck, a.condition) : tr('account.eco_missing_condition', '⚠ condition manquante :');
      const status = a.last_status
        ? (sk ? tr(sk, a.last_status) : a.last_status)
        : tr('account.eco_never', 'pas encore vérifiée');
      const checked = a.last_checked_at ? ' · ' + tr('account.eco_checked', 'Vérifiée le {d}', { d: formatDateTime(a.last_checked_at, MapLang()) }) : '';
      const color = a.active ? '#64f0c8' : '#7a8a86';
      return '<div class="acc-item" role="listitem"><div style="min-width:0"><div class="t">' + escapeHtml(a.name) + '</div><div class="d">'
        + escapeHtml(a.indicator_id) + ' — ' + escapeHtml(cond) + ' ' + escapeHtml(a.threshold) + (a.threshold_type === 'percentage' ? ' %' : '')
        + '</div><div class="m">' + escapeHtml(status) + escapeHtml(checked) + '</div></div><span style="font-size:10px;color:' + color + '">'
        + escapeHtml(tr(a.active ? 'account.alert_on' : 'account.alert_off', a.active ? '● ACTIVE' : '○ INACTIVE')) + '</span></div>';
    }).join('') : '<div class="acc-hint">' + escapeHtml(tr('alerts.eco_none', 'Aucune alerte économique.')) + '</div>';
    $('acc-eco-link').textContent = tr(list.length ? 'alerts.eco_manage' : 'alerts.eco_create',
      list.length ? 'Gérer dans le module Économique →' : 'Créer une alerte économique →');
  }

  async function loadEconomic() {
    try {
      const r = await call('GET', '/economic/api/alerts?mine=1');
      if (!r.ok) throw new Error(r.status);
      state.eco = r.body.data || [];
      renderEconomic();
    } catch (e) { failed('acc-eco-list', loadEconomic); }
  }

  function renderProfiles() {
    const list = state.profiles;
    if (!list) return;
    $('acc-profiles-list').innerHTML = list.length ? list.map(p =>
      '<div class="acc-item" role="listitem"><div><div class="t">' + escapeHtml(p.name) + '</div><div class="m">'
      + escapeHtml(tr('account.profile_layers', '{n} couches', { n: (p.layers || []).length })) + '</div></div>'
      + '<button type="button" class="acc-mini" style="color:#ff5f63" data-id="' + Number(p.id) + '" title="' + escapeHtml(tr('common.delete', 'Supprimer'))
      + '" aria-label="' + escapeHtml(tr('common.delete', 'Supprimer')) + '">✕</button></div>').join('')
      : '<div class="acc-hint">' + escapeHtml(tr('account.profiles_none', 'Aucun profil enregistré.')) + '</div>';
  }

  async function loadProfiles() {
    try {
      const r = await call('GET', '/auth/map-profiles');
      if (!r.ok) throw new Error(r.status);
      state.profiles = r.body.profiles || [];
      renderProfiles();
    } catch (e) { failed('acc-profiles-list', loadProfiles); }
  }

  async function onProfileAction(ev) {
    const btn = ev.target.closest('button[data-id]');
    if (!btn) return;
    if (!confirm(tr('account.profile_delete_confirm', 'Supprimer ce profil de carte ?'))) return;
    const r = await call('DELETE', '/auth/map-profiles/' + Number(btn.dataset.id));
    if (r.ok || r.status === 404) { say('acc-profiles-msg', '', ''); return loadProfiles(); }
    sayError('acc-profiles-msg', r);
  }

  async function onPasswordSubmit(ev) {
    ev.preventDefault();
    const current = $('acc-pw-current').value, next = $('acc-pw-new').value, confirmPw = $('acc-pw-confirm').value;
    const bad = validatePasswordChange(current, next, confirmPw);
    if (bad) return say('acc-pw-msg', 'err', tr('account.' + bad, FALLBACKS['account.' + bad] || ''));
    $('acc-pw-submit').disabled = true;
    try {
      const r = await call('POST', '/auth/password', { current_password: current.trim(), new_password: next.trim(), lang: MapLang() });
      if (r.ok) {
        ['acc-pw-current', 'acc-pw-new', 'acc-pw-confirm'].forEach(id => { $(id).value = ''; });
        return say('acc-pw-msg', 'ok', tr('account.password_ok', '✓ Mot de passe modifié.'));
      }
      sayError('acc-pw-msg', r);
    } catch (e) { say('acc-pw-msg', 'err', tr('account.err_server', FALLBACKS['account.err_server'])); }
    finally { $('acc-pw-submit').disabled = false; }
  }

  async function onResendVerification() {
    const btn = $('acc-verify-resend');
    btn.disabled = true;
    try {
      const r = await call('POST', '/auth/verify/resend', { lang: MapLang() });
      if (!r.ok) return sayError('acc-verify-msg', r);
      say('acc-verify-msg', 'ok', r.body.already ? tr('account.verify_already', 'Votre adresse est déjà confirmée.')
        : tr('account.verify_sent', 'Message envoyé : regardez votre boîte de réception (et les courriers indésirables).'));
    } catch (e) { say('acc-verify-msg', 'err', tr('account.err_server', FALLBACKS['account.err_server'])); }
    finally { btn.disabled = false; }
  }

  async function onEmailChange(ev) {
    ev.preventDefault();
    const email = $('acc-email-new').value.trim(), pw = $('acc-email-pw').value;
    if (!email || !pw.trim()) return say('acc-email-msg', 'err', tr('account.err_email_empty', FALLBACKS['account.err_email_empty']));
    $('acc-email-submit').disabled = true;
    try {
      const r = await call('POST', '/auth/email', { new_email: email, password: pw.trim(), lang: MapLang() });
      if (!r.ok) return sayError('acc-email-msg', r);
      $('acc-email-pw').value = ''; $('acc-email-new').value = '';
      say('acc-email-msg', 'ok', tr('account.email_change_sent', "Si l'adresse est disponible, un message de confirmation vient de lui être envoyé. L'adresse du compte ne change qu'après avoir ouvert ce lien."));
    } catch (e) { say('acc-email-msg', 'err', tr('account.err_server', FALLBACKS['account.err_server'])); }
    finally { $('acc-email-submit').disabled = false; }
  }

  async function onLogoutAll() {
    const btn = $('acc-logout-all');
    btn.disabled = true;
    try {
      const r = await call('POST', '/auth/logout-all');
      if (!r.ok) return sayError('acc-logout-all-msg', r);
      say('acc-logout-all-msg', 'ok', tr('account.logout_all_done', '✓ Tous vos autres appareils sont déconnectés.'));
    } catch (e) { say('acc-logout-all-msg', 'err', tr('account.err_server', FALLBACKS['account.err_server'])); }
    finally { btn.disabled = false; }
  }

  async function onExport() {
    const btn = $('acc-export');
    btn.disabled = true;
    say('acc-export-msg', '', tr('account.export_busy', 'Préparation du fichier…'));
    try {
      const res = await fetch('/auth/export', { credentials: 'same-origin' });
      const text = await res.text();
      if (!res.ok) {
        let body = {};
        try { body = JSON.parse(text); } catch (e) { /* non JSON */ }
        return sayError('acc-export-msg', { status: res.status, body });
      }
      const data = JSON.parse(text);
      const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
      const a = document.createElement('a');
      a.href = url; a.download = exportFileName(new Date());
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      if (data.warnings && data.warnings.length) {
        say('acc-export-msg', 'warn', tr('account.export_warning', 'Une partie des données n\'a pas pu être lue ({what}) : l\'export est incomplet.', { what: warningNames(data.warnings) }));
      } else say('acc-export-msg', 'ok', tr('account.export_done', '✓ Fichier téléchargé.'));
    } catch (e) { say('acc-export-msg', 'err', tr('account.err_server', FALLBACKS['account.err_server'])); }
    finally { btn.disabled = false; }
  }

  function refreshDeleteButton() {
    $('acc-del-submit').disabled = !deleteReady($('acc-del-password').value, $('acc-del-ack').checked);
  }

  async function onDelete(ev) {
    ev.preventDefault();
    if (!deleteReady($('acc-del-password').value, $('acc-del-ack').checked)) return;
    $('acc-del-submit').disabled = true;
    try {
      const r = await call('DELETE', '/auth/account', { password: $('acc-del-password').value });
      if (!r.ok) { sayError('acc-del-msg', r); return refreshDeleteButton(); }
      const warn = r.body.warnings && r.body.warnings.length;
      say('acc-del-msg', warn ? 'warn' : 'ok', tr('account.delete_done', "Votre compte a été supprimé. Vous allez être redirigé vers l'accueil.")
        + (warn ? ' ' + tr('account.delete_warnings', 'Suppression terminée, mais certaines données annexes n\'ont pas pu être effacées ({what}) : écrivez à l\'administrateur pour qu\'il les supprime.', { what: warningNames(r.body.warnings) }) : ''));
      $('acc-delete-form').querySelectorAll('input,button').forEach(el => { el.disabled = true; });
      setTimeout(() => { location.href = '/'; }, warn ? 9000 : 3500);
    } catch (e) { say('acc-del-msg', 'err', tr('account.err_server', FALLBACKS['account.err_server'])); refreshDeleteButton(); }
  }

  function showVisitor() {
    $('acc-loading').hidden = true;
    $('acc-content').hidden = true;
    $('acc-visitor').hidden = false;
    const open = () => { if (typeof root.openAuthModal === 'function') root.openAuthModal('login', tr('account.visitor_title', 'Connectez-vous pour accéder à votre compte')); };
    $('acc-visitor-login').addEventListener('click', open);
    open();
  }

  async function init() {
    let me;
    try { me = await call('GET', '/auth/me'); } catch (e) { me = null; }
    if (!me || !me.ok || !me.body.authenticated) return showVisitor();
    state.user = me.body.user;
    $('acc-loading').hidden = true;
    $('acc-content').hidden = false;
    renderProfile();

    $('acc-password-form').addEventListener('submit', onPasswordSubmit);
    $('acc-sub-alerts').addEventListener('change', savePrefs);
    $('acc-sub-weekly').addEventListener('change', savePrefs);
    $('acc-alerts-list').addEventListener('click', onAlertAction);
    $('acc-alert-type').addEventListener('change', onAlertTypeChange);
    $('acc-alert-form').addEventListener('submit', onAlertSubmit);
    $('acc-profiles-list').addEventListener('click', onProfileAction);
    $('acc-export').addEventListener('click', onExport);
    $('acc-verify-resend').addEventListener('click', onResendVerification);
    $('acc-email-form').addEventListener('submit', onEmailChange);
    $('acc-logout-all').addEventListener('click', onLogoutAll);
    $('acc-del-password').addEventListener('input', refreshDeleteButton);
    $('acc-del-ack').addEventListener('change', refreshDeleteButton);
    $('acc-delete-form').addEventListener('submit', onDelete);
    $('acc-logout').addEventListener('click', () => {
      if (typeof root.doLogout === 'function') return root.doLogout();
      call('POST', '/auth/logout').then(() => { location.href = '/'; });
    });

    loadPrefs(); loadAlerts(); loadEconomic(); loadProfiles();
    // Le dictionnaire peut arriver après le premier rendu, ou la langue changer : on redessine ce que le JS a généré
    document.addEventListener('i18n:ready', () => {
      renderProfile(); renderAlerts(); renderEconomic(); renderProfiles(); onAlertTypeChange();
    });
  }

  if (typeof document !== 'undefined' && document.getElementById && document.getElementById('account-page')) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
  }

  return { MIN_PASSWORD_LEN, MAX_PASSWORD_LEN, validatePasswordChange, deleteReady, conditionKey, statusKey, errorKey, exportFileName,
    formatDate, formatDateTime, describeAccountAlert, warningNames, escapeHtml, format, init };
});
