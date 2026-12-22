// static/js/settings.js - VERSION CORRIGÉE AVEC APPRENTISSAGE ACTIF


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

class SettingsManager {
    static showSettings() {
        const modal = document.getElementById('themeManagerModal');
        const content = document.getElementById('themeManagerContent');
        const title = document.getElementById('modalTitle');

        if (!modal || !content || !title) return;

        title.textContent = 'Paramètres';

        content.innerHTML = safeHTML`
            <div class="max-w-2xl mx-auto">
                <div class="space-y-6">
                    <!-- Configuration des flux RSS -->
                    <div class="bg-white border border-gray-300 p-4 rounded-lg">
                        <div class="flex items-center justify-between mb-3">
                            <h4 class="font-semibold text-black">Flux RSS configurés</h4>
                            <button id="resetFeedsBtn" class="bg-gray-600 text-white px-3 py-1 rounded text-xs hover:bg-gray-700 transition">
                                <i class="fas fa-undo mr-1"></i>Réinitialiser
                            </button>
                        </div>
                        <div id="feeds-list" class="space-y-2 max-h-64 overflow-y-auto mb-3 bg-white">
                            <div class="text-center text-gray-700 py-3">
                                <i class="fas fa-spinner fa-spin"></i> Chargement des flux...
                            </div>
                        </div>
                        <button id="addFeedBtn" class="mt-2 bg-green-600 text-white px-4 py-2 rounded-lg hover:bg-green-700 text-sm transition duration-200 w-full">
                            <i class="fas fa-plus mr-2"></i>Ajouter un flux RSS
                        </button>
                    </div>

                    <!-- Gestion des Clés API -->
                    <div class="bg-white border border-indigo-200 border-l-4 border-l-indigo-500 p-4 rounded-lg">
                        <h4 class="font-semibold text-black mb-3">
                            🔑 Gestion des Clés API
                        </h4>
                        <p class="text-sm text-gray-800 mb-3">
                            Configurez vos clés API pour accéder aux services externes (ACLED, YouTube, etc.)
                        </p>

                        <!-- Liste des services supportés -->
                        <div id="api-services-list" class="space-y-2 mb-3">
                            <div class="text-center text-gray-700 py-2">
                                <i class="fas fa-spinner fa-spin"></i> Chargement...
                            </div>
                        </div>

                        <button onclick="SettingsManager.showApiKeyManager()"
                                class="w-full bg-indigo-600 text-white px-4 py-2 rounded-lg hover:bg-indigo-700 text-sm transition duration-200">
                            <i class="fas fa-key mr-2"></i>Gérer les clés API
                        </button>
                    </div>

                    <!-- Actions système -->
                    <div class="bg-white border border-gray-300 p-4 rounded-lg">
                        <h4 class="font-semibold text-black mb-3">Actions système</h4>
                        <div class="space-y-2">
                            <button id="clearDatabaseBtn" class="w-full bg-red-600 text-white px-4 py-2 rounded-lg hover:bg-red-700 text-sm transition duration-200">
                                <i class="fas fa-trash mr-2"></i>Vider la base de données
                            </button>
                            <button id="exportDataBtn" class="w-full bg-blue-600 text-white px-4 py-2 rounded-lg hover:bg-blue-700 text-sm transition duration-200">
                                <i class="fas fa-download mr-2"></i>Exporter les données
                            </button>
                        </div>
                    </div>
                    
                    <!-- Gestion des Thèmes -->
                    <div class="bg-white border border-indigo-200 border-l-4 border-l-indigo-500 p-4 rounded-lg">
                        <h4 class="font-semibold text-black mb-2">
                            🏷️ Gestion des Thèmes
                        </h4>
                        <p class="text-sm text-gray-800 mb-3">
                            Créez et gérez les thèmes utilisés pour classifier et filtrer les articles.
                        </p>
                        <button onclick="if(typeof ThemeManager !== 'undefined'){ThemeManager.loadThemes();}else{console.error('ThemeManager non disponible');}"
                                class="w-full bg-indigo-600 text-white px-4 py-2 rounded-lg hover:bg-indigo-700 text-sm transition duration-200">
                            <i class="fas fa-tags mr-2"></i>Gérer les thèmes
                        </button>
                    </div>

                    <!-- Apprentissage Continu - VERSION AMÉLIORÉE -->
                    <div class="bg-white border border-purple-200 border-l-4 border-l-purple-500 p-4 rounded-lg">
                        <div class="flex items-start justify-between">
                            <div>
                                <h4 class="font-semibold text-black mb-2">
                                    🧠 Apprentissage Continu
                                </h4>
                                <p class="text-sm text-gray-600 mb-3">
                                    Le système s'améliore automatiquement grâce aux corrections et feedbacks.
                                </p>
                            </div>
                            <div id="learning-status-badge" class="learning-status-indicator">
                                <i class="fas fa-spinner fa-spin text-gray-400"></i>
                            </div>
                        </div>
                        
                        <!-- Statistiques rapides -->
                        <div id="learning-quick-stats" class="grid grid-cols-3 gap-2 mb-3 text-xs">
                            <div class="bg-white p-2 rounded text-center">
                                <div class="text-gray-500">Total</div>
                                <div class="font-bold text-blue-600" id="quick-total">-</div>
                            </div>
                            <div class="bg-white p-2 rounded text-center">
                                <div class="text-gray-500">Traité</div>
                                <div class="font-bold text-green-600" id="quick-processed">-</div>
                            </div>
                            <div class="bg-white p-2 rounded text-center">
                                <div class="text-gray-500">En attente</div>
                                <div class="font-bold text-yellow-600" id="quick-pending">-</div>
                            </div>
                        </div>
                        
                        <!-- Boutons d'action -->
                        <div class="space-y-2">
                            <button onclick="SettingsManager.showContinuousLearningPanel()" 
                                    class="w-full bg-purple-600 text-white px-4 py-2 rounded-lg hover:bg-purple-700 text-sm transition duration-200">
                                <i class="fas fa-chart-line mr-2"></i>Tableau de bord d'apprentissage
                            </button>
                            
                            <button onclick="SettingsManager.triggerLearningSession()" 
                                    id="triggerLearningBtn"
                                    class="w-full bg-indigo-600 text-white px-4 py-2 rounded-lg hover:bg-indigo-700 text-sm transition duration-200">
                                <i class="fas fa-play mr-2"></i>Forcer une session d'apprentissage
                            </button>
                            
                            <button onclick="SettingsManager.refreshLearningStatus()" 
                                    class="w-full bg-gray-600 text-white px-4 py-2 rounded-lg hover:bg-gray-700 text-sm transition duration-200">
                                <i class="fas fa-sync mr-2"></i>Rafraîchir le statut
                            </button>
                        </div>
                    </div>

                    <!-- Configuration Email - NOUVEAU -->
                    <div class="bg-gradient-to-r from-blue-50 to-cyan-50 border-l-4 border-blue-500 p-4 rounded-lg">
                        <h4 class="font-semibold text-gray-800 mb-2">
                            📧 Configuration Email
                        </h4>
                        <p class="text-sm text-gray-600 mb-3">
                            Configurez votre adresse email pour recevoir des alertes et rapports programmés.
                        </p>

                        <!-- Statut de la configuration -->
                        <div id="email-config-status" class="mb-3 p-2 bg-white rounded text-sm">
                            <div class="flex items-center justify-between">
                                <span class="text-gray-600">Statut:</span>
                                <span id="email-status-badge" class="text-gray-400">
                                    <i class="fas fa-spinner fa-spin"></i> Chargement...
                                </span>
                            </div>
                        </div>

                        <!-- Bouton de configuration -->
                        <button onclick="SettingsManager.showEmailConfiguration()"
                                class="w-full bg-blue-600 text-white px-4 py-2 rounded-lg hover:bg-blue-700 text-sm transition duration-200">
                            <i class="fas fa-envelope mr-2"></i>Configurer l'email
                        </button>

                        <!-- Bouton de test (si configuré) -->
                        <button onclick="SettingsManager.testEmailConfiguration()"
                                id="test-email-btn"
                                style="display: none;"
                                class="w-full mt-2 bg-cyan-600 text-white px-4 py-2 rounded-lg hover:bg-cyan-700 text-sm transition duration-200">
                            <i class="fas fa-paper-plane mr-2"></i>Envoyer un email de test
                        </button>
                    </div>
                </div>
            </div>
        `;

        this.setupSettingsEventListeners();

        // Charger les flux RSS
        this.loadFeeds();

        // Charger le statut de l'apprentissage
        this.refreshLearningStatus();

        // Charger les services API
        this.loadApiServices();

        // Charger le statut de l'email
        this.loadEmailStatus();

        ModalManager.showModal('themeManagerModal');
    }

