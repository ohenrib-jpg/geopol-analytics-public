// Gestionnaire de la page cryptomonnaies - GEOPOL Analytics
// Version 3.0 - Janvier 2026 - Optimisation chargement + cache
// Utilise le module utilitaire partage (utils.js)


// ============================================================================
// SÉCURITÉ : ÉCHAPPEMENT HTML
// ============================================================================

/**
 * Échappe les caractères spéciaux HTML pour prévenir les injections XSS
 * @param {string} text - Texte à échapper
 * @returns {string} Texte échappé
 */
function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Fonction sécurisée pour générer du HTML avec échappement automatique des variables
 * @param {TemplateStringsArray} strings - Parties statiques du template
 * @param {...any} values - Valeurs dynamiques à échapper
 * @returns {string} HTML sécurisé
 */
function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

console.log('[CRYPTO] Module cryptomonnaies v3.0 charge');

// Configuration
const CRYPTO_CONFIG = {
    API_BASE: '/economic/api/crypto',
    MAX_CRYPTOS: 3,
    CACHE_KEY_MARKET: 'crypto_market_overview',
    CACHE_KEY_LIST: 'crypto_list',
    CACHE_TTL: 2 * 60 * 1000  // 2 minutes pour donnees crypto
};

// Variables globales
let cryptoChartInstance = null;
let cryptoChart = null;
let availableCryptos = [];

// Attendre le chargement des utils (avec timeout 2s pour ne pas bloquer si absent)
const waitForUtils = () => {
    return new Promise(resolve => {
        if (window.EcoUtils) {
            resolve();
        } else {
            let elapsed = 0;
            const check = setInterval(() => {
                elapsed += 50;
                if (window.EcoUtils || elapsed >= 2000) {
                    clearInterval(check);
                    resolve();
                }
            }, 50);
        }
    });
};

// Helpers pour compatibilite avec utils.js
const formatCurrency = (v, d) => window.EcoUtils?.Format?.currency(v, d) || (v ? `$${v.toFixed(d || 2)}` : '--');
const formatPercent = (v) => window.EcoUtils?.Format?.percent(v) || (v ? `${v >= 0 ? '+' : ''}${v.toFixed(2)}%` : '--');
const formatNumber = (v) => window.EcoUtils?.Format?.number(v) || (v ? v.toLocaleString('fr-FR') : '--');

// Formateur compact pour les grands nombres (KPIs crypto) : 2 331 998 468 000 → $2.33T
function formatCompact(v, prefix = '') {
    if (!v && v !== 0) return '--';
    const abs = Math.abs(v);
    if (abs >= 1e12) return `${prefix}${(v / 1e12).toFixed(2)}T`;
    if (abs >= 1e9)  return `${prefix}${(v / 1e9).toFixed(2)}B`;
    if (abs >= 1e6)  return `${prefix}${(v / 1e6).toFixed(2)}M`;
    if (abs >= 1e3)  return `${prefix}${(v / 1e3).toFixed(1)}K`;
    return `${prefix}${v.toLocaleString('fr-FR')}`;
}

// UI helpers
function showError(element, message) {
    if (window.EcoUtils?.UI?.showError) {
        window.EcoUtils.UI.showError(element, message);
    } else if (element) {
        element.innerHTML = safeHTML`
            <div class="error-message p-4 bg-red-50 border border-red-200 rounded-lg">
                <div class="flex items-center">
                    <i class="fas fa-exclamation-circle text-red-500 mr-3"></i>
                    <div>
                        <p class="text-red-700 font-medium">Erreur de chargement</p>
                        <p class="text-red-600 text-sm">${message}</p>
                    </div>
                </div>
            </div>
        `;
    }
}

function showLoading(element, message = 'Chargement...') {
    if (window.EcoUtils?.UI?.showLoading) {
        window.EcoUtils.UI.showLoading(element, message);
    } else if (element) {
        element.innerHTML = safeHTML`
            <div class="loading text-center py-8">
                <div class="loading-spinner inline-block w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin mb-4"></div>
                <p class="text-gray-500">${message}</p>
            </div>
        `;
    }
}

