/**
 * Module France - Donnees economiques francaises
 * Eurostat, INSEE, CAC 40
 */

// ============================================================================
// CHARGEMENT DES DONNEES FRANCE
// ============================================================================

async function loadFranceData() {
    console.log('[France] Chargement...');

    try {
        await loadFranceIndicatorsWithFallback();
        await loadCac40ChartWithFallback();
    } catch (error) {
        console.error('[France] Erreur:', error);
    }
}

// Fonction pour charger les donnees Eurostat avec fallback
async function loadFranceIndicatorsWithFallback() {
    const eurostatGrid = document.getElementById('eurostatIndicatorsGrid');
    const inseeGrid = document.getElementById('inseeIndicatorsGrid');

    // === EUROSTAT ===
    try {
        console.log('[Eurostat] Recuperation...');
        const response = await fetch('/indicators/france/api/eurostat');

        if (response.ok) {
            const data = await response.json();

            if (data.success && data.indicators) {
                const eurostatCards = transformEurostatData(data.indicators, true);

                if (eurostatCards.length > 0) {
                    console.log(`[Eurostat] ${eurostatCards.length} indicateurs charges`);
                    renderIndicatorCards(eurostatGrid, eurostatCards);
                    addDataStatusBadge(eurostatGrid, true);
                } else {
                    throw new Error('Aucune donnee valide');
                }
            } else {
                throw new Error('Format de donnees invalide');
            }
        } else {
            throw new Error(`HTTP ${response.status}`);
        }
    } catch (error) {
        console.error(`[Eurostat] Echec: ${error.message}`);

        if (eurostatGrid) {
            eurostatGrid.innerHTML = safeHTML`
                <div class="col-span-full bg-yellow-900/20 border border-yellow-600/50 rounded-xl p-6 text-center">
                    <i class="fas fa-exclamation-triangle text-yellow-400 text-3xl mb-3"></i>
                    <p class="text-yellow-200 font-semibold mb-2">Donnees Eurostat temporairement indisponibles</p>
                    <p class="text-yellow-300/70 text-sm">
                        Verifiez votre connexion internet ou reessayez dans quelques instants.
                    </p>
                    <button onclick="loadFranceData()" class="mt-4 bg-yellow-600 hover:bg-yellow-700 text-white px-4 py-2 rounded-lg text-sm transition">
                        <i class="fas fa-sync-alt mr-2"></i>Reessayer
                    </button>
                </div>
            `;
        }
    }

    // === INSEE ===
    try {
        console.log('[INSEE] Recuperation...');
        const response = await fetch('/indicators/france/api/insee');

        if (response.ok) {
            const data = await response.json();

            if (data.success && data.indicators) {
                const indicators = Array.isArray(data.indicators)
                    ? data.indicators
                    : Object.values(data.indicators);

                if (indicators.length > 0) {
                    console.log(`[INSEE] ${indicators.length} indicateurs charges`);
                    renderIndicatorCards(inseeGrid, indicators);
                } else {
                    throw new Error('Aucune donnee INSEE');
                }
            } else {
                throw new Error('Format invalide');
            }
        } else {
            throw new Error(`HTTP ${response.status}`);
        }
    } catch (error) {
        console.error(`[INSEE] Echec: ${error.message}`);

        if (inseeGrid) {
            inseeGrid.innerHTML = safeHTML`
                <div class="col-span-full bg-blue-900/20 border border-blue-600/50 rounded-xl p-6 text-center">
                    <i class="fas fa-info-circle text-blue-400 text-3xl mb-3"></i>
                    <p class="text-blue-200 font-semibold mb-2">Donnees INSEE en cours de chargement</p>
                    <p class="text-blue-300/70 text-sm">
                        Le scraping INSEE n'est pas encore configure.<br>
                        Toutes les donnees economiques francaises sont disponibles via Eurostat ci-dessus.
                    </p>
                </div>
            `;
        }
    }
}

// Badge de statut des donnees
function addDataStatusBadge(container, isRealData) {
    if (!container) return;

    const badge = document.createElement('div');
    badge.className = 'col-span-full text-center py-2';

    if (isRealData) {
        badge.innerHTML = safeHTML`
            <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-green-900/30 text-green-400 border border-green-600/50">
                <i class="fas fa-check-circle mr-2"></i>
                Donnees reelles Eurostat
            </span>
        `;
    } else {
        badge.innerHTML = safeHTML`
            <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-yellow-900/30 text-yellow-400 border border-yellow-600/50">
                <i class="fas fa-exclamation-triangle mr-2"></i>
                Donnees de demonstration
            </span>
        `;
    }

    container.appendChild(badge);
}

