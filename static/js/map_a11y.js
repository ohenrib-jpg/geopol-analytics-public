/**
 * Accessibilité du panneau de couches de la carte (audit /map, A9).
 *
 * Avant : les cinq onglets étaient des <div onclick> (ni focus clavier, ni rôle, ni état lu par un lecteur d'écran),
 * les points d'état des couches ne se distinguaient que par la couleur (vert / orange / rouge, 5 px) et les animations
 * ignoraient la préférence système « réduire les animations ».
 *
 * Ce module est le seul endroit qui connaît la logique ; geopol_map.js l'appelle et le CSS de la page fait le reste.
 *
 *   MapA11y.nextTabIndex('ArrowRight', 4, 5)  → 0      (boucle ; null si la touche n'est pas une touche d'onglet)
 *   MapA11y.statusLabel('warn', tr)           → texte lu par un lecteur d'écran pour un point d'état
 *   MapA11y.reducedMotion(window)             → true si l'utilisateur demande moins de mouvement
 *   MapA11y.initTabs(document, onSelect)      → câble rôles ARIA + clavier sur .panel-tabs ; renvoie { select }
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.MapA11y = api;
})(typeof window !== 'undefined' ? window : null, function () {
  'use strict';

  const STATES = ['on', 'loading', 'warn', 'err'];

  /** Touche clavier → nouvel index d'onglet (motif « tabs » du guide ARIA : flèches, Début, Fin). */
  function nextTabIndex(key, current, count) {
    if (!(count > 0)) return null;
    switch (key) {
      case 'ArrowRight': case 'ArrowDown': return (current + 1) % count;
      case 'ArrowLeft':  case 'ArrowUp':   return (current - 1 + count) % count;
      case 'Home': return 0;
      case 'End':  return count - 1;
      default: return null;
    }
  }

  /** Texte alternatif d'un point d'état. `tr(key, fallback)` traduit ; un état vide = couche inactive. */
  function statusLabel(state, tr, tip) {
    const t = typeof tr === 'function' ? tr : (k, f) => f;
    if (tip) return String(tip);
    switch (state) {
      case 'on':      return t('map.st_on', 'Actif');
      case 'loading': return t('map.st_loading', 'Chargement…');
      case 'warn':    return t('map.st_warn', 'Aucune donnée ou données partielles');
      case 'err':     return t('map.st_err', 'Erreur de chargement');
      default:        return t('map.st_off', 'Inactif');
    }
  }

  function reducedMotion(win) {
    try {
      return !!(win && win.matchMedia && win.matchMedia('(prefers-reduced-motion: reduce)').matches);
    } catch (e) { return false; }
  }

  /**
   * Onglets : rôles ARIA, tabindex itinérant (un seul onglet dans l'ordre de tabulation), flèches/Début/Fin,
   * Entrée/Espace. Les onglets existent déjà dans le HTML (data-tab = id du panneau).
   */
  function initTabs(doc, onSelect) {
    const list = doc.querySelector('.panel-tabs');
    if (!list) return null;
    const tabs = Array.from(list.querySelectorAll('.panel-tab'));
    if (!tabs.length) return null;
    list.setAttribute('role', 'tablist');

    function paint(tabId) {
      tabs.forEach(tab => {
        const on = tab.getAttribute('data-tab') === tabId;
        tab.classList.toggle('active', on);
        tab.setAttribute('aria-selected', on ? 'true' : 'false');
        tab.setAttribute('tabindex', on ? '0' : '-1');
        const panel = doc.getElementById(tab.getAttribute('data-tab'));
        if (panel) panel.classList.toggle('active', on);
      });
    }

    tabs.forEach((tab, i) => {
      const id = tab.getAttribute('data-tab');
      const panel = doc.getElementById(id);
      if (!tab.id) tab.id = 'tabbtn-' + id.replace(/^tab-/, '');
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-controls', id);
      if (panel) {
        panel.setAttribute('role', 'tabpanel');
        panel.setAttribute('aria-labelledby', tab.id);
      }
      tab.addEventListener('keydown', ev => {
        if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); select(id, true); return; }
        const j = nextTabIndex(ev.key, i, tabs.length);
        if (j === null) return;
        ev.preventDefault();
        select(tabs[j].getAttribute('data-tab'), true);
      });
    });

    function select(tabId, focus) {
      paint(tabId);
      if (focus) {
        const tab = tabs.find(t => t.getAttribute('data-tab') === tabId);
        if (tab && tab.focus) tab.focus();
      }
      if (typeof onSelect === 'function') onSelect(tabId);
    }

    const current = tabs.find(t => t.classList.contains('active')) || tabs[0];
    paint(current.getAttribute('data-tab'));
    return { select: id => select(id, false), paint, tabs };
  }

  return { STATES, nextTabIndex, statusLabel, reducedMotion, initTabs };
});
