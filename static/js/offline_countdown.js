/**
 * Accueil : compte à rebours de la mise hors ligne du site (encart .hp-countdown de templates/index.html).
 *
 * Date confirmée par l'auteur le 15/12/2026 : 21/12/2026, heure non connue. Le gabarit porte la date une fois
 * (data-offline-day, début du jour, heure de Paris) ; le décompte va jusque-là, puis affiche « à tout moment » au lieu
 * d'une heure inventée. Libellé et unités : index.offline_* des dictionnaires (5 langues, repli = le français du
 * gabarit) ; la date est mise en forme par le navigateur (Intl, fuseau Europe/Paris). Horloge du visiteur.
 *
 * Les fonctions pures sont exportées et testées sous Node (static/js/tests/offline_countdown.test.js).
 */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.GeopolOfflineCountdown = api;
})(typeof window !== 'undefined' ? window : null, function (root) {
  'use strict';

  const NBSP = ' ';
  const UNIT_KEYS = { d: 'index.offline_d', h: 'index.offline_h', m: 'index.offline_m', s: 'index.offline_s' };
  const UNIT_FALLBACK = { d: 'j', h: 'h', m: 'min', s: 's' };

  // Date ISO avec fuseau → millisecondes ; illisible → null (la date écrite dans le gabarit reste seule)
  function parseTarget(iso) {
    if (typeof iso !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)$/.test(iso)) return null;
    const ms = Date.parse(iso);
    return Number.isFinite(ms) ? ms : null;
  }

  // Temps restant jusqu'à la cible : { state: 'rest', d, h, m, s } tant qu'il reste au moins une seconde entière,
  // sinon { state: 'now' } (échéance atteinte ou passée : plus de décompte)
  function remaining(targetMs, nowMs) {
    const left = Math.floor((targetMs - nowMs) / 1000);
    if (!(left > 0)) return { state: 'now' };
    return {
      state: 'rest',
      d: Math.floor(left / 86400),
      h: Math.floor((left % 86400) / 3600),
      m: Math.floor((left % 3600) / 60),
      s: left % 60,
    };
  }

  function pad(n) { return (n < 10 ? '0' : '') + n; }

  // « 5 j 03 h 04 min 09 s » ; les jours sont omis à zéro ; espace insécable entre nombre et unité
  function formatRemaining(r, units) {
    const u = Object.assign({}, UNIT_FALLBACK, units || {});
    const parts = [];
    if (r.d > 0) parts.push(r.d + NBSP + u.d);
    parts.push(pad(r.h) + NBSP + u.h, pad(r.m) + NBSP + u.m, pad(r.s) + NBSP + u.s);
    return parts.join(' ');
  }

  function init(doc) {
    const box = doc.querySelector('.hp-countdown');
    if (!box) return null;
    const target = parseTarget(box.getAttribute('data-offline-day'));
    if (target === null) return null;
    const dateEl = doc.getElementById('hp-cd-date');
    const restEl = doc.getElementById('hp-cd-rest');
    const timeEl = doc.getElementById('hp-cd-time');
    const nowEl = doc.getElementById('hp-cd-now');
    let timer = null;

    function tr(key, fallback) {
      const i = root && root.i18n;
      if (!i || !i.ready()) return fallback;
      const v = i.t(key);
      return v === key ? fallback : v;
    }
    function lang() {
      return (root && root.i18n && root.i18n.currentLang && root.i18n.currentLang()) || 'fr';
    }
    function renderDate() {
      try {
        dateEl.textContent = new Intl.DateTimeFormat(lang(), {
          day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Europe/Paris',
        }).format(target);
      } catch (e) { /* navigateur sans Intl : la date écrite en français reste */ }
    }
    function tick() {
      const r = remaining(target, Date.now());
      if (r.state === 'now') {
        restEl.hidden = true;
        nowEl.hidden = false;
        if (timer) { clearInterval(timer); timer = null; }
        return;
      }
      const units = {};
      Object.keys(UNIT_KEYS).forEach(k => { units[k] = tr(UNIT_KEYS[k], UNIT_FALLBACK[k]); });
      timeEl.textContent = formatRemaining(r, units);
      restEl.hidden = false;
      nowEl.hidden = true;
    }

    renderDate();
    tick();
    if (!restEl.hidden) timer = setInterval(tick, 1000);
    // Le dictionnaire peut arriver après le premier rendu, ou la langue changer
    doc.addEventListener('i18n:ready', () => { renderDate(); if (timer) tick(); });
    return { tick, stop: () => { if (timer) { clearInterval(timer); timer = null; } } };
  }

  if (typeof document !== 'undefined' && document.querySelector) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => init(document));
    else init(document);
  }

  return { UNIT_KEYS, UNIT_FALLBACK, parseTarget, remaining, formatRemaining, init };
});
