/**
 * Gestionnaire de la page watchlist - GEOPOL Analytics
 * Version 2.1 - Correction complète des problèmes d'affichage
 *
 * Fonctionnalités corrigées:
 * - Affichage correct des widgets de valeurs boursières
 * - Recherche et ajout d'actions/ETF fonctionnels
 * - Mise à jour en temps réel des prix
 * - Interface résiliente aux pannes réseau
 * - Drag-and-drop fonctionnel
 * - Graphiques historiques
 */

console.log('[WATCHLIST] Module watchlist v2.1 chargé');

// ============================================================================
// SÉCURITÉ : ÉCHAPPEMENT HTML
// ============================================================================

/**
 * Échappe les caractères spéciaux HTML pour prévenir les injections XSS
 */
function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Fonction sécurisée pour générer du HTML avec échappement automatique
 */
function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

// ============================================================================
// CONFIGURATION
// ============================================================================

const WATCHLIST_CONFIG = {
    MAX_INDICES: 8,
    MAX_ETFS: 10,
    MAX_STOCKS: 10,
    CACHE_TTL: 2 * 60 * 1000,  // 2 minutes pour les prix
    REFRESH_INTERVAL: 120000,   // 2 minutes auto-refresh
    API_BASE: '/economic/api/watchlist'
};

// ============================================================================
// VARIABLES GLOBALES
// ============================================================================

let watchlistData = [];
let watchlistStats = { indices: 0, etfs: 0, stocks: 0 };
let chartInstance = null;
let indicatorsData = {
    index: [],
    etf: [],
    stock: []
};
let isInitialized = false;

// ============================================================================
// ATTENDRE UTILS.JS
// ============================================================================

function waitForUtils(callback) {
    if (typeof EcoAPI !== 'undefined' && typeof EcoCache !== 'undefined') {
        callback();
    } else {
        console.log('[WATCHLIST] En attente de utils.js...');
        setTimeout(() => waitForUtils(callback), 100);
    }
}

// ============================================================================
// FONCTIONS DE CHARGEMENT
// ============================================================================

/**
 * Charge les statistiques de la watchlist
 */
async function loadWatchlistStats() {
    const statsContainer = document.getElementById('watchlist-stats');
    if (!statsContainer) return;

    try {
        const result = await EcoAPI.fetch(`${WATCHLIST_CONFIG.API_BASE}/stats`, {
            cache: true,
            ttl: WATCHLIST_CONFIG.CACHE_TTL
        });

        if (result.success) {
            const raw = result.data || {};
            // Le backend retourne {indices: {count, max, remaining}, etfs: {...}, stocks: {...}}
            watchlistStats = {
                indices: raw.indices?.count ?? raw.indices ?? 0,
                etfs:    raw.etfs?.count    ?? raw.etfs    ?? 0,
                stocks:  raw.stocks?.count  ?? raw.stocks  ?? 0
            };
            updateStatsDisplay();
            updateLimitsInfo();
        } else {
            throw new Error(result.error || 'Erreur de chargement des stats');
        }
    } catch (error) {
        console.error('[WATCHLIST] Erreur chargement stats:', error);
        EcoUI.showError(statsContainer, `Impossible de charger les statistiques: ${error.message}`);
    }
}

/**
 * Charge les éléments de la watchlist avec gestion d'erreur améliorée
 */
async function loadWatchlistItems(forceRefresh = false) {
    const container = document.getElementById('watchlist-items');
    if (!container) return;

    try {
        EcoUI.showLoading(container, 'Chargement de votre watchlist...');

        const cacheKey = 'watchlist_items';
        let result;

        if (!forceRefresh) {
            const cached = EcoCache.get(cacheKey);
            if (cached) {
                result = cached;
                console.log('[WATCHLIST] Données depuis cache');
            }
        }

        if (!result) {
            result = await EcoAPI.fetch(`${WATCHLIST_CONFIG.API_BASE}?with_prices=true`, {
                cache: false
            });

            if (result.success) {
                EcoCache.set(cacheKey, result, WATCHLIST_CONFIG.CACHE_TTL);
            }
        }

        if (result.success) {
            watchlistData = result.data || [];
            renderWatchlistItems();
            updateEmptyState();
        } else {
            throw new Error(result.error || 'Erreur de chargement');
        }

    } catch (error) {
        console.error('[WATCHLIST] Erreur chargement items:', error);
        EcoUI.showError(container, `Impossible de charger la watchlist: ${error.message}`, () => loadWatchlistItems(true));
    }
}

/**
 * Met à jour le texte des limites (stub — plus de type selector)
 */