    static setupSettingsEventListeners() {
        // Gestion des flux RSS
        const resetFeedsBtn = document.getElementById('resetFeedsBtn');
        if (resetFeedsBtn) {
            resetFeedsBtn.addEventListener('click', this.resetFeeds.bind(this));
        }

        const addFeedBtn = document.getElementById('addFeedBtn');
        if (addFeedBtn) {
            addFeedBtn.addEventListener('click', this.showAddFeedForm.bind(this));
        }

        // Actions système
        const clearDbBtn = document.getElementById('clearDatabaseBtn');
        if (clearDbBtn) {
            clearDbBtn.addEventListener('click', this.clearDatabase.bind(this));
        }

        const exportBtn = document.getElementById('exportDataBtn');
        if (exportBtn) {
            exportBtn.addEventListener('click', this.exportData.bind(this));
        }
    }

    // ============================================================
    // MÉTHODES DE GESTION DES FLUX RSS - NOUVELLES
    // ============================================================

    static async loadFeeds() {
        console.log('📡 Chargement des flux RSS...');

        const container = document.getElementById('feeds-list');
        if (!container) return;

        try {
            const response = await fetch('/api/feeds');
            const data = await response.json();

            if (data.success && data.feeds && data.feeds.length > 0) {
                container.innerHTML = data.feeds.map(feed => {
                    // Classes Tailwind statiques
                    const borderClass = feed.enabled ? 'border-green-300' : 'border-gray-300';
                    const iconClass = feed.enabled ? 'fa-check-circle text-green-600' : 'fa-times-circle text-gray-400';
                    const toggleBtnClass = feed.enabled
                        ? 'text-yellow-600 hover:text-yellow-800 hover:bg-yellow-50'
                        : 'text-green-600 hover:text-green-800 hover:bg-green-50';
                    const toggleIcon = feed.enabled ? 'fa-pause' : 'fa-play';
                    const toggleTitle = feed.enabled ? 'Désactiver' : 'Activer';

                    return `
                    <div class="feed-card bg-white p-3 rounded border ${borderClass} hover:shadow-md transition">
                        <div class="flex items-start justify-between">
                            <div class="flex-1">
                                <div class="flex items-center gap-2 mb-1">
                                    <i class="fas ${iconClass}"></i>
                                    <span class="feed-name font-medium">${escapeHtml(feed.name)}</span>
                                    ${feed.is_default ? '<span class="text-xs bg-blue-100 text-blue-800 px-2 py-0.5 rounded">Défaut</span>' : ''}
                                </div>
                                <div class="feed-url text-xs truncate">${escapeHtml(feed.url)}</div>
                                <div class="flex gap-2 mt-1">
                                    <span class="feed-badge text-xs px-2 py-0.5 rounded">${escapeHtml(feed.category)}</span>
                                    <span class="feed-badge text-xs px-2 py-0.5 rounded">${escapeHtml(feed.language)}</span>
                                    <span class="feed-badge text-xs px-2 py-0.5 rounded">${escapeHtml(feed.quality)}</span>
                                    <span class="feed-badge text-xs px-2 py-0.5 rounded" title="${feed.bloc ? 'Bloc de l\'institution' : 'Pays de l\'édition'}">${feed.bloc ? 'bloc ' + escapeHtml(feed.bloc) : (feed.country ? escapeHtml(feed.country) : 'pays ?')}</span>
                                </div>
                            </div>
                            <div class="flex flex-col gap-1 ml-2">
                                <button onclick="SettingsManager.editFeed(${feed.id})"
                                        class="text-blue-600 hover:text-blue-800 text-xs px-2 py-1 rounded hover:bg-blue-50" title="Modifier">
                                    <i class="fas fa-edit"></i>
                                </button>
                                <button onclick="SettingsManager.toggleFeedEnabled(${feed.id}, ${!feed.enabled})"
                                        class="${toggleBtnClass} text-xs px-2 py-1 rounded" title="${escapeHtml(toggleTitle)}">
                                    <i class="fas ${toggleIcon}"></i>
                                </button>
                                ${!feed.is_default ? `
                                <button onclick="SettingsManager.deleteFeed(${feed.id})"
                                        class="text-red-600 hover:text-red-800 text-xs px-2 py-1 rounded hover:bg-red-50" title="Supprimer">
                                    <i class="fas fa-trash"></i>
                                </button>
                                ` : ''}
                            </div>
                        </div>
                    </div>
                `}).join('');
            } else {
                container.innerHTML = safeHTML`
                    <div class="text-center py-6 bg-white rounded">
                        <i class="fas fa-inbox text-3xl mb-2 text-gray-600"></i>
                        <p class="text-sm text-gray-900 font-medium">Aucun flux RSS configuré</p>
                        <p class="text-xs mt-1 text-gray-700">Cliquez sur "Ajouter un flux RSS" pour commencer</p>
                    </div>
                `;
            }
        } catch (error) {
            console.error('❌ Erreur chargement flux RSS:', error);
            container.innerHTML = safeHTML`
                <div class="text-center py-6 bg-white rounded">
                    <i class="fas fa-exclamation-triangle text-3xl mb-2 text-red-600"></i>
                    <p class="text-sm font-medium text-red-700">Erreur de chargement</p>
                    <p class="text-xs mt-1 text-red-600">${error.message}</p>
                </div>
            `;
        }
    }

    static async resetFeeds() {
        if (!confirm('Êtes-vous sûr de vouloir réinitialiser tous les flux aux valeurs par défaut ? Les flux personnalisés seront supprimés.')) {
            return;
        }

        console.log('🔄 Réinitialisation des flux RSS...');

        try {
            const response = await fetch('/api/feeds/reset', {
                method: 'POST'
            });

            const data = await response.json();

            if (data.success) {
                this.showMessage(`✅ Flux réinitialisés avec succès ! ${data.count} flux restaurés.`, 'success');
                await this.loadFeeds();
            } else {
                throw new Error(data.error || 'Erreur de réinitialisation');
            }
        } catch (error) {
            console.error('❌ Erreur réinitialisation:', error);
            this.showMessage('❌ Erreur: ' + error.message, 'error');
        }
    }

