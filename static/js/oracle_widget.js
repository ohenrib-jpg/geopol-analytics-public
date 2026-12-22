/**
 * oracle_widget.js — Widget Oracle Prospective autonome
 * Affiche la tension géopolitique mondiale en temps réel.
 * Usage : <div id="oracle-widget"></div>
 *         <script src="/static/js/oracle_widget.js?v=1"></script>
 *
 * Pas de dépendances externes. S'auto-initialise.
 * Rafraîchissement automatique toutes les 5 minutes.
 */
(function () {
  'use strict';

  /* ── Config ─────────────────────────────────────────────────── */
  var ENDPOINT      = '/oracle/latest';
  var REFRESH_MS    = 300000; // 5 min
  var CACHE_KEY     = '_ow_cache';
  var CACHE_TTL     = 240000; // 4 min (légèrement inférieur au refresh)

  /* ── Palette tension ─────────────────────────────────────────── */
  var LEVELS = [
    { min: 0.75, label: 'CRITIQUE',   color: '#ff5f63', bg: 'rgba(255,95,99,0.12)'   },
    { min: 0.55, label: 'ÉLEVÉE',     color: '#ff8a50', bg: 'rgba(255,138,80,0.11)'  },
    { min: 0.40, label: 'MODÉRÉE',    color: '#ffb84c', bg: 'rgba(255,184,76,0.10)'  },
    { min: 0.25, label: 'BASSE',      color: '#64f0c8', bg: 'rgba(100,240,200,0.09)' },
    { min: 0.00, label: 'TRÈS BASSE', color: '#44ccff', bg: 'rgba(68,204,255,0.08)'  },
  ];

  function getLevel(t) {
    for (var i = 0; i < LEVELS.length; i++) {
      if (t >= LEVELS[i].min) return LEVELS[i];
    }
    return LEVELS[LEVELS.length - 1];
  }

  /* ── HTML du widget ──────────────────────────────────────────── */
  function buildWidget(el) {
    el.innerHTML = [
      '<a href="/dashboard" id="ow-link" style="',
        'display:block;text-decoration:none;',
        'border-radius:8px;padding:10px 14px;',
        'border:1px solid rgba(100,240,200,0.15);',
        'background:rgba(6,14,22,0.80);',
        'backdrop-filter:blur(6px);',
        'transition:border-color .25s,box-shadow .25s;',
        'font-family:\'IBM Plex Mono\',monospace;">',

        /* Ligne supérieure */
        '<div style="display:flex;align-items:center;gap:10px;margin-bottom:7px">',
          '<span style="font-size:8px;letter-spacing:.12em;color:#4a6070;font-weight:600">',
            'ORACLE PROSPECTIVE',
          '</span>',
          '<span style="flex:1;height:1px;background:rgba(100,240,200,0.10)"></span>',
          '<span id="ow-ts" style="font-size:7px;color:#3a5060">—</span>',
        '</div>',

        /* Jauge */
        '<div style="display:flex;align-items:center;gap:8px;margin-bottom:8px">',
          '<div style="flex:1;height:5px;border-radius:3px;background:rgba(255,255,255,0.06);overflow:hidden">',
            '<div id="ow-bar" style="height:100%;width:0%;border-radius:3px;transition:width .8s ease,background .4s ease"></div>',
          '</div>',
          '<b id="ow-score" style="font-size:11px;min-width:28px;text-align:right">—</b>',
        '</div>',

        /* Label + conf + domaines */
        '<div style="display:flex;align-items:baseline;gap:12px;flex-wrap:wrap">',
          '<b id="ow-label" style="font-size:12px;letter-spacing:.04em">—</b>',
          '<span style="font-size:9px;color:#4a6070">',
            'Conf. <b id="ow-conf" style="color:#7a9099">—</b>',
          '</span>',
          '<span style="margin-left:auto;display:flex;gap:8px">',
            '<span id="ow-eco" style="font-size:8px;color:#4a6070">ECO <b>—</b></span>',
            '<span id="ow-pol" style="font-size:8px;color:#4a6070">POL <b>—</b></span>',
            '<span id="ow-emo" style="font-size:8px;color:#4a6070">EMO <b>—</b></span>',
          '</span>',
        '</div>',

      '</a>'
    ].join('');

    /* Hover */
    var link = el.querySelector('#ow-link');
    link.addEventListener('mouseenter', function () {
      link.style.borderColor = 'rgba(100,240,200,0.30)';
      link.style.boxShadow   = '0 2px 16px rgba(0,0,0,0.25)';
    });
    link.addEventListener('mouseleave', function () {
      link.style.borderColor = 'rgba(100,240,200,0.15)';
      link.style.boxShadow   = '';
    });
  }

  /* ── Rendu données ───────────────────────────────────────────── */
  function render(el, data) {
    if (!data || data.empty) {
      var lbl = el.querySelector('#ow-label');
      if (lbl) lbl.textContent = 'Pipeline en attente';
      return;
    }

    var t   = data.tension_score != null ? data.tension_score : 0;
    var pct = Math.round(t * 100);
    var lvl = getLevel(t);

    /* Jauge */
    var bar = el.querySelector('#ow-bar');
    if (bar) { bar.style.width = pct + '%'; bar.style.background = lvl.color; }

    /* Score */
    var score = el.querySelector('#ow-score');
    if (score) { score.textContent = pct + '%'; score.style.color = lvl.color; }

    /* Label */
    var label = el.querySelector('#ow-label');
    if (label) { label.textContent = lvl.label; label.style.color = lvl.color; }

    /* Fond du lien */
    var link = el.querySelector('#ow-link');
    if (link) link.style.background = lvl.bg.replace('0.', '0.0').replace('rgba', 'rgba') + ', rgba(6,14,22,0.80)';

    /* Confiance */
    var conf = el.querySelector('#ow-conf');
    if (conf) conf.textContent = Math.round((data.confidence || 0) * 100) + '%';

    /* Domaines */
    var ds = data.domain_scores || {};
    _domainEl(el, '#ow-eco', ds.economic);
    _domainEl(el, '#ow-pol', ds.political);
    _domainEl(el, '#ow-emo', ds.emotional);

    /* Timestamp */
    var tsEl = el.querySelector('#ow-ts');
    if (tsEl) {
      var ts = data.timestamp || data.timestamp_t || '';
      if (ts) {
        var d = new Date(ts);
        tsEl.textContent = d.toLocaleDateString('fr-FR', {day:'2-digit', month:'2-digit'}) +
                           ' ' + d.toLocaleTimeString('fr-FR', {hour:'2-digit', minute:'2-digit'});
      }
    }
  }

  function _domainEl(el, sel, val) {
    var node = el.querySelector(sel);
    if (!node) return;
    var b = node.querySelector('b');
    if (b) b.textContent = val != null ? Math.round(val * 100) : '—';
  }

  /* ── Fetch avec cache mémoire ────────────────────────────────── */
  var _cache = null;
  var _cacheAt = 0;

  function fetchOracle(cb) {
    var now = Date.now();
    if (_cache && now - _cacheAt < CACHE_TTL) { cb(null, _cache); return; }

    fetch(ENDPOINT, { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d && d.success) { _cache = d; _cacheAt = now; }
        cb(null, d);
      })
      .catch(function (e) { cb(e, null); });
  }

  /* ── Init ────────────────────────────────────────────────────── */
  function init() {
    var targets = document.querySelectorAll('#oracle-widget, .oracle-widget');
    if (!targets.length) return;

    targets.forEach(function (el) { buildWidget(el); });

    function refresh() {
      fetchOracle(function (err, data) {
        if (!err) {
          targets.forEach(function (el) { render(el, data); });
        }
      });
    }

    refresh();
    setInterval(refresh, REFRESH_MS);
  }

  /* Lancer après le DOM */
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
