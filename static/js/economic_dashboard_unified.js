// ============================================================================
// DASHBOARD ÉCONOMIQUE UNIFIÉ - GEOPOL ANALYTICS
// ============================================================================

// ============================================================================
// VARIABLES GLOBALES
// ============================================================================

let charts = {
    france: null,
    international: null,
    trade: null,
    crypto: null,
    mainIndex: null
};

// Stockage des séries d'indicateurs pour chaque graphique
let chartSeries = {
    france: { main: null, sma20: null, sma50: null, ema: null },
    international: { main: null, sma20: null, ema: null },
    trade: { main: null },
    crypto: { main: null },
    mainIndex: { main: null }
};

// Stockage des données brutes pour recalcul des indicateurs
let chartData = {
    france: null,
    international: null,
    trade: null,
    crypto: null,
    mainIndex: null
};

let currentTab = 'france';
let userSectors = [];
let refreshIntervalId = null;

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

// ============================================================================
// GESTION DES ONGLETS
// ============================================================================

function switchTab(tabName) {
    // Masquer tous les contenus
    document.querySelectorAll('.tab-content').forEach(content => {
        content.classList.add('hidden');
        content.classList.remove('active');
    });

    // Désactiver tous les boutons
    document.querySelectorAll('.tab-button').forEach(button => {
        button.classList.remove('active');
    });

    // Activer l'onglet sélectionné
    document.getElementById(`content-${tabName}`).classList.remove('hidden');
    document.getElementById(`content-${tabName}`).classList.add('active');
    document.getElementById(`tab-${tabName}`).classList.add('active');

    currentTab = tabName;

    // Charger les données spécifiques à l'onglet
    switch (tabName) {
        case 'france':
            loadFranceData();
            break;
        case 'international':
            loadInternationalData();
            break;
        case 'stocks':
            loadStocksData();
            break;
        case 'trade':
            loadTradeData();
            break;
        case 'crypto':
            loadCryptoData();
            break;
        case 'settings':
            loadSettings();
            break;
    }

    console.log(`📑 Onglet activé: ${tabName}`);
}

// ============================================================================
// ONGLET FRANCE
// ============================================================================

async function loadFranceData() {
    console.log('🇫🇷 Chargement des données France...');

    try {
        // Charger les indicateurs avec fallback
        await loadFranceIndicatorsWithFallback();

        // Charger le graphique CAC 40 avec fallback
        await loadCac40ChartWithFallback();

    } catch (error) {
        console.error('❌ Erreur chargement France:', error);
    }
}

// Fonction pour charger les VRAIES données Eurostat avec fallback minimal
async function loadFranceIndicatorsWithFallback() {
    const eurostatGrid = document.getElementById('eurostatIndicatorsGrid');
    const inseeGrid = document.getElementById('inseeIndicatorsGrid');

    // === EUROSTAT (PRIORITAIRE - VRAIES DONNÉES) ===
    let eurostatRealData = false;

    try {
        console.log('📡 Tentative de récupération des vraies données Eurostat...');
        const response = await fetch('/indicators/france/api/eurostat');

        if (response.ok) {
            const data = await response.json();

            if (data.success && data.indicators) {
                // Transformer les données Eurostat en format affichable
                const eurostatCards = transformEurostatData(data.indicators, true); // true = données réelles

                if (eurostatCards.length > 0) {
                    console.log(`✅ ${eurostatCards.length} indicateurs Eurostat RÉELS chargés !`);
                    renderIndicatorCards(eurostatGrid, eurostatCards);
                    eurostatRealData = true;

                    // Ajouter un badge de statut global
                    addDataStatusBadge(eurostatGrid, true);
                } else {
                    throw new Error('Aucune donnée valide');
                }
            } else {
                throw new Error('Format de données invalide');
            }
        } else {
            throw new Error(`HTTP ${response.status}`);
        }
    } catch (error) {
        console.error(`❌ Eurostat API échoué: ${error.message}`);
        console.log('⚠️ Affichage du message d\'erreur Eurostat');

        eurostatGrid.innerHTML = safeHTML`
            <div class="col-span-full bg-yellow-900/20 border border-yellow-600/50 rounded-xl p-6 text-center">
                <i class="fas fa-exclamation-triangle text-yellow-400 text-3xl mb-3"></i>
                <p class="text-yellow-200 font-semibold mb-2">Données Eurostat temporairement indisponibles</p>
                <p class="text-yellow-300/70 text-sm">
                    Vérifiez votre connexion internet ou réessayez dans quelques instants.<br>
                    Les données seront chargées automatiquement dès que l'API Eurostat répondra.
                </p>
                <button onclick="loadFranceData()" class="mt-4 bg-yellow-600 hover:bg-yellow-700 text-white px-4 py-2 rounded-lg text-sm transition">
                    <i class="fas fa-sync-alt mr-2"></i>Réessayer
                </button>
            </div>
        `;
    }

    // === INSEE (avec Eurostat en fallback si disponible) ===
    try {
        console.log('📡 Tentative de récupération des données INSEE...');
        const response = await fetch('/indicators/france/api/insee');

        if (response.ok) {
            const data = await response.json();

            if (data.success && data.indicators) {
                const indicators = Array.isArray(data.indicators)
                    ? data.indicators
                    : Object.values(data.indicators);

                if (indicators.length > 0) {
                    console.log(`✅ ${indicators.length} indicateurs INSEE chargés !`);
                    renderIndicatorCards(inseeGrid, indicators);
                } else {
                    throw new Error('Aucune donnée INSEE');
                }
            } else {
                throw new Error('Format invalide');
            }
        } else {
            throw new Error(`HTTP ${response.status}`);
        }
    } catch (error) {
        console.error(`❌ INSEE API échoué: ${error.message}`);
        console.log('⚠️ Affichage du message d\'info INSEE');

        inseeGrid.innerHTML = safeHTML`
            <div class="col-span-full bg-blue-900/20 border border-blue-600/50 rounded-xl p-6 text-center">
                <i class="fas fa-info-circle text-blue-400 text-3xl mb-3"></i>
                <p class="text-blue-200 font-semibold mb-2">Données INSEE en cours de chargement</p>
                <p class="text-blue-300/70 text-sm">
                    Le scraping INSEE n'est pas encore configuré.<br>
                    Toutes les données économiques françaises sont disponibles via Eurostat ci-dessus.
                </p>
            </div>
        `;
    }
}

// Fonction pour ajouter un badge de statut des données
function addDataStatusBadge(container, isRealData) {
    if (!container) return;

    const badge = document.createElement('div');
    badge.className = 'col-span-full text-center py-2';

    if (isRealData) {
        badge.innerHTML = safeHTML`
            <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-green-900/30 text-green-400 border border-green-600/50">
                <i class="fas fa-check-circle mr-2"></i>
                Données réelles Eurostat
            </span>
        `;
    } else {
        badge.innerHTML = safeHTML`
            <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-yellow-900/30 text-yellow-400 border border-yellow-600/50">
                <i class="fas fa-exclamation-triangle mr-2"></i>
                Données de démonstration
            </span>
        `;
    }

    container.appendChild(badge);
}

// Transformer les données Eurostat brutes en format d'affichage
function transformEurostatData(indicators) {
    const iconMap = {
        'gdp': { icon: 'fas fa-chart-line', color: '#3b82f6' },
        'unemployment': { icon: 'fas fa-users', color: '#10b981' },
        'hicp': { icon: 'fas fa-percentage', color: '#f59e0b' },
        'trade_balance': { icon: 'fas fa-balance-scale', color: '#ef4444' },
        'gini': { icon: 'fas fa-chart-pie', color: '#8b5cf6' }
    };

    const cards = [];

    for (const [key, indicator] of Object.entries(indicators)) {
        console.log(`🔍 Traitement indicateur ${key}:`, indicator);

        // Accepter différents formats: {success, current_value} OU {value} direct
        const hasValidData = (indicator.success && indicator.current_value !== undefined && indicator.current_value !== null)
            || (indicator.value !== undefined && indicator.value !== null);

        if (hasValidData) {
            const iconConfig = iconMap[key] || { icon: 'fas fa-chart-bar', color: '#64748b' };

            // Formater la valeur avec l'unité (supporter current_value OU value)
            let displayValue;
            const value = indicator.current_value !== undefined ? indicator.current_value : indicator.value;
            const unit = indicator.unit || '';

            // Formatage spécifique selon l'indicateur
            if (key === 'gdp') {
                // PIB en milliards
                displayValue = `${value.toFixed(1)}`;
            } else if (key === 'unemployment' || key === 'hicp') {
                // Pourcentages
                displayValue = `${value.toFixed(1)}%`;
            } else if (key === 'trade_balance') {
                // Balance en milliards
                const billions = value / 1000;
                displayValue = `${billions.toFixed(1)}B`;
            } else if (key === 'gini') {
                // GINI - nombre entre 0 et 100
                displayValue = `${value.toFixed(1)}`;
            } else {
                displayValue = `${value}`;
            }

            cards.push({
                name: indicator.indicator_name || indicator.name || key,
                value: displayValue,
                unit: unit,
                changePercent: indicator.change_percent || 0,
                icon: iconConfig.icon,
                color: iconConfig.color,
                source: indicator.source || 'Eurostat',
                period: indicator.period || '',
                note: indicator.note || null
            });

            console.log(`✅ Carte créée: ${cards[cards.length - 1].name} = ${displayValue}`);
        } else {
            console.warn(`⚠️ Indicateur ${key} ignoré:`, indicator);
        }
    }

    return cards;
}

