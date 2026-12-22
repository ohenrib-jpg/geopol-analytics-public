/**
 * Quant Lab — Carry Trade + Crisis Cascade + Correlations Dynamiques
 * Cache-only : lit /economic/api/macro/quant/*
 */
const QuantLab = {
  MASLOW_API: '/maslow/api/pyramid',
  REFINING_API: '/economic/api/macro/quant/oil-refining',
  CARRY_API: '/economic/api/macro/quant/carry-trade',
  CASCADE_API: '/economic/api/macro/quant/cascade',
  CORR_API: '/economic/api/macro/quant/correlations',
  REGIME_API: '/economic/api/macro/quant/regime',
  LSI_API: '/economic/api/macro/quant/logistics',
  PORTS_API: '/economic/api/macro/quant/ports',
  BREADTH_API: '/economic/api/macro/quant/breadth',
  REFUGE_API: '/economic/api/macro/quant/refuge-flow',
  CONC_API: '/economic/api/macro/quant/concentration',
  ENERGY_API: '/economic/api/macro/energy',
  GT_API: '/economic/api/macro/quant/game-theory',
  ICR_API: '/economic/api/macro/quant/icr',
  _histChart: null,
  _sparkJPY: null,
  _sparkCHF: null,
  _cciHistChart: null,
  _regimeHistChart: null,
  _lsiHistChart: null,
  _bsiHistChart: null,
  _rfiHistChart: null,
  _criHistChart: null,
  _esiHistChart: null,
  _odreCarbonChart: null,
  _icrHistChart: null,
  _icrCountry: 'FR',
  _icrProfile: 'global',
  _bedHistChart: null,
  _crackChart: null,
  _productsChart: null,
  _simData: null,
  BED_API: '/economic/api/macro/quant/bed',
  _currentTab: 'carry',

  // Échappement HTML (texte et attributs) des données venues du serveur ou de sources externes
  _esc(value) {
    return String(value ?? '').replace(/[&<>"']/g, c => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  },

  _isSuperadmin() {
    return !!(window.GEOPOL_USER && window.GEOPOL_USER.superadmin);
  },

  init() {
    this.loadCustomScenarios();
    this.switchTab('carry');
  },

  switchTab(tab) {
    this._currentTab = tab;
    // Toggle visibility
    ['carry', 'cascade', 'corr', 'regime', 'logistics', 'breadth', 'refuge', 'concentration', 'energy', 'oil_refining', 'water', 'gametheory', 'icr', 'bed', 'maslow'].forEach(t => {
      const el = document.getElementById('ql-' + t);
      if (el) el.style.display = t === tab ? '' : 'none';
    });
    document.querySelectorAll('.ql-subtab').forEach(el => {
      el.classList.toggle('active', el.dataset.tab === tab);
    });
    if (tab === 'carry') this.refreshCarry();
    else if (tab === 'cascade') this.refreshCascade();
    else if (tab === 'corr') this.refreshCorr();
    else if (tab === 'regime') this.refreshRegime();
    else if (tab === 'logistics') this.refreshLogistics();
    else if (tab === 'breadth') this.refreshBreadth();
    else if (tab === 'refuge') this.refreshRefuge();
    else if (tab === 'concentration') this.refreshConcentration();
    else if (tab === 'energy') this.refreshEnergy();
    else if (tab === 'oil_refining') this.refreshOilRefining();
    else if (tab === 'water') this.refreshWater();
    else if (tab === 'gametheory') this.refreshGameTheory();
    else if (tab === 'icr') this.refreshICR();
    else if (tab === 'bed') this.refreshBED();
    else if (tab === 'maslow') this.refreshMaslow();
  },

  refresh() {
    if (this._currentTab === 'carry') this.refreshCarry();
    else if (this._currentTab === 'cascade') this.refreshCascade();
    else if (this._currentTab === 'corr') this.refreshCorr();
    else if (this._currentTab === 'regime') this.refreshRegime();
    else if (this._currentTab === 'logistics') this.refreshLogistics();
    else if (this._currentTab === 'breadth') this.refreshBreadth();
    else if (this._currentTab === 'refuge') this.refreshRefuge();
    else if (this._currentTab === 'concentration') this.refreshConcentration();
    else if (this._currentTab === 'energy') this.refreshEnergy();
    else if (this._currentTab === 'oil_refining') this.refreshOilRefining();
    else if (this._currentTab === 'water') this.refreshWater();
    else if (this._currentTab === 'gametheory') this.refreshGameTheory();
    else if (this._currentTab === 'icr') this.refreshICR();
    else if (this._currentTab === 'bed') this.refreshBED();
    else if (this._currentTab === 'maslow') this.refreshMaslow();
  },

  // ══════════════════════════════════════════════════════════════════════
  // CARRY TRADE TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshCarry() {
    try {
      const [ov, hist] = await Promise.all([
        fetch(this.CARRY_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.CARRY_API + '/history').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this.renderGauge(ov.cpi, ov.market_closed);
        this.renderRates(ov.summary, ov.carry_data);
        this.renderForex(ov.carry_data, ov.forex_history);
        this.renderCrossSession(ov.carry_data);
        this.renderSignals(ov.signals);
      } else {
        document.getElementById('cpi-score').textContent = '--';
        document.getElementById('cpi-level').textContent = 'EN ATTENTE DU CACHE...';
      }

      if (hist && hist.success && hist.history) {
        this.renderHistory(hist.history);
      }
    } catch (e) {
      console.error('[QUANT] Carry erreur:', e);
    }
  },

  renderGauge(cpi, marketClosed) {
    if (!cpi) return;
    const score = cpi.score || 0;
    const el = document.getElementById('cpi-score');
    el.textContent = score.toFixed(1);
    el.style.color = cpi.color || 'var(--text)';

    let level = cpi.level || '';
    if (marketClosed && (level === 'LOW' || level === 'MODERATE' || score <= 10)) level = 'MARCHÉ FERMÉ';
    const levelEl = document.getElementById('cpi-level');
    levelEl.textContent = level;
    levelEl.style.color = level === 'MARCHÉ FERMÉ' ? '#64748b' : (cpi.color || 'var(--dim)');

    const arc = document.getElementById('cpi-arc');
    const total = 251.3;
    arc.style.transition = 'stroke-dashoffset 1s ease';
    arc.setAttribute('stroke-dashoffset', total * (1 - score / 100));

    const angle = -90 + (score / 100) * 180;
    document.getElementById('cpi-needle').setAttribute('transform', `rotate(${angle}, 100, 95)`);

    const compEl = document.getElementById('cpi-components');
    if (!cpi.components) { compEl.innerHTML = ''; return; }
    const LABELS = {
      rate_differential: 'Spread taux',
      forex_volatility: 'Vol. forex',
      cross_session: 'Inter-sessions',
      vix_stress: 'VIX stress',
      yield_momentum: 'Courbe taux',
    };
    let html = '';
    for (const [key, comp] of Object.entries(cpi.components)) {
      const s = comp.score != null ? comp.score : '—';
      const w = comp.score != null ? comp.score : 0;
      html += `<div class="cpi-comp-row">
        <span style="width:80px">${LABELS[key] || key} (${comp.weight}%)</span>
        <div class="cpi-comp-bar"><div class="cpi-comp-fill" style="width:${w}%"></div></div>
        <span class="cpi-comp-val">${s}</span>
      </div>`;
    }
    compEl.innerHTML = html;
  },

  renderRates(summary, cd) {
    const el = document.getElementById('rates-content');
    if (!summary || !summary.length) { el.innerHTML = '<div class="no-data">Pas de donnees</div>'; return; }
    let html = '<table class="rate-table"><thead><tr><th>METRIQUE</th><th>VALEUR</th><th>SPREAD</th></tr></thead><tbody>';
    for (const s of summary) {
      const isSpread = s.source === 'calc';
      const barWidth = isSpread ? Math.min(Math.abs(s.value) / 6 * 100, 100) : 0;
      const barColor = s.value > 4 ? '#ff5f63' : s.value > 2.5 ? '#fbbf24' : '#4ade80';
      html += `<tr><td>${this._esc(s.name)}</td><td style="font-weight:700">${s.value}${s.unit}</td>
        <td>${isSpread ? `<div class="rate-bar"><div class="rate-fill" style="width:${barWidth}%;background:${barColor}"></div></div>` : `<span style="font-size:9px;color:var(--dim)">${this._esc(s.source)}</span>`}</td></tr>`;
    }
    el.innerHTML = html + '</tbody></table>';
  },

  renderForex(cd, fxHist) {
    const el = document.getElementById('forex-content');
    if (!cd) { el.innerHTML = '<div class="no-data">Pas de donnees</div>'; return; }
    const pairs = [
      { label: 'USD/JPY', now: cd.usdjpy, prev: cd.usdjpy_5d, histKey: 'JPY=X', sparkId: 'spark-jpy' },
      { label: 'USD/CHF', now: cd.usdchf, prev: cd.usdchf_5d, histKey: 'CHF=X', sparkId: 'spark-chf' },
    ];
    let html = '';
    for (const p of pairs) {
      const chg = p.now && p.prev ? ((p.now - p.prev) / p.prev * 100).toFixed(2) : null;
      const chgColor = chg > 0 ? '#ff5f63' : chg < 0 ? '#4ade80' : 'var(--dim)';
      const chgSign = chg > 0 ? '+' : '';
      html += `<div style="margin-bottom:10px">
        <div style="display:flex;justify-content:space-between;align-items:baseline">
          <span style="font-family:var(--mono);font-size:12px;font-weight:700">${p.label}</span>
          <span style="font-family:var(--mono);font-size:14px;font-weight:800">${p.now ? p.now.toFixed(p.label.includes('JPY') ? 2 : 4) : '--'}</span>
        </div>
        <div style="display:flex;justify-content:space-between;font-size:10px;font-family:var(--mono);color:var(--dim)">
          <span>5j: ${p.prev ? p.prev.toFixed(p.label.includes('JPY') ? 2 : 4) : '--'}</span>
          <span style="color:${chgColor}">${chg !== null ? chgSign + chg + '%' : '--'}</span>
        </div>
        <div class="spark-carry"><canvas id="${p.sparkId}"></canvas></div>
      </div>`;
    }
    el.innerHTML = html;
    if (fxHist) {
      this._renderSparkline('spark-jpy', fxHist['JPY=X'], '_sparkJPY');
      this._renderSparkline('spark-chf', fxHist['CHF=X'], '_sparkCHF');
    }
  },

  _renderSparkline(canvasId, data, propKey) {
    if (!data || !data.length) return;
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    if (this[propKey]) this[propKey].destroy();
    const labels = data.map(d => d.date.slice(5));
    const values = data.map(d => d.close);
    const isUp = values[values.length - 1] >= values[0];
    this[propKey] = new Chart(canvas, {
      type: 'line',
      data: { labels, datasets: [{ data: values, borderColor: isUp ? '#ff5f63' : '#4ade80',
        backgroundColor: isUp ? 'rgba(255,95,99,.08)' : 'rgba(74,222,128,.08)',
        fill: true, tension: .3, pointRadius: 0, borderWidth: 1.5 }] },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
        scales: { x: { display: false }, y: { display: false } } },
    });
  },

  renderCrossSession(cd) {
    const el = document.getElementById('cross-content');
    if (!cd) { el.innerHTML = '<div class="no-data">Pas de donnees</div>'; return; }
    const sp = cd.sp500_close_pct, nk = cd.nikkei_open_pct, hsi = cd.hsi_open_pct;
    if (sp == null && nk == null) { el.innerHTML = '<div class="no-data">Donnees inter-sessions en attente</div>'; return; }
    const fv = (v, label) => {
      if (v == null) return `<span style="color:var(--dim)">--</span>`;
      const cls = v > 0 ? 'up' : v < 0 ? 'down' : '';
      return `<span class="cross-val ${cls}">${label} ${v > 0 ? '+' : ''}${v.toFixed(2)}%</span>`;
    };
    const sameSign = sp && nk && (sp * nk > 0);
    const contagion = sameSign && Math.abs(sp) > 1;
    const badge = contagion ? `<span style="font-size:9px;padding:2px 6px;border-radius:3px;background:rgba(249,115,22,.15);color:#f97316;font-family:var(--mono);margin-left:8px">CONTAGION</span>` : '';
    el.innerHTML = `<div class="cross-session-row">${fv(sp, 'S&P 500')} <span class="cross-arrow">&rarr;</span> ${fv(nk, 'Nikkei')} ${badge}</div>
      <div class="cross-session-row">${fv(sp, 'S&P 500')} <span class="cross-arrow">&rarr;</span> ${fv(hsi, 'Hang Seng')}</div>
      <div style="font-size:9px;color:var(--dim);font-family:var(--mono);margin-top:6px">Close US &rarr; Open Asie — ${sameSign ? 'meme direction' : 'directions divergentes'}</div>`;
  },

  renderSignals(signals) {
    const el = document.getElementById('signals-content');
    if (!signals || !signals.length) {
      el.innerHTML = '<div class="no-data" style="color:#4ade80">Aucun signal actif — pression carry faible</div>';
      return;
    }
    el.innerHTML = signals.map(s => `<div class="carry-signal" style="color:${s.color};border-color:${s.color}30;background:${s.color}10">
      ${this._esc(s.badge)}<span class="carry-signal-desc">${this._esc(s.description)}</span></div>`).join('');
  },

  renderHistory(history) {
    if (!history || !history.length) return;
    const canvas = document.getElementById('cpi-history-chart');
    if (!canvas) return;
    if (this._histChart) this._histChart.destroy();
    const labels = history.map(h => h.date.slice(5));
    const scores = history.map(h => h.score);
    const colors = history.map(h => h.score >= 75 ? '#ef4444' : h.score >= 50 ? '#f97316' : h.score >= 25 ? '#fbbf24' : '#4ade80');
    this._histChart = new Chart(canvas, {
      type: 'bar',
      data: { labels, datasets: [{ data: scores, backgroundColor: colors.map(c => c + '40'),
        borderColor: colors, borderWidth: 1, borderRadius: 2 }] },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false },
          tooltip: { callbacks: { title: i => history[i[0].dataIndex]?.date || '',
            label: i => { const h = history[i.dataIndex]; return `CPI: ${h.score} (${h.level}) — ${h.signal_count} signaux`; } } } },
        scales: { x: { ticks: { color: 'rgba(255,255,255,.3)', font: { size: 8, family: 'monospace' } }, grid: { display: false } },
          y: { min: 0, max: 100, ticks: { color: 'rgba(255,255,255,.3)', font: { size: 9, family: 'monospace' }, stepSize: 25 },
            grid: { color: 'rgba(255,255,255,.04)' } } } },
    });
  },

  // ══════════════════════════════════════════════════════════════════════
  // CASCADE INDEX TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshCascade() {
    try {
      const [ov, hist] = await Promise.all([
        fetch(this.CASCADE_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.CASCADE_API + '/history').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this.renderCCIGauge(ov.cci, ov.market_closed);
        this.renderSectorHeatmap(ov.sector_returns);
        this.renderLeveraged(ov.leveraged_ratios);
        this.renderSafety(ov.cascade_data);
        this.renderCorrelations(ov.cascade_data);
        this.renderCascadeSignals(ov.signals);
      } else {
        const s = document.getElementById('cci-score');
        if (s) { s.textContent = '--'; }
        const l = document.getElementById('cci-level');
        if (l) { l.textContent = 'EN ATTENTE DU CACHE...'; }
      }

      if (hist && hist.success && hist.history) {
        this.renderCCIHistory(hist.history);
      }
    } catch (e) {
      console.error('[QUANT] Cascade erreur:', e);
    }
  },

  // ── CCI Gauge ──────────────────────────────────────────────────────
  renderCCIGauge(cci, marketClosed) {
    if (!cci) return;
    const known = typeof cci.score === 'number';   // null : aucune composante mesurée (avant : 0 « CALM »)
    const score = known ? cci.score : 0;
    const el = document.getElementById('cci-score');
    el.textContent = known ? score.toFixed(1) : '—';
    el.style.color = cci.color || 'var(--text)';

    let level = cci.level === 'UNKNOWN' ? 'INCONNU' : (cci.level || '');
    if (known && marketClosed && (level === 'CALM' || level === 'WATCH' || score <= 10)) level = 'MARCHÉ FERMÉ';
    const levelEl = document.getElementById('cci-level');
    levelEl.textContent = level;
    levelEl.style.color = level === 'MARCHÉ FERMÉ' ? '#64748b' : (cci.color || 'var(--dim)');

    // Vectors active
    const vecEl = document.getElementById('cci-vectors');
    vecEl.textContent = `${cci.active_vectors || 0}/6 vecteurs actifs`;

    // SVG arc
    const arc = document.getElementById('cci-arc');
    arc.style.transition = 'stroke-dashoffset 1s ease';
    arc.setAttribute('stroke-dashoffset', 251.3 * (1 - score / 100));

    const angle = -90 + (score / 100) * 180;
    const needle = document.getElementById('cci-needle');
    needle.style.display = known ? '' : 'none';
    needle.setAttribute('transform', `rotate(${angle}, 100, 95)`);

    // Component bars
    const compEl = document.getElementById('cci-components');
    if (!cci.components) { compEl.innerHTML = ''; return; }

    const LABELS = {
      vix_regime: 'VIX Regime',
      etf_stress: 'ETF Stress',
      sovereign_spread: 'Spread souv.',
      facteur_z: 'Facteur Z',
      carry_pressure: 'Carry Press.',
      cross_market: 'Cross-marchés',
    };
    const COLORS = {
      vix_regime: '#ef4444',
      etf_stress: '#ff9f1c',
      sovereign_spread: '#a78bfa',
      facteur_z: '#4aa3ff',
      carry_pressure: '#fbbf24',
      cross_market: '#ff6b35',
    };

    let html = '';
    for (const [key, comp] of Object.entries(cci.components)) {
      const color = COLORS[key] || 'var(--accent)';
      const missing = comp.score == null;  // vecteur sans donnée : poids redistribué
      const active = !missing && comp.score > 30;
      html += `<div class="cci-vector-row" ${missing ? 'title="Pas de donnée : vecteur exclu du calcul"' : ''}>
        <span class="cci-vector-label" style="${active ? 'color:var(--text)' : ''}">${LABELS[key] || key} (${comp.weight}%)</span>
        <div class="cci-vector-bar"><div class="cci-vector-fill" style="width:${missing ? 0 : comp.score}%;background:${color}"></div></div>
        <span class="cci-vector-val" style="color:${missing ? 'var(--dim)' : color}">${missing ? '—' : comp.score.toFixed(0)}</span>
      </div>`;
    }
    compEl.innerHTML = html;
  },

  // ── Sector Heatmap ─────────────────────────────────────────────────
  renderSectorHeatmap(sectors) {
    const el = document.getElementById('sectors-content');
    if (!sectors || !Object.keys(sectors).length) {
      el.innerHTML = '<div class="no-data">Donnees sectorielles en attente</div>';
      return;
    }

    const NAMES = {
      XLE: 'Énergie', XLF: 'Finance', XLK: 'Tech', XLV: 'Santé',
      XLI: 'Industrie', XLP: 'Conso.Stab', XLY: 'Conso.Disc',
      XLB: 'Matériaux', XLU: 'Utilities', XLRE: 'Immobilier', XLC: 'Comms',
    };

    // Sort by return
    const sorted = Object.entries(sectors).sort((a, b) => b[1] - a[1]);

    let html = '<div class="sector-heatmap">';
    for (const [etf, ret] of sorted) {
      const bg = ret > 1 ? 'rgba(74,222,128,.15)' : ret > 0 ? 'rgba(74,222,128,.08)' :
                 ret > -1 ? 'rgba(255,95,99,.08)' : 'rgba(255,95,99,.15)';
      const color = ret >= 0 ? '#4ade80' : '#ff5f63';
      const borderColor = ret > 1 ? 'rgba(74,222,128,.3)' : ret < -1 ? 'rgba(255,95,99,.3)' : 'rgba(255,255,255,.06)';
      html += `<div class="sector-cell" style="background:${bg};border-color:${borderColor}">
        <div class="etf-name">${etf}</div>
        <div style="font-size:8px;color:var(--dim)">${NAMES[etf] || ''}</div>
        <div class="etf-ret" style="color:${color}">${ret > 0 ? '+' : ''}${ret.toFixed(2)}%</div>
      </div>`;
    }
    el.innerHTML = html + '</div>';
  },

  // ── Leveraged ETF Monitor ──────────────────────────────────────────
  renderLeveraged(ratios) {
    const el = document.getElementById('leverage-content');
    if (!ratios || !Object.keys(ratios).length) {
      el.innerHTML = '<div class="no-data">Donnees leveraged en attente</div>';
      return;
    }

    let html = '<table class="lev-table"><thead><tr><th>ETF</th><th title="Bêta des rendements quotidiens sur les 10 dernières séances">LEVIER EFFECTIF</th><th>THEORIQUE</th><th>DEVIATION</th></tr></thead><tbody>';
    for (const [name, lr] of Object.entries(ratios)) {
      const dev = Math.abs(lr.actual / lr.theoretical - 1);
      const devPct = (dev * 100).toFixed(1);
      const devColor = dev > 0.20 ? '#ef4444' : dev > 0.10 ? '#ff9f1c' : dev > 0.05 ? '#fbbf24' : '#4ade80';
      const devLabel = dev > 0.20 ? 'STRESS' : dev > 0.10 ? 'ELEVE' : dev > 0.05 ? 'MODERE' : 'NORMAL';
      html += `<tr>
        <td style="font-weight:700">${name}</td>
        <td>${lr.actual.toFixed(2)}x</td>
        <td style="color:var(--dim)">${lr.theoretical.toFixed(1)}x</td>
        <td><span class="lev-dev-badge" style="color:${devColor};background:${devColor}15;border:1px solid ${devColor}30">${devPct}% ${devLabel}</span></td>
      </tr>`;
    }
    el.innerHTML = html + '</tbody></table>';
  },

  // ── Flight-to-Safety ───────────────────────────────────────────────
  renderSafety(cd) {
    const el = document.getElementById('safety-content');
    if (!cd) { el.innerHTML = '<div class="no-data">Pas de donnees</div>'; return; }

    const gld = cd.etf_gld_5d, tlt = cd.etf_tlt_5d, spy = cd.etf_spy_5d;
    const fv = (label, val, inv) => {
      if (val == null) return `<div style="margin-bottom:6px"><span style="color:var(--dim)">${label}: --</span></div>`;
      const color = inv ? (val < 0 ? '#4ade80' : '#ff5f63') : (val > 0 ? '#4ade80' : '#ff5f63');
      const sign = val > 0 ? '+' : '';
      return `<div style="display:flex;justify-content:space-between;margin-bottom:6px;font-family:var(--mono);font-size:11px">
        <span>${label}</span>
        <span style="font-weight:700;color:${color}">${sign}${val.toFixed(2)}%</span>
      </div>`;
    };

    const isFlight = gld > 0 && tlt > 0 && spy < 0;
    const badge = isFlight
      ? `<div style="margin-top:8px;padding:4px 8px;border-radius:4px;background:rgba(239,68,68,.1);border:1px solid rgba(239,68,68,.3);color:#ef4444;font-size:10px;font-family:var(--mono);text-align:center">⚠ FLIGHT-TO-SAFETY DETECTE</div>`
      : `<div style="margin-top:8px;font-size:9px;color:var(--dim);font-family:var(--mono)">Pas de rotation defensive en cours</div>`;

    el.innerHTML = fv('GLD (Or)', gld, false) + fv('TLT (Obligations 20Y)', tlt, false) + fv('SPY (S&P 500)', spy, true) + badge;
  },

  // ── Cross-Market Correlations ──────────────────────────────────────
  renderCorrelations(cd) {
    const el = document.getElementById('corr-content');
    if (!cd) { el.innerHTML = '<div class="no-data">Pas de donnees</div>'; return; }

    const corrSP_NK = cd.corr_sp_nk_5d;
    const corrSP_SX = cd.corr_sp_stoxx_5d;
    const bothDown = cd.bonds_equities_both_down;
    const dxy = cd.dxy_move_5d;

    const fCorr = (label, val) => {
      if (val == null) return `<div style="margin-bottom:6px;font-size:11px;font-family:var(--mono)"><span style="color:var(--dim)">${label}: --</span></div>`;
      const abs = Math.abs(val);
      const color = abs > 0.85 ? '#ef4444' : abs > 0.7 ? '#ff9f1c' : '#4ade80';
      const level = abs > 0.85 ? 'SYNC' : abs > 0.7 ? 'CORRELE' : 'NORMAL';
      return `<div style="display:flex;justify-content:space-between;margin-bottom:6px;font-size:11px;font-family:var(--mono)">
        <span>${label}</span>
        <span><span style="font-weight:700;color:${color}">${val.toFixed(3)}</span> <span style="font-size:8px;color:${color}">${level}</span></span>
      </div>`;
    };

    let html = fCorr('S&P (J) → Nikkei (J+1)', corrSP_NK) + fCorr('S&P (J) → EuroStoxx (J+1)', corrSP_SX);

    if (bothDown) {
      html += `<div style="margin-top:6px;padding:4px 8px;border-radius:4px;background:rgba(239,68,68,.1);border:1px solid rgba(239,68,68,.3);color:#ef4444;font-size:10px;font-family:var(--mono);text-align:center">⚠ SELL EVERYTHING — Actions + Obligations en baisse</div>`;
    }

    if (dxy != null) {
      const dxyColor = dxy > 2 ? '#ff6b35' : dxy > 0 ? 'var(--dim)' : '#4ade80';
      html += `<div style="display:flex;justify-content:space-between;margin-top:6px;font-size:11px;font-family:var(--mono)">
        <span>DXY (Dollar) 5j</span>
        <span style="font-weight:700;color:${dxyColor}">${dxy > 0 ? '+' : ''}${dxy.toFixed(2)}%</span>
      </div>`;
    }

    el.innerHTML = html;
  },

  // ── Cascade Signals ────────────────────────────────────────────────
  renderCascadeSignals(signals) {
    const el = document.getElementById('cascade-signals-content');
    if (!signals || !signals.length) {
      el.innerHTML = '<div class="no-data" style="color:#2fd968">Aucun signal cascade — marches calmes</div>';
      return;
    }
    el.innerHTML = signals.map(s => `<div class="carry-signal" style="color:${s.color};border-color:${s.color}30;background:${s.color}10">
      ${this._esc(s.badge)}<span class="carry-signal-desc">${this._esc(s.description)}</span></div>`).join('');
  },

  // ── CCI History Chart ──────────────────────────────────────────────
  renderCCIHistory(history) {
    if (!history || !history.length) return;
    const canvas = document.getElementById('cci-history-chart');
    if (!canvas) return;
    if (this._cciHistChart) this._cciHistChart.destroy();

    const labels = history.map(h => h.date.slice(5));
    const scores = history.map(h => h.score);
    const colors = history.map(h => {
      if (h.score >= 80) return '#ef4444';
      if (h.score >= 60) return '#ff6b35';
      if (h.score >= 40) return '#ff9f1c';
      if (h.score >= 20) return '#4aa3ff';
      return '#2fd968';
    });

    this._cciHistChart = new Chart(canvas, {
      type: 'bar',
      data: { labels, datasets: [{ data: scores, backgroundColor: colors.map(c => c + '40'),
        borderColor: colors, borderWidth: 1, borderRadius: 2 }] },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false },
          tooltip: { callbacks: { title: i => history[i[0].dataIndex]?.date || '',
            label: i => { const h = history[i.dataIndex]; return `CCI: ${h.score} (${h.level}) — ${h.signal_count} signaux, ${h.active_vectors}/6 vecteurs`; } } } },
        scales: { x: { ticks: { color: 'rgba(255,255,255,.3)', font: { size: 8, family: 'monospace' } }, grid: { display: false } },
          y: { min: 0, max: 100, ticks: { color: 'rgba(255,255,255,.3)', font: { size: 9, family: 'monospace' }, stepSize: 20 },
            grid: { color: 'rgba(255,255,255,.04)' } } } },
    });
  },

  // ══════════════════════════════════════════════════════════════════════
  // CORRELATIONS TAB
  // ══════════════════════════════════════════════════════════════════════

  _TICKER_SHORT: {
    'SPY':'SPY','EFA':'EFA','EEM':'EEM','TLT':'TLT','GLD':'GLD','BZ=F':'BRENT',
    'DX-Y.NYB':'DXY','^VIX':'VIX','BTC-USD':'BTC','HYG':'HYG','URA':'URA','ZW=F':'BLE',
  },

  async refreshCorr() {
    try {
      const ov = await fetch(this.CORR_API + '/overview').then(r => r.json()).catch(() => null);
      if (ov && ov.success) {
        this.renderRegime(ov.regime, ov.regime_score);
        this.renderMatrix(ov.corr_matrix_21d, ov.tickers_available, ov.returns_5d);
        this.renderAsian(ov.asian_indices);
        this.renderCNFutures(ov.cn_futures);
        this.renderAVCommodities(ov.av_commodities);
        this.renderAgro(ov.agro);
        this.renderAnomalies(ov.anomalies);
        this.renderCorrSignals(ov.signals);
      } else {
        const el = document.getElementById('regime-content');
        if (el) el.innerHTML = '<div class="no-data">EN ATTENTE DU CACHE...</div>';
      }
    } catch (e) {
      console.error('[QUANT] Correlations erreur:', e);
    }
  },

  // ── Regime Detector ────────────────────────────────────────────────
  renderRegime(regime, score) {
    const el = document.getElementById('regime-content');
    if (!regime) { el.innerHTML = '<div class="no-data">Pas de donnees</div>'; return; }

    const indicators = (regime.indicators || []).map(i =>
      `<span style="font-size:9px;font-family:var(--mono);color:var(--dim);display:block;margin-top:2px">• ${i}</span>`
    ).join('');

    el.innerHTML = `
      <div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap">
        <div class="regime-badge" style="color:${regime.color};border-color:${regime.color}40;background:${regime.color}10">
          <span style="width:8px;height:8px;border-radius:50%;background:${regime.color};display:inline-block"></span>
          ${regime.regime}
        </div>
        <div style="flex:1;min-width:200px">
          <div style="font-family:var(--mono);font-size:11px;color:var(--text)">${regime.description}</div>
          <div style="font-size:10px;color:var(--dim);font-family:var(--mono);margin-top:2px">
            Score: <span style="font-weight:700;color:${score?.color || 'var(--text)'}">${score?.score ?? '--'}/100</span>
            (${score?.level || '--'}) — ${score?.anomaly_count || 0} anomalies, ${score?.signal_count || 0} signaux
          </div>
          <div style="margin-top:4px">${indicators}</div>
        </div>
      </div>`;
  },

  // ── Correlation Matrix Heatmap ─────────────────────────────────────
  renderMatrix(matrix, tickers, returns5d) {
    const el = document.getElementById('matrix-content');
    if (!matrix || !tickers || tickers.length < 4) {
      el.innerHTML = '<div class="no-data">Matrice en attente</div>';
      return;
    }

    const S = this._TICKER_SHORT;
    const n = tickers.length;
    const cols = n + 1; // +1 for row labels

    let html = `<div class="corr-matrix" style="grid-template-columns:60px repeat(${n}, 1fr)">`;
    // Header row
    html += '<div></div>'; // empty top-left
    for (const t of tickers) {
      const ret = returns5d?.[t];
      const retColor = ret > 0 ? '#4ade80' : ret < 0 ? '#ff5f63' : 'var(--dim)';
      html += `<div class="corr-header" title="${t}: ${ret != null ? (ret > 0 ? '+' : '') + ret.toFixed(1) + '%' : ''}">
        <span style="color:${retColor}">${S[t] || t.slice(0,4)}</span></div>`;
    }

    // Data rows
    for (let i = 0; i < n; i++) {
      const ta = tickers[i];
      const ret = returns5d?.[ta];
      const retColor = ret > 0 ? '#4ade80' : ret < 0 ? '#ff5f63' : 'var(--dim)';
      html += `<div class="corr-row-label"><span style="color:${retColor}">${S[ta] || ta.slice(0,4)}</span></div>`;

      for (let j = 0; j < n; j++) {
        const tb = tickers[j];
        if (i === j) {
          html += `<div class="corr-cell" style="background:rgba(100,240,200,.15);color:var(--accent);font-weight:700">1.00</div>`;
          continue;
        }
        const key1 = `${ta}|${tb}`, key2 = `${tb}|${ta}`;
        const rho = matrix[key1] ?? matrix[key2] ?? null;
        if (rho === null) {
          html += '<div class="corr-cell" style="color:var(--dim)">—</div>';
          continue;
        }
        const bg = this._corrColor(rho);
        const textColor = Math.abs(rho) > 0.5 ? '#fff' : 'var(--text)';
        html += `<div class="corr-cell" style="background:${bg};color:${textColor}" title="${S[ta]||ta} ↔ ${S[tb]||tb}: ρ=${rho}">${rho.toFixed(2)}</div>`;
      }
    }
    el.innerHTML = html + '</div>';
  },

  _corrColor(rho) {
    // -1 = red, 0 = dark, +1 = green
    if (rho > 0) {
      const a = Math.min(rho, 1);
      return `rgba(74, 222, 128, ${(a * 0.5 + 0.05).toFixed(2)})`;
    } else {
      const a = Math.min(Math.abs(rho), 1);
      return `rgba(255, 95, 99, ${(a * 0.5 + 0.05).toFixed(2)})`;
    }
  },

  // ── Asian Markets ──────────────────────────────────────────────────
  renderAsian(indices) {
    const el = document.getElementById('asian-content');
    if (!indices || !Object.keys(indices).length) {
      el.innerHTML = '<div class="no-data">Cache AKShare vide — prochain rafraichissement Beat</div>';
      return;
    }
    let html = '<table class="asian-table"><thead><tr><th>INDICE</th><th>PRIX</th><th>VAR %</th><th>BOURSE</th></tr></thead><tbody>';
    for (const [sym, d] of Object.entries(indices)) {
      const chg = typeof d.change_pct === 'number' ? d.change_pct : null;   // null : non publié (pas 0)
      const color = chg > 0 ? '#4ade80' : chg < 0 ? '#ff5f63' : 'var(--dim)';
      const price = typeof d.price === 'number' ? d.price.toLocaleString('fr-FR', {maximumFractionDigits:2}) : '—';
      html += `<tr><td style="font-weight:600"><a href="/economic/markets/chart/${sym}" style="color:inherit;text-decoration:none;border-bottom:1px dotted var(--dim)">${d.name || sym}</a></td><td>${price}</td>
        <td style="color:${color};font-weight:700">${chg === null ? '—' : (chg > 0 ? '+' : '') + chg.toFixed(2) + '%'}</td>
        <td style="font-size:8px;color:var(--dim)">${d.exchange || ''}</td></tr>`;
    }
    el.innerHTML = html + '</tbody></table>';
  },

  // ── CN Futures ─────────────────────────────────────────────────────
  renderCNFutures(futures) {
    const el = document.getElementById('cn-futures-content');
    if (!futures || !Object.keys(futures).length) {
      el.innerHTML = '<div class="no-data">Cache futures CN vide</div>';
      return;
    }
    let html = '<table class="asian-table"><thead><tr><th>CONTRAT</th><th>PRIX</th><th>VAR %</th></tr></thead><tbody>';
    for (const [name, d] of Object.entries(futures)) {
      const chg = typeof d.change_pct === 'number' ? d.change_pct : null;
      const color = chg > 0 ? '#4ade80' : chg < 0 ? '#ff5f63' : 'var(--dim)';
      html += `<tr><td style="font-weight:600">${name}</td>
        <td>${typeof d.price === 'number' ? d.price.toLocaleString('fr-FR') : '—'}</td>
        <td style="color:${color};font-weight:700">${chg === null ? '—' : (chg > 0 ? '+' : '') + chg.toFixed(2) + '%'}</td></tr>`;
    }
    el.innerHTML = html + '</tbody></table>';
  },

  // ── AV Commodities ─────────────────────────────────────────────────
  renderAVCommodities(commodities) {
    const el = document.getElementById('av-commodities-content');
    if (!commodities || !Object.keys(commodities).length) {
      el.innerHTML = '<div class="no-data">Cache Alpha Vantage vide</div>';
      return;
    }
    let html = '<table class="asian-table"><thead><tr><th>COMMODITE</th><th>PRIX</th><th>UNITE</th><th>DATE</th></tr></thead><tbody>';
    for (const [name, d] of Object.entries(commodities)) {
      html += `<tr><td style="font-weight:600">${name}</td>
        <td style="font-weight:700">${typeof d.price === 'number' ? d.price.toFixed(2) : '—'}</td>
        <td style="font-size:8px;color:var(--dim)">${d.unit || ''}</td>
        <td style="font-size:8px;color:var(--dim)">${d.date || ''}</td></tr>`;
    }
    el.innerHTML = html + '</tbody></table>';
  },

  // ── Agro Strategic ─────────────────────────────────────────────────
  renderAgro(agro) {
    const el = document.getElementById('agro-content');
    if (!agro) { el.innerHTML = '<div class="no-data">Pas de donnees agro</div>'; return; }

    const NAMES = {'ZW=F': 'Blé', 'ZC=F': 'Maïs', 'ZS=F': 'Soja'};
    const ret5 = agro.returns_5d || {};
    const ret30 = agro.returns_30d || {};

    let html = '<table class="asian-table"><thead><tr><th>CEREALE</th><th>5 JOURS</th><th>30 JOURS</th></tr></thead><tbody>';
    for (const [ticker, name] of Object.entries(NAMES)) {
      const r5 = ret5[ticker], r30 = ret30[ticker];
      const c5 = r5 > 0 ? '#ff5f63' : r5 < 0 ? '#4ade80' : 'var(--dim)';  // hausse = rouge (inflation)
      const c30 = r30 > 0 ? '#ff5f63' : r30 < 0 ? '#4ade80' : 'var(--dim)';
      html += `<tr><td style="font-weight:700">${name}</td>
        <td style="color:${c5};font-weight:700">${r5 != null ? (r5 > 0 ? '+' : '') + r5.toFixed(2) + '%' : '--'}</td>
        <td style="color:${c30};font-weight:700">${r30 != null ? (r30 > 0 ? '+' : '') + r30.toFixed(2) + '%' : '--'}</td></tr>`;
    }
    html += '</tbody></table>';

    // Alert si stress alimentaire
    const allUp = Object.values(ret5).filter(v => v > 3).length;
    if (allUp >= 2) {
      html += `<div style="margin-top:6px;padding:4px 8px;border-radius:4px;background:rgba(239,68,68,.1);border:1px solid rgba(239,68,68,.3);color:#ef4444;font-size:10px;font-family:var(--mono);text-align:center">⚠ ${allUp}/3 cereales en hausse >3% — tension alimentaire</div>`;
    }

    el.innerHTML = html;
  },

  // ── Anomalies ──────────────────────────────────────────────────────
  renderAnomalies(anomalies) {
    const el = document.getElementById('anomalies-content');
    if (!anomalies || !anomalies.length) {
      el.innerHTML = '<div class="no-data" style="color:#2fd968">Aucune anomalie — correlations dans les normes</div>';
      return;
    }
    el.innerHTML = anomalies.slice(0, 8).map(a => `
      <div class="anomaly-card" style="color:${a.color};border-color:${a.color}30;background:${a.color}08">
        <div class="anomaly-pair">${this._esc(a.pair)}</div>
        <div class="anomaly-vals">
          <span>Actuel: <b>${a.current.toFixed(2)}</b></span>
          <span>Attendu: <b>${a.expected.toFixed(2)}</b></span>
          <span>Déviation: <b>${a.deviation.toFixed(2)}</b></span>
          <span style="text-transform:uppercase">${a.direction}</span>
        </div>
      </div>`).join('');
  },

  // ── Correlation Signals ────────────────────────────────────────────
  renderCorrSignals(signals) {
    const el = document.getElementById('corr-signals-content');
    if (!signals || !signals.length) {
      el.innerHTML = '<div class="no-data" style="color:#2fd968">Aucun signal — regime stable</div>';
      return;
    }
    el.innerHTML = signals.map(s => `<div class="carry-signal" style="color:${s.color};border-color:${s.color}30;background:${s.color}10">
      ${this._esc(s.badge)}<span class="carry-signal-desc">${this._esc(s.description)}</span></div>`).join('');
  },

  // ══════════════════════════════════════════════════════════════════════
  // MARKET REGIME DETECTOR TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshRegime() {
    if (window.MarketAnalogues) window.MarketAnalogues.refresh('market-analogues');
    try {
      const [ov, hist] = await Promise.all([
        fetch(this.REGIME_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.REGIME_API + '/history').then(r => r.json()).catch(() => null),
      ]);
      if (ov && ov.success) {
        this.renderRegimeGauge(ov, ov.market_closed);
        this.renderRegimeComponents(ov.components);
        this.renderRegimeInputs(ov.inputs);
        this.renderRegimeTransitions(ov.transitions);
        this.renderRegimeSignals(ov.signals);
      } else {
        document.getElementById('regime-score').textContent = '--';
        document.getElementById('regime-label').textContent = ov?.warming ? 'EN CALCUL...' : 'INDISPONIBLE';
      }
      if (hist && hist.success) this.renderRegimeHistory(hist.history);
    } catch (e) { console.warn('[REGIME] fetch error', e); }
  },

  renderRegimeGauge(data, marketClosed) {
    // composite null : aucune composante mesurée, régime INCONNU (avant : 0 et « EXPANSION » par défaut)
    const known = typeof data.composite_score === 'number';
    const score = known ? data.composite_score : 0;
    const regime = data.regime || 'UNKNOWN';
    const color = data.regime_color || '#64748b';
    const confidence = data.confidence || 0;

    document.getElementById('regime-score').textContent = known ? score.toFixed(0) : '—';
    document.getElementById('regime-score').style.color = marketClosed ? '#64748b' : color;
    const lbl = document.getElementById('regime-label');
    let label = data.regime_label || regime;
    if (known && marketClosed && (regime === 'EXPANSION' || regime === 'RECOVERY' || score <= 15)) label = 'MARCHÉ FERMÉ';
    lbl.textContent = label;
    lbl.style.color = label === 'MARCHÉ FERMÉ' ? '#64748b' : color;
    document.getElementById('regime-confidence').textContent = (confidence * 100).toFixed(0) + '%';

    // Gauge arc + needle
    const arc = document.getElementById('regime-arc');
    const needle = document.getElementById('regime-needle');
    if (arc) {
      const pct = Math.min(score, 100) / 100;
      arc.setAttribute('stroke-dashoffset', (251.3 * (1 - pct)).toFixed(1));
    }
    if (needle) {
      needle.style.display = known ? '' : 'none';     // pas d'aiguille sur « calme » quand rien n'est mesuré
      const angle = -90 + (Math.min(score, 100) / 100) * 180;
      needle.setAttribute('transform', `rotate(${angle}, 100, 95)`);
    }
  },

  renderRegimeComponents(components) {
    const el = document.getElementById('regime-components-content');
    if (!components) { el.innerHTML = '<div class="eco-skel"></div>'; return; }
    const labels = {
      vix: 'VIX Regime', indices: 'Indices Composites',
      fear_greed: 'Fear & Greed', cross_asset: 'Cross-Asset',
      signal_density: 'Densité Signaux',
    };
    el.innerHTML = Object.entries(components).map(([k, v]) => {
      const w = (v.weight * 100).toFixed(0);
      if (v.score == null) {  // composante sans donnée : exclue du score composite
        return `<div class="cpi-comp-row" title="Pas de donnée : composante exclue du calcul">
        <span style="width:110px">${labels[k] || k} (${w}%)</span>
        <div class="cpi-comp-bar"></div>
        <span class="cpi-comp-val" style="color:var(--dim)">—</span>
      </div>`;
      }
      const pct = Math.min(v.score, 100);
      const c = pct > 70 ? '#ef4444' : pct > 45 ? '#f97316' : pct > 25 ? '#fbbf24' : '#22c55e';
      return `<div class="cpi-comp-row">
        <span style="width:110px">${labels[k] || k} (${w}%)</span>
        <div class="cpi-comp-bar"><div class="cpi-comp-fill" style="width:${pct}%;background:${c}"></div></div>
        <span class="cpi-comp-val" style="color:${c}">${pct.toFixed(0)}</span>
      </div>`;
    }).join('');
  },

  renderRegimeInputs(inputs) {
    const el = document.getElementById('regime-inputs-content');
    if (!inputs) { el.innerHTML = '<div class="eco-skel"></div>'; return; }
    const rows = [
      ['VIX', inputs.vix, ''],
      ['CPI (Carry)', inputs.cpi, '/100'],
      ['CCI (Cascade)', inputs.cci, '/100'],
      ['Corr. Regime', inputs.corr_regime, ''],
      ['F&G', inputs.fg, '/100'],
      ['SPY 5j', inputs.spy_5d, '%'],
    ];
    el.innerHTML = `<table class="rate-table">${rows.map(([lbl, val, suffix]) =>
      `<tr><td style="color:var(--dim)">${lbl}</td><td style="font-weight:700">${val != null ? (typeof val === 'number' ? val.toFixed(1) : val) : '—'}${suffix}</td></tr>`
    ).join('')}</table>`;
  },

  renderRegimeTransitions(transitions) {
    const el = document.getElementById('regime-transitions-content');
    if (!transitions || !transitions.length) {
      el.innerHTML = '<div class="no-data" style="color:var(--dim)">Aucune transition imminente détectée</div>';
      return;
    }
    el.innerHTML = transitions.map(t => {
      const pct = (t.probability * 100).toFixed(0);
      const fromC = this._regimeColor(t.from);
      const toC = this._regimeColor(t.to);
      return `<div style="padding:8px 10px;margin-bottom:6px;border:1px solid ${toC}30;border-radius:6px;background:${toC}08;font-family:var(--mono);font-size:11px">
        <span style="color:${fromC};font-weight:700">${t.from}</span>
        <span style="color:var(--dim);margin:0 6px">→</span>
        <span style="color:${toC};font-weight:700">${t.to}</span>
        <span style="float:right;color:${toC}">${pct}%</span>
        <div style="margin-top:4px;font-size:10px;color:var(--dim)">${t.trigger}</div>
      </div>`;
    }).join('');
  },

  renderRegimeSignals(signals) {
    const el = document.getElementById('regime-signals-content');
    if (!signals || !signals.length) {
      el.innerHTML = '<div class="no-data" style="color:#22c55e">Aucun signal — marché calme</div>';
      return;
    }
    const sevColors = {critical: '#ef4444', high: '#f97316', medium: '#fbbf24', info: '#64748b'};
    el.innerHTML = signals.map(s => {
      const c = sevColors[s.severity] || '#64748b';
      return `<div class="carry-signal" style="color:${c};border-color:${c}30;background:${c}10">
        ${s.code}<span class="carry-signal-desc">${s.text}</span></div>`;
    }).join('');
  },

  renderRegimeHistory(history) {
    if (!history || !history.length) return;
    const ctx = document.getElementById('regime-history-chart');
    if (!ctx) return;
    if (this._regimeHistChart) this._regimeHistChart.destroy();

    const regimeColors = {1:'#22c55e', 2:'#f59e0b', 3:'#f97316', 4:'#ef4444', 5:'#3b82f6'};
    const colors = history.map(h => regimeColors[h.regime_code] || '#64748b');

    this._regimeHistChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: history.map(h => h.date.slice(5)),
        datasets: [{
          label: 'Score',
          data: history.map(h => h.composite_score),
          backgroundColor: colors.map(c => c + '80'),
          borderColor: colors,
          borderWidth: 1,
          borderRadius: 2,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: {display: false},
          tooltip: {
            callbacks: {
              label: (ctx) => {
                const h = history[ctx.dataIndex];
                const names = {0:'Inconnu',1:'Expansion',2:'Euphoria',3:'Stress',4:'Crisis',5:'Recovery'};
                return `${names[h.regime_code] || '?'}: ${h.composite_score} (${(h.confidence*100).toFixed(0)}%)`;
              },
            },
          },
        },
        scales: {
          y: {min:0, max:100, grid:{color:'rgba(255,255,255,.04)'}, ticks:{color:'#64748b',font:{size:9}}},
          x: {grid:{display:false}, ticks:{color:'#64748b',font:{size:8},maxRotation:0}},
        },
      },
    });
  },

  _regimeColor(regime) {
    const m = {EXPANSION:'#22c55e', EUPHORIA:'#f59e0b', STRESS:'#f97316', CRISIS:'#ef4444', RECOVERY:'#3b82f6'};
    return m[regime] || '#64748b';
  },

  // ══════════════════════════════════════════════════════════════════════
  // LOGISTICS STRESS INDEX TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshLogistics() {
    try {
      const [ov, hist, transit, inertia, ports, rss] = await Promise.all([
        fetch(this.LSI_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.LSI_API + '/history').then(r => r.json()).catch(() => null),
        fetch(this.LSI_API + '/transit').then(r => r.json()).catch(() => null),
        fetch(this.LSI_API + '/inertia').then(r => r.json()).catch(() => null),
        fetch(this.PORTS_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.LSI_API + '/rss').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this.renderLsiGauge(ov);
        this.renderLsiComponents(ov.components, ov.weights);
        this.renderLsiCorridors(ov.corridors);
        this.renderLsiChokepoints(ov.chokepoints);
        this.renderLsiSignals(ov.signals);
      } else {
        const g = document.getElementById('lsi-gauge');
        if (g) g.innerHTML = '<span class="dim">EN ATTENTE DU CACHE...</span>';
      }

      if (hist && hist.success && hist.history) {
        this.renderLsiHistory(hist.history);
      }

      this.renderLsiTransit(transit);
      this.renderLsiRss(rss);
      this.renderLsiInertia(inertia);
      this.renderLsiPorts(ports);
    } catch (e) {
      console.error('[QUANT] LSI erreur:', e);
    }
  },

  renderLsiGauge(data) {
    const el = document.getElementById('lsi-gauge');
    if (!el) return;
    const known = typeof data.score === 'number';   // score null : aucune composante mesurée (pas « 0 Fluide »)
    const score = known ? data.score : null;
    const color = data.level_color || '#64748b';
    const label = data.level_label || data.level || '?';
    const conf = data.confidence || 0;

    el.innerHTML = `
      <div style="text-align:center">
        <div style="font-size:48px;font-weight:700;color:${color};line-height:1">${known ? score.toFixed(1) : '—'}</div>
        <div style="font-size:14px;color:${color};margin-top:4px;font-weight:600">${label.toUpperCase()}</div>
        <div class="dim" style="font-size:10px;margin-top:2px">confiance ${conf}%</div>
      </div>
      <div style="flex:1;max-width:300px">
        <div style="display:flex;justify-content:space-between;font-size:9px;margin-bottom:3px" class="dim">
          <span>FLUIDE</span><span>TENDU</span><span>PERTURBÉ</span><span>CRITIQUE</span><span>BLOQUÉ</span>
        </div>
        <div style="height:16px;border-radius:8px;background:linear-gradient(90deg,#22c55e 0%,#eab308 25%,#f97316 45%,#ef4444 70%,#991b1b 100%);position:relative;overflow:visible">
          ${known ? `<div style="position:absolute;top:-2px;left:${Math.min(score,100)}%;transform:translateX(-50%);width:4px;height:20px;background:#fff;border-radius:2px;box-shadow:0 0 6px ${color}"></div>` : ''}
        </div>
      </div>`;
  },

  renderLsiComponents(components, weights) {
    const el = document.getElementById('lsi-components');
    if (!el || !components) return;

    const labels = {
      bdi_anomaly: 'BDI Anomalie', tanker_spread: 'Tanker Spread FX',
      hhi_concentration: 'HHI Concentration', trade_dependency: 'Dép. Commerciale',
      fx_volatility: 'Volatilité FX', ais_chokepoints: 'AIS Chokepoints',
      commodity_volatility: 'Vol. Matières', energy_corridor: 'Importateurs énergie',
      rss_maritime: 'Presse maritime', ports_congestion: 'Occupation des ports',
    };

    el.innerHTML = Object.entries(components).map(([k, v]) => {
      const w = weights ? (weights[k] || 0) : 0;
      if (v == null) {  // pas de donnée : composante exclue, poids redistribué
        return `<div style="margin-bottom:6px" title="Pas de donnée : composante exclue du calcul">
        <div style="display:flex;justify-content:space-between;font-size:10px">
          <span class="dim">${labels[k] || k}</span>
          <span class="dim">— <span>(×${w})</span></span>
        </div>
        <div style="height:6px;background:rgba(255,255,255,.06);border-radius:3px"></div>
      </div>`;
      }
      const pct = Math.min(v, 100);
      const c = this._lsiLevelColor(v);
      return `<div style="margin-bottom:6px">
        <div style="display:flex;justify-content:space-between;font-size:10px">
          <span>${labels[k] || k}</span>
          <span style="color:${c}">${v.toFixed(1)} <span class="dim">(×${w})</span></span>
        </div>
        <div style="height:6px;background:rgba(255,255,255,.06);border-radius:3px;overflow:hidden">
          <div style="width:${pct}%;height:100%;background:${c};border-radius:3px;transition:width .3s"></div>
        </div>
      </div>`;
    }).join('');
  },

  renderLsiCorridors(corridors) {
    const el = document.getElementById('lsi-corridors');
    if (!el || !corridors || !corridors.length) return;

    el.innerHTML = corridors.map(c => {
      const color = this._lsiLevelColor(c.stress);
      const routeStr = c.route ? c.route.join(' → ') : '';
      const factors = c.factors && c.factors.length ? c.factors.join(', ') : '—';
      return `<div style="margin-bottom:8px;padding:6px;background:rgba(255,255,255,.03);border-radius:4px;border-left:3px solid ${color}">
        <div style="display:flex;justify-content:space-between;font-size:11px">
          <span style="font-weight:600">${c.label}</span>
          <span style="color:${color};font-weight:700">${c.stress}</span>
        </div>
        <div class="dim" style="font-size:9px">${routeStr}</div>
        <div style="font-size:9px;color:#94a3b8;margin-top:2px">${factors}</div>
      </div>`;
    }).join('');
  },

  renderLsiChokepoints(chokepoints) {
    const el = document.getElementById('lsi-chokepoints');
    if (!el || !chokepoints || !chokepoints.length) return;

    el.innerHTML = `<table style="width:100%;font-size:10px;border-collapse:collapse">
      <tr class="dim"><th style="text-align:left">Passage</th><th>Pétrole</th><th>Δ Trafic</th><th>Risque</th></tr>
      ${chokepoints.map(cp => {
        const color = this._lsiLevelColor(cp.risk);
        const delta = cp.density_delta !== null ? `${cp.density_delta > 0 ? '+' : ''}${cp.density_delta}%` : '—';
        const deltaColor = cp.density_delta !== null ? (cp.density_delta < -20 ? '#ef4444' : cp.density_delta > 30 ? '#f59e0b' : '#64748b') : '#64748b';
        return `<tr style="border-top:1px solid rgba(255,255,255,.05)">
          <td style="padding:4px 0;font-weight:600">${cp.name}</td>
          <td style="text-align:center;color:#94a3b8">${cp.oil_mbpd}M bpd</td>
          <td style="text-align:center;color:${deltaColor}">${delta}</td>
          <td style="text-align:center;color:${color};font-weight:700">${cp.risk}</td>
        </tr>`;
      }).join('')}
    </table>`;
  },

  renderLsiSignals(signals) {
    const el = document.getElementById('lsi-signals');
    if (!el) return;
    if (!signals || !signals.length) {
      el.innerHTML = '<span class="dim">Aucun signal</span>';
      return;
    }
    const sevColors = {high:'#ef4444', medium:'#f59e0b', low:'#22c55e'};
    el.innerHTML = signals.map(s => {
      const c = sevColors[s.severity] || '#64748b';
      return `<div class="carry-signal" style="border-color:${c}">
        ${this._esc(s.type)}<span class="carry-signal-desc">${this._esc(s.detail)}</span></div>`;
    }).join('');
  },

  renderLsiHistory(history) {
    if (!history || !history.length) return;
    const ctx = document.getElementById('lsi-history-chart');
    if (!ctx) return;
    if (this._lsiHistChart) this._lsiHistChart.destroy();

    const levelColors = {'FLUIDE':'#22c55e','TENDU':'#eab308','PERTURBE':'#f97316','CRITIQUE':'#ef4444','BLOQUE':'#991b1b'};
    const colors = history.map(h => levelColors[h.level] || '#64748b');

    this._lsiHistChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: history.map(h => h.date.slice(5)),
        datasets: [{
          label: 'LSI',
          data: history.map(h => h.score),
          backgroundColor: colors.map(c => c + '80'),
          borderColor: colors,
          borderWidth: 1,
          borderRadius: 2,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: {display: false},
          tooltip: {
            callbacks: {
              label: (tip) => {
                const h = history[tip.dataIndex];
                return `${h.level_label || h.level}: ${h.score} (${h.confidence}%)`;
              },
            },
          },
        },
        scales: {
          y: {min:0, max:100, grid:{color:'rgba(255,255,255,.04)'}, ticks:{color:'#64748b',font:{size:9}}},
          x: {grid:{display:false}, ticks:{color:'#64748b',font:{size:8},maxRotation:0}},
        },
      },
    });
  },

  renderLsiTransit(data) {
    const el = document.getElementById('lsi-transit');
    if (!el) return;
    if (!data || !data.success) {
      el.innerHTML = '<span class="dim">En attente des données AIS…</span>';
      return;
    }

    const dir = data.directional || {};
    const passages = data.passages || {};
    const dirKeys = Object.keys(dir).filter(k => dir[k].total_classified >= 3);

    // Tableau des passages avec volumes + barres directionnelles
    let html = `<table style="width:100%;font-size:10px;border-collapse:collapse">
      <tr class="dim"><th style="text-align:left">Passage</th><th title="Navires en route dans le détroit (hors mouillage et quais)">En route</th><th style="width:55%">Direction des flux</th></tr>`;

    // Trier par nombre de navires décroissant
    const sorted = Object.entries(passages).sort((a, b) => b[1] - a[1]);
    for (const [p, count] of sorted) {
      const d = dir[p];
      let dirBar = '<span class="dim">—</span>';
      if (d && d.total_classified >= 3) {
        const aPct = d.a.pct;
        const bPct = d.b.pct;
        const aColor = '#38bdf8';  // bleu
        const bColor = '#f97316';  // orange
        dirBar = `<div style="display:flex;align-items:center;gap:4px">
          <span style="font-size:8px;color:${aColor};min-width:50px;text-align:right">${d.a.label}</span>
          <div style="flex:1;height:12px;border-radius:6px;overflow:hidden;display:flex;background:rgba(255,255,255,.06)">
            <div style="width:${aPct}%;background:${aColor};transition:width .5s" title="${d.a.label}: ${aPct}%"></div>
            <div style="width:${bPct}%;background:${bColor};transition:width .5s" title="${d.b.label}: ${bPct}%"></div>
          </div>
          <span style="font-size:8px;color:${bColor};min-width:50px">${d.b.label}</span>
        </div>
        <div style="font-size:8px;text-align:center;margin-top:1px" class="dim">${aPct}% / ${bPct}%</div>`;
      }
      html += `<tr style="border-top:1px solid rgba(255,255,255,.05)">
        <td style="padding:5px 0;font-weight:600">${p}</td>
        <td style="text-align:center;color:#94a3b8">${count}</td>
        <td style="padding:3px 0">${dirBar}</td>
      </tr>`;
    }
    html += '</table>';

    // Passages sans aucune position AIS récente : donnée manquante, pas une baisse de trafic
    const noData = data.no_coverage || data.gaps || [];
    if (noData.length) {
      const esc = t => { const d = document.createElement('div'); d.textContent = t; return d.innerHTML; };
      html += `<div class="dim" style="font-size:8px;margin-top:6px" title="Aucune position AIS reçue récemment dans ces détroits : couverture du réseau de récepteurs, pas une baisse de trafic">⚠ Sans données AIS : ${noData.map(esc).join(', ')}</div>`;
    }

    // Navires écartés du volume (seuls cargos et pétroliers comptent) et veille militaire (hors de tout indice)
    const escHtml = t => { const d = document.createElement('div'); d.textContent = String(t); return d.innerHTML; };
    const excluded = data.excluded || {};
    const exclTotal = Object.values(excluded).reduce((n, cats) => n + Object.values(cats).reduce((a, b) => a + b, 0), 0);
    if (exclTotal) {
      html += `<div class="dim" style="font-size:8px;margin-top:4px" title="Le volume ne compte que les navires marchands (cargos, pétroliers) ; pêche, plaisance, passagers, navires de service et navires sans type connu sont écartés">${exclTotal} navire(s) non marchand(s) ou sans type écarté(s) du volume</div>`;
    }
    const military = data.military || {};
    const milRows = Object.entries(military).filter(([, m]) => m && m.present > 0);
    if (milRows.length) {
      html += `<div style="margin-top:8px;padding-top:6px;border-top:1px solid rgba(255,255,255,.06)">
        <div class="dim" style="font-size:9px;margin-bottom:3px" title="Navires de type AIS 35 dans la zone du passage, transpondeur allumé : veille des grandes flottes, hors de tout indice">VEILLE MILITAIRE (AIS)</div>`;
      for (const [p, m] of milRows) {
        html += `<div style="font-size:9px"><span style="color:#e57373;font-weight:600">${escHtml(p)}</span> : ${m.present} présent(s), ${m.underway} en route <span class="dim">${(m.vessels || []).slice(0, 6).map(escHtml).join(', ')}</span></div>`;
      }
      html += '</div>';
    }

    // Cargo mix — ventilation par type de navire
    const mix = data.cargo_mix || {};
    const mixKeys = Object.keys(mix).filter(k => Object.keys(mix[k]).length > 1);
    if (mixKeys.length) {
      const catColors = {tanker:'#ff8a65',cargo:'#64b5f6',passenger:'#81c784',fishing:'#ce93d8',
                         towing:'#fff176',special:'#ffd54f',military:'#e57373',other:'#90a4ae',unknown:'#64748b','sail/pleasure':'#a5d6a7'};
      html += `<div style="margin-top:10px;padding-top:8px;border-top:1px solid rgba(255,255,255,.06)">
        <div class="dim" style="font-size:9px;margin-bottom:4px">TYPE DE NAVIRES PAR PASSAGE</div>`;
      // Afficher les 5 passages les plus actifs
      const mixSorted = mixKeys.sort((a,b) => (passages[b]||0) - (passages[a]||0)).slice(0, 5);
      for (const p of mixSorted) {
        const cats = mix[p];
        const catsArr = Object.entries(cats).sort((a,b) => b[1].count - a[1].count);
        html += `<div style="margin-bottom:5px">
          <span style="font-size:9px;font-weight:600">${p}</span>
          <div style="display:flex;height:10px;border-radius:5px;overflow:hidden;margin-top:2px">`;
        for (const [cat, info] of catsArr) {
          const c = catColors[cat] || '#64748b';
          html += `<div style="width:${info.pct}%;background:${c}" title="${cat}: ${info.pct}% (${info.count})"></div>`;
        }
        html += `</div><div style="font-size:8px;color:#64748b;margin-top:1px">`;
        html += catsArr.slice(0,3).map(([cat,info]) => `${cat} ${info.pct}%`).join(' · ');
        html += '</div></div>';
      }
      html += '</div>';
    }

    // Destinations déclarées (si disponibles)
    const dest = data.destinations || {};
    const destKeys = Object.keys(dest).filter(k => dest[k].length > 0);
    if (destKeys.length) {
      html += `<div style="margin-top:10px;padding-top:8px;border-top:1px solid rgba(255,255,255,.06)">
        <div class="dim" style="font-size:9px;margin-bottom:4px">TOP DESTINATIONS DÉCLARÉES</div>
        <div style="display:flex;flex-wrap:wrap;gap:6px">`;
      for (const p of destKeys.slice(0, 5)) {
        const top3 = dest[p].slice(0, 3);
        html += `<div style="font-size:9px;background:rgba(255,255,255,.04);padding:3px 6px;border-radius:3px">
          <span style="font-weight:600">${p}</span>:
          ${top3.map(d => `<span style="color:#94a3b8">${d.code}</span>×${d.count}`).join(', ')}
        </div>`;
      }
      html += '</div></div>';
    }

    el.innerHTML = html;
  },

  renderLsiRss(data) {
    const el = document.getElementById('lsi-rss');
    if (!el) return;
    if (!data || !data.success) {
      el.innerHTML = '<span class="dim">Scan RSS en attente (5×/jour)…</span>';
      return;
    }

    const score = data.score || 0;
    const scoreColor = score > 60 ? '#ef4444' : score > 30 ? '#f97316' : score > 10 ? '#eab308' : '#22c55e';
    const passages = data.passage_scores || {};
    const producers = data.producer_alerts || [];
    const refiners = data.refiner_alerts || [];
    const articles = data.top_articles || [];

    let html = `<div style="display:flex;align-items:center;gap:12px;margin-bottom:8px">
      <div style="font-size:22px;font-weight:700;color:${scoreColor}">${score.toFixed(0)}</div>
      <div style="font-size:9px;color:#94a3b8">
        Score prédictif<br>${data.matched_count || 0} signaux / ${data.article_count || 0} articles
      </div>
    </div>`;

    // Passages détectés
    const pKeys = Object.entries(passages).sort((a,b) => b[1] - a[1]);
    if (pKeys.length) {
      html += `<div style="margin-bottom:6px"><span class="dim" style="font-size:9px">PASSAGES MENTIONNÉS</span></div>
        <div style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:8px">`;
      for (const [p, s] of pKeys) {
        const c = s > 50 ? '#ef4444' : s > 25 ? '#f97316' : '#eab308';
        html += `<span style="font-size:9px;background:rgba(255,255,255,.05);padding:2px 6px;border-radius:3px;border-left:3px solid ${c}">
          ${p} <span style="color:${c};font-weight:600">${s.toFixed(0)}</span>
        </span>`;
      }
      html += '</div>';
    }

    // Producteurs / Raffineurs
    if (producers.length || refiners.length) {
      html += `<div style="display:flex;gap:12px;margin-bottom:8px">`;
      if (producers.length) {
        html += `<div style="flex:1"><span class="dim" style="font-size:9px">⛽ PRODUCTEURS</span>`;
        for (const p of producers.slice(0, 3)) {
          const c = p.avg_severity > 2 ? '#ef4444' : '#f97316';
          html += `<div style="font-size:9px;margin-top:2px">
            <span style="color:${c};font-weight:600">${p.label}</span>
            <span class="dim">(${p.type})</span> ×${p.articles}
          </div>`;
        }
        html += '</div>';
      }
      if (refiners.length) {
        html += `<div style="flex:1"><span class="dim" style="font-size:9px">🏭 RAFFINEURS</span>`;
        for (const r of refiners.slice(0, 3)) {
          const c = r.avg_severity > 2 ? '#ef4444' : '#f97316';
          html += `<div style="font-size:9px;margin-top:2px">
            <span style="color:${c};font-weight:600">${r.label}</span>
            <span class="dim">(${r.type})</span> ×${r.articles}
          </div>`;
        }
        html += '</div>';
      }
      html += '</div>';
    }

    // Top articles
    if (articles.length) {
      html += `<div style="border-top:1px solid rgba(255,255,255,.06);padding-top:6px">
        <span class="dim" style="font-size:9px">DERNIERS SIGNAUX</span>`;
      for (const a of articles.slice(0, 5)) {
        const sevColor = a.severity >= 3 ? '#ef4444' : a.severity >= 2 ? '#f97316' : '#eab308';
        const passageTag = a.passage ? `<span style="color:#38bdf8;font-size:8px">[${this._esc(a.passage)}]</span> ` : '';
        html += `<div style="font-size:9px;margin-top:3px;line-height:1.3">
          <span style="color:${sevColor}">●</span> ${passageTag}${this._esc((a.title || '').substring(0, 80))}
          <span class="dim" style="font-size:8px">${this._esc(a.source || '')}</span>
        </div>`;
      }
      html += '</div>';
    }

    el.innerHTML = html;
  },

  // Instant ISO du serveur : sans fuseau, c'est de l'UTC (datetime.utcnow().isoformat()) ; microsecondes ramenées aux ms
  _utcMs(iso) {
    if (!iso) return NaN;
    const s = String(iso).replace(/(\.\d{3})\d+/, '$1');
    return Date.parse(/(Z|[+-]\d\d:?\d\d)$/.test(s) ? s : `${s}Z`);
  },

  // Date (UTC) d'un instant ISO du serveur, ou null
  _utcDate(iso) {
    const ms = this._utcMs(iso);
    return Number.isNaN(ms) ? null : new Date(ms).toLocaleDateString('fr-FR', { timeZone: 'UTC' });
  },

  // Raisons d'une mesure du cycle absente : jamais « aucun passage » quand la requête a échoué ou que le passage existe
  _CYCLE_WHY: { insufficient_view: 'vue du bassin insuffisante', request_failed: 'requête en échec' },

  // « Durban 72.4% le 29/11/2026 (8 j avant le balayage) » ; sans passage sur tout le cycle, ou sans mesure, dit tel quel
  _lastCycleText(p) {
    const c = p.last_cycle || {};
    const name = this._esc(p.port || p.code);
    const date = this._utcDate(c.acquired_at);
    if (c.occupancy == null) {
      if (c.error === 'no_acquisition') {
        return `${name} : aucun passage radar sur ${c.window_days ? `${c.window_days} jours` : 'le cycle'}`;
      }
      const why = this._CYCLE_WHY[c.error] || this._esc(c.error || 'raison non donnée');
      return `${name} : dernier passage du cycle non mesuré (${why}${date ? `, passage du ${date}` : ''})`;
    }
    if (!date) return `${name} ${c.occupancy}% (date du passage inconnue)`;
    const age = Math.floor((this._utcMs(p.scanned_at) - this._utcMs(c.acquired_at)) / 86400000);
    return `${name} ${c.occupancy}% le ${date}${Number.isNaN(age) ? '' : ` (${age} j avant le balayage)`}`;
  },

  // Comptes AIS des ports (PR S6) : raison d'une absence, jamais un zéro
  _AIS_WHY: {
    no_positions: 'Aucune position AIS reçue dans la zone du port : couverture des récepteurs, pas un port vide',
    ais_unavailable: 'AIS indisponible : aucun relevé récent du connecteur',
    ais_stale: 'Relevé AIS trop ancien (plus de 30 minutes)',
    no_ais_zone: 'Pas de zone AIS pour ce port',
  },

  // Cellule AIS d'un port : « à quai / au mouillage », ou un tiret avec la raison de l'absence
  _aisCell(p) {
    const a = p.ais;
    if (!a) return '<td style="text-align:center;color:#64748b" title="Compte AIS non disponible">—</td>';
    if (a.status !== 'counted') {
      const why = this._AIS_WHY[a.reason] || this._esc(a.reason || 'raison non donnée');
      return `<td style="text-align:center;color:#64748b" title="${why}">—</td>`;
    }
    const ms = this._utcMs(a.as_of);
    const at = Number.isNaN(ms) ? '' : ` à ${new Date(ms).toISOString().slice(11, 16)} UTC`;
    const n = v => (v == null ? '?' : v);
    return `<td style="text-align:center;color:#38bdf8" title="AIS${at} : ${n(a.moored)} à quai, ${n(a.at_anchor)} au mouillage, ${n(a.in_transit)} en route">${n(a.moored)} / ${n(a.at_anchor)}</td>`;
  },

  // Écart d'un port mesuré à la moyenne de ses passages radar précédents (estimation des variations de flux)
  _variationTag(p) {
    const v = p.variation;
    if (!v || v.points == null) return '';
    const sign = v.points > 0 ? '+' : '';
    return ` <span title="Écart à la moyenne de ses ${v.n} passages radar précédents (${v.baseline}%, du ${this._utcDate(v.from)} au ${this._utcDate(v.to)})" style="color:#94a3b8;font-size:8px;font-weight:400">Δ ${sign}${v.points}</span>`;
  },

  // Port sans mesure : estimation par ses propres passages connus, ou le nombre de passages quand il en manque
  _estimateText(p) {
    const name = this._esc(p.port || p.code);
    const e = p.estimate;
    if (e && e.value != null) {
      return `${name} ≈ ${e.value}% (moyenne de ${e.n} passages radar, du ${this._utcDate(e.from)} au ${this._utcDate(e.to)} ; ${e.low}–${e.high}%)`;
    }
    if (p.estimate_reason !== 'too_few_passes') return null;
    const k = p.estimate_passes;
    if (k === 0) return `${name} : aucun passage radar connu`;
    return `${name} : ${k == null ? '?' : k} passage${k > 1 ? 's' : ''} radar connu${k > 1 ? 's' : ''}, trop peu pour une estimation`;
  },

  // Total AIS des ports : sur combien de ports il repose, et s'il représente l'ensemble
  _aisSummaryText(data) {
    const s = data.ais_summary;
    if (!s) return '';
    const ports = data.ports || {};
    const name = c => this._esc((ports[c] || {}).port || c);
    const counted = s.ports_counted || [];
    const missing = Object.entries(s.ports_missing || {});
    if (!counted.length) {
      const why = missing.length ? (this._AIS_WHY[missing[0][1]] || this._esc(missing[0][1])) : 'raison non donnée';
      return `AIS : aucun port compté (${why})`;
    }
    const n = counted.length;
    const teu = s.coverage_teu == null ? '' : ` (${Math.round(s.coverage_teu * 100)} % de la capacité)`;
    let txt = `AIS : ${n} port${n > 1 ? 's' : ''} compté${n > 1 ? 's' : ''} sur ${s.ports_with_zone}${teu}`;
    if (s.partial) txt += s.representative ? ' — total partiel' : ' — total partiel, non représentatif';
    const noPos = missing.filter(([, r]) => r === 'no_positions').map(([c]) => name(c));
    if (noPos.length) txt += ` ; sans position reçue : ${noPos.join(', ')}`;
    return txt;
  },

  // Vue du port dans le panneau satellite (audit satellite, S35) : images, zones de la mesure lues dans le cache du
  // moteur, contrôle du masque d'eau et mesure publiée, sur Sentinel-2 cloudless ; ouverte à côté du Quant-Lab
  _portViewLink(p) {
    const code = String((p && p.code) || '');
    if (!/^[A-Z]{5}$/.test(code)) return '';
    return `<a class="ql-port-view" href="/satellite/?port=${code}&amp;layer=s2cloudless" target="_blank" rel="noopener" `
      + `title="Voir le port : images, zones de la mesure, contrôle du masque d'eau" style="color:#38bdf8;text-decoration:none">🔍</a>`;
  },

  renderLsiPorts(data) {
    const el = document.getElementById('lsi-ports');
    if (!el) return;
    if (!data || !data.success || !data.ports) {
      el.innerHTML = '<span class="dim">Scan satellite en attente (06:30, 14:30 et 22:30, heure de Paris)…</span>';
      return;
    }

    const activity = data.activity_index || {};
    const ports = data.ports || {};
    // Tableau des occupations : les seules mesures radar. Une estimation, un compte AIS ou une valeur « proxy » d'un
    // relevé antérieur n'y entrent pas (PR S6)
    const measured = p => p.occupancy != null && p.method === 'sar';
    const portList = Object.values(ports).filter(measured);
    portList.sort((a, b) => (b.occupancy || 0) - (a.occupancy || 0));

    // Indice global (absent si aucun port n'est mesuré au radar : jamais 0)
    const gi = activity.global_index;
    const giColor = gi == null ? '#64748b' : gi > 70 ? '#22c55e' : gi > 40 ? '#eab308' : gi < 20 ? '#ef4444' : '#64748b';
    const legacyGi = activity.legacy_global_index;

    let html = `<div style="display:flex;align-items:center;gap:16px;margin-bottom:10px">
      <div style="text-align:center">
        <div style="font-size:28px;font-weight:700;color:${giColor}">${gi == null ? 'n/d' : gi + '%'}</div>
        <div class="dim" style="font-size:9px" title="Occupation des postes réels (radar), pondérée par la capacité">ACTIVITÉ GLOBALE</div>
        ${legacyGi != null ? `<div class="dim" style="font-size:8px" title="Ancienne méthode (bande entière, fusion radar et optique), publiée pendant la comparaison">ancienne : ${legacyGi}%</div>` : ''}
      </div>
      <div style="flex:1;font-size:9px">
        ${Object.entries(activity.regional || {}).map(([r, v]) => {
          const c = v > 60 ? '#22c55e' : v > 35 ? '#eab308' : '#ef4444';
          return `<span style="margin-right:8px"><span style="color:${c};font-weight:600">${v}%</span> ${r}</span>`;
        }).join('')}
        <span class="dim"> | ${activity.ports_measured || 0} ports mesurés</span>
        ${activity.ports_clouded ? `<span class="dim"> | ${activity.ports_clouded} couverts</span>` : ''}
      </div>
    </div>`;

    // Tableau des ports
    html += `<table style="width:100%;font-size:10px;border-collapse:collapse">
      <tr class="dim"><th style="text-align:left">Port</th><th>Région</th><th title="Capacité annuelle, millions de conteneurs EVP">M TEU/an</th><th>Occupation</th><th title="Navires déclarés par AIS dans la zone du port : à quai / au mouillage. Autre mesure que le radar, jamais convertie en occupation">AIS</th><th style="width:26%">Niveau</th></tr>`;

    // Méthode de la valeur affichée : une estimation indirecte ne doit pas passer pour une mesure
    const SOURCES = {sar: ['radar', 'Radar Sentinel-1 (insensible aux nuages)']};
    const method = p => {
      if (SOURCES[p.method]) {
        const [label, desc] = SOURCES[p.method];
        const date = p.acquired_at ? ` · image du ${new Date(p.acquired_at).toLocaleDateString('fr-FR')}` : '';
        const rade = p.anchorage_ships ? ` · ${p.anchorage_ships} navire(s) en rade` : '';
        const opt = p.optical_occupancy != null ? ` · optique (en validation) : ${p.optical_occupancy}%` : '';
        const old = (p.legacy || {}).occupancy != null ? ` · ancienne méthode : ${p.legacy.occupancy}%` : '';
        return `<span title="${desc}${date}${rade}${opt}${old} — part des postes réels (déjà fréquentés) couverte par des navires" style="color:#a78bfa;font-size:8px">${label}</span>`;
      }
      if (p.degraded) return '<span title="Image partiellement exploitable (terre, nuages) : valeur plafonnée" style="color:#f59e0b;font-size:8px">⚠</span>';
      return '';
    };

    for (const p of portList) {
      const occ = p.occupancy || 0;
      const color = occ > 70 ? '#22c55e' : occ > 40 ? '#eab308' : occ < 15 ? '#ef4444' : '#94a3b8';
      const teu = p.capacity_teu == null ? '—' : (p.capacity_teu / 1000).toFixed(1);
      html += `<tr style="border-top:1px solid rgba(255,255,255,.05)">
        <td style="padding:3px 0;font-weight:600">${this._esc(p.port || p.code)} ${this._portViewLink(p)}</td>
        <td style="text-align:center;color:#94a3b8;font-size:9px">${p.region || ''}</td>
        <td style="text-align:center;color:#94a3b8">${teu}</td>
        <td style="text-align:center;color:${color};font-weight:700">${occ}% ${method(p)}${this._variationTag(p)}</td>
        ${this._aisCell(p)}
        <td>
          <div style="height:8px;background:rgba(255,255,255,.06);border-radius:4px;overflow:hidden">
            <div style="width:${Math.min(occ, 100)}%;height:100%;background:${color};border-radius:4px;transition:width .5s"></div>
          </div>
        </td>
      </tr>`;
    }
    html += '</table>';

    // Ports couverts par nuages
    const clouded = Object.values(ports).filter(p => p.error === 'cloud_cover');
    if (clouded.length) {
      html += `<div class="dim" style="font-size:8px;margin-top:6px">☁ Nuageux : ${clouded.map(p => p.port || p.code).join(', ')}</div>`;
    }
    // Ports dont le masque d'eau n'a pas passé le contrôle contre WorldCover (audit satellite, § 37.10 à 37.13 ; décision
    // Q24 du 10/12/2026) : sans valeur, ni estimation, ni dernier passage, car leurs postes seraient mesurés au mauvais
    // endroit ; dits à part, avec la raison du contrôle
    const notValidated = Object.values(ports).filter(p => p.error === 'mask_not_validated');
    if (notValidated.length) {
      const items = notValidated.map(p => {
        const why = (p.mask_check || {}).reason;
        return `${this._esc(p.port || p.code)} ${this._portViewLink(p)}${why ? ` (${this._esc(why)})` : ''}`;
      });
      html += `<div class="dim" style="font-size:8px;margin-top:3px" title="Le masque d'eau du port a été comparé à la carte ESA WorldCover : trop de postes ou de bassin tombent sur la terre, ou trop d'eau manque. Aucune valeur n'est publiée tant qu'un masque validé n'est pas reconstruit">🧭 Masque d'eau non validé, sans valeur : ${items.join(', ')}</div>`;
    }
    // Ports sans masque d'eau (trop peu de vues claires sur 120 jours, ou bassin trop petit) : le radar n'est pas
    // interrogé, le port n'a pas de valeur ; dits à part, avec la raison (audit satellite, § 37.13)
    const noMask = Object.values(ports).filter(p => p.error === 'no_water_mask');
    if (noMask.length) {
      const items = noMask.map(p => `${this._esc(p.port || p.code)} ${this._portViewLink(p)}${p.reason ? ` (${this._esc(p.reason)})` : ''}`);
      html += `<div class="dim" style="font-size:8px;margin-top:3px" title="Le masque d'eau se construit sur les images Sentinel-2 sans nuages des 120 derniers jours : trop peu de vues claires, et le bassin n'est pas connu. Un nouvel essai a lieu chaque jour">🧭 Sans masque d'eau, sans valeur : ${items.join(', ')}</div>`;
    }
    // Ports sans mesure radar sur la fenêtre (valeur absente, mesure optique en validation lisible à part)
    const noRadar = Object.values(ports).filter(p => !measured(p) && p.error !== 'mask_not_validated'
                                                 && p.error !== 'no_water_mask');
    if (noRadar.length) {
      html += `<div class="dim" style="font-size:8px;margin-top:3px">🛰 Sans mesure radar sur 7 jours : ${noRadar.map(p => `${this._esc(p.port || p.code)} ${this._portViewLink(p)}`).join(', ')}</div>`;
      // Dernier passage du cycle de Sentinel-1 (12 jours), daté, à part : ni dans le tableau, ni dans l'indice, ni dans
      // la tension du fret, qui gardent la fenêtre de 7 jours (audit satellite, PR S4, décision Q10, option A)
      const cycle = noRadar.filter(p => p.last_cycle).map(p => this._lastCycleText(p));
      if (cycle.length) {
        html += `<div class="dim" style="font-size:8px;margin-top:2px" title="La fenêtre de mesure (7 jours) est plus courte que le cycle de Sentinel-1 (12 jours) : la valeur du dernier passage, plus ancienne, est donnée à part, datée, et n'entre ni dans l'indice ni dans la tension du fret">↺ Dernier passage du cycle radar, hors indice : ${cycle.join(' ; ')}</div>`;
      }
      // Estimation par les passages connus du port (moyenne des plus récents, bornes), jamais par un autre port
      const estimates = noRadar.map(p => this._estimateText(p)).filter(Boolean);
      if (estimates.length) {
        html += `<div class="dim" style="font-size:8px;margin-top:2px" title="Moyenne des passages radar connus les plus récents du port lui-même (au plus 4, de moins de 90 jours, au moins 3), avec le plus bas et le plus haut : une estimation, qui n'entre ni dans le tableau, ni dans l'indice, ni dans la tension du fret">≈ Ports sans mesure, estimation hors indice : ${estimates.join(' ; ')}</div>`;
      }
    }
    // Total AIS des ports : sur les seuls ports comptés, dit comme tel
    const aisLine = this._aisSummaryText(data);
    if (aisLine) {
      html += `<div class="dim" style="font-size:8px;margin-top:3px" title="Navires déclarés par AIS : une autre mesure que le radar, jamais convertie en occupation. Un total sur une partie des ports ne représente pas l'ensemble ; deux totaux ne se comparent que sur les mêmes ports">${aisLine}</div>`;
    }

    el.innerHTML = html;
  },

  renderLsiInertia(data) {
    const el = document.getElementById('lsi-inertia');
    if (!el) return;
    if (!data || !data.success || !data.corridors || !data.corridors.length) {
      el.innerHTML = '<span class="dim">Pas encore de perturbation détectée (ou historique &lt; 24h)</span>';
      return;
    }

    let html = '';
    for (const proj of data.corridors) {
      const color = this._lsiLevelColor(proj.peak_impact);
      const dirInfo = proj.directional;

      html += `<div style="margin-bottom:10px;padding:8px;background:rgba(255,255,255,.03);border-radius:4px;border-left:3px solid ${color}">
        <div style="display:flex;justify-content:space-between;font-size:11px">
          <span style="font-weight:600">${proj.passage} → ${proj.target_market.toUpperCase()}</span>
          <span style="color:${color};font-weight:700">Impact: ${proj.peak_impact}</span>
        </div>
        <div style="font-size:9px;color:#94a3b8;margin-top:3px">
          Transit: ${proj.transit_days}j | Buffer: ${proj.buffer_days}j | Impact le: ${proj.impact_date} | Récup. 50%: ${proj.recovery_50pct}
        </div>`;

      // Indicateur directionnel (Phase 4)
      if (dirInfo) {
        const supplyColor = dirInfo.supply_factor > 1.5 ? '#ef4444' : dirInfo.supply_factor > 1.2 ? '#f59e0b' : '#22c55e';
        html += `<div style="font-size:9px;margin-top:4px;padding:3px 6px;background:rgba(255,255,255,.04);border-radius:3px">
          ⚠ Seulement <span style="color:${supplyColor};font-weight:600">${dirInfo.target_pct}%</span> du trafic vers ${dirInfo.target_direction}
          — ${dirInfo.other_pct}% vers ${dirInfo.other_direction}
          <span class="dim">(facteur ×${dirInfo.supply_factor})</span>
        </div>`;
      }

      // Mini timeline spark (10 premiers jours)
      const tl = (proj.timeline || []).slice(0, 30);
      if (tl.length > 5) {
        const max = Math.max(...tl.map(t => t.impact), 1);
        const sparkW = 100 / tl.length;
        html += `<div style="display:flex;align-items:flex-end;height:24px;margin-top:6px;gap:1px">`;
        for (const t of tl) {
          const h = Math.max(1, (t.impact / max) * 22);
          const c = t.phase === 'transit' ? '#f59e0b' : '#38bdf8';
          html += `<div style="width:${sparkW}%;height:${h}px;background:${c};border-radius:1px" title="J${t.day}: ${t.impact}"></div>`;
        }
        html += `</div>
          <div style="display:flex;justify-content:space-between;font-size:7px" class="dim">
            <span>J0</span><span>J${tl.length - 1}</span>
          </div>`;
      }

      html += '</div>';
    }

    el.innerHTML = html;
  },

  _lsiLevelColor(score) {
    if (score <= 25) return '#22c55e';
    if (score <= 45) return '#eab308';
    if (score <= 65) return '#f97316';
    if (score <= 85) return '#ef4444';
    return '#991b1b';
  },

  // ══════════════════════════════════════════════════════════════════════
  // MARKET BREADTH TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshBreadth() {
    try {
      const [ov, hist] = await Promise.all([
        fetch(this.BREADTH_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.BREADTH_API + '/history').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this._renderBsiGauge(ov.breadth_score || ov.bsi, ov.market_closed);
        this._renderBreadthDivs(ov.breadth_data);
        this._renderBreadthSummary(ov.summary, ov.market_closed, ov.timestamp);
        this._renderBreadthSignals(ov.signals);
      } else {
        document.getElementById('bsi-score').textContent = '--';
        document.getElementById('bsi-level').textContent = 'EN ATTENTE DU CACHE...';
      }

      if (hist && hist.success && hist.history) {
        this._renderBsiHistory(hist.history);
      }
    } catch (e) {
      console.error('[QUANT] Breadth erreur:', e);
    }
  },

  _renderBsiGauge(bsi, marketClosed) {
    if (!bsi) return;
    const known = typeof bsi.score === 'number';   // null : aucune composante mesurée (audit Q4)
    const score = known ? bsi.score : 0;
    const arc = document.getElementById('bsi-arc');
    const needle = document.getElementById('bsi-needle');
    if (arc) {
      const offset = 251.3 * (1 - score / 100);
      arc.setAttribute('stroke-dashoffset', offset);
    }
    if (needle) {
      needle.style.display = known ? '' : 'none';
      const angle = -90 + (score / 100) * 180;
      needle.setAttribute('transform', `rotate(${angle}, 100, 95)`);
    }
    document.getElementById('bsi-score').textContent = known ? score.toFixed(1) : '—';
    const levelEl = document.getElementById('bsi-level');
    let level = bsi.level === 'UNKNOWN' ? 'INCONNU' : (bsi.level || '?');
    if (known && marketClosed && level === 'HEALTHY') level = 'MARCHÉ FERMÉ';
    const colors = {HEALTHY:'#22c55e', 'MARCHÉ FERMÉ':'#64748b', WATCH:'#60a5fa', ELEVATED:'#fbbf24', HIGH:'#f97316', CRITICAL:'#ef4444'};
    levelEl.textContent = level;
    levelEl.style.color = colors[level] || '#64748b';

    const compEl = document.getElementById('bsi-components');
    if (compEl && bsi.components) {
      const labels = {sp_divergence:'S&P Divergence', ndx_divergence:'NDX Divergence', size_divergence:'Size Gap', signal_severity:'Signaux'};
      compEl.innerHTML = Object.entries(bsi.components).map(([k, v]) => {
        if (v == null) {   // composante sans donnée : exclue du score
          return `<div class="cpi-comp-row" title="Pas de donnée : composante exclue du calcul"><span style="width:90px">${labels[k]||k}</span>
          <div class="cpi-comp-bar"></div><span class="cpi-comp-val" style="color:var(--dim)">—</span></div>`;
        }
        const pct = Math.min(v, 100);
        const c = v >= 70 ? '#ef4444' : v >= 40 ? '#f97316' : v >= 20 ? '#fbbf24' : '#4ade80';
        return `<div class="cpi-comp-row"><span style="width:90px">${labels[k]||k}</span>
          <div class="cpi-comp-bar"><div class="cpi-comp-fill" style="width:${pct}%;background:${c}"></div></div>
          <span class="cpi-comp-val">${v.toFixed(0)}</span></div>`;
      }).join('');
    }
  },

  _renderBreadthDivs(data) {
    const el = document.getElementById('breadth-divs-content');
    if (!el || !data) return;

    const rows = [];
    const sp = data.sp500_return, rsp = data.rsp_return;
    if (sp != null && rsp != null) {
      const d = sp - rsp;
      const c = Math.abs(d) >= 1.0 ? '#ef4444' : Math.abs(d) >= 0.5 ? '#fbbf24' : '#4ade80';
      rows.push(`<div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid rgba(255,255,255,.04)">
        <span>S&P 500 vs Equal-Weight</span>
        <span>SPX <b>${sp >= 0 ? '+' : ''}${sp.toFixed(2)}%</b> | RSP <b>${rsp >= 0 ? '+' : ''}${rsp.toFixed(2)}%</b></span>
        <span style="color:${c};font-weight:700">Δ ${d >= 0 ? '+' : ''}${d.toFixed(2)}%</span>
      </div>`);
    }
    const ndx = data.ndx_return, ixic = data.ixic_return;
    if (ndx != null && ixic != null) {
      const d = ndx - ixic;
      const c = Math.abs(d) >= 1.0 ? '#ef4444' : Math.abs(d) >= 0.5 ? '#fbbf24' : '#4ade80';
      rows.push(`<div style="display:flex;justify-content:space-between;padding:4px 0;border-bottom:1px solid rgba(255,255,255,.04)">
        <span>Nasdaq 100 vs Composite</span>
        <span>NDX <b>${ndx >= 0 ? '+' : ''}${ndx.toFixed(2)}%</b> | IXIC <b>${ixic >= 0 ? '+' : ''}${ixic.toFixed(2)}%</b></span>
        <span style="color:${c};font-weight:700">Δ ${d >= 0 ? '+' : ''}${d.toFixed(2)}%</span>
      </div>`);
    }
    const russell = data.russell_return;
    if (russell != null && sp != null) {
      const d = sp - russell;
      const c = Math.abs(d) >= 1.5 ? '#ef4444' : Math.abs(d) >= 0.8 ? '#fbbf24' : '#4ade80';
      rows.push(`<div style="display:flex;justify-content:space-between;padding:4px 0">
        <span>Large vs Small caps</span>
        <span>SPX <b>${sp >= 0 ? '+' : ''}${sp.toFixed(2)}%</b> | RUT <b>${russell >= 0 ? '+' : ''}${russell.toFixed(2)}%</b></span>
        <span style="color:${c};font-weight:700">Δ ${d >= 0 ? '+' : ''}${d.toFixed(2)}%</span>
      </div>`);
    }
    el.innerHTML = rows.length ? rows.join('') : '<span class="no-data">Données indisponibles</span>';
  },

  _renderBreadthSummary(summary, marketClosed, timestamp) {
    const el = document.getElementById('breadth-summary-content');
    if (!el) return;
    // Sanitize NaN dans le summary texte
    let cleaned = summary ? summary.replace(/[+-]?nan%?/gi, 'N/A') : '';
    let staleTag = '';
    if (marketClosed && timestamp) {
      const ts = new Date(timestamp);
      const age = Math.round((Date.now() - ts.getTime()) / 3600000);
      staleTag = `<div style="font-size:9px;color:#fbbf24;margin-bottom:4px;font-family:var(--mono)">` +
        `⏸ MARCHÉ FERMÉ — dernière mise à jour il y a ${age}h</div>`;
    }
    el.innerHTML = cleaned
      ? `${staleTag}<div style="font-size:11px;line-height:1.6;padding:4px 0">${cleaned}</div>`
      : '<span class="no-data">—</span>';
  },

  _renderBreadthSignals(signals) {
    const el = document.getElementById('breadth-signals-content');
    if (!el) return;
    if (!signals || !signals.length) { el.innerHTML = '<span class="no-data">Aucun signal actif — marché sain</span>'; return; }
    const sevColors = {critical:'#ef4444', high:'#f97316', medium:'#fbbf24', low:'#4ade80'};
    el.innerHTML = signals.map(s => {
      const c = sevColors[s.severity] || '#64748b';
      return `<div class="carry-signal" style="border-color:${c}">
        <span style="color:${c};font-weight:700">${s.badge || s.signal}</span>
        <span class="carry-signal-desc">${this._esc(s.description || '')}</span></div>`;
    }).join('');
  },

  _renderBsiHistory(history) {
    if (!history || !history.length) return;
    const ctx = document.getElementById('bsi-history-chart');
    if (!ctx) return;
    if (this._bsiHistChart) this._bsiHistChart.destroy();

    const levelColors = {HEALTHY:'#22c55e', WATCH:'#60a5fa', ELEVATED:'#fbbf24', HIGH:'#f97316', CRITICAL:'#ef4444'};
    const colors = history.map(h => levelColors[h.level] || '#64748b');

    this._bsiHistChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: history.map(h => h.date.slice(5)),
        datasets: [{
          label: 'BSI',
          data: history.map(h => h.score),
          backgroundColor: colors.map(c => c + '80'),
          borderColor: colors,
          borderWidth: 1, borderRadius: 2,
        }],
      },
      options: {
        responsive:true, maintainAspectRatio:false,
        plugins: { legend:{display:false}, tooltip: {
          callbacks: { label: tip => { const h = history[tip.dataIndex]; return `${h.level}: ${h.score}`; } },
        }},
        scales: {
          y: {min:0, max:100, grid:{color:'rgba(255,255,255,.04)'}, ticks:{color:'#64748b',font:{size:9}}},
          x: {grid:{display:false}, ticks:{color:'#64748b',font:{size:8},maxRotation:0}},
        },
      },
    });
  },

  // ══════════════════════════════════════════════════════════════════════
  // REFUGE FLOW TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshRefuge() {
    try {
      const [ov, hist] = await Promise.all([
        fetch(this.REFUGE_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.REFUGE_API + '/history').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this._renderRfiGauge(ov.refuge_score || ov.rfi, ov.market_closed, ov.timestamp);
        this._renderRefugeAssets(ov.refuge_data);
        this._renderRefugeEquity(ov.refuge_data);
        this._renderRefugeSignals(ov.signals);
      } else {
        document.getElementById('rfi-score').textContent = '--';
        document.getElementById('rfi-level').textContent = 'EN ATTENTE DU CACHE...';
      }

      if (hist && hist.success && hist.history) {
        this._renderRfiHistory(hist.history);
      }
    } catch (e) {
      console.error('[QUANT] Refuge erreur:', e);
    }
  },

  _renderRfiGauge(rfi, marketClosed, timestamp) {
    if (!rfi) return;
    const known = typeof rfi.score === 'number';   // null : aucune composante mesurée (audit Q4)
    const score = known ? rfi.score : 0;
    const arc = document.getElementById('rfi-arc');
    const needle = document.getElementById('rfi-needle');
    if (arc) {
      const offset = 251.3 * (1 - score / 100);
      arc.setAttribute('stroke-dashoffset', offset);
    }
    if (needle) {
      needle.style.display = known ? '' : 'none';
      const angle = -90 + (score / 100) * 180;
      needle.setAttribute('transform', `rotate(${angle}, 100, 95)`);
    }
    document.getElementById('rfi-score').textContent = known ? score.toFixed(1) : '—';
    const levelEl = document.getElementById('rfi-level');
    let level = rfi.level === 'UNKNOWN' ? 'INCONNU' : (rfi.level || '?');
    if (known && marketClosed && score <= 5) level = 'MARCHÉ FERMÉ';
    const colors = {'RISK-ON':'#22c55e', 'MARCHÉ FERMÉ':'#64748b', WATCH:'#60a5fa', CAUTION:'#fbbf24', STRESS:'#f97316', FLIGHT:'#ef4444'};
    levelEl.textContent = level;
    levelEl.style.color = colors[level] || '#64748b';

    const compEl = document.getElementById('rfi-components');
    if (compEl && rfi.components) {
      const labels = {usd_flow:'USD Flow', gold_flow:'Or Flow', equity_stress:'Equity Stress', vix_level:'VIX', signal_severity:'Signaux'};
      compEl.innerHTML = Object.entries(rfi.components).map(([k, v]) => {
        if (v == null) {   // composante sans donnée : exclue du score
          return `<div class="cpi-comp-row" title="Pas de donnée : composante exclue du calcul"><span style="width:90px">${labels[k]||k}</span>
          <div class="cpi-comp-bar"></div><span class="cpi-comp-val" style="color:var(--dim)">—</span></div>`;
        }
        const pct = Math.min(v, 100);
        const c = v >= 70 ? '#ef4444' : v >= 40 ? '#f97316' : v >= 20 ? '#fbbf24' : '#4ade80';
        return `<div class="cpi-comp-row"><span style="width:90px">${labels[k]||k}</span>
          <div class="cpi-comp-bar"><div class="cpi-comp-fill" style="width:${pct}%;background:${c}"></div></div>
          <span class="cpi-comp-val">${v.toFixed(0)}</span></div>`;
      }).join('');
    }
  },

  _renderRefugeAssets(data) {
    const el = document.getElementById('refuge-assets-content');
    if (!el || !data) return;

    const assets = [
      {label:'USD Index', key:'usd_return', key5d:'usd_5d'},
      {label:'Or (Gold)', key:'gold_return', key5d:'gold_5d'},
      {label:'CHF (vs EUR)', key:'chf_return'},
      {label:'Bitcoin', key:'btc_return'},
    ];
    el.innerHTML = assets.map(a => {
      const v = data[a.key];
      if (v == null) return '';
      const c = v > 0.5 ? '#4ade80' : v < -0.5 ? '#ef4444' : '#64748b';
      const v5 = a.key5d ? data[a.key5d] : null;
      const c5 = v5 != null ? (v5 > 1 ? '#4ade80' : v5 < -1 ? '#ef4444' : '#64748b') : null;
      return `<div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid rgba(255,255,255,.04);font-size:11px">
        <span style="font-weight:600">${a.label}</span>
        <span style="color:${c};font-weight:700">${v >= 0 ? '+' : ''}${v.toFixed(2)}%</span>
        ${v5 != null ? `<span style="color:${c5};font-size:9px">5j: ${v5 >= 0 ? '+' : ''}${v5.toFixed(1)}%</span>` : ''}
      </div>`;
    }).join('');
  },

  _renderRefugeEquity(data) {
    const el = document.getElementById('refuge-equity-content');
    if (!el || !data) return;

    const rows = [];
    const items = [
      {label:'S&P 500', key:'sp500_return', key5d:'sp500_5d'},
      {label:'Nasdaq 100', key:'ndx_return'},
      {label:'VIX', key:'vix_value', suffix:'', delta_key:'vix_change'},
    ];
    items.forEach(it => {
      const v = data[it.key];
      if (v == null) return;
      if (it.key === 'vix_value') {
        const chg = data[it.delta_key] || 0;
        const c = v >= 30 ? '#ef4444' : v >= 20 ? '#f97316' : '#4ade80';
        rows.push(`<div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid rgba(255,255,255,.04)">
          <span style="font-weight:600">${it.label}</span>
          <span style="color:${c};font-weight:700">${v.toFixed(0)}</span>
          <span style="font-size:9px;color:${chg > 10 ? '#ef4444' : '#64748b'}">${chg >= 0 ? '+' : ''}${chg.toFixed(1)}%</span>
        </div>`);
      } else {
        const c = v < -0.5 ? '#ef4444' : v > 0.5 ? '#4ade80' : '#64748b';
        const v5 = it.key5d ? data[it.key5d] : null;
        rows.push(`<div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid rgba(255,255,255,.04)">
          <span style="font-weight:600">${it.label}</span>
          <span style="color:${c};font-weight:700">${v >= 0 ? '+' : ''}${v.toFixed(2)}%</span>
          ${v5 != null ? `<span style="font-size:9px;color:${v5 < -1 ? '#ef4444' : '#64748b'}">5j: ${v5 >= 0 ? '+' : ''}${v5.toFixed(1)}%</span>` : ''}
        </div>`);
      }
    });
    el.innerHTML = rows.length ? rows.join('') : '<span class="no-data">—</span>';
  },

  _renderRefugeSignals(signals) {
    const el = document.getElementById('refuge-signals-content');
    if (!el) return;
    if (!signals || !signals.length) { el.innerHTML = '<span class="no-data">Aucun signal — Risk-On</span>'; return; }
    const sevColors = {critical:'#ef4444', high:'#f97316', medium:'#fbbf24', low:'#4ade80'};
    el.innerHTML = signals.map(s => {
      const c = sevColors[s.severity] || '#64748b';
      return `<div class="carry-signal" style="border-color:${c}">
        <span style="color:${c};font-weight:700">${s.badge || s.signal}</span>
        <span class="carry-signal-desc">${this._esc(s.description || '')}</span></div>`;
    }).join('');
  },

  _renderRfiHistory(history) {
    if (!history || !history.length) return;
    const ctx = document.getElementById('rfi-history-chart');
    if (!ctx) return;
    if (this._rfiHistChart) this._rfiHistChart.destroy();

    const levelColors = {'RISK-ON':'#22c55e', WATCH:'#60a5fa', CAUTION:'#fbbf24', STRESS:'#f97316', FLIGHT:'#ef4444'};
    const colors = history.map(h => levelColors[h.level] || '#64748b');

    this._rfiHistChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: history.map(h => h.date.slice(5)),
        datasets: [{
          label: 'RFI',
          data: history.map(h => h.score),
          backgroundColor: colors.map(c => c + '80'),
          borderColor: colors,
          borderWidth: 1, borderRadius: 2,
        }],
      },
      options: {
        responsive:true, maintainAspectRatio:false,
        plugins: { legend:{display:false}, tooltip: {
          callbacks: { label: tip => { const h = history[tip.dataIndex]; return `${h.level}: ${h.score}`; } },
        }},
        scales: {
          y: {min:0, max:100, grid:{color:'rgba(255,255,255,.04)'}, ticks:{color:'#64748b',font:{size:9}}},
          x: {grid:{display:false}, ticks:{color:'#64748b',font:{size:8},maxRotation:0}},
        },
      },
    });
  },

  // ══════════════════════════════════════════════════════════════════════
  // INDEX CONCENTRATION TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshConcentration() {
    try {
      const [ov, hist] = await Promise.all([
        fetch(this.CONC_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.CONC_API + '/history').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this._renderCriGauge(ov.concentration_score);
        this._renderHhiCompare(ov.indices);
        this._renderTopComponents(ov.top_components);
        this._renderConcentrationSignals(ov.signals);
      } else {
        document.getElementById('cri-score').textContent = '--';
        document.getElementById('cri-level').textContent = 'EN ATTENTE DU CACHE...';
      }

      if (hist && hist.success && hist.history) {
        this._renderCriHistory(hist.history);
      }
    } catch (e) {
      console.error('[QUANT] Concentration erreur:', e);
    }
  },

  _renderCriGauge(cri) {
    if (!cri) return;
    const score = cri.score || 0;
    const arc = document.getElementById('cri-arc');
    const needle = document.getElementById('cri-needle');
    if (arc) {
      const offset = 251.3 * (1 - score / 100);
      arc.setAttribute('stroke-dashoffset', offset);
    }
    if (needle) {
      const angle = -90 + (score / 100) * 180;
      needle.setAttribute('transform', `rotate(${angle}, 100, 95)`);
    }
    document.getElementById('cri-score').textContent = score.toFixed(1);
    const levelEl = document.getElementById('cri-level');
    const level = cri.level || '?';
    const colors = {DIVERSIFIED:'#22c55e', MODERATE:'#60a5fa', CONCENTRATED:'#fbbf24', HIGH:'#f97316', EXTREME:'#ef4444'};
    levelEl.textContent = level;
    levelEl.style.color = colors[level] || '#64748b';

    const compEl = document.getElementById('cri-components');
    if (compEl && cri.components) {
      const labels = {sp_hhi:'S&P HHI', ndx_hhi:'NDX HHI', sp_dominance:'S&P Top-5', signal_severity:'Signaux'};
      compEl.innerHTML = Object.entries(cri.components).map(([k, v]) => {
        const pct = Math.min(v, 100);
        const c = v >= 70 ? '#ef4444' : v >= 40 ? '#f97316' : v >= 20 ? '#fbbf24' : '#4ade80';
        return `<div class="cpi-comp-row"><span style="width:90px">${labels[k]||k}</span>
          <div class="cpi-comp-bar"><div class="cpi-comp-fill" style="width:${pct}%;background:${c}"></div></div>
          <span class="cpi-comp-val">${v.toFixed(0)}</span></div>`;
      }).join('');
    }
  },

  _renderHhiCompare(indices) {
    const el = document.getElementById('hhi-compare-content');
    if (!el || !indices) return;

    el.innerHTML = Object.entries(indices).map(([code, m]) => {
      const hhi = m.hhi_total || 0;
      const top5 = m.weight_top5 || 0;
      const top10 = m.weight_top10 || 0;
      const names = (m.top5_names || []).join(', ');
      const hhiPct = Math.min(hhi * 1000, 100);  // scale for bar
      const c = hhi >= 0.04 ? '#ef4444' : hhi >= 0.025 ? '#f97316' : hhi >= 0.015 ? '#fbbf24' : '#4ade80';

      return `<div style="margin-bottom:10px;padding:8px;background:rgba(255,255,255,.02);border-radius:4px;border-left:3px solid ${c}">
        <div style="display:flex;justify-content:space-between;font-size:12px;font-weight:700;margin-bottom:4px">
          <span>${code.toUpperCase()}</span>
          <span style="color:${c}">HHI ${hhi.toFixed(4)}</span>
        </div>
        <div style="height:6px;background:rgba(255,255,255,.06);border-radius:3px;overflow:hidden;margin-bottom:4px">
          <div style="width:${hhiPct}%;height:100%;background:${c};border-radius:3px;transition:width .3s"></div>
        </div>
        <div style="font-size:9px;color:var(--dim)">
          Top-5: <b style="color:var(--text)">${top5.toFixed(1)}%</b> |
          Top-10: <b style="color:var(--text)">${top10.toFixed(1)}%</b> |
          ${m.component_count || '?'} composantes
        </div>
        <div style="font-size:8px;color:var(--dim);margin-top:2px">${names}</div>
      </div>`;
    }).join('');
  },

  _renderTopComponents(topComps) {
    const el = document.getElementById('top-components-content');
    if (!el || !topComps) return;

    // Afficher les top 10 du S&P 500 (ou premier indice disponible)
    const idx = topComps.sp500 || topComps.nasdaq100 || Object.values(topComps)[0];
    if (!idx || !idx.length) { el.innerHTML = '<span class="no-data">—</span>'; return; }

    const top = idx.slice(0, 10);
    const maxW = Math.max(...top.map(c => c.weight_pct));

    el.innerHTML = `<table class="rate-table"><thead><tr><th>#</th><th>Ticker</th><th>Nom</th><th>Poids</th><th></th></tr></thead><tbody>` +
      top.map(c => {
        const barW = (c.weight_pct / maxW) * 100;
        const color = c.weight_pct >= 5 ? '#ef4444' : c.weight_pct >= 3 ? '#f97316' : c.weight_pct >= 1.5 ? '#fbbf24' : '#4ade80';
        return `<tr>
          <td>${c.rank}</td>
          <td style="font-weight:700">${this._esc(c.ticker)}</td>
          <td style="color:var(--dim);max-width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${this._esc(c.name)}</td>
          <td style="font-weight:700;color:${color}">${c.weight_pct.toFixed(2)}%</td>
          <td><div class="rate-bar"><div class="rate-fill" style="width:${barW}%;background:${color}"></div></div></td>
        </tr>`;
      }).join('') + `</tbody></table>`;
  },

  _renderConcentrationSignals(signals) {
    const el = document.getElementById('concentration-signals-content');
    if (!el) return;
    if (!signals || !signals.length) { el.innerHTML = '<span class="no-data">Aucun signal — indices diversifies</span>'; return; }
    const sevColors = {critical:'#ef4444', high:'#f97316', medium:'#fbbf24', low:'#4ade80'};
    el.innerHTML = signals.map(s => {
      const c = sevColors[s.severity] || '#64748b';
      return `<div class="carry-signal" style="border-color:${c}">
        <span style="color:${c};font-weight:700">${s.badge || s.signal}</span>
        <span class="carry-signal-desc">${this._esc(s.description || '')}</span></div>`;
    }).join('');
  },

  _renderCriHistory(history) {
    if (!history || !history.length) return;
    const ctx = document.getElementById('cri-history-chart');
    if (!ctx) return;
    if (this._criHistChart) this._criHistChart.destroy();

    const levelColors = {DIVERSIFIED:'#22c55e', MODERATE:'#60a5fa', CONCENTRATED:'#fbbf24', HIGH:'#f97316', EXTREME:'#ef4444'};
    const colors = history.map(h => levelColors[h.level] || '#64748b');

    this._criHistChart = new Chart(ctx, {
      type: 'bar',
      data: {
        labels: history.map(h => h.date.slice(5)),
        datasets: [{
          label: 'CRI',
          data: history.map(h => h.score),
          backgroundColor: colors.map(c => c + '80'),
          borderColor: colors,
          borderWidth: 1, borderRadius: 2,
        }],
      },
      options: {
        responsive:true, maintainAspectRatio:false,
        plugins: { legend:{display:false}, tooltip: {
          callbacks: { label: tip => {
            const h = history[tip.dataIndex];
            return `${h.level}: ${h.score} | SP HHI: ${(h.sp_hhi||0).toFixed(4)} | Top5: ${(h.sp_top5||0).toFixed(1)}%`;
          }},
        }},
        scales: {
          y: {min:0, max:100, grid:{color:'rgba(255,255,255,.04)'}, ticks:{color:'#64748b',font:{size:9}}},
          x: {grid:{display:false}, ticks:{color:'#64748b',font:{size:8},maxRotation:0}},
        },
      },
    });
  },

  // ══════════════════════════════════════════════════════════════════════
  // ENERGY SECURITY INDEX TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshEnergy() {
    try {
      const [ov, hist, odre, eu] = await Promise.all([
        fetch(this.ENERGY_API + '/quant/energy/overview').then(r => r.json()).catch(() => null),
        fetch(this.ENERGY_API + '/quant/energy/history').then(r => r.json()).catch(() => null),
        fetch(this.ENERGY_API + '/quant/energy/odre-overview').then(r => r.json()).catch(() => null),
        fetch(this.ENERGY_API + '/quant/energy/eurostat-overview').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this._renderEsiGauge(ov);
        this._renderEsiComponents(ov.components);
        this._renderEsiCountries(ov.countries);
        this._renderEsiMix(ov.countries);
        this._renderEsiSignals(ov.signals);
      } else {
        const g = document.getElementById('esi-gauge');
        if (g) g.innerHTML = '<span class="dim">EN ATTENTE DU CACHE…</span>';
      }

      if (hist && hist.success && hist.history) {
        this._renderEsiHistory(hist.history);
      }

      // ODRE France temps reel
      if (odre && odre.success) {
        this._renderOdreConsumption(odre);
        this._renderOdreMix(odre.mix);
        this._renderOdreCarbonChart(odre.carbon_trend);
        this._renderOdreBalance(odre.import_export);
        this._renderOdreForecast(odre.forecast_accuracy);
      } else {
        const el = document.getElementById('odre-consumption');
        if (el) el.innerHTML = '<span class="dim">EN ATTENTE DU CACHE ODRE…</span>';
      }

      // Eurostat UE balance
      if (eu && eu.success) {
        this._renderEurostatMix(eu.eu_mix);
        this._renderEurostatProducers(eu.top_producers);
        this._renderEurostatBalanceChart(eu.top_producers);
      } else {
        const el = document.getElementById('eurostat-mix');
        if (el) el.innerHTML = '<span class="dim">EN ATTENTE DU CACHE EUROSTAT…</span>';
      }
    } catch (e) {
      console.error('[QUANT] Energy erreur:', e);
    }
  },

  _renderEsiGauge(data) {
    const el = document.getElementById('esi-gauge');
    if (!el) return;
    const score = data.esi_score || 0;
    const color = data.color || '#64748b';
    const label = data.level_label || data.level || '?';

    el.innerHTML = `
      <div style="text-align:center">
        <div style="font-size:48px;font-weight:700;color:${color};line-height:1">${score.toFixed(1)}</div>
        <div style="font-size:14px;color:${color};margin-top:4px;font-weight:600">${label.toUpperCase()}</div>
        <div class="dim" style="font-size:10px;margin-top:2px">moyenne G7+Russie</div>
      </div>
      <div style="flex:1;max-width:300px">
        <div style="display:flex;justify-content:space-between;font-size:9px;margin-bottom:3px" class="dim">
          <span>SÉCURISÉ</span><span>STABLE</span><span>EXPOSÉ</span><span>VULNÉRABLE</span><span>CRITIQUE</span>
        </div>
        <div style="height:16px;border-radius:8px;background:linear-gradient(90deg,#22c55e 0%,#4aa3ff 20%,#eab308 40%,#f97316 60%,#ef4444 80%,#991b1b 100%);position:relative;overflow:visible">
          <div style="position:absolute;top:-2px;left:${Math.min(score,100)}%;transform:translateX(-50%);width:4px;height:20px;background:#fff;border-radius:2px;box-shadow:0 0 6px ${color}"></div>
        </div>
      </div>`;
  },

  _renderEsiComponents(components) {
    const el = document.getElementById('esi-components');
    if (!el || !components) { if (el) el.innerHTML = '<span class="dim">—</span>'; return; }

    const LABELS = {
      import_dependency: 'Dépendance imports',
      fossil_concentration: 'Concentration fossile',
      diversification: 'Diversification (HHI)',
      carbon_intensity: 'Intensité carbone',
      energy_intensity: 'Intensité énergie/PIB',
      renewable_trajectory: 'Trajectoire renouvelable',
    };

    let html = '';
    for (const [key, comp] of Object.entries(components)) {
      const score = comp.score || 0;
      const color = score >= 70 ? '#ef4444' : score >= 40 ? '#eab308' : '#22c55e';
      html += `<div style="margin-bottom:8px">
        <div style="display:flex;justify-content:space-between;font-size:10px">
          <span>${comp.label || LABELS[key] || key}</span>
          <span style="color:${color};font-weight:600">${score.toFixed(0)}</span>
        </div>
        <div style="height:6px;background:rgba(255,255,255,.06);border-radius:3px;margin-top:2px">
          <div style="width:${score}%;height:100%;background:${color};border-radius:3px;transition:width .6s"></div>
        </div>
      </div>`;
    }
    el.innerHTML = html;
  },

  _renderEsiCountries(countries) {
    const el = document.getElementById('esi-countries');
    if (!el || !countries) { if (el) el.innerHTML = '<span class="dim">—</span>'; return; }

    const FLAGS = {FR:'🇫🇷',US:'🇺🇸',JP:'🇯🇵',DE:'🇩🇪',GB:'🇬🇧',IT:'🇮🇹',CA:'🇨🇦',RU:'🇷🇺'};
    const sorted = Object.entries(countries).sort((a, b) => b[1].score - a[1].score);

    let html = '<table style="width:100%;font-size:10px;border-collapse:collapse">';
    html += '<tr class="dim"><th style="text-align:left;padding:3px">Pays</th><th>ESI</th><th>Niveau</th><th>Fossile%</th><th>Import%</th></tr>';
    for (const [iso, data] of sorted) {
      const color = data.color || '#64748b';
      const fossil = data.components?.fossil_concentration?.raw;
      const imp = data.components?.import_dependency?.raw;
      html += `<tr style="border-top:1px solid rgba(255,255,255,.05)">
        <td style="padding:3px">${FLAGS[iso]||''} ${data.country||iso}</td>
        <td style="text-align:center;color:${color};font-weight:700">${data.score?.toFixed(1)||'—'}</td>
        <td style="text-align:center;color:${color}">${data.level_label||data.level||'—'}</td>
        <td style="text-align:center">${fossil!=null ? fossil.toFixed(1)+'%' : '—'}</td>
        <td style="text-align:center">${imp!=null ? imp.toFixed(1) : '—'}</td>
      </tr>`;
    }
    html += '</table>';
    el.innerHTML = html;
  },

  _renderEsiMix(countries) {
    const el = document.getElementById('esi-mix');
    if (!el || !countries) { if (el) el.innerHTML = '<span class="dim">—</span>'; return; }

    const COLORS = {
      nuclear: '#8b5cf6', coal: '#6b7280', gas: '#f97316', oil: '#78716c',
      hydro: '#3b82f6', solar: '#eab308', wind: '#06b6d4', biofuel: '#22c55e',
      other_renewable: '#a3e635',
    };
    const LABELS = {
      nuclear: 'Nucléaire', coal: 'Charbon', gas: 'Gaz', oil: 'Pétrole',
      hydro: 'Hydro', solar: 'Solaire', wind: 'Éolien', biofuel: 'Bio',
      other_renewable: 'Autre ENR',
    };

    const FLAGS = {FR:'🇫🇷',US:'🇺🇸',JP:'🇯🇵',DE:'🇩🇪',GB:'🇬🇧',IT:'🇮🇹',CA:'🇨🇦',RU:'🇷🇺'};
    const order = ['FR','US','DE','JP','GB','IT','CA','RU'];

    let html = '<div style="display:flex;flex-wrap:wrap;gap:8px">';
    for (const iso of order) {
      const data = countries[iso];
      if (!data) continue;
      const comp = data.components || {};

      // Reconstituer le mix depuis les shares
      const sources = {};
      for (const src of ['nuclear','coal','gas','oil','hydro','solar','wind']) {
        const key = src + '_share_elec';
        const val = data[key] || (data.components?.[key]) || 0;
        // Chercher dans le profil original
        if (val > 0) sources[src] = val;
      }

      // Si pas de shares individuelles, fallback fossil/renewables/nuclear
      const fossil = data.fossil_share_energy || data.fossil_share_elec || data.components?.fossil_concentration?.raw || 0;
      const nuclear = data.nuclear_share_elec || 0;
      const renew = data.renewables_share_energy || data.renewables_share_elec || 0;
      const hasSources = Object.keys(sources).length > 0;

      let barHtml = '';
      if (hasSources) {
        for (const [src, pct] of Object.entries(sources)) {
          if (pct > 1) {
            barHtml += `<div style="width:${pct}%;background:${COLORS[src]||'#666'};height:100%" title="${LABELS[src]||src}: ${pct.toFixed(1)}%"></div>`;
          }
        }
      } else if (fossil || nuclear || renew) {
        if (nuclear > 0) barHtml += `<div style="width:${nuclear}%;background:${COLORS.nuclear};height:100%" title="Nucléaire: ${nuclear.toFixed(1)}%"></div>`;
        if (fossil > 0) barHtml += `<div style="width:${fossil}%;background:${COLORS.coal};height:100%" title="Fossile: ${fossil.toFixed(1)}%"></div>`;
        if (renew > 0) barHtml += `<div style="width:${renew}%;background:${COLORS.solar};height:100%" title="Renouvelable: ${renew.toFixed(1)}%"></div>`;
      }

      html += `<div style="flex:1;min-width:140px;max-width:200px">
        <div style="font-size:10px;margin-bottom:3px">${FLAGS[iso]||''} ${iso}</div>
        <div style="height:10px;border-radius:5px;overflow:hidden;display:flex;background:rgba(255,255,255,.06)">${barHtml}</div>
      </div>`;
    }
    html += '</div>';

    // Legende
    html += '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px;font-size:9px" class="dim">';
    for (const [src, color] of Object.entries(COLORS)) {
      html += `<span><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${color};margin-right:3px"></span>${LABELS[src]||src}</span>`;
    }
    html += '</div>';

    el.innerHTML = html;
  },

  _renderEsiSignals(signals) {
    const el = document.getElementById('esi-signals');
    if (!el) return;
    if (!signals || !signals.length) { el.innerHTML = '<span class="dim">Aucun signal</span>'; return; }

    const SEV_COLORS = {high: '#ef4444', medium: '#eab308', low: '#64748b'};
    let html = '';
    for (const sig of signals.slice(0, 12)) {
      const c = SEV_COLORS[sig.severity] || '#64748b';
      html += `<div style="padding:4px 0;border-bottom:1px solid rgba(255,255,255,.05);font-size:10px">
        <span style="color:${c};font-weight:600">${sig.country||''}</span>
        <span style="margin-left:4px">${sig.label||sig.type}</span>
        <span class="dim" style="margin-left:4px">${this._esc(sig.detail||'')}</span>
      </div>`;
    }
    el.innerHTML = html;
  },

  _renderEsiHistory(history) {
    const canvas = document.getElementById('esi-history-chart');
    if (!canvas || !history.length) return;

    if (this._esiHistChart) this._esiHistChart.destroy();

    const labels = history.map(h => h.date?.slice(5) || '');
    const COUNTRY_COLORS = {
      FR: '#3b82f6', US: '#ef4444', JP: '#f97316', DE: '#eab308',
      GB: '#8b5cf6', IT: '#22c55e', CA: '#06b6d4', RU: '#f43f5e',
    };

    const datasets = [];
    const countries = Object.keys(history[0]?.scores || {});
    for (const iso of countries) {
      datasets.push({
        label: iso,
        data: history.map(h => h.scores?.[iso] ?? null),
        borderColor: COUNTRY_COLORS[iso] || '#64748b',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.3,
        fill: false,
      });
    }

    this._esiHistChart = new Chart(canvas, {
      type: 'line',
      data: {labels, datasets},
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {position:'bottom', labels:{color:'#94a3b8',font:{size:9},boxWidth:12}},
          tooltip: {mode:'index',intersect:false,callbacks:{
            label: ctx => `${ctx.dataset.label}: ${ctx.parsed.y?.toFixed(1) ?? '—'}`,
          }},
        },
        scales: {
          y: {min:0, max:100, grid:{color:'rgba(255,255,255,.04)'}, ticks:{color:'#64748b',font:{size:9}}},
          x: {grid:{display:false}, ticks:{color:'#64748b',font:{size:8},maxRotation:0}},
        },
      },
    });
  },

  // ══════════════════════════════════════════════════════════════════════
  // ODRE — FRANCE TEMPS REEL
  // ══════════════════════════════════════════════════════════════════════

  _renderOdreConsumption(data) {
    const el = document.getElementById('odre-consumption');
    if (!el) return;
    const conso = data.current_consumption_mw;
    const prod = data.current_production_mw;
    if (!conso) { el.innerHTML = '<span class="dim">Pas de donnees</span>'; return; }

    const gw = (conso / 1000).toFixed(1);
    const prodGw = prod ? (prod / 1000).toFixed(1) : '—';
    // Couleur selon charge (France: 30-70 GW typique)
    const pct = Math.min(100, Math.max(0, ((conso - 20000) / 60000) * 100));
    const color = pct < 40 ? '#22c55e' : pct < 70 ? '#eab308' : '#ef4444';

    el.innerHTML = `
      <div style="text-align:center">
        <div style="font-size:32px;font-weight:700;color:${color}">${gw} <span style="font-size:14px;color:var(--dim)">GW</span></div>
        <div style="margin:8px 0;height:8px;background:rgba(255,255,255,.06);border-radius:4px;overflow:hidden">
          <div style="width:${pct}%;height:100%;background:${color};border-radius:4px;transition:width .5s"></div>
        </div>
        <div style="font-size:9px;color:var(--dim)">Production: ${prodGw} GW</div>
        <div style="font-size:8px;color:var(--dim);margin-top:2px">${data.updated_at ? new Date(data.updated_at).toLocaleString('fr-FR') : ''}</div>
      </div>`;
  },

  _renderOdreMix(mix) {
    const el = document.getElementById('odre-mix');
    if (!el || !mix) { if (el) el.innerHTML = '<span class="dim">—</span>'; return; }

    const colors = mix.colors || {
      nucleaire:'#8b5cf6', eolien:'#06b6d4', solaire:'#eab308', hydraulique:'#3b82f6',
      gaz:'#f97316', charbon:'#6b7280', bioenergies:'#22c55e', fioul:'#ef4444'
    };
    const sources = ['nucleaire','eolien','solaire','hydraulique','gaz','charbon','bioenergies','fioul'];
    const active = sources.filter(s => (mix[s] || 0) > 0.5);

    // Barre horizontale empilee
    let barHtml = '<div style="display:flex;height:24px;border-radius:4px;overflow:hidden;margin-bottom:8px">';
    for (const src of active) {
      const pct = mix[src] || 0;
      barHtml += `<div style="width:${pct}%;background:${colors[src]};min-width:${pct > 3 ? 0 : 2}px" title="${src}: ${pct}%"></div>`;
    }
    barHtml += '</div>';

    // Legende
    let legendHtml = '<div style="display:flex;flex-wrap:wrap;gap:6px 12px;font-size:9px">';
    for (const src of active) {
      legendHtml += `<span><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${colors[src]};margin-right:3px"></span>${src} ${mix[src]}%</span>`;
    }
    legendHtml += '</div>';

    // CO2
    const co2 = mix.taux_co2 != null ? `<div style="margin-top:6px;font-size:9px;color:var(--dim)">CO2: ${mix.taux_co2} gCO2/kWh</div>` : '';

    el.innerHTML = barHtml + legendHtml + co2;
  },

  _renderOdreCarbonChart(trend) {
    const canvas = document.getElementById('odre-carbon-chart');
    if (!canvas || !trend || !trend.length) return;

    if (this._odreCarbonChart) this._odreCarbonChart.destroy();

    const labels = trend.map(t => t.date.slice(5)); // MM-DD
    const avgData = trend.map(t => t.avg_co2);
    const minData = trend.map(t => t.min_co2);
    const maxData = trend.map(t => t.max_co2);

    this._odreCarbonChart = new Chart(canvas, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Moy CO2',
            data: avgData,
            borderColor: '#22c55e',
            backgroundColor: 'rgba(34,197,94,.15)',
            fill: true,
            tension: 0.3,
            pointRadius: 2,
          },
          {
            label: 'Max CO2',
            data: maxData,
            borderColor: 'rgba(239,68,68,.5)',
            borderDash: [4,4],
            pointRadius: 0,
            fill: false,
          },
          {
            label: 'Min CO2',
            data: minData,
            borderColor: 'rgba(59,130,246,.5)',
            borderDash: [4,4],
            pointRadius: 0,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {position:'bottom', labels:{color:'#94a3b8',font:{size:9},boxWidth:12}},
          tooltip: {mode:'index', intersect:false},
        },
        scales: {
          y: {
            min: 0,
            grid: {color:'rgba(255,255,255,.04)'},
            ticks: {color:'#64748b', font:{size:9}, callback: v => v + ' g'},
          },
          x: {grid:{display:false}, ticks:{color:'#64748b',font:{size:8}}},
        },
      },
    });
  },

  _renderOdreBalance(balance) {
    const el = document.getElementById('odre-balance');
    if (!el || !balance) { if (el) el.innerHTML = '<span class="dim">—</span>'; return; }

    const net = balance.net_balance_mw;
    const isExporter = balance.is_net_exporter;
    const arrow = isExporter ? '&#9650;' : '&#9660;';
    const color = isExporter ? '#22c55e' : '#ef4444';
    const label = isExporter ? 'EXPORTATEUR NET' : 'IMPORTATEUR NET';
    const gw = (Math.abs(net) / 1000).toFixed(2);

    el.innerHTML = `
      <div style="text-align:center">
        <div style="font-size:28px;color:${color}">${arrow}</div>
        <div style="font-size:22px;font-weight:700;color:${color}">${gw} <span style="font-size:12px">GW</span></div>
        <div style="font-size:9px;color:var(--dim);margin-top:4px">${label}</div>
      </div>`;
  },

  _renderOdreForecast(forecast) {
    const el = document.getElementById('odre-forecast');
    if (!el || !forecast) { if (el) el.innerHTML = '<span class="dim">—</span>'; return; }

    const mape = forecast.mape_pct;
    const bias = forecast.bias_mw;
    const samples = forecast.sample_count;
    const color = mape < 3 ? '#22c55e' : mape < 5 ? '#eab308' : '#ef4444';
    const biasGw = (bias / 1000).toFixed(2);
    const biasSign = bias >= 0 ? '+' : '';

    el.innerHTML = `
      <div style="text-align:center">
        <div style="font-size:22px;font-weight:700;color:${color}">${mape}%</div>
        <div style="font-size:9px;color:var(--dim);margin-top:2px">MAPE (erreur moyenne)</div>
        <div style="font-size:10px;color:var(--dim);margin-top:6px">Biais: ${biasSign}${biasGw} GW</div>
        <div style="font-size:8px;color:var(--dim)">sur ${samples} mesures</div>
      </div>`;
  },

  // ── Eurostat UE Balance ──────────────────────────────────────────

  _eurostatBalanceChart: null,

  _renderEurostatMix(mix) {
    const el = document.getElementById('eurostat-mix');
    if (!el || !mix) { if (el) el.innerHTML = '<span class="dim">—</span>'; return; }

    const colors = {
      nuclear: '#8b5cf6', renewables: '#22c55e', natural_gas: '#f97316',
      oil: '#ef4444', coal: '#6b7280',
    };
    const labels = {
      nuclear: 'Nucléaire', renewables: 'Renouvelables', natural_gas: 'Gaz',
      oil: 'Pétrole', coal: 'Charbon',
    };

    const sources = ['nuclear', 'renewables', 'natural_gas', 'oil', 'coal'];
    const total = mix.total_gwh ? (mix.total_gwh / 1000).toFixed(0) : '?';

    let barHtml = '<div style="display:flex;height:22px;border-radius:4px;overflow:hidden;margin-bottom:8px">';
    for (const s of sources) {
      const pct = mix[s] || 0;
      if (pct > 0) barHtml += `<div style="width:${pct}%;background:${colors[s]}" title="${labels[s]} ${pct}%"></div>`;
    }
    barHtml += '</div>';

    let legendHtml = '<div style="display:flex;flex-wrap:wrap;gap:6px;font-size:9px">';
    for (const s of sources) {
      const pct = mix[s] || 0;
      if (pct > 0) legendHtml += `<span style="color:${colors[s]}">■</span>${labels[s]} ${pct}% `;
    }
    legendHtml += '</div>';

    el.innerHTML = `${barHtml}${legendHtml}
      <div style="font-size:9px;color:var(--dim);margin-top:6px">Production totale: ${total} TWh (${mix.year || '?'})</div>`;
  },

  _renderEurostatProducers(producers) {
    const el = document.getElementById('eurostat-producers');
    if (!el || !producers || !producers.length) { if (el) el.innerHTML = '<span class="dim">—</span>'; return; }

    let html = '<table style="width:100%;font-size:9px;border-collapse:collapse">';
    html += '<tr style="color:var(--dim)"><td>Pays</td><td style="text-align:right">Prod.</td><td style="text-align:right">Conso.</td><td style="text-align:right">Solde</td></tr>';

    for (const p of producers.slice(0, 10)) {
      const balColor = p.net_balance_gwh >= 0 ? '#22c55e' : '#ef4444';
      const balSign = p.net_balance_gwh >= 0 ? '+' : '';
      const prod = (p.production_gwh / 1000).toFixed(0);
      const conso = (p.consumption_gwh / 1000).toFixed(0);
      const bal = (p.net_balance_gwh / 1000).toFixed(0);

      html += `<tr style="border-top:1px solid rgba(255,255,255,.05)">
        <td>${p.geo}</td>
        <td style="text-align:right">${prod}</td>
        <td style="text-align:right">${conso}</td>
        <td style="text-align:right;color:${balColor}">${balSign}${bal}</td>
      </tr>`;
    }
    html += '</table>';
    html += '<div style="font-size:8px;color:var(--dim);margin-top:4px">Valeurs en TWh</div>';
    el.innerHTML = html;
  },

  _renderEurostatBalanceChart(producers) {
    const canvas = document.getElementById('eurostat-balance-chart');
    if (!canvas || !producers || !producers.length) return;

    if (this._eurostatBalanceChart) { this._eurostatBalanceChart.destroy(); this._eurostatBalanceChart = null; }

    const top = producers.slice(0, 12);
    const labels = top.map(p => p.geo);
    const prodData = top.map(p => (p.production_gwh / 1000).toFixed(0));
    const consoData = top.map(p => (p.consumption_gwh / 1000).toFixed(0));

    this._eurostatBalanceChart = new Chart(canvas, {
      type: 'bar',
      data: {
        labels,
        datasets: [
          { label: 'Production', data: prodData, backgroundColor: 'rgba(59,130,246,.7)', borderRadius: 2 },
          { label: 'Consommation', data: consoData, backgroundColor: 'rgba(239,68,68,.5)', borderRadius: 2 },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { labels: { color: '#94a3b8', font: { size: 9 } } } },
        scales: {
          x: { ticks: { color: '#94a3b8', font: { size: 8 } }, grid: { display: false } },
          y: { ticks: { color: '#64748b', font: { size: 8 }, callback: v => v + ' TWh' }, grid: { color: 'rgba(255,255,255,.04)' } },
        },
      },
    });
  },

  // ══════════════════════════════════════════════════════════════════════
  // GAME THEORY TAB (Von Neumann + Dempster-Shafer)
  // ══════════════════════════════════════════════════════════════════════

  // Scenario config: actor codes for alliances/coupling per scenario
  _GT_SCENARIOS: {
    ormuz:   { row: 'IR', col: 'US', label: 'Ormuz' },
    red_sea: { row: 'IR', col: 'US', label: 'Mer Rouge' },
    taiwan:  { row: 'CN', col: 'US', label: 'Taiwan' },
    kashmir: { row: 'PK', col: 'IN', label: 'Cachemire' },
    china_triple_leverage: { row: 'CN', col: 'US', label: 'Chine (triple levier)' },
  },
  _gtScenario: 'ormuz',

  switchScenario(sid) {
    this._gtScenario = sid;
    document.querySelectorAll('#gt-scenario-selector [data-scenario]').forEach(b => {
      b.classList.toggle('active', b.dataset.scenario === sid);
    });
    const cfg = this._GT_SCENARIOS[sid] || this._GT_SCENARIOS.ormuz;
    const titleEl = document.getElementById('gt-title');
    if (titleEl) titleEl.textContent = 'EQUILIBRE DE NASH -- ' + cfg.label.toUpperCase();
    this.refreshGameTheory();
  },

  // ── Conflits armés UCDP (addendum 89) : un onglet par conflit, belligérants et engagements d'alliance ──
  _gtConflicts: null,
  _gtConflictId: null,

  async loadGTConflicts() {
    const body = document.getElementById('gt-conflict-body');
    if (!body) return;
    let data = null;
    try {
      data = await fetch(this.GT_API + '/conflicts').then(r => r.json());
    } catch (e) {
      data = null;
    }
    if (!data || !data.success) {
      body.innerHTML = '<div class="mono dim" style="font-size:12px">Non disponible : '
        + this._esc((data && data.error) || 'service injoignable') + '</div>';
      return;
    }
    this._gtConflicts = data;
    const list = data.conflicts || [];
    if (!list.some(c => c.id === this._gtConflictId)) this._gtConflictId = list.length ? list[0].id : null;
    this.renderGTConflictMeta(data);
    this.renderGTConflictTabs();
    this.renderGTConflict();
    this.renderGTExternalWars(data.external_wars || []);
  },

  _gtConflictName(c) {
    return c.name_fr || c.location_fr || c.name || c.location || ('conflit ' + c.id);
  },

  renderGTConflictMeta(data) {
    const el = document.getElementById('gt-conflicts-meta');
    if (!el) return;
    const src = data.sources || {};
    const part = (label, s) => s && s.status === 'ok'
      ? `${label} ${this._esc(s.version)}${s.year ? ' (' + s.year + ')' : ''}`
      : `<span style="color:#ef4444">${label} : ${this._esc((s && s.error) || 'absent')}</span>`;
    const missing = (src.candidate && src.candidate.missing_months) || [];
    let html = part('ACD', src.acd) + ' · ' + part('événements', src.candidate);
    if (missing.length) html += ` · <span style="color:#eab308">mois manquants : ${this._esc(missing.join(', '))}</span>`;
    html += ` · ${(data.conflicts || []).length} onglets / ${data.eligible} conflits au-dessus du seuil`;
    if (data.dropped) html += ` (plafond ${data.cap})`;
    html += ` · calculé le ${this._esc((data.computed_at || '').slice(0, 16).replace('T', ' '))} UTC`;
    el.innerHTML = html;
  },

  renderGTConflictTabs() {
    const el = document.getElementById('gt-conflict-tabs');
    if (!el) return;
    el.innerHTML = (this._gtConflicts.conflicts || []).map(c => {
      const deaths = c.candidate ? c.candidate.deaths : null;
      const war = c.intensity === 'guerre' || (deaths !== null && deaths >= 1000);
      return `<button class="ql-subtab${c.id === this._gtConflictId ? ' active' : ''}" style="font-size:12px;padding:4px 10px"
        onclick="QuantLab.switchGTConflict('${this._esc(c.id)}')" title="UCDP ${this._esc(c.id)}">
        <span style="color:${war ? '#ef4444' : '#eab308'}">●</span> ${this._esc(this._gtConflictName(c))}</button>`;
    }).join('');
  },

  switchGTConflict(id) {
    this._gtConflictId = id;
    this.renderGTConflictTabs();
    this.renderGTConflict();
  },

  _gtNature: { defense_mutuelle: 'défense mutuelle', force_commune: 'force commune', cooperation: 'coopération, sans clause' },

  _gtParty(p, external) {
    const name = p.label || p.name;
    const cc = p.country ? `<span style="color:var(--dim)" title="${this._esc(p.name)}"> ${this._esc(p.country)}</span>` : '';
    const role = p.role === 'secondaire'
      ? '<span style="color:var(--dim)" title="troupes engagées en soutien d\'un camp (UCDP)">secondaire</span>'
      : 'principale';
    let ext = '';
    if (external) {
      const share = external.share_outside !== null && external.share_outside !== undefined
        ? ' ' + Math.round(external.share_outside * 100) + ' %' : '';
      ext = `<span style="background:rgba(239,68,68,.15);color:#f87171;border-radius:3px;padding:0 4px;margin-left:4px"
        title="${this._esc(external.basis)} · ${this._esc(external.source)} · ${this._esc(external.period)}">hors de son territoire${share}</span>`;
    }
    const engagements = (p.engagements || []).map(e => {
      const invoked = (e.invoked || []).length ? 'invoqué : ' + e.invoked.join(' ; ') : 'non déclenché';
      const tip = [e.condition, e.status, invoked, e.source].filter(Boolean).join(' — ');
      return `<span style="display:inline-block;border:1px solid rgba(139,92,246,.35);border-radius:3px;padding:0 4px;margin:1px 2px 1px 0"
        title="${this._esc(tip)}">${this._esc(e.bloc)} · ${this._esc(this._gtNature[e.nature] || e.nature)}${e.clause ? ' · ' + this._esc(e.clause) : ''}${e.status ? ' ⚠' : ''}</span>`;
    }).join('') || (p.state && p.country ? '<span style="color:var(--dim)">aucun engagement versé</span>' : '');
    return `<tr><td style="padding:3px 6px">${this._esc(name)}${cc}${ext}</td><td style="padding:3px 6px">${role}</td>
      <td style="padding:3px 6px">${engagements}</td></tr>`;
  },

  renderGTConflict() {
    const body = document.getElementById('gt-conflict-body');
    const c = (this._gtConflicts.conflicts || []).find(x => x.id === this._gtConflictId);
    if (!c) {
      body.innerHTML = '<div class="mono dim" style="font-size:12px">Aucun conflit au-dessus du seuil.</div>';
      return;
    }
    const wars = {};
    (this._gtConflicts.external_wars || []).filter(w => w.conflict === c.id).forEach(w => { wars[w.country] = w; });
    const facts = [];
    if (c.acd) facts.push(`${this._esc(c.type || 'type non codé')} · ${this._esc(c.intensity || 'intensité non codée')} en ${c.acd.year} (ACD ${this._esc(c.acd.version)})`);
    else facts.push('conflit de l\'année, absent de la dernière ACD : type et intensité non encore codés');
    const k = c.candidate;
    if (k) {
      const months = k.months.length ? `${k.months[0]} → ${k.months[k.months.length - 1]}` : '';
      let deaths = `${k.deaths.toLocaleString('fr-FR')} morts (estimation « best »)`;
      if (k.deaths_missing) deaths += `, ${k.deaths_missing} événements sans estimation`;
      facts.push(`${months} : ${deaths}, ${k.events} événements dont ${k.unchecked} à vérifier selon l'UCDP (v${this._esc(k.version)})`);
      const where = Object.entries(k.country_events || {}).map(([cc, n]) => `${this._esc(cc)} ${n}`).join(' · ');
      if (where) facts.push('événements par pays : ' + where);
    } else {
      facts.push('aucun événement de l\'année dans les données UCDP');
    }
    const side = (label, parties) => `<div style="flex:1;min-width:280px">
      <div style="color:var(--dim);margin-bottom:4px">${label}</div>
      <table style="width:100%;border-collapse:collapse;font-size:12px">
        <tr style="color:var(--dim);text-align:left"><th style="padding:2px 6px">Partie</th><th style="padding:2px 6px">Rôle</th><th style="padding:2px 6px">Engagements d'alliance</th></tr>
        ${parties.map(p => this._gtParty(p, p.country ? wars[p.country] : null)).join('')}
      </table></div>`;
    body.className = 'mono';
    body.innerHTML = `<div style="margin-bottom:8px;line-height:1.6">
        <div style="font-size:12px;color:var(--text)">${this._esc(this._gtConflictName(c))}${c.location_fr && c.name_fr ? ' <span style="color:var(--dim)">· lieu : ' + this._esc(c.location_fr) + '</span>' : ''}</div>
        ${facts.map(f => `<div style="color:var(--dim)">${f}</div>`).join('')}
      </div>
      <div style="display:flex;gap:16px;flex-wrap:wrap">
        ${side('CAMP A', c.side_a || [])}${side('CAMP B', c.side_b || [])}
      </div>`;
  },

  renderGTExternalWars(wars) {
    const el = document.getElementById('gt-external-wars-body');
    if (!el) return;
    if (!wars.length) { el.innerHTML = '<span class="dim">Aucun établi.</span>'; return; }
    const group = role => {
      const byCountry = {};
      wars.filter(w => w.role === role).forEach(w => { (byCountry[w.country] = byCountry[w.country] || []).push(w); });
      const fr = ([cc, ws]) => ws[0].country_fr || cc;
      return Object.entries(byCountry).sort((x, y) => fr(x).localeCompare(fr(y), 'fr')).map(([cc, ws]) => `<div><span style="color:var(--text)">${this._esc(ws[0].country_fr || cc)}</span> —
        ${ws.map(w => `<span title="${this._esc(w.name)} · ${this._esc(w.basis)} · ${this._esc(w.source)} · ${this._esc(w.period)}">${this._esc(w.name_fr || w.name)}${w.share_outside !== null ? ' (' + Math.round(w.share_outside * 100) + ' %)' : ''}</span>`).join(' · ')}</div>`).join('');
    };
    el.innerHTML = `<div style="color:var(--dim);margin-bottom:4px">Partie principale</div>${group('principale') || '—'}
      <div style="color:var(--dim);margin:8px 0 4px">Partie secondaire (troupes en soutien d'un camp)</div>${group('secondaire') || '—'}`;
  },

  async refreshGameTheory() {
    if (!this._gtConflicts) this.loadGTConflicts();
    const sid = this._gtScenario || 'ormuz';
    const cfg = this._GT_SCENARIOS[sid] || this._GT_SCENARIOS.ormuz;
    try {
      const [gt, alliances, coupling, conditionals] = await Promise.all([
        fetch(this.GT_API + '?scenario=' + sid).then(r => r.json()).catch(() => null),
        fetch(this.GT_API + '/alliances?row=' + cfg.row + '&col=' + cfg.col).then(r => r.json()).catch(() => null),
        fetch(this.GT_API + '/coupling?a=' + cfg.row + '&b=' + cfg.col).then(r => r.json()).catch(() => null),
        fetch(this.GT_API + '/conditionals').then(r => r.json()).catch(() => null),
      ]);

      if (!this._sbReady) this.initSandbox();
      this.setGTExportLinks(sid);
      if (gt && gt.success) {
        this._gtLast = gt;
        this.renderGTNash(gt);
        this.renderGTDelta(gt);
        this.renderGTDS(gt);
        this.renderGTProjections(gt);
        this.renderGTMatrix(gt);
        this.renderGTAlpha();
        this.renderGTProvenance(gt);
        // Update scenario risk badge
        const badge = document.getElementById('gt-scenario-risk');
        if (badge) {
          const riskColors = { low: '#22c55e', moderate: '#eab308', elevated: '#f97316', high: '#ef4444', critical: '#dc2626' };
          badge.innerHTML = `<span style="color:${riskColors[gt.overall_risk]||'#94a3b8'};font-weight:bold">${this._esc((gt.overall_risk||'').toUpperCase())}</span>`;
        }
      } else {
        document.getElementById('gt-nash').innerHTML = '<div class="mono dim" style="font-size:12px">Game Theory en attente du cache...</div>';
      }

      if (alliances && alliances.success) {
        this.renderGTAlliances(alliances);
        this.renderGTCoalition(alliances);
      }

      if (coupling && coupling.success) {
        this.renderGTCoupling(coupling);
      }

      if (conditionals && conditionals.success) {
        this.renderGTConditionals(conditionals.rules || []);
      }

    } catch (e) {
      console.error('[QUANT] Game Theory erreur:', e);
    }
  },

  renderGTNash(data) {
    const el = document.getElementById('gt-nash');
    const riskColors = { low: '#22c55e', moderate: '#eab308', elevated: '#f97316', high: '#ef4444', critical: '#dc2626' };
    // Aucun niveau inventé : un risque absent ou indéterminé s'affiche comme tel (jamais « low »)
    const risk = data.overall_risk && data.overall_risk !== 'undetermined' ? data.overall_risk : 'indéterminé';
    const riskColor = riskColors[risk] || '#94a3b8';

    const stratLabels = {
      status_quo: 'STATU QUO', harassment: 'HARCELEMENT', partial_closure: 'FERMETURE PARTIELLE',
      full_closure: 'FERMETURE TOTALE', patrol: 'PATROUILLE', escort_increase: 'ESCORTE+',
      show_of_force: 'SHOW OF FORCE', preemptive_strike: 'FRAPPE PREVENTIVE',
      reinforced_escort: 'ESCORTE RENFORCEE', targeted_strikes: 'FRAPPES CIBLEES',
      major_operation: 'OPERATION MAJEURE', passive_patrol: 'PATROUILLE PASSIVE',
      selective_fire: 'TIR SELECTIF', systematic_attack: 'ATTAQUE SYSTEMATIQUE',
      total_blockade: 'BLOCUS TOTAL', grey_zone: 'ZONE GRISE', invasion: 'INVASION',
      partial_blockade: 'BLOCUS PARTIEL', routine_presence: 'PRESENCE ROUTINE',
      pacific_reinforcement: 'RENFORCEMENT PACIFIQUE', direct_intervention: 'INTERVENTION DIRECTE',
      diplomacy: 'DIPLOMATIE', infiltration: 'INFILTRATION', limited_strikes: 'FRAPPES LIMITEES',
      nuclear_escalation: 'ESCALADE NUCLEAIRE', restraint: 'RETENUE',
      proportional_response: 'RIPOSTE PROPORTIONNEE', surgical_strikes: 'FRAPPES CHIRURGICALES',
      full_mobilization: 'MOBILISATION TOTALE',
    };

    // Generic: find row and col actors from equilibrium_strategies
    const eqStrats = data.equilibrium_strategies || {};
    const actors = Object.keys(eqStrats);
    const rowActor = data.row_actor || actors[0] || 'A';
    const colActor = data.col_actor || actors[1] || 'B';
    const rowStrategies = eqStrats[rowActor] || {};
    const colStrategies = eqStrats[colActor] || {};

    const makeBars = (strategies, color) => {
      let bars = '';
      for (const [s, p] of Object.entries(strategies)) {
        if (p > 0.01) {
          const w = Math.max(4, p * 100);
          bars += `<div style="display:flex;align-items:center;gap:6px;margin:2px 0">
            <div style="width:${w}%;height:14px;background:rgba(${color},${0.3 + p * 0.7});border-radius:2px"></div>
            <span style="font-size:11px;white-space:nowrap">${this._esc(stratLabels[s] || s)} ${(p*100).toFixed(0)}%</span>
          </div>`;
        }
      }
      return bars || '<div class="mono dim" style="font-size:11px">--</div>';
    };

    const num = (v, d = 1) => (typeof v === 'number' ? v.toFixed(d) : '--');
    const robust = Array.isArray(data.robust_interval) ? data.robust_interval : [null, null];
    const noEq = data.equilibrium_error
      ? `<div style="font-size:11px;color:#f97316">Aucun équilibre calculé (${this._esc(data.equilibrium_error)})</div>` : '';

    el.innerHTML = `
      <div style="flex:1;text-align:center">
        <div style="font-size:11px;color:var(--dim);margin-bottom:8px">RISQUE GLOBAL</div>
        <div style="font-size:28px;font-weight:bold;color:${riskColor};text-transform:uppercase">${this._esc(risk)}</div>
        <div style="font-size:12px;color:var(--dim);margin-top:4px">Valeur (Nash, ${this._esc(String(rowActor))}) : ${num(data.game_value)}</div>
        <div style="font-size:11px;color:var(--dim)" title="Minimax robuste sur la composante à somme nulle (A − B)/2 : n'encadre pas la valeur de Nash">Robuste (A−B)/2 : [${num(robust[0])}, ${num(robust[1])}]</div>
        ${noEq}
      </div>
      <div style="flex:1.5">
        <div style="font-size:12px;color:#ef4444;margin-bottom:4px;font-weight:bold">${this._esc(String(rowActor).toUpperCase())}</div>
        ${makeBars(rowStrategies, '239,68,68')}
      </div>
      <div style="flex:1.5">
        <div style="font-size:12px;color:#3b82f6;margin-bottom:4px;font-weight:bold">${this._esc(String(colActor).toUpperCase())}</div>
        ${makeBars(colStrategies, '59,130,246')}
      </div>
    `;
  },

  renderGTDelta(data) {
    const el = document.getElementById('gt-delta');
    const deltas = data.delta_signals || {};
    const deltaColor = d => d > 0.5 ? '#ef4444' : d > 0.3 ? '#f97316' : d > 0.15 ? '#eab308' : '#22c55e';
    const deltaLabel = d => d > 0.5 ? 'DEVIATION FORTE' : d > 0.3 ? 'DEVIATION' : d > 0.15 ? 'ECART MODERE' : 'CONFORME';

    const observedInfo = data.observed_behavior || {};
    const cal = ((data.qre || {}).calibration) || {};
    let html = '';
    if (typeof cal.lambda === 'number') {
      html += `<div class="gt-help" style="color:var(--text)">Prédiction : équilibre à réponse quantale (QRE).
        Indice de rationalité λ = <b>${cal.lambda.toFixed(2)}</b> (0 : hasard pur ; très grand : Nash).
        ${cal.calibrated ? 'Calibré sur le comportement de référence.' : `<span style="color:#f97316">Non calibré : ${this._esc(cal.reason || '')}. Aucune déviation publiée.</span>`}</div>`;
    }
    for (const [actor, delta] of Object.entries(deltas)) {
      if ((observedInfo[actor] || {}).delta_status === 'uncalibrated') {
        const iv = (observedInfo[actor] || {}).delta_interval;
        html += `<div style="margin-bottom:10px">
          <div style="font-size:12px;color:var(--dim)">${this._esc(actor)} vs QRE</div>
          <div style="font-size:12px;color:#94a3b8;margin-top:4px">NON CALIBRÉ${Array.isArray(iv) ? ` (écart indicatif ${iv[0].toFixed(2)} – ${iv[1].toFixed(2)})` : ''}</div>
        </div>`;
        continue;
      }
      if (typeof delta !== 'number') {
        // Comportement non observé : aucun Delta (avant le 12/12/2026, une distribution écrite en dur en tenait lieu)
        const missing = ((observedInfo[actor] || {}).missing || []).map(m => this._esc(m)).join(', ');
        html += `<div style="margin-bottom:10px">
          <div style="font-size:12px;color:var(--dim)">${this._esc(actor)} vs QRE</div>
          <div style="font-size:12px;color:#94a3b8;margin-top:4px">NON OBSERVÉ</div>
          ${missing ? `<div style="font-size:10px;color:var(--dim)">Entrées absentes : ${missing}</div>` : ''}
        </div>`;
        continue;
      }
      // Intervalle [Δmin ; Δmax] quand une entrée manque (moindre engagement) : déviation certaine si Δmin > 0,3,
      // conforme seulement si Δmax < 0,15, indéterminé sinon. Le Delta publié est Δmin.
      const iv = (data.delta_intervals || {})[actor];
      if (Array.isArray(iv) && iv[1] - iv[0] > 1e-4) {
        const [lo, hi] = iv;
        const lab = lo > 0.5 ? 'DEVIATION FORTE CERTAINE' : lo > 0.3 ? 'DEVIATION CERTAINE' : hi < 0.15 ? 'CONFORME' : 'INDÉTERMINÉ';
        const col = lo > 0.3 ? deltaColor(lo) : hi < 0.15 ? '#22c55e' : '#94a3b8';
        const missing = ((observedInfo[actor] || {}).missing || []).map(m => this._esc(m)).join(', ');
        html += `<div style="margin-bottom:10px">
          <div style="font-size:12px;color:var(--dim)">${this._esc(actor)} vs QRE</div>
          <div style="display:flex;align-items:center;gap:8px;margin-top:4px">
            <div style="flex:1;height:8px;background:rgba(255,255,255,.06);border-radius:4px;position:relative" aria-label="Delta entre ${lo.toFixed(2)} et ${hi.toFixed(2)}">
              <div style="position:absolute;left:${Math.min(100, lo * 100)}%;width:${Math.max(1, Math.min(100, (hi - lo) * 100))}%;height:100%;background:${col};border-radius:4px"></div>
            </div>
            <span style="font-size:12px;font-weight:bold;color:${col}">${lo.toFixed(2)} – ${hi.toFixed(2)}</span>
          </div>
          <div style="font-size:10px;color:${col};margin-top:2px">${lab}</div>
          ${missing ? `<div style="font-size:10px;color:var(--dim)">Entrées manquantes (domaine parcouru) : ${missing}</div>` : ''}
        </div>`;
        continue;
      }
      const d = delta;
      html += `<div style="margin-bottom:10px">
        <div style="font-size:12px;color:var(--dim)">${this._esc(actor)} vs QRE</div>
        <div style="display:flex;align-items:center;gap:8px;margin-top:4px">
          <div style="flex:1;height:8px;background:rgba(255,255,255,.06);border-radius:4px;overflow:hidden">
            <div style="width:${Math.min(100,d*100)}%;height:100%;background:${deltaColor(d)};border-radius:4px"></div>
          </div>
          <span style="font-size:11px;font-weight:bold;color:${deltaColor(d)}">${d.toFixed(2)}</span>
        </div>
        <div style="font-size:10px;color:${deltaColor(d)};margin-top:2px">${deltaLabel(d)}</div>
      </div>`;
    }
    html += `<div style="font-size:10px;color:var(--dim);margin-top:4px;border-top:1px solid rgba(255,255,255,.05);padding-top:6px">
      Delta = écart (√JSD) entre le comportement observé et la prédiction QRE. Déviation forte et certaine = action surprise possible.
    </div>`;
    el.innerHTML = html;
  },

  renderGTDS(data) {
    const el = document.getElementById('gt-ds');
    // Valeurs publiées par le moteur DS ; un champ absent est un résumé incomplet, pas une mesure nulle
    const bel = typeof data.escalation_belief === 'number' ? data.escalation_belief : NaN;
    const pl = typeof data.escalation_plausibility === 'number' ? data.escalation_plausibility : NaN;
    const ign = typeof data.ds_ignorance === 'number' ? data.ds_ignorance : NaN;
    const conf = typeof data.ds_confidence === 'number' ? data.ds_confidence : NaN;
    const f2 = v => (Number.isFinite(v) ? v.toFixed(2) : '--');

    const confColor = conf > 0.6 ? '#22c55e' : conf > 0.3 ? '#eab308' : '#ef4444';

    el.innerHTML = `
      <div style="margin-bottom:8px">
        <div style="font-size:12px;color:var(--dim)">Hypothese: ESCALADE</div>
      </div>
      <div style="display:flex;gap:12px;margin-bottom:8px">
        <div style="flex:1;text-align:center">
          <div style="font-size:10px;color:var(--dim)">Bel</div>
          <div style="font-size:16px;font-weight:bold;color:#3b82f6">${f2(bel)}</div>
          <div style="font-size:10px;color:var(--dim)">garanti</div>
        </div>
        <div style="flex:1;text-align:center">
          <div style="font-size:10px;color:var(--dim)">Pl</div>
          <div style="font-size:16px;font-weight:bold;color:#f97316">${f2(pl)}</div>
          <div style="font-size:10px;color:var(--dim)">plausible</div>
        </div>
        <div style="flex:1;text-align:center">
          <div style="font-size:10px;color:var(--dim)">Ign</div>
          <div style="font-size:16px;font-weight:bold;color:#94a3b8">${f2(ign)}</div>
          <div style="font-size:10px;color:var(--dim)">incertitude</div>
        </div>
      </div>
      <div style="border-top:1px solid rgba(255,255,255,.05);padding-top:6px">
        <div style="font-size:11px;color:var(--dim)">Intervalle [Bel, Pl] = zone d'ignorance</div>
        <div style="height:12px;background:rgba(255,255,255,.06);border-radius:6px;margin:4px 0;position:relative;overflow:hidden">
          <div style="position:absolute;left:${bel*100}%;width:${(pl-bel)*100}%;height:100%;background:rgba(139,92,246,.4);border-radius:6px"></div>
        </div>
        <div style="display:flex;justify-content:space-between">
          <span style="font-size:10px;color:var(--dim)">0</span>
          <span style="font-size:11px;color:${confColor};font-weight:bold">Confiance: ${f2(conf)}</span>
          <span style="font-size:10px;color:var(--dim)">1</span>
        </div>
      </div>
      ${this._gtCoverageHtml(data)}
    `;
  },

  // S3b : part des sources de preuve observées, sources absentes et entrées sans source dans le système
  _GT_SOURCE_LABELS: {
    ais_transit: 'transit AIS', rss_intel: 'presse', commodity_markets: 'marchés', lsi_composite: 'LSI',
    conflict_intel: 'conflits', state_measures: "mesures d'État", military_osint: 'incidents armés',
    media_dissonance: 'Facteur Z', shipping_rates: 'fret conteneurs', semiconductor_markets: 'semi-conducteurs',
    diplomatic_signals: 'diplomatie', nuclear_posture: 'posture nucléaire', market_divergence: 'divergence de marché',
    mineral_concentration: 'concentration des minerais', taiwan_coupling: 'couplage Taïwan', energy_hint: 'énergie',
  },

  _gtCoverageHtml(data) {
    const cov = data.data_coverage;
    if (typeof cov !== 'number') return '';
    const color = cov >= 0.75 ? '#22c55e' : cov >= 0.5 ? '#eab308' : '#ef4444';
    const label = id => this._esc(this._GT_SOURCE_LABELS[id] || id);
    const missing = (data.missing_sources || []).map(label);
    const unmeasured = Object.values(data.unmeasured_inputs || {}).map(v => this._esc(v));
    return `<div style="border-top:1px solid rgba(255,255,255,.05);margin-top:6px;padding-top:6px;font-size:11px">
        <span style="color:${color};font-weight:bold">Sources observées : ${Math.round(cov * 100)} %</span>
        ${missing.length ? `<div style="color:var(--dim);margin-top:2px">Absentes (aucune preuve, ignorance accrue) : ${missing.join(', ')}</div>` : ''}
        ${unmeasured.length ? `<div style="color:var(--dim);margin-top:2px">Sans source dans le système : ${unmeasured.join(' ; ')}</div>` : ''}
      </div>`;
  },

  // ── Lot 2 de l'audit du module : matrice, sensibilité à alpha, provenance, export ──

  _gtNum(v, d = 2) {
    return typeof v === 'number' && Number.isFinite(v) ? (Math.round(v * 10 ** d) / 10 ** d).toString() : '--';
  },

  _gtLabel(s) { return this._esc(String(s).replace(/_/g, ' ')); },

  setGTExportLinks(sid) {
    for (const fmt of ['json', 'csv', 'latex']) {
      const a = document.getElementById('gt-export-' + fmt);
      if (a) {
        a.href = `${this.GT_API}/export?scenario=${encodeURIComponent(sid)}&format=${fmt}`;
        a.title = `Exporter le dernier résultat publié (${fmt.toUpperCase()}), avec son en-tête de reproductibilité`;
      }
    }
  },

  // Table de gains : chaque case « gain ligne ; gain colonne », fond selon le gain du joueur en ligne,
  // gras sur le support d'un équilibre, ★ sur l'équilibre principal. Le sens ne repose pas sur la couleur seule.
  _gtPayoffTable(game, opts = {}) {
    const rows = game.row_strategies || [], cols = game.col_strategies || [];
    const A = game.payoff_row || [], B = game.payoff_col || [];
    const support = new Set(), primary = new Set();
    (game.equilibria || []).forEach((eq, k) => {
      eq.row.forEach((p, i) => eq.col.forEach((q, j) => {
        if (p > 1e-6 && q > 1e-6) {
          support.add(i + ',' + j);
          if (k === (opts.primary ?? 0)) primary.add(i + ',' + j);
        }
      }));
    });
    const flat = A.flat().filter(v => typeof v === 'number');
    const lo = Math.min(...flat), hi = Math.max(...flat);
    const shade = v => {
      if (!(hi > lo)) return 'transparent';
      const t = (v - lo) / (hi - lo);          // 0 = pire gain du joueur en ligne, 1 = meilleur
      return t >= 0.5 ? `rgba(34,197,94,${(t - 0.5) * 0.7})` : `rgba(239,68,68,${(0.5 - t) * 0.7})`;
    };
    const br = (m, i, j) => (m && m[i] && m[i][j]) ? '<span title="meilleure réponse">*</span>' : '';
    // Légende au-dessus de la table (une <caption> prend la largeur de la table et s'écrase sur une petite matrice)
    let html = `<div class="gt-help">${this._esc(opts.caption || '')}</div><table class="gt-table" aria-label="${this._esc(opts.caption || 'Matrice de gains')}"><thead><tr><th scope="col">${this._esc(game.row_actor || 'ligne')} \\ ${this._esc(game.col_actor || 'colonne')}</th>`;
    cols.forEach(c => { html += `<th scope="col">${this._gtLabel(c)}</th>`; });
    html += '</tr></thead><tbody>';
    rows.forEach((r, i) => {
      html += `<tr><th scope="row">${this._gtLabel(r)}</th>`;
      cols.forEach((c, j) => {
        const key = i + ',' + j, inSupp = support.has(key);
        const cell = `${br(opts.brRow, i, j)}${this._gtNum(A[i][j])} ; ${this._gtNum(B[i][j])}${br(opts.brCol, i, j)}`;
        const label = `${r} contre ${c} : ${this._gtNum(A[i][j])} pour ${game.row_actor || 'ligne'}, ${this._gtNum(B[i][j])} pour ${game.col_actor || 'colonne'}${inSupp ? ', support d\'un équilibre' : ''}`;
        html += `<td style="background:${shade(A[i][j])};${inSupp ? 'font-weight:bold;outline:2px solid #b388ff;outline-offset:-2px' : ''}" aria-label="${this._esc(label)}">${primary.has(key) ? '★ ' : ''}${cell}</td>`;
      });
      html += '</tr>';
    });
    return html + '</tbody></table>';
  },

  renderGTMatrix(data) {
    const el = document.getElementById('gt-matrix');
    if (!el) return;
    const game = data.game;
    if (!game || !game.payoff_row) {
      el.innerHTML = '<div class="gt-help">Matrices non publiées pour ce résultat (calculé avant leur publication) : elles apparaîtront au prochain calcul.</div>';
      return;
    }
    const eqs = game.equilibria || [];
    let html = this._gtPayoffTable(game, { caption: `Fond : gain de ${game.row_actor} (rouge = faible, vert = élevé). ★ : équilibre principal (plus forte somme des gains).` });
    html += `<div class="gt-help">${eqs.length} équilibre(s) de Nash trouvé(s)${data.equilibrium_error ? ' — erreur du solveur : ' + this._esc(data.equilibrium_error) : ''}. Les gains incluent les modificateurs dont la condition est mesurée.</div>`;
    const mods = list => (list || []).map(m => this._gtLabel(m)).join(', ');
    if ((game.modifiers_active || []).length || (game.modifiers_unknown || []).length) {
      html += `<div class="gt-help">Modificateurs appliqués : ${mods(game.modifiers_active) || 'aucun'}.<br>
        Modificateurs inconnus (entrée absente : jeu ponctuel inchangé, intervalles du minimax robuste élargis) : ${mods(game.modifiers_unknown) || 'aucun'}.</div>`;
    }
    if (eqs.length > 1) {
      html += '<table class="gt-table"><caption>Tous les équilibres trouvés (stratégies mixtes)</caption><thead><tr><th scope="col">n</th><th scope="col">' + this._esc(game.row_actor) + '</th><th scope="col">' + this._esc(game.col_actor) + '</th></tr></thead><tbody>';
      eqs.forEach((eq, k) => {
        const fmt = (p, names) => p.map((x, i) => x > 1e-6 ? `${this._gtLabel(names[i])} ${Math.round(x * 100)} %` : '').filter(Boolean).join(', ');
        html += `<tr><td>${k + 1}${k === 0 ? ' ★' : ''}</td><td>${fmt(eq.row, game.row_strategies)}</td><td>${fmt(eq.col, game.col_strategies)}</td></tr>`;
      });
      html += '</tbody></table>';
    }
    el.innerHTML = html;
  },

  renderGTAlpha() {
    const el = document.getElementById('gt-alpha-result');
    const slider = document.getElementById('gt-alpha');
    const out = document.getElementById('gt-alpha-out');
    if (!el || !slider) return;
    const alpha = Number(slider.value);
    if (out) out.textContent = alpha.toFixed(1);
    const game = (this._gtLast || {}).game;
    const grid = game && game.robust_by_alpha;
    if (!grid || !grid.length) { el.innerHTML = '<div class="gt-help">Sensibilité non publiée pour ce résultat.</div>'; return; }
    const item = grid.reduce((a, b) => Math.abs(b.alpha - alpha) < Math.abs(a.alpha - alpha) ? b : a);
    const vals = grid.map(g => g.value).filter(v => typeof v === 'number');
    if (!vals.length) { el.innerHTML = '<div class="gt-help">Le solveur n\'a rendu aucune valeur.</div>'; return; }
    const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
    const W = 260, H = 70, x = a => 8 + a * (W - 16), y = v => H - 8 - (v - lo) / span * (H - 16);
    const pts = grid.filter(g => typeof g.value === 'number').map(g => `${x(g.alpha)},${y(g.value)}`).join(' ');
    const bars = (p, names) => (p || []).map((v, i) => v > 1e-4 ? `${this._gtLabel(names[i])} ${Math.round(v * 100)} %` : '').filter(Boolean).join(', ') || '--';
    el.innerHTML = `
      <svg width="${W}" height="${H}" role="img" aria-label="Valeur du minimax robuste selon alpha, de ${this._gtNum(lo, 1)} à ${this._gtNum(hi, 1)}">
        <polyline points="${pts}" fill="none" stroke="#b388ff" stroke-width="2"/>
        ${typeof item.value === 'number' ? `<circle cx="${x(item.alpha)}" cy="${y(item.value)}" r="4" fill="#fff"/>` : ''}
      </svg>
      <div>Valeur robuste à α = ${item.alpha.toFixed(1)} : <b>${this._gtNum(item.value)}</b> <span class="gt-help">(de ${this._gtNum(lo)} à ${this._gtNum(hi)})</span></div>
      <div class="gt-help">${this._esc(game.row_actor)} : ${bars(item.strategy_row, game.row_strategies)}<br>${this._esc(game.col_actor)} : ${bars(item.strategy_col, game.col_strategies)}</div>`;
  },

  renderGTProvenance(data) {
    const el = document.getElementById('gt-provenance');
    if (!el) return;
    const prov = data.input_provenance || {};
    const names = Object.keys(prov).sort();
    const status = { measured: 'mesurée', carried: 'reportée', absent: 'absente', unknown: 'sans source' };
    const color = { measured: '#22c55e', carried: '#eab308', absent: '#ef4444', unknown: '#94a3b8' };
    const age = s => typeof s === 'number' ? (s < 3600 ? Math.round(s / 60) + ' min' : (s / 3600).toFixed(1) + ' h') : '--';
    let html = '';
    const obs = data.observed_behavior || {};
    if (Object.keys(obs).length) {
      html += '<div style="margin-bottom:6px">';
      for (const [actor, info] of Object.entries(obs)) {
        const word = { estimated: 'estimé', partial: 'estimé en partie (entrées manquantes parcourues sur leur domaine)' }[info.status] || 'non observé';
        html += `<div><b>${this._esc(actor)}</b> : comportement ${word}${info.status !== 'estimated' && (info.missing || []).length ? ' (manque : ' + info.missing.map(m => this._esc(m)).join(', ') + ')' : ''}</div>`;
      }
      html += '</div>';
    }
    if (!names.length) {
      el.innerHTML = html + '<div class="gt-help">Aucune entrée publiée pour ce résultat.</div>';
      return;
    }
    html += '<table class="gt-table"><caption>Statut de chaque entrée au calcul</caption><thead><tr><th scope="col">Entrée</th><th scope="col">Statut</th><th scope="col">Âge</th></tr></thead><tbody>';
    for (const n of names) {
      const p = prov[n] || {};
      html += `<tr><th scope="row" title="${this._esc(p.source || '')}">${this._esc(n)}</th><td style="color:${color[p.status] || '#94a3b8'}">${this._esc(status[p.status] || p.status || '--')}</td><td>${age(p.age_s)}</td></tr>`;
    }
    el.innerHTML = html + '</tbody></table>';
  },

  // ── Lot 3 : bac à sable ──

  async initSandbox() {
    this._sbReady = true;
    const sel = document.getElementById('gt-sb-preset');
    if (!sel) return;
    try {
      const data = await fetch(this.GT_API + '/sandbox/presets').then(r => r.json());
      this._sbPresets = data.presets || [];
      this._sbMax = data.max_strategies || 6;
    } catch (e) { this._sbPresets = []; }
    sel.innerHTML = '<option value="">Saisie libre</option>' +
      this._sbPresets.map(p => `<option value="${this._esc(p.id)}">${this._esc(p.label)}</option>`).join('');
    if (this._sbPresets.length) { sel.value = this._sbPresets[0].id; this.loadSandboxPreset(); }
    else this.resizeSandbox();
  },

  loadSandboxPreset() {
    const id = document.getElementById('gt-sb-preset').value;
    const p = (this._sbPresets || []).find(x => x.id === id);
    const lesson = document.getElementById('gt-sb-lesson');
    if (!p) { if (lesson) lesson.textContent = 'Saisissez les stratégies et les gains (ligne ; colonne), puis « Résoudre ».'; this.resizeSandbox(); return; }
    document.getElementById('gt-sb-rows').value = p.row_strategies.length;
    document.getElementById('gt-sb-cols').value = p.col_strategies.length;
    this._sbBuildGrid(p.row_strategies, p.col_strategies, p.payoff_row, p.payoff_col);
    if (lesson) lesson.innerHTML = `${this._esc(p.lesson)}<br><i>Source : ${this._esc(p.reference)}</i>`;
    document.getElementById('gt-sb-result').innerHTML = '';
  },

  resizeSandbox() {
    const clamp = v => Math.max(2, Math.min(this._sbMax || 6, Number(v) || 2));
    const m = clamp(document.getElementById('gt-sb-rows').value), n = clamp(document.getElementById('gt-sb-cols').value);
    const cur = this._sbRead(true);
    const rows = Array.from({ length: m }, (_, i) => (cur.row_strategies || [])[i] || 'L' + (i + 1));
    const cols = Array.from({ length: n }, (_, j) => (cur.col_strategies || [])[j] || 'C' + (j + 1));
    const get = (M, i, j) => (M && M[i] && typeof M[i][j] === 'number') ? M[i][j] : 0;
    this._sbBuildGrid(rows, cols,
      rows.map((_, i) => cols.map((_, j) => get(cur.payoff_row, i, j))),
      rows.map((_, i) => cols.map((_, j) => get(cur.payoff_col, i, j))));
  },

  _sbBuildGrid(rows, cols, A, B) {
    const inp = (id, v, w, label) => `<input id="${id}" class="gt-input" value="${this._esc(v)}" style="width:${w}px" aria-label="${this._esc(label)}">`;
    let html = '<table class="gt-table"><caption>Gains : joueur en ligne ; joueur en colonne</caption><thead><tr><th scope="col">Ligne \\ Colonne</th>';
    cols.forEach((c, j) => { html += `<th scope="col">${inp('gt-sb-c' + j, c, 90, 'Stratégie de colonne ' + (j + 1))}</th>`; });
    html += '</tr></thead><tbody>';
    rows.forEach((r, i) => {
      html += `<tr><th scope="row">${inp('gt-sb-r' + i, r, 90, 'Stratégie de ligne ' + (i + 1))}</th>`;
      cols.forEach((_, j) => {
        html += `<td>${inp(`gt-sb-a${i}_${j}`, A[i][j], 46, `Gain du joueur en ligne, ligne ${i + 1}, colonne ${j + 1}`)} ; ${inp(`gt-sb-b${i}_${j}`, B[i][j], 46, `Gain du joueur en colonne, ligne ${i + 1}, colonne ${j + 1}`)}</td>`;
      });
      html += '</tr>';
    });
    document.getElementById('gt-sb-grid').innerHTML = html + '</tbody></table>';
    this._sbDims = [rows.length, cols.length];
  },

  _sbRead(lenient = false) {
    const [m, n] = this._sbDims || [0, 0];
    const val = id => (document.getElementById(id) || {}).value;
    const num = id => { const v = Number(String(val(id) ?? '').replace(',', '.')); return Number.isFinite(v) ? v : (lenient ? 0 : NaN); };
    return {
      row_strategies: Array.from({ length: m }, (_, i) => val('gt-sb-r' + i)),
      col_strategies: Array.from({ length: n }, (_, j) => val('gt-sb-c' + j)),
      payoff_row: Array.from({ length: m }, (_, i) => Array.from({ length: n }, (_, j) => num(`gt-sb-a${i}_${j}`))),
      payoff_col: Array.from({ length: m }, (_, i) => Array.from({ length: n }, (_, j) => num(`gt-sb-b${i}_${j}`))),
    };
  },

  async solveSandbox() {
    const out = document.getElementById('gt-sb-result');
    const game = this._sbRead();
    if ([...game.payoff_row.flat(), ...game.payoff_col.flat()].some(v => Number.isNaN(v))) {
      out.innerHTML = '<div style="color:#f97316">Chaque gain doit être un nombre.</div>';
      return;
    }
    out.textContent = 'Calcul…';
    let r;
    try {
      r = await fetch(this.GT_API + '/sandbox', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(game) }).then(x => x.json());
    } catch (e) { r = { success: false, error: 'Serveur injoignable' }; }
    if (!r.success) { out.innerHTML = `<div style="color:#f97316">${this._esc(r.error || 'Erreur')}</div>`; return; }
    const g = { row_actor: 'ligne', col_actor: 'colonne', row_strategies: r.row_strategies, col_strategies: r.col_strategies,
                payoff_row: r.payoff_row, payoff_col: r.payoff_col, equilibria: r.equilibria };
    const names = (p, s) => p.map((x, i) => x > 1e-6 ? `${this._gtLabel(s[i])} ${Math.round(x * 1000) / 10} %` : '').filter(Boolean).join(', ');
    let html = this._gtPayoffTable(g, { primary: r.primary_equilibrium ?? 0, brRow: r.best_response_row, brCol: r.best_response_col,
      caption: '* à gauche : meilleure réponse du joueur en ligne ; * à droite : du joueur en colonne. Deux * : équilibre pur. ★ : équilibre principal.' });
    html += '<table class="gt-table"><caption>Équilibres de Nash trouvés</caption><thead><tr><th scope="col">n</th><th scope="col">Type</th><th scope="col">Ligne</th><th scope="col">Colonne</th><th scope="col">Gains</th></tr></thead><tbody>';
    r.equilibria.forEach((e, k) => {
      html += `<tr><td>${k + 1}${k === r.primary_equilibrium ? ' ★' : ''}</td><td>${e.pure ? 'pur' : 'mixte'}</td><td>${names(e.row, r.row_strategies)}</td><td>${names(e.col, r.col_strategies)}</td><td>${this._gtNum(e.payoff_row)} ; ${this._gtNum(e.payoff_col)}</td></tr>`;
    });
    html += '</tbody></table>';
    const pareto = [];
    r.pareto_optimal.forEach((row, i) => row.forEach((p, j) => { if (p) pareto.push(`(${this._gtLabel(r.row_strategies[i])}, ${this._gtLabel(r.col_strategies[j])})`); }));
    const steps = r.dominance_steps.map(st => st.player === 'row'
      ? `ligne « ${this._gtLabel(r.row_strategies[st.removed])} » dominée par « ${this._gtLabel(r.row_strategies[st.dominated_by])} »`
      : `colonne « ${this._gtLabel(r.col_strategies[st.removed])} » dominée par « ${this._gtLabel(r.col_strategies[st.dominated_by])} »`);
    html += `<div class="gt-help" style="color:var(--text)">
      <div>Issues Pareto-optimales : ${pareto.join(', ') || '--'}</div>
      <div>Élimination itérée des stratégies strictement dominées : ${steps.join(' ; ') || 'aucune'}</div>
      <div>Niveaux de sécurité (maxmin, stratégies mixtes) : ligne ${this._gtNum(r.security_level_row)}, colonne ${this._gtNum(r.security_level_col)}</div>
      ${r.zero_sum ? `<div>Jeu à somme nulle : valeur de von Neumann ${this._gtNum(r.minimax_value)}</div>` : '<div>Jeu à somme non nulle : pas de valeur minimax unique.</div>'}
    </div>`;
    out.innerHTML = html;
  },

  renderGTProjections(data) {
    const el = document.getElementById('gt-projections');
    const projections = data.projections || [];
    if (!projections.length) { el.innerHTML = '<div class="mono dim">Pas de projections</div>'; return; }

    const riskIcons = { low: '&#9679;', moderate: '&#9679;', elevated: '&#9679;', high: '&#9679;', info: '&#8505;' };
    const riskColors = { low: '#22c55e', moderate: '#eab308', elevated: '#f97316', high: '#ef4444', info: '#3b82f6' };

    let html = '';
    for (const p of projections) {
      const color = riskColors[p.risk_level] || '#94a3b8';
      html += `<div style="display:flex;gap:10px;padding:6px 0;border-bottom:1px solid rgba(255,255,255,.03)">
        <div style="min-width:90px">
          <span style="color:${color};font-size:12px">${riskIcons[p.risk_level] || ''}</span>
          <span style="font-size:11px;font-weight:bold;color:${color}">${this._esc(p.signal)}</span>
          <div style="font-size:10px;color:var(--dim)">${this._esc(p.horizon)}</div>
        </div>
        <div style="font-size:11px;color:var(--text);line-height:1.4">${this._esc(p.interpretation)}</div>
      </div>`;
    }
    el.innerHTML = html;
  },

  renderGTAlliances(data) {
    const el = document.getElementById('gt-alliances');
    const rowActor = data.row_actor || 'A';
    const colActor = data.col_actor || 'B';
    const rowAllies = data.row_allies || data.iran_allies || [];
    const colAllies = data.col_allies || data.us_allies || [];

    const FLAG = c => `<img src="/static/images/flags/${encodeURIComponent(String(c).toLowerCase())}.png" style="width:16px;height:12px;border-radius:1px;vertical-align:middle" onerror="this.style.display='none'" alt="${this._esc(c)}">`;

    const renderList = (allies, color) => {
      return allies.map(a => {
        const w = a.weight;
        const barW = Math.max(8, w * 100);
        return `<div style="display:flex;align-items:center;gap:4px;margin:1px 0">
          ${FLAG(a.actor)}
          <span style="font-size:11px;min-width:20px">${this._esc(a.actor)}</span>
          <div style="width:${barW}px;height:6px;background:${color};border-radius:3px;opacity:${0.3 + w * 0.7}"></div>
          <span style="font-size:10px;color:var(--dim)">${w.toFixed(2)}</span>
        </div>`;
      }).join('');
    };

    el.innerHTML = `
      <div style="flex:1">
        <div style="font-size:12px;color:#ef4444;font-weight:bold;margin-bottom:6px">${this._esc(rowActor)} (${rowAllies.length} allies)</div>
        ${renderList(rowAllies, '#ef4444')}
      </div>
      <div style="width:1px;background:rgba(255,255,255,.06)"></div>
      <div style="flex:1">
        <div style="font-size:12px;color:#3b82f6;font-weight:bold;margin-bottom:6px">${this._esc(colActor)} (${colAllies.length} allies)</div>
        ${renderList(colAllies, '#3b82f6')}
      </div>
    `;
  },

  renderGTCoalition(data) {
    // Coalition publiée à côté du jeu (décision de l'auteur du 07/11/2026) : elle n'entre pas dans les gains
    const el = document.getElementById('gt-coalition');
    const c = data.coalition;
    if (!c) { el.innerHTML = '<span class="dim">Non disponible</span>'; return; }
    const rowActor = this._esc(data.row_actor || 'A');
    const colActor = this._esc(data.col_actor || 'B');
    const nature = { defense_mutuelle: 'défense mutuelle', force_commune: 'force commune', cooperation: 'coopération' };
    const engagements = (actor) => ((c.engagements || {})[actor] || []).map(e =>
      `<span title="${this._esc([e.condition, e.status].filter(Boolean).join(' — '))}">${this._esc(e.bloc)} · ${this._esc(nature[e.nature] || e.nature)}${e.status ? ' ⚠' : ''}</span>`
    ).join('<br>') || '<span class="dim">aucun engagement versé</span>';
    const side = (label, actor, strength, nuclear, color) => `
      <div style="flex:1">
        <div style="color:${color};font-weight:bold">${label}</div>
        <div style="color:var(--dim)">soutiens : <span style="color:${color};font-weight:bold">${(strength || 0).toFixed(1)}</span></div>
        ${nuclear ? '<div style="color:#f97316">&#9762; appui nucléaire</div>' : ''}
        <div style="margin-top:4px">${engagements(actor)}</div>
      </div>`;
    el.innerHTML = `
      <div style="display:flex;gap:8px;font-size:11px">
        ${side(rowActor, data.row_actor, c.actor_a_coalition_strength, c.actor_a_nuclear_backing, '#ef4444')}
        ${side(colActor, data.col_actor, c.actor_b_coalition_strength, c.actor_b_nuclear_backing, '#3b82f6')}
      </div>
      <div style="margin-top:8px;font-size:10px;color:var(--dim)">Observation : poids d'experts des tiers (doublés pour une
        puissance nucléaire) et engagements d'alliance datés. N'entre pas dans les gains du jeu.</div>
    `;
  },

  renderGTCoupling(data) {
    const el = document.getElementById('gt-coupling');
    const cfg = this._GT_SCENARIOS[this._gtScenario] || {};
    const interp = data.interpretation || '';
    const cost = data.escalation_cost || {};
    if (typeof data.coupling_index !== 'number') {
      // Commerce bilatéral non mesuré : aucun couplage ni modificateur (jamais une constante à sa place)
      el.innerHTML = `
        <div style="text-align:center;margin-bottom:8px">
          <div style="font-size:12px;color:var(--dim)">${this._esc(cfg.row || '?')} - ${this._esc(cfg.col || '?')}</div>
          <div style="font-size:16px;font-weight:bold;color:#94a3b8">NON MESURÉ</div>
        </div>
        <div style="font-size:11px;color:var(--text);line-height:1.4">${this._esc(interp)}</div>`;
      return;
    }
    const ci = data.coupling_index;
    const mod = typeof data.game_modifier === 'number' ? data.game_modifier : 0;
    const level = typeof data.escalation_level === 'number' ? data.escalation_level : '--';

    const ciColor = ci > 0.7 ? '#22c55e' : ci > 0.3 ? '#eab308' : '#ef4444';

    el.innerHTML = `
      <div style="text-align:center;margin-bottom:8px">
        <div style="font-size:12px;color:var(--dim)">${this._esc(cfg.row || '?')} - ${this._esc(cfg.col || '?')}</div>
        <div style="font-size:22px;font-weight:bold;color:${ciColor}">${(ci*100).toFixed(0)}%</div>
        <div style="font-size:11px;color:var(--dim)">Couplage</div>
      </div>
      <div style="font-size:11px;color:var(--text);line-height:1.4;margin-bottom:6px">${this._esc(interp)}</div>
      ${cost.interpretation ? `<div style="font-size:10px;color:var(--dim);border-top:1px solid rgba(255,255,255,.05);padding-top:4px">${this._esc(cost.interpretation)}</div>` : ''}
      <div style="font-size:10px;color:var(--dim);margin-top:4px">
        Modifier: ${mod > 0 ? '+' : ''}${mod.toFixed(1)} | Niveau sanctions: ${level}/7
        ${data.basic_needs_affected ? '<br><span style="color:#ef4444">BESOINS VITAUX AFFECTES</span>' : ''}
      </div>
    `;
  },

  renderGTConditionals(rules) {
    const el = document.getElementById('gt-conditionals');
    if (!rules.length) { el.innerHTML = '<div class="mono dim">Aucune regle</div>'; return; }

    const esc = v => this._esc(v);
    const admin = this._isSuperadmin();
    const prioColors = { 1: '#ef4444', 2: '#f97316', 3: '#eab308', 4: '#22c55e', 5: '#94a3b8' };
    this._gtRules = {};

    let html = '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:8px">';
    for (const r of rules) {
      this._gtRules[r.rule_id] = r;
      const color = prioColors[r.priority] || '#94a3b8';
      const activeStyle = r.is_activated ? 'border:1px solid #ef4444;' : '';
      const keywords = (r.trigger_keywords || []).slice(0, 3).join(', ');
      html += `<div style="background:rgba(255,255,255,.02);border-radius:4px;padding:8px;${activeStyle}">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
          <span style="font-size:11px;font-weight:bold;color:${color}">P${esc(r.priority)} ${esc(r.rule_id)}</span>
          <span style="display:flex;gap:4px;align-items:center">
            ${r.is_activated ? '<span style="font-size:10px;background:#ef4444;color:white;padding:1px 4px;border-radius:2px">ACTIF</span>' : ''}
            ${admin ? `<button type="button" data-gt-edit="${esc(r.rule_id)}" style="background:none;border:none;color:#3b82f6;cursor:pointer;font-size:11px;padding:0 2px" title="Modifier">&#9998;</button>
            <button type="button" data-gt-delete="${esc(r.rule_id)}" style="background:none;border:none;color:#ef4444;cursor:pointer;font-size:11px;padding:0 2px" title="Supprimer">&times;</button>` : ''}
          </span>
        </div>
        <div style="font-size:11px;color:var(--text);margin-bottom:4px">${esc(r.trigger)}</div>
        <div style="font-size:10px;color:var(--dim)">${(r.consequences || []).length} consequences | ${esc(keywords)}...</div>
      </div>`;
    }
    html += '</div>';
    el.innerHTML = html;
    // Délégation : identifiants lus dans data-*, jamais réinjectés dans du code
    el.onclick = (ev) => {
      const edit = ev.target.closest('[data-gt-edit]');
      if (edit) { this.openConditionalModal(this._gtRules[edit.dataset.gtEdit]); return; }
      const del = ev.target.closest('[data-gt-delete]');
      if (del) this.deleteConditional(del.dataset.gtDelete);
    };
  },

  // ── CRUD Conditional Rules ──────────────────────────────────────────

  _editingRuleId: null,

  openConditionalModal(rule) {
    const modal = document.getElementById('gt-conditional-modal');
    const title = document.getElementById('gt-cond-modal-title');
    const idInput = document.getElementById('gt-cond-id');

    if (rule && typeof rule === 'object') {
      this._editingRuleId = rule.rule_id;
      title.textContent = 'MODIFIER : ' + rule.rule_id;
      idInput.value = rule.rule_id;
      idInput.disabled = true;
      document.getElementById('gt-cond-trigger').value = rule.trigger || '';
      document.getElementById('gt-cond-keywords').value = (rule.trigger_keywords || []).join(', ');
      document.getElementById('gt-cond-priority').value = rule.priority || 5;
      document.getElementById('gt-cond-notes').value = rule.notes || '';
      const box = document.getElementById('gt-cond-consequences');
      box.innerHTML = '';
      for (const c of (rule.consequences || [])) this.addConsequenceRow(c);
    } else {
      this._editingRuleId = null;
      title.textContent = 'NOUVELLE RÈGLE CONDITIONNELLE';
      idInput.value = '';
      idInput.disabled = false;
      document.getElementById('gt-cond-trigger').value = '';
      document.getElementById('gt-cond-keywords').value = '';
      document.getElementById('gt-cond-priority').value = '5';
      document.getElementById('gt-cond-notes').value = '';
      document.getElementById('gt-cond-consequences').innerHTML = '';
      this.addConsequenceRow();
    }
    modal.style.display = 'flex';
  },

  closeConditionalModal() {
    document.getElementById('gt-conditional-modal').style.display = 'none';
    this._editingRuleId = null;
  },

  addConsequenceRow(data) {
    const box = document.getElementById('gt-cond-consequences');
    const row = document.createElement('div');
    row.style.cssText = 'display:flex;gap:4px;align-items:center';
    const s = data || {};
    const field = 'background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.1);border-radius:3px;padding:4px;color:var(--text);font-size:12px';
    row.innerHTML = `
      <input type="text" placeholder="SRC" maxlength="3" style="width:40px;${field};text-transform:uppercase" class="cq-src">
      <span style="color:var(--dim);font-size:12px">&rarr;</span>
      <input type="text" placeholder="TGT" maxlength="3" style="width:40px;${field};text-transform:uppercase" class="cq-tgt">
      <input type="number" step="0.01" min="-1" max="1" style="width:60px;${field}" class="cq-wd" title="weight_delta [-1,+1]">
      <input type="text" placeholder="Description" maxlength="200" style="flex:1;${field}" class="cq-desc">
      <button type="button" style="background:none;border:none;color:#ef4444;cursor:pointer;font-size:14px;padding:0 2px">&times;</button>
    `;
    // Valeurs affectées par propriété : jamais interprétées comme du HTML
    row.querySelector('.cq-src').value = s.source || '';
    row.querySelector('.cq-tgt').value = s.target || '';
    row.querySelector('.cq-wd').value = s.weight_delta || 0;
    row.querySelector('.cq-desc').value = s.description || '';
    row.querySelector('button').onclick = () => row.remove();
    box.appendChild(row);
  },

  async saveConditional() {
    const ruleId = document.getElementById('gt-cond-id').value.trim();
    const trigger = document.getElementById('gt-cond-trigger').value.trim();
    const keywords = document.getElementById('gt-cond-keywords').value.split(',').map(k => k.trim()).filter(Boolean);
    const priority = parseInt(document.getElementById('gt-cond-priority').value) || 5;
    const notes = document.getElementById('gt-cond-notes').value.trim();

    if (!ruleId || !trigger) { alert('ID et Déclencheur requis'); return; }

    const consequences = [];
    for (const row of document.getElementById('gt-cond-consequences').children) {
      const src = row.querySelector('.cq-src')?.value.trim().toUpperCase();
      const tgt = row.querySelector('.cq-tgt')?.value.trim().toUpperCase();
      const wd = parseFloat(row.querySelector('.cq-wd')?.value) || 0;
      const desc = row.querySelector('.cq-desc')?.value.trim();
      if (src && tgt) consequences.push({ source: src, target: tgt, weight_delta: wd, description: desc || '' });
    }
    if (!consequences.length) { alert('Au moins une conséquence requise'); return; }

    const body = { rule_id: ruleId, trigger, trigger_keywords: keywords, consequences, priority, notes };

    try {
      const isEdit = !!this._editingRuleId;
      const url = isEdit ? this.GT_API + '/conditionals/' + encodeURIComponent(this._editingRuleId) : this.GT_API + '/conditionals';
      const resp = await fetch(url, { method: isEdit ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const result = await resp.json();
      if (result.success) {
        this.closeConditionalModal();
        this.refreshGameTheory();
      } else {
        alert('Erreur: ' + (result.error || 'inconnue'));
      }
    } catch (e) {
      alert('Erreur réseau: ' + e.message);
    }
  },

  async deleteConditional(ruleId) {
    if (!confirm('Supprimer la règle "' + ruleId + '" ?')) return;
    try {
      const resp = await fetch(this.GT_API + '/conditionals/' + encodeURIComponent(ruleId), { method: 'DELETE' });
      const result = await resp.json();
      if (result.success) this.refreshGameTheory();
      else alert('Erreur: ' + (result.error || 'inconnue'));
    } catch (e) {
      alert('Erreur réseau: ' + e.message);
    }
  },

  // ── Custom Scenarios ────────────────────────────────────────────────

  async loadCustomScenarios() {
    try {
      const resp = await fetch(this.GT_API + '/custom-scenarios');
      const data = await resp.json();
      const container = document.getElementById('gt-custom-scenario-btns');
      if (!container || !data.success) return;
      container.innerHTML = '';
      const admin = this._isSuperadmin();

      for (const s of data.scenarios) {
        this._GT_SCENARIOS[s.scenario_id] = {
          row: s.row_actor.id, col: s.col_actor.id, label: s.label,
        };
        const btn = document.createElement('button');
        btn.className = 'ql-subtab';
        btn.dataset.scenario = s.scenario_id;
        btn.style.cssText = 'font-size:12px;padding:4px 10px;position:relative';
        btn.textContent = s.label.toUpperCase();
        btn.onclick = () => this.switchScenario(s.scenario_id);

        if (admin) {
          const del = document.createElement('span');
          del.textContent = '\u00d7';
          del.title = 'Supprimer';
          del.style.cssText = 'color:#ef4444;margin-left:4px;cursor:pointer;font-weight:bold';
          del.onclick = (e) => { e.stopPropagation(); this.deleteCustomScenario(s.scenario_id); };
          btn.appendChild(del);
        }

        container.appendChild(btn);
      }
    } catch (e) {
      console.warn('[QUANT] Custom scenarios load error:', e);
    }
  },

  openScenarioModal() {
    document.getElementById('gs-id').value = '';
    document.getElementById('gs-label').value = '';
    document.getElementById('gs-a-name').value = '';
    document.getElementById('gs-a-strats').value = '';
    document.getElementById('gs-b-name').value = '';
    document.getElementById('gs-b-strats').value = '';
    document.getElementById('gs-payoff-a').innerHTML = '<span class="mono dim" style="font-size:11px">Entrez les strategies pour generer la grille</span>';
    document.getElementById('gs-payoff-b').innerHTML = '';
    document.getElementById('gt-scenario-modal').style.display = 'flex';
  },

  closeScenarioModal() {
    document.getElementById('gt-scenario-modal').style.display = 'none';
  },

  rebuildPayoffGrid() {
    const rowStrats = document.getElementById('gs-a-strats').value.split(',').map(s => s.trim()).filter(Boolean);
    const colStrats = document.getElementById('gs-b-strats').value.split(',').map(s => s.trim()).filter(Boolean);
    if (rowStrats.length < 2 || colStrats.length < 2) {
      document.getElementById('gs-payoff-a').innerHTML = '<span class="mono dim" style="font-size:11px">Min 2 strategies par acteur</span>';
      document.getElementById('gs-payoff-b').innerHTML = '';
      return;
    }

    const buildGrid = (containerId, prefix) => {
      const el = document.getElementById(containerId);
      let html = '<table style="border-collapse:collapse;width:100%">';
      html += '<tr><td></td>';
      for (const c of colStrats) html += `<td style="font-size:10px;color:var(--dim);padding:2px 4px;text-align:center">${this._esc(c)}</td>`;
      html += '</tr>';
      for (let i = 0; i < rowStrats.length; i++) {
        html += `<tr><td style="font-size:10px;color:var(--dim);padding:2px 4px">${this._esc(rowStrats[i])}</td>`;
        for (let j = 0; j < colStrats.length; j++) {
          html += `<td style="padding:1px"><input type="number" class="${prefix}" data-r="${i}" data-c="${j}" value="0" style="width:100%;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.08);border-radius:2px;padding:3px;color:var(--text);font-size:12px;text-align:center"></td>`;
        }
        html += '</tr>';
      }
      html += '</table>';
      el.innerHTML = html;
    };

    buildGrid('gs-payoff-a', 'pa-cell');
    buildGrid('gs-payoff-b', 'pb-cell');
  },

  _readPayoffGrid(className, nRow, nCol) {
    const matrix = [];
    for (let i = 0; i < nRow; i++) {
      const row = [];
      for (let j = 0; j < nCol; j++) {
        const cell = document.querySelector(`.${className}[data-r="${i}"][data-c="${j}"]`);
        row.push(parseFloat(cell?.value) || 0);
      }
      matrix.push(row);
    }
    return matrix;
  },

  async saveCustomScenario() {
    const sid = document.getElementById('gs-id').value.trim().replace(/\s+/g, '_').toLowerCase();
    const label = document.getElementById('gs-label').value.trim();
    const aName = document.getElementById('gs-a-name').value.trim();
    const bName = document.getElementById('gs-b-name').value.trim();
    const aStrats = document.getElementById('gs-a-strats').value.split(',').map(s => s.trim()).filter(Boolean);
    const bStrats = document.getElementById('gs-b-strats').value.split(',').map(s => s.trim()).filter(Boolean);

    if (!sid || !label || !aName || !bName) { alert('ID, Label et noms des acteurs requis'); return; }
    if (aStrats.length < 2 || bStrats.length < 2) { alert('Min 2 strategies par acteur'); return; }

    const payoff_A = this._readPayoffGrid('pa-cell', aStrats.length, bStrats.length);
    const payoff_B = this._readPayoffGrid('pb-cell', aStrats.length, bStrats.length);

    // Identifiant d'acteur : lettres sans accent (« Égypte » → « egy »), distinct pour les deux acteurs
    const actorId = name => {
      const base = name.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]/g, '');
      return /^[a-z]/.test(base) ? base.substring(0, 3).padEnd(2, 'x') : 'a' + base.substring(0, 2).padEnd(1, 'x');
    };
    const rowId = actorId(aName);
    let colId = actorId(bName);
    if (colId === rowId) colId = colId + '_b';
    const body = {
      scenario_id: sid,
      label: label,
      row_actor: { id: rowId, name: aName, strategies: aStrats },
      col_actor: { id: colId, name: bName, strategies: bStrats },
      payoff_A: payoff_A,
      payoff_B: payoff_B,
    };

    try {
      const resp = await fetch(this.GT_API + '/custom-scenarios', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const result = await resp.json();
      if (result.success) {
        this.closeScenarioModal();
        await this.loadCustomScenarios();
        this.switchScenario(sid);
      } else {
        alert('Erreur: ' + (result.error || 'inconnue'));
      }
    } catch (e) {
      alert('Erreur réseau: ' + e.message);
    }
  },

  // ══════════════════════════════════════════════════════════════════════
  // ICR — INDICE DU COÛT RÉEL
  // ══════════════════════════════════════════════════════════════════════

  async refreshICR() {
    try {
      const [ov, hist, countries, comparison, profiles, effort] = await Promise.all([
        fetch(this.ICR_API + '/overview?country=' + this._icrCountry).then(r => r.json()).catch(() => null),
        fetch(this.ICR_API + '/history?country=' + this._icrCountry).then(r => r.json()).catch(() => null),
        fetch(this.ICR_API + '/countries').then(r => r.json()).catch(() => null),
        fetch(this.ICR_API + '/comparison').then(r => r.json()).catch(() => null),
        fetch(this.ICR_API + '/profiles?country=' + this._icrCountry).then(r => r.json()).catch(() => null),
        fetch(this.ICR_API + '/effort?country=' + this._icrCountry + '&profile=' + this._icrProfile).then(r => r.json()).catch(() => null),
      ]);

      // Country selector buttons
      if (countries && countries.success) {
        const wrap = document.getElementById('icr-country-btns');
        if (wrap) {
          wrap.innerHTML = '';
          Object.entries(countries.countries).forEach(([code, info]) => {
            const btn = document.createElement('button');
            btn.className = 'ql-subtab' + (code === this._icrCountry ? ' active' : '');
            btn.dataset.country = code;
            btn.style.cssText = 'font-size:10px;padding:3px 8px';
            btn.textContent = info.label || code;
            if (info.available && info.level_color) {
              btn.style.borderColor = info.level_color;
            }
            btn.onclick = () => { this._icrCountry = code; this.refreshICR(); };
            wrap.appendChild(btn);
          });
        }
      }

      // P8: Profile selector buttons
      if (profiles && profiles.success) {
        this._renderICRProfileSelector(profiles);
        // Use profile-specific data for gauge/components if available
        const profData = profiles.profiles[this._icrProfile];
        if (profData && profData.icr_index !== undefined) {
          this._renderICRGauge(profData);
          this._renderICRComponents(profData);
          this._renderICRDivergence(profData);
          this._renderICRSignals(profData);
        } else if (ov && ov.icr_index !== undefined) {
          this._renderICRGauge(ov);
          this._renderICRComponents(ov);
          this._renderICRDivergence(ov);
          this._renderICRSignals(ov);
        }
      } else if (ov && ov.icr_index !== undefined) {
        this._renderICRGauge(ov);
        this._renderICRComponents(ov);
        this._renderICRDivergence(ov);
        this._renderICRSignals(ov);
      } else {
        document.getElementById('icr-score').textContent = '--';
        document.getElementById('icr-level').textContent = 'EN ATTENTE';
        document.getElementById('icr-level').style.color = 'var(--dim)';
      }

      // P8: Effort rate bars
      if (effort && effort.success) {
        this._renderICREffortBars(effort);
      } else {
        const ew = document.getElementById('icr-effort-bars');
        if (ew) ew.innerHTML = `<span class="dim">Non disponible${effort && effort.error ? ' — ' + this._esc(effort.error) : ''}</span>`;
        const es = document.getElementById('icr-effort-signals');
        if (es) es.innerHTML = '';
      }

      if (hist && hist.success && hist.history) {
        this._renderICRHistory(hist.history);
      }

      if (comparison && comparison.success) {
        this._renderICRComparison(comparison);
      }
    } catch (e) {
      console.error('[ICR] refresh error:', e);
    }
  },

  _renderICRGauge(d) {
    const score = d.icr_index;
    const el = document.getElementById('icr-score');
    // Aucune composante mesurée : indice absent (le module publiait 100,0 « Stable »)
    el.textContent = score != null ? score.toFixed(1) : '—';
    el.style.color = d.level_color || 'var(--text)';

    const levelEl = document.getElementById('icr-level');
    levelEl.textContent = (d.level_label || d.level || '').toUpperCase();
    levelEl.style.color = d.level_color || 'var(--dim)';

    // Gauge arc: ICR range 90-120 mapped to 0-180 degrees (indice absent : arc vide, aiguille masquée)
    const pct = score != null ? Math.max(0, Math.min(1, (score - 90) / 30)) : 0;
    const arc = document.getElementById('icr-arc');
    if (arc) arc.setAttribute('stroke-dashoffset', (251.3 * (1 - pct)).toFixed(1));
    const needle = document.getElementById('icr-needle');
    if (needle) {
      needle.style.visibility = score != null ? '' : 'hidden';
      needle.setAttribute('transform', `rotate(${-90 + pct * 180}, 100, 95)`);
    }

    // Meta
    const cpiOff = document.getElementById('icr-cpi-official');
    if (cpiOff) cpiOff.textContent = d.official_cpi != null ? d.official_cpi.toFixed(1) : '—';
    const divEl = document.getElementById('icr-divergence');
    if (divEl) {
      const div = d.divergence;
      divEl.textContent = div != null ? (div >= 0 ? '+' : '') + div.toFixed(1) + ' pts' : '—';
      divEl.style.color = div == null ? 'var(--dim)' : div > 3 ? '#ef4444' : div > 1 ? '#eab308' : '#4ade80';
    }
    const engelEl = document.getElementById('icr-engel');
    if (engelEl) engelEl.textContent = d.engel_coefficient != null ? d.engel_coefficient.toFixed(3) : '—';
    const confEl = document.getElementById('icr-confidence');
    if (confEl) confEl.textContent = d.confidence || 0;
  },

  _renderICRComponents(d) {
    const wrap = document.getElementById('icr-components');
    if (!wrap || !d.components) return;
    const COLORS = {
      housing: '#8b5cf6', food: '#22c55e', energy: '#f97316',
      transport: '#3b82f6', health: '#ec4899', digital: '#06b6d4', misc: '#6b7280',
    };
    wrap.innerHTML = '';
    Object.entries(d.components).forEach(([key, comp]) => {
      if (comp.index == null) {  // pas de donnée : composante exclue (pas comptée à 100)
        wrap.innerHTML += `
        <div class="cpi-comp-row" title="Pas de donnée : composante exclue du calcul">
          <span style="width:80px" class="dim">${comp.label}</span>
          <span style="width:20px;color:var(--dim);font-size:9px">${(comp.weight * 100).toFixed(0)}%</span>
          <div class="cpi-comp-bar"></div>
          <span class="cpi-comp-val dim">—</span>
        </div>`;
        return;
      }
      const barPct = Math.max(0, Math.min(100, (comp.index - 80) / 0.6));
      const trend = comp.trend === 'up' ? '▲' : comp.trend === 'down' ? '▼' : '●';
      const trendColor = comp.trend === 'up' ? '#ef4444' : comp.trend === 'down' ? '#4ade80' : 'var(--dim)';
      wrap.innerHTML += `
        <div class="cpi-comp-row">
          <span style="width:80px">${comp.label}</span>
          <span style="width:20px;color:var(--dim);font-size:9px">${(comp.weight * 100).toFixed(0)}%</span>
          <div class="cpi-comp-bar"><div class="cpi-comp-fill" style="width:${barPct}%;background:${COLORS[key] || 'var(--accent)'}"></div></div>
          <span class="cpi-comp-val">${comp.index.toFixed(1)}</span>
          <span style="color:${trendColor};font-size:9px">${trend}</span>
          <span style="width:40px;text-align:right;font-size:9px;color:${comp.contrib >= 0 ? '#ef4444' : '#4ade80'}">${comp.contrib >= 0 ? '+' : ''}${comp.contrib.toFixed(2)}</span>
        </div>`;
    });
  },

  _renderICRDivergence(d) {
    const el = document.getElementById('icr-divergence-detail');
    if (!el) return;
    if (d.divergence == null) {
      el.innerHTML = `<div style="font-size:10px;color:var(--dim)">Écart non calculé : ${d.official_cpi == null
        ? 'indice officiel indisponible'
        : `seulement ${d.components_available ?? '?'} composantes mesurées sur 7`}.</div>`;
      return;
    }
    const div = d.divergence;
    const divPct = d.divergence_pct || 0;
    const barW = Math.min(100, Math.abs(div) * 10);
    const color = div > 5 ? '#ef4444' : div > 3 ? '#f97316' : div > 1 ? '#eab308' : '#4ade80';
    el.innerHTML = `
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:8px">
        <span style="font-size:24px;font-weight:800;color:${color}">${div >= 0 ? '+' : ''}${div.toFixed(1)}</span>
        <span style="color:var(--dim)">pts d'indice</span>
        <span style="color:${color};font-weight:700">(${divPct >= 0 ? '+' : ''}${divPct.toFixed(1)}%)</span>
      </div>
      <div style="display:flex;align-items:center;gap:6px">
        <span style="font-size:9px;color:var(--dim)">ICR</span>
        <div class="rate-bar" style="width:120px"><div class="rate-fill" style="width:${barW}%;background:${color}"></div></div>
        <span style="font-size:9px;color:var(--dim)">IPC off.</span>
      </div>
      <div style="margin-top:8px;font-size:9px;color:var(--dim)">
        ${div > 3 ? '⚠ Le coût réel dépasse significativement l\'inflation officielle' :
          div > 1 ? 'Écart modéré entre coût réel et IPC' :
          'Coût réel aligné avec l\'inflation officielle'}
      </div>`;
  },

  _renderICRSignals(d) {
    const el = document.getElementById('icr-signals');
    if (!el || !d.signals || !d.signals.length) {
      if (el) el.innerHTML = '<span class="dim">Aucun signal actif</span>';
      return;
    }
    const SCOLORS = { high: '#ef4444', medium: '#eab308', low: '#4ade80' };
    el.innerHTML = d.signals.map(s => {
      const c = SCOLORS[s.severity] || 'var(--dim)';
      return `<div class="carry-signal" style="border-color:${c}30;background:${c}10;color:${c}">
        ${this._esc(s.type)} <span class="carry-signal-desc">${this._esc(s.detail || '')}</span>
      </div>`;
    }).join('');
  },

  _renderICRProfileSelector(data) {
    const wrap = document.getElementById('icr-profile-btns');
    if (!wrap) return;
    const LABELS = {
      global: 'Moyen', solo: 'Solo', solo_kids: 'Solo+enf.',
      couple: 'Couple', couple_kids: 'Couple+enf.',
    };
    const ICONS = {
      global: '👤', solo: '🧍', solo_kids: '🧍‍♂️👶',
      couple: '👫', couple_kids: '👨‍👩‍👧',
    };
    wrap.innerHTML = '';
    (data.available_profiles || []).forEach(key => {
      const info = data.profiles[key] || {};
      const btn = document.createElement('button');
      btn.className = 'ql-subtab' + (key === this._icrProfile ? ' active' : '');
      btn.style.cssText = 'font-size:10px;padding:3px 8px';
      btn.textContent = (ICONS[key] || '') + ' ' + (LABELS[key] || key);
      if (info.level_color) btn.style.borderColor = info.level_color;
      btn.onclick = () => { this._icrProfile = key; this.refreshICR(); };
      wrap.appendChild(btn);
    });
  },

  _renderICREffortBars(data) {
    const wrap = document.getElementById('icr-effort-bars');
    const sigEl = document.getElementById('icr-effort-signals');
    if (!wrap) return;

    // Taux d'effort contraint par quintile de revenu, en intervalle (enquête HBS revalorisée, revenus EU-SILC)
    const quintiles = data.quintiles || {};
    const keys = Object.keys(quintiles).sort();
    if (!keys.length) { wrap.innerHTML = '<span class="dim">Taux d\'effort non disponible</span>'; return; }

    const effortColor = (rate) => {
      if (rate > 65) return '#ef4444';
      if (rate > 50) return '#f97316';
      if (rate > 35) return '#eab308';
      return '#4ade80';
    };
    const pts = (v) => (v > 0 ? '+' : '') + v.toFixed(1);

    let html = '<div style="display:flex;flex-direction:column;gap:6px">';
    keys.forEach(k => {
      const q = quintiles[k];
      const lo = q.effort_low, hi = q.effort_high;
      const color = effortColor(hi);
      const yearly = q.income_eur_now || q.income_usd || null;
      const unit = q.income_eur_now ? '\u00a0\u20ac/m' : '\u00a0$/m';
      const income = yearly ? Math.round(yearly / 12) : null;
      html += `
        <div style="display:flex;align-items:center;gap:8px">
          <span style="width:150px;font-size:10px;color:var(--text)">${this._esc(q.label || k)}</span>
          <span style="width:60px;font-size:9px;color:var(--dim)">${income != null ? income.toLocaleString() + unit : '—'}</span>
          <div class="rate-bar" style="width:180px;height:14px;position:relative">
            <div class="rate-fill" style="width:${Math.min(100, lo)}%;background:${color};transition:width .5s"></div>
            <div style="position:absolute;top:0;left:${Math.min(100, lo)}%;width:${Math.max(0, Math.min(100, hi) - Math.min(100, lo))}%;height:100%;background:${color};opacity:.35"></div>
          </div>
          <span style="font-size:12px;font-weight:700;color:${color};width:70px;text-align:right">${lo.toFixed(0)}–${hi.toFixed(0)}%</span>
          <span style="font-size:9px;color:var(--dim);width:110px">${q.change_low == null ? '—' : pts(q.change_low) + ' à ' + pts(q.change_high) + ' pts'}</span>
          ${q.squeeze_alert ? '<span style="font-size:9px;color:#ef4444">⚠ SQUEEZE</span>' : ''}
        </div>`;
    });
    html += '</div>';
    const h = data.housing_cost_share;
    html += `<div style="font-size:8px;color:var(--dim);margin-top:4px">Part du revenu (dépenses contraintes, prix ${this._esc(data.price_month || '')}, revenus ${this._esc(String(data.silc_year || ''))}). ${data.country === 'US' ? (data.change_basis === 'since_survey'
        ? ` Enquête BLS ${this._esc(String(data.silc_year || ''))} revalorisée par l'IPC-U ; revenu de l'enquête indexé sur les prix ou sur les salaires (bornes). Variation depuis l'enquête.`
        : ` Enquête BLS ${this._esc(String(data.silc_year || ''))}, non revalorisée${data.revaluation && data.revaluation.reason ? ' (' + this._esc(data.revaluation.reason) + ')' : ''} ; variation mesurée sur 5 ans.`)
        : " Variation depuis l'enquête."}`
      + (h ? ` Logement, intérêts d'emprunt compris (EU-SILC ${this._esc(h.year)}) : ${h.below_poverty_line_pct}% du revenu sous le seuil de pauvreté, ${h.above_poverty_line_pct}% au-dessus.` : '')
      + '</div>';
    wrap.innerHTML = html;

    // Effort signals
    if (sigEl) {
      const signals = data.signals || [];
      if (signals.length) {
        const SCOLORS = { high: '#ef4444', medium: '#eab308', low: '#4ade80' };
        sigEl.innerHTML = signals.map(s => {
          const c = SCOLORS[s.severity] || 'var(--dim)';
          return `<div class="carry-signal" style="border-color:${c}30;background:${c}10;color:${c}">
            ${this._esc(s.type)} <span class="carry-signal-desc">${this._esc(s.detail || '')}</span>
          </div>`;
        }).join('');
      } else {
        sigEl.innerHTML = '';
      }
    }
  },

  _renderICRComparison(data) {
    const body = document.getElementById('icr-comparison-body');
    if (!body) return;
    body.innerHTML = '';
    (data.countries || []).forEach(c => {
      const divColor = c.divergence == null ? 'var(--dim)' : c.divergence > 3 ? '#ef4444' : c.divergence > 1 ? '#eab308' : '#4ade80';
      const num = (v, d) => v != null ? v.toFixed(d) : '—';
      body.innerHTML += `<tr>
        <td>${this._esc(c.label)}</td>
        <td style="font-weight:700;color:${c.level_color || 'var(--text)'}">${num(c.icr_index, 1)}</td>
        <td>${num(c.official_cpi, 1)}</td>
        <td style="color:${divColor}">${c.divergence != null ? (c.divergence >= 0 ? '+' : '') + c.divergence.toFixed(1) : '—'}</td>
        <td>${num(c.engel_coefficient, 3)}</td>
        <td><span style="color:${c.level_color || 'var(--dim)'};font-weight:700">${(c.level || '—')}</span></td>
      </tr>`;
    });
    const avgEl = document.getElementById('icr-oecd-avg');
    if (avgEl) {
      avgEl.textContent = data.oecd_average
        ? `Moyenne OCDE : ${data.oecd_average.toFixed(1)} · ${data.count} pays`
        : `${data.count} pays en cache`;
    }
  },

  _renderICRHistory(history) {
    const ctx = document.getElementById('icr-history-chart');
    if (!ctx) return;
    if (this._icrHistChart) { this._icrHistChart.destroy(); this._icrHistChart = null; }
    const labels = history.map(h => h.date || h.computed_at || '');
    const values = history.map(h => h.icr_index);
    const cpiValues = history.map(h => h.official_cpi || null);
    this._icrHistChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'ICR',
            data: values,
            borderColor: '#fbbf24',
            backgroundColor: 'rgba(251,191,36,.1)',
            fill: true,
            tension: .3,
            pointRadius: 0,
            borderWidth: 2,
          },
          {
            label: 'IPC officiel',
            data: cpiValues,
            borderColor: 'rgba(255,255,255,.3)',
            borderDash: [4, 4],
            fill: false,
            tension: .3,
            pointRadius: 0,
            borderWidth: 1,
          },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: true, labels: { color: 'rgba(255,255,255,.5)', font: { size: 9, family: 'var(--mono)' } } },
        },
        scales: {
          x: { display: true, ticks: { color: 'rgba(255,255,255,.3)', font: { size: 8 }, maxTicksLimit: 8 }, grid: { display: false } },
          y: { display: true, ticks: { color: 'rgba(255,255,255,.3)', font: { size: 8 } }, grid: { color: 'rgba(255,255,255,.04)' },
               suggestedMin: 95, suggestedMax: 115 },
        },
      },
    });
  },

  // ══════════════════════════════════════════════════════════════════════
  // BOND-EQUITY DIVERGENCE TAB
  // ══════════════════════════════════════════════════════════════════════

  async refreshBED() {
    try {
      const [ov, hist] = await Promise.all([
        fetch(this.BED_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.BED_API + '/history').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this._renderBEDGauge(ov);
        this._renderBEDComponents(ov.components);
        this._renderBEDYields(ov.yields);
        this._renderBEDSignals(ov.signals);
      } else {
        document.getElementById('bed-score').textContent = '--';
        document.getElementById('bed-level').textContent = 'EN ATTENTE DU CACHE...';
        document.getElementById('bed-level').style.color = 'var(--dim)';
      }

      if (hist && hist.success && hist.history && hist.history.length) {
        this._renderBEDHistory(hist.history);
      }
    } catch (e) {
      console.error('[BED] refresh error:', e);
    }
  },

  _renderBEDGauge(d) {
    // score null : aucune composante mesurée (audit Q6 ; avant : 0 « STABLE »)
    const el = document.getElementById('bed-score');
    el.textContent = typeof d.score === 'number' ? d.score.toFixed(1) : '—';
    el.style.color = d.level_color || 'var(--text)';

    const levelEl = document.getElementById('bed-level');
    levelEl.textContent = (d.level_label || d.level || '').toUpperCase();
    levelEl.style.color = d.level_color || 'var(--dim)';

    // VIX
    const vixEl = document.getElementById('bed-vix');
    if (vixEl) vixEl.textContent = d.vix != null ? d.vix.toFixed(1) : '—';

    // Yield curve spread
    const curveEl = document.getElementById('bed-curve');
    if (curveEl) curveEl.textContent = d.yield_curve_spread != null
      ? (d.yield_curve_spread >= 0 ? '+' : '') + d.yield_curve_spread.toFixed(2) + '%'
      : '—';

    // OAT-Bund spread
    const oatEl = document.getElementById('bed-oat-bund');
    if (oatEl) oatEl.textContent = d.oat_bund_spread != null ? d.oat_bund_spread.toFixed(0) : '—';
  },

  _renderBEDComponents(components) {
    const wrap = document.getElementById('bed-components');
    if (!wrap || !components) return;
    const COLORS = {
      yield_momentum: '#f97316', equity_momentum: '#3b82f6',
      correlation: '#a855f7', sovereign: '#ef4444', leverage: '#eab308',
    };
    let html = '';
    Object.entries(components).forEach(([key, comp]) => {
      const missing = comp.score == null;   // composante non mesurée : exclue du score
      const pct = !missing && comp.max > 0 ? Math.min(100, (comp.score / comp.max) * 100) : 0;
      const color = COLORS[key] || 'var(--accent)';
      html += `
        <div class="cpi-comp-row" style="margin:3px 0" ${missing ? 'title="Pas de donnée : composante exclue du calcul"' : ''}>
          <span style="width:130px">${comp.label}</span>
          <div class="cpi-comp-bar" style="flex:1"><div class="cpi-comp-fill" style="width:${pct}%;background:${color}"></div></div>
          <span class="cpi-comp-val" style="width:55px;text-align:right">${missing ? '—' : comp.score.toFixed(1)} / ${comp.max}</span>
          <span style="width:80px;font-size:9px;color:var(--dim);padding-left:6px">${comp.detail || ''}</span>
        </div>`;
    });
    wrap.innerHTML = html;
  },

  _renderBEDYields(yields) {
    const wrap = document.getElementById('bed-yields');
    if (!wrap || !yields) return;
    const STATUS_COLORS = { critical: '#ef4444', warn: '#eab308', ok: '#4ade80' };
    let html = '<div style="display:flex;flex-wrap:wrap;gap:10px">';
    Object.entries(yields).forEach(([key, y]) => {
      const color = STATUS_COLORS[y.status] || 'var(--text)';
      const icon = y.status === 'critical' ? '🔴' : y.status === 'warn' ? '🟡' : '🟢';
      html += `
        <div style="padding:6px 10px;border:1px solid ${color}30;border-radius:6px;background:${color}08;min-width:100px">
          <div style="font-size:9px;color:var(--dim)">${y.label}</div>
          <div style="font-size:16px;font-weight:700;color:${color}">${y.value.toFixed(2)}%</div>
          <div style="font-size:8px">${icon} ${y.status.toUpperCase()}</div>
        </div>`;
    });
    html += '</div>';
    wrap.innerHTML = html;
  },

  _renderBEDSignals(signals) {
    const el = document.getElementById('bed-signals');
    if (!el) return;
    if (!signals || !signals.length) {
      el.innerHTML = '<span class="dim">Aucun signal actif</span>';
      return;
    }
    const SCOLORS = { high: '#ef4444', medium: '#eab308', low: '#4ade80' };
    el.innerHTML = signals.map(s => {
      const c = SCOLORS[s.severity] || 'var(--dim)';
      return `<div class="carry-signal" style="border-color:${c}30;background:${c}10;color:${c}">
        <strong>${this._esc(s.type)}</strong> <span class="carry-signal-desc">${this._esc(s.detail || '')}</span>
      </div>`;
    }).join('');
  },

  _renderBEDHistory(history) {
    const ctx = document.getElementById('bed-history-chart');
    if (!ctx) return;
    if (this._bedHistChart) { this._bedHistChart.destroy(); this._bedHistChart = null; }

    const labels = history.map(h => h.date || h.computed_at || '');
    const scores = history.map(h => h.score);

    // Color zones as background
    const zonePlugin = {
      id: 'bedZones',
      beforeDraw(chart) {
        const { ctx: c, chartArea: { left, right, top, bottom }, scales: { y } } = chart;
        const zones = [
          { max: 25, color: 'rgba(74,222,128,.06)' },
          { max: 45, color: 'rgba(234,179,8,.06)' },
          { max: 65, color: 'rgba(249,115,22,.06)' },
          { max: 100, color: 'rgba(239,68,68,.06)' },
        ];
        let prev = 0;
        zones.forEach(z => {
          const y1 = y.getPixelForValue(Math.min(z.max, y.max));
          const y0 = y.getPixelForValue(Math.max(prev, y.min));
          if (y0 > top && y1 < bottom) {
            c.fillStyle = z.color;
            c.fillRect(left, Math.max(y1, top), right - left, Math.min(y0, bottom) - Math.max(y1, top));
          }
          prev = z.max;
        });
      }
    };

    this._bedHistChart = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [{
          label: 'Score Divergence',
          data: scores,
          borderColor: '#f97316',
          backgroundColor: 'rgba(249,115,22,.1)',
          fill: true,
          tension: .3,
          pointRadius: 0,
          borderWidth: 2,
        }],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
        },
        scales: {
          x: { display: true, ticks: { color: 'rgba(255,255,255,.3)', font: { size: 8 }, maxTicksLimit: 10 }, grid: { display: false } },
          y: { display: true, min: 0, max: 100, ticks: { color: 'rgba(255,255,255,.3)', font: { size: 8 }, stepSize: 25 }, grid: { color: 'rgba(255,255,255,.04)' } },
        },
      },
      plugins: [zonePlugin],
    });
  },

  async deleteCustomScenario(scenarioId) {
    if (!confirm('Supprimer le scenario "' + scenarioId + '" ?')) return;
    try {
      const resp = await fetch(this.GT_API + '/custom-scenarios/' + encodeURIComponent(scenarioId), { method: 'DELETE' });
      const result = await resp.json();
      if (result.success) {
        delete this._GT_SCENARIOS[scenarioId];
        if (this._gtScenario === scenarioId) this.switchScenario('ormuz');
        await this.loadCustomScenarios();
      } else {
        alert('Erreur: ' + (result.error || 'inconnue'));
      }
    } catch (e) {
      alert('Erreur réseau: ' + e.message);
    }
  },

  // ══════════════════════════════════════════════════════════════════════
  // MASLOW SOUVERAIN TAB
  // ══════════════════════════════════════════════════════════════════════

  _maslowCountry: 'FR',

  switchMaslowCountry(country) {
    this._maslowCountry = country;
    // Update button states
    document.querySelectorAll('.maslow-country-btn').forEach(btn => {
      const isActive = btn.id === 'maslow-btn-' + country;
      btn.classList.toggle('active', isActive);
      btn.style.background = isActive ? 'rgba(251,191,36,.2)' : 'rgba(251,191,36,.05)';
      btn.style.borderColor = isActive ? 'rgba(251,191,36,.5)' : 'rgba(251,191,36,.2)';
      btn.style.color = isActive ? '#fbbf24' : '#888';
    });
    // Update label
    const label = document.getElementById('maslow-country-label');
    const countryNames = {FR: 'FRANCE', US: 'UNITED STATES', JP: 'JAPAN', DE: 'GERMANY', CN: 'CHINA'};
    if (label) label.textContent = (countryNames[country] || country) + ' - 5 NIVEAUX HIERARCHIQUES';
    // Toggle methodology panels
    ['fr','us','jp','de','cn'].forEach(cc => {
      const el = document.getElementById('maslow-method-' + cc);
      if (el) el.style.display = country === cc.toUpperCase() ? '' : 'none';
    });
    // Reload data
    this.refreshMaslow();
  },

  async refreshMaslow() {
    const country = this._maslowCountry || 'FR';
    const container = document.getElementById('maslow-content');
    if (!container) return;
    container.innerHTML = '<div class="loading-spinner"></div>';

    const countryLabel = country === 'US' ? 'UNITED STATES' : 'FRANCE';
    const levelNamesFR = ['', 'SUBSISTANCE', 'SECURITE', 'APPARTENANCE', 'ESTIME', 'REALISATION'];
    const levelNamesUS = ['', 'SUBSISTANCE', 'SECURITE', 'APPARTENANCE', 'ESTIME', 'REALISATION'];
    const levelNames = country === 'US' ? levelNamesUS : levelNamesFR;

    try {
      const resp = await fetch(this.MASLOW_API + '?country=' + country);
      const data = await resp.json();

      if (!data.success) {
        container.innerHTML = `<div class="ql-warming">${data.error || 'Pyramide en cours de calcul...'}</div>`;
        return;
      }

      const levels = data.levels || {};
      const gap = data.gap;
      const velocity = data.gap_velocity;
      const tension = data.tension || 'UNKNOWN';
      const cascade = data.cascade_risk || {};

      const scoreColor = (s) => {
        if (s == null) return '#666';
        if (s >= 70) return '#4caf50';
        if (s >= 40) return '#ff9800';
        return '#f44336';
      };

      const tensionColors = {STABLE: '#4caf50', TENSION: '#ff9800', STRESS: '#ff5722', CRITIQUE: '#f44336', UNKNOWN: '#666'};

      let pyramidHTML = `
        <div style="display:flex;gap:24px;align-items:flex-start;flex-wrap:wrap;">
          <div style="flex:1;min-width:280px;">
            <h4 style="color:var(--accent);margin:0 0 12px;">PYRAMIDE MASLOW - ${countryLabel}</h4>
            <svg viewBox="0 0 300 250" style="width:100%;max-width:350px;">`;

      for (let i = 5; i >= 1; i--) {
        const lv = levels[i] || {};
        const score = lv.score;
        const y = (5 - i) * 46 + 10;
        const topW = 60 + (5 - i) * 42;
        const botW = 60 + (6 - i) * 42;
        const cx = 150;
        const x1t = cx - topW/2, x2t = cx + topW/2;
        const x1b = cx - botW/2, x2b = cx + botW/2;
        const color = scoreColor(score);
        pyramidHTML += `
          <polygon points="${x1t},${y} ${x2t},${y} ${x2b},${y+40} ${x1b},${y+40}"
                   fill="${color}22" stroke="${color}" stroke-width="1.5"/>
          <text x="${cx}" y="${y+25}" text-anchor="middle" fill="${color}" font-size="10" font-weight="bold">
            ${levelNames[i]} : ${score != null ? score.toFixed(0) : '-'}
          </text>`;
      }
      pyramidHTML += '</svg></div>';

      pyramidHTML += `
        <div style="flex:1;min-width:240px;">
          <h4 style="color:var(--accent);margin:0 0 12px;">EFFET CISEAU</h4>
          <div style="font-size:13px;line-height:1.8;">
            <div>Gap (L5 - L1) : <strong style="color:${tensionColors[tension]}">${gap != null ? gap.toFixed(1) : '-'}</strong></div>
            <div>Velocite : <strong>${velocity != null ? velocity.toFixed(2) + ' pts/sem' : '-'}</strong></div>
            <div>Tension : <span style="background:${tensionColors[tension]}33;color:${tensionColors[tension]};padding:2px 8px;border-radius:3px;font-weight:bold;">${tension}</span></div>
          </div>`;

      if (cascade.phase && cascade.phase !== 'insufficient_data' && cascade.phase !== 'stable') {
        pyramidHTML += `
          <h4 style="color:#ff9800;margin:16px 0 8px;">PREDICTION CASCADE</h4>
          <div style="font-size:12px;line-height:1.6;color:#ccc;">
            <div>Phase : <strong>${cascade.phase.replace(/_/g, ' ')}</strong></div>
            <div>Depuis : ${cascade.months_since_trigger || '?'} mois</div>
            <div>Prochaine : <em>${(cascade.predicted_next || '').replace(/_/g, ' ')}</em> (ETA ~${cascade.eta_months || '?'} mois)</div>
            <div>Confiance : ${((cascade.confidence || 0) * 100).toFixed(0)}%</div>
          </div>`;
      }
      pyramidHTML += '</div></div>';

      pyramidHTML += '<div style="margin-top:16px;border-top:1px solid #333;padding-top:12px;">';
      pyramidHTML += '<h4 style="color:var(--accent);margin:0 0 8px;">COMPOSANTES PAR NIVEAU</h4>';
      pyramidHTML += '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px;font-size:11px;">';
      for (let i = 1; i <= 5; i++) {
        const lv = levels[i] || {};
        const comps = lv.components || {};
        pyramidHTML += `<div style="background:#1a1a2e;padding:8px;border-radius:4px;">`;
        pyramidHTML += `<div style="color:${scoreColor(lv.score)};font-weight:bold;margin-bottom:4px;">${levelNames[i]} (${lv.score != null ? lv.score.toFixed(0) : '-'})</div>`;
        for (const [key, comp] of Object.entries(comps)) {
          const s = comp.score != null ? comp.score.toFixed(0) : '-';
          pyramidHTML += `<div style="color:#aaa;">${key.replace(/_/g, ' ')}: <span style="color:${scoreColor(comp.score)}">${s}</span> <span style="color:#555">(x${comp.weight})</span></div>`;
        }
        pyramidHTML += `<div style="color:#555;margin-top:2px;">${lv.n_available||0}/${lv.n_total||0} sources</div>`;
        pyramidHTML += '</div>';
      }
      pyramidHTML += '</div></div>';

      container.innerHTML = pyramidHTML;
    } catch (e) {
      container.innerHTML = `<div class="ql-error">Erreur: ${e.message}</div>`;
    }
  },

  // ══════════════════════════════════════════════════════════════════
  // EAU & CLIMAT — Globe interactif stress hydrique mondial
  // ══════════════════════════════════════════════════════════════════

  _waterGlobe: null,
  _waterData: null,
  _waterGeoJson: null,
  _waterNameLookup: null,

  // Aliases TopoJSON name -> World Bank name (noms qui different)
  _waterNameAliases: {
    'United States of America': 'United States',
    'Republic of the Congo': 'Congo, Rep.',
    'Democratic Republic of the Congo': 'Congo, Dem. Rep.',
    'Republic of Korea': 'Korea, Rep.',
    'North Korea': 'Korea, Dem. People\'s Rep.',
    'South Korea': 'Korea, Rep.',
    'Iran': 'Iran, Islamic Rep.',
    'Syria': 'Syrian Arab Republic',
    'Russia': 'Russian Federation',
    'Venezuela': 'Venezuela, RB',
    'Egypt': 'Egypt, Arab Rep.',
    'Yemen': 'Yemen, Rep.',
    'Laos': 'Lao PDR',
    'Slovakia': 'Slovak Republic',
    'Czech Republic': 'Czechia',
    'Ivory Coast': 'Cote d\'Ivoire',
    'Macedonia': 'North Macedonia',
    'Tanzania': 'Tanzania',
    'Bolivia': 'Bolivia',
    'Brunei': 'Brunei Darussalam',
    'Gambia': 'Gambia, The',
    'Kyrgyzstan': 'Kyrgyz Republic',
    'Micronesia': 'Micronesia, Fed. Sts.',
    'Saint Lucia': 'St. Lucia',
    'Saint Vincent and the Grenadines': 'St. Vincent and the Grenadines',
    'Swaziland': 'Eswatini',
    'Cape Verde': 'Cabo Verde',
    'East Timor': 'Timor-Leste',
    'The Bahamas': 'Bahamas, The',
  },

  async refreshWater() {
    try {
      const [stressData, overview, ocean] = await Promise.all([
        fetch('/api/environmental/water-stress/global').then(r => r.json()).catch(() => null),
        fetch('/api/environmental/overview').then(r => r.json()).catch(() => null),
        fetch('/api/environmental/ocean').then(r => r.json()).catch(() => null),
      ]);

      this._waterData = stressData;

      // Init globe si pas encore fait
      if (!this._waterGlobe && stressData && stressData.success) {
        await this._initWaterGlobe(stressData);
      } else if (this._waterGlobe && stressData && stressData.success) {
        this._updateGlobeColors(stressData);
      }

      // Panneaux lateraux
      this._renderWaterCriticalZones(stressData);
      this._renderWaterOmegaSignal(overview);
      this._renderWaterOcean(ocean);

      // US alerts panel — masque par defaut
      const usCritPanel = document.getElementById('water-critical-panel');
      if (usCritPanel) usCritPanel.style.display = 'none';

    } catch (e) {
      console.error('[QUANT] Water error:', e);
    }
  },

  async _initWaterGlobe(stressData) {
    const container = document.getElementById('water-globe');
    if (!container || typeof Globe === 'undefined') {
      if (container) container.innerHTML = '<div class="mono dim" style="padding:20px;text-align:center">Globe.gl non charge</div>';
      return;
    }

    // Charger le GeoJSON des frontieres
    if (!this._waterGeoJson) {
      try {
        const resp = await fetch('https://cdn.jsdelivr.net/npm/world-atlas@2/countries-110m.json');
        const topo = await resp.json();
        // Convertir TopoJSON -> GeoJSON
        this._waterGeoJson = this._topoToGeo(topo);
      } catch (e) {
        console.warn('[WATER] GeoJSON load failed:', e);
        container.innerHTML = '<div class="mono dim" style="padding:20px">Erreur chargement carte</div>';
        return;
      }
    }

    const countries = stressData.countries || {};
    const features = this._waterGeoJson.features || [];

    // Construire le lookup par nom directement depuis countries
    this._waterNameLookup = {};
    for (const [iso, data] of Object.entries(countries)) {
      if (data.name) this._waterNameLookup[data.name] = data;
    }

    // Colorer chaque pays selon son stress
    const coloredFeatures = features.map(f => {
      const match = this._matchWaterCountry(f, countries);
      f.properties._stress = match ? match.stress_pct : null;
      f.properties._severity = match ? match.severity : null;
      f.properties._country_data = match || null;
      return f;
    });

    const w = container.clientWidth || 340;
    const h = container.clientHeight || 340;

    this._waterGlobe = Globe({ animateIn: false })
      .width(w).height(h)
      .globeImageUrl('//unpkg.com/three-globe/example/img/earth-dark.jpg')
      .backgroundColor('rgba(0,0,0,0)')
      .atmosphereColor('#3b82f6')
      .atmosphereAltitude(0.12)
      .showGraticules(false)
      .polygonsData(coloredFeatures)
      .polygonAltitude(0.005)
      .polygonCapColor(f => this._stressColor(f.properties._stress))
      .polygonSideColor(() => 'rgba(100,200,255,0.05)')
      .polygonStrokeColor(() => 'rgba(100,200,255,0.15)')
      .polygonLabel(f => {
        const p = f.properties;
        const name = p.name || p.NAME || p.ADMIN || '?';
        const stress = p._stress;
        if (stress == null) return `<div style="background:#111;padding:4px 8px;border-radius:4px;font-family:monospace;font-size:10px;color:#94a3b8">${name}: pas de donnees</div>`;
        const color = this._stressColor(stress);
        return `<div style="background:#111;padding:4px 8px;border-radius:4px;font-family:monospace;font-size:10px">
          <span style="color:#e2e8f0">${name}</span>
          <span style="color:${color};margin-left:6px;font-weight:bold">${stress.toFixed(0)}%</span>
        </div>`;
      })
      .onPolygonClick((f) => this._onWaterCountryClick(f))
      (container);

    // Pointer vers le Moyen-Orient / zones critiques
    this._waterGlobe.pointOfView({ lat: 25, lng: 45, altitude: 2.2 }, 800);
  },

  _stressColor(stress) {
    if (stress == null) return 'rgba(100,100,120,0.15)';
    if (stress > 100) return 'rgba(239,68,68,0.7)';
    if (stress > 80)  return 'rgba(249,115,22,0.6)';
    if (stress > 40)  return 'rgba(234,179,8,0.5)';
    if (stress > 20)  return 'rgba(59,130,246,0.35)';
    return 'rgba(34,197,94,0.25)';
  },

  // Matcher un feature TopoJSON avec les donnees WB par nom
  _matchWaterCountry(f, countries) {
    const p = f.properties || {};

    // 1. Tenter par ISO si present (GeoJSON Natural Earth)
    const iso2 = p.iso_a2 || p.ISO_A2 || '';
    const iso3 = p.iso_a3 || p.ISO_A3 || '';
    if (iso2 && countries[iso2]) return countries[iso2];
    if (iso3 && countries[iso3]) return countries[iso3];

    // 2. Matcher par nom (TopoJSON countries-110m)
    const name = p.name || p.NAME || p.ADMIN || '';
    if (!name) return null;

    // Essayer nom direct dans le lookup
    if (this._waterNameLookup && this._waterNameLookup[name]) return this._waterNameLookup[name];

    // Essayer alias
    const alias = this._waterNameAliases[name];
    if (alias && this._waterNameLookup && this._waterNameLookup[alias]) return this._waterNameLookup[alias];

    // 3. Fuzzy: chercher par inclusion
    if (this._waterNameLookup) {
      for (const [wbName, data] of Object.entries(this._waterNameLookup)) {
        if (wbName.includes(name) || name.includes(wbName)) return data;
      }
    }

    return null;
  },

  _updateGlobeColors(stressData) {
    if (!this._waterGlobe || !this._waterGeoJson) return;
    const countries = stressData.countries || {};

    // Rebuild name lookup directement depuis countries
    this._waterNameLookup = {};
    for (const [iso, data] of Object.entries(countries)) {
      if (data.name) this._waterNameLookup[data.name] = data;
    }

    const features = (this._waterGeoJson.features || []).map(f => {
      const match = this._matchWaterCountry(f, countries);
      f.properties._stress = match ? match.stress_pct : null;
      f.properties._severity = match ? match.severity : null;
      f.properties._country_data = match || null;
      return f;
    });
    this._waterGlobe.polygonsData(features);
  },

  _onWaterCountryClick(f) {
    const detail = document.getElementById('water-zone-detail');
    if (!detail) return;

    const p = f.properties;
    const name = p.name || p.NAME || p.ADMIN || '?';
    const d = p._country_data;

    if (!d) {
      detail.innerHTML = `<div class="mono" style="font-size:11px;color:#94a3b8"><strong>${name}</strong><br>Pas de donnees World Bank disponibles</div>`;
      return;
    }

    let html = `<div style="font-size:12px;font-weight:bold;color:#e2e8f0;margin-bottom:8px">${name}</div>`;

    // Stress principal
    const stressColor = this._stressColor(d.stress_pct);
    html += `<div style="display:flex;align-items:baseline;gap:8px;margin-bottom:10px">`;
    html += `<span style="font-size:28px;font-weight:bold;color:${stressColor}">${d.stress_pct?.toFixed(1) || '-'}%</span>`;
    html += `<span style="font-size:9px;color:#64748b">prelev. / ressources internes</span>`;
    html += `</div>`;

    // Barre visuelle
    const barW = Math.min(d.stress_pct || 0, 200);
    html += `<div style="background:rgba(255,255,255,.06);height:6px;border-radius:3px;margin-bottom:10px;overflow:hidden">`;
    html += `<div style="width:${barW / 2}%;height:100%;background:${stressColor};border-radius:3px"></div>`;
    html += `</div>`;

    // Repartition par secteur
    html += `<div style="font-size:9px;color:#64748b;margin-bottom:4px;letter-spacing:.05em">REPARTITION</div>`;
    const sectors = [
      { label: 'Agriculture', val: d.agriculture_pct, color: '#22c55e' },
      { label: 'Industrie', val: d.industry_pct, color: '#3b82f6' },
      { label: 'Domestique', val: d.domestic_pct, color: '#a78bfa' },
    ];
    for (const s of sectors) {
      if (s.val == null) continue;
      html += `<div style="display:flex;align-items:center;gap:6px;margin-bottom:3px;font-size:10px">`;
      html += `<div style="width:8px;height:8px;border-radius:2px;background:${s.color}"></div>`;
      html += `<span style="color:#94a3b8;width:70px">${s.label}</span>`;
      html += `<div style="flex:1;height:4px;background:rgba(255,255,255,.06);border-radius:2px;overflow:hidden">`;
      html += `<div style="width:${s.val}%;height:100%;background:${s.color};border-radius:2px"></div>`;
      html += `</div>`;
      html += `<span style="color:#e2e8f0;width:36px;text-align:right">${s.val.toFixed(0)}%</span>`;
      html += `</div>`;
    }

    // Eau potable
    if (d.safe_water_pct != null) {
      html += `<div style="margin-top:8px;font-size:10px;color:#94a3b8">`;
      const swColor = d.safe_water_pct > 90 ? '#22c55e' : d.safe_water_pct > 70 ? '#eab308' : '#ef4444';
      html += `Acces eau potable: <span style="color:${swColor};font-weight:bold">${d.safe_water_pct.toFixed(1)}%</span>`;
      html += `</div>`;
    }

    // Annee
    const year = d.stress_pct_year || '';
    if (year) {
      html += `<div style="margin-top:8px;font-size:8px;color:#475569">Donnees: ${year} &bull; Source: World Bank</div>`;
    }

    detail.innerHTML = html;

    // Si USA clique, montrer le panel alertes US
    const iso = d.iso2 || '';
    const usCritPanel = document.getElementById('water-critical-panel');
    if (usCritPanel) {
      if (iso === 'US') {
        usCritPanel.style.display = '';
        this._loadUSWaterAlerts();
      } else {
        usCritPanel.style.display = 'none';
      }
    }
  },

  async _loadUSWaterAlerts() {
    const el = document.getElementById('water-critical');
    if (!el) return;
    try {
      const data = await fetch('/api/environmental/water').then(r => r.json()).catch(() => null);
      if (!data || !data.success) {
        el.innerHTML = '<span class="dim">Cache USGS en attente...</span>';
        return;
      }
      const critical = (data.data?.critical || []);
      if (critical.length === 0) {
        el.innerHTML = '<span style="color:#22c55e">Aucune alerte critique US active</span>';
        return;
      }
      let html = '<div style="max-height:200px;overflow-y:auto">';
      html += '<table style="width:100%;border-collapse:collapse;font-size:9px">';
      html += '<tr style="color:#64748b;border-bottom:1px solid rgba(255,255,255,.08)"><th style="text-align:left;padding:3px">Station</th><th style="padding:3px">Type</th><th style="text-align:right;padding:3px">Valeur</th></tr>';
      for (const c of critical.slice(0, 20)) {
        const color = c.alert === 'low_flow' ? '#ef4444' : '#f97316';
        const label = c.alert === 'low_flow' ? 'Debit bas' : 'Niveau haut';
        html += `<tr style="border-bottom:1px solid rgba(255,255,255,.04)">`;
        html += `<td style="padding:3px;color:#e2e8f0">${this._esc(c.name || c.station_id || '?')}</td>`;
        html += `<td style="padding:3px;color:${color}">${label}</td>`;
        html += `<td style="padding:3px;text-align:right;color:#cbd5e1">${c.value ?? '-'} ${c.unit || ''}</td></tr>`;
      }
      html += '</table></div>';
      el.innerHTML = html;
    } catch (e) {
      el.innerHTML = '<span class="dim">Erreur chargement</span>';
    }
  },

  _renderWaterCriticalZones(data) {
    const el = document.getElementById('water-stress-global');
    if (!el) return;
    if (!data || !data.success) {
      el.innerHTML = '<span class="dim">Chargement donnees World Bank...</span>';
      return;
    }
    const critical = data.critical || [];
    const high = data.high || [];

    if (critical.length === 0 && high.length === 0) {
      el.innerHTML = '<span style="color:#22c55e">Aucune zone critique detectee</span>';
      return;
    }

    let html = '';
    if (critical.length > 0) {
      html += '<div style="margin-bottom:6px;color:#ef4444;font-weight:bold;font-size:9px;letter-spacing:.05em">CRITIQUE (&gt;100%)</div>';
      html += '<div style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:8px">';
      for (const c of critical.slice(0, 15)) {
        html += `<span style="display:inline-block;padding:2px 6px;border-radius:3px;background:rgba(239,68,68,.1);border:1px solid rgba(239,68,68,.2);font-size:9px;color:#fca5a5;cursor:pointer" title="${c.stress.toFixed(0)}%">${this._esc(c.name)}</span>`;
      }
      html += '</div>';
    }
    if (high.length > 0) {
      html += '<div style="margin-bottom:6px;color:#f97316;font-weight:bold;font-size:9px;letter-spacing:.05em">ELEVE (&gt;40%)</div>';
      html += '<div style="display:flex;flex-wrap:wrap;gap:4px">';
      for (const c of high.slice(0, 15)) {
        html += `<span style="display:inline-block;padding:2px 6px;border-radius:3px;background:rgba(249,115,22,.08);border:1px solid rgba(249,115,22,.15);font-size:9px;color:#fdba74;cursor:pointer" title="${c.stress.toFixed(0)}%">${this._esc(c.name)}</span>`;
      }
      html += '</div>';
    }

    html += `<div style="margin-top:6px;color:#475569;font-size:8px">${data.count || 0} pays &bull; MAJ ${data.timestamp || ''}</div>`;
    el.innerHTML = html;
  },

  _renderWaterOmegaSignal(overview) {
    const el = document.getElementById('water-stress');
    if (!el) return;
    const sig = overview?.omega_signals?.water_stress;
    if (!sig) {
      el.innerHTML = '<span class="dim">Aucun signal OMEGA actif</span>';
      return;
    }
    const sev = sig.severity || 'unknown';
    const color = sev === 'critical' || sev === 'CRITICAL' ? '#ef4444'
                 : sev === 'HIGH' ? '#f97316' : '#eab308';
    let html = `<div style="display:flex;align-items:center;gap:8px">`;
    html += `<div style="font-size:20px;font-weight:bold;color:${color}">${sev.toUpperCase()}</div>`;
    html += `</div>`;
    if (sig.timestamp) {
      html += `<div style="color:#475569;font-size:8px;margin-top:4px">Signal: ${sig.timestamp}</div>`;
    }
    el.innerHTML = html;
  },

  _renderWaterOcean(data) {
    const el = document.getElementById('water-ocean');
    if (!el) return;
    if (!data || !data.success) {
      el.innerHTML = data && data.warming === false
        ? `<span style="color:#f97316">Non disponible : ${this._esc(data.error || 'échec NDBC')}</span>`
        : '<span class="dim">En attente du cache NDBC...</span>';
      return;
    }
    const d = data.data;
    const stats = d.stats || {};
    let html = '<div style="display:flex;gap:16px;flex-wrap:wrap">';

    html += `<div style="flex:1;min-width:80px;text-align:center"><div style="font-size:20px;font-weight:bold;color:#06b6d4">${d.buoys_count || d.stations_count || 0}</div><div style="color:#64748b;font-size:8px">BOUEES</div></div>`;

    if (stats.wave_height) {
      html += `<div style="flex:1;min-width:80px;text-align:center"><div style="font-size:20px;font-weight:bold;color:#3b82f6">${stats.wave_height.mean?.toFixed(1) || '-'}m</div><div style="color:#64748b;font-size:8px">VAGUES MOY.</div></div>`;
      html += `<div style="flex:1;min-width:80px;text-align:center"><div style="font-size:20px;font-weight:bold;color:#f97316">${stats.wave_height.max?.toFixed(1) || '-'}m</div><div style="color:#64748b;font-size:8px">VAGUES MAX</div></div>`;
    }
    if (stats.water_temp) {
      html += `<div style="flex:1;min-width:80px;text-align:center"><div style="font-size:20px;font-weight:bold;color:#eab308">${stats.water_temp.mean?.toFixed(1) || '-'}C</div><div style="color:#64748b;font-size:8px">TEMP. EAU</div></div>`;
    }
    html += '</div>';

    if (d.extremes && d.extremes.length > 0) {
      html += `<div style="margin-top:6px;color:#f97316;font-size:10px"><strong>${d.extremes.length}</strong> conditions extremes detectees</div>`;
    }
    html += `<div style="margin-top:4px;color:#475569;font-size:8px">${d.timestamp || ''}</div>`;
    el.innerHTML = html;
  },

  // TopoJSON -> GeoJSON simple converter (countries-110m)
  _topoToGeo(topo) {
    const key = Object.keys(topo.objects)[0];
    const geom = topo.objects[key];
    const arcs = topo.arcs;

    function decodeArc(arc) {
      const coords = [];
      let x = 0, y = 0;
      for (const [dx, dy] of arc) {
        x += dx; y += dy;
        coords.push([
          x * topo.transform.scale[0] + topo.transform.translate[0],
          y * topo.transform.scale[1] + topo.transform.translate[1]
        ]);
      }
      return coords;
    }

    function resolveArcs(arcIds) {
      return arcIds.map(id => {
        if (id < 0) return decodeArc(arcs[~id]).slice().reverse();
        return decodeArc(arcs[id]);
      });
    }

    function toGeoCoords(arcsArray) {
      const ring = [];
      for (const arc of arcsArray) ring.push(...arc);
      return ring;
    }

    const features = geom.geometries.map(g => {
      let coordinates;
      if (g.type === 'Polygon') {
        coordinates = g.arcs.map(ring => toGeoCoords(resolveArcs(ring)));
      } else if (g.type === 'MultiPolygon') {
        coordinates = g.arcs.map(poly => poly.map(ring => toGeoCoords(resolveArcs(ring))));
      } else {
        coordinates = [];
      }
      return {
        type: 'Feature',
        properties: g.properties || {},
        geometry: { type: g.type, coordinates }
      };
    });

    return { type: 'FeatureCollection', features };
  },

  // ══════════════════════════════════════════════════════════════════════
  // OIL REFINING TAB — Marge de raffinage petrolier
  // ══════════════════════════════════════════════════════════════════════

  async refreshOilRefining() {
    try {
      const [ov, hist, refs, evts] = await Promise.all([
        fetch(this.REFINING_API + '/overview').then(r => r.json()).catch(() => null),
        fetch(this.REFINING_API + '/history').then(r => r.json()).catch(() => null),
        fetch(this.REFINING_API + '/refineries').then(r => r.json()).catch(() => null),
        fetch(this.REFINING_API + '/refineries/events').then(r => r.json()).catch(() => null),
      ]);

      if (ov && ov.success) {
        this._renderRefiningGauge(ov);
        this._renderRefiningComponents(ov.components);
        this._renderRefiningStats(ov.stats);
        this._simData = ov;
        this._simUpdate();
      } else {
        const g = document.getElementById('refining-gauge');
        if (g) g.innerHTML = '<span class="dim">EN ATTENTE DU CACHE&hellip;</span>';
      }

      if (hist && hist.success && hist.history) {
        this._renderRefiningCrackChart(hist.history);
        this._renderRefiningProductsChart(hist.history);
      }

      if (refs && refs.success) {
        this._renderRefiningRegions(refs.summary);
        this._renderRefiningMap(refs.refineries);
      }

      if (evts && evts.success) {
        this._renderRefiningEvents(evts.events, evts.impact_count);
      }
    } catch (e) {
      console.error('[QUANT] Oil Refining error:', e);
    }
  },

  _renderRefiningGauge(data) {
    const el = document.getElementById('refining-gauge');
    if (!el) return;

    const crackW = data.crack_wti;
    const crackB = data.crack_brent;
    const colorW = data.color_wti || '#64748b';
    const colorB = data.color_brent || '#64748b';

    el.innerHTML = `
      <div style="display:flex;gap:40px;align-items:center;justify-content:center;flex-wrap:wrap">
        <div style="text-align:center">
          <div style="font-size:10px;color:var(--dim);margin-bottom:4px">WTI CRACK 3-2-1</div>
          <div style="font-size:42px;font-weight:700;color:${colorW};line-height:1">${crackW != null ? crackW.toFixed(2) : '--'}</div>
          <div style="font-size:11px;color:${colorW};margin-top:2px">${data.level_wti || ''}</div>
          <div style="font-size:9px;color:var(--dim);margin-top:2px">$/bbl</div>
        </div>
        <div style="text-align:center">
          <div style="font-size:10px;color:var(--dim);margin-bottom:4px">BRENT CRACK 3-2-1</div>
          <div style="font-size:42px;font-weight:700;color:${colorB};line-height:1">${crackB != null ? crackB.toFixed(2) : '--'}</div>
          <div style="font-size:11px;color:${colorB};margin-top:2px">${data.level_brent || ''}</div>
          <div style="font-size:9px;color:var(--dim);margin-top:2px">$/bbl</div>
        </div>
      </div>
      <div style="width:100%;max-width:500px;margin-top:12px">
        <div style="display:flex;justify-content:space-between;font-size:8px;color:var(--dim);margin-bottom:3px">
          <span>CRITIQUE</span><span>COMPRESSEE</span><span>NORMALE</span><span>ELEVEE</span><span>EXCEPT.</span>
        </div>
        <div style="height:14px;border-radius:7px;background:linear-gradient(90deg,#ef4444 0%,#eab308 20%,#4aa3ff 40%,#4ade80 65%,#22c55e 100%);position:relative">
          ${crackW != null ? `<div style="position:absolute;top:-2px;left:${Math.min(Math.max((crackW/45)*100, 2), 98)}%;transform:translateX(-50%);width:4px;height:18px;background:#fff;border-radius:2px;box-shadow:0 0 6px ${colorW}" title="WTI ${crackW.toFixed(1)}"></div>` : ''}
          ${crackB != null ? `<div style="position:absolute;top:-2px;left:${Math.min(Math.max((crackB/45)*100, 2), 98)}%;transform:translateX(-50%);width:4px;height:18px;background:#f97316;border-radius:2px;box-shadow:0 0 4px #f97316" title="Brent ${crackB.toFixed(1)}"></div>` : ''}
        </div>
        <div style="display:flex;gap:12px;justify-content:center;margin-top:6px;font-size:9px">
          <span><span style="display:inline-block;width:8px;height:8px;background:#fff;border-radius:2px;margin-right:3px"></span>WTI</span>
          <span><span style="display:inline-block;width:8px;height:8px;background:#f97316;border-radius:2px;margin-right:3px"></span>Brent</span>
        </div>
      </div>
      <div style="font-size:9px;color:var(--dim);text-align:center;margin-top:6px">
        ${data.note_wti || ''} &mdash; ${data.date || ''}
      </div>`;
  },

  _renderRefiningComponents(components) {
    const el = document.getElementById('refining-components');
    if (!el || !components) { if (el) el.innerHTML = '<span class="dim">&mdash;</span>'; return; }

    const ICONS = {
      wti_price: '&#x1F6E2;', brent_price: '&#x1F6E2;',
      gasoline_price: '&#x26FD;', heating_oil_price: '&#x1F525;',
    };

    let html = '';
    for (const [key, comp] of Object.entries(components)) {
      if (comp.value == null) continue;
      const valStr = comp.value_bbl
        ? `${comp.value.toFixed(3)} (${comp.value_bbl.toFixed(1)} $/bbl)`
        : `${comp.value.toFixed(2)} $/bbl`;
      const isInput = key.includes('wti') || key.includes('brent');
      const color = isInput ? '#ef4444' : '#22c55e';
      const icon = ICONS[key] || '';
      html += `<div style="padding:6px 0;border-bottom:1px solid rgba(255,255,255,.05)">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <span style="font-size:10px">${icon} ${comp.label}</span>
          <span style="font-size:11px;font-weight:600;color:${color}">${valStr}</span>
        </div>
        <div style="font-size:8px;color:var(--dim);margin-top:1px">${isInput ? 'COUT (input)' : 'REVENU (output)'}</div>
      </div>`;
    }
    el.innerHTML = html;
  },

  _renderRefiningStats(stats) {
    const el = document.getElementById('refining-stats');
    if (!el || !stats) { if (el) el.innerHTML = '<span class="dim">&mdash;</span>'; return; }

    let html = '';
    for (const [bench, s] of Object.entries(stats)) {
      const label = bench === 'wti' ? 'WTI' : 'Brent';
      const currentColor = s.current >= s.avg_90d ? '#22c55e' : '#ef4444';
      const delta = s.current - s.avg_90d;
      html += `<div style="margin-bottom:10px">
        <div style="font-size:11px;font-weight:600;margin-bottom:4px">${label} Crack Spread</div>
        <table style="width:100%;font-size:10px;border-collapse:collapse">
          <tr><td style="padding:2px 0">Actuel</td><td style="text-align:right;font-weight:700;color:${currentColor}">${s.current != null ? s.current.toFixed(2) : '--'} $/bbl</td></tr>
          <tr style="border-top:1px solid rgba(255,255,255,.05)"><td style="padding:2px 0">Moyenne 90j</td><td style="text-align:right">${s.avg_90d.toFixed(2)}</td></tr>
          <tr style="border-top:1px solid rgba(255,255,255,.05)"><td style="padding:2px 0">Min / Max</td><td style="text-align:right">${s.min_90d.toFixed(2)} / ${s.max_90d.toFixed(2)}</td></tr>
          <tr style="border-top:1px solid rgba(255,255,255,.05)"><td style="padding:2px 0">Delta vs moy.</td><td style="text-align:right;color:${delta >= 0 ? '#22c55e' : '#ef4444'}">${delta >= 0 ? '+' : ''}${delta.toFixed(2)}</td></tr>
        </table>
      </div>`;
    }
    el.innerHTML = html;
  },

  _renderRefiningCrackChart(history) {
    const canvas = document.getElementById('refining-crack-chart');
    if (!canvas || !history.length) return;
    if (this._crackChart) this._crackChart.destroy();

    const labels = history.map(h => h.date ? h.date.slice(5) : '');

    this._crackChart = new Chart(canvas, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'WTI ($/bbl)',
            data: history.map(h => h.wti),
            borderColor: '#ef4444',
            backgroundColor: 'rgba(239,68,68,.08)',
            borderWidth: 1.5, pointRadius: 0, tension: 0.3, fill: true,
            yAxisID: 'y',
          },
          {
            label: 'Brent ($/bbl)',
            data: history.map(h => h.brent),
            borderColor: '#f97316',
            borderWidth: 1.5, pointRadius: 0, tension: 0.3, fill: false,
            yAxisID: 'y',
          },
          {
            label: 'Crack WTI',
            data: history.map(h => h.crack_wti),
            borderColor: '#4aa3ff',
            backgroundColor: 'rgba(74,163,255,.1)',
            borderWidth: 2, pointRadius: 0, tension: 0.3, fill: true,
            yAxisID: 'y1',
          },
          {
            label: 'Crack Brent',
            data: history.map(h => h.crack_brent),
            borderColor: '#22c55e',
            borderWidth: 1.5, pointRadius: 0, tension: 0.3, fill: false,
            yAxisID: 'y1',
          },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { labels: { color: '#94a3b8', font: { size: 9 } } },
          tooltip: { titleFont: { size: 10 }, bodyFont: { size: 10 } },
        },
        scales: {
          x: { ticks: { color: '#64748b', font: { size: 8 }, maxTicksLimit: 12 }, grid: { color: 'rgba(255,255,255,.04)' } },
          y: {
            position: 'left',
            title: { display: true, text: 'Brut $/bbl', color: '#ef4444', font: { size: 9 } },
            ticks: { color: '#ef4444', font: { size: 9 } },
            grid: { color: 'rgba(255,255,255,.04)' },
          },
          y1: {
            position: 'right',
            title: { display: true, text: 'Crack $/bbl', color: '#4aa3ff', font: { size: 9 } },
            ticks: { color: '#4aa3ff', font: { size: 9 } },
            grid: { drawOnChartArea: false },
          },
        },
      },
    });
  },

  _renderRefiningProductsChart(history) {
    const canvas = document.getElementById('refining-products-chart');
    if (!canvas || !history.length) return;
    if (this._productsChart) this._productsChart.destroy();

    const labels = history.map(h => h.date ? h.date.slice(5) : '');

    this._productsChart = new Chart(canvas, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'WTI brut',
            data: history.map(h => h.wti),
            borderColor: '#ef4444', borderWidth: 1.5, pointRadius: 0, tension: 0.3,
          },
          {
            label: 'Essence ($/bbl)',
            data: history.map(h => h.gasoline_bbl),
            borderColor: '#22c55e', borderWidth: 1.5, pointRadius: 0, tension: 0.3,
          },
          {
            label: 'Fioul n\u00b02 ($/bbl)',
            data: history.map(h => h.heating_oil_bbl),
            borderColor: '#f97316', borderWidth: 1.5, pointRadius: 0, tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true, maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { labels: { color: '#94a3b8', font: { size: 9 } } },
          tooltip: { titleFont: { size: 10 }, bodyFont: { size: 10 } },
        },
        scales: {
          x: { ticks: { color: '#64748b', font: { size: 8 }, maxTicksLimit: 12 }, grid: { color: 'rgba(255,255,255,.04)' } },
          y: {
            ticks: { color: '#94a3b8', font: { size: 9 } },
            grid: { color: 'rgba(255,255,255,.04)' },
            title: { display: true, text: '$/bbl', color: '#94a3b8', font: { size: 9 } },
          },
        },
      },
    });
  },

  /* ── Régions : résumé capacité par zone ─────────────────────────── */
  _renderRefiningRegions(summary) {
    const el = document.getElementById('refining-regions');
    if (!el || !summary) return;

    const regions = Object.entries(summary).sort((a, b) => b[1].total_capacity - a[1].total_capacity);
    if (!regions.length) { el.innerHTML = '<span class="dim">Aucune donnée</span>'; return; }

    const maxCap = regions[0][1].total_capacity || 1;
    let html = '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:8px">';
    const regionColors = {
      'North America': '#3b82f6', 'Asia': '#ef4444', 'Europe': '#22c55e',
      'Middle East': '#eab308', 'South & Central America': '#a855f7',
      'Africa': '#f97316', 'Central Asia & Russia': '#06b6d4', 'Australasia': '#ec4899',
      'Unknown': '#64748b'
    };

    for (const [name, d] of regions) {
      const pct = d.total_capacity / maxCap * 100;
      const col = regionColors[name] || '#64748b';
      const capStr = d.total_capacity >= 1e6
        ? (d.total_capacity / 1e6).toFixed(1) + 'M'
        : d.total_capacity >= 1e3 ? (d.total_capacity / 1e3).toFixed(0) + 'K' : d.total_capacity;
      html += `<div style="background:rgba(255,255,255,.03);border-radius:4px;padding:8px">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px">
          <span style="color:${col};font-weight:600;font-size:11px">${name}</span>
          <span style="font-size:9px;color:var(--dim)">${d.count} raffineries</span>
        </div>
        <div style="background:rgba(255,255,255,.06);border-radius:2px;height:6px;overflow:hidden">
          <div style="width:${pct}%;height:100%;background:${col};border-radius:2px"></div>
        </div>
        <div style="display:flex;justify-content:space-between;margin-top:3px;font-size:9px;color:var(--dim)">
          <span>${capStr} bpd</span>
          <span>${(d.countries || []).length} pays</span>
        </div>
      </div>`;
    }
    html += '</div>';
    el.innerHTML = html;
  },

  /* ── Carte canvas : projection Mercator simplifiée ─────────────── */
  _renderRefiningMap(refineries) {
    const container = document.getElementById('refining-map');
    if (!container) return;

    const geoRefs = (refineries || []).filter(r => r.lat != null && r.lon != null);
    if (!geoRefs.length) {
      container.innerHTML = '<span class="dim" style="display:flex;align-items:center;justify-content:center;height:100%">Aucune raffinerie géolocalisée</span>';
      return;
    }

    container.innerHTML = '';
    const canvas = document.createElement('canvas');
    const W = container.clientWidth || 600;
    const H = container.clientHeight || 320;
    canvas.width = W; canvas.height = H;
    canvas.style.width = '100%'; canvas.style.height = '100%';
    container.appendChild(canvas);

    const ctx = canvas.getContext('2d');

    // Fond sombre + grille
    ctx.fillStyle = 'rgba(0,0,0,0.3)';
    ctx.fillRect(0, 0, W, H);

    // Projection simple equirectangulaire
    const pad = 20;
    const toX = lon => pad + (lon + 180) / 360 * (W - 2 * pad);
    const toY = lat => pad + (90 - lat) / 180 * (H - 2 * pad);

    // Grille
    ctx.strokeStyle = 'rgba(255,255,255,0.05)';
    ctx.lineWidth = 0.5;
    for (let lon = -180; lon <= 180; lon += 30) {
      ctx.beginPath(); ctx.moveTo(toX(lon), pad); ctx.lineTo(toX(lon), H - pad); ctx.stroke();
    }
    for (let lat = -60; lat <= 90; lat += 30) {
      ctx.beginPath(); ctx.moveTo(pad, toY(lat)); ctx.lineTo(W - pad, toY(lat)); ctx.stroke();
    }

    // Equateur
    ctx.strokeStyle = 'rgba(255,255,255,0.12)';
    ctx.beginPath(); ctx.moveTo(pad, toY(0)); ctx.lineTo(W - pad, toY(0)); ctx.stroke();

    // Labels axes
    ctx.fillStyle = 'rgba(255,255,255,0.2)';
    ctx.font = '8px monospace';
    ctx.fillText('0°', pad - 14, toY(0) + 3);
    ctx.fillText('60°N', pad - 14, toY(60) + 3);
    ctx.fillText('60°S', pad - 14, toY(-60) + 3);

    const regionColors = {
      'North America': '#3b82f6', 'Asia': '#ef4444', 'Europe': '#22c55e',
      'Middle East': '#eab308', 'South & Central America': '#a855f7',
      'Africa': '#f97316', 'Central Asia & Russia': '#06b6d4', 'Australasia': '#ec4899',
      'Unknown': '#64748b'
    };

    // Calculer taille relative a la capacite
    const maxCap = Math.max(...geoRefs.map(r => r.capacity_bpd || 0), 1);

    // Points
    const points = [];
    for (const ref of geoRefs) {
      const x = toX(ref.lon);
      const y = toY(ref.lat);
      const cap = ref.capacity_bpd || 0;
      const r = Math.max(2.5, Math.min(8, 2.5 + (cap / maxCap) * 5.5));
      const col = regionColors[ref.region] || '#64748b';
      const closed = ref.status === 'closed';

      ctx.globalAlpha = closed ? 0.3 : 0.7;
      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();

      if (closed) {
        ctx.strokeStyle = '#ef4444';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x - r, y - r); ctx.lineTo(x + r, y + r);
        ctx.stroke();
      }

      points.push({ x, y, r, ref });
    }
    ctx.globalAlpha = 1;

    // Légende
    ctx.font = '9px monospace';
    let lx = pad + 4, ly = H - pad - 8;
    for (const [name, col] of Object.entries(regionColors)) {
      if (name === 'Unknown') continue;
      ctx.fillStyle = col;
      ctx.fillRect(lx, ly, 8, 8);
      ctx.fillStyle = 'rgba(255,255,255,0.5)';
      ctx.fillText(name, lx + 11, ly + 7);
      lx += ctx.measureText(name).width + 20;
      if (lx > W - 100) { lx = pad + 4; ly -= 14; }
    }

    // Compteur
    ctx.fillStyle = 'rgba(255,255,255,0.4)';
    ctx.font = '10px monospace';
    ctx.fillText(`${geoRefs.length} raffineries géolocalisées`, W - pad - 180, pad + 12);

    // Tooltip au hover
    const tooltip = document.createElement('div');
    tooltip.style.cssText = 'position:absolute;display:none;background:rgba(0,0,0,.85);color:#e2e8f0;padding:6px 10px;border-radius:4px;font-size:10px;pointer-events:none;z-index:10;white-space:nowrap;font-family:monospace;border:1px solid rgba(255,255,255,.1)';
    container.appendChild(tooltip);

    canvas.addEventListener('mousemove', e => {
      const rect = canvas.getBoundingClientRect();
      const mx = (e.clientX - rect.left) * (W / rect.width);
      const my = (e.clientY - rect.top) * (H / rect.height);

      let hit = null;
      for (const p of points) {
        const dx = mx - p.x, dy = my - p.y;
        if (dx * dx + dy * dy <= (p.r + 3) * (p.r + 3)) { hit = p; break; }
      }

      if (hit) {
        const r = hit.ref;
        const cap = r.capacity_bpd ? r.capacity_bpd.toLocaleString() + ' bpd' : 'N/A';
        tooltip.innerHTML = `<b>${this._esc(r.name)}</b><br>${this._esc(r.operator || '')} &mdash; ${this._esc(r.country)}<br>Capacité : ${this._esc(cap)}${r.status === 'closed' ? '<br><span style="color:#ef4444">FERMÉE</span>' : ''}`;
        tooltip.style.display = 'block';
        tooltip.style.left = (e.clientX - rect.left + 12) + 'px';
        tooltip.style.top = (e.clientY - rect.top - 10) + 'px';
        canvas.style.cursor = 'crosshair';
      } else {
        tooltip.style.display = 'none';
        canvas.style.cursor = 'default';
      }
    });

    canvas.addEventListener('mouseleave', () => { tooltip.style.display = 'none'; });
  },

  /* ── Events RSS impactant les raffineries ──────────────────────── */
  _renderRefiningEvents(events, impactCount) {
    const el = document.getElementById('refining-events');
    const countEl = document.getElementById('refining-events-count');
    if (!el) return;

    if (countEl) {
      countEl.textContent = events && events.length
        ? `${events.length} événement${events.length > 1 ? 's' : ''} — ${impactCount || 0} avec impact`
        : '';
    }

    if (!events || !events.length) {
      el.innerHTML = '<span class="dim">Aucun événement récent lié aux raffineries</span>';
      return;
    }

    let html = '';
    for (const evt of events) {
      const impact = evt.has_impact;
      const border = impact ? 'border-left:3px solid #ef4444' : 'border-left:3px solid rgba(255,255,255,.1)';
      const badge = impact
        ? '<span style="background:#ef4444;color:#fff;padding:1px 5px;border-radius:2px;font-size:8px;margin-left:6px">IMPACT</span>'
        : '';
      const refNames = this._esc((evt.matched_refineries || []).join(', '));
      const keywords = this._esc((evt.matched_keywords || []).join(', '));
      const date = evt.published ? new Date(evt.published).toLocaleDateString('fr-FR', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';

      html += `<div style="padding:6px 8px;${border};margin-bottom:6px;background:rgba(255,255,255,.02);border-radius:0 4px 4px 0">
        <div style="display:flex;justify-content:space-between;align-items:start;gap:8px">
          <div style="flex:1">
            <div style="font-size:11px;color:#e2e8f0;font-weight:500">${this._esc(evt.title || '')}${badge}</div>
            <div style="font-size:9px;color:var(--dim);margin-top:2px">
              ${refNames ? '<span style="color:#4aa3ff">📍 ' + refNames + '</span>' : ''}
              ${keywords ? ' &mdash; <span style="color:#eab308">' + keywords + '</span>' : ''}
            </div>
          </div>
          <div style="font-size:8px;color:var(--dim);white-space:nowrap">${date}</div>
        </div>
        ${evt.source ? '<div style="font-size:8px;color:var(--dim);margin-top:2px">' + this._esc(evt.source) + '</div>' : ''}
      </div>`;
    }
    el.innerHTML = html;
  },

  _simUpdate() {
    const slider = document.getElementById('sim-crude-slider');
    const valEl = document.getElementById('sim-crude-val');
    const crackEl = document.getElementById('sim-crack-val');
    const labelEl = document.getElementById('sim-crack-label');
    const detailEl = document.getElementById('sim-detail');
    if (!slider || !crackEl) return;

    const crudePrice = parseFloat(slider.value);
    if (valEl) valEl.textContent = crudePrice.toFixed(2);

    // Utiliser les dernieres valeurs produits pour estimer la marge
    const data = this._simData;
    let gasoline = null, heatingOil = null;
    if (data && data.components) {
      gasoline = data.components.gasoline_price ? data.components.gasoline_price.value : null;
      heatingOil = data.components.heating_oil_price ? data.components.heating_oil_price.value : null;
    }

    if (gasoline != null && heatingOil != null) {
      const crack = (2 * gasoline + 1 * heatingOil) * 42 / 3 - crudePrice;
      crackEl.textContent = crack.toFixed(2);

      let color = '#4aa3ff', level = 'NORMALE';
      if (crack >= 35) { color = '#22c55e'; level = 'EXCEPTIONNELLE'; }
      else if (crack >= 25) { color = '#4ade80'; level = 'ELEVEE'; }
      else if (crack >= 15) { color = '#4aa3ff'; level = 'NORMALE'; }
      else if (crack >= 8) { color = '#eab308'; level = 'COMPRESSEE'; }
      else { color = '#ef4444'; level = 'CRITIQUE'; }

      crackEl.style.color = color;
      labelEl.innerHTML = `$/bbl &mdash; <span style="color:${color}">${level}</span>`;

      const revenue = (2 * gasoline + 1 * heatingOil) * 42 / 3;
      detailEl.innerHTML = `Revenu produits : <b>${revenue.toFixed(2)} $/bbl</b> &mdash; Co\u00fbt brut : <b>${crudePrice.toFixed(2)} $/bbl</b> &mdash; Marge : <b style="color:${color}">${crack.toFixed(2)} $/bbl</b><br>` +
        `<span style="font-size:8px">Essence NY : ${gasoline.toFixed(3)} $/gal &bull; Fioul n\u00b02 : ${heatingOil.toFixed(3)} $/gal &bull; Formule : (2\u00d7ess + 1\u00d7fioul) \u00d7 42 / 3 - brut</span>`;

      // Mettre a jour le slider initial avec le prix actuel
      if (data.components.wti_price && data.components.wti_price.value && !slider.dataset.initialized) {
        slider.value = data.components.wti_price.value;
        valEl.textContent = data.components.wti_price.value.toFixed(2);
        slider.dataset.initialized = '1';
        this._simUpdate();
      }
    } else {
      crackEl.textContent = '--';
      crackEl.style.color = '#64748b';
      labelEl.textContent = 'Donnees en attente';
      if (detailEl) detailEl.innerHTML = '';
    }
  },

};
