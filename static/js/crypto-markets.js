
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

/**
 * Crypto Markets - Interface JavaScript
 * Module pour affichage et gestion des données crypto
 * API: CoinGecko via Flask backend
 */

class CryptoMarketsManager {
    constructor() {
        this.cryptos = [];
        this.selectedCrypto = null;
        this.refreshInterval = null;
        this.charts = {};
        this.currency = 'usd';

        console.log('🪙 CryptoMarketsManager initialisé');
    }

    /**
     * Initialise le module Crypto Markets
     */
    async init() {
        console.log('🔧 Initialisation Crypto Markets...');

        // Charger les données initiales
        await this.loadTopCryptos(10);

        // Configurer le rafraîchissement auto (toutes les 5 minutes)
        this.startAutoRefresh(300000);

        // Event listeners
        this.setupEventListeners();

        console.log('✅ Crypto Markets initialisé');
    }

    /**
     * Configure les event listeners
     */
    setupEventListeners() {
        // Bouton refresh
        const refreshBtn = document.getElementById('crypto-refresh-btn');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => this.loadTopCryptos(10));
        }

        // Sélecteur de currency
        const currencySelect = document.getElementById('crypto-currency-select');
        if (currencySelect) {
            currencySelect.addEventListener('change', (e) => {
                this.currency = e.target.value;
                this.loadTopCryptos(10);
            });
        }

        // Limite de cryptos
        const limitSelect = document.getElementById('crypto-limit-select');
        if (limitSelect) {
            limitSelect.addEventListener('change', (e) => {
                const limit = parseInt(e.target.value);
                this.loadTopCryptos(limit);
            });
        }
    }

    /**
     * Charge le top N des cryptomonnaies
     */
    async loadTopCryptos(limit = 10) {
        console.log(`📡 Chargement top ${limit} cryptos...`);

        this.showLoading(true);

        try {
            const response = await fetch(
                `/flux-strategiques/api/crypto/markets?limit=${limit}&currency=${this.currency}`
            );

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const data = await response.json();

            if (data.success) {
                this.cryptos = data.cryptos;
                this.renderCryptoTable();
                this.updateMarketOverview();
                console.log(`✅ ${data.count} cryptos chargées`);
            } else {
                throw new Error(data.error || 'Erreur inconnue');
            }

        } catch (error) {
            console.error('❌ Erreur chargement cryptos:', error);
            this.showError('Impossible de charger les données crypto');
        } finally {
            this.showLoading(false);
        }
    }

    /**
     * Affiche le tableau des cryptomonnaies
     */
    renderCryptoTable() {
        const tableBody = document.getElementById('crypto-table-body');
        if (!tableBody) return;

        if (this.cryptos.length === 0) {
            tableBody.innerHTML = safeHTML`
                <tr>
                    <td colspan="8" class="text-center text-gray-500 py-4">
                        Aucune donnée disponible
                    </td>
                </tr>
            `;
            return;
        }

        tableBody.innerHTML = this.cryptos.map((crypto, index) => {
            const change24h = crypto.change_24h || 0;
            const changeClass = change24h >= 0 ? 'text-green-600' : 'text-red-600';
            const changeIcon = change24h >= 0 ? '▲' : '▼';

            return `
                <tr class="hover:bg-gray-50 cursor-pointer" data-crypto-id="${crypto.id}">
                    <td class="px-4 py-3 text-gray-700 font-medium">${crypto.rank || index + 1}</td>
                    <td class="px-4 py-3">
                        <div class="flex items-center gap-2">
                            ${crypto.image ? `<img src="${crypto.image}" alt="${crypto.symbol}" class="w-6 h-6">` : ''}
                            <div>
                                <div class="font-semibold">${crypto.symbol}</div>
                                <div class="text-xs text-gray-500">${crypto.name}</div>
                            </div>
                        </div>
                    </td>
                    <td class="px-4 py-3 font-mono">
                        ${this.formatCurrency(crypto.price)}
                    </td>
                    <td class="px-4 py-3 ${changeClass} font-semibold">
                        ${changeIcon} ${Math.abs(change24h).toFixed(2)}%
                    </td>
                    <td class="px-4 py-3 ${crypto.change_7d >= 0 ? 'text-green-600' : 'text-red-600'}">
                        ${crypto.change_7d ? crypto.change_7d.toFixed(2) + '%' : 'N/A'}
                    </td>
                    <td class="px-4 py-3">
                        ${this.formatLargeNumber(crypto.market_cap)}
                    </td>
                    <td class="px-4 py-3">
                        ${this.formatLargeNumber(crypto.volume_24h)}
                    </td>
                    <td class="px-4 py-3">
                        <button class="btn-details text-blue-600 hover:text-blue-800"
                                data-crypto-id="${crypto.id}">
                            Détails →
                        </button>
                    </td>
                </tr>
            `;
        }).join('');

        // Event listeners sur les lignes
        tableBody.querySelectorAll('tr[data-crypto-id]').forEach(row => {
            row.addEventListener('click', (e) => {
                const cryptoId = e.currentTarget.getAttribute('data-crypto-id');
                this.showCryptoDetails(cryptoId);
            });
        });
    }

    /**
     * Affiche les détails d'une crypto
     */
    async showCryptoDetails(cryptoId) {
        console.log(`📊 Chargement détails ${cryptoId}...`);

        const modal = document.getElementById('crypto-details-modal');
        if (!modal) return;

        // Afficher le modal
        modal.classList.remove('hidden');

        try {
            // Charger l'historique 30 jours
            const response = await fetch(
                `/flux-strategiques/api/crypto/history/${cryptoId}?days=30&currency=${this.currency}`
            );

            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();

            if (data.success) {
                this.renderPriceChart(data);
                this.loadVolatilityData(cryptoId);
            }

        } catch (error) {
            console.error('❌ Erreur détails crypto:', error);
            this.showError('Impossible de charger les détails');
        }
    }

    /**
     * Affiche le graphique de prix
     */
    renderPriceChart(historyData) {
        const ctx = document.getElementById('crypto-price-chart');
        if (!ctx) return;

        // Détruire le graphique existant
        if (this.charts.priceChart) {
            this.charts.priceChart.destroy();
        }

        // Préparer les données
        const prices = historyData.prices || [];
        const labels = prices.map(p => new Date(p[0]).toLocaleDateString());
        const values = prices.map(p => p[1]);

        // Créer le graphique
        this.charts.priceChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Prix (' + this.currency.toUpperCase() + ')',
                    data: values,
                    borderColor: 'rgb(59, 130, 246)',
                    backgroundColor: 'rgba(59, 130, 246, 0.1)',
                    tension: 0.4,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: true
                    },
                    tooltip: {
                        mode: 'index',
                        intersect: false
                    }
                },
                scales: {
                    x: {
                        display: true,
                        title: {
                            display: true,
                            text: 'Date'
                        }
                    },
                    y: {
                        display: true,
                        title: {
                            display: true,
                            text: 'Prix'
                        }
                    }
                }
            }
        });
    }

    /**
     * Charge les données de volatilité
     */
    async loadVolatilityData(cryptoId) {
        try {
            const response = await fetch(
                `/flux-strategiques/api/crypto/volatility/${cryptoId}?days=30`
            );

            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();

            if (data.success) {
                this.displayVolatilityMetrics(data);
            }

        } catch (error) {
            console.error('❌ Erreur volatilité:', error);
        }
    }

    /**
     * Affiche les métriques de volatilité
     */
    displayVolatilityMetrics(volatility) {
        const container = document.getElementById('crypto-volatility-metrics');
        if (!container) return;

        const riskColors = {
            'LOW': 'text-green-600',
            'MODERATE': 'text-yellow-600',
            'HIGH': 'text-orange-600',
            'VERY_HIGH': 'text-red-600'
        };

        const riskColor = riskColors[volatility.risk_level] || 'text-gray-600';

        container.innerHTML = safeHTML`
            <div class="grid grid-cols-2 gap-4">
                <div class="metric-card">
                    <div class="text-sm text-gray-600">Écart-type</div>
                    <div class="text-2xl font-bold">${volatility.std_deviation}%</div>
                </div>
                <div class="metric-card">
                    <div class="text-sm text-gray-600">Niveau de risque</div>
                    <div class="text-2xl font-bold ${riskColor}">${volatility.risk_level}</div>
                </div>
                <div class="metric-card">
                    <div class="text-sm text-gray-600">Gain max (1j)</div>
                    <div class="text-xl font-semibold text-green-600">+${volatility.max_daily_gain}%</div>
                </div>
                <div class="metric-card">
                    <div class="text-sm text-gray-600">Perte max (1j)</div>
                    <div class="text-xl font-semibold text-red-600">${volatility.max_daily_loss}%</div>
                </div>
            </div>
        `;
    }

    /**
     * Met à jour la vue d'ensemble du marché
     */
    async updateMarketOverview() {
        try {
            const response = await fetch('/flux-strategiques/api/crypto/overview');
            const data = await response.json();

            if (data.success) {
                this.renderMarketOverview(data);
            }

        } catch (error) {
            console.error('❌ Erreur vue d\'ensemble:', error);
        }
    }

    /**
     * Affiche la vue d'ensemble du marché
     */
    renderMarketOverview(overview) {
        const container = document.getElementById('crypto-market-overview');
        if (!container) return;

        container.innerHTML = safeHTML`
            <div class="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
                <div class="stat-card">
                    <div class="stat-label">Capitalisation totale</div>
                    <div class="stat-value">${this.formatLargeNumber(overview.total_market_cap)}</div>
                </div>
                <div class="stat-card">
                    <div class="stat-label">Volume 24h</div>
                    <div class="stat-value">${this.formatLargeNumber(overview.total_volume_24h)}</div>
                </div>
                <div class="stat-card">
                    <div class="stat-label">Dominance BTC</div>
                    <div class="stat-value">${overview.bitcoin_dominance}%</div>
                </div>
                <div class="stat-card">
                    <div class="stat-label">Cryptos actives</div>
                    <div class="stat-value">${overview.active_cryptocurrencies?.toLocaleString() || 'N/A'}</div>
                </div>
            </div>
        `;
    }

    /**
     * Formate un nombre monétaire
     */
    formatCurrency(value) {
        if (!value) return 'N/A';

        const formatter = new Intl.NumberFormat('fr-FR', {
            style: 'currency',
            currency: this.currency.toUpperCase(),
            minimumFractionDigits: 2,
            maximumFractionDigits: value < 1 ? 6 : 2
        });

        return formatter.format(value);
    }

    /**
     * Formate un grand nombre (Market Cap, Volume)
     */
    formatLargeNumber(value) {
        if (!value) return 'N/A';

        if (value >= 1e12) {
            return (value / 1e12).toFixed(2) + 'T';
        } else if (value >= 1e9) {
            return (value / 1e9).toFixed(2) + 'B';
        } else if (value >= 1e6) {
            return (value / 1e6).toFixed(2) + 'M';
        } else {
            return value.toLocaleString();
        }
    }

    /**
     * Démarre le rafraîchissement automatique
     */
    startAutoRefresh(interval = 300000) {
        if (this.refreshInterval) {
            clearInterval(this.refreshInterval);
        }

        this.refreshInterval = setInterval(() => {
            console.log('🔄 Rafraîchissement auto des données crypto...');
            this.loadTopCryptos(10);
        }, interval);
    }

    /**
     * Arrête le rafraîchissement automatique
     */
    stopAutoRefresh() {
        if (this.refreshInterval) {
            clearInterval(this.refreshInterval);
            this.refreshInterval = null;
        }
    }

    /**
     * Affiche/cache le loader
     */
    showLoading(show) {
        const loader = document.getElementById('crypto-loading');
        if (loader) {
            loader.classList.toggle('hidden', !show);
        }
    }

    /**
     * Affiche un message d'erreur
     */
    showError(message) {
        const errorDiv = document.getElementById('crypto-error');
        if (errorDiv) {
            errorDiv.textContent = message;
            errorDiv.classList.remove('hidden');

            setTimeout(() => {
                errorDiv.classList.add('hidden');
            }, 5000);
        }
    }

    /**
     * Nettoie les ressources
     */
    cleanup() {
        this.stopAutoRefresh();

        // Détruire les graphiques
        Object.values(this.charts).forEach(chart => {
            if (chart) chart.destroy();
        });

        this.charts = {};
    }
}

// Instance globale
window.cryptoMarketsManager = null;

// Initialisation au chargement de la page
document.addEventListener('DOMContentLoaded', () => {
    // Attendre que l'onglet Crypto soit actif
    const cryptoTab = document.querySelector('[data-tab="crypto"]');

    if (cryptoTab) {
        cryptoTab.addEventListener('click', () => {
            if (!window.cryptoMarketsManager) {
                window.cryptoMarketsManager = new CryptoMarketsManager();
                window.cryptoMarketsManager.init();
            }
        });
    }
});