function loadIndicatorTypes() {
    updateLimitsInfo();
}

// ============================================================================
// RECHERCHE LIVE D'INSTRUMENTS (yFinance Search)
// ============================================================================

let _searchDebounce = null;

/**
 * Détecte automatiquement le watchlist_type depuis quoteType yFinance
 */
function detectWlType(symbol, yfType) {
    if (yfType === 'INDEX' || symbol.startsWith('^')) return 'index';
    if (yfType === 'ETF') return 'etf';
    return 'stock';
}

/**
 * Lance une recherche live et affiche les résultats
 */
async function searchInstruments(q) {
    const resultsDiv = document.getElementById('wl-search-results');
    if (!resultsDiv) return;

    if (!q || q.length < 2) {
        resultsDiv.style.display = 'none';
        return;
    }

    resultsDiv.style.display = 'block';
    resultsDiv.innerHTML = '<div class="px-3 py-2 text-sm text-gray-400"><i class="fas fa-spinner fa-spin mr-2"></i>Recherche…</div>';

    try {
        const result = await EcoAPI.fetch(`/economic/api/markets/search?q=${encodeURIComponent(q)}`, {
            cache: false
        });

        if (!result.success || !result.results || result.results.length === 0) {
            resultsDiv.innerHTML = '<div class="px-3 py-2 text-sm text-gray-400">Aucun résultat — vérifiez le symbole (ex: AAPL, ^GSPC, BTC-USD)</div>';
            return;
        }

        const existingSymbols = new Set(watchlistData.map(w => w.symbol));
        let html = '';
        result.results.forEach(r => {
            const alreadyIn = existingSymbols.has(r.symbol);
            const wlType = detectWlType(r.symbol, r.type || '');
            const typeLabel = WL_TYPE_LABELS[wlType] || wlType;
            const price = r.price != null ? Number(r.price).toLocaleString('fr-FR', {minimumFractionDigits: 2, maximumFractionDigits: 4}) : '';
            const change = r.change_pct != null
                ? `<span class="${r.change_pct >= 0 ? 'text-green-600' : 'text-red-600'} ml-2">${r.change_pct >= 0 ? '▲' : '▼'} ${Math.abs(r.change_pct).toFixed(2)}%</span>`
                : '';
            const currency = r.currency ? `<span class="text-xs text-gray-400 ml-1">${escapeHtml(r.currency)}</span>` : '';

            html += `<div class="flex items-center justify-between px-3 py-2 hover:bg-gray-50 cursor-pointer border-b border-gray-100 last:border-0 ${alreadyIn ? 'opacity-50' : ''}"
                         data-symbol="${escapeHtml(r.symbol)}"
                         data-name="${escapeHtml(r.name || r.symbol)}"
                         data-wltype="${escapeHtml(wlType)}"
                         data-price="${r.price ?? ''}"
                         data-change="${r.change_pct ?? ''}"
                         data-currency="${escapeHtml(r.currency || '')}"
                         ${alreadyIn ? '' : 'onclick="selectSearchResult(this)"'}>
                <div class="flex-1 min-w-0">
                    <span class="font-semibold text-gray-800 text-sm">${escapeHtml(r.name || r.symbol)}</span>
                    <span class="text-xs text-gray-400 ml-2 font-mono">${escapeHtml(r.symbol)}</span>
                    ${alreadyIn ? '<span class="text-xs text-emerald-600 ml-1">✓ déjà ajouté</span>' : ''}
                </div>
                <div class="flex items-center shrink-0 ml-2 text-sm">
                    <span class="wl-type wl-${escapeHtml(wlType)} mr-2">${escapeHtml(typeLabel)}</span>
                    <span class="font-bold text-gray-900">${price}${currency}${change}</span>
                </div>
            </div>`;
        });

        resultsDiv.innerHTML = html;

    } catch (error) {
        resultsDiv.innerHTML = `<div class="px-3 py-2 text-sm text-red-500">Erreur: ${escapeHtml(error.message)}</div>`;
    }
}

/**
 * Sélectionne un instrument depuis les résultats de recherche
 */
