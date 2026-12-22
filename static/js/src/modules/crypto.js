/**
 * Module Crypto - GEOPOL Economic Dashboard
 * Gestion de l'onglet Cryptomonnaies
 */

import { escapeHtml, fetchAPI, formatNumber } from './utils.js';

let cryptoData = [];
let chartCrypto = null;

/**
 * Charge les données crypto
 */
export async function loadCryptoData() {
    console.log('₿ Chargement des données crypto...');

    try {
        const data = await fetchAPI('/economic/api/crypto/prices');

        if (data.success) {
            cryptoData = data.data || [];
            renderCryptoCards(cryptoData);
            renderCryptoChart(cryptoData);
            console.log('✅ Données crypto chargées');
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        console.error('❌ Erreur chargement crypto:', error);
        showCryptoError(error.message);
    }
}

function renderCryptoCards(cryptos) {
    const container = document.getElementById('cryptoGrid');
    if (!container) return;

    if (!cryptos || cryptos.length === 0) {
        container.innerHTML = safeHTML`
            <div class="col-span-full text-center py-8">
                <i class="fab fa-bitcoin text-gray-600 text-4xl mb-3"></i>
                <p class="text-gray-400">Aucune crypto disponible</p>
            </div>
        `;
        return;
    }

    container.innerHTML = cryptos.map(crypto => {
        const change = crypto.change_24h || 0;
        const isPositive = change >= 0;
        const colorClass = isPositive ? 'text-green-400' : 'text-red-400';
        const bgGradient = isPositive
            ? 'from-green-900/20 to-gray-800'
            : 'from-red-900/20 to-gray-800';
        const arrow = isPositive ? '▲' : '▼';

        return `
            <div class="bg-gradient-to-br ${bgGradient} rounded-xl p-4 border border-gray-700 hover:border-gray-600 transition cursor-pointer"
                 onclick="window.EconomicDashboard.crypto.showCryptoDetails('${escapeHtml(crypto.symbol)}')">
                <div class="flex items-center justify-between mb-3">
                    <div class="flex items-center space-x-3">
                        ${crypto.image ? `<img src="${escapeHtml(crypto.image)}" class="w-8 h-8 rounded-full" alt="${escapeHtml(crypto.name)}">` : ''}
                        <div>
                            <div class="text-white font-semibold">${escapeHtml(crypto.name)}</div>
                            <div class="text-gray-500 text-sm uppercase">${escapeHtml(crypto.symbol)}</div>
                        </div>
                    </div>
                    <span class="text-gray-500 text-sm">#${crypto.rank || '-'}</span>
                </div>
                <div class="flex items-end justify-between">
                    <div>
                        <div class="text-2xl font-bold text-white">
                            $${formatNumber(crypto.price, crypto.price < 1 ? 4 : 2)}
                        </div>
                        <div class="text-gray-400 text-sm">
                            Vol: $${formatNumber(crypto.volume_24h / 1e9, 1)}B
                        </div>
                    </div>
                    <div class="text-right">
                        <div class="${colorClass} font-bold text-lg">
                            ${arrow} ${Math.abs(change).toFixed(2)}%
                        </div>
                        <div class="text-gray-500 text-xs">24h</div>
                    </div>
                </div>
                ${crypto.market_cap ? `
                    <div class="mt-3 pt-3 border-t border-gray-700">
                        <div class="text-gray-400 text-sm">
                            Cap: $${formatNumber(crypto.market_cap / 1e9, 1)}B
                        </div>
                    </div>
                ` : ''}
            </div>
        `;
    }).join('');
}

function renderCryptoChart(cryptos) {
    const container = document.getElementById('chartCrypto');
    if (!container || typeof Chart === 'undefined') return;

    if (chartCrypto) {
        chartCrypto.destroy();
    }

    const top5 = cryptos.slice(0, 5);

    const ctx = container.getContext('2d');
    chartCrypto = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: top5.map(c => c.name),
            datasets: [{
                data: top5.map(c => c.market_cap || 0),
                backgroundColor: [
                    '#f7931a', // Bitcoin orange
                    '#627eea', // Ethereum blue
                    '#00d4aa', // Tether green
                    '#f3ba2f', // Binance yellow
                    '#345d9d', // Cardano blue
                ],
                borderWidth: 0
            }]
        },
        options: {
            responsive: true,
            plugins: {
                legend: {
                    position: 'right',
                    labels: { color: '#d1d5db' }
                },
                title: {
                    display: true,
                    text: 'Répartition Market Cap (Top 5)',
                    color: '#d1d5db'
                }
            }
        }
    });
}

function showCryptoError(message) {
    const container = document.getElementById('cryptoGrid');
    if (!container) return;

    container.innerHTML = safeHTML`
        <div class="col-span-full bg-red-900/20 border border-red-600/50 rounded-xl p-6 text-center">
            <i class="fas fa-exclamation-circle text-red-400 text-3xl mb-3"></i>
            <p class="text-red-200 font-semibold mb-2">Erreur de chargement des cryptos</p>
            <p class="text-gray-400 text-sm mb-4">${escapeHtml(message)}</p>
            <button onclick="window.EconomicDashboard.crypto.refresh()"
                    class="bg-red-600 hover:bg-red-700 text-white px-4 py-2 rounded-lg text-sm">
                Réessayer
            </button>
        </div>
    `;
}

export function showCryptoDetails(symbol) {
    console.log('🔍 Détails crypto:', symbol);
    // TODO: Implémenter modal avec détails et graphique historique
}

export function refresh() {
    console.log('🔄 Rafraîchissement Crypto...');
    loadCryptoData();
}

export function init() {
    console.log('✅ Module Crypto initialisé');
}

export default {
    loadCryptoData,
    showCryptoDetails,
    refresh,
    init
};
