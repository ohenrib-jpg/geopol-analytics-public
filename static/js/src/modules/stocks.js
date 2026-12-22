/**
 * Module Stocks - GEOPOL Economic Dashboard
 * Gestion de l'onglet Bourse : indices mondiaux, secteurs
 */

import { escapeHtml, fetchAPI, formatNumber } from './utils.js';

let indicesData = [];
let sectorsData = [];

/**
 * Charge les données boursières
 */
export async function loadStocksData() {
    console.log('📈 Chargement des données boursières...');

    try {
        // Charger les indices
        const indices = await fetchAPI('/economic/api/markets/indices');
        if (indices.success) {
            indicesData = indices.data || [];
            renderIndices(indicesData);
        }

        // Charger le résumé
        const summary = await fetchAPI('/economic/api/markets/summary');
        if (summary.success) {
            renderMarketSummary(summary.data);
        }

        console.log('✅ Données boursières chargées');
    } catch (error) {
        console.error('❌ Erreur chargement bourse:', error);
        showStocksError();
    }
}

function renderIndices(indices) {
    const container = document.getElementById('stockIndicesGrid');
    if (!container) return;

    if (!indices || indices.length === 0) {
        container.innerHTML = `
            <div class="col-span-full text-center py-8">
                <i class="fas fa-chart-line text-gray-600 text-4xl mb-3"></i>
                <p class="text-gray-400">Aucun indice disponible</p>
            </div>
        `;
        return;
    }

    // Grouper par région
    const byRegion = {};
    indices.forEach(index => {
        const region = index.region || 'Autres';
        if (!byRegion[region]) byRegion[region] = [];
        byRegion[region].push(index);
    });

    let html = '';
    for (const [region, regionIndices] of Object.entries(byRegion)) {
        html += `
            <div class="col-span-full">
                <h3 class="text-lg font-semibold text-white mb-3 flex items-center">
                    <i class="fas fa-globe mr-2 text-blue-400"></i>
                    ${escapeHtml(region)}
                </h3>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        `;

        regionIndices.forEach(index => {
            const change = index.change_percent || 0;
            const isPositive = change >= 0;
            const colorClass = isPositive ? 'text-green-400' : 'text-red-400';
            const bgClass = isPositive ? 'border-green-600/30' : 'border-red-600/30';
            const arrow = isPositive ? '▲' : '▼';

            // Échapper les valeurs potentiellement dangereuses
            const escapedSymbol = escapeHtml(index.symbol);
            const escapedName = escapeHtml(index.name);
            const escapedCountry = escapeHtml(index.country || '');

            html += `
                <div class="bg-gray-800 rounded-xl p-4 border ${bgClass} hover:bg-gray-750 transition cursor-pointer"
                     onclick="window.EconomicDashboard.stocks.showIndexChart('${escapedSymbol}')">
                    <div class="flex justify-between items-start mb-2">
                        <div>
                            <span class="text-white font-semibold">${escapedName}</span>
                            <span class="text-gray-500 text-sm ml-2">${escapedSymbol}</span>
                        </div>
                        <span class="text-xs text-gray-500">${escapedCountry}</span>
                    </div>
                    <div class="flex items-end justify-between">
                        <span class="text-2xl font-bold text-white">
                            ${index.current_price ? formatNumber(index.current_price) : 'N/A'}
                        </span>
                        <span class="${colorClass} font-semibold">
                            ${arrow} ${Math.abs(change).toFixed(2)}%
                        </span>
                    </div>
                </div>
            `;
        });

        html += '</div></div>';
    }

    container.innerHTML = html;
}

function renderMarketSummary(summary) {
    const container = document.getElementById('marketSummary');
    if (!container || !summary) return;

    const { gainers = 0, losers = 0, unchanged = 0 } = summary;
    const total = gainers + losers + unchanged;

    container.innerHTML = `
        <div class="flex items-center space-x-6">
            <div class="text-center">
                <div class="text-green-400 text-2xl font-bold">${gainers}</div>
                <div class="text-gray-400 text-sm">Hausse</div>
            </div>
            <div class="text-center">
                <div class="text-red-400 text-2xl font-bold">${losers}</div>
                <div class="text-gray-400 text-sm">Baisse</div>
            </div>
            <div class="text-center">
                <div class="text-gray-400 text-2xl font-bold">${unchanged}</div>
                <div class="text-gray-400 text-sm">Stable</div>
            </div>
        </div>
    `;
}

function showStocksError() {
    const container = document.getElementById('stockIndicesGrid');
    if (!container) return;

    container.innerHTML = `
        <div class="col-span-full bg-red-900/20 border border-red-600/50 rounded-xl p-6 text-center">
            <i class="fas fa-exclamation-circle text-red-400 text-3xl mb-3"></i>
            <p class="text-red-200 font-semibold">Erreur de chargement des données boursières</p>
            <button onclick="window.EconomicDashboard.stocks.refresh()"
                    class="mt-4 bg-red-600 hover:bg-red-700 text-white px-4 py-2 rounded-lg text-sm">
                Réessayer
            </button>
        </div>
    `;
}

export function showIndexChart(symbol) {
    console.log('📊 Affichage graphique pour:', symbol);
    // TODO: Implémenter modal avec graphique détaillé
    const modal = document.getElementById('indexChartModal');
    if (modal) {
        modal.classList.remove('hidden');
        loadIndexChartData(symbol);
    }
}

async function loadIndexChartData(symbol) {
    // À implémenter
}

export function refresh() {
    console.log('🔄 Rafraîchissement Stocks...');
    loadStocksData();
}

export function init() {
    console.log('✅ Module Stocks initialisé');
}

export default {
    loadStocksData,
    showIndexChart,
    refresh,
    init
};
