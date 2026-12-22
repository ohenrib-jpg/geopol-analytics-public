// static/js/indicators/international.js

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
 * Module spécifique aux indicateurs internationaux
 */

class InternationalModule {
    constructor() {
        this.data = null;
    }

    async loadData() {
        try {
            const response = await fetch('/api/indicators/international');
            const data = await response.json();

            if (data.success) {
                this.data = data;
                this.render();
                return true;
            } else {
                throw new Error(data.error || 'Erreur de chargement');
            }
        } catch (error) {
            console.error('❌ Erreur chargement International:', error);
            this.showError('Erreur chargement données internationales');
            return false;
        }
    }

    render() {
        if (!this.data) return;

        const content = document.getElementById('indicators-content');
        if (!content) return;

        content.innerHTML = safeHTML`
            <div class="p-6">
                ${this.renderIndices()}
                ${this.renderCommodities()}
                ${this.renderCurrencies()}
            </div>
        `;
    }

    renderIndices() {
        if (!this.data.indices || Object.keys(this.data.indices).length === 0) {
            return '<div class="text-center py-8 text-gray-500">Aucun indice disponible</div>';
        }

        return `
            <div class="mb-8">
                <h2 class="text-2xl font-bold mb-6">Indices Boursiers Mondiaux</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                    ${Object.values(this.data.indices).map(index => this.createIndexCard(index)).join('')}
                </div>
            </div>
        `;
    }

    renderCommodities() {
        if (!this.data.commodities || Object.keys(this.data.commodities).length === 0) {
            return '';
        }

        return `
            <div class="mb-8">
                <h2 class="text-2xl font-bold mb-6">Matières Premières</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
                    ${Object.entries(this.data.commodities).map(([key, commodity]) =>
            this.createCommodityCard(key, commodity)).join('')}
                </div>
            </div>
        `;
    }

    renderCurrencies() {
        if (!this.data.currencies || Object.keys(this.data.currencies).length === 0) {
            return '';
        }

        return `
            <div>
                <h2 class="text-2xl font-bold mb-6">Taux de Change</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                    ${Object.entries(this.data.currencies).map(([key, currency]) =>
            this.createCurrencyCard(key, currency)).join('')}
                </div>
            </div>
        `;
    }

    createIndexCard(index) {
        if (!index.success) return '';

        const trendIcon = index.change_percent > 0 ? '▲' : index.change_percent < 0 ? '▼' : '•';
        const trendClass = index.change_percent > 0 ? 'text-green-500' :
            index.change_percent < 0 ? 'text-red-500' : 'text-gray-500';

        // Drapeaux par pays
        const countryFlags = {
            'France': '🇫🇷',
            'Allemagne': '🇩🇪',
            'Royaume-Uni': '🇬🇧',
            'États-Unis': '🇺🇸',
            'Japon': '🇯🇵',
            'Chine': '🇨🇳',
            'Hong Kong': '🇭🇰'
        };

        const flag = countryFlags[index.country] || '🌐';

        return `
            <div class="bg-gradient-to-br from-blue-500/20 to-indigo-500/20 border border-blue-500/40 rounded-xl p-6 text-white">
                <div class="flex items-center justify-between mb-4">
                    <div>
                        <h3 class="text-lg font-semibold">${index.name}</h3>
                        <p class="text-sm text-gray-300">${flag} ${index.country}</p>
                    </div>
                    <span class="px-2 py-1 bg-blue-500/30 rounded text-xs">
                        ${index.symbol}
                    </span>
                </div>
                <div class="text-2xl font-bold mb-2">${index.current_price.toLocaleString()}</div>
                <div class="flex justify-between items-center">
                    <span class="${trendClass} font-medium">${trendIcon} ${Math.abs(index.change_percent).toFixed(2)}%</span>
                    <span class="text-xs opacity-75">En temps réel</span>
                </div>
            </div>
        `;
    }

    createCommodityCard(key, commodity) {
        const trendIcon = commodity.variation > 0 ? '▲' : commodity.variation < 0 ? '▼' : '•';
        const trendClass = commodity.variation > 0 ? 'text-green-500' :
            commodity.variation < 0 ? 'text-red-500' : 'text-gray-500';

        // Icônes par type de commodity
        const icons = {
            'gold': '🏆',
            'silver': '🥈',
            'oil': '🛢️',
            'natural_gas': '🔥'
        };

        const icon = icons[key] || '📦';

        return `
            <div class="bg-gradient-to-br from-yellow-500/20 to-orange-500/20 border border-yellow-500/40 rounded-xl p-6 text-white">
                <div class="text-center mb-4">
                    <div class="text-4xl mb-2">${icon}</div>
                    <h3 class="text-lg font-semibold capitalize">${key.replace('_', ' ')}</h3>
                </div>
                <div class="text-2xl font-bold text-center mb-2">$${commodity.value.toFixed(2)}</div>
                <div class="text-center ${trendClass} font-medium">
                    ${trendIcon} ${Math.abs(commodity.variation).toFixed(2)}%
                </div>
                <div class="text-xs text-center opacity-75 mt-2">
                    ${commodity.symbol}
                </div>
            </div>
        `;
    }

    createCurrencyCard(key, currency) {
        const trendIcon = currency.variation > 0 ? '▲' : currency.variation < 0 ? '▼' : '•';
        const trendClass = currency.variation > 0 ? 'text-green-500' :
            currency.variation < 0 ? 'text-red-500' : 'text-gray-500';

        return `
            <div class="bg-gradient-to-br from-purple-500/20 to-pink-500/20 border border-purple-500/40 rounded-xl p-6 text-white">
                <div class="flex items-center justify-between mb-4">
                    <h3 class="text-lg font-semibold uppercase">${key.replace('_', '/')}</h3>
                    <span class="px-2 py-1 bg-purple-500/30 rounded text-xs">
                        ${currency.symbol}
                    </span>
                </div>
                <div class="text-2xl font-bold mb-2">${currency.value.toFixed(4)}</div>
                <div class="flex justify-between items-center">
                    <span class="${trendClass} font-medium">${trendIcon} ${Math.abs(currency.variation).toFixed(2)}%</span>
                    <span class="text-xs opacity-75">En temps réel</span>
                </div>
            </div>
        `;
    }

    showError(message) {
        const content = document.getElementById('indicators-content');
        if (content) {
            content.innerHTML = safeHTML`
                <div class="p-6 text-center">
                    <div class="text-red-500 mb-4">
                        <i class="fas fa-exclamation-triangle text-4xl"></i>
                    </div>
                    <h3 class="text-xl font-semibold mb-2">Erreur de chargement</h3>
                    <p class="text-gray-400 mb-4">${message}</p>
                    <button onclick="internationalIndicators.loadData()" 
                            class="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded">
                        Réessayer
                    </button>
                </div>
            `;
        }
    }
}

export { InternationalModule };

// Initialisation
document.addEventListener('DOMContentLoaded', () => {
    window.internationalIndicators = new InternationalModule();
    console.log('✅ International Indicators module chargé');
});