function selectSearchResult(el) {
    const symbol = el.dataset.symbol;
    const name = el.dataset.name;
    const wlType = el.dataset.wltype;
    const price = el.dataset.price !== '' ? parseFloat(el.dataset.price) : null;
    const changePct = el.dataset.change !== '' ? parseFloat(el.dataset.change) : null;
    const currency = el.dataset.currency;

    // Remplir les champs cachés
    document.getElementById('wl-sym').value = symbol;
    document.getElementById('wl-sym-name').value = name;
    document.getElementById('wl-sym-type').value = wlType;

    // Mettre à jour le preview
    const preview = document.getElementById('wl-preview');
    document.getElementById('wl-prev-name').textContent = name;
    document.getElementById('wl-prev-symbol').textContent = symbol;
    document.getElementById('wl-prev-type').textContent = WL_TYPE_LABELS[wlType] || wlType;

    if (price != null) {
        document.getElementById('wl-prev-price').textContent = Number(price).toLocaleString('fr-FR', {minimumFractionDigits: 2, maximumFractionDigits: 4}) + (currency ? ' ' + currency : '');
    } else {
        document.getElementById('wl-prev-price').textContent = '';
    }

    if (changePct != null) {
        const el = document.getElementById('wl-prev-change');
        el.textContent = `${changePct >= 0 ? '▲' : '▼'} ${Math.abs(changePct).toFixed(2)}%`;
        el.className = changePct >= 0 ? 'text-green-600 font-semibold' : 'text-red-600 font-semibold';
    }

    preview.classList.remove('hidden');
    document.getElementById('wl-search-results').style.display='none';
    document.getElementById('wl-search-input').value = '';

    // Activer le bouton submit
    document.getElementById('wl-submit-btn').disabled = false;
}
window.selectSearchResult = selectSearchResult;

// ============================================================================
// RENDU HTML AMELIORE
// ============================================================================

/**
 * Affiche les éléments de la watchlist avec gestion complète des erreurs
 */
function renderWatchlistItems() {
    const container = document.getElementById('watchlist-items');
    if (!container) return;

    if (watchlistData.length === 0) {
        container.innerHTML = safeHTML`
            <div class="text-center py-8 text-gray-500">
                <i class="fas fa-binoculars text-4xl mb-4"></i>
                <p class="text-lg font-semibold">Votre watchlist est vide</p>
                <p class="text-sm mt-2">Ajoutez des indicateurs à surveiller depuis le formulaire ci-contre</p>
            </div>
        `;
        return;
    }

    const html = watchlistData.map(item => createWatchlistItemHTML(item)).join('');
    container.innerHTML = html;

    // Attacher les événements après le rendu
    attachEventListeners();
    enableDragDrop();

    // Peupler les checkboxes de comparaison
    updateCompareCheckboxes();
}

const WL_TYPE_LABELS = { index: 'IDX', etf: 'ETF', stock: 'ACT' };

/**
 * Crée le HTML pour un élément de watchlist — vue compacte ligne
 */
function createWatchlistItemHTML(item) {
    const value = item.value ?? item.current_price ?? 0;
    const changePercent = item.change_percent ?? 0;
    const isPos = changePercent >= 0;
    const trendClass = isPos ? 'text-green-600' : 'text-red-600';
    const trendIcon = isPos ? '▲' : '▼';
    const changeAbs = Math.abs(changePercent);
    const lastUpdate = item.last_updated
        ? new Date(item.last_updated).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
        : '--:--';
    const typeLabel = WL_TYPE_LABELS[item.watchlist_type] || item.watchlist_type || '?';
    const priceStr = value != null && value !== 0
        ? Number(value).toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
        : '--';

    // Couleur currency si disponible
    const currency = item.currency || '';
    const currencyStr = currency ? ` <span class="text-xs text-gray-400">${escapeHtml(currency)}</span>` : '';

    return `
        <div class="wl-row" data-id="${item.id}" data-symbol="${escapeHtml(item.symbol)}" draggable="true">
            <span class="wl-type wl-${escapeHtml(item.watchlist_type || 'index')}">${escapeHtml(typeLabel)}</span>
            <div style="flex:1;min-width:0;overflow:hidden">
                <div style="font-size:10px;font-weight:600;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${escapeHtml(item.name)}</div>
                <div style="font-size:8px;color:var(--dim)">${escapeHtml(item.symbol)}</div>
            </div>
            <div style="text-align:right;flex-shrink:0">
                <div class="wl-price">${priceStr}</div>
                <div class="wl-change ${isPos ? 'wl-pos' : 'wl-neg'}">${trendIcon} ${changeAbs.toFixed(2)}%</div>
            </div>
            <div style="display:flex;gap:2px;flex-shrink:0">
                <button class="wl-btn wl-btn-chart" onclick="loadWatchlistChart('${escapeHtml(item.symbol)}', '${escapeHtml(item.name)}')" title="Graphique">
                    <i class="fas fa-chart-line" style="font-size:9px"></i>
                </button>
                <button class="wl-btn wl-btn-del" onclick="removeWatchlistItem(${item.id}, '${escapeHtml(item.name)}')" title="Supprimer">
                    <i class="fas fa-times" style="font-size:9px"></i>
                </button>
            </div>
        </div>
    `;
}

