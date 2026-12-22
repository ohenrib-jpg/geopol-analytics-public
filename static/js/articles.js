// static/js/articles.js - Gestion des articles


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

class ArticleManager {
    static async loadRecentArticles(limit = 5) {
        try {
            const data = await ApiClient.get(`/api/articles?limit=${limit}`);
            this.displayArticles(data.articles, 'recentArticles');
        } catch (error) {
            this.showError('Erreur lors du chargement des articles');
        }
    }

    static async loadAllArticles() {
        try {
            const data = await ApiClient.get('/api/articles?limit=100');
            this.displayAllArticles(data.articles);
        } catch (error) {
            this.showError('Erreur lors du chargement des articles');
        }
    }

    static displayArticles(articles, containerId) {
        const container = document.getElementById(containerId);
        if (!container) return;

        if (!articles || articles.length === 0) {
            container.innerHTML = this.getNoArticlesTemplate();
            return;
        }

        container.innerHTML = articles.map(article => this.getArticleTemplate(article)).join('');
    }

    static displayAllArticles(articles) {
        const container = document.getElementById('allArticlesList');
        if (!container) return;

        if (!articles || articles.length === 0) {
            container.innerHTML = this.getNoArticlesTemplate();
            return;
        }

        container.innerHTML = articles.map(article => this.getArticleTemplate(article, true)).join('');
    }

    static getArticleTemplate(article, showFullContent = false) {
        const content = showFullContent ?
            Formatters.stripHtml(article.content || 'Aucun contenu disponible') :
            Formatters.truncateText(article.content, 200);

        return `
            <div class="border-l-4 ${Formatters.getSentimentColor(article.sentiment)}
                        bg-white border border-gray-200 p-4 rounded-r-lg hover:shadow-md transition duration-200 article-card"
                        data-article-id="${article.id}" data-sentiment="${article.sentiment || 'neutral'}">
                <div class="flex justify-between items-start mb-2">
                    <h4 class="font-semibold text-gray-800 text-lg article-title">${escapeHtml(article.title)}</h4>
                    <span class="text-xs text-gray-500 whitespace-nowrap ml-2">
                        ${Formatters.formatDate(article.pub_date)}
                    </span>
                </div>
                <p class="text-gray-600 text-sm mb-3 article-content">${escapeHtml(content)}</p>
                <div class="flex justify-between items-center">
                    <div class="flex items-center gap-2">
                        <span class="text-xs px-2 py-1 rounded-full ${Formatters.getSentimentBadge(article.sentiment)} sentiment sentiment-${article.sentiment || 'neutral'}">
                            ${Formatters.getSentimentEmoji(article.sentiment)} ${Formatters.getSentimentLabel(article.sentiment)}
                        </span>
                        <button class="feedback-correction-btn text-xs px-2 py-1 bg-indigo-600 text-white rounded hover:bg-indigo-700 transition-colors"
                                data-article-id="${article.id}"
                                data-current-sentiment="${article.sentiment || 'neutral'}"
                                title="Corriger le sentiment">
                            <i class="fas fa-edit"></i>
                        </button>
                    </div>
                    ${article.link ? `
                    <a href="${escapeHtml(article.link)}" target="_blank"
                       class="text-indigo-600 hover:text-indigo-800 text-sm font-medium flex items-center">
                        Lire <i class="fas fa-external-link-alt ml-1 text-xs"></i>
                    </a>
                    ` : ''}
                </div>
            </div>
        `;
    }

    static getNoArticlesTemplate() {
        return `
            <div class="text-center py-8 text-gray-500">
                <i class="fas fa-newspaper text-3xl mb-3"></i>
                <p>Aucun article disponible</p>
                <p class="text-sm mt-2">Mettez à jour les flux RSS pour commencer</p>
            </div>
        `;
    }

