/**
 * console.js — bandeau-pouls et Console à onglets du dashboard (templates/dashboard_analyses.html).
 *
 *   GeoConsole.init()      monte le bandeau et la Console, restaure l'état (ouverte, taille, onglet)
 *   GeoConsole.refresh()   actualise le bandeau, et l'onglet visible si la Console est ouverte
 *   GeoConsole.toggle()    ouvre / ferme
 *
 * Le bandeau (une ligne, toujours visible) donne : niveau OMEGA, stress composite des flux, signaux faibles actifs,
 * et les deux meilleurs et deux pires cours du jour parmi les grands indices (MarketPulse.pickMovers), chacun avec
 * l'âge de son relevé. La Console (tiroir qui POUSSE la grille, jamais ne la recouvre) porte quatre onglets : Veille,
 * Marchés, Signaux & événements, Flux stratégiques. Un seul onglet est chargé à la fois.
 *
 * Vérité des données : une valeur absente s'affiche « n/d », jamais 0 ni « neutre » ; un relevé daté dit son âge ; un
 * score statique est marqué comme tel. Dépend des globales de la page : fetchCached, fetchArticlesCached, escHtml, _tr,
 * _riskBadgeCls, relTime, et de MarketPulse (market_pulse.js) et SignalsView (signals_view.js).
 */
