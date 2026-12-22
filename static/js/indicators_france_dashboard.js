// static/js/indicators_france_dashboard.js - VERSION CORRIGÉE ET AMÉLIORÉE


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

class FranceIndicatorsDashboard {
    constructor() {
        this.currentData = {};
        this.currentChart = null;
        this.refreshInterval = null;
        this.init();
    }

    async init() {
        console.log('🚀 Initialisation Dashboard France...');

        try {
            await this.loadAllData();
            this.setupEventListeners();
            this.startAutoRefresh();
            console.log('✅ Dashboard France initialisé');
        } catch (error) {
            console.error('❌ Erreur initialisation:', error);
            this.showError('Erreur initialisation dashboard');
        }
    }

    setupEventListeners() {
        // Boutons principaux
        document.addEventListener('click', (e) => {
            if (e.target.id === 'refreshDataBtn' || e.target.closest('#refreshDataBtn')) {
                e.preventDefault();
                this.forceRefresh();
            }
        });

        // Sélection période
        const periodSelect = document.getElementById('periodSelect');
        if (periodSelect) {
            periodSelect.addEventListener('change', (e) => {
                this.loadHistoricalChart('^FCHI', e.target.value);
            });
        }
    }

    async loadAllData() {
        try {
            this.showLoading();

            // Récupérer toutes les données via l'endpoint
            const response = await fetch('/indicators/france/api/dashboard');
            const data = await response.json();

            if (data.success) {
                this.currentData = data;
                console.log('📊 Données France reçues:', data);
                this.renderAllComponents();
                this.updateSystemStatus(data);
            } else {
                throw new Error(data.error || 'Erreur chargement données');
            }

        } catch (error) {
            console.error('❌ Erreur chargement données:', error);
            this.showError('Erreur de connexion');
        }
    }

    renderAllComponents() {
        // 1. Indicateurs Eurostat
        this.renderEurostatIndicators();

        // 2. Indicateurs INSEE
        this.renderInseeIndicators();

        // 3. Tableau détaillé
        this.renderDetailedTable();

        // 4. Graphique CAC 40
        this.loadHistoricalChart('^FCHI', '6mo');

        // 5. Mise à jour timestamp
        this.updateTimestamp();
    }

    renderEurostatIndicators() {
        const grid = document.getElementById('eurostatIndicatorsGrid');
        if (!grid) return;

        const eurostatIndicators = Object.entries(this.currentData.indicators || {})
            .filter(([id, _]) => id.startsWith('eurostat_'));

        if (eurostatIndicators.length === 0) {
            grid.innerHTML = safeHTML`<div class="col-span-4 text-center text-slate-400 py-8">Aucun indicateur Eurostat disponible</div>`;
            return;
        }

        grid.innerHTML = eurostatIndicators.map(([id, indicator]) =>
            this.createIndicatorCard(indicator, 'eurostat')
        ).join('');
    }

    renderInseeIndicators() {
        const grid = document.getElementById('inseeIndicatorsGrid');
        if (!grid) return;

        const inseeIndicators = Object.entries(this.currentData.indicators || {})
            .filter(([id, _]) => id.startsWith('insee_'));

        if (inseeIndicators.length === 0) {
            grid.innerHTML = safeHTML`<div class="col-span-3 text-center text-slate-400 py-8">Aucun indicateur INSEE disponible</div>`;
            return;
        }

        grid.innerHTML = inseeIndicators.map(([id, indicator]) =>
            this.createIndicatorCard(indicator, 'insee')
        ).join('');
    }

