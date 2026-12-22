// Gestionnaire de la page commodites - GEOPOL Analytics
// Version 4.0 - Fevrier 2026 - Chart.js + enrichissement AkShare
// Utilise le module utilitaire partage (utils.js)


// ============================================================================
// SECURITE : ECHAPPEMENT HTML
// ============================================================================

function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

console.log('[COMMODITIES] Module commodites v4.0 charge');

// Configuration
const COMMODITIES_CONFIG = {
    API_BASE: '/api/commodities',
    CACHE_TTL: 3 * 60 * 1000  // 3 minutes pour commodites
};

// Variables globales
let commodityChart = null;
let currentPeriod = '1mo';
let allLoadedCommodities = []; // Pour peupler le dropdown

// Attendre le chargement des utils (timeout 2s si absent)
const waitForUtils = () => {
    return new Promise(resolve => {
        if (window.EcoUtils) {
            resolve();
        } else {
            let elapsed = 0;
            const check = setInterval(() => {
                elapsed += 50;
                if (window.EcoUtils || elapsed >= 2000) {
                    clearInterval(check);
                    resolve();
                }
            }, 50);
        }
    });
};

// Helpers pour compatibilite avec utils.js
const formatCurrency = (v, d) => window.EcoUtils?.Format?.currency(v, d) || (v ? `$${v.toFixed(d || 2)}` : '--');
const formatPercent = (v) => window.EcoUtils?.Format?.percent(v) || (v ? `${v >= 0 ? '+' : ''}${v.toFixed(2)}%` : '--');
const formatNumber = (v) => window.EcoUtils?.Format?.number(v) || (v ? v.toLocaleString('fr-FR') : '--');

// UI helpers
function showError(element, message) {
    if (window.EcoUtils?.UI?.showError) {
        window.EcoUtils.UI.showError(element, message);
    } else if (element) {
        element.innerHTML = safeHTML`
            <div class="error-message p-4 bg-red-50 border border-red-200 rounded-lg">
                <div class="flex items-center">
                    <i class="fas fa-exclamation-circle text-red-500 mr-3"></i>
                    <div>
                        <p class="text-red-700 font-medium">Erreur de chargement</p>
                        <p class="text-red-600 text-sm">${message}</p>
                    </div>
                </div>
            </div>
        `;
    }
}

function showLoading(element, message = 'Chargement...') {
    if (window.EcoUtils?.UI?.showLoading) {
        window.EcoUtils.UI.showLoading(element, message);
    } else if (element) {
        element.innerHTML = safeHTML`
            <div class="loading text-center py-8">
                <div class="loading-spinner inline-block w-8 h-8 border-4 border-blue-500 border-t-transparent rounded-full animate-spin mb-4"></div>
                <p class="text-gray-500">${message}</p>
            </div>
        `;
    }
}

// API Calls avec cache
async function fetchAPI(endpoint, useCache = true) {
    const fullUrl = `${COMMODITIES_CONFIG.API_BASE}${endpoint}`;
    const cacheKey = `commodities_${endpoint.replace(/[^a-z0-9]/gi, '_') || 'all'}`;

    // Verifier le cache si active
    if (useCache && window.EcoUtils?.Cache) {
        const cached = window.EcoUtils.Cache.get(cacheKey);
        if (cached) {
            console.log(`[COMMODITIES] Cache hit: ${endpoint || 'all'}`);
            return { ...cached, fromCache: true };
        }
    }

    try {
        const response = await fetch(fullUrl);
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        const data = await response.json();

        // Stocker en cache
        if (useCache && window.EcoUtils?.Cache && data.success !== false) {
            window.EcoUtils.Cache.set(cacheKey, data, COMMODITIES_CONFIG.CACHE_TTL);
        }

        return data;
    } catch (error) {
        console.error(`[COMMODITIES] Erreur API ${endpoint}:`, error);
        return { success: false, error: error.message };
    }
}

