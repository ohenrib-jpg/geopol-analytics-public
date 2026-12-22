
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
 * Visualisation comparative avancée avec multiples graphiques
 */
class ComparativeVisualization {
    constructor(containerId, options = {}) {
        this.container = document.getElementById(containerId);
        this.dataService = options.dataService || window.geopoliticalDataService;

        // Configuration
        this.chartTypes = options.chartTypes || ['bar', 'line', 'radar', 'map'];
        this.defaultChartType = options.defaultChartType || 'bar';
        this.normalizeData = options.normalizeData || true;

        // État
        this.currentChartType = this.defaultChartType;
        this.currentData = null;
        this.charts = {};

        this.init();
    }

    init() {
        this.render();
        this.setupEventListeners();
    }

    render() {
        this.container.innerHTML = safeHTML`
            <div class="comparative-visualization">
                <div class="viz-header">
                    <h3>Analyse Comparative</h3>

                    <div class="viz-controls">
                        <div class="chart-type-selector">
                            ${this.chartTypes.map(type => `
                                <button class="chart-type-btn ${type === this.currentChartType ? 'active' : ''}"
                                        data-type="${type}">
                                    ${this._getChartTypeIcon(type)} ${this._getChartTypeLabel(type)}
                                </button>
                            `).join('')}
                        </div>

                        <div class="viz-options">
                            <label>
                                <input type="checkbox" class="normalize-data" ${this.normalizeData ? 'checked' : ''}>
                                Normaliser les données
                            </label>

                            <select class="time-range">
                                <option value="latest">Dernière année</option>
                                <option value="5">5 dernières années</option>
                                <option value="10">10 dernières années</option>
                                <option value="all">Toutes les données</option>
                            </select>
                        </div>
                    </div>
                </div>

                <div class="viz-body">
                    <!-- Canvas principal -->
                    <div class="main-chart-container">
                        <canvas id="main-chart"></canvas>
                    </div>

                    <!-- Miniatures des autres visualisations -->
                    <div class="mini-charts">
                        ${this.chartTypes.filter(type => type !== this.currentChartType).map(type => `
                            <div class="mini-chart" data-type="${type}">
                                <canvas class="mini-chart-canvas"></canvas>
                                <div class="mini-chart-label">${this._getChartTypeLabel(type)}</div>
                            </div>
                        `).join('')}
                    </div>

                    <!-- Légende et données -->
                    <div class="viz-legend">
                        <div class="legend-content" id="legend-content"></div>
                        <div class="data-table" id="data-table"></div>
                    </div>
                </div>

                <div class="viz-footer">
                    <button class="btn-export">Exporter</button>
                    <button class="btn-insights">Générer des insights</button>
                    <div class="viz-stats" id="viz-stats"></div>
                </div>
            </div>
        `;

        this.chartCanvas = document.getElementById('main-chart');
        this.chartCtx = this.chartCanvas.getContext('2d');
    }

    async updateData(indicatorId, countryCodes, options = {}) {
        try {
            this.container.classList.add('loading');

            const data = await this.dataService.compareIndicator(
                indicatorId,
                countryCodes,
                options
            );

            if (data.success) {
                this.currentData = data;
                this.renderChart();
                this.renderLegend();
                this.renderDataTable();
                this.renderStats();
            }
        } catch (error) {
            console.error('Failed to update visualization:', error);
            this.showError('Erreur lors du chargement des données');
        } finally {
            this.container.classList.remove('loading');
        }
    }

    renderChart() {
        // Détruire le chart précédent
        if (this.charts[this.currentChartType]) {
            this.charts[this.currentChartType].destroy();
        }

        const chartData = this._prepareChartData();

        this.charts[this.currentChartType] = new Chart(this.chartCtx, {
            type: this.currentChartType,
            data: chartData,
            options: this._getChartOptions()
        });
    }

    _prepareChartData() {
        const data = this.currentData;
        const countries = Object.keys(data.data || {});

        if (this.currentChartType === 'bar') {
            return this._prepareBarChartData();
        } else if (this.currentChartType === 'line') {
            return this._prepareLineChartData();
        } else if (this.currentChartType === 'radar') {
            return this._prepareRadarChartData();
        }

        return { datasets: [], labels: [] };
    }

