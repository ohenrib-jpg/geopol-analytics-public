/**
 * Module Trade - Balances commerciales
 * Donnees Comtrade, imports/exports par pays et produit
 */

// ============================================================================
// CHARGEMENT DES DONNEES COMMERCIALES
// ============================================================================

function refreshTradeData() {
    console.log('[Trade] Actualisation...');
    loadTradeData();
}

async function loadTradeData() {
    const countryEl = document.getElementById('tradeCountrySelect');
    const productEl = document.getElementById('tradeProductSelect');
    const yearEl = document.getElementById('tradeYearSelect');

    const country = countryEl?.value || 'FRA';
    const product = productEl?.value || 'all';
    const year = yearEl?.value || '2023';

    console.log(`[Trade] Chargement: ${country} - ${product} - ${year}`);

    const tbody = document.getElementById('tradeBalanceBody');
    if (tbody) {
        tbody.innerHTML = safeHTML`
            <tr class="text-center py-8 text-slate-400">
                <td colspan="6" class="px-4 py-8">
                    <i class="fas fa-spinner fa-spin text-3xl mb-3"></i>
                    <p>Chargement des donnees commerciales...</p>
                    <p class="text-sm mt-2">Pays: ${country}, Produit: ${product}, Annee: ${year}</p>
                </td>
            </tr>
        `;
    }

    try {
        const response = await fetch(`/api/indicators/trade?country=${country}&product=${product}&year=${year}`);
        const data = await response.json();

        if (data.success) {
            updateTradeTable(data);
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        console.error('[Trade] Erreur:', error);
        if (tbody) {
            tbody.innerHTML = safeHTML`
                <tr class="text-center py-8 text-slate-400">
                    <td colspan="6" class="px-4 py-8">
                        <i class="fas fa-exclamation-triangle text-3xl mb-3"></i>
                        <p>Erreur lors du chargement des donnees</p>
                        <p class="text-sm mt-2">${error.message}</p>
                    </td>
                </tr>
            `;
        }
    }
}

function updateTradeTable(data) {
    const tbody = document.getElementById('tradeBalanceBody');
    if (!tbody) return;

    if (data.products) {
        // Mode multi-produits
        let html = '';
        for (const [hsCode, productData] of Object.entries(data.products)) {
            if (!productData) {
                html += `
                    <tr class="text-center text-slate-500">
                        <td colspan="6" class="px-4 py-4">
                            Donnees non disponibles pour ${hsCode}
                        </td>
                    </tr>
                `;
                continue;
            }

            const imports = productData.imports || 0;
            const exports = productData.exports || 0;
            const balance = productData.balance || 0;
            const dependency = productData.dependency_ratio || 0;

            html += `
                <tr class="hover:bg-slate-800/50 transition-colors">
                    <td class="px-4 py-3 text-left">${productData.name}</td>
                    <td class="px-4 py-3 text-center font-mono">${hsCode}</td>
                    <td class="px-4 py-3 text-right ${imports > 0 ? 'text-amber-400' : 'text-slate-400'}">${imports.toFixed(1)}</td>
                    <td class="px-4 py-3 text-right ${exports > 0 ? 'text-green-400' : 'text-slate-400'}">${exports.toFixed(1)}</td>
                    <td class="px-4 py-3 text-right ${balance > 0 ? 'text-green-400' : balance < 0 ? 'text-red-400' : 'text-slate-400'}">${balance.toFixed(1)}</td>
                    <td class="px-4 py-3 text-center">
                        <span class="inline-block px-3 py-1 rounded-full text-xs font-semibold ${dependency > 50 ? 'bg-red-500/20 text-red-300' : dependency > 25 ? 'bg-amber-500/20 text-amber-300' : 'bg-green-500/20 text-green-300'}">
                            ${dependency.toFixed(1)}%
                        </span>
                    </td>
                </tr>
            `;
        }
        tbody.innerHTML = html;
    } else if (data.product) {
        // Mode produit unique
        const p = data.product;
        const imports = p.imports || 0;
        const exports = p.exports || 0;
        const balance = p.balance || 0;
        const dependency = p.dependency_ratio || 0;

        tbody.innerHTML = safeHTML`
            <tr class="hover:bg-slate-800/50 transition-colors">
                <td class="px-4 py-3 text-left">${p.name}</td>
                <td class="px-4 py-3 text-center font-mono">${p.hs_code}</td>
                <td class="px-4 py-3 text-right ${imports > 0 ? 'text-amber-400' : 'text-slate-400'}">${imports.toFixed(1)}</td>
                <td class="px-4 py-3 text-right ${exports > 0 ? 'text-green-400' : 'text-slate-400'}">${exports.toFixed(1)}</td>
                <td class="px-4 py-3 text-right ${balance > 0 ? 'text-green-400' : balance < 0 ? 'text-red-400' : 'text-slate-400'}">${balance.toFixed(1)}</td>
                <td class="px-4 py-3 text-center">
                    <span class="inline-block px-3 py-1 rounded-full text-xs font-semibold ${dependency > 50 ? 'bg-red-500/20 text-red-300' : dependency > 25 ? 'bg-amber-500/20 text-amber-300' : 'bg-green-500/20 text-green-300'}">
                        ${dependency.toFixed(1)}%
                    </span>
                </td>
            </tr>
        `;
    } else {
        tbody.innerHTML = safeHTML`
            <tr class="text-center py-8 text-slate-400">
                <td colspan="6" class="px-4 py-8">
                    <i class="fas fa-database text-3xl mb-3"></i>
                    <p>Aucune donnee disponible</p>
                </td>
            </tr>
        `;
    }
}

// Exports
window.loadTradeData = loadTradeData;
window.refreshTradeData = refreshTradeData;
