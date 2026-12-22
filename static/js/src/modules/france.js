/**
 * Module France - GEOPOL Economic Dashboard
 * Gestion de l'onglet France : Eurostat, INSEE, CAC 40
 */

import { escapeHtml, safeHTML, fetchAPI, formatNumber } from './utils.js';
import { createChart, createLineSeries, generateFallbackData } from './charts.js';

// ============================================================================
// ÉTAT DU MODULE
// ============================================================================

let chartFrance = null;
let chartSeries = { main: null, sma20: null, sma50: null, ema: null };
let chartData = null;

// ============================================================================
// CHARGEMENT DES DONNÉES
// ============================================================================

/**
 * Charge toutes les données France
 */
export async function loadFranceData() {
    console.log('🇫🇷 Chargement des données France...');

    try {
        await Promise.all([
            loadFranceIndicatorsWithFallback(),
            loadCac40ChartWithFallback()
        ]);
    } catch (error) {
        console.error('❌ Erreur chargement France:', error);
    }
}

/**
 * Charge les indicateurs Eurostat et INSEE
 */
async function loadFranceIndicatorsWithFallback() {
    const eurostatGrid = document.getElementById('eurostatIndicatorsGrid');
    const inseeGrid = document.getElementById('inseeIndicatorsGrid');

    // === EUROSTAT ===
    try {
        console.log('📡 Récupération des données Eurostat...');
        const data = await fetchAPI('/indicators/france/api/eurostat');

        if (data.success && data.indicators) {
            const eurostatCards = transformEurostatData(data.indicators);

            if (eurostatCards.length > 0) {
                console.log(`✅ ${eurostatCards.length} indicateurs Eurostat chargés`);
                renderIndicatorCards(eurostatGrid, eurostatCards);
                addDataStatusBadge(eurostatGrid, true);
            } else {
                throw new Error('Aucune donnée valide');
            }
        } else {
            throw new Error('Format de données invalide');
        }
    } catch (error) {
        console.error(`❌ Eurostat API échoué: ${error.message}`);
        showEurostatError(eurostatGrid);
    }

    // === INSEE ===
    try {
        console.log('📡 Récupération des données INSEE...');
        const data = await fetchAPI('/indicators/france/api/insee');

        if (data.success && data.indicators) {
            const indicators = Array.isArray(data.indicators)
                ? data.indicators
                : Object.values(data.indicators);

            if (indicators.length > 0) {
                console.log(`✅ ${indicators.length} indicateurs INSEE chargés`);
                renderIndicatorCards(inseeGrid, indicators);
            } else {
                throw new Error('Aucune donnée INSEE');
            }
        } else {
            throw new Error('Format invalide');
        }
    } catch (error) {
        console.error(`❌ INSEE API échoué: ${error.message}`);
        showInseeInfo(inseeGrid);
    }
}

// ============================================================================
// TRANSFORMATION DES DONNÉES
// ============================================================================

const iconMap = {
    'gdp': { icon: 'fas fa-chart-line', color: '#3b82f6' },
    'unemployment': { icon: 'fas fa-users', color: '#10b981' },
    'hicp': { icon: 'fas fa-percentage', color: '#f59e0b' },
    'trade_balance': { icon: 'fas fa-balance-scale', color: '#ef4444' },
    'gini': { icon: 'fas fa-chart-pie', color: '#8b5cf6' }
};

/**
 * Transforme les données Eurostat en cartes d'affichage
 */