// API Calls avec cache
async function fetchAPI(endpoint, useCache = true) {
    const fullUrl = `${CRYPTO_CONFIG.API_BASE}${endpoint}`;
    const cacheKey = `crypto_${endpoint.replace(/[^a-z0-9]/gi, '_')}`;

    // Verifier le cache si active
    if (useCache && window.EcoUtils?.Cache) {
        const cached = window.EcoUtils.Cache.get(cacheKey);
        if (cached) {
            console.log(`[CRYPTO] Cache hit: ${endpoint}`);
            return { ...cached, fromCache: true };
        }
    }

    try {
        const response = await fetch(fullUrl);
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        const data = await response.json();

        // Stocker en cache
        if (useCache && window.EcoUtils?.Cache && data.success !== false) {
            window.EcoUtils.Cache.set(cacheKey, data, CRYPTO_CONFIG.CACHE_TTL);
        }

        return data;
    } catch (error) {
        console.error(`[CRYPTO] Erreur API ${endpoint}:`, error);
        return { success: false, error: error.message };
    }
}

// Chargement des données
async function loadMarketOverview() {
    const statsElement = document.getElementById('crypto-stats');
    if (!statsElement) return;

    showLoading(statsElement, 'Chargement des données marché...');

    const data = await fetchAPI('/market-overview');

    if (data.success) {
        statsElement.innerHTML = safeHTML`
            <div class="stat-card">
                <div class="stat-value">${formatNumber(data.total_market_cap)}</div>
                <div class="stat-label">Capitalisation totale</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">${formatCurrency(data.total_volume_24h)}</div>
                <div class="stat-label">Volume 24h</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">${data.btc_dominance.toFixed(1)}%</div>
                <div class="stat-label">Dominance BTC</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">${data.active_cryptos}</div>
                <div class="stat-label">Cryptos actives</div>
            </div>
        `;
    } else {
        showError(statsElement, data.error || 'Erreur de chargement des données marché');
    }
}

async function loadCryptosList() {
    const listElement = document.getElementById('crypto-list');
    if (!listElement) return;

    showLoading(listElement, 'Chargement des cryptomonnaies...');

    const data = await fetchAPI(`/?limit=${CRYPTO_CONFIG.MAX_CRYPTOS}`);

    if (data.success && data.cryptos && data.cryptos.length > 0) {
        let html = '';

        data.cryptos.forEach(crypto => {
            const trendClass = crypto.change_percent >= 0 ? 'trend-up' : 'trend-down';
            const trendIcon = crypto.change_percent >= 0 ? 'fa-arrow-up' : 'fa-arrow-down';

            html += `
                <div class="crypto-card bg-white border border-gray-200 rounded-xl p-4 hover:shadow-md transition-shadow">
                    <div class="flex justify-between items-start">
                        <div>
                            <div class="flex items-center">
                                <div class="w-10 h-10 rounded-full bg-gradient-to-r from-orange-500 to-yellow-500 flex items-center justify-center mr-3">
                                    <i class="fab fa-bitcoin text-white"></i>
                                </div>
                                <div>
                                    <h3 class="font-bold text-lg text-gray-800">${crypto.name}</h3>
                                    <p class="text-gray-500 text-sm">${crypto.symbol}</p>
                                </div>
                            </div>
                        </div>
                        <div class="text-right">
                            <div class="text-2xl font-bold text-gray-900">${formatCurrency(crypto.current_price)}</div>
                            <div class="flex items-center justify-end mt-1">
                                <i class="fas ${trendIcon} ${trendClass === 'trend-up' ? 'text-green-500' : 'text-red-500'} mr-1"></i>
                                <span class="${trendClass === 'trend-up' ? 'text-green-600' : 'text-red-600'} font-medium">
                                    ${formatPercent(crypto.change_percent)}
                                </span>
                            </div>
                        </div>
                    </div>

                    <div class="grid grid-cols-3 gap-4 mt-4 pt-4 border-t border-gray-100">
                        <div class="text-center">
                            <div class="text-gray-500 text-xs uppercase tracking-wide">Market Cap</div>
                            <div class="font-semibold text-gray-800">${formatCurrency(crypto.market_cap)}</div>
                        </div>
                        <div class="text-center">
                            <div class="text-gray-500 text-xs uppercase tracking-wide">Volume 24h</div>
                            <div class="font-semibold text-gray-800">${formatCurrency(crypto.volume_24h)}</div>
                        </div>
                        <div class="text-center">
                            <div class="text-gray-500 text-xs uppercase tracking-wide">Source</div>
                            <div class="font-semibold text-gray-800 text-xs">${crypto.source || '--'}</div>
                        </div>
                    </div>
                </div>
            `;
        });

        listElement.innerHTML = html;

        // Mettre à jour le bouton d'ajout
        const addButton = document.getElementById('add-crypto-btn');
        if (addButton) {
            const currentCount = data.cryptos.length;
            if (currentCount >= MAX_CRYPTOS) {
                addButton.disabled = true;
                addButton.innerHTML = safeHTML`<i class="fas fa-plus mr-2"></i>Limite atteinte (${MAX_CRYPTOS}/${MAX_CRYPTOS})`;
                addButton.classList.remove('btn-primary');
                addButton.classList.add('btn-disabled');
            } else {
                addButton.disabled = false;
                addButton.innerHTML = safeHTML`<i class="fas fa-plus mr-2"></i>Ajouter une cryptomonnaie (${currentCount}/${MAX_CRYPTOS})`;
                addButton.classList.add('btn-primary');
                addButton.classList.remove('btn-disabled');
            }
        }

        // Remplir le sélecteur pour le graphique
        populateCryptoSelect(data.cryptos);

    } else {
        showError(listElement, data.error || 'Aucune donnée cryptomonnaie disponible');
    }
}

