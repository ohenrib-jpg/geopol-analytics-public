// static/js/advanced-analysis.js - Analyse avancée (IA + Rapports)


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

class AdvancedAnalysisManager {
    static async showAnalysisPanel() {
        const content = document.getElementById('themeManagerContent');
        const title = document.getElementById('modalTitle');

        if (!content || !title) return;

        title.textContent = '🔬 Analyse Avancée';

        // Appliquer la correction MAJ 28/11 
        content.className = 'p-6 overflow-y-auto flex-1 modal-form-container';

        content.innerHTML = safeHTML`
        <div class="max-w-6xl mx-auto space-y-6 modal-form-container">
                <!-- En-tête explicatif -->
                <div class="bg-gradient-to-r from-purple-50 to-blue-50 border-l-4 border-purple-500 p-4 rounded-lg">
                    <div class="flex items-start">
                        <div class="flex-shrink-0">
                            <i class="fas fa-info-circle text-purple-500 text-2xl"></i>
                        </div>
                        <div class="ml-3">
                            <h3 class="text-lg font-semibold text-gray-800">Analyse Avancée Automatisée</h3>
                            <p class="mt-2 text-sm text-gray-600">
                                Les outils d'analyse avancée sont désormais intégrés au traitement automatique des articles.
                            </p>
                        </div>
                    </div>
                </div>

                <!-- CADRE EXPLICATIF - Analyse automatique -->
                <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
                    <!-- Analyse Bayésienne Automatique -->
                    <div class="bg-gradient-to-br from-indigo-50 to-purple-50 rounded-lg shadow-md p-6 border-2 border-indigo-200">
                        <div class="flex items-center mb-4">
                            <div class="bg-indigo-500 p-3 rounded-full mr-4">
                                <i class="fas fa-brain text-white text-2xl"></i>
                            </div>
                            <h3 class="text-xl font-bold text-gray-800">
                                Analyse Bayésienne
                            </h3>
                        </div>
                        <div class="space-y-3">
                            <div class="bg-white bg-opacity-70 rounded-lg p-4">
                                <div class="flex items-start">
                                    <i class="fas fa-check-circle text-green-500 mt-1 mr-3"></i>
                                    <div>
                                        <p class="font-semibold text-gray-800 text-sm">Traitement Automatique</p>
                                        <p class="text-gray-600 text-xs mt-1">
                                            Effectuée automatiquement par RoBERTa lors de l'analyse des articles
                                        </p>
                                    </div>
                                </div>
                            </div>
                            <div class="bg-white bg-opacity-70 rounded-lg p-4">
                                <div class="flex items-start">
                                    <i class="fas fa-layer-group text-blue-500 mt-1 mr-3"></i>
                                    <div>
                                        <p class="font-semibold text-gray-800 text-sm">Traitement par Lots</p>
                                        <p class="text-gray-600 text-xs mt-1">
                                            Les articles sont analysés par paquets de 5 pour optimiser la précision
                                        </p>
                                    </div>
                                </div>
                            </div>
                            <div class="bg-white bg-opacity-70 rounded-lg p-4">
                                <div class="flex items-start">
                                    <i class="fas fa-chart-line text-purple-500 mt-1 mr-3"></i>
                                    <div>
                                        <p class="font-semibold text-gray-800 text-sm">Score de Confiance</p>
                                        <p class="text-gray-600 text-xs mt-1">
                                            Calcul automatique de la confiance bayésienne pour chaque sentiment
                                        </p>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>

                    <!-- Corroboration Automatique -->
                    <div class="bg-gradient-to-br from-blue-50 to-cyan-50 rounded-lg shadow-md p-6 border-2 border-blue-200">
                        <div class="flex items-center mb-4">
                            <div class="bg-blue-500 p-3 rounded-full mr-4">
                                <i class="fas fa-network-wired text-white text-2xl"></i>
                            </div>
                            <h3 class="text-xl font-bold text-gray-800">
                                Corroboration
                            </h3>
                        </div>
                        <div class="space-y-3">
                            <div class="bg-white bg-opacity-70 rounded-lg p-4">
                                <div class="flex items-start">
                                    <i class="fas fa-check-circle text-green-500 mt-1 mr-3"></i>
                                    <div>
                                        <p class="font-semibold text-gray-800 text-sm">Détection Automatique</p>
                                        <p class="text-gray-600 text-xs mt-1">
                                            Identification automatique des articles similaires et corroborants
                                        </p>
                                    </div>
                                </div>
                            </div>
                            <div class="bg-white bg-opacity-70 rounded-lg p-4">
                                <div class="flex items-start">
                                    <i class="fas fa-link text-cyan-500 mt-1 mr-3"></i>
                                    <div>
                                        <p class="font-semibold text-gray-800 text-sm">Relations Thématiques</p>
                                        <p class="text-gray-600 text-xs mt-1">
                                            Calcul de similarité et identification des liens narratifs
                                        </p>
                                    </div>
                                </div>
                            </div>
                            <div class="bg-white bg-opacity-70 rounded-lg p-4">
                                <div class="flex items-start">
                                    <i class="fas fa-database text-blue-500 mt-1 mr-3"></i>
                                    <div>
                                        <p class="font-semibold text-gray-800 text-sm">Stockage Intégré</p>
                                        <p class="text-gray-600 text-xs mt-1">
                                            Les résultats sont sauvegardés automatiquement dans la base de données
                                        </p>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Note technique -->
                <div class="bg-gray-50 border border-gray-200 rounded-lg p-4">
                    <div class="flex items-start">
                        <i class="fas fa-lightbulb text-yellow-500 text-xl mr-3 mt-1"></i>
                        <div>
                            <p class="font-semibold text-gray-800 text-sm mb-2">💡 Information Technique</p>
                            <p class="text-gray-600 text-xs leading-relaxed">
                                L'analyse bayésienne et la corroboration sont désormais des processus intégrés au pipeline 
                                de traitement RoBERTa. Elles s'exécutent automatiquement lors de l'import des flux RSS, 
                                garantissant une analyse complète et cohérente de tous les articles sans intervention manuelle.
                            </p>
                        </div>
                    </div>
                </div>

                <!-- SECTION IA LOCALE POUR RAPPORTS -->
                <div class="bg-white rounded-lg shadow-md p-6">
                    <h3 class="text-xl font-bold text-gray-800 mb-4">
                        <i class="fas fa-robot text-orange-500 mr-2"></i>
                        Analyse IA Locale (Llama 3.2)
                    </h3>
                    <p class="text-gray-600 mb-4 text-sm">
                        Génération de rapports d'analyse géopolitique avec l'IA locale
                    </p>
                    
                    <div class="space-y-4">
                        <!-- Sélection du type de rapport -->
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-2">
                                Type de rapport
                            </label>
                            <select id="reportType" class="w-full p-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-orange-500">
                                <option value="geopolitique">Analyse Géopolitique</option>
                                <option value="economique">Analyse Économique</option>
                                <option value="securite">Analyse Sécurité</option>
                                <option value="synthese">Synthèse Hebdomadaire</option>
                            </select>
                        </div>

                        <!-- Période d'analyse -->
                        <div class="grid grid-cols-2 gap-4">
                            <div>
                                <label class="block text-sm font-medium text-gray-700 mb-2">
                                    Date de début
                                </label>
                                <input type="date" id="startDate" class="w-full p-2 border border-gray-300 rounded-lg">
                            </div>
                            <div>
                                <label class="block text-sm font-medium text-gray-700 mb-2">
                                    Date de fin
                                </label>
                                <input type="date" id="endDate" class="w-full p-2 border border-gray-300 rounded-lg">
                            </div>
                        </div>

                        <!-- Thèmes à inclure -->
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-2">
                                Thèmes à analyser
                            </label>
                            <div id="themeSelection" class="space-y-2 max-h-32 overflow-y-auto border border-gray-300 rounded-lg p-3">
                                <!-- Les thèmes seront chargés dynamiquement -->
                                <div class="text-center text-gray-500 py-4">
                                    <i class="fas fa-spinner fa-spin mr-2"></i>
                                    Chargement des thèmes...
                                </div>
                            </div>
                        </div>

                        <!-- Sélection de l'IA (Local vs Distante) -->
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-2">
                                <i class="fas fa-brain text-purple-500 mr-2"></i>
                                Moteur d'Intelligence Artificielle
                            </label>
                            <div class="grid grid-cols-2 gap-4">
                                <label class="cursor-pointer">
                                    <input type="radio" name="aiPreference" value="local" checked
                                           class="sr-only peer">
                                    <div class="border-2 border-gray-200 rounded-lg p-3 peer-checked:border-purple-500 peer-checked:bg-purple-50 hover:bg-gray-50 transition-all">
                                        <div class="flex items-center">
                                            <i class="fas fa-microchip text-purple-600 mr-2"></i>
                                            <div>
                                                <p class="font-semibold text-gray-800">IA Locale</p>
                                                <p class="text-xs text-gray-500">GGUF/llama.cpp - Portable</p>
                                            </div>
                                        </div>
                                    </div>
                                </label>
                                <label class="cursor-pointer">
                                    <input type="radio" name="aiPreference" value="remote"
                                           class="sr-only peer">
                                    <div class="border-2 border-gray-200 rounded-lg p-3 peer-checked:border-blue-500 peer-checked:bg-blue-50 hover:bg-gray-50 transition-all">
                                        <div class="flex items-center">
                                            <i class="fas fa-cloud text-blue-600 mr-2"></i>
                                            <div>
                                                <p class="font-semibold text-gray-800">IA Distante</p>
                                                <p class="text-xs text-gray-500">OpenRouter / Cloud - Rapide</p>
                                            </div>
                                        </div>
                                    </div>
                                </label>
                            </div>

                            <!-- Panneau provider/modèle — visible uniquement en mode remote -->
                            <div id="remoteProviderConfig" style="display:none;" class="mt-3 p-4 bg-blue-50 border border-blue-200 rounded-lg space-y-3">
                                <p class="text-xs font-semibold text-blue-700 uppercase tracking-wide">
                                    <i class="fas fa-satellite-dish mr-1"></i>Configuration IA — GÉNÉRATION DE RAPPORTS
                                </p>
                                <p class="text-xs text-blue-600">
                                    <i class="fas fa-info-circle mr-1"></i>
                                    Configuration indépendante. L'enrichissement de contenu est configuré dans Settings.
                                </p>
                                <div>
                                    <label class="block text-xs font-medium text-gray-600 mb-1">Provider</label>
                                    <select id="remoteProvider" class="w-full text-sm p-2 border border-blue-300 rounded-lg focus:ring-2 focus:ring-blue-400 bg-white">
                                        <option value="openrouter">OpenRouter (recommandé)</option>
                                        <option value="anthropic">Anthropic</option>
                                        <option value="openai">OpenAI</option>
                                        <option value="deepseek">DeepSeek</option>
                                    </select>
                                </div>
                                <div>
                                    <label class="block text-xs font-medium text-gray-600 mb-1">
                                        Modèle <span id="modelLoadingSpinner" class="text-blue-400" style="display:none;"><i class="fas fa-spinner fa-spin"></i></span>
                                    </label>
                                    <select id="remoteModel" class="w-full text-sm p-2 border border-blue-300 rounded-lg focus:ring-2 focus:ring-blue-400 bg-white">
                                        <option value="">Chargement des modèles...</option>
                                    </select>
                                </div>
                                <div>
                                    <label class="block text-xs font-medium text-gray-600 mb-1">
                                        <i class="fas fa-flask mr-1 text-purple-500"></i>
                                        Modèle personnalisé <span class="text-gray-400 font-normal">(optionnel — remplace la sélection ci-dessus)</span>
                                    </label>
                                    <input type="text" id="customModel"
                                           class="w-full text-sm p-2 border border-purple-300 rounded-lg focus:ring-2 focus:ring-purple-400 bg-white font-mono placeholder-gray-400"
                                           placeholder="ex: openrouter/hunter-alpha, openrouter/healer-alpha…"
                                           autocomplete="off" spellcheck="false">
                                    <p class="text-xs text-purple-600 mt-1">
                                        <i class="fas fa-info-circle mr-1"></i>
                                        Pour les modèles expérimentaux ou en accès anticipé non listés dans le menu.
                                    </p>
                                </div>
                                <p class="text-xs text-blue-600">
                                    <i class="fas fa-info-circle mr-1"></i>
                                    Les modèles gratuits (marqués ✓) n'utilisent pas de crédits.
                                </p>
                            </div>

                            <p class="text-xs text-gray-500 mt-2">
                                <i class="fas fa-info-circle mr-1"></i>
                                Cette configuration est indépendante du pipeline d'enrichissement (Settings).
                            </p>
                        </div>

                        <!-- Graphiques à inclure -->
                        <div class="bg-indigo-50/30 border border-indigo-100 p-4 rounded-lg">
                            <label class="block text-sm font-medium text-gray-700 mb-2">
                                <i class="fas fa-chart-bar text-indigo-500 mr-1"></i>
                                Graphiques à inclure dans le rapport
                            </label>
                            <div id="chartsSelection" class="grid grid-cols-1 md:grid-cols-2 gap-2">
                                <div class="text-center text-gray-500 py-2 col-span-full">
                                    <i class="fas fa-spinner fa-spin mr-2"></i>Chargement des graphiques...
                                </div>
                            </div>
                            <div class="mt-2 flex gap-3">
                                <button type="button" onclick="AdvancedAnalysisManager.selectAllCharts()" class="text-xs text-indigo-600 hover:text-indigo-800 font-medium">Tout sélectionner</button>
                                <button type="button" onclick="AdvancedAnalysisManager.deselectAllCharts()" class="text-xs text-gray-500 hover:text-gray-700 font-medium">Tout désélectionner</button>
                            </div>
                        </div>

                        <!-- Contexte utilisateur -->
                        <div>
                            <label for="iaUserQuery" class="block text-sm font-medium text-gray-700 mb-2">
                                <i class="fas fa-pen-fancy text-indigo-500 mr-1"></i>
                                Contexte supplementaire
                                <span class="text-gray-400 font-normal">— informations, questions, liens</span>
                            </label>
                            <textarea id="iaUserQuery" rows="3"
                                class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent text-sm resize-y"
                                placeholder="Ajoutez des informations contextuelles, une question précise, ou des liens vers des articles..."></textarea>
                        </div>

                        <!-- Options avancées -->
                        <div class="bg-gray-50 p-4 rounded-lg">
                            <label class="flex items-center">
                                <input type="checkbox" id="includeSentiment" checked class="rounded border-gray-300 text-orange-600 focus:ring-orange-500">
                                <span class="ml-2 text-sm text-gray-700">Inclure l'analyse des sentiments</span>
                            </label>
                            <label class="flex items-center mt-2">
                                <input type="checkbox" id="includeSources" checked class="rounded border-gray-300 text-orange-600 focus:ring-orange-500">
                                <span class="ml-2 text-sm text-gray-700">Inclure les sources</span>
                            </label>
                            <label class="flex items-center mt-2">
                                <input type="checkbox" id="generatePDF" checked class="rounded border-gray-300 text-orange-600 focus:ring-orange-500">
                                <span class="ml-2 text-sm text-gray-700">Générer un PDF</span>
                            </label>
                        </div>

                        <!-- Bouton de génération -->
                        <button onclick="AdvancedAnalysisManager.generateIAReport()"
                                id="generateReportBtn"
                                class="w-full bg-blue-600 text-white px-4 py-3 rounded-lg hover:bg-blue-700 transition duration-200 font-semibold">
                            <i class="fas fa-magic mr-2"></i>Générer le rapport IA
                        </button>

                        <!-- Résultats de l'IA -->
                        <div id="iaReportResult" class="mt-4"></div>
                    </div>
                </div>

                <!-- Historique des analyses -->
                <div class="bg-white rounded-lg shadow-md p-6">
                    <h3 class="text-xl font-bold text-gray-800 mb-4">
                        <i class="fas fa-history text-gray-600 mr-2"></i>
                        Articles avec analyse avancée
                    </h3>
                    <div id="analyzedArticlesList" class="space-y-3">
                        <div class="text-center py-4 text-gray-500">
                            <i class="fas fa-spinner fa-spin text-xl mb-2"></i>
                            <p>Chargement...</p>
                        </div>
                    </div>
                </div>
            </div>
        `;

        ModalManager.showModal('themeManagerModal');
        this.loadAnalyzedArticles();
        this.loadThemesForIA();
        this.loadChartsForIA();
        // Attacher les listeners après que le DOM soit injecté
        setTimeout(() => this.setupRemoteProviderListeners(), 80);
    }

