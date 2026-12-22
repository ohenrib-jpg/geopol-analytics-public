// Vue Dashboard - Affiche les 14 materiaux strategiques
// Sections : KPIs + Producteurs + Alertes + Materiaux + Futures chinois

import * as api from '../api.js';

// Score absent : « — » (jamais 0 ; audit des données du 16/10/2026)
const fmtScore = (s) => (s === null || s === undefined) ? '—' : Math.round(s);

// Donnees statiques des producteurs (identiques a map.js)
const COUNTRY_COORDS = {
    CN: { name: 'Chine', flag: '\uD83C\uDDE8\uD83C\uDDF3' },
    US: { name: 'Etats-Unis', flag: '\uD83C\uDDFA\uD83C\uDDF8' },
    MM: { name: 'Myanmar', flag: '\uD83C\uDDF2\uD83C\uDDF2' },
    AU: { name: 'Australie', flag: '\uD83C\uDDE6\uD83C\uDDFA' },
    BR: { name: 'Bresil', flag: '\uD83C\uDDE7\uD83C\uDDF7' },
    NO: { name: 'Norvege', flag: '\uD83C\uDDF3\uD83C\uDDF4' },
    DE: { name: 'Allemagne', flag: '\uD83C\uDDE9\uD83C\uDDEA' },
    KZ: { name: 'Kazakhstan', flag: '\uD83C\uDDF0\uD83C\uDDFF' },
    UA: { name: 'Ukraine', flag: '\uD83C\uDDFA\uD83C\uDDE6' },
    BE: { name: 'Belgique', flag: '\uD83C\uDDE7\uD83C\uDDEA' },
    RU: { name: 'Russie', flag: '\uD83C\uDDF7\uD83C\uDDFA' },
    KR: { name: 'Coree du Sud', flag: '\uD83C\uDDF0\uD83C\uDDF7' },
    JP: { name: 'Japon', flag: '\uD83C\uDDEF\uD83C\uDDF5' },
    CA: { name: 'Canada', flag: '\uD83C\uDDE8\uD83C\uDDE6' },
    MA: { name: 'Maroc', flag: '\uD83C\uDDF2\uD83C\uDDE6' }
};

const MATERIALS_PRODUCERS = {
    NEODYMIUM:    { name: 'Neodymium',     producers: ['CN', 'US', 'MM'] },
    DYSPROSIUM:   { name: 'Dysprosium',    producers: ['CN', 'MM'] },
    TERBIUM:      { name: 'Terbium',       producers: ['CN'] },
    EUROPIUM:     { name: 'Europium',      producers: ['CN', 'US'] },
    LANTHANUM:    { name: 'Lanthanum',     producers: ['CN', 'US', 'AU'] },
    CERIUM:       { name: 'Cerium',        producers: ['CN', 'US', 'BR'] },
    PRASEODYMIUM: { name: 'Praseodymium',  producers: ['CN', 'US'] },
    SILICON:      { name: 'Silicon',       producers: ['CN', 'NO', 'BR', 'US'] },
    GALLIUM:      { name: 'Gallium',       producers: ['CN', 'DE', 'KZ', 'UA'] },
    GERMANIUM:    { name: 'Germanium',     producers: ['CN', 'BE', 'RU'] },
    INDIUM:       { name: 'Indium',        producers: ['CN', 'KR', 'JP', 'CA'] },
    ARSENIC:      { name: 'Arsenic',       producers: ['CN', 'MA', 'RU'] },
    SELENIUM:     { name: 'Selenium',      producers: ['JP', 'DE', 'BE', 'CN'] },
    TELLURIUM:    { name: 'Tellurium',     producers: ['CN', 'JP', 'US', 'BE'] }
};

/**
 * Rendu de la vue Dashboard
 */