    _prepareBarChartData() {
        const data = this.currentData;
        const countries = Object.keys(data.data || {});

        // Prendre la dernière valeur pour chaque pays
        const values = countries.map(countryCode => {
            const countryData = data.data[countryCode];
            if (!countryData.data || countryData.data.length === 0) return 0;

            const latest = countryData.data.reduce((latest, current) =>
                current.year > latest.year ? current : latest
            );
            return latest.value;
        });

        // Utiliser les données normalisées si disponibles
        const useNormalized = this.normalizeData && data.normalized;
        const datasetData = useNormalized ?
            countries.map(code => {
                const normData = data.normalized[code];
                if (!normData.normalizedData || normData.normalizedData.length === 0) return 0;
                const latest = normData.normalizedData.reduce((latest, current) =>
                    current.year > latest.year ? current : latest
                );
                return latest.normalizedValue;
            }) : values;

        return {
            labels: countries.map(code => data.data[code].name || code),
            datasets: [{
                label: this.currentData.indicator_id,
                data: datasetData,
                backgroundColor: this._generateColors(countries.length),
                borderColor: this._generateColors(countries.length, 0.8),
                borderWidth: 1
            }]
        };
    }

    _prepareLineChartData() {
        const data = this.currentData;
        const countries = Object.keys(data.data || {});

        // Regrouper par année
        const allYears = new Set();
        countries.forEach(code => {
            const countryData = data.data[code];
            if (countryData.data) {
                countryData.data.forEach(point => allYears.add(point.year));
            }
        });

        const sortedYears = Array.from(allYears).sort((a, b) => a - b);

        const datasets = countries.map((code, index) => {
            const countryData = data.data[code];
            const valuesByYear = {};

            if (countryData.data) {
                countryData.data.forEach(point => {
                    valuesByYear[point.year] = point.value;
                });
            }

            return {
                label: countryData.name || code,
                data: sortedYears.map(year => valuesByYear[year] || null),
                borderColor: this._generateColor(index, countries.length),
                backgroundColor: this._generateColor(index, countries.length, 0.1),
                tension: 0.3,
                fill: false
            };
        });

        return {
            labels: sortedYears,
            datasets
        };
    }

    _prepareRadarChartData() {
        // Implémentation simplifiée du radar chart
        const data = this.currentData;
        const countries = Object.keys(data.data || {});

        if (countries.length === 0) {
            return { datasets: [], labels: [] };
        }

        // Pour un radar chart, nous avons besoin de plusieurs indicateurs
        // Pour l'instant, utilisons les dernières valeurs comme dataset simple
        const datasets = countries.map((code, index) => {
            const countryData = data.data[code];
            const latest = countryData.data && countryData.data.length > 0 ?
                countryData.data.reduce((latest, current) =>
                    current.year > latest.year ? current : latest
                ) : { value: 0 };

            return {
                label: countryData.name || code,
                data: [latest.value],
                borderColor: this._generateColor(index, countries.length),
                backgroundColor: this._generateColor(index, countries.length, 0.1),
                borderWidth: 2
            };
        });

        return {
            labels: ['Valeur'],
            datasets
        };
    }

    _generateColors(count, alpha = 1) {
        const colors = [];
        for (let i = 0; i < count; i++) {
            const hue = (i * 360 / count) % 360;
            colors.push(`hsla(${hue}, 70%, 60%, ${alpha})`);
        }
        return colors;
    }

    _generateColor(index, total, alpha = 1) {
        const hue = (index * 360 / total) % 360;
        return `hsla(${hue}, 70%, 60%, ${alpha})`;
    }