    static setupRemoteProviderListeners() {
        const radios = document.querySelectorAll('input[name="aiPreference"]');
        const panel  = document.getElementById('remoteProviderConfig');
        const providerSelect = document.getElementById('remoteProvider');
        if (!panel) return;

        const toggle = () => {
            const checked = document.querySelector('input[name="aiPreference"]:checked');
            if (checked && checked.value === 'remote') {
                panel.style.display = 'block';
                // Charger les modèles du provider sélectionné
                if (providerSelect) this.loadModelsForProvider(providerSelect.value);
            } else {
                panel.style.display = 'none';
            }
        };

        radios.forEach(r => r.addEventListener('change', toggle));

        // Listener changement de provider → recharger les modèles
        if (providerSelect) {
            providerSelect.addEventListener('change', () => {
                this.loadModelsForProvider(providerSelect.value);
            });
        }
    }

    static async loadModelsForProvider(providerId) {
        const modelSelect = document.getElementById('remoteModel');
        const spinner     = document.getElementById('modelLoadingSpinner');
        if (!modelSelect) return;

        if (spinner) spinner.style.display = 'inline';
        modelSelect.innerHTML = '<option value="">Découverte en cours...</option>';

        try {
            // Découverte dynamique via l'API OpenRouter (cache 1h côté serveur)
            const resp = await fetch(`/api/providers/discover-models?provider=${encodeURIComponent(providerId)}`);
            const data = await resp.json();

            if (!data.success) {
                // Fallback sur la liste statique si découverte indisponible
                const fb = await fetch(`/api/providers/free-models?provider=${encodeURIComponent(providerId)}`);
                const fbData = await fb.json();
                if (fbData.success && fbData.free_models?.length) {
                    data.free_models = fbData.free_models;
                    data.success = true;
                } else {
                    throw new Error(data.error || 'Erreur découverte modèles');
                }
            }

            const freeModels = data.free_models || [];
            let options = '';
            if (freeModels.length) {
                options += `<optgroup label="Modèles gratuits (${freeModels.length} disponibles)">`;
                freeModels.forEach(m => {
                    const id  = m.id || m;
                    const name = m.name || id;
                    const ctx = m.context_length ? ` — ${Math.round(m.context_length/1000)}k ctx` : '';
                    options += `<option value="${escapeHtml(id)}">✓ ${escapeHtml(name)}${escapeHtml(ctx)}</option>`;
                });
                options += '</optgroup>';
            }
            if (!options) options = '<option value="">Aucun modèle gratuit disponible</option>';

            modelSelect.innerHTML = options;
        } catch (err) {
            modelSelect.innerHTML = '<option value="">Erreur chargement modèles</option>';
            console.warn('[IA distante] loadModelsForProvider:', err);
        } finally {
            if (spinner) spinner.style.display = 'none';
        }
    }

