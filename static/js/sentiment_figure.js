/**
 * Figure d'étude du sentiment — évolution de la polarité (RSS, réseaux sociaux).
 *
 * Trois panneaux alignés sur le même axe des jours (pas de double axe) :
 *   A · composition de la polarité : barres divergentes centrées sur 0
 *       (Positif + Neutre+ au-dessus, Neutre− + Négatif en dessous), en parts (%) ou effectifs ;
 *   B · indice net S = P − N (ou biais ambiant, ou entropie), points du jour, moyenne glissante
 *       sur effectifs cumulés et intervalle de confiance à 95 % ;
 *   C · volume quotidien — de quoi juger de la représentativité de chaque jour.
 * Les jours partiels ou à faible effectif restent affichés en transparence et sont exclus des
 * moyennes glissantes. Un survol (souris ou flèches) donne toutes les valeurs d'un jour.
 *
 * La figure sert aussi de référence pour des travaux : vue Tableau (mêmes données), export CSV
 * avec métadonnées, export PNG « planche » sur fond clair (titre, source, méthode, date).
 *
 * Dépendances : Chart.js 4, SentimentStats (sentiment_stats.js).
 *
 *   const fig = SentimentFigure.mount(el, { id, rows, meta, t, ... });
 *   fig.update({ rows, meta });  fig.destroy();
 *   SentimentFigure.openModal({ ...mêmes options });   // figure plein format, fond clair
 */