    _getChartOptions() {
        const baseOptions = {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    callbacks: {
                        label: (context) => {
                            const value = context.parsed.y;
                            const label = context.dataset.label || '';
                            return `${label}: ${value.toLocaleString('fr-FR')}`;
                        }
                    }
                }
            }
        };

        if (this.currentChartType === 'bar') {
            return {
                ...baseOptions,
                scales: {
                    y: {
                        beginAtZero: true,
                        ticks: {
                            callback: (value) => value.toLocaleString('fr-FR')
                        }
                    }
                }
            };
        }

        return baseOptions;
    }

    renderLegend() {
        const legendContainer = document.getElementById('legend-content');
        if (!legendContainer || !this.currentData) return;

        const data = this.currentData.data || {};
        const countries = Object.keys(data);

        legendContainer.innerHTML = safeHTML`
            <div class="legend-title">Légende</div>
            <div class="legend-items">
                ${countries.map((code, index) => {
                    const country = data[code];
                    const color = this._generateColor(index, countries.length);
                    return `
                        <div class="legend-item">
                            <span class="legend-color" style="background-color: ${color}"></span>
                            <span class="legend-label">${country.name || code}</span>
                            ${country.data && country.data.length > 0 ? `
                                <span class="legend-value">
                                    ${this._getLatestValue(country.data).toLocaleString('fr-FR')}
                                </span>
                            ` : ''}
                        </div>
                    `;
                }).join('')}
            </div>
        `;
    }

    _getLatestValue(dataArray) {
        if (!dataArray || dataArray.length === 0) return 0;
        const latest = dataArray.reduce((latest, current) =>
            current.year > latest.year ? current : latest
        );
        return latest.value;
    }

    renderDataTable() {
        const tableContainer = document.getElementById('data-table');
        if (!tableContainer || !this.currentData) return;

        const data = this.currentData.data || {};
        const countries = Object.keys(data);

        tableContainer.innerHTML = safeHTML`
            <table class="data-table">
                <thead>
                    <tr>
                        <th>Pays</th>
                        <th>Valeur</th>
                        <th>Année</th>
                        <th>Source</th>
                        <th>Tendance</th>
                    </tr>
                </thead>
                <tbody>
                    ${countries.map(code => {
                        const country = data[code];
                        const latest = country.data && country.data.length > 0 ?
                            this._getLatestPoint(country.data) : null;

                        return `
                            <tr>
                                <td>${country.name || code}</td>
                                <td>${latest ? latest.value.toLocaleString('fr-FR') : 'N/A'}</td>
                                <td>${latest ? latest.year : 'N/A'}</td>
                                <td>${this.currentData.indicator_id}</td>
                                <td>${this._calculateTrend(country.data)}</td>
                            </tr>
                        `;
                    }).join('')}
                </tbody>
            </table>
        `;
    }

    _getLatestPoint(dataArray) {
        if (!dataArray || dataArray.length === 0) return null;
        return dataArray.reduce((latest, current) =>
            current.year > latest.year ? current : latest
        );
    }

    _calculateTrend(dataArray) {
        if (!dataArray || dataArray.length < 2) return 'stable';

        const sorted = [...dataArray].sort((a, b) => a.year - b.year);
        const recent = sorted.slice(-5); // 5 dernières années

        if (recent.length < 2) return 'stable';

        const first = recent[0].value;
        const last = recent[recent.length - 1].value;
        const change = ((last - first) / first) * 100;

        if (change > 5) return '↑ hausse';
        if (change < -5) return '↓ baisse';
        return '→ stable';
    }

    renderStats() {
        const statsContainer = document.getElementById('viz-stats');
        if (!statsContainer || !this.currentData) return;

        const data = this.currentData.data || {};
        const countries = Object.keys(data);

        if (countries.length === 0) {
            statsContainer.textContent = 'Aucune donnée disponible';
            return;
        }

        // Calculer des statistiques basiques
        const allValues = countries.flatMap(code =>
            (data[code].data || []).map(d => d.value)
        ).filter(v => v != null);

        if (allValues.length === 0) {
            statsContainer.textContent = 'Valeurs non disponibles';
            return;
        }

        const sum = allValues.reduce((a, b) => a + b, 0);
        const avg = sum / allValues.length;
        const max = Math.max(...allValues);
        const min = Math.min(...allValues);
        const range = max - min;

        statsContainer.innerHTML = safeHTML`
            <div class="stats-grid">
                <div class="stat-item">
                    <div class="stat-label">Moyenne</div>
                    <div class="stat-value">${avg.toLocaleString('fr-FR', { maximumFractionDigits: 2 })}</div>
                </div>
                <div class="stat-item">
                    <div class="stat-label">Écart</div>
                    <div class="stat-value">${range.toLocaleString('fr-FR', { maximumFractionDigits: 2 })}</div>
                </div>
                <div class="stat-item">
                    <div class="stat-label">Variation</div>
                    <div class="stat-value">${((range / avg) * 100).toFixed(1)}%</div>
                </div>
            </div>
        `;
    }

    _getChartTypeIcon(type) {
        const icons = {
            'bar': '📊',
            'line': '📈',
            'radar': '🔄',
            'map': '🗺️'
        };
        return icons[type] || '📊';
    }

    _getChartTypeLabel(type) {
        const labels = {
            'bar': 'Barres',
            'line': 'Lignes',
            'radar': 'Radar',
            'map': 'Carte'
        };
        return labels[type] || type;
    }

    setupEventListeners() {
        // Changement de type de graphique
        this.container.addEventListener('click', (e) => {
            if (e.target.closest('.chart-type-btn')) {
                const button = e.target.closest('.chart-type-btn');
                const type = button.dataset.type;
                this.setChartType(type);
            }
        });

        // Miniatures
        this.container.addEventListener('click', (e) => {
            if (e.target.closest('.mini-chart')) {
                const type = e.target.closest('.mini-chart').dataset.type;
                this.setChartType(type);
            }
        });

        // Options
        this.container.querySelector('.normalize-data').addEventListener('change', (e) => {
            this.normalizeData = e.target.checked;
            if (this.currentData) {
                this.renderChart();
                this.renderLegend();
            }
        });

        this.container.querySelector('.time-range').addEventListener('change', (e) => {
            // Implémenter le filtrage par période
            console.log('Time range changed:', e.target.value);
        });

        // Boutons
        this.container.querySelector('.btn-export').addEventListener('click', () => this.export());
        this.container.querySelector('.btn-insights').addEventListener('click', () => this.generateInsights());
    }

    setChartType(type) {
        if (!this.chartTypes.includes(type)) return;

        this.currentChartType = type;

        // Mettre à jour les boutons actifs
        this.container.querySelectorAll('.chart-type-btn').forEach(btn => {
            btn.classList.toggle('active', btn.dataset.type === type);
        });

        // Re-rendre le graphique
        if (this.currentData) {
            this.renderChart();
        }
    }

    export() {
        // Exporter les données et le graphique
        const dataStr = JSON.stringify(this.currentData, null, 2);
        const dataUri = 'data:application/json;charset=utf-8,' + encodeURIComponent(dataStr);

        const link = document.createElement('a');
        link.setAttribute('href', dataUri);
        link.setAttribute('download', `comparison_${this.currentData?.indicator_id || 'data'}.json`);
        link.click();
    }

    generateInsights() {
        // Générer des insights automatisés
        if (!this.currentData) return;

        const insights = this._analyzeData();
        this.showInsightsModal(insights);
    }

    _analyzeData() {
        const data = this.currentData.data || {};
        const countries = Object.keys(data);

        if (countries.length < 2) {
            return ['Données insuffisantes pour l\'analyse comparative'];
        }

        const insights = [];

        // Trouver le pays avec la valeur la plus élevée
        const countryValues = countries.map(code => {
            const countryData = data[code];
            const latest = countryData.data && countryData.data.length > 0 ?
                this._getLatestValue(countryData.data) : 0;
            return { code, value: latest, name: countryData.name || code };
        }).sort((a, b) => b.value - a.value);

        if (countryValues[0].value > 0) {
            // Utiliser du texte brut (pas de HTML) car les insights sont echappes
            insights.push(`${countryValues[0].name} a la valeur la plus elevee (${countryValues[0].value.toLocaleString('fr-FR')})`);

            // Calculer l'ecart avec le second
            if (countryValues.length > 1 && countryValues[1].value > 0) {
                const gap = ((countryValues[0].value - countryValues[1].value) / countryValues[1].value) * 100;
                insights.push(`Ecart de ${gap.toFixed(1)}% avec ${countryValues[1].name}`);
            }
        }

        // Analyser la distribution
        const values = countryValues.map(c => c.value).filter(v => v > 0);
        if (values.length >= 3) {
            const avg = values.reduce((a, b) => a + b, 0) / values.length;
            const variance = values.reduce((sum, val) => sum + Math.pow(val - avg, 2), 0) / values.length;
            const cv = (Math.sqrt(variance) / avg) * 100;

            if (cv > 50) {
                insights.push('Forte dispersion des valeurs entre les pays');
            } else if (cv < 20) {
                insights.push('Valeurs relativement homogènes entre les pays');
            }
        }

        return insights;
    }

    showInsightsModal(insights) {
        const modal = document.createElement('div');
        modal.className = 'insights-modal';

        // Construire les items de maniere securisee
        const insightItems = insights.map(insight => {
            const safeInsight = escapeHtml(String(insight));
            return `<li>${safeInsight}</li>`;
        }).join('');

        modal.innerHTML = `
            <div class="modal-content">
                <div class="modal-header">
                    <h4>Insights Analytiques</h4>
                    <button class="modal-close">&times;</button>
                </div>
                <div class="modal-body">
                    <ul class="insights-list">
                        ${insightItems}
                    </ul>
                </div>
            </div>
        `;

        modal.querySelector('.modal-close').addEventListener('click', () => {
            document.body.removeChild(modal);
        });

        document.body.appendChild(modal);
    }

    showError(message) {
        const errorDiv = document.createElement('div');
        errorDiv.className = 'viz-error';
        errorDiv.textContent = message;

        this.container.appendChild(errorDiv);
        setTimeout(() => errorDiv.remove(), 5000);
    }
}

// Export pour modules ES6
if (typeof module !== 'undefined') {
    module.exports = ComparativeVisualization;
}

// Export global pour navigateur
if (typeof window !== 'undefined') {
    window.ComparativeVisualization = ComparativeVisualization;
}