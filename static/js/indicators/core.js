// static/js/indicators/core.js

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
 * Module principal du système d'indicateurs économiques
 */

/**
 * Classe utilitaire pour les fonctions communes
 */
export class Utils {
    /**
     * Affiche une alerte avec Bootstrap toast ou alert
     */
    static showAlert(message, type = 'info') {
        // Créer une alerte Bootstrap
        const alertDiv = document.createElement('div');
        alertDiv.className = `alert alert-${type} alert-dismissible fade show`;
        alertDiv.setAttribute('role', 'alert');
        alertDiv.style.position = 'fixed';
        alertDiv.style.top = '20px';
        alertDiv.style.right = '20px';
        alertDiv.style.zIndex = '9999';
        alertDiv.style.minWidth = '300px';

        alertDiv.innerHTML = safeHTML`
            ${message}
            <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
        `;

        document.body.appendChild(alertDiv);

        // Supprimer automatiquement après 5 secondes
        setTimeout(() => {
            alertDiv.classList.remove('show');
            setTimeout(() => alertDiv.remove(), 150);
        }, 5000);
    }

    /**
     * Formatte un nombre avec des séparateurs de milliers
     */
    static formatNumber(num) {
        return new Intl.NumberFormat('fr-FR').format(num);
    }

    /**
     * Formatte une date
     */
    static formatDate(date) {
        return new Intl.DateTimeFormat('fr-FR', {
            year: 'numeric',
            month: 'long',
            day: 'numeric'
        }).format(new Date(date));
    }
}

class IndicatorsCore {
    constructor() {
        this.currentTab = 'france';
        this.data = {};
        this.isLoading = false;
        this.init();
    }

    init() {
        console.log('🚀 Initialisation Indicators Core...');
        this.setupEventListeners();
        this.loadTab(this.currentTab);
    }

