/*
 * Trade-Bot v2.2 (PR A1) : panneau « Inertie et organisation » du tableau de bord super-administrateur.
 * Observation seule : la couche mesurée et le modèle organisationnel (Mintzberg) ne changent aucune décision en A1.
 * Données : /tradebot/api/inertia (actifs), /tradebot/api/organisation/flows (sens des flux depuis 1999),
 * /tradebot/api/inertia/pin (épinglage manuel, journalisé).
 * Tout texte venu des données est posé par textContent : rien n'est interprété comme du HTML.
 */
(function () {
  'use strict';

  var API = '/tradebot/api';
  var LAYER = { fast: 'rapide', medium: 'moyenne', slow: 'lente' };
  var SOURCE = { measured: 'mesurée', declared: 'déclarée', pin: 'épinglée' };
  var CAUSE = { volatilite: 'volatilité', facteur_z: 'Facteur Z', presse: 'presse', omega: 'OMEGA' };
  var LEVEL = { systeme: 'Système' };
  var state = { rows: [], families: {}, filter: 'all', query: '', flows: null };

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function setText(id, text) { var e = document.getElementById(id); if (e) e.textContent = text; }
  function num(v, d) { return v == null || isNaN(v) ? 'n/d' : Number(v).toFixed(d); }
  function pct(v) { return v == null || isNaN(v) ? 'n/d' : Math.round(v * 100) + ' %'; }
  function layerTag(layer) {
    var t = el('span', 'tb-layer-tag ' + (layer || ''), LAYER[layer] || 'n/d');
    t.style.fontSize = '9px'; t.style.padding = '1px 6px';
    return t;
  }
  function levelName(key) {
    if (!key) return 'n/d';
    if (LEVEL[key]) return LEVEL[key];
    var f = state.families[key];
    return f ? f.label : key;
  }

  // ── Synthèse ────────────────────────────────────────────────────────────────────────────────
  function renderSummary(data) {
    var rows = data.assets || [];
    var flow = data.flow || {};
    var src = { measured: 0, declared: 0, pin: 0 }, accel = 0, durable = 0, decoupled = 0, coh = [];
    rows.forEach(function (r) {
      if (src[r.source] != null) src[r.source] += 1;
      var l = r.latest || {};
      if (l.steps > 0) accel += 1;
      if (l.durable) durable += 1;
      if (r.fit && r.fit.decoupled) decoupled += 1;
      if (l.coherence != null) coh.push(l.coherence);
    });
    coh.sort(function (a, b) { return a - b; });
    var median = coh.length ? coh[Math.floor(coh.length / 2)] : null;
    setText('in-status', data.computed_at
      ? 'base du ' + data.computed_at.substring(0, 10) + (data.scanned_at ? ' · scan ' + data.scanned_at.substring(11, 16) + ' UTC' : '')
      : 'pas encore calculée (tâche quotidienne de 1 h 40 UTC)');
    setText('in-flow', flow.regime ? (flow.regime === 'ascendant' ? 'ascendant' : flow.regime === 'descendant' ? 'descendant' : 'indéterminé') : 'n/d');
    setText('in-flow-sub', flow.regime ? 'asymétrie ' + num(flow.asym, 3) + ' · z ' + num(flow.z, 2) + ' (inversion si z ≥ 2)' : 'série non calculée');
    setText('in-common', flow.common != null ? pct(flow.common) : 'n/d');
    setText('in-common-sub', flow.common_percentile != null ? 'centile ' + Math.round(flow.common_percentile * 100) + ' depuis 1999' : '');
    setText('in-sources', src.measured + ' / ' + rows.length);
    setText('in-sources-sub', src.declared + ' déclarée(s) · ' + src.pin + ' épinglée(s)');
    setText('in-accel', String(accel));
    setText('in-accel-sub', durable + ' durable(s)');
    setText('in-decoupled', String(decoupled));
    setText('in-coherence', median == null ? 'n/d' : num(median, 2));
    var sys = data.system || {};
    setText('in-system', sys.symbol ? 'Système : ' + sys.symbol + ' · horizon propre ' + (sys.h_star ? sys.h_star + ' séance(s)' : 'non significatif') : '');
  }

  // ── Tableau des actifs ──────────────────────────────────────────────────────────────────────
  function causesText(l) {
    if (!l || !l.causes || !l.causes.length) return '';
    return l.causes.map(function (c) {
      return (CAUSE[c[0]] || c[0]) + (c[2] === 'residual' ? ' (résiduelle)' : '') + (c[3] ? ' (durable)' : '');
    }).join(', ');
  }

  function visible(r) {
    var l = r.latest || {};
    if (state.query && (r.asset_id + ' ' + (r.label || '') + ' ' + (r.sector || '')).toLowerCase().indexOf(state.query) < 0) return false;
    switch (state.filter) {
      case 'accel': return l.steps > 0;
      case 'decoupled': return !!(r.fit && r.fit.decoupled);
      case 'measured': return r.source === 'measured';
      case 'declared': return r.source === 'declared';
      case 'pin': return r.source === 'pin';
      case 'diverge': return !!(r.measured && r.declared && r.measured !== r.declared);
      default: return true;
    }
  }

  function pinSelect(r) {
    var s = el('select', 'tb-in-pin');
    s.setAttribute('aria-label', 'Épingler la couche de ' + r.asset_id);
    [['', 'aucun'], ['fast', 'rapide'], ['medium', 'moyenne'], ['slow', 'lente']].forEach(function (o) {
      var opt = el('option', null, o[1]); opt.value = o[0];
      if ((r.pin || '') === o[0]) opt.selected = true;
      s.appendChild(opt);
    });
    s.addEventListener('change', function () { pin(r.asset_id, s.value || null, s); });
    return s;
  }

  function renderTable() {
    var body = document.getElementById('in-tbody');
    if (!body) return;
    var rows = state.rows.filter(visible);
    setText('in-count', rows.length + ' actif(s) affiché(s) sur ' + state.rows.length);
    body.replaceChildren.apply(body, rows.map(function (r) {
      var tr = el('tr');
      var l = r.latest || {};
      var name = el('td');
      name.appendChild(el('div', null, r.asset_id));
      name.appendChild(el('div', 'tb-in-sub', (r.label || '') + (r.sector ? ' · ' + r.sector : '')));
      var declared = el('td'); declared.appendChild(layerTag(r.declared));
      var measured = el('td');
      if (r.measured) {
        measured.appendChild(layerTag(r.measured));
        measured.appendChild(el('div', 'tb-in-sub', 'h* ' + r.h_star + ' · ρ ' + num(r.rho_star, 2)));
      } else {
        measured.appendChild(el('div', 'tb-in-sub', r.reason || 'non mesurée'));
      }
      var base = el('td'); base.appendChild(layerTag(r.base));
      base.appendChild(el('div', 'tb-in-sub', SOURCE[r.source] || ''));
      var eff = el('td'); eff.appendChild(layerTag(l.layer || r.base));
      var ct = causesText(l);
      if (ct) eff.appendChild(el('div', 'tb-in-sub tb-in-warn', ct));
      var org = el('td');
      org.appendChild(el('div', null, levelName(r.dominant) + (r.dominant_share != null ? ' · ' + pct(r.dominant_share) : '')));
      if (r.rhythm) org.appendChild(el('div', 'tb-in-sub', 'rythme ' + r.rhythm + ' séance(s)'));
      if (r.shares) {
        org.title = Object.keys(r.shares).filter(function (k) { return r.shares[k] != null; })
          .map(function (k) { return levelName(k) + ' ' + pct(r.shares[k]); }).join(' · ');
      }
      var fit = el('td');
      var f = r.fit || {};
      fit.appendChild(el('div', f.decoupled ? 'tb-in-warn' : null, num(f.r2_base, 2) + ' → ' + num(f.r2_recent, 2)));
      if (f.decoupled) fit.appendChild(el('div', 'tb-in-sub tb-in-warn', 'découplage'));
      var coh = el('td', null, l.coherence == null ? 'n/d' : num(l.coherence, 2));
      var pinCell = el('td'); pinCell.appendChild(pinSelect(r));
      [name, declared, measured, base, eff, org, fit, coh, pinCell].forEach(function (td) { tr.appendChild(td); });
      return tr;
    }));
  }

  function renderFamilies() {
    var ul = document.getElementById('in-families');
    if (!ul) return;
    ul.replaceChildren.apply(ul, Object.keys(state.families).map(function (k) {
      var f = state.families[k];
      var li = el('li');
      li.appendChild(el('span', null, f.label + ' : ' + f.finance));
      li.appendChild(el('span', 'tb-in-sub', (f.measure === 'series' ? 'mesurée' : 'déclarée a priori') + (f.rhythm ? ' · ' + f.rhythm + ' séances' : '')));
      return li;
    }));
  }

  function renderPinLog(log) {
    var ul = document.getElementById('in-pinlog');
    if (!ul) return;
    var items = (log || []).map(function (e) {
      var li = el('li');
      li.appendChild(el('span', null, (e.at || '').substring(0, 16).replace('T', ' ') + ' · ' + e.asset_id + ' : ' +
        (LAYER[e.from] || 'aucun') + ' → ' + (LAYER[e.to] || 'aucun')));
      li.appendChild(el('span', 'tb-in-sub', [e.author, e.note].filter(Boolean).join(' · ')));
      return li;
    });
    ul.replaceChildren.apply(ul, items.length ? items : [el('li', 'tb-in-sub', 'Aucun épinglage')]);
  }

  async function pin(assetId, layer, select) {
    select.disabled = true;
    try {
      var r = await fetch(API + '/inertia/pin', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ asset_id: assetId, layer: layer, note: '' })
      });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      await loadInertia();
    } catch (e) {
      setText('in-count', 'Épinglage refusé (' + e.message + ')');
      select.disabled = false;
    }
  }

  // ── Sens des flux : deux graphiques à un seul axe, réticule commun ───────────────────────────
  var SVG = 'http://www.w3.org/2000/svg';
  // Les attributs SVG ne résolvent pas var(--x) : on lit les valeurs calculées des jetons du tableau de bord
  function tok(name, fallback) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fallback;
  }
  function svgEl(tag, attrs) {
    var e = document.createElementNS(SVG, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    return e;
  }

  function drawChart(svg, points, key, opts) {
    var w = svg.clientWidth || svg.parentNode.clientWidth || 600, h = 120, m = { l: 40, r: 8, t: 8, b: 18 };
    var C = { warn: tok('--tb-warn', '#ffb84c'), grid: tok('--tb-border', 'rgba(255,255,255,.08)'), dim: tok('--tb-dim', '#6a8a82'),
              text: tok('--tb-text', '#e4ece8'), bg: tok('--tb-bg', '#080c0a'), mono: tok('--tb-mono', 'monospace') };
    svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
    svg.replaceChildren();
    var vals = points.map(function (p) { return p[key]; });
    var lo = Math.min.apply(null, vals.concat(opts.zero ? [0] : [])), hi = Math.max.apply(null, vals.concat(opts.zero ? [0] : []));
    if (hi === lo) { hi += 1; lo -= 1; }
    var x = function (i) { return m.l + (w - m.l - m.r) * i / Math.max(1, points.length - 1); };
    var y = function (v) { return m.t + (h - m.t - m.b) * (1 - (v - lo) / (hi - lo)); };
    // Épisodes d'inversion (H2), grisés derrière la courbe
    (opts.episodes || []).forEach(function (ep) {
      var i0 = points.findIndex(function (p) { return p.week >= ep.start; });
      var i1 = points.findIndex(function (p) { return p.week > ep.end; });
      if (i0 < 0) return;
      i1 = i1 < 0 ? points.length - 1 : i1;
      svg.appendChild(svgEl('rect', { x: x(i0), y: m.t, width: Math.max(2, x(i1) - x(i0)), height: h - m.t - m.b, fill: C.warn, 'fill-opacity': 0.14 }));
    });
    // Axe et repères discrets
    [lo, hi].concat(opts.zero ? [0] : []).forEach(function (v) {
      svg.appendChild(svgEl('line', { x1: m.l, x2: w - m.r, y1: y(v), y2: y(v), stroke: C.grid, 'stroke-width': 1 }));
      var t = svgEl('text', { x: m.l - 4, y: y(v) + 3, 'text-anchor': 'end', fill: C.dim, 'font-size': 9, 'font-family': C.mono });
      t.textContent = opts.percent ? Math.round(v * 100) + '%' : v.toFixed(2);
      svg.appendChild(t);
    });
    var years = {};
    points.forEach(function (p, i) {
      var yr = p.week.substring(0, 4);
      if (!years[yr] && +yr % 5 === 0) {
        years[yr] = true;
        var t = svgEl('text', { x: x(i), y: h - 4, 'text-anchor': 'middle', fill: C.dim, 'font-size': 9, 'font-family': C.mono });
        t.textContent = yr;
        svg.appendChild(t);
      }
    });
    var d = points.map(function (p, i) { return (i ? 'L' : 'M') + x(i).toFixed(1) + ' ' + y(p[key]).toFixed(1); }).join(' ');
    svg.appendChild(svgEl('path', { d: d, fill: 'none', stroke: opts.color, 'stroke-width': 2, 'stroke-linejoin': 'round' }));
    var cross = svgEl('line', { y1: m.t, y2: h - m.b, stroke: C.text, 'stroke-opacity': 0.5, 'stroke-width': 1, visibility: 'hidden' });
    var dot = svgEl('circle', { r: 4, fill: opts.color, stroke: C.bg, 'stroke-width': 2, visibility: 'hidden' });
    svg.appendChild(cross); svg.appendChild(dot);
    return { x: x, y: y, m: m, w: w, cross: cross, dot: dot, key: key };
  }

  function renderFlows(flows) {
    var a = document.getElementById('in-chart-asym'), c = document.getElementById('in-chart-common');
    var tip = document.getElementById('in-tip');
    if (!a || !c) return;
    var points = (flows.series || []).map(function (s) { return { week: s[0], common: s[1], asym: s[2] }; });
    if (points.length < 2) { setText('in-flow-note', 'Série du sens des flux pas encore calculée.'); return; }
    var regime = flows.regime || {};
    var charts = [
      drawChart(a, points, 'asym', { zero: true, color: tok('--tb-accent', '#64f0c8'), episodes: regime.episodes }),
      drawChart(c, points, 'common', { percent: true, color: '#8fb3ff' }),
    ];
    var h1 = regime.h1 || {};
    setText('in-flow-note', 'H1 (flux descendant dominant) : ' + pct(h1.share_descending) + ' des semaines depuis ' +
      (regime.since || '').substring(0, 4) + ', asymétrie moyenne ' + num(h1.mean_asym, 3) + ' (t ' + num(h1.t_indep, 2) + ' sur ' +
      num(h1.windows_indep, 1) + ' fenêtres indépendantes). Épisodes d\'inversion (H2, grisés) : ' + (regime.episodes || []).length + '.');
    function hover(ev) {
      var svg = ev.currentTarget, rect = svg.getBoundingClientRect(), g = charts[0];
      var px = (ev.clientX - rect.left) * (g.w / rect.width);
      var i = Math.round((px - g.m.l) / (g.w - g.m.l - g.m.r) * (points.length - 1));
      i = Math.max(0, Math.min(points.length - 1, i));
      var p = points[i];
      charts.forEach(function (ch) {
        ch.cross.setAttribute('x1', ch.x(i)); ch.cross.setAttribute('x2', ch.x(i));
        ch.dot.setAttribute('cx', ch.x(i)); ch.dot.setAttribute('cy', ch.y(p[ch.key]));
        ch.cross.setAttribute('visibility', 'visible'); ch.dot.setAttribute('visibility', 'visible');
      });
      tip.replaceChildren(el('div', null, 'Semaine du ' + p.week), el('div', null, 'Asymétrie ' + num(p.asym, 3)), el('div', null, 'Part commune ' + pct(p.common)));
      tip.hidden = false;
      var host = tip.parentNode.getBoundingClientRect();
      tip.style.left = Math.min(ev.clientX - host.left + 12, host.width - 150) + 'px';
      tip.style.top = (ev.clientY - host.top + 12) + 'px';
    }
    function leave() {
      charts.forEach(function (ch) { ch.cross.setAttribute('visibility', 'hidden'); ch.dot.setAttribute('visibility', 'hidden'); });
      tip.hidden = true;
    }
    [a, c].forEach(function (svg) { svg.onmousemove = hover; svg.onmouseleave = leave; });
  }

  // ── Chargement ──────────────────────────────────────────────────────────────────────────────
  async function loadInertia() {
    try {
      var r = await fetch(API + '/inertia');
      if (!r.ok) throw new Error('HTTP ' + r.status);
      var data = await r.json();
      state.rows = data.assets || [];
      state.families = data.families || {};
      renderSummary(data);
      renderTable();
      renderFamilies();
      renderPinLog(data.pin_log);
    } catch (e) {
      setText('in-status', 'indisponible (' + e.message + ')');
    }
  }

  async function loadFlows() {
    try {
      var r = await fetch(API + '/organisation/flows');
      if (!r.ok) throw new Error(r.status === 404 ? 'pas encore calculé' : 'HTTP ' + r.status);
      state.flows = await r.json();
      renderFlows(state.flows);
    } catch (e) {
      setText('in-flow-note', 'Sens des flux : ' + e.message + '.');
    }
  }

  window.addEventListener('DOMContentLoaded', function () {
    if (!document.getElementById('inertia-section')) return;
    var f = document.getElementById('in-filter'), q = document.getElementById('in-query');
    if (f) f.addEventListener('change', function () { state.filter = f.value; renderTable(); });
    if (q) q.addEventListener('input', function () { state.query = q.value.trim().toLowerCase(); renderTable(); });
    loadInertia();
    loadFlows();
    setInterval(loadInertia, 5 * 60 * 1000);                // une lecture par scan suffit (toutes les 30 min)
    var resizeTimer = null;
    window.addEventListener('resize', function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () { if (state.flows) renderFlows(state.flows); }, 200);
    });
  });
})();
