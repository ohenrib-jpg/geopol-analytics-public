/**
 * Statistiques descriptives des séries de sentiment (RSS et réseaux sociaux).
 *
 * Fonctions pures, sans DOM : réutilisées par les figures du dashboard
 * (sentiment_figure.js) et testées avec Node (static/js/tests/sentiment_stats.test.js).
 *
 * Données d'entrée : un effectif par jour et par classe de polarité
 *   { date, positive, neutral_positive, neutral_negative, negative }
 * (classes ordonnées de la plus négative à la plus positive ; « neutre+ » / « neutre− »
 * ne sont pas de vrais neutres : le classifieur range tout score dans l'une des quatre
 * classes selon son signe, voir Flask/sentiment_analyzer.py).
 *
 * Conventions
 *  - parts p_k = effectif_k / n ;
 *  - indice net S = p_positif − p_négatif, dans [−1 ; +1] ;
 *  - biais ambiant B = p_neutre+ − p_neutre− ;
 *  - incertitude : les quatre classes suivent une loi multinomiale (n articles supposés
 *    indépendants). Pour une différence de deux parts d'un même échantillon,
 *    Var(p_a − p_b) = [p_a + p_b − (p_a − p_b)²] / n ; intervalle à 95 % = ± 1,96 σ.
 *    L'hypothèse d'indépendance est optimiste (articles repris par plusieurs sources) :
 *    l'intervalle mesure l'erreur d'échantillonnage, pas le biais de sélection des sources.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.SentimentStats = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const Z95 = 1.959964;           // quantile 97,5 % de la loi normale
  const MIN_N_FOR_CI = 30;        // en dessous : pas d'intervalle (approximation normale douteuse)
  const CLASSES = ['negative', 'neutral_negative', 'neutral_positive', 'positive'];

  function num(v) { return Number.isFinite(+v) ? +v : 0; }

  /** Effectifs d'une ligne d'API → { neg, neun, neup, pos, n }. */
  function counts(row) {
    const neg = num(row.negative), neun = num(row.neutral_negative);
    const neup = num(row.neutral_positive), pos = num(row.positive);
    return { neg, neun, neup, pos, n: neg + neun + neup + pos };
  }

  function addCounts(a, b) {
    return { neg: a.neg + b.neg, neun: a.neun + b.neun, neup: a.neup + b.neup, pos: a.pos + b.pos, n: a.n + b.n };
  }

  /** Différence de deux parts d'un même échantillon multinomial, avec intervalle à 95 %. */
  function diffOfShares(ca, cb, n) {
    if (!n) return { value: NaN, lo: NaN, hi: NaN, se: NaN, reliable: false };
    const pa = ca / n, pb = cb / n, d = pa - pb;
    const variance = Math.max(0, (pa + pb - d * d) / n);
    const se = Math.sqrt(variance);
    const reliable = n >= MIN_N_FOR_CI;
    return {
      value: d,
      se,
      lo: reliable ? Math.max(-1, d - Z95 * se) : NaN,
      hi: reliable ? Math.min(1, d + Z95 * se) : NaN,
      reliable
    };
  }

  /** Parts, indice net, biais ambiant et entropie d'un jeu d'effectifs. */
  function summarize(c) {
    const n = c.n;
    if (!n) {
      return { n: 0, shares: { neg: NaN, neun: NaN, neup: NaN, pos: NaN }, net: diffOfShares(0, 0, 0), tilt: diffOfShares(0, 0, 0), entropy: NaN };
    }
    const shares = { neg: c.neg / n, neun: c.neun / n, neup: c.neup / n, pos: c.pos / n };
    let h = 0;
    Object.keys(shares).forEach(function (k) { if (shares[k] > 0) h -= shares[k] * Math.log2(shares[k]); });
    return {
      n: n,
      shares: shares,
      net: diffOfShares(c.pos, c.neg, n),
      tilt: diffOfShares(c.neup, c.neun, n),
      entropy: h / 2             // normalisée par log2(4) : 0 = tout dans une classe, 1 = uniforme
    };
  }

  /** Médiane d'un tableau de nombres. */
  function median(values) {
    const v = values.filter(Number.isFinite).slice().sort(function (a, b) { return a - b; });
    if (!v.length) return NaN;
    const m = Math.floor(v.length / 2);
    return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
  }

  /** Jour calendaire UTC « YYYY-MM-DD » d'une valeur de date de l'API (ISO ou RFC 822). */
  function dayKey(value) {
    const s = String(value || '');
    const iso = /^(\d{4}-\d{2}-\d{2})/.exec(s);
    if (iso) return iso[1];
    const d = new Date(s);
    return isNaN(d) ? '' : d.toISOString().slice(0, 10);
  }

  /**
   * Prépare une série journalière :
   *  - trie par date, ajoute effectifs, parts, indice net (+ IC95) et entropie ;
   *  - signale les jours à ne pas interpréter : `partial` (jour en cours ou volume
   *    < 40 % de la moyenne des 3 jours précédents) et `low` (effectif trop faible).
   * Les jours signalés restent dans la série (transparence) ; ils sont simplement
   * exclus des fenêtres glissantes.
   */
  function buildSeries(rows, opts) {
    opts = opts || {};
    const today = opts.today || new Date().toISOString().slice(0, 10);
    const days = (rows || []).map(function (r) {
      const c = counts(r);
      return { date: dayKey(r.date), counts: c, stats: summarize(c) };
    }).filter(function (d) { return d.date; })
      .sort(function (a, b) { return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; });

    const med = median(days.map(function (d) { return d.counts.n; }));
    const lowThreshold = Math.max(MIN_N_FOR_CI, 0.2 * (Number.isFinite(med) ? med : 0));

    days.forEach(function (d, i) {
      let partial = d.date >= today;
      if (!partial && i === days.length - 1 && i >= 3) {
        const prev = (days[i - 1].counts.n + days[i - 2].counts.n + days[i - 3].counts.n) / 3;
        partial = prev > 0 && d.counts.n < 0.4 * prev;
      }
      d.partial = partial;
      d.low = d.counts.n < lowThreshold;
      d.usable = !d.partial && !d.low;
    });
    return { days: days, medianN: med, lowThreshold: lowThreshold };
  }

  /**
   * Indice net et biais sur fenêtre glissante *retardée* de `window` jours, calculés sur les
   * effectifs cumulés (pooled) des jours exploitables — et non en moyennant des ratios, ce
   * qui donnerait le même poids à un jour de 50 articles et à un jour de 10 000.
   * Un point est produit pour chaque jour exploitable ayant au moins `minDays` jours dans la fenêtre.
   */
  function rollingNet(series, window, minDays) {
    window = window || 7;
    minDays = minDays || Math.min(3, window);
    return series.days.map(function (d, i) {
      if (!d.usable) return null;
      let acc = { neg: 0, neun: 0, neup: 0, pos: 0, n: 0 };
      let used = 0;
      for (let j = Math.max(0, i - window + 1); j <= i; j++) {
        if (series.days[j].usable) { acc = addCounts(acc, series.days[j].counts); used++; }
      }
      if (used < minDays) return null;
      const s = summarize(acc);
      return { days: used, n: acc.n, net: s.net, tilt: s.tilt };
    });
  }

  return {
    Z95: Z95,
    MIN_N_FOR_CI: MIN_N_FOR_CI,
    CLASSES: CLASSES,
    counts: counts,
    summarize: summarize,
    diffOfShares: diffOfShares,
    median: median,
    dayKey: dayKey,
    buildSeries: buildSeries,
    rollingNet: rollingNet
  };
});
