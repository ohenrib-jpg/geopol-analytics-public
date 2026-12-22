/**
 * Module Stocks - Bourse personnalisee, indices mondiaux
 * Suivi des secteurs, alertes, indices yFinance et AkShare
 */

// ============================================================================
// CHARGEMENT DES DONNEES BOURSE
// ============================================================================

async function loadStocksData() {
    console.log('[Stocks] Chargement...');

    try {
        await loadWorldIndices();
        await loadFixedIndicators();
        await loadUserSectors();
        await loadMainIndexChart();
    } catch (error) {
        console.error('[Stocks] Erreur:', error);
    }
}

async function refreshStocksData() {
    console.log('[Stocks] Rafraichissement...');
    await loadStocksData();
}

// ============================================================================
// INDICES BOURSIERS MONDIAUX
// ============================================================================

async function loadWorldIndices() {
    console.log('[Stocks] Chargement indices mondiaux...');

    try {
        const yfinancePromise = fetch('/economic/api/markets/indices');
        const asianPromise = fetch('/economic/api/markets/asian');

        const [yfinanceRes, asianRes] = await Promise.all([yfinancePromise, asianPromise]);
        const yfinanceData = await yfinanceRes.json();
        const asianData = await asianRes.json();

        if (yfinanceData.success && yfinanceData.data) {
            updateYFinanceIndices(yfinanceData.data);
        }

        if (asianData.success && asianData.data) {
            updateAsianIndices(asianData.data);
        }

        console.log('[Stocks] Indices mondiaux charges');

    } catch (error) {
        console.error('[Stocks] Erreur indices mondiaux:', error);
        showDemoIndices();
    }
}

function updateYFinanceIndices(indices) {
    const mapping = {
        '^GSPC': { value: 'sp500Value', change: 'sp500Change' },
        '^DJI': { value: 'dowValue', change: 'dowChange' },
        '^IXIC': { value: 'nasdaqValue', change: 'nasdaqChange' },
        '^RUT': { value: 'russellValue', change: 'russellChange' },
        '^FCHI': { value: 'cacValue', change: 'cacChange' },
        '^GDAXI': { value: 'daxValue', change: 'daxChange' },
        '^FTSE': { value: 'ftseValue', change: 'ftseChange' },
        '^STOXX50E': { value: 'stoxxValue', change: 'stoxxChange' },
        '^N225': { value: 'nikkeiValue', change: 'nikkeiChange' },
        '^AXJO': { value: 'asxValue', change: 'asxChange' }
    };

    indices.forEach(index => {
        const symbol = index.symbol;
        const elements = mapping[symbol];

        if (elements) {
            updateIndexCard(elements.value, elements.change, index);
        }
    });
}

function updateAsianIndices(indices) {
    const mapping = {
        'sh000001': { value: 'shanghaiValue', change: 'shanghaiChange' },
        'sh000300': { value: 'csi300Value', change: 'csi300Change' },
        'sz399001': { value: 'shenzhenValue', change: 'shenzhenChange' },
        'sz399006': { value: 'chinextValue', change: 'chinextChange' },
        'hsi': { value: 'hangsengValue', change: 'hangsengChange' }
    };

    indices.forEach(index => {
        const symbol = index.symbol;
        const elements = mapping[symbol];

        if (elements) {
            updateIndexCard(elements.value, elements.change, index);
        }
    });
}

function updateIndexCard(valueId, changeId, data) {
    const valueEl = document.getElementById(valueId);
    const changeEl = document.getElementById(changeId);

    if (valueEl && data.value !== undefined) {
        let formattedValue;
        if (data.value >= 10000) {
            formattedValue = data.value.toLocaleString('fr-FR', { maximumFractionDigits: 0 });
        } else {
            formattedValue = data.value.toLocaleString('fr-FR', { maximumFractionDigits: 2 });
        }
        valueEl.textContent = formattedValue;
    }

    if (changeEl && data.change_percent !== undefined) {
        const changePercent = data.change_percent;
        const arrow = changePercent >= 0 ? '▲' : '▼';
        const colorClass = changePercent >= 0 ? 'text-green-400' : 'text-red-400';
        changeEl.innerHTML = safeHTML`<span class="${colorClass}">${arrow} ${Math.abs(changePercent).toFixed(2)}%</span>`;
    }
}