// Fonction helper pour rendre les cartes de manière uniforme
function renderIndicatorCards(container, indicators) {
    container.textContent = '';

    indicators.forEach(indicator => {
        const card = createSimpleIndicatorCard(indicator);
        container.appendChild(card);
    });
}

// Carte d'indicateur ULTRA-SIMPLE : Fond noir, texte blanc, widgets colorés
function createSimpleIndicatorCard(indicator) {
    const div = document.createElement('div');

    const change = parseFloat(indicator.changePercent || indicator.change_percent || 0);
    const value = indicator.value || indicator.current || '--';
    const unit = indicator.unit || '';
    const name = indicator.name || indicator.label || 'Indicateur';
    const icon = indicator.icon || 'fas fa-chart-line';

    // Couleur du widget selon la variation
    let widgetColor;
    if (change > 0) {
        widgetColor = '#10b981'; // Vert
    } else if (change < 0) {
        widgetColor = '#ef4444'; // Rouge
    } else {
        widgetColor = '#3b82f6'; // Bleu
    }

    const arrow = change > 0 ? '▲' : (change < 0 ? '▼' : '•');

    // STYLE ULTRA-SIMPLE : Fond noir, bordure colorée, texte blanc
    div.className = 'indicator-card'; // Utiliser la classe CSS corrigée
    div.innerHTML = safeHTML`
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">
            <span style="color: #ffffff; font-size: 14px; font-weight: 500;">${name}</span>
            <i class="${icon}" style="color: ${widgetColor}; font-size: 20px;"></i>
        </div>
        <div style="color: #ffffff; font-size: 36px; font-weight: bold; margin-bottom: 12px;">
            ${value}
        </div>
        <div style="display: flex; justify-content: space-between; align-items: center;">
            <span style="color: ${widgetColor}; font-size: 14px; font-weight: 600;" class="indicator-change ${change > 0 ? 'up' : change < 0 ? 'down' : ''}">
                ${arrow} ${Math.abs(change).toFixed(1)}%
            </span>
            <span style="color: #888888; font-size: 12px;">${unit}</span>
        </div>
    `;

    return div;
}

// Graphique CAC 40 — donnees reelles uniquement
async function loadCac40ChartWithFallback() {
    const period = document.getElementById('periodSelectFrance')?.value || '6mo';
    const infoEl = document.getElementById('cac40Info');

    try {
        // Essayer d'abord avec l'API France
        const response = await fetch(`/indicators/france/api/chart?symbol=^FCHI&period=${period}`);

        if (response.ok) {
            const data = await response.json();
            if (data.success && data.dates && data.prices) {
                updateCac40Display(data);
                renderChart('chartFrance', data.dates, data.prices, 'CAC 40', 'france');
                console.log('[CAC40] Graphique charge (API France)');
                return;
            }
        }

        // Si l'API France echoue, essayer l'API generale
        const response2 = await fetch(`/api/indicators/chart?symbol=^FCHI&period=${period}`);

        if (response2.ok) {
            const data = await response2.json();
            if (data.success && data.dates && data.prices) {
                updateCac40Display(data);
                renderChart('chartFrance', data.dates, data.prices, 'CAC 40', 'france');
                console.log('[CAC40] Graphique charge (API generale)');
                return;
            }
        }

        throw new Error('APIs non disponibles');

    } catch (error) {
        console.warn('[CAC40] Donnees non disponibles');
        if (infoEl) {
            infoEl.innerHTML = '<span class="text-gray-500">CAC 40 : donnees non disponibles</span>';
        }
    }
}

function updateCac40Display(data) {
    const infoEl = document.getElementById('cac40Info');
    if (!infoEl) return;

    const change = data.change || 0;
    const current = data.current || 0;
    const arrow = change >= 0 ? '▲' : '▼';
    const colorClass = change >= 0 ? 'text-green-400' : 'text-red-400';

    infoEl.innerHTML = safeHTML`
        <span class="font-semibold text-white">${data.name || 'CAC 40'}</span>
        <span class="mx-2 text-slate-500">•</span>
        <span class="text-lg font-bold ${colorClass}">
            ${current.toFixed(2)}
        </span>
        <span class="ml-2 ${colorClass}">
            ${arrow} ${Math.abs(change).toFixed(2)}%
        </span>
    `;
}

// generateDateRange et generateMockPrices SUPPRIMES (Phase 4 verite donnees)

function refreshFranceData() {
    console.log('🔄 Rafraîchissement France...');
    loadFranceData();
}

// Event listeners pour les contrôles du graphique France
document.addEventListener('DOMContentLoaded', () => {
    const periodSelect = document.getElementById('periodSelectFrance');
    if (periodSelect) {
        periodSelect.addEventListener('change', () => loadCac40ChartWithFallback());
    }

    // Boutons SMA France
    const sma20France = document.getElementById('toggleSMA20France');
    if (sma20France) {
        sma20France.addEventListener('click', () => toggleIndicator('france', 'SMA', 20, 'toggleSMA20France'));
    }

    const sma50France = document.getElementById('toggleSMA50France');
    if (sma50France) {
        sma50France.addEventListener('click', () => toggleIndicator('france', 'SMA', 50, 'toggleSMA50France'));
    }
});

// ============================================================================
// ONGLET INTERNATIONAL
// ============================================================================

async function loadInternationalData() {
    console.log('🌍 Chargement des données internationales...');

    try {
        await loadInternationalIndices();
        await loadEuropeanIndices();
        await loadInternationalChart();

    } catch (error) {
        console.error('❌ Erreur chargement International:', error);
    }
}

async function loadInternationalIndices() {
    try {
        const symbols = ['^GSPC', '^DJI', '^IXIC', '^N225', '^HSI'];
        const response = await fetch('/api/indicators/quotes', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbols })
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        const grid = document.getElementById('internationalIndices');
        grid.textContent = '';

        if (data.success && data.quotes) {
            data.quotes.forEach(quote => {
                const card = createIndexCard(quote);
                grid.appendChild(card);
            });
        } else {
            grid.innerHTML = safeHTML`<div class="col-span-full text-center py-4 text-slate-400">Aucune donnée disponible</div>`;
        }

        console.log('✅ Indices internationaux chargés');

    } catch (error) {
        console.error('❌ Erreur indices internationaux:', error);
        const grid = document.getElementById('internationalIndices');
        grid.innerHTML = safeHTML`<div class="col-span-full text-center py-4 text-red-400">Erreur: ${error.message}</div>`;
    }
}

async function loadEuropeanIndices() {
    try {
        const symbols = ['^FCHI', '^GDAXI', '^FTSE'];
        const response = await fetch('/api/indicators/quotes', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ symbols })
        });

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        const grid = document.getElementById('europeanIndices');
        grid.textContent = '';

        if (data.success && data.quotes) {
            data.quotes.forEach(quote => {
                const card = createIndexCard(quote);
                grid.appendChild(card);
            });
        } else {
            grid.innerHTML = safeHTML`<div class="col-span-full text-center py-4 text-slate-400">Aucune donnée disponible</div>`;
        }

        console.log('✅ Indices européens chargés');

    } catch (error) {
        console.error('❌ Erreur indices européens:', error);
        const grid = document.getElementById('europeanIndices');
        grid.innerHTML = safeHTML`<div class="col-span-full text-center py-4 text-red-400">Erreur: ${error.message}</div>`;
    }
}

async function loadInternationalChart() {
    const symbol = document.getElementById('indexSelector').value;
    const period = document.getElementById('periodSelectInternational').value;

    try {
        const response = await fetch(`/api/indicators/chart?symbol=${symbol}&period=${period}`);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        if (!data.success) {
            throw new Error(data.error || 'Erreur graphique');
        }

        // Mettre à jour les infos
        document.getElementById('indexInfo').innerHTML = safeHTML`
            <span class="font-semibold text-white">${data.name || symbol}</span>
            <span class="mx-2">•</span>
            <span class="text-lg font-bold ${data.change >= 0 ? 'text-green-400' : 'text-red-400'}">
                ${data.current?.toFixed(2) || '--'}
            </span>
            <span class="ml-2 ${data.change >= 0 ? 'text-green-400' : 'text-red-400'}">
                ${data.change >= 0 ? '▲' : '▼'} ${Math.abs(data.change || 0).toFixed(2)}%
            </span>
        `;

        // Créer/mettre à jour le graphique
        renderChart('chartInternational', data.dates, data.prices, data.name || symbol, 'international');

        console.log('✅ Graphique international chargé');

    } catch (error) {
        console.error('❌ Erreur graphique international:', error);
        document.getElementById('indexInfo').innerHTML = safeHTML`<span class="text-red-400">Erreur de chargement</span>`;
    }
}

function changeInternationalIndex() {
    loadInternationalChart();
}

function refreshInternationalData() {
    console.log('🔄 Rafraîchissement International...');
    loadInternationalData();
}