    static async showAddFeedForm() {
        console.log('➕ Affichage formulaire ajout flux...');

        const modal = document.getElementById('themeManagerModal');
        const content = document.getElementById('themeManagerContent');
        const title = document.getElementById('modalTitle');

        if (!modal || !content || !title) return;

        title.textContent = 'Ajouter un flux RSS';

        content.innerHTML = safeHTML`
            <div class="max-w-2xl mx-auto">
                <div class="mb-6">
                    <button onclick="SettingsManager.showSettings()" class="text-indigo-600 hover:text-indigo-800 text-sm">
                        <i class="fas fa-arrow-left mr-1"></i> Retour aux paramètres
                    </button>
                </div>

                <div class="bg-white rounded-lg border border-gray-300 p-6">
                    <form id="add-feed-form" class="space-y-4">
                        <div>
                            <label for="feed-name" class="block text-sm font-medium text-gray-700 mb-1">
                                Nom du flux <span class="text-red-500">*</span>
                            </label>
                            <input type="text" id="feed-name" name="name" required
                                   placeholder="Ex: Le Monde - International"
                                   class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                        </div>

                        <div>
                            <label for="feed-url" class="block text-sm font-medium text-gray-700 mb-1">
                                URL du flux RSS <span class="text-red-500">*</span>
                            </label>
                            <input type="url" id="feed-url" name="url" required
                                   placeholder="https://example.com/rss"
                                   class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                        </div>

                        <div class="grid grid-cols-3 gap-4">
                            <div>
                                <label for="feed-category" class="block text-sm font-medium text-gray-700 mb-1">
                                    Catégorie
                                </label>
                                <select id="feed-category" name="category"
                                        class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                    <option value="general">Général</option>
                                    <option value="politics">Politique</option>
                                    <option value="economy">Économie</option>
                                    <option value="security">Sécurité</option>
                                    <option value="technology">Technologie</option>
                                    <option value="environment">Environnement</option>
                                </select>
                            </div>

                            <div>
                                <label for="feed-quality" class="block text-sm font-medium text-gray-700 mb-1">
                                    Qualité
                                </label>
                                <select id="feed-quality" name="quality"
                                        class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                    <option value="low">Faible</option>
                                    <option value="medium" selected>Moyenne</option>
                                    <option value="high">Haute</option>
                                </select>
                            </div>

                            <div>
                                <label for="feed-language" class="block text-sm font-medium text-gray-700 mb-1">
                                    Langue
                                </label>
                                <select id="feed-language" name="language"
                                        class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                    <option value="fr" selected>Français</option>
                                    <option value="en">Anglais</option>
                                    <option value="es">Espagnol</option>
                                    <option value="de">Allemand</option>
                                    <option value="ar">Arabe</option>
                                    <option value="zh">Chinois</option>
                                </select>
                            </div>

                            <div>
                                <label for="feed-country" class="block text-sm font-medium text-gray-700 mb-1">
                                    Pays de l'édition (code ISO)
                                </label>
                                <input type="text" id="feed-country" name="country" maxlength="2"
                                       placeholder="FR, GB, QA... (vide : non renseigné)"
                                       class="w-full px-3 py-2 border border-gray-300 rounded-lg uppercase focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                            </div>

                            <div>
                                <label for="feed-bloc" class="block text-sm font-medium text-gray-700 mb-1">
                                    Bloc de l'institution (flux institutionnel, sans pays)
                                </label>
                                <select id="feed-bloc" name="bloc" data-selected=""
                                        class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                    <option value="">— aucun —</option>
                                </select>
                            </div>
                        </div>

                        <div class="flex space-x-3 pt-4">
                            <button type="submit"
                                    class="flex-1 bg-green-600 hover:bg-green-700 text-white px-4 py-2 rounded-lg transition">
                                <i class="fas fa-plus mr-2"></i>Ajouter le flux
                            </button>
                            <button type="button" onclick="SettingsManager.showSettings()"
                                    class="bg-gray-600 hover:bg-gray-700 text-white px-4 py-2 rounded-lg transition">
                                Annuler
                            </button>
                        </div>
                    </form>
                </div>
            </div>
        `;

        // Ajouter l'event listener au formulaire
        await this.fillBlocOptions();
        const form = document.getElementById('add-feed-form');
        if (form) {
            form.addEventListener('submit', async (e) => {
                e.preventDefault();
                await this.saveFeed();
            });
        }
    }

    static async fillBlocOptions() {
        // Blocs connus (référence des blocs) : un flux institutionnel porte le bloc de son institution, sans pays
        const select = document.getElementById('feed-bloc');
        if (!select) return;
        try {
            const response = await fetch('/api/feeds/blocs');
            const data = await response.json();
            (data.blocs || []).forEach(b => {
                const option = document.createElement('option');
                option.value = b.code;
                option.textContent = `${b.code} — ${b.label}`;
                select.appendChild(option);
            });
        } catch (error) {
            console.warn('Blocs indisponibles :', error);
        }
        select.value = select.dataset.selected || '';
    }

    static async saveFeed(feedId = null) {
        console.log(`💾 Sauvegarde flux RSS${feedId ? ' (modification)' : ' (nouveau)'}...`);

        try {
            const name = document.getElementById('feed-name').value.trim();
            const url = document.getElementById('feed-url').value.trim();
            const category = document.getElementById('feed-category').value;
            const quality = document.getElementById('feed-quality').value;
            const language = document.getElementById('feed-language').value;
            const countryInput = document.getElementById('feed-country');
            const country = countryInput ? countryInput.value.trim().toUpperCase() : '';

            if (!name || !url) {
                throw new Error('Le nom et l\'URL sont requis');
            }
            if (country && !/^[A-Z]{2}$/.test(country)) {
                throw new Error('Pays : code ISO à deux lettres (FR, GB, QA...), ou vide');
            }
            const blocSelect = document.getElementById('feed-bloc');
            const bloc = blocSelect ? blocSelect.value : '';
            if (bloc && country) {
                throw new Error('Un flux institutionnel porte un bloc, pas de pays : vider le pays');
            }

            const feedData = { name, url, category, quality, language, country };
            if (blocSelect) {
                feedData.bloc = bloc;
            }

            const endpoint = feedId ? `/api/feeds/${feedId}` : '/api/feeds';
            const method = feedId ? 'PUT' : 'POST';

            const response = await fetch(endpoint, {
                method: method,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(feedData)
            });

            const data = await response.json();

            if (data.success) {
                this.showMessage(`✅ Flux ${feedId ? 'modifié' : 'ajouté'} avec succès !`, 'success');
                this.showSettings();
                await this.loadFeeds();
            } else {
                throw new Error(data.error || 'Erreur de sauvegarde');
            }
        } catch (error) {
            console.error('❌ Erreur sauvegarde:', error);
            this.showMessage('❌ Erreur: ' + error.message, 'error');
        }
    }