function showDemoIndices() {
    // Phase 4 verite donnees : plus de faux indices
    // Afficher N/A au lieu de prix inventes
    const indices = ['sp500','dow','nasdaq','russell','cac','dax','ftse','stoxx','shanghai','csi300','hangseng','nikkei','asx'];
    indices.forEach(key => {
        const valEl = document.getElementById(`${key}Value`);
        const changeEl = document.getElementById(`${key}Change`);
        if (valEl) valEl.textContent = 'N/A';
        if (changeEl) changeEl.innerHTML = '<span class="text-gray-500">--</span>';
    });
}

function showIndexChart(symbol, name) {
    console.log(`[Stocks] Affichage graphique ${name} (${symbol})`);

    const selector = document.getElementById('mainIndexSelector');
    if (selector) {
        for (let option of selector.options) {
            if (option.value === symbol) {
                selector.value = symbol;
                break;
            }
        }
    }

    loadMainIndexChart(symbol);

    const chartEl = document.getElementById('chartMainIndex');
    if (chartEl) {
        chartEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
}

// ============================================================================
// INDICATEURS FIXES (VIX, Or, Petrole, etc.)
// ============================================================================

async function loadFixedIndicators() {
    try {
        const response = await fetch('/api/stocks/fixed-indicators');
        const data = await response.json();

        if (data.success) {
            updateFixedIndicator('vix', data.vix);
            updateFixedIndicator('gold', data.gold);
            updateFixedIndicator('oil', data.oil);
            updateFixedIndicator('uranium', data.uranium);
            updateFixedIndicator('platinum', data.platinum);
            updateFixedIndicator('silver', data.silver);
            updateFixedIndicator('nickel', data.nickel);
            updateFixedIndicator('copper', data.copper);
        }

        console.log('[Stocks] Indicateurs fixes charges');

    } catch (error) {
        console.error('[Stocks] Erreur indicateurs fixes:', error);
    }
}

function updateFixedIndicator(type, data) {
    if (!data) return;

    const valueEl = document.getElementById(`${type}Value`);
    const changeEl = document.getElementById(`${type}Change`);

    if (valueEl) {
        valueEl.textContent = `$${data.price.toFixed(2)}`;
    }

    if (changeEl) {
        const changePercent = data.changePercent || 0;
        const arrow = changePercent >= 0 ? '▲' : '▼';
        const colorClass = changePercent >= 0 ? 'text-green-400' : 'text-red-400';
        changeEl.innerHTML = safeHTML`<span class="${colorClass}">${arrow} ${Math.abs(changePercent).toFixed(2)}%</span>`;
    }
}

// ============================================================================
// SECTEURS UTILISATEUR
// ============================================================================

async function loadUserSectors() {
    const Core = window.EconomicDashboard?.Core || {};

    try {
        const response = await fetch('/api/stocks/portfolios/sectors');
        const data = await response.json();

        if (data.success) {
            Core.userSectors = data.sectors || [];
            renderSectors();

            const addBtn = document.getElementById('addSectorBtn');
            if (addBtn) {
                if (Core.userSectors.length >= 4) {
                    addBtn.disabled = true;
                    addBtn.classList.add('opacity-50', 'cursor-not-allowed');
                    addBtn.innerHTML = safeHTML`<i class="fas fa-lock mr-2"></i>Maximum atteint (4/4)`;
                } else {
                    addBtn.disabled = false;
                    addBtn.classList.remove('opacity-50', 'cursor-not-allowed');
                    addBtn.innerHTML = safeHTML`<i class="fas fa-plus mr-2"></i>Ajouter un secteur (${Core.userSectors.length}/4)`;
                }
            }
        }

        console.log('[Stocks] Secteurs utilisateur charges');

    } catch (error) {
        console.error('[Stocks] Erreur secteurs:', error);
    }
}

function renderSectors() {
    const Core = window.EconomicDashboard?.Core || {};
    const container = document.getElementById('sectorsContainer');
    if (!container) return;

    const userSectors = Core.userSectors || [];

    if (userSectors.length === 0) {
        container.innerHTML = safeHTML`
            <div class="text-center py-12 text-slate-400">
                <i class="fas fa-folder-open text-4xl mb-4"></i>
                <p>Aucun secteur configure</p>
                <p class="text-sm mt-2">Cliquez sur "Ajouter un secteur" pour commencer</p>
            </div>
        `;
        return;
    }

    container.textContent = '';

    userSectors.forEach(sector => {
        const sectorCard = createSectorCard(sector);
        container.appendChild(sectorCard);
    });

    loadSectorsPrices();
}

function createSectorCard(sector) {
    const div = document.createElement('div');
    div.className = 'bg-slate-800/50 backdrop-blur-sm rounded-xl border border-slate-700 p-6';
    div.innerHTML = safeHTML`
        <div class="flex items-center justify-between mb-4">
            <h4 class="text-lg font-bold text-white">
                <i class="fas fa-folder mr-2 text-blue-400"></i>
                ${sector.sector_name}
            </h4>
            <div class="flex gap-2">
                <button onclick="editSector(${sector.id})" class="text-yellow-400 hover:text-yellow-300 transition">
                    <i class="fas fa-edit"></i>
                </button>
                <button onclick="deleteSector(${sector.id})" class="text-red-400 hover:text-red-300 transition">
                    <i class="fas fa-trash"></i>
                </button>
            </div>
        </div>
        <div id="sector-stocks-${sector.id}" class="space-y-2">
            <div class="text-center py-4 text-slate-400">
                <i class="fas fa-spinner fa-spin"></i> Chargement...
            </div>
        </div>
    `;
    return div;
}

async function loadSectorsPrices() {
    const Core = window.EconomicDashboard?.Core || {};
    const userSectors = Core.userSectors || [];

    for (const sector of userSectors) {
        try {
            const symbols = JSON.parse(sector.stock_symbols || '[]');
            if (symbols.length === 0) continue;

            const response = await fetch('/api/stocks/quotes/multiple', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ symbols })
            });

            const data = await response.json();

            if (data.success) {
                renderSectorStocks(sector.id, data.quotes);
            }

        } catch (error) {
            console.error(`[Stocks] Erreur prix secteur ${sector.id}:`, error);
        }
    }
}

