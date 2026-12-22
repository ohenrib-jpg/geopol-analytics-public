// Vue Matériau - Affichage détaillé d'un matériau stratégique

import * as api from '../api.js';

// Score absent : « — » (jamais 0 ; audit des données du 16/10/2026)
const fmtScore = (s) => (s === null || s === undefined) ? '—' : Math.round(s);

// ── Cache sessionStorage (TTL 15 min) ────────────────────────
const RISK_CACHE_TTL = 15 * 60 * 1000;

function _getCache(key) {
    try {
        const raw = sessionStorage.getItem(key);
        if (!raw) return null;
        const { ts, data } = JSON.parse(raw);
        if (Date.now() - ts > RISK_CACHE_TTL) { sessionStorage.removeItem(key); return null; }
        return data;
    } catch { return null; }
}

function _setCache(key, data) {
    try { sessionStorage.setItem(key, JSON.stringify({ ts: Date.now(), data })); } catch {}
}

// ── Skeleton EMMA-style ───────────────────────────────────────
function _skeletonBox(id, msg = '') {
    return `<div id="${id}" style="
        background:rgba(10,16,28,0.7);border:1px solid rgba(100,240,200,0.08);
        border-radius:6px;padding:1.25rem;margin-bottom:1rem;min-height:60px;
        display:flex;align-items:center;justify-content:center;
    "><span style="color:#64f0c8;font-size:0.75rem;letter-spacing:0.08em;opacity:0.7;">⟳ ${msg}</span></div>`;
}

/**
 * Rendu de la vue Matériau
 * @param {object} params - Paramètres de la vue
 * @param {string} params.materialCode - Code du matériau (optionnel)
 * @param {object} appState - État global de l'application
 * @returns {Promise<HTMLElement>} Élément DOM de la vue
 */
export async function render(params, appState) {
    const materialCode = params.materialCode;
    const region = appState.region || 'EU27';

    const container = document.createElement('div');
    container.className = 'flux-material-view';
    container.style.cssText = 'padding:1rem;max-width:900px;margin:0 auto;';

    if (!materialCode) {
        return await renderMaterialSelector(container, region);
    }

    // ── Afficher les squelettes immédiatement ──────────────────
    container.innerHTML =
        _skeletonBox('mat-header', `Chargement ${materialCode}…`) +
        _skeletonBox('mat-risk',   'Calcul du score de risque en cours…') +
        _skeletonBox('mat-indicators', 'Chargement des indicateurs…') +
        _skeletonBox('mat-producers',  'Producteurs…') +
        _skeletonBox('mat-alerts',     'Récupération alertes GDELT…') +
        _skeletonBox('mat-sources',    '');

    // ── Helpers DOM ────────────────────────────────────────────
    const _replace = (id, el) => { const s = container.querySelector('#' + id); if (s && el) s.replaceWith(el); };
    const _remove  = (id)     => { const s = container.querySelector('#' + id); if (s) s.remove(); };

    // ── Cache pour le score de risque ─────────────────────────
    const cacheKey = `flux_risk_${materialCode}_${region}`;
    const cachedRisk = _getCache(cacheKey);

    // ── Lancer les 3 requêtes indépendamment ──────────────────
    const matP   = api.getMaterial(materialCode).catch(() => ({ success: false }));
    const riskP  = cachedRisk
        ? Promise.resolve(cachedRisk)
        : api.getMaterialRisk(materialCode, region).catch(() => ({ success: false }));
    const alertP = api.getGdeltAlerts(materialCode, { region, hours: 72 }).catch(() => ({ success: false }));

    // ── Métadonnées : rapide ~200ms ────────────────────────────
    matP.then(mat => {
        const matInfo = mat.success ? mat.material : { code: materialCode, name: materialCode };
        _replace('mat-header', renderMaterialHeader(matInfo,
            { risk_score: 0, risk_color: '#64f0c8', risk_label: '…' }));
    });

    // ── Score de risque : lent ou cache ───────────────────────
    riskP.then(risk => {
        if (risk && risk.success) {
            if (!cachedRisk) _setCache(cacheKey, risk);
            // Mettre à jour l'en-tête avec le vrai score (si matP déjà résolu)
            matP.then(mat => {
                const matInfo = mat.success ? mat.material : { code: materialCode, name: materialCode };
                const headerEl = container.querySelector('.flux-material-header');
                if (headerEl) headerEl.replaceWith(renderMaterialHeader(matInfo, risk));
            });
            _replace('mat-risk',       renderRiskScore(risk));
            _replace('mat-indicators', renderIndicators(risk.indicators));
            _replace('mat-producers',  renderProducers(risk.indicators?.concentration?.producers || []));
        } else {
            const errEl = document.createElement('div');
            errEl.style.cssText = 'color:#f87171;background:rgba(239,68,68,0.08);border:1px solid rgba(239,68,68,0.2);border-radius:6px;padding:1rem;margin-bottom:1rem;font-size:0.8rem;';
            errEl.textContent = '⚠ Score de risque indisponible — APIs externes non accessibles.';
            _replace('mat-risk', errEl);
            _remove('mat-indicators');
            _remove('mat-producers');
        }
    });

    // ── Alertes GDELT ─────────────────────────────────────────
    alertP.then(alerts => {
        _replace('mat-alerts', renderAlerts(alerts.success ? alerts.alerts || [] : []));
    });

    // ── Sources : après settlement des deux ───────────────────
    Promise.allSettled([matP, riskP, alertP]).then(([matR, riskR, alertR]) => {
        _replace('mat-sources', renderSources(
            matR.value   || { success: false },
            riskR.value  || { success: false },
            alertR.value || { success: false }
        ));
    });

    // Retourner IMMÉDIATEMENT le container avec les squelettes
    return container;
}