    static async editFeed(feedId) {
        console.log(`✏️ Modification flux RSS #${feedId}...`);

        try {
            // Récupérer les infos du flux
            const response = await fetch('/api/feeds');
            const data = await response.json();

            if (!data.success) throw new Error('Impossible de charger les flux');

            const feed = data.feeds.find(f => f.id === feedId);
            if (!feed) throw new Error('Flux non trouvé');

            const modal = document.getElementById('themeManagerModal');
            const content = document.getElementById('themeManagerContent');
            const title = document.getElementById('modalTitle');

            if (!modal || !content || !title) return;

            title.textContent = 'Modifier le flux RSS';

            content.innerHTML = safeHTML`
                <div class="max-w-2xl mx-auto">
                    <div class="mb-6">
                        <button onclick="SettingsManager.showSettings()" class="text-indigo-600 hover:text-indigo-800 text-sm">
                            <i class="fas fa-arrow-left mr-1"></i> Retour aux paramètres
                        </button>
                    </div>

                    <div class="bg-white rounded-lg border border-gray-300 p-6">
                        <form id="edit-feed-form" class="space-y-4">
                            <div>
                                <label for="feed-name" class="block text-sm font-medium text-gray-700 mb-1">
                                    Nom du flux <span class="text-red-500">*</span>
                                </label>
                                <input type="text" id="feed-name" name="name" required value="${feed.name}"
                                       placeholder="Ex: Le Monde - International"
                                       class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                            </div>

                            <div>
                                <label for="feed-url" class="block text-sm font-medium text-gray-700 mb-1">
                                    URL du flux RSS <span class="text-red-500">*</span>
                                </label>
                                <input type="url" id="feed-url" name="url" required value="${feed.url}"
                                       placeholder="https://example.com/rss"
                                       class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                            </div>

                            <div class="grid grid-cols-3 gap-4">
                                <div>
                                    <label for="feed-category" class="block text-sm font-medium text-gray-700 mb-1">
                                        Catégorie
                                    </label>
                                    <select id="feed-category" name="category"
                                            class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                        <option value="general" ${feed.category === 'general' ? 'selected' : ''}>Général</option>
                                        <option value="politics" ${feed.category === 'politics' ? 'selected' : ''}>Politique</option>
                                        <option value="economy" ${feed.category === 'economy' ? 'selected' : ''}>Économie</option>
                                        <option value="security" ${feed.category === 'security' ? 'selected' : ''}>Sécurité</option>
                                        <option value="technology" ${feed.category === 'technology' ? 'selected' : ''}>Technologie</option>
                                        <option value="environment" ${feed.category === 'environment' ? 'selected' : ''}>Environnement</option>
                                    </select>
                                </div>

                                <div>
                                    <label for="feed-quality" class="block text-sm font-medium text-gray-700 mb-1">
                                        Qualité
                                    </label>
                                    <select id="feed-quality" name="quality"
                                            class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                        <option value="low" ${feed.quality === 'low' ? 'selected' : ''}>Faible</option>
                                        <option value="medium" ${feed.quality === 'medium' ? 'selected' : ''}>Moyenne</option>
                                        <option value="high" ${feed.quality === 'high' ? 'selected' : ''}>Haute</option>
                                    </select>
                                </div>

                                <div>
                                    <label for="feed-language" class="block text-sm font-medium text-gray-700 mb-1">
                                        Langue
                                    </label>
                                    <select id="feed-language" name="language"
                                            class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                        <option value="fr" ${feed.language === 'fr' ? 'selected' : ''}>Français</option>
                                        <option value="en" ${feed.language === 'en' ? 'selected' : ''}>Anglais</option>
                                        <option value="es" ${feed.language === 'es' ? 'selected' : ''}>Espagnol</option>
                                        <option value="de" ${feed.language === 'de' ? 'selected' : ''}>Allemand</option>
                                        <option value="ar" ${feed.language === 'ar' ? 'selected' : ''}>Arabe</option>
                                        <option value="zh" ${feed.language === 'zh' ? 'selected' : ''}>Chinois</option>
                                    </select>
                                </div>

                                <div>
                                    <label for="feed-country" class="block text-sm font-medium text-gray-700 mb-1">
                                        Pays de l'édition (code ISO)
                                    </label>
                                    <input type="text" id="feed-country" name="country" maxlength="2"
                                           value="${escapeHtml(feed.country || '')}"
                                           placeholder="FR, GB, QA... (vide : non renseigné)"
                                           class="w-full px-3 py-2 border border-gray-300 rounded-lg uppercase focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                </div>

                                <div>
                                    <label for="feed-bloc" class="block text-sm font-medium text-gray-700 mb-1">
                                        Bloc de l'institution (flux institutionnel, sans pays)
                                    </label>
                                    <select id="feed-bloc" name="bloc" data-selected="${escapeHtml(feed.bloc || '')}"
                                            class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                                        <option value="">— aucun —</option>
                                    </select>
                                </div>
                            </div>

                            <div class="flex space-x-3 pt-4">
                                <button type="submit"
                                        class="flex-1 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg transition">
                                    <i class="fas fa-save mr-2"></i>Enregistrer les modifications
                                </button>
                                <button type="button" onclick="SettingsManager.showSettings()"
                                        class="bg-gray-600 hover:bg-gray-700 text-white px-4 py-2 rounded-lg transition">
                                    Annuler
                                </button>
                            </div>
                        </form>
                    </div>
                </div>
            `;

            // Ajouter l'event listener au formulaire
            await this.fillBlocOptions();
            const form = document.getElementById('edit-feed-form');
            if (form) {
                form.addEventListener('submit', async (e) => {
                    e.preventDefault();
                    await this.saveFeed(feedId);
                });
            }

        } catch (error) {
            console.error('❌ Erreur modification:', error);
            this.showMessage('❌ Erreur: ' + error.message, 'error');
        }
    }

    static async deleteFeed(feedId) {
        if (!confirm('Êtes-vous sûr de vouloir supprimer ce flux RSS ?')) {
            return;
        }

        console.log(`🗑️ Suppression flux RSS #${feedId}...`);

        try {
            const response = await fetch(`/api/feeds/${feedId}`, {
                method: 'DELETE'
            });

            const data = await response.json();

            if (data.success) {
                this.showMessage('✅ Flux supprimé avec succès !', 'success');
                await this.loadFeeds();
            } else {
                throw new Error(data.error || 'Erreur de suppression');
            }
        } catch (error) {
            console.error('❌ Erreur suppression:', error);
            this.showMessage('❌ Erreur: ' + error.message, 'error');
        }
    }

    static async toggleFeedEnabled(feedId, enabled) {
        console.log(`🔄 Toggle flux RSS #${feedId}: ${enabled ? 'activé' : 'désactivé'}`);

        try {
            const response = await fetch(`/api/feeds/${feedId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ enabled: enabled })
            });

            const data = await response.json();

            if (data.success) {
                const status = enabled ? 'activé' : 'désactivé';
                this.showMessage(`✅ Flux ${status} avec succès !`, 'success');
                await this.loadFeeds();
            } else {
                throw new Error(data.error || 'Erreur de modification');
            }
        } catch (error) {
            console.error('❌ Erreur toggle:', error);
            this.showMessage('❌ Erreur: ' + error.message, 'error');
        }
    }

    static clearDatabase() {
        if (confirm('Êtes-vous sûr de vouloir vider toute la base de données ? Cette action est irréversible.')) {
            this.showMessage('Fonctionnalité à implémenter', 'info');
        }
    }

    static exportData() {
        this.showMessage('Fonctionnalité à implémenter', 'info');
    }

    static showMessage(message, type = 'info') {
        alert(message);
    }

    // ============================================================
    // MÉTHODES D'APPRENTISSAGE CONTINU - NOUVELLES
    // ============================================================

    static async refreshLearningStatus() {
        console.log('🔄 Rafraîchissement statut apprentissage...');
        
        try {
            // Vérifier si l'intégration est disponible
            if (typeof window.LearningIntegration === 'undefined') {
                console.warn('⚠️ LearningIntegration non chargé');
                this.updateLearningStatusUI(false, 'Module non chargé');
                return;
            }

            // Vérifier le statut système
            const status = await window.LearningIntegration.checkSystemStatus();
            
            if (status.success) {
                // Récupérer les statistiques
                const stats = await window.LearningIntegration.displayStatistics();
                
                if (stats) {
                    this.updateLearningStatusUI(true, 'Actif', stats);
                } else {
                    this.updateLearningStatusUI(true, 'Actif (stats indisponibles)');
                }
            } else {
                this.updateLearningStatusUI(false, status.message);
            }
        } catch (error) {
            console.error('❌ Erreur refresh statut:', error);
            this.updateLearningStatusUI(false, 'Erreur: ' + error.message);
        }
    }

    static updateLearningStatusUI(active, message, stats = null) {
        // Mettre à jour le badge de statut
        const badge = document.getElementById('learning-status-badge');
        if (badge) {
            if (active) {
                badge.innerHTML = safeHTML`<span class="text-green-600"><i class="fas fa-check-circle"></i> Actif</span>`;
                badge.className = 'learning-status-indicator active';
            } else {
                badge.innerHTML = safeHTML`<span class="text-yellow-600"><i class="fas fa-exclamation-circle"></i> ${message}</span>`;
                badge.className = 'learning-status-indicator inactive';
            }
        }

        // Mettre à jour les statistiques rapides
        if (stats) {
            const totalEl = document.getElementById('quick-total');
            const processedEl = document.getElementById('quick-processed');
            const pendingEl = document.getElementById('quick-pending');

            if (totalEl) totalEl.textContent = stats.total_feedbacks || 0;
            if (processedEl) processedEl.textContent = stats.processed_feedbacks || 0;
            if (pendingEl) pendingEl.textContent = stats.pending_feedbacks || 0;
        }
    }

    static async showContinuousLearningPanel() {
        console.log('📊 Ouverture tableau de bord apprentissage...');
        
        // Vérifier si ContinuousLearningManager est disponible
        if (typeof ContinuousLearningManager !== 'undefined') {
            try {
                await ContinuousLearningManager.showLearningPanel();
            } catch (error) {
                console.error('❌ Erreur ouverture panel:', error);
                this.showMessage('Erreur lors de l\'ouverture du tableau de bord: ' + error.message, 'error');
            }
        } else {
            console.error('❌ ContinuousLearningManager non disponible');
            this.showMessage('Le module d\'apprentissage n\'est pas chargé. Veuillez recharger la page.', 'error');
        }
    }

    static async triggerLearningSession() {
        console.log('🎯 Déclenchement session d\'apprentissage...');
        
        const btn = document.getElementById('triggerLearningBtn');
        if (btn) {
            btn.disabled = true;
            btn.innerHTML = safeHTML`<i class="fas fa-spinner fa-spin mr-2"></i>Déclenchement en cours...`;
        }

        try {
            if (typeof window.LearningIntegration === 'undefined') {
                throw new Error('Module d\'intégration non chargé');
            }

            const result = await window.LearningIntegration.triggerLearningSession();

            if (result.success) {
                this.showMessage('Session d\'apprentissage déclenchée avec succès !', 'success');
            } else {
                this.showMessage(`Session non déclenchée: ${result.message}. ${result.pending || 0}/20 feedbacks en attente.`, 'info');
            }

            // Rafraîchir le statut
            await this.refreshLearningStatus();

        } catch (error) {
            console.error('❌ Erreur déclenchement:', error);
            this.showMessage('Erreur: ' + error.message, 'error');
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = safeHTML`<i class="fas fa-play mr-2"></i>Forcer une session d'apprentissage`;
            }
        }
    }

