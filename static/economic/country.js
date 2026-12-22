/**
 * Fiche Pays — agrégation macro IMF/BIS/Eurostat/FRED
 * Lit une seule route API : /economic/api/macro/country/<code>/summary
 */
const CountryPage = {
  code: '',
  MACRO: '/economic/api/macro',

  COUNTRY_NAMES: {
    FR:'France', DE:'Allemagne', US:'Etats-Unis', CN:'Chine', JP:'Japon',
    GB:'Royaume-Uni', BR:'Bresil', IN:'Inde', RU:'Russie', AU:'Australie',
    SA:'Arabie Saoudite', KR:'Coree du Sud', MX:'Mexique', CA:'Canada',
    IT:'Italie', ES:'Espagne', NL:'Pays-Bas', PL:'Pologne', TR:'Turquie',
    ID:'Indonesie', TH:'Thailande', ZA:'Afrique du Sud', EG:'Egypte',
    NG:'Nigeria', AR:'Argentine', CL:'Chili', CO:'Colombie', PH:'Philippines',
    VN:'Vietnam', MY:'Malaisie', PK:'Pakistan', BD:'Bangladesh', TW:'Taiwan',
  },

  async init(code) {
    this.code = code;
    const name = this.COUNTRY_NAMES[code] || code;
    document.getElementById('country-name').textContent = name;
    document.getElementById('country-flag').src = `/static/images/flags/${code.toLowerCase()}.png`;
    document.title = `${name} (${code}) — GEOPOL`;

    try {
      const r = await fetch(`${this.MACRO}/country/${code}/summary`);
      const d = await r.json();
      if (!d.success) {
        document.getElementById('country-content').innerHTML =
          `<div class="country-panel country-full"><div class="no-data">Aucune donnee disponible pour ${code}</div></div>`;
        return;
      }
      this.render(d.sections);
    } catch (e) {
      document.getElementById('country-content').innerHTML =
        `<div class="country-panel country-full"><div class="no-data">Erreur de chargement: ${e.message}</div></div>`;
    }
  },

  render(sections) {
    if (sections.weo) this.renderWEO(sections.weo);
    else document.getElementById('weo-content').innerHTML = '<div class="no-data">Pas de donnees IMF WEO</div>';

    if (sections.bis) this.renderBIS(sections.bis);
    else document.getElementById('bis-content').innerHTML = '<div class="no-data">Pas de donnees BIS</div>';

    if (sections.bonds) this.renderBonds(sections.bonds);
    else document.getElementById('panel-bonds').style.display = 'none';

    if (sections.eurostat) {
      document.getElementById('panel-eurostat').style.display = '';
      this.renderEurostat(sections.eurostat);
    }

    if (sections.fred) {
      document.getElementById('panel-fred').style.display = '';
      this.renderFRED(sections.fred);
    }
  },

  // ── WEO ──────────────────────────────────────────────
  renderWEO(weo) {
    const cards = [];
    const map = {
      gdp_growth:      { label: 'PIB Croissance',    unit: '%', icon: '📊' },
      inflation:       { label: 'Inflation',          unit: '%', icon: '📈' },
      current_account: { label: 'Balance Courante',   unit: '% PIB', icon: '⚖️' },
    };
    for (const [key, meta] of Object.entries(map)) {
      const entry = weo[key];
      if (!entry) continue;
      const val = entry.value != null ? entry.value : entry.current;
      const date = entry.date || '';
      const color = key === 'inflation' ? (val > 3 ? '#f87171' : val > 2 ? '#fbbf24' : '#4ade80')
                  : key === 'gdp_growth' ? (val > 2 ? '#4ade80' : val > 0 ? '#fbbf24' : '#f87171')
                  : '#94a3b8';
      cards.push(`<div class="kpi-card">
        <div class="kpi-label">${meta.label}</div>
        <div class="kpi-value" style="color:${color}">${val != null ? val.toFixed(1) : '—'}${meta.unit}</div>
        <div class="kpi-sub">${date}</div>
      </div>`);

      // Next year forecast if available
      if (entry.next != null) {
        cards.push(`<div class="kpi-card">
          <div class="kpi-label">${meta.label} (prev.)</div>
          <div class="kpi-value" style="color:var(--dim)">${entry.next.toFixed(1)}${meta.unit}</div>
          <div class="kpi-sub">Prevision</div>
        </div>`);
      }
    }
    document.getElementById('weo-content').innerHTML = cards.length
      ? `<div class="kpi-row">${cards.join('')}</div>`
      : '<div class="no-data">Donnees WEO indisponibles</div>';
  },

  // ── BIS ──────────────────────────────────────────────
  renderBIS(bis) {
    const el = document.getElementById('bis-content');
    const rows = [];
    const labels = {
      credit_gap:      { label: 'Credit Gap',        unit: 'pp',  desc: 'Ecart credit/PIB vs tendance — signal Bale III' },
      reer:            { label: 'Taux Change Reel',   unit: 'idx', desc: 'REER effectif reel (100=2020)' },
      property_prices: { label: 'Prix Immobilier',    unit: 'idx', desc: 'Indice prix immobilier residentiels' },
      credit_total:    { label: 'Credit Total',       unit: '% PIB', desc: 'Credit total au secteur non financier' },
    };

    for (const [key, meta] of Object.entries(labels)) {
      const d = bis[key];
      if (!d) continue;
      // Can be {value, date, unit} (multi-country) or full series object
      const val = d.latest_value != null ? d.latest_value : d.value;
      const date = d.latest_date || d.date || '';
      const unit = d.unit || meta.unit;

      let color = 'var(--text)';
      if (key === 'credit_gap') {
        color = val > 2 ? '#f87171' : val > 0 ? '#fbbf24' : '#4ade80';
      }

      rows.push(`<tr>
        <td style="color:var(--dim);font-size:9px" title="${meta.desc}">${meta.label}</td>
        <td style="font-weight:700;color:${color}">${val != null ? (typeof val === 'number' ? val.toFixed(1) : val) : '—'}</td>
        <td style="color:var(--dim)">${unit}</td>
        <td style="color:var(--dim);font-size:9px">${date}</td>
      </tr>`);

      // Sparkline if observations available
      if (d.observations && d.observations.length > 3) {
        const canvasId = `spark-${key}`;
        rows.push(`<tr><td colspan="4"><div class="spark-container"><canvas id="${canvasId}"></canvas></div></td></tr>`);
        requestAnimationFrame(() => this.drawSparkline(canvasId, d.observations));
      }
    }

    el.innerHTML = rows.length
      ? `<table class="country-table"><thead><tr><th>INDICATEUR</th><th>VALEUR</th><th>UNITE</th><th>DATE</th></tr></thead><tbody>${rows.join('')}</tbody></table>`
      : '<div class="no-data">Pas de donnees BIS</div>';
  },

  // ── Bonds ────────────────────────────────────────────
  renderBonds(bonds) {
    const el = document.getElementById('bonds-content');
    let html = '';

    if (bonds.yield_10y != null) {
      html += `<div class="kpi-row" style="margin-bottom:8px">
        <div class="kpi-card">
          <div class="kpi-label">Rendement 10Y</div>
          <div class="kpi-value">${bonds.yield_10y.toFixed(2)}%</div>
        </div>
      </div>`;
    }

    if (bonds.summary && bonds.summary.length) {
      html += bonds.summary.map(s =>
        `<div style="font-size:10px;font-family:var(--mono);color:var(--text);padding:3px 0;border-bottom:1px solid rgba(255,255,255,.04)">
          <span style="color:var(--dim)">${s.label||''}</span>
          <span style="font-weight:700;margin-left:6px">${s.value != null ? s.value.toFixed(2)+'%' : '—'}</span>
        </div>`
      ).join('');
    }

    if (bonds.signals && bonds.signals.length) {
      html += '<div style="margin-top:8px">';
      html += bonds.signals.map(s =>
        `<span class="signal-badge" style="background:${s.color||'rgba(100,240,200,.15)'};color:${s.color ? '#fff' : 'var(--accent)'}">${s.badge||s.signal}</span>`
      ).join('');
      html += '</div>';
    }

    el.innerHTML = html || '<div class="no-data">Pas d\'obligations</div>';
  },

  // ── Eurostat ─────────────────────────────────────────
  renderEurostat(eurostat) {
    const el = document.getElementById('eurostat-content');
    const indicators = eurostat.indicators || eurostat;
    const rows = [];
    for (const [key, d] of Object.entries(indicators)) {
      if (!d || typeof d !== 'object') continue;
      const val = d.value;
      const name = d.indicator_name || key;
      const unit = d.unit || '';
      const period = d.period || '';
      const change = d.change_percent;
      rows.push(`<tr>
        <td style="color:var(--dim)" title="${d.description||''}">${name}</td>
        <td style="font-weight:700">${val != null ? (typeof val === 'number' ? val.toFixed(1) : val) : '—'} <span style="font-size:8px;color:var(--dim)">${unit}</span></td>
        <td style="color:var(--dim);font-size:9px">${period}</td>
        <td>${change != null ? `<span style="color:${change>=0?'#4ade80':'#f87171'};font-size:9px">${change>=0?'+':''}${change.toFixed(1)}%</span>` : ''}</td>
      </tr>`);
      // Sparkline from historical series
      if (d.historical && d.historical.length > 3) {
        const canvasId = `spark-eu-${key}`;
        rows.push(`<tr><td colspan="4"><div class="spark-container"><canvas id="${canvasId}"></canvas></div></td></tr>`);
        const obs = d.historical.map(h => ({date: h.period, value: h.value}));
        requestAnimationFrame(() => this.drawSparkline(canvasId, obs));
      }
    }
    el.innerHTML = rows.length
      ? `<table class="country-table"><thead><tr><th>INDICATEUR</th><th>VALEUR</th><th>PERIODE</th><th>VAR.</th></tr></thead><tbody>${rows.join('')}</tbody></table>`
      : '<div class="no-data">Pas de donnees Eurostat</div>';
  },

  // ── FRED (US) ────────────────────────────────────────
  renderFRED(fred) {
    const el = document.getElementById('fred-content');
    const rows = [];
    const labels = {
      VIXCLS: 'VIX', DCPF3M: 'Papier commercial financier 3 mois', DTB3: 'T-bill 3 mois', T10Y2Y: 'Spread 10Y-2Y',
      FEDFUNDS: 'Fed Funds', GDP: 'PIB', UNRATE: 'Chomage', CPIAUCSL: 'CPI',
      DGS2: 'Treasury 2Y', DGS5: 'Treasury 5Y', DGS10: 'Treasury 10Y', DGS30: 'Treasury 30Y',
    };

    // Flatten nested structure
    const flat = {};
    for (const [, group] of Object.entries(fred)) {
      if (!group || typeof group !== 'object') continue;
      for (const [k, v] of Object.entries(group)) {
        if (v && typeof v === 'object' && v.latest_value != null) {
          flat[k] = v;
        }
      }
    }

    for (const [key, d] of Object.entries(flat)) {
      rows.push(`<tr>
        <td style="color:var(--dim)">${labels[key]||key}</td>
        <td style="font-weight:700">${typeof d.latest_value === 'number' ? d.latest_value.toFixed(2) : d.latest_value}</td>
        <td style="color:var(--dim);font-size:9px">${d.latest_date||''}</td>
      </tr>`);
    }

    el.innerHTML = rows.length
      ? `<table class="country-table"><thead><tr><th>SERIE</th><th>VALEUR</th><th>DATE</th></tr></thead><tbody>${rows.join('')}</tbody></table>`
      : '<div class="no-data">Pas de donnees FRED</div>';
  },

  // ── Sparkline Chart.js ───────────────────────────────
  drawSparkline(canvasId, observations) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const sorted = [...observations].sort((a,b) => (a.date||'').localeCompare(b.date||''));
    const labels = sorted.map(o => o.date || '');
    const data = sorted.map(o => o.value);

    new Chart(canvas, {
      type: 'line',
      data: {
        labels,
        datasets: [{
          data,
          borderColor: 'rgba(100,240,200,.7)',
          backgroundColor: 'rgba(100,240,200,.08)',
          fill: true,
          borderWidth: 1.5,
          pointRadius: 0,
          tension: 0.3,
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { enabled: false } },
        scales: {
          x: { display: false },
          y: { display: false },
        },
      }
    });
  },
};
