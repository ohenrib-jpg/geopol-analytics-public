/**
 * Gestionnaire d'alertes commerciales (Phase 3.1)
 * Surveillance des balances commerciales et détections avancées
 */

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

class TradeAlertManager {
    constructor() {
        this.alerts = [];
        this.computed = true;     // false : le serveur ne calcule rien (détecteur non branché) — jamais présenté comme « tout est normal »
        this.notice = '';
        this.coverage = null;     // séries COMTRADE mesurées, non calibrées, en retard, absentes (A06)
        this.computedAt = null;
        this.filters = {
            severity: null,
            type: null,
            country: null
        };
        this.charts = {};
        this.init();
    }

    async init() {
        console.log('[Trade Alerts] Initialisation...');
        this.setupEventListeners();
        await this.loadAlerts();
        this.renderAlerts();
        this.updateStats();
        // Désactiver les graphiques par défaut pour l'instant
        // this.renderCharts();
    }

    setupEventListeners() {
        // Filtre par sévérité
        document.getElementById('severity-filter')?.addEventListener('change', (e) => {
            this.filters.severity = e.target.value || null;
            this.renderAlerts();
            this.updateStats();
        });

        // Filtre par type
        document.getElementById('type-filter')?.addEventListener('change', (e) => {
            this.filters.type = e.target.value || null;
            this.renderAlerts();
            this.updateStats();
        });

        // Recherche par pays
        document.getElementById('country-search')?.addEventListener('input', (e) => {
            this.filters.country = e.target.value || null;
            this.renderAlerts();
            this.updateStats();
        });

        // Bouton actualiser
        document.getElementById('refresh-btn')?.addEventListener('click', async () => {
            await this.loadAlerts();
            this.renderAlerts();
            this.updateStats();
        });
    }

    async loadAlerts() {
        try {
            console.log('[Trade Alerts] Chargement des alertes...');
            const response = await fetch('/api/trade/alerts?detect_advanced=true');
            const data = await response.json();

            if (data.success) {
                this.alerts = data.alerts || [];
                this.computed = data.computed !== false;
                this.notice = data.message || '';
                this.coverage = data.coverage || null;
                this.computedAt = data.computed_at || null;
                console.log(`[Trade Alerts] ${this.alerts.length} alertes chargées`);
            } else {
                console.error('[Trade Alerts] Erreur:', data.error);
                this.showError('Erreur lors du chargement des alertes: ' + data.error);
            }
        } catch (error) {
            console.error('[Trade Alerts] Erreur chargement:', error);
            this.showError('Impossible de charger les alertes commerciales');
        }
    }

    filterAlerts() {
        return this.alerts.filter(alert => {
            // Filtre par sévérité
            if (this.filters.severity && alert.severity !== this.filters.severity) {
                return false;
            }

            // Filtre par type
            if (this.filters.type && alert.type !== this.filters.type) {
                return false;
            }

            // Filtre par pays (recherche)
            if (this.filters.country) {
                const search = this.filters.country.toLowerCase();
                const matchCountryName = alert.country_name?.toLowerCase().includes(search);
                const matchCountryCode = alert.country_code?.toLowerCase().includes(search);
                if (!matchCountryName && !matchCountryCode) {
                    return false;
                }
            }

            return true;
        });
    }

    renderAlerts() {
        const container = document.getElementById('alerts-container');
        if (!container) return;

        const filtered = this.filterAlerts();

        if (!this.computed) {
            container.innerHTML = safeHTML`
                <div class="empty-state">
                    <i class="fas fa-exclamation-triangle text-yellow-500 text-5xl mb-4"></i>
                    <p class="text-lg">Détection des alertes commerciales non disponible</p>
                    <p class="text-sm text-gray-500 mt-2">${this.notice || 'Le détecteur COMTRADE n\'est pas encore en service'} — ce n\'est pas la preuve que les balances commerciales sont normales.</p>
                </div>
            `;
            return;
        }

        if (filtered.length === 0) {
            // Aucune alerte sur les séries MESURÉES : jamais « tout est normal » pour les séries absentes
            container.innerHTML = this.coverageNotice() + safeHTML`
                <div class="empty-state">
                    <i class="fas fa-check-circle text-green-500 text-5xl mb-4"></i>
                    <p class="text-lg">Aucune variation au-delà des seuils calibrés</p>
                    <p class="text-sm text-gray-500 mt-2">Sur les séries mesurées seulement : une série absente n'est pas une série normale.</p>
                </div>
            `;
            return;
        }

        // Les lignes sont échappées une à une (safeHTML) ; le cadre du tableau ne les ré-échappe pas
        const rows = filtered.map(alert => this.createAlertRow(alert)).join('');
        container.innerHTML = this.coverageNotice() + `
            <table>
                <thead>
                    <tr>
                        <th>Sévérité</th>
                        <th>Type</th>
                        <th>Pays</th>
                        <th>Indicateur</th>
                        <th>Valeur</th>
                        <th>Variation</th>
                        <th>Message</th>
                        <th>Date</th>
                    </tr>
                </thead>
                <tbody>${rows}</tbody>
            </table>
        `;
    }