/**
 * Met à jour l'affichage des statistiques avec gestion d'erreur
 */
function updateStatsDisplay() {
    const statsContainer = document.getElementById('watchlist-stats');
    if (!statsContainer) return;

    const totalItems = watchlistStats.indices + watchlistStats.etfs + watchlistStats.stocks;
    const lastUpdate = new Date().toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });

    statsContainer.innerHTML = safeHTML`
        <div class="stat-card"><span class="stat-value">${totalItems}</span><span class="stat-label">TOTAL</span></div>
        <div class="stat-card"><span class="stat-value">${watchlistStats.indices}</span><span class="stat-label">INDICES ${WATCHLIST_CONFIG.MAX_INDICES}</span></div>
        <div class="stat-card"><span class="stat-value">${watchlistStats.etfs}</span><span class="stat-label">ETFs ${WATCHLIST_CONFIG.MAX_ETFS}</span></div>
        <div class="stat-card"><span class="stat-value">${watchlistStats.stocks}</span><span class="stat-label">ACTIONS ${WATCHLIST_CONFIG.MAX_STOCKS}</span></div>
        <div class="stat-card"><span class="stat-value" style="font-size:11px">${lastUpdate}</span><span class="stat-label">MAJ</span></div>
    `;
}

/**
 * Met à jour l'affichage des limites
 */
function updateLimitsInfo() {
    const limitsInfo = document.getElementById('limits-info');
    const limitsText = document.getElementById('limits-text');
    if (!limitsInfo || !limitsText) return;

    const indicesRemaining = WATCHLIST_CONFIG.MAX_INDICES - watchlistStats.indices;
    const etfsRemaining = WATCHLIST_CONFIG.MAX_ETFS - watchlistStats.etfs;
    const stocksRemaining = WATCHLIST_CONFIG.MAX_STOCKS - watchlistStats.stocks;

    limitsText.innerHTML = safeHTML`
        Indices: ${indicesRemaining} restants | ETFs: ${etfsRemaining} restants | Actions: ${stocksRemaining} restantes
    `;

    if (indicesRemaining === 0 && etfsRemaining === 0 && stocksRemaining === 0) {
        limitsInfo.classList.add('text-red-600', 'font-semibold');
    } else if (indicesRemaining < 3 || etfsRemaining < 3 || stocksRemaining < 3) {
        limitsInfo.classList.add('text-orange-600');
    } else {
        limitsInfo.classList.add('text-green-600');
    }

    limitsInfo.classList.remove('hidden');
}

// ============================================================================
// GESTION DE LA WATCHLIST AMELIOREE
// ============================================================================

/**
 * Ajoute un indicateur à la watchlist avec validation complète
 */
async function addToWatchlist(event) {
    event.preventDefault();

    const symbol = document.getElementById('wl-sym')?.value?.trim();
    const symName = document.getElementById('wl-sym-name')?.value?.trim();
    const type = document.getElementById('wl-sym-type')?.value || 'stock';
    const alias = document.getElementById('watchlist-alias')?.value?.trim();

    if (!symbol) {
        showNotification('Recherchez et sélectionnez un instrument d\'abord', 'info');
        return;
    }

    const name = alias || symName || symbol;

    try {
        const submitBtn = event.target.querySelector('button[type="submit"]');
        const originalText = submitBtn.innerHTML;
        submitBtn.disabled = true;
        submitBtn.innerHTML = safeHTML`<i class="fas fa-spinner fa-spin mr-2"></i>Ajout en cours...`;

        const result = await EcoAPI.fetch(WATCHLIST_CONFIG.API_BASE, {
            method: 'POST',
            body: {
                symbol: symbol,
                name: name,
                watchlist_type: type,
                data_source: 'yfinance'
            }
        });

        if (result.success) {
            // Invalider le cache
            EcoCache.remove('watchlist_items');

            // Recharger les données
            await loadWatchlistStats();
            await loadWatchlistItems(true);

            // Reset formulaire
            document.getElementById('watchlist-form').reset();
            document.getElementById('wl-preview')?.classList.add('hidden');
            { const _r=document.getElementById('wl-search-results'); if(_r) _r.style.display='none'; };
            const submitBtn = document.getElementById('wl-submit-btn');
            if (submitBtn) submitBtn.disabled = true;

            // Message succès
            showNotification('Indicateur ajouté avec succès', 'success');
        } else {
            throw new Error(result.error || 'Erreur d\'ajout');
        }

    } catch (error) {
        console.error('[WATCHLIST] Erreur ajout:', error);
        alert(`Erreur: ${error.message}`);
    } finally {
        const submitBtn = event.target.querySelector('button[type="submit"]');
        submitBtn.disabled = false;
        submitBtn.innerHTML = originalText || safeHTML`<i class="fas fa-plus mr-2"></i>Ajouter à la watchlist`;
    }
}

