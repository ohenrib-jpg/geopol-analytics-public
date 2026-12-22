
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
 * Profil Stratégique de Pays - Analyse géopolitique approfondie
 * Combine les données démographiques, économiques et sociales
 * pour fournir une évaluation stratégique complète
 */

class CountryProfile {
    constructor(containerId, options = {}) {
        this.container = document.getElementById(containerId);
        this.dataService = options.dataService || window.geopoliticalDataService;
        this.countryCode = options.countryCode || null;
        this.theme = options.theme || 'light';

        // Configuration
        this.showStrengths = options.showStrengths !== false;
        this.showWeaknesses = options.showWeaknesses !== false;
        this.showTrends = options.showTrends !== false;
        this.showComparisons = options.showComparisons !== false;

        // État
        this.profileData = null;
        this.comparisonData = null;
        this.indicators = [];

        // Scores stratégiques
        this.strategicScores = {
            economicPower: 0,
            demographicStrength: 0,
            socialStability: 0,
            humanCapital: 0,
            geopoliticalWeight: 0
        };

        this.init();
    }

    async init() {
        if (!this.container) {
            console.error(`Container #${this.containerId} non trouvé`);
            return;
        }

        if (this.countryCode) {
            await this.loadProfile(this.countryCode);
        }
    }

    async loadProfile(countryCode) {
        this.countryCode = countryCode;
        this.showLoading();

        try {
            // Charger les données du pays
            const [countryData, indicators, comparisons] = await Promise.all([
                this.dataService.fetchCountryData(countryCode),
                this.dataService.fetchIndicators(),
                this.loadComparisonData(countryCode)
            ]);

            if (!countryData.success || !indicators.success) {
                throw new Error('Données insuffisantes');
            }

            // Construire le profil
            this.profileData = countryData.data;
            this.indicators = indicators.indicators;
            this.comparisonData = comparisons;

            // Analyser les données
            this.analyzeData();
            this.calculateStrategicScores();

            // Rendre l'interface
            this.render();

            this.hideLoading();

        } catch (error) {
            console.error(`Erreur chargement profil ${countryCode}:`, error);
            this.showError('Erreur chargement profil', error);
        }
    }

    async loadComparisonData(countryCode) {
        // Charger des données de comparaison avec des pays de référence
        const referenceCountries = ['FR', 'DE', 'ES', 'IT', 'UK', 'US'];

        try {
            const comparisons = {};
            const indicatorIds = ['demo_pjan', 'NY.GDP.MKTP.CD', 'ICP'];

            for (const indicatorId of indicatorIds) {
                const data = await this.dataService.compareIndicator(
                    indicatorId,
                    [countryCode, ...referenceCountries].filter(c => c !== countryCode),
                    { normalize: true }
                );

                if (data.success) {
                    comparisons[indicatorId] = data;
                }
            }

            return comparisons;

        } catch (error) {
            console.warn('Erreur chargement comparaisons:', error);
            return {};
        }
    }

    analyzeData() {
        if (!this.profileData) return;

        // Organiser les indicateurs par catégorie stratégique
        this.organizedData = {
            economicPower: [],
            demographicStrength: [],
            socialStability: [],
            humanCapital: [],
            infrastructure: [],
            environment: []
        };

        // Analyser chaque catégorie
        Object.entries(this.profileData).forEach(([category, indicators]) => {
            indicators.forEach(indicator => {
                const unified = new UnifiedIndicator(indicator);
                const strategicCat = this.mapToStrategicCategory(unified);

                if (strategicCat && this.organizedData[strategicCat]) {
                    this.organizedData[strategicCat].push(unified);
                }
            });
        });

        // Identifier forces et faiblesses
        this.identifyStrengthsAndWeaknesses();
        this.analyzeTrends();
    }