// ============================================================================
// GRAPHIQUE CHART.JS
// ============================================================================

// Symboles autorises pour l'historique (doit correspondre a la whitelist backend)
const CHARTABLE_SYMBOLS = new Set([
    'GC=F', 'SI=F', 'PL=F', 'PA=F',
    'CL=F', 'BZ=F', 'NG=F', 'URA',
    'HG=F', 'NI=F', 'ZN=F', 'ALI=F',
    'LIT', 'REMX', 'BATT', 'COPX',
    'ZW=F', 'ZC=F', 'ZS=F', 'ZO=F', 'CC=F', 'KC=F', 'CT=F', 'SB=F'
]);

// Symboles agricoles yFinance connus (pour le classement dans le dropdown)
const AGRICULTURAL_SYMBOLS = new Set(['ZW=F', 'ZC=F', 'ZS=F', 'ZO=F', 'CC=F', 'KC=F', 'CT=F', 'SB=F']);

function populateDropdown(commodities) {
    const select = document.getElementById('commodity-select');
    if (!select) return;

    // Grouper par categorie
    const groups = {
        'metaux_precieux': { label: 'Metaux Precieux', items: [] },
        'energie': { label: 'Energie', items: [] },
        'metaux_industriels': { label: 'Metaux Industriels', items: [] },
        'etf_strategique': { label: 'ETFs Strategiques', items: [] },
        'agricole': { label: 'Matieres Agricoles', items: [] }
    };

    commodities.forEach(c => {
        if (!CHARTABLE_SYMBOLS.has(c.symbol)) return;
        // Si le category ne correspond pas a un groupe connu mais le symbole est agricole,
        // forcer la categorie 'agricole' (fallback Alpha Vantage retourne 'alpha_vantage')
        const cat = (groups[c.category] ? c.category : null)
            || (AGRICULTURAL_SYMBOLS.has(c.symbol) ? 'agricole' : null)
            || 'autre';
        if (groups[cat]) {
            groups[cat].items.push(c);
        }
    });

    let html = '<option value="">-- Selectionner une commodite --</option>';

    for (const [, group] of Object.entries(groups)) {
        if (group.items.length === 0) continue;
        html += `<optgroup label="${escapeHtml(group.label)}">`;
        group.items.forEach(c => {
            const displayName = escapeHtml(c.name || c.symbol);
            const sym = escapeHtml(c.symbol);
            html += `<option value="${sym}">${displayName} (${sym})</option>`;
        });
        html += '</optgroup>';
    }

    select.innerHTML = html;
    select.disabled = false;

    // Event listener
    select.addEventListener('change', function() {
        const symbol = this.value;
        if (symbol) {
            loadCommodityChart(symbol, currentPeriod);
        } else {
            showChartPlaceholder();
        }
    });
}

function setupPeriodButtons() {
    const buttons = document.querySelectorAll('.period-btn');
    buttons.forEach(btn => {
        btn.addEventListener('click', function() {
            const period = this.dataset.period;
            if (!period) return;

            // Mettre a jour le bouton actif
            buttons.forEach(b => b.classList.remove('active'));
            this.classList.add('active');

            currentPeriod = period;

            // Recharger le graphique si un symbole est selectionne
            const select = document.getElementById('commodity-select');
            if (select && select.value) {
                loadCommodityChart(select.value, period);
            }
        });
    });
}

function showChartPlaceholder() {
    const placeholder = document.getElementById('chart-placeholder');
    const canvas = document.getElementById('commodity-chart');
    const loading = document.getElementById('chart-loading');

    if (placeholder) placeholder.style.display = 'block';
    if (canvas) canvas.style.display = 'none';
    if (loading) loading.style.display = 'none';

    if (commodityChart) {
        commodityChart.destroy();
        commodityChart = null;
    }
}