// Event listeners pour les contrôles du graphique International
document.addEventListener('DOMContentLoaded', () => {
    const periodSelect = document.getElementById('periodSelectInternational');
    if (periodSelect) {
        periodSelect.addEventListener('change', () => loadInternationalChart());
    }

    // Boutons indicateurs International
    const sma20Intl = document.getElementById('toggleSMA20International');
    if (sma20Intl) {
        sma20Intl.addEventListener('click', () => toggleIndicator('international', 'SMA', 20, 'toggleSMA20International'));
    }

    const emaIntl = document.getElementById('toggleEMAInternational');
    if (emaIntl) {
        emaIntl.addEventListener('click', () => toggleIndicator('international', 'EMA', 20, 'toggleEMAInternational'));
    }
});

// ============================================================================
// ONGLET BOURSE PERSONNALISÉE
// ============================================================================

async function loadStocksData() {
    console.log('📈 Chargement du suivi boursier personnalisé...');

    try {
        // Charger les indices boursiers mondiaux en premier
        await loadWorldIndices();
        await loadFixedIndicators();
        await loadUserSectors();
        await loadMainIndexChart();

    } catch (error) {
        console.error('❌ Erreur chargement bourse perso:', error);
    }
}

// Fonction pour rafraîchir les données stocks (appelée par le bouton Actualiser)
async function refreshStocksData() {
    console.log('🔄 Rafraîchissement des données boursières...');
    await loadStocksData();
}

// ============================================================================
// INDICES BOURSIERS MONDIAUX
// ============================================================================

async function loadWorldIndices() {
    console.log('🌍 Chargement des indices boursiers mondiaux...');

    try {
        // Charger les indices yFinance (USA, Europe, Japon, Australie)
        const yfinancePromise = fetch('/economic/api/markets/indices');

        // Charger les indices asiatiques AkShare
        const asianPromise = fetch('/economic/api/markets/asian');

        const [yfinanceRes, asianRes] = await Promise.all([yfinancePromise, asianPromise]);
        const yfinanceData = await yfinanceRes.json();
        const asianData = await asianRes.json();

        // Traiter les indices yFinance
        if (yfinanceData.success && yfinanceData.data) {
            updateYFinanceIndices(yfinanceData.data);
        }

        // Traiter les indices asiatiques AkShare
        if (asianData.success && asianData.data) {
            updateAsianIndices(asianData.data);
        }

        console.log('✅ Indices boursiers mondiaux chargés');

    } catch (error) {
        console.error('❌ Erreur chargement indices mondiaux:', error);
        // Afficher des valeurs de demo en cas d'erreur
        showDemoIndices();
    }
}

function updateYFinanceIndices(indices) {
    // Mapping symbole -> élément HTML
    const mapping = {
        '^GSPC': { value: 'sp500Value', change: 'sp500Change' },
        '^DJI': { value: 'dowValue', change: 'dowChange' },
        '^IXIC': { value: 'nasdaqValue', change: 'nasdaqChange' },
        '^RUT': { value: 'russellValue', change: 'russellChange' },
        '^FCHI': { value: 'cacValue', change: 'cacChange' },
        '^GDAXI': { value: 'daxValue', change: 'daxChange' },
        '^FTSE': { value: 'ftseValue', change: 'ftseChange' },
        '^STOXX50E': { value: 'stoxxValue', change: 'stoxxChange' },
        '^N225': { value: 'nikkeiValue', change: 'nikkeiChange' },
    };

    indices.forEach(index => {
        const symbol = index.symbol;
        const elements = mapping[symbol];

        if (elements) {
            updateIndexCard(elements.value, elements.change, index);
        }
    });
}

function updateAsianIndices(indices) {
    // Mapping symbole → élément HTML
    // Inclut les symboles yFinance utilisés en mode fallback (quand AkShare est indisponible)
    const mapping = {
        // Mode normal (AkShare disponible)
        'sh000001': { value: 'shanghaiValue',      change: 'shanghaiChange' },
        'sh000300': { value: 'csi300Value',        change: 'csi300Change' },
        'sh000500': { value: 'csi500Value',        change: 'csi500Change' },
        'sz399001': { value: 'shenzhenValue',      change: 'shenzhenChange' },
        'sz399006': { value: 'chinextValue',       change: 'chinextChange' },
        'sh000907': { value: 'csiNewEnergyValue',  change: 'csiNewEnergyChange' },
        'hsi':      { value: 'hangsengValue',      change: 'hangsengChange' },
        'hktech':   { value: 'hkTechValue',        change: 'hkTechChange' },
        // Mode fallback (yFinance — symboles différents, même cibles DOM)
        '000001.SS': { value: 'shanghaiValue',     change: 'shanghaiChange' },
        '399001.SZ': { value: 'shenzhenValue',     change: 'shenzhenChange' },
        '^HSI':      { value: 'hangsengValue',     change: 'hangsengChange' },
    };

    indices.forEach(index => {
        const symbol = index.symbol;
        const elements = mapping[symbol];

        if (elements) {
            updateIndexCard(elements.value, elements.change, index);
        }
    });
}

function updateIndexCard(valueId, changeId, data) {
    const valueEl = document.getElementById(valueId);
    const changeEl = document.getElementById(changeId);

    if (valueEl && data.value !== undefined) {
        // Formater le prix selon la valeur
        let formattedValue;
        if (data.value >= 10000) {
            formattedValue = data.value.toLocaleString('fr-FR', { maximumFractionDigits: 0 });
        } else if (data.value >= 100) {
            formattedValue = data.value.toLocaleString('fr-FR', { maximumFractionDigits: 2 });
        } else {
            formattedValue = data.value.toLocaleString('fr-FR', { maximumFractionDigits: 2 });
        }
        valueEl.textContent = formattedValue;
    }

    if (changeEl && data.change_percent !== undefined) {
        const changePercent = data.change_percent;
        const arrow = changePercent >= 0 ? '▲' : '▼';
        const colorClass = changePercent >= 0 ? 'text-green-400' : 'text-red-400';
        changeEl.innerHTML = safeHTML`<span class="${colorClass}">${arrow} ${Math.abs(changePercent).toFixed(2)}%</span>`;
    }
}

function showDemoIndices() {
    // Phase 4 verite donnees : plus de faux indices
    const indices = ['sp500','dow','nasdaq','russell','cac','dax','ftse','stoxx','shanghai','csi300','hangseng','nikkei','asx'];
    indices.forEach(key => {
        const valEl = document.getElementById(`${key}Value`);
        const changeEl = document.getElementById(`${key}Change`);
        if (valEl) valEl.textContent = 'N/A';
        if (changeEl) changeEl.innerHTML = '<span class="text-gray-500">--</span>';
    });
}

// Fonction pour afficher le graphique d'un indice au clic
function showIndexChart(symbol, name) {
    console.log(`📊 Affichage graphique pour ${name} (${symbol})`);

    // Mettre à jour le sélecteur si c'est un symbole yFinance
    const selector = document.getElementById('mainIndexSelector');
    if (selector) {
        // Vérifier si le symbole est dans les options
        for (let option of selector.options) {
            if (option.value === symbol) {
                selector.value = symbol;
                break;
            }
        }
    }

    // Charger le graphique
    loadMainIndexChart(symbol);

    // Scroller vers le graphique
    const chartEl = document.getElementById('chartMainIndex');
    if (chartEl) {
        chartEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
}

async function loadFixedIndicators() {
    try {
        const response = await fetch('/api/stocks/fixed-indicators');
        const data = await response.json();

        if (data.success) {
            updateFixedIndicator('vix', data.vix);
            updateFixedIndicator('gold', data.gold);
            updateFixedIndicator('oil', data.oil);
            updateFixedIndicator('uranium', data.uranium);
            updateFixedIndicator('platinum', data.platinum);
            updateFixedIndicator('silver', data.silver);
            updateFixedIndicator('nickel', data.nickel);
            updateFixedIndicator('copper', data.copper);
        }

        console.log('✅ Indicateurs fixes chargés');

    } catch (error) {
        console.error('❌ Erreur indicateurs fixes:', error);
    }
}

function updateFixedIndicator(type, data) {
    if (!data) return;

    const valueEl = document.getElementById(`${type}Value`);
    const changeEl = document.getElementById(`${type}Change`);

    if (valueEl) {
        valueEl.textContent = `$${data.price.toFixed(2)}`;
    }

    if (changeEl) {
        const changePercent = data.changePercent || 0;
        const arrow = changePercent >= 0 ? '▲' : '▼';
        const colorClass = changePercent >= 0 ? 'text-green-400' : 'text-red-400';

        changeEl.innerHTML = safeHTML`<span class="${colorClass}">${arrow} ${Math.abs(changePercent).toFixed(2)}%</span>`;
    }
}

async function loadUserSectors() {
    try {
        const response = await fetch('/api/stocks/portfolios/sectors');
        const data = await response.json();

        if (data.success) {
            userSectors = data.sectors || [];
            renderSectors();

            // Mettre à jour le bouton
            const addBtn = document.getElementById('addSectorBtn');
            if (userSectors.length >= 4) {
                addBtn.disabled = true;
                addBtn.classList.add('opacity-50', 'cursor-not-allowed');
                addBtn.innerHTML = safeHTML`<i class="fas fa-lock mr-2"></i>Maximum atteint (4/4)`;
            } else {
                addBtn.disabled = false;
                addBtn.classList.remove('opacity-50', 'cursor-not-allowed');
                addBtn.innerHTML = safeHTML`<i class="fas fa-plus mr-2"></i>Ajouter un secteur (${userSectors.length}/4)`;
            }
        }

        console.log('✅ Secteurs utilisateur chargés');

    } catch (error) {
        console.error('❌ Erreur secteurs:', error);
    }
}

function renderSectors() {
    const container = document.getElementById('sectorsContainer');

    if (userSectors.length === 0) {
        container.innerHTML = safeHTML`
            <div class="text-center py-12 text-slate-400">
                <i class="fas fa-folder-open text-4xl mb-4"></i>
                <p>Aucun secteur configuré</p>
                <p class="text-sm mt-2">Cliquez sur "Ajouter un secteur" pour commencer</p>
            </div>
        `;
        return;
    }

    container.textContent = '';

    userSectors.forEach(sector => {
        const sectorCard = createSectorCard(sector);
        container.appendChild(sectorCard);
    });

    // Charger les prix des valeurs
    loadSectorsPrices();
}

function createSectorCard(sector) {
    const div = document.createElement('div');
    div.className = 'bg-slate-800/50 backdrop-blur-sm rounded-xl border border-slate-700 p-6';
    div.innerHTML = safeHTML`
        <div class="flex items-center justify-between mb-4">
            <h4 class="text-lg font-bold text-white">
                <i class="fas fa-folder mr-2 text-blue-400"></i>
                ${sector.sector_name}
            </h4>
            <div class="flex gap-2">
                <button onclick="editSector(${sector.id})" class="text-yellow-400 hover:text-yellow-300 transition">
                    <i class="fas fa-edit"></i>
                </button>
                <button onclick="deleteSector(${sector.id})" class="text-red-400 hover:text-red-300 transition">
                    <i class="fas fa-trash"></i>
                </button>
            </div>
        </div>
        <div id="sector-stocks-${sector.id}" class="space-y-2">
            <!-- Valeurs chargées dynamiquement -->
            <div class="text-center py-4 text-slate-400">
                <i class="fas fa-spinner fa-spin"></i> Chargement...
            </div>
        </div>
    `;
    return div;
}

async function loadSectorsPrices() {
    for (const sector of userSectors) {
        try {
            const symbols = JSON.parse(sector.stock_symbols || '[]');
            if (symbols.length === 0) continue;

            const response = await fetch('/api/stocks/quotes/multiple', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ symbols })
            });

            const data = await response.json();

            if (data.success) {
                renderSectorStocks(sector.id, data.quotes);
            }

        } catch (error) {
            console.error(`❌ Erreur prix secteur ${sector.id}:`, error);
        }
    }
}

