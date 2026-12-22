/**
 * signals_view.js — lecture honnête des événements Oracle et des signaux faibles (logique pure, sans DOM).
 *
 *   SignalsView.splitEvents(events)  → { news, radio }
 *   SignalsView.radioView(event)     → niveau, rapport, fréquence, stations, rayon de triangulation, zone (si soutenue)
 *   SignalsView.newsView(event)      → plausibilité (estimation de modèle), nombre d'articles
 *   SignalsView.trendOf(event)       → { h24, prev7d, state: 'new' | 'rising' | 'steady' | 'falling' } ou null
 *   SignalsView.eventAge(event)      → { n, unit } ou null
 *   SignalsView.signalView(signal)   → libellé, niveau, z, jour partiel, indice dérivé, méthode et limites
 *
 * Constats sur les relevés réels du 25-26/10/2026 (PROPOSITION_REFONTE_DASHBOARD_2026-10-25.md § 10) dont ces règles découlent :
 *  - 19 événements sur 20 sont des anomalies radio : on les sépare de l'actualité ;
 *  - la « confiance » d'un événement radio est une constante par niveau (0,80 / 0,65 / 0,50, × 1,1 si confirmé dans plusieurs
 *    régions, conservée au maximum) : elle n'est jamais exposée ; on montre le niveau et le rapport au niveau de base lus dans
 *    `signals`, qui reflètent le dernier relevé, alors que le libellé est figé à la création ;
 *  - la confiance d'un événement d'actualité est l'auto-évaluation d'un modèle de langage (0-1) : estimation, pas probabilité ;
 *  - la zone et le rayon d'une anomalie radio sont ceux que publie le module SDR (`_triangulate_from_stations` : région du point
 *    estimé, et rayon de confiance = dispersion des intersections) : affichés ensemble, tels quels, sans seuil ni correction du
 *    dashboard. Le rayon va de 1 000 à 8 000 km dans les relevés réels : le lecteur le voit à côté du nom de zone.
 * Une valeur absente reste absente (null), jamais 0.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.SignalsView = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  function num() {
    for (let i = 0; i < arguments.length; i++) {
      const v = arguments[i];
      if (v === null || v === undefined || v === '') continue;
      const n = typeof v === 'number' ? v : parseFloat(v);
      if (isFinite(n)) return n;
    }
    return null;
  }

  function familyOf(type) { return /^radio_surge_/.test(String(type || '')) ? 'radio' : 'news'; }

  function splitEvents(events) {
    const out = { news: [], radio: [] };
    (events || []).forEach(function (e) { out[familyOf(e && e.type)].push(e); });
    return out;
  }

  /** « clé:valeur » → objet (la valeur garde ses deux-points éventuels). */
  function parseSignals(list) {
    const out = {};
    (Array.isArray(list) ? list : []).forEach(function (s) {
      const i = String(s).indexOf(':');
      if (i > 0) out[String(s).slice(0, i)] = String(s).slice(i + 1);
    });
    return out;
  }

  function radioView(ev) {
    const s = parseSignals(ev && ev.signals);
    const confKm = num(s.triang_conf_km);
    const location = ev && ev.location && ev.location !== 'Global' ? ev.location : null;   // « Global » : le SDR n'a pas triangulé
    return {
      category: String((ev && ev.type) || '').replace('radio_surge_', ''),
      level: ['major', 'moderate', 'minor'].indexOf(s.level) >= 0 ? s.level : null,
      ratio: num(s.ratio),
      powerDb: num(String(s.power_delta || '').replace('dB', '')),
      freqKhz: num(String(s.freq || '').replace('kHz', '')),
      stations: num(s.n_stations),
      confKm: confKm,
      zone: location
    };
  }

  function newsView(ev) {
    return { plausibility: num(ev && ev.confidence), kind: 'llm', articleCount: num(ev && ev.article_count) };
  }

  /** 24 h comparées à la moyenne quotidienne des 7 jours précédents ; sans élément de comparaison : null. */
  function trendOf(ev) {
    const h24 = num(ev && ev.signals_24h), prev = num(ev && ev.signals_prev_7d);
    if (h24 === null || prev === null) return null;
    if (prev === 0) return h24 > 0 ? { h24: h24, prev7d: prev, state: 'new' } : null;
    const r = h24 / (prev / 7);
    return { h24: h24, prev7d: prev, state: r >= 2 ? 'rising' : r <= 0.5 ? 'falling' : 'steady' };
  }

  /** Âge lu dans age_days (calculé par le serveur : aucun fuseau à deviner). */
  function eventAge(ev) {
    const d = num(ev && ev.age_days);
    if (d === null || d < 0) return null;
    const min = Math.floor(d * 1440);
    if (min < 60) return { n: min, unit: 'min' };
    const h = Math.floor(min / 60);
    if (h < 48) return { n: h, unit: 'h' };
    return { n: Math.floor(h / 24), unit: 'd' };
  }

  function signalView(e) {
    e = e || {};
    const info = e.info || {}, quality = e.quality || {}, ref = e.reference || {};
    const limitsFr = info.limits_fr || {};
    return {
      metric: e.metric || null,
      label: info.label || e.metric || null,
      subject: e.subject || null,
      day: e.day || null,
      level: e.level || null,
      direction: e.direction || null,
      z: num(e.z),
      value: num(e.value),
      unit: info.unit || null,
      partial: !!quality.partial,
      derived: !!(quality.derived || info.derived),
      floored: !!ref.floored,
      median: num(ref.median),
      n: num(ref.n),
      method: info.method || null,
      limits: (info.limits || []).map(function (code) { return limitsFr[code]; }).filter(Boolean)
    };
  }

  return { familyOf: familyOf, splitEvents: splitEvents, parseSignals: parseSignals, radioView: radioView,
           newsView: newsView, trendOf: trendOf, eventAge: eventAge, signalView: signalView };
});
