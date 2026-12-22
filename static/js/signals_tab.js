/* Onglet SIGNAUX FAIBLES de la page Sécurité & Gouvernance.
 * Lit /signals/api/{status,signals,series,dated-events}. Tous les textes passent par i18n (clés signals.*), le français est le repli.
 * Rien n'est inventé : une série sans historique suffisant s'affiche « base en constitution », jamais comme un écart. */
(function () {
  'use strict';

  var API = '/signals/api';
  var state = { loaded: false, status: null, events: [], dated: null, charts: {}, open: null };

  function t(key, fallback) {
    if (window.i18n && window.i18n.t) {
      var v = window.i18n.t(key);
      if (v && v !== key) return v;
    }
    return fallback || key;
  }
  function esc(s) {
    var d = document.createElement('div');
    d.textContent = String(s == null ? '' : s);
    return d.innerHTML;
  }
  var LOCALES = { fr: 'fr-FR', en: 'en-GB', es: 'es-ES', ru: 'ru-RU', zh: 'zh-CN' };
  function locale() {
    var lang = window.i18n && window.i18n.currentLang ? window.i18n.currentLang() : null;
    return LOCALES[lang] || undefined;
  }
  function num(n, digits) {
    if (n === null || n === undefined || typeof n !== 'number' || !isFinite(n)) return '—';
    return n.toLocaleString(locale(), { maximumFractionDigits: digits == null ? 2 : digits });
  }
  function el(id) { return document.getElementById(id); }
  function getJson(url) {
    return fetch(url, { headers: { 'Accept': 'application/json' } }).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    });
  }

  // clé de traduction d'une mesure : l'identifiant sans point (le moteur d'i18n coupe les clés sur les points)
  function keyOf(id) { return String(id).replace(/\./g, '_'); }
  function metricLabel(info) { return t('signals.metrics.' + (info.i18n_key || keyOf(info.id)) + '.label', info.label); }
  function metricMethod(info) { return t('signals.metrics.' + (info.i18n_key || keyOf(info.id)) + '.method', info.method); }
  function unitText(info) { return info.unit_key ? t('signals.units.' + info.unit_key, info.unit) : (info.unit || ''); }
  function levelText(level) { return t('signals.level.' + level, level); }
  function statusText(status) { return t('signals.status.' + status, status); }
  function subjectText(subject) { return String(subject || '').replace(/^[a-z]+:/, ''); }
  function badge(level, direction) {
    if (!level || level === 'none') return '<span class="sig-badge sig-lvl-none">—</span>';
    var arrow = direction === 'up' ? '▲' : direction === 'down' ? '▼' : '◆';
    var dir = direction ? t('signals.dir.' + direction, direction) : '';
    return '<span class="sig-badge sig-lvl-' + esc(level) + '" title="' + esc(levelText(level) + (dir ? ' · ' + dir : '')) + '">' +
      arrow + ' ' + esc(levelText(level)) + '</span>';
  }

  // une adresse n'est affichée comme lien que si elle est en http(s) : jamais « javascript: » venu d'une source externe
  function safeUrl(u) { return /^https?:\/\//i.test(String(u || '')) ? String(u) : ''; }

  /* ---- chargement ---------------------------------------------------------------------------------------------------- */
  function load() {
    var box = el('sig-events');
    if (box && !state.loaded) box.innerHTML = '<div class="empty-state"><span class="spinner"></span></div>';
    var dated = getJson(API + '/dated-events').catch(function () { return null; });     // un échec ici ne masque pas le reste
    return Promise.all([getJson(API + '/status'), getJson(API + '/signals'), dated]).then(function (res) {
      state.status = res[0] && res[0].status;
      state.warming = !!(res[0] && res[0].warming);
      state.events = (res[1] && res[1].events) || [];
      state.dated = res[2] && res[2].success ? (res[2].events || []) : null;
      state.generatedAt = (res[1] && res[1].generated_at) || (state.status && state.status.generated_at) || null;
      state.loaded = true;
      render();
    }).catch(function () {
      ['sig-events', 'sig-dated', 'sig-series', 'sig-recorders'].forEach(function (id) {
        var e = el(id);
        if (e) e.innerHTML = '<div class="empty-state">' + esc(t('signals.ui.error', 'Données indisponibles.')) + '</div>';
      });
    });
  }

  /* ---- rendu ---------------------------------------------------------------------------------------------------------- */
  function render() {
    renderKpis();
    renderEvents();
    renderDated();
    renderSeries();
    renderRecorders();
  }

  function renderKpis() {
    var s = state.status || {};
    var levels = s.levels || {};
    var series = s.series || [];
    var count = function (status) { return series.filter(function (r) { return r.status === status; }).length; };
    var active = (levels.active || 0) + (levels.extreme || 0);
    var cards = [
      ['signals.ui.kpi_active', 'Écarts actifs', active],
      ['signals.ui.kpi_watch', 'À surveiller', levels.watch || 0],
      ['signals.ui.kpi_series', 'Séries suivies', series.length],
      ['signals.ui.kpi_building', 'En constitution', count('building')],
      ['signals.ui.kpi_stale', 'Périmées', count('stale')]
    ];
    var html = cards.map(function (c) {
      return '<div class="sig-kpi"><div class="sig-kpi-v">' + esc(num(c[2], 0)) + '</div><div class="sig-kpi-l">' +
        esc(t(c[0], c[1])) + '</div></div>';
    }).join('');
    var when = state.generatedAt ? new Date(state.generatedAt) : null;
    html += '<div class="sig-kpi"><div class="sig-kpi-v sig-kpi-small">' + esc(when && !isNaN(when) ? when.toLocaleString(locale()) : '—') +
      '</div><div class="sig-kpi-l">' + esc(t('signals.ui.kpi_updated', 'Dernier calcul')) + '</div></div>';
    var e = el('sig-kpis');
    if (e) e.innerHTML = html;
  }

  function renderEvents() {
    var box = el('sig-events');
    if (!box) return;
    if (state.warming && !state.events.length) {
      box.innerHTML = '<div class="empty-state">' + esc(t('signals.ui.warming', 'Les premières mesures arrivent : l\'enregistrement a démarré, la page se remplit au fil des heures.')) + '</div>';
      return;
    }
    var showWatch = !el('sig-show-watch') || el('sig-show-watch').checked;
    var rows = state.events.filter(function (e) { return showWatch || e.level !== 'watch'; });
    if (!rows.length) {
      box.innerHTML = '<div class="empty-state">' + esc(t('signals.ui.events_empty', 'Aucun écart notable à ce jour.')) + '</div>';
      return;
    }
    var head = ['col_level', 'col_measure', 'col_subject', 'col_z', 'col_pct', 'col_value', 'col_ref'].map(function (k) {
      return '<th>' + esc(t('signals.ui.' + k, k)) + '</th>';
    }).join('');
    var body = rows.map(function (e, i) {
      var info = e.info || {};
      var ref = e.reference || {};
      return '<tr class="sig-row" tabindex="0" role="button" aria-expanded="false" data-i="' + i + '">' +
        '<td>' + badge(e.level, e.direction) + '</td>' +
        '<td>' + esc(metricLabel(info)) + (info.derived ? ' <span class="sig-tag" title="' + esc(t('signals.ui.derived', 'indice dérivé : ne confirme aucun autre signal')) + '">∑</span>' : '') + '</td>' +
        '<td class="mono">' + esc(subjectText(e.subject)) + '</td>' +
        '<td class="mono">' + esc(num(e.z, 1)) + '</td>' +
        '<td class="mono">' + esc(num(e.percentile, 0)) + '</td>' +
        '<td class="mono">' + esc(num(e.raw, 2)) + ' <span class="dim">' + esc(unitText(info)) + '</span></td>' +
        '<td class="mono">' + esc(num(ref.median, 2)) + ' <span class="dim">(n=' + esc(ref.n) + ')</span></td></tr>' +
        '<tr class="sig-detail" id="sig-detail-' + i + '" hidden><td colspan="7"></td></tr>';
    }).join('');
    box.innerHTML = '<div class="sig-tablewrap"><table class="sig-table"><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table></div>';
    box.querySelectorAll('.sig-row').forEach(function (tr) {
      var toggle = function () { toggleDetail(rows, parseInt(tr.getAttribute('data-i'), 10), tr); };
      tr.addEventListener('click', toggle);
      tr.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); toggle(); } });
    });
  }

  function line(label, value) {
    return '<div class="sig-card-line"><span class="sig-card-k">' + esc(label) + '</span><span class="sig-card-v">' + value + '</span></div>';
  }

  /* ---- événements datés : relations et décisions (faits, jamais des niveaux) ------------------------------------------------ */
  function dated(group, key, fallback) { return t('signals.' + group + '.' + key, fallback || key); }
  function targetText(code) { return code === '*' ? t('signals.ui.rel_general', 'général') : code; }

  function partiesText(e) {
    var d = e.detail || {};
    if (e.family === 'bilateral_shift' && d.pair && d.pair.length === 2) return d.pair[0] + ' – ' + d.pair[1];
    var targets = (e.targets || []).map(targetText).join(', ');
    return (e.actor || '') + ' → ' + (targets || '—');
  }

  // la ligne propre à chaque famille, bâtie avec des libellés traduits (jamais une phrase du français figée)
  function datedReading(e) {
    var d = e.detail || {}, parts = [];
    if (e.family === 'un_resolution') {
      var measures = (d.measures || []).map(function (k) { return dated('flag', k); });
      if (d.resolution) parts.push('S/RES/' + d.resolution + (d.year ? '(' + d.year + ')' : ''));
      if (measures.length) parts.push(t('signals.ui.rel_measures', 'mesures lues dans le texte') + ' : ' + measures.join(', '));
    } else if (e.family === 'un_vote') {
      parts.push(dated('result', d.result || 'unknown'));
      parts.push(t('signals.ui.rel_for', 'pour') + ' ' + num(d.in_favour, 0));
      if ((d.against || []).length) parts.push(t('signals.ui.rel_against', 'contre') + ' ' + d.against.join(', '));
      if ((d.abstaining || []).length) parts.push(t('signals.ui.rel_abstain', 'abstentions') + ' ' + d.abstaining.join(', '));
      if ((d.vetoes || []).length) parts.push(t('signals.ui.rel_veto', 'veto de') + ' ' + d.vetoes.join(', '));
    } else if (e.family === 'bilateral_shift') {
      if (d.metric) parts.push(dated('shift', d.metric));
      if (typeof d.z === 'number') parts.push('z = ' + num(d.z, 1));
      if (d.window_days) parts.push(num(d.window_days, 0) + ' ' + t('signals.ui.rel_window', 'jours'));
      if ((d.families || []).length) parts.push(t('signals.ui.rel_corroborated', 'corroboré par') + ' ' + d.families.map(function (f) { return dated('corro', f); }).join(', '));
    } else if (e.family === 'advisory') {
      parts.push(t('signals.ui.rel_level', 'niveau') + ' ' + (d.from == null ? '—' : d.from) + ' → ' + (d.to == null ? '—' : d.to) + (d.partial_to ? ' ' + t('signals.ui.rel_partial', '(consigne limitée à certaines régions)') : ''));
    }
    return parts.join(' · ');
  }

  function renderDated() {
    var box = el('sig-dated');
    if (!box) return;
    if (state.dated === null) {
      box.innerHTML = '<div class="empty-state">' + esc(t('signals.ui.error', 'Données indisponibles.')) + '</div>';
      return;
    }
    if (!state.dated.length) {
      box.innerHTML = '<div class="empty-state">' + esc(t('signals.ui.rel_empty', 'Aucun événement daté sur cette période.')) + '</div>';
      return;
    }
    var rows = state.dated;
    var head = ['col_day', 'col_family', 'col_parties', 'col_severity', 'col_stance', 'col_event'].map(function (k) {
      return '<th>' + esc(t('signals.ui.' + k, k)) + '</th>';
    }).join('');
    var body = rows.map(function (e, i) {
      return '<tr class="sig-row" tabindex="0" role="button" aria-expanded="false" data-i="' + i + '">' +
        '<td class="mono">' + esc(e.date) + '</td>' +
        '<td>' + esc(dated('family', e.family)) + '</td>' +
        '<td class="mono">' + esc(partiesText(e)) + '</td>' +
        '<td class="mono" title="' + esc(t('signals.ui.rel_scale', '')) + '">' + esc(num(e.severity, 0)) + '</td>' +
        '<td>' + esc(e.stance ? dated('stance', e.stance) : '—') + '</td>' +
        '<td>' + esc(e.title) + '</td></tr>' +
        '<tr class="sig-detail" id="sig-ddetail-' + i + '" hidden><td colspan="6"></td></tr>';
    }).join('');
    box.innerHTML = '<div class="sig-tablewrap"><table class="sig-table"><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table></div>';
    box.querySelectorAll('.sig-row').forEach(function (tr) {
      var toggle = function () { toggleDated(rows, parseInt(tr.getAttribute('data-i'), 10), tr); };
      tr.addEventListener('click', toggle);
      tr.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); toggle(); } });
    });
  }

  function toggleDated(rows, i, tr) {
    var detail = el('sig-ddetail-' + i);
    if (!detail) return;
    var opening = detail.hidden;
    var box = el('sig-dated');
    box.querySelectorAll('.sig-detail').forEach(function (d) { d.hidden = true; });
    box.querySelectorAll('.sig-row').forEach(function (r) { r.setAttribute('aria-expanded', 'false'); });
    if (!opening) return;
    detail.hidden = false;
    tr.setAttribute('aria-expanded', 'true');
    var e = rows[i], link = safeUrl(e.url);
    detail.firstElementChild.innerHTML = '<div class="sig-card">' +
      line(t('signals.ui.rel_d_reading', 'Détail'), esc(datedReading(e) || '—')) +
      (e.summary ? line(t('signals.ui.rel_d_summary', 'Résumé'), esc(e.summary)) : '') +
      (link ? line(t('signals.ui.rel_d_link', 'Texte ou compte rendu officiel'), '<a href="' + esc(link) + '" target="_blank" rel="noopener noreferrer">' + esc(link) + '</a>') : '') +
      line(t('signals.ui.col_severity', 'Intensité'), esc(t('signals.ui.rel_scale', ''))) + '</div>';
  }

  function toggleDetail(rows, i, tr) {
    var detail = el('sig-detail-' + i);
    if (!detail) return;
    var opening = detail.hidden;
    document.querySelectorAll('.sig-detail').forEach(function (d) { d.hidden = true; });
    document.querySelectorAll('.sig-row').forEach(function (r) { r.setAttribute('aria-expanded', 'false'); });
    if (!opening) return;
    detail.hidden = false;
    tr.setAttribute('aria-expanded', 'true');
    var e = rows[i], info = e.info || {}, ref = e.reference || {}, q = e.quality || {};
    var limits = (info.limits || []).map(function (code) {
      return '<li>' + esc(t('signals.limits.' + code, (info.limits_fr || {})[code] || code)) + '</li>';
    }).join('');
    var flags = [];
    if (q.partial) flags.push(esc(t('signals.ui.partial', 'valeur du jour en cours, encore réécrite')));
    if (info.derived) flags.push(esc(t('signals.ui.derived', 'indice dérivé : ne confirme aucun autre signal')));
    var url = API + '/series?metric=' + encodeURIComponent(e.metric) + '&subject=' + encodeURIComponent(e.subject);
    detail.firstElementChild.innerHTML =
      '<div class="sig-card">' +
      '<div class="sig-card-head">' + badge(e.level, e.direction) + ' <strong>' + esc(metricLabel(info)) + '</strong> · <span class="mono">' + esc(e.subject) + '</span></div>' +
      '<div class="sig-card-grid"><div>' +
      line(t('signals.ui.card_what', 'Mesure'), esc(metricMethod(info))) +
      line(t('signals.ui.card_observed', 'Observé'), '<span class="mono">' + esc(num(e.raw, 3)) + '</span> ' + esc(unitText(info)) + ' · ' + esc(e.day)) +
      line(t('signals.ui.card_reference', 'Référence'), '<span class="mono">' + esc(t('signals.ui.median', 'médiane')) + ' ' + esc(num(ref.median, 3)) + ' · MAD ' + esc(num(ref.mad, 3)) +
        (ref.floored ? ' → ' + esc(num(ref.mad_effective, 3)) + ' (' + esc(t('signals.ui.floored', 'plancher')) + ')' : '') + ' · n=' + esc(ref.n) + ' · ' + esc(ref.start || '') + ' → ' + esc(ref.end || '') + '</span>') +
      line(t('signals.ui.card_deviation', 'Écart'), '<span class="mono">z = ' + esc(num(e.z, 2)) + ' · ' + esc(t('signals.ui.percentile', 'percentile')) + ' ' + esc(num(e.percentile, 1)) + '</span>') +
      line(t('signals.ui.card_persistence', 'Persistance'), '<span class="mono">' + esc(e.hits) + ' / ' + esc(e.reads) + '</span> ' + esc(t('signals.ui.persistence_note', 'derniers relevés au-dessus du seuil actif')))
      + (flags.length ? line(t('signals.ui.card_quality', 'Qualité'), flags.join(' · ')) : '') +
      line(t('signals.ui.card_family', 'Famille de sources'), '<span class="mono">' + esc(info.family || '') + '</span>') +
      (limits ? line(t('signals.ui.card_limits', 'Limites'), '<ul class="sig-limits">' + limits + '</ul>') : '') +
      '<div class="sig-card-actions"><a class="btn-emma" href="' + esc(url + '&days=365&format=csv') + '">' + esc(t('signals.ui.export', 'Série et référence (CSV)')) + '</a></div>' +
      '</div><div><div class="sig-chart-title">' + esc(t('signals.ui.chart_title', 'Série, médiane et bande de ±2,5 écarts robustes')) + '</div>' +
      '<div class="sig-chart"><canvas id="sig-chart-' + i + '"></canvas></div></div></div></div>';
    drawChart(i, url + '&days=90', info);
  }

  function drawChart(i, url, info) {
    var canvas = el('sig-chart-' + i);
    if (!canvas || typeof Chart === 'undefined') return;
    getJson(url).then(function (res) {
      var pts = (res.series && res.series.points) || [];
      if (state.charts[i]) { state.charts[i].destroy(); delete state.charts[i]; }
      var css = getComputedStyle(document.documentElement);
      var accent = (css.getPropertyValue('--accent') || '#6fe3c1').trim() || '#6fe3c1';
      var dim = (css.getPropertyValue('--dim') || '#8892a6').trim() || '#8892a6';
      var labels = pts.map(function (p) { return p.day; });
      state.charts[i] = new Chart(canvas.getContext('2d'), {
        type: 'line',
        data: {
          labels: labels,
          datasets: [
            { label: t('signals.ui.band_low', 'borne basse'), data: pts.map(function (p) { return p.lower; }), borderWidth: 0, pointRadius: 0, fill: false },
            { label: t('signals.ui.band', 'bande ±2,5'), data: pts.map(function (p) { return p.upper; }), borderWidth: 0, pointRadius: 0, fill: '-1', backgroundColor: 'rgba(140,150,170,.18)' },
            { label: t('signals.ui.median', 'médiane'), data: pts.map(function (p) { return p.median; }), borderColor: dim, borderDash: [5, 4], borderWidth: 1, pointRadius: 0, fill: false },
            { label: unitText(info), data: pts.map(function (p) { return p.value; }), borderColor: accent, borderWidth: 2, pointRadius: 2, fill: false, spanGaps: false }
          ]
        },
        options: {
          responsive: true, maintainAspectRatio: false, animation: false,
          plugins: { legend: { display: false } },
          scales: { x: { ticks: { maxTicksLimit: 6, color: dim } }, y: { ticks: { color: dim } } }
        }
      });
    }).catch(function () {
      var box = canvas.parentElement;
      if (box) box.innerHTML = '<div class="empty-state">' + esc(t('signals.ui.error', 'Données indisponibles.')) + '</div>';
    });
  }

  function renderSeries() {
    var box = el('sig-series');
    if (!box) return;
    var metrics = state.status && state.status.series;
    if (!metrics || !metrics.length) {
      box.innerHTML = '<div class="empty-state">' + esc(t('signals.ui.series_empty', 'Aucune série enregistrée pour le moment.')) + '</div>';
      return;
    }
    var showBuilding = !el('sig-show-building') || el('sig-show-building').checked;
    var rows = metrics.filter(function (r) { return showBuilding || r.status !== 'building'; });
    var head = ['col_measure', 'col_subject', 'col_days', 'col_status', 'col_level', 'col_day'].map(function (k) {
      return '<th>' + esc(t('signals.ui.' + k, k)) + '</th>';
    }).join('');
    var body = rows.map(function (r) {
      var building = r.status === 'building';
      var progress = building ? '<progress max="' + esc(r.needed) + '" value="' + esc(r.n) + '" aria-label="' + esc(r.n + '/' + r.needed) + '"></progress> ' + esc(r.n) + '/' + esc(r.needed) : esc(r.days);
      return '<tr><td>' + esc(t('signals.metrics.' + keyOf(r.metric) + '.label', r.metric)) + '</td><td class="mono">' + esc(subjectText(r.subject)) + '</td><td class="mono">' + progress +
        '</td><td>' + esc(statusText(r.status)) + '</td><td>' + badge(r.level, r.direction) + '</td><td class="mono">' + esc(r.last_day) + '</td></tr>';
    }).join('');
    box.innerHTML = '<div class="sig-tablewrap"><table class="sig-table"><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table></div>';
  }

  function renderRecorders() {
    var box = el('sig-recorders');
    if (!box) return;
    var rec = (state.status && state.status.recorders) || {};
    var names = Object.keys(rec);
    if (!names.length) { box.innerHTML = ''; return; }
    box.innerHTML = names.map(function (name) {
      var r = rec[name] || {};
      var bad = !!r.error;
      return '<div class="eco-mini-card"><span class="eco-mini-name">' + esc(t('signals.recorder.' + name, name)) + '</span><span class="eco-mini-val">' +
        (bad ? '✗ ' + esc(r.error) : '✓ ' + esc(num(r.observations, 0)) + ' ' + esc(t('signals.ui.observations', 'observations'))) + '</span></div>';
    }).join('');
  }

  document.addEventListener('i18n:ready', function () { if (state.loaded) render(); });
  document.addEventListener('DOMContentLoaded', function () {
    ['sig-show-watch', 'sig-show-building'].forEach(function (id) {
      var box = el(id);
      if (box) box.addEventListener('change', function () { renderEvents(); renderSeries(); });
    });
  });

  window.SignalsTab = { load: load };
})();
