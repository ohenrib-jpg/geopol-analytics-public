/**
 * MarketChart — Vue chandelier interactive par indice
 * Lightweight Charts + SMA/EMA/Bollinger + Volume + S/R + Triangle
 */
const MarketChart = (function() {
  'use strict';

  // ── State ──────────────────────────────────────────────────────
  let _symbol   = '';
  let _period   = '6mo';
  let _interval = '1d';
  let _chart    = null;
  let _candleSeries = null;
  let _volumeSeries = null;
  let _ohlcData = [];
  let _indicators = {};       // { sma20: lineSeries, sma50: lineSeries, ... }
  let _activeIndicators = new Set(['vol']);

  // Phase 2 — Technical analysis state
  let _srLines = [];            // PriceLine references for S/R
  let _triangleLines = {};      // { upper: lineSeries, lower: lineSeries }
  let _technicalData = null;    // Server response cache

  // Phase 3 — Trendlines + Fibonacci state
  let _trendLines = {};         // { uptrend: lineSeries, downtrend: lineSeries }
  let _fibLines = [];           // PriceLine references for Fibonacci levels

  // ── Colors ─────────────────────────────────────────────────────
  const C = {
    bullish:  '#10b981',
    bearish:  '#ef4444',
    bg:       '#020408',
    grid:     'rgba(100,240,200,0.04)',
    border:   'rgba(100,240,200,0.08)',
    text:     '#64748b',
    crosshair:'rgba(100,240,200,0.3)',
    sma20:    '#f59e0b',
    sma50:    '#3b82f6',
    ema20:    '#a855f7',
    bollUpper:'rgba(100,240,200,0.5)',
    bollLower:'rgba(100,240,200,0.5)',
    bollFill: 'rgba(100,240,200,0.06)',
    volUp:    'rgba(16,185,129,0.4)',
    volDown:  'rgba(239,68,68,0.4)',
    // Phase 2
    support:  '#10b981',
    resistance:'#ef4444',
    triUpper: '#f59e0b',
    triLower: '#3b82f6',
    // Phase 3
    trendUp:  '#22c55e',
    trendDown:'#ef4444',
    fib:      '#eab308',
    fibGolden:'#f59e0b',
  };

  // ── Init ───────────────────────────────────────────────────────
  function init(symbol) {
    _symbol = symbol;
    _createChart();
    _bindControls();
    _fetchAndRender();
  }

  // ── Chart creation ─────────────────────────────────────────────
  function _createChart() {
    const container = document.getElementById('mc-chart');
    if (!container || typeof LightweightCharts === 'undefined') {
      console.error('[MarketChart] Container ou LightweightCharts manquant');
      return;
    }

    _chart = LightweightCharts.createChart(container, {
      layout: {
        background: { type: 'solid', color: C.bg },
        textColor: C.text,
        fontFamily: "'IBM Plex Mono', monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: C.grid },
        horzLines: { color: C.grid },
      },
      crosshair: {
        mode: LightweightCharts.CrosshairMode.Normal,
        vertLine: { color: C.crosshair, width: 1, style: LightweightCharts.LineStyle.Dashed, labelBackgroundColor: '#1a2332' },
        horzLine: { color: C.crosshair, width: 1, style: LightweightCharts.LineStyle.Dashed, labelBackgroundColor: '#1a2332' },
      },
      rightPriceScale: {
        borderColor: C.border,
        scaleMargins: { top: 0.05, bottom: 0.2 },
      },
      timeScale: {
        borderColor: C.border,
        timeVisible: false,
        rightOffset: 5,
        barSpacing: 8,
      },
      handleScroll: true,
      handleScale: true,
    });

    // Candlestick series
    _candleSeries = _chart.addCandlestickSeries({
      upColor: C.bullish,
      downColor: C.bearish,
      borderUpColor: C.bullish,
      borderDownColor: C.bearish,
      wickUpColor: C.bullish,
      wickDownColor: C.bearish,
    });

    // Volume histogram (bas du chart)
    _volumeSeries = _chart.addHistogramSeries({
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    });
    _chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.85, bottom: 0 },
      drawTicks: false,
    });

    // Crosshair legend
    _chart.subscribeCrosshairMove(_onCrosshairMove);

    // Responsive
    const ro = new ResizeObserver(() => {
      if (_chart && container.clientWidth > 0) {
        _chart.applyOptions({ width: container.clientWidth, height: container.clientHeight });
      }
    });
    ro.observe(container);
  }

  // ── Fetch & render ─────────────────────────────────────────────
  async function _fetchAndRender() {
    const loading = document.getElementById('mc-loading');
    if (loading) loading.classList.remove('hidden');

    try {
      const url = `/economic/api/markets/history/${encodeURIComponent(_symbol)}?period=${_period}&interval=${_interval}&include_technical=true`;
      const resp = await fetch(url);
      const json = await resp.json();

      if (!json.success || !json.data || json.data.length === 0) {
        if (loading) loading.textContent = 'Aucune donnée disponible pour ' + _symbol;
        return;
      }

      _ohlcData = json.data;
      _technicalData = json.technical || null;

      _updateHeader(json);
      _renderCandles();
      _renderVolume();
      _renderActiveIndicators();
      _chart.timeScale().fitContent();

      if (loading) loading.classList.add('hidden');

      // Legend name
      const nameEl = document.getElementById('mc-legend-name');
      if (nameEl) nameEl.textContent = `${json.name || _symbol} · ${_interval === '1wk' ? 'Hebdo' : 'Jour'} · ${_period.toUpperCase()}`;

      // Technical info panel
      _updateTechnicalPanel();
    } catch (err) {
      console.error('[MarketChart] Fetch error:', err);
      if (loading) loading.textContent = 'Erreur de chargement';
    }
  }

  // ── Render candles ─────────────────────────────────────────────
  function _renderCandles() {
    const data = _ohlcData.map(d => ({
      time: d.date,
      open: d.open,
      high: d.high,
      low: d.low,
      close: d.close,
    }));
    _candleSeries.setData(data);
  }

  // ── Render volume ──────────────────────────────────────────────
  function _renderVolume() {
    if (!_activeIndicators.has('vol')) {
      _volumeSeries.setData([]);
      return;
    }
    const data = _ohlcData.map(d => ({
      time: d.date,
      value: d.volume,
      color: d.close >= d.open ? C.volUp : C.volDown,
    }));
    _volumeSeries.setData(data);
  }

  // ── Technical indicators (SMA/EMA/Bollinger) ──────────────────
  function _calcSMA(period) {
    const result = [];
    for (let i = period - 1; i < _ohlcData.length; i++) {
      let sum = 0;
      for (let j = i - period + 1; j <= i; j++) sum += _ohlcData[j].close;
      result.push({ time: _ohlcData[i].date, value: +(sum / period).toFixed(2) });
    }
    return result;
  }

  function _calcEMA(period) {
    const result = [];
    const k = 2 / (period + 1);
    let ema = _ohlcData[0].close;
    for (let i = 0; i < _ohlcData.length; i++) {
      ema = _ohlcData[i].close * k + ema * (1 - k);
      if (i >= period - 1) {
        result.push({ time: _ohlcData[i].date, value: +ema.toFixed(2) });
      }
    }
    return result;
  }

  function _calcBollinger(period, stdDev) {
    const upper = [], lower = [], middle = [];
    for (let i = period - 1; i < _ohlcData.length; i++) {
      let sum = 0;
      for (let j = i - period + 1; j <= i; j++) sum += _ohlcData[j].close;
      const avg = sum / period;
      let sqSum = 0;
      for (let j = i - period + 1; j <= i; j++) sqSum += Math.pow(_ohlcData[j].close - avg, 2);
      const std = Math.sqrt(sqSum / period);
      const t = _ohlcData[i].date;
      middle.push({ time: t, value: +avg.toFixed(2) });
      upper.push({ time: t, value: +(avg + stdDev * std).toFixed(2) });
      lower.push({ time: t, value: +(avg - stdDev * std).toFixed(2) });
    }
    return { upper, middle, lower };
  }

  function _renderActiveIndicators() {
    // Remove all existing indicator series (SMA/EMA/Boll)
    for (const [key, series] of Object.entries(_indicators)) {
      try { _chart.removeSeries(series); } catch(e) {}
    }
    _indicators = {};

    if (_ohlcData.length < 5) return;

    if (_activeIndicators.has('sma20')) {
      const s = _chart.addLineSeries({ color: C.sma20, lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      s.setData(_calcSMA(20));
      _indicators.sma20 = s;
    }
    if (_activeIndicators.has('sma50')) {
      const s = _chart.addLineSeries({ color: C.sma50, lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      s.setData(_calcSMA(50));
      _indicators.sma50 = s;
    }
    if (_activeIndicators.has('ema20')) {
      const s = _chart.addLineSeries({ color: C.ema20, lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      s.setData(_calcEMA(20));
      _indicators.ema20 = s;
    }
    if (_activeIndicators.has('boll')) {
      const boll = _calcBollinger(20, 2);
      const su = _chart.addLineSeries({ color: C.bollUpper, lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false });
      su.setData(boll.upper);
      _indicators.bollUpper = su;
      const sl = _chart.addLineSeries({ color: C.bollLower, lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, priceLineVisible: false, lastValueVisible: false });
      sl.setData(boll.lower);
      _indicators.bollLower = sl;
      const sm = _chart.addLineSeries({ color: 'rgba(100,240,200,0.25)', lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
      sm.setData(boll.middle);
      _indicators.bollMiddle = sm;
    }

    // Volume
    _renderVolume();

    // Phase 2 — S/R + Triangle
    if (_activeIndicators.has('sr')) { _renderSR(); } else { _clearSR(); }
    if (_activeIndicators.has('triangle')) { _renderTriangle(); } else { _clearTriangle(); }

    // Phase 3 — Trendlines + Fibonacci
    if (_activeIndicators.has('trend')) { _renderTrend(); } else { _clearTrend(); }
    if (_activeIndicators.has('fib')) { _renderFib(); } else { _clearFib(); }

    // Update info panel visibility
    _updateTechnicalPanel();
  }

  // ── Phase 2 : Support / Resistance rendering ──────────────────
  function _renderSR() {
    _clearSR();
    if (!_technicalData || !_technicalData.support_resistance) return;

    const levels = _technicalData.support_resistance.levels || [];
    levels.forEach(level => {
      try {
        const isSupport = level.type === 'support';
        const line = _candleSeries.createPriceLine({
          price: level.price,
          color: isSupport ? C.support : C.resistance,
          lineWidth: level.strength >= 6 ? 2 : 1,
          lineStyle: level.strength >= 7
            ? LightweightCharts.LineStyle.Dashed
            : LightweightCharts.LineStyle.Dotted,
          axisLabelVisible: true,
          title: `${isSupport ? 'S' : 'R'} ${level.touches}t`,
        });
        _srLines.push(line);
      } catch (e) {
        console.warn('[MarketChart] SR line error:', e);
      }
    });
  }

  function _clearSR() {
    _srLines.forEach(line => {
      try { _candleSeries.removePriceLine(line); } catch(e) {}
    });
    _srLines = [];
  }

  // ── Phase 2 : Triangle rendering ──────────────────────────────
  function _renderTriangle() {
    _clearTriangle();
    if (!_technicalData || !_technicalData.triangle || !_technicalData.triangle.detected) return;

    const tri = _technicalData.triangle;

    // Upper trendline
    if (tri.upper_trendline) {
      const upper = _chart.addLineSeries({
        color: C.triUpper,
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.LargeDashed,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      upper.setData([
        { time: tri.upper_trendline.start.time, value: tri.upper_trendline.start.price },
        { time: tri.upper_trendline.end.time, value: tri.upper_trendline.end.price },
      ]);
      _triangleLines.upper = upper;
    }

    // Lower trendline
    if (tri.lower_trendline) {
      const lower = _chart.addLineSeries({
        color: C.triLower,
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.LargeDashed,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      lower.setData([
        { time: tri.lower_trendline.start.time, value: tri.lower_trendline.start.price },
        { time: tri.lower_trendline.end.time, value: tri.lower_trendline.end.price },
      ]);
      _triangleLines.lower = lower;
    }
  }

  function _clearTriangle() {
    if (_triangleLines.upper) {
      try { _chart.removeSeries(_triangleLines.upper); } catch(e) {}
    }
    if (_triangleLines.lower) {
      try { _chart.removeSeries(_triangleLines.lower); } catch(e) {}
    }
    _triangleLines = {};
  }

  // ── Phase 3 : Trendlines rendering ───────────────────────────
  function _renderTrend() {
    _clearTrend();
    if (!_technicalData || !_technicalData.trendlines) return;

    const tl = _technicalData.trendlines;

    // Uptrend line (green)
    if (tl.uptrend && tl.uptrend.valid && tl.uptrend.start && tl.uptrend.end) {
      const up = _chart.addLineSeries({
        color: C.trendUp,
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Solid,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      up.setData([
        { time: tl.uptrend.start.time, value: tl.uptrend.start.price },
        { time: tl.uptrend.end.time, value: tl.uptrend.end.price },
      ]);
      _trendLines.uptrend = up;
    }

    // Downtrend line (red)
    if (tl.downtrend && tl.downtrend.valid && tl.downtrend.start && tl.downtrend.end) {
      const down = _chart.addLineSeries({
        color: C.trendDown,
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Solid,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      down.setData([
        { time: tl.downtrend.start.time, value: tl.downtrend.start.price },
        { time: tl.downtrend.end.time, value: tl.downtrend.end.price },
      ]);
      _trendLines.downtrend = down;
    }
  }

  function _clearTrend() {
    if (_trendLines.uptrend) {
      try { _chart.removeSeries(_trendLines.uptrend); } catch(e) {}
    }
    if (_trendLines.downtrend) {
      try { _chart.removeSeries(_trendLines.downtrend); } catch(e) {}
    }
    _trendLines = {};
  }

  // ── Phase 3 : Fibonacci rendering ────────────────────────────
  function _renderFib() {
    _clearFib();
    if (!_technicalData || !_technicalData.fibonacci || !_technicalData.fibonacci.valid) return;

    const fib = _technicalData.fibonacci;
    (fib.levels || []).forEach(level => {
      try {
        const isGolden = level.ratio === 0.618;
        const isMajor = level.ratio === 0.5 || level.ratio === 0.382 || level.ratio === 0.786;
        const line = _candleSeries.createPriceLine({
          price: level.price,
          color: isGolden ? C.fibGolden : C.fib,
          lineWidth: isGolden ? 2 : 1,
          lineStyle: isGolden || isMajor
            ? LightweightCharts.LineStyle.Dashed
            : LightweightCharts.LineStyle.Dotted,
          axisLabelVisible: true,
          title: `Fib ${level.label}`,
        });
        _fibLines.push(line);
      } catch (e) {
        console.warn('[MarketChart] Fib line error:', e);
      }
    });
  }

  function _clearFib() {
    _fibLines.forEach(line => {
      try { _candleSeries.removePriceLine(line); } catch(e) {}
    });
    _fibLines = [];
  }

  // ── Technical info panel ──────────────────────────────────────
  function _updateTechnicalPanel() {
    const panel = document.getElementById('mc-ta-panel');
    if (!panel) return;

    const showSR = _activeIndicators.has('sr');
    const showTri = _activeIndicators.has('triangle');
    const showTrend = _activeIndicators.has('trend');
    const showFib = _activeIndicators.has('fib');

    if (!_technicalData || (!showSR && !showTri && !showTrend && !showFib)) {
      panel.classList.add('hidden');
      return;
    }

    let html = '';
    const ta = _technicalData;

    // Narrative (Phase 4) — affiché en premier quand disponible
    if (ta.narrative && (showSR || showTri || showTrend || showFib)) {
      html += `<div class="mc-ta-narrative">${ta.narrative}</div>`;
    }

    // Triangle info
    if (showTri && ta.triangle && ta.triangle.detected) {
      const tri = ta.triangle;
      const biasIcon = tri.breakout_bias === 'up' ? '▲' : (tri.breakout_bias === 'down' ? '▼' : '◆');
      const biasColor = tri.breakout_bias === 'up' ? C.bullish : (tri.breakout_bias === 'down' ? C.bearish : '#64748b');

      html += `<div class="mc-ta-badge" style="color:${C.triUpper}">${tri.type_label || 'Triangle'}</div>`;
      html += `<div class="mc-ta-row"><span class="mc-ta-label">Angle</span><span class="mc-ta-value">${tri.convergence_angle_deg}°</span></div>`;
      html += `<div class="mc-ta-row"><span class="mc-ta-label">Confiance</span><span class="mc-ta-value">${(tri.confidence * 100).toFixed(0)}%</span></div>`;
      if (tri.bars_to_apex != null) {
        html += `<div class="mc-ta-row"><span class="mc-ta-label">Apex</span><span class="mc-ta-value">~${tri.bars_to_apex} séances</span></div>`;
      }
      html += `<div class="mc-ta-row"><span class="mc-ta-label">Biais</span><span class="mc-ta-value" style="color:${biasColor}">${biasIcon} ${tri.breakout_bias} (${(tri.breakout_probability * 100).toFixed(0)}%)</span></div>`;
      if (tri.r_squared) {
        html += `<div class="mc-ta-row"><span class="mc-ta-label">R²</span><span class="mc-ta-value">H:${tri.r_squared.upper} L:${tri.r_squared.lower}</span></div>`;
      }
    }

    // S/R nearest info
    if (showSR && ta.support_resistance) {
      const sr = ta.support_resistance;
      if (sr.nearest_support || sr.nearest_resistance) {
        if (html) html += '<div style="margin-top:0.4rem;padding-top:0.4rem;border-top:1px solid rgba(100,240,200,0.08)"></div>';
        if (sr.nearest_support) {
          html += `<div class="mc-ta-row"><span class="mc-ta-label" style="color:${C.support}">Support</span><span class="mc-ta-value">${sr.nearest_support.price.toLocaleString()} (${sr.nearest_support.distance_pct > 0 ? '+' : ''}${sr.nearest_support.distance_pct}%)</span></div>`;
        }
        if (sr.nearest_resistance) {
          html += `<div class="mc-ta-row"><span class="mc-ta-label" style="color:${C.resistance}">Résist.</span><span class="mc-ta-value">${sr.nearest_resistance.price.toLocaleString()} (+${sr.nearest_resistance.distance_pct}%)</span></div>`;
        }
        const count = (sr.levels || []).length;
        html += `<div class="mc-ta-row"><span class="mc-ta-label">Niveaux</span><span class="mc-ta-value">${count} détectés</span></div>`;
      }
    }

    // Trendline info (Phase 3)
    if (showTrend && ta.trendlines) {
      const tl = ta.trendlines;
      if (tl.direction) {
        if (html) html += '<div style="margin-top:0.4rem;padding-top:0.4rem;border-top:1px solid rgba(100,240,200,0.08)"></div>';
        const dirIcon = tl.direction === 'up' ? '▲' : (tl.direction === 'down' ? '▼' : '◆');
        const dirColor = tl.direction === 'up' ? C.trendUp : (tl.direction === 'down' ? C.trendDown : '#64748b');
        html += `<div class="mc-ta-badge" style="color:${dirColor}">${dirIcon} ${tl.direction_label}</div>`;

        if (tl.uptrend && tl.uptrend.valid) {
          html += `<div class="mc-ta-row"><span class="mc-ta-label" style="color:${C.trendUp}">Uptrend</span><span class="mc-ta-value">${tl.uptrend.touches}t · force ${tl.uptrend.strength}</span></div>`;
        }
        if (tl.downtrend && tl.downtrend.valid) {
          html += `<div class="mc-ta-row"><span class="mc-ta-label" style="color:${C.trendDown}">Downtrend</span><span class="mc-ta-value">${tl.downtrend.touches}t · force ${tl.downtrend.strength}</span></div>`;
        }
      }
    }

    // Fibonacci info (Phase 3)
    if (showFib && ta.fibonacci && ta.fibonacci.valid) {
      const fib = ta.fibonacci;
      if (html) html += '<div style="margin-top:0.4rem;padding-top:0.4rem;border-top:1px solid rgba(100,240,200,0.08)"></div>';
      const fibDirIcon = fib.direction === 'up' ? '▲' : '▼';
      html += `<div class="mc-ta-badge" style="color:${C.fib}">Fibonacci ${fibDirIcon}</div>`;
      html += `<div class="mc-ta-row"><span class="mc-ta-label">Niveau</span><span class="mc-ta-value">${fib.current_level}</span></div>`;
      if (fib.nearest_fib) {
        html += `<div class="mc-ta-row"><span class="mc-ta-label">Proche</span><span class="mc-ta-value">${fib.nearest_fib.label} (${fib.nearest_fib.price.toLocaleString()}) ${fib.nearest_fib.distance_pct > 0 ? '+' : ''}${fib.nearest_fib.distance_pct}%</span></div>`;
      }
      html += `<div class="mc-ta-row"><span class="mc-ta-label">High</span><span class="mc-ta-value">${fib.swing_high.price.toLocaleString()} (${fib.swing_high.date})</span></div>`;
      html += `<div class="mc-ta-row"><span class="mc-ta-label">Low</span><span class="mc-ta-value">${fib.swing_low.price.toLocaleString()} (${fib.swing_low.date})</span></div>`;
    }

    // Volume profile (Phase 3b) — toujours affiché si un indicateur technique est actif
    if (ta.volume_profile && ta.volume_profile.avg_5 > 0 && (showSR || showTri || showTrend || showFib)) {
      const vp = ta.volume_profile;
      if (html) html += '<div style="margin-top:0.4rem;padding-top:0.4rem;border-top:1px solid rgba(100,240,200,0.08)"></div>';
      const ratioColor = vp.ratio_5_vs_20 >= 1.5 ? C.bullish : (vp.ratio_5_vs_20 <= 0.5 ? C.bearish : '#64748b');
      const trendIcon = vp.trend === 'expanding' ? '▲' : (vp.trend === 'contracting' ? '▼' : '─');
      html += `<div class="mc-ta-badge" style="color:${ratioColor}">Volume ${trendIcon} ${vp.trend_label}</div>`;
      html += `<div class="mc-ta-row"><span class="mc-ta-label">Moy. 5j</span><span class="mc-ta-value">${(vp.avg_5/1e6).toFixed(1)}M</span></div>`;
      html += `<div class="mc-ta-row"><span class="mc-ta-label">Moy. 20j</span><span class="mc-ta-value">${(vp.avg_20/1e6).toFixed(1)}M</span></div>`;
      html += `<div class="mc-ta-row"><span class="mc-ta-label">Ratio</span><span class="mc-ta-value" style="color:${ratioColor}">${vp.ratio_5_vs_20}x</span></div>`;
      // Mini sparkline des 5 dernières séances
      if (vp.last_5 && vp.last_5.length > 0) {
        const maxVol = Math.max(...vp.last_5.map(d => d.volume));
        let bars = '';
        vp.last_5.forEach(d => {
          const h = maxVol > 0 ? Math.max(4, Math.round((d.volume / maxVol) * 20)) : 4;
          const c = d.direction === 'up' ? C.bullish : C.bearish;
          bars += `<span style="display:inline-block;width:8px;height:${h}px;background:${c};margin:0 1px;vertical-align:bottom;border-radius:1px" title="${d.date}: ${(d.volume/1e6).toFixed(1)}M"></span>`;
        });
        html += `<div class="mc-ta-row"><span class="mc-ta-label">5 séances</span><span class="mc-ta-value" style="display:flex;align-items:end;gap:0">${bars}</span></div>`;
      }
    }

    // Signals
    if (ta.signals && ta.signals.length > 0 && (showSR || showTri || showTrend || showFib)) {
      html += '<div class="mc-ta-signals">';
      ta.signals.forEach(sig => {
        html += `<div class="mc-ta-signal ${sig.severity}">● ${sig.text}</div>`;
      });
      html += '</div>';
    }

    // Score
    if (ta.score != null && (showSR || showTri || showTrend || showFib)) {
      const scoreColor = ta.severity === 'critical' ? '#ef4444' : (ta.severity === 'high' ? '#f59e0b' : (ta.severity === 'medium' ? '#3b82f6' : '#64748b'));
      html += `<div class="mc-ta-row" style="margin-top:0.3rem;padding-top:0.3rem;border-top:1px solid rgba(100,240,200,0.08)"><span class="mc-ta-label">Score tech.</span><span class="mc-ta-value" style="color:${scoreColor}">${ta.score}/100 (${ta.severity})</span></div>`;
    }

    if (html) {
      panel.innerHTML = html;
      panel.classList.remove('hidden');
    } else {
      panel.classList.add('hidden');
    }
  }

  // ── Crosshair legend ───────────────────────────────────────────
  function _onCrosshairMove(param) {
    const el = document.getElementById('mc-legend-ohlc');
    if (!el) return;
    if (!param.time || !param.seriesData) {
      el.innerHTML = '';
      return;
    }
    const candle = param.seriesData.get(_candleSeries);
    if (!candle) { el.innerHTML = ''; return; }
    const vol = param.seriesData.get(_volumeSeries);
    const chg = candle.close - candle.open;
    const pct = candle.open ? ((chg / candle.open) * 100).toFixed(2) : '0.00';
    const color = chg >= 0 ? C.bullish : C.bearish;
    el.innerHTML =
      `O <span>${candle.open.toLocaleString()}</span> ` +
      `H <span>${candle.high.toLocaleString()}</span> ` +
      `L <span>${candle.low.toLocaleString()}</span> ` +
      `C <span style="color:${color}">${candle.close.toLocaleString()}</span> ` +
      `<span style="color:${color}">${chg >= 0 ? '+' : ''}${pct}%</span>` +
      (vol ? ` Vol <span>${(vol.value / 1e6).toFixed(1)}M</span>` : '');
  }

  // ── Header update ──────────────────────────────────────────────
  function _updateHeader(json) {
    const data = json.data;
    const last = data[data.length - 1];
    const prev = data.length > 1 ? data[data.length - 2] : last;

    document.getElementById('mc-symbol').textContent = `${json.name || _symbol} (${_symbol})`;
    document.getElementById('mc-price').textContent = last.close.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

    const chg = last.close - prev.close;
    const pct = prev.close ? ((chg / prev.close) * 100).toFixed(2) : '0.00';
    const changeEl = document.getElementById('mc-change');
    changeEl.textContent = `${chg >= 0 ? '+' : ''}${pct}%`;
    changeEl.className = 'mc-change ' + (chg >= 0 ? 'up' : 'down');

    const hlEl = document.getElementById('mc-hl');
    if (hlEl) hlEl.textContent = `H: ${last.high.toLocaleString()} L: ${last.low.toLocaleString()}`;

    const upd = document.getElementById('mc-updated');
    if (upd) upd.textContent = `${data.length} bougies · ${last.date}`;
  }

  // ── Controls binding ───────────────────────────────────────────
  function _bindControls() {
    // Period buttons
    document.querySelectorAll('#mc-periods .mc-btn').forEach(btn => {
      btn.addEventListener('click', function() {
        document.querySelectorAll('#mc-periods .mc-btn').forEach(b => b.classList.remove('active'));
        this.classList.add('active');
        _period = this.dataset.period;
        _fetchAndRender();
      });
    });

    // Interval buttons
    document.querySelectorAll('#mc-intervals .mc-btn').forEach(btn => {
      btn.addEventListener('click', function() {
        document.querySelectorAll('#mc-intervals .mc-btn').forEach(b => b.classList.remove('active'));
        this.classList.add('active');
        _interval = this.dataset.interval;
        _fetchAndRender();
      });
    });

    // Indicator toggles
    document.querySelectorAll('.mc-indicator-btn').forEach(btn => {
      btn.addEventListener('click', function() {
        const ind = this.dataset.ind;
        if (_activeIndicators.has(ind)) {
          _activeIndicators.delete(ind);
          this.classList.remove('active');
        } else {
          _activeIndicators.add(ind);
          this.classList.add('active');
        }
        _renderActiveIndicators();
      });
    });
  }

  return { init };
})();