function renderSectorStocks(sectorId, quotes) {
    const container = document.getElementById(`sector-stocks-${sectorId}`);
    if (!container) return;

    container.textContent = '';

    quotes.forEach(quote => {
        const row = document.createElement('div');
        row.className = 'flex items-center justify-between p-3 bg-slate-700/30 rounded-lg hover:bg-slate-700/50 transition';

        const change = quote.changePercent || 0;
        const arrow = change >= 0 ? '▲' : '▼';
        const colorClass = change >= 0 ? 'text-green-400' : 'text-red-400';

        row.innerHTML = safeHTML`
            <div class="flex-1">
                <span class="font-semibold text-white">${quote.symbol}</span>
                <span class="text-sm text-slate-400 ml-2">${quote.name || ''}</span>
            </div>
            <div class="flex items-center gap-4">
                <span class="text-white font-bold">$${quote.price.toFixed(2)}</span>
                <span class="${colorClass} text-sm font-semibold min-w-[80px] text-right">
                    ${arrow} ${Math.abs(change).toFixed(2)}%
                </span>
                <button onclick="openAlertModal('${quote.symbol}')" class="text-yellow-400 hover:text-yellow-300 transition">
                    <i class="fas fa-bell"></i>
                </button>
            </div>
        `;

        container.appendChild(row);
    });
}

// ============================================================================
// GRAPHIQUE INDICE PRINCIPAL
// ============================================================================

async function loadMainIndexChart() {
    const selector = document.getElementById('mainIndexSelector');
    const symbol = selector?.value || '^GSPC';

    try {
        const response = await fetch(`/api/indicators/chart?symbol=${symbol}&period=1mo`);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        if (data.success && data.dates && data.prices) {
            if (typeof renderChart === 'function') {
                renderChart('chartMainIndex', data.dates, data.prices, data.name || symbol, 'mainIndex');
            }
            console.log('[Stocks] Graphique indice principal charge');
        } else {
            throw new Error(data.error || 'Donnees invalides');
        }

    } catch (error) {
        console.error('[Stocks] Erreur graphique indice principal:', error);
        const container = document.getElementById('chartMainIndex');
        if (container) {
            container.innerHTML = safeHTML`
                <div class="flex items-center justify-center h-full text-red-400">
                    <div class="text-center">
                        <i class="fas fa-exclamation-triangle text-4xl mb-3"></i>
                        <p>Erreur: ${error.message}</p>
                    </div>
                </div>
            `;
        }
    }
}

function changeMainIndex() {
    loadMainIndexChart();
}

// Exports
window.loadStocksData = loadStocksData;
window.refreshStocksData = refreshStocksData;
window.loadWorldIndices = loadWorldIndices;
window.showIndexChart = showIndexChart;
window.changeMainIndex = changeMainIndex;