function renderSectorStocks(sectorId, quotes) {
    const container = document.getElementById(`sector-stocks-${sectorId}`);
    if (!container) return;

    container.textContent = '';

    quotes.forEach(quote => {
        const row = document.createElement('div');
        row.className = 'flex items-center justify-between p-3 bg-slate-700/30 rounded-lg hover:bg-slate-700/50 transition';

        const change = quote.changePercent || 0;
        const arrow = change >= 0 ? '▲' : '▼';
        const colorClass = change >= 0 ? 'text-green-400' : 'text-red-400';

        row.innerHTML = safeHTML`
            <div class="flex-1">
                <span class="font-semibold text-white">${quote.symbol}</span>
                <span class="text-sm text-slate-400 ml-2">${quote.name || ''}</span>
            </div>
            <div class="flex items-center gap-4">
                <span class="text-white font-bold">$${quote.price.toFixed(2)}</span>
                <span class="${colorClass} text-sm font-semibold min-w-[80px] text-right">
                    ${arrow} ${Math.abs(change).toFixed(2)}%
                </span>
                <button onclick="openAlertModal('${quote.symbol}')" class="text-yellow-400 hover:text-yellow-300 transition">
                    <i class="fas fa-bell"></i>
                </button>
            </div>
        `;

        container.appendChild(row);
    });
}

async function loadMainIndexChart() {
    const symbol = document.getElementById('mainIndexSelector').value;

    try {
        const response = await fetch(`/api/indicators/chart?symbol=${symbol}&period=1mo`);

        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();

        if (data.success && data.dates && data.prices) {
            renderChart('chartMainIndex', data.dates, data.prices, data.name || symbol, 'mainIndex');
            console.log('✅ Graphique indice principal chargé');
        } else {
            throw new Error(data.error || 'Données invalides');
        }

    } catch (error) {
        console.error('❌ Erreur graphique indice principal:', error);
        const container = document.getElementById('chartMainIndex');
        if (container) {
            container.innerHTML = safeHTML`
                <div class="flex items-center justify-center h-full text-red-400">
                    <div class="text-center">
                        <i class="fas fa-exclamation-triangle text-4xl mb-3"></i>
                        <p>Erreur: ${error.message}</p>
                    </div>
                </div>
            `;
        }
    }
}

function changeMainIndex() {
    loadMainIndexChart();
}

// ============================================================================
// GESTION DES SECTEURS (MODAL)
// ============================================================================

function openSectorModal(sectorId = null) {
    const modal = document.getElementById('sectorModal');
    modal.classList.remove('hidden');
    modal.classList.add('flex');

    if (sectorId) {
        // Mode édition
        const sector = userSectors.find(s => s.id === sectorId);
        if (sector) {
            document.getElementById('modalTitle').textContent = 'Modifier le Secteur';
            document.getElementById('sectorId').value = sector.id;
            document.getElementById('sectorName').value = sector.sector_name;

            const symbols = JSON.parse(sector.stock_symbols || '[]');
            generateStockInputs(symbols);
        }
    } else {
        // Mode création
        document.getElementById('modalTitle').textContent = 'Nouveau Secteur';
        document.getElementById('sectorId').value = '';
        document.getElementById('sectorName').value = '';
        generateStockInputs([]);
    }
}

function closeSectorModal() {
    const modal = document.getElementById('sectorModal');
    modal.classList.add('hidden');
    modal.classList.remove('flex');
    document.getElementById('sectorForm').reset();
}

function generateStockInputs(existingSymbols = []) {
    const container = document.getElementById('stockInputs');
    container.textContent = '';

    for (let i = 0; i < 5; i++) {
        const value = existingSymbols[i] || '';
        const input = document.createElement('div');
        input.className = 'flex gap-2';
        input.innerHTML = safeHTML`
            <input type="text"
                   name="stock${i}"
                   value="${value}"
                   placeholder="Symbole (ex: AAPL)"
                   maxlength="10"
                   class="flex-1 bg-slate-700 border border-slate-600 rounded-lg px-4 py-2 text-white placeholder-slate-400 uppercase focus:outline-none focus:ring-2 focus:ring-blue-500">
            <button type="button" onclick="searchStock(${i})" class="bg-blue-600 hover:bg-blue-700 text-white px-4 rounded-lg transition">
                <i class="fas fa-search"></i>
            </button>
        `;
        container.appendChild(input);
    }
}

async function searchStock(index) {
    const input = document.querySelector(`input[name="stock${index}"]`);
    const query = input.value.trim();

    if (!query) return;

    // Simuler une recherche (à implémenter avec vraie API)
    console.log(`🔍 Recherche: ${query}`);

    // Pour l'instant, juste transformer en majuscules
    input.value = query.toUpperCase();
}

async function saveSector(event) {
    event.preventDefault();

    const sectorId = document.getElementById('sectorId').value;
    const sectorName = document.getElementById('sectorName').value;

    // Récupérer les symboles non vides
    const symbols = [];
    for (let i = 0; i < 5; i++) {
        const input = document.querySelector(`input[name="stock${i}"]`);
        if (input && input.value.trim()) {
            symbols.push(input.value.trim().toUpperCase());
        }
    }

    if (symbols.length === 0) {
        alert('⚠️ Veuillez ajouter au moins une valeur boursière');
        return;
    }

    try {
        const url = sectorId
            ? `/api/stocks/portfolios/sectors/${sectorId}`
            : '/api/stocks/portfolios/sectors';

        const method = sectorId ? 'PUT' : 'POST';

        const response = await fetch(url, {
            method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                sector_name: sectorName,
                stock_symbols: JSON.stringify(symbols)
            })
        });

        const data = await response.json();

        if (data.success) {
            closeSectorModal();
            await loadUserSectors();
            console.log('✅ Secteur enregistré');
        } else {
            alert(`❌ Erreur: ${data.error}`);
        }

    } catch (error) {
        console.error('❌ Erreur sauvegarde secteur:', error);
        alert('❌ Erreur lors de l\'enregistrement');
    }
}

async function editSector(sectorId) {
    openSectorModal(sectorId);
}

async function deleteSector(sectorId) {
    if (!confirm('⚠️ Supprimer ce secteur et toutes ses valeurs ?')) {
        return;
    }

    try {
        const response = await fetch(`/api/stocks/portfolios/sectors/${sectorId}`, {
            method: 'DELETE'
        });

        const data = await response.json();

        if (data.success) {
            await loadUserSectors();
            console.log('✅ Secteur supprimé');
        } else {
            alert(`❌ Erreur: ${data.error}`);
        }

    } catch (error) {
        console.error('❌ Erreur suppression secteur:', error);
        alert('❌ Erreur lors de la suppression');
    }
}

// ============================================================================
// GESTION DES ALERTES
// ============================================================================

