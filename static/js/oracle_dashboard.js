/**
 * Oracle Dashboard — 6 panneaux (Basava et al. 2023 principles)
 * Trajectoire | Epistemique | Domaines | GT | Provenance | Validation
 */
(function() {
  'use strict';

  // ── Constantes ──────────────────────────────────────────────────
  const API = {
    latest:     '/oracle/latest',
    history:    '/oracle/history?limit=50',
    epistemic:  '/oracle/epistemic',
    gtOverlay:  '/oracle/game-theory/overlay',
    weights:    '/oracle/weights',
    outcomes:   '/oracle/outcomes?limit=30',
  };

  const COLORS = {
    eco: '#44ccff', sup: '#5eead4', pol: '#ff5f63', emo: '#ffb84c', gt: '#b388ff',
    purple: '#bda4ff', green: '#22c55e', amber: '#eab308', red: '#ef4444',
  };

  const RISK_CSS = {
    low: 'orc-risk-low', moderate: 'orc-risk-moderate', elevated: 'orc-risk-elevated',
    high: 'orc-risk-high', critical: 'orc-risk-critical', unknown: 'orc-risk-unknown',
  };

  // ── i18n helper ─────────────────────────────────────────────────
  function _t(key) {
    return (window.i18n && window.i18n.t) ? window.i18n.t(key) : null;
  }

  function domainMeta() {
    return {
      economic:    { label: _t('oracle.domain_eco')    || 'Economic',        color: COLORS.eco, type: 'DIRECT',  source: 'Market regime, TIPS real rates, energy stress, Fear & Greed, agri inputs' },
      supply:      { label: _t('oracle.domain_sup')    || 'Flows and supply', color: COLORS.sup, type: 'DIRECT',  source: 'Freight, LSI, AIS transits, ports, GDELT tone' },
      political:   { label: _t('oracle.domain_pol')    || 'Political',       color: COLORS.pol, type: 'DIRECT',  source: 'ACLED, conflict index, sanctions, EU measures, relations, deaths, Oracle events' },
      emotional:   { label: _t('oracle.domain_emo')    || 'Emotional',       color: COLORS.emo, type: 'INFERE',  source: 'Social sentiment, Facteur Z, OSoME propagation' },
      game_theory: { label: _t('oracle.domain_gt')     || 'Game Theory',     color: COLORS.gt,  type: 'INFERE',  source: 'Game theory scenarios (Nash equilibria)' },
    };
  }

  let tensionChart = null;
  let domainsChart = null;
  let validationChart = null;

  // ── Helpers ─────────────────────────────────────────────────────
  function tensionColor(s) {
    if (s >= 0.75) return COLORS.red;
    if (s >= 0.55) return '#f97316';
    if (s >= 0.40) return COLORS.amber;
    if (s >= 0.25) return COLORS.green;
    return '#86efac';
  }

  async function fetchJSON(url) {
    try {
      const r = await fetch(url);
      if (!r.ok) return null;
      return await r.json();
    } catch { return null; }
  }

  // ── Panel 1 : Trajectoire ──────────────────────────────────────
  function updateTensionChart(historyData) {
    const ctx = document.getElementById('orc-tension-chart');
    if (!ctx) return;

    if (!historyData || !historyData.data || historyData.data.length === 0) {
      ctx.parentElement.innerHTML = '<div class="orc-empty">' + (_t('oracle.no_history') || 'No historical data') + '</div>';
      return;
    }

    const rows = historyData.data.slice().reverse();
    const labels = rows.map(r => {
      const d = new Date(r.timestamp || r.timestamp_t);
      return d.toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit' });
    });

    const tensions   = rows.map(r => r.tension_score ?? null);
    const rawT       = rows.map(r => r.raw_tension ?? null);
    const belBand    = rows.map(r => r.ds_bel_tension ?? null);
    const plBand     = rows.map(r => r.ds_pl_tension ?? null);

    // Point colors based on tension zones
    const pointColors = tensions.map(t => tensionColor(t || 0));

    const datasets = [
      {
        label: 'Pl(H) — plafond',
        data: plBand,
        borderColor: 'transparent',
        backgroundColor: 'rgba(189,164,255,0.08)',
        fill: false,
        pointRadius: 0,
        order: 3,
      },
      {
        label: 'Bel(H) — plancher',
        data: belBand,
        borderColor: 'transparent',
        backgroundColor: 'rgba(189,164,255,0.12)',
        fill: '-1',
        pointRadius: 0,
        order: 2,
      },
      {
        label: 'Tension (corrigee)',
        data: tensions,
        borderColor: COLORS.purple,
        backgroundColor: 'transparent',
        borderWidth: 2,
        pointRadius: 3,
        pointBackgroundColor: pointColors,
        fill: false,
        order: 0,
      },
      {
        label: 'Tension (brute)',
        data: rawT,
        borderColor: 'rgba(189,164,255,0.3)',
        borderDash: [4, 4],
        borderWidth: 1,
        pointRadius: 0,
        fill: false,
        order: 1,
      },
    ];

    if (tensionChart) { tensionChart.destroy(); tensionChart = null; }

    tensionChart = new Chart(ctx, {
      type: 'line',
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { display: true, position: 'bottom', labels: { color: '#aaa', font: { size: 10 }, boxWidth: 12 } },
          tooltip: {
            backgroundColor: 'rgba(15,20,35,0.9)',
            titleColor: '#fff',
            bodyColor: '#ccc',
            callbacks: {
              label: function(ctx) {
                return ctx.dataset.label + ': ' + (ctx.parsed.y != null ? ctx.parsed.y.toFixed(3) : '—');
              }
            }
          }
        },
        scales: {
          x: { ticks: { color: '#666', font: { size: 9 } }, grid: { color: 'rgba(255,255,255,0.03)' } },
          y: {
            min: 0, max: 1,
            ticks: { color: '#666', font: { size: 9 }, stepSize: 0.25 },
            grid: { color: 'rgba(255,255,255,0.05)' },
          }
        }
      }
    });
  }

  // ── Panel 2 : Domaines ─────────────────────────────────────────
  function updateDomainsChart(historyData, weightsData) {
    const ctx = document.getElementById('orc-domains-chart');
    if (!ctx) return;

    if (!historyData || !historyData.data || historyData.data.length === 0) {
      ctx.parentElement.innerHTML = '<div class="orc-empty">' + (_t('oracle.no_data') || 'No data') + '</div>';
      return;
    }

    const rows = historyData.data.slice().reverse();
    const labels = rows.map(r => {
      const d = new Date(r.timestamp || r.timestamp_t);
      return d.toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit' });
    });

    const domains = ['economic', 'supply', 'political', 'emotional', 'game_theory'];
    const datasets = domains.map(d => ({
      label: domainMeta()[d].label,
      data: rows.map(r => (r.domain_scores || {})[d] ?? null),
      borderColor: domainMeta()[d].color,
      backgroundColor: domainMeta()[d].color + '18',
      borderWidth: 1.5,
      pointRadius: 0,
      fill: true,
    }));

    if (domainsChart) { domainsChart.destroy(); domainsChart = null; }

    domainsChart = new Chart(ctx, {
      type: 'line',
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: '#666', font: { size: 9 } }, grid: { color: 'rgba(255,255,255,0.03)' } },
          y: { min: 0, max: 1, ticks: { color: '#666', font: { size: 9 } }, grid: { color: 'rgba(255,255,255,0.05)' } }
        }
      }
    });

    // Domain chips with weights
    const labelsEl = document.getElementById('orc-domain-labels');
    if (labelsEl) {
      const w = weightsData || {};
      labelsEl.innerHTML = domains.map(d => {
        const pct = w[d] != null ? (w[d] * 100).toFixed(0) + '%' : '—';
        return `<div class="orc-domain-chip">
          <span class="dot" style="background:${domainMeta()[d].color}"></span>
          ${domainMeta()[d].label} <span style="color:#888;font-family:monospace">${pct}</span>
        </div>`;
      }).join('');
    }
  }

  // ── Panel 3 : Jauge epistemique ────────────────────────────────
  function drawGauge(epData) {
    const canvas = document.getElementById('orc-gauge');
    if (!canvas) return;

    const bel = epData?.bel_tension ?? 0;
    const pl  = epData?.pl_tension ?? 0;
    const ign = epData?.ignorance ?? 0;
    const betP = epData?.betP || {};
    const interp = epData?.plage_de_lecture?.interpretation || '—';
    const betPH = betP.hausse ?? 0;

    // Draw semi-circular gauge
    const ctx = canvas.getContext('2d');
    const W = canvas.width, H = canvas.height;
    const cx = W / 2, cy = H - 10;
    const R = Math.min(cx - 10, cy - 10);

    ctx.clearRect(0, 0, W, H);

    // Background arc
    ctx.beginPath();
    ctx.arc(cx, cy, R, Math.PI, 0, false);
    ctx.lineWidth = 18;
    ctx.strokeStyle = 'rgba(255,255,255,0.06)';
    ctx.stroke();

    // Plausibility arc (wider, translucent)
    const plAngle = Math.PI + pl * Math.PI;
    ctx.beginPath();
    ctx.arc(cx, cy, R, Math.PI, plAngle, false);
    ctx.lineWidth = 18;
    ctx.strokeStyle = 'rgba(189,164,255,0.15)';
    ctx.stroke();

    // Belief arc (solid)
    const belAngle = Math.PI + bel * Math.PI;
    ctx.beginPath();
    ctx.arc(cx, cy, R, Math.PI, belAngle, false);
    ctx.lineWidth = 18;
    ctx.strokeStyle = 'rgba(189,164,255,0.5)';
    ctx.stroke();

    // Needle at BetP(hausse)
    const needleAngle = Math.PI + betPH * Math.PI;
    const nx = cx + (R - 2) * Math.cos(needleAngle);
    const ny = cy + (R - 2) * Math.sin(needleAngle);
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(nx, ny);
    ctx.lineWidth = 2;
    ctx.strokeStyle = '#fff';
    ctx.stroke();

    // Needle dot
    ctx.beginPath();
    ctx.arc(nx, ny, 4, 0, Math.PI * 2);
    ctx.fillStyle = COLORS.purple;
    ctx.fill();

    // Center dot
    ctx.beginPath();
    ctx.arc(cx, cy, 3, 0, Math.PI * 2);
    ctx.fillStyle = '#fff';
    ctx.fill();

    // Labels 0 and 1
    ctx.font = '10px IBM Plex Mono';
    ctx.fillStyle = '#666';
    ctx.textAlign = 'center';
    ctx.fillText('0', cx - R - 4, cy + 14);
    ctx.fillText('1', cx + R + 4, cy + 14);

    // Update metrics
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    setTxt('orc-ignorance', ign.toFixed(3));
    setTxt('orc-interp', interp);
    setTxt('orc-bel', bel.toFixed(3));
    setTxt('orc-pl', pl.toFixed(3));

    // BetP bars
    const betpEl = document.getElementById('orc-betp');
    if (betpEl) {
      const h = betP.hausse ?? 0, s = betP.stable ?? 0, b = betP.baisse ?? 0;
      betpEl.innerHTML = `
        <div class="orc-betp-bar" style="background:rgba(239,68,68,${0.15 + h * 0.5});flex:${Math.max(h,0.05)}">H ${(h*100).toFixed(0)}%</div>
        <div class="orc-betp-bar" style="background:rgba(234,179,8,${0.15 + s * 0.5});flex:${Math.max(s,0.05)}">S ${(s*100).toFixed(0)}%</div>
        <div class="orc-betp-bar" style="background:rgba(34,197,94,${0.15 + b * 0.5});flex:${Math.max(b,0.05)}">B ${(b*100).toFixed(0)}%</div>
      `;
    }
  }

  // ── Panel 4 : Scenarios GT ─────────────────────────────────────
  function updateScenarioCards(gtData) {
    const container = document.getElementById('orc-gt-cards');
    if (!container) return;

    if (!gtData || !gtData.scenarios || Object.keys(gtData.scenarios).length === 0) {
      container.innerHTML = '<div class="orc-empty" style="grid-column:1/-1">' + (_t('oracle.no_scenarios') || 'No GT scenarios available') + '</div>';
      return;
    }

    const scenarioLabels = {
      ormuz:   _t('oracle.sc_ormuz')   || 'Strait of Hormuz',
      red_sea: _t('oracle.sc_red_sea') || 'Red Sea',
      taiwan:  _t('oracle.sc_taiwan')  || 'Taiwan',
      kashmir: _t('oracle.sc_kashmir') || 'Kashmir',
      china_triple_leverage: _t('oracle.sc_china_triple_leverage') || 'China triple leverage',
    };

    container.innerHTML = Object.entries(gtData.scenarios).map(([id, s]) => {
      const risk = s.overall_risk || 'unknown';
      const isCritical = risk === 'critical' || risk === 'high';
      const bel = s.escalation_belief ?? 0;
      const pl  = s.escalation_plausibility ?? 0;
      const gv  = s.game_value != null ? s.game_value.toFixed(3) : '—';

      return `<div class="orc-gt-card ${isCritical ? 'critical' : ''}">
        <div class="gt-name">${scenarioLabels[id] || s.label || id}</div>
        <span class="orc-risk-badge ${RISK_CSS[risk] || 'orc-risk-unknown'}">${risk}</span>
        <div class="orc-gt-bar">
          <div class="orc-gt-bar-fill orc-gt-bar-pl" style="width:${(pl*100).toFixed(0)}%"></div>
          <div class="orc-gt-bar-fill orc-gt-bar-bel" style="width:${(bel*100).toFixed(0)}%"></div>
        </div>
        <div class="orc-gt-val">GV ${gv} &middot; ign ${(s.ds_ignorance ?? 0).toFixed(2)}</div>
      </div>`;
    }).join('');
  }

  // ── Panel 5 : Provenance ───────────────────────────────────────
  function updateProvenance(latestData) {
    const body = document.getElementById('orc-provenance-body');
    if (!body) return;

    if (!latestData || latestData.empty) {
      body.innerHTML = '<div class="orc-empty">' + (_t('oracle.no_data') || 'No data') + '</div>';
      return;
    }

    const ds = latestData.domain_scores || {};
    const dw = latestData.domain_weights || {};
    const dc = latestData.domain_coverage || {};

    // Domains provenance — Basava #1 (freshness), #2 (DIRECT/INFERE), #4 (semantic), #6 (source)
    let html = Object.entries(domainMeta()).map(([key, meta]) => {
      // Domaine non mesuré : affiché comme tel, il entre dans la fusion comme ignorance totale
      const score = ds[key] != null ? ds[key].toFixed(3) : (_t('oracle.not_measured') || 'not measured');
      const weight = dw[key] != null && ds[key] != null ? (dw[key] * 100).toFixed(0) + '%' : '—';
      const cov = dc[key] != null && ds[key] != null ? ' · cov. ' + (dc[key] * 100).toFixed(0) + '%' : '';
      // Freshness: we don't have per-domain timestamps yet, use global
      const freshClass = 'orc-prov-fresh';

      return `<div class="orc-prov-domain">
        <div class="orc-prov-header">
          <span class="orc-prov-dot ${freshClass}"></span>
          <span class="orc-prov-name" style="color:${meta.color}">${meta.label}</span>
          <span class="orc-type-badge ${meta.type === 'DIRECT' ? 'orc-type-direct' : 'orc-type-infere'}">${meta.type}</span>
          <span style="margin-left:auto;font-family:monospace;font-size:0.75rem;color:${meta.color}">${score}</span>
          <span style="font-size:0.65rem;color:#888">${weight}${cov}</span>
        </div>
        <div class="orc-prov-source">${meta.source}</div>
      </div>`;
    }).join('');

    // Corroborations — Basava #3
    const corr = latestData.corroborations || [];
    const contra = latestData.contradictions || [];

    if (corr.length > 0) {
      html += `<div class="orc-pattern-section">
        <div class="orc-pattern-title"><i class="fas fa-arrows-to-dot" style="color:${COLORS.green}"></i> ${_t('oracle.corroborations') || 'Corroborations'}</div>
        ${corr.map(c => `<div class="orc-pattern-item orc-corr">${c}</div>`).join('')}
      </div>`;
    }

    if (contra.length > 0) {
      html += `<div class="orc-pattern-section">
        <div class="orc-pattern-title"><i class="fas fa-code-branch" style="color:${COLORS.red}"></i> ${_t('oracle.contradictions') || 'Contradictions'}</div>
        ${contra.map(c => `<div class="orc-pattern-item orc-contra">${c}</div>`).join('')}
      </div>`;
    }

    // Coherence inter-sources — Basava #5
    const conflictK = latestData.conflict_k;
    const coherence = conflictK != null ? Math.max(0, 1 - conflictK) : 0;
    html += `<div class="orc-coherence">
      <div class="orc-pattern-title"><i class="fas fa-link" style="color:${COLORS.purple}"></i> ${_t('oracle.coherence_label') || 'Inter-source coherence (1-K)'}</div>
      <div style="display:flex;align-items:center;gap:8px">
        <div class="orc-coherence-bar" style="flex:1">
          <div class="orc-coherence-fill" style="width:${(coherence*100).toFixed(0)}%"></div>
        </div>
        <span style="font-family:monospace;font-size:0.8rem;color:${COLORS.purple}">${conflictK != null ? (coherence*100).toFixed(1) + '%' : '—'}</span>
      </div>
      <div style="font-size:0.65rem;color:#888;margin-top:2px">K = ${conflictK != null ? conflictK.toFixed(4) : '—'} — desaccord cumule Dempster</div>
    </div>`;

    body.innerHTML = html;
  }

  // ── Panel 6 : Validation ───────────────────────────────────────
  function updateValidationChart(outcomesData) {
    const ctx = document.getElementById('orc-validation-chart');
    if (!ctx) return;

    if (!outcomesData || !outcomesData.data || outcomesData.data.length === 0) {
      ctx.parentElement.innerHTML = '<div class="orc-empty">' + (_t('oracle.no_outcomes') || 'No validation outcomes (P4 pending)') + '</div>';
      return;
    }

    const rows = outcomesData.data.slice().reverse();
    const labels = rows.map(r => {
      const d = new Date(r.timestamp_validation || r.timestamp_t || r.validated_at || r.timestamp);
      return d.toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit' });
    });
    const precisions = rows.map(r => r.precision_score ?? null);
    const avg = outcomesData.stats?.avg_precision ?? null;

    const datasets = [
      {
        label: 'Precision',
        data: precisions,
        borderColor: COLORS.green,
        backgroundColor: COLORS.green + '20',
        borderWidth: 2,
        pointRadius: 3,
        fill: true,
      },
    ];

    if (avg != null) {
      datasets.push({
        label: 'Moyenne',
        data: labels.map(() => avg),
        borderColor: COLORS.amber,
        borderDash: [6, 3],
        borderWidth: 1,
        pointRadius: 0,
        fill: false,
      });
    }

    if (validationChart) { validationChart.destroy(); validationChart = null; }

    validationChart = new Chart(ctx, {
      type: 'line',
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: true, position: 'bottom', labels: { color: '#aaa', font: { size: 10 }, boxWidth: 12 } },
        },
        scales: {
          x: { ticks: { color: '#666', font: { size: 9 } }, grid: { color: 'rgba(255,255,255,0.03)' } },
          y: { min: 0, max: 1, ticks: { color: '#666', font: { size: 9 } }, grid: { color: 'rgba(255,255,255,0.05)' } }
        }
      }
    });
  }

  // ── Header score ───────────────────────────────────────────────
  function updateHeader(data) {
    const scoreEl = document.getElementById('orc-tension-score');
    const labelEl = document.getElementById('orc-tension-label');
    if (!data || data.empty) {
      if (scoreEl) scoreEl.textContent = '—';
      if (labelEl) labelEl.textContent = _t('oracle.pipeline_pending') || 'Pipeline pending';
      return;
    }
    const t = data.tension_score;
    if (t == null) {
      if (scoreEl) scoreEl.textContent = '—';
      if (labelEl) labelEl.textContent = _t('oracle.not_measured') || 'not measured';
      return;
    }
    if (scoreEl) {
      scoreEl.textContent = t.toFixed(3);
      scoreEl.style.color = data.tension_color || tensionColor(t);
    }
    if (labelEl) {
      labelEl.textContent = (data.tension_label || '') + (data.confidence != null ? ' — conf. ' + (data.confidence * 100).toFixed(0) + '%' : '');
    }
  }

  // ── Fetch all ──────────────────────────────────────────────────
  async function fetchAll() {
    const [latest, history, epistemic, gt, weights, outcomes] = await Promise.allSettled([
      fetchJSON(API.latest),
      fetchJSON(API.history),
      fetchJSON(API.epistemic),
      fetchJSON(API.gtOverlay),
      fetchJSON(API.weights),
      fetchJSON(API.outcomes),
    ]);

    const latestD   = latest.value;
    const historyD  = history.value;
    const epD       = epistemic.value;
    const gtD       = gt.value;
    const weightsD  = weights.value;
    const outcomesD = outcomes.value;

    updateHeader(latestD);
    updateTensionChart(historyD);
    updateDomainsChart(historyD, latestD?.domain_weights);
    drawGauge(epD || latestD?.epistemic);
    updateScenarioCards(gtD);
    updateProvenance(latestD);
    updateValidationChart(outcomesD);
  }

  // ── Init ───────────────────────────────────────────────────────
  document.addEventListener('DOMContentLoaded', function() {
    fetchAll();
    // Auto-refresh 120s
    setInterval(fetchAll, 120000);
  });

  window.OracleDashboard = { refresh: fetchAll };
})();