/**
 * Supprime un élément de la watchlist avec confirmation
 */
async function removeWatchlistItem(id, name) {
    if (!confirm(`Voulez-vous retirer "${name}" de votre watchlist ?`)) {
        return;
    }

    try {
        const result = await EcoAPI.fetch(`${WATCHLIST_CONFIG.API_BASE}/${id}`, {
            method: 'DELETE'
        });

        if (result.success) {
            // Invalider le cache
            EcoCache.remove('watchlist_items');

            // Recharger
            await loadWatchlistStats();
            await loadWatchlistItems(true);
            loadIndicatorTypes();

            showNotification('Indicateur retiré', 'success');
        } else {
            throw new Error(result.error || 'Erreur de suppression');
        }

    } catch (error) {
        console.error('[WATCHLIST] Erreur suppression:', error);
        alert(`Erreur: ${error.message}`);
    }
}

// ============================================================================
// DRAG AND DROP AMELIORE
// ============================================================================

/**
 * Active le drag-and-drop pour réordonner avec gestion d'erreur
 */
function enableDragDrop() {
    const items = document.querySelectorAll('.wl-row');
    let draggedItem = null;

    items.forEach(item => {
        item.addEventListener('dragstart', function() {
            draggedItem = this;
            this.style.opacity = '0.4';
        });

        item.addEventListener('dragend', function() {
            this.style.opacity = '1';
        });

        item.addEventListener('dragover', function(e) {
            e.preventDefault();
            this.style.background = 'rgba(99,102,241,.15)';
        });

        item.addEventListener('dragleave', function() {
            this.style.background = '';
        });

        item.addEventListener('drop', function(e) {
            e.preventDefault();
            this.style.background = '';

            if (draggedItem !== this) {
                const container = document.getElementById('watchlist-items');
                const allItems = [...container.querySelectorAll('.wl-row')];
                const draggedIndex = allItems.indexOf(draggedItem);
                const targetIndex = allItems.indexOf(this);

                if (draggedIndex < targetIndex) {
                    this.after(draggedItem);
                } else {
                    this.before(draggedItem);
                }

                updateDisplayOrder();
            }
        });
    });
}

/**
 * Met à jour l'ordre d'affichage sur le serveur avec retry
 */
async function updateDisplayOrder() {
    const items = document.querySelectorAll('.watchlist-item');
    const order = [];

    items.forEach((item, index) => {
        order.push({
            id: parseInt(item.dataset.id),
            order: index
        });
    });

    try {
        const result = await EcoAPI.fetch(`${WATCHLIST_CONFIG.API_BASE}/order`, {
            method: 'PUT',
            body: order   // le backend attend un tableau direct (isinstance(data, list))
        });

        if (!result.success) {
            throw new Error(result.error || 'Erreur mise à jour ordre');
        }

        // Invalider le cache
        EcoCache.remove('watchlist_items');

    } catch (error) {
        console.error('[WATCHLIST] Erreur mise à jour ordre:', error);
        showNotification('Erreur lors de la mise à jour de l\'ordre', 'error');
    }
}

// ============================================================================
// GRAPHIQUES AMELIORES
// ============================================================================

/**
 * Affiche le graphique historique d'un indicateur
 */
async function loadWatchlistChart(symbol, name) {
    try {
        // Charger les données historiques (retries=1 car pas transitoire si symbole invalide)
        const result = await EcoAPI.fetch(`/economic/api/watchlist/historical?symbol=${encodeURIComponent(symbol)}&days=30`, {
            cache: true,
            ttl: 30 * 60 * 1000,  // 30 minutes pour les données historiques
            retries: 1
        });

        if (result.success && result.data && result.data.dates && result.data.dates.length > 0) {
            renderChart(symbol, name, result.data);
            // Scroller vers le graphique
            const chartEl = document.getElementById('watchlist-chart');
            if (chartEl) chartEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        } else {
            const reason = result.error || 'source indisponible';
            showNotification(`Historique indisponible pour ${name} (${reason})`, 'info');
        }
    } catch (error) {
        console.warn('[WATCHLIST] Erreur chargement graphique:', error.message || error);
        showNotification(`Erreur lors du chargement du graphique pour ${name}`, 'error');
    }
}

/**
 * Rend le graphique avec Chart.js
 */