    createIndicatorCard(indicator, sourceType) {
        const trendIcon = indicator.change_percent > 0 ? '📈' :
            indicator.change_percent < 0 ? '📉' : '➡️';
        const trendColor = indicator.change_percent > 0 ? 'text-green-400' :
            indicator.change_percent < 0 ? 'text-red-400' : 'text-slate-400';

        // Couleurs par source - THEME DARK MODE COLORÉ
        const sourceColors = {
            'eurostat': 'from-blue-500/20 to-indigo-500/20 border-blue-500/40',
            'insee': 'from-yellow-500/20 to-orange-500/20 border-yellow-500/40'
        };

        const gradient = sourceColors[sourceType] || 'from-purple-500/20 to-pink-500/20 border-purple-500/40';

        // Badge de fiabilité
        const reliabilityBadge = {
            'official': '<span class="text-xs bg-blue-500/20 text-blue-300 px-2 py-1 rounded-full">🔵 Officiel</span>',
            'scraped': '<span class="text-xs bg-green-500/20 text-green-300 px-2 py-1 rounded-full">🟢 Temps réel</span>',
            'fallback': '<span class="text-xs bg-yellow-500/20 text-yellow-300 px-2 py-1 rounded-full">🟡 Cache</span>'
        };

        return `
            <div class="bg-gradient-to-br ${gradient} border rounded-xl p-6 text-white transform hover:scale-[1.02] transition duration-200">
                <div class="flex items-center justify-between mb-3">
                    <h3 class="text-lg font-semibold text-white">${this.truncateName(indicator.name)}</h3>
                    ${sourceType === 'insee' ? '<i class="fas fa-star text-yellow-300"></i>' : ''}
                </div>

                <div class="text-3xl font-bold mb-2 text-white">
                    ${indicator.value} ${indicator.unit}
                </div>

                <div class="flex justify-between items-center text-sm mb-2">
                    <span class="font-medium ${trendColor}">
                        ${trendIcon} ${indicator.change_percent >= 0 ? '+' : ''}${indicator.change_percent.toFixed(2)}%
                    </span>
                    <span class="text-white/80">${indicator.period}</span>
                </div>

                <div class="text-xs text-white/70 mb-2">
                    <span title="${indicator.description}">
                        ${indicator.source}
                    </span>
                </div>

                <div class="mt-2">
                    ${reliabilityBadge[indicator.reliability] || ''}
                </div>
            </div>
        `;
    }

    renderDetailedTable() {
        const tbody = document.getElementById('detailedTableBody');
        if (!tbody) return;

        // Trier par source (Eurostat d'abord)
        const allIndicators = Object.entries(this.currentData.indicators || {})
            .sort(([a], [b]) => {
                if (a.startsWith('eurostat_') && !b.startsWith('eurostat_')) return -1;
                if (!a.startsWith('eurostat_') && b.startsWith('eurostat_')) return 1;
                return 0;
            });

        if (allIndicators.length === 0) {
            tbody.innerHTML = safeHTML`
                <tr>
                    <td colspan="6" class="px-6 py-8 text-center text-slate-400">
                        Aucune donnée disponible
                    </td>
                </tr>
            `;
            return;
        }

        tbody.innerHTML = allIndicators.map(([id, indicator]) => {
            const trendClass = indicator.change_percent > 0 ? 'text-green-400 font-medium' :
                indicator.change_percent < 0 ? 'text-red-400 font-medium' : 'text-slate-400';

            const reliabilityIcon = indicator.reliability_icon || '⚪';

            return `
                <tr class="hover:bg-slate-800/50">
                    <td class="px-6 py-4 text-sm">
                        <span class="text-lg mr-2">${reliabilityIcon}</span>
                        <span class="font-medium text-slate-200">${indicator.name}</span>
                        <div class="text-xs text-slate-400 mt-1">
                            ${id.startsWith('eurostat_') ? '🇪🇺 Eurostat' : '🇫🇷 INSEE'}
                        </div>
                    </td>
                    <td class="px-6 py-4 text-sm text-slate-300">${indicator.value} ${indicator.unit}</td>
                    <td class="px-6 py-4 text-sm ${trendClass}">
                        ${indicator.change_percent >= 0 ? '+' : ''}${indicator.change_percent.toFixed(2)}%
                    </td>
                    <td class="px-6 py-4 text-sm text-slate-300">${indicator.period}</td>
                    <td class="px-6 py-4 text-sm text-slate-300">${indicator.source}</td>
                    <td class="px-6 py-4 text-xs">
                        <span class="px-2 py-1 rounded-full ${indicator.reliability === 'official' ? 'bg-blue-500/20 text-blue-300' :
                    indicator.reliability === 'scraped' ? 'bg-green-500/20 text-green-300' :
                        'bg-yellow-500/20 text-yellow-300'
                }">
                            ${indicator.reliability}
                        </span>
                    </td>
                </tr>
            `;
        }).join('');
    }