    setupEventListeners() {
        // Navigation par onglets
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const tab = e.currentTarget.dataset.tab;
                this.switchTab(tab);
            });
        });

        // Bouton refresh
        const refreshBtn = document.getElementById('refreshBtn');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => {
                this.refreshCurrentTab();
            });
        }

        // Bouton export
        const exportBtn = document.getElementById('exportBtn');
        if (exportBtn) {
            exportBtn.addEventListener('click', () => {
                this.exportData();
            });
        }
    }

    switchTab(tabName) {
        // Mettre à jour l'UI
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.classList.remove('active');
        });
        document.querySelector(`.tab-btn[data-tab="${tabName}"]`).classList.add('active');

        // Charger les données
        this.loadTab(tabName);
        this.currentTab = tabName;
    }

    async loadTab(tabName) {
        if (this.isLoading) return;

        this.isLoading = true;
        this.showLoading();

        try {
            switch (tabName) {
                case 'france':
                    await this.loadFranceData();
                    break;
                case 'international':
                    await this.loadInternationalData();
                    break;
                case 'markets':
                    await this.loadMarketsData();
                    break;
                case 'settings':
                    await this.loadSettings();
                    break;
            }
        } catch (error) {
            console.error(`❌ Erreur chargement onglet ${tabName}:`, error);
            this.showError(`Erreur chargement onglet ${tabName}`);
        } finally {
            this.isLoading = false;
        }
    }

    async loadFranceData() {
        try {
            const response = await fetch('/api/indicators/france');
            const data = await response.json();

            if (data.success) {
                this.data.france = data;
                this.renderFranceData(data);
                this.updateStatusBar(data);
            } else {
                throw new Error(data.error || 'Erreur de chargement');
            }
        } catch (error) {
            console.error('❌ Erreur France:', error);
            this.showError('Erreur chargement données France');
        }
    }

    async loadInternationalData() {
        try {
            const response = await fetch('/api/indicators/international');
            const data = await response.json();

            if (data.success) {
                this.data.international = data;
                this.renderInternationalData(data);
                this.updateStatusBar(data);
            } else {
                throw new Error(data.error || 'Erreur de chargement');
            }
        } catch (error) {
            console.error('❌ Erreur International:', error);
            this.showError('Erreur chargement données internationales');
        }
    }

    async loadMarketsData() {
        try {
            const response = await fetch('/api/indicators/markets');
            const data = await response.json();

            if (data.success) {
                this.data.markets = data;
                this.renderMarketsData(data);
                this.updateStatusBar(data);
            } else {
                throw new Error(data.error || 'Erreur de chargement');
            }
        } catch (error) {
            console.error('❌ Erreur Marchés:', error);
            this.showError('Erreur chargement données marchés');
        }
    }

    async loadSettings() {
        // À implémenter
        const content = document.getElementById('indicators-content');
        content.innerHTML = safeHTML`
            <div class="p-6">
                <h2 class="text-2xl font-bold mb-4">Paramètres</h2>
                <p>Configuration des indicateurs économiques</p>
            </div>
        `;
    }

    renderFranceData(data) {
        const content = document.getElementById('indicators-content');

        // Compter les indicateurs
        const mainCount = data.main_indicators ? data.main_indicators.length : 0;
        const suppCount = data.supplementary_indicators ? data.supplementary_indicators.length : 0;
        const totalCount = mainCount + suppCount;

        content.innerHTML = safeHTML`
            <div class="p-6">
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
                    ${data.main_indicators.map(indicator => this.createIndicatorCard(indicator)).join('')}
                </div>
                
                ${suppCount > 0 ? `
                <h3 class="text-xl font-semibold mb-4 mt-8">Indicateurs Complémentaires</h3>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                    ${data.supplementary_indicators.map(indicator => this.createIndicatorCard(indicator)).join('')}
                </div>
                ` : ''}

                ${data.markets && data.markets.cac40 ? `
                <div class="mt-8">
                    <h3 class="text-xl font-semibold mb-4">Marché Français</h3>
                    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                        ${this.renderMarketCard(data.markets.cac40, 'CAC 40')}
                    </div>
                </div>
                ` : ''}
            </div>
        `;
    }

    renderInternationalData(data) {
        const content = document.getElementById('indicators-content');

        content.innerHTML = safeHTML`
            <div class="p-6">
                <h2 class="text-2xl font-bold mb-6">Indicateurs Internationaux</h2>
                
                <div class="mb-8">
                    <h3 class="text-xl font-semibold mb-4">Indices Boursiers</h3>
                    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                        ${Object.values(data.indices || {}).map(index => this.renderIndexCard(index)).join('')}
                    </div>
                </div>
                
                <div class="mb-8">
                    <h3 class="text-xl font-semibold mb-4">Matières Premières</h3>
                    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
                        ${Object.entries(data.commodities || {}).map(([key, commodity]) =>
            this.renderCommodityCard(key, commodity)).join('')}
                    </div>
                </div>
                
                <div>
                    <h3 class="text-xl font-semibold mb-4">Devises</h3>
                    <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                        ${Object.entries(data.currencies || {}).map(([key, currency]) =>
                this.renderCurrencyCard(key, currency)).join('')}
                    </div>
                </div>
            </div>
        `;
    }

    renderMarketsData(data) {
        const content = document.getElementById('indicators-content');

        content.innerHTML = safeHTML`
            <div class="p-6">
                <h2 class="text-2xl font-bold mb-6">Marchés Financiers</h2>
                
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                    ${Object.entries(data.data || {}).map(([key, market]) =>
            this.renderMarketCard(market, market.name)).join('')}
                </div>
            </div>
        `;
    }

    createIndicatorCard(indicator) {
        const trendIcon = indicator.variation > 0 ? '▲' : indicator.variation < 0 ? '▼' : '•';
        const trendClass = indicator.variation > 0 ? 'text-green-500' :
            indicator.variation < 0 ? 'text-red-500' : 'text-gray-500';

        return `
            <div class="indicator-card">
                <div class="flex justify-between items-start mb-4">
                    <div>
                        <h3 class="font-semibold text-lg">${indicator.name}</h3>
                        <p class="text-sm text-gray-400">${indicator.period}</p>
                    </div>
                    <span class="px-2 py-1 bg-blue-500/20 text-blue-300 rounded text-xs">
                        ${indicator.source}
                    </span>
                </div>
                
                <div class="mb-4">
                    <div class="text-3xl font-bold">${indicator.value} ${indicator.unit}</div>
                    <div class="flex items-center mt-1">
                        <span class="${trendClass} font-medium">
                            ${trendIcon} ${Math.abs(indicator.variation).toFixed(2)}%
                        </span>
                        <span class="text-xs text-gray-500 ml-2">${indicator.reliability}</span>
                    </div>
                </div>
                
                <div class="text-xs text-gray-500">
                    Dernière mise à jour: ${new Date().toLocaleDateString()}
                </div>
            </div>
        `;
    }

    renderIndexCard(index) {
        if (!index.success) return '';

        const trendIcon = index.change_percent > 0 ? '▲' : index.change_percent < 0 ? '▼' : '•';
        const trendClass = index.change_percent > 0 ? 'text-green-500' :
            index.change_percent < 0 ? 'text-red-500' : 'text-gray-500';

        return `
            <div class="indicator-card">
                <div class="flex justify-between items-start mb-4">
                    <div>
                        <h3 class="font-semibold">${index.name}</h3>
                        <p class="text-sm text-gray-400">${index.country}</p>
                    </div>
                    <span class="px-2 py-1 bg-green-500/20 text-green-300 rounded text-xs">
                        ${index.symbol}
                    </span>
                </div>
                
                <div class="mb-4">
                    <div class="text-2xl font-bold">${index.current_price.toLocaleString()}</div>
                    <div class="${trendClass} font-medium">
                        ${trendIcon} ${Math.abs(index.change_percent).toFixed(2)}%
                    </div>
                </div>
                
                <div class="text-xs text-gray-500">
                    Source: ${index.source}
                </div>
            </div>
        `;
    }

    renderCommodityCard(key, commodity) {
        const trendIcon = commodity.variation > 0 ? '▲' : commodity.variation < 0 ? '▼' : '•';
        const trendClass = commodity.variation > 0 ? 'text-green-500' :
            commodity.variation < 0 ? 'text-red-500' : 'text-gray-500';

        return `
            <div class="indicator-card">
                <div class="flex justify-between items-start mb-4">
                    <div>
                        <h3 class="font-semibold capitalize">${key.replace('_', ' ')}</h3>
                    </div>
                    <span class="px-2 py-1 bg-yellow-500/20 text-yellow-300 rounded text-xs">
                        ${commodity.symbol}
                    </span>
                </div>
                
                <div class="mb-4">
                    <div class="text-2xl font-bold">$${commodity.value.toFixed(2)}</div>
                    <div class="${trendClass} font-medium">
                        ${trendIcon} ${Math.abs(commodity.variation).toFixed(2)}%
                    </div>
                </div>
                
                <div class="text-xs text-gray-500">
                    Dernière mise à jour
                </div>
            </div>
        `;
    }

    renderCurrencyCard(key, currency) {
        const trendIcon = currency.variation > 0 ? '▲' : currency.variation < 0 ? '▼' : '•';
        const trendClass = currency.variation > 0 ? 'text-green-500' :
            currency.variation < 0 ? 'text-red-500' : 'text-gray-500';

        return `
            <div class="indicator-card">
                <div class="flex justify-between items-start mb-4">
                    <div>
                        <h3 class="font-semibold uppercase">${key.replace('_', '/')}</h3>
                    </div>
                    <span class="px-2 py-1 bg-purple-500/20 text-purple-300 rounded text-xs">
                        ${currency.symbol}
                    </span>
                </div>
                
                <div class="mb-4">
                    <div class="text-2xl font-bold">${currency.value.toFixed(4)}</div>
                    <div class="${trendClass} font-medium">
                        ${trendIcon} ${Math.abs(currency.variation).toFixed(2)}%
                    </div>
                </div>
                
                <div class="text-xs text-gray-500">
                    Taux de change
                </div>
            </div>
        `;
    }

    renderMarketCard(market, name) {
        if (!market) return '';

        const trendIcon = market.variation > 0 ? '▲' : market.variation < 0 ? '▼' : '•';
        const trendClass = market.variation > 0 ? 'text-green-500' :
            market.variation < 0 ? 'text-red-500' : 'text-gray-500';

        return `
            <div class="indicator-card">
                <div class="flex justify-between items-start mb-4">
                    <div>
                        <h3 class="font-semibold">${name}</h3>
                    </div>
                </div>
                
                <div class="mb-4">
                    <div class="text-2xl font-bold">${market.value.toLocaleString()}</div>
                    <div class="${trendClass} font-medium">
                        ${trendIcon} ${Math.abs(market.variation).toFixed(2)}%
                    </div>
                </div>
                
                <div class="text-xs text-gray-500">
                    ${new Date().toLocaleDateString()}
                </div>
            </div>
        `;
    }

    updateStatusBar(data) {
        const lastUpdate = document.getElementById('lastUpdate');
        const dataCount = document.getElementById('dataCount');
        const connectionStatus = document.getElementById('connectionStatus');
        const connectionStatusIcon = document.getElementById('connectionStatusIcon');

        if (lastUpdate) {
            lastUpdate.textContent = `Dernière MAJ: ${new Date().toLocaleTimeString()}`;
        }

        if (dataCount) {
            let count = 0;
            if (data.main_indicators) count += data.main_indicators.length;
            if (data.supplementary_indicators) count += data.supplementary_indicators.length;
            if (data.indices) count += Object.keys(data.indices).length;
            if (data.commodities) count += Object.keys(data.commodities).length;
            dataCount.textContent = `${count} indicateurs`;
        }

        if (connectionStatus && connectionStatusIcon) {
            connectionStatus.textContent = 'Connecté';
            connectionStatusIcon.className = 'fas fa-circle status-online';
        }
    }

    showLoading() {
        const content = document.getElementById('indicators-content');
        content.innerHTML = safeHTML`
            <div class="loading-state">
                <div class="spinner"></div>
                <p>Chargement des données...</p>
            </div>
        `;
    }

    showError(message) {
        const content = document.getElementById('indicators-content');
        content.innerHTML = safeHTML`
            <div class="p-6 text-center">
                <div class="text-red-500 mb-4">
                    <i class="fas fa-exclamation-triangle text-4xl"></i>
                </div>
                <h3 class="text-xl font-semibold mb-2">Erreur de chargement</h3>
                <p class="text-gray-400 mb-4">${message}</p>
                <button onclick="indicatorsCore.refreshCurrentTab()" 
                        class="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded">
                    Réessayer
                </button>
            </div>
        `;
    }

    async refreshCurrentTab() {
        await this.loadTab(this.currentTab);
    }

    exportData() {
        // À implémenter
        console.log('📥 Export des données demandé');
        alert('Fonction d\'export en développement');
    }
}

// Initialisation
document.addEventListener('DOMContentLoaded', () => {
    window.indicatorsCore = new IndicatorsCore();
    console.log('✅ Indicators Core chargé');
});
