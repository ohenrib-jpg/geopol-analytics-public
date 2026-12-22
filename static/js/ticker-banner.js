// static/js/ticker-banner.js - VERSION CORRIGÉE (publie --ticker-height : audit /map C16)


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

class TickerBanner {
    constructor() {
        this.tickerData = {
            articles: [],
            stocks: [],
            indicators: [],
            social: {},
            commodities: []
        };
        this.updateInterval = null;
        this.isPaused = false;
        this.animationFrame = null;
        this.position = 0;
        this.lastTimestamp = 0;
        this.scrollSpeed = 30;
        this.singleContentWidth = 0;
    }

    async initialize() {
        console.log('🎬 Initialisation du bandeau ticker...');
        this.createBannerHTML();
        await this.loadAllData();
        this.startAutoRefresh();
        this.startSmoothScroll();
        console.log('✅ Bandeau ticker initialisé');
    }

    createBannerHTML() {
        // Vérifier si le bandeau existe déjà
        if (document.getElementById('ticker-banner')) {
            return;
        }

        // Créer le HTML du bandeau — style inline compatible thème EMMA (pas de Tailwind)
        const bannerHTML = `
            <div id="ticker-banner" style="position:fixed;bottom:0;left:0;right:0;z-index:200;background:rgba(2,4,8,0.95);border-top:1px solid rgba(255,255,255,0.08);font-family:'IBM Plex Mono',monospace;">
                <div style="position:relative;overflow:hidden;height:26px;">
                    <!-- Contenu défilant -->
                    <div id="ticker-content" style="position:absolute;white-space:nowrap;display:flex;align-items:center;height:100%;padding-left:100%;">
                        <div id="ticker-items" style="display:flex;align-items:center;gap:32px;">
                            <span style="color:#f5c542;font-weight:600;">
                                <i class="fas fa-sync-alt fa-spin" style="margin-right:6px"></i>Chargement des sources...
                            </span>
                        </div>
                    </div>
                </div>

                <!-- Bouton de contrôle pause/play -->
                <button id="ticker-toggle"
                        style="position:absolute;right:8px;top:50%;transform:translateY(-50%);background:rgba(255,255,255,0.08);border:1px solid rgba(255,255,255,0.15);color:#aaa;padding:2px 8px;border-radius:3px;font-size:10px;cursor:pointer;font-family:'IBM Plex Mono',monospace;">
                    <i class="fas fa-pause"></i>
                </button>
            </div>

            <style>
                #ticker-banner {
                    animation: tickerSlideUp 0.3s ease-out;
                }
                @keyframes tickerSlideUp {
                    from { transform: translateY(100%); }
                    to   { transform: translateY(0); }
                }
                body { padding-bottom: 28px; }

                .ticker-highlight {
                    text-shadow: 0 0 8px rgba(96, 165, 250, 0.4);
                }
                .ticker-positive { color: #69f0ae; }
                .ticker-negative { color: #ff5f63; }
                .ticker-neutral  { color: #60a5fa; }
                .ticker-warning  { color: #f5c542; }

                #ticker-toggle:hover { background: rgba(255,255,255,0.15) !important; color: #fff !important; }
            </style>
        `;

        document.body.insertAdjacentHTML('afterbegin', bannerHTML);

        const toggleBtn = document.getElementById('ticker-toggle');
        toggleBtn.addEventListener('click', () => this.toggleAnimation());

        // Publie la hauteur réelle du bandeau (variable CSS --ticker-height) : les pages à mise en page fixe
        // (/map) s'en servent pour ne pas passer SOUS le bandeau (audit /map, C16).
        const banner = document.getElementById('ticker-banner');
        const publishHeight = () => document.documentElement.style.setProperty(
            '--ticker-height', (banner && banner.isConnected ? banner.offsetHeight : 0) + 'px');
        publishHeight();
        if (window.ResizeObserver) { this._heightObserver = new ResizeObserver(publishHeight); this._heightObserver.observe(banner); }
    }

    async loadAllData() {
        try {
            await Promise.allSettled([
                this.loadRecentArticles(),
                this.loadStockData(),
                this.loadIndicators(),
                this.loadSocialData(),
                this.loadEconomicData90()
            ]);

            this.updateTickerContent();
        } catch (error) {
            console.warn('Ticker: données partiellement indisponibles:', error.message || error);
            this.showError();
        }
    }