    static showAllArticles() {
        ModalManager.showModal('themeManagerModal');
        const content = document.getElementById('themeManagerContent');
        const title = document.getElementById('modalTitle');

        if (!content || !title) return;

        title.textContent = 'Tous les Articles par Sentiment';

        content.innerHTML = safeHTML`
            <style>
                .sentiment-column {
                    background: #f9fafb;
                    border-radius: 12px;
                    padding: 16px;
                    min-height: 300px;
                    max-height: 600px;
                    overflow-y: auto;
                }
                .sentiment-column::-webkit-scrollbar {
                    width: 6px;
                }
                .sentiment-column::-webkit-scrollbar-track {
                    background: #e5e7eb;
                    border-radius: 10px;
                }
                .sentiment-column::-webkit-scrollbar-thumb {
                    background: #9ca3af;
                    border-radius: 10px;
                }
                .sentiment-column::-webkit-scrollbar-thumb:hover {
                    background: #6b7280;
                }
                .article-mini {
                    background: white;
                    border-radius: 8px;
                    padding: 12px;
                    margin-bottom: 8px;
                    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
                    transition: all 0.2s ease;
                    animation: slideIn 0.3s ease-out;
                }
                .article-mini:hover {
                    transform: translateX(4px);
                    box-shadow: 0 4px 6px rgba(0,0,0,0.15);
                }
                @keyframes slideIn {
                    from {
                        opacity: 0;
                        transform: translateY(-10px);
                    }
                    to {
                        opacity: 1;
                        transform: translateY(0);
                    }
                }
                .sentiment-header {
                    font-size: 0.875rem;
                    font-weight: 600;
                    margin-bottom: 12px;
                    padding: 8px 12px;
                    border-radius: 8px;
                    text-align: center;
                }
            </style>

            <div class="max-w-7xl mx-auto">
                <div class="mb-6">
                    <div class="flex justify-between items-center mb-4">
                        <h3 class="text-xl font-bold text-gray-800">Articles classés par sentiment</h3>
                        <button id="refreshArticlesBtn" class="bg-indigo-600 text-white px-4 py-2 rounded-lg hover:bg-indigo-700 transition text-sm">
                            <i class="fas fa-sync-alt mr-2"></i>Actualiser
                        </button>
                    </div>
                    <div class="text-sm text-gray-600 mb-4">
                        <i class="fas fa-info-circle mr-1"></i>
                        Les articles sont automatiquement répartis selon leur analyse de sentiment
                    </div>
                </div>

                <!-- Grille de colonnes par sentiment -->
                <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                    <!-- Colonne Positif -->
                    <div>
                        <div class="sentiment-header bg-green-100 text-green-800">
                            🟢 Positifs (<span id="count-positive">0</span>)
                        </div>
                        <div id="column-positive" class="sentiment-column"></div>
                    </div>

                    <!-- Colonne Neutre+ -->
                    <div>
                        <div class="sentiment-header bg-blue-100 text-blue-800">
                            🔵 Neutre+ (<span id="count-neutral_positive">0</span>)
                        </div>
                        <div id="column-neutral_positive" class="sentiment-column"></div>
                    </div>

                    <!-- Colonne Neutre- -->
                    <div>
                        <div class="sentiment-header bg-yellow-100 text-yellow-800">
                            🟡 Neutre- (<span id="count-neutral_negative">0</span>)
                        </div>
                        <div id="column-neutral_negative" class="sentiment-column"></div>
                    </div>

                    <!-- Colonne Négatif -->
                    <div>
                        <div class="sentiment-header bg-red-100 text-red-800">
                            🔴 Négatifs (<span id="count-negative">0</span>)
                        </div>
                        <div id="column-negative" class="sentiment-column"></div>
                    </div>
                </div>

                <div id="loadingMessage" class="text-center py-8 mt-4">
                    <i class="fas fa-spinner fa-spin text-2xl text-gray-400 mb-2"></i>
                    <p class="text-gray-500">Chargement des articles...</p>
                </div>
            </div>
        `;

        // Ajouter l'écouteur d'événement pour le bouton refresh
        const refreshBtn = document.getElementById('refreshArticlesBtn');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => this.loadArticlesByColumns());
        }

        this.loadArticlesByColumns();
    }

    static async loadArticlesByColumns() {
        try {
            // Charger tous les articles
            const data = await ApiClient.get('/api/articles?limit=200');
            const articles = data.articles || [];

            // Masquer le message de chargement
            const loadingMsg = document.getElementById('loadingMessage');
            if (loadingMsg) loadingMsg.style.display = 'none';

            // Répartir les articles par sentiment
            const articlesBySentiment = {
                'positive': [],
                'neutral_positive': [],
                'neutral_negative': [],
                'negative': []
            };

            articles.forEach(article => {
                const sentiment = article.sentiment || 'neutral_negative';
                if (articlesBySentiment[sentiment]) {
                    articlesBySentiment[sentiment].push(article);
                } else {
                    // Si sentiment inconnu, mettre dans neutre-
                    articlesBySentiment['neutral_negative'].push(article);
                }
            });

            // Afficher dans chaque colonne
            Object.keys(articlesBySentiment).forEach(sentiment => {
                this.displayColumnArticles(sentiment, articlesBySentiment[sentiment]);
            });

        } catch (error) {
            console.error('Erreur chargement articles:', error);
            const loadingMsg = document.getElementById('loadingMessage');
            if (loadingMsg) {
                loadingMsg.innerHTML = safeHTML`
                    <div class="text-red-500">
                        <i class="fas fa-exclamation-triangle text-2xl mb-2"></i>
                        <p>Erreur lors du chargement</p>
                    </div>
                `;
            }
        }
    }

    static displayColumnArticles(sentiment, articles) {
        const column = document.getElementById(`column-${sentiment}`);
        const countEl = document.getElementById(`count-${sentiment}`);

        if (!column) return;

        // Mettre à jour le compteur
        if (countEl) countEl.textContent = articles.length;

        if (articles.length === 0) {
            column.innerHTML = safeHTML`
                <div class="text-center text-gray-400 py-8 text-sm">
                    <i class="fas fa-inbox text-2xl mb-2"></i>
                    <p>Aucun article</p>
                </div>
            `;
            return;
        }

        // Trier par date décroissante
        articles.sort((a, b) => new Date(b.pub_date) - new Date(a.pub_date));

        // Générer le HTML (valeurs dynamiques échappées via escapeHtml, pas de safeHTML imbriqué)
        column.innerHTML = articles.map((article, index) => `
            <div class="article-mini" style="animation-delay: ${index * 0.05}s">
                <h4 class="font-semibold text-gray-800 text-sm mb-2 line-clamp-2">${escapeHtml(article.title)}</h4>
                <p class="text-gray-600 text-xs mb-2 line-clamp-2">${escapeHtml(Formatters.truncateText(article.content, 100))}</p>
                <div class="flex justify-between items-center">
                    <span class="text-xs text-gray-500">${escapeHtml(Formatters.formatDate(article.pub_date))}</span>
                    ${article.link ? `<a href="${escapeHtml(article.link)}" target="_blank"
                       class="text-indigo-600 hover:text-indigo-800 text-xs flex items-center">
                        <i class="fas fa-external-link-alt"></i>
                    </a>` : ''}
                </div>
                <button class="feedback-correction-btn mt-2 text-xs px-2 py-1 bg-gray-100 text-gray-700 rounded hover:bg-gray-200 transition w-full"
                        data-article-id="${escapeHtml(String(article.id))}"
                        data-current-sentiment="${escapeHtml(article.sentiment || 'neutral')}"
                        title="Corriger le sentiment">
                    <i class="fas fa-edit mr-1"></i>Corriger
                </button>
            </div>
        `).join('');
    }

    static async filterArticles() {
        const sentiment = document.getElementById('articleFilter').value;
        let url = '/api/articles?limit=100';

        if (sentiment !== 'all') {
            url += `&sentiment=${sentiment}`;
        }

        try {
            const data = await ApiClient.get(url);
            this.displayAllArticles(data.articles);
        } catch (error) {
            this.showError('Erreur lors du filtrage des articles');
        }
    }

    static showError(message) {
        const container = document.getElementById('recentArticles') || document.getElementById('allArticlesList');
        if (container) {
            container.innerHTML = safeHTML`
                <div class="text-center py-8 text-red-500">
                    <i class="fas fa-exclamation-triangle text-2xl mb-2"></i>
                    <p>${message}</p>
                </div>
            `;
        }
    }
}

// Initialisation des articles
document.addEventListener('DOMContentLoaded', function () {
    window.ArticleManager = ArticleManager;
    console.log('✅ ArticleManager initialisé');

    // Charger les articles récents si on est sur la page d'accueil
    if (document.getElementById('recentArticles')) {
        ArticleManager.loadRecentArticles();
    }
});