    coverageNotice() {
        const c = this.coverage;
        if (!c) return '';
        const parts = [`${c.series_measured}/${c.series_requested} séries mesurées`];
        if (c.series_uncalibrated) parts.push(`${c.series_uncalibrated} sans historique suffisant (seuil non calibré)`);
        if (c.series_stale) parts.push(`${c.series_stale} en retard`);
        if (c.series_missing) parts.push(`${c.series_missing} absentes`);
        const when = this.computedAt ? ` — calcul du ${this.formatDate(this.computedAt)}` : '';
        return safeHTML`<p class="text-xs text-gray-500" style="margin:0 0 6px">COMTRADE, valeurs annuelles : ${parts.join(' ; ')}${when}. Seuils calibrés sur l'historique propre de chaque série (écarts-types).</p>`;
    }

    createAlertRow(alert) {
        const severity = String(alert.severity || '');
        return safeHTML`
            <tr>
                <td>
                    <span class="severity-badge ${severity.toLowerCase()}">
                        ${severity}
                    </span>
                </td>
                <td>${this.formatAlertType(alert.type)}</td>
                <td>
                    <strong>${alert.country_name || alert.country_code}</strong>
                    <br>
                    <span class="text-xs text-gray-500">${alert.country_code}</span>
                </td>
                <td>${alert.indicator || '-'}</td>
                <td>${this.formatValue(alert.current_value)}</td>
                <td>` + this.formatVariation(alert.variation_percent, alert.direction) + safeHTML`</td>
                <td class="text-sm">${alert.message || '-'}</td>
                <td class="text-sm text-gray-500">${this.formatDate(alert.timestamp)}</td>
            </tr>
        `;
    }

    updateStats() {
        if (!this.computed) {
            // Pas de compteurs à zéro quand rien n'est calculé
            for (const id of ['total-alerts', 'critical-alerts', 'high-alerts', 'medium-alerts']) {
                const el = document.getElementById(id);
                if (el) el.textContent = '—';
            }
            return;
        }
        const filtered = this.filterAlerts();

        document.getElementById('total-alerts').textContent = filtered.length;
        document.getElementById('critical-alerts').textContent =
            filtered.filter(a => a.severity === 'CRITICAL').length;
        document.getElementById('high-alerts').textContent =
            filtered.filter(a => a.severity === 'HIGH').length;
        document.getElementById('medium-alerts').textContent =
            filtered.filter(a => a.severity === 'MEDIUM').length;
    }

    formatAlertType(type) {
        const types = {
            'ANOMALIE_PIB': 'Impact PIB',
            'RUPTURE_TENDANCE': 'Rupture Tendance',
            'DEPENDANCE_CRITIQUE': 'Dépendance > 80%',
            'DEPENDANCE_STRATEGIQUE': 'Dépendance > 70%',
            'BALANCE_VARIATION': 'Variation Balance',
            'DEFICIT_CRITIQUE': 'Déficit Critique',
            'CHUTE_EXPORTS': 'Chute exportations',
            'HAUSSE_EXPORTS': 'Hausse exportations',
            'HAUSSE_IMPORTS': 'Hausse importations',
            'CHUTE_IMPORTS': 'Chute importations'
        };
        return types[type] || type;
    }

