// Vue Alertes - Alertes geopolitiques et risques sur materiaux strategiques

import * as api from '../api.js';

// Couleurs du theme
const COLORS = {
    text: '#e2e8f0',
    textMuted: '#94a3b8',
    textDark: '#64748b',
    bg: '#0f172a',
    bgCard: '#1e293b',
    border: '#334155',
    borderLight: '#475569',
    red: '#ef4444',
    redLight: '#f87171',
    orange: '#f97316',
    orangeLight: '#fb923c',
    yellow: '#eab308',
    yellowLight: '#fbbf24',
    green: '#22c55e',
    greenLight: '#4ade80',
    amber: '#f59e0b',
    blue: '#3b82f6'
};

/**
 * Rendu de la vue Alertes
 */
export async function render(params, appState) {
    const materialCode = params.materialCode || null;
    const region = appState.region || 'EU27';

    const container = document.createElement('div');
    container.style.cssText = 'padding:0;';

    // En-tete
    container.appendChild(renderHeader(materialCode, region));

    // Conteneur pour les alertes
    const alertsContainer = document.createElement('div');
    alertsContainer.id = 'flux-alerts-container';
    container.appendChild(alertsContainer);

    // Charger les alertes
    await loadAndRenderAlerts(alertsContainer, materialCode, region, { hours: 72 });

    // Brancher les filtres
    setupFilters(container, alertsContainer, materialCode, region);

    return container;
}

/**
 * En-tete avec titre et filtres inline
 */