export async function render(params, appState) {
    const region = appState.region || 'EU27';

    const container = document.createElement('div');
    container.className = 'flux-dashboard-view';

    container.innerHTML = `
        <div class="flux-dashboard-loading" style="text-align:center;padding:3rem;color:#94a3b8;">
            <div style="width:40px;height:40px;border:3px solid #334155;border-top-color:#f59e0b;border-radius:50%;animation:spin 1s linear infinite;margin:0 auto 1rem;"></div>
            <p style="margin:0;">Chargement du dashboard pour la region ${escapeHtml(region)}...</p>
            <style>@keyframes spin { to { transform: rotate(360deg); } }</style>
        </div>
    `;

    try {
        // Charger dashboard + futures + themes en parallele
        const [dashboardData, futuresData, themesResult] = await Promise.all([
            api.getDashboard(region),
            api.apiGet('/akshare/futures').catch(() => ({ success: false })),
            api.getThemes().catch(() => ({ themes: [] }))  // themes optionnels
        ]);

        if (!dashboardData.success) {
            throw new Error(dashboardData.error || 'Erreur de chargement du dashboard');
        }

        // Generer les alertes depuis les donnees de risque
        const riskAlerts = generateRiskAlerts(dashboardData.critical_materials || []);

        // Extraire les thèmes (si disponibles)
        const themes = themesResult.themes || [];

        container.innerHTML = '';
        container.appendChild(renderDashboardHeader(dashboardData));
        container.appendChild(renderSummaryCards(dashboardData.summary));
        container.appendChild(renderMiddleSection(dashboardData.critical_materials, riskAlerts, futuresData));
        container.appendChild(renderMaterialsGrid(dashboardData.critical_materials, region, themes));
        container.appendChild(renderDashboardFooter(dashboardData));

        const descEl = container.querySelector('#region-description');
        if (descEl && dashboardData.region_description) {
            descEl.textContent = dashboardData.region_description;
        }

        // Tenter de charger les alertes GDELT en arriere-plan
        loadGdeltAlertsAsync(container);

    } catch (error) {
        console.error('Erreur chargement vue dashboard:', error);
        container.innerHTML = `
            <div style="text-align:center;padding:3rem;">
                <div style="background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:12px;padding:2rem;max-width:500px;margin:0 auto;">
                    <h3 style="color:#f87171;margin:0 0 0.5rem 0;">Erreur de chargement</h3>
                    <p style="color:#94a3b8;margin:0 0 1rem 0;">${escapeHtml(error.message)}</p>
                    <button onclick="location.reload()" style="background:#334155;color:#e2e8f0;border:1px solid #475569;border-radius:8px;padding:0.5rem 1.25rem;cursor:pointer;">Reessayer</button>
                </div>
            </div>
        `;
    }

    return container;
}

/**
 * En-tete du dashboard
 */
function renderDashboardHeader(dashboardData) {
    const element = document.createElement('header');
    element.style.cssText = 'margin-bottom:1.5rem;padding:1rem 0;';

    element.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:1rem;">
            <div>
                <h1 style="color:#e2e8f0;font-size:1.5rem;font-weight:700;margin:0;">Dashboard Flux Strategiques</h1>
                <p style="color:#94a3b8;font-size:0.875rem;margin:0.25rem 0 0 0;">
                    Analyse des risques d'approvisionnement pour 14 materiaux strategiques
                </p>
            </div>
            <div style="display:flex;flex-direction:column;align-items:flex-end;gap:0.25rem;">
                <div style="display:flex;gap:1.5rem;">
                    <span style="color:#94a3b8;font-size:0.875rem;">
                        Region: <strong style="color:#f59e0b">${escapeHtml(dashboardData.region)}</strong>
                    </span>
                    <span style="color:#94a3b8;font-size:0.875rem;">
                        Materiaux analyses: <strong style="color:#e2e8f0">${dashboardData.materials_analyzed}</strong>
                    </span>
                </div>
                <p id="region-description" style="font-size:0.75rem;color:#94a3b8;margin:0;font-style:italic;text-align:right;">
                    ${escapeHtml(dashboardData.region_description || '')}
                </p>
            </div>
        </div>
    `;

    return element;
}

/**
 * Cartes KPI
 */
function renderSummaryCards(summary) {
    const element = document.createElement('div');
    element.style.cssText = 'display:grid;grid-template-columns:repeat(3,1fr);gap:1.5rem;margin-bottom:2rem;';

    const cardStyle = (borderColor) => `background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.8) 100%);border:1px solid #475569;border-radius:12px;padding:1.5rem;border-top:3px solid ${borderColor};`;
    const labelStyle = 'color:#94a3b8;font-size:0.75rem;text-transform:uppercase;letter-spacing:0.05em;margin:0;';
    const valueStyle = (color) => `font-size:2.5rem;font-weight:700;line-height:1;color:${color};margin:0.5rem 0 0 0;`;
    const descStyle = 'color:#64748b;font-size:0.8rem;margin:0.75rem 0 0 0;';
    const iconWrapStyle = (bg) => `width:3.5rem;height:3.5rem;border-radius:50%;background:${bg};display:flex;align-items:center;justify-content:center;`;

    element.innerHTML = `
        <div style="${cardStyle('#ef4444')}">
            <div style="display:flex;align-items:center;justify-content:space-between;">
                <div>
                    <p style="${labelStyle}">Materiaux Critiques</p>
                    <p style="${valueStyle('#f87171')}">${summary.critical_count || 0}</p>
                </div>
                <div style="${iconWrapStyle('rgba(239,68,68,0.2)')}">
                    <i class="fas fa-exclamation-triangle" style="color:#f87171;font-size:1.25rem;"></i>
                </div>
            </div>
            <p style="${descStyle}">Score &ge; 75</p>
        </div>

        <div style="${cardStyle('#f97316')}">
            <div style="display:flex;align-items:center;justify-content:space-between;">
                <div>
                    <p style="${labelStyle}">Risque Eleve</p>
                    <p style="${valueStyle('#fb923c')}">${summary.high_count || 0}</p>
                </div>
                <div style="${iconWrapStyle('rgba(249,115,22,0.2)')}">
                    <i class="fas fa-exclamation-circle" style="color:#fb923c;font-size:1.25rem;"></i>
                </div>
            </div>
            <p style="${descStyle}">Score 50-74</p>
        </div>

        <div style="${cardStyle('#eab308')}">
            <div style="display:flex;align-items:center;justify-content:space-between;">
                <div>
                    <p style="${labelStyle}">Score Moyen</p>
                    <p style="${valueStyle('#fbbf24')}">${summary.average_score ?? '—'}</p>
                </div>
                <div style="${iconWrapStyle('rgba(234,179,8,0.2)')}">
                    <i class="fas fa-chart-line" style="color:#fbbf24;font-size:1.25rem;"></i>
                </div>
            </div>
            <p style="${descStyle}">Tous materiaux</p>
        </div>
    `;

    return element;
}

