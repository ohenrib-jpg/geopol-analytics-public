/**
 * Module Trade - GEOPOL Economic Dashboard
 * Gestion de l'onglet Balances Commerciales (COMTRADE)
 */

import { escapeHtml, fetchAPI, formatNumber } from './utils.js';

let tradeData = [];
let chartTrade = null;

/**
 * Charge les données de balance commerciale
 */
export async function loadTradeData() {
    console.log('🚢 Chargement des balances commerciales...');

    const countrySelect = document.getElementById('tradeCountrySelect');
    const yearSelect = document.getElementById('tradeYearSelect');

    const country = countrySelect?.value || 'FRA';
    const year = yearSelect?.value || '2023';

    try {
        const data = await fetchAPI(`/economic/api/trade/balance?country=${country}&year=${year}`);

        if (data.success) {
            tradeData = data.data || [];
            renderTradeBalance(data);
            renderTradePartners(data.partners || []);
            renderTradeChart(data);
            console.log('✅ Données commerciales chargées');
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        console.error('❌ Erreur chargement trade:', error);
        showTradeError(error.message);
    }
}

function renderTradeBalance(data) {
    const container = document.getElementById('tradeBalanceCard');
    if (!container) return;

    const balance = data.balance || 0;
    const exports = data.exports || 0;
    const imports = data.imports || 0;
    const isPositive = balance >= 0;
    const colorClass = isPositive ? 'text-green-400' : 'text-red-400';

    container.innerHTML = safeHTML`
        <div class="text-center mb-4">
            <h3 class="text-gray-400 text-sm uppercase tracking-wide mb-2">Balance Commerciale</h3>
            <div class="text-4xl font-bold ${colorClass}">
                ${isPositive ? '+' : ''}${formatNumber(balance / 1e9, 1)} Mds €
            </div>
        </div>
        <div class="grid grid-cols-2 gap-4 text-center">
            <div class="bg-gray-700/50 rounded-lg p-3">
                <div class="text-green-400 text-xl font-bold">${formatNumber(exports / 1e9, 1)} Mds</div>
                <div class="text-gray-400 text-sm">Exportations</div>
            </div>
            <div class="bg-gray-700/50 rounded-lg p-3">
                <div class="text-red-400 text-xl font-bold">${formatNumber(imports / 1e9, 1)} Mds</div>
                <div class="text-gray-400 text-sm">Importations</div>
            </div>
        </div>
    `;
}

function renderTradePartners(partners) {
    const container = document.getElementById('tradePartnersGrid');
    if (!container) return;

    if (!partners || partners.length === 0) {
        container.innerHTML = safeHTML`
            <p class="text-gray-400 text-center col-span-full">Aucun partenaire commercial disponible</p>
        `;
        return;
    }

    container.innerHTML = partners.slice(0, 10).map((partner, i) => {
        const balance = partner.balance || 0;
        const isPositive = balance >= 0;
        const colorClass = isPositive ? 'text-green-400' : 'text-red-400';

        return `
            <div class="bg-gray-800 rounded-lg p-4 flex items-center justify-between">
                <div class="flex items-center space-x-3">
                    <span class="text-gray-500 font-mono">${i + 1}</span>
                    <div>
                        <div class="text-white font-medium">${escapeHtml(partner.name)}</div>
                        <div class="text-gray-400 text-sm">${escapeHtml(partner.code)}</div>
                    </div>
                </div>
                <div class="text-right">
                    <div class="${colorClass} font-bold">
                        ${isPositive ? '+' : ''}${formatNumber(balance / 1e9, 1)} Mds
                    </div>
                </div>
            </div>
        `;
    }).join('');
}

function renderTradeChart(data) {
    const container = document.getElementById('chartTrade');
    if (!container) return;

    // Utiliser Chart.js si disponible
    if (typeof Chart === 'undefined') {
        console.warn('Chart.js non disponible');
        return;
    }

    const historical = data.historical || [];
    if (historical.length === 0) return;

    // Détruire le graphique existant
    if (chartTrade) {
        chartTrade.destroy();
    }

    const ctx = container.getContext('2d');
    chartTrade = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: historical.map(h => h.year),
            datasets: [
                {
                    label: 'Exportations',
                    data: historical.map(h => h.exports / 1e9),
                    backgroundColor: 'rgba(16, 185, 129, 0.7)',
                },
                {
                    label: 'Importations',
                    data: historical.map(h => h.imports / 1e9),
                    backgroundColor: 'rgba(239, 68, 68, 0.7)',
                }
            ]
        },
        options: {
            responsive: true,
            plugins: {
                legend: { labels: { color: '#d1d5db' } }
            },
            scales: {
                y: {
                    ticks: { color: '#d1d5db' },
                    grid: { color: 'rgba(255,255,255,0.1)' }
                },
                x: {
                    ticks: { color: '#d1d5db' },
                    grid: { color: 'rgba(255,255,255,0.1)' }
                }
            }
        }
    });
}

function showTradeError(message) {
    const container = document.getElementById('tradeBalanceCard');
    if (!container) return;

    container.innerHTML = safeHTML`
        <div class="text-center py-8">
            <i class="fas fa-exclamation-triangle text-yellow-400 text-3xl mb-3"></i>
            <p class="text-yellow-200 font-semibold mb-2">Données commerciales indisponibles</p>
            <p class="text-gray-400 text-sm mb-4">${escapeHtml(message)}</p>
            <button onclick="window.EconomicDashboard.trade.refresh()"
                    class="bg-yellow-600 hover:bg-yellow-700 text-white px-4 py-2 rounded-lg text-sm">
                Réessayer
            </button>
        </div>
    `;
}

export function refresh() {
    console.log('🔄 Rafraîchissement Trade...');
    loadTradeData();
}

export function init() {
    const countrySelect = document.getElementById('tradeCountrySelect');
    const yearSelect = document.getElementById('tradeYearSelect');

    if (countrySelect) {
        countrySelect.addEventListener('change', loadTradeData);
    }
    if (yearSelect) {
        yearSelect.addEventListener('change', loadTradeData);
    }

    console.log('✅ Module Trade initialisé');
}

export default {
    loadTradeData,
    refresh,
    init
};