    async loadRecentArticles() {
        try {
            let data;
            if (window.fetchCached) {
                data = await window.fetchCached('/api/articles?limit=20', 10000, 8000);
            } else {
                const response = await fetch('/api/articles?limit=20');
                if (!response.ok) return;
                data = await response.json();
            }
            if (data && data.articles) {
                // Filtrer les articles non-latin et hors-sujet (sport, divertissement)
                const EXCLUDED_RE = /\b(NBA|NFL|NHL|MLB|FIFA|UEFA|Premier League|Champions League|LaMelo|basketball|football score|tennis|cricket|boxing|UFC|MMA|NASCAR|Formula 1|Grand Prix|Olympics|World Cup|Super Bowl|playoffs|touchdown|slam dunk|home run)\b/i;
                const latinOnly = data.articles.filter(a =>
                    a.title &&
                    !/[\u0400-\u04FF\u4E00-\u9FFF\u0600-\u06FF\u3040-\u30FF\uAC00-\uD7AF]/.test(a.title) &&
                    !EXCLUDED_RE.test(a.title)
                );
                this.tickerData.articles = latinOnly.slice(0, 5).map(article => ({
                    title: this.truncateText(article.title, 80),
                    sentiment: article.detailed_sentiment || article.sentiment,
                    score: article.sentiment_score || 0,
                    pubDate: article.pub_date
                }));
            }
        } catch (error) {
            console.log('ℹ️ Articles non disponibles:', error.message);
        }
    }

    async loadStockData() {
        try {
            // Utilise fetchCached du dashboard si disponible (évite doublon réseau)
            let data;
            if (window.fetchCached) {
                data = await window.fetchCached('/economic/api/markets/indices', 60000, 45000);
                if (!data) { console.log('ℹ️ Service stocks non disponible (cached), ignoré'); return; }
            } else {
                const response = await fetch('/economic/api/markets/indices');
                if (!response.ok) { console.log('ℹ️ Service stocks non disponible, ignoré'); return; }
                data = await response.json();
            }

            // Adapter à la nouvelle structure de données de l'api/bourse
            if (data && data.data) {
                 this.tickerData.stocks = data.data.map(index => {
                    // Déterminer le changement : priorité change_pct, puis change_percent, puis change, sinon 0
                    const change = index.change_pct ?? index.change_percent ?? index.change ?? 0;
                    // Déterminer la tendance : si change > 0 → up, < 0 → down, sinon utiliser index.trend
                    let trend = index.trend;
                    if (trend === undefined) {
                        trend = change > 0 ? 'up' : change < 0 ? 'down' : 'neutral';
                    }
                    return {
                        symbol: index.symbol,
                        name: index.name,
                        price: index.value || index.current_price,
                        change: change,
                        trend: trend
                    };
                });
            }
        } catch (error) {
            console.log('ℹ️ Données boursières non disponibles:', error.message);
        }
    }

    // ✅ CORRECTION : Utiliser le bon endpoint et format
    async loadIndicators() {
        try {
            let apiResponse;
            if (window.fetchCached) {
                apiResponse = await window.fetchCached('/api/economic/indicators/france', 120000, 45000);
                if (!apiResponse) return;
            } else {
                const response = await fetch('/api/economic/indicators/france');
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                apiResponse = await response.json();
            }

            if (apiResponse.success && apiResponse.data) {
                this.tickerData.indicators = [];
                const wantedIndicators = ['PIB', 'Population', 'GINI', 'Pauvreté'];

                apiResponse.data.forEach(indicator => {
                    if (indicator && indicator.name) {
                        const indicatorName = indicator.name;
                        
                        const matchedIndicator = wantedIndicators.find(wanted => indicatorName.includes(wanted));

                        if (matchedIndicator) {
                            this.tickerData.indicators.push({
                                name: matchedIndicator, // Utiliser le nom court standardisé
                                value: parseFloat(indicator.value),
                                unit: indicator.unit,
                                change: indicator.change,
                                trend: indicator.change > 0 ? 'up' :
                                    indicator.change < 0 ? 'down' : 'stable'
                            });
                        }
                    }
                });

                console.log('📊 Indicateurs sociaux/éco chargés:', this.tickerData.indicators.length);
            }
        } catch (error) {
            console.warn('Indicateurs éco indisponibles:', error.message || error);
        }
    }