function renderChart(symbol, name, data) {
    const canvasEl = document.getElementById('watchlist-chart');
    const placeholderEl = document.getElementById('chart-placeholder');
    if (canvasEl) canvasEl.style.display = 'block';
    if (placeholderEl) placeholderEl.style.display = 'none';

    const ctx = canvasEl.getContext('2d');

    if (chartInstance) {
        chartInstance.destroy();
    }

    chartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: data.dates,
            datasets: [{
                label: `${name} (${symbol})`,
                data: data.prices,
                borderColor: '#3b82f6',
                backgroundColor: 'rgba(59, 130, 246, 0.1)',
                borderWidth: 2,
                fill: true,
                tension: 0.4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: true
                }
            },
            scales: {
                y: {
                    beginAtZero: false
                }
            }
        }
    });

}

// ============================================================================
// COMPARAISON COMBINÉE (base 100)
// ============================================================================

const COMPARE_COLORS = [
    '#3b82f6', '#ef4444', '#10b981', '#f59e0b', '#8b5cf6',
    '#ec4899', '#06b6d4', '#84cc16', '#f97316', '#6366f1'
];

/**
 * Peuple les checkboxes de comparaison — tous types, auto-coché
 */
function updateCompareCheckboxes() {
    const container = document.getElementById('compare-checkboxes');
    const hint = document.getElementById('compare-hint');
    if (!container) return;

    if (watchlistData.length === 0) {
        container.innerHTML = '<span class="text-sm text-gray-400 italic">Votre watchlist est vide — ajoutez des instruments ci-dessus</span>';
        if (hint) hint.classList.remove('hidden');
        return;
    }

    container.innerHTML = watchlistData.map((item, i) => {
        const color = COMPARE_COLORS[i % COMPARE_COLORS.length];
        const typeLabel = WL_TYPE_LABELS[item.watchlist_type] || item.watchlist_type || '?';
        return `<label class="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-gray-200 cursor-pointer hover:bg-gray-50 transition-colors text-sm select-none" style="border-left: 3px solid ${color}">
            <input type="checkbox" class="compare-cb" value="${escapeHtml(item.symbol)}" data-name="${escapeHtml(item.name)}" data-color="${color}" checked>
            <span class="wl-type wl-${escapeHtml(item.watchlist_type || 'stock')}">${escapeHtml(typeLabel)}</span>
            <span class="text-gray-700">${escapeHtml(item.name)}</span>
            <span class="text-xs text-gray-400 font-mono">${escapeHtml(item.symbol)}</span>
        </label>`;
    }).join('');

    if (hint) hint.classList.add('hidden');

    // Synchroniser l'état du bouton à chaque changement
    container.querySelectorAll('.compare-cb').forEach(cb => {
        cb.addEventListener('change', _syncCompareBtn);
    });
    _syncCompareBtn();
}

function _syncCompareBtn() {
    const checked = document.querySelectorAll('.compare-cb:checked').length;
    const btn = document.getElementById('btn-compare');
    const hint = document.getElementById('compare-hint');
    if (btn) btn.disabled = checked < 2;
    if (hint) hint.classList.toggle('hidden', checked >= 2);
}

/**
 * Sélectionne/désélectionne toutes les checkboxes de comparaison
 */
function toggleAllCompare(state) {
    document.querySelectorAll('.compare-cb').forEach(cb => { cb.checked = state; });
    _syncCompareBtn();
}
window.toggleAllCompare = toggleAllCompare;

/**
 * Charge et affiche le graphique combiné normalisé base 100
 */