    // ============================================================
    // MÉTHODES DE GESTION DES CLÉS API - NOUVELLES
    // ============================================================

    static async loadApiServices() {
        console.log('🔑 Chargement des services API...');

        try {
            const response = await fetch('/api/api-keys');
            const data = await response.json();

            const container = document.getElementById('api-services-list');
            if (!container) return;

            if (data.success && data.api_keys && data.api_keys.length > 0) {
                container.innerHTML = data.api_keys.map(key => {
                    const borderClass = key.is_active ? 'border-green-300' : 'border-gray-300';
                    const iconClass = key.is_active ? 'check-circle text-green-600' : 'times-circle text-gray-400';
                    const badgeClass = key.is_active ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-600';
                    const statusText = key.is_active ? 'Actif' : 'Inactif';
                    const serviceName = escapeHtml(key.service_name || key.service);

                    return `
                        <div class="bg-white p-2 rounded border ${borderClass} flex items-center justify-between">
                            <div class="flex items-center space-x-2">
                                <i class="fas fa-${iconClass}"></i>
                                <span class="text-sm font-medium">${serviceName}</span>
                            </div>
                            <span class="text-xs px-2 py-1 rounded ${badgeClass}">
                                ${statusText}
                            </span>
                        </div>
                    `;
                }).join('');
            } else {
                container.innerHTML = safeHTML`
                    <div class="text-center text-gray-500 py-2 text-sm">
                        <i class="fas fa-info-circle mr-1"></i>
                        Aucune clé API configurée
                    </div>
                `;
            }
        } catch (error) {
            console.error('❌ Erreur chargement services API:', error);
            const container = document.getElementById('api-services-list');
            if (container) {
                container.innerHTML = safeHTML`
                    <div class="text-center text-red-500 py-2 text-sm">
                        <i class="fas fa-exclamation-triangle mr-1"></i>
                        Erreur de chargement
                    </div>
                `;
            }
        }
    }

    static async showApiKeyManager() {
        console.log('🔑 Ouverture gestionnaire de clés API...');

        const modal = document.getElementById('themeManagerModal');
        const content = document.getElementById('themeManagerContent');
        const title = document.getElementById('modalTitle');

        if (!modal || !content || !title) return;

        title.textContent = 'Gestion des Clés API';

        // Récupérer les services supportés
        try {
            const response = await fetch('/api/api-keys/services');
            const data = await response.json();

            if (!data.success) {
                throw new Error('Impossible de charger les services');
            }

            const services = data.services || [];
            const keysResponse = await fetch('/api/api-keys');
            const keysData = await keysResponse.json();
            const configuredKeys = keysData.api_keys || [];

            // Générer le HTML des services séparément (hors de safeHTML)
            const servicesHTML = services.map(service => {
                const configuredKey = configuredKeys.find(k => k.service === service.id);
                const isConfigured = !!configuredKey;
                const isActive = configuredKey?.is_active || false;

                return `
                    <div class="bg-white border ${isActive ? 'border-green-300' : isConfigured ? 'border-yellow-300' : 'border-gray-300'} rounded-lg p-4 shadow-sm">
                        <div class="flex items-start justify-between mb-3">
                            <div>
                                <h4 class="font-bold text-gray-800 flex items-center">
                                    ${escapeHtml(service.name)}
                                    ${service.required ? '<span class="ml-2 text-xs bg-red-100 text-red-800 px-2 py-0.5 rounded">Requis</span>' : ''}
                                    ${isActive ? '<i class="ml-2 fas fa-check-circle text-green-600"></i>' : ''}
                                </h4>
                                <p class="text-sm text-gray-600 mt-1">${escapeHtml(service.description)}</p>
                            </div>
                        </div>

                        <div class="text-xs text-gray-500 mb-3">
                            <i class="fas fa-link mr-1"></i>
                            <a href="${escapeHtml(service.url)}" target="_blank" class="text-indigo-600 hover:underline">${escapeHtml(service.url)}</a>
                        </div>

                        <div class="space-y-2">
                            <button onclick="SettingsManager.configureApiKey('${escapeHtml(service.id)}')"
                                    class="w-full ${isConfigured ? 'bg-yellow-600 hover:bg-yellow-700' : 'bg-indigo-600 hover:bg-indigo-700'} text-white px-3 py-2 rounded text-sm transition">
                                <i class="fas fa-${isConfigured ? 'edit' : 'plus'} mr-1"></i>
                                ${isConfigured ? 'Modifier' : 'Configurer'}
                            </button>

                            ${isConfigured ? (() => {
                                const toggleBtnClass = isActive ? 'bg-gray-600 hover:bg-gray-700' : 'bg-blue-600 hover:bg-blue-700';
                                const toggleIcon = isActive ? 'fa-pause' : 'fa-play';
                                const toggleLabel = isActive ? 'Désactiver' : 'Activer';
                                return `
                                <div class="flex space-x-2">
                                    <button onclick="SettingsManager.testApiKey('${escapeHtml(service.id)}')"
                                            class="flex-1 bg-green-600 hover:bg-green-700 text-white px-3 py-2 rounded text-sm transition">
                                        <i class="fas fa-vial mr-1"></i>Tester
                                    </button>
                                    <button onclick="SettingsManager.toggleApiKey('${escapeHtml(service.id)}', ${!isActive})"
                                            class="flex-1 ${toggleBtnClass} text-white px-3 py-2 rounded text-sm transition">
                                        <i class="fas ${toggleIcon} mr-1"></i>
                                        ${toggleLabel}
                                    </button>
                                    <button onclick="SettingsManager.deleteApiKey('${escapeHtml(service.id)}')"
                                            class="bg-red-600 hover:bg-red-700 text-white px-3 py-2 rounded text-sm transition">
                                        <i class="fas fa-trash"></i>
                                    </button>
                                </div>`;
                            })() : ''}
                        </div>

                        ${isConfigured && configuredKey ? `
                            <div class="mt-3 pt-3 border-t border-gray-200 text-xs text-gray-600">
                                <div class="flex justify-between">
                                    <span>Dernière utilisation:</span>
                                    <span>${configuredKey.last_used ? escapeHtml(new Date(configuredKey.last_used).toLocaleString('fr-FR')) : 'Jamais'}</span>
                                </div>
                            </div>
                        ` : ''}
                    </div>
                `;
            }).join('');

            // Injecter le HTML directement (servicesHTML a déjà ses valeurs dynamiques échappées via escapeHtml)
            content.innerHTML =
                `<div class="max-w-4xl mx-auto">
                    <div class="mb-6">
                        <button onclick="SettingsManager.showSettings()" class="text-indigo-600 hover:text-indigo-800 text-sm">
                            <i class="fas fa-arrow-left mr-1"></i> Retour aux paramètres
                        </button>
                    </div>
                    <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                        ${servicesHTML}
                    </div>
                </div>`;

        } catch (error) {
            console.error('❌ Erreur affichage gestionnaire:', error);
            content.innerHTML = safeHTML`
                <div class="text-center text-red-500 py-8">
                    <i class="fas fa-exclamation-triangle text-3xl mb-3"></i>
                    <p class="font-medium">Erreur lors du chargement</p>
                    <p class="text-sm mt-2">${escapeHtml(error.message)}</p>
                </div>
            `;
        }
    }