function renderHeader(materialCode, region) {
    const element = document.createElement('div');
    element.style.cssText = 'margin-bottom:1.5rem;';

    const title = materialCode
        ? `Alertes strategiques - ${materialCode}`
        : 'Alertes strategiques - Tous les materiaux';

    const selectStyle = `
        background:#1e293b;
        color:#e2e8f0;
        border:1px solid #475569;
        border-radius:8px;
        padding:0.5rem 0.75rem;
        font-size:0.85rem;
        cursor:pointer;
        outline:none;
        min-width:130px;
    `.replace(/\n/g, '');

    const labelStyle = 'color:#94a3b8;font-size:0.75rem;text-transform:uppercase;letter-spacing:0.05em;margin:0 0 0.25rem 0;display:block;';

    element.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:1rem;margin-bottom:1.5rem;">
            <div>
                <h1 style="color:#e2e8f0;font-size:1.5rem;font-weight:700;margin:0;">${title}</h1>
                <p style="color:#94a3b8;font-size:0.875rem;margin:0.25rem 0 0 0;">
                    Surveillance multi-sources (GDELT, RSS, Prix) des evenements impactant les chaines d'approvisionnement
                </p>
            </div>
            <div style="display:flex;align-items:center;gap:0.5rem;">
                <span style="color:#94a3b8;font-size:0.8rem;">Region:</span>
                <span style="color:#f59e0b;font-weight:600;font-size:0.9rem;">${region}</span>
            </div>
        </div>

        <div style="display:flex;gap:1rem;align-items:flex-end;flex-wrap:wrap;padding:1rem;background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.6) 100%);border:1px solid #334155;border-radius:12px;">
            <div>
                <label style="${labelStyle}">Periode</label>
                <select id="alert-period" style="${selectStyle}">
                    <option value="24">24 heures</option>
                    <option value="72" selected>72 heures</option>
                    <option value="168">7 jours</option>
                    <option value="720">30 jours</option>
                </select>
            </div>
            <div>
                <label style="${labelStyle}">Materiau</label>
                <select id="alert-material" style="${selectStyle}">
                    <option value="">Tous</option>
                    <optgroup label="Terres Rares">
                        <option value="NEODYMIUM" ${materialCode === 'NEODYMIUM' ? 'selected' : ''}>Neodymium</option>
                        <option value="DYSPROSIUM" ${materialCode === 'DYSPROSIUM' ? 'selected' : ''}>Dysprosium</option>
                        <option value="TERBIUM" ${materialCode === 'TERBIUM' ? 'selected' : ''}>Terbium</option>
                        <option value="EUROPIUM" ${materialCode === 'EUROPIUM' ? 'selected' : ''}>Europium</option>
                        <option value="LANTHANUM" ${materialCode === 'LANTHANUM' ? 'selected' : ''}>Lanthanum</option>
                        <option value="CERIUM" ${materialCode === 'CERIUM' ? 'selected' : ''}>Cerium</option>
                        <option value="PRASEODYMIUM" ${materialCode === 'PRASEODYMIUM' ? 'selected' : ''}>Praseodymium</option>
                    </optgroup>
                    <optgroup label="Semi-conducteurs">
                        <option value="SILICON" ${materialCode === 'SILICON' ? 'selected' : ''}>Silicon</option>
                        <option value="GALLIUM" ${materialCode === 'GALLIUM' ? 'selected' : ''}>Gallium</option>
                        <option value="GERMANIUM" ${materialCode === 'GERMANIUM' ? 'selected' : ''}>Germanium</option>
                        <option value="INDIUM" ${materialCode === 'INDIUM' ? 'selected' : ''}>Indium</option>
                        <option value="ARSENIC" ${materialCode === 'ARSENIC' ? 'selected' : ''}>Arsenic</option>
                        <option value="SELENIUM" ${materialCode === 'SELENIUM' ? 'selected' : ''}>Selenium</option>
                        <option value="TELLURIUM" ${materialCode === 'TELLURIUM' ? 'selected' : ''}>Tellurium</option>
                    </optgroup>
                    <optgroup label="Metaux critiques">
                        <option value="LITHIUM" ${materialCode === 'LITHIUM' ? 'selected' : ''}>Lithium</option>
                        <option value="COBALT" ${materialCode === 'COBALT' ? 'selected' : ''}>Cobalt</option>
                        <option value="NICKEL" ${materialCode === 'NICKEL' ? 'selected' : ''}>Nickel</option>
                        <option value="COPPER" ${materialCode === 'COPPER' ? 'selected' : ''}>Copper</option>
                        <option value="GRAPHITE" ${materialCode === 'GRAPHITE' ? 'selected' : ''}>Graphite</option>
                        <option value="MANGANESE" ${materialCode === 'MANGANESE' ? 'selected' : ''}>Manganese</option>
                    </optgroup>
                </select>
            </div>
            <div>
                <label style="${labelStyle}">Type</label>
                <select id="alert-type" style="${selectStyle}">
                    <option value="all">Tous les types</option>
                    <option value="conflict">Conflits</option>
                    <option value="protest">Manifestations</option>
                    <option value="sanction">Sanctions</option>
                    <option value="agreement">Accords</option>
                </select>
            </div>
            <div>
                <label style="${labelStyle}">Severite min.</label>
                <select id="alert-severity" style="${selectStyle}">
                    <option value="0">Tous niveaux</option>
                    <option value="5">5+ Moyen</option>
                    <option value="7">7+ Eleve</option>
                    <option value="9">9+ Critique</option>
                </select>
            </div>
            <button id="apply-filters" style="
                background:linear-gradient(135deg,#f59e0b,#d97706);
                color:white;
                border:none;
                border-radius:8px;
                padding:0.55rem 1.25rem;
                font-size:0.85rem;
                font-weight:600;
                cursor:pointer;
                transition:opacity 0.2s;
                white-space:nowrap;
            ">Rechercher</button>
        </div>
    `;

    return element;
}

/**
 * Branche les filtres sur le conteneur d'alertes
 */
function setupFilters(container, alertsContainer, defaultMaterial, region) {
    setTimeout(() => {
        const btn = container.querySelector('#apply-filters');
        if (!btn) return;

        btn.addEventListener('click', () => {
            const period = container.querySelector('#alert-period').value;
            const material = container.querySelector('#alert-material').value || defaultMaterial;
            const type = container.querySelector('#alert-type').value;
            const severity = container.querySelector('#alert-severity').value;
            loadAndRenderAlerts(alertsContainer, material, region, {
                hours: parseInt(period),
                eventType: type,
                minSeverity: parseInt(severity)
            });
        });
    }, 0);
}

/**
 * Charge et affiche les alertes
 */
async function loadAndRenderAlerts(container, materialCode, region, options = {}) {
    container.innerHTML = `
        <div style="text-align:center;padding:3rem;color:#94a3b8;">
            <div style="width:40px;height:40px;border:3px solid #334155;border-top-color:#f59e0b;border-radius:50%;animation:spin 1s linear infinite;margin:0 auto 1rem;"></div>
            <p style="margin:0;font-size:0.9rem;">Chargement des alertes...</p>
            <style>@keyframes spin { to { transform: rotate(360deg); } }</style>
        </div>
    `;

    try {
        const codeToUse = materialCode || '';
        const hours = options.hours || 72;
        const eventType = options.eventType || 'all';
        const minSeverity = parseInt(options.minSeverity || 0);

        // Fusionner 2 sources en parallele :
        // 1. Alertes stockees en DB (generees par le job background : GDELT + RSS + Prix)
        // 2. Alertes GDELT temps reel (pour le materiau selectionne)
        const [storedResult, gdeltResult, statusResult] = await Promise.allSettled([
            api.getStoredAlerts({ hours, material: codeToUse, limit: 100 }),
            codeToUse
                ? api.getGdeltAlerts(codeToUse, { region, hours })
                : api.getGdeltAlertsGlobal({ region, hours }),
            api.getAlertsStatus(),
        ]);
        const status = (statusResult.status === 'fulfilled' && statusResult.value.success) ? statusResult.value : null;
        // Lecture des alertes stockées impossible : on le dit (avant : « aucune alerte » avec une pastille verte)
        const storedFailed = !(storedResult.status === 'fulfilled' && storedResult.value.success);

        let alerts = [];

        // Alertes stockees (DB)
        if (storedResult.status === 'fulfilled' && storedResult.value.success) {
            const stored = storedResult.value.alerts || [];
            for (const a of stored) {
                alerts.push({
                    event_type: mapCategory(a.category),
                    location: a.source || 'FluxStrategiques',
                    severity: mapDbSeverityToNum(a.severity),
                    description: a.description || '',
                    impact: a.severity || 'warning',
                    source_url: a.metadata?.url || '',
                    date: a.created_at || '',
                    _source_tag: a.source || 'DB',
                    material_code: a.material_code || '',
                });
            }
        }

        // Alertes GDELT temps reel
        if (gdeltResult.status === 'fulfilled' && gdeltResult.value.success) {
            const gdelt = gdeltResult.value.alerts || [];
            for (const a of gdelt) {
                alerts.push({ ...a, _source_tag: 'GDELT_RT' });
            }
        }

        // Dedupliquer par description (eviter les doublons DB + GDELT RT)
        const seen = new Set();
        alerts = alerts.filter(a => {
            const key = (a.description || '').substring(0, 80);
            if (!key || seen.has(key)) return false;
            seen.add(key);
            return true;
        });

        // Trier par severite descendante puis date
        alerts.sort((a, b) => (b.severity || 0) - (a.severity || 0));

        alerts = filterAlerts(alerts, { eventType, minSeverity });

        container.innerHTML = '';

        // Bandeau d'état du générateur (dernier passage, sources muettes) AVANT tout le reste
        const banner = renderGeneratorBanner(status, storedFailed);
        if (banner) container.appendChild(banner);

        if (alerts.length === 0) {
            // « Rien détecté » seulement si le générateur a réellement tourné récemment
            if (storedFailed || !status || status.stale) return;
            container.appendChild(renderEmptyState(codeToUse || 'tous', hours));
            return;
        }

        // Stats en haut
        container.appendChild(renderAlertsStats(alerts));
        // Liste des alertes
        container.appendChild(renderAlertsList(alerts));

    } catch (error) {
        console.error('Erreur chargement alertes:', error);
        container.innerHTML = '';
        container.appendChild(renderErrorState(error.message));
    }
}

/**
 * Bandeau « état du générateur » : dernier passage, sources muettes, ou panne. Null quand tout va bien.
 * Constaté à la lecture : 3 sources sur 4 (GDELT, RSS, prix) étaient muettes dans le worker Celery et la page disait quand
 * même « Aucune alerte détectée » en vert.
 */
function renderGeneratorBanner(status, storedFailed) {
    const lines = [];
    let level = 'warn';
    if (storedFailed) {
        lines.push('Lecture des alertes enregistrées impossible : cette liste peut être incomplète.');
    }
    if (!status) {
        lines.push('État du générateur d\'alertes indisponible.');
    } else if (!status.last_run) {
        lines.push('Le générateur d\'alertes n\'a laissé aucune trace de passage : « aucune alerte » ne veut pas dire « rien à signaler ».');
    } else {
        const run = status.last_run;
        if (run.error) {
            lines.push(`Dernier passage en échec : ${run.error}`);
        } else if (status.stale) {
            lines.push(`Aucun passage récent du générateur (dernier : il y a ${status.age_hours == null ? '?' : status.age_hours} h).`);
        }
        if (Array.isArray(run.unavailable) && run.unavailable.length) {
            lines.push(`Sources muettes lors du dernier passage : ${run.unavailable.join(', ')}.`);
        }
        if (!lines.length) {
            const d = run.at ? new Date(run.at).toLocaleString('fr-FR') : '?';
            const n = run.stats ? (run.stats.gdelt_alerts || 0) + (run.stats.rss_alerts || 0) + (run.stats.price_alerts || 0) + (run.stats.risk_alerts || 0) : 0;
            lines.push(`Dernier passage du générateur : ${d} (${n} alerte${n > 1 ? 's' : ''} produite${n > 1 ? 's' : ''}).`);
            level = 'ok';
        }
    }
    if (!lines.length) return null;
    const el = document.createElement('div');
    const color = level === 'ok' ? '#64748b' : '#f59e0b';
    el.style.cssText = `margin-top:1rem;padding:0.6rem 0.9rem;border:1px solid ${color}55;border-left:3px solid ${color};border-radius:8px;background:${color}12;color:#cbd5e1;font-size:0.8rem;line-height:1.5;`;
    el.setAttribute('role', level === 'ok' ? 'status' : 'alert');
    el.textContent = lines.join(' ');             // textContent : jamais de HTML venu de la trace
    return el;
}

/**
 * Etat vide - aucune alerte
 */
function renderEmptyState(materialCode, hours) {
    const element = document.createElement('div');
    element.style.cssText = `
        text-align:center;
        padding:3rem 2rem;
        background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.6) 100%);
        border:1px solid #334155;
        border-radius:12px;
        margin-top:1.5rem;
    `.replace(/\n/g, '');

    const periodLabel = hours <= 24 ? '24 heures' : hours <= 72 ? '72 heures' : hours <= 168 ? '7 jours' : '30 jours';

    element.innerHTML = `
        <div style="font-size:3rem;margin-bottom:1rem;">&#128994;</div>
        <h3 style="color:#4ade80;font-size:1.25rem;font-weight:600;margin:0 0 0.75rem 0;">
            Aucune alerte detectee
        </h3>
        <p style="color:#94a3b8;font-size:0.9rem;margin:0 0 0.5rem 0;max-width:500px;margin-left:auto;margin-right:auto;">
            Aucun evenement geopolitique significatif detecte pour
            <strong style="color:#e2e8f0;">${materialCode}</strong>
            au cours des <strong style="color:#e2e8f0;">${periodLabel}</strong>.
        </p>
        <p style="color:#64748b;font-size:0.8rem;margin:0;">
            Sources: GDELT Project, Articles RSS (scope utilisateur), Suivi prix yFinance
        </p>
    `;

    return element;
}

/**
 * Etat d'erreur
 */
function renderErrorState(message) {
    const element = document.createElement('div');
    element.style.cssText = `
        text-align:center;
        padding:2rem;
        background:rgba(239,68,68,0.1);
        border:1px solid rgba(239,68,68,0.3);
        border-radius:12px;
        margin-top:1.5rem;
    `.replace(/\n/g, '');

    element.innerHTML = `
        <div style="font-size:2rem;margin-bottom:0.75rem;">&#9888;&#65039;</div>
        <h3 style="color:#f87171;font-size:1.1rem;font-weight:600;margin:0 0 0.5rem 0;">
            Erreur de chargement
        </h3>
        <p style="color:#94a3b8;font-size:0.85rem;margin:0 0 1rem 0;">${message}</p>
        <button onclick="location.reload()" style="
            background:#334155;
            color:#e2e8f0;
            border:1px solid #475569;
            border-radius:8px;
            padding:0.5rem 1.25rem;
            font-size:0.85rem;
            cursor:pointer;
        ">Reessayer</button>
    `;

    return element;
}

/**
 * Filtre les alertes
 */
function filterAlerts(alerts, filters) {
    let filtered = [...alerts];
    const { eventType, minSeverity } = filters;

    if (eventType && eventType !== 'all') {
        filtered = filtered.filter(alert => {
            const alertType = (alert.event_type || '').toLowerCase();
            return alertType.includes(eventType.toLowerCase());
        });
    }

    if (minSeverity > 0) {
        filtered = filtered.filter(alert => (alert.severity || 0) >= minSeverity);
    }

    return filtered;
}

/**
 * Statistiques des alertes (KPI cards)
 */
function renderAlertsStats(alerts) {
    const element = document.createElement('div');
    element.style.cssText = 'margin-top:1.5rem;margin-bottom:1.5rem;';

    const total = alerts.length;
    const bySeverity = { low: 0, medium: 0, high: 0, critical: 0 };
    const byType = {};

    for (const alert of alerts) {
        const type = alert.event_type || 'Autre';
        byType[type] = (byType[type] || 0) + 1;

        const severity = alert.severity || 0;
        if (severity >= 9) bySeverity.critical++;
        else if (severity >= 7) bySeverity.high++;
        else if (severity >= 5) bySeverity.medium++;
        else bySeverity.low++;
    }

    const mostFrequentType = Object.keys(byType).length > 0
        ? Object.keys(byType).reduce((a, b) => byType[a] > byType[b] ? a : b, '')
        : 'N/A';

    const cardStyle = (borderColor) => `
        background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.8) 100%);
        border:1px solid #475569;
        border-radius:12px;
        padding:1.25rem;
        border-left:4px solid ${borderColor};
    `.replace(/\n/g, '');

    const statValueStyle = (color) => `color:${color};font-size:2rem;font-weight:700;line-height:1;margin:0;`;
    const statLabelStyle = 'color:#94a3b8;font-size:0.75rem;text-transform:uppercase;letter-spacing:0.05em;margin:0.5rem 0 0 0;';

    element.innerHTML = `
        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:1rem;">
            <div style="${cardStyle(COLORS.blue)}">
                <p style="${statValueStyle(COLORS.text)}">${total}</p>
                <p style="${statLabelStyle}">Total alertes</p>
            </div>
            <div style="${cardStyle(COLORS.red)}">
                <p style="${statValueStyle(COLORS.redLight)}">${bySeverity.critical}</p>
                <p style="${statLabelStyle}">Critiques (9+)</p>
            </div>
            <div style="${cardStyle(COLORS.orange)}">
                <p style="${statValueStyle(COLORS.orangeLight)}">${bySeverity.high}</p>
                <p style="${statLabelStyle}">Elevees (7+)</p>
            </div>
            <div style="${cardStyle(COLORS.yellow)}">
                <p style="${statValueStyle(COLORS.yellowLight)}">${mostFrequentType}</p>
                <p style="${statLabelStyle}">Type dominant</p>
            </div>
        </div>
    `;

    // Barre de repartition par severite
    if (total > 0) {
        const barContainer = document.createElement('div');
        barContainer.style.cssText = 'margin-top:1rem;background:#1e293b;border:1px solid #334155;border-radius:8px;padding:0.75rem 1rem;';

        const critPct = (bySeverity.critical / total * 100).toFixed(1);
        const highPct = (bySeverity.high / total * 100).toFixed(1);
        const medPct = (bySeverity.medium / total * 100).toFixed(1);
        const lowPct = (bySeverity.low / total * 100).toFixed(1);

        barContainer.innerHTML = `
            <p style="color:#94a3b8;font-size:0.75rem;margin:0 0 0.5rem 0;text-transform:uppercase;letter-spacing:0.05em;">
                Repartition par severite
            </p>
            <div style="display:flex;height:8px;border-radius:4px;overflow:hidden;background:#0f172a;">
                ${bySeverity.critical > 0 ? `<div style="width:${critPct}%;background:#ef4444;" title="Critique: ${bySeverity.critical}"></div>` : ''}
                ${bySeverity.high > 0 ? `<div style="width:${highPct}%;background:#f97316;" title="Eleve: ${bySeverity.high}"></div>` : ''}
                ${bySeverity.medium > 0 ? `<div style="width:${medPct}%;background:#eab308;" title="Moyen: ${bySeverity.medium}"></div>` : ''}
                ${bySeverity.low > 0 ? `<div style="width:${lowPct}%;background:#22c55e;" title="Faible: ${bySeverity.low}"></div>` : ''}
            </div>
            <div style="display:flex;gap:1.5rem;margin-top:0.5rem;">
                <span style="color:#f87171;font-size:0.7rem;">Critique ${critPct}%</span>
                <span style="color:#fb923c;font-size:0.7rem;">Eleve ${highPct}%</span>
                <span style="color:#fbbf24;font-size:0.7rem;">Moyen ${medPct}%</span>
                <span style="color:#4ade80;font-size:0.7rem;">Faible ${lowPct}%</span>
            </div>
        `;

        element.appendChild(barContainer);
    }

    return element;
}

/**
 * Liste des alertes
 */
function renderAlertsList(alerts) {
    const element = document.createElement('div');

    // Titre de section
    const sectionTitle = document.createElement('h2');
    sectionTitle.style.cssText = 'color:#e2e8f0;font-size:1.1rem;font-weight:600;margin:0 0 1rem 0;';
    sectionTitle.textContent = `Alertes recentes (${alerts.length})`;
    element.appendChild(sectionTitle);

    for (const alert of alerts) {
        element.appendChild(renderAlertCard(alert));
    }

    return element;
}

/**
 * Carte individuelle d'alerte
 */
function renderAlertCard(alert) {
    const card = document.createElement('div');

    const severity = alert.severity || 0;
    const severityColor = getSeverityColor(severity);
    const eventType = String(alert.event_type || 'Evenement');
    const location = alert.location || 'Lieu inconnu';
    const description = alert.description || '';
    const impact = alert.impact || 'inconnu';
    const icon = getAlertIcon(eventType);

    const date = alert.date ? new Date(alert.date).toLocaleDateString('fr-FR', {
        day: '2-digit', month: '2-digit', year: 'numeric',
        hour: '2-digit', minute: '2-digit'
    }) : 'Date inconnue';

    card.style.cssText = `
        background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.6) 100%);
        border:1px solid #334155;
        border-left:4px solid ${severityColor};
        border-radius:10px;
        padding:1.25rem;
        margin-bottom:0.75rem;
        transition:border-color 0.2s;
    `.replace(/\n/g, '');

    card.innerHTML = `
        <div style="display:flex;gap:1rem;align-items:flex-start;">
            <div style="font-size:1.75rem;flex-shrink:0;margin-top:0.1rem;">${icon}</div>
            <div style="flex:1;min-width:0;">
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;margin-bottom:0.5rem;">
                    <div style="display:flex;align-items:center;gap:0.75rem;">
                        <span style="
                            background:${severityColor}20;
                            color:${severityColor};
                            padding:0.2rem 0.6rem;
                            border-radius:6px;
                            font-size:0.75rem;
                            font-weight:600;
                        ">${escapeHtml(eventType)}</span>
                        <span style="
                            background:${severityColor}15;
                            color:${severityColor};
                            padding:0.2rem 0.5rem;
                            border-radius:6px;
                            font-size:0.7rem;
                            font-weight:700;
                        ">${severity}/10</span>
                    </div>
                    <span style="color:#64748b;font-size:0.8rem;">${date}</span>
                </div>
                <h3 style="color:#e2e8f0;font-size:1rem;font-weight:600;margin:0 0 0.4rem 0;">${escapeHtml(location)}</h3>
                ${description ? `<p style="color:#94a3b8;font-size:0.85rem;margin:0 0 0.5rem 0;line-height:1.5;">${escapeHtml(description)}</p>` : ''}
                <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
                    <span style="color:#64748b;font-size:0.8rem;">
                        Impact: <strong style="color:${severityColor}">${escapeHtml(impact)}</strong>
                    </span>
                    <span style="color:#475569;font-size:0.7rem;padding:0.15rem 0.4rem;background:#1e293b;border:1px solid #334155;border-radius:4px;">${escapeHtml(alert._source_tag || 'GDELT')}</span>
                    ${safeUrl(alert.source_url) ? `<a href="${escapeHtml(safeUrl(alert.source_url))}" target="_blank" rel="noopener noreferrer" style="color:#3b82f6;font-size:0.8rem;text-decoration:none;">Source &#8599;</a>` : ''}
                </div>
            </div>
        </div>
    `;

    return card;
}

// Utilitaires

function escapeHtml(str) {
    // Les guillemets aussi : le résultat est parfois placé dans un attribut (href)
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/** Lien de source : http(s) uniquement (jamais javascript: ni data:), sinon pas de lien. */
function safeUrl(u) {
    return (typeof u === 'string' && /^https?:\/\/[^\s"'<>`]+$/i.test(u.trim())) ? u.trim() : '';
}