    async loadSocialData() {
        try {
            let data, comparisonData;
            if (window.fetchCached) {
                data = await window.fetchCached('/api/social/statistics?days=1', 120000, 10000);
                if (data && data.success && data.statistics) {
                    this.tickerData.social = {
                        totalPosts: data.statistics.total_posts || 0,
                        positive: data.statistics.sentiment_distribution?.positive || 0,
                        negative: data.statistics.sentiment_distribution?.negative || 0
                    };
                }
                comparisonData = await window.fetchCached('/api/social/comparison-history?limit=1', 120000, 10000);
                if (comparisonData?.success && comparisonData.history?.length > 0) {
                    this.tickerData.social = this.tickerData.social || {};
                    this.tickerData.social.factorZ = comparisonData.history[0].factor_z;
                }
            } else {
                const response = await fetch('/api/social/statistics?days=1');
                if (response.status === 503) return;
                if (response.ok) {
                    data = await response.json();
                    if (data.success && data.statistics) {
                        this.tickerData.social = {
                            totalPosts: data.statistics.total_posts || 0,
                            positive: data.statistics.sentiment_distribution?.positive || 0,
                            negative: data.statistics.sentiment_distribution?.negative || 0
                        };
                    }
                }
                const comparisonResponse = await fetch('/api/social/comparison-history?limit=1');
                if (comparisonResponse.status === 503) return;
                if (comparisonResponse.ok) {
                    comparisonData = await comparisonResponse.json();
                    if (comparisonData.success && comparisonData.history?.length > 0) {
                        this.tickerData.social.factorZ = comparisonData.history[0].factor_z;
                    }
                }
            }
        } catch (error) {
            console.log('ℹ️ Données sociales non disponibles:', error.message);
        }
    }

    // Chargement des données économiques étendues (indices + commodités) — cache-only, timeout court
    async loadEconomicData90() {
        try {
            let data;
            var controller = new AbortController();
            var timer = setTimeout(function() { controller.abort(); }, 5000);
            try {
                var response = await fetch('/economic/api/markets/dashboard', { signal: controller.signal });
                clearTimeout(timer);
                if (!response.ok) return;
                data = await response.json();
            } catch (e) {
                clearTimeout(timer);
                return; // Timeout or network error — skip silently
            }
            if (data.success) {
                // Commodités
                if (data.commodities && Array.isArray(data.commodities)) {
                    this.tickerData.commodities = data.commodities.map(commodity => ({
                        symbol: commodity.symbol,
                        name: commodity.name,
                        price: commodity.current_price,
                        change: commodity.change_pct,
                        unit: commodity.unit,
                        trend: commodity.trend
                    }));
                    console.log('📊 Commodités chargées:', this.tickerData.commodities.length);
                }
                // Indices (optionnel : mettre à jour this.tickerData.stocks si nécessaire)
                // On garde les stocks chargés séparément via loadStockData()
            }
        } catch (error) {
            console.warn('Données économiques étendues indisponibles:', error.message || error);
        }
    }