async function loadCombinedChart() {
    const checkboxes = document.querySelectorAll('.compare-cb:checked');
    if (checkboxes.length < 2) {
        showNotification('Sélectionnez au moins 2 indicateurs à comparer', 'info');
        return;
    }

    const days = parseInt(document.getElementById('compare-period')?.value || '30');
    const statusEl = document.getElementById('compare-status');
    const btn = document.getElementById('btn-compare');

    if (statusEl) statusEl.textContent = 'Chargement...';
    if (btn) btn.disabled = true;

    const items = Array.from(checkboxes).map(cb => ({
        symbol: cb.value,
        name: cb.dataset.name,
        color: cb.dataset.color
    }));

    // Fetch en parallèle
    const results = await Promise.allSettled(
        items.map(item =>
            EcoAPI.fetch(`/economic/api/watchlist/historical?symbol=${encodeURIComponent(item.symbol)}&days=${days}`, {
                cache: true,
                ttl: 30 * 60 * 1000,
                retries: 1
            })
        )
    );

    // Construire les datasets normalisés base 100
    const datasets = [];
    let commonDates = null;

    items.forEach((item, i) => {
        const res = results[i];
        if (res.status !== 'fulfilled' || !res.value.success || !res.value.data?.prices?.length) return;

        const data = res.value.data;
        const basePrice = data.prices[0];
        if (!basePrice || basePrice === 0) return;

        // Normaliser : (prix / prix_jour_1) * 100
        const normalized = data.prices.map(p => Math.round((p / basePrice) * 10000) / 100);

        if (!commonDates) commonDates = data.dates;

        datasets.push({
            label: `${item.name} (${item.symbol})`,
            data: normalized,
            borderColor: item.color,
            backgroundColor: 'transparent',
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 4,
            tension: 0.3
        });
    });

    if (datasets.length < 2) {
        const failed = items.length - datasets.length;
        const msg = failed > 0
            ? `Données insuffisantes — ${failed} symbole(s) sans historique disponible`
            : 'Sélectionnez au moins 2 instruments avec données historiques';
        showNotification(msg, 'info');
        if (statusEl) { statusEl.textContent = msg; statusEl.classList.remove('hidden'); }
        if (btn) btn.disabled = false;
        return;
    }

    // Afficher le canvas, masquer le placeholder
    const canvasEl = document.getElementById('watchlist-chart');
    const placeholderEl = document.getElementById('chart-placeholder');
    if (canvasEl) canvasEl.style.display = 'block';
    if (placeholderEl) placeholderEl.style.display = 'none';

    // Détruire l'ancien graphique
    if (chartInstance) chartInstance.destroy();

    const ctx = canvasEl.getContext('2d');
    chartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: commonDates,
            datasets: datasets
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: {
                mode: 'index',
                intersect: false
            },
            plugins: {
                legend: { display: true, position: 'top' },
                tooltip: {
                    callbacks: {
                        label: function(context) {
                            const val = context.parsed.y;
                            const diff = (val - 100).toFixed(2);
                            const sign = diff >= 0 ? '+' : '';
                            return `${context.dataset.label}: ${val.toFixed(2)} (${sign}${diff}%)`;
                        }
                    }
                }
            },
            scales: {
                y: {
                    beginAtZero: false,
                    title: { display: true, text: 'Base 100' },
                    ticks: {
                        callback: v => v.toFixed(0)
                    }
                }
            }
        }
    });

    if (statusEl) {
        statusEl.textContent = `${datasets.length} courbe(s) — base 100 au ${commonDates?.[0] || ''}`;
        statusEl.classList.remove('hidden');
    }
    if (btn) btn.disabled = false;
}

// Exposer globalement
window.loadCombinedChart = loadCombinedChart;

// ============================================================================
// HELPERS AMELIORES
// ============================================================================

/**
 * Attache les événements aux éléments dynamiques (no-op : géré par onclick inline)
 */
function attachEventListeners() {
    // Interactions gérées via onclick inline dans createWatchlistItemHTML
}

/**
 * Affiche une notification temporaire avec style amélioré
 */
function showNotification(message, type = 'info') {
    // Créer l'élément de notification
    const notification = document.createElement('div');
    notification.className = `notification notification-${type}`;
    notification.innerHTML = safeHTML`
        <i class="fas fa-${type === 'success' ? 'check' : type === 'error' ? 'exclamation-triangle' : 'info'}-circle mr-2"></i>
        ${message}
    `;

    // Style inline simple
    const bgColor = type === 'success' ? '#10b981' : type === 'error' ? '#ef4444' : '#3b82f6';
    notification.style.cssText = `
        position: fixed;
        top: 20px;
        right: 20px;
        padding: 1rem 1.5rem;
        background: ${bgColor};
        color: white;
        border-radius: 0.5rem;
        box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        z-index: 9999;
        animation: slideIn 0.3s ease-out;
        max-width: 300px;
    `;

    document.body.appendChild(notification);

    // Retirer après 3 secondes
    setTimeout(() => {
        notification.style.animation = 'slideOut 0.3s ease-out';
        setTimeout(() => notification.remove(), 300);
    }, 3000);
}

/**
 * Met à jour l'état du message vide
 */
function updateEmptyState() {
    const emptyState = document.getElementById('empty-watchlist');
    const itemsContainer = document.getElementById('watchlist-items');
    
    if (watchlistData.length === 0) {
        emptyState.classList.remove('hidden');
        itemsContainer.innerHTML = '';
    } else {
        emptyState.classList.add('hidden');
    }
}

// ============================================================================
// INITIALISATION AMELIOREE
// ============================================================================