    static async configureApiKey(service) {
        console.log(`🔑 Configuration clé API: ${service}`);

        const modal = document.getElementById('themeManagerModal');
        const content = document.getElementById('themeManagerContent');
        const title = document.getElementById('modalTitle');

        if (!modal || !content || !title) return;

        try {
            // Récupérer les infos du service
            const servicesResponse = await fetch('/api/api-keys/services');
            const servicesData = await servicesResponse.json();
            const serviceInfo = servicesData.services.find(s => s.id === service);

            if (!serviceInfo) throw new Error('Service non trouvé');

            // Récupérer le statut de la clé API existante (si configurée)
            let existingKeyInfo = null;
            try {
                const keyStatusResponse = await fetch(`/api/api-keys/${service}`);
                const keyStatusData = await keyStatusResponse.json();
                if (keyStatusData.success && keyStatusData.configured) {
                    existingKeyInfo = keyStatusData;
                }
            } catch (error) {
                console.warn('⚠ Impossible de récupérer le statut de la clé existante:', error);
            }

            title.textContent = `Configuration: ${serviceInfo.name}`;

            // Générer les champs du formulaire séparément
            const hasExistingKey = existingKeyInfo && existingKeyInfo.configured;
            const fieldsHTML = serviceInfo.fields.map(field => {
                const maskedValue = existingKeyInfo?.masked_values?.[field] || '';
                const placeholder = hasExistingKey
                    ? `Laisser vide pour conserver la clé actuelle (${maskedValue})`
                    : `Entrez ${field === 'api_key' ? 'votre clé API' : field === 'email' ? 'votre email' : field === 'password' ? 'votre mot de passe' : field}`;

                const fieldLabel = field === 'api_key' ? 'Clé API' :
                                  field === 'email' ? 'Email' :
                                  field === 'password' ? 'Mot de passe' :
                                  field === 'model' ? 'Modèle' : field;

                return `
                <div>
                    <label for="field-${escapeHtml(field)}" class="block text-sm font-medium text-gray-700 mb-1">
                        ${escapeHtml(fieldLabel)}
                        <span class="text-red-500">*</span>
                        ${hasExistingKey ? '<span class="ml-2 text-xs bg-green-100 text-green-800 px-2 py-0.5 rounded">Déjà configuré</span>' : ''}
                    </label>
                    <input type="${field === 'email' ? 'email' : field === 'password' ? 'password' : 'text'}"
                           id="field-${escapeHtml(field)}"
                           name="${escapeHtml(field)}"
                           ${!hasExistingKey ? 'required' : ''}
                           placeholder="${escapeHtml(placeholder)}"
                           class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                    ${hasExistingKey ? `<p class="text-xs text-gray-500 mt-1">Laissez le champ vide pour conserver la valeur actuelle</p>` : ''}
                </div>
                `;
            }).join('');

            // Ajouter un sélecteur de modèle pour OpenRouter
            let modelSelectorHTML = '';
            if (service === 'openrouter') {
                const currentModel = existingKeyInfo?.masked_values?.model || '';
                modelSelectorHTML = `
                <div>
                    <label for="field-model" class="block text-sm font-medium text-gray-700 mb-1">
                        Modèle à utiliser
                        <span class="text-red-500">*</span>
                    </label>
                    <select id="field-model" name="model" required
                            class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent">
                        <option value="">-- Sélectionnez un modèle --</option>

                        <!-- Modèles Gratuits (mis à jour 2026-03-12) -->
                        <optgroup label="🆓 Modèles Gratuits - Recommandé">
                            <option value="google/gemma-3-27b-it:free" ${currentModel === 'google/gemma-3-27b-it:free' ? 'selected' : ''}>Gemma 3 27B (Free) - Recommandé</option>
                            <option value="meta-llama/llama-3.3-70b-instruct:free" ${currentModel === 'meta-llama/llama-3.3-70b-instruct:free' ? 'selected' : ''}>Llama 3.3 70B (Free)</option>
                            <option value="qwen/qwen-2.5-72b-instruct:free" ${currentModel === 'qwen/qwen-2.5-72b-instruct:free' ? 'selected' : ''}>Qwen 2.5 72B (Free)</option>
                            <option value="deepseek/deepseek-chat-v3-0324:free" ${currentModel === 'deepseek/deepseek-chat-v3-0324:free' ? 'selected' : ''}>DeepSeek V3 (Free)</option>
                        </optgroup>

                        <optgroup label="🆓 Modèles Gratuits - Légers">
                            <option value="google/gemma-3-12b-it:free" ${currentModel === 'google/gemma-3-12b-it:free' ? 'selected' : ''}>Gemma 3 12B (Free)</option>
                            <option value="google/gemma-3-4b-it:free" ${currentModel === 'google/gemma-3-4b-it:free' ? 'selected' : ''}>Gemma 3 4B (Free)</option>
                            <option value="meta-llama/llama-3.2-3b-instruct:free" ${currentModel === 'meta-llama/llama-3.2-3b-instruct:free' ? 'selected' : ''}>Llama 3.2 3B (Free)</option>
                            <option value="stepfun/step-3.5-flash:free" ${currentModel === 'stepfun/step-3.5-flash:free' ? 'selected' : ''}>Step 3.5 Flash (Free)</option>
                        </optgroup>

                        <!-- Modèles Payants (optionnels) -->
                        <optgroup label="💰 Modèles Payants">
                            <option value="anthropic/claude-3.5-sonnet" ${currentModel === 'anthropic/claude-3.5-sonnet' ? 'selected' : ''}>Claude 3.5 Sonnet</option>
                            <option value="openai/gpt-4-turbo" ${currentModel === 'openai/gpt-4-turbo' ? 'selected' : ''}>GPT-4 Turbo</option>
                            <option value="meta-llama/llama-3.1-70b-instruct" ${currentModel === 'meta-llama/llama-3.1-70b-instruct' ? 'selected' : ''}>Llama 3.1 70B</option>
                            <option value="mistralai/mistral-large" ${currentModel === 'mistralai/mistral-large' ? 'selected' : ''}>Mistral Large</option>
                        </optgroup>
                    </select>
                    <p class="text-xs text-gray-500 mt-1">
                        <i class="fas fa-info-circle"></i> Les modèles marqués (Free) sont gratuits sur OpenRouter
                    </p>
                </div>
                `;
            }

            // fieldsHTML et modelSelectorHTML sont déjà sécurisés (valeurs dynamiques via escapeHtml)
            content.innerHTML =
                `<div class="max-w-2xl mx-auto">
                    <div class="mb-6">
                        <button onclick="SettingsManager.showApiKeyManager()" class="text-indigo-600 hover:text-indigo-800 text-sm">
                            <i class="fas fa-arrow-left mr-1"></i> Retour à la liste
                        </button>
                    </div>
                    <div class="bg-white rounded-lg border border-gray-300 p-6">
                        <h4 class="text-lg font-bold text-gray-800 mb-2">${escapeHtml(serviceInfo.name)}</h4>
                        <p class="text-sm text-gray-600 mb-4">${escapeHtml(serviceInfo.description)}</p>
                        <div class="bg-blue-50 border-l-4 border-blue-500 p-3 mb-6">
                            <p class="text-sm text-blue-800">
                                <i class="fas fa-info-circle mr-1"></i>
                                Obtenez votre clé API sur: <a href="${escapeHtml(serviceInfo.url)}" target="_blank" class="font-medium underline">${escapeHtml(serviceInfo.url)}</a>
                            </p>
                        </div>
                        <form id="api-key-form" class="space-y-4">
                            ${fieldsHTML}
                            ${modelSelectorHTML}
                            <div class="flex space-x-3 pt-4">
                                <button type="submit"
                                        class="flex-1 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg transition">
                                    <i class="fas fa-save mr-2"></i>Sauvegarder
                                </button>
                                <button type="button"
                                        onclick="SettingsManager.showApiKeyManager()"
                                        class="bg-gray-600 hover:bg-gray-700 text-white px-4 py-2 rounded-lg transition">
                                    Annuler
                                </button>
                            </div>
                        </form>
                    </div>
                </div>`;

            // Ajouter l'event listener au formulaire
            const form = document.getElementById('api-key-form');
            if (form) {
                form.addEventListener('submit', async (e) => {
                    e.preventDefault();
                    await this.saveApiKey(service, serviceInfo.fields);
                });
            }

        } catch (error) {
            console.error('❌ Erreur configuration:', error);
            this.showMessage('Erreur: ' + error.message, 'error');
        }
    }