function showChartLoading() {
    const placeholder = document.getElementById('chart-placeholder');
    const canvas = document.getElementById('commodity-chart');
    const loading = document.getElementById('chart-loading');

    if (placeholder) placeholder.style.display = 'none';
    if (canvas) canvas.style.display = 'none';
    if (loading) loading.style.display = 'flex';
}

function showChartError(message) {
    const placeholder = document.getElementById('chart-placeholder');
    const canvas = document.getElementById('commodity-chart');
    const loading = document.getElementById('chart-loading');

    if (loading) loading.style.display = 'none';
    if (canvas) canvas.style.display = 'none';
    if (placeholder) {
        placeholder.style.display = 'block';
        placeholder.innerHTML = safeHTML`
            <div class="text-center py-8 text-red-400">
                <i class="fas fa-exclamation-triangle text-3xl mb-3"></i>
                <p>${message}</p>
            </div>
        `;
    }
}

async function loadCommodityChart(symbol, period) {
    showChartLoading();

    try {
        const response = await fetch(`${COMMODITIES_CONFIG.API_BASE}/history/${encodeURIComponent(symbol)}?period=${encodeURIComponent(period)}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const result = await response.json();

        if (!result.success || !result.data || result.data.length === 0) {
            showChartError(result.error || 'Aucune donnee disponible');
            return;
        }

        renderChart(result);
    } catch (error) {
        console.error('[COMMODITIES] Erreur chargement historique:', error);
        showChartError('Erreur de chargement des donnees');
    }
}

function renderChart(result) {
    const placeholder = document.getElementById('chart-placeholder');
    const canvas = document.getElementById('commodity-chart');
    const loading = document.getElementById('chart-loading');

    if (placeholder) placeholder.style.display = 'none';
    if (loading) loading.style.display = 'none';
    if (canvas) canvas.style.display = 'block';

    // Detruire l'ancien graphique
    if (commodityChart) {
        commodityChart.destroy();
        commodityChart = null;
    }

    const data = result.data;
    const labels = data.map(d => {
        const parts = d.date.split('-');
        return `${parts[2]}/${parts[1]}`;
    });
    const prices = data.map(d => d.close);
    const volumes = data.map(d => d.volume);

    // Couleur : vert si hausse, rouge si baisse
    const firstPrice = prices[0];
    const lastPrice = prices[prices.length - 1];
    const isUp = lastPrice >= firstPrice;
    const lineColor = isUp ? '#10b981' : '#ef4444';
    const fillColor = isUp ? 'rgba(16, 185, 129, 0.1)' : 'rgba(239, 68, 68, 0.1)';

    const ctx = canvas.getContext('2d');

    commodityChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: result.name || result.symbol,
                data: prices,
                borderColor: lineColor,
                backgroundColor: fillColor,
                fill: true,
                tension: 0.3,
                pointRadius: data.length > 60 ? 0 : 2,
                pointHoverRadius: 5,
                borderWidth: 2
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: {
                mode: 'index',
                intersect: false
            },
            plugins: {
                legend: {
                    display: true,
                    position: 'top',
                    labels: {
                        font: { size: 13 },
                        usePointStyle: true
                    }
                },
                tooltip: {
                    callbacks: {
                        title: function(items) {
                            if (!items.length) return '';
                            const idx = items[0].dataIndex;
                            return data[idx].date;
                        },
                        label: function(item) {
                            const idx = item.dataIndex;
                            const price = formatCurrency(item.raw);
                            const vol = volumes[idx] ? formatNumber(volumes[idx]) : '--';
                            return [`Prix: ${price}`, `Volume: ${vol}`];
                        }
                    }
                }
            },
            scales: {
                x: {
                    display: true,
                    grid: { display: false },
                    ticks: {
                        maxTicksLimit: 12,
                        font: { size: 11 }
                    }
                },
                y: {
                    display: true,
                    grid: { color: 'rgba(0,0,0,0.05)' },
                    ticks: {
                        font: { size: 11 },
                        callback: function(value) {
                            return '$' + value.toLocaleString('en-US');
                        }
                    }
                }
            }
        }
    });

    // Mettre a jour le sous-titre
    const subtitle = document.querySelector('#chart-container')?.closest('.bg-white')?.querySelector('.text-gray-600.text-sm');
    if (subtitle) {
        const periodLabels = { '1mo': '30 derniers jours', '3mo': '3 derniers mois', '6mo': '6 derniers mois', '1y': '12 derniers mois' };
        subtitle.textContent = `${result.name || result.symbol} — ${periodLabels[currentPeriod] || currentPeriod} (${result.records} points)`;
    }
}

// ============================================================================
// ENRICHISSEMENT METAUX INDUSTRIELS VIA AKSHARE
// ============================================================================

async function enrichIndustrialMetals(existingMetals) {
    const element = document.getElementById('industrial-metals-list');
    if (!element) return;

    try {
        const akData = await fetchAPI('/futures?category=base_metals', true);
        if (!akData.success || !akData.data || akData.data.length === 0) return;

        // Noms deja affiches (en minuscule)
        const existingNames = new Set(existingMetals.map(c => (c.name || '').toLowerCase()));

        const newItems = [];
        akData.data.forEach(item => {
            const nameEn = item.name_en || item.commodity || '';
            if (!nameEn) return;
            // Eviter les doublons
            if (existingNames.has(nameEn.toLowerCase())) return;
            if (existingNames.has(nameEn.toLowerCase().replace(/\s/g, ''))) return;

            newItems.push({
                name: nameEn,
                symbol: item.commodity || nameEn,
                value: item.price,
                change_percent: item.change_percent,
                unit: item.unit || 'CNY',
                category: 'metaux_industriels',
                source: 'akshare',
                currency: 'CNY'
            });
            existingNames.add(nameEn.toLowerCase());
        });

        if (newItems.length === 0) return;

        // Ajouter les items AkShare au rendu existant
        const allMetals = [...existingMetals, ...newItems];
        renderIndustrialMetalsWithBadge(element, allMetals);

        console.log(`[COMMODITIES] Enrichissement AkShare: +${newItems.length} metaux industriels`);
    } catch (error) {
        console.warn('[COMMODITIES] Enrichissement AkShare echoue:', error);
    }
}

function renderIndustrialMetalsWithBadge(element, metals) {
    if (!element || metals.length === 0) return;

    let html = '';
    metals.forEach(commodity => {
        const trend = window.EcoUtils?.UI?.getTrendIndicator(commodity.change_percent) || {
            colorClass: commodity.change_percent >= 0 ? 'text-green-500' : 'text-red-500',
            icon: commodity.change_percent >= 0 ? 'fa-arrow-up' : 'fa-arrow-down'
        };

        const isCNY = commodity.currency === 'CNY' || commodity.source === 'akshare';
        const currencyBadge = isCNY ? '<span class="text-xs bg-red-100 text-red-700 px-1.5 py-0.5 rounded ml-1">CNY</span>' : '';
        const pricePrefix = isCNY ? '\u00a5' : '$';
        const priceDisplay = commodity.value != null ? `${pricePrefix}${Number(commodity.value).toLocaleString('fr-FR')}` : '--';

        html += `
            <div class="commodity-item mb-3 p-3 bg-gradient-to-r from-gray-50 to-gray-100 rounded-lg border border-gray-200">
                <div class="flex justify-between items-center">
                    <div>
                        <div class="font-medium text-gray-800">${escapeHtml(commodity.name || commodity.symbol)}${currencyBadge}</div>
                        <div class="text-sm text-gray-500">${escapeHtml(commodity.symbol || '')}</div>
                    </div>
                    <div class="text-right">
                        <div class="text-lg font-bold text-gray-900">${priceDisplay}</div>
                        <div class="flex items-center justify-end">
                            <i class="fas ${trend.icon} ${trend.colorClass} mr-1 text-sm"></i>
                            <span class="${trend.colorClass} text-sm">
                                ${formatPercent(commodity.change_percent)}
                            </span>
                        </div>
                    </div>
                </div>
            </div>
        `;
    });

    element.innerHTML = html;
}

// ============================================================================
// MARCHÉS À TERME CHINOIS (AKSHARE) — TOUTES CATÉGORIES
// ============================================================================

const CN_CATEGORY_LABELS = {
    base_metals:     { fr: 'Métaux de base',       icon: 'fa-cube',     color: 'bg-gray-100 text-gray-700' },
    precious_metals: { fr: 'Métaux précieux',       icon: 'fa-gem',      color: 'bg-yellow-100 text-yellow-700' },
    energy:          { fr: 'Énergie',               icon: 'fa-fire',     color: 'bg-orange-100 text-orange-700' },
    steel:           { fr: 'Acier & fer',           icon: 'fa-industry', color: 'bg-slate-100 text-slate-700' },
    industrial:      { fr: 'Industrie chimique',    icon: 'fa-flask',    color: 'bg-purple-100 text-purple-700' },
    tech_metals:     { fr: 'Métaux technologiques', icon: 'fa-microchip',color: 'bg-blue-100 text-blue-700' },
    agriculture:     { fr: 'Agriculture',           icon: 'fa-seedling', color: 'bg-green-100 text-green-700' },
};

async function loadChineseFutures() {
    const container = document.getElementById('cn-futures-container');
    const statsEl = document.getElementById('cn-futures-stats');
    if (!container) return;

    try {
        const data = await fetchAPI('/futures', true);

        if (!data.success || !data.futures || data.futures.length === 0) {
            renderEmptyCategory(container, 'times-circle', 'Données futures chinoises non disponibles');
            return;
        }

        // Statistiques dans le bandeau
        if (statsEl && data.statistics) {
            const s = data.statistics;
            statsEl.innerHTML = `
                <div class="font-bold text-white text-lg">${s.total} contrats</div>
                <div><span class="text-green-300">▲ ${s.positive}</span> &nbsp;·&nbsp; <span class="text-red-300">▼ ${s.negative}</span></div>
                <div class="text-xs mt-1 opacity-70">Source : AkShare</div>
            `;
        }

        // Grouper par catégorie
        const byCategory = {};
        data.futures.forEach(f => {
            const cat = f.category || 'industrial';
            if (!byCategory[cat]) byCategory[cat] = [];
            byCategory[cat].push(f);
        });

        const catOrder = ['base_metals', 'precious_metals', 'energy', 'steel', 'industrial', 'tech_metals', 'agriculture'];
        let html = '';

        catOrder.forEach(cat => {
            const items = byCategory[cat];
            if (!items || items.length === 0) return;

            const label = CN_CATEGORY_LABELS[cat] || { fr: cat, icon: 'fa-tag', color: 'bg-gray-100 text-gray-700' };

            html += `<div class="mb-5">
                <div class="flex items-center gap-2 mb-3">
                    <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold ${label.color}">
                        <i class="fas ${label.icon}"></i>${label.fr}
                    </span>
                </div>
                <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-5 gap-2">`;

            items.forEach(f => {
                // Variation absente (None côté serveur) : « — », ni flèche ni couleur, jamais 0,00 % (audit en ligne, S3)
                const change = (typeof f.change_percent === 'number' && isFinite(f.change_percent)) ? f.change_percent : null;
                const isPos = change !== null && change >= 0;
                const colorClass = change === null ? 'text-gray-400' : (isPos ? 'text-green-600' : 'text-red-600');
                const bgClass = change === null ? 'from-gray-50 to-slate-50 border-gray-100'
                    : (isPos ? 'from-green-50 to-emerald-50 border-green-100' : 'from-red-50 to-rose-50 border-red-100');
                const arrowIcon = change === null ? 'fa-minus' : (isPos ? 'fa-caret-up' : 'fa-caret-down');
                const price = f.price != null ? '\u00a5' + Number(f.price).toLocaleString('fr-FR') : '--';
                const nameFr = f.name || f.name_fr || f.commodity || '';
                const nameZh = f.name_zh || '';
                const exchange = f.exchange || '';
                const unit = f.unit || 'CNY/t';

                html += `
                    <div class="bg-gradient-to-br ${bgClass} rounded-lg border p-2.5 hover:shadow-sm transition-shadow">
                        <div class="flex items-start justify-between mb-1">
                            <span class="text-xs font-semibold text-gray-500 uppercase tracking-wide">${escapeHtml(exchange)}</span>
                            <i class="fas ${arrowIcon} ${colorClass}"></i>
                        </div>
                        <div class="font-semibold text-gray-800 text-sm leading-tight mb-0.5">${escapeHtml(nameFr)}</div>
                        <div class="text-xs text-gray-400 mb-2">${escapeHtml(nameZh)}</div>
                        <div class="text-base font-bold text-gray-900">${price}</div>
                        <div class="flex items-center justify-between mt-1">
                            <span class="text-xs text-gray-400">${escapeHtml(unit)}</span>
                            <span class="${colorClass} text-xs font-semibold">${change === null ? '\u2014' : formatPercent(change)}</span>
                        </div>
                    </div>`;
            });

            html += `</div></div>`;
        });

        container.innerHTML = html;

        // Ajouter les futures chartables au dropdown
        if (data.futures.length > 0) {
            const cnItems = data.futures.map(f => ({
                symbol: f.commodity,
                name: f.name || f.commodity,
                value: f.price,
                change_percent: f.change_percent,
                unit: f.unit || 'CNY/t',
                currency: 'CNY',
                source: 'akshare',
                category: f.category
            }));
            allLoadedCommodities = [...allLoadedCommodities, ...cnItems];
            populateDropdown(allLoadedCommodities);
        }

    } catch (error) {
        console.warn('[COMMODITIES] Erreur futures chinoises:', error);
        renderEmptyCategory(container, 'times-circle', 'Erreur chargement marchés chinois');
    }
}

