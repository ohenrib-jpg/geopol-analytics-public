// static/js/indicators/france.js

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
 * Module spécifique aux indicateurs français
 */

class FranceModule {
    constructor() {
        this.data = null;
    }

    async loadData() {
        try {
            const response = await fetch('/api/indicators/france');
            const data = await response.json();

            if (data.success) {
                this.data = data;
                this.render();
                return true;
            } else {
                throw new Error(data.error || 'Erreur de chargement');
            }
        } catch (error) {
            console.error('❌ Erreur chargement France:', error);
            this.showError('Erreur chargement données France');
            return false;
        }
    }

    render() {
        if (!this.data) return;

        const content = document.getElementById('indicators-content');
        if (!content) return;

        content.innerHTML = safeHTML`
            <div class="p-6">
                ${this.renderMainIndicators()}
                ${this.renderSupplementaryIndicators()}
                ${this.renderMarkets()}
            </div>
        `;
    }

    renderMainIndicators() {
        if (!this.data.main_indicators || this.data.main_indicators.length === 0) {
            return '<div class="text-center py-8 text-gray-500">Aucun indicateur principal disponible</div>';
        }

        return `
            <div class="mb-8">
                <h2 class="text-2xl font-bold mb-6">Indicateurs Principaux</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
                    ${this.data.main_indicators.map(indicator => this.createIndicatorCard(indicator)).join('')}
                </div>
            </div>
        `;
    }

    renderSupplementaryIndicators() {
        if (!this.data.supplementary_indicators || this.data.supplementary_indicators.length === 0) {
            return '';
        }

        return `
            <div class="mb-8">
                <h2 class="text-2xl font-bold mb-6">Indicateurs Complémentaires</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                    ${this.data.supplementary_indicators.map(indicator => this.createIndicatorCard(indicator)).join('')}
                </div>
            </div>
        `;
    }

    renderMarkets() {
        if (!this.data.markets || Object.keys(this.data.markets).length === 0) {
            return '';
        }

        return `
            <div>
                <h2 class="text-2xl font-bold mb-6">Marchés Financiers</h2>
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                    ${Object.entries(this.data.markets).map(([key, market]) =>
            this.createMarketCard(key, market)).join('')}
                </div>
            </div>
        `;
    }

    createIndicatorCard(indicator) {
        const trendIcon = indicator.variation > 0 ? '▲' : indicator.variation < 0 ? '▼' : '•';
        const trendClass = indicator.variation > 0 ? 'text-green-500' :
            indicator.variation < 0 ? 'text-red-500' : 'text-gray-500';

        // Couleurs par catégorie
        const categoryColors = {
            'macro': 'from-blue-500 to-blue-600',
            'employment': 'from-red-500 to-red-600',
            'prices': 'from-orange-500 to-orange-600',
            'trade': 'from-purple-500 to-purple-600',
            'finance': 'from-green-500 to-green-600',
            'inequality': 'from-pink-500 to-pink-600'
        };

        const gradient = categoryColors[indicator.category] || 'from-gray-500 to-gray-600';

        return `
            <div class="bg-gradient-to-br ${gradient} rounded-xl shadow-lg p-6 text-white border-2 border-white border-opacity-20 transform hover:scale-105 transition duration-200">
                <div class="flex items-center justify-between mb-4">
                    <h3 class="text-lg font-semibold">${indicator.name}</h3>
                    <span class="px-2 py-1 bg-white bg-opacity-20 rounded text-xs">
                        ${indicator.source}
                    </span>
                </div>
                <div class="text-3xl font-bold mb-2">${indicator.value} ${indicator.unit}</div>
                <div class="flex justify-between items-center text-sm opacity-90 mb-2">
                    <span class="${trendClass} font-medium">${trendIcon} ${Math.abs(indicator.variation).toFixed(2)}%</span>
                    <span>${indicator.period}</span>
                </div>
                <div class="text-xs opacity-75">
                    <span title="${indicator.description || ''}">
                        ${indicator.reliability === 'official' ? '🔵' : '🟢'} Données ${indicator.reliability}
                    </span>
                </div>
            </div>
        `;
    }

    createMarketCard(key, market) {
        const trendIcon = market.variation > 0 ? '▲' : market.variation < 0 ? '▼' : '•';
        const trendClass = market.variation > 0 ? 'text-green-500' :
            market.variation < 0 ? 'text-red-500' : 'text-gray-500';

        return `
            <div class="bg-gradient-to-br from-blue-500/20 to-indigo-500/20 border border-blue-500/40 rounded-xl p-6 text-white">
                <div class="flex items-center justify-between mb-4">
                    <h3 class="text-lg font-semibold">${market.name}</h3>
                </div>
                <div class="text-3xl font-bold mb-2">${market.value.toLocaleString()}</div>
                <div class="flex justify-between items-center text-sm">
                    <span class="${trendClass} font-medium">${trendIcon} ${Math.abs(market.variation).toFixed(2)}%</span>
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
                    <button onclick="franceIndicators.loadData()" 
                            class="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded">
                        Réessayer
                    </button>
                </div>
            `;
        }
    }
}

export { FranceModule };

// Initialisation
document.addEventListener('DOMContentLoaded', () => {
    window.franceIndicators = new FranceModule();
    console.log('✅ France Indicators module chargé');
});