function populateCryptoSelect(cryptos) {
    const select = document.getElementById('crypto-select');
    if (!select) return;

    select.innerHTML = safeHTML`<option value="">Sélectionner une cryptomonnaie</option>`;

    cryptos.forEach(crypto => {
        const option = document.createElement('option');
        option.value = crypto.id;
        option.textContent = `${crypto.name} (${crypto.symbol})`;
        select.appendChild(option);
    });

    select.disabled = false;

    // Écouter les changements pour charger le graphique
    select.addEventListener('change', function() {
        if (this.value) {
            loadHistoricalChart(this.value);
        }
    });

    // Charger le graphique pour la première cryptomonnaie par défaut
    if (cryptos.length > 0 && select.value !== '') {
        select.value = cryptos[0].id;
        loadHistoricalChart(cryptos[0].id);
    }
}

async function loadHistoricalChart(cryptoId) {
    const canvas = document.getElementById('crypto-chart');
    if (!canvas) return;

    const ctx = canvas.getContext('2d');

    // Afficher un message de chargement
    const chartContainer = canvas.parentElement;
    const loadingDiv = document.createElement('div');
    loadingDiv.className = 'chart-loading text-center py-8';
    loadingDiv.innerHTML = safeHTML`
        <div class="loading-spinner inline-block w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin mb-4"></div>
        <p class="text-gray-500">Chargement des données historiques...</p>
    `;
    chartContainer.appendChild(loadingDiv);
    canvas.style.display = 'none';

    const data = await fetchAPI(`/historical/${cryptoId}?period=1m`);

    // Supprimer le message de chargement
    chartContainer.removeChild(loadingDiv);
    canvas.style.display = 'block';

    if (data.success && data.data && data.data.length > 0) {
        // Détruire le graphique existant
        if (cryptoChart) {
            cryptoChart.destroy();
        }

        // Préparer les données pour Chart.js
        const labels = data.data.map(item => {
            const date = new Date(item.date);
            return date.toLocaleDateString('fr-FR', { month: 'short', day: 'numeric' });
        });

        const prices = data.data.map(item => item.close || item.price);

        // Créer le graphique
        cryptoChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Prix (USD)',
                    data: prices,
                    borderColor: 'rgba(245, 158, 11, 1)', // orange-500
                    backgroundColor: 'rgba(245, 158, 11, 0.1)',
                    fill: true,
                    tension: 0.4,
                    pointRadius: 0,
                    pointHoverRadius: 5
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: false
                    },
                    tooltip: {
                        mode: 'index',
                        intersect: false,
                        callbacks: {
                            label: function(context) {
                                return `Prix: $${context.parsed.y.toFixed(2)}`;
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        grid: {
                            display: false
                        },
                        ticks: {
                            maxRotation: 0
                        }
                    },
                    y: {
                        beginAtZero: false,
                        grid: {
                            color: 'rgba(0, 0, 0, 0.05)'
                        },
                        ticks: {
                            callback: function(value) {
                                return '$' + value.toLocaleString();
                            }
                        }
                    }
                },
                interaction: {
                    intersect: false,
                    mode: 'nearest'
                }
            }
        });
    } else {
        // Afficher un message d'erreur
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#9CA3AF';
        ctx.font = '16px Arial';
        ctx.textAlign = 'center';
        ctx.fillText('Données historiques non disponibles', canvas.width / 2, canvas.height / 2);
    }
}