function getSeverityColor(severity) {
    if (severity >= 9) return COLORS.red;
    if (severity >= 7) return COLORS.orange;
    if (severity >= 5) return COLORS.yellow;
    return COLORS.green;
}

function getAlertIcon(eventType) {
    const lower = eventType.toLowerCase();
    if (lower.includes('conflict') || lower.includes('war')) return '\u2694\uFE0F';
    if (lower.includes('protest') || lower.includes('manifestation')) return '\uD83D\uDCE2';
    if (lower.includes('sanction') || lower.includes('embargo')) return '\uD83D\uDEAB';
    if (lower.includes('agreement') || lower.includes('treaty')) return '\uD83E\uDD1D';
    return '\uD83D\uDCF0';
}

/**
 * Mappe une categorie DB vers un label lisible
 */
function mapCategory(category) {
    const MAP = {
        'supply_chain': 'Chaine logistique',
        'geopolitical': 'Geopolitique',
        'materials': 'Materiaux',
        'price_volatility': 'Volatilite prix',
    };
    return MAP[category] || category || 'Evenement';
}

/**
 * Mappe une severite texte (DB) vers un score numerique (frontend)
 */
function mapDbSeverityToNum(sev) {
    const MAP = { 'critical': 9, 'high': 7, 'warning': 5, 'info': 3 };
    return MAP[sev] || 5;
}

export default { render };