    async loadHistoricalChart(symbol, period) {
        try {
            const response = await fetch(`/indicators/france/api/historical/${symbol}?period=${period}`);
            const data = await response.json();

            if (data.success) {
                this.renderChart(data.data);

                const info = document.getElementById('cac40Info');
                if (info && data.data.length > 0) {
                    const latest = data.data[data.data.length - 1];
                    info.textContent = `Dernière valeur: ${latest.close} pts (${latest.date})`;
                }
            }
        } catch (error) {
            console.error('❌ Erreur graphique:', error);
        }
    }

    renderChart(data) {
        const ctx = document.getElementById('mainChart');
        if (!ctx) return;

        if (this.currentChart) {
            this.currentChart.destroy();
        }

        const dates = data.map(item => item.date);
        const values = data.map(item => parseFloat(item.close));

        this.currentChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: dates,
                datasets: [{
                    label: 'CAC 40',
                    data: values,
                    borderColor: '#ef4444',
                    backgroundColor: 'rgba(239, 68, 68, 0.1)',
                    borderWidth: 3,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 2,
                    pointHoverRadius: 5
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: true,
                        position: 'top',
                        labels: {
                            color: '#f1f5f9',
                            font: {
                                size: 12
                            }
                        }
                    },
                    tooltip: {
                        mode: 'index',
                        intersect: false,
                        backgroundColor: 'rgba(30, 41, 59, 0.9)',
                        titleColor: '#f8fafc',
                        bodyColor: '#f1f5f9',
                        borderColor: '#475569',
                        borderWidth: 1,
                        callbacks: {
                            label: function (context) {
                                return `CAC 40: ${context.parsed.y.toFixed(2)} points`;
                            }
                        }
                    }
                },
                scales: {
                    y: {
                        beginAtZero: false,
                        grid: {
                            color: 'rgba(71, 85, 105, 0.3)'
                        },
                        ticks: {
                            color: '#94a3b8',
                            callback: function (value) {
                                return value.toLocaleString() + ' pts';
                            }
                        }
                    },
                    x: {
                        grid: { display: false },
                        ticks: {
                            color: '#94a3b8',
                            maxRotation: 45,
                            minRotation: 45
                        }
                    }
                }
            }
        });
    }

    updateSystemStatus(data) {
        const statusDiv = document.getElementById('systemStatus');
        if (!statusDiv) return;

        const quality = data.summary?.data_quality || 'acceptable';
        // Classes Tailwind statiques pour chaque niveau de qualite (theme sombre)
        const qualityInfo = {
            'excellent': {
                icon: '🟢', text: 'Excellente',
                text300: 'text-green-300', text200: 'text-green-200',
                btnClass: 'bg-green-600 hover:bg-green-700'
            },
            'good': {
                icon: '🟡', text: 'Bonne',
                text300: 'text-yellow-300', text200: 'text-yellow-200',
                btnClass: 'bg-yellow-600 hover:bg-yellow-700'
            },
            'acceptable': {
                icon: '🟠', text: 'Acceptable',
                text300: 'text-orange-300', text200: 'text-orange-200',
                btnClass: 'bg-orange-600 hover:bg-orange-700'
            },
            'limited': {
                icon: '🔴', text: 'Limité',
                text300: 'text-red-300', text200: 'text-red-200',
                btnClass: 'bg-red-600 hover:bg-red-700'
            }
        };

        const info = qualityInfo[quality] || qualityInfo['acceptable'];

        const sourcesHtml = Object.entries(data.sources || {})
            .map(([source, status]) => {
                const icon = status === 'operational' ? '✅' : '❌';
                return `<span class="text-sm">${icon} ${source}</span>`;
            })
            .join(' • ');

        statusDiv.innerHTML = safeHTML`
            <div class="relative">
                <div class="flex items-center justify-between flex-wrap gap-4">
                    <div class="flex items-center">
                        <span class="text-2xl mr-3">${info.icon}</span>
                        <div>
                            <h4 class="font-semibold ${info.text300}">
                                Qualité des données: ${info.text}
                            </h4>
                            <p class="text-sm ${info.text200}">${sourcesHtml}</p>
                        </div>
                    </div>
                    <div class="flex flex-wrap gap-2 items-center">
                        <button id="refreshDataBtn" class="${info.btnClass} text-white px-4 py-2 rounded-lg text-sm transition whitespace-nowrap flex items-center shadow-md">
                            <i class="fas fa-sync-alt mr-2"></i>Actualiser
                        </button>
                        <a href="/indicators" class="bg-purple-600 hover:bg-purple-700 text-white px-4 py-2 rounded-lg text-sm transition whitespace-nowrap flex items-center shadow-md">
                            <i class="fas fa-globe mr-2"></i>Indicateurs Internationaux
                        </a>
                    </div>
                </div>
            </div>
        `;
    }

    async forceRefresh() {
        try {
            this.showNotification('🔄 Rafraîchissement en cours...', 'info');

            const response = await fetch('/indicators/france/api/refresh', { method: 'POST' });
            const data = await response.json();

            if (data.success) {
                this.currentData = data;
                this.renderAllComponents();
                this.showNotification('✅ Données françaises rafraîchies', 'success');
            } else {
                throw new Error(data.error);
            }
        } catch (error) {
            console.error('❌ Erreur refresh:', error);
            this.showNotification('❌ Erreur rafraîchissement', 'error');
        }
    }

    startAutoRefresh() {
        // Auto-refresh toutes les 5 minutes
        this.refreshInterval = setInterval(() => {
            console.log('🔄 Auto-refresh données françaises...');
            this.loadAllData();
        }, 5 * 60 * 1000);
    }

    truncateName(name) {
        return name.length > 35 ? name.substring(0, 32) + '...' : name;
    }

    updateTimestamp() {
        const lastUpdate = document.getElementById('lastUpdate');
        if (lastUpdate) {
            const now = new Date();
            lastUpdate.textContent = now.toLocaleString('fr-FR', {
                day: '2-digit',
                month: '2-digit',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit'
            });
        }
    }

    showLoading() {
        const tbody = document.getElementById('detailedTableBody');
        if (tbody) {
            tbody.innerHTML = safeHTML`
                <tr>
                    <td colspan="6" class="px-6 py-8 text-center text-slate-400">
                        <i class="fas fa-spinner fa-spin mr-2"></i>Chargement des données...
                    </td>
                </tr>
            `;
        }
    }

    showError(message) {
        this.showNotification(message, 'error');
    }

    showNotification(message, type = 'info') {
        // Supprimer les notifications existantes
        const existing = document.querySelectorAll('.dashboard-notification');
        existing.forEach(el => el.remove());

        const notification = document.createElement('div');
        const colors = {
            'success': 'bg-green-500/90',
            'error': 'bg-red-500/90',
            'warning': 'bg-yellow-500/90',
            'info': 'bg-blue-500/90'
        };

        notification.className = `dashboard-notification fixed top-4 right-4 p-4 rounded-lg shadow-xl z-50 ${colors[type]} text-white transform transition-all duration-300 max-w-md`;
        notification.innerHTML = safeHTML`
            <div class="flex items-start">
                <div class="flex-shrink-0">
                    ${type === 'success' ? '<i class="fas fa-check-circle"></i>' : ''}
                    ${type === 'error' ? '<i class="fas fa-exclamation-circle"></i>' : ''}
                    ${type === 'warning' ? '<i class="fas fa-exclamation-triangle"></i>' : ''}
                    ${type === 'info' ? '<i class="fas fa-info-circle"></i>' : ''}
                </div>
                <div class="ml-3">
                    <p class="text-sm font-medium">${message}</p>
                </div>
            </div>
        `;

        document.body.appendChild(notification);

        setTimeout(() => {
            notification.style.transform = 'translateX(400px)';
            setTimeout(() => notification.remove(), 3000);
        }, 3000);
    }
}

// Initialisation automatique
document.addEventListener('DOMContentLoaded', () => {
    window.franceDashboard = new FranceIndicatorsDashboard();
    console.log('✅ Dashboard France chargé');
});