// Initialisation avec chargement parallele
document.addEventListener('DOMContentLoaded', async function() {
    console.log('[CRYPTO] Initialisation de la page cryptomonnaies v3.0');

    // Attendre les utils si necessaire
    await waitForUtils();
    console.log('[CRYPTO] Utils charges, demarrage chargement parallele');

    // Afficher les etats de chargement
    const statsElement = document.getElementById('crypto-stats');
    const listElement = document.getElementById('crypto-list');
    if (statsElement) showLoading(statsElement, 'Chargement du marche...');
    if (listElement) showLoading(listElement, 'Chargement des cryptos...');

    // OPTIMISATION: Chargement parallele des donnees
    const startTime = performance.now();

    try {
        const [marketResult, listResult] = await Promise.all([
            fetchAPI('/market-overview'),
            fetchAPI(`/?limit=${CRYPTO_CONFIG.MAX_CRYPTOS}`)
        ]);

        const loadTime = Math.round(performance.now() - startTime);
        console.log(`[CRYPTO] Chargement parallele termine en ${loadTime}ms`);

        // Traiter les resultats
        if (marketResult.success) {
            renderMarketOverview(marketResult);
        } else {
            showError(statsElement, marketResult.error || 'Erreur marche');
        }

        if (listResult.success && listResult.cryptos) {
            renderCryptosList(listResult);
            // Charger le graphique pour la premiere crypto
            if (listResult.cryptos.length > 0) {
                loadHistoricalChart(listResult.cryptos[0].id);
            }
        } else {
            showError(listElement, listResult.error || 'Erreur liste');
        }

    } catch (error) {
        console.error('[CRYPTO] Erreur chargement:', error);
        showError(statsElement, error.message);
        showError(listElement, error.message);
    }

    // Configurer le bouton d'ajout
    const addButton = document.getElementById('add-crypto-btn');
    if (addButton) {
        addButton.addEventListener('click', function() {
            alert('Fonctionnalite d\'ajout en cours de developpement. Limite: 3 cryptomonnaies maximum.');
        });
    }
});

// Fonction de rendu pour market overview (extraite de loadMarketOverview)
function renderMarketOverview(data) {
    const statsElement = document.getElementById('crypto-stats');
    if (!statsElement) return;

    statsElement.innerHTML = safeHTML`
        <div class="stat-card">
            <div class="stat-value">${formatCompact(data.total_market_cap, '$')}</div>
            <div class="stat-label">Capitalisation totale</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${formatCompact(data.total_volume_24h, '$')}</div>
            <div class="stat-label">Volume 24h</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${data.btc_dominance?.toFixed(1) || '--'}%</div>
            <div class="stat-label">Dominance BTC</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${data.active_cryptos || '--'}</div>
            <div class="stat-label">Cryptos actives</div>
        </div>
    `;

    // Indicateur de cache
    if (data.fromCache) {
        statsElement.insertAdjacentHTML('beforeend',
            '<div class="text-xs text-gray-400 text-center mt-2"><i class="fas fa-database mr-1"></i>Cache</div>'
        );
    }
}