function openAlertModal(symbol) {
    // TODO: Implémenter modal d'alerte avec intégration au système existant
    console.log(`🔔 Configuration alerte pour ${symbol}`);
    alert(`Configuration d'alerte pour ${symbol}\n(À implémenter avec le système d'alertes existant)`);
}

async function loadSettings() {
    console.log('⚙️ Chargement des paramètres...');
    // TODO: Charger les alertes actives
    await loadActiveAlerts();
}

async function loadActiveAlerts() {
    try {
        const response = await fetch('/api/stocks/alerts');
        const data = await response.json();

        const container = document.getElementById('activeAlertsList');

        if (data.success && data.alerts && data.alerts.length > 0) {
            container.textContent = '';
            data.alerts.forEach(alert => {
                const alertCard = createAlertCard(alert);
                container.appendChild(alertCard);
            });
        } else {
            container.innerHTML = safeHTML`
                <div class="text-center py-8 text-slate-400">
                    <i class="fas fa-bell-slash text-3xl mb-3"></i>
                    <p>Aucune alerte configurée</p>
                </div>
            `;
        }

    } catch (error) {
        console.error('❌ Erreur chargement alertes:', error);
    }
}

function createAlertCard(alert) {
    const div = document.createElement('div');
    div.className = 'flex items-center justify-between p-4 bg-slate-700/30 rounded-lg';
    div.innerHTML = safeHTML`
        <div class="flex-1">
            <span class="font-semibold text-white">${alert.stock_symbol}</span>
            <span class="text-sm text-slate-400 ml-3">${alert.condition}</span>
        </div>
        <div class="flex items-center gap-3">
            <span class="text-xs px-2 py-1 rounded ${alert.active ? 'bg-green-500/20 text-green-400' : 'bg-gray-500/20 text-gray-400'}">
                ${alert.active ? 'Actif' : 'Inactif'}
            </span>
            <button onclick="deleteAlert(${alert.id})" class="text-red-400 hover:text-red-300">
                <i class="fas fa-trash"></i>
            </button>
        </div>
    `;
    return div;
}

async function deleteAlert(alertId) {
    if (!confirm('Supprimer cette alerte ?')) return;

    try {
        const response = await fetch(`/api/stocks/alerts/${alertId}`, {
            method: 'DELETE'
        });

        const data = await response.json();

        if (data.success) {
            await loadActiveAlerts();
            console.log('✅ Alerte supprimée');
        }

    } catch (error) {
        console.error('❌ Erreur suppression alerte:', error);
    }
}

// ============================================================================
// UTILITAIRES - CRÉATION DE CARTES
// ============================================================================

function createIndicatorCard(indicator) {
    const div = document.createElement('div');
    div.className = 'indicator-card'; // Utiliser la classe CSS corrigée

    const change = indicator.change_percent || indicator.changePercent || 0;
    const value = indicator.value || indicator.current || '--';
    const arrow = change >= 0 ? '▲' : '▼';
    const colorClass = change >= 0 ? 'text-green-400' : 'text-red-400';

    div.innerHTML = safeHTML`
        <div class="flex items-center justify-between mb-3">
            <span class="text-sm text-slate-400">${indicator.name || indicator.label}</span>
            <i class="${indicator.icon || 'fas fa-chart-line'} text-blue-400"></i>
        </div>
        <div class="text-2xl font-bold text-white mb-2">${value}</div>
        <div class="flex items-center justify-between">
            <span class="${colorClass} text-sm font-semibold indicator-change ${change > 0 ? 'up' : change < 0 ? 'down' : ''}">
                ${arrow} ${Math.abs(change).toFixed(2)}%
            </span>
            <span class="text-xs text-slate-500">${indicator.source || ''}</span>
        </div>
    `;

    return div;
}

function createIndexCard(quote) {
    const div = document.createElement('div');
    div.className = 'bg-slate-700/30 rounded-lg p-4 hover:bg-slate-700/50 transition cursor-pointer';

    const change = quote.changePercent || 0;
    const arrow = change >= 0 ? '▲' : '▼';
    const colorClass = change >= 0 ? 'text-green-400' : 'text-red-400';

    div.innerHTML = safeHTML`
        <div class="text-sm text-slate-400 mb-1">${quote.name || quote.symbol}</div>
        <div class="text-xl font-bold text-white mb-1">${quote.price?.toFixed(2) || '--'}</div>
        <div class="${colorClass} text-sm font-semibold indicator-change ${change > 0 ? 'up' : change < 0 ? 'down' : ''}">
            ${arrow} ${Math.abs(change).toFixed(2)}%
        </div>
    `;

    return div;
}

// ============================================================================
// UTILITAIRES - GRAPHIQUES (LIGHTWEIGHT CHARTS)
// ============================================================================

/**
 * Crée ou met à jour un graphique Lightweight Charts professionnel
 * @param {string} containerId - ID du conteneur div
 * @param {Array} labels - Dates (format ISO ou timestamp)
 * @param {Array} data - Prix de clôture
 * @param {string} label - Nom du graphique
 * @param {string} chartKey - Clé pour stocker l'instance
 * @param {Object} options - Options additionnelles (candlestick, volume, etc.)
 */
function renderChart(containerId, labels, data, label, chartKey, options = {}) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`Conteneur ${containerId} introuvable`);
        return;
    }

    // Détruire le graphique existant
    if (charts[chartKey]) {
        charts[chartKey].remove();
        charts[chartKey] = null;
    }

    // Vider le conteneur
    container.textContent = '';

    // Créer le graphique Lightweight Charts
    const chart = LightweightCharts.createChart(container, {
        width: container.clientWidth,
        height: container.clientHeight,
        layout: {
            background: { color: 'transparent' },
            textColor: '#94a3b8',
        },
        grid: {
            vertLines: { color: 'rgba(148, 163, 184, 0.1)' },
            horzLines: { color: 'rgba(148, 163, 184, 0.1)' },
        },
        crosshair: {
            mode: LightweightCharts.CrosshairMode.Normal,
            vertLine: {
                color: '#3b82f6',
                width: 1,
                style: LightweightCharts.LineStyle.Dashed,
                labelBackgroundColor: '#3b82f6',
            },
            horzLine: {
                color: '#3b82f6',
                width: 1,
                style: LightweightCharts.LineStyle.Dashed,
                labelBackgroundColor: '#3b82f6',
            },
        },
        rightPriceScale: {
            borderColor: 'rgba(148, 163, 184, 0.3)',
            scaleMargins: {
                top: 0.1,
                bottom: 0.1,
            },
        },
        timeScale: {
            borderColor: 'rgba(148, 163, 184, 0.3)',
            timeVisible: true,
            secondsVisible: false,
            fixLeftEdge: true,
            fixRightEdge: true,
        },
        handleScroll: {
            mouseWheel: true,
            pressedMouseMove: true,
            horzTouchDrag: true,
            vertTouchDrag: true,
        },
        handleScale: {
            axisPressedMouseMove: true,
            mouseWheel: true,
            pinch: true,
        },
    });

    // Convertir les données en format Lightweight Charts
    const formattedData = labels.map((date, index) => ({
        time: convertToTimestamp(date),
        value: data[index]
    })).filter(item => item.time && item.value !== null && item.value !== undefined);

    // Stocker les données pour les indicateurs
    chartData[chartKey] = formattedData;

    // Créer la série de données (Area Chart par défaut)
    const areaSeries = chart.addAreaSeries({
        topColor: 'rgba(59, 130, 246, 0.4)',
        bottomColor: 'rgba(59, 130, 246, 0.0)',
        lineColor: 'rgba(59, 130, 246, 1)',
        lineWidth: 2,
        crosshairMarkerVisible: true,
        crosshairMarkerRadius: 4,
        crosshairMarkerBorderColor: '#3b82f6',
        crosshairMarkerBackgroundColor: '#ffffff',
        lastValueVisible: true,
        priceLineVisible: true,
    });

    // Définir les données
    areaSeries.setData(formattedData);

    // Ajuster automatiquement la vue
    chart.timeScale().fitContent();

    // Stocker l'instance et la série principale
    charts[chartKey] = chart;
    if (chartSeries[chartKey]) {
        chartSeries[chartKey].main = areaSeries;
    }

    // Gérer le redimensionnement
    const resizeObserver = new ResizeObserver(entries => {
        if (charts[chartKey]) {
            const { width, height } = entries[0].contentRect;
            charts[chartKey].applyOptions({ width, height });
        }
    });
    resizeObserver.observe(container);

    console.log(`✅ Graphique Lightweight Charts créé: ${label}`);
}

/**
 * Convertit une date en timestamp pour Lightweight Charts
 * @param {string|number} date - Date au format ISO ou timestamp
 * @returns {number} Timestamp Unix
 */
function convertToTimestamp(date) {
    if (typeof date === 'number') {
        return date;
    }

    if (typeof date === 'string') {
        const parsed = new Date(date);
        if (!isNaN(parsed.getTime())) {
            return Math.floor(parsed.getTime() / 1000);
        }
    }

    return null;
}

// ============================================================================
// GRAPHIQUES PROFESSIONNELS AVANCÉS
// ============================================================================

/**
 * Crée un graphique Candlestick professionnel (bougies japonaises)
 * @param {string} containerId - ID du conteneur
 * @param {Array} ohlcData - Données OHLC [{time, open, high, low, close}]
 * @param {string} label - Nom du graphique
 * @param {string} chartKey - Clé de stockage
 */
