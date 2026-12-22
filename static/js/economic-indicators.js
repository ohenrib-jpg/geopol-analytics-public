// static/js/economic-indicators.js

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
 * Gestionnaire des Indicateurs Économiques Internationaux
 */

const EconomicIndicators = {
    currentTab: 'indices',
    charts: {},
    data: {},
    _watchlistSymbols: new Set(),
    _showWatchlistOnly: false,

    /**
     * Initialisation du module
     */
    async init() {
        console.log('📊 Initialisation Economic Indicators');
        await this.loadWatchlist();
        this.loadInitialData();
    },

    /**
     * Charge la watchlist utilisateur pour marquer les boutons ★
     */
    async loadWatchlist() {
        try {
            const response = await fetch('/economic/api/watchlist/my');
            if (!response.ok) return;
            const result = await response.json();
            if (result.success && Array.isArray(result.data)) {
                this._watchlistSymbols = new Set(result.data.map(w => w.symbol));
            }
        } catch (e) {
            // Watchlist non critique — continuer sans
            console.warn('[EconomicIndicators] Watchlist indisponible:', e);
        }
    },

    /**
     * Charge les données initiales
     */
    async loadInitialData() {
        this.showSkeletons();
        try {
            // Route modulaire active (remplace /api/economic/dashboard qui n'est pas enregistrée)
            const response = await fetch('/economic/api/markets/dashboard');
            const result = await response.json();

            if (result.success) {
                // Normaliser : la nouvelle route retourne {indices:[...], commodities:[...]}
                this.data = {
                    indices: this._arrayToIndexedMap(result.indices, 'symbol'),
                    commodities: this._arrayToIndexedMap(result.commodities, 'symbol'),
                    currencies: this._arrayToIndexedMap(result.currencies || [], 'symbol'),
                    connector_status: result.connector_status || {},
                    meta: result.meta || {},
                };
                this.renderConnectorStatus(result.connector_status);
                this.renderIndices();
                this.renderCommodities();
                this.renderCurrencies();
                this.updateStaleWarning();
                this.loadSanctionsSummary();
            } else {
                this.showError(result.error || 'Erreur chargement données');
            }
        } catch (error) {
            console.error('❌ Erreur chargement données:', error);
            this.showError('Erreur de chargement des données économiques. Vérifiez que le serveur est démarré.');
        }
    },

    /**
     * Convertit un tableau [{symbol, ...}] en map {symbol: {...}}
     */
    _arrayToIndexedMap(arr, key) {
        if (!Array.isArray(arr)) return arr || {};
        const map = {};
        arr.forEach(item => { if (item[key]) map[item[key]] = item; });
        return map;
    },

    /**
     * Affiche les squelettes de chargement dans les grids
     */
    showSkeletons() {
        const grids = ['indices-grid', 'commodities-grid', 'currencies-grid'];
        grids.forEach(id => {
            const grid = document.getElementById(id);
            if (!grid) return;
            grid.textContent = '';
            for (let i = 0; i < 4; i++) {
                const skeleton = document.createElement('div');
                skeleton.className = 'animate-pulse bg-slate-700 rounded-xl h-32 w-full';
                grid.appendChild(skeleton);
            }
        });
    },

    /**
     * Affiche l'état des connecteurs (bannière en haut)
     */
    renderConnectorStatus(status) {
        const container = document.getElementById('connector-status-bar');
        if (!container || !status) return;

        const badges = Object.entries(status).map(([name, info]) => {
            const color = info.status === 'ok' ? 'bg-green-900 text-green-300'
                : info.status === 'degraded' ? 'bg-orange-900 text-orange-300'
                : 'bg-red-900 text-red-300';
            const icon = info.status === 'ok' ? '✓' : info.status === 'degraded' ? '⚠' : '✗';
            return `<span class="${color} px-2 py-1 rounded-full text-xs font-medium">${escapeHtml(name)} ${icon}</span>`;
        });

        if (badges.length > 0) {
            container.innerHTML = badges.join('');
            container.classList.remove('hidden');
        }
    },

    /**
     * Affiche ou masque l'alerte données stalées selon les données
     */
    updateStaleWarning() {
        const warning = document.getElementById('stale-data-warning');
        if (!warning || !this.data || !this.data.meta) return;
        const staleCount = this.data.meta.stale_count || 0;
        if (staleCount > 0) {
            warning.classList.remove('hidden');
        } else {
            warning.classList.add('hidden');
        }
    },

    /**
     * Change d'onglet
     */
    switchTab(tabName) {
        // Masquer tous les onglets
        document.querySelectorAll('.eco-tab-content').forEach(tab => {
            tab.classList.add('hidden');
        });

        // Désactiver tous les boutons
        document.querySelectorAll('.eco-tab').forEach(btn => {
            btn.classList.remove('active');
        });

        // Activer l'onglet sélectionné
        const contentTab = document.getElementById(`tab-${tabName}`);
        if (contentTab) {
            contentTab.classList.remove('hidden');
        }

        const button = document.querySelector(`.eco-tab[data-tab="${tabName}"]`);
        if (button) {
            button.classList.add('active');
        }

        this.currentTab = tabName;

        // Charger les données si nécessaire
        if (tabName === 'brics' && !this.data.brics) {
            this.loadBricsData();
        }
    },

    /**
     * Rafraîchit toutes les données
     */
    async refreshAll(event) {
        event.preventDefault();
        const btn = event.currentTarget;
        const icon = btn.querySelector('i');

        if (icon) {
            icon.classList.add('fa-spin');
        }

        try {
            await this.loadInitialData();
            this.showSuccess('Données actualisées');
        } catch (error) {
            this.showError('Erreur lors de l\'actualisation');
        } finally {
            if (icon) {
                icon.classList.remove('fa-spin');
            }
        }
    },

    /**
     * Affiche les indices boursiers.
     * Les métadonnées (nom, pays, drapeau) proviennent directement du backend
     * via /economic/api/markets/dashboard → plus de hardcodes ici.
     */
    renderIndices() {
        const grid = document.getElementById('indices-grid');
        if (!grid || !this.data.indices) return;

        grid.textContent = '';

        const filterWatchlist = this._showWatchlistOnly;
        const watchlistSymbols = this._watchlistSymbols || new Set();

        Object.entries(this.data.indices).forEach(([symbol, data]) => {
            if (data.error) return;
            if (filterWatchlist && !watchlistSymbols.has(symbol)) return;

            // Métadonnées venant du backend (plus de mapping hardcodé)
            const name = data.name || symbol;
            const country = data.country || data.region || '';
            const flag = data.flag || '';
            const flagEmoji = flag ? this._flagEmoji(flag) : '📊';
            const change = data.change_pct || data.change_percent || 0;
            const isPositive = change >= 0;
            const price = data.current_price || data.value;
            const cacheAge = data.cache_age_minutes;
            const isStale = data.is_stale || (cacheAge !== null && cacheAge !== undefined && cacheAge > 30);
            const inWatchlist = watchlistSymbols.has(symbol);

            // Badge de fraîcheur des données
            let freshnessBadge = '';
            if (cacheAge !== null && cacheAge !== undefined) {
                if (isStale) {
                    freshnessBadge = `<span class="text-orange-400 text-xs ml-1" title="Données en cache">il y a ${cacheAge}min</span>`;
                } else {
                    freshnessBadge = `<span class="text-green-400 text-xs ml-1">récent</span>`;
                }
            }

            const card = document.createElement('div');
            card.className = `indicator-card ${isStale ? 'border-l-2 border-orange-500' : 'border-l-2 border-green-500'}`;
            card.dataset.symbol = symbol;
            card.innerHTML = safeHTML`
                <div class="flex justify-between items-start mb-3">
                    <div class="flex items-start gap-2">
                        <span class="text-2xl">${flagEmoji}</span>
                        <div>
                            <p class="text-sm text-gray-600">${country}</p>
                            ${freshnessBadge}
                        </div>
                    </div>
                    <div class="flex items-center gap-1">
                        <span class="px-2 py-1 rounded text-xs font-semibold ${isPositive ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'}">
                            ${isPositive ? '▲' : '▼'} ${Math.abs(change).toFixed(2)}%
                        </span>
                        <button class="watchlist-btn text-lg leading-none ${inWatchlist ? 'text-yellow-400' : 'text-gray-400 hover:text-yellow-400'}"
                                data-symbol="${symbol}" data-name="${name}" title="${inWatchlist ? 'Retirer des favoris' : 'Ajouter aux favoris'}"
                                onclick="EconomicIndicators.toggleWatchlist('${symbol}', '${name}', this)">★</button>
                    </div>
                </div>
                <h4 class="font-bold text-gray-800 text-lg mb-1">${name}</h4>
                <div class="flex items-baseline">
                    <span class="text-2xl font-bold ${isPositive ? 'indicator-value-up' : 'indicator-value-down'}">
                        ${this.formatNumber(price)}
                    </span>
                    <span class="text-sm text-gray-500 ml-2">${data.currency || ''}</span>
                </div>
                <div class="mt-3 pt-3 border-t border-gray-200 grid grid-cols-3 gap-2 text-xs">
                    <div>
                        <p class="text-gray-500">Haut</p>
                        <p class="font-semibold">${this.formatNumber(data.high)}</p>
                    </div>
                    <div>
                        <p class="text-gray-500">Bas</p>
                        <p class="font-semibold">${this.formatNumber(data.low)}</p>
                    </div>
                    <div>
                        <p class="text-gray-500">Vol.</p>
                        <p class="font-semibold">${this.formatVolume(data.volume)}</p>
                    </div>
                </div>
            `;
            grid.appendChild(card);
        });

        this.renderIndicesChart();
    },

    /**
     * Convertit un code de drapeau ISO 2 lettres en emoji drapeau.
     */
    _flagEmoji(code) {
        if (!code || code.length !== 2) return '🌐';
        const OFFSET = 127397;
        return String.fromCodePoint(...code.toUpperCase().split('').map(c => c.charCodeAt(0) + OFFSET));
    },

    /**
     * Ajoute/retire un symbole de la watchlist.
     */
    async toggleWatchlist(symbol, name, btn) {
        const isInWatchlist = btn.classList.contains('text-yellow-400');
        try {
            if (isInWatchlist) {
                const response = await fetch(`/economic/api/watchlist/remove/${encodeURIComponent(symbol)}`, { method: 'DELETE' });
                const result = await response.json();
                if (result.success) {
                    btn.classList.remove('text-yellow-400');
                    btn.classList.add('text-gray-400');
                    if (this._watchlistSymbols) this._watchlistSymbols.delete(symbol);
                }
            } else {
                const response = await fetch('/economic/api/watchlist/add', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ symbol, name, type: 'index' })
                });
                const result = await response.json();
                if (result.success) {
                    btn.classList.add('text-yellow-400');
                    btn.classList.remove('text-gray-400');
                    if (!this._watchlistSymbols) this._watchlistSymbols = new Set();
                    this._watchlistSymbols.add(symbol);
                }
            }
        } catch (e) {
            console.error('❌ Erreur watchlist:', e);
        }
    },

    /**
     * Filtre les indices : "Tous" ou "Ma liste"
     */
    filterIndices(mode) {
        this._showWatchlistOnly = (mode === 'watchlist');
        document.querySelectorAll('.filter-btn').forEach(b => {
            const isActive = b.dataset.filter === mode;
            b.classList.toggle('active', isActive);
            // Mise à jour visuelle Tailwind
            if (isActive) {
                b.classList.add('bg-gray-800', 'text-white');
                b.classList.remove('bg-white', 'text-gray-600', 'bg-slate-800', 'text-slate-400');
            } else {
                b.classList.remove('bg-gray-800', 'text-white');
                b.classList.add('bg-white', 'text-gray-600');
            }
        });
        this.renderIndices();
    },

    /**
     * Affiche les matières premières.
     * Les métadonnées (nom, unité) proviennent du backend — plus de hardcodes.
     */
    renderCommodities() {
        const grid = document.getElementById('commodities-grid');
        if (!grid || !this.data.commodities) return;

        grid.textContent = '';

        Object.entries(this.data.commodities).forEach(([symbol, data]) => {
            if (data.error) return;

            // Métadonnées venant du backend
            const name = data.name || symbol;
            const unit = data.unit || 'unité';
            const change = data.change_pct || data.change_percent || 0;
            const isPositive = change >= 0;
            const price = data.current_price || data.value;

            const card = document.createElement('div');
            card.className = 'indicator-card';
            card.innerHTML = safeHTML`
                <div class="flex justify-between items-center mb-4">
                    <div class="flex items-center">
                        <span class="text-4xl mr-3">📦</span>
                        <div>
                            <h4 class="font-bold text-gray-800">${name}</h4>
                            <p class="text-xs text-gray-500">Par ${unit}</p>
                        </div>
                    </div>
                    <span class="px-3 py-1 rounded-full text-sm font-bold ${isPositive ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}">
                        ${isPositive ? '+' : ''}${change.toFixed(2)}%
                    </span>
                </div>
                <div class="text-3xl font-bold ${isPositive ? 'indicator-value-up' : 'indicator-value-down'}">
                    $${this.formatNumber(price)}
                </div>
                <div class="mt-4 grid grid-cols-2 gap-3 text-sm">
                    <div class="bg-gray-50 p-2 rounded">
                        <p class="text-gray-600 text-xs">Maximum</p>
                        <p class="font-semibold">${this.formatNumber(data.high)}</p>
                    </div>
                    <div class="bg-gray-50 p-2 rounded">
                        <p class="text-gray-600 text-xs">Minimum</p>
                        <p class="font-semibold">${this.formatNumber(data.low)}</p>
                    </div>
                </div>
            `;
            grid.appendChild(card);
        });

        this.renderCommoditiesChart();
    },

    /**
     * Affiche les devises.
     * Les métadonnées (nom, label) proviennent du backend — plus de hardcodes.
     */
    renderCurrencies() {
        const grid = document.getElementById('currencies-grid');
        if (!grid || !this.data.currencies) return;

        grid.textContent = '';

        const entries = Object.entries(this.data.currencies);
        if (entries.length === 0) {
            grid.innerHTML = '<p class="text-gray-500 text-sm col-span-full">Aucune donnée de change disponible.</p>';
            return;
        }

        entries.forEach(([symbol, data]) => {
            if (data.error) return;

            const name = data.name || symbol;
            const change = data.change_pct || data.change_percent || 0;
            const isPositive = change >= 0;
            const price = data.current_price || data.value;

            const card = document.createElement('div');
            card.className = 'indicator-card';
            card.innerHTML = safeHTML`
                <div class="text-center mb-3">
                    <div class="text-3xl mb-2">💱</div>
                    <h4 class="font-bold text-gray-700 text-sm">${name}</h4>
                </div>
                <div class="text-center">
                    <div class="text-3xl font-bold ${isPositive ? 'indicator-value-up' : 'indicator-value-down'}">
                        ${(parseFloat(price) || 0).toFixed(4)}
                    </div>
                    <span class="inline-block mt-2 px-3 py-1 rounded-full text-sm font-semibold ${isPositive ? 'bg-green-100 text-green-700' : 'bg-red-100 text-red-700'}">
                        ${isPositive ? '▲' : '▼'} ${Math.abs(change).toFixed(2)}%
                    </span>
                </div>
            `;
            grid.appendChild(card);
        });

        this.renderCurrenciesChart();
    },

    /**
     * Graphique des indices
     */
    renderIndicesChart() {
        const ctx = document.getElementById('indicesChart');
        if (!ctx || !this.data.indices) return;

        if (this.charts.indices) {
            this.charts.indices.destroy();
        }

        const labels = [];
        const values = [];
        const colors = [];

        Object.entries(this.data.indices).forEach(([symbol, data]) => {
            if (data.error) return;
            const name = data.name || symbol.replace('^', '').replace('.SS', '');
            labels.push(name);
            const price = data.current_price || data.value || 0;
            values.push(price);
            const change = data.change_pct || data.change_percent || 0;
            colors.push(change >= 0 ? '#10b981' : '#ef4444');
        });

        this.charts.indices = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Valeur actuelle',
                    data: values,
                    backgroundColor: colors,
                    borderRadius: 6
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: true,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: (context) => {
                                return `${this.formatNumber(context.parsed.y)} USD`;
                            }
                        }
                    }
                },
                scales: {
                    y: { beginAtZero: false }
                }
            }
        });
    },

    /**
     * Graphique des commodités
     */
    renderCommoditiesChart() {
        const ctx = document.getElementById('commoditiesChart');
        if (!ctx || !this.data.commodities) return;

        if (this.charts.commodities) {
            this.charts.commodities.destroy();
        }

        const labels = [];
        const values = [];

        Object.entries(this.data.commodities).forEach(([symbol, data]) => {
            if (data.error) return;
            labels.push(data.name || symbol.replace('=F', ''));
            values.push(data.current_price || data.value || 0);
        });

        this.charts.commodities = new Chart(ctx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Prix (USD)',
                    data: values,
                    borderColor: '#f59e0b',
                    backgroundColor: 'rgba(245, 158, 11, 0.1)',
                    tension: 0.4,
                    fill: true
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: true,
                plugins: {
                    legend: { display: false }
                }
            }
        });
    },

    /**
     * Graphique des devises
     */
    renderCurrenciesChart() {
        const ctx = document.getElementById('currenciesChart');
        if (!ctx || !this.data.currencies) return;

        if (this.charts.currencies) {
            this.charts.currencies.destroy();
        }

        const labels = [];
        const values = [];

        Object.entries(this.data.currencies).forEach(([symbol, data]) => {
            if (data.error) return;
            labels.push(data.name || symbol.replace('=X', ''));
            values.push(data.current_price || data.value || 0);
        });

        this.charts.currencies = new Chart(ctx, {
            type: 'radar',
            data: {
                labels: labels,
                datasets: [{
                    label: 'Taux de change',
                    data: values,
                    backgroundColor: 'rgba(59, 130, 246, 0.2)',
                    borderColor: '#3b82f6',
                    pointBackgroundColor: '#3b82f6'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: true
            }
        });
    },

    /**
     * Charge les données Banque Mondiale
     */
    async fetchWorldBank() {
        const countrySelect = document.getElementById('wb-country');
        const indicatorSelect = document.getElementById('wb-indicator');
        const yearsInput = document.getElementById('wb-years');

        const countries = Array.from(countrySelect.selectedOptions).map(o => o.value);
        const indicator = indicatorSelect.value;
        const years = parseInt(yearsInput.value);

        if (countries.length === 0) {
            this.showError('Sélectionnez au moins un pays');
            return;
        }

        try {
            const response = await fetch('/api/economic/worldbank/fetch', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ countries, indicator, years })
            });

            const result = await response.json();

            if (result.success) {
                this.renderWorldBankResults(result.data, indicator);
            } else {
                this.showError(result.error);
            }
        } catch (error) {
            console.error('❌ Erreur World Bank:', error);
            this.showError('Erreur de récupération des données');
        }
    },

    /**
     * Affiche les résultats Banque Mondiale
     */
    renderWorldBankResults(data, indicator) {
        const container = document.getElementById('worldbank-results');
        if (!container) return;

        container.innerHTML = safeHTML`<h3 class="text-xl font-bold mb-4 text-gray-800">Résultats</h3>`;

        Object.entries(data).forEach(([country, countryData]) => {
            if (countryData.error || countryData.length === 0) return;

            const div = document.createElement('div');
            div.className = 'mb-6';

            const countryName = countryData[0]?.country_name || country;
            const indicatorName = countryData[0]?.indicator_name || indicator;

            let tableHTML = `
                <h4 class="font-bold text-lg mb-2">${countryName}</h4>
                <p class="text-sm text-gray-600 mb-3">${indicatorName}</p>
                <table class="min-w-full border">
                    <thead class="bg-gray-100">
                        <tr>
                            <th class="px-4 py-2 border">Année</th>
                            <th class="px-4 py-2 border">Valeur</th>
                        </tr>
                    </thead>
                    <tbody>
            `;

            countryData.forEach(entry => {
                tableHTML += `
                    <tr class="hover:bg-gray-50">
                        <td class="px-4 py-2 border font-semibold">${entry.year}</td>
                        <td class="px-4 py-2 border">${this.formatNumber(entry.value)}</td>
                    </tr>
                `;
            });

            tableHTML += '</tbody></table>';
            div.textContent = tableHTML;
            container.appendChild(div);
        });
    },

    /**
     * Charge le résumé des sanctions
     */
    async loadSanctionsSummary() {
        try {
            const response = await fetch('/api/economic/sanctions/summary');
            const result = await response.json();

            if (result.success) {
                const summary = result.data;

                document.getElementById('sanctions-total').textContent = summary.total.toLocaleString();
                document.getElementById('sanctions-countries').textContent = summary.by_country.length;
                document.getElementById('sanctions-types').textContent = summary.by_type.length;

                this.renderSanctionsCharts(summary);
            }
        } catch (error) {
            console.error('❌ Erreur sanctions summary:', error);
        }
    },

    /**
     * Récupère les sanctions complètes
     */
    async fetchSanctions() {
        try {
            const response = await fetch('/api/economic/sanctions/fetch', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({})
            });

            const result = await response.json();

            if (result.success) {
                this.renderSanctionsList(result.data.sanctions);
                this.showSuccess(`${result.data.total} sanctions chargées`);
            }
        } catch (error) {
            console.error('❌ Erreur fetch sanctions:', error);
        }
    },

    /**
     * Affiche la liste des sanctions
     */
    renderSanctionsList(sanctions) {
        const container = document.getElementById('sanctions-list');
        if (!container) return;

        container.textContent = '';

        sanctions.slice(0, 50).forEach(sanction => {
            const div = document.createElement('div');
            div.className = 'sanction-item';
            div.innerHTML = safeHTML`
                <div class="flex justify-between items-start">
                    <div class="flex-1">
                        <h4 class="font-bold text-gray-800">${sanction.name}</h4>
                        <p class="text-sm text-gray-600 mt-1">
                            <span class="font-semibold">Type:</span> ${sanction.type} |
                            <span class="font-semibold">Pays:</span> ${sanction.countries.join(', ')}
                        </p>
                        ${sanction.reason ? `<p class="text-xs text-gray-500 mt-2">${sanction.reason}</p>` : ''}
                    </div>
                    <span class="px-2 py-1 bg-red-600 text-white text-xs rounded">${sanction.sanctions.join(', ')}</span>
                </div>
            `;
            container.appendChild(div);
        });
    },

    /**
     * Graphiques des sanctions
     */
    renderSanctionsCharts(summary) {
        // Graphique par pays
        const ctxCountry = document.getElementById('sanctionsCountryChart');
        if (ctxCountry) {
            if (this.charts.sanctionsCountry) {
                this.charts.sanctionsCountry.destroy();
            }

            this.charts.sanctionsCountry = new Chart(ctxCountry, {
                type: 'bar',
                data: {
                    labels: summary.by_country.map(c => c.country),
                    datasets: [{
                        label: 'Nombre de sanctions',
                        data: summary.by_country.map(c => c.count),
                        backgroundColor: '#ef4444'
                    }]
                },
                options: {
                    indexAxis: 'y',
                    responsive: true,
                    maintainAspectRatio: true
                }
            });
        }

        // Graphique par type
        const ctxType = document.getElementById('sanctionsTypeChart');
        if (ctxType) {
            if (this.charts.sanctionsType) {
                this.charts.sanctionsType.destroy();
            }

            this.charts.sanctionsType = new Chart(ctxType, {
                type: 'doughnut',
                data: {
                    labels: summary.by_type.map(t => t.type),
                    datasets: [{
                        data: summary.by_type.map(t => t.count),
                        backgroundColor: ['#ef4444', '#f59e0b', '#10b981', '#3b82f6', '#8b5cf6']
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: true
                }
            });
        }
    },

    /**
     * Charge les données BRICS
     */
    async loadBricsData() {
        try {
            const response = await fetch('/api/economic/brics');
            const result = await response.json();

            if (result.success) {
                this.data.brics = result.data;
                this.renderBricsCharts();
            }
        } catch (error) {
            console.error('❌ Erreur BRICS:', error);
        }
    },

    /**
     * Graphiques BRICS
     */
    renderBricsCharts() {
        if (!this.data.brics) return;

        const countries = ['BR', 'RU', 'IN', 'CN', 'ZA'];
        const countryNames = {
            'BR': 'Brésil',
            'RU': 'Russie',
            'IN': 'Inde',
            'CN': 'Chine',
            'ZA': 'Afr. Sud'
        };

        // PIB
        const ctxGdp = document.getElementById('bricsGdpChart');
        if (ctxGdp && this.data.brics.gdp) {
            if (this.charts.bricsGdp) {
                this.charts.bricsGdp.destroy();
            }

            const gdpData = countries.map(c => {
                const data = this.data.brics.gdp[c];
                if (data && data.length > 0) {
                    return data[0].value / 1e9; // Convertir en milliards
                }
                return 0;
            });

            this.charts.bricsGdp = new Chart(ctxGdp, {
                type: 'bar',
                data: {
                    labels: countries.map(c => countryNames[c]),
                    datasets: [{
                        label: 'PIB (Milliards USD)',
                        data: gdpData,
                        backgroundColor: ['#10b981', '#3b82f6', '#f59e0b', '#ef4444', '#8b5cf6']
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: true
                }
            });
        }

        // Inflation
        const ctxInflation = document.getElementById('bricsInflationChart');
        if (ctxInflation && this.data.brics.inflation) {
            if (this.charts.bricsInflation) {
                this.charts.bricsInflation.destroy();
            }

            const inflationData = countries.map(c => {
                const data = this.data.brics.inflation[c];
                if (data && data.length > 0) {
                    return data[0].value;
                }
                return 0;
            });

            this.charts.bricsInflation = new Chart(ctxInflation, {
                type: 'line',
                data: {
                    labels: countries.map(c => countryNames[c]),
                    datasets: [{
                        label: 'Inflation (%)',
                        data: inflationData,
                        borderColor: '#ef4444',
                        backgroundColor: 'rgba(239, 68, 68, 0.1)',
                        tension: 0.4,
                        fill: true
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: true
                }
            });
        }
    },

    /**
     * Exporte les données
     */
    exportData() {
        const dataStr = JSON.stringify(this.data, null, 2);
        const dataBlob = new Blob([dataStr], { type: 'application/json' });
        const url = URL.createObjectURL(dataBlob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `economic-indicators-${Date.now()}.json`;
        link.click();
        URL.revokeObjectURL(url);
        this.showSuccess('Données exportées');
    },

    /**
     * Utilitaires de formatage
     */
    formatNumber(num) {
        if (!num) return '0';
        return parseFloat(num).toLocaleString('fr-FR', {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        });
    },

    formatVolume(vol) {
        if (!vol) return '0';
        if (vol >= 1e9) return `${(vol / 1e9).toFixed(1)}B`;
        if (vol >= 1e6) return `${(vol / 1e6).toFixed(1)}M`;
        if (vol >= 1e3) return `${(vol / 1e3).toFixed(1)}K`;
        return vol.toString();
    },

    /**
     * Messages utilisateur
     */
    showSuccess(message) {
        console.log('✅', message);
        // Implémenter une vraie notification si nécessaire
    },

    showError(message) {
        console.error('❌', message);
        alert(message);
    }
};

// Note: l'initialisation est appelée depuis le template (DOMContentLoaded inline)
// Pas d'auto-init ici pour éviter la double initialisation.
