// Vue Comparaison - Comparaison de materiaux strategiques

import * as api from '../api.js';

// Score absent : « — » (jamais 0 ; audit des données du 16/10/2026)
const fmtScore = (s) => (s === null || s === undefined) ? '—' : Math.round(s);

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

// Les 14 materiaux du catalogue
const ALL_MATERIALS = [
    { code: 'NEODYMIUM', name: 'Neodymium', category: 'rare_earth' },
    { code: 'DYSPROSIUM', name: 'Dysprosium', category: 'rare_earth' },
    { code: 'TERBIUM', name: 'Terbium', category: 'rare_earth' },
    { code: 'EUROPIUM', name: 'Europium', category: 'rare_earth' },
    { code: 'LANTHANUM', name: 'Lanthanum', category: 'rare_earth' },
    { code: 'CERIUM', name: 'Cerium', category: 'rare_earth' },
    { code: 'PRASEODYMIUM', name: 'Praseodymium', category: 'rare_earth' },
    { code: 'SILICON', name: 'Silicon', category: 'semiconductor' },
    { code: 'GALLIUM', name: 'Gallium', category: 'semiconductor' },
    { code: 'GERMANIUM', name: 'Germanium', category: 'semiconductor' },
    { code: 'INDIUM', name: 'Indium', category: 'semiconductor' },
    { code: 'ARSENIC', name: 'Arsenic', category: 'semiconductor' },
    { code: 'SELENIUM', name: 'Selenium', category: 'semiconductor' },
    { code: 'TELLURIUM', name: 'Tellurium', category: 'semiconductor' }
];

/**
 * Rendu de la vue Comparaison
 */
export async function render(params, appState) {
    let materialCodes = params.materialCodes || [];
    const region = appState.region || 'EU27';

    // Par defaut : 3 materiaux representatifs
    if (materialCodes.length === 0) {
        materialCodes = ['NEODYMIUM', 'GALLIUM', 'GERMANIUM'];
    }

    // Filtrer les codes invalides
    const validCodes = ALL_MATERIALS.map(m => m.code);
    materialCodes = materialCodes.filter(c => validCodes.includes(c)).slice(0, 4);

    const container = document.createElement('div');

    // En-tete avec selecteur
    container.appendChild(renderHeader(materialCodes, region));

    // Conteneur pour la comparaison
    const comparisonContainer = document.createElement('div');
    comparisonContainer.id = 'flux-comparison-container';
    container.appendChild(comparisonContainer);

    // Charger la comparaison
    await loadAndRenderComparison(comparisonContainer, materialCodes, region);

    // Brancher les events
    setupEvents(container, comparisonContainer, region, appState);

    return container;
}

/**
 * En-tete avec selecteur de materiaux
 */
