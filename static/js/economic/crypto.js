/**
 * Module Crypto - Cryptomonnaies
 * Bitcoin, Ethereum, et autres cryptos via CoinGecko
 */

// ============================================================================
// CHARGEMENT DES DONNEES CRYPTO
// ============================================================================

function refreshCryptoData() {
    console.log('[Crypto] Actualisation...');
    loadCryptoData();
}

async function loadCryptoData() {
    console.log('[Crypto] Chargement...');

    const cryptoGrid = document.getElementById('cryptoGrid');
    if (cryptoGrid) {
        cryptoGrid.innerHTML = safeHTML`
            <div class="text-center py-8 text-slate-400 col-span-full">
                <i class="fas fa-spinner fa-spin text-3xl mb-3"></i>
                <p>Chargement des donnees cryptomonnaies...</p>
            </div>
        `;
    }

    try {
        const response = await fetch('/api/indicators/crypto?list=true');
        const data = await response.json();

        if (data.success) {
            updateCryptoGrid(data.cryptos);
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        console.error('[Crypto] Erreur:', error);
        if (cryptoGrid) {
            cryptoGrid.innerHTML = safeHTML`
                <div class="text-center py-8 text-slate-400 col-span-full">
                    <i class="fas fa-exclamation-triangle text-3xl mb-3"></i>
                    <p>Erreur lors du chargement des donnees cryptos</p>
                    <p class="text-sm mt-2">${error.message}</p>
                </div>
            `;
        }
    }
}

function updateCryptoGrid(cryptos) {
    const cryptoGrid = document.getElementById('cryptoGrid');
    if (!cryptoGrid) return;

    let html = '';
    for (const [symbol, cryptoData] of Object.entries(cryptos)) {
        if (!cryptoData) {
            html += `
                <div class="crypto-card bg-slate-800/50 border border-slate-700 rounded-xl p-4">
                    <div class="text-center py-4 text-slate-500">
                        <i class="fas fa-question-circle text-2xl mb-2"></i>
                        <p class="font-mono text-sm">${symbol}</p>
                        <p class="text-xs">Donnees non disponibles</p>
                    </div>
                </div>
            `;
            continue;
        }

        const price = cryptoData.price || 0;
        const change = cryptoData.change || 0;
        const trend = cryptoData.trend || 'neutral';
        const name = cryptoData.name || symbol;

        const changeColor = trend === 'up' ? 'text-green-400' : trend === 'down' ? 'text-red-400' : 'text-slate-400';
        const changeIcon = trend === 'up' ? 'fa-arrow-up' : trend === 'down' ? 'fa-arrow-down' : 'fa-minus';

        html += `
            <div class="crypto-card bg-gradient-to-br from-slate-800/50 to-purple-900/20 border border-purple-500/30 rounded-xl p-4 hover:border-purple-500/60 transition-colors cursor-pointer" onclick="selectCrypto('${symbol}')">
                <div class="flex justify-between items-start mb-3">
                    <div>
                        <h4 class="font-bold text-white text-lg">${name}</h4>
                        <p class="text-xs text-slate-400 font-mono">${symbol}</p>
                    </div>
                    <i class="fas fa-coins text-xl text-purple-400"></i>
                </div>
                <div class="mt-4">
                    <div class="text-2xl font-bold text-white">$${price.toFixed(2)}</div>
                    <div class="flex items-center mt-1 ${changeColor}">
                        <i class="fas ${changeIcon} mr-1 text-sm"></i>
                        <span class="font-semibold">${change > 0 ? '+' : ''}${change.toFixed(2)}%</span>
                    </div>
                </div>
            </div>
        `;
    }

    cryptoGrid.innerHTML = html;
}

function selectCrypto(symbol) {
    const selector = document.getElementById('cryptoSelector');
    if (selector) {
        selector.value = symbol;
        changeCrypto();
    }
}

async function changeCrypto() {
    const selector = document.getElementById('cryptoSelector');
    const selected = selector?.value || 'bitcoin';
    console.log(`[Crypto] Changement: ${selected}`);

    const infoEl = document.getElementById('cryptoInfo');
    if (infoEl) {
        infoEl.textContent = `Crypto selectionnee: ${selected}`;
    }

    try {
        const response = await fetch(`/api/indicators/crypto?symbol=${selected}`);
        const data = await response.json();

        if (data.success) {
            updateCryptoChart(data);
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        console.error('[Crypto] Erreur graphique:', error);
        const chartContainer = document.getElementById('chartCrypto');
        if (chartContainer) {
            chartContainer.innerHTML = safeHTML`
                <div class="text-center py-12 text-slate-400">
                    <i class="fas fa-exclamation-triangle text-3xl mb-3"></i>
                    <p>Impossible de charger le graphique</p>
                    <p class="text-sm">${error.message}</p>
                </div>
            `;
        }
    }
}

function updateCryptoChart(data) {
    const chartContainer = document.getElementById('chartCrypto');
    if (!chartContainer) return;

    const price = data.current_price || data.price || 0;
    const change = data.change_percent || data.change || 0;
    const name = data.name || data.symbol || 'Crypto';

    // Si on a des donnees historiques, utiliser le graphique
    if (data.dates && data.prices && typeof renderChart === 'function') {
        renderChart('chartCrypto', data.dates, data.prices, name, 'crypto');
    } else {
        // Sinon, afficher un resume
        const changeColor = change >= 0 ? 'text-green-400' : 'text-red-400';
        const arrow = change >= 0 ? '▲' : '▼';

        chartContainer.innerHTML = safeHTML`
            <div class="text-center py-8 text-slate-300">
                <h4 class="text-xl font-bold mb-2">${name}</h4>
                <p class="text-3xl font-bold text-white mb-2">$${price.toFixed(2)}</p>
                <p class="${changeColor} text-lg font-semibold">
                    ${arrow} ${Math.abs(change).toFixed(2)}%
                </p>
                <p class="text-sm text-slate-500 mt-4">
                    Graphique historique non disponible
                </p>
            </div>
        `;
    }
}

// Exports
window.loadCryptoData = loadCryptoData;
window.refreshCryptoData = refreshCryptoData;
window.selectCrypto = selectCrypto;
window.changeCrypto = changeCrypto;