    mapToStrategicCategory(indicator) {
        // Mapping des indicateurs vers des catégories stratégiques
        const categoryMap = {
            'population': 'demographicStrength',
            'economy': 'economicPower',
            'social': 'socialStability',
            'health': 'humanCapital',
            'education': 'humanCapital'
        };

        // Override par indicateur spécifique
        const indicatorMap = {
            'NY.GDP.MKTP.CD': 'economicPower',
            'demo_pjan': 'demographicStrength',
            'ICP': 'economicPower',
            'une_rt_a': 'socialStability'
        };

        return indicatorMap[indicator.id] ||
               categoryMap[indicator.originalCategory] ||
               'other';
    }

    identifyStrengthsAndWeaknesses() {
        this.strengths = [];
        this.weaknesses = [];

        if (!this.organizedData) return;

        Object.entries(this.organizedData).forEach(([category, indicators]) => {
            if (indicators.length === 0) return;

            // Calculer un score moyen pour la catégorie
            const avgScore = indicators.reduce((sum, ind) =>
                sum + (ind.geopoliticalWeight * (ind.value || 0)), 0
            ) / indicators.length;

            // Normaliser le score (0-100)
            const normalizedScore = this.normalizeScore(avgScore, category);

            // Classifier comme force ou faiblesse
            const item = {
                category,
                score: normalizedScore,
                indicators: indicators.length,
                latestYear: Math.max(...indicators.map(ind => ind.year))
            };

            if (normalizedScore >= 70) {
                this.strengths.push(item);
            } else if (normalizedScore <= 40) {
                this.weaknesses.push(item);
            }
        });

        // Trier par score
        this.strengths.sort((a, b) => b.score - a.score);
        this.weaknesses.sort((a, b) => a.score - b.score);
    }

    normalizeScore(score, category) {
        // Normalisation basique (à améliorer avec des benchmarks)
        const categoryMax = {
            economicPower: 1e12,
            demographicStrength: 1e8,
            socialStability: 100,
            humanCapital: 100
        };

        const max = categoryMax[category] || 1000;
        return Math.min(100, (score / max) * 100);
    }

    analyzeTrends() {
        this.trends = [];

        if (!this.profileData) return;

        // Analyser les tendances par catégorie
        Object.entries(this.profileData).forEach(([category, indicators]) => {
            if (indicators.length < 2) return;

            // Regrouper par année
            const byYear = {};
            indicators.forEach(ind => {
                if (!byYear[ind.year]) byYear[ind.year] = [];
                byYear[ind.year].push(ind.value);
            });

            // Calculer la tendance moyenne
            const years = Object.keys(byYear).map(Number).sort((a, b) => a - b);
            if (years.length < 2) return;

            const firstAvg = byYear[years[0]].reduce((a, b) => a + b, 0) / byYear[years[0]].length;
            const lastAvg = byYear[years[years.length - 1]].reduce((a, b) => a + b, 0) / byYear[years[years.length - 1]].length;

            const change = ((lastAvg - firstAvg) / firstAvg) * 100;

            this.trends.push({
                category,
                change: parseFloat(change.toFixed(1)),
                direction: change > 0 ? 'up' : change < 0 ? 'down' : 'stable',
                period: `${years[0]}-${years[years.length - 1]}`
            });
        });
    }

    calculateStrategicScores() {
        // Calculer les scores stratégiques basés sur les données analysées
        if (!this.organizedData) return;

        Object.keys(this.strategicScores).forEach(category => {
            const indicators = this.organizedData[category] || [];
            if (indicators.length === 0) {
                this.strategicScores[category] = 50; // Valeur par défaut
                return;
            }

            const weightedSum = indicators.reduce((sum, ind) =>
                sum + (ind.geopoliticalWeight * (ind.normalizedValue || ind.value || 0)), 0
            );

            const totalWeight = indicators.reduce((sum, ind) => sum + ind.geopoliticalWeight, 0);

            this.strategicScores[category] = totalWeight > 0 ?
                (weightedSum / totalWeight) : 50;
        });

        // Score géopolitique global (moyenne pondérée)
        const weights = {
            economicPower: 0.3,
            demographicStrength: 0.25,
            socialStability: 0.2,
            humanCapital: 0.15,
            geopoliticalWeight: 0.1
        };

        this.strategicScores.geopoliticalWeight = Object.entries(weights)
            .reduce((sum, [cat, weight]) =>
                sum + (this.strategicScores[cat] * weight), 0
            );
    }