function renderCandlestickChart(containerId, ohlcData, label, chartKey) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`Conteneur ${containerId} introuvable`);
        return;
    }

    // Détruire le graphique existant
    if (charts[chartKey]) {
        charts[chartKey].remove();
        charts[chartKey] = null;
    }

    container.textContent = '';

    // Créer le graphique
    const chart = LightweightCharts.createChart(container, {
        width: container.clientWidth,
        height: container.clientHeight,
        layout: {
            background: { color: 'transparent' },
            textColor: '#94a3b8',
        },
        grid: {
            vertLines: { color: 'rgba(148, 163, 184, 0.1)' },
            horzLines: { color: 'rgba(148, 163, 184, 0.1)' },
        },
        crosshair: {
            mode: LightweightCharts.CrosshairMode.Normal,
        },
        rightPriceScale: {
            borderColor: 'rgba(148, 163, 184, 0.3)',
        },
        timeScale: {
            borderColor: 'rgba(148, 163, 184, 0.3)',
            timeVisible: true,
        },
    });

    // Ajouter la série candlestick
    const candlestickSeries = chart.addCandlestickSeries({
        upColor: '#10b981',
        downColor: '#ef4444',
        borderUpColor: '#10b981',
        borderDownColor: '#ef4444',
        wickUpColor: '#10b981',
        wickDownColor: '#ef4444',
    });

    candlestickSeries.setData(ohlcData);
    chart.timeScale().fitContent();

    charts[chartKey] = chart;

    // Gérer le redimensionnement
    const resizeObserver = new ResizeObserver(entries => {
        if (charts[chartKey]) {
            const { width, height } = entries[0].contentRect;
            charts[chartKey].applyOptions({ width, height });
        }
    });
    resizeObserver.observe(container);

    console.log(`✅ Graphique Candlestick créé: ${label}`);
    return { chart, series: candlestickSeries };
}

/**
 * Ajoute un histogramme de volumes à un graphique existant
 * @param {Object} chart - Instance du graphique Lightweight Charts
 * @param {Array} volumeData - Données de volume [{time, value, color}]
 */
function addVolumeToChart(chart, volumeData) {
    const volumeSeries = chart.addHistogramSeries({
        color: '#3b82f6',
        priceFormat: {
            type: 'volume',
        },
        priceScaleId: '',
        scaleMargins: {
            top: 0.8,
            bottom: 0,
        },
    });

    volumeSeries.setData(volumeData);
    console.log('✅ Volume ajouté au graphique');
    return volumeSeries;
}

/**
 * Ajoute un indicateur technique (SMA, EMA) au graphique
 * @param {Object} chart - Instance du graphique
 * @param {Array} indicatorData - Données de l'indicateur [{time, value}]
 * @param {Object} options - Options {color, lineWidth, title}
 */
function addIndicatorToChart(chart, indicatorData, options = {}) {
    const lineSeries = chart.addLineSeries({
        color: options.color || '#f59e0b',
        lineWidth: options.lineWidth || 2,
        title: options.title || 'Indicator',
        lastValueVisible: true,
        priceLineVisible: false,
    });

    lineSeries.setData(indicatorData);
    console.log(`✅ Indicateur ajouté: ${options.title}`);
    return lineSeries;
}

/**
 * Calcule la moyenne mobile simple (SMA)
 * @param {Array} data - Données [{time, value}]
 * @param {number} period - Période de la moyenne
 * @returns {Array} SMA data
 */
function calculateSMA(data, period) {
    const sma = [];
    for (let i = period - 1; i < data.length; i++) {
        let sum = 0;
        for (let j = 0; j < period; j++) {
            sum += data[i - j].value;
        }
        sma.push({
            time: data[i].time,
            value: sum / period
        });
    }
    return sma;
}

/**
 * Calcule la moyenne mobile exponentielle (EMA)
 * @param {Array} data - Données [{time, value}]
 * @param {number} period - Période de la moyenne
 * @returns {Array} EMA data
 */
function calculateEMA(data, period) {
    const ema = [];
    const multiplier = 2 / (period + 1);

    // Première valeur = SMA
    let sum = 0;
    for (let i = 0; i < period; i++) {
        sum += data[i].value;
    }
    let emaValue = sum / period;
    ema.push({ time: data[period - 1].time, value: emaValue });

    // Calcul EMA pour le reste
    for (let i = period; i < data.length; i++) {
        emaValue = (data[i].value - emaValue) * multiplier + emaValue;
        ema.push({ time: data[i].time, value: emaValue });
    }

    return ema;
}

// ============================================================================
// CONTRÔLES AVANCÉS DES GRAPHIQUES
// ============================================================================

/**
 * Bascule le plein écran pour un graphique
 */
function toggleFullscreen(containerId) {
    const container = document.getElementById(containerId);
    if (!container) return;

    if (!document.fullscreenElement) {
        container.requestFullscreen().catch(err => {
            console.error('Erreur plein écran:', err);
        });
    } else {
        document.exitFullscreen();
    }
}

/**
 * Bascule l'affichage d'un indicateur SMA
 */
function toggleIndicator(chartKey, indicatorType, period, buttonId) {
    const button = document.getElementById(buttonId);
    if (!button) return;

    const data = chartData[chartKey];
    const chart = charts[chartKey];

    if (!data || !chart) {
        console.warn('Données ou graphique non disponible pour', chartKey);
        return;
    }

    // Vérifier si l'indicateur est déjà affiché
    const seriesKey = indicatorType.toLowerCase() + period;

    if (chartSeries[chartKey][seriesKey]) {
        // Retirer l'indicateur
        chart.removeSeries(chartSeries[chartKey][seriesKey]);
        chartSeries[chartKey][seriesKey] = null;
        button.classList.remove('bg-blue-600', 'border-blue-500');
        button.classList.add('bg-slate-700', 'border-slate-600');
        console.log(`❌ ${indicatorType}${period} retiré`);
    } else {
        // Ajouter l'indicateur
        let indicatorData;
        const color = indicatorType === 'SMA' ? '#f59e0b' : '#8b5cf6';

        if (indicatorType === 'SMA') {
            indicatorData = calculateSMA(data, period);
        } else if (indicatorType === 'EMA') {
            indicatorData = calculateEMA(data, period);
        }

        if (indicatorData && indicatorData.length > 0) {
            const series = addIndicatorToChart(chart, indicatorData, {
                color: color,
                lineWidth: 2,
                title: `${indicatorType}${period}`
            });

            chartSeries[chartKey][seriesKey] = series;
            button.classList.remove('bg-slate-700', 'border-slate-600');
            button.classList.add('bg-blue-600', 'border-blue-500');
            console.log(`✅ ${indicatorType}${period} ajouté`);
        }
    }
}

// economic_dashboard_unified.js - AJOUTER CES FONCTIONS

/**
 * Force la visibilité des indicateurs en cas de problème d'affichage
 */
function forceIndicatorsVisibility() {
    console.log("🔧 Forçage de la visibilité des indicateurs...");

    // 1. Forcer la visibilité de toutes les cartes
    document.querySelectorAll('.indicator-card').forEach(card => {
        card.style.visibility = 'visible';
        card.style.opacity = '1';
        card.style.color = '#ffffff';

        // Forcer la visibilité des enfants
        Array.from(card.children).forEach(child => {
            child.style.visibility = 'visible';
            child.style.opacity = '1';
            child.style.color = '#ffffff';
        });
    });

    // 2. Forcer la visibilité des valeurs numériques
    document.querySelectorAll('.value, .change, .label').forEach(element => {
        element.style.visibility = 'visible';
        element.style.opacity = '1';
        element.style.color = '#ffffff';
        element.style.textShadow = '0 1px 2px rgba(0,0,0,0.8)';
    });

    // 3. Forcer la visibilité des icônes
    document.querySelectorAll('.indicator-card i').forEach(icon => {
        icon.style.visibility = 'visible';
        icon.style.opacity = '1';
        icon.style.color = '#3b82f6';
    });
}

// =====================================================
// Fonctions d'affichage des indicateurs
// =====================================================
function displayEurostatIndicators(indicators) {
    const eurostatGrid = document.getElementById('eurostatIndicatorsGrid');
    if (eurostatGrid && indicators) {
        renderIndicatorCards(eurostatGrid, indicators);
        console.log(`✅ ${indicators.length} indicateurs Eurostat affichés`);
    }
}

function displayINSEEIndicators(indicators) {
    const inseeGrid = document.getElementById('inseeIndicatorsGrid');
    if (inseeGrid && indicators) {
        renderIndicatorCards(inseeGrid, indicators);
        console.log(`✅ ${indicators.length} indicateurs INSEE affichés`);
    }
}