    formatValue(value) {
        if (value === null || value === undefined) return '-';

        // Si c'est un pourcentage (dépendance)
        if (Math.abs(value) < 100 && value !== Math.floor(value)) {
            return value.toFixed(2) + '%';
        }

        // Si c'est une valeur monétaire
        return new Intl.NumberFormat('fr-FR', {
            style: 'currency',
            currency: 'USD',
            notation: 'compact',
            maximumFractionDigits: 1
        }).format(value);
    }

    formatVariation(variation, direction) {
        if (variation === null || variation === undefined || !isFinite(variation)) return '-';

        const sign = variation >= 0 ? '+' : '';
        const color = variation >= 0 ? 'text-green-600' : 'text-red-600';
        const arrow = variation >= 0 ? '↑' : '↓';

        return `
            <span class="${color}">
                ${arrow} ${sign}${variation.toFixed(2)}%
            </span>
        `;
    }

    formatDate(timestamp) {
        if (!timestamp) return '-';

        try {
            const date = new Date(timestamp);
            return new Intl.DateTimeFormat('fr-FR', {
                day: '2-digit',
                month: '2-digit',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit'
            }).format(date);
        } catch (error) {
            return timestamp;
        }
    }

    showError(message) {
        const container = document.getElementById('alerts-container');
        if (container) {
            container.innerHTML = safeHTML`
                <div class="empty-state">
                    <i class="fas fa-exclamation-triangle text-red-500 text-5xl mb-4"></i>
                    <p class="text-lg text-red-600">${message}</p>
                    <button onclick="window.tradeAlertManager.loadAlerts()" class="mt-4 bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700">
                        Réessayer
                    </button>
                </div>
            `;
        }
    }

    renderCharts() {
        // Graphique par type
        this.renderAlertsByTypeChart();
        // Graphique par pays
        this.renderAlertsByCountryChart();
    }

    renderAlertsByTypeChart() {
        const canvas = document.getElementById('alerts-by-type-chart');
        if (!canvas) return;

        const typeCount = {};
        this.alerts.forEach(alert => {
            const type = this.formatAlertType(alert.type);
            typeCount[type] = (typeCount[type] || 0) + 1;
        });

        const ctx = canvas.getContext('2d');

        if (this.charts.byType) {
            this.charts.byType.destroy();
        }

        this.charts.byType = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: Object.keys(typeCount),
                datasets: [{
                    label: 'Nombre d\'alertes',
                    data: Object.values(typeCount),
                    backgroundColor: [
                        '#dc2626', '#f59e0b', '#3b82f6', '#10b981',
                        '#8b5cf6', '#ec4899', '#6366f1', '#14b8a6'
                    ]
                }]
            },
            options: {
                responsive: true,
                plugins: {
                    legend: {
                        display: false
                    }
                }
            }
        });
    }

    renderAlertsByCountryChart() {
        const canvas = document.getElementById('alerts-by-country-chart');
        if (!canvas) return;

        const countryCount = {};
        this.alerts.forEach(alert => {
            const country = alert.country_name || alert.country_code;
            countryCount[country] = (countryCount[country] || 0) + 1;
        });

        // Prendre top 10
        const sortedCountries = Object.entries(countryCount)
            .sort((a, b) => b[1] - a[1])
            .slice(0, 10);

        const ctx = canvas.getContext('2d');

        if (this.charts.byCountry) {
            this.charts.byCountry.destroy();
        }

        this.charts.byCountry = new Chart(ctx, {
            type: 'doughnut',
            data: {
                labels: sortedCountries.map(([country]) => country),
                datasets: [{
                    data: sortedCountries.map(([, count]) => count),
                    backgroundColor: [
                        '#dc2626', '#f59e0b', '#3b82f6', '#10b981',
                        '#8b5cf6', '#ec4899', '#6366f1', '#14b8a6',
                        '#f97316', '#06b6d4'
                    ]
                }]
            },
            options: {
                responsive: true,
                plugins: {
                    legend: {
                        position: 'right'
                    }
                }
            }
        });
    }
}

// Initialisation au chargement de la page
document.addEventListener('DOMContentLoaded', () => {
    console.log('[Trade Alerts] DOM chargé, initialisation du gestionnaire...');
    window.tradeAlertManager = new TradeAlertManager();
});