/**
 * Section intermediaire : Producteurs (2/3) + Alertes (1/3)
 */
function renderMiddleSection(materials, alerts, futuresData) {
    const element = document.createElement('div');
    element.style.cssText = 'display:grid;grid-template-columns:2fr 1fr;gap:1.5rem;margin-bottom:2rem;';

    element.appendChild(renderProducersSection(materials));
    element.appendChild(renderAlertsSection(alerts, futuresData));

    return element;
}

/**
 * Section Producteurs - concentration par pays
 */
function renderProducersSection(materials) {
    const element = document.createElement('div');
    element.style.cssText = 'background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.8) 100%);border:1px solid #475569;border-radius:12px;padding:1.25rem;';

    // Calculer la concentration par pays
    const countryMaterials = {};
    for (const [code, data] of Object.entries(MATERIALS_PRODUCERS)) {
        for (const country of data.producers) {
            if (!countryMaterials[country]) countryMaterials[country] = [];
            countryMaterials[country].push(code);
        }
    }

    const sorted = Object.entries(countryMaterials)
        .sort((a, b) => b[1].length - a[1].length);

    // Trouver les scores moyens par pays depuis les donnees materiaux
    const materialScores = {};
    for (const mat of (materials || [])) {
        materialScores[mat.code] = mat.score ?? null;
    }

    const headerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:1rem;">
            <h2 style="color:#e2e8f0;font-size:1.1rem;font-weight:600;margin:0;">
                <i class="fas fa-globe-europe" style="color:#f59e0b;margin-right:0.5rem;"></i>
                Principaux Producteurs
            </h2>
            <span style="color:#64748b;font-size:0.75rem;">${Object.keys(countryMaterials).length} pays</span>
        </div>
    `;

    const rowsHTML = sorted.map(([countryCode, mats]) => {
        const country = COUNTRY_COORDS[countryCode];
        if (!country) return '';

        const pct = Math.round(mats.length / 14 * 100);
        const barColor = pct >= 80 ? '#ef4444' : pct >= 50 ? '#f97316' : pct >= 30 ? '#eab308' : '#22c55e';

        // Score moyen des materiaux produits par ce pays
        const avgScore = mats.reduce((sum, m) => sum + (materialScores[m] || 50), 0) / mats.length;
        const riskColor = getRiskColor(avgScore);

        // Noms des materiaux
        const matNames = mats.map(m => MATERIALS_PRODUCERS[m]?.name || m).slice(0, 4);
        const extra = mats.length > 4 ? ` +${mats.length - 4}` : '';

        return `
            <div style="display:flex;align-items:center;gap:0.75rem;padding:0.6rem 0;border-bottom:1px solid #334155;">
                <span style="font-size:1.25rem;width:2rem;text-align:center;">${country.flag}</span>
                <div style="flex:1;min-width:0;">
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.25rem;">
                        <span style="color:#e2e8f0;font-size:0.85rem;font-weight:500;">${escapeHtml(country.name)}</span>
                        <div style="display:flex;align-items:center;gap:0.5rem;">
                            <span style="color:${barColor};font-size:0.75rem;font-weight:600;">${mats.length} mat.</span>
                            <span style="color:${riskColor};font-size:0.7rem;background:${riskColor}15;padding:0.1rem 0.4rem;border-radius:4px;">${Math.round(avgScore)}</span>
                        </div>
                    </div>
                    <div style="width:100%;height:5px;border-radius:3px;background:#0f172a;margin-bottom:0.25rem;">
                        <div style="height:5px;border-radius:3px;width:${pct}%;background:${barColor};transition:width 0.5s;"></div>
                    </div>
                    <span style="color:#64748b;font-size:0.7rem;">${matNames.join(', ')}${extra}</span>
                </div>
            </div>
        `;
    }).join('');

    element.innerHTML = headerHTML + `<div style="max-height:350px;overflow-y:auto;">${rowsHTML}</div>`;

    return element;
}

/**
 * Section Alertes + Futures chinois
 */
function renderAlertsSection(alerts, futuresData) {
    const element = document.createElement('div');
    element.style.cssText = 'display:flex;flex-direction:column;gap:1.5rem;';

    // Panel alertes
    const alertsPanel = document.createElement('div');
    alertsPanel.id = 'dashboard-alerts-panel';
    alertsPanel.style.cssText = 'background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.8) 100%);border:1px solid #475569;border-radius:12px;padding:1.25rem;flex:1;';

    const alertsHeaderHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:0.75rem;">
            <h3 style="color:#e2e8f0;font-size:0.95rem;font-weight:600;margin:0;">
                <i class="fas fa-bell" style="color:#f59e0b;margin-right:0.5rem;"></i>
                Alertes Recentes
            </h3>
            <a href="/flux-strategiques/alerts" style="color:#f59e0b;font-size:0.75rem;text-decoration:none;"
               onclick="event.preventDefault();window.history.pushState({},'','/flux-strategiques/alerts');window.dispatchEvent(new PopStateEvent('popstate'));">
                Voir tout
            </a>
        </div>
    `;

    let alertsContentHTML = '';
    if (alerts.length === 0) {
        alertsContentHTML = `
            <div style="text-align:center;padding:1.5rem 0;color:#64748b;">
                <i class="fas fa-check-circle" style="color:#22c55e;font-size:1.5rem;margin-bottom:0.5rem;display:block;"></i>
                <p style="font-size:0.8rem;margin:0;">Aucune alerte critique</p>
            </div>
        `;
    } else {
        alertsContentHTML = `<div id="alerts-list" style="max-height:200px;overflow-y:auto;">` +
            alerts.slice(0, 5).map(alert => {
                const severityColor = alert.severity === 'critical' ? '#ef4444'
                    : alert.severity === 'high' ? '#f97316' : '#eab308';
                const icon = alert.severity === 'critical' ? 'exclamation-triangle'
                    : alert.severity === 'high' ? 'exclamation-circle' : 'info-circle';

                return `
                    <div style="display:flex;gap:0.5rem;padding:0.5rem 0;border-bottom:1px solid #334155;">
                        <i class="fas fa-${icon}" style="color:${severityColor};font-size:0.8rem;margin-top:0.15rem;flex-shrink:0;"></i>
                        <div style="min-width:0;">
                            <p style="color:#e2e8f0;font-size:0.8rem;margin:0;line-height:1.3;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(alert.title)}</p>
                            <div style="display:flex;gap:0.5rem;margin-top:0.15rem;">
                                <span style="color:${severityColor};font-size:0.65rem;font-weight:600;">${escapeHtml(alert.material)}</span>
                                <span style="color:#64748b;font-size:0.65rem;">${escapeHtml(alert.source)}</span>
                            </div>
                        </div>
                    </div>
                `;
            }).join('') + `</div>`;
    }

    alertsPanel.innerHTML = alertsHeaderHTML + alertsContentHTML;
    element.appendChild(alertsPanel);

    // Panel futures chinoises (si donnees disponibles)
    if (futuresData && futuresData.success && futuresData.data) {
        element.appendChild(renderFuturesPanel(futuresData.data));
    }

    return element;
}

/**
 * Panel des futures chinoises pertinentes
 */
function renderFuturesPanel(futuresPayload) {
    const futures = futuresPayload.futures || [];

    // Filtrer les futures pertinentes pour les materiaux strategiques
    const strategicCommodities = ['copper', 'aluminum', 'nickel', 'ferrosilicon', 'lithium_carbonate', 'tin', 'zinc', 'lead'];
    const relevant = futures.filter(f => strategicCommodities.includes(f.commodity));

    if (relevant.length === 0) return document.createElement('div');

    const panel = document.createElement('div');
    panel.style.cssText = 'background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.8) 100%);border:1px solid #475569;border-radius:12px;padding:1.25rem;';

    const headerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:0.75rem;">
            <h3 style="color:#e2e8f0;font-size:0.95rem;font-weight:600;margin:0;">
                <i class="fas fa-chart-area" style="color:#3b82f6;margin-right:0.5rem;"></i>
                Futures Chinoises
            </h3>
            <span style="color:#64748b;font-size:0.65rem;">AKShare</span>
        </div>
    `;

    const rowsHTML = relevant.slice(0, 5).map(f => {
        const changeColor = f.change_percent > 0 ? '#22c55e' : f.change_percent < 0 ? '#ef4444' : '#94a3b8';
        const arrow = f.change_percent > 0 ? '\u25B2' : f.change_percent < 0 ? '\u25BC' : '\u25AC';
        const name = f.name || f.name_en || f.commodity;

        return `
            <div style="display:flex;justify-content:space-between;align-items:center;padding:0.4rem 0;border-bottom:1px solid #334155;">
                <span style="color:#e2e8f0;font-size:0.8rem;">${escapeHtml(name)}</span>
                <div style="display:flex;align-items:center;gap:0.5rem;">
                    <span style="color:#e2e8f0;font-size:0.8rem;font-weight:500;">${f.price ? f.price.toLocaleString() : '--'}</span>
                    <span style="color:${changeColor};font-size:0.7rem;font-weight:600;">${arrow} ${Math.abs(f.change_percent || 0).toFixed(2)}%</span>
                </div>
            </div>
        `;
    }).join('');

    panel.innerHTML = headerHTML + rowsHTML;
    return panel;
}

/**
 * Genere des alertes a partir des scores de risque des materiaux
 */
function generateRiskAlerts(materials) {
    const alerts = [];

    for (const mat of materials) {
        const score = mat.score ?? null;          // absent : aucune alerte inventée
        const indicators = mat.indicators || {};

        if (score >= 80) {
            alerts.push({
                severity: 'critical',
                title: `${mat.name || mat.code} - Score critique (${fmtScore(score)}/100)`,
                material: mat.code,
                source: 'Analyse',
                note: mat.region_note || ''
            });
        } else if (score >= 70 && indicators.trade_dependency >= 90) {
            alerts.push({
                severity: 'high',
                title: `${mat.name || mat.code} - Dependance import. extreme (${Math.round(indicators.trade_dependency)}%)`,
                material: mat.code,
                source: 'Indicateurs'
            });
        } else if (score >= 75) {
            alerts.push({
                severity: 'high',
                title: `${mat.name || mat.code} - Risque eleve (${fmtScore(score)}/100)`,
                material: mat.code,
                source: 'Analyse'
            });
        }

        if (indicators.hhi >= 95) {
            alerts.push({
                severity: 'high',
                title: `${mat.name || mat.code} - Concentration HHI extreme (${Math.round(indicators.hhi)})`,
                material: mat.code,
                source: 'HHI'
            });
        }
    }

    // Trier par severite
    const severityOrder = { critical: 0, high: 1, warning: 2 };
    alerts.sort((a, b) => (severityOrder[a.severity] || 9) - (severityOrder[b.severity] || 9));

    return alerts;
}

/**
 * Charge les alertes GDELT en arriere-plan et met a jour le panel
 */
async function loadGdeltAlertsAsync(container) {
    const alertsList = container.querySelector('#alerts-list');
    if (!alertsList) return;

    const criticalMaterials = ['NEODYMIUM', 'GALLIUM', 'LITHIUM', 'GERMANIUM'];
    const gdeltAlerts = [];

    for (const code of criticalMaterials) {
        try {
            const data = await api.getGdeltAlerts(code, { hours: 72 });
            if (data.success && data.alerts && data.alerts.length > 0) {
                for (const a of data.alerts.slice(0, 2)) {
                    gdeltAlerts.push({
                        severity: a.severity >= 9 ? 'critical' : a.severity >= 7 ? 'high' : 'warning',
                        title: a.description || a.event_type || 'Alerte GDELT',
                        material: code,
                        source: 'GDELT'
                    });
                }
            }
        } catch (e) {
            // GDELT peut etre indisponible - on continue
        }
    }

    if (gdeltAlerts.length > 0) {
        // Ajouter les alertes GDELT en haut du panel
        const newHTML = gdeltAlerts.slice(0, 3).map(alert => {
            const severityColor = alert.severity === 'critical' ? '#ef4444'
                : alert.severity === 'high' ? '#f97316' : '#eab308';
            return `
                <div style="display:flex;gap:0.5rem;padding:0.5rem 0;border-bottom:1px solid #334155;">
                    <i class="fas fa-satellite-dish" style="color:${severityColor};font-size:0.8rem;margin-top:0.15rem;flex-shrink:0;"></i>
                    <div style="min-width:0;">
                        <p style="color:#e2e8f0;font-size:0.8rem;margin:0;line-height:1.3;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(alert.title)}</p>
                        <div style="display:flex;gap:0.5rem;margin-top:0.15rem;">
                            <span style="color:${severityColor};font-size:0.65rem;font-weight:600;">${escapeHtml(alert.material)}</span>
                            <span style="color:#3b82f6;font-size:0.65rem;">GDELT</span>
                        </div>
                    </div>
                </div>
            `;
        }).join('');

        alertsList.insertAdjacentHTML('afterbegin', newHTML);
    }
}

/**
 * Grille des materiaux (14 materiaux)
 */
function renderMaterialsGrid(materials, region, themes = []) {
    const element = document.createElement('div');
    element.className = 'flux-materials-grid';

    const RARE_EARTHS = ['NEODYMIUM','DYSPROSIUM','TERBIUM','EUROPIUM','LANTHANUM','CERIUM','PRASEODYMIUM'];
    const rareCount = materials.filter(m => RARE_EARTHS.includes(m.code)).length;
    const semiCount = materials.length - rareCount;

    const header = document.createElement('div');
    header.style.cssText = 'margin-bottom:1.5rem;';
    const filterBtnStyle = 'padding:0.4rem 1rem;border-radius:6px;font-size:0.8rem;font-weight:500;cursor:pointer;border:1px solid #475569;transition:all 0.2s;';
    const filterActiveStyle = filterBtnStyle + 'background:#f59e0b;color:white;border-color:#f59e0b;';
    const filterInactiveStyle = filterBtnStyle + 'background:transparent;color:#94a3b8;';

    // Générer les boutons de filtre
    let filterButtonsHTML = '';

    // Si on a des thèmes dynamiques, les utiliser
    if (themes.length > 0) {
        // Filtrer pour ne garder que les thèmes "rare_earth" et "semiconductor"
        const fluxThemes = themes.filter(t =>
            t.id === 'rare_earth' || t.id === 'semiconductor'
        );

        // Bouton "Tous" toujours en premier
        filterButtonsHTML += `
            <button class="flux-filter-btn active" data-category="all" style="${filterActiveStyle}">
                Tous (${materials.length})
            </button>
        `;

        // Boutons pour chaque thème Flux Strategiques
        fluxThemes.forEach(theme => {
            const count = (theme.keywords || []).length;
            const isActive = '';  // par défaut inactif
            filterButtonsHTML += `
                <button class="flux-filter-btn" data-category="${theme.id}" style="${filterInactiveStyle}">
                    ${escapeHtml(theme.name)} (${count})
                </button>
            `;
        });
    } else {
        // Fallback: boutons codés en dur
        filterButtonsHTML += `
            <button class="flux-filter-btn active" data-category="all" style="${filterActiveStyle}">
                Tous (${materials.length})
            </button>
            <button class="flux-filter-btn" data-category="rare_earth" style="${filterInactiveStyle}">
                Terres Rares (${rareCount})
            </button>
            <button class="flux-filter-btn" data-category="semiconductor" style="${filterInactiveStyle}">
                Semi-conducteurs (${semiCount})
            </button>
        `;
    }

    header.innerHTML = `
        <h2 style="color:#e2e8f0;font-size:1.25rem;font-weight:600;margin:0 0 1rem 0;">Materiaux Strategiques</h2>
        <div style="display:flex;flex-wrap:wrap;gap:0.5rem;">
            ${filterButtonsHTML}
        </div>
    `;

    const grid = document.createElement('div');
    grid.className = 'flux-materials-grid__content';
    grid.style.cssText = 'display:grid;grid-template-columns:repeat(3,1fr);gap:1.5rem;';

    materials.forEach(material => {
        grid.appendChild(renderMaterialCard(material, region));
    });

    element.appendChild(header);
    element.appendChild(grid);

    setTimeout(() => {
        element.querySelectorAll('.flux-filter-btn').forEach(btn => {
            btn.addEventListener('click', function() {
                element.querySelectorAll('.flux-filter-btn').forEach(b => {
                    b.classList.remove('active');
                    b.style.background = 'transparent';
                    b.style.color = '#94a3b8';
                    b.style.borderColor = '#475569';
                });
                this.classList.add('active');
                this.style.background = '#f59e0b';
                this.style.color = 'white';
                this.style.borderColor = '#f59e0b';

                const category = this.dataset.category;
                grid.querySelectorAll('.flux-material-card').forEach(card => {
                    card.style.display = (category === 'all' || card.dataset.category === category) ? 'block' : 'none';
                });
            });
        });
    }, 100);

    return element;
}

/**
 * Carte individuelle pour un materiau
 */
function renderMaterialCard(material, region) {
    const element = document.createElement('div');
    element.className = 'flux-material-card';
    const RARE_EARTH_CODES = ['NEODYMIUM','DYSPROSIUM','TERBIUM','EUROPIUM','LANTHANUM','CERIUM','PRASEODYMIUM'];
    element.dataset.category = RARE_EARTH_CODES.includes(material.code) ? 'rare_earth' : 'semiconductor';

    const score = material.score ?? null;
    const riskColor = getRiskColor(score);
    const riskLevel = getRiskLevel(score);
    const indicators = material.indicators || {};
    const hasIndicators = indicators.hhi || indicators.geopolitical_risk || indicators.price_volatility || indicators.trade_dependency;

    // Producteurs pour ce materiau
    const prodData = MATERIALS_PRODUCERS[material.code];
    const prodFlags = prodData ? prodData.producers.map(c => COUNTRY_COORDS[c]?.flag || c).join(' ') : '';

    element.innerHTML = `
        <div style="border:1px solid #475569;border-radius:10px;padding:1rem;background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.6) 100%);transition:border-color 0.2s;cursor:default;"
             onmouseover="this.style.borderColor='rgba(245,158,11,0.4)'" onmouseout="this.style.borderColor='#475569'">
            <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:0.75rem;">
                <div>
                    <h3 style="font-weight:600;color:#e2e8f0;font-size:1.05rem;margin:0;">${escapeHtml(material.name || material.code)}</h3>
                    <p style="color:#64748b;font-size:0.8rem;margin:0.15rem 0 0 0;">${escapeHtml(material.code)}</p>
                </div>
                <div style="text-align:right;">
                    <div style="font-size:1.75rem;font-weight:700;color:${riskColor};line-height:1;">${fmtScore(score)}</div>
                    <span style="font-size:0.7rem;padding:0.1rem 0.5rem;border-radius:4px;background:${riskColor}15;color:${riskColor};">
                        ${riskLevel}
                    </span>
                </div>
            </div>

            ${hasIndicators ? renderIndicatorBars(indicators) : ''}

            ${prodFlags ? `
            <div style="margin-top:0.5rem;display:flex;align-items:center;gap:0.35rem;">
                <span style="color:#64748b;font-size:0.65rem;">Prod.:</span>
                <span style="font-size:0.85rem;letter-spacing:0.1rem;">${prodFlags}</span>
            </div>
            ` : ''}

            ${material.region_note ? `
            <div style="margin-top:0.4rem;font-size:0.7rem;color:#94a3b8;font-style:italic;line-height:1.3;">${escapeHtml(material.region_note)}</div>
            ` : ''}

            <div style="font-size:0.6rem;color:#475569;margin-top:0.4rem;display:flex;align-items:center;gap:0.25rem;">
                <i class="fas fa-database" style="font-size:0.55rem;"></i>
                ${material.data_source_detail === 'static_regional' ? 'Donnees regionales' : 'Catalogue global'}
            </div>

            <div style="margin-top:0.75rem;">
                <button class="flux-material-card__btn" data-material="${material.code}" data-region="${region}"
                        style="width:100%;padding:0.5rem;background:#334155;border:1px solid #475569;color:#e2e8f0;border-radius:6px;font-size:0.8rem;cursor:pointer;transition:background 0.2s;"
                        onmouseover="this.style.background='#475569'" onmouseout="this.style.background='#334155'">
                    <i class="fas fa-chart-bar" style="margin-right:0.35rem;"></i>Voir le detail
                </button>
            </div>
        </div>
    `;

    setTimeout(() => {
        const btn = element.querySelector('.flux-material-card__btn');
        if (btn) {
            btn.addEventListener('click', function() {
                window.history.pushState({}, '', `/flux-strategiques/material/${this.dataset.material}?region=${this.dataset.region}`);
                window.dispatchEvent(new PopStateEvent('popstate'));
            });
        }
    }, 100);

    return element;
}

/**
 * Barres d'indicateurs pour une carte materiau
 */
function renderIndicatorBars(indicators) {
    const bars = [];
    const items = [
        { key: 'hhi', label: 'Concentration', val: indicators.hhi },
        { key: 'geopolitical_risk', label: 'Risque geo.', val: indicators.geopolitical_risk },
        { key: 'price_volatility', label: 'Volatilite', val: indicators.price_volatility },
        { key: 'trade_dependency', label: 'Dep. import.', val: indicators.trade_dependency }
    ];

    for (const item of items) {
        if (item.val == null) continue;
        const color = getIndicatorColor(item.val);
        bars.push(`
            <div style="font-size:0.8rem;">
                <div style="display:flex;justify-content:space-between;margin-bottom:0.15rem;">
                    <span style="color:#94a3b8;">${item.label}</span>
                    <span style="font-weight:500;color:${color};">${Math.round(item.val)}%</span>
                </div>
                <div style="width:100%;height:5px;border-radius:3px;background:#0f172a;">
                    <div style="height:5px;border-radius:3px;width:${Math.min(item.val, 100)}%;background:${color};"></div>
                </div>
            </div>
        `);
    }

    return `<div style="display:flex;flex-direction:column;gap:0.35rem;">${bars.join('')}</div>`;
}

/**
 * Pied de page
 */
function renderDashboardFooter(dashboardData) {
    const element = document.createElement('footer');
    element.style.cssText = 'margin-top:2rem;padding-top:1.5rem;border-top:1px solid #334155;';

    element.innerHTML = `
        <div style="text-align:center;color:#64748b;font-size:0.8rem;">
            <p style="margin:0;">Donnees mises a jour quotidiennement &bull; Derniere actualisation: ${new Date().toLocaleString('fr-FR')}</p>
            <p style="margin:0.25rem 0 0 0;">Sources: World Bank, Eurostat, GDELT, AKShare, Yahoo Finance</p>
        </div>
    `;

    return element;
}

// Utilitaires

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = String(str);
    return div.innerHTML;
}

function getRiskColor(score) {
    if (score === null || score === undefined) return '#64748b';  // absent : jamais « Faible » par défaut
    if (score >= 75) return '#ef4444';
    if (score >= 50) return '#f97316';
    if (score >= 25) return '#eab308';
    return '#22c55e';
}

function getIndicatorColor(value) {
    if (value === null || value === undefined) return '#64748b';  // absent : jamais « Faible » par défaut
    if (value >= 80) return '#ef4444';
    if (value >= 60) return '#f97316';
    if (value >= 40) return '#eab308';
    return '#22c55e';
}

function getRiskLevel(score) {
    if (score === null || score === undefined) return 'Inconnu';  // absent : jamais « Faible » par défaut
    if (score >= 75) return 'Critique';
    if (score >= 50) return 'Eleve';
    if (score >= 25) return 'Modere';
    return 'Faible';
}

export default { render };
