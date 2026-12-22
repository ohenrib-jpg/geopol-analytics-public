/**
 * stress_index_widget.js — Widget Stress Index composite standalone
 * Jauge SVG + decomposition 4 sources (VIX, Yield, GDELT, Volatilite).
 * Usage : <div id="stress-index-widget"></div>
 *         <script src="/static/js/stress_index_widget.js?v=1"></script>
 *
 * Pattern "pro" : autonome, zero dependance, auto-refresh.
 */
(function () {
  'use strict';

  var ENDPOINT   = '/flux-strategiques/api/stress-index';
  var REFRESH_MS = 600000; // 10 min
  var CONTAINER  = 'stress-index-widget';

  var LEVELS = [
    { max: 20, label: 'CALM',     color: '#44ccff', bg: 'rgba(68,204,255,0.10)'  },
    { max: 40, label: 'LOW',      color: '#64f0c8', bg: 'rgba(100,240,200,0.09)' },
    { max: 60, label: 'ELEVATED', color: '#ffb84c', bg: 'rgba(255,184,76,0.10)'  },
    { max: 80, label: 'HIGH',     color: '#ff8a50', bg: 'rgba(255,138,80,0.11)'  },
    { max: 100,label: 'EXTREME',  color: '#ff5f63', bg: 'rgba(255,95,99,0.12)'   },
  ];

  var COMP_LABELS = {
    vix:         'VIX / Fear&Greed',
    yield_curve: 'Yield Curve',
    gdelt_tone:  'GDELT Tone',
    volatility:  'Volatilite Mat.'
  };

  var COMP_ICONS = {
    vix:         '\u26A0',  // warning
    yield_curve: '\u2194',  // left-right arrow
    gdelt_tone:  '\uD83C\uDF10',  // globe
    volatility:  '\u2B06'   // up arrow
  };

  function getLevel(score) {
    for (var i = 0; i < LEVELS.length; i++) {
      if (score <= LEVELS[i].max) return LEVELS[i];
    }
    return LEVELS[LEVELS.length - 1];
  }

  function escH(s) {
    var d = document.createElement('span');
    d.textContent = s;
    return d.innerHTML;
  }

  /* ── SVG Gauge ─────────────────────────────────────────────── */
  function buildGaugeSVG(score, color) {
    var pct = Math.max(0, Math.min(100, score));
    // Arc from -135 to +135 degrees (270 total)
    var startAngle = -135;
    var endAngle   = startAngle + (pct / 100) * 270;
    var r = 60;
    var cx = 75, cy = 75;

    function polarToCartesian(angle) {
      var rad = (angle - 90) * Math.PI / 180;
      return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
    }

    var start = polarToCartesian(startAngle);
    var end   = polarToCartesian(endAngle);
    var bgEnd = polarToCartesian(startAngle + 270);
    var largeArc = (endAngle - startAngle) > 180 ? 1 : 0;

    return [
      '<svg viewBox="0 0 150 110" style="width:140px;height:auto">',
        // Background arc
        '<path d="M ' + start.x + ' ' + start.y +
          ' A ' + r + ' ' + r + ' 0 1 1 ' + bgEnd.x + ' ' + bgEnd.y + '"',
          ' fill="none" stroke="rgba(255,255,255,0.06)" stroke-width="10" stroke-linecap="round"/>',
        // Value arc
        pct > 0 ? (
          '<path d="M ' + start.x + ' ' + start.y +
            ' A ' + r + ' ' + r + ' 0 ' + largeArc + ' 1 ' + end.x + ' ' + end.y + '"' +
            ' fill="none" stroke="' + color + '" stroke-width="10" stroke-linecap="round"' +
            ' style="filter:drop-shadow(0 0 6px ' + color + '40)"/>'
        ) : '',
        // Score text
        '<text x="' + cx + '" y="' + (cy - 5) + '" text-anchor="middle"',
          ' fill="' + color + '" font-size="26" font-weight="700">' + Math.round(score) + '</text>',
        '<text x="' + cx + '" y="' + (cy + 12) + '" text-anchor="middle"',
          ' fill="rgba(255,255,255,0.5)" font-size="10">/100</text>',
      '</svg>'
    ].join('');
  }

  /* ── Component bars ────────────────────────────────────────── */
  function buildComponentBars(components) {
    if (!components) return '';
    var keys = ['vix', 'yield_curve', 'gdelt_tone', 'volatility'];
    var html = '<div style="display:flex;flex-direction:column;gap:5px;margin-top:8px">';

    keys.forEach(function(k) {
      var c = components[k];
      if (!c) return;
      // Source absente : « n/d », jamais un 0 ni un 50 (l'API publie normalized: null)
      var avail = !!c.available && c.normalized !== null && c.normalized !== undefined;
      var val = avail ? c.normalized : 0;
      var lvl = getLevel(val);
      var barColor = avail ? lvl.color : 'rgba(255,255,255,0.15)';
      var label = COMP_LABELS[k] || k;

      html += '<div style="display:flex;align-items:center;gap:6px;font-size:11px">';
      html += '<span style="width:100px;color:rgba(255,255,255,0.6);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' +
              escH(label) + '</span>';
      html += '<div style="flex:1;height:6px;background:rgba(255,255,255,0.06);border-radius:3px;overflow:hidden">';
      html += '<div style="width:' + Math.min(100, val) + '%;height:100%;background:' + barColor +
              ';border-radius:3px;transition:width .5s"></div>';
      html += '</div>';
      html += '<span style="width:28px;text-align:right;color:' + barColor + ';font-weight:600">' +
              (avail ? Math.round(val) : 'n/d') + '</span>';
      if (!avail) html += '<span style="font-size:10px;color:rgba(255,255,255,0.3)" title="Source indisponible">?</span>';
      html += '</div>';
    });

    html += '</div>';
    return html;
  }

  /* ── Render ─────────────────────────────────────────────────── */
  function render(el, data) {
    if (!data || !data.success || typeof data.score !== 'number') {
      el.innerHTML = '<div style="padding:12px;color:rgba(255,255,255,0.4);font-size:12px">Stress Index indisponible' +
                     (data && data.error ? ' (' + escH(data.error) + ')' : '') + '</div>';
      return;
    }

    var score = data.score;
    var lvl = getLevel(score);
    var quality = data.data_quality || {};

    el.innerHTML = [
      '<div style="',
        'background:rgba(20,20,35,0.85);',
        'border:1px solid rgba(255,255,255,0.08);',
        'border-left:3px solid ' + lvl.color + ';',
        'border-radius:8px;padding:12px 14px;',
        'font-family:-apple-system,system-ui,sans-serif;',
        'color:#e0e0e0">',

        '<div style="display:flex;align-items:center;gap:4px;margin-bottom:6px">',
          '<span style="font-size:11px;font-weight:600;letter-spacing:0.5px;color:rgba(255,255,255,0.5)">',
            'STRESS INDEX',
          '</span>',
          '<span style="',
            'font-size:10px;font-weight:700;padding:2px 6px;border-radius:3px;',
            'background:' + lvl.bg + ';color:' + lvl.color + '">',
            lvl.label,
          '</span>',
          quality.confidence ? (
            '<span style="margin-left:auto;font-size:9px;color:rgba(255,255,255,0.3)">' +
            quality.available_sources + '/' + quality.total_sources + ' src</span>'
          ) : '',
        '</div>',

        '<div style="display:flex;align-items:center;gap:12px">',
          '<div>' + buildGaugeSVG(score, lvl.color) + '</div>',
          '<div style="flex:1;min-width:0">',
            '<div style="font-size:11px;color:rgba(255,255,255,0.5);margin-bottom:4px">',
              escH(data.interpretation || ''),
            '</div>',
            buildComponentBars(data.components),
          '</div>',
        '</div>',

      '</div>'
    ].join('');
  }

  /* ── Fetch & refresh ───────────────────────────────────────── */
  function fetchAndRender(el) {
    var cached = window.fetchCached || fetch;
    cached(ENDPOINT)
      .then(function(r) { return r.json ? r.json() : r; })
      .then(function(data) { render(el, data); })
      .catch(function() { render(el, null); });
  }

  /* ── Init ───────────────────────────────────────────────────── */
  function init() {
    var el = document.getElementById(CONTAINER);
    if (!el) return;

    fetchAndRender(el);
    setInterval(function() { fetchAndRender(el); }, REFRESH_MS);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  // Expose for programmatic use
  window.StressIndexWidget = {
    refresh: function() {
      var el = document.getElementById(CONTAINER);
      if (el) fetchAndRender(el);
    }
  };
})();
