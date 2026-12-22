// static/js/dashboard.js - VERSION ENRICHIE (Stacked bars, filtres, tableau académique)


// ============================================================================
// SÉCURITÉ : ÉCHAPPEMENT HTML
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

// ============================================================================
// COULEURS SENTIMENTS (constantes réutilisées partout)
// ============================================================================
const SENTIMENT_COLORS = {
    positive:         { bg: '#10B981', bgAlpha: 'rgba(16, 185, 129, 0.8)',  label: 'Positif' },
    neutral_positive: { bg: '#60A5FA', bgAlpha: 'rgba(96, 165, 250, 0.8)',  label: 'N. Positif' },
    neutral_negative: { bg: '#FBBF24', bgAlpha: 'rgba(251, 191, 36, 0.8)', label: 'N. Négatif' },
    negative:         { bg: '#EF4444', bgAlpha: 'rgba(239, 68, 68, 0.8)',  label: 'Négatif' }
};

const SENTIMENT_KEYS = ['positive', 'neutral_positive', 'neutral_negative', 'negative'];

class DashboardManager {
    static charts = {
        sentiment: null,
        theme: null,
        timeline: null
    };

    // État des filtres timeline
    static _selectedThemes = null; // null = tous
    static _themeStats = null;
    static _debounceTimer = null;
    static _sortColumn = null;
    static _sortAsc = true;

    static async loadDashboardData() {
        try {
            console.log('📊 Chargement des données dashboard...');
            const data = await ApiClient.get('/api/stats');
            console.log('📊 Données dashboard reçues:', data);

            if (!data.success) {
                console.error('❌ Erreur API stats:', data.error);
                this.showError('Erreur lors du chargement des statistiques');
                return;
            }

            this._themeStats = data.theme_stats;

            this.updateStatsCards(data);
            this.createCharts(data);
            this.buildThemeSentimentPanel(data.theme_stats);
            this.buildThemeFilters(data.theme_stats);
            this.buildAcademicTable(data.theme_stats);
            this.buildMethodologyNote(data);

            // Ne pas recharger la timeline si les filtres sont actifs
            // (la timeline est déjà gérée par createCharts → createTimelineChart)
        } catch (error) {
            console.error('❌ Erreur chargement dashboard:', error);
            this.showError('Impossible de charger le dashboard');
        }
    }

    static updateStatsCards(data) {
        const elements = {
            'statTotalArticles': data.total_articles || 0,
            'statPositiveArticles': data.sentiment_distribution?.positive || 0,
            'statNegativeArticles': data.sentiment_distribution?.negative || 0,
            'statActiveThemes': Object.keys(data.theme_stats || {}).length
        };

        Object.entries(elements).forEach(([id, value]) => {
            const element = document.getElementById(id);
            if (element) {
                element.textContent = value;
                element.classList.add('pulse-animation');
                setTimeout(() => element.classList.remove('pulse-animation'), 1000);
            }
        });
    }

    static createCharts(data) {
        this.createSentimentChart(data.sentiment_distribution);
        this.createThemeChart(data.theme_stats);
        this.createTimelineChart(data.timeline_data);
    }