// =====================================================
// Fallback en cas d'échec du chargement des données
// =====================================================
function displayFallbackIndicators() {
    // Phase 4 verite donnees : plus de faux indicateurs
    // Afficher N/A au lieu de chiffres inventes
    console.log("[ECO] Indicateurs non disponibles (APIs non repondues)");

    const unavailableEurostat = [
        { id: 'gdp', name: 'PIB France', value: 'N/A', unit: '', change: '--', period: '--' },
        { id: 'inflation', name: 'Inflation', value: 'N/A', unit: '', change: '--', period: '--' },
        { id: 'chomage', name: 'Chomage', value: 'N/A', unit: '', change: '--', period: '--' },
        { id: 'commerce', name: 'Balance Comm.', value: 'N/A', unit: '', change: '--', period: '--' }
    ];
    const unavailableInsee = [
        { id: 'insee_inflation', name: 'Inflation INSEE', value: 'N/A', unit: '', change: '--', period: '--' },
        { id: 'insee_pib', name: 'PIB INSEE', value: 'N/A', unit: '', change: '--', period: '--' }
    ];

    displayEurostatIndicators(unavailableEurostat);
    displayINSEEIndicators(unavailableInsee);
}

// Appeler la fonction de forçage au chargement
document.addEventListener('DOMContentLoaded', function () {
    console.log("🚀 Initialisation du dashboard économique...");

    // Forcer la visibilité après un délai
    setTimeout(forceIndicatorsVisibility, 1000);

    // Fallback après 3 secondes si pas de données
    setTimeout(() => {
        if (!window.dashboardDataLoaded) {
            displayFallbackIndicators();
        }
    }, 3000);
});

// ============================================================================
// INITIALISATION
// ============================================================================

document.addEventListener('DOMContentLoaded', () => {
    console.log('🚀 Dashboard Économique Unifié - Initialisation...');

    // Charger l'onglet par défaut
    switchTab('france');

    // Configurer le rafraîchissement automatique
    const refreshInterval = document.getElementById('refreshInterval');
    if (refreshInterval) {
        refreshInterval.addEventListener('change', (e) => {
            const interval = parseInt(e.target.value);

            if (refreshIntervalId) {
                clearInterval(refreshIntervalId);
                refreshIntervalId = null;
            }

            if (interval > 0) {
                refreshIntervalId = setInterval(() => {
                    console.log('🔄 Rafraîchissement automatique...');
                    switch (currentTab) {
                        case 'france':
                            loadFranceData();
                            break;
                        case 'international':
                            loadInternationalData();
                            break;
                        case 'stocks':
                            loadStocksData();
                            break;
                    }
                }, interval * 1000);
                console.log(`⏰ Rafraîchissement automatique activé (${interval}s)`);
            }
        });
    }

    console.log('✅ Dashboard initialisé');
});

// ============================================================================
// FONCTIONS POUR LES NOUVEAUX ONGLETS : BALANCES COMMERCIALES & CRYPTOS
// ============================================================================

// Onglet Balances Commerciales
function refreshTradeData() {
    console.log('🔄 Actualisation des données commerciales...');
    loadTradeData();
}

