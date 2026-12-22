// static/js/archiviste-enhanced.js - VERSION AVEC ANALYSE COMPARATIVE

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

'use strict';

class EnhancedArchivisteManager {
    constructor() {
        this.initialized = false;
        this.periods = [];
        this.themes = [];
        this.isAnalyzing = false;
        this.init();
    }

    init() {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', () => this.initializeComponents());
        } else {
            this.initializeComponents();
        }
    }

    initializeComponents() {
        if (this.initialized) return;
        this.setupEventListeners();
        this.loadInitialData();
        this.initialized = true;
    }

    setupEventListeners() {
        // Support pour les deux IDs (compatibilité)
        const analyzeBtn = document.getElementById('analyze-period-btn') || document.getElementById('btn-launch-analysis');
        if (analyzeBtn) {
            analyzeBtn.addEventListener('click', () => this.handleAnalyzeClick());
        }

        const periodSelect = document.getElementById('archiviste-period-select');
        const themeSelect = document.getElementById('archiviste-theme-select');

        if (periodSelect) {
            periodSelect.addEventListener('change', () => this.validateForm());
        }
        if (themeSelect) {
            themeSelect.addEventListener('change', () => this.validateForm());
        }
    }

    async loadInitialData() {
        try {
            await Promise.all([
                this.loadPeriods(),
                this.loadThemes(),
                this.loadStats()
            ]);
            this.validateForm();
        } catch (error) {
            console.error('Erreur chargement données initiales:', error);
        }
    }

    async loadPeriods() {
        try {
            const response = await this.apiCall('/archiviste-v4/api/periods');
            if (response?.success && response.periods) {
                this.periods = Object.entries(response.periods).map(([key, period]) => ({
                    key,
                    ...period
                }));
                this.populatePeriodSelect();
                console.log('✅ Périodes chargées:', this.periods.length);
            }
        } catch (error) {
            console.warn('⚠️ Erreur chargement périodes:', error);
            this.loadPeriodsFallback();
        }
    }

    loadPeriodsFallback() {
        this.periods = [
            { key: '1945-1950', name: 'Après-guerre (1945-1950)' },
            { key: '1950-1960', name: 'Guerre froide débuts (1950-1960)' },
            { key: '1960-1970', name: 'Décolonisation (1960-1970)' },
            { key: '1970-1980', name: 'Détente (1970-1980)' },
            { key: '1980-1990', name: 'Fin guerre froide (1980-1990)' },
            { key: '1990-2000', name: 'Nouvel ordre mondial (1990-2000)' },
            { key: '2000-2010', name: 'Post-11/09 (2000-2010)' },
            { key: '2010-2020', name: 'Printemps arabes (2010-2020)' },
            { key: '2020-2025', name: 'Pandémie/IA (2020-2025)' }
        ];
        this.populatePeriodSelect();
    }

    populatePeriodSelect() {
        const select = document.getElementById('archiviste-period-select');
        if (!select) return;

        select.innerHTML = safeHTML`<option value="">Sélectionnez une période...</option>`;
        this.periods.forEach(period => {
            const option = document.createElement('option');
            option.value = period.key;
            option.textContent = period.name;
            select.appendChild(option);
        });
    }

    async loadThemes() {
        try {
            const response = await this.apiCall('/archiviste-v4/api/themes');
            if (response && response.themes && Array.isArray(response.themes)) {
                this.themes = response.themes.map((theme, index) => {
                    let numericId;
                    if (typeof theme.id === 'number') {
                        numericId = theme.id;
                    } else if (typeof theme.id === 'string') {
                        const parsed = parseInt(theme.id);
                        numericId = isNaN(parsed) ? (index + 1) : parsed;
                    } else {
                        numericId = index + 1;
                    }

                    return {
                        id: numericId,
                        slug: theme.slug || theme.id,
                        name: theme.name,
                        keywords: theme.keywords || [],
                        description: theme.description || '',
                        color: theme.color || '#6366f1'
                    };
                });

                this.populateThemeSelect();
                console.log('✅ Thèmes chargés:', this.themes.length);
            } else {
                console.warn('⚠️ Aucun thème trouvé, utilisation du fallback');
                this.loadThemesFallback();
            }
        } catch (error) {
            console.warn('⚠️ Erreur chargement thèmes:', error);
            this.loadThemesFallback();
        }
    }

    loadThemesFallback() {
        this.themes = [
            { id: 1, name: 'Géopolitique', keywords: ['politique', 'international'] },
            { id: 2, name: 'Conflits', keywords: ['guerre', 'conflit'] },
            { id: 3, name: 'Économie', keywords: ['économie', 'commerce'] }
        ];
        this.populateThemeSelect();
    }

    populateThemeSelect() {
        const select = document.getElementById('archiviste-theme-select');
        if (!select) return;

        select.innerHTML = safeHTML`<option value="">Sélectionnez un thème...</option>`;
        this.themes.forEach(theme => {
            const option = document.createElement('option');
            option.value = theme.id;
            option.textContent = theme.name;
            select.appendChild(option);
        });
    }

    async loadStats() {
        try {
            const response = await this.apiCall('/archiviste-v4/api/memory-stats');
            if (response?.success) {
                this.displayStats(response.stats);
            }
        } catch (error) {
            console.warn('⚠️ Stats par défaut:', error);
        }
    }

    displayStats(stats) {
        const statsElement = document.getElementById('stats-content');
        if (!statsElement) return;

        statsElement.innerHTML = safeHTML`
            <div class="grid grid-cols-2 gap-3">
                <div class="bg-blue-500/20 p-3 rounded-lg border border-blue-400/30">
                    <div class="text-xl font-bold text-blue-300">${stats.total_analyses || 0}</div>
                    <div class="text-sm text-blue-200">Analyses</div>
                </div>
                <div class="bg-green-500/20 p-3 rounded-lg border border-green-400/30">
                    <div class="text-xl font-bold text-green-300">${stats.total_archived_items || 0}</div>
                    <div class="text-sm text-green-200">Items archivés</div>
                </div>
            </div>
        `;
    }

    validateForm() {
        const period = document.getElementById('archiviste-period-select')?.value;
        const theme = document.getElementById('archiviste-theme-select')?.value;
        const analyzeBtn = document.getElementById('analyze-period-btn');

        if (analyzeBtn) {
            analyzeBtn.disabled = !(period && theme);
        }
    }

    handleAnalyzeClick() {
        if (this.isAnalyzing) return;

        const periodKey = document.getElementById('archiviste-period-select')?.value;
        const themeValue = document.getElementById('archiviste-theme-select')?.value;

        if (!periodKey || !themeValue) {
            this.displayError('Veuillez sélectionner une période et un thème');
            return;
        }

        const themeId = parseInt(themeValue);
        if (isNaN(themeId) || themeId <= 0) {
            this.displayError(`ID de thème invalide: ${themeValue}`);
            return;
        }

        this.analyzePeriod(periodKey, themeId);
    }

    async analyzePeriod(periodKey, themeId) {
        if (this.isAnalyzing) return;

        this.isAnalyzing = true;
        this.showLoading(true);

        try {
            // Récupérer les informations du thème sélectionné
            const selectedTheme = this.themes.find(t => t.id === themeId);
            if (!selectedTheme) {
                this.displayError('Thème introuvable');
                return;
            }

            const requestData = {
                period_key: periodKey,
                theme_id: themeId,
                theme_name: selectedTheme.name,
                keywords: selectedTheme.keywords || [],
                max_results: 50
            };

            console.log('📤 Envoi requête analyse résiliente:', requestData);

            const response = await this.apiCall('/archiviste-v4/api/resilient-analysis', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(requestData)
            });

            console.log('📥 Réponse reçue:', response);

            if (response && response.success) {
                this.displayComparativeResult(response);
            } else {
                this.displayError(response?.error || 'Erreur inconnue');
            }
        } catch (error) {
            console.error('❌ Erreur analyse:', error);
            this.displayError(`Erreur: ${error.message}`);
        } finally {
            this.isAnalyzing = false;
            this.showLoading(false);
        }
    }

    displayComparativeResult(result) {
        const resultsElement = document.getElementById('analysis-results');
        const contentElement = document.getElementById('results-content');

        if (!resultsElement || !contentElement) {
            console.error('Éléments de résultats introuvables');
            return;
        }

        contentElement.innerHTML = this.generateResultHTML(result);
        resultsElement.classList.remove('hidden');
        resultsElement.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    generateResultHTML(result) {
        const period = result.period || {};
        const meta = result.resilience_metadata || {};
        const sentiment = result.sentiment_analysis || {};
        const articles = result.strategic_selection || [];
        const perf = result.performance || {};
        const sources = result.sources_used || [];
        const confidencePct = Math.round((result.confidence_score || meta.confidence_score || 0) * 100);

        // Trouver le nom du thème sélectionné
        const themeSelect = document.getElementById('archiviste-theme-select');
        const themeName = themeSelect ? themeSelect.options[themeSelect.selectedIndex]?.text : `Thème ${result.theme}`;

        // En-tête succès
        let html = `
            <div class="bg-green-50 border border-green-200 rounded-lg p-4 mb-4">
                <h3 class="text-lg font-bold text-green-800 mb-1">Analyse résiliente terminée</h3>
                <p class="text-green-700">${escapeHtml(period.name || '')} - ${escapeHtml(themeName)}</p>
                <p class="text-sm text-green-600">
                    ${result.articles_analyzed || 0} documents analysés via ${sources.length} source(s)
                    ${result.cache_hit ? ' (cache)' : ''}
                </p>
            </div>`;

        // Métriques résilience + confiance
        const strategyLabel = meta.strategy === 'memory_enhanced' ? 'Mémoire enrichie' : 'Nouvelle analyse';
        html += `
            <div class="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
                <div class="bg-amber-50 border border-amber-200 p-3 rounded-lg text-center">
                    <div class="text-2xl font-bold text-amber-700">${confidencePct}%</div>
                    <div class="text-xs text-amber-600">Confiance</div>
                </div>
                <div class="bg-blue-50 border border-blue-200 p-3 rounded-lg text-center">
                    <div class="text-2xl font-bold text-blue-700">${articles.length}</div>
                    <div class="text-xs text-blue-600">Articles retenus</div>
                </div>
                <div class="bg-purple-50 border border-purple-200 p-3 rounded-lg text-center">
                    <div class="text-2xl font-bold text-purple-700">${escapeHtml(strategyLabel)}</div>
                    <div class="text-xs text-purple-600">Stratégie</div>
                </div>
                <div class="bg-gray-50 border border-gray-200 p-3 rounded-lg text-center">
                    <div class="text-2xl font-bold text-gray-700">${perf.total_time ? perf.total_time.toFixed(1) + 's' : 'N/A'}</div>
                    <div class="text-xs text-gray-600">Temps total</div>
                </div>
            </div>`;

        // Sources utilisées
        if (sources.length > 0) {
            html += `
                <div class="mb-4">
                    <h4 class="font-semibold text-gray-800 mb-2"><i class="fas fa-database text-amber-600 mr-1"></i> Sources</h4>
                    <div class="flex flex-wrap gap-2">
                        ${sources.map(s => `<span class="text-xs px-2 py-1 bg-amber-100 text-amber-800 rounded-full">${escapeHtml(s)}</span>`).join('')}
                    </div>
                </div>`;
        }

        // Sentiment analysis
        if (sentiment && Object.keys(sentiment).length > 0) {
            const dist = sentiment.distribution || sentiment;
            html += `
                <div class="bg-white border rounded-lg p-4 mb-4">
                    <h4 class="font-semibold text-gray-800 mb-3"><i class="fas fa-chart-pie text-blue-600 mr-1"></i> Analyse de sentiment</h4>
                    <div class="grid grid-cols-3 gap-3">
                        ${this.renderSentimentBar('Positif', dist.positive || dist.positive_count || 0, dist.total || result.articles_analyzed || 1, 'green')}
                        ${this.renderSentimentBar('Négatif', dist.negative || dist.negative_count || 0, dist.total || result.articles_analyzed || 1, 'red')}
                        ${this.renderSentimentBar('Neutre', dist.neutral || dist.neutral_count || 0, dist.total || result.articles_analyzed || 1, 'gray')}
                    </div>
                </div>`;
        }

        // Articles sélectionnés
        if (articles.length > 0) {
            html += `
                <div class="border rounded-lg">
                    <div class="p-3 border-b bg-gray-50">
                        <h4 class="font-semibold text-gray-800"><i class="fas fa-list text-amber-600 mr-1"></i> Sélection stratégique (${articles.length})</h4>
                    </div>
                    <div class="divide-y max-h-96 overflow-y-auto">
                        ${articles.slice(0, 20).map(article => this.renderArticleCard(article)).join('')}
                    </div>
                </div>`;
        }

        return html;
    }

    renderSentimentBar(label, count, total, color) {
        const pct = total > 0 ? ((count / total) * 100).toFixed(1) : '0.0';
        return `
            <div class="text-center">
                <div class="text-lg font-bold text-${color}-600">${count}</div>
                <div class="w-full bg-gray-200 rounded-full h-2 mt-1">
                    <div class="bg-${color}-500 h-2 rounded-full" style="width: ${pct}%"></div>
                </div>
                <div class="text-xs text-gray-500 mt-1">${label} (${pct}%)</div>
            </div>`;
    }

    renderArticleCard(article) {
        const title = escapeHtml(article.title || 'Sans titre');
        const source = escapeHtml(article.source || article.source_name || '');
        const snippet = escapeHtml((article.snippet || article.content || '').substring(0, 200));
        const score = article.relevance_score ? (article.relevance_score * 100).toFixed(0) : null;
        const safeUrl = (article.url && /^https?:\/\//i.test(article.url)) ? article.url : '';

        return `
            <div class="p-3 hover:bg-gray-50 transition">
                <div class="flex justify-between items-start">
                    <h5 class="font-medium text-gray-800 flex-1">${title}</h5>
                    ${score ? `<span class="text-xs px-2 py-1 bg-amber-100 text-amber-800 rounded-full ml-2 whitespace-nowrap">${score}%</span>` : ''}
                </div>
                ${snippet ? `<p class="text-sm text-gray-600 mt-1">${snippet}...</p>` : ''}
                <div class="flex items-center space-x-3 mt-2 text-xs text-gray-500">
                    ${source ? `<span><i class="fas fa-database mr-1"></i>${source}</span>` : ''}
                    ${article.date ? `<span><i class="fas fa-calendar mr-1"></i>${escapeHtml(article.date)}</span>` : ''}
                    ${safeUrl ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer" class="text-amber-600 hover:text-amber-800"><i class="fas fa-external-link-alt mr-1"></i>Lire</a>` : ''}
                </div>
            </div>`;
    }

    displayError(message) {
        const resultsElement = document.getElementById('analysis-results');
        const contentElement = document.getElementById('results-content');

        if (resultsElement && contentElement) {
            contentElement.innerHTML = safeHTML`
                <div class="bg-red-500/20 border border-red-400/30 rounded-xl p-6">
                    <h3 class="text-xl font-bold text-red-300 mb-2">❌ Erreur</h3>
                    <p class="text-red-200">${this.escapeHtml(message)}</p>
                </div>
            `;
            resultsElement.classList.remove('hidden');
        }
    }

    showLoading(show) {
        const btn = document.getElementById('analyze-period-btn');
        if (btn) {
            if (show) {
                btn.innerHTML = safeHTML`
                    <div class="flex items-center space-x-3">
                        <div class="animate-spin rounded-full h-5 w-5 border-2 border-white border-t-transparent"></div>
                        <span>Analyse comparative en cours...</span>
                    </div>
                `;
                btn.disabled = true;
            } else {
                btn.innerHTML = safeHTML`
                    <span class="text-xl">🎯</span>
                    <span class="text-lg">Lancer l'Analyse Historique</span>
                `;
                this.validateForm();
            }
        }
    }

    async apiCall(endpoint, options = {}) {
        const defaultOptions = {
            method: 'GET',
            headers: { 'Content-Type': 'application/json' }
        };

        const config = { ...defaultOptions, ...options };
        const response = await fetch(endpoint, config);

        if (!response.ok) {
            const errorText = await response.text();
            throw new Error(`HTTP ${response.status}: ${errorText}`);
        }

        return await response.json();
    }

    escapeHtml(text) {
        if (!text) return '';
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    // =========================================================================
    // PANEL MODAL (intégré dans themeManagerModal)
    // =========================================================================

    static async showPanel() {
        const content = document.getElementById('themeManagerContent');
        const title = document.getElementById('modalTitle');
        if (!content || !title) return;

        title.textContent = 'Archiviste - Analyse Historique Comparative';

        const instance = this.getInstance();

        // Charger périodes et thèmes si pas déjà fait
        if (instance.periods.length === 0 || instance.themes.length === 0) {
            await instance.loadInitialData();
        }

        // Construire les options pré-échappées
        const periodOptions = instance.periods.map(p =>
            `<option value="${escapeHtml(p.key)}">${escapeHtml(p.name)}</option>`
        ).join('');

        const themeOptions = instance.themes.map(t =>
            `<option value="${t.id}">${escapeHtml(t.name)}</option>`
        ).join('');

        content.innerHTML = `
            <div class="max-w-6xl mx-auto space-y-6">
                <!-- En-tête -->
                <div class="bg-gradient-to-r from-amber-50 to-orange-50 border-l-4 border-amber-500 p-4 rounded-lg">
                    <div class="flex items-start">
                        <i class="fas fa-brain text-amber-500 text-2xl mt-1"></i>
                        <div class="ml-3">
                            <h3 class="text-lg font-semibold text-gray-800">Recherche Résiliente Multi-Sources</h3>
                            <p class="mt-1 text-sm text-gray-600">
                                Analyse comparative avec mémoire adaptative. Sélectionnez une période et un thème
                                pour lancer la recherche dans les archives historiques.
                            </p>
                        </div>
                    </div>
                </div>

                <!-- Formulaire -->
                <div class="bg-white rounded-lg shadow-md p-6 border">
                    <div class="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-2">
                                <i class="fas fa-clock mr-1"></i> Période historique
                            </label>
                            <select id="archiviste-period-select"
                                    class="w-full p-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-amber-500">
                                <option value="">Sélectionnez une période...</option>
                                ${periodOptions}
                            </select>
                        </div>
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-2">
                                <i class="fas fa-tags mr-1"></i> Thème d'analyse
                            </label>
                            <select id="archiviste-theme-select"
                                    class="w-full p-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-amber-500">
                                <option value="">Sélectionnez un thème...</option>
                                ${themeOptions}
                            </select>
                        </div>
                    </div>
                    <button id="analyze-period-btn" disabled
                            class="bg-amber-600 text-white px-6 py-3 rounded-lg hover:bg-amber-700 transition duration-200 disabled:opacity-50 disabled:cursor-not-allowed flex items-center space-x-2">
                        <span class="text-xl">&#127919;</span>
                        <span class="text-lg">Lancer l'Analyse Historique</span>
                    </button>
                </div>

                <!-- Statistiques mémoire -->
                <div id="stats-content"></div>

                <!-- Résultats -->
                <div id="analysis-results" class="hidden">
                    <div class="bg-white rounded-lg shadow-md border">
                        <div class="p-4 border-b">
                            <h4 class="font-bold text-gray-800">
                                <i class="fas fa-chart-bar text-amber-600 mr-2"></i> Résultats de l'analyse
                            </h4>
                        </div>
                        <div id="results-content" class="p-4"></div>
                    </div>
                </div>
            </div>
        `;

        // Activer les event listeners sur les nouveaux éléments
        instance.setupEventListeners();
        instance.validateForm();
        instance.loadStats();

        if (typeof ModalManager !== 'undefined') {
            ModalManager.showModal('themeManagerModal');
        }
    }

    static getInstance() {
        if (!window._enhancedArchivisteInstance) {
            window._enhancedArchivisteInstance = new EnhancedArchivisteManager();
        }
        return window._enhancedArchivisteInstance;
    }

    static loadPeriods() {
        return this.getInstance().loadPeriods();
    }

    static loadThemes() {
        return this.getInstance().loadThemes();
    }

    static loadStats() {
        return this.getInstance().loadStats();
    }
}

// Alias pour compatibilité avec le template
window.ArchivisteApp = EnhancedArchivisteManager;

// Initialisation automatique — UNIQUEMENT sur les pages Archiviste
(() => {
    var shouldInit = function() {
        var path = window.location.pathname;
        return path.startsWith('/archiviste') || path.startsWith('/dashboard') || path.startsWith('/articles');
    };
    var doInit = function() {
        window.EnhancedArchivisteManager = EnhancedArchivisteManager;
        if (shouldInit()) {
            EnhancedArchivisteManager.getInstance();
            console.log('✅ EnhancedArchivisteManager initialisé');
        }
    };
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', doInit);
    } else {
        doInit();
    }
})();