    static async loadThemesForIA() {
        const container = document.getElementById('themeSelection');
        if (!container) return;

        try {
            const response = await fetch('/api/themes');
            const data = await response.json();

            if (data.themes && data.themes.length > 0) {
                container.innerHTML = data.themes.map(theme => safeHTML`
                    <label class="flex items-center">
                        <input type="checkbox" value="${theme.id}" checked
                               class="theme-checkbox rounded border-gray-300 text-orange-600 focus:ring-orange-500">
                        <span class="ml-2 text-sm text-gray-700">${theme.name}</span>
                    </label>
                `).join('');
            } else {
                container.innerHTML = safeHTML`<p class="text-gray-500 text-sm">Aucun thème disponible</p>`;
            }
        } catch (error) {
            container.innerHTML = safeHTML`<p class="text-red-500 text-sm">Erreur de chargement des thèmes</p>`;
        }
    }

    static async loadChartsForIA() {
        const container = document.getElementById('chartsSelection');
        if (!container) return;

        try {
            const response = await fetch('/api/available-charts');
            const data = await response.json();

            if (data.success && data.groups) {
                let html = '';
                const groupLabels = {
                    'Indicateurs Economiques': 'Indicateurs Économiques',
                    'Analyse RSS / Sentiments': 'Analyse RSS / Sentiments'
                };
                for (const [groupId, charts] of Object.entries(data.groups)) {
                    const label = groupLabels[groupId] || groupId;
                    html += `<div><div class="text-xs font-semibold text-indigo-600 uppercase tracking-wide mb-1">${escapeHtml(label)}</div>`;
                    charts.forEach(c => {
                        const checked = c.id === 'sentiment_timeline' ? 'checked' : '';
                        html += `<label class="flex items-start gap-2 py-1">
                            <input type="checkbox" value="${escapeHtml(c.id)}" ${checked}
                                   class="chart-checkbox rounded border-gray-300 text-indigo-600 focus:ring-indigo-500 mt-0.5">
                            <div>
                                <span class="text-sm text-gray-700">${escapeHtml(c.name)}</span>
                                <span class="block text-xs text-gray-400">${escapeHtml(c.description || '')}</span>
                            </div>
                        </label>`;
                    });
                    html += '</div>';
                }
                container.innerHTML = html || '<p class="text-gray-500 text-sm col-span-full">Aucun graphique disponible</p>';
            } else {
                container.innerHTML = '<p class="text-gray-500 text-sm col-span-full">Aucun graphique disponible</p>';
            }
        } catch (error) {
            console.warn('[IA] Erreur chargement graphiques:', error);
            container.innerHTML = '<p class="text-red-500 text-sm col-span-full">Erreur de chargement des graphiques</p>';
        }
    }