// ============================================================================
// RENDU DES CATEGORIES
// ============================================================================

function renderCommoditiesStats(data, agriculturalCount) {
    const statsElement = document.getElementById('commodities-stats');
    if (!statsElement) return;

    const categories = data.categories || {};
    const totalCommodities = (data.count || 0) + (agriculturalCount || 0);

    statsElement.innerHTML = safeHTML`
        <div class="stat-card">
            <div class="stat-value">${totalCommodities}</div>
            <div class="stat-label">Commodites surveillees</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${categories.metaux_precieux || 0}</div>
            <div class="stat-label">Metaux precieux</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${categories.energie || 0}</div>
            <div class="stat-label">Energie</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${categories.metaux_industriels || 0}</div>
            <div class="stat-label">Metaux industriels</div>
        </div>
        <div class="stat-card">
            <div class="stat-value">${agriculturalCount || 0}</div>
            <div class="stat-label">Matieres agricoles</div>
        </div>
    `;

    if (data.fromCache) {
        statsElement.insertAdjacentHTML('beforeend',
            '<div class="text-xs text-gray-400 text-center mt-2 col-span-full"><i class="fas fa-database mr-1"></i>Cache</div>'
        );
    }
}

function renderCommodityCategory(element, commodities, type) {
    if (!element || !commodities || commodities.length === 0) {
        renderEmptyCategory(element, type === 'precious' ? 'gem' : 'bolt', 'Aucune donnee disponible');
        return;
    }

    const gradients = {
        precious: 'from-yellow-50 to-amber-50 border-yellow-100',
        energy: 'from-red-50 to-orange-50 border-red-100',
        industrial: 'from-gray-50 to-gray-100 border-gray-200'
    };

    const gradient = gradients[type] || gradients.industrial;
    let html = '';

    commodities.forEach(commodity => {
        const trend = window.EcoUtils?.UI?.getTrendIndicator(commodity.change_percent) || {
            colorClass: commodity.change_percent >= 0 ? 'text-green-500' : 'text-red-500',
            icon: commodity.change_percent >= 0 ? 'fa-arrow-up' : 'fa-arrow-down'
        };

        html += safeHTML`
            <div class="commodity-item mb-3 p-3 bg-gradient-to-r ${gradient} rounded-lg border">
                <div class="flex justify-between items-center">
                    <div>
                        <div class="font-medium text-gray-800">${commodity.name || commodity.symbol}</div>
                        <div class="text-sm text-gray-500">${commodity.symbol || ''}</div>
                    </div>
                    <div class="text-right">
                        <div class="text-lg font-bold text-gray-900">${formatCurrency(commodity.value || commodity.price || commodity.current_price)}</div>
                        <div class="flex items-center justify-end">
                            <i class="fas ${trend.icon} ${trend.colorClass} mr-1 text-sm"></i>
                            <span class="${trend.colorClass} text-sm">
                                ${formatPercent(commodity.change_percent)}
                            </span>
                        </div>
                    </div>
                </div>
            </div>
        `;
    });

    element.innerHTML = html;
}