    updateTickerContent() {
        const tickerItems = document.getElementById('ticker-items');
        if (!tickerItems) return;

        const items = [];

        // 1. Heure actuelle
        items.push(`
            <span class="ticker-highlight" style="font-weight:700;">
                <i class="fas fa-clock" style="margin-right:4px"></i>
                <span class="current-time">${this.getCurrentTime()}</span>
            </span>
        `);

        // 2. Articles récents avec sentiment
        if (this.tickerData.articles.length > 0) {
            this.tickerData.articles.forEach(article => {
                const sentimentClass = this.getSentimentClass(article.sentiment);
                const sentimentIcon = this.getSentimentIcon(article.sentiment);

                items.push(`
                    <span style="display:inline-flex;align-items:center;">
                        <i class="fas fa-newspaper" style="margin-right:8px;color:#60a5fa"></i>
                        <span style="font-weight:500;">${article.title}</span>
                        <span style="margin-left:8px;" class="${sentimentClass}">
                            ${sentimentIcon} ${(Math.abs(article.score) * 100).toFixed(0)}%
                        </span>
                    </span>
                `);
            });
        }

        // 3. Données boursières
        if (this.tickerData.stocks.length > 0) {
            this.tickerData.stocks.forEach(stock => {
                const trendClass = stock.trend === 'up' ? 'ticker-positive' : 'ticker-negative';
                const trendIcon = stock.trend === 'up' ? '▲' : '▼';

                items.push(`
                    <span style="display:inline-flex;align-items:center;">
                        <i class="fas fa-chart-line" style="margin-right:8px;color:#f5c542"></i>
                        <span style="font-weight:700;">${stock.name || stock.symbol}</span>
                        <span style="margin-left:8px;">${stock.price?.toFixed ? stock.price.toLocaleString('fr-FR', { maximumFractionDigits: 2 }) : stock.price}</span>
                        <span style="margin-left:8px;" class="${trendClass}">
                            ${trendIcon} ${stock.change >= 0 ? '+' : ''}${(stock.change || 0).toFixed(2)}%
                        </span>
                    </span>
                `);
            });
        }

        // 4. Indicateurs économiques
        if (this.tickerData.indicators.length > 0) {
            this.tickerData.indicators.forEach(indicator => {
                const trendIcon = indicator.trend === 'up' ? '\u2197' :
                    indicator.trend === 'down' ? '\u2198' : '\u2192';

                let displayValue = '';
                if (indicator.unit === '%') {
                    displayValue = `${(indicator.value || 0).toFixed(1)}%`;
                } else if (indicator.unit && indicator.unit.includes('Milliards')) {
                    displayValue = `${(indicator.value || 0).toLocaleString('fr-FR')} Mds`;
                } else if (indicator.unit && indicator.unit.includes('points')) {
                    displayValue = `${(indicator.value || 0).toLocaleString('fr-FR')} pts`;
                } else {
                    displayValue = `${(indicator.value || 0).toLocaleString('fr-FR')} ${indicator.unit || ''}`;
                }

                items.push(`
                    <span style="display:inline-flex;align-items:center;">
                        <i class="fas fa-chart-bar" style="margin-right:8px;color:#b388ff"></i>
                        <span style="font-weight:500;">${indicator.name}:</span>
                        <span style="margin-left:8px;font-weight:700;">${displayValue}</span>
                        ${indicator.change !== undefined ? `
                            <span style="margin-left:8px;font-size:11px;">
                                ${trendIcon} ${indicator.change > 0 ? '+' : ''}${(indicator.change || 0).toFixed(1)}
                            </span>
                        ` : ''}
                    </span>
                `);
            });
        }

        // 5. Commodités (matières premières)
        if (this.tickerData.commodities.length > 0) {
            this.tickerData.commodities.forEach(commodity => {
                const trendClass = commodity.trend === 'up' ? 'ticker-positive' :
                                   commodity.trend === 'down' ? 'ticker-negative' : 'ticker-neutral';
                const trendIcon = commodity.trend === 'up' ? '▲' : commodity.trend === 'down' ? '▼' : '➡';
                const priceFormatted = commodity.price?.toFixed ? commodity.price.toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : commodity.price;
                const unit = commodity.unit ? ` ${commodity.unit}` : '';
                items.push(`
                    <span style="display:inline-flex;align-items:center;">
                        <i class="fas fa-oil-can" style="margin-right:8px;color:#f5c542"></i>
                        <span style="font-weight:500;">${commodity.name}:</span>
                        <span style="margin-left:8px;font-weight:700;">${priceFormatted}${unit}</span>
                        <span style="margin-left:8px;" class="${trendClass}">
                            ${trendIcon} ${commodity.change >= 0 ? '+' : ''}${(commodity.change || 0).toFixed(2)}%
                        </span>
                    </span>
                `);
            });
        }

        // 6. Réseaux sociaux
        if (this.tickerData.social.totalPosts > 0) {
            items.push(`
                <span style="display:inline-flex;align-items:center;">
                    <i class="fas fa-share-alt" style="margin-right:8px;color:#4dd0e1"></i>
                    <span style="font-weight:500;">Réseaux Sociaux:</span>
                    <span style="margin-left:8px;" class="ticker-positive">${this.tickerData.social.positive} positifs</span>
                    <span style="margin:0 4px;">•</span>
                    <span class="ticker-negative">${this.tickerData.social.negative} négatifs</span>
                </span>
            `);

            if (this.tickerData.social.factorZ !== undefined) {
                const factorZClass = this.getFactorZClass(this.tickerData.social.factorZ);

                items.push(`
                    <span style="display:inline-flex;align-items:center;">
                        <i class="fas fa-balance-scale" style="margin-right:8px;color:#ffa726"></i>
                        <span style="font-weight:500;">Factor Z:</span>
                        <span style="margin-left:8px;font-weight:700;" class="${factorZClass}">
                            ${this.tickerData.social.factorZ.toFixed(3)}
                        </span>
                    </span>
                `);
            }
        }

        // Mettre à jour le contenu de manière sécurisée
        const fragment = document.createDocumentFragment();
        items.forEach((item, index) => {
            const span = document.createElement('span');
            span.innerHTML = item;
            fragment.appendChild(span);

            if (index < items.length - 1) {
                const separator = document.createElement('span');
                separator.style.cssText = 'margin:0 16px;color:rgba(255,255,255,0.2)';
                separator.textContent = '\u2022';
                fragment.appendChild(separator);
            }
        });

        // Clear and add the fragment
        tickerItems.innerHTML = '';
        tickerItems.appendChild(fragment);

        // Dupliquer le contenu pour un défilement continu
        const fragmentCopy = fragment.cloneNode(true);
        tickerItems.appendChild(fragmentCopy);

        // Calculer la largeur d'une copie pour l'animation
        this.singleContentWidth = tickerItems.offsetWidth / 2;
    }