    static selectAllCharts() {
        document.querySelectorAll('.chart-checkbox').forEach(cb => cb.checked = true);
    }

    static deselectAllCharts() {
        document.querySelectorAll('.chart-checkbox').forEach(cb => cb.checked = false);
    }

    static async generateIAReport() {
        const btn = document.getElementById('generateReportBtn');
        const resultDiv = document.getElementById('iaReportResult');

        btn.disabled = true;
        btn.innerHTML = safeHTML`<i class="fas fa-spinner fa-spin mr-2"></i>Génération en cours...`;
        resultDiv.innerHTML = safeHTML`<div class="text-blue-600 text-sm">📄 L'IA analyse les articles et génère le rapport...</div>`;

        try {
            const reportType = document.getElementById('reportType').value;
            const startDate = document.getElementById('startDate').value;
            const endDate = document.getElementById('endDate').value;
            const includeSentiment = document.getElementById('includeSentiment').checked;
            const includeSources = document.getElementById('includeSources').checked;
            const generatePDF = document.getElementById('generatePDF').checked;

            // Récupérer le choix IA (local ou distant)
            const aiPreferenceRadio = document.querySelector('input[name="aiPreference"]:checked');
            const aiPreference = aiPreferenceRadio ? aiPreferenceRadio.value : 'local';

            // Récupérer provider et modèle si IA distante
            const providerSelect  = document.getElementById('remoteProvider');
            const modelSelect     = document.getElementById('remoteModel');
            const customModelInput = document.getElementById('customModel');
            const provider = (aiPreference === 'remote' && providerSelect) ? providerSelect.value : 'openrouter';
            // Le champ personnalisé a priorité sur le menu déroulant
            const customModelVal = customModelInput ? customModelInput.value.trim() : '';
            const model = (aiPreference === 'remote')
                ? (customModelVal || (modelSelect ? modelSelect.value : ''))
                : '';

            const selectedThemes = Array.from(document.querySelectorAll('.theme-checkbox:checked'))
                .map(cb => cb.value);

            const selectedCharts = Array.from(document.querySelectorAll('.chart-checkbox:checked'))
                .map(cb => cb.value);

            const userQueryEl = document.getElementById('iaUserQuery');
            const userQuery = userQueryEl ? userQueryEl.value.trim() : '';

            const requestData = {
                report_type: reportType,
                query: userQuery || `Analyse ${reportType} des actualités géopolitiques récentes`,
                start_date: startDate,
                end_date: endDate,
                themes: selectedThemes,
                selected_charts: selectedCharts,
                include_sentiment: includeSentiment,
                include_sources: includeSources,
                generate_pdf: generatePDF,
                ai_preference: aiPreference,
                provider: provider,
                model: model
            };

            const response = await fetch('/api/generate-deep-analysis', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(requestData)
            });

            const data = await response.json();

            if (data.success) {
                this.displayIAReportResults(data, resultDiv, generatePDF);
                // CORRECTION: Recharger les articles analysés après génération du rapport
                this.loadAnalyzedArticles();
            } else {
                resultDiv.innerHTML = safeHTML`
                    <div class="bg-red-50 border border-red-200 rounded-lg p-4">
                        <p class="text-red-800 font-semibold">❌ Erreur lors de la génération</p>
                        <p class="text-red-600 text-sm mt-1">${data.error || 'Erreur inconnue'}</p>
                    </div>
                `;
            }

        } catch (error) {
            resultDiv.innerHTML = safeHTML`
                <div class="bg-red-50 border border-red-200 rounded-lg p-4">
                    <p class="text-red-800 font-semibold">❌ Erreur réseau</p>
                    <p class="text-red-600 text-sm mt-1">${error.message}</p>
                </div>
            `;
        } finally {
            btn.disabled = false;
            btn.innerHTML = safeHTML`<i class="fas fa-magic mr-2"></i>Générer le rapport IA`;
        }
    }

    static displayIAReportResults(data, container, generatePDF) {
        // Echapper toutes les valeurs provenant de l'API
        const reportType = escapeHtml(String(data.report_type || ''));
        const articlesAnalyzed = escapeHtml(String(data.articles_analyzed ?? 0));
        const themesCovered = escapeHtml(String(data.themes_covered?.join(', ') || 'Tous'));
        const period = escapeHtml(String(data.period || ''));

        // Fragment conditionnel : mode IA (classes CSS et labels sont des constantes, pas de données utilisateur)
        let aiModeHtml = '';
        if (data.ai_preference) {
            const isRemote = data.ai_preference === 'remote';
            const badgeClass = isRemote ? 'bg-blue-100 text-blue-800' : 'bg-purple-100 text-purple-800';
            const badgeLabel = isRemote ? 'IA Distante 🌐' : 'IA Locale 💻';
            aiModeHtml = `<p><strong>Mode IA:</strong> <span class="px-2 py-1 rounded text-xs ${badgeClass}">${badgeLabel}</span></p>`;
        }

        // Fragment conditionnel : état LLM
        let llamaStatusHtml = '';
        if (data.llama_status) {
            const stateClass = data.llama_status.success ? 'bg-green-100 text-green-800' : 'bg-yellow-100 text-yellow-800';
            const stateLabel = data.llama_status.success ? 'Réussi' : 'Mode dégradé';
            const ragStatus = data.llama_status.rag_enabled ? '✅ Actif' : '❌ Inactif';
            llamaStatusHtml = `
                <p><strong>État:</strong> <span class="px-2 py-1 rounded text-xs ${stateClass}">${stateLabel}</span></p>
                <p><strong>RAG:</strong> ${ragStatus}</p>`;
        }

        // Section PDF (structure statique, pas de données utilisateur)
        let pdfSection = '';
        if (generatePDF && data.analysis_html) {
            pdfSection = `
            <div class="bg-blue-50 border border-blue-200 rounded-lg p-4">
                <h4 class="font-semibold text-blue-800 mb-2">📄 Générer le PDF</h4>
                <p class="text-blue-600 text-sm mb-3">Cliquez pour générer et télécharger le rapport PDF.</p>
                <button id="pdfGenerateBtn"
                        class="inline-flex items-center bg-blue-600 text-white px-4 py-2 rounded-lg hover:bg-blue-700 transition duration-200">
                    <i class="fas fa-download mr-2"></i>Générer le PDF
                </button>
            </div>`;
        }

        // Injection HTML finale : toutes les valeurs utilisateur sont déjà échappées
        container.innerHTML = `
        <div class="space-y-4">
            <div class="bg-green-50 border border-green-200 rounded-lg p-4">
                <p class="text-green-800 font-semibold">✅ Rapport généré avec succès !</p>
            </div>

            <div class="bg-white border border-gray-200 rounded-lg p-4">
                <h4 class="font-semibold text-gray-800 mb-3">📋 Résumé du rapport</h4>
                <div class="space-y-2 text-sm">
                    <p><strong>Type:</strong> ${reportType}</p>
                    <p><strong>Articles analysés:</strong> ${articlesAnalyzed}</p>
                    <p><strong>Thèmes couverts:</strong> ${themesCovered}</p>
                    <p><strong>Période:</strong> ${period}</p>
                    ${aiModeHtml}
                    ${llamaStatusHtml}
                </div>
            </div>

            <div class="bg-gray-50 border border-gray-200 rounded-lg p-4">
                <h4 class="font-semibold text-gray-800 mb-3">🧠 Analyse IA</h4>
                <div class="prose prose-sm max-w-none" id="analysisContent">
                    <p class="text-gray-600">Chargement...</p>
                </div>
            </div>

            ${pdfSection}
        </div>
        `;

        // Injecter le HTML d'analyse de maniere securisee via DOM
        const analysisEl = document.getElementById('analysisContent');
        if (analysisEl && data.analysis_html) {
            // Sanitizer : ne garder que les tags HTML de mise en forme
            const sanitized = data.analysis_html
                .replace(/<script[\s\S]*?<\/script>/gi, '')
                .replace(/on\w+\s*=\s*"[^"]*"/gi, '')
                .replace(/on\w+\s*=\s*'[^']*'/gi, '')
                .replace(/javascript\s*:/gi, '')
                .replace(/<iframe[\s\S]*?<\/iframe>/gi, '')
                .replace(/<object[\s\S]*?<\/object>/gi, '')
                .replace(/<embed[\s\S]*?>/gi, '')
                .replace(/<link[\s\S]*?>/gi, '');
            analysisEl.innerHTML = sanitized;
        } else if (analysisEl) {
            analysisEl.innerHTML = '<p class="text-gray-600">Aucune analyse disponible</p>';
        }

        // Attacher l'événement au bouton PDF après injection du HTML
        if (generatePDF && data.analysis_html) {
            setTimeout(() => {
                const pdfBtn = document.getElementById('pdfGenerateBtn');
                if (pdfBtn) {
                    pdfBtn.addEventListener('click', () => {
                        AdvancedAnalysisManager.generatePDFFromAnalysis(data.report_type, data.analysis_html);
                    });
                }
            }, 100);
        }
    }

    static generatePDFFromAnalysis(reportType, htmlContent) {
        // Impression du navigateur (static/js/report_print.js) : plus de PDF fabriqué par le serveur
        if (window.GeopolReportPrint) {
            GeopolReportPrint.printHtml(htmlContent, `GEOPOL — Rapport ${reportType} — ${new Date().toISOString().slice(0, 10)}`, 'fr');
        } else {
            alert("Export PDF indisponible : rechargez la page.");
        }
    }

    static async loadAnalyzedArticles() {
        const container = document.getElementById('analyzedArticlesList');
        if (!container) return;

        try {
            // CORRECTION: Ajout du cache-busting avec timestamp pour forcer le rafraîchissement
            const timestamp = new Date().getTime();
            const response = await fetch(`/api/analyzed-articles?limit=30&_t=${timestamp}`);

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const articles = await response.json();

            console.log('📊 Articles analysés chargés:', articles);

            if (articles && articles.length > 0) {
                container.innerHTML = articles.map(article => {
                    // Limiter la longueur du contenu pour l'affichage
                    const contentPreview = article.content
                        ? escapeHtml(Formatters.stripHtml(article.content).substring(0, 150) + (article.content.length > 150 ? '...' : ''))
                        : 'Pas de contenu disponible';

                    // Déterminer le statut d'analyse
                    const isAnalyzed = article.analysis_status === 'analyzed';
                    const statusBadge = isAnalyzed 
                        ? '<span class="px-2 py-1 rounded bg-green-100 text-green-800 text-xs"><i class="fas fa-check-circle mr-1"></i>Analysé</span>'
                        : '<span class="px-2 py-1 rounded bg-yellow-100 text-yellow-800 text-xs"><i class="fas fa-clock mr-1"></i>En attente</span>';

                    return `
                    <div class="bg-gray-50 border border-gray-200 rounded-lg p-4 hover:bg-gray-100 transition-colors ${!isAnalyzed ? 'opacity-75' : ''}">
                        <div class="flex justify-between items-start mb-2">
                            <h4 class="font-semibold text-gray-800 text-sm flex-1">${escapeHtml(article.title || 'Sans titre')}</h4>
                            <span class="text-xs text-gray-500 ml-2">${article.pub_date ? new Date(article.pub_date).toLocaleDateString('fr-FR') : 'Date inconnue'}</span>
                        </div>
                        <p class="text-gray-600 text-xs mb-3">${contentPreview}</p>
                        <div class="flex items-center justify-between text-xs">
                            <div class="flex items-center space-x-3">
                                ${statusBadge}
                                ${isAnalyzed ? `
                                    <span class="px-2 py-1 rounded ${this.getSentimentBadge(article.sentiment_type)}">
                                        ${escapeHtml(article.sentiment_type || 'neutral')}
                                    </span>
                                ` : ''}
                                ${isAnalyzed && article.bayesian_confidence ? `
                                    <span class="text-purple-600">
                                        <i class="fas fa-brain mr-1"></i>
                                        ${(article.bayesian_confidence * 100).toFixed(1)}%
                                    </span>
                                ` : ''}
                                ${isAnalyzed && article.corroboration_count > 0 ? `
                                    <span class="text-blue-600">
                                        <i class="fas fa-link mr-1"></i>
                                        ${article.corroboration_count}
                                    </span>
                                ` : ''}
                            </div>
                        </div>
                    </div>`;
                }).join('');
            } else {
                container.innerHTML = safeHTML`
                    <div class="text-center py-8 text-gray-500">
                        <i class="fas fa-inbox text-3xl mb-3"></i>
                        <p>Aucun article analysé pour le moment</p>
                        <p class="text-xs mt-2">Les articles seront affichés ici après analyse</p>
                    </div>
                `;
            }
        } catch (error) {
            console.error('Erreur chargement articles analysés:', error);
            container.innerHTML = safeHTML`
                <div class="text-center py-8 text-red-500">
                    <i class="fas fa-exclamation-triangle text-2xl mb-2"></i>
                    <p>Erreur lors du chargement</p>
                </div>
            `;
        }
    }

    static getSentimentBadge(sentiment) {
        switch (sentiment) {
            case 'positive': return 'bg-green-100 text-green-800';
            case 'negative': return 'bg-red-100 text-red-800';
            default: return 'bg-gray-100 text-gray-800';
        }
    }

    static showAlert(container, message, type = 'info') {
        // Classes Tailwind statiques pour eviter problemes de compilation
        const alertStyles = {
            success: 'bg-green-50 border-green-200 text-green-800',
            error: 'bg-red-50 border-red-200 text-red-800',
            info: 'bg-blue-50 border-blue-200 text-blue-800'
        };
        const style = alertStyles[type] || alertStyles.info;
        const [bgClass, borderClass, textClass] = style.split(' ');

        container.innerHTML = safeHTML`
            <div class="mt-3 ${bgClass} border ${borderClass} rounded-lg p-3 text-sm">
                <p class="${textClass}">${message}</p>
            </div>
        `;
    }
}

// Initialisation
document.addEventListener('DOMContentLoaded', function () {
    window.AdvancedAnalysisManager = AdvancedAnalysisManager;
    console.log('✅ AdvancedAnalysisManager initialisé pour Analyses Avancées');
});