function renderIndustrialMetals(allData) {
    const element = document.getElementById('industrial-metals-list');
    if (!element) return;

    if (allData.success && allData.data && allData.data.length > 0) {
        const industrialMetals = allData.data.filter(c => c.category === 'metaux_industriels');

        if (industrialMetals.length > 0) {
            renderCommodityCategory(element, industrialMetals, 'industrial');
            // Lancer l'enrichissement AkShare en arriere-plan
            enrichIndustrialMetals(industrialMetals);
        } else {
            renderEmptyCategory(element, 'industry', 'Aucun metal industriel surveille');
            // Tenter quand meme l'enrichissement AkShare
            enrichIndustrialMetals([]);
        }
    } else {
        renderEmptyCategory(element, 'industry', 'Donnees metaux industriels non disponibles');
    }
}

function renderEmptyCategory(element, icon, message) {
    if (!element) return;

    element.innerHTML = safeHTML`
        <div class="text-center py-4 text-gray-500">
            <i class="fas fa-${icon} text-2xl mb-2"></i>
            <p class="text-sm">${message}</p>
        </div>
    `;
}

function renderAgriculturalCommodities(element, commodities) {
    if (!element) return;

    if (!commodities || commodities.length === 0) {
        renderEmptyCategory(element, 'seedling', 'Aucune donnee agricole disponible');
        return;
    }

    let html = '<div class="grid grid-cols-2 md:grid-cols-4 gap-3">';

    commodities.forEach(commodity => {
        const change = commodity.change_percent ?? 0;
        const isPositive = change >= 0;
        const colorClass = isPositive ? 'text-green-600' : 'text-red-600';
        const bgClass = isPositive ? 'from-green-50 to-emerald-50 border-green-100' : 'from-red-50 to-rose-50 border-red-100';
        const arrowIcon = isPositive ? 'fa-arrow-up' : 'fa-arrow-down';
        const unit = commodity.unit || 'USD/bu';

        const priceDisplay = commodity.value != null
            ? '$' + Number(commodity.value).toFixed(2)
            : (commodity.price != null ? '$' + Number(commodity.price).toFixed(2) : '--');

        html += `
            <div class="bg-gradient-to-br ${bgClass} rounded-lg border p-3">
                <div class="text-xs font-semibold text-gray-500 uppercase mb-1">${escapeHtml(commodity.symbol || '')}</div>
                <div class="font-semibold text-gray-800 text-sm mb-2 truncate">${escapeHtml(commodity.name || commodity.symbol)}</div>
                <div class="text-lg font-bold text-gray-900">${priceDisplay}</div>
                <div class="flex items-center justify-between mt-1">
                    <span class="text-xs text-gray-400">${escapeHtml(unit)}</span>
                    <span class="${colorClass} text-sm font-medium flex items-center gap-1">
                        <i class="fas ${arrowIcon} text-xs"></i>
                        ${formatPercent(change)}
                    </span>
                </div>
            </div>
        `;
    });

    html += '</div>';
    element.innerHTML = html;
}