function transformEurostatData(indicators) {
    const cards = [];

    for (const [key, indicator] of Object.entries(indicators)) {
        const hasValidData = (indicator.success && indicator.current_value != null)
            || (indicator.value != null);

        if (hasValidData) {
            const iconConfig = iconMap[key] || { icon: 'fas fa-chart-bar', color: '#64748b' };
            const value = indicator.current_value ?? indicator.value;
            const unit = indicator.unit || '';

            let displayValue;
            if (key === 'gdp') {
                displayValue = `${value.toFixed(1)}`;
            } else if (key === 'unemployment' || key === 'hicp') {
                displayValue = `${value.toFixed(1)}%`;
            } else if (key === 'trade_balance') {
                displayValue = `${(value / 1000).toFixed(1)}B`;
            } else if (key === 'gini') {
                displayValue = `${value.toFixed(1)}`;
            } else {
                displayValue = `${value}`;
            }

            cards.push({
                name: indicator.indicator_name || indicator.name || key,
                value: displayValue,
                unit,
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
// RENDU DES CARTES
// ============================================================================

/**
 * Rend les cartes d'indicateurs dans un conteneur
 */
function renderIndicatorCards(container, indicators) {
    if (!container) return;
    container.textContent = '';

    indicators.forEach(indicator => {
        const card = createIndicatorCard(indicator);
        container.appendChild(card);
    });
}

/**
 * Crée une carte d'indicateur
 */
function createIndicatorCard(indicator) {
    const div = document.createElement('div');
    const change = parseFloat(indicator.changePercent || indicator.change_percent || 0);
    const value = indicator.value || indicator.current || '--';
    const name = indicator.name || indicator.label || 'Indicateur';
    const icon = indicator.icon || 'fas fa-chart-line';
    const unit = indicator.unit || '';

    let widgetColor = change > 0 ? '#10b981' : change < 0 ? '#ef4444' : '#3b82f6';
    const arrow = change > 0 ? '▲' : change < 0 ? '▼' : '•';

    div.className = 'indicator-card';
    div.innerHTML = safeHTML`
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
            <span style="color: #ffffff; font-size: 14px; font-weight: 500;">${escapeHtml(name)}</span>
            <i class="${escapeHtml(icon)}" style="color: ${widgetColor}; font-size: 20px;"></i>
        </div>
        <div style="color: #ffffff; font-size: 36px; font-weight: bold; margin-bottom: 12px;">
            ${escapeHtml(String(value))}
        </div>
        <div style="display: flex; justify-content: space-between; align-items: center;">
            <span style="color: ${widgetColor}; font-size: 14px; font-weight: 600;">
                ${arrow} ${Math.abs(change).toFixed(1)}%
            </span>
            <span style="color: #888888; font-size: 12px;">${escapeHtml(unit)}</span>
        </div>
    `;

    return div;
}

/**
 * Ajoute un badge de statut des données
 */
function addDataStatusBadge(container, isRealData) {
    if (!container) return;

    const badge = document.createElement('div');
    badge.className = 'col-span-full text-center py-2';

    if (isRealData) {
        badge.innerHTML = safeHTML`
            <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-green-900/30 text-green-400 border border-green-600/50">
                <i class="fas fa-check-circle mr-2"></i>
                Données réelles Eurostat
            </span>
        `;
    } else {
        badge.innerHTML = safeHTML`
            <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-yellow-900/30 text-yellow-400 border border-yellow-600/50">
                <i class="fas fa-exclamation-triangle mr-2"></i>
                Données de démonstration
            </span>
        `;
    }

    container.appendChild(badge);
}

// ============================================================================
// MESSAGES D'ERREUR
// ============================================================================

function showEurostatError(container) {
    if (!container) return;
    container.innerHTML = safeHTML`
        <div class="col-span-full bg-yellow-900/20 border border-yellow-600/50 rounded-xl p-6 text-center">
            <i class="fas fa-exclamation-triangle text-yellow-400 text-3xl mb-3"></i>
            <p class="text-yellow-200 font-semibold mb-2">Données Eurostat temporairement indisponibles</p>
            <p class="text-yellow-300/70 text-sm">
                Vérifiez votre connexion internet ou réessayez dans quelques instants.
            </p>
            <button onclick="window.EconomicDashboard.france.refresh()" class="mt-4 bg-yellow-600 hover:bg-yellow-700 text-white px-4 py-2 rounded-lg text-sm transition">
                <i class="fas fa-sync-alt mr-2"></i>Réessayer
            </button>
        </div>
    `;
}

function showInseeInfo(container) {
    if (!container) return;
    container.innerHTML = safeHTML`
        <div class="col-span-full bg-blue-900/20 border border-blue-600/50 rounded-xl p-6 text-center">
            <i class="fas fa-info-circle text-blue-400 text-3xl mb-3"></i>
            <p class="text-blue-200 font-semibold mb-2">Données INSEE en cours de chargement</p>
            <p class="text-blue-300/70 text-sm">
                Les données économiques françaises sont disponibles via Eurostat ci-dessus.
            </p>
        </div>
    `;
}

// ============================================================================
// GRAPHIQUE CAC 40
// ============================================================================

/**
 * Charge le graphique CAC 40
 */
export async function loadCac40ChartWithFallback() {
    const periodSelect = document.getElementById('periodSelectFrance');
    const period = periodSelect?.value || '6mo';
    const chartContainer = document.getElementById('chartFrance');

    if (!chartContainer) {
        console.warn('Container chartFrance non trouvé');
        return;
    }

    const fallbackData = generateFallbackData(getPeriodDays(period), 7456, 1.5);

    try {
        // Essayer l'API France
        const response = await fetch(`/indicators/france/api/chart?symbol=^FCHI&period=${period}`);

        if (response.ok) {
            const data = await response.json();
            if (data.success && data.dates && data.prices) {
                updateCac40Display(data);
                renderCac40Chart(chartContainer, data.dates, data.prices, 'CAC 40');
                console.log('✅ Graphique CAC 40 chargé');
                return;
            }
        }

        throw new Error('API non disponible');

    } catch (error) {
        console.log('⚠️ Utilisation des données de fallback CAC 40');
        updateCac40Display({ name: 'CAC 40', current: 7456.32, change: 0.85 });
        renderCac40Chart(chartContainer,
            fallbackData.map(d => d.time),
            fallbackData.map(d => d.value),
            'CAC 40 (Demo)');
    }
}

function getPeriodDays(period) {
    const periods = { '1mo': 30, '3mo': 90, '6mo': 180, '1y': 365, '2y': 730 };
    return periods[period] || 180;
}

function updateCac40Display(data) {
    const infoEl = document.getElementById('cac40Info');
    if (!infoEl) return;

    const change = data.change || 0;
    const current = data.current || 0;
    const arrow = change >= 0 ? '▲' : '▼';
    const colorClass = change >= 0 ? 'text-green-400' : 'text-red-400';

    infoEl.innerHTML = safeHTML`
        <span class="font-semibold text-white">${escapeHtml(data.name || 'CAC 40')}</span>
        <span class="mx-2 text-slate-500">•</span>
        <span class="text-lg font-bold ${colorClass}">${current.toFixed(2)}</span>
        <span class="ml-2 ${colorClass}">${arrow} ${Math.abs(change).toFixed(2)}%</span>
    `;
}

function renderCac40Chart(container, dates, prices, title) {
    // Détruire le graphique existant
    if (chartFrance) {
        chartFrance.remove();
        chartFrance = null;
    }

    // Vérifier LightweightCharts
    if (typeof LightweightCharts === 'undefined') {
        console.error('LightweightCharts non chargé');
        return;
    }

    // Créer le graphique
    chartFrance = LightweightCharts.createChart(container, {
        width: container.clientWidth,
        height: 300,
        layout: {
            background: { type: 'solid', color: '#1a1a2e' },
            textColor: '#d1d5db',
        },
        grid: {
            vertLines: { color: 'rgba(42, 46, 57, 0.5)' },
            horzLines: { color: 'rgba(42, 46, 57, 0.5)' },
        },
        timeScale: {
            borderColor: 'rgba(197, 203, 206, 0.3)',
            timeVisible: true,
        },
    });

    // Créer la série
    chartSeries.main = chartFrance.addAreaSeries({
        lineColor: '#2962FF',
        topColor: 'rgba(41, 98, 255, 0.4)',
        bottomColor: 'rgba(41, 98, 255, 0)',
        lineWidth: 2,
    });

    // Formater et ajouter les données
    const data = dates.map((date, i) => ({
        time: date,
        value: prices[i]
    }));

    chartSeries.main.setData(data);
    chartData = data;

    // Ajuster la vue
    chartFrance.timeScale().fitContent();

    // Redimensionnement
    const resizeObserver = new ResizeObserver(entries => {
        chartFrance.applyOptions({ width: entries[0].contentRect.width });
    });
    resizeObserver.observe(container);
}

// ============================================================================
// INDICATEURS TECHNIQUES
// ============================================================================

/**
 * Active/désactive un indicateur sur le graphique
 */
export function toggleIndicator(indicatorType, period) {
    if (!chartFrance || !chartData) return;

    const seriesKey = `${indicatorType.toLowerCase()}${period}`;

    if (chartSeries[seriesKey]) {
        // Supprimer l'indicateur
        chartFrance.removeSeries(chartSeries[seriesKey]);
        chartSeries[seriesKey] = null;
        return false;
    } else {
        // Ajouter l'indicateur
        const indicatorData = calculateIndicator(chartData, indicatorType, period);
        const colors = { sma20: '#f59e0b', sma50: '#8b5cf6', ema: '#10b981' };

        chartSeries[seriesKey] = chartFrance.addLineSeries({
            color: colors[seriesKey] || '#ffffff',
            lineWidth: 1,
        });
        chartSeries[seriesKey].setData(indicatorData);
        return true;
    }
}

function calculateIndicator(data, type, period) {
    if (type === 'SMA') {
        return calculateSMA(data, period);
    } else if (type === 'EMA') {
        return calculateEMA(data, period);
    }
    return [];
}

function calculateSMA(data, period) {
    const result = [];
    for (let i = period - 1; i < data.length; i++) {
        let sum = 0;
        for (let j = 0; j < period; j++) {
            sum += data[i - j].value;
        }
        result.push({ time: data[i].time, value: sum / period });
    }
    return result;
}

function calculateEMA(data, period) {
    const result = [];
    const multiplier = 2 / (period + 1);

    let sum = 0;
    for (let i = 0; i < period; i++) {
        sum += data[i].value;
    }
    let ema = sum / period;
    result.push({ time: data[period - 1].time, value: ema });

    for (let i = period; i < data.length; i++) {
        ema = (data[i].value - ema) * multiplier + ema;
        result.push({ time: data[i].time, value: ema });
    }

    return result;
}

// ============================================================================
// RAFRAÎCHISSEMENT
// ============================================================================

/**
 * Rafraîchit les données France
 */
export function refresh() {
    console.log('🔄 Rafraîchissement France...');
    loadFranceData();
}

// ============================================================================
// INITIALISATION
// ============================================================================

/**
 * Initialise les event listeners du module France
 */
export function init() {
    const periodSelect = document.getElementById('periodSelectFrance');
    if (periodSelect) {
        periodSelect.addEventListener('change', () => loadCac40ChartWithFallback());
    }

    const sma20Btn = document.getElementById('toggleSMA20France');
    if (sma20Btn) {
        sma20Btn.addEventListener('click', () => {
            const active = toggleIndicator('SMA', 20);
            sma20Btn.classList.toggle('active', active);
        });
    }

    const sma50Btn = document.getElementById('toggleSMA50France');
    if (sma50Btn) {
        sma50Btn.addEventListener('click', () => {
            const active = toggleIndicator('SMA', 50);
            sma50Btn.classList.toggle('active', active);
        });
    }

    console.log('✅ Module France initialisé');
}

// Export par défaut
export default {
    loadFranceData,
    loadCac40ChartWithFallback,
    toggleIndicator,
    refresh,
    init
};
