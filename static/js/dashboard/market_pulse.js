/**
 * market_pulse.js — logique pure du bandeau-pouls et de l'onglet Marchés du dashboard (sans DOM).
 *
 *   MarketPulse.pickMovers(items, { prev, gap })  → { top, worst, candidates, universe }
 *   MarketPulse.ageOf(iso, nowMs)                  → { n, unit: 'min' | 'h' | 'd' } ou null
 *   MarketPulse.polarityOf(score)                  → 'pos' | 'neup' | 'neun' | 'neg' | null
 *
 * Règles (REGLES_DU_PROJET.md « Vérité des données ») : une valeur absente reste absente. Un indice sans cours ou sans variation
 * n'entre pas dans le classement (jamais lu comme 0) ; un horodatage illisible ou situé dans le futur ne donne aucun âge.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.MarketPulse = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  // Univers du classement : les grands indices actions suivis par le système (EconomicConfig.DEFAULT_INTERNATIONAL_INDICES).
  // Les sous-indices chinois d'AKShare (secteurs, petites capitalisations) en sont exclus : plus nombreux et plus volatils,
  // ils domineraient les extrêmes du jour sans rien dire des marchés. Obligations, matières et devises n'y entrent pas non plus.
  const HEADLINE = ['^GSPC', '^DJI', '^IXIC', '^FCHI', '^GDAXI', '^FTSE', '^N225', '000001.SS', '^HSI'];
  const GAP_DEFAULT = 0.15;      // points de pourcentage : écart minimal pour qu'un indice en remplace un autre
  const STALE_HOURS = 36;

  function numOrNull() {
    for (let i = 0; i < arguments.length; i++) {
      const v = arguments[i];
      if (v === null || v === undefined || v === '') continue;
      const n = typeof v === 'number' ? v : parseFloat(v);
      if (isFinite(n)) return n;
    }
    return null;
  }

  /** Cours d'un indice tel que servi par /economic/api/markets/indices ; null si le cours ou la variation manque. */
  function quoteOf(item) {
    if (!item) return null;
    const price = numOrNull(item.current_price, item.value, item.price, item.last);
    const change = numOrNull(item.change_pct, item.change_percent);    // variation en % (jamais le champ `change`, absolu)
    if (price === null || price <= 0 || change === null) return null;  // un indice ne cote pas 0 : un 0 serait fabriqué
    return { symbol: item.symbol, name: item.name || item.symbol, region: item.region || '', price: price, change: change,
             cachedAt: item.cached_at || item.last_updated || null };
  }

  function byChangeDesc(a, b) { return b.change - a.change; }

  /**
   * Deux meilleurs et deux pires du jour parmi les grands indices cotés.
   * - jamais deux fois le même indice ; moins de quatre candidats : on montre ce qu'on a (haut d'abord) ;
   * - `prev` ({ top: [symboles], worst: [symboles] }) : un membre sortant n'est remplacé que si l'entrant le dépasse
   *   de plus de `gap` points, pour que le bandeau ne change pas à chaque rafraîchissement.
   */
  function pickMovers(items, opts) {
    opts = opts || {};
    const gap = opts.gap === undefined ? GAP_DEFAULT : opts.gap;
    const prev = opts.prev || { top: [], worst: [] };
    const cands = (items || []).filter(function (i) { return i && HEADLINE.indexOf(i.symbol) >= 0; })
      .map(quoteOf).filter(Boolean).sort(byChangeDesc);
    const n = cands.length;
    const topN = Math.min(2, Math.ceil(n / 2)), worstN = Math.min(2, n - topN);
    let top = cands.slice(0, topN), worst = worstN ? cands.slice(n - worstN).reverse() : [];

    function stabilise(group, prevSyms, other, better) {
      const inGroup = function (s) { return group.some(function (q) { return q.symbol === s; }); };
      const entering = group.filter(function (q) { return prevSyms.indexOf(q.symbol) < 0; }).sort(better);
      const leaving = prevSyms.map(function (s) { return cands.find(function (q) { return q.symbol === s; }); })
        .filter(function (q) { return q && !inGroup(q.symbol) && !other.some(function (o) { return o.symbol === q.symbol; }); })
        .sort(function (a, b) { return better(b, a); });
      const out = group.slice();
      entering.forEach(function (enter) {
        const stay = leaving.shift();
        if (stay && Math.abs(enter.change - stay.change) < gap) out[out.findIndex(function (q) { return q.symbol === enter.symbol; })] = stay;
      });
      return out;
    }
    if (prev.top.length || prev.worst.length) {
      const top2 = stabilise(top, prev.top, worst, byChangeDesc);
      const worst2 = stabilise(worst, prev.worst, top2, function (a, b) { return a.change - b.change; });
      top = top2.slice().sort(byChangeDesc);
      worst = worst2.slice().sort(function (a, b) { return a.change - b.change; });
    }
    return { top: top, worst: worst, candidates: n, universe: HEADLINE.length };
  }

  /** Âge d'un relevé. Un horodatage sans fuseau est lu comme UTC (heure du serveur) ; futur ou illisible : null. */
  function ageOf(iso, nowMs) {
    if (!iso) return null;
    const s = String(iso);
    const t = Date.parse(/(Z|[+-]\d\d:?\d\d)$/.test(s) ? s : s + 'Z');
    if (!isFinite(t)) return null;
    const ms = (nowMs === undefined ? Date.now() : nowMs) - t;
    if (ms < -5 * 60000) return null;
    const min = Math.max(0, Math.floor(ms / 60000));
    if (min < 60) return { n: min, unit: 'min' };
    const h = Math.floor(min / 60);
    if (h < 48) return { n: h, unit: 'h' };
    return { n: Math.floor(h / 24), unit: 'd' };
  }

  function isStale(age) {
    if (!age) return false;
    return age.unit === 'd' || (age.unit === 'h' && age.n > STALE_HOURS);
  }

  /** Polarité à quatre niveaux d'un score de sentiment ; absent : null (jamais « neutre »). Mêmes seuils que sentCat. */
  function polarityOf(score) {
    const s = numOrNull(score);
    if (s === null) return null;
    if (s >= 0.15) return 'pos';
    if (s >= 0.02) return 'neup';
    if (s > -0.15) return 'neun';
    return 'neg';
  }

  /**
   * Géométrie d'une mini-courbe (SVG) à partir de séances [{ c: clôture, partial }] : { path, coords, last, min, max, up }.
   * Une séance sans clôture numérique est écartée (jamais remplacée par 0) ; moins de deux séances : null. Série constante :
   * tracée à mi-hauteur, `up` null. `up` : true si la dernière clôture dépasse la première.
   */
  function sparkGeometry(points, w, h, pad) {
    pad = pad === undefined ? 2 : pad;
    const pts = (points || []).map(function (p) { return { c: numOrNull(p && p.c), partial: !!(p && p.partial) }; })
      .filter(function (p) { return p.c !== null; });
    if (pts.length < 2) return null;
    const closes = pts.map(function (p) { return p.c; });
    const min = Math.min.apply(null, closes), max = Math.max.apply(null, closes);
    const span = max - min, inner = h - 2 * pad;
    const coords = pts.map(function (p, i) {
      const x = pad + (w - 2 * pad) * i / (pts.length - 1);
      const y = span === 0 ? h / 2 : pad + inner * (1 - (p.c - min) / span);
      return [Math.round(x * 100) / 100, Math.round(y * 100) / 100];
    });
    const lastPt = pts[pts.length - 1];
    return {
      path: coords.map(function (c, i) { return (i ? 'L' : 'M') + c[0] + ',' + c[1]; }).join(' '),
      coords: coords,
      last: { x: coords[coords.length - 1][0], y: coords[coords.length - 1][1], partial: lastPt.partial },
      min: min, max: max,
      up: lastPt.c === pts[0].c ? null : lastPt.c > pts[0].c
    };
  }

  return { sparkGeometry: sparkGeometry, HEADLINE: HEADLINE, GAP_DEFAULT: GAP_DEFAULT, numOrNull: numOrNull, quoteOf: quoteOf, pickMovers: pickMovers,
           ageOf: ageOf, isStale: isStale, polarityOf: polarityOf };
});