// ============================================================================
// INITIALISATION
// ============================================================================

document.addEventListener('DOMContentLoaded', async function() {
    console.log('[COMMODITIES] Initialisation de la page commodites v4.0');

    await waitForUtils();
    console.log('[COMMODITIES] Utils charges, demarrage chargement parallele');

    const statsElement = document.getElementById('commodities-stats');
    const preciousElement = document.getElementById('precious-metals-list');
    const energyElement = document.getElementById('energy-list');
    const industrialElement = document.getElementById('industrial-metals-list');
    const agriculturalElement = document.getElementById('agricultural-list');

    if (statsElement) showLoading(statsElement, 'Chargement statistiques...');
    if (preciousElement) showLoading(preciousElement, 'Chargement metaux precieux...');
    if (energyElement) showLoading(energyElement, 'Chargement energie...');
    if (industrialElement) showLoading(industrialElement, 'Chargement metaux industriels...');
    if (agriculturalElement) showLoading(agriculturalElement, 'Chargement matieres agricoles...');

    // Setup boutons de periode
    setupPeriodButtons();

    const startTime = performance.now();

    try {
        const [allData, preciousData, energyData, agriculturalData] = await Promise.all([
            fetchAPI(''),
            fetchAPI('/precious-metals'),
            fetchAPI('/energy'),
            fetchAPI('/agricultural')
        ]);

        const loadTime = Math.round(performance.now() - startTime);
        console.log(`[COMMODITIES] Chargement parallele termine en ${loadTime}ms`);

        const agriCount = (agriculturalData.success && agriculturalData.data) ? agriculturalData.data.length : 0;

        // Statistiques + metaux industriels
        if (allData.success) {
            renderCommoditiesStats(allData, agriCount);
            renderIndustrialMetals(allData);
            // Collecter toutes les commodites pour le dropdown
            if (allData.data) {
                allLoadedCommodities = [...allData.data];
            }
        } else {
            showError(statsElement, allData.error || 'Erreur statistiques');
            showError(industrialElement, allData.error || 'Erreur metaux industriels');
        }

        // Metaux precieux
        if (preciousData.success && preciousData.data) {
            renderCommodityCategory(preciousElement, preciousData.data, 'precious');
        } else {
            renderEmptyCategory(preciousElement, 'gem', 'Donnees metaux precieux non disponibles');
        }

        // Energie
        if (energyData.success && energyData.data) {
            renderCommodityCategory(energyElement, energyData.data, 'energy');
        } else {
            renderEmptyCategory(energyElement, 'bolt', 'Donnees energie non disponibles');
        }

        // Matieres agricoles
        if (agriculturalData.success && agriculturalData.data) {
            renderAgriculturalCommodities(agriculturalElement, agriculturalData.data);
            // Ajouter les commodites agricoles a la liste pour le dropdown
            allLoadedCommodities = [...allLoadedCommodities, ...agriculturalData.data];
            console.log(`[COMMODITIES] ${agriCount} matieres agricoles rendues`);
        } else {
            renderEmptyCategory(agriculturalElement, 'seedling', 'Donnees agricoles non disponibles');
        }

        // Peupler le dropdown avec toutes les commodites chartables
        populateDropdown(allLoadedCommodities);

    } catch (error) {
        console.error('[COMMODITIES] Erreur chargement:', error);
        showError(statsElement, error.message);
    }

    // Marchés à terme chinois (chargement indépendant — peut être plus lent)
    loadChineseFutures();
});