(function (global) {
  'use strict';

  const SS = global.SentimentStats;

  // ── Palette ────────────────────────────────────────────────────────────────
  // Échelle divergente bleu (positif) ↔ rouge (négatif), deux intensités par bord, validée avec
  // le validateur dataviz (bords en rampe ordinale : L monotone, ΔL ≥ 0,06, extrémité claire ≥ 2:1).
  // Les « Neutre ± » sont les intensités faibles de chaque bord : la couleur suit la polarité.
  const THEMES = {
    dark: {
      surface: '#08111a', ink: '#e8f4f0', ink2: '#a9bdb7', muted: '#7d948d',
      grid: 'rgba(255,255,255,0.07)', axis: 'rgba(255,255,255,0.30)', weekend: 'rgba(255,255,255,0.035)',
      neg: '#e66767', neun: '#a84a4b', neup: '#1c5cab', pos: '#3987e5',
      volume: '#7d948d', band: 'rgba(232,244,240,0.24)', crosshair: 'rgba(232,244,240,0.45)'
    },
    light: {
      surface: '#fcfcfb', ink: '#0b0b0b', ink2: '#52514e', muted: '#898781',
      grid: '#e1e0d9', axis: '#898781', weekend: 'rgba(11,11,11,0.035)',
      neg: '#e34948', neun: '#f0a09e', neup: '#86b6ef', pos: '#2a78d6',
      volume: '#898781', band: 'rgba(11,11,11,0.16)', crosshair: 'rgba(11,11,11,0.40)'
    }
  };
  const FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif';

  const SIZES = {
    compact: { a: 140, b: 104, c: 70, d: 112, axisW: 50, rightPad: 112, font: 10.5 },
    full:    { a: 300, b: 190, c: 112, d: 190, axisW: 58, rightPad: 134, font: 12 }
  };

  const CLASS_ORDER = ['pos', 'neup', 'neun', 'neg'];                // ordre de la légende
  const KEYS = { pos: 'positive', neup: 'neutral_positive', neun: 'neutral_negative', neg: 'negative' };

  // ── Utilitaires ────────────────────────────────────────────────────────────
  function tFallback(t) {
    return t || function (key, fallback, vars) {
      let s = fallback;
      if (vars) Object.keys(vars).forEach(function (k) { s = s.split('{' + k + '}').join(vars[k]); });
      return s;
    };
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function lang() {
    try { return (localStorage.getItem('geopol_lang') || document.documentElement.lang || 'fr').slice(0, 2); }
    catch (e) { return 'fr'; }
  }
  const LOCALES = { fr: 'fr-FR', en: 'en-GB', es: 'es-ES', ru: 'ru-RU', zh: 'zh-CN' };
  function locale() { return LOCALES[lang()] || 'fr-FR'; }

  function fmtInt(v) { return Number.isFinite(v) ? Math.round(v).toLocaleString(locale()) : '—'; }
  function fmtCompact(v) {
    if (!Number.isFinite(v)) return '';
    const a = Math.abs(v);
    if (a >= 1e6) return (v / 1e6).toLocaleString(locale(), { maximumFractionDigits: 1 }) + ' M';
    if (a >= 1e4) return Math.round(v / 1e3).toLocaleString(locale()) + ' k';
    if (a >= 1e3) return (v / 1e3).toLocaleString(locale(), { maximumFractionDigits: 1 }) + ' k';
    return String(Math.round(v));
  }
  // Points de pourcentage signés (« −21,3 »)
  function fmtPts(v, digits) {
    if (!Number.isFinite(v)) return '—';
    const d = digits == null ? 1 : digits;
    const s = (v * 100).toLocaleString(locale(), { minimumFractionDigits: d, maximumFractionDigits: d });
    return (v > 0 ? '+' : '') + s.replace('-', '−');
  }
  function fmtPct(v, digits) {
    if (!Number.isFinite(v)) return '—';
    const d = digits == null ? 1 : digits;
    return (v * 100).toLocaleString(locale(), { minimumFractionDigits: d, maximumFractionDigits: d }) + ' %';
  }
  function fmtShortDate(iso) { return iso.slice(8, 10) + '/' + iso.slice(5, 7); }
  function fmtLongDate(iso) {
    const d = new Date(iso + 'T12:00:00Z');
    return d.toLocaleDateString(locale(), { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC' });
  }
  function isWeekend(iso) { const w = new Date(iso + 'T12:00:00Z').getUTCDay(); return w === 0 || w === 6; }
  function withAlpha(hex, a) {
    if (hex.charAt(0) !== '#') return hex;
    const n = parseInt(hex.slice(1), 16);
    return 'rgba(' + (n >> 16 & 255) + ',' + (n >> 8 & 255) + ',' + (n & 255) + ',' + a + ')';
  }
  function niceCeil(v) {
    if (!(v > 0)) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    const m = v / p;
    return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p;
  }
  // Graduations « rondes » alignées sur 0 : pas parmi 1·2·4·5 × 10^k, le plus petit qui tient dans la hauteur
  function niceAxis(lo, hi, hPx, font) {
    if (!(hi > lo)) hi = lo + 1;
    const maxN = Math.max(2, Math.floor(hPx / (font * 2.2)) + 1);
    const span = hi - lo, mant = [1, 2, 4, 5];
    const clean = function (v) { return Math.round(v * 1e9) / 1e9; };
    for (let e = Math.floor(Math.log10(span / maxN)) - 1; e < Math.floor(Math.log10(span)) + 2; e++) {
      for (let k = 0; k < mant.length; k++) {
        const step = mant[k] * Math.pow(10, e);
        const min = clean(Math.floor(lo / step + 1e-9) * step), max = clean(Math.ceil(hi / step - 1e-9) * step);
        if (Math.round((max - min) / step) + 1 <= maxN) {
          const ticks = [];
          for (let v = min; v <= max + step * 1e-6; v += step) ticks.push(clean(v));
          return { min: min, max: max, step: step, ticks: ticks };
        }
      }
    }
    return { min: lo, max: hi, step: span, ticks: [lo, hi] };
  }
  // Candidats de titre d'axe, du plus complet au plus court (retire la parenthèse d'unité en dernier recours)
  function titleCandidates(text) {
    const short = String(text).replace(/\s*\([^)]*\)\s*/g, ' ').trim();
    return short && short !== text ? [text, short] : [text];
  }
  function store(key, value) {
    try { if (value === undefined) return localStorage.getItem('sf_' + key); localStorage.setItem('sf_' + key, value); }
    catch (e) { /* stockage indisponible */ }
    return null;
  }

  // ── Calcul des séries affichées ────────────────────────────────────────────
  function compute(rows, opts) {
    const series = SS.buildSeries(rows, { today: new Date().toISOString().slice(0, 10) });
    const roll = SS.rollingNet(series, opts.window, Math.min(3, opts.window));
    const total = series.days.reduce(function (a, d) { return a + d.counts.n; }, 0);
    series.days.forEach(function (d, i) {
      d.roll = roll[i];
      // Variation de S depuis la veille : seulement entre deux jours interprétables (un jour partiel ou à faible effectif la fausserait)
      const prev = i > 0 ? series.days[i - 1] : null;
      d.delta = prev && prev.usable && d.usable ? d.stats.net.value - prev.stats.net.value : NaN;
    });
    return { series: series, days: series.days, total: total };
  }

  // ── Plugins Chart.js ───────────────────────────────────────────────────────
  function weekendPlugin(state) {
    return {
      id: 'sfWeekend',
      beforeDatasetsDraw: function (chart) {
        const x = chart.scales.x, a = chart.chartArea, ctx = chart.ctx;
        ctx.save();
        ctx.fillStyle = state.theme.weekend;
        state.data.days.forEach(function (d, i) {
          if (!isWeekend(d.date)) return;
          const left = x.getPixelForValue(i - 0.5), right = x.getPixelForValue(i + 0.5);
          ctx.fillRect(left, a.top, right - left, a.bottom - a.top);
        });
        ctx.restore();
      }
    };
  }

  function crosshairPlugin(state) {
    return {
      id: 'sfCrosshair',
      afterDatasetsDraw: function (chart) {
        if (state.hover == null) return;
        const px = chart.scales.x.getPixelForValue(state.hover), a = chart.chartArea, ctx = chart.ctx;
        ctx.save();
        ctx.strokeStyle = state.theme.crosshair; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(px, a.top); ctx.lineTo(px, a.bottom); ctx.stroke();
        ctx.restore();
      }
    };
  }

  // Étiquettes directes à droite du dernier jour exploitable
  function endLabelsPlugin(state, kind) {
    return {
      id: 'sfEndLabels',
      afterDatasetsDraw: function (chart) {
        const days = state.data.days;
        if (state.size.rightPad < 60) return;
        let last = -1;
        for (let i = days.length - 1; i >= 0; i--) { if (days[i].usable) { last = i; break; } }
        if (last < 0) return;
        const ctx = chart.ctx, a = chart.chartArea, t = state.theme, size = state.size;
        ctx.save();
        ctx.font = size.font + 'px ' + FONT;
        ctx.textBaseline = 'middle';
        ctx.fillStyle = t.ink2;
        const x0 = a.right + 8;
        if (kind === 'composition') {
          const names = { pos: state.t('analyses.sf_c_pos', 'Positif'), neup: state.t('analyses.sf_c_neup', 'Neutre +'),
                          neun: state.t('analyses.sf_c_neun', 'Neutre −'), neg: state.t('analyses.sf_c_neg', 'Négatif') };
          chart.data.datasets.forEach(function (ds, di) {
            const bar = chart.getDatasetMeta(di).data[last];
            if (!bar || !Number.isFinite(bar.y) || !Number.isFinite(bar.base)) return;
            if (Math.abs(bar.base - bar.y) < size.font + 2) return;       // segment trop fin : la légende suffit
            ctx.fillStyle = t.ink2;
            ctx.fillText(names[ds._cls], x0, (bar.y + bar.base) / 2);
          });
        } else if (kind === 'metric' && state.metric !== 'entropy') {
          const pt = chart.getDatasetMeta(chart.data.datasets.findIndex(function (d) { return d._role === 'roll'; })).data[last];
          const r = days[last].roll;
          if (pt && r && Number.isFinite(pt.y)) {
            const m = state.metric === 'tilt' ? r.tilt : r.net;
            ctx.fillStyle = t.ink;
            ctx.font = '600 ' + size.font + 'px ' + FONT;
            ctx.fillText(fmtPts(m.value, 1), x0, pt.y - (size.font > 11 ? 7 : 5));
            if (m.reliable) {
              ctx.fillStyle = t.ink2; ctx.font = (size.font - 1) + 'px ' + FONT;
              ctx.fillText('[' + fmtPts(m.lo, 1) + ' ; ' + fmtPts(m.hi, 1) + ']', x0, pt.y + (size.font > 11 ? 8 : 6));
            }
          }
        } else if (kind === 'volume') {
          // Annonce du jour partiel au-dessus de sa barre
          const lastDay = days[days.length - 1];
          if (lastDay && lastDay.partial) {
            const bar = chart.getDatasetMeta(0).data[days.length - 1];
            if (bar) {
              ctx.textAlign = 'right'; ctx.fillStyle = t.muted;
              ctx.fillText(state.t('analyses.sf_partial', 'jour partiel'), Math.min(bar.x + 14, a.right), Math.max(a.top + size.font, bar.y - 8));
            }
          }
        }
        ctx.restore();
      }
    };
  }

  // ── Configuration des trois graphiques ─────────────────────────────────────
  function baseOptions(state, showX) {
    const t = state.theme, size = state.size;
    return {
      responsive: true, maintainAspectRatio: false, animation: false,
      devicePixelRatio: state.dpr,
      layout: { padding: { right: size.rightPad, top: 4 } },
      interaction: { mode: 'nearest', intersect: false },
      events: [],                                       // survol géré par la figure (crosshair commun)
      plugins: { legend: { display: false }, tooltip: { enabled: false } },
      scales: {
        x: {
          stacked: true, offset: true,                  // jour i = bande [i − ½ ; i + ½] pour tous les panneaux (barres et lignes alignées)
          grid: { display: false }, border: { color: t.axis },
          ticks: {
            display: showX, color: t.ink2, font: { family: FONT, size: size.font }, maxRotation: 0, autoSkip: false,
            callback: function (v, i) { return isLabelled(state, i) ? fmtShortDate(state.data.days[i].date) : ''; }
          }
        }
      }
    };
  }

  // Peu de jours : des barres plus larges ; beaucoup de jours : fines (le trait reste « mince » en densité)
  function barMax(state) {
    const n = state.data.days.length;
    return n <= 12 ? (state.full ? 48 : 38) : (state.full ? 26 : 20);
  }

  // Un jour sur `xStep`, en partant du dernier (le plus récent est toujours étiqueté)
  function isLabelled(state, i) {
    const n = state.data.days.length;
    return i >= 0 && i < n && (n - 1 - i) % state.xStep === 0;
  }

  // Axe des ordonnées : graduations rondes calculées (alignées sur 0), titre tracé par yTitlePlugin
  function yAxis(state, lo, hi, hPx, fmt, extra) {
    const t = state.theme, size = state.size, ax = niceAxis(lo, hi, hPx, size.font);
    return Object.assign({
      min: ax.min, max: ax.max, _ticks: ax.ticks,
      grid: { color: function (c) { return c.tick && c.tick.value === 0 ? t.axis : t.grid; }, lineWidth: 1 },
      border: { display: false },
      afterBuildTicks: function (scale) { scale.ticks = ax.ticks.map(function (v) { return { value: v }; }); },
      ticks: { color: t.ink2, font: { family: FONT, size: size.font }, padding: 4, callback: fmt },
      afterFit: function (scale) { scale.width = size.axisW; }
    }, extra || {});
  }

  function yTitlePlugin(state, text) {
    const cands = titleCandidates(text);
    return {
      id: 'sfYTitle',
      afterDraw: function (chart) {
        const a = chart.chartArea, ctx = chart.ctx, maxW = a.bottom - a.top;
        ctx.save();
        ctx.font = (state.size.font - 0.5) + 'px ' + FONT;
        let label = cands.filter(function (c) { return ctx.measureText(c).width <= maxW; })[0];
        if (!label) {
          label = cands[cands.length - 1];
          while (label.length > 2 && ctx.measureText(label + '…').width > maxW) label = label.slice(0, -1);
          label += '…';
        }
        ctx.fillStyle = state.theme.ink2; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
        ctx.translate(1, (a.top + a.bottom) / 2); ctx.rotate(-Math.PI / 2);
        ctx.fillText(label, 0, 0);
        ctx.restore();
      }
    };
  }

  function compositionConfig(state) {
    const t = state.theme, days = state.data.days, share = state.mode === 'share';
    const val = function (d, k) {
      const c = d.counts, v = c[k];
      return share ? (c.n ? v / c.n * 100 : 0) : v;
    };
    const fade = function (hex) { return days.map(function (d) { return d.usable ? hex : withAlpha(hex, 0.38); }); };
    const sets = [
      { cls: 'neun', key: 'neun', sign: -1 }, { cls: 'neup', key: 'neup', sign: 1 },
      { cls: 'neg', key: 'neg', sign: -1 }, { cls: 'pos', key: 'pos', sign: 1 }
    ];
    let minV = 0, maxV = 0;
    days.forEach(function (d) {
      const up = val(d, 'neup') + val(d, 'pos'), down = val(d, 'neun') + val(d, 'neg');
      if (up > maxV) maxV = up; if (-down < minV) minV = -down;
    });
    const title = share ? state.t('analyses.sf_y_share', 'Part des {unit} (%)', { unit: state.unit }) : state.t('analyses.sf_y_count', 'Effectifs ({unit})', { unit: state.unit });
    const opts = baseOptions(state, false);
    opts.scales.y = yAxis(state, minV, maxV || 1, state.size.a - 8,
      function (v) { return share ? Math.abs(v) + ' %' : fmtCompact(Math.abs(v)); }, { stacked: true });
    return {
      type: 'bar',
      data: {
        labels: days.map(function (d) { return fmtShortDate(d.date); }),
        datasets: sets.map(function (s) {
          return {
            _cls: s.cls, label: s.cls, stack: 'polarity',
            data: days.map(function (d) { return s.sign * val(d, s.key); }),
            backgroundColor: fade(t[s.cls]), borderColor: t.surface, borderWidth: 1.5, borderSkipped: false,
            categoryPercentage: 0.92, barPercentage: 0.82, maxBarThickness: barMax(state)
          };
        })
      },
      options: opts,
      plugins: [weekendPlugin(state), crosshairPlugin(state), endLabelsPlugin(state, 'composition'), yTitlePlugin(state, title)]
    };
  }

  function metricConfig(state) {
    const t = state.theme, days = state.data.days, metric = state.metric;
    const pick = function (d, which) {
      if (which === 'roll') {
        if (!d.roll) return null;
        return metric === 'entropy' ? null : (metric === 'tilt' ? d.roll.tilt : d.roll.net);
      }
      return metric === 'entropy' ? { value: d.stats.entropy } : (metric === 'tilt' ? d.stats.tilt : d.stats.net);
    };
    const scale = metric === 'entropy' ? 1 : 100;
    const nan = function (v) { return Number.isFinite(v) ? v : null; };
    const daily = days.map(function (d) { const m = pick(d, 'day'); return nan(m.value * scale); });
    const roll = days.map(function (d) { const m = pick(d, 'roll'); return m ? nan(m.value * scale) : null; });
    const lo = days.map(function (d) { const m = pick(d, 'roll'); return m && m.reliable ? nan(m.lo * scale) : null; });
    const hi = days.map(function (d) { const m = pick(d, 'roll'); return m && m.reliable ? nan(m.hi * scale) : null; });

    const all = daily.concat(lo, hi, roll).filter(function (v) { return v != null; });
    let lowV = metric === 'entropy' ? 0 : Math.min(0, Math.min.apply(null, all.length ? all : [0]));
    let highV = metric === 'entropy' ? 1 : Math.max(0, Math.max.apply(null, all.length ? all : [0]));
    if (metric !== 'entropy') {
      const pad = Math.max(2, (highV - lowV) * 0.08);        // un peu d'air autour des points extrêmes
      if (lowV < 0) lowV -= pad;
      if (highV > 0) highV += pad;
    }
    const titles = {
      net: state.t('analyses.sf_y_net', 'Indice net S (points de %)'),
      tilt: state.t('analyses.sf_y_tilt', 'Biais N+ − N− (points de %)'),
      entropy: state.t('analyses.sf_y_entropy', 'Entropie H (0–1)')
    };
    const opts = baseOptions(state, false);
    opts.scales.y = yAxis(state, lowV, highV, state.size.b - 8, function (v) {
      return metric === 'entropy' ? v.toLocaleString(locale()) : (v > 0 ? '+' : '') + String(v).replace('-', '−');
    }, metric === 'entropy' ? {
      min: 0, max: 1,
      afterBuildTicks: function (scale) { scale.ticks = [0, 0.25, 0.5, 0.75, 1].map(function (v) { return { value: v }; }); }
    } : null);
    opts.scales.x.stacked = false;
    const datasets = [];
    if (metric !== 'entropy') {
      datasets.push({ _role: 'lo', data: lo, borderWidth: 0, pointRadius: 0, fill: false, spanGaps: false });
      datasets.push({ _role: 'hi', data: hi, borderWidth: 0, pointRadius: 0, backgroundColor: t.band, fill: '-1', spanGaps: false });
    }
    datasets.push({ _role: 'roll', data: roll, borderColor: t.ink, borderWidth: 2, pointRadius: 0, tension: 0, fill: false, spanGaps: false, borderJoinStyle: 'round', borderCapStyle: 'round' });
    datasets.push({
      _role: 'daily', data: daily, showLine: metric === 'entropy', borderColor: t.ink, borderWidth: metric === 'entropy' ? 2 : 0, tension: 0, spanGaps: false,
      pointRadius: state.full ? 3 : 2.4, pointHoverRadius: 3,
      pointBackgroundColor: days.map(function (d) { return d.usable ? t.muted : 'transparent'; }),
      pointBorderColor: days.map(function (d) { return d.usable ? t.surface : t.muted; }),
      pointBorderWidth: days.map(function (d) { return d.usable ? 1 : 1.2; })
    });
    return {
      type: 'line',
      data: { labels: days.map(function (d) { return fmtShortDate(d.date); }), datasets: datasets },
      options: opts,
      plugins: [weekendPlugin(state), crosshairPlugin(state), endLabelsPlugin(state, 'metric'), yTitlePlugin(state, titles[metric])]
    };
  }

  function volumeConfig(state) {
    const t = state.theme, days = state.data.days;
    const opts = baseOptions(state, true);
    opts.scales.x.stacked = false;
    opts.scales.x.ticks.display = true;
    const maxN = days.reduce(function (m, d) { return Math.max(m, d.counts.n); }, 0);
    opts.scales.y = yAxis(state, 0, maxN || 1, state.size.c - 6, function (v) { return fmtCompact(v); });
    return {
      type: 'bar',
      data: {
        labels: days.map(function (d) { return fmtShortDate(d.date); }),
        datasets: [{
          label: 'n', data: days.map(function (d) { return d.counts.n; }),
          backgroundColor: days.map(function (d) { return d.usable ? withAlpha(t.volume, 0.75) : 'transparent'; }),
          borderColor: days.map(function (d) { return d.usable ? 'transparent' : t.volume; }),
          borderWidth: days.map(function (d) { return d.usable ? 0 : 1.2; }),
          categoryPercentage: 0.92, barPercentage: 0.82, maxBarThickness: barMax(state), borderSkipped: false
        }]
      },
      options: opts,
      plugins: [weekendPlugin(state), crosshairPlugin(state), endLabelsPlugin(state, 'volume'), yTitlePlugin(state, state.t('analyses.sf_y_volume', 'Volume ({unit}/jour)', { unit: state.unit }))]
    };
  }

  // ── Facteur Z (divergence presse / réseaux sociaux) ────────────────────────
  // Échelle du backend (Flask/social_comparator_v3.py, `_interpret_factor_z`) : seuils calibrés
  // empiriquement, ce n'est donc pas une statistique de test mais un indice ordonné.
  const Z_BANDS = [
    { lo: 0, hi: 1, key: 'conv', fr: 'Convergence' }, { lo: 1, hi: 3, key: 'div', fr: 'Divergence légère' },
    { lo: 3, hi: 6, key: 'mod', fr: 'Dissonance modérée' }, { lo: 6, hi: 9.5, key: 'forte', fr: 'Forte dissonance' },
    { lo: 9.5, hi: 12.5, key: 'grave', fr: 'Dissonance grave' }, { lo: 12.5, hi: Infinity, key: 'rupt', fr: 'Rupture narrative' }
  ];
  function zBand(v) { for (let i = 0; i < Z_BANDS.length; i++) if (v < Z_BANDS[i].hi) return Z_BANDS[i]; return Z_BANDS[Z_BANDS.length - 1]; }
  function parseTs(v) {
    const s = String(v || '');
    return new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(s) ? s : s + 'Z').getTime();
  }
  function zPoints(history) {
    return (history || []).map(function (h) { const ts = parseTs(h.timestamp); return { ts: ts, x: ts, y: Math.abs(+h.factor_z || 0), h: h }; })
      .filter(function (p) { return Number.isFinite(p.ts); }).sort(function (a, b) { return a.ts - b.ts; });
  }

  function zBandsPlugin(state) {
    return {
      id: 'sfZBands',
      beforeDatasetsDraw: function (chart) {
        const y = chart.scales.y, a = chart.chartArea, ctx = chart.ctx, t = state.theme, size = state.size;
        const last = state.zPoints[state.zPoints.length - 1];
        const maxW = size.rightPad - 12, lh = size.font + 1.5, labels = size.rightPad >= 60;
        ctx.save();
        ctx.textBaseline = 'middle';
        Z_BANDS.forEach(function (b, i) {
          if (b.lo >= y.max) return;
          const top = y.getPixelForValue(Math.min(b.hi, y.max)), bottom = y.getPixelForValue(b.lo);
          ctx.fillStyle = withAlpha(t.ink, 0.018 + i * 0.022);       // rampe neutre : plus sombre = plus fort
          ctx.fillRect(a.left, top, a.right - a.left, bottom - top);
          if (!labels) return;
          const active = last && zBand(last.y) === b;
          ctx.font = (active ? '600 ' : '') + size.font + 'px ' + FONT;
          ctx.fillStyle = active ? t.ink : t.ink2;
          const label = state.t('analyses.sf_z_' + b.key, b.fr);
          const lines = ctx.measureText(label).width <= maxW ? [label] : wrapText(ctx, label, maxW);
          if (bottom - top < lines.length * lh) return;               // bande trop basse : on ne tronque pas, on s'abstient
          const y0 = (top + bottom) / 2 - (lines.length - 1) * lh / 2;
          lines.forEach(function (ln, k) { ctx.fillText(ln, a.right + 8, y0 + k * lh); });
        });
        ctx.restore();
      },
      afterDatasetsDraw: function (chart) {
        const p = state.zPoints[state.zPoints.length - 1];
        const x0 = chart.scales.x, a = chart.chartArea;
        if (!p || p.x < x0.min || p.x > x0.max) return;
        const x = x0.getPixelForValue(p.x), yy = chart.scales.y.getPixelForValue(p.y), ctx = chart.ctx, t = state.theme;
        ctx.save();
        ctx.fillStyle = t.ink; ctx.strokeStyle = t.surface; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(x, yy, 4.5, 0, Math.PI * 2); ctx.fill(); ctx.stroke();          // point final ≥ 8 px
        ctx.font = '600 ' + state.size.font + 'px ' + FONT; ctx.textBaseline = 'bottom'; ctx.textAlign = 'right';
        ctx.fillStyle = t.ink; ctx.fillText(p.y.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }), x - 8, Math.max(a.top + state.size.font + 2, yy - 6));
        if (state.zHover != null) {
          const hp = state.zPoints[state.zHover];
          if (hp) {
            const hx = x0.getPixelForValue(hp.x);
            ctx.strokeStyle = t.crosshair; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(hx, a.top); ctx.lineTo(hx, a.bottom); ctx.stroke();
          }
        }
        ctx.restore();
      }
    };
  }

  // Même axe des jours que les panneaux A–C : le jour i occupe [i − ½ ; i + ½], midi UTC au centre
  function zConfig(state) {
    const t = state.theme, pts = state.zPoints, size = state.size, n = state.data.days.length;
    const inView = pts.filter(function (p) { return p.x >= -0.5 && p.x <= n - 0.5; });
    const maxV = inView.reduce(function (m, p) { return Math.max(m, p.y); }, 0);
    const need = Math.max(maxV * 1.08, 1);
    // L'axe monte jusqu'à la frontière de bande suivante quand elle est proche : la bande active reste lisible en entier
    const edge = [3, 6, 9.5, 12.5, 16].filter(function (e) { return e >= need && e <= need * 1.5; })[0];
    const yMax = edge || need;
    return {
      type: 'line',
      data: { datasets: [{
        data: pts.map(function (p) { return { x: p.x, y: p.y }; }),
        borderColor: t.ink, borderWidth: 2, tension: 0, fill: false,
        pointRadius: 2.6, pointBackgroundColor: t.ink, pointBorderColor: t.surface, pointBorderWidth: 1,
        borderJoinStyle: 'round', borderCapStyle: 'round'
      }] },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false, devicePixelRatio: state.dpr, events: [],
        layout: { padding: { right: size.rightPad, top: 4 } },
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
        scales: {
          x: {
            type: 'linear', min: -0.5, max: n - 0.5, grid: { display: false }, border: { color: t.axis },
            afterBuildTicks: function (scale) {
              const ticks = [];
              for (let i = 0; i < n; i++) if (isLabelled(state, i)) ticks.push({ value: i });
              scale.ticks = ticks;
            },
            ticks: { color: t.ink2, font: { family: FONT, size: size.font }, maxRotation: 0, autoSkip: false,
                     callback: function (v) { return fmtShortDate(state.data.days[Math.round(v)].date); } }
          },
          y: yAxis(state, 0, yMax, size.d - 8, function (v) { return v.toLocaleString(locale()); })
        }
      },
      plugins: [weekendPlugin(state), zBandsPlugin(state), yTitlePlugin(state, state.t('analyses.sf_y_z', 'Facteur Z (sans unité)'))]
    };
  }

  function fillZTooltip(state, tip, i) {
    const p = state.zPoints[i], h = p.h, t = state.t;
    tip.textContent = '';
    const d = new Date(p.ts);
    tip.appendChild(el('div', 'sf-tip-date', d.toLocaleDateString(locale(), { weekday: 'short', day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'UTC' }) +
      ' ' + String(d.getUTCHours()).padStart(2, '0') + ':' + String(d.getUTCMinutes()).padStart(2, '0') + ' UTC'));
    const row = function (k, v) { const r = el('div', 'sf-tip-row'); r.appendChild(el('span', 'sf-tip-k', k)); r.appendChild(el('b', null, v)); tip.appendChild(r); };
    row('Z', p.y.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
    row(t('analyses.sf_z_class', 'Niveau'), t('analyses.sf_z_' + zBand(p.y).key, zBand(p.y).fr));
    if (h.rss_count != null) row(t('analyses.sf_z_rss', 'Articles RSS (n)'), fmtInt(h.rss_count));
    if (h.social_count != null) row(t('analyses.sf_z_social', 'Publications sociales (n)'), fmtInt(h.social_count));
    if (h.interpretation) tip.appendChild(el('div', 'sf-tip-flag', String(h.interpretation)));
  }

  // ── Tableau et CSV ─────────────────────────────────────────────────────────
  function tableHeaders(state) {
    const t = state.t;
    return [
      t('analyses.sf_th_date', 'Date'), 'n',
      t('analyses.sf_c_neg', 'Négatif'), t('analyses.sf_c_neun', 'Neutre −'), t('analyses.sf_c_neup', 'Neutre +'), t('analyses.sf_c_pos', 'Positif'),
      '% ' + t('analyses.sf_c_neg', 'Négatif'), '% ' + t('analyses.sf_c_neun', 'Neutre −'), '% ' + t('analyses.sf_c_neup', 'Neutre +'), '% ' + t('analyses.sf_c_pos', 'Positif'),
      'S (pts)', 'S ' + t('analyses.sf_ci_lo', 'IC95 bas'), 'S ' + t('analyses.sf_ci_hi', 'IC95 haut'),
      'ΔS (pts)',
      'S ' + t('analyses.sf_roll_short', '{n} j', { n: state.window }), t('analyses.sf_ci_lo', 'IC95 bas'), t('analyses.sf_ci_hi', 'IC95 haut'),
      t('analyses.sf_th_tilt', 'Biais N+−N− (pts)'), 'H',
      t('analyses.sf_th_status', 'Statut')
    ];
  }

  function tableRows(state) {
    const t = state.t;
    return state.data.days.map(function (d) {
      const c = d.counts, s = d.stats, r = d.roll;
      const status = d.partial ? t('analyses.sf_partial', 'jour partiel') : d.low ? t('analyses.sf_low', 'faible effectif') : 'ok';
      const raw = [
        d.date, c.n, c.neg, c.neun, c.neup, c.pos,
        s.shares.neg, s.shares.neun, s.shares.neup, s.shares.pos,
        s.net.value, s.net.lo, s.net.hi,
        d.delta,
        r ? r.net.value : NaN, r ? r.net.lo : NaN, r ? r.net.hi : NaN,
        s.tilt.value, s.entropy, status
      ];
      return raw;
    });
  }

  function renderTable(state, host) {
    host.textContent = '';
    const table = el('table', 'sf-table');
    const cap = el('caption', null, state.title + ' — ' + state.t('analyses.sf_table_caption', 'données de la figure'));
    table.appendChild(cap);
    const head = el('tr');
    tableHeaders(state).forEach(function (h) { const th = el('th', null, h); th.scope = 'col'; head.appendChild(th); });
    table.appendChild(el('thead')).appendChild(head);
    const body = el('tbody');
    tableRows(state).forEach(function (row) {
      const tr = el('tr');
      row.forEach(function (v, i) {
        let txt;
        if (i === 0) txt = v;
        else if (i === 19) txt = v;
        else if (i >= 6 && i <= 9) txt = fmtPct(v, 1);
        else if (i === 10 || i === 11 || i === 12 || i === 13 || i === 14 || i === 15 || i === 16 || i === 17) txt = fmtPts(v, 1);
        else if (i === 18) txt = Number.isFinite(v) ? v.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—';
        else txt = fmtInt(v);
        const td = el('td', i === 0 || i === 19 ? 'sf-l' : null, txt);
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    table.appendChild(body);
    host.appendChild(table);
    if (state.zPoints.length) {
      const zt = el('table', 'sf-table sf-table-z');
      zt.appendChild(el('caption', null, state.t('analyses.sf_pd', 'D · Facteur Z : divergence entre presse (RSS) et réseaux sociaux')));
      const zh = el('tr');
      ['UTC', 'Z', state.t('analyses.sf_z_class', 'Niveau'), 'n RSS', 'n ' + state.t('analyses.sf_z_social_short', 'social')].forEach(function (h) { const th = el('th', null, h); th.scope = 'col'; zh.appendChild(th); });
      zt.appendChild(el('thead')).appendChild(zh);
      const zb = el('tbody');
      state.zPoints.slice().reverse().forEach(function (p) {
        const tr = el('tr');
        [new Date(p.ts).toISOString().slice(0, 16).replace('T', ' '), p.y.toFixed(2), state.t('analyses.sf_z_' + zBand(p.y).key, zBand(p.y).fr), fmtInt(p.h.rss_count), fmtInt(p.h.social_count)]
          .forEach(function (v, i) { tr.appendChild(el('td', i === 0 || i === 2 ? 'sf-l' : null, v)); });
        zb.appendChild(tr);
      });
      zt.appendChild(zb);
      host.appendChild(zt);
    }
  }

  function csvEscape(v) {
    const s = String(v == null ? '' : v);
    return /[",\n;]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }

  function buildCsv(state) {
    const m = state.meta || {};
    const lines = [
      '# ' + state.title,
      '# ' + (m.source || 'GEOPOL Analytics — geopolanalytics.fr'),
      '# ' + (m.scope || ''),
      '# ' + state.t('analyses.sf_csv_generated', 'Généré le {date}', { date: new Date().toISOString() }),
      '# ' + state.t('analyses.sf_csv_method', 'S = P(positif) − P(négatif) ; IC95 : loi multinomiale, ± 1,96·sqrt([p+ + p− − (p+ − p−)²]/n) ; moyenne glissante sur {n} jours = effectifs cumulés des jours exploitables ; pts = points de pourcentage', { n: state.window }),
      '# ' + state.t('analyses.sf_csv_flags', 'Jours « jour partiel » / « faible effectif » : non interprétables, exclus des moyennes glissantes')
    ];
    lines.push(tableHeaders(state).map(csvEscape).join(','));
    tableRows(state).forEach(function (row) {
      lines.push(row.map(function (v, i) {
        if (i === 0 || i === 19) return csvEscape(v);
        if (!Number.isFinite(v)) return '';
        if (i >= 6 && i <= 17) return (v * 100).toFixed(3);   // parts (%) et indices (points de %)
        if (i === 18) return v.toFixed(4);                     // entropie 0–1
        return String(v);                                      // effectifs
      }).join(','));
    });
    return '\uFEFF' + lines.join('\n') + '\n';
  }

  function download(name, blob) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }

  // ── Tooltip ────────────────────────────────────────────────────────────────
  function fillTooltip(state, tip, i) {
    const d = state.data.days[i], t = state.t, c = d.counts, s = d.stats, r = d.roll;
    tip.textContent = '';
    tip.appendChild(el('div', 'sf-tip-date', fmtLongDate(d.date)));
    if (d.partial || d.low) tip.appendChild(el('div', 'sf-tip-flag', d.partial ? t('analyses.sf_flag_partial', 'Jour partiel — non interprété') : t('analyses.sf_flag_low', 'Faible effectif — non interprété')));
    const row = function (label, value, swatch) {
      const r2 = el('div', 'sf-tip-row');
      const k = el('span', 'sf-tip-k');
      if (swatch) { const sw = el('i', 'sf-sw'); sw.style.background = swatch; k.appendChild(sw); }
      k.appendChild(document.createTextNode(label));
      r2.appendChild(k); r2.appendChild(el('b', null, value));
      tip.appendChild(r2);
    };
    const th = state.theme;
    row('n', fmtInt(c.n));
    CLASS_ORDER.forEach(function (k) {
      const names = { pos: t('analyses.sf_c_pos', 'Positif'), neup: t('analyses.sf_c_neup', 'Neutre +'), neun: t('analyses.sf_c_neun', 'Neutre −'), neg: t('analyses.sf_c_neg', 'Négatif') };
      row(names[k], fmtInt(c[k]) + '  (' + fmtPct(s.shares[k], 1) + ')', th[k]);
    });
    tip.appendChild(el('div', 'sf-tip-sep'));
    row(t('analyses.sf_tip_net', 'Indice net S'), fmtPts(s.net.value, 1) + (s.net.reliable ? '  [' + fmtPts(s.net.lo, 1) + ' ; ' + fmtPts(s.net.hi, 1) + ']' : ''));
    if (Number.isFinite(d.delta)) row(t('analyses.sf_tip_delta', 'Δ S depuis la veille'), fmtPts(d.delta, 1));
    row(t('analyses.sf_tip_tilt', 'Biais N+ − N−'), fmtPts(s.tilt.value, 1));
    row('H', Number.isFinite(s.entropy) ? s.entropy.toLocaleString(locale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—');
    if (r) {
      tip.appendChild(el('div', 'sf-tip-sep'));
      row(t('analyses.sf_tip_roll', 'S glissant {n} j', { n: state.window }),
        fmtPts(r.net.value, 1) + (r.net.reliable ? '  [' + fmtPts(r.net.lo, 1) + ' ; ' + fmtPts(r.net.hi, 1) + ']' : ''));
      row(t('analyses.sf_tip_roll_n', 'effectif cumulé'), fmtInt(r.n) + ' · ' + r.days + ' j');
    }
  }

  // ── Légende ────────────────────────────────────────────────────────────────
  function renderLegend(state, host) {
    host.textContent = '';
    const t = state.t, th = state.theme;
    const item = function (label, swatchEl) {
      const it = el('span', 'sf-leg-item'); it.appendChild(swatchEl); it.appendChild(document.createTextNode(label)); host.appendChild(it);
    };
    const box = function (color) { const b = el('i', 'sf-sw'); b.style.background = color; return b; };
    const names = { pos: t('analyses.sf_c_pos', 'Positif'), neup: t('analyses.sf_c_neup', 'Neutre +'), neun: t('analyses.sf_c_neun', 'Neutre −'), neg: t('analyses.sf_c_neg', 'Négatif') };
    CLASS_ORDER.forEach(function (k) { item(names[k], box(th[k])); });
    const sep = el('span', 'sf-leg-sep'); host.appendChild(sep);
    const line = el('i', 'sf-sw-line'); line.style.background = th.ink;
    item(t('analyses.sf_roll', 'Moyenne glissante {n} j (effectifs cumulés)', { n: state.window }), line);
    const band = el('i', 'sf-sw'); band.style.background = th.band; item(t('analyses.sf_ci', 'IC 95 %'), band);
    const dot = el('i', 'sf-sw-dot'); dot.style.background = th.muted; item(t('analyses.sf_daily', 'Valeur du jour'), dot);
    const hollow = el('i', 'sf-sw-dot'); hollow.style.border = '1.2px solid ' + th.muted; item(t('analyses.sf_excluded', 'Jour exclu des moyennes'), hollow);
  }

  // ── Montage ────────────────────────────────────────────────────────────────
  function mount(container, opts) {
    const state = {
      id: opts.id || 'fig',
      t: tFallback(opts.t),
      title: opts.title || '',
      unit: opts.unit || 'articles',
      meta: opts.meta || {},
      rows: opts.rows || [],
      full: !!opts.full,
      size: opts.full ? SIZES.full : SIZES.compact,
      theme: THEMES[opts.theme] || THEMES.dark,
      themeName: opts.theme || 'dark',
      dpr: opts.dpr || Math.max(1, Math.min(2, global.devicePixelRatio || 1)),
      window: parseInt(store(opts.id + '_win'), 10) || opts.window || 7,
      mode: store(opts.id + '_mode') || 'share',
      metric: store(opts.id + '_metric') || 'net',
      view: 'plot',
      hover: null,
      zHover: null,
      zRaw: opts.factorZ || null,
      zPoints: zPoints(opts.factorZ),
      hasZ: !!(opts.factorZ && opts.factorZ.length),
      charts: [],
      data: null,
      methodKey: opts.methodKey || 'analyses.sf_method_rss',
      onExpand: opts.onExpand,
      onClose: opts.onClose
    };
    if (state.mode !== 'share' && state.mode !== 'count') state.mode = 'share';
    if (['net', 'tilt', 'entropy'].indexOf(state.metric) < 0) state.metric = 'net';
    const t = state.t;

    container.textContent = '';
    const root = el('div', 'sf sf-' + (state.full ? 'full' : 'compact'));
    root.setAttribute('data-sf-theme', state.themeName);
    root.tabIndex = 0;
    root.setAttribute('role', 'figure');
    container.appendChild(root);

    // Barre d'outils
    const bar = el('div', 'sf-bar');
    const mkSelect = function (label, options, value, onChange) {
      const wrap = el('label', 'sf-ctl'); wrap.appendChild(el('span', null, label));
      const sel = el('select');
      options.forEach(function (o) { const op = el('option', null, o[1]); op.value = o[0]; sel.appendChild(op); });
      sel.value = value; sel.addEventListener('change', function () { onChange(sel.value); });
      wrap.appendChild(sel); return wrap;
    };
    bar.appendChild(mkSelect(t('analyses.sf_ctl_a', 'Panneau A'), [['share', t('analyses.sf_mode_share', 'Parts (%)')], ['count', t('analyses.sf_mode_count', 'Effectifs')]], state.mode, function (v) {
      state.mode = v; store(state.id + '_mode', v); render();
    }));
    bar.appendChild(mkSelect(t('analyses.sf_ctl_b', 'Panneau B'), [['net', t('analyses.sf_metric_net', 'Indice net S')], ['tilt', t('analyses.sf_metric_tilt', 'Biais ambiant')], ['entropy', t('analyses.sf_metric_entropy', 'Entropie H')]], state.metric, function (v) {
      state.metric = v; store(state.id + '_metric', v); render();
    }));
    bar.appendChild(mkSelect(t('analyses.sf_ctl_win', 'Fenêtre'), [3, 7, 14].map(function (n) { return [String(n), t('analyses.sf_roll_short', '{n} j', { n: n })]; }), String(state.window), function (v) {
      state.window = parseInt(v, 10); store(state.id + '_win', v); render();
    }));
    const spacer = el('span', 'sf-spacer'); bar.appendChild(spacer);
    const btn = function (label, title, fn) { const b = el('button', 'sf-btn', label); b.type = 'button'; b.title = title || label; b.addEventListener('click', fn); bar.appendChild(b); return b; };
    // Sélecteur Figure | Tableau : les deux vues restent visibles, on ne dépend plus d'un bouton qui change de libellé
    const seg = el('span', 'sf-seg'); seg.setAttribute('role', 'group');
    const segBtn = function (view, label, title) {
      const b = el('button', 'sf-btn', label); b.type = 'button'; b.title = title;
      b.addEventListener('click', function () { state.view = view; applyView(); });
      seg.appendChild(b); return b;
    };
    const plotBtn = segBtn('plot', t('analyses.sf_view_plot', 'Figure'), t('analyses.sf_view_plot_t', 'Revenir à la figure'));
    const tableBtn = segBtn('table', t('analyses.sf_view_table', 'Tableau'), t('analyses.sf_view_table_t', 'Afficher les données de la figure'));
    bar.appendChild(seg);
    btn('CSV', t('analyses.sf_csv_t', 'Exporter les données (CSV avec métadonnées)'), function () {
      download(slug(state) + '.csv', new Blob([buildCsv(state)], { type: 'text/csv;charset=utf-8' }));
    });
    btn('PNG', t('analyses.sf_png_t', 'Exporter la planche (PNG, fond clair)'), function () { exportPng(state).catch(function (e) { console.warn('[SentimentFigure] export', e); }); });
    const methodBtn = btn('?', t('analyses.sf_method', 'Méthode et définitions'), function () { method.hidden = !method.hidden; });
    if (!state.full && state.onExpand) btn('⤢', t('analyses.sf_expand', 'Figure d\'étude (plein format)'), state.onExpand);
    if (state.full && state.onClose) btn('✕', t('analyses.sf_close', 'Fermer'), state.onClose);
    root.appendChild(bar);

    const method = el('div', 'sf-method'); method.hidden = true;
    method.setAttribute('data-i18n-html', state.methodKey);
    method.innerHTML = t(state.methodKey, '');
    root.appendChild(method);

    root.appendChild(el('div', 'sf-title', state.title));
    const subtitle = el('div', 'sf-subtitle'); root.appendChild(subtitle);
    const legend = el('div', 'sf-legend'); root.appendChild(legend);

    // Panneaux
    const plots = el('div', 'sf-plots');
    const tip = el('div', 'sf-tip'); tip.hidden = true;
    const panels = (state.hasZ ? ['a', 'b', 'c', 'd'] : ['a', 'b', 'c']).map(function (k) {
      const p = el('div', 'sf-panel'); const ttl = el('div', 'sf-ptitle'); const holder = el('div', 'sf-canvas');
      holder.style.height = state.size[k] + (k === 'c' || k === 'd' ? 30 : 0) + 'px';   // les panneaux à axe des dates incluent leur bande de graduations
      const cv = el('canvas'); holder.appendChild(cv); p.appendChild(ttl); p.appendChild(holder); plots.appendChild(p);
      return { el: p, title: ttl, canvas: cv };
    });
    plots.appendChild(tip);
    const tipZ = el('div', 'sf-tip'); tipZ.hidden = true; plots.appendChild(tipZ);
    root.appendChild(plots);
    const tableHost = el('div', 'sf-tablehost'); tableHost.hidden = true; root.appendChild(tableHost);
    const note = el('div', 'sf-note'); root.appendChild(note);

    function slug(s) { return (s.id + '_' + new Date().toISOString().slice(0, 10)).replace(/[^\w-]+/g, '_'); }

    function applyView() {
      const table = state.view === 'table';
      plots.hidden = table; legend.hidden = table; tableHost.hidden = !table;
      plotBtn.setAttribute('aria-pressed', String(!table)); tableBtn.setAttribute('aria-pressed', String(table));
      if (table) renderTable(state, tableHost);
    }

    function destroyCharts() { state.charts.forEach(function (c) { c.destroy(); }); state.charts = []; }

    function render() {
      state.data = compute(state.rows, state);
      const days = state.data.days;
      destroyCharts();
      // Conteneur étroit : on renonce aux étiquettes directes de droite plutôt que d'écraser les tracés
      const hostW = plots.clientWidth || container.clientWidth || 800;
      const baseSize = state.full ? SIZES.full : SIZES.compact;
      state.size = hostW < 640 ? Object.assign({}, baseSize, { rightPad: 12, axisW: 44 }) : baseSize;
      const plotW = Math.max(200, hostW - state.size.axisW - state.size.rightPad);
      state.xStep = Math.max(1, Math.ceil(days.length / Math.max(2, Math.floor(plotW / (state.full ? 62 : 54)))));
      if (days.length) {
        const base = Date.parse(days[0].date + 'T12:00:00Z');
        state.zPoints.forEach(function (p) { p.x = (p.ts - base) / 864e5; });
      }
      const empty = !days.length;
      root.classList.toggle('sf-empty', empty);
      subtitle.textContent = (state.meta.scope ? state.meta.scope + ' · ' : '') +
        (days.length ? fmtLongDate(days[0].date) + ' → ' + fmtLongDate(days[days.length - 1].date) + ' · ' : '') +
        't = ' + days.length + ' ' + t('analyses.sf_days', 'jours') + ' · n = ' + fmtInt(state.data.total);
      renderLegend(state, legend);
      const titleB = { net: t('analyses.sf_pb_net', 'B · Indice net S = P(positif) − P(négatif)'), tilt: t('analyses.sf_pb_tilt', 'B · Biais ambiant = P(neutre +) − P(neutre −)'), entropy: t('analyses.sf_pb_entropy', 'B · Entropie de Shannon normalisée H') }[state.metric];
      panels[0].title.textContent = t('analyses.sf_pa', 'A · Composition de la polarité des {unit}', { unit: state.unit });
      panels[1].title.textContent = titleB;
      panels[2].title.textContent = t('analyses.sf_pc', 'C · Volume quotidien ({unit})', { unit: state.unit });
      if (state.hasZ) panels[3].title.textContent = t('analyses.sf_pd', 'D · Facteur Z : divergence entre presse (RSS) et réseaux sociaux');
      const flagged = days.filter(function (d) { return !d.usable; }).length;
      note.textContent = flagged
        ? t('analyses.sf_note_flags', '{n} jour(s) en transparence : partiel(s) ou à faible effectif (< {min}), exclus des moyennes glissantes.', { n: flagged, min: fmtInt(state.data.series.lowThreshold) })
        : '';
      if (empty) { applyView(); return; }
      const cfgs = [compositionConfig(state), metricConfig(state), volumeConfig(state)];
      if (state.hasZ) cfgs.push(zConfig(state));
      state.charts = cfgs.map(function (cfg, i) { return new global.Chart(panels[i].canvas, cfg); });
      applyView();
    }

    // Survol commun aux trois panneaux (souris ou clavier)
    function setHover(i) {
      state.hover = i;
      state.charts.forEach(function (c) { c.draw(); });
      if (i == null) { tip.hidden = true; return; }
      fillTooltip(state, tip, i);
      tip.hidden = false;
      const c0 = state.charts[0];
      const x = c0.scales.x.getPixelForValue(i) + c0.canvas.offsetLeft;
      const pw = plots.clientWidth, tw = tip.offsetWidth;
      tip.style.left = Math.max(2, Math.min(pw - tw - 2, x + 14 + tw > pw ? x - tw - 14 : x + 14)) + 'px';
      tip.style.top = '24px';
    }
    function setZHover(i) {
      state.zHover = i;
      if (state.charts[3]) state.charts[3].draw();
      if (i == null) { tipZ.hidden = true; return; }
      fillZTooltip(state, tipZ, i);
      tipZ.hidden = false;
      const c = state.charts[3];
      const x = c.scales.x.getPixelForValue(state.zPoints[i].x) + c.canvas.offsetLeft + c.canvas.parentElement.parentElement.offsetLeft;
      const pw = plots.clientWidth, tw = tipZ.offsetWidth;
      tipZ.style.left = Math.max(2, Math.min(pw - tw - 2, x + 14 + tw > pw ? x - tw - 14 : x + 14)) + 'px';
      tipZ.style.top = (panels[3].el.offsetTop + 22) + 'px';
    }
    plots.addEventListener('pointermove', function (e) {
      if (state.hasZ && state.charts[3] && panels[3].el.contains(e.target)) {
        const cz = state.charts[3], rz = cz.canvas.getBoundingClientRect(), pxz = e.clientX - rz.left;
        let best = null, bd = Infinity;
        state.zPoints.forEach(function (p, i) { const dx = Math.abs(cz.scales.x.getPixelForValue(p.x) - pxz); if (dx < bd) { bd = dx; best = i; } });
        if (best != null && bd < 40 && best !== state.zHover) setZHover(best);
        else if (bd >= 40) setZHover(null);
        setHover(null);
        return;
      }
      if (state.zHover != null) setZHover(null);
      if (!state.charts.length) return;
      const c = state.charts[0], r = c.canvas.getBoundingClientRect();
      const px = e.clientX - r.left, a = c.chartArea;
      if (px < a.left - 4 || px > a.right + 4) { setHover(null); return; }
      const idx = Math.max(0, Math.min(state.data.days.length - 1, Math.round(c.scales.x.getValueForPixel(px))));
      if (idx !== state.hover) setHover(idx);
    });
    plots.addEventListener('pointerleave', function () { setHover(null); setZHover(null); });
    root.addEventListener('keydown', function (e) {
      if (!state.data || !state.data.days.length || state.view !== 'plot') return;
      const n = state.data.days.length;
      if (e.key === 'ArrowLeft') { setHover(state.hover == null ? n - 1 : Math.max(0, state.hover - 1)); e.preventDefault(); }
      else if (e.key === 'ArrowRight') { setHover(state.hover == null ? n - 1 : Math.min(n - 1, state.hover + 1)); e.preventDefault(); }
      else if (e.key === 'Escape') setHover(null);
    });

    render();

    return {
      state: state,
      update: function (next) {
        if (next.rows) state.rows = next.rows;
        if (next.meta) state.meta = next.meta;
        if (next.title != null) { state.title = next.title; root.querySelector('.sf-title').textContent = next.title; }
        render();
      },
      render: render,
      destroy: function () { destroyCharts(); container.textContent = ''; },
      exportPng: function () { return exportPng(state); },
      exportCsv: function () { return buildCsv(state); }
    };
  }

  // ── Export PNG « planche » (fond clair, prête pour une publication) ────────
  function wrapText(ctx, text, maxWidth) {
    const words = String(text).split(/\s+/), lines = []; let line = '';
    words.forEach(function (w) {
      const test = line ? line + ' ' + w : w;
      if (ctx.measureText(test).width > maxWidth && line) { lines.push(line); line = w; } else line = test;
    });
    if (line) lines.push(line);
    return lines;
  }

  function exportPng(state) {
    return new Promise(function (resolve) {
      const host = el('div'); host.style.cssText = 'position:fixed;left:-12000px;top:0;width:1464px;';   // 1428 px utiles + 2 × 18 px de marge interne
      document.body.appendChild(host);
      const fig = mount(host, {
        id: state.id + '_plate', t: state.t, title: state.title, unit: state.unit, meta: state.meta, rows: state.rows,
        full: true, theme: 'light', dpr: 2, window: state.window, methodKey: state.methodKey,
        factorZ: state.hasZ ? state.zRaw : null
      });
      fig.state.mode = state.mode; fig.state.metric = state.metric; fig.state.window = state.window;
      fig.render();
      // Laisse Chart.js terminer son rendu avant de lire les canvas
      requestAnimationFrame(function () { requestAnimationFrame(function () {
        const S = 2, W = 1500, M = 36, th = THEMES.light, t = state.t;
        const canvases = fig.state.charts.map(function (c) { return c.canvas; });
        const cw = W - 2 * M;
        const out = document.createElement('canvas');
        const ctx0 = out.getContext('2d');
        // Hauteur : en-tête + panneaux + légende + pied de page (mesurée avec un contexte provisoire)
        ctx0.font = (12 * S) + 'px ' + FONT;
        const notes = [
          t('analyses.sf_png_method', 'Méthode : classes de polarité issues d\'un modèle RoBERTa multilingue ; S = P(positif) − P(négatif) ; IC 95 % multinomial (articles supposés indépendants : intervalle optimiste pour des dépêches reprises) ; moyenne glissante {n} j sur effectifs cumulés ; jours partiels ou à faible effectif exclus des moyennes.', { n: fig.state.window }),
          (state.meta.source || 'GEOPOL Analytics — geopolanalytics.fr') + ' · ' + t('analyses.sf_csv_generated', 'Généré le {date}', { date: new Date().toISOString().slice(0, 10) })
        ];
        let y = 0;
        const header = 92, legendH = 34, titleH = 24;
        const panelsH = canvases.reduce(function (a, c) { return a + titleH + c.height / S + 8; }, 0);
        ctx0.font = (11.5 * S) + 'px ' + FONT;
        const wrapped = notes.map(function (n) { return wrapText(ctx0, n, cw * S); });
        const footH = wrapped.reduce(function (a, l) { return a + l.length * 17 + 6; }, 0) + 16;
        out.width = W * S; out.height = Math.ceil((header + legendH + panelsH + footH + M) * S);
        const ctx = out.getContext('2d');
        ctx.fillStyle = th.surface; ctx.fillRect(0, 0, out.width, out.height);
        ctx.textBaseline = 'alphabetic';
        ctx.fillStyle = th.ink; ctx.font = '600 ' + 24 * S + 'px ' + FONT;
        ctx.fillText(state.title, M * S, (M + 14) * S);
        ctx.fillStyle = th.ink2; ctx.font = 13 * S + 'px ' + FONT;
        const subText = fig.state.data.days.length
          ? (state.meta.scope ? state.meta.scope + ' · ' : '') + fig.state.data.days[0].date + ' → ' + fig.state.data.days[fig.state.data.days.length - 1].date + ' · n = ' + fmtInt(fig.state.data.total)
          : '';
        ctx.fillText(subText, M * S, (M + 40) * S);
        y = header;
        // Légende
        let lx = M;
        const names = { pos: t('analyses.sf_c_pos', 'Positif'), neup: t('analyses.sf_c_neup', 'Neutre +'), neun: t('analyses.sf_c_neun', 'Neutre −'), neg: t('analyses.sf_c_neg', 'Négatif') };
        ctx.font = 12 * S + 'px ' + FONT;
        CLASS_ORDER.forEach(function (k) {
          ctx.fillStyle = th[k]; ctx.fillRect(lx * S, (y - 10) * S, 12 * S, 12 * S);
          ctx.fillStyle = th.ink2; ctx.fillText(names[k], (lx + 18) * S, y * S);
          lx += 28 + ctx.measureText(names[k]).width / S + 10;
        });
        ctx.fillStyle = th.ink; ctx.fillRect(lx * S, (y - 4) * S, 18 * S, 2 * S);
        ctx.fillStyle = th.ink2;
        const lt = t('analyses.sf_roll', 'Moyenne glissante {n} j (effectifs cumulés)', { n: fig.state.window });
        ctx.fillText(lt, (lx + 24) * S, y * S); lx += 24 + ctx.measureText(lt).width / S + 14;
        ctx.fillStyle = th.band; ctx.fillRect(lx * S, (y - 10) * S, 14 * S, 12 * S);
        ctx.fillStyle = th.ink2; ctx.fillText(t('analyses.sf_ci', 'IC 95 %'), (lx + 20) * S, y * S);
        y += legendH - 6;
        const panelTitles = [
          t('analyses.sf_pa', 'A · Composition de la polarité des {unit}', { unit: state.unit }),
          { net: t('analyses.sf_pb_net', 'B · Indice net S = P(positif) − P(négatif)'), tilt: t('analyses.sf_pb_tilt', 'B · Biais ambiant = P(neutre +) − P(neutre −)'), entropy: t('analyses.sf_pb_entropy', 'B · Entropie de Shannon normalisée H') }[fig.state.metric],
          t('analyses.sf_pc', 'C · Volume quotidien ({unit})', { unit: state.unit }),
          t('analyses.sf_pd', 'D · Facteur Z : divergence entre presse (RSS) et réseaux sociaux')
        ];
        canvases.forEach(function (c, i) {
          ctx.fillStyle = th.ink; ctx.font = '600 ' + 13 * S + 'px ' + FONT;
          ctx.fillText(panelTitles[i], M * S, (y + 14) * S);
          y += titleH;
          ctx.drawImage(c, M * S, y * S, c.width, c.height);
          y += c.height / S + 8;
        });
        y += 10;
        ctx.fillStyle = th.ink2; ctx.font = 11.5 * S + 'px ' + FONT;
        wrapped.forEach(function (lines) { lines.forEach(function (ln) { ctx.fillText(ln, M * S, y * S); y += 17; }); y += 6; });
        fig.destroy(); host.remove();
        out.toBlob(function (blob) { download((state.id + '_' + new Date().toISOString().slice(0, 10)).replace(/[^\w-]+/g, '_') + '.png', blob); resolve(); }, 'image/png');
      }); });
    });
  }

  // ── Fenêtre « Figure d'étude » ─────────────────────────────────────────────
  let modal = null, modalFig = null;
  function openModal(opts) {
    closeModal();
    modal = el('div', 'sf-modal');
    modal.setAttribute('role', 'dialog'); modal.setAttribute('aria-modal', 'true');
    const box = el('div', 'sf-modal-box'); modal.appendChild(box);
    const host = el('div'); box.appendChild(host);
    document.body.appendChild(modal);
    document.body.style.overflow = 'hidden';
    const themeName = store('modal_theme') === 'dark' ? 'dark' : 'light';
    const open = function (name) {
      modalFig = mount(host, Object.assign({}, opts, { full: true, theme: name, id: opts.id, onClose: closeModal, onExpand: null }));
      const bar = host.querySelector('.sf-bar'); const spacer = bar.querySelector('.sf-spacer');
      const tb = el('button', 'sf-btn', name === 'light' ? '☾' : '☀'); tb.type = 'button';
      tb.title = tFallback(opts.t)('analyses.sf_theme', 'Fond clair / sombre');
      tb.addEventListener('click', function () { const n = name === 'light' ? 'dark' : 'light'; store('modal_theme', n); modalFig.destroy(); open(n); });
      bar.insertBefore(tb, spacer.nextSibling);
      host.firstChild.focus();
    };
    open(themeName);
    modal.addEventListener('click', function (e) { if (e.target === modal) closeModal(); });
    document.addEventListener('keydown', onModalKey);
  }
  function onModalKey(e) { if (e.key === 'Escape') closeModal(); }
  function closeModal() {
    if (!modal) return;
    if (modalFig) { modalFig.destroy(); modalFig = null; }
    modal.remove(); modal = null; document.body.style.overflow = '';
    document.removeEventListener('keydown', onModalKey);
  }

  global.SentimentFigure = { mount: mount, openModal: openModal, closeModal: closeModal, THEMES: THEMES };
})(window);