/**
 * En-tête du matériau avec titre et métadonnées
 */
function renderMaterialHeader(materialData, riskData) {
    const element = document.createElement('div');
    element.className = 'flux-material-header';

    const materialName = materialData?.name || materialData?.code || 'Matériau inconnu';
    const materialCategory = translateCategory(materialData?.category) || 'Non classé';

    element.innerHTML = `
        <div class="flux-material-header__main">
            <h1 class="flux-material-header__title">${materialName}</h1>
            <span class="flux-material-header__category">${materialCategory}</span>
        </div>
        <div class="flux-material-header__meta">
            <span class="flux-material-header__code">Code: ${materialData?.code || 'N/A'}</span>
            <span class="flux-material-header__update">
                Dernière mise à jour: ${riskData.updated_at || 'N/A'}
            </span>
        </div>
    `;

    return element;
}

/**
 * Jauge de risque avec score et catégorie
 */
function renderRiskScore(riskData) {
    const element = document.createElement('div');
    element.className = 'flux-risk-score';

    const score = riskData.risk_score ?? null;
    const category = riskData.risk_category || 'UNKNOWN';
    const color = riskData.risk_color || '#666';
    const label = riskData.risk_label || 'Inconnu';

    // Calculer l'angle pour le cercle de progression (score sur 100)
    const progress = ((score ?? 0) / 100) * 360;

    element.innerHTML = `
        <div class="flux-risk-score__container">
            <div class="flux-risk-score__gauge">
                <div class="flux-risk-score__circle">
                    <svg viewBox="0 0 100 100" class="flux-risk-score__svg">
                        <circle cx="50" cy="50" r="45" class="flux-risk-score__bg"></circle>
                        <circle cx="50" cy="50" r="45" class="flux-risk-score__progress"
                                stroke="${color}"
                                stroke-dasharray="${progress}, 360"></circle>
                    </svg>
                    <div class="flux-risk-score__value" style="color: ${color}">
                        ${fmtScore(score)}
                    </div>
                </div>
            </div>
            <div class="flux-risk-score__info">
                <h2 class="flux-risk-score__title">Score de risque stratégique</h2>
                <div class="flux-risk-score__category" style="color: ${color}">
                    ${label} (${category})
                </div>
                <p class="flux-risk-score__description">
                    Ce score représente le niveau de risque d'approvisionnement pour ce matériau.
                    Plus le score est élevé, plus le risque est important.
                </p>
            </div>
        </div>
    `;

    return element;
}

/**
 * Indicateurs détaillés avec contributions
 */