    render() {
        if (!this.profileData) {
            this.container.innerHTML = safeHTML`<p class="empty-state">Aucune donnée disponible</p>`;
            return;
        }

        this.container.innerHTML = safeHTML`
            <div class="country-profile ${this.theme}-theme">
                <!-- En-tête du profil -->
                <header class="profile-header">
                    <div class="country-info">
                        <h2 class="country-name" id="profile-country-name">${this.getCountryName()}</h2>
                        <div class="country-meta">
                            <span class="country-code">${this.countryCode}</span>
                            <span class="data-count">
                                <i class="fas fa-database"></i>
                                ${this.getTotalIndicators()} indicateurs
                            </span>
                            <span class="latest-update">
                                <i class="fas fa-clock"></i>
                                Données jusqu'à ${this.getLatestYear()}
                            </span>
                        </div>
                    </div>
                    <div class="profile-actions">
                        <button class="btn btn-outline" id="btn-refresh-profile">
                            <i class="fas fa-sync-alt"></i> Actualiser
                        </button>
                        <button class="btn btn-outline" id="btn-export-profile">
                            <i class="fas fa-download"></i> Exporter
                        </button>
                        <button class="btn btn-primary" id="btn-compare-profile">
                            <i class="fas fa-balance-scale"></i> Comparer
                        </button>
                    </div>
                </header>

                <!-- Scores stratégiques -->
                <section class="strategic-scores">
                    <h3><i class="fas fa-chart-pie"></i> Scores Stratégiques</h3>
                    <div class="scores-grid">
                        ${this.renderStrategicScores()}
                    </div>
                </section>

                <div class="profile-body">
                    <!-- Forces et Faiblesses -->
                    <div class="profile-column">
                        ${this.showStrengths ? `
                        <section class="strengths-section">
                            <h3><i class="fas fa-star"></i> Forces</h3>
                            ${this.renderStrengths()}
                        </section>
                        ` : ''}

                        ${this.showWeaknesses ? `
                        <section class="weaknesses-section">
                            <h3><i class="fas fa-exclamation-triangle"></i> Points d'attention</h3>
                            ${this.renderWeaknesses()}
                        </section>
                        ` : ''}
                    </div>

                    <!-- Données détaillées -->
                    <div class="profile-column">
                        <section class="data-section">
                            <h3><i class="fas fa-table"></i> Données par Catégorie</h3>
                            ${this.renderDataByCategory()}
                        </section>

                        ${this.showTrends ? `
                        <section class="trends-section">
                            <h3><i class="fas fa-chart-line"></i> Tendances</h3>
                            ${this.renderTrends()}
                        </section>
                        ` : ''}
                    </div>
                </div>

                <!-- Comparaisons -->
                ${this.showComparisons && this.comparisonData ? `
                <section class="comparisons-section">
                    <h3><i class="fas fa-balance-scale"></i> Comparaisons Internationales</h3>
                    ${this.renderComparisons()}
                </section>
                ` : ''}

                <!-- Insights -->
                <section class="insights-section">
                    <h3><i class="fas fa-lightbulb"></i> Insights Stratégiques</h3>
                    <div class="insights-content" id="profile-insights">
                        ${this.generateInsights()}
                    </div>
                </section>
            </div>
        `;

        this.setupEventListeners();
    }