    static async saveApiKey(service, fields) {
        console.log(`💾 Sauvegarde clé API: ${service}`);

        try {
            // Récupérer les valeurs des champs
            const credentials = {};
            for (const field of fields) {
                const input = document.getElementById(`field-${field}`);
                if (input) {
                    credentials[field] = input.value.trim();
                }
            }

            // Pour OpenRouter, récupérer aussi le modèle sélectionné
            if (service === 'openrouter') {
                const modelSelect = document.getElementById('field-model');
                if (modelSelect && modelSelect.value) {
                    credentials.model = modelSelect.value.trim();
                }
            }

            // Vérifier si une clé existe déjà pour ce service
            let hasExistingKey = false;
            try {
                const keyStatusResponse = await fetch(`/api/api-keys/${service}`);
                const keyStatusData = await keyStatusResponse.json();
                hasExistingKey = keyStatusData.success && keyStatusData.configured;
            } catch (error) {
                console.warn('⚠ Impossible de vérifier la clé existante:', error);
            }

            // Validation: si aucune clé existante, tous les champs doivent être remplis
            if (!hasExistingKey) {
                const allFieldsFilled = fields.every(field => credentials[field] && credentials[field].trim());
                // Pour OpenRouter, vérifier aussi que le modèle est sélectionné
                const modelFilled = service !== 'openrouter' || (credentials.model && credentials.model.trim());

                if (!allFieldsFilled || !modelFilled) {
                    throw new Error('Tous les champs sont requis pour une nouvelle configuration');
                }
            }

            // Envoyer à l'API
            const response = await fetch(`/api/api-keys/${service}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(credentials)
            });

            const data = await response.json();

            if (data.success) {
                this.showMessage(`Clé API ${service} sauvegardée avec succès !`, 'success');
                await this.showApiKeyManager();
                await this.loadApiServices();
            } else {
                throw new Error(data.error || 'Erreur de sauvegarde');
            }

        } catch (error) {
            console.error('❌ Erreur sauvegarde:', error);
            this.showMessage('Erreur: ' + error.message, 'error');
        }
    }

    static async testApiKey(service) {
        console.log(`🧪 Test clé API: ${service}`);

        try {
            const response = await fetch(`/api/api-keys/${service}/test`, {
                method: 'POST'
            });

            const data = await response.json();

            if (data.success) {
                this.showMessage(`✅ Test réussi pour ${service}!\n\n${data.message}`, 'success');
            } else {
                this.showMessage(`❌ Test échoué pour ${service}\n\n${data.error}`, 'error');
            }

        } catch (error) {
            console.error('❌ Erreur test:', error);
            this.showMessage('Erreur: ' + error.message, 'error');
        }
    }

    static async deleteApiKey(service) {
        if (!confirm(`Êtes-vous sûr de vouloir supprimer la clé API pour ${service} ?`)) {
            return;
        }

        console.log(`🗑️ Suppression clé API: ${service}`);

        try {
            const response = await fetch(`/api/api-keys/${service}`, {
                method: 'DELETE'
            });

            const data = await response.json();

            if (data.success) {
                this.showMessage(`Clé API ${service} supprimée avec succès !`, 'success');
                await this.showApiKeyManager();
                await this.loadApiServices();
            } else {
                throw new Error(data.error || 'Erreur de suppression');
            }

        } catch (error) {
            console.error('❌ Erreur suppression:', error);
            this.showMessage('Erreur: ' + error.message, 'error');
        }
    }

    static async toggleApiKey(service, isActive) {
        console.log(`🔄 Toggle clé API ${service}: ${isActive}`);

        try {
            const response = await fetch(`/api/api-keys/${service}/toggle`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ is_active: isActive })
            });

            const data = await response.json();

            if (data.success) {
                const status = isActive ? 'activée' : 'désactivée';
                this.showMessage(`Clé API ${service} ${status} !`, 'success');
                await this.showApiKeyManager();
                await this.loadApiServices();
            } else {
                throw new Error(data.error || 'Erreur de modification');
            }

        } catch (error) {
            console.error('❌ Erreur toggle:', error);
            this.showMessage('Erreur: ' + error.message, 'error');
        }
    }

    // ========================================================================
    // CONFIGURATION EMAIL
    // ========================================================================

    static async loadEmailStatus() {
        try {
            // Route enregistrée (Flask/settings_routes.py) : { enabled }. L'ancienne adresse /api/email/status n'existait
            // pas (audit fonctionnel du 17/12/2026, F2).
            const response = await fetch('/api/settings/email/status');
            const data = await response.json();

            const statusBadge = document.getElementById('email-status-badge');
            const testBtn = document.getElementById('test-email-btn');

            if (data.enabled) {
                statusBadge.innerHTML = safeHTML`
                    <span class="text-green-600">
                        <i class="fas fa-check-circle"></i> Configuré
                    </span>
                `;
                if (testBtn) testBtn.style.display = 'block';
            } else {
                statusBadge.innerHTML = safeHTML`
                    <span class="text-yellow-600">
                        <i class="fas fa-exclamation-triangle"></i> Non configuré
                    </span>
                `;
                if (testBtn) testBtn.style.display = 'none';
            }

        } catch (error) {
            console.error('❌ Erreur chargement statut email:', error);
            const statusBadge = document.getElementById('email-status-badge');
            if (statusBadge) {
                statusBadge.innerHTML = safeHTML`
                    <span class="text-red-600">
                        <i class="fas fa-times-circle"></i> Erreur
                    </span>
                `;
            }
        }
    }

    static showEmailConfiguration() {
        const modal = document.getElementById('themeManagerModal');
        const content = document.getElementById('themeManagerContent');
        const title = document.getElementById('modalTitle');

        if (!modal || !content || !title) return;

        title.textContent = '📧 Configuration Email';

        content.innerHTML = safeHTML`
            <div class="max-w-2xl mx-auto">
                <div class="mb-6">
                    <button onclick="SettingsManager.showSettings()" class="text-blue-600 hover:text-blue-800 text-sm">
                        <i class="fas fa-arrow-left mr-1"></i> Retour aux paramètres
                    </button>
                </div>

                <div class="bg-white rounded-lg border border-gray-300 p-6">
                    <h3 class="text-lg font-semibold mb-4">Configuration du serveur SMTP</h3>

                    <form id="email-config-form" class="space-y-4">
                        <!-- Adresse email -->
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-1">
                                Adresse Email
                            </label>
                            <input type="email" id="email_address" name="email_address"
                                   class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                                   placeholder="votre-email@example.com"
                                   required>
                            <p class="text-xs text-gray-500 mt-1">
                                Email qui enverra les alertes et rapports
                            </p>
                        </div>

                        <!-- Mot de passe -->
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-1">
                                Mot de passe / App Password
                            </label>
                            <div class="relative">
                                <input type="password" id="email_password" name="email_password"
                                       class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 pr-10"
                                       placeholder="••••••••••••••••"
                                       required>
                                <button type="button" onclick="SettingsManager.togglePasswordVisibility('email_password')"
                                        class="absolute right-2 top-1/2 transform -translate-y-1/2 text-gray-500 hover:text-gray-700">
                                    <i class="fas fa-eye"></i>
                                </button>
                            </div>
                            <p class="text-xs text-gray-500 mt-1">
                                Pour Gmail, utilisez un <a href="https://support.google.com/accounts/answer/185833" target="_blank" class="text-blue-600 hover:underline">App Password</a>
                            </p>
                        </div>

                        <!-- Serveur SMTP -->
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-1">
                                Serveur SMTP
                            </label>
                            <input type="text" id="smtp_server" name="smtp_server"
                                   class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                                   placeholder="smtp.gmail.com"
                                   value="smtp.gmail.com">
                            <p class="text-xs text-gray-500 mt-1">
                                Gmail: smtp.gmail.com | Outlook: smtp-mail.outlook.com | Yahoo: smtp.mail.yahoo.com
                            </p>
                        </div>

                        <!-- Port SMTP -->
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-1">
                                Port SMTP
                            </label>
                            <select id="smtp_port" name="smtp_port"
                                    class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500">
                                <option value="587" selected>587 (TLS - Recommandé)</option>
                                <option value="465">465 (SSL)</option>
                                <option value="25">25 (Non sécurisé)</option>
                            </select>
                        </div>

                        <!-- Utiliser TLS -->
                        <div class="flex items-center">
                            <input type="checkbox" id="use_tls" name="use_tls" checked
                                   class="h-4 w-4 text-blue-600 focus:ring-blue-500 border-gray-300 rounded">
                            <label for="use_tls" class="ml-2 block text-sm text-gray-700">
                                Utiliser TLS/STARTTLS (recommandé)
                            </label>
                        </div>

                        <!-- Email destinataire par défaut -->
                        <div>
                            <label class="block text-sm font-medium text-gray-700 mb-1">
                                Destinataire par défaut (optionnel)
                            </label>
                            <input type="email" id="default_recipient" name="default_recipient"
                                   class="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                                   placeholder="destinataire@example.com">
                            <p class="text-xs text-gray-500 mt-1">
                                Si vide, les emails seront envoyés à l'adresse de l'expéditeur
                            </p>
                        </div>

                        <!-- Boutons d'action -->
                        <div class="flex gap-3 pt-4">
                            <button type="submit"
                                    class="flex-1 bg-blue-600 hover:bg-blue-700 text-white px-4 py-2 rounded-lg transition">
                                <i class="fas fa-save mr-2"></i>Enregistrer la configuration
                            </button>
                            <button type="button" onclick="SettingsManager.showSettings()"
                                    class="bg-gray-600 hover:bg-gray-700 text-white px-4 py-2 rounded-lg transition">
                                Annuler
                            </button>
                        </div>
                    </form>

                    <!-- Info de sécurité -->
                    <div class="mt-6 p-4 bg-yellow-50 border-l-4 border-yellow-400 rounded">
                        <div class="flex">
                            <div class="flex-shrink-0">
                                <i class="fas fa-shield-alt text-yellow-400"></i>
                            </div>
                            <div class="ml-3">
                                <h3 class="text-sm font-medium text-yellow-800">
                                    Sécurité
                                </h3>
                                <div class="mt-2 text-sm text-yellow-700">
                                    <p>Les identifiants sont stockés de manière sécurisée dans le fichier .env du serveur.</p>
                                    <p class="mt-1">Pour Gmail, créez un "App Password" dans les paramètres de sécurité de votre compte.</p>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        `;

        // Event listener pour le formulaire
        const form = document.getElementById('email-config-form');
        if (form) {
            form.addEventListener('submit', (e) => {
                e.preventDefault();
                this.saveEmailConfiguration();
            });
        }

        // Charger la configuration existante
        this.loadExistingEmailConfig();
    }

    static async loadExistingEmailConfig() {
        try {
            // Section « email » des réglages (GET /api/settings) ; ses détails ne sont rendus qu'au super-administrateur
            const response = await fetch('/api/settings');
            const data = await response.json();
            const email = (data && data.email) || {};

            if (email.email_address) {
                document.getElementById('email_address').value = email.email_address || '';
                document.getElementById('smtp_server').value = email.smtp_server || 'smtp.gmail.com';
                document.getElementById('smtp_port').value = email.smtp_port || '587';
                document.getElementById('use_tls').checked = email.use_tls !== false;
                document.getElementById('default_recipient').value = email.default_recipients || '';
                // Mot de passe non chargé pour sécurité
            }
        } catch (error) {
            console.error('❌ Erreur chargement config email:', error);
        }
    }

    static async saveEmailConfiguration() {
        try {
            const formData = {
                email_address: document.getElementById('email_address').value,
                email_password: document.getElementById('email_password').value,
                smtp_server: document.getElementById('smtp_server').value,
                smtp_port: parseInt(document.getElementById('smtp_port').value),
                use_tls: document.getElementById('use_tls').checked,
                default_recipient: document.getElementById('default_recipient').value
            };

            // Validation
            if (!formData.email_address || !formData.email_password) {
                this.showMessage('Veuillez remplir au moins l\'email et le mot de passe', 'error');
                return;
            }

            // Enregistrement par la section « email » des réglages (POST /api/settings, réservé au super-administrateur) ;
            // l'ancienne adresse /api/email/configure n'existait pas (audit fonctionnel du 17/12/2026, F2)
            const response = await fetch('/api/settings', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: {
                    enabled: true,
                    email_address: formData.email_address,
                    email_password: formData.email_password,
                    smtp_server: formData.smtp_server,
                    smtp_port: formData.smtp_port,
                    use_tls: formData.use_tls,
                    default_recipients: formData.default_recipient
                } })
            });
            if (response.status === 401 || response.status === 403) {
                throw new Error('réservé au super-administrateur');
            }

            const data = await response.json();

            if (data.success) {
                this.showMessage('✅ Configuration email enregistrée avec succès !', 'success');
                setTimeout(() => {
                    this.showSettings();
                }, 1500);
            } else {
                throw new Error(data.error || 'Erreur de sauvegarde');
            }

        } catch (error) {
            console.error('❌ Erreur sauvegarde config email:', error);
            this.showMessage('Erreur: ' + error.message, 'error');
        }
    }

    static async testEmailConfiguration() {
        try {
            // Test de connexion SMTP (POST /api/settings/test-email, réservé au super-administrateur) avec les valeurs du
            // formulaire ; l'ancienne adresse /api/email/test n'existait pas (audit fonctionnel du 17/12/2026, F2)
            const field = id => document.getElementById(id);
            const config = {
                smtp_server: field('smtp_server') && field('smtp_server').value,
                smtp_port: field('smtp_port') && field('smtp_port').value,
                email_address: field('email_address') && field('email_address').value,
                email_password: field('email_password') && field('email_password').value
            };
            if (!config.smtp_server || !config.smtp_port || !config.email_address || !config.email_password) {
                this.showMessage('Pour tester, ouvrez la configuration des courriels et saisissez le mot de passe.', 'error');
                return;
            }
            const response = await fetch('/api/settings/test-email', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(config)
            });
            if (response.status === 401 || response.status === 403) {
                throw new Error('réservé au super-administrateur');
            }

            const data = await response.json();

            if (data.success) {
                this.showMessage('✅ Email de test envoyé avec succès !', 'success');
            } else {
                throw new Error(data.error || 'Erreur d\'envoi');
            }

        } catch (error) {
            console.error('❌ Erreur test email:', error);
            this.showMessage('Erreur: ' + error.message, 'error');
        }
    }

    static togglePasswordVisibility(inputId) {
        const input = document.getElementById(inputId);
        const icon = input.nextElementSibling.querySelector('i');

        if (input.type === 'password') {
            input.type = 'text';
            icon.classList.remove('fa-eye');
            icon.classList.add('fa-eye-slash');
        } else {
            input.type = 'password';
            icon.classList.remove('fa-eye-slash');
            icon.classList.add('fa-eye');
        }
    }
}

// Initialisation des paramètres
document.addEventListener('DOMContentLoaded', function () {
    window.SettingsManager = SettingsManager;
    console.log('✅ SettingsManager initialisé avec support apprentissage continu');
});