function renderIndicators(indicators) {
    const element = document.createElement('div');
    element.className = 'flux-indicators';

    // Définir l'ordre et les labels des indicateurs
    const weights = { concentration: 25, geopolitical: 25, price_volatility: 20, trade_dependency: 15, media_intelligence: 15 };
    const indicatorConfig = [
        { key: 'concentration', label: 'Concentration', description: 'Dépendance à un nombre limité de producteurs' },
        { key: 'geopolitical', label: 'Risque géopolitique', description: 'Tensions politiques dans les régions productrices' },
        { key: 'price_volatility', label: 'Volatilité des prix', description: 'Instabilité des marchés financiers' },
        { key: 'trade_dependency', label: 'Dépendance commerciale', description: 'Exposition aux chaînes d\'approvisionnement' },
        { key: 'media_intelligence', label: 'Intelligence médiatique', description: 'Couverture GDELT et signaux médiatiques' }
    ];

    let indicatorsHTML = '';
    for (const config of indicatorConfig) {
        const indicator = indicators?.[config.key] || {};
        const score = indicator.risk_score ?? indicator.weighted_risk_score ?? null;
        const contribution = weights[config.key] || 0;
        const trend = indicator.trend || 'stable';

        indicatorsHTML += `
            <div class="flux-indicator">
                <div class="flux-indicator__header">
                    <h3 class="flux-indicator__title">${config.label}</h3>
                    <span class="flux-indicator__score">${fmtScore(score)}/100</span>
                </div>
                <p class="flux-indicator__description">${config.description}</p>
                <div class="flux-indicator__progress">
                    <div class="flux-indicator__bar" style="width: ${score ?? 0}%;"></div>
                </div>
                <div class="flux-indicator__footer">
                    <span class="flux-indicator__contribution">Contribue à ${contribution}% du score global</span>
                    <span class="flux-indicator__trend flux-indicator__trend--${trend}">
                        ${getTrendIcon(trend)} ${trend}
                    </span>
                </div>
            </div>
        `;
    }

    element.innerHTML = `
        <h2 class="flux-section-title">Décomposition du risque</h2>
        <div class="flux-indicators__grid">
            ${indicatorsHTML}
        </div>
    `;

    return element;
}

/**
 * Liste des producteurs principaux
 */
function renderProducers(producers) {
    const element = document.createElement('div');
    element.className = 'flux-producers';

    if (!producers || producers.length === 0) {
        element.innerHTML = `
            <h2 class="flux-section-title">Producteurs</h2>
            <p class="flux-no-data">Aucune donnée de production disponible.</p>
        `;
        return element;
    }

    // Trier par part de marché décroissante
    const sortedProducers = [...producers].sort((a, b) => (b.share || 0) - (a.share || 0));

    let producersHTML = '';
    for (const producer of sortedProducers) {
        const share = producer.share ? Math.round(producer.share * 100) : null;
        const riskScore = producer.risk_score ?? null;
        const riskColor = getRiskColor(riskScore);

        producersHTML += `
            <div class="flux-producer">
                <div class="flux-producer__info">
                    <span class="flux-producer__country">${producer.country || 'Inconnu'}</span>
                    <span class="flux-producer__share">${share === null ? '—' : share + '%'} du marché</span>
                </div>
                <div class="flux-producer__risk">
                    <span class="flux-producer__risk-score" style="color: ${riskColor}">
                        Risque: ${fmtScore(riskScore)}/100
                    </span>
                </div>
            </div>
        `;
    }

    element.innerHTML = `
        <h2 class="flux-section-title">Producteurs principaux</h2>
        <div class="flux-producers__list">
            ${producersHTML}
        </div>
    `;

    return element;
}

/**
 * Alertes GDELT récentes
 */
