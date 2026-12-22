/**
 * Tendances Structurelles — cache-only
 * Lit /economic/api/macro/structural/overview
 */
const StructPage = {
  MACRO: '/economic/api/macro',
  _yieldChart: null,

  async refresh() {
    try {
      const r = await fetch(this.MACRO + '/structural/overview');
      const d = await r.json();
      if (!d.success) return;
      const s = d.sections;

      if (s.treasury_curve) this.renderYieldCurve(s.treasury_curve);
      if (s.labor_debt)     this.renderDebt(s.labor_debt);
      else document.getElementById('debt-content').innerHTML = '<div class="no-data">En attente du cache FRED...</div>';

      if (s.bankrate)       this.renderBankrate(s.bankrate);
      else document.getElementById('bankrate-content').innerHTML = '<div class="no-data">En attente...</div>';

      if (s.trade)          this.renderTrade(s.trade);
      else document.getElementById('trade-content').innerHTML = '<div class="no-data">En attente du cache FRED...</div>';

      if (s.property_prices && Object.keys(s.property_prices).length)
        this.renderProperty(s.property_prices);
      else document.getElementById('property-content').innerHTML = '<div class="no-data">En attente du cache BIS...</div>';

      if (s.strategic_materials && s.strategic_materials.length)
        this.renderMaterials(s.strategic_materials);
      else document.getElementById('materials-content').innerHTML = '<div class="no-data">En attente des donnees Flux Strategiques...</div>';

    } catch (e) {
      console.error('[STRUCT] Erreur:', e);
    }
  },

  // ── Yield Curve ─────────────────────────────────────
  renderYieldCurve(tc) {
    const maturities = [
      {key: 'DGS2', label: '2Y'},
      {key: 'DGS5', label: '5Y'},
      {key: 'DGS10', label: '10Y'},
      {key: 'DGS30', label: '30Y'},
    ];
    const labels = [];
    const values = [];
    for (const m of maturities) {
      const d = tc[m.key];
      if (d && d.latest_value != null) {
        labels.push(m.label);
        values.push(parseFloat(d.latest_value));
      }
    }
    if (!values.length) return;

    const canvas = document.getElementById('yield-chart');
    if (this._yieldChart) this._yieldChart.destroy();

    // Detect inversion
    const inverted = values.length >= 2 && values[0] > values[values.length - 1];
    const borderColor = inverted ? '#f87171' : 'rgba(100,240,200,.8)';
    const bgColor = inverted ? 'rgba(248,113,113,.1)' : 'rgba(100,240,200,.08)';

    this._yieldChart = new Chart(canvas, {
      type: 'line',
      data: {
        labels,
        datasets: [{
          label: 'Rendement (%)',
          data: values,
          borderColor,
          backgroundColor: bgColor,
          fill: true,
          borderWidth: 2.5,
          pointRadius: 5,
          pointBackgroundColor: borderColor,
          tension: 0.3,
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: { label: ctx => ctx.parsed.y.toFixed(2) + '%' }
          }
        },
        scales: {
          x: {
            ticks: { color: 'rgba(255,255,255,.5)', font: { family: 'monospace', size: 10 } },
            grid: { color: 'rgba(255,255,255,.06)' },
          },
          y: {
            ticks: {
              color: 'rgba(255,255,255,.5)',
              font: { family: 'monospace', size: 10 },
              callback: v => v.toFixed(1) + '%',
            },
            grid: { color: 'rgba(255,255,255,.06)' },
          },
        },
      },
    });

    // Spread annotation
    if (values.length >= 2) {
      const spread = ((values[values.length - 1] - values[0]) * 100).toFixed(0);
      const tag = inverted ? 'INVERSEE' : 'NORMALE';
      const color = inverted ? '#f87171' : '#4ade80';
      const container = canvas.parentElement;
      const badge = document.createElement('div');
      badge.style.cssText = 'position:absolute;top:8px;right:10px;font-family:var(--mono);font-size:10px;z-index:10;pointer-events:none;';
      badge.innerHTML = `<span style="color:${color};font-weight:700">${tag}</span> <span style="color:var(--dim)">Spread 2Y-30Y: ${spread} bps</span>`;
      container.appendChild(badge);
    }
  },

  // ── Debt & Labor ────────────────────────────────────
  renderDebt(ld) {
    const el = document.getElementById('debt-content');
    const rows = [];
    const labels = {
      GFDEGDQ188S: 'Dette / PIB',
      FYGFDPUN:    'Dette federale ($Md)',
      FDHBFIN:     'Dette secteur financier ($Md)',
      CES0500000003: 'Salaire horaire moyen ($)',
      ECIWAG:      'Indice cout emploi',
      ULCNFB:      'Cout unitaire travail',
    };

    const sections = [
      { title: 'DETTE FEDERALE', data: ld.debt || {} },
      { title: 'MARCHE DU TRAVAIL', data: ld.labor || {} },
    ];

    for (const sec of sections) {
      rows.push(`<tr><td colspan="3" style="color:var(--accent);font-size:9px;letter-spacing:.1em;padding:8px 6px 4px;border:none">${sec.title}</td></tr>`);
      for (const [key, d] of Object.entries(sec.data)) {
        if (!d || typeof d !== 'object') continue;
        rows.push(`<tr>
          <td style="color:var(--dim)">${labels[key] || key}</td>
          <td style="font-weight:700">${d.latest_value != null ? this._fmt(d.latest_value) : '—'}</td>
          <td style="color:var(--dim);font-size:9px">${d.latest_date || ''}</td>
        </tr>`);
      }
    }

    el.innerHTML = rows.length > 2
      ? `<table class="struct-table"><tbody>${rows.join('')}</tbody></table>`
      : '<div class="no-data">Pas de donnees dette/emploi</div>';
  },

  // ── Bankrate ────────────────────────────────────────
  renderBankrate(br) {
    const el = document.getElementById('bankrate-content');
    const labels = {
      CD6NRNJ:      'CD 6 mois',
      MMNRNJ:       'Money Market',
      DPRIME:       'Prime Rate',
      MORTGAGE30US: 'Hypotheque 30Y',
      MORTGAGE15US: 'Hypotheque 15Y',
      TERMCBCCALLNS:'Carte de credit',
    };
    const rows = [];
    for (const [key, d] of Object.entries(br)) {
      if (!d || typeof d !== 'object') continue;
      const val = d.latest_value;
      // Skip discontinued series (date before 2024)
      if (d.latest_date && d.latest_date < '2024') continue;
      rows.push(`<tr>
        <td style="color:var(--dim)">${labels[key] || key}</td>
        <td style="font-weight:700">${val != null ? parseFloat(val).toFixed(2) + '%' : '—'}</td>
        <td style="color:var(--dim);font-size:9px">${d.latest_date || ''}</td>
      </tr>`);
    }
    el.innerHTML = rows.length
      ? `<table class="struct-table"><tbody>${rows.join('')}</tbody></table>`
      : '<div class="no-data">Pas de donnees bankrate</div>';
  },

  // ── Trade Balance ───────────────────────────────────
  renderTrade(tr) {
    const el = document.getElementById('trade-content');
    // Two formats: restructured {balance, imports, exports, date} or raw FRED series {BOPGSTB: {...}}
    if (tr.balance != null || tr.imports != null) {
      // Restructured format from get_trade_balance()
      const items = [
        { label: 'Balance commerciale', val: tr.balance, key: 'balance' },
        { label: 'Importations', val: tr.imports, key: 'imports' },
        { label: 'Exportations', val: tr.exports, key: 'exports' },
      ];
      const cards = items.map(i => {
        const color = i.key === 'balance' ? (i.val < 0 ? '#f87171' : '#4ade80') : 'var(--text)';
        return `<div class="struct-kpi">
          <div class="struct-kpi-label">${i.label}</div>
          <div class="struct-kpi-val" style="color:${color}">${i.val != null ? this._fmt(i.val) : '—'}</div>
          <div class="struct-kpi-sub">${tr.date || ''} · $Md</div>
        </div>`;
      });
      el.innerHTML = `<div class="struct-kpi-row">${cards.join('')}</div>`;
    } else {
      // Raw FRED series format {BOPGSTB: {latest_value, latest_date}, ...}
      const labels = { BOPGSTB: 'Balance commerciale', IMPGS: 'Importations', EXPGS: 'Exportations' };
      const cards = [];
      for (const [key, d] of Object.entries(tr)) {
        if (!d || typeof d !== 'object') continue;
        const val = d.latest_value;
        const color = key === 'BOPGSTB' ? (val < 0 ? '#f87171' : '#4ade80') : 'var(--text)';
        cards.push(`<div class="struct-kpi">
          <div class="struct-kpi-label">${labels[key] || key}</div>
          <div class="struct-kpi-val" style="color:${color}">${val != null ? this._fmt(val) : '—'}</div>
          <div class="struct-kpi-sub">${d.latest_date || ''} · $Md</div>
        </div>`);
      }
      el.innerHTML = cards.length
        ? `<div class="struct-kpi-row">${cards.join('')}</div>`
        : '<div class="no-data">Pas de donnees trade</div>';
    }
  },

  // ── Property Prices ─────────────────────────────────
  renderProperty(pp) {
    const el = document.getElementById('property-content');
    const names = {
      FR:'France', DE:'Allemagne', US:'Etats-Unis', CN:'Chine',
      JP:'Japon', GB:'Royaume-Uni', AU:'Australie', BR:'Bresil',
    };
    const rows = [];
    for (const [code, d] of Object.entries(pp)) {
      if (!d || typeof d !== 'object') continue;
      const val = d.latest_value != null ? d.latest_value : d.value;
      const date = d.latest_date || d.date || '';
      const trend = val > 105 ? '#f87171' : val > 95 ? '#fbbf24' : '#4ade80';
      rows.push(`<tr>
        <td><a href="/economic/country/${code}" style="color:var(--accent);text-decoration:none">${names[code] || code}</a></td>
        <td style="font-weight:700;color:${trend}">${val != null ? parseFloat(val).toFixed(1) : '—'}</td>
        <td style="color:var(--dim);font-size:9px">${date}</td>
      </tr>`);
    }
    el.innerHTML = rows.length
      ? `<table class="struct-table"><thead><tr><th>PAYS</th><th>INDICE (100=2020)</th><th>DATE</th></tr></thead><tbody>${rows.join('')}</tbody></table>`
      : '<div class="no-data">Pas de donnees immobilier</div>';
  },

  // ── Strategic Materials ─────────────────────────────
  renderMaterials(mats) {
    const el = document.getElementById('materials-content');
    const rows = mats.map(m => {
      const risk = m.risk_score != null ? parseFloat(m.risk_score) : null;
      const dep = m.dependency_ratio != null ? parseFloat(m.dependency_ratio) : null;
      const riskColor = risk > 70 ? '#f87171' : risk > 40 ? '#fbbf24' : '#4ade80';
      const riskPct = risk != null ? Math.min(risk, 100) : 0;
      const bal = m.trade_balance != null ? this._fmt(m.trade_balance) : '—';

      return `<tr>
        <td style="font-weight:700;color:var(--text)">${m.material}</td>
        <td>${risk != null ? `<div style="display:flex;align-items:center;gap:6px">
          <div class="risk-bar" style="width:60px"><div class="risk-fill" style="width:${riskPct}%;background:${riskColor}"></div></div>
          <span style="font-size:10px;color:${riskColor};font-weight:700">${risk.toFixed(0)}</span>
          </div>` : '—'}</td>
        <td>${dep != null ? `<span style="font-weight:700;color:${dep > 70 ? '#f87171' : dep > 40 ? '#fbbf24' : '#4ade80'}">${dep.toFixed(0)}%</span>` : '—'}</td>
        <td style="color:var(--dim);font-size:10px">${bal}</td>
        <td>${m.risk_level ? `<span style="font-size:8px;font-family:var(--mono);padding:2px 6px;border-radius:3px;background:${riskColor}22;color:${riskColor};font-weight:700">${m.risk_level}</span>` : ''}</td>
      </tr>`;
    }).join('');

    el.innerHTML = `<table class="struct-table">
      <thead><tr><th>MATERIAU</th><th>RISQUE</th><th>DEPENDANCE</th><th>BALANCE (M$)</th><th>NIVEAU</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;
  },

  // ── Helpers ─────────────────────────────────────────
  _fmt(v) {
    if (v == null) return '—';
    v = parseFloat(v);
    if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(1) + 'T';
    if (Math.abs(v) >= 1e3) return (v / 1e3).toFixed(1) + 'Md';
    return v.toFixed(1);
  },
};