async function loadTradeData() {
    const country = document.getElementById('tradeCountrySelect').value;
    const product = document.getElementById('tradeProductSelect').value;
    const year = document.getElementById('tradeYearSelect').value;

    console.log(`📊 Chargement données commerciales: ${country} - ${product} - ${year}`);

    // Afficher un état de chargement
    document.getElementById('tradeBalanceBody').innerHTML = safeHTML`
        <tr class="text-center py-8 text-slate-400">
            <td colspan="6" class="px-4 py-8">
                <i class="fas fa-spinner fa-spin text-3xl mb-3"></i>
                <p>Chargement des données commerciales...</p>
                <p class="text-sm mt-2">Pays: ${country}, Produit: ${product}, Année: ${year}</p>
            </td>
        </tr>
    `;

    try {
        // Appel API
        const response = await fetch(`/api/indicators/trade?country=${country}&product=${product}&year=${year}`);
        const data = await response.json();

        if (data.success) {
            updateTradeTable(data);
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        console.error('❌ Erreur données commerciales:', error);
        document.getElementById('tradeBalanceBody').innerHTML = safeHTML`
            <tr class="text-center py-8 text-slate-400">
                <td colspan="6" class="px-4 py-8">
                    <i class="fas fa-exclamation-triangle text-3xl mb-3"></i>
                    <p>Erreur lors du chargement des données</p>
                    <p class="text-sm mt-2">${error.message}</p>
                </td>
            </tr>
        `;
    }
}

function updateTradeTable(data) {
    const tbody = document.getElementById('tradeBalanceBody');

    if (data.products) {
        // Mode multi-produits (product='all')
        let html = '';
        for (const [hsCode, productData] of Object.entries(data.products)) {
            if (!productData) {
                html += `
                    <tr class="text-center text-slate-500">
                        <td colspan="6" class="px-4 py-4">
                            Données non disponibles pour ${hsCode}
                        </td>
                    </tr>
                `;
                continue;
            }

            const imports = productData.imports || 0;
            const exports = productData.exports || 0;
            const balance = productData.balance || 0;
            const dependency = productData.dependency_ratio || 0;

            html += `
                <tr class="hover:bg-slate-800/50 transition-colors">
                    <td class="px-4 py-3 text-left">${productData.name}</td>
                    <td class="px-4 py-3 text-center font-mono">${hsCode}</td>
                    <td class="px-4 py-3 text-right ${imports > 0 ? 'text-amber-400' : 'text-slate-400'}">${imports.toFixed(1)}</td>
                    <td class="px-4 py-3 text-right ${exports > 0 ? 'text-green-400' : 'text-slate-400'}">${exports.toFixed(1)}</td>
                    <td class="px-4 py-3 text-right ${balance > 0 ? 'text-green-400' : balance < 0 ? 'text-red-400' : 'text-slate-400'}">${balance.toFixed(1)}</td>
                    <td class="px-4 py-3 text-center">
                        <span class="inline-block px-3 py-1 rounded-full text-xs font-semibold ${dependency > 50 ? 'bg-red-500/20 text-red-300' : dependency > 25 ? 'bg-amber-500/20 text-amber-300' : 'bg-green-500/20 text-green-300'}">
                            ${dependency.toFixed(1)}%
                        </span>
                    </td>
                </tr>
            `;
        }
        tbody.innerHTML = html;
    } else if (data.product) {
        // Mode produit unique
        const p = data.product;
        const imports = p.imports || 0;
        const exports = p.exports || 0;
        const balance = p.balance || 0;
        const dependency = p.dependency_ratio || 0;

        tbody.innerHTML = safeHTML`
            <tr class="hover:bg-slate-800/50 transition-colors">
                <td class="px-4 py-3 text-left">${p.name}</td>
                <td class="px-4 py-3 text-center font-mono">${p.hs_code}</td>
                <td class="px-4 py-3 text-right ${imports > 0 ? 'text-amber-400' : 'text-slate-400'}">${imports.toFixed(1)}</td>
                <td class="px-4 py-3 text-right ${exports > 0 ? 'text-green-400' : 'text-slate-400'}">${exports.toFixed(1)}</td>
                <td class="px-4 py-3 text-right ${balance > 0 ? 'text-green-400' : balance < 0 ? 'text-red-400' : 'text-slate-400'}">${balance.toFixed(1)}</td>
                <td class="px-4 py-3 text-center">
                    <span class="inline-block px-3 py-1 rounded-full text-xs font-semibold ${dependency > 50 ? 'bg-red-500/20 text-red-300' : dependency > 25 ? 'bg-amber-500/20 text-amber-300' : 'bg-green-500/20 text-green-300'}">
                        ${dependency.toFixed(1)}%
                    </span>
                </td>
            </tr>
        `;
    } else {
        tbody.innerHTML = safeHTML`
            <tr class="text-center py-8 text-slate-400">
                <td colspan="6" class="px-4 py-8">
                    <i class="fas fa-database text-3xl mb-3"></i>
                    <p>Aucune donnée disponible</p>
                </td>
            </tr>
        `;
    }
}

// Onglet Cryptos
function refreshCryptoData() {
    console.log('🔄 Actualisation des données cryptos...');
    loadCryptoData();
}

async function loadCryptoData() {
    console.log('📈 Chargement données cryptos...');

    const cryptoGrid = document.getElementById('cryptoGrid');
    cryptoGrid.innerHTML = safeHTML`
        <div class="text-center py-8 text-slate-400 col-span-full">
            <i class="fas fa-spinner fa-spin text-3xl mb-3"></i>
            <p>Chargement des données cryptomonnaies...</p>
        </div>
    `;

    try {
        // Appel API pour la liste des cryptos
        const response = await fetch('/api/indicators/crypto?list=true');
        const data = await response.json();

        if (data.success) {
            updateCryptoGrid(data.cryptos);
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        console.error('❌ Erreur données cryptos:', error);
        cryptoGrid.innerHTML = safeHTML`
            <div class="text-center py-8 text-slate-400 col-span-full">
                <i class="fas fa-exclamation-triangle text-3xl mb-3"></i>
                <p>Erreur lors du chargement des données cryptos</p>
                <p class="text-sm mt-2">${error.message}</p>
            </div>
        `;
    }
}

function updateCryptoGrid(cryptos) {
    const cryptoGrid = document.getElementById('cryptoGrid');

    let html = '';
    for (const [symbol, cryptoData] of Object.entries(cryptos)) {
        if (!cryptoData) {
            html += `
                <div class="crypto-card bg-slate-800/50 border border-slate-700 rounded-xl p-4">
                    <div class="text-center py-4 text-slate-500">
                        <i class="fas fa-question-circle text-2xl mb-2"></i>
                        <p class="font-mono text-sm">${symbol}</p>
                        <p class="text-xs">Données non disponibles</p>
                    </div>
                </div>
            `;
            continue;
        }

        const price = cryptoData.price || 0;
        const change = cryptoData.change || 0;
        const trend = cryptoData.trend || 'neutral';
        const name = cryptoData.name || symbol;

        const changeColor = trend === 'up' ? 'text-green-400' : trend === 'down' ? 'text-red-400' : 'text-slate-400';
        const changeIcon = trend === 'up' ? 'fa-arrow-up' : trend === 'down' ? 'fa-arrow-down' : 'fa-minus';

        html += `
            <div class="crypto-card bg-gradient-to-br from-slate-800/50 to-purple-900/20 border border-purple-500/30 rounded-xl p-4 hover:border-purple-500/60 transition-colors cursor-pointer" onclick="selectCrypto('${symbol}')">
                <div class="flex justify-between items-start mb-3">
                    <div>
                        <h4 class="font-bold text-white text-lg">${name}</h4>
                        <p class="text-xs text-slate-400 font-mono">${symbol}</p>
                    </div>
                    <i class="fas fa-coins text-xl text-purple-400"></i>
                </div>
                <div class="mt-4">
                    <div class="text-2xl font-bold text-white">$${price.toFixed(2)}</div>
                    <div class="flex items-center mt-1 ${changeColor}">
                        <i class="fas ${changeIcon} mr-1 text-sm"></i>
                        <span class="font-semibold">${change > 0 ? '+' : ''}${change.toFixed(2)}%</span>
                    </div>
                </div>
            </div>
        `;
    }

    cryptoGrid.innerHTML = html;
}

function selectCrypto(symbol) {
    // Mettre à jour le sélecteur et charger le graphique
    const selector = document.getElementById('cryptoSelector');
    if (selector) {
        selector.value = symbol;
        changeCrypto();
    }
}

async function changeCrypto() {
    const selected = document.getElementById('cryptoSelector').value;
    console.log(`🔄 Changement crypto: ${selected}`);

    // Mettre à jour l'info
    document.getElementById('cryptoInfo').textContent = `Crypto sélectionnée: ${selected}`;

    // Charger les données historiques pour le graphique
    try {
        const response = await fetch(`/api/indicators/crypto?symbol=${selected}`);
        const data = await response.json();

        if (data.success) {
            updateCryptoChart(data);
        } else {
            throw new Error(data.error || 'Erreur inconnue');
        }
    } catch (error) {
        console.error('❌ Erreur graphique crypto:', error);
        document.getElementById('chartCrypto').innerHTML = safeHTML`
            <div class="text-center py-12 text-slate-400">
                <i class="fas fa-exclamation-triangle text-3xl mb-3"></i>
                <p>Impossible de charger le graphique</p>
                <p class="text-sm">${error.message}</p>
            </div>
        `;
    }
}

function updateCryptoChart(data) {
    const chartContainer = document.getElementById('chartCrypto');

    // Pour l'instant, afficher un message avec les données
    const price = data.current_price || data.price || 0;
    const change = data.change_percent || data.change || 0;
    const name = data.name || data.symbol || 'Crypto';

    chartContainer.innerHTML = safeHTML`
        <div class="text-center py-8 text-slate-300">
            <h4 class="text-xl font-bold mb-2">${name}</h4>
            <p class="text-3xl font-bold text-white mb-2">$${price.toFixed(2)}</p>
            <p class="text-lg ${change > 0 ? 'text-green-400' : 'text-red-400'}">
                ${change > 0 ? '+' : ''}${change.toFixed(2)}%
            </p>
            <p class="text-sm text-slate-400 mt-4">Graphique en cours de développement</p>
            <p class="text-xs text-slate-500">Intégration Lightweight Charts à venir</p>
        </div>
    `;
}

// Indices critiques supplémentaires (Platine, Argent, Nickel, Cuivre)
function loadCriticalIndicators() {
    // Ces indices seront chargés via les mêmes appels que les autres indicateurs fixes
    // La fonction existante get_fixed_indicators dans routes_indicators_unified.py devra être étendue
    console.log('📊 Chargement indices critiques supplémentaires...');
}

// Indices personnalisés
function openCustomIndexModal() {
    document.getElementById('customIndexModal').classList.remove('hidden');
}

function closeCustomIndexModal() {
    document.getElementById('customIndexModal').classList.add('hidden');
}

function saveCustomIndex(event) {
    event.preventDefault();
    const symbol = document.getElementById('customIndexSymbol').value.trim().toUpperCase();
    const name = document.getElementById('customIndexName').value.trim() || symbol;
    const type = document.getElementById('customIndexType').value;

    console.log(`💾 Sauvegarde indice personnalisé: ${symbol} (${name}) - ${type}`);

    // TODO: Appel API pour ajouter l'indice aux instruments suivis
    // Utiliser la route POST /api/indicators/tracked

    // Pour l'instant, fermer le modal
    closeCustomIndexModal();

    // Afficher un message temporaire
    alert(`Indice ${symbol} ajouté (fonctionnalité en développement)`);
}

// Initialiser les nouveaux onglets
function initNewTabs() {
    console.log('✅ Initialisation des nouveaux onglets...');

    // Ajouter les onglets au rafraîchissement automatique
    const refreshIntervalSelect = document.getElementById('refreshInterval');
    if (refreshIntervalSelect) {
        refreshIntervalSelect.addEventListener('change', function() {
            const interval = parseInt(this.value);
            if (refreshIntervalId) {
                clearInterval(refreshIntervalId);
                refreshIntervalId = null;
            }

            if (interval > 0) {
                refreshIntervalId = setInterval(() => {
                    console.log('🔄 Rafraîchissement automatique...');
                    switch (currentTab) {
                        case 'france':
                            loadFranceData();
                            break;
                        case 'international':
                            loadInternationalData();
                            break;
                        case 'stocks':
                            loadStocksData();
                            break;
                        case 'trade':
                            loadTradeData();
                            break;
                        case 'crypto':
                            loadCryptoData();
                            break;
                    }
                }, interval * 1000);
            }
        });
    }
}

// ============================================================================
// GESTION DES INDICES CRITIQUES (PLATINE, ARGENT, NICKEL, CUIVRE)
// ============================================================================

function updateCriticalIndicators(data) {
    if (data.platinum) {
        document.getElementById('platinumValue').textContent = data.platinum.price || '--';
        document.getElementById('platinumChange').textContent = data.platinum.change ? `${data.platinum.change > 0 ? '+' : ''}${data.platinum.change}%` : '--';
        document.getElementById('platinumChange').className = `text-sm mt-1 ${data.platinum.trend === 'up' ? 'text-green-400' : data.platinum.trend === 'down' ? 'text-red-400' : 'text-slate-400'}`;
    }

    if (data.silver) {
        document.getElementById('silverValue').textContent = data.silver.price || '--';
        document.getElementById('silverChange').textContent = data.silver.change ? `${data.silver.change > 0 ? '+' : ''}${data.silver.change}%` : '--';
        document.getElementById('silverChange').className = `text-sm mt-1 ${data.silver.trend === 'up' ? 'text-green-400' : data.silver.trend === 'down' ? 'text-red-400' : 'text-slate-400'}`;
    }

    if (data.nickel) {
        document.getElementById('nickelValue').textContent = data.nickel.price || '--';
        document.getElementById('nickelChange').textContent = data.nickel.change ? `${data.nickel.change > 0 ? '+' : ''}${data.nickel.change}%` : '--';
        document.getElementById('nickelChange').className = `text-sm mt-1 ${data.nickel.trend === 'up' ? 'text-green-400' : data.nickel.trend === 'down' ? 'text-red-400' : 'text-slate-400'}`;
    }

    if (data.copper) {
        document.getElementById('copperValue').textContent = data.copper.price || '--';
        document.getElementById('copperChange').textContent = data.copper.change ? `${data.copper.change > 0 ? '+' : ''}${data.copper.change}%` : '--';
        document.getElementById('copperChange').className = `text-sm mt-1 ${data.copper.trend === 'up' ? 'text-green-400' : data.copper.trend === 'down' ? 'text-red-400' : 'text-slate-400'}`;
    }
}

// ============================================================================
// INTÉGRATION AVEC LE SYSTÈME EXISTANT
// ============================================================================

// Étendre l'initialisation existante
document.addEventListener('DOMContentLoaded', function() {
    // Initialiser les nouveaux onglets
    initNewTabs();

    // Charger les indices critiques supplémentaires
    loadCriticalIndicators();

    // Appliquer le thème haut contraste
    applyHighContrastTheme();
});

// Appliquer le thème haut contraste
function applyHighContrastTheme() {
    // Cartes principales
    document.querySelectorAll('.bg-gradient-to-br').forEach(card => {
        card.classList.remove('bg-gradient-to-br');
        card.classList.add('bg-gray-800', 'border-2', 'border-blue-500');
    });

    // Textes
    document.querySelectorAll('.text-gray-300, .text-gray-400').forEach(text => {
        text.classList.remove('text-gray-300', 'text-gray-400');
        text.classList.add('text-gray-200', 'font-medium');
    });

    // Boutons
    document.querySelectorAll('button, a').forEach(btn => {
        if (btn.classList.contains('bg-')) {
            btn.classList.add('font-bold', 'border-2');
        }
    });
}