    startSmoothScroll() {
        const tickerContent = document.getElementById('ticker-content');
        const tickerItems = document.getElementById('ticker-items');

        if (!tickerContent || !tickerItems) return;

        // Fonction pour obtenir la largeur d'une copie
        const getSingleWidth = () => {
            if (this.singleContentWidth > 0) {
                return this.singleContentWidth;
            }
            // Fallback : calcul basé sur le DOM
            return tickerItems.offsetWidth / 2;
        };

        const animate = (timestamp) => {
            if (!this.lastTimestamp) this.lastTimestamp = timestamp;

            const deltaTime = timestamp - this.lastTimestamp;
            this.lastTimestamp = timestamp;

            if (!this.isPaused) {
                const moveDistance = (this.scrollSpeed * deltaTime) / 1000;
                this.position -= moveDistance;

                const singleWidth = getSingleWidth();
                // Quand la première copie est complètement hors écran
                if (Math.abs(this.position) >= singleWidth) {
                    // Décaler la position pour utiliser la seconde copie
                    this.position += singleWidth;
                }

                tickerItems.style.transform = `translateX(${this.position}px)`;
            }

            this.animationFrame = requestAnimationFrame(animate);
        };

        this.animationFrame = requestAnimationFrame(animate);
    }

    startAutoRefresh() {
        // Rafraîchir toutes les 5 minutes (réduit charge serveur)
        this.updateInterval = setInterval(() => {
            this.loadAllData();
        }, 300000);

        // Mettre à jour l'heure chaque seconde
        setInterval(() => {
            this.updateClock();
        }, 1000);
    }

    updateClock() {
        const timeElements = document.querySelectorAll('.current-time');
        timeElements.forEach(el => {
            el.textContent = this.getCurrentTime();
        });
    }

    toggleAnimation() {
        this.isPaused = !this.isPaused;
        const toggleBtn = document.getElementById('ticker-toggle');

        if (this.isPaused) {
            toggleBtn.innerHTML = safeHTML`<i class="fas fa-play"></i>`;
        } else {
            toggleBtn.innerHTML = safeHTML`<i class="fas fa-pause"></i>`;
        }
    }

    showError() {
        const tickerItems = document.getElementById('ticker-items');
        if (tickerItems) {
            tickerItems.innerHTML = safeHTML`
                <span class="text-red-400">
                    <i class="fas fa-exclamation-triangle mr-2"></i>
                    Erreur de chargement des données
                </span>
            `;
        }
    }

    // Utilitaires
    getCurrentTime() {
        const now = new Date();
        return now.toLocaleTimeString('fr-FR', {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit'
        });
    }

    getSentimentClass(sentiment) {
        switch (sentiment?.toLowerCase()) {
            case 'positive': return 'ticker-positive';
            case 'negative': return 'ticker-negative';
            case 'neutral_positive': return 'text-blue-400';
            case 'neutral_negative': return 'text-yellow-400';
            default: return 'ticker-neutral';
        }
    }

    getSentimentIcon(sentiment) {
        switch (sentiment?.toLowerCase()) {
            case 'positive': return '😊';
            case 'negative': return '😟';
            case 'neutral_positive': return '🙂';
            case 'neutral_negative': return '😐';
            default: return '😶';
        }
    }

    getFactorZClass(factorZ) {
        const absZ = Math.abs(factorZ);
        if (absZ > 2.5) return 'ticker-negative';
        if (absZ > 1.5) return 'ticker-warning';
        if (absZ > 0.5) return 'ticker-neutral';
        return 'ticker-positive';
    }

    truncateText(text, maxLength) {
        if (!text) return '';
        return text.length > maxLength ? text.substring(0, maxLength) + '...' : text;
    }

    destroy() {
        if (this.updateInterval) {
            clearInterval(this.updateInterval);
        }
        if (this.animationFrame) {
            cancelAnimationFrame(this.animationFrame);
        }
        if (this._heightObserver) { this._heightObserver.disconnect(); this._heightObserver = null; }
        const banner = document.getElementById('ticker-banner');
        if (banner) {
            banner.remove();
        }
        document.documentElement.style.setProperty('--ticker-height', '0px');
    }
}

// Initialisation automatique
document.addEventListener('DOMContentLoaded', function () {
    // Attendre que les autres scripts soient chargés
    setTimeout(() => {
        window.tickerBanner = new TickerBanner();
        window.tickerBanner.initialize();
        console.log('✅ TickerBanner initialisé globalement');
    }, 1000);
});

console.log('✅ ticker-banner.js chargé');