(function (global) {
  'use strict';

  const MP = global.MarketPulse;
  const SV = global.SignalsView;
  const SIZES = [240, 480];                       // hauteurs de la Console (px)
  const TABS = ['news', 'markets', 'signals', 'flux'];
  const POL_COLOR = { pos: '#64f0c8', neup: '#44ccff', neun: '#ffb84c', neg: '#ff5f63' };
  const POL_LABEL = { pos: 'POS', neup: 'N+', neun: 'N−', neg: 'NÉG' };

  // Secteurs et leurs symboles : une requête de cours par symbole (pas de point d'entrée par lot à ce jour)
  const SECTOR_TICKERS = {
    'ÉNERGIE':      ['CL=F', 'BZ=F', 'NG=F', 'XLE', 'XOM', 'TTE', 'BP', 'SLB'],
    'MATÉRIAUX':    ['GC=F', 'SI=F', 'HG=F', 'URA', 'LIT', 'REMX', 'FCX', 'NEM', 'AA'],
    'ALIMENTATION': ['ZC=F', 'ZW=F', 'ZS=F', 'DBA', 'MOO', 'ADM', 'BG', 'DE'],
    'FUTURES':      ['GC=F', 'SI=F', 'CL=F', 'BZ=F', 'NG=F', 'HG=F', 'PL=F', 'PA=F'],
    'OBLIGATIONS':  ['^TNX', '^TYX', 'TLT', 'IEF', 'HYG'],
    'ARMEMENT':     ['ITA', 'XAR', 'PPA', 'LMT', 'RTX', 'NOC', 'BA', 'LHX'],
    'TECHNOLOGIE':  ['QQQ', 'VGT', 'SOXX', 'NVDA', 'AAPL', 'MSFT', 'AMD'],
    'SANTÉ':        ['XLV', 'IBB', 'JNJ', 'PFE', 'UNH', 'ABBV', 'MRK']
  };
  const SECTOR_KEYS = { 'ÉNERGIE': 'sector_energy', 'MATÉRIAUX': 'sector_materials', 'ALIMENTATION': 'sector_food', 'FUTURES': 'sector_futures',
                        'OBLIGATIONS': 'sector_bonds', 'ARMEMENT': 'sector_defense', 'TECHNOLOGIE': 'sector_tech', 'SANTÉ': 'sector_health' };

  const TYPE_COLORS = {
    conflict_escalation: '#ff5f63', diplomatic_crisis: '#ff8a50', sanctions_pressure: '#ffb84c', social_unrest: '#44ccff',
    market_shock: '#a855f7', energy_crisis: '#fb923c', political_crisis: '#e879f9', election: '#c4b5fd', radio_surge_maritime: '#22d3ee', radio_surge_aviation: '#38bdf8',
    radio_surge_military: '#f472b6', radio_surge_utility: '#94a3b8', radio_surge_amateur: '#6ee7b7'
  };
  const TYPE_SHORT = {
    conflict_escalation: 'CONFLIT', diplomatic_crisis: 'DIPLO', sanctions_pressure: 'SANCT.', social_unrest: 'UNREST',
    market_shock: 'MARCHÉ', energy_crisis: 'ÉNERGIE', political_crisis: 'POLIT.', election: 'ÉLECT.', radio_surge_maritime: 'SDR-MER', radio_surge_aviation: 'SDR-AIR',
    radio_surge_military: 'SDR-MIL', radio_surge_utility: 'SDR-UTL', radio_surge_amateur: 'SDR-HAM'
  };

  const state = { open: false, size: 0, tab: 'news', prevMovers: { top: [], worst: [] }, news: [], newsPol: 'all', newsSrc: '',
                  marketChip: 'indices', watchlist: [], loaded: {} };

  // ── Utilitaires ────────────────────────────────────────────────────────────
  const $ = function (id) { return document.getElementById(id); };
  const t = function (key, fb, vars) { return typeof global._tr === 'function' ? global._tr(key, fb, vars) : fb; };
  const esc = function (s) { return global.escHtml(s); };
  const NA = function () { return t('analyses.markets_na', 'n/d'); };
  const num = function () { return MP.numOrNull.apply(null, arguments); };

  function store(value) {
    try {
      if (value === undefined) return JSON.parse(localStorage.getItem('geopol_console') || 'null');
      localStorage.setItem('geopol_console', JSON.stringify(value));
    } catch (e) { /* stockage indisponible */ }
    return null;
  }
  function persist() { store({ open: state.open, size: state.size, tab: state.tab }); }

  function ageText(age) {
    if (!age) return '';
    return t('analyses.age_' + age.unit, { min: 'il y a {n} min', h: 'il y a {n} h', d: 'il y a {n} j' }[age.unit], { n: age.n });
  }
  function safeHref(u) { return /^https?:\/\//i.test(String(u || '')) ? String(u) : ''; }
  function changeHtml(chg) {
    if (chg === null) return '<span class="cs-na">' + esc(NA()) + '</span>';
    const color = chg > 0 ? '#4ade80' : chg < 0 ? '#ff5f63' : 'var(--dim)';
    const arrow = chg > 0 ? '▲' : chg < 0 ? '▼' : '◆';
    return '<span style="color:' + color + '"><span class="cs-arrow">' + arrow + '</span>' + (chg > 0 ? '+' : '') + chg.toFixed(2) + '%</span>';
  }
  function priceText(p) { return p === null ? NA() : p.toLocaleString('fr-FR', { maximumFractionDigits: 2 }); }
  function empty(key, fb) { return '<div class="empty-state">' + esc(t(key, fb)) + '</div>'; }

  // ── Bandeau-pouls ──────────────────────────────────────────────────────────
  function setPulse(id, labelKey, labelFb, valueHtml, title) {
    const el = $(id);
    if (!el) return;
    el.innerHTML = '<span class="pulse-k">' + esc(t(labelKey, labelFb)) + '</span> ' + valueHtml;
    if (title !== undefined) el.title = title;
  }

  function refreshPulse() {
    // OMEGA : niveau publié par le balayage ; absent = n/d (jamais « STABLE » par défaut)
    global.fetchCached('/api/omega/situation?sparkline_hours=24', 60000, 15000).then(function (d) {
      const level = d && d.risk_level ? String(d.risk_level) : null;
      const age = MP.ageOf(d && d.ds_agent_report && d.ds_agent_report.timestamp);
      setPulse('pulse-omega', 'analyses.pulse_omega', 'OMEGA',
        level ? '<b class="badge ' + global._riskBadgeCls(level) + '">' + esc(level) + '</b>' : '<b class="cs-na">' + esc(NA()) + '</b>',
        level ? (age ? t('analyses.pulse_omega_title', 'Niveau du dernier balayage OMEGA · rapport {age}', { age: ageText(age) }) : '') : t('analyses.pulse_unavailable', 'Non disponible'));
    }).catch(function () { setPulse('pulse-omega', 'analyses.pulse_omega', 'OMEGA', '<b class="cs-na">' + esc(NA()) + '</b>'); });

    // Stress composite des flux : sans aucune source disponible le score publié vaut 0 ; ce n'est pas une mesure
    global.fetchCached('/flux-strategiques/api/stress-index', 120000, 20000).then(function (d) {
      const dq = d && d.data_quality;
      const score = d && d.success !== false ? num(d.score) : null;
      const ok = score !== null && dq && dq.available_sources > 0;
      const age = MP.ageOf(d && d.timestamp);
      setPulse('pulse-stress', 'analyses.pulse_stress', 'STRESS',
        ok ? '<b>' + Math.round(score) + '</b><span class="pulse-sub">/100 ' + esc(d.level || '') + '</span>' : '<b class="cs-na">' + esc(NA()) + '</b>',
        ok ? t('analyses.pulse_stress_title', 'Stress composite des flux · {n}/{total} sources disponibles · {age}',
               { n: dq.available_sources, total: dq.total_sources, age: ageText(age) })
           : t('analyses.pulse_stress_none', 'Aucune source disponible : pas de score'));
    }).catch(function () { setPulse('pulse-stress', 'analyses.pulse_stress', 'STRESS', '<b class="cs-na">' + esc(NA()) + '</b>'); });

    // Signaux faibles : nombre d'écarts actifs (jour en cours : partiel)
    global.fetchCached('/signals/api/signals', 120000, 15000).then(function (d) {
      if (!d || d.success === false) throw new Error('signals');
      if (d.warming) {
        setPulse('pulse-signals', 'analyses.pulse_signals', 'SIGNAUX', '<b class="cs-na">' + esc(t('analyses.pulse_warming', 'préparation')) + '</b>');
        return;
      }
      const n = (d.events || []).length;
      setPulse('pulse-signals', 'analyses.pulse_signals', 'SIGNAUX', '<b>' + n + '</b>',
        t('analyses.pulse_signals_title', 'Écarts statistiques actifs (le jour en cours est partiel)'));
    }).catch(function () { setPulse('pulse-signals', 'analyses.pulse_signals', 'SIGNAUX', '<b class="cs-na">' + esc(NA()) + '</b>'); });

    // Deux meilleurs et deux pires cours du jour, parmi les grands indices
    global.fetchCached('/economic/api/markets/indices', 60000, 45000).then(function (resp) {
      const items = Array.isArray(resp) ? resp : (resp && resp.data) || [];
      const r = MP.pickMovers(items, { prev: state.prevMovers });
      state.prevMovers = { top: r.top.map(function (q) { return q.symbol; }), worst: r.worst.map(function (q) { return q.symbol; }) };
      const el = $('pulse-movers');
      if (!el) return;
      const all = r.top.concat(r.worst);
      if (!all.length) { el.innerHTML = '<span class="pulse-k">' + esc(t('analyses.pulse_quotes', 'COURS')) + '</span> <b class="cs-na">' + esc(NA()) + '</b>'; return; }
      const ages = all.map(function (q) { return MP.ageOf(q.cachedAt); }).filter(Boolean);
      const oldest = ages.sort(function (a, b) { return ageMin(b) - ageMin(a); })[0] || null;
      el.innerHTML = all.map(function (q) {
        const a = MP.ageOf(q.cachedAt);
        return '<span class="pulse-quote" title="' + esc(q.symbol + (a ? ' · ' + ageText(a) : '')) + '"><span class="pulse-name">' + esc(q.name) + '</span> ' + changeHtml(q.change) + '</span>';
      }).join('') +
        '<span class="pulse-age' + (MP.isStale(oldest) ? ' stale' : '') + '" title="' + esc(t('analyses.pulse_quotes_title',
          'Classement parmi {n} grands indices cotés sur {total} suivis ; âge du relevé le plus ancien', { n: r.candidates, total: r.universe })) + '">' +
        esc(oldest ? ageText(oldest) : '') + '</span>';
    }).catch(function () {
      const el = $('pulse-movers');
      if (el) el.innerHTML = '<span class="pulse-k">' + esc(t('analyses.pulse_quotes', 'COURS')) + '</span> <b class="cs-na">' + esc(NA()) + '</b>';
    });
  }
  function ageMin(a) { return a.unit === 'min' ? a.n : a.unit === 'h' ? a.n * 60 : a.n * 1440; }

  // ── Onglet Veille ──────────────────────────────────────────────────────────
  function loadNews() {
    return global.fetchArticlesCached(40).then(function (data) {
      const arts = (data && data.articles) || (Array.isArray(data) ? data : []);
      state.news = arts;
      renderNews();
    }).catch(function () { const el = $('console-news'); if (el) el.innerHTML = empty('analyses.markets_unavailable', 'NON DISPONIBLE'); });
  }

  function renderNews() {
    const el = $('console-news');
    if (!el) return;
    const src = state.newsSrc.trim().toLowerCase();
    const rows = state.news.map(function (a) { return { a: a, score: num(a.sentiment_score) }; }).filter(function (r) {
      const pol = MP.polarityOf(r.score);
      if (state.newsPol === 'na' ? pol !== null : state.newsPol !== 'all' && pol !== state.newsPol) return false;
      return !src || String(r.a.source || r.a.feed_name || '').toLowerCase().indexOf(src) >= 0;
    });
    const count = $('console-news-count');
    if (count) count.textContent = rows.length + ' / ' + state.news.length;
    if (!state.news.length) { el.innerHTML = empty('analyses.markets_unavailable', 'NON DISPONIBLE'); return; }
    if (!rows.length) { el.innerHTML = empty('analyses.news_none', 'Aucun article ne correspond au filtre'); return; }
    el.innerHTML = rows.map(function (r) {
      const a = r.a, pol = MP.polarityOf(r.score), color = pol ? POL_COLOR[pol] : null;
      const href = safeHref(a.link || a.url);
      const title = esc(a.title || '—');
      const link = href ? '<a href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + title + '</a>' : '<span>' + title + '</span>';
      return '<div class="cn-row">' +
        '<span class="cn-pol" style="' + (color ? 'color:' + color + ';border-color:' + color : '') + '" title="' + esc(r.score === null ? NA() : r.score.toFixed(2)) + '">' + esc(pol ? POL_LABEL[pol] : NA()) + '</span>' +
        '<div class="cn-main">' + link + '<div class="cn-meta">' + esc(a.source || a.feed_name || '—') + ' · ' + esc(global.relTime(a.pub_date || a.published_at)) +
        ' · <span class="cn-score">' + esc(r.score === null ? NA() : r.score.toFixed(2)) + '</span></div></div></div>';
    }).join('');
  }

  // ── Onglet Marchés ─────────────────────────────────────────────────────────
  function chipsHtml() {
    const chips = [['indices', t('analyses.markets_chip_indices', 'INDICES')]];
    if (state.watchlist.length) chips.push(['list', t('analyses.markets_chip_list', 'MA LISTE')]);
    Object.keys(SECTOR_TICKERS).forEach(function (k) { chips.push([k, t('analyses.' + SECTOR_KEYS[k], k)]); });
    return chips.map(function (c) {
      return '<button type="button" class="cs-chip' + (state.marketChip === c[0] ? ' on' : '') + '" data-chip="' + esc(c[0]) + '" aria-pressed="' + (state.marketChip === c[0]) + '">' + esc(c[1]) + '</button>';
    }).join('');
  }

  function marketRow(name, sub, price, chg, ageHtml, title) {
    const chart = /^[A-Za-z0-9^.=\-]{1,20}$/.test(title || '')
      ? ' <a class="cm-chart" href="/economic/markets/chart/' + encodeURIComponent(title) + '" target="_blank" rel="noopener" title="' + esc(t('analyses.markets_chart_title', 'Graphique en chandeliers')) + '">↗</a>' : '';
    return '<div class="cm-row" title="' + esc(title || '') + '"><span class="cm-name">' + esc(name) + (sub ? ' <i>' + esc(sub) + '</i>' : '') + chart + '</span>' +
      '<span class="cm-spark" data-sym="' + esc(title || '') + '"></span><span class="cm-px">' + esc(priceText(price)) + '</span><span class="cm-chg">' + changeHtml(chg) + '</span><span class="cm-age">' + (ageHtml || '') + '</span></div>';
  }

  // ── Mini-courbes : lues dans l'archive de prix quotidiens (un appel groupé par rendu), jamais en direct chez yFinance ──
  const SPARK_SYM = /^[A-Za-z0-9^.=\-]{1,20}$/;

  function sparkSvg(series) {
    const g = MP.sparkGeometry(series.points, 84, 20, 2);
    if (!g) return '';
    const color = g.up === null ? '#8a9aa0' : g.up ? '#4ade80' : '#ff5f63';
    const first = series.points[0], last = series.points[series.points.length - 1];
    const chg = series.change_pct === null || series.change_pct === undefined ? NA() : (series.change_pct > 0 ? '+' : '') + series.change_pct.toFixed(1) + ' %';
    const title = t('analyses.spark_title', '{n} séances : {chg} ({from} → {to})', { n: series.n, chg: chg, from: first.d, to: last.d }) +
      (series.partial_last ? ' · ' + t('analyses.spark_partial', 'séance du jour provisoire') : '');
    return '<svg class="spark" width="84" height="20" viewBox="0 0 84 20" role="img" aria-label="' + esc(title) + '"><title>' + esc(title) + '</title>' +
      '<path d="' + g.path + '" fill="none" stroke="' + color + '" stroke-width="1.4" stroke-linejoin="round"/>' +
      '<circle cx="' + g.last.x + '" cy="' + g.last.y + '" r="2.2" fill="' + (g.last.partial ? 'none' : color) + '" stroke="' + color + '" stroke-width="1"/></svg>';
  }

  function loadSparks(root) {
    if (!root) return;
    const cells = Array.prototype.slice.call(root.querySelectorAll('.cm-spark'));
    const syms = Array.from(new Set(cells.map(function (c) { return c.dataset.sym; }).filter(function (x) { return SPARK_SYM.test(x || ''); })));
    if (!syms.length) return;
    const chunks = [];
    for (let i = 0; i < syms.length; i += 20) chunks.push(syms.slice(i, i + 20));
    Promise.all(chunks.map(function (c) {
      return fetch('/economic/api/markets/sparklines?symbols=' + encodeURIComponent(c.join(',')) + '&sessions=20')
        .then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
    })).then(function (answers) {
      const series = {};
      let ok = false;
      answers.forEach(function (d) { if (d && d.success) { ok = true; Object.assign(series, d.series); } });
      cells.forEach(function (cell) {
        if (!root.contains(cell)) return;                 // le rendu a été remplacé entre-temps
        const sp = series[cell.dataset.sym];
        if (!ok || sp === undefined) { cell.title = t('analyses.spark_unavailable', 'Archive de prix indisponible'); return; }   // rien n'est inventé : cellule vide
        if (sp === null) { cell.innerHTML = '<span class="cs-na">' + esc(NA()) + '</span>'; cell.title = t('analyses.spark_none', 'Historique non archivé'); return; }
        cell.innerHTML = sparkSvg(sp);
      });
    });
  }

  function renderMarkets() {
    const chips = $('console-market-chips');
    if (chips) chips.innerHTML = chipsHtml();
    const el = $('console-markets');
    if (!el) return;
    const chip = state.marketChip;
    el.innerHTML = '<div class="empty-state"><span class="spinner"></span></div>';
    if (chip === 'indices') {
      global.fetchCached('/economic/api/markets/indices', 60000, 45000).then(function (resp) {
        const items = Array.isArray(resp) ? resp : (resp && resp.data) || [];
        const priced = [], unpriced = [];
        items.forEach(function (i) {
          const price = num(i.current_price, i.value, i.price, i.last);
          (price !== null && price > 0 ? priced : unpriced).push(i);
        });
        el.innerHTML = '<div class="cm-head"><span>' + esc(t('analyses.markets_h_name', 'INDICE')) + '</span><span>' + esc(t('analyses.markets_h_trend', 'TENDANCE')) + '</span><span>' + esc(t('analyses.markets_h_last', 'DERNIER')) + '</span><span>Δ</span><span>' +
          esc(t('analyses.markets_h_age', 'RELEVÉ')) + '</span></div>' +
          (priced.map(function (i) {
            const q = MP.quoteOf(i), price = num(i.current_price, i.value, i.price, i.last), chg = num(i.change_pct, i.change_percent);
            const a = MP.ageOf(i.cached_at || i.last_updated);
            return marketRow(i.name || i.symbol, i.region, price, q ? q.change : chg, a ? '<span class="' + (MP.isStale(a) ? 'stale' : '') + '">' + esc(ageText(a)) + '</span>' : '', i.symbol);
          }).join('') || empty('analyses.markets_unavailable', 'NON DISPONIBLE')) +
          (unpriced.length ? '<div class="cm-foot">' + esc(t('analyses.markets_unpriced', '{n} indice(s) sans cours : n/d', { n: unpriced.length })) + '</div>' : '');
        loadSparks(el);
      }).catch(function () { el.innerHTML = empty('analyses.markets_unavailable', 'NON DISPONIBLE'); });
    } else if (chip === 'list') {
      el.innerHTML = state.watchlist.map(function (r) { return marketRow(r.name, '', r.price, r.change, '', r.symbol); }).join('') || empty('analyses.markets_unavailable', 'NON DISPONIBLE');
      loadSparks(el);
    } else {
      const syms = SECTOR_TICKERS[chip] || [];
      fetch('/economic/api/markets/quotes?symbols=' + encodeURIComponent(syms.join(',')))
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) {
          if (state.marketChip !== chip) return;     // l'utilisateur a changé de pastille entre-temps
          const quotes = d && d.success ? d.quotes : {};
          const rows = syms.map(function (sym) {
            const q = quotes[sym.toUpperCase()];
            if (!q || !q.success) return '';
            const a = MP.ageOf(q.fetched_at);
            return marketRow(sym, q.currency && q.currency !== 'USD' ? q.currency : '', num(q.price), num(q.change_pct),
              a ? '<span class="' + (MP.isStale(a) ? 'stale' : '') + '">' + esc(ageText(a)) + '</span>' : '', sym);
          }).filter(Boolean);
          el.innerHTML = rows.length ? rows.join('') : empty('analyses.markets_unavailable', 'NON DISPONIBLE');
          loadSparks(el);
        }).catch(function () { if (state.marketChip === chip) el.innerHTML = empty('analyses.markets_unavailable', 'NON DISPONIBLE'); });
    }
  }

  const quoteCache = {};
  function quote(symbol) {
    const c = quoteCache[symbol], now = Date.now();
    if (c && now - c.ts < 60000) return Promise.resolve(c.data);
    return fetch('/economic/api/markets/quote/' + encodeURIComponent(symbol), { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { if (d && d.success) { quoteCache[symbol] = { data: d, ts: now }; return d; } return null; })
      .catch(function () { return null; });
  }

  function searchTicker() {
    const inp = $('console-market-search');
    const sym = inp && inp.value.trim().toUpperCase();
    if (!sym) return;
    state.marketChip = '';
    const chips = $('console-market-chips');
    if (chips) chips.innerHTML = chipsHtml();
    const el = $('console-markets');
    el.innerHTML = '<div class="empty-state"><span class="spinner"></span></div>';
    quote(sym).then(function (q) {
      const a = q ? MP.ageOf(q.fetched_at) : null;
      el.innerHTML = q ? marketRow(sym, q.currency && q.currency !== 'USD' ? q.currency : '', num(q.price), num(q.change_pct),
                                   a ? '<span class="' + (MP.isStale(a) ? 'stale' : '') + '">' + esc(ageText(a)) + '</span>' : '', sym)
                       : '<div class="empty-state" style="color:var(--danger)">' + esc(t('analyses.market_not_found', 'NON TROUVÉ')) + ' : ' + esc(sym) + '</div>';
      loadSparks(el);
    });
  }

  function loadMarkets() {
    return global.fetchCached('/economic/api/watchlist/my?with_prices=true', 60000, 20000).then(function (wl) {
      const list = Array.isArray(wl) ? wl : (wl && (wl.data || wl.indices)) || [];
      // Variation en % uniquement : le champ `change` des listes de suivi peut être une variation absolue, jamais un pourcentage
      state.watchlist = list.map(function (i) {
        return { symbol: i.symbol || i.name || '—', name: i.name || i.symbol || '—', price: num(i.price, i.value, i.current_price, i.last), change: num(i.change_percent, i.change_pct) };
      }).filter(function (r) { return r.price !== null; });
    }).catch(function () { state.watchlist = []; }).then(renderMarkets);
  }

  // ── Onglet Signaux & événements : deux colonnes, jamais fusionnées (aucune clé commune entre les deux sources) ─────
  const TREND_GLYPH = { new: '✦', rising: '▲', steady: '■', falling: '▼' };
  const TREND_FB = { new: 'Nouveau : {h} signaux en 24 h, aucun les 7 jours précédents', rising: 'En hausse : {h} signaux en 24 h contre {p} sur les 7 jours précédents',
                     steady: 'Stable : {h} signaux en 24 h contre {p} sur les 7 jours précédents', falling: 'En baisse : {h} signaux en 24 h contre {p} sur les 7 jours précédents' };
  const LEVEL_FB = { major: 'MAJEUR', moderate: 'MODÉRÉ', minor: 'MINEUR' };
  const SIGLVL_FB = { extreme: 'EXTRÊME', active: 'ACTIF', watch: 'SURVEILLANCE' };

  function pill(text, cls, title) { return '<span class="cs-pill ' + cls + '"' + (title ? ' title="' + esc(title) + '"' : '') + '>' + esc(text) + '</span>'; }
  function fmtKm(km) { return km.toLocaleString('fr-FR') + ' km'; }
  function ageHtml(age) { return '<span class="ce-age">' + esc(age ? ageText(age) : NA()) + '</span>'; }
  function trendHtml(ev) {
    const tr = SV.trendOf(ev);
    return tr ? '<span class="ce-trend ' + tr.state + '" title="' + esc(t('analyses.sig_trend_' + tr.state, TREND_FB[tr.state], { h: tr.h24, p: tr.prev7d })) + '">' + TREND_GLYPH[tr.state] + '</span>' : '<span class="ce-trend"></span>';
  }

  // Repère de souveraineté du lieu (règle de l'auteur du 29/11/2026, addendum 122) : sépare le de jure du de facto ; le
  // pays compté (rattachement) ne change pas avec lui
  function sovereigntyPill(ev) {
    const s = ev && ev.sovereignty;
    if (!s) return '';
    const list = function (a) { return Array.isArray(a) && a.length ? a.join(', ') : null; };
    const lines = [
      t('analyses.sov_de_jure', 'De jure') + ' : ' + (list(s.de_jure_names) || t('analyses.sov_disputed', 'disputé')),
      t('analyses.sov_de_facto', 'De facto') + ' : ' + (list(s.de_facto_names) || NA())
    ];
    if (list(s.claimant_names)) lines.push(t('analyses.sov_claimants', 'Revendiqué par') + ' : ' + list(s.claimant_names));
    if (list(s.attached_to_names)) lines.push(t('analyses.sov_attached', 'Compté pour') + ' : ' + list(s.attached_to_names));
    if (s.note) lines.push(s.note);
    return ' ' + pill('⚑ ' + t('analyses.sov_pill', 'souveraineté'), 'sov', lines.join('\n'));
  }

  function newsRow(ev) {
    const color = TYPE_COLORS[ev.type] || '#888', badge = TYPE_SHORT[ev.type] || String(ev.type || '').toUpperCase().slice(0, 6);
    const nv = SV.newsView(ev), loc = String(ev.location || 'Global').replace(/^Global$/, '—');
    return '<div class="ce-row" title="' + esc(ev.label || badge) + '"><span class="ce-badge" style="background:' + color + '20;color:' + color + '">' + esc(badge) + '</span>' +
      '<span class="ce-label">' + esc(ev.label || loc) + '</span><span class="ce-loc">' + esc(loc) + sovereigntyPill(ev) + '</span>' +
      '<span class="ce-plaus" title="' + esc(t('analyses.sig_plaus_title', "Estimation d'un modèle de langage (0 à 1), pas une probabilité")) + '">' +
      esc(nv.plausibility === null ? NA() : nv.plausibility.toFixed(2)) + ' <i>' + esc(t('analyses.sig_llm', 'modèle')) + '</i></span>' +
      '<span class="ce-sigs">' + (nv.articleCount !== null ? esc(t('analyses.sig_articles', '{n} art.', { n: nv.articleCount })) : '') + '</span>' +
      ageHtml(SV.eventAge(ev)) + trendHtml(ev) + '</div>';
  }

  function radioRow(ev) {
    const v = SV.radioView(ev), color = TYPE_COLORS[ev.type] || '#94a3b8';
    // Zone et rayon tels que le module SDR les publie, côte à côte (aucun seuil, aucune correction du dashboard)
    const where = v.zone ? v.zone + ' (± ' + (v.confKm !== null ? fmtKm(v.confKm) : NA()) + ')' : t('analyses.sig_not_triangulated', 'non triangulée');
    return '<div class="ce-row ce-radio" title="' + esc(ev.label || '') + '"><span class="ce-badge" style="background:' + color + '20;color:' + color + '">' + esc(TYPE_SHORT[ev.type] || v.category.toUpperCase()) + '</span>' +
      '<span class="ce-freq">' + esc(v.freqKhz === null ? NA() : v.freqKhz.toLocaleString('fr-FR') + ' kHz') + '</span>' +
      pill(v.level ? t('analyses.sig_level_' + v.level, LEVEL_FB[v.level]) : NA(), 'lvl-' + (v.level || 'na'), t('analyses.sig_level_title', "Niveau du dernier relevé (le libellé de l'événement garde celui de sa création)")) +
      '<span class="ce-ratio" title="' + esc(t('analyses.sig_ratio_title', 'Rapport au niveau de base')) + '">' + esc(v.ratio === null ? NA() : '×' + v.ratio) + '</span>' +
      '<span class="ce-sigs">' + (v.stations !== null ? esc(t('analyses.sig_stations', '{n} stations', { n: v.stations })) : '') + '</span>' +
      '<span class="ce-where">' + esc(where) + '</span>' + ageHtml(SV.eventAge(ev)) + trendHtml(ev) + '</div>';
  }

  function renderEvents(d) {
    const el = $('console-events'), cnt = $('console-events-count');
    if (!el) return;
    if (!d || !Array.isArray(d.events) || !d.events.length) {
      if (cnt) cnt.textContent = '0';
      el.innerHTML = empty('analyses.bp_no_event', 'AUCUN EVENT ACTIF');
      return;
    }
    const wasOpen = !!(el.querySelector('details') && el.querySelector('details').open);
    const total = num(d.summary && d.summary.total_active);
    if (cnt) cnt.textContent = d.events.length + (total !== null ? ' / ' + total : '');
    const parts = SV.splitEvents(d.events);
    // Les événements d'actualité les plus forts : le résumé les donne même quand la liste (récente) n'est que de la radio
    const listed = new Set(parts.news.map(function (e) { return e.label; }));
    const tops = ((d.summary && d.summary.top_events) || []).filter(function (e) { return SV.familyOf(e.type) === 'news' && !listed.has(e.label); });
    const news = tops.concat(parts.news);
    const byLevel = { major: 0, moderate: 0, minor: 0 };
    parts.radio.forEach(function (e) { const v = SV.radioView(e); if (v.level) byLevel[v.level]++; });
    el.innerHTML =
      (news.length ? news.map(newsRow).join('') : '<div class="empty-state">' + esc(t('analyses.sig_no_news', "Aucun événement d'actualité actif")) + '</div>') +
      (parts.radio.length ? '<details class="cs-radio"' + (wasOpen ? ' open' : '') + '><summary>' + esc(t('analyses.sig_radio_group', 'Anomalies radio HF')) + ' · ' + parts.radio.length +
        ' <i>(' + esc(t('analyses.sig_radio_levels', '{a} majeures · {b} modérées · {c} mineures', { a: byLevel.major, b: byLevel.moderate, c: byLevel.minor })) + ')</i></summary>' +
        parts.radio.map(radioRow).join('') + '</details>' : '');
  }

  function signalRow(e) {
    const v = SV.signalView(e);
    const arrow = v.direction === 'down' ? '▼' : v.direction === 'up' ? '▲' : '';
    const z = v.z === null ? NA() : (v.z > 0 ? '+' : '') + v.z.toFixed(1);
    return '<div class="cg-row"><div class="cg-head">' + pill(v.level ? t('analyses.sig_lvl_' + v.level, SIGLVL_FB[v.level] || v.level.toUpperCase()) : NA(), 'slvl-' + (v.level || 'na')) +
      '<span class="cg-label">' + esc(v.label || NA()) + '</span><span class="cg-z" title="' + esc(t('analyses.sig_z_title', 'Écart robuste à la médiane de référence (z)')) + '">' + esc(arrow + ' z ' + z) + '</span></div>' +
      '<div class="cg-sub">' + esc(v.subject || '') + (v.partial ? ' ' + pill(t('analyses.sig_partial', 'jour partiel'), 'warn', t('analyses.sig_partial_title', 'Le jour en cours est incomplet : la lecture peut changer')) : '') +
      (v.derived ? ' ' + pill(t('analyses.sig_derived', 'dérivé'), 'dim', t('analyses.sig_derived_title', "Indice dérivé : il recombine d'autres mesures et ne confirme aucun autre signal")) : '') + '</div>' +
      (v.method ? '<details class="cg-more"><summary>' + esc(t('analyses.sig_method', 'Méthode et limites')) + '</summary><div>' + esc(v.method) + '</div>' +
        (v.floored ? '<div>' + esc(t('analyses.sig_floored', "Écart plancher appliqué : la dispersion de référence est trop faible pour s'y fier telle quelle.")) + '</div>' : '') +
        (v.limits.length ? '<ul>' + v.limits.map(function (l) { return '<li>' + esc(l) + '</li>'; }).join('') + '</ul>' : '') + '</details>' : '') + '</div>';
  }

  function renderSignals(d) {
    const el = $('console-signals'), cnt = $('console-signals-count');
    if (!el) return;
    if (!d || d.success === false) { if (cnt) cnt.textContent = ''; el.innerHTML = empty('analyses.markets_unavailable', 'NON DISPONIBLE'); return; }
    if (d.warming) { if (cnt) cnt.textContent = ''; el.innerHTML = empty('analyses.sig_warming', 'Mesures en préparation'); return; }
    const list = d.events || [];
    if (cnt) cnt.textContent = String(list.length);
    el.innerHTML = list.length ? list.map(signalRow).join('') : empty('analyses.sig_none', 'Aucun écart actif');
  }

  function loadSignals() {
    const events = global.fetchCached('/oracle/events?limit=40', 120000, 60000).then(renderEvents)
      .catch(function () { const el = $('console-events'); if (el) el.innerHTML = empty('analyses.markets_unavailable', 'NON DISPONIBLE'); });
    const signals = global.fetchCached('/signals/api/signals', 120000, 15000).then(renderSignals)
      .catch(function () { renderSignals(null); });
    return Promise.all([events, signals]);
  }

  // ── Onglet Flux stratégiques : stress composite, puis matériaux ─────────────────────────────────────────
  const STRESS_COMPONENTS = [['vix', 'Fear & Greed crypto'], ['yield_curve', 'Courbe des taux (10 ans − 2 ans)'], ['gdelt_tone', 'Ton GDELT (relations entre pays-clés)'], ['volatility', 'Volatilité des matériaux']];

  function stressHtml(d) {
    const dq = d && d.data_quality;
    const score = d && d.success !== false ? num(d.score) : null;
    const ok = score !== null && !(dq && dq.available_sources === 0);
    const age = MP.ageOf(d && d.timestamp);
    const head = ok
      ? '<b>' + Math.round(score) + '</b><span class="pulse-sub">/100 ' + esc(d.level || '') + '</span> <span class="cs-dim">· ' +
        esc(t('analyses.flux_stress_sources', '{n}/{total} sources', { n: dq ? dq.available_sources : '?', total: dq ? dq.total_sources : '?' })) + (age ? ' · ' + esc(ageText(age)) : '') + '</span>'
      : '<b class="cs-na">' + esc(NA()) + '</b> <span class="cs-dim">· ' + esc(t('analyses.pulse_stress_none', 'Aucune source disponible : pas de score')) + '</span>';
    const comps = d && d.components ? STRESS_COMPONENTS.map(function (c) {
      const comp = d.components[c[0]], v = comp && comp.available ? num(comp.normalized) : null;
      return '<div class="cf-row cf-sub"><span class="cf-name">' + esc(t('analyses.flux_stress_c_' + c[0], c[1])) + '</span><span>' + esc(v === null ? NA() : Math.round(v)) + '</span></div>';
    }).join('') : '';
    return '<div class="cf-stress"><div class="cs-title">' + esc(t('analyses.flux_stress_title', 'STRESS COMPOSITE DES FLUX')) + '</div><div class="cf-stress-head">' + head + '</div>' + comps + '</div>';
  }

  // ── Alertes des flux : lues dans la table du générateur (`/api/alerts`), avec l'état du générateur (`/api/alerts/status`) ──
  // « Aucune alerte » n'a de sens que si le générateur a tourné récemment : sans cela, le vide est indiscernable d'une panne.
  const ALERT_SRC = { RSS_INTERNAL: 'RSS', GDELT: 'GDELT', GDELT_SYNTHESIS: 'GDELT Σ', PRICE: 'PRIX', PRIX: 'PRIX', RISK: 'RISQUE', RISK_SCORE: 'RISQUE' };
  const SEV_FB = { critical: 'CRITIQUE', high: 'ÉLEVÉE' };

  function generatorHtml(st) {
    const parts = [];
    const lr = st && st.success !== false ? st.last_run : null;
    if (!st || st.success === false) return '<div class="cf-gen warn">' + esc(t('analyses.flux_gen_unknown', "État du générateur non disponible")) + '</div>';
    if (!lr) return '<div class="cf-gen warn">' + esc(t('analyses.flux_gen_none', 'Générateur : aucun passage enregistré')) + '</div>';
    const age = MP.ageOf(lr.at);
    parts.push(esc(t('analyses.flux_gen_last', 'Générateur : dernier passage {age}', { age: age ? ageText(age) : NA() })));
    const bad = st.stale === true || !!lr.error;
    if (bad) parts.push('<b>' + esc(lr.error ? t('analyses.flux_gen_failed', 'en échec') : t('analyses.flux_gen_stale', 'en retard')) + '</b>');
    const mute = Array.isArray(lr.unavailable) ? lr.unavailable : [];
    if (mute.length) parts.push(esc(t('analyses.flux_gen_mute', 'sources muettes : {list}', { list: mute.join(', ') })));
    const skipped = lr.stats && lr.stats.gdelt_skipped && typeof lr.stats.gdelt_skipped === 'object' ? Object.keys(lr.stats.gdelt_skipped).length : 0;
    if (skipped) parts.push(esc(t('analyses.flux_gen_gdelt_skipped', 'GDELT : {n} matériau(x) sans score mesuré', { n: skipped })));
    return '<div class="cf-gen' + (bad || mute.length ? ' warn' : '') + '">' + parts.join(' · ') + '</div>';
  }

  function alertRow(a) {
    const sev = String(a.severity || '').toLowerCase();
    const sevCls = sev === 'critical' ? 'lvl-major' : sev === 'high' ? 'lvl-moderate' : 'lvl-na';
    const sevTxt = SEV_FB[sev] ? t('analyses.flux_sev_' + sev, SEV_FB[sev]) : (sev ? sev.toUpperCase() : NA());
    const score = num(a.score), age = MP.ageOf(a.created_at);
    const src = ALERT_SRC[String(a.source || '').toUpperCase()] || String(a.source || NA());
    return '<div class="ca-row" title="' + esc(a.description || a.title || '') + '">' + pill(sevTxt, sevCls) +
      '<span class="ca-mat">' + esc(a.material_code || '—') + '</span><span class="ca-src">' + esc(src) + '</span>' +
      '<span class="ca-title">' + esc(a.title || NA()) + '</span>' +
      '<span class="ca-score" title="' + esc(t('analyses.flux_alert_score_title', 'Score de la source qui a produit l\'alerte (0 à 100)')) + '">' + esc(score === null ? NA() : Math.round(score)) + '</span>' +
      ageHtml(age) + '</div>';
  }

  function alertsHtml(alerts, status) {
    const head = '<div class="cs-title cf-alerts-title">' + esc(t('analyses.flux_alerts_title', 'ALERTES DES FLUX · 7 JOURS')) +
      (alerts && Array.isArray(alerts.alerts) ? ' <span class="cs-dim">' + alerts.alerts.length + '</span>' : '') + '</div>';
    if (!alerts || alerts.success === false || !Array.isArray(alerts.alerts)) return head + generatorHtml(status) + empty('analyses.markets_unavailable', 'NON DISPONIBLE');
    const rows = alerts.alerts.length ? alerts.alerts.slice(0, 30).map(alertRow).join('') : empty('analyses.flux_alerts_none', 'Aucune alerte sur 7 jours');
    return head + generatorHtml(status) + rows;
  }

  function loadFlux() {
    const stress = global.fetchCached('/flux-strategiques/api/stress-index', 120000, 20000).catch(function () { return null; });
    const mats = global.fetchCached('/flux-strategiques/api/materials?limit=12', 60000).catch(function () { return null; });
    const alerts = global.fetchCached('/flux-strategiques/api/alerts?hours=168&limit=50', 120000, 20000).catch(function () { return null; });
    const status = global.fetchCached('/flux-strategiques/api/alerts/status', 120000, 20000).catch(function () { return null; });
    return Promise.all([stress, mats, alerts, status]).then(function (r) {
      const el = $('console-flux');
      if (!el) return;
      const data = r[1];
      const list = (data && (data.materials || data.data)) || (Array.isArray(data) ? data : []);
      // Deux colonnes : les alertes (lecture principale) à gauche ; le stress composite et les matériaux à droite
      el.innerHTML = '<div class="cs-cols"><div class="cs-col" id="console-flux-alerts">' + alertsHtml(r[2], r[3]) + '</div><div class="cs-col">' +
        stressHtml(r[0]) + '<div class="cs-title cf-mats">' + esc(t('analyses.flux_materials_title', 'MATÉRIAUX LES PLUS EXPOSÉS')) + '</div>' +
        (Array.isArray(list) && list.length ? list.slice(0, 12).map(function (m) {
          const risk = num(m.risk, m.score);             // absent : null (n/d) ; un zéro calculé reste une mesure
          const cls = risk === null ? '#8a9aa0' : risk > 70 ? '#ff5f63' : risk > 40 ? '#ffb84c' : '#64f0c8';
          const isStatic = m.score_class === 'static';
          const tip = isStatic ? t('analyses.flux_static_title', 'Score statique du catalogue, non calculé')
            : m.score_class === 'computed' ? t('analyses.flux_computed_title', 'Score calculé le {date}', { date: m.score_updated_at ? String(m.score_updated_at).slice(0, 16).replace('T', ' ') : '—' }) : '';
          return '<div class="cf-row"><span class="cf-name">' + esc(m.name || m.material || '—') + '</span><span class="cf-score" style="background:' + cls + '18;color:' + cls + '" title="' + esc(tip) + '">' +
            esc(risk === null ? NA() : risk) + (isStatic ? ' <i>' + esc(t('analyses.flux_static_tag', 'stat.')) + '</i>' : '') + '</span></div>';
        }).join('') : empty('analyses.markets_unavailable', 'NON DISPONIBLE')) + '</div></div>';
    });
  }

  // ── Console : ouverture, onglets, taille ───────────────────────────────────
  const LOADERS = { news: loadNews, markets: loadMarkets, signals: loadSignals, flux: loadFlux };

  function applyLayout() {
    const root = document.documentElement;
    root.style.setProperty('--console-h', state.open ? SIZES[state.size] + 'px' : '0px');
    const c = $('console'), tg = $('console-toggle');
    if (c) c.setAttribute('aria-hidden', String(!state.open));
    if (tg) tg.setAttribute('aria-expanded', String(state.open));
    const sz = $('console-size');
    if (sz) sz.setAttribute('aria-pressed', String(state.size === 1));
  }

  function selectTab(tab, focus) {
    if (TABS.indexOf(tab) < 0) tab = 'news';
    state.tab = tab;
    TABS.forEach(function (k) {
      const btn = document.querySelector('#console-tabs [data-tab="' + k + '"]'), panel = $('ctab-' + k);
      if (btn) { btn.setAttribute('aria-selected', String(k === tab)); btn.tabIndex = k === tab ? 0 : -1; if (focus && k === tab) btn.focus(); }
      if (panel) panel.hidden = k !== tab;
    });
    persist();
    if (state.open) LOADERS[tab]();
  }

  function setOpen(open) {
    state.open = open;
    applyLayout();
    persist();
    if (open) LOADERS[state.tab]();
  }

  // Hauteur réelle de l'en-tête : il passe à deux lignes (64 px au lieu de 44) vers 1366 px, et la grille, calée sur 44 px,
  // débordait alors de l'écran. La grille se cale sur la mesure.
  function syncHeader() {
    const hdr = $('emma-header');
    if (hdr) document.documentElement.style.setProperty('--header-h', hdr.offsetHeight + 'px');
  }

  function init() {
    if (!$('console')) return;
    syncHeader();
    global.addEventListener('resize', syncHeader);
    if (global.ResizeObserver && $('emma-header')) new global.ResizeObserver(syncHeader).observe($('emma-header'));
    const saved = store();
    if (saved) { state.open = !!saved.open; state.size = saved.size === 1 ? 1 : 0; state.tab = TABS.indexOf(saved.tab) >= 0 ? saved.tab : 'news'; }
    $('console-toggle').addEventListener('click', function () { setOpen(!state.open); });
    $('console-close').addEventListener('click', function () { setOpen(false); $('console-toggle').focus(); });
    $('console-size').addEventListener('click', function () { state.size = state.size ? 0 : 1; applyLayout(); persist(); });
    $('console-tabs').addEventListener('click', function (e) { const b = e.target.closest('[data-tab]'); if (b) selectTab(b.dataset.tab); });
    $('console-tabs').addEventListener('keydown', function (e) {
      const i = TABS.indexOf(state.tab);
      if (e.key === 'ArrowRight') { selectTab(TABS[(i + 1) % TABS.length], true); e.preventDefault(); }
      else if (e.key === 'ArrowLeft') { selectTab(TABS[(i + TABS.length - 1) % TABS.length], true); e.preventDefault(); }
    });
    $('console').addEventListener('keydown', function (e) { if (e.key === 'Escape' && state.open) { setOpen(false); $('console-toggle').focus(); } });
    $('console-news-pol').addEventListener('click', function (e) {
      const b = e.target.closest('[data-pol]');
      if (!b) return;
      state.newsPol = b.dataset.pol;
      document.querySelectorAll('#console-news-pol [data-pol]').forEach(function (x) { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', String(x === b)); });
      renderNews();
    });
    $('console-news-src').addEventListener('input', function (e) { state.newsSrc = e.target.value; renderNews(); });
    $('console-market-chips').addEventListener('click', function (e) {
      const b = e.target.closest('[data-chip]');
      if (!b) return;
      state.marketChip = b.dataset.chip;
      renderMarkets();
    });
    $('console-market-go').addEventListener('click', searchTicker);
    $('console-market-search').addEventListener('keydown', function (e) { if (e.key === 'Enter') searchTicker(); });
    applyLayout();
    selectTab(state.tab);
    refreshPulse();
  }

  function refresh() {
    refreshPulse();
    if (state.open) LOADERS[state.tab]();
  }

  global.GeoConsole = { init: init, refresh: refresh, toggle: function () { setOpen(!state.open); }, _state: state };
})(window);