    // ========================================================================
    // DOUGHNUT — Distribution globale des sentiments
    // ========================================================================
    static createSentimentChart(sentimentData) {
        const ctx = document.getElementById('sentimentChart');
        if (!ctx) return;

        try {
            if (Chart.getChart(ctx)) Chart.getChart(ctx).destroy();

            const labels = ['Positif', 'Neutre Positif', 'Neutre Négatif', 'Négatif'];
            const dataValues = [
                sentimentData?.positive || 0,
                sentimentData?.neutral_positive || 0,
                sentimentData?.neutral_negative || 0,
                sentimentData?.negative || 0
            ];
            const total = dataValues.reduce((a, b) => a + b, 0);

            if (total === 0) {
                ctx.parentElement.innerHTML = '<div class="flex items-center justify-center h-80 text-gray-500"><div class="text-center"><i class="fas fa-chart-pie text-4xl mb-3"></i><p>Aucune donnée de sentiment disponible</p></div></div>';
                return;
            }

            this.charts.sentiment = new Chart(ctx, {
                type: 'doughnut',
                data: {
                    labels: labels,
                    datasets: [{
                        data: dataValues,
                        backgroundColor: ['#10B981', '#60A5FA', '#FBBF24', '#EF4444'],
                        borderWidth: 2,
                        borderColor: '#FFFFFF'
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: {
                            position: 'bottom',
                            labels: { padding: 20, usePointStyle: true, font: { size: 12 } }
                        },
                        tooltip: {
                            callbacks: {
                                label: function (context) {
                                    const value = context.parsed || 0;
                                    const pct = total > 0 ? ((value / total) * 100).toFixed(1) : 0;
                                    return `${context.label}: ${value} (${pct}%)`;
                                }
                            }
                        }
                    }
                }
            });
        } catch (error) {
            console.error('❌ Erreur création graphique sentiment:', error);
        }
    }

    // ========================================================================
    // STACKED BAR — Articles par thème ventilés par sentiment
    // ========================================================================
    static createThemeChart(themeData) {
        const ctx = document.getElementById('themeChart');
        if (!ctx) return;

        try {
            if (Chart.getChart(ctx)) Chart.getChart(ctx).destroy();

            if (!themeData || Object.keys(themeData).length === 0) {
                ctx.parentElement.innerHTML = '<div class="flex items-center justify-center h-80 text-gray-500"><div class="text-center"><i class="fas fa-chart-bar text-4xl mb-3"></i><p>Aucun article analysé par thème</p></div></div>';
                return;
            }

            const themes = Object.entries(themeData)
                .filter(([_, d]) => d.article_count > 0)
                .sort((a, b) => b[1].article_count - a[1].article_count)
                .slice(0, 10);

            if (themes.length === 0) {
                ctx.parentElement.innerHTML = '<div class="flex items-center justify-center h-80 text-gray-500"><div class="text-center"><i class="fas fa-chart-bar text-4xl mb-3"></i><p>Aucun article associé aux thèmes</p></div></div>';
                return;
            }

            const labels = themes.map(([_, d]) => d.name);

            // 4 datasets empilés
            const datasets = SENTIMENT_KEYS.map(key => ({
                label: SENTIMENT_COLORS[key].label,
                data: themes.map(([_, d]) => d.sentiment ? (d.sentiment[key] || 0) : 0),
                backgroundColor: SENTIMENT_COLORS[key].bgAlpha,
                borderWidth: 0,
                borderRadius: 2
            }));

            this.charts.theme = new Chart(ctx, {
                type: 'bar',
                data: { labels, datasets },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: {
                            position: 'top',
                            labels: { usePointStyle: true, padding: 12, font: { size: 11 } }
                        },
                        tooltip: {
                            callbacks: {
                                afterBody: function(context) {
                                    const idx = context[0].dataIndex;
                                    const theme = themes[idx][1];
                                    const total = theme.article_count || 1;
                                    const s = theme.sentiment || {};
                                    const lines = SENTIMENT_KEYS.map(k => {
                                        const v = s[k] || 0;
                                        const pct = ((v / total) * 100).toFixed(1);
                                        return `  ${SENTIMENT_COLORS[k].label}: ${v} (${pct}%)`;
                                    });
                                    lines.push(`  Total: ${total}`);
                                    return lines;
                                }
                            }
                        }
                    },
                    scales: {
                        x: {
                            stacked: true,
                            ticks: { maxRotation: 45, minRotation: 45 }
                        },
                        y: {
                            stacked: true,
                            beginAtZero: true,
                            ticks: { precision: 0 },
                            title: { display: true, text: "Nombre d'articles" }
                        }
                    }
                }
            });
        } catch (error) {
            console.error('❌ Erreur création graphique thèmes:', error);
        }
    }

    // ========================================================================
    // PANEL DISTRIBUTION CATÉGORIELLE PAR THÈME
    // ========================================================================
    static buildThemeSentimentPanel(themeStats) {
        const container = document.getElementById('themeSentimentPanel');
        if (!container) return;

        if (!themeStats || Object.keys(themeStats).length === 0) {
            container.innerHTML = '<p class="text-gray-500 text-sm text-center py-4">Aucune donnée disponible</p>';
            return;
        }

        const themes = Object.entries(themeStats)
            .filter(([_, d]) => d.article_count > 0)
            .sort((a, b) => b[1].article_count - a[1].article_count)
            .slice(0, 10);

        if (themes.length === 0) {
            container.innerHTML = '<p class="text-gray-500 text-sm text-center py-4">Aucun thème avec articles</p>';
            return;
        }

        container.innerHTML = themes.map(([id, data]) => {
            const s = data.sentiment || {};
            const total = (s.positive || 0) + (s.neutral_positive || 0) + (s.neutral_negative || 0) + (s.negative || 0);
            if (total === 0) return '';

            const pcts = {};
            SENTIMENT_KEYS.forEach(k => { pcts[k] = ((s[k] || 0) / total * 100).toFixed(1); });
            const polarisation = (((s.positive || 0) + (s.negative || 0)) / total).toFixed(2);
            const polPct = Math.round(polarisation * 100);
            const scoreStr = data.avg_roberta_score != null ? data.avg_roberta_score.toFixed(2) : '—';
            const color = escapeHtml(data.color || '#6366f1');
            const name = escapeHtml(data.name || id);

            return `
                <div class="py-3 border-b border-gray-100 last:border-0">
                    <div class="flex items-center justify-between mb-2">
                        <div class="flex items-center gap-2">
                            <span class="w-3 h-3 rounded-full inline-block flex-shrink-0" style="background:${color}"></span>
                            <span class="font-medium text-sm text-gray-800">${name}</span>
                            <span class="text-xs text-gray-400">(${total} art.)</span>
                        </div>
                        <div class="flex items-center gap-3 text-xs">
                            <span class="text-gray-500" title="Score RoBERTa moyen">Score: ${scoreStr}</span>
                            <span class="px-1.5 py-0.5 rounded text-white text-xs" style="background:${polPct > 60 ? '#EF4444' : polPct > 40 ? '#FBBF24' : '#10B981'}" title="Polarisation = (pos+neg)/total">Pol. ${polarisation}</span>
                        </div>
                    </div>
                    <div class="flex h-4 rounded-full overflow-hidden bg-gray-100">
                        <div style="width:${pcts.positive}%;background:#10B981" title="Positif ${pcts.positive}%"></div>
                        <div style="width:${pcts.neutral_positive}%;background:#60A5FA" title="N.Pos ${pcts.neutral_positive}%"></div>
                        <div style="width:${pcts.neutral_negative}%;background:#FBBF24" title="N.Nég ${pcts.neutral_negative}%"></div>
                        <div style="width:${pcts.negative}%;background:#EF4444" title="Négatif ${pcts.negative}%"></div>
                    </div>
                    <div class="flex justify-between mt-1 text-xs text-gray-500">
                        <span style="color:#10B981">${pcts.positive}%</span>
                        <span style="color:#60A5FA">${pcts.neutral_positive}%</span>
                        <span style="color:#FBBF24">${pcts.neutral_negative}%</span>
                        <span style="color:#EF4444">${pcts.negative}%</span>
                    </div>
                </div>
            `;
        }).join('');
    }

    // ========================================================================
    // FILTRES TIMELINE PAR THÈMES
    // ========================================================================
    static buildThemeFilters(themeStats) {
        const container = document.getElementById('themeTimelineFilters');
        if (!container) return;

        if (!themeStats || Object.keys(themeStats).length === 0) {
            container.innerHTML = '';
            return;
        }

        const activeThemes = Object.entries(themeStats)
            .filter(([_, d]) => d.article_count > 0)
            .sort((a, b) => b[1].article_count - a[1].article_count);

        if (activeThemes.length === 0) {
            container.innerHTML = '';
            return;
        }

        // Initialiser _selectedThemes si null (tous cochés par défaut)
        if (this._selectedThemes === null) {
            this._selectedThemes = new Set(activeThemes.map(([id]) => id));
        }

        // Mettre à jour les thèmes disponibles (refresh 30s)
        const currentIds = new Set(activeThemes.map(([id]) => id));
        // Retirer les thèmes qui n'existent plus
        for (const id of this._selectedThemes) {
            if (!currentIds.has(id)) this._selectedThemes.delete(id);
        }
        // Ajouter les nouveaux thèmes (cochés par défaut)
        for (const id of currentIds) {
            if (!this._selectedThemes.has(id) && !this._previousThemeIds) {
                this._selectedThemes.add(id);
            }
        }
        this._previousThemeIds = currentIds;

        const allChecked = this._selectedThemes.size === activeThemes.length;

        let html = '<div class="flex flex-wrap items-center gap-2">';
        html += `<button onclick="DashboardManager.selectAllThemes(true)" class="px-2 py-1 text-xs rounded ${allChecked ? 'bg-blue-600 text-white' : 'bg-gray-200 text-gray-700'} hover:opacity-80 transition">Tous</button>`;
        html += `<button onclick="DashboardManager.selectAllThemes(false)" class="px-2 py-1 text-xs rounded ${this._selectedThemes.size === 0 ? 'bg-blue-600 text-white' : 'bg-gray-200 text-gray-700'} hover:opacity-80 transition">Aucun</button>`;
        html += '<span class="mx-1 text-gray-300">|</span>';

        activeThemes.forEach(([id, data]) => {
            const checked = this._selectedThemes.has(id) ? 'checked' : '';
            const color = escapeHtml(data.color || '#6366f1');
            const name = escapeHtml(data.name || id);
            html += `
                <label class="inline-flex items-center gap-1 cursor-pointer text-xs bg-gray-50 border border-gray-200 rounded-lg px-2 py-1 hover:bg-gray-100 transition select-none">
                    <input type="checkbox" ${checked} value="${escapeHtml(id)}" onchange="DashboardManager.onThemeFilterChange()" class="theme-filter-cb rounded text-blue-600 w-3 h-3">
                    <span class="w-2 h-2 rounded-full inline-block" style="background:${color}"></span>
                    <span class="text-gray-700">${name}</span>
                    <span class="text-gray-400">(${data.article_count})</span>
                </label>
            `;
        });
        html += '</div>';
        container.innerHTML = html;
    }

    static selectAllThemes(selectAll) {
        const checkboxes = document.querySelectorAll('.theme-filter-cb');
        if (selectAll) {
            this._selectedThemes = new Set();
            checkboxes.forEach(cb => {
                cb.checked = true;
                this._selectedThemes.add(cb.value);
            });
        } else {
            this._selectedThemes = new Set();
            checkboxes.forEach(cb => { cb.checked = false; });
        }
        this._debouncedTimelineReload();
    }

    static onThemeFilterChange() {
        const checkboxes = document.querySelectorAll('.theme-filter-cb');
        this._selectedThemes = new Set();
        checkboxes.forEach(cb => {
            if (cb.checked) this._selectedThemes.add(cb.value);
        });
        this._debouncedTimelineReload();
    }

    static _debouncedTimelineReload() {
        if (this._debounceTimer) clearTimeout(this._debounceTimer);
        this._debounceTimer = setTimeout(() => {
            this._reloadTimelineFiltered();
        }, 300);
    }

    static async _reloadTimelineFiltered() {
        const allThemes = this._themeStats ? Object.entries(this._themeStats).filter(([_, d]) => d.article_count > 0) : [];
        const allIds = new Set(allThemes.map(([id]) => id));
        const allSelected = this._selectedThemes.size === allIds.size &&
            [...this._selectedThemes].every(id => allIds.has(id));

        let timelineData = null;
        try {
            if (allSelected || this._selectedThemes.size === 0) {
                // Tous sélectionnés ou aucun → timeline globale
                const response = await ApiClient.get('/api/stats/timeline');
                timelineData = response.timeline;
            } else {
                const themesParam = [...this._selectedThemes].join(',');
                const response = await ApiClient.get(`/api/stats/timeline/themes?themes=${encodeURIComponent(themesParam)}`);
                timelineData = response.timeline;
            }
        } catch (error) {
            console.error('❌ Erreur rechargement timeline filtrée:', error);
        }
        this.createTimelineChart(timelineData);
    }

    // ========================================================================
    // TIMELINE — Évolution temporelle
    // ========================================================================
    static destroyTimelineChart() {
        try {
            const ctx = document.getElementById('timelineChart');
            if (!ctx) return;
            const existingChart = Chart.getChart(ctx);
            if (existingChart) {
                existingChart.destroy();
                this.charts.timeline = null;
            }
        } catch (error) {
            console.warn('⚠️ Erreur destruction timeline:', error);
        }
    }

    static async createTimelineChart(timelineData) {
        try {
            this.destroyTimelineChart();

            if (!timelineData) {
                try {
                    const response = await ApiClient.get('/api/stats/timeline');
                    timelineData = response.timeline;
                } catch (error) {
                    console.error('❌ Erreur récupération timeline:', error);
                    timelineData = null;
                }
            }

            const ctx = document.getElementById('timelineChart');
            if (!ctx) return;

            if (!timelineData || timelineData.length === 0) {
                ctx.parentElement.innerHTML =
                    '<div class="flex items-center justify-center h-96 text-gray-500">' +
                        '<div class="text-center">' +
                            '<i class="fas fa-chart-line text-4xl mb-3"></i>' +
                            '<p>Données d\'évolution temporelle non disponibles</p>' +
                            '<p class="text-sm mt-2">L\'historique s\'enrichira au fil des analyses</p>' +
                        '</div>' +
                    '</div>';
                return;
            }

            const labels = timelineData.map(d => {
                const date = new Date(d.date);
                return date.toLocaleDateString('fr-FR', { day: '2-digit', month: '2-digit' });
            });

            const positiveData = timelineData.map(d => d.positive || 0);
            const neutralPositiveData = timelineData.map(d => d.neutral_positive || 0);
            const neutralNegativeData = timelineData.map(d => d.neutral_negative || 0);
            const negativeData = timelineData.map(d => d.negative || 0);

            const allData = [...positiveData, ...neutralPositiveData, ...neutralNegativeData, ...negativeData];
            const maxValue = Math.max(...allData);
            const stepSize = this.calculateOptimalStepSize(maxValue);

            this.charts.timeline = new Chart(ctx, {
                type: 'line',
                data: {
                    labels: labels,
                    datasets: [
                        {
                            label: 'Positif',
                            data: positiveData,
                            borderColor: '#10B981',
                            backgroundColor: 'rgba(16, 185, 129, 0.1)',
                            tension: 0.4, fill: true, borderWidth: 2
                        },
                        {
                            label: 'Neutre Positif',
                            data: neutralPositiveData,
                            borderColor: '#60A5FA',
                            backgroundColor: 'rgba(96, 165, 250, 0.1)',
                            tension: 0.4, fill: true, borderWidth: 2
                        },
                        {
                            label: 'Neutre Négatif',
                            data: neutralNegativeData,
                            borderColor: '#FBBF24',
                            backgroundColor: 'rgba(251, 191, 36, 0.1)',
                            tension: 0.4, fill: true, borderWidth: 2
                        },
                        {
                            label: 'Négatif',
                            data: negativeData,
                            borderColor: '#EF4444',
                            backgroundColor: 'rgba(239, 68, 68, 0.1)',
                            tension: 0.4, fill: true, borderWidth: 2
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: { mode: 'index', intersect: false },
                    plugins: {
                        legend: {
                            position: 'top',
                            labels: { usePointStyle: true, padding: 15, font: { size: 12 } }
                        },
                        tooltip: {
                            callbacks: {
                                label: function(context) {
                                    const value = context.parsed.y || 0;
                                    return `${context.dataset.label}: ${value} article${value !== 1 ? 's' : ''}`;
                                }
                            }
                        }
                    },
                    scales: {
                        x: {
                            grid: { display: false },
                            title: { display: true, text: 'Date', font: { size: 12 } }
                        },
                        y: {
                            beginAtZero: true,
                            grid: { borderDash: [4, 4] },
                            ticks: { stepSize, precision: 0 },
                            title: { display: true, text: "Nombre d'articles", font: { size: 12 } }
                        }
                    }
                }
            });
        } catch (error) {
            console.error('❌ Erreur création graphique timeline:', error);
        }
    }

    // ========================================================================
    // TABLEAU RÉCAPITULATIF ACADÉMIQUE
    // ========================================================================
    static buildAcademicTable(themeStats) {
        const container = document.getElementById('academicTable');
        if (!container) return;

        if (!themeStats || Object.keys(themeStats).length === 0) {
            container.innerHTML = '<p class="text-gray-500 text-sm text-center py-4">Aucune donnée disponible</p>';
            return;
        }

        let rows = Object.entries(themeStats)
            .filter(([_, d]) => d.article_count > 0)
            .map(([id, data]) => {
                const s = data.sentiment || {};
                const total = (s.positive || 0) + (s.neutral_positive || 0) + (s.neutral_negative || 0) + (s.negative || 0);
                const pct = (k) => total > 0 ? ((s[k] || 0) / total * 100).toFixed(1) : '0.0';
                const polarisation = total > 0 ? (((s.positive || 0) + (s.negative || 0)) / total) : 0;
                return {
                    id,
                    name: data.name || id,
                    color: data.color || '#6366f1',
                    count: data.article_count,
                    posPct: parseFloat(pct('positive')),
                    nposPct: parseFloat(pct('neutral_positive')),
                    nnegPct: parseFloat(pct('neutral_negative')),
                    negPct: parseFloat(pct('negative')),
                    polarisation,
                    avgScore: data.avg_roberta_score
                };
            });

        // Tri
        if (this._sortColumn) {
            rows.sort((a, b) => {
                let va = a[this._sortColumn], vb = b[this._sortColumn];
                if (typeof va === 'string') { va = va.toLowerCase(); vb = (vb || '').toLowerCase(); }
                if (va == null) va = -Infinity;
                if (vb == null) vb = -Infinity;
                return this._sortAsc ? (va > vb ? 1 : -1) : (va < vb ? 1 : -1);
            });
        } else {
            rows.sort((a, b) => b.count - a.count);
        }

        const sortIcon = (col) => {
            if (this._sortColumn !== col) return '<i class="fas fa-sort text-gray-300 ml-1"></i>';
            return this._sortAsc
                ? '<i class="fas fa-sort-up text-blue-500 ml-1"></i>'
                : '<i class="fas fa-sort-down text-blue-500 ml-1"></i>';
        };

        const cols = [
            { key: 'rank', label: '#', sortable: false },
            { key: 'name', label: 'Thème' },
            { key: 'count', label: 'Articles' },
            { key: 'posPct', label: 'Pos%' },
            { key: 'nposPct', label: 'N.Pos%' },
            { key: 'nnegPct', label: 'N.Nég%' },
            { key: 'negPct', label: 'Nég%' },
            { key: 'polarisation', label: 'Polar.' },
            { key: 'avgScore', label: 'Score' }
        ];

        let html = '<div class="overflow-x-auto"><table class="w-full text-sm text-left">';
        html += '<thead class="text-xs text-gray-600 uppercase bg-gray-50 border-b"><tr>';
        cols.forEach(c => {
            if (c.sortable === false) {
                html += `<th class="px-3 py-3">${c.label}</th>`;
            } else {
                html += `<th class="px-3 py-3 cursor-pointer hover:bg-gray-100 select-none" onclick="DashboardManager.sortTable('${c.key}')">${c.label}${sortIcon(c.key)}</th>`;
            }
        });
        html += '</tr></thead><tbody>';

        rows.forEach((r, i) => {
            const polBar = Math.round(r.polarisation * 10);
            const polStr = '■'.repeat(polBar) + '□'.repeat(10 - polBar);
            const scoreStr = r.avgScore != null ? r.avgScore.toFixed(2) : '—';
            html += `<tr class="border-b hover:bg-gray-50 transition">
                <td class="px-3 py-2 text-gray-400 font-mono">${i + 1}</td>
                <td class="px-3 py-2 font-medium text-gray-800">
                    <span class="inline-block w-2.5 h-2.5 rounded-full mr-2" style="background:${escapeHtml(r.color)}"></span>${escapeHtml(r.name)}
                </td>
                <td class="px-3 py-2 font-semibold">${r.count}</td>
                <td class="px-3 py-2" style="color:#10B981">${r.posPct}%</td>
                <td class="px-3 py-2" style="color:#60A5FA">${r.nposPct}%</td>
                <td class="px-3 py-2" style="color:#FBBF24">${r.nnegPct}%</td>
                <td class="px-3 py-2" style="color:#EF4444">${r.negPct}%</td>
                <td class="px-3 py-2 font-mono text-xs" title="Polarisation: ${r.polarisation.toFixed(2)}">${r.polarisation.toFixed(2)} <span class="text-gray-400">${polStr}</span></td>
                <td class="px-3 py-2 font-mono">${scoreStr}</td>
            </tr>`;
        });

        html += '</tbody></table></div>';
        container.innerHTML = html;
    }

    static sortTable(column) {
        if (this._sortColumn === column) {
            this._sortAsc = !this._sortAsc;
        } else {
            this._sortColumn = column;
            this._sortAsc = true;
        }
        if (this._themeStats) this.buildAcademicTable(this._themeStats);
    }

    // ========================================================================
    // NOTE MÉTHODOLOGIQUE
    // ========================================================================
    static buildMethodologyNote(data) {
        const container = document.getElementById('methodologyNote');
        if (!container) return;

        const mu = data.model_usage || {};
        const total = data.total_articles || 0;
        const analyzed = (mu.roberta || 0) + (mu.traditional || 0);
        const notAnalyzed = total - analyzed;
        const avgScore = mu.avg_roberta_score ? mu.avg_roberta_score.toFixed(4) : '—';

        container.innerHTML = `
            <div class="text-sm text-gray-700 space-y-3">
                <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div>
                        <h4 class="font-semibold text-gray-800 mb-1">Modèle de classification</h4>
                        <p class="text-gray-600"><code class="bg-gray-100 px-1 rounded text-xs">cardiffnlp/twitter-roberta-base-sentiment-latest</code></p>
                        <p class="text-gray-500 text-xs mt-1">Fine-tuné sur ~124M tweets, adapté à l'analyse de sentiment multilingue.</p>
                    </div>
                    <div>
                        <h4 class="font-semibold text-gray-800 mb-1">Seuils de classification</h4>
                        <ul class="text-xs text-gray-600 space-y-0.5">
                            <li><span class="inline-block w-2 h-2 rounded-full bg-green-500 mr-1"></span><strong>Positif :</strong> score &gt; 0.3</li>
                            <li><span class="inline-block w-2 h-2 rounded-full bg-blue-400 mr-1"></span><strong>Neutre Positif :</strong> 0.05 &le; score &le; 0.3</li>
                            <li><span class="inline-block w-2 h-2 rounded-full bg-yellow-400 mr-1"></span><strong>Neutre Négatif :</strong> -0.3 &le; score &le; -0.05</li>
                            <li><span class="inline-block w-2 h-2 rounded-full bg-red-500 mr-1"></span><strong>Négatif :</strong> score &lt; -0.3</li>
                        </ul>
                    </div>
                </div>
                <div class="border-t border-gray-200 pt-3 mt-3">
                    <div class="grid grid-cols-2 md:grid-cols-4 gap-3 text-center">
                        <div>
                            <p class="text-lg font-bold text-gray-800">${total}</p>
                            <p class="text-xs text-gray-500">Articles totaux</p>
                        </div>
                        <div>
                            <p class="text-lg font-bold text-blue-600">${mu.roberta || 0}</p>
                            <p class="text-xs text-gray-500">Analysés RoBERTa</p>
                        </div>
                        <div>
                            <p class="text-lg font-bold text-gray-600">${mu.traditional || 0}</p>
                            <p class="text-xs text-gray-500">Analyse traditionnelle</p>
                        </div>
                        <div>
                            <p class="text-lg font-bold ${notAnalyzed > 0 ? 'text-orange-500' : 'text-green-600'}">${notAnalyzed}</p>
                            <p class="text-xs text-gray-500">Non analysés</p>
                        </div>
                    </div>
                    <p class="text-xs text-gray-500 mt-2 text-center">Score de confiance moyen RoBERTa : <strong>${avgScore}</strong></p>
                </div>
                <div class="border-t border-gray-200 pt-3 mt-3">
                    <p class="text-xs text-gray-500"><strong>Indice de polarisation :</strong> (positif + négatif) / total. Proche de 1 = opinions tranchées. Proche de 0 = tonalité neutre dominante.</p>
                </div>
            </div>
        `;
    }

    // ========================================================================
    // UTILITAIRES
    // ========================================================================
    static calculateOptimalStepSize(maxValue) {
        if (maxValue <= 10) return 1;
        if (maxValue <= 20) return 2;
        if (maxValue <= 50) return 5;
        if (maxValue <= 100) return 10;
        if (maxValue <= 200) return 20;
        if (maxValue <= 500) return 50;
        return Math.ceil(maxValue / 10);
    }

    static showError(message) {
        console.error('🚨', message);
        const notification = document.createElement('div');
        notification.className = 'fixed top-4 right-4 bg-red-500 text-white p-4 rounded-lg shadow-lg z-50';
        notification.innerHTML = safeHTML`
            <div class="flex items-center">
                <i class="fas fa-exclamation-triangle mr-2"></i>
                <span>${message}</span>
            </div>
        `;
        document.body.appendChild(notification);
        setTimeout(() => notification.remove(), 5000);
    }

    static refreshDashboard() {
        console.log('🔄 Rafraîchissement du dashboard...');
        this.loadDashboardData();
    }

    static destroyAllCharts() {
        Object.values(this.charts).forEach(chart => {
            if (chart) chart.destroy();
        });
        this.charts = { sentiment: null, theme: null, timeline: null };
    }
}

// Initialisation
document.addEventListener('DOMContentLoaded', function () {
    console.log('✅ DashboardManager initialisation...');

    if (document.getElementById('sentimentChart')) {
        window.DashboardManager = DashboardManager;

        DashboardManager.loadDashboardData();

        const refreshInterval = setInterval(() => DashboardManager.loadDashboardData(), 30000);

        const refreshBtn = document.createElement('button');
        refreshBtn.className = 'fixed bottom-4 right-4 bg-blue-500 text-white p-3 rounded-full shadow-lg z-40 hover:bg-blue-600 transition duration-200';
        refreshBtn.innerHTML = '<i class="fas fa-sync-alt"></i>';
        refreshBtn.title = 'Rafraîchir le dashboard';
        refreshBtn.onclick = () => DashboardManager.refreshDashboard();
        document.body.appendChild(refreshBtn);

        window.addEventListener('beforeunload', () => {
            DashboardManager.destroyAllCharts();
            clearInterval(refreshInterval);
        });
    }
});
