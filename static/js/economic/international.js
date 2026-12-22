/**
 * Module International - Indices boursiers mondiaux
 * S&P500, Dow Jones, NASDAQ, DAX, FTSE, Nikkei, etc.
 */

// ============================================================================
// CHARGEMENT DES DONNEES INTERNATIONALES
// ============================================================================

async function loadInternationalData() {
    console.log('[International] Chargement...');

    try {
        await loadInternationalIndices();
        await loadEuropeanIndices();
        await loadInternationalChart();
    } catch (error) {
        console.error('[International] Erreur:', error);
    }
}

async function loadInternationalIndices() {
    try {
        const symbols = ['^GSPC', '^DJI', '^IXIC', '^N225', '^HSI'];
        const response = await fetch('/api/indicators/quotes', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbols })
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        const grid = document.getElementById('internationalIndices');
        if (grid) {
            grid.textContent = '';

            if (data.success && data.quotes) {
                data.quotes.forEach(quote => {
                    const card = createIndexCard(quote);
                    grid.appendChild(card);
                });
            } else {
                grid.innerHTML = safeHTML`<div class="col-span-full text-center py-4 text-slate-400">Aucune donnee disponible</div>`;
            }
        }

        console.log('[International] Indices charges');

    } catch (error) {
        console.error('[International] Erreur indices:', error);
        const grid = document.getElementById('internationalIndices');
        if (grid) {
            grid.innerHTML = safeHTML`<div class="col-span-full text-center py-4 text-red-400">Erreur: ${error.message}</div>`;
        }
    }
}

async function loadEuropeanIndices() {
    try {
        const symbols = ['^FCHI', '^GDAXI', '^FTSE'];
        const response = await fetch('/api/indicators/quotes', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbols })
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        const grid = document.getElementById('europeanIndices');
        if (grid) {
            grid.textContent = '';

            if (data.success && data.quotes) {
                data.quotes.forEach(quote => {
                    const card = createIndexCard(quote);
                    grid.appendChild(card);
                });
            } else {
                grid.innerHTML = safeHTML`<div class="col-span-full text-center py-4 text-slate-400">Aucune donnee disponible</div>`;
            }
        }

        console.log('[International] Indices europeens charges');

    } catch (error) {
        console.error('[International] Erreur indices europeens:', error);
        const grid = document.getElementById('europeanIndices');
        if (grid) {
            grid.innerHTML = safeHTML`<div class="col-span-full text-center py-4 text-red-400">Erreur: ${error.message}</div>`;
        }
    }
}

async function loadInternationalChart() {
    const symbolEl = document.getElementById('indexSelector');
    const periodEl = document.getElementById('periodSelectInternational');

    const symbol = symbolEl?.value || '^GSPC';
    const period = periodEl?.value || '6mo';

    try {
        const response = await fetch(`/api/indicators/chart?symbol=${symbol}&period=${period}`);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        if (!data.success) {
            throw new Error(data.error || 'Erreur graphique');
        }

        // Mettre a jour les infos
        const infoEl = document.getElementById('indexInfo');
        if (infoEl) {
            const change = data.change || 0;
            const colorClass = change >= 0 ? 'text-green-400' : 'text-red-400';
            const arrow = change >= 0 ? '▲' : '▼';

            infoEl.innerHTML = safeHTML`
                <span class="font-semibold text-white">${data.name || symbol}</span>
                <span class="mx-2">•</span>
                <span class="text-lg font-bold ${colorClass}">
                    ${data.current?.toFixed(2) || '--'}
                </span>
                <span class="ml-2 ${colorClass}">
                    ${arrow} ${Math.abs(change).toFixed(2)}%
                </span>
            `;
        }

        // Creer le graphique
        if (typeof renderChart === 'function') {
            renderChart('chartInternational', data.dates, data.prices, data.name || symbol, 'international');
        }

        console.log('[International] Graphique charge');

    } catch (error) {
        console.error('[International] Erreur graphique:', error);
        const infoEl = document.getElementById('indexInfo');
        if (infoEl) {
            infoEl.innerHTML = safeHTML`<span class="text-red-400">Erreur de chargement</span>`;
        }
    }
}

function changeInternationalIndex() {
    loadInternationalChart();
}

function refreshInternationalData() {
    console.log('[International] Rafraichissement...');
    loadInternationalData();
}

// Event listeners
document.addEventListener('DOMContentLoaded', () => {
    const periodSelect = document.getElementById('periodSelectInternational');
    if (periodSelect) {
        periodSelect.addEventListener('change', () => loadInternationalChart());
    }

    const sma20Intl = document.getElementById('toggleSMA20International');
    if (sma20Intl) {
        sma20Intl.addEventListener('click', () => {
            if (typeof toggleIndicator === 'function') {
                toggleIndicator('international', 'SMA', 20, 'toggleSMA20International');
            }
        });
    }

    const emaIntl = document.getElementById('toggleEMAInternational');
    if (emaIntl) {
        emaIntl.addEventListener('click', () => {
            if (typeof toggleIndicator === 'function') {
                toggleIndicator('international', 'EMA', 20, 'toggleEMAInternational');
            }
        });
    }
});

// Exports
window.loadInternationalData = loadInternationalData;
window.refreshInternationalData = refreshInternationalData;
window.changeInternationalIndex = changeInternationalIndex;