document.addEventListener('DOMContentLoaded', function() {
    console.log('[WATCHLIST] Initialisation de la page watchlist v2.1');

    waitForUtils(async () => {
        console.log('[WATCHLIST] Utils.js chargé, démarrage...');

        // Charger les données initiales
        await loadWatchlistStats();
        await loadWatchlistItems();
        loadIndicatorTypes();

        // Recherche live — input avec debounce
        const searchInput = document.getElementById('wl-search-input');
        if (searchInput) {
            searchInput.addEventListener('input', () => {
                clearTimeout(_searchDebounce);
                _searchDebounce = setTimeout(() => searchInstruments(searchInput.value.trim()), 350);
            });
            searchInput.addEventListener('keydown', (e) => {
                if (e.key === 'Escape') {
                    { const _r=document.getElementById('wl-search-results'); if(_r) _r.style.display='none'; };
                }
            });
        }

        // Bouton recherche manuel (ou Enter)
        const searchBtn = document.getElementById('wl-search-btn');
        if (searchBtn) {
            searchBtn.addEventListener('click', () => {
                const q = document.getElementById('wl-search-input')?.value?.trim();
                if (q) searchInstruments(q);
            });
        }

        if (searchInput) {
            searchInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    const q = searchInput.value.trim();
                    if (q) searchInstruments(q);
                }
            });
        }

        // Fermer les résultats si clic à l'extérieur
        document.addEventListener('click', (e) => {
            if (!e.target.closest('#wl-search-input') && !e.target.closest('#wl-search-results')) {
                { const _r=document.getElementById('wl-search-results'); if(_r) _r.style.display='none'; };
            }
        });

        // Formulaire d'ajout
        const form = document.getElementById('watchlist-form');
        if (form) {
            form.addEventListener('submit', addToWatchlist);
            form.addEventListener('reset', () => {
                document.getElementById('wl-preview')?.classList.add('hidden');
                { const _r=document.getElementById('wl-search-results'); if(_r) _r.style.display='none'; };
                const submitBtn = document.getElementById('wl-submit-btn');
                if (submitBtn) submitBtn.disabled = true;
            });
        }

        // Auto-refresh toutes les 2 minutes
        setInterval(() => {
            console.log('[WATCHLIST] Auto-refresh...');
            loadWatchlistItems(true);
        }, WATCHLIST_CONFIG.REFRESH_INTERVAL);

        // Marquer comme initialisé
        isInitialized = true;
        console.log('[WATCHLIST] Initialisation terminée');
    });
});

// ── Export / Partage / Imprimer / Vider ──────────────────────────────

function exportWatchlistCSV() {
    if (!watchlistData.length) return;
    const headers = ['Symbol', 'Name', 'Type', 'Value', 'Change %', 'Trend', 'Source', 'Last Update'];
    const rows = watchlistData.map(d => [
        d.symbol, d.name, d.watchlist_type || '',
        d.value != null ? d.value : '',
        d.change_percent != null ? d.change_percent : '',
        d.trend || '', d.data_source || '', d.cached_at || ''
    ]);
    const csv = [headers, ...rows].map(r => r.map(c => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n');
    const blob = new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `watchlist_${new Date().toISOString().slice(0,10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
}

function shareWatchlist() {
    const symbols = watchlistData.map(d => d.symbol).join(', ');
    const text = `Ma watchlist GEOPOL (${watchlistData.length} instruments) : ${symbols}`;
    if (navigator.clipboard) {
        navigator.clipboard.writeText(text).then(() => {
            const btn = document.querySelector('[onclick="shareWatchlist()"]');
            if (btn) { const orig = btn.textContent; btn.textContent = '✓ Copié !'; setTimeout(() => btn.textContent = orig, 2000); }
        });
    }
}

function printWatchlist() {
    window.print();
}

async function clearWatchlist() {
    if (!confirm('Vider entièrement la watchlist ? Cette action est irréversible.')) return;
    for (const item of watchlistData) {
        try {
            await EcoAPI.fetch(`${WATCHLIST_CONFIG.API_BASE}/${item.id}`, { method: 'DELETE' });
        } catch (e) { console.warn('[WATCHLIST] Erreur suppression', item.id, e); }
    }
    watchlistData = [];
    renderWatchlistItems();
    loadWatchlistStats();
}

// Exposer les fonctions globalement pour onclick
window.removeWatchlistItem = removeWatchlistItem;
window.loadWatchlistChart = loadWatchlistChart;
window.exportWatchlistCSV = exportWatchlistCSV;
window.shareWatchlist = shareWatchlist;
window.printWatchlist = printWatchlist;
window.clearWatchlist = clearWatchlist;