// Transformer les donnees Eurostat
function transformEurostatData(indicators) {
    const iconMap = {
        'gdp': { icon: 'fas fa-chart-line', color: '#3b82f6' },
        'unemployment': { icon: 'fas fa-users', color: '#10b981' },
        'hicp': { icon: 'fas fa-percentage', color: '#f59e0b' },
        'trade_balance': { icon: 'fas fa-balance-scale', color: '#ef4444' },
        'gini': { icon: 'fas fa-chart-pie', color: '#8b5cf6' }
    };

    const cards = [];

    for (const [key, indicator] of Object.entries(indicators)) {
        const hasValidData = (indicator.success && indicator.current_value !== undefined && indicator.current_value !== null)
            || (indicator.value !== undefined && indicator.value !== null);

        if (hasValidData) {
            const iconConfig = iconMap[key] || { icon: 'fas fa-chart-bar', color: '#64748b' };

            let displayValue;
            const value = indicator.current_value !== undefined ? indicator.current_value : indicator.value;
            const unit = indicator.unit || '';

            if (key === 'gdp') {
                displayValue = `${value.toFixed(1)}`;
            } else if (key === 'unemployment' || key === 'hicp') {
                displayValue = `${value.toFixed(1)}%`;
            } else if (key === 'trade_balance') {
                const billions = value / 1000;
                displayValue = `${billions.toFixed(1)}B`;
            } else if (key === 'gini') {
                displayValue = `${value.toFixed(1)}`;
            } else {
                displayValue = `${value}`;
            }

            cards.push({
                name: indicator.indicator_name || indicator.name || key,
                value: displayValue,
                unit: unit,
                changePercent: indicator.change_percent || 0,
                icon: iconConfig.icon,
                color: iconConfig.color,
                source: indicator.source || 'Eurostat',
                period: indicator.period || ''
            });
        }
    }

    return cards;
}

// ============================================================================
// GRAPHIQUE CAC 40
// ============================================================================

async function loadCac40ChartWithFallback() {
    const period = document.getElementById('periodSelectFrance')?.value || '6mo';

    const fallbackData = null; // Pas de donnees inventees

    try {
        const response = await fetch(`/indicators/france/api/chart?symbol=^FCHI&period=${period}`);

        if (response.ok) {
            const data = await response.json();
            if (data.success && data.dates && data.prices) {
                updateCac40Display(data);
                if (typeof renderChart === 'function') {
                    renderChart('chartFrance', data.dates, data.prices, 'CAC 40', 'france');
                }
                console.log('[CAC40] Graphique charge (API France)');
                return;
            }
        }

        // Fallback API generale
        const response2 = await fetch(`/api/indicators/chart?symbol=^FCHI&period=${period}`);

        if (response2.ok) {
            const data = await response2.json();
            if (data.success && data.dates && data.prices) {
                updateCac40Display(data);
                if (typeof renderChart === 'function') {
                    renderChart('chartFrance', data.dates, data.prices, 'CAC 40', 'france');
                }
                console.log('[CAC40] Graphique charge (API generale)');
                return;
            }
        }

        throw new Error('APIs non disponibles');

    } catch (error) {
        console.warn('[CAC40] API indisponible - aucune donnee affichee');
        const chartContainer = document.getElementById('chartFrance');
        if (chartContainer) {
            chartContainer.innerHTML = '<div class="flex items-center justify-center h-full text-slate-400 text-sm"><i class="fas fa-exclamation-circle mr-2"></i>Donnees CAC 40 temporairement indisponibles</div>';
        }
        const infoEl = document.getElementById('cac40Info');
        if (infoEl) infoEl.textContent = 'N/A';
    }
}

function updateCac40Display(data) {
    const infoEl = document.getElementById('cac40Info');
    if (!infoEl) return;

    const change = data.change || 0;
    const current = data.current || 0;
    const arrow = change >= 0 ? '▲' : '▼';
    const colorClass = change >= 0 ? 'text-green-400' : 'text-red-400';

    infoEl.innerHTML = safeHTML`
        <span class="font-semibold text-white">${data.name || 'CAC 40'}</span>
        <span class="mx-2 text-slate-500">•</span>
        <span class="text-lg font-bold ${colorClass}">
            ${current.toFixed(2)}
        </span>
        <span class="ml-2 ${colorClass}">
            ${arrow} ${Math.abs(change).toFixed(2)}%
        </span>
    `;
}

// Generateurs de donnees de fallback
function generateDateRange(period) {
    const dates = [];
    const today = new Date();
    let days = 180;

    switch (period) {
        case '1mo': days = 30; break;
        case '3mo': days = 90; break;
        case '6mo': days = 180; break;
        case '1y': days = 365; break;
        case '2y': days = 730; break;
    }

    for (let i = days; i >= 0; i--) {
        const date = new Date(today);
        date.setDate(date.getDate() - i);
        dates.push(date.toISOString().split('T')[0]);
    }

    return dates;
}

// generateMockPrices supprimee — pas de donnees inventees

function refreshFranceData() {
    console.log('[France] Rafraichissement...');
    loadFranceData();
}

// Event listeners
document.addEventListener('DOMContentLoaded', () => {
    const periodSelect = document.getElementById('periodSelectFrance');
    if (periodSelect) {
        periodSelect.addEventListener('change', () => loadCac40ChartWithFallback());
    }

    const sma20France = document.getElementById('toggleSMA20France');
    if (sma20France) {
        sma20France.addEventListener('click', () => {
            if (typeof toggleIndicator === 'function') {
                toggleIndicator('france', 'SMA', 20, 'toggleSMA20France');
            }
        });
    }

    const sma50France = document.getElementById('toggleSMA50France');
    if (sma50France) {
        sma50France.addEventListener('click', () => {
            if (typeof toggleIndicator === 'function') {
                toggleIndicator('france', 'SMA', 50, 'toggleSMA50France');
            }
        });
    }
});

// Exports
window.loadFranceData = loadFranceData;
window.refreshFranceData = refreshFranceData;
window.transformEurostatData = transformEurostatData;