// Fonction de rendu pour la liste des cryptos (extraite de loadCryptosList)
function renderCryptosList(data) {
    const listElement = document.getElementById('crypto-list');
    if (!listElement || !data.cryptos) return;

    let html = '';

    data.cryptos.forEach(crypto => {
        const trend = window.EcoUtils?.UI?.getTrendIndicator(crypto.change_percent) || {
            colorClass: crypto.change_percent >= 0 ? 'text-green-500' : 'text-red-500',
            icon: crypto.change_percent >= 0 ? 'fa-arrow-up' : 'fa-arrow-down'
        };

        html += `
            <div class="crypto-card bg-white border border-gray-200 rounded-xl p-4 hover:shadow-md transition-shadow">
                <div class="flex justify-between items-start">
                    <div>
                        <div class="flex items-center">
                            <div class="w-10 h-10 rounded-full bg-gradient-to-r from-orange-500 to-yellow-500 flex items-center justify-center mr-3">
                                <i class="fab fa-bitcoin text-white"></i>
                            </div>
                            <div>
                                <h3 class="font-bold text-lg text-gray-800">${crypto.name}</h3>
                                <p class="text-gray-500 text-sm">${crypto.symbol}</p>
                            </div>
                        </div>
                    </div>
                    <div class="text-right">
                        <div class="text-2xl font-bold text-gray-900">${formatCurrency(crypto.current_price)}</div>
                        <div class="flex items-center justify-end mt-1">
                            <i class="fas ${trend.icon} ${trend.colorClass} mr-1"></i>
                            <span class="${trend.colorClass} font-medium">
                                ${formatPercent(crypto.change_percent)}
                            </span>
                        </div>
                    </div>
                </div>

                <div class="grid grid-cols-3 gap-4 mt-4 pt-4 border-t border-gray-100">
                    <div class="text-center">
                        <div class="text-gray-500 text-xs uppercase tracking-wide">Market Cap</div>
                        <div class="font-semibold text-gray-800">${formatCurrency(crypto.market_cap)}</div>
                    </div>
                    <div class="text-center">
                        <div class="text-gray-500 text-xs uppercase tracking-wide">Volume 24h</div>
                        <div class="font-semibold text-gray-800">${formatCurrency(crypto.volume_24h)}</div>
                    </div>
                    <div class="text-center">
                        <div class="text-gray-500 text-xs uppercase tracking-wide">Source</div>
                        <div class="font-semibold text-gray-800 text-xs">${crypto.source || '--'}</div>
                    </div>
                </div>
            </div>
        `;
    });

    listElement.innerHTML = html;

    // Mettre a jour le bouton d'ajout
    updateAddButton(data.cryptos.length);

    // Remplir le selecteur pour le graphique
    populateCryptoSelect(data.cryptos);
}

// Mise a jour du bouton d'ajout
function updateAddButton(currentCount) {
    const addButton = document.getElementById('add-crypto-btn');
    if (!addButton) return;

    if (currentCount >= CRYPTO_CONFIG.MAX_CRYPTOS) {
        addButton.disabled = true;
        addButton.innerHTML = safeHTML`<i class="fas fa-plus mr-2"></i>Limite atteinte (${CRYPTO_CONFIG.MAX_CRYPTOS}/${CRYPTO_CONFIG.MAX_CRYPTOS})`;
        addButton.classList.remove('btn-primary');
        addButton.classList.add('btn-disabled');
    } else {
        addButton.disabled = false;
        addButton.innerHTML = safeHTML`<i class="fas fa-plus mr-2"></i>Ajouter une cryptomonnaie (${currentCount}/${CRYPTO_CONFIG.MAX_CRYPTOS})`;
        addButton.classList.add('btn-primary');
        addButton.classList.remove('btn-disabled');
    }
}