function renderAlerts(alerts) {
    const element = document.createElement('div');
    element.className = 'flux-alerts';

    if (!alerts || alerts.length === 0) {
        element.innerHTML = `
            <h2 class="flux-section-title">Alertes récentes (GDELT)</h2>
            <p class="flux-no-data">Aucune alerte géopolitique récente.</p>
        `;
        return element;
    }

    // Limiter à 5 alertes maximum
    const recentAlerts = alerts.slice(0, 5);

    let alertsHTML = '';
    for (const alert of recentAlerts) {
        const date = alert.date ? new Date(alert.date).toLocaleDateString('fr-FR') : 'Date inconnue';
        const eventType = alert.event_type || 'Événement';
        const location = alert.location || 'Lieu inconnu';
        const severity = alert.severity || 0;
        const impact = alert.impact || 'inconnu';
        const icon = getAlertIcon(eventType);

        alertsHTML += `
            <div class="flux-alert">
                <div class="flux-alert__icon">${icon}</div>
                <div class="flux-alert__content">
                    <div class="flux-alert__header">
                        <span class="flux-alert__date">${date}</span>
                        <span class="flux-alert__type">${eventType}</span>
                        <span class="flux-alert__severity">Sévérité: ${severity}/10</span>
                    </div>
                    <p class="flux-alert__location">${location}</p>
                    <p class="flux-alert__impact">Impact estimé: <strong>${impact}</strong></p>
                </div>
            </div>
        `;
    }

    element.innerHTML = `
        <h2 class="flux-section-title">Alertes récentes (72 dernières heures)</h2>
        <div class="flux-alerts__list">
            ${alertsHTML}
        </div>
        ${alerts.length > 5 ? `<p class="flux-alerts__more">+ ${alerts.length - 5} autres alertes</p>` : ''}
    `;

    return element;
}

/**
 * Sources des données
 */
function renderSources(materialData, riskData, alertsData) {
    const element = document.createElement('div');
    element.className = 'flux-sources';

    element.innerHTML = `
        <h2 class="flux-section-title">Sources des données</h2>
        <div class="flux-sources__list">
            <div class="flux-source">
                <span class="flux-source__name">Informations matériau:</span>
                <span class="flux-source__value">${materialData.source || 'Base de données interne'}</span>
            </div>
            <div class="flux-source">
                <span class="flux-source__name">Analyse de risque:</span>
                <span class="flux-source__value">${riskData.source || 'Agrégation multi-sources'}</span>
            </div>
            <div class="flux-source">
                <span class="flux-source__name">Alertes géopolitiques:</span>
                <span class="flux-source__value">${alertsData.source || 'GDELT Project'}</span>
            </div>
            <div class="flux-source">
                <span class="flux-source__name">Dernière mise à jour:</span>
                <span class="flux-source__value">${new Date().toLocaleString('fr-FR')}</span>
            </div>
        </div>
        <p class="flux-sources__disclaimer">
            Les données sont mises à jour quotidiennement. Les scores de risque sont calculés automatiquement
            et doivent être interprétés comme des indicateurs, non comme des prévisions.
        </p>
    `;

    return element;
}

// Fonctions utilitaires

function translateCategory(category) {
    const translations = {
        'rare_earth': 'Terre rare',
        'light_ree': 'Terre rare légère',
        'heavy_ree': 'Terre rare lourde',
        'semiconductor': 'Semi-conducteur',
        'critical_metal': 'Métal critique',
        'strategic_mineral': 'Minéral stratégique'
    };
    return translations[category] || category;
}

function getTrendIcon(trend) {
    const icons = {
        'up': '↗',
        'down': '↘',
        'stable': '→'
    };
    return icons[trend] || '→';
}

function getRiskColor(score) {
    if (score === null || score === undefined) return '#64748b';  // absent : jamais « Faible » par défaut
    if (score >= 75) return '#ef4444';
    if (score >= 50) return '#f97316';
    if (score >= 25) return '#eab308';
    return '#22c55e';
}

function getAlertIcon(eventType) {
    const lowerType = eventType.toLowerCase();
    if (lowerType.includes('conflict') || lowerType.includes('war')) return '⚔️';
    if (lowerType.includes('protest') || lowerType.includes('manifestation')) return '📢';
    if (lowerType.includes('sanction') || lowerType.includes('embargo')) return '🚫';
    if (lowerType.includes('agreement') || lowerType.includes('treaty')) return '🤝';
    return '📰';
}

/**
 * Liste de sélection de matériaux (quand aucun code n'est fourni)
 */