function renderHeader(materialCodes, region) {
    const element = document.createElement('div');
    element.style.cssText = 'margin-bottom:1.5rem;';

    const checkboxStyle = (checked, disabled) => `
        display:flex;
        align-items:center;
        gap:0.5rem;
        padding:0.4rem 0.75rem;
        background:${checked ? 'rgba(245,158,11,0.15)' : '#0f172a'};
        border:1px solid ${checked ? '#f59e0b' : '#475569'};
        border-radius:8px;
        cursor:${disabled && !checked ? 'not-allowed' : 'pointer'};
        opacity:${disabled && !checked ? '0.4' : '1'};
        transition:all 0.2s;
    `.replace(/\n/g, '');

    const rareEarths = ALL_MATERIALS.filter(m => m.category === 'rare_earth');
    const semiconductors = ALL_MATERIALS.filter(m => m.category === 'semiconductor');

    const renderGroup = (title, materials) => {
        return `
            <div style="margin-bottom:0.75rem;">
                <p style="color:#64748b;font-size:0.7rem;text-transform:uppercase;letter-spacing:0.05em;margin:0 0 0.4rem 0;">${title}</p>
                <div style="display:flex;flex-wrap:wrap;gap:0.4rem;">
                    ${materials.map(m => {
                        const checked = materialCodes.includes(m.code);
                        const disabled = materialCodes.length >= 4 && !checked;
                        return `
                            <label style="${checkboxStyle(checked, disabled)}">
                                <input type="checkbox" value="${m.code}"
                                    ${checked ? 'checked' : ''}
                                    ${disabled ? 'disabled' : ''}
                                    style="accent-color:#f59e0b;cursor:pointer;">
                                <span style="color:${checked ? '#f59e0b' : '#94a3b8'};font-size:0.8rem;font-weight:${checked ? '600' : '400'};">${m.name}</span>
                            </label>
                        `;
                    }).join('')}
                </div>
            </div>
        `;
    };

    element.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:1rem;margin-bottom:1.5rem;">
            <div>
                <h1 style="color:#e2e8f0;font-size:1.5rem;font-weight:700;margin:0;">Comparaison de materiaux</h1>
                <p style="color:#94a3b8;font-size:0.875rem;margin:0.25rem 0 0 0;">
                    Comparez jusqu'a 4 materiaux pour identifier les risques prioritaires
                </p>
            </div>
            <div style="display:flex;align-items:center;gap:0.5rem;">
                <span style="color:#94a3b8;font-size:0.8rem;">Region:</span>
                <span style="color:#f59e0b;font-weight:600;font-size:0.9rem;">${region}</span>
            </div>
        </div>

        <div style="padding:1rem;background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.6) 100%);border:1px solid #334155;border-radius:12px;">
            ${renderGroup('Terres Rares', rareEarths)}
            ${renderGroup('Semi-conducteurs', semiconductors)}
            <div style="display:flex;gap:0.75rem;align-items:center;margin-top:0.5rem;">
                <button id="compare-selected" style="
                    background:linear-gradient(135deg,#f59e0b,#d97706);
                    color:white;
                    border:none;
                    border-radius:8px;
                    padding:0.5rem 1.25rem;
                    font-size:0.85rem;
                    font-weight:600;
                    cursor:pointer;
                ">Comparer (${materialCodes.length}/4)</button>
                <button id="clear-selection" style="
                    background:transparent;
                    color:#94a3b8;
                    border:1px solid #475569;
                    border-radius:8px;
                    padding:0.5rem 1rem;
                    font-size:0.85rem;
                    cursor:pointer;
                ">Effacer</button>
            </div>
        </div>
    `;

    return element;
}

/**
 * Branche les evenements du selecteur
 */
function setupEvents(container, comparisonContainer, region, appState) {
    setTimeout(() => {
        const compareBtn = container.querySelector('#compare-selected');
        const clearBtn = container.querySelector('#clear-selection');
        const checkboxes = container.querySelectorAll('input[type="checkbox"]');

        checkboxes.forEach(cb => {
            cb.addEventListener('change', () => {
                const count = container.querySelectorAll('input[type="checkbox"]:checked').length;
                if (compareBtn) {
                    compareBtn.textContent = `Comparer (${count}/4)`;
                }
                // Desactiver les non-coches si on atteint 4
                if (count >= 4) {
                    checkboxes.forEach(c => { if (!c.checked) c.disabled = true; });
                } else {
                    checkboxes.forEach(c => c.disabled = false);
                }
                // Mettre a jour le style des labels
                checkboxes.forEach(c => {
                    const label = c.closest('label');
                    if (!label) return;
                    const span = label.querySelector('span');
                    if (c.checked) {
                        label.style.background = 'rgba(245,158,11,0.15)';
                        label.style.borderColor = '#f59e0b';
                        if (span) { span.style.color = '#f59e0b'; span.style.fontWeight = '600'; }
                    } else {
                        label.style.background = '#0f172a';
                        label.style.borderColor = '#475569';
                        if (span) { span.style.color = '#94a3b8'; span.style.fontWeight = '400'; }
                    }
                    label.style.opacity = c.disabled && !c.checked ? '0.4' : '1';
                    label.style.cursor = c.disabled && !c.checked ? 'not-allowed' : 'pointer';
                });
            });
        });

        if (compareBtn) {
            compareBtn.addEventListener('click', () => {
                const selected = Array.from(container.querySelectorAll('input[type="checkbox"]:checked')).map(c => c.value);
                if (selected.length === 0) return;
                // Lire la région courante depuis le sélecteur global (au lieu de la var capturée)
                const currentRegion = document.getElementById('region-selector')?.value || appState?.region || region;
                const url = `/flux-strategiques/compare?materials=${selected.join(',')}`;
                window.history.pushState({}, '', url);
                loadAndRenderComparison(comparisonContainer, selected, currentRegion);
            });
        }

        if (clearBtn) {
            clearBtn.addEventListener('click', () => {
                checkboxes.forEach(c => {
                    c.checked = false;
                    c.disabled = false;
                    const label = c.closest('label');
                    if (label) {
                        label.style.background = '#0f172a';
                        label.style.borderColor = '#475569';
                        label.style.opacity = '1';
                        label.style.cursor = 'pointer';
                        const span = label.querySelector('span');
                        if (span) { span.style.color = '#94a3b8'; span.style.fontWeight = '400'; }
                    }
                });
                if (compareBtn) compareBtn.textContent = 'Comparer (0/4)';
            });
        }
    }, 0);
}

/**
 * Charge et affiche la comparaison
 */
async function loadAndRenderComparison(container, materialCodes, region) {
    container.innerHTML = `
        <div style="text-align:center;padding:3rem;color:#94a3b8;">
            <div style="width:40px;height:40px;border:3px solid #334155;border-top-color:#f59e0b;border-radius:50%;animation:spin 1s linear infinite;margin:0 auto 1rem;"></div>
            <p style="margin:0;font-size:0.9rem;">Chargement de la comparaison...</p>
            <style>@keyframes spin { to { transform: rotate(360deg); } }</style>
        </div>
    `;

    try {
        const comparisonData = await api.compareMaterials(materialCodes, region);

        if (!comparisonData.success) {
            throw new Error(comparisonData.error || 'Erreur lors de la comparaison');
        }

        const comparisons = comparisonData.comparisons || [];

        if (comparisons.length === 0) {
            container.innerHTML = `
                <div style="text-align:center;padding:3rem;color:#94a3b8;background:#1e293b;border:1px solid #334155;border-radius:12px;margin-top:1.5rem;">
                    <p style="margin:0;">Aucune donnee de comparaison disponible.</p>
                </div>
            `;
            return;
        }

        container.innerHTML = '';
        container.appendChild(renderComparisonOverview(comparisons));
        container.appendChild(renderComparisonTable(comparisons));
        container.appendChild(renderRecommendations(comparisons));

    } catch (error) {
        console.error('Erreur chargement comparaison:', error);
        container.innerHTML = `
            <div style="text-align:center;padding:2rem;background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:12px;margin-top:1.5rem;">
                <p style="color:#f87171;font-size:1rem;font-weight:600;margin:0 0 0.5rem 0;">Erreur de chargement</p>
                <p style="color:#94a3b8;font-size:0.85rem;margin:0 0 1rem 0;">${error.message}</p>
                <button onclick="location.reload()" style="
                    background:#334155;color:#e2e8f0;border:1px solid #475569;border-radius:8px;
                    padding:0.5rem 1.25rem;font-size:0.85rem;cursor:pointer;">Reessayer</button>
            </div>
        `;
    }
}

/**
 * Vue d'ensemble : cartes de score
 */
function renderComparisonOverview(comparisons) {
    const element = document.createElement('div');
    element.style.cssText = 'margin-top:1.5rem;margin-bottom:1.5rem;';

    const title = document.createElement('h2');
    title.style.cssText = 'color:#e2e8f0;font-size:1.1rem;font-weight:600;margin:0 0 1rem 0;';
    title.textContent = 'Scores de risque';
    element.appendChild(title);

    const grid = document.createElement('div');
    const cols = Math.min(comparisons.filter(c => !c.error).length, 4);
    grid.style.cssText = `display:grid;grid-template-columns:repeat(${cols},1fr);gap:1rem;`;

    for (const comp of comparisons) {
        if (comp.error) continue;

        const score = comp.composite_score ?? null;
        const color = getRiskColor(score);
        const label = getRiskLabel(score);
        const materialName = comp.material_name || comp.material || 'Materiau';

        const card = document.createElement('div');
        card.style.cssText = `
            background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.8) 100%);
            border:1px solid #475569;
            border-top:3px solid ${color};
            border-radius:12px;
            padding:1.5rem;
            text-align:center;
        `.replace(/\n/g, '');

        card.innerHTML = `
            <h3 style="color:#e2e8f0;font-size:1rem;font-weight:600;margin:0 0 0.75rem 0;">${materialName}</h3>
            <div style="color:${color};font-size:2.5rem;font-weight:700;line-height:1;margin:0 0 0.5rem 0;">
                ${fmtScore(score)}
            </div>
            <span style="
                display:inline-block;
                background:${color}20;
                color:${color};
                padding:0.2rem 0.75rem;
                border-radius:20px;
                font-size:0.75rem;
                font-weight:600;
            ">${label}</span>
            <div style="margin-top:1rem;width:100%;height:6px;border-radius:3px;background:#0f172a;">
                <div style="height:6px;border-radius:3px;width:${Math.min(score ?? 0, 100)}%;background:${color};"></div>
            </div>
        `;

        grid.appendChild(card);
    }

    element.appendChild(grid);
    return element;
}

/**
 * Tableau comparatif detaille
 */
function renderComparisonTable(comparisons) {
    const element = document.createElement('div');
    element.style.cssText = 'margin-bottom:1.5rem;';

    const title = document.createElement('h2');
    title.style.cssText = 'color:#e2e8f0;font-size:1.1rem;font-weight:600;margin:0 0 1rem 0;';
    title.textContent = 'Comparaison detaillee par indicateur';
    element.appendChild(title);

    const indicators = [
        { key: 'concentration', label: 'Concentration (HHI)' },
        { key: 'geopolitical', label: 'Risque geopolitique' },
        { key: 'price_volatility', label: 'Volatilite des prix' },
        { key: 'trade_dependency', label: 'Dependance commerciale' },
        { key: 'regional_factors', label: 'Facteurs regionaux' }
    ];

    const thStyle = 'padding:0.75rem 1rem;text-align:left;color:#94a3b8;font-size:0.75rem;text-transform:uppercase;letter-spacing:0.05em;font-weight:600;border-bottom:2px solid #475569;';
    const tdStyle = 'padding:0.75rem 1rem;border-bottom:1px solid #1e293b;';

    const validComps = comparisons.filter(c => !c.error);

    let tableHTML = `
        <div style="overflow-x:auto;border:1px solid #334155;border-radius:12px;">
        <table style="width:100%;border-collapse:collapse;background:#0f172a;">
            <thead>
                <tr style="background:#1e293b;">
                    <th style="${thStyle}">Indicateur</th>
                    ${validComps.map(comp => `
                        <th style="${thStyle}text-align:center;">${comp.material_name || comp.material || 'N/A'}</th>
                    `).join('')}
                </tr>
            </thead>
            <tbody>
    `;

    for (const indicator of indicators) {
        tableHTML += `<tr>`;
        tableHTML += `<td style="${tdStyle}color:#e2e8f0;font-size:0.85rem;font-weight:500;">${indicator.label}</td>`;

        for (const comp of validComps) {
            const indicatorData = comp.indicators?.[indicator.key] || {};
            const score = indicatorData.risk_score ?? null;
            const color = getIndicatorColor(score);

            tableHTML += `
                <td style="${tdStyle}text-align:center;">
                    <div style="color:${color};font-size:1.1rem;font-weight:700;">${fmtScore(score)}</div>
                    <div style="margin-top:0.25rem;width:100%;height:4px;border-radius:2px;background:#1e293b;">
                        <div style="height:4px;border-radius:2px;width:${Math.min(score ?? 0, 100)}%;background:${color};"></div>
                    </div>
                </td>
            `;
        }
        tableHTML += `</tr>`;
    }

    // Ligne total
    tableHTML += `
        <tr style="background:#1e293b;">
            <td style="${tdStyle}color:#e2e8f0;font-weight:700;font-size:0.9rem;">Score total</td>
            ${validComps.map(comp => {
                const score = comp.composite_score ?? null;
                const color = getRiskColor(score);
                return `
                    <td style="${tdStyle}text-align:center;">
                        <div style="color:${color};font-size:1.5rem;font-weight:700;">${fmtScore(score)}/100</div>
                    </td>
                `;
            }).join('')}
        </tr>
    `;

    tableHTML += `</tbody></table></div>`;
    element.innerHTML += tableHTML;

    return element;
}

/**
 * Recommandations par priorite
 */
function renderRecommendations(comparisons) {
    const element = document.createElement('div');
    element.style.cssText = 'margin-bottom:1.5rem;';

    const sorted = comparisons
        .filter(c => !c.error)
        .sort((a, b) => (b.composite_score ?? -1) - (a.composite_score ?? -1));   // scores absents en dernier

    if (sorted.length === 0) return element;

    const title = document.createElement('h2');
    title.style.cssText = 'color:#e2e8f0;font-size:1.1rem;font-weight:600;margin:0 0 1rem 0;';
    title.textContent = 'Recommandations par priorite';
    element.appendChild(title);

    for (const comp of sorted) {
        const score = comp.composite_score ?? null;
        const color = getRiskColor(score);
        const materialName = comp.material_name || comp.material || 'Materiau';

        let recommendation, priority, priorityIcon;
        if (score === null) {
            recommendation = "Données insuffisantes pour évaluer ce matériau : aucun indicateur mesuré.";
            priority = 'Non évalué';
            priorityIcon = '\u2754';
        } else if (score >= 75) {
            recommendation = "Action immediate requise. Diversifier les sources d'approvisionnement et augmenter les stocks strategiques.";
            priority = 'Haute priorite';
            priorityIcon = '\u26A0\uFE0F';
        } else if (score >= 50) {
            recommendation = "Surveillance accrue recommandee. Evaluer les options de diversification et renforcer la resilience.";
            priority = 'Priorite moyenne';
            priorityIcon = '\uD83D\uDD36';
        } else if (score >= 25) {
            recommendation = "Maintenir la surveillance. Verifier regulierement l'evolution des indicateurs de risque.";
            priority = 'Priorite faible';
            priorityIcon = '\uD83D\uDD35';
        } else {
            recommendation = "Situation stable. Continuer la surveillance de routine.";
            priority = 'Surveillance normale';
            priorityIcon = '\u2705';
        }

        const card = document.createElement('div');
        card.style.cssText = `
            background:linear-gradient(135deg,#1e293b 0%,rgba(30,41,59,0.6) 100%);
            border:1px solid #334155;
            border-left:4px solid ${color};
            border-radius:10px;
            padding:1.25rem;
            margin-bottom:0.75rem;
        `.replace(/\n/g, '');

        card.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.5rem;">
                <div style="display:flex;align-items:center;gap:0.75rem;">
                    <span style="font-size:1.25rem;">${priorityIcon}</span>
                    <h3 style="color:#e2e8f0;font-size:1rem;font-weight:600;margin:0;">${materialName}</h3>
                </div>
                <div style="display:flex;align-items:center;gap:0.75rem;">
                    <span style="color:${color};font-size:0.8rem;font-weight:600;">${priority}</span>
                    <span style="
                        background:${color}20;
                        color:${color};
                        padding:0.2rem 0.6rem;
                        border-radius:6px;
                        font-size:0.8rem;
                        font-weight:700;
                    ">${fmtScore(score)}/100</span>
                </div>
            </div>
            <p style="color:#94a3b8;font-size:0.85rem;margin:0;line-height:1.5;">${recommendation}</p>
        `;

        element.appendChild(card);
    }

    // Note
    const note = document.createElement('div');
    note.style.cssText = 'padding:1rem;background:rgba(59,130,246,0.1);border:1px solid rgba(59,130,246,0.2);border-radius:8px;margin-top:0.5rem;';
    note.innerHTML = `
        <p style="color:#94a3b8;font-size:0.8rem;margin:0;line-height:1.5;">
            <strong style="color:#93c5fd;">Note :</strong> Ces recommandations sont generees automatiquement a partir des scores de risque.
            Elles doivent etre completees par une analyse strategique approfondie.
        </p>
    `;
    element.appendChild(note);

    return element;
}

// Utilitaires

function getRiskColor(score) {
    if (score === null || score === undefined) return '#64748b';  // absent : jamais « Faible » par défaut
    if (score >= 75) return COLORS.red;
    if (score >= 50) return COLORS.orange;
    if (score >= 25) return COLORS.yellow;
    return COLORS.green;
}

function getRiskLabel(score) {
    if (score === null || score === undefined) return 'Inconnu';  // absent : jamais « Faible » par défaut
    if (score >= 75) return 'Critique';
    if (score >= 50) return 'Eleve';
    if (score >= 25) return 'Modere';
    return 'Faible';
}

function getIndicatorColor(value) {
    if (value === null || value === undefined) return '#64748b';  // absent : jamais « Faible » par défaut
    if (value >= 80) return COLORS.red;
    if (value >= 60) return COLORS.orange;
    if (value >= 40) return COLORS.yellow;
    return COLORS.green;
}

export default { render };
