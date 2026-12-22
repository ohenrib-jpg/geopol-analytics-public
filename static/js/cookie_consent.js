/**
 * Consentement aux cookies de mesure d'audience (Google Analytics 4) — GEOPOL Analytics.
 *
 * Avant (audit « compte », 7 octobre 2026) : Google Analytics se chargeait à l'ouverture de TOUTE page, sans demander
 * l'avis du visiteur, alors que son cookie `_ga` est un identifiant. Maintenant :
 *   - rien n'est chargé chez Google (ni script, ni cookie) tant que le visiteur n'a pas dit oui ;
 *   - le bandeau offre trois choix de même poids visuel : tout refuser, personnaliser, tout accepter (refuser est
 *     aussi simple qu'accepter) ; il ne bloque pas la navigation ;
 *   - le choix est gardé 6 mois (durée recommandée par la CNIL), puis redemandé ;
 *   - il se change à tout moment : tout élément `[data-cookie-settings]` rouvre le bandeau (à défaut, un petit lien fixe) ;
 *   - un refus (ou un retrait) supprime les cookies `_ga*` déjà déposés ;
 *   - les pages à jeton secret dans l'adresse (réinitialisation du mot de passe, confirmation d'adresse) ne chargent
 *     JAMAIS la mesure d'audience : l'adresse complète irait chez Google.
 *
 * Les fonctions pures (lecture / écriture du choix, durée, cookies à effacer) sont exportées et testées sous Node.
 * Le texte passe par `window.i18n` (5 langues), repli = le français d'origine.
 */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.GeopolConsent = api.public;
  if (root && root.document && !api.noAutoInit) api.init();
})(typeof window !== 'undefined' ? window : null, function (root) {
  'use strict';

  const ANALYTICS_ID = 'G-EWX1Y69HT7';
  const STORAGE_KEY = 'geopol_consent';
  const VERSION = 1;
  const MAX_AGE_DAYS = 182;                                   // ≈ 6 mois
  const DAY_MS = 86400000;
  const TOKEN_PATHS = ['/reset-password', '/confirm-email', '/verify-email'];

  // ── Fonctions pures ─────────────────────────────────────────────────────────

  /** État du choix mémorisé : { status: 'unset' | 'set' | 'expired', analytics: bool }. Toute valeur douteuse = « unset ». */
  function parseConsent(raw, now) {
    const t = typeof now === 'number' ? now : Date.now();
    let o;
    try { o = JSON.parse(raw); } catch (e) { return { status: 'unset', analytics: false }; }
    if (!o || typeof o !== 'object' || o.v !== VERSION || typeof o.analytics !== 'boolean'
        || typeof o.ts !== 'number' || !Number.isFinite(o.ts)) return { status: 'unset', analytics: false };
    if (o.ts > t + DAY_MS) return { status: 'unset', analytics: false };           // horloge fantaisiste : on redemande
    if (t - o.ts > MAX_AGE_DAYS * DAY_MS) return { status: 'expired', analytics: false };
    return { status: 'set', analytics: o.analytics };
  }

  function serializeConsent(analytics, now) {
    return JSON.stringify({ v: VERSION, analytics: analytics === true, ts: typeof now === 'number' ? now : Date.now() });
  }

  function isTokenPath(pathname) {
    const p = String(pathname || '').split('?')[0].replace(/\/+$/, '').toLowerCase();
    return TOKEN_PATHS.includes(p);
  }

  /** La mesure d'audience ne se charge que sur un « oui » explicite, valide, hors pages à jeton. */
  function canLoadAnalytics(consent, pathname) {
    return !!consent && consent.status === 'set' && consent.analytics === true && !isTokenPath(pathname);
  }

  /** Noms des cookies Google Analytics présents dans `document.cookie` (`_ga`, `_ga_XXXX`, `_gid`, `_gat…`). */
  function gaCookieNames(cookieString) {
    return String(cookieString || '').split(';').map(c => c.split('=')[0].trim())
      .filter(n => /^(_ga(_[A-Za-z0-9]+)?|_gid|_gat(_[A-Za-z0-9_]+)?)$/.test(n));
  }

  /** Chaînes `document.cookie = …` qui effacent un cookie sur l'hôte et chacun de ses domaines parents (GA pose `.exemple.fr`). */
  function expireCookieStrings(name, hostname) {
    const labels = String(hostname || '').split('.').filter(Boolean);
    const domains = [''];                                    // sans attribut domain : cookie de l'hôte exact
    if (labels.length > 1 && !/^\d+(\.\d+){3}$/.test(hostname)) {
      for (let i = 0; i <= labels.length - 2; i++) {
        const d = labels.slice(i).join('.');
        domains.push(d, '.' + d);
      }
    }
    return domains.map(d => `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/` + (d ? `; domain=${d}` : ''));
  }

  // ── Mémorisation (localStorage, puis cookie de repli) ─────────────────────────
  function readRaw() {
    try { const v = root.localStorage.getItem(STORAGE_KEY); if (v) return v; } catch (e) { /* navigation privée, stockage bloqué */ }
    const m = (root.document.cookie || '').match(new RegExp('(?:^|; )' + STORAGE_KEY + '=([^;]*)'));
    if (m) { try { return decodeURIComponent(m[1]); } catch (e) { return null; } }
    return null;
  }
  function writeRaw(raw) {
    try { root.localStorage.setItem(STORAGE_KEY, raw); } catch (e) { /* le cookie de repli suffit */ }
    const secure = root.location && root.location.protocol === 'https:' ? '; Secure' : '';
    root.document.cookie = `${STORAGE_KEY}=${encodeURIComponent(raw)}; max-age=${MAX_AGE_DAYS * 86400}; path=/; SameSite=Lax${secure}`;
  }

  // ── Google Analytics ────────────────────────────────────────────────────────
  let loaded = false;
  function loadAnalytics() {
    if (loaded) return;
    loaded = true;
    root['ga-disable-' + ANALYTICS_ID] = false;
    root.dataLayer = root.dataLayer || [];
    root.gtag = function () { root.dataLayer.push(arguments); };
    root.gtag('js', new Date());
    // Pas de signaux Google ni de personnalisation publicitaire : la mesure d'audience, rien d'autre
    root.gtag('config', ANALYTICS_ID, { allow_google_signals: false, allow_ad_personalization_signals: false });
    const s = root.document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id=' + ANALYTICS_ID;
    root.document.head.appendChild(s);
  }
  function purgeAnalytics() {
    root['ga-disable-' + ANALYTICS_ID] = true;               // coupe l'envoi dans la page en cours
    gaCookieNames(root.document.cookie).forEach(n =>
      expireCookieStrings(n, root.location.hostname).forEach(s => { root.document.cookie = s; }));
  }
  function apply(consent) {
    if (canLoadAnalytics(consent, root.location.pathname)) loadAnalytics(); else purgeAnalytics();
  }

  // ── Texte ───────────────────────────────────────────────────────────────────
  const FALLBACK = {
    title: 'Vos choix sur les cookies',
    text: "Ce site utilise des cookies strictement nécessaires à son fonctionnement (session, connexion, langue). Avec votre accord, il utilise aussi un cookie de mesure d'audience (Google Analytics) pour savoir, de façon agrégée, quelles pages et quelles régions du monde consultent GEOPOL Analytics. Aucune publicité, aucune revente de données.",
    accept: 'Tout accepter', refuse: 'Tout refuser', customize: 'Personnaliser',
    save: 'Enregistrer mes choix', back: 'Retour',
    necessary_title: 'Cookies strictement nécessaires',
    necessary_text: 'Session, connexion (« se souvenir de moi »), choix de langue et mémorisation de ces préférences. Toujours actifs.',
    analytics_title: "Mesure d'audience (Google Analytics)",
    analytics_text: "Cookie _ga, identifiant pseudonyme : pages vues, durée de visite, pays. Désactivé tant que vous n'avez pas accepté ; refusable à tout moment.",
    privacy: 'Politique de confidentialité', settings: 'Cookies', saved: 'Vos choix ont été enregistrés.',
  };
  function t(key) {
    try {
      if (root.i18n && root.i18n.ready && root.i18n.ready()) {
        const v = root.i18n.t('cookies.' + key);
        if (v && v !== 'cookies.' + key) return v;
      }
    } catch (e) { /* repli */ }
    return FALLBACK[key];
  }

  // ── Bandeau ─────────────────────────────────────────────────────────────────
  const doc = () => root.document;
  let panelOpen = false;

  function el(tag, attrs, children) {
    const n = doc().createElement(tag);
    Object.keys(attrs || {}).forEach(k => {
      if (k === 'text') n.textContent = attrs[k]; else if (k === 'style') n.style.cssText = attrs[k]; else n.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(c => n.appendChild(c));
    return n;
  }

  const BTN = 'font-family:inherit;font-size:12px;letter-spacing:.04em;padding:9px 16px;border-radius:6px;cursor:pointer;' +
    'background:rgba(100,240,200,.12);border:1px solid rgba(100,240,200,.55);color:#64f0c8;min-width:120px';

  function decide(analytics) {
    writeRaw(serializeConsent(analytics));
    apply(parseConsent(readRaw()));
    close();
    const live = doc().getElementById('cookie-consent-live');
    if (live) live.textContent = t('saved');
  }

  function removeBanner() {
    const b = doc().getElementById('cookie-banner');
    if (b) b.remove();
  }
  function close() {
    removeBanner();
    panelOpen = false;
  }

  function render(focusDialog) {
    removeBanner();
    const current = parseConsent(readRaw());
    const box = el('div', {
      id: 'cookie-banner', role: 'dialog', 'aria-modal': 'false', 'aria-labelledby': 'cookie-banner-title', 'aria-describedby': 'cookie-banner-text',
      tabindex: '-1',
      style: 'position:fixed;left:12px;right:12px;bottom:12px;max-width:780px;margin:0 auto;z-index:8050;background:rgba(10,20,18,.98);' +
        'border:1px solid rgba(100,240,200,.4);border-radius:10px;padding:16px 18px;box-shadow:0 12px 40px rgba(0,0,0,.6);' +
        "font-family:'IBM Plex Mono',monospace;font-size:12px;line-height:1.55;color:#cfd8d5;max-height:80vh;overflow-y:auto",
    });
    box.appendChild(el('div', { id: 'cookie-banner-title', text: t('title'), style: 'color:#64f0c8;letter-spacing:.1em;font-size:12px;margin-bottom:8px' }));

    if (!panelOpen) {
      const p = el('p', { id: 'cookie-banner-text', text: t('text'), style: 'margin:0 0 6px' });
      box.appendChild(p);
      box.appendChild(el('a', { href: '/privacy', text: t('privacy'), style: 'color:#64f0c8;font-size:11px' }));
      const row = el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap;margin-top:12px' });
      const refuse = el('button', { type: 'button', id: 'cookie-refuse', text: t('refuse'), style: BTN });
      const custom = el('button', { type: 'button', id: 'cookie-customize', text: t('customize'), style: BTN });
      const accept = el('button', { type: 'button', id: 'cookie-accept', text: t('accept'), style: BTN });
      refuse.addEventListener('click', () => decide(false));
      accept.addEventListener('click', () => decide(true));
      custom.addEventListener('click', () => { panelOpen = true; render(true); });
      [refuse, custom, accept].forEach(b => row.appendChild(b));
      box.appendChild(row);
    } else {
      box.appendChild(el('p', { id: 'cookie-banner-text', text: t('text'), style: 'margin:0 0 10px' }));
      const cat = (id, title, text, checked, disabled) => {
        const input = el('input', Object.assign({ type: 'checkbox', id, style: 'margin-top:3px;width:16px;height:16px;accent-color:#64f0c8;flex-shrink:0' },
          disabled ? { disabled: 'disabled' } : {}));
        input.checked = checked;
        return el('label', { for: id, style: 'display:flex;gap:10px;align-items:flex-start;margin:10px 0;cursor:' + (disabled ? 'default' : 'pointer') }, [
          input, el('span', {}, [el('strong', { text: title, style: 'color:#e6efec;display:block' }), el('span', { text, style: 'color:#9aa8a4;font-size:11px' })])]);
      };
      box.appendChild(cat('cookie-necessary', t('necessary_title'), t('necessary_text'), true, true));
      box.appendChild(cat('cookie-analytics', t('analytics_title'), t('analytics_text'), current.status === 'set' && current.analytics, false));
      const row = el('div', { style: 'display:flex;gap:10px;flex-wrap:wrap;margin-top:12px' });
      const back = el('button', { type: 'button', id: 'cookie-back', text: t('back'), style: BTN });
      const save = el('button', { type: 'button', id: 'cookie-save', text: t('save'), style: BTN });
      back.addEventListener('click', () => { panelOpen = false; render(true); });
      save.addEventListener('click', () => decide(doc().getElementById('cookie-analytics').checked));
      row.appendChild(back); row.appendChild(save);
      box.appendChild(row);
    }
    doc().body.appendChild(box);
    if (focusDialog) box.focus();
  }

  function open() {
    if (isTokenPath(root.location.pathname)) return;
    panelOpen = false;
    render(true);
  }

  function bindSettingsControls() {
    const nodes = doc().querySelectorAll('[data-cookie-settings]');
    nodes.forEach(n => {
      if (n.dataset.cookieBound) return;
      n.dataset.cookieBound = '1';
      n.addEventListener('click', ev => { ev.preventDefault(); open(); });
    });
    return nodes.length;
  }

  function ensureLiveRegion() {
    if (doc().getElementById('cookie-consent-live')) return;
    doc().body.appendChild(el('div', { id: 'cookie-consent-live', role: 'status', 'aria-live': 'polite',
      style: 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)' }));
  }

  function injectFallbackControl() {
    if (isTokenPath(root.location.pathname) || doc().querySelector('[data-cookie-settings]')) return;
    const a = el('a', { href: '#cookies', 'data-cookie-settings': '', 'data-cookie-injected': '', text: '🍪 ' + t('settings'),
      style: "position:fixed;left:10px;bottom:10px;z-index:150;font-family:'IBM Plex Mono',monospace;font-size:10px;color:rgba(255,255,255,.55);" +
        'background:rgba(10,20,18,.8);border:1px solid rgba(255,255,255,.15);border-radius:4px;padding:3px 7px;text-decoration:none' });
    doc().body.appendChild(a);
    bindSettingsControls();
  }

  function init() {
    const start = function () {
      const consent = parseConsent(readRaw());
      apply(consent);
      ensureLiveRegion();
      if (consent.status !== 'set' && !isTokenPath(root.location.pathname)) render(false);
      bindSettingsControls();
      injectFallbackControl();
      // La langue peut arriver après le premier rendu, ou changer : on redessine ce qui est ouvert
      doc().addEventListener('i18n:ready', function () {
        const ctl = doc().querySelector('[data-cookie-injected]');
        if (ctl) ctl.textContent = '🍪 ' + t('settings');
        if (doc().getElementById('cookie-banner')) render(false);
      });
    };
    if (doc().readyState === 'loading') doc().addEventListener('DOMContentLoaded', start); else start();
  }

  return {
    noAutoInit: typeof module === 'object' && !!module.exports && !root,
    init,
    public: { open, get: () => parseConsent(readRaw()), ANALYTICS_ID },
    ANALYTICS_ID, STORAGE_KEY, VERSION, MAX_AGE_DAYS, TOKEN_PATHS, FALLBACK,
    parseConsent, serializeConsent, isTokenPath, canLoadAnalytics, gaCookieNames, expireCookieStrings,
  };
});