async function renderMaterialSelector(container, region) {
    try {
        const resp = await fetch(`/flux-strategiques/api/dashboard?region=${region}&mode=fast`);
        const data = await resp.json();
        const materials = data.critical_materials || [];

        const RARE_EARTHS = ['NEODYMIUM','DYSPROSIUM','TERBIUM','EUROPIUM','LANTHANUM','CERIUM','PRASEODYMIUM'];

        container.innerHTML = '';
        const header = document.createElement('div');
        header.style.cssText = 'margin-bottom:1.5rem;';
        header.innerHTML = `
            <h1 style="color:#e2e8f0;font-size:1.5rem;font-weight:700;margin:0;">Sélectionner un matériau</h1>
            <p style="color:#94a3b8;font-size:0.875rem;margin:0.25rem 0 0 0;">Cliquez sur un matériau pour voir son analyse détaillée</p>
        `;
        container.appendChild(header);

        const grid = document.createElement('div');
        grid.style.cssText = 'display:grid;grid-template-columns:repeat(2,1fr);gap:1rem;';

        materials.forEach(m => {
            const score = m.score ?? null;
            const color = getRiskColor(score);
            const type = RARE_EARTHS.includes(m.code) ? 'Terre rare' : 'Semi-conducteur';
            const typeColor = RARE_EARTHS.includes(m.code) ? '#a78bfa' : '#38bdf8';

            const card = document.createElement('div');
            card.style.cssText = `background:linear-gradient(135deg,#1e293b,rgba(30,41,59,0.8));border:1px solid #475569;border-radius:12px;padding:1.25rem;cursor:pointer;transition:all 0.2s;border-left:4px solid ${color};`;
            card.innerHTML = `
                <div style="display:flex;justify-content:space-between;align-items:center;">
                    <div>
                        <h3 style="color:#e2e8f0;font-size:1rem;font-weight:600;margin:0;">${m.name || m.code}</h3>
                        <span style="color:${typeColor};font-size:0.75rem;">${type}</span>
                    </div>
                    <div style="text-align:right;">
                        <div style="color:${color};font-size:1.5rem;font-weight:700;">${fmtScore(score)}</div>
                        <span style="color:${color};font-size:0.7rem;">${m.category || ''}</span>
                    </div>
                </div>
                <div style="margin-top:0.75rem;display:flex;gap:1rem;font-size:0.8rem;color:#94a3b8;">
                    ${m.indicators?.hhi ? `<span>HHI: ${Math.round(m.indicators.hhi)}%</span>` : ''}
                    ${m.indicators?.geopolitical_risk ? `<span>Géo: ${Math.round(m.indicators.geopolitical_risk)}%</span>` : ''}
                    ${m.indicators?.price_volatility ? `<span>Vol: ${Math.round(m.indicators.price_volatility)}%</span>` : ''}
                </div>
            `;
            card.addEventListener('mouseenter', () => { card.style.borderColor = '#f59e0b'; card.style.transform = 'translateY(-2px)'; });
            card.addEventListener('mouseleave', () => { card.style.borderColor = '#475569'; card.style.borderLeftColor = color; card.style.transform = 'none'; });
            card.addEventListener('click', () => {
                window.history.pushState({}, '', `/flux-strategiques/material/${m.code}`);
                window.dispatchEvent(new PopStateEvent('popstate'));
            });
            grid.appendChild(card);
        });

        container.appendChild(grid);
    } catch (e) {
        container.innerHTML = `<p style="color:#f87171;padding:2rem;">Erreur chargement liste: ${e.message}</p>`;
    }
    return container;
}

/**
 * Vue statique d'un matériau (fallback si APIs indisponibles)
 */
function renderStaticMaterialView(materialCode, region) {
    const el = document.createElement('div');
    el.innerHTML = `
        <div style="padding:1.5rem;">
            <h1 style="color:#e2e8f0;font-size:1.5rem;font-weight:700;margin:0 0 0.5rem 0;">${materialCode}</h1>
            <p style="color:#94a3b8;margin:0 0 1.5rem 0;">Les données détaillées ne sont pas disponibles actuellement (APIs externes indisponibles).</p>
            <div style="background:#1e293b;border:1px solid #475569;border-radius:8px;padding:1rem;">
                <p style="color:#fbbf24;margin:0;">Les APIs de données (World Bank, yFinance, GDELT) ne répondent pas.
                Les scores du Dashboard sont calculés à partir du catalogue statique.</p>
            </div>
            <button style="margin-top:1rem;padding:0.5rem 1rem;background:#f59e0b;color:white;border:none;border-radius:6px;cursor:pointer;font-weight:500;"
                    onclick="window.history.pushState({},'','/flux-strategiques/material');window.dispatchEvent(new PopStateEvent('popstate'))">
                Retour à la liste
            </button>
        </div>
    `;
    return el;
}

// Export par défaut
export default { render };