    renderStrategicScores() {
        const scores = [
            { key: 'economicPower', label: 'Puissance Économique', icon: '💼', color: 'green' },
            { key: 'demographicStrength', label: 'Démographie', icon: '👥', color: 'blue' },
            { key: 'socialStability', label: 'Stabilité Sociale', icon: '🏛️', color: 'purple' },
            { key: 'humanCapital', label: 'Capital Humain', icon: '🎓', color: 'orange' },
            { key: 'geopoliticalWeight', label: 'Poids Géopolitique', icon: '🌍', color: 'red' }
        ];

        return scores.map(score => {
            const value = this.strategicScores[score.key] || 0;
            return `
                <div class="score-card score-${score.color}">
                    <div class="score-icon">${score.icon}</div>
                    <div class="score-info">
                        <div class="score-label">${score.label}</div>
                        <div class="score-value">${value.toFixed(1)}</div>
                    </div>
                    <div class="score-bar">
                        <div class="score-fill" style="width: ${value}%"></div>
                    </div>
                </div>
            `;
        }).join('');
    }

    renderStrengths() {
        if (!this.strengths || this.strengths.length === 0) {
            return '<p class="empty-message">Aucune force significative identifiée</p>';
        }

        return `
            <div class="strengths-list">
                ${this.strengths.slice(0, 5).map(strength => `
                    <div class="strength-item">
                        <div class="strength-header">
                            <span class="strength-category">${this.formatCategory(strength.category)}</span>
                            <span class="strength-score">${strength.score.toFixed(1)}</span>
                        </div>
                        <div class="strength-details">
                            <span class="strength-indicators">${strength.indicators} indicateurs</span>
                            <span class="strength-year">${strength.latestYear}</span>
                        </div>
                        <div class="strength-bar">
                            <div class="strength-fill" style="width: ${strength.score}%"></div>
                        </div>
                    </div>
                `).join('')}
            </div>
        `;
    }

    renderWeaknesses() {
        if (!this.weaknesses || this.weaknesses.length === 0) {
            return '<p class="empty-message">Aucun point faible significatif identifié</p>';
        }

        return `
            <div class="weaknesses-list">
                ${this.weaknesses.slice(0, 5).map(weakness => `
                    <div class="weakness-item">
                        <div class="weakness-header">
                            <span class="weakness-category">${this.formatCategory(weakness.category)}</span>
                            <span class="weakness-score">${weakness.score.toFixed(1)}</span>
                        </div>
                        <div class="weakness-details">
                            <span class="weakness-indicators">${weakness.indicators} indicateurs</span>
                            <span class="weakness-year">${weakness.latestYear}</span>
                        </div>
                        <div class="weakness-bar">
                            <div class="weakness-fill" style="width: ${weakness.score}%"></div>
                        </div>
                    </div>
                `).join('')}
            </div>
        `;
    }

    renderDataByCategory() {
        if (!this.organizedData) {
            return '<p class="empty-message">Données non organisées</p>';
        }

        const categories = Object.entries(this.organizedData)
            .filter(([_, indicators]) => indicators.length > 0);

        if (categories.length === 0) {
            return '<p class="empty-message">Aucune donnée par catégorie</p>';
        }

        return `
            <div class="category-grid">
                ${categories.map(([category, indicators]) => `
                    <div class="category-card">
                        <div class="category-header">
                            <h4>${this.formatCategory(category)}</h4>
                            <span class="category-count">${indicators.length}</span>
                        </div>
                        <div class="category-indicators">
                            ${indicators.slice(0, 3).map(ind => `
                                <div class="indicator-item">
                                    <span class="indicator-name">${ind.name}</span>
                                    <span class="indicator-value">${ind.formatValue()}</span>
                                </div>
                            `).join('')}
                            ${indicators.length > 3 ? `
                                <div class="more-indicators">+ ${indicators.length - 3} autres</div>
                            ` : ''}
                        </div>
                        <div class="category-footer">
                            <span class="latest-year">
                                Année: ${Math.max(...indicators.map(ind => ind.year))}
                            </span>
                        </div>
                    </div>
                `).join('')}
            </div>
        `;
    }

    renderTrends() {
        if (!this.trends || this.trends.length === 0) {
            return '<p class="empty-message">Données insuffisantes pour analyse de tendance</p>';
        }

        return `
            <div class="trends-list">
                ${this.trends.slice(0, 5).map(trend => `
                    <div class="trend-item trend-${trend.direction}">
                        <div class="trend-category">${this.formatCategory(trend.category)}</div>
                        <div class="trend-change">
                            <span class="trend-arrow">
                                ${trend.direction === 'up' ? '↑' :
                                  trend.direction === 'down' ? '↓' : '→'}
                            </span>
                            <span class="trend-percent">${Math.abs(trend.change)}%</span>
                        </div>
                        <div class="trend-period">${trend.period}</div>
                    </div>
                `).join('')}
            </div>
        `;
    }

    renderComparisons() {
        if (!this.comparisonData || Object.keys(this.comparisonData).length === 0) {
            return '<p class="empty-message">Aucune donnée de comparaison disponible</p>';
        }

        const comparisons = Object.entries(this.comparisonData);

        return `
            <div class="comparisons-grid">
                ${comparisons.map(([indicatorId, data]) => `
                    <div class="comparison-card">
                        <h4>${this.getIndicatorName(indicatorId)}</h4>
                        <div class="comparison-values">
                            ${this.renderComparisonValues(indicatorId, data)}
                        </div>
                    </div>
                `).join('')}
            </div>
        `;
    }

    renderComparisonValues(indicatorId, data) {
        if (!data.data || !this.countryCode || !data.data[this.countryCode]) {
            return '<p class="no-data">Données non disponibles</p>';
        }

        const countryData = data.data[this.countryCode];
        const otherCountries = Object.entries(data.data)
            .filter(([code]) => code !== this.countryCode)
            .slice(0, 3);

        let html = `
            <div class="comparison-primary">
                <div class="primary-value">
                    ${this.getLatestValue(countryData.data).toLocaleString('fr-FR')}
                </div>
                <div class="primary-label">${this.countryCode}</div>
            </div>
        `;

        if (otherCountries.length > 0) {
            html += `
                <div class="comparison-others">
                    ${otherCountries.map(([code, info]) => `
                        <div class="other-country">
                            <span class="other-code">${code}</span>
                            <span class="other-value">
                                ${this.getLatestValue(info.data).toLocaleString('fr-FR')}
                            </span>
                        </div>
                    `).join('')}
                </div>
            `;
        }

        return html;
    }

    generateInsights() {
        const insights = [];

        // Insights basés sur les scores
        if (this.strategicScores.economicPower > 70) {
            insights.push('Fort potentiel économique avec une puissance significative');
        } else if (this.strategicScores.economicPower < 40) {
            insights.push('Économie nécessitant des réformes structurelles');
        }

        if (this.strategicScores.demographicStrength > 70) {
            insights.push('Démographie dynamique avec un potentiel de croissance');
        } else if (this.strategicScores.demographicStrength < 40) {
            insights.push('Défis démographiques nécessitant une attention politique');
        }

        if (this.strategicScores.socialStability > 70) {
            insights.push('Société stable avec une cohésion sociale solide');
        } else if (this.strategicScores.socialStability < 40) {
            insights.push('Fragilités sociales nécessitant des politiques adaptées');
        }

        // Insights basés sur les tendances
        const upwardTrends = this.trends?.filter(t => t.direction === 'up').length || 0;
        const downwardTrends = this.trends?.filter(t => t.direction === 'down').length || 0;

        if (upwardTrends > downwardTrends * 2) {
            insights.push('Tendances globalement positives dans la plupart des domaines');
        } else if (downwardTrends > upwardTrends) {
            insights.push('Tendances préoccupantes nécessitant une analyse approfondie');
        }

        // Insights basés sur les forces/faiblesses
        if (this.strengths?.length >= 3) {
            insights.push(`Points forts diversifiés (${this.strengths.length} catégories significatives)`);
        }

        if (this.weaknesses?.length >= 3) {
            insights.push(`Plusieurs points d'attention nécessitant une action ciblée`);
        }

        if (insights.length === 0) {
            insights.push('Données insuffisantes pour générer des insights significatifs');
        }

        return `
            <ul class="insights-list">
                ${insights.map(insight => `<li>${insight}</li>`).join('')}
            </ul>
        `;
    }

    setupEventListeners() {
        document.getElementById('btn-refresh-profile')?.addEventListener('click', () => {
            this.loadProfile(this.countryCode);
        });

        document.getElementById('btn-export-profile')?.addEventListener('click', () => {
            this.exportProfile();
        });

        document.getElementById('btn-compare-profile')?.addEventListener('click', () => {
            this.triggerComparison();
        });
    }

    // Méthodes utilitaires
    getCountryName() {
        // À implémenter avec un service de noms de pays
        const countryNames = {
            'FR': 'France', 'DE': 'Allemagne', 'ES': 'Espagne', 'IT': 'Italie',
            'UK': 'Royaume-Uni', 'US': 'États-Unis', 'CN': 'Chine', 'JP': 'Japon'
        };
        return countryNames[this.countryCode] || this.countryCode;
    }

    getTotalIndicators() {
        if (!this.profileData) return 0;
        return Object.values(this.profileData).reduce((sum, indicators) =>
            sum + (indicators?.length || 0), 0
        );
    }

    getLatestYear() {
        if (!this.profileData) return 'N/A';
        let latest = 0;
        Object.values(this.profileData).forEach(indicators => {
            indicators?.forEach(ind => {
                if (ind.year > latest) latest = ind.year;
            });
        });
        return latest || 'N/A';
    }

    formatCategory(category) {
        const categoryNames = {
            'economicPower': 'Puissance Économique',
            'demographicStrength': 'Force Démographique',
            'socialStability': 'Stabilité Sociale',
            'humanCapital': 'Capital Humain',
            'infrastructure': 'Infrastructures',
            'environment': 'Environnement'
        };
        return categoryNames[category] || category;
    }

    getIndicatorName(indicatorId) {
        const indicatorNames = {
            'demo_pjan': 'Population',
            'NY.GDP.MKTP.CD': 'PIB',
            'ICP': 'Inflation',
            'une_rt_a': 'Chômage'
        };
        return indicatorNames[indicatorId] || indicatorId;
    }

    getLatestValue(dataArray) {
        if (!dataArray || dataArray.length === 0) return 0;
        const latest = dataArray.reduce((latest, current) =>
            current.year > latest.year ? current : latest
        );
        return latest.value || 0;
    }

    exportProfile() {
        const exportData = {
            countryCode: this.countryCode,
            profileData: this.profileData,
            strategicScores: this.strategicScores,
            strengths: this.strengths,
            weaknesses: this.weaknesses,
            trends: this.trends,
            generatedAt: new Date().toISOString()
        };

        const dataStr = JSON.stringify(exportData, null, 2);
        const dataUri = 'data:application/json;charset=utf-8,' + encodeURIComponent(dataStr);

        const link = document.createElement('a');
        link.setAttribute('href', dataUri);
        link.setAttribute('download', `profile_${this.countryCode}_${new Date().toISOString().slice(0, 10)}.json`);
        link.click();
    }

    triggerComparison() {
        // Émettre un événement pour demander une comparaison
        const event = new CustomEvent('countryProfile:compare', {
            detail: { countryCode: this.countryCode }
        });
        document.dispatchEvent(event);
    }

    showLoading() {
        this.container.innerHTML = safeHTML`
            <div class="profile-loading">
                <div class="loading-spinner"></div>
                <p>Chargement du profil ${this.countryCode}...</p>
            </div>
        `;
    }

    hideLoading() {
        // Géré par render()
    }

    showError(message, error) {
        this.container.innerHTML = safeHTML`
            <div class="profile-error">
                <div class="error-icon">❌</div>
                <h3>${message}</h3>
                <p>${error.message || 'Erreur inconnue'}</p>
                <button class="btn btn-outline" onclick="location.reload()">
                    Réessayer
                </button>
            </div>
        `;
    }
}

// Export pour modules ES6
if (typeof module !== 'undefined') {
    module.exports = CountryProfile;
}

// Export global pour navigateur
if (typeof window !== 'undefined') {
    window.CountryProfile = CountryProfile;
}