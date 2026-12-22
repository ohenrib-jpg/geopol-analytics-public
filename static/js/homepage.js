/**
 * Homepage Intelligence Platform — GEOPOL Analytics
 * Architecture Niveau 2 : UN SEUL fetch → snapshot pré-calculé par Celery.
 * Fallback gracieux vers les endpoints individuels si le snapshot n'est pas prêt.
 * v2 — 2026-07-19
 */
(function () {
  'use strict';

  /* ── Helpers ──────────────────────────────────────────────────── */
  var _t = function (k, f) {
    if (window.i18n && window.i18n.t) {
      var v = window.i18n.t(k);
      return (v && v !== k) ? v : f;
    }
    return f;
  };

  function fmtK(n) {
    if (n == null || isNaN(n)) return '\u2014';
    if (n >= 1000000) return (n / 1000000).toFixed(1) + 'M';
    if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1) + 'k';
    return String(n);
  }

  function fmtTs(ts) {
    if (!ts) return '';
    try {
      var d = new Date(ts);
      var loc = (window.i18n && window.i18n.lang) || document.documentElement.lang || 'fr';
      var locMap = { fr: 'fr-FR', en: 'en-GB', es: 'es-ES', zh: 'zh-CN', ru: 'ru-RU' };
      var lc = locMap[loc] || 'fr-FR';
      return d.toLocaleDateString(lc, { day: '2-digit', month: '2-digit' }) +
        ' ' + d.toLocaleTimeString(lc, { hour: '2-digit', minute: '2-digit' });
    } catch (e) { return ''; }
  }

  function setText(id, val) {
    var el = document.getElementById(id);
    if (el) el.textContent = val;
  }

  var _fetchJson = function (url) {
    return fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; });
  };

  /* ── Constants ───────────────────────────────────────────────── */
  var REPORT_DOMAINS = [
    { key: 'economique-strategique', i18nKey: 'index.tab_eco', label: '\u00c9co-Strat\u00e9gique', labelEn: 'Eco-Strategic' },
    { key: 'geopolitique-securite', i18nKey: 'index.tab_geo', label: 'G\u00e9o-S\u00e9curit\u00e9', labelEn: 'Geo-Security' }
  ];

  var FZ_LEVELS = [
    { min: 12.5, key: 'index.fz_critical', fallback: 'CRITIQUE', color: '#7c3aed' },
    { min: 9.5, key: 'index.fz_severe', fallback: 'GRAVE', color: '#b91c1c' },
    { min: 6.0, key: 'index.fz_alarming', fallback: 'PR\u00c9OCCUPANT', color: '#ef4444' },
    { min: 3.0, key: 'index.fz_dissonance', fallback: 'DISSONANCE', color: '#f97316' },
    { min: 1.0, key: 'index.fz_divergence', fallback: 'DIVERGENCE', color: '#f59e0b' },
    { min: 0.0, key: 'index.fz_consensus', fallback: 'CONSENSUS', color: '#22c55e' }
  ];

  var FNG_COLORS = {
    'Extreme Fear': '#e63946', 'Fear': '#ff9800',
    'Neutral': '#ffd54f', 'Greed': '#8bc34a', 'Extreme Greed': '#2e7d32'
  };

  var RISK_COLORS = {
    CRITICAL: { bg: '#7f1d1d', fg: '#fca5a5' },
    HIGH: { bg: '#78350f', fg: '#fde68a' },
    ELEVATED: { bg: '#1e3a5f', fg: '#93c5fd' },
    STABLE: { bg: '#1a2332', fg: '#4ade80' }
  };

  var _activeTab = null;
  var _lwcLoaded = false;
  var _lwcLoading = false;
  var _miniCharts = {};

  var MINI_CHART_SYMBOLS = [
    { symbol: '^FCHI', name: 'CAC 40' },
    { symbol: '^GDAXI', name: 'DAX' },
    { symbol: '^DJI', name: 'Dow Jones' },
    { symbol: '^IXIC', name: 'NASDAQ' },
    { symbol: '^GSPC', name: 'S&P 500' },
    { symbol: '^N225', name: 'Nikkei 225' },
    { symbol: '^HSI', name: 'Hang Seng' }
  ];

  var MC = {
    bullish: '#10b981', bearish: '#ef4444',
    support: '#3b82f6', resistance: '#f59e0b',
    trendUp: '#22c55e', trendDown: '#ef4444',
    volUp: 'rgba(16,185,129,0.25)', volDown: 'rgba(239,68,68,0.25)'
  };

  function _loadLWC(cb) {
    if (_lwcLoaded) { cb(); return; }
    if (_lwcLoading) {
      var poll = setInterval(function () {
        if (_lwcLoaded) { clearInterval(poll); cb(); }
      }, 100);
      return;
    }
    _lwcLoading = true;
    var script = document.createElement('script');
    script.src = 'https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js';
    script.onload = function () { _lwcLoaded = true; _lwcLoading = false; cb(); };
    script.onerror = function () { _lwcLoading = false; console.warn('[HP] LWC load failed'); };
    document.head.appendChild(script);
  }

  /* ── Render functions (unchanged logic, data comes from snapshot) ── */

  function renderHeroStats(d) {
    if (!d) return;
    var parts = [];
    if (d.articles) parts.push(fmtK(d.articles) + ' articles');
    if (d.sources || d.feeds) parts.push(fmtK(d.sources || d.feeds) + ' sources');
    if (d.countries) parts.push(d.countries + ' pays et territoires');
    var sub = document.getElementById('hp-subtitle');
    if (sub && parts.length) {
      var base = _t('index.hp_realtime', 'Intelligence g\u00e9opolitique en temps r\u00e9el');
      sub.textContent = base + ' \u2014 ' + parts.join(' \u00b7 ');
    }
    setText('ss-articles', fmtK(d.articles));
    setText('ss-sources', fmtK(d.sources || d.feeds));
    setText('ss-social', fmtK(d.social_posts));
    setText('ss-countries', fmtK(d.countries));
    setText('ss-modules', d.modules != null ? String(d.modules) : '—');
    setText('ss-rag', fmtK(d.rag_documents));
    setText('ss-archiviste', d.archiviste_docs ? (d.archiviste_docs + ' / ' + fmtK(d.archiviste_sections)) : '0');
    setText('ss-tasks', d.tasks_completed != null ? fmtK(d.tasks_completed) : '—');
  }

  function renderReportTabs(reports) {
    var container = document.getElementById('report-tabs');
    if (!container) return;

    var available = {};
    var mostRecent = null;
    var mostRecentTs = 0;

    if (reports) {
      for (var k in reports) {
        if (reports[k] && reports[k].available) {
          available[k] = reports[k];
          var ts = new Date(reports[k].generated_at || 0).getTime();
          if (ts > mostRecentTs) { mostRecentTs = ts; mostRecent = k; }
        }
      }
    }

    container.innerHTML = '';
    REPORT_DOMAINS.forEach(function (dom) {
      var btn = document.createElement('button');
      btn.textContent = _t(dom.i18nKey, dom.labelEn || dom.label);
      btn.dataset.domain = dom.key;
      var isAvailable = !!available[dom.key];
      if (!isAvailable) {
        btn.style.opacity = '0.35';
        btn.style.cursor = 'default';
      }
      btn.addEventListener('click', function () {
        if (!isAvailable) return;
        showReport(dom.key, available[dom.key]);
      });
      container.appendChild(btn);
    });

    if (mostRecent) {
      showReport(mostRecent, available[mostRecent]);
    }
  }

  function showReport(domain, data) {
    if (_activeTab === domain) return;
    _activeTab = domain;

    var tabs = document.querySelectorAll('#report-tabs button');
    tabs.forEach(function (b) {
      b.classList.toggle('active', b.dataset.domain === domain);
    });

    var body = document.getElementById('report-body');
    if (!body || !data) return;

    _renderReportHtml(body, data);

    // Onglet Eco-Strategic → mini-charts chandeliers
    if (domain === 'economique-strategique') {
      _renderMiniChartsSection(body);
    }
  }

  function _renderReportHtml(container, data) {
    var html = data.html_content || '';
    // Strip LLM-generated banners
    html = html.replace(/<(div|header|p)[^>]*>[\s\S]*?AI.Generated[\s\S]*?<\/\1>/gi, '');
    html = html.replace(/<(div|header|p)[^>]*>[\s\S]*?(?:Geopolitical|Economic|Security)\s+Analysis[\s\S]*?\d+\s*articles[\s\S]*?<\/\1>/gi, '');

    var footerParts = [];
    if (data.model) footerParts.push(data.model);
    if (data.articles_used > 0) footerParts.push(data.articles_used + ' articles');
    if (data.rag_docs > 0) footerParts.push(data.rag_docs + ' RAG docs');
    if (data.generated_at) footerParts.push(fmtTs(data.generated_at));
    var footer = '<div style="margin-top:12px;padding-top:8px;border-top:1px solid rgba(100,240,200,0.08);' +
      'font-size:10px;color:rgba(232,244,240,0.35);text-align:right">' +
      (footerParts.length ? footerParts.join(' &middot; ') : '') + '</div>';
    container.innerHTML = '<div class="hp-report-content">' + html + '</div>' + footer;
  }

  /* ── Mini candlestick charts for Economic tab ──────────────── */

  function _renderMiniChartsSection(parentEl) {
    // Destroy previous charts
    _destroyMiniCharts();

    var section = document.createElement('div');
    section.id = 'hp-mini-charts';
    section.style.cssText = 'margin-top:16px;padding-top:12px;border-top:1px solid rgba(100,240,200,0.1)';

    var title = document.createElement('div');
    title.style.cssText = 'font-size:11px;color:var(--dim);text-transform:uppercase;letter-spacing:0.5px;margin-bottom:10px';
    title.textContent = _t('index.market_overview', 'Markets \u2014 3 months, S/R + Trend');
    section.appendChild(title);

    var grid = document.createElement('div');
    grid.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:10px';
    section.appendChild(grid);

    MINI_CHART_SYMBOLS.forEach(function (s) {
      var card = document.createElement('div');
      card.style.cssText = 'background:rgba(10,18,30,0.6);border:1px solid rgba(100,240,200,0.08);border-radius:6px;padding:8px;min-height:180px';
      card.innerHTML = '<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px">' +
        '<span style="font-size:11px;font-weight:600;color:var(--accent)">' + s.name + '</span>' +
        '<span id="mc-chg-' + s.symbol.replace(/[^a-zA-Z0-9]/g, '') + '" style="font-size:10px"></span></div>' +
        '<div id="mc-' + s.symbol.replace(/[^a-zA-Z0-9]/g, '') + '" style="width:100%;height:150px"></div>';
      grid.appendChild(card);
    });

    parentEl.appendChild(section);

    // Load LWC then fetch data
    _loadLWC(function () {
      MINI_CHART_SYMBOLS.forEach(function (s) {
        _fetchMiniChart(s.symbol, s.name);
      });
    });
  }

  function _fetchMiniChart(symbol, name) {
    var url = '/economic/api/markets/history/' + encodeURIComponent(symbol) +
      '?period=3mo&interval=1d&include_technical=true';
    _fetchJson(url).then(function (resp) {
      if (!resp || !resp.data || !resp.data.length) return;
      _buildMiniChart(symbol, resp.data, resp.technical || null);
    });
  }

  function _buildMiniChart(symbol, ohlcv, technical) {
    var safeId = symbol.replace(/[^a-zA-Z0-9]/g, '');
    var el = document.getElementById('mc-' + safeId);
    if (!el || typeof LightweightCharts === 'undefined') return;

    var chart = LightweightCharts.createChart(el, {
      width: el.clientWidth,
      height: 150,
      layout: { background: { type: 'solid', color: 'transparent' }, textColor: 'rgba(232,244,240,0.5)', fontSize: 9 },
      grid: { vertLines: { color: 'rgba(100,240,200,0.03)' }, horzLines: { color: 'rgba(100,240,200,0.03)' } },
      crosshair: { mode: LightweightCharts.CrosshairMode.Magnet },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.05, bottom: 0.2 } },
      timeScale: { borderVisible: false, timeVisible: false },
      handleScroll: false,
      handleScale: false,
    });

    // Candlestick series
    var candles = chart.addCandlestickSeries({
      upColor: MC.bullish, downColor: MC.bearish,
      borderUpColor: MC.bullish, borderDownColor: MC.bearish,
      wickUpColor: MC.bullish, wickDownColor: MC.bearish,
    });

    var candleData = ohlcv.map(function (d) {
      return { time: d.date, open: d.open, high: d.high, low: d.low, close: d.close };
    });
    candles.setData(candleData);

    // Volume histogram
    var volSeries = chart.addHistogramSeries({
      priceFormat: { type: 'volume' },
      priceScaleId: 'vol',
    });
    chart.priceScale('vol').applyOptions({
      scaleMargins: { top: 0.85, bottom: 0 },
    });
    volSeries.setData(ohlcv.map(function (d) {
      return { time: d.date, value: d.volume || 0, color: d.close >= d.open ? MC.volUp : MC.volDown };
    }));

    // Change % badge
    if (candleData.length >= 2) {
      var last = candleData[candleData.length - 1];
      var prev = candleData[candleData.length - 2];
      var chg = ((last.close - prev.close) / prev.close * 100).toFixed(2);
      var chgEl = document.getElementById('mc-chg-' + safeId);
      if (chgEl) {
        var positive = parseFloat(chg) >= 0;
        chgEl.textContent = (positive ? '+' : '') + chg + '%';
        chgEl.style.color = positive ? MC.bullish : MC.bearish;
      }
    }

    // ── Technical overlays: S/R + Trendlines ──
    if (technical) {
      // Support / Resistance
      if (technical.support_resistance && technical.support_resistance.levels) {
        technical.support_resistance.levels.forEach(function (lvl) {
          try {
            candles.createPriceLine({
              price: lvl.price,
              color: lvl.type === 'support' ? MC.support : MC.resistance,
              lineWidth: 1,
              lineStyle: LightweightCharts.LineStyle.Dotted,
              axisLabelVisible: false,
              title: '',
            });
          } catch (e) {}
        });
      }

      // Trendlines
      if (technical.trendlines) {
        var tl = technical.trendlines;
        if (tl.uptrend && tl.uptrend.valid && tl.uptrend.start && tl.uptrend.end) {
          var upLine = chart.addLineSeries({
            color: MC.trendUp, lineWidth: 1,
            lineStyle: LightweightCharts.LineStyle.Solid,
            priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
          });
          upLine.setData([
            { time: tl.uptrend.start.time, value: tl.uptrend.start.price },
            { time: tl.uptrend.end.time, value: tl.uptrend.end.price },
          ]);
        }
        if (tl.downtrend && tl.downtrend.valid && tl.downtrend.start && tl.downtrend.end) {
          var downLine = chart.addLineSeries({
            color: MC.trendDown, lineWidth: 1,
            lineStyle: LightweightCharts.LineStyle.Solid,
            priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
          });
          downLine.setData([
            { time: tl.downtrend.start.time, value: tl.downtrend.start.price },
            { time: tl.downtrend.end.time, value: tl.downtrend.end.price },
          ]);
        }
      }
    }

    chart.timeScale().fitContent();

    // Responsive
    var ro = new ResizeObserver(function () {
      chart.applyOptions({ width: el.clientWidth });
    });
    ro.observe(el);

    _miniCharts[safeId] = { chart: chart, ro: ro };
  }

  function _destroyMiniCharts() {
    for (var k in _miniCharts) {
      try { _miniCharts[k].ro.disconnect(); } catch (e) {}
      try { _miniCharts[k].chart.remove(); } catch (e) {}
    }
    _miniCharts = {};
    var old = document.getElementById('hp-mini-charts');
    if (old) old.remove();
  }

  function renderFnG(d) {
    var el = document.getElementById('hp-fng');
    if (!el || !d) return;
    var cryptoVal = d.value || 0;
    var cryptoCls = d.classification || 'Neutral';
    var marketVal = (d.market && d.market.value) || 0;
    var marketCls = (d.market && d.market.classification) || 'Neutral';
    var cColor = FNG_COLORS[cryptoCls] || '#ffd54f';
    var mColor = FNG_COLORS[marketCls] || '#ffd54f';

    el.innerHTML =
      '<div class="label">FEAR & GREED</div>' +
      '<div style="display:flex;align-items:center;gap:8px;margin-top:6px">' +
        '<div style="flex:1">' +
          '<div style="font-size:10px;color:var(--dim);margin-bottom:2px">MARKET</div>' +
          '<div class="hp-gauge-track"><div class="hp-gauge-needle" style="left:' + marketVal + '%"></div></div>' +
          '<div style="display:flex;justify-content:space-between;align-items:baseline">' +
            '<b style="font-size:22px;color:' + mColor + '">' + marketVal + '</b>' +
            '<span style="font-size:9px;color:' + mColor + '">' + marketCls.toUpperCase() + '</span>' +
          '</div>' +
        '</div>' +
        '<div style="width:1px;height:40px;background:var(--border);flex-shrink:0"></div>' +
        '<div style="flex:1">' +
          '<div style="font-size:10px;color:var(--dim);margin-bottom:2px">CRYPTO</div>' +
          '<div class="hp-gauge-track"><div class="hp-gauge-needle" style="left:' + cryptoVal + '%"></div></div>' +
          '<div style="display:flex;justify-content:space-between;align-items:baseline">' +
            '<b style="font-size:22px;color:' + cColor + '">' + cryptoVal + '</b>' +
            '<span style="font-size:9px;color:' + cColor + '">' + cryptoCls.toUpperCase() + '</span>' +
          '</div>' +
        '</div>' +
      '</div>';
  }

  function renderOmega(omega) {
    var el = document.getElementById('hp-omega');
    if (!el || !omega) return;

    var sit = omega.situation || {};
    var rl = sit.risk_level || 'N/D';   // niveau absent : non disponible, pas « STABLE » (O0)
    var rc = RISK_COLORS[rl] || { bg: '#1f2937', fg: '#9ca3af' };
    var direction = sit.direction || '';
    var dirArrow = direction === 'up' ? '\u2191' : direction === 'down' ? '\u2193' : '\u2192';

    var briefText = '';
    var brief = omega.brief;
    if (brief && brief.report) {
      var rpt = brief.report;
      briefText = rpt.report || rpt.brief_en || rpt.brief_fr || '';
      if (briefText.length > 1200) briefText = briefText.substring(0, 1197) + '...';
    }

    el.style.cursor = 'pointer';
    el.onclick = function() { window.location.href = '/omega/network'; };

    el.innerHTML =
      '<div class="label">OMEGA ENGINE</div>' +
      '<div style="display:flex;align-items:center;gap:8px;margin-top:4px">' +
        '<span class="hp-risk-badge" style="background:' + rc.bg + ';color:' + rc.fg + '">' + rl + '</span>' +
        '<span style="font-size:18px">' + dirArrow + '</span>' +
      '</div>' +
      (briefText ? '<div style="font-size:10px;color:var(--dim);margin-top:6px;line-height:1.45;display:-webkit-box;-webkit-line-clamp:12;-webkit-box-orient:vertical;overflow:hidden">' + briefText + '</div>' : '') +
      '<div style="font-size:9px;color:rgba(100,240,200,0.35);margin-top:6px;text-align:right">\u2192 Details</div>';
  }

  function renderResonance(omega) {
    var el = document.getElementById('hp-resonance');
    if (!el) return;
    var res = (omega && omega.resonance) || {};
    var score = res.score || {};
    if (typeof score.amplitude !== 'number') {   // résonance absente : non disponible, pas 0,000 (O0)
      el.innerHTML = '<div class="label">' + _t('index.hp_resonance', 'RÉSONANCE') + '</div>' +
        '<div style="font-size:11px;color:var(--dim);margin-top:4px">' + _t('common.na', 'Non disponible') + '</div>';
      return;
    }
    var amp = score.amplitude;
    var paths = score.convergent_paths || 0;
    var ampColor = amp > 0.7 ? '#ff4d2e' : amp > 0.5 ? '#ff9f1c' : amp > 0.3 ? '#ffd23d' : '#2fd968';

    el.innerHTML =
      '<div class="label">' + _t('index.hp_resonance', 'R\u00c9SONANCE') + '</div>' +
      '<div style="display:flex;align-items:baseline;gap:8px;margin-top:4px">' +
        '<b style="font-size:24px;color:' + ampColor + '">' + amp.toFixed(3) + '</b>' +
        '<span style="font-size:10px;color:var(--dim)">' + paths + ' convergence' + (paths !== 1 ? 's' : '') + '</span>' +
      '</div>' +
      '<div class="hp-amp-bar"><div class="hp-amp-fill" style="width:' + (amp * 100) + '%;background:' + ampColor + '"></div></div>';
  }

  function renderDeaths(d) {
    var el = document.getElementById('hp-deaths');
    if (!el) return;
    var total = (d && d.total_deaths_mentioned) || 0;
    var articles = (d && d.articles_with_deaths) || 0;

    el.innerHTML =
      '<div class="label">' + _t('index.hp_deaths', 'VICTIMES 7J') + '</div>' +
      '<div style="display:flex;gap:12px;margin-top:4px">' +
        '<div>' +
          '<b style="font-size:22px;color:#ff5f63">' + fmtK(total) + '</b>' +
          '<div style="font-size:9px;color:var(--dim)">' + _t('index.deaths_desc', 'd\u00e9c\u00e8s mentionn\u00e9s') + '</div>' +
        '</div>' +
        '<div>' +
          '<b style="font-size:22px;color:#ff8a50">' + fmtK(articles) + '</b>' +
          '<div style="font-size:9px;color:var(--dim)">' + _t('index.deaths_articles', 'articles sources') + '</div>' +
        '</div>' +
      '</div>';
  }

  function renderFacteurZ(d) {
    var el = document.getElementById('hp-facteur-z');
    if (!el) return;
    var hist = d && (d.history || d.comparisons || d.data || []);
    var last = hist.length ? hist[0] : null;
    var prev = hist.length > 1 ? hist[1] : null;
    var fz = last ? (last.factor_z || last.factor_z_value || null) : null;

    if (fz != null) {
      var absZ = Math.abs(fz);
      var lvl = fzLevel(fz);
      var pct = Math.min(100, absZ / 15 * 100);
      // Badge delta inter-séances
      var deltaHtml = '';
      if (prev) {
        var prevZ = Math.abs(prev.factor_z || prev.factor_z_value || 0);
        var delta = absZ - prevZ;
        var dSign = delta > 0 ? '\u25B2' : delta < 0 ? '\u25BC' : '\u2014';
        var dColor = delta > 0 ? '#ef4444' : delta < 0 ? '#22c55e' : 'var(--dim)';
        deltaHtml = '<span style="font-size:10px;color:' + dColor + ';margin-left:6px">' + dSign + ' ' + (delta > 0 ? '+' : '') + delta.toFixed(2) + '</span>';
      }
      el.innerHTML =
        '<div class="label">' + _t('index.fz_label', 'FACTEUR Z') + '</div>' +
        '<div style="display:flex;align-items:baseline;gap:8px;margin-top:4px">' +
          '<b style="font-size:24px;color:' + lvl.color + '">' + absZ.toFixed(2) + '</b>' +
          deltaHtml +
          '<span style="font-size:11px;font-weight:600;color:' + lvl.color + '">' + _t(lvl.key, lvl.fallback) + '</span>' +
        '</div>' +
        '<div class="hp-amp-bar"><div class="hp-amp-fill" style="width:' + pct + '%;background:' + lvl.color + '"></div></div>' +
        '<div style="font-size:9px;color:var(--dim);margin-top:2px">' + _t('index.fz_desc', 'Divergence presse / r\u00e9seaux sociaux') + '</div>';
    } else {
      el.innerHTML =
        '<div class="label">' + _t('index.fz_label', 'FACTEUR Z') + '</div>' +
        '<div style="margin-top:4px;color:var(--dim);font-size:11px">' + _t('common.loading', 'Chargement\u2026') + '</div>';
    }
  }

  function fzLevel(v) {
    for (var i = 0; i < FZ_LEVELS.length; i++) {
      if (Math.abs(v) >= FZ_LEVELS[i].min) return FZ_LEVELS[i];
    }
    return FZ_LEVELS[FZ_LEVELS.length - 1];
  }

  function renderEditorial(notes) {
    var container = document.getElementById('editorial-articles');
    if (!container || !notes || !notes.length) return;
    container.innerHTML = '';
    notes.forEach(function (note) {
      var item = document.createElement('div');
      item.className = 'hp-editorial-item';
      var paragraphs = (note.content || '')
        .split(/\n\s*\n/)
        .filter(function(p) { return p.trim(); })
        .map(function(p) {
          return '<p>' + p.replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/\n/g, '<br>') + '</p>';
        })
        .join('');
      item.innerHTML =
        '<div class="ed-date">' + (note.published_at || '') + '</div>' +
        '<div class="ed-title">' + (note.title || '').replace(/</g, '&lt;').replace(/>/g, '&gt;') + '</div>' +
        '<div class="ed-body">' + paragraphs + '</div>';
      container.appendChild(item);
    });
  }

  /* ── Main: single fetch snapshot ─────────────────────────────── */
  function loadFromSnapshot() {
    _fetchJson('/api/snapshot/homepage').then(function (snap) {
      if (!snap || snap.error) {
        // Snapshot pas encore prêt → fallback endpoints individuels
        console.log('Snapshot not ready, falling back to individual endpoints');
        loadFallback();
        return;
      }

      // Render everything from the single snapshot
      renderHeroStats(snap.system);
      renderReportTabs(snap.reports);
      renderFnG(snap.fear_greed);
      renderOmega(snap.omega);
      renderResonance(snap.omega);
      renderDeaths(snap.deaths);
      renderFacteurZ(snap.facteur_z);
      renderEditorial(snap.editorial);
    });
  }

  /* ── Fallback: anciens endpoints individuels (transition) ───── */
  function loadFallback() {
    _fetchJson('/api/system-stats').then(renderHeroStats);

    // Reports — fallback to individual endpoints
    _fetchJson('/api/ia/last-reports').then(function (meta) {
      if (!meta) return;
      var reports = meta.reports || meta;
      // Convert to snapshot format by loading each report
      var available = {};
      var mostRecent = null;
      var mostRecentTs = 0;
      var promises = [];

      for (var k in reports) {
        if (reports[k] && reports[k].available) {
          available[k] = reports[k];
          var ts = new Date(reports[k].generated_at || 0).getTime();
          if (ts > mostRecentTs) { mostRecentTs = ts; mostRecent = k; }
        }
      }

      // Load most recent report content
      if (mostRecent) {
        _fetchJson('/api/ia/last-report/' + mostRecent + '?lang=en').then(function (d) {
          if (d && d.html_content) {
            available[mostRecent].html_content = d.html_content;
          }
          renderReportTabs(available);
        });
      } else {
        renderReportTabs(available);
      }
    });

    // Indicators
    Promise.all([
      _fetchJson('/economic/api/international/fear-greed'),
      _fetchJson('/api/omega/situation'),
      _fetchJson('/api/omega/resonance'),
      _fetchJson('/api/signals/death-stats?days=7'),
      _fetchJson('/api/social/comparison-history?limit=1'),
      _fetchJson('/api/omega/ds-agent-brief')
    ]).then(function (results) {
      renderFnG(results[0]);
      var omega = {
        situation: results[1] || {},
        resonance: results[2] || {},
        brief: results[5] || null
      };
      renderOmega(omega);
      renderResonance(omega);
      renderDeaths(results[3]);
      renderFacteurZ(results[4]);
    });

    // Editorial
    _fetchJson('/api/editorial/latest?limit=5').then(function (d) {
      if (d && d.notes) renderEditorial(d.notes);
    });
  }

  /* ── Init ─────────────────────────────────────────────────────── */
  function init() {
    loadFromSnapshot();
    // Refresh every 3 minutes (aligned with Celery snapshot rebuild)
    setInterval(loadFromSnapshot, 180000);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
