// static/js/indicators/markets.js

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
 * Module spécifique aux marchés financiers
 */

class MarketsModule {
    constructor() {
        this.data = null;
        this.currentPeriod = '6mo';
    }

    async loadData(period = '6mo') {
        try {
            this.currentPeriod = period;
            const response = await fetch(`/api/indicators/markets?period=${period}`);
            const data = await response.json();

            if (data.success) {
                this.data = data;
                this.render();
                return true;
            } else {
                throw new Error(data.error || 'Erreur de chargement');
            }
        } catch (error) {
            console.error('❌ Erreur chargement Marchés:', error);
            this.showError('Erreur chargement données marchés');
            return false;
        }
    }

    render() {
        if (!this.data) return;

        const content = document.getElementById('indicators-content');
        if (!content) return;

        content.innerHTML = safeHTML`
            <div class="p-6">
                ${this.renderPeriodSelector()}
                ${this.renderMarketCards()}
            </div>
        `;
    }

    renderPeriodSelector() {
        const periods = [
            { value: '1mo', label: '1 mois' },
            { value: '3mo', label: '3 mois' },
            { value: '6mo', label: '6 mois' },
            { value: '1y', label: '1 an' }
        ];

        return `
            <div class="mb-6">
                <label class="block text-sm font-medium text-gray-300 mb-2">Période</label>
                <select id="periodSelect" class="bg-gray-800 border border-gray-700 text-white rounded-lg px-4 py-2">
                    ${periods.map(p => `
                        <option value="${p.value}" ${p.value === this.currentPeriod ? 'selected' : ''}>
                            ${p.label}
                        </option>
                    `).join('')}
                </select>
            </div>
        `;
    }

    renderMarketCards() {
        if (!this.data.data || Object.keys(this.data.data).length === 0) {
            return '<div class="text-center py-8 text-gray-500">Aucune donnée de marché disponible</div>';
        }

        return `
            <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                ${Object.entries(this.data.data).map(([key, market]) =>
            this.createMarketCard(key, market)).join('')}
            </div>
        `;
    }

    createMarketCard(key, market) {
        const trendIcon = market.variation > 0 ? '▲' : market.variation < 0 ? '▼' : '•';
        const trendClass = market.variation > 0 ? 'text-green-500' :
            market.variation < 0 ? 'text-red-500' : 'text-gray-500';

        // Couleurs par indice
        const marketColors = {
            'cac40': 'from-blue-500/20 to-blue-600/20 border-blue-500/40',
            'dji': 'from-red-500/20 to-red-600/20 border-red-500/40',
            'gspc': 'from-green-500/20 to-green-600/20 border-green-500/40',
            'gdaxi': 'from-yellow-500/20 to-yellow-600/20 border-yellow-500/40',
            'ftse': 'from-purple-500/20 to-purple-600/20 border-purple-500/40'
        };

        const colors = marketColors[key] || 'from-gray-500/20 to-gray-600/20 border-gray-500/40';

        return `
            <div class="bg-gradient-to-br ${colors} rounded-xl p-6 text-white">
                <div class="flex items-center justify-between mb-4">
                    <h3 class="text-lg font-semibold">${market.name}</h3>
                </div>
                <div class="text-3xl font-bold mb-2">${market.value.toLocaleString()}</div>
                <div class="flex justify-between items-center">
                    <span class="${trendClass} font-medium">${trendIcon} ${Math.abs(market.variation).toFixed(2)}%</span>
                    <span class="text-xs opacity-75">${this.currentPeriod}</span>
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
                    <button onclick="marketsIndicators.loadData()" 
                            class="bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded">
                        Réessayer
                    </button>
                </div>
            `;
        }
    }
}

export { MarketsModule };

// Initialisation
document.addEventListener('DOMContentLoaded', () => {
    window.marketsIndicators = new MarketsModule();

    // Gestion du sélecteur de période
    document.addEventListener('change', (e) => {
        if (e.target.id === 'periodSelect') {
            marketsIndicators.loadData(e.target.value);
        }
    });

    console.log('✅ Markets Indicators module chargé');
});
