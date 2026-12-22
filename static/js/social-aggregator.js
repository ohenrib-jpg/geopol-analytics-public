// static/js/social-aggregator.js — Veille Réseaux Sociaux v2.0

// ============================================================================
// SÉCURITÉ XSS
// ============================================================================
function escapeHtml(text) {
    if (text == null) return '';
    const div = document.createElement('div');
    div.textContent = String(text);
    return div.innerHTML;
}

// ============================================================================
// UTILITAIRES
// ============================================================================
function formatDateFR(dateStr) {
    if (!dateStr) return '—';
    try {
        const d = new Date(dateStr);
        if (isNaN(d)) return '—';
        return d.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
    } catch { return '—'; }
}

function formatRelative(dateStr) {
    if (!dateStr) return '—';
    try {
        const d = new Date(dateStr);
        const diff = (Date.now() - d.getTime()) / 1000;
        if (diff < 60) return 'il y a ' + Math.round(diff) + 's';
        if (diff < 3600) return 'il y a ' + Math.round(diff/60) + ' min';
        if (diff < 86400) return 'il y a ' + Math.round(diff/3600) + 'h';
        return 'il y a ' + Math.round(diff/86400) + 'j';
    } catch { return '—'; }
}

// Seuils Facteur Z v3.1 — alignés avec social_comparator_v3.py::_interpret_factor_z()
// Z ∈ [0, 1.0)   → Consensus      (vert)
// Z ∈ [1.0, 3.0) → Divergence     (jaune)
// Z ∈ [3.0, 6.0) → Dissonance     (orange)
// Z ∈ [6.0, 9.5) → Préoccupant    (rouge)
// Z ∈ [9.5,12.5) → Grave          (rouge foncé)   — ex. : Z ≈ 10.25
// Z ≥ 12.5        → Critique       (pourpre)       — ex. : conflit armé majeur
function fzClass(z) {
    const v = Math.abs(z || 0);
    if (v < 1.0)   return { badge: 'fz-consensus',    label: 'Consensus',    color: '#22c55e', arcColor: '#22c55e' };
    if (v < 3.0)   return { badge: 'fz-low',          label: 'Divergence',   color: '#f59e0b', arcColor: '#f59e0b' };
    if (v < 6.0)   return { badge: 'fz-medium',       label: 'Dissonance',   color: '#f97316', arcColor: '#f97316' };
    if (v < 9.5)   return { badge: 'fz-high',         label: 'Préoccupant',  color: '#ef4444', arcColor: '#ef4444' };
    if (v < 12.5)  return { badge: 'fz-severe',       label: 'Grave',        color: '#b91c1c', arcColor: '#b91c1c' };
    return                 { badge: 'fz-critical',     label: 'Critique',     color: '#7c3aed', arcColor: '#7c3aed' };
}

function srcBadgeHtml(sourceType) {
    const map = {
        mastodon:{ cls: 'src-bluesky', icon: 'fab fa-mastodon', label: 'Mastodon' },
        bluesky: { cls: 'src-bluesky', icon: 'fas fa-cloud', label: 'Bluesky' },
        reddit:  { cls: 'src-reddit',  icon: 'fab fa-reddit', label: 'Reddit' },
        youtube: { cls: 'src-youtube', icon: 'fab fa-youtube', label: 'YouTube' },
        nitter:  { cls: 'src-nitter',  icon: 'fab fa-twitter', label: 'X/Nitter' },
        telegram:{ cls: 'src-telegram', icon: 'fab fa-telegram', label: 'Telegram' },
        vkontakte:{ cls: 'src-vkontakte', icon: 'fab fa-vk', label: 'VK' },
        gab:      { cls: 'src-gab',       icon: 'fas fa-frog',  label: 'Gab' },
        weibo:    { cls: 'src-weibo',     icon: 'fab fa-weibo', label: 'Weibo' },
    };
    const m = map[sourceType] || { cls: 'src-nitter', icon: 'fas fa-globe', label: sourceType || '?' };
    return `<span class="src-badge ${m.cls}"><i class="${m.icon}"></i>${escapeHtml(m.label)}</span>`;
}

function sentimentBadge(type, score) {
    const map = {
        positive:         { cls: 'bg-green-100 text-green-700',   icon: 'fa-smile',            label: 'Positif' },
        negative:         { cls: 'bg-red-100 text-red-700',       icon: 'fa-frown',            label: 'Négatif' },
        neutral:          { cls: 'bg-gray-100 text-gray-600',     icon: 'fa-meh',              label: 'Neutre' },
        neutral_positive: { cls: 'bg-lime-100 text-lime-700',     icon: 'fa-meh-rolling-eyes', label: 'Neutre+' },
        neutral_negative: { cls: 'bg-orange-100 text-orange-700', icon: 'fa-meh',              label: 'Neutre−' },
    };
    const m = map[type] || map.neutral;
    const scoreStr = score != null ? ` (${Number(score).toFixed(2)})` : '';
    return `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${m.cls}">
        <i class="fas ${m.icon}"></i>${m.label}${escapeHtml(scoreStr)}</span>`;
}

// ============================================================================
// CHARTS
// ============================================================================
const _charts = {};

function destroyChart(id) {
    if (_charts[id]) { _charts[id].destroy(); delete _charts[id]; }
}

function renderDonut(canvasId, positive, negative, neutPos, neutNeg) {
    destroyChart(canvasId);
    const ctx = document.getElementById(canvasId);
    if (!ctx) return;
    _charts[canvasId] = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: ['Positifs', 'Neutre+', 'Neutre−', 'Négatifs'],
            datasets: [{
                data: [positive, neutPos, neutNeg, negative],
                backgroundColor: ['#22c55e', '#84cc16', '#f97316', '#ef4444'],
                borderWidth: 2, borderColor: '#fff'
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            cutout: '68%',
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: ctx => {
                            const total = ctx.dataset.data.reduce((a,b)=>a+b,0);
                            const pct = total > 0 ? ((ctx.parsed/total)*100).toFixed(1) : 0;
                            return ` ${ctx.parsed} posts (${pct}%)`;
                        }
                    }
                }
            }
        }
    });
    // Légende manuelle
    const legend = document.getElementById('donut-legend');
    if (legend) {
        const total = positive + neutPos + neutNeg + negative;
        legend.innerHTML = [
            ['#22c55e', 'Positifs',  positive,  'Sentiment clairement favorable'],
            ['#84cc16', 'Neutre+',   neutPos,   'Légèrement positif (RoBERTa)'],
            ['#f97316', 'Neutre−',   neutNeg,   'Légèrement négatif (RoBERTa)'],
            ['#ef4444', 'Négatifs',  negative,  'Sentiment clairement défavorable'],
        ].map(([c,l,v,tip]) => {
            const pct = total > 0 ? ((v/total)*100).toFixed(0) : 0;
            return `<span class="flex items-center gap-1" title="${tip}">
                <span style="background:${c}" class="w-2.5 h-2.5 rounded-full inline-block"></span>
                ${l}: <b>${v}</b> (${pct}%)
            </span>`;
        }).join('');
    }
}

function renderSentimentTimeline(canvasId, dailySentiment) {
    destroyChart(canvasId);
    const ctx = document.getElementById(canvasId);
    if (!ctx || !dailySentiment || !dailySentiment.length) return;

    const fmt = d => {
        try { return new Date(d.date).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' }); }
        catch { return d.date; }
    };
    const labels = dailySentiment.map(fmt);

    const mkDataset = (label, key, color) => ({
        label,
        data:                dailySentiment.map(d => d[key] || 0),
        borderColor:         color,
        backgroundColor:     color + '18',
        borderWidth:         1.5,
        pointRadius:         2,
        pointHoverRadius:    4,
        tension:             0.35,
        fill:                false,
    });

    _charts[canvasId] = new Chart(ctx, {
        type: 'line',
        data: {
            labels,
            datasets: [
                mkDataset('Positif',  'positive',         '#22c55e'),
                mkDataset('Neutre+',  'neutral_positive', '#84cc16'),
                mkDataset('Neutre−',  'neutral_negative', '#f97316'),
                mkDataset('Négatif',  'negative',         '#ef4444'),
            ]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: {
                    display: true,
                    position: 'bottom',
                    labels: {
                        boxWidth: 10,
                        boxHeight: 2,
                        padding: 6,
                        font: { size: 9 },
                        color: '#94a3b8',
                    }
                },
                tooltip: {
                    callbacks: {
                        label: c => ` ${c.dataset.label}: ${c.parsed.y} posts`
                    }
                }
            },
            scales: {
                x: {
                    grid:   { display: false },
                    ticks:  { font: { size: 8 }, color: '#cbd5e1', maxTicksLimit: 7 }
                },
                y: {
                    beginAtZero: true,
                    ticks:  { precision: 0, font: { size: 8 }, color: '#cbd5e1' },
                    grid:   { color: '#f1f5f9' }
                }
            }
        }
    });
}

function renderDailyChart(canvasId, dailyStats) {
    destroyChart(canvasId);
    const ctx = document.getElementById(canvasId);
    if (!ctx) return;
    const labels = dailyStats.map(d => {
        try { return new Date(d.date).toLocaleDateString('fr-FR', {day:'numeric',month:'short'}); }
        catch { return d.date; }
    });
    const values = dailyStats.map(d => d.count);
    _charts[canvasId] = new Chart(ctx, {
        type: 'bar',
        data: {
            labels,
            datasets: [{
                label: 'Posts',
                data: values,
                backgroundColor: 'rgba(99,102,241,0.6)',
                borderColor: '#6366f1',
                borderWidth: 1,
                borderRadius: 4
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: '#f1f5f9' } },
                x: { grid: { display: false } }
            }
        }
    });
}

function renderFactorZChart(canvasId, history) {
    destroyChart(canvasId);
    const ctx = document.getElementById(canvasId);
    if (!ctx || !history.length) return;

    const labels = history.map(h => {
        try { return new Date(h.timestamp).toLocaleDateString('fr-FR', {day:'numeric',month:'short'}); }
        catch { return ''; }
    }).reverse();
    const values = history.map(h => Math.abs(h.factor_z || 0)).reverse();
    const colors = values.map(v => {
        if (v < 1.0)  return '#22c55e';  // Consensus
        if (v < 3.0)  return '#f59e0b';  // Divergence
        if (v < 6.0)  return '#f97316';  // Dissonance
        if (v < 9.5)  return '#ef4444';  // Préoccupant
        if (v < 12.5) return '#b91c1c';  // Grave
        return '#7c3aed';                // Critique
    });

    _charts[canvasId] = new Chart(ctx, {
        type: 'line',
        data: {
            labels,
            datasets: [{
                label: 'Facteur Z',
                data: values,
                borderColor: '#a855f7',
                backgroundColor: 'rgba(168,85,247,0.08)',
                pointBackgroundColor: colors,
                pointBorderColor: '#fff',
                pointBorderWidth: 2,
                pointRadius: 5,
                fill: true,
                tension: 0.35
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
                y: { beginAtZero: true, grid: { color: '#f8fafc' },
                     ticks: { color: '#94a3b8', font: { size: 10 } } },
                x: { grid: { display: false },
                     ticks: { color: '#94a3b8', font: { size: 10 } } }
            }
        }
    });
}

// ============================================================================
// GAUGE FACTEUR Z
// ============================================================================
function updateFzGauge(value, prevValue) {
    const v = parseFloat(value) || 0;
    const absV = Math.abs(v);
    const info = fzClass(v);

    // Valeur texte
    const big = document.getElementById('fz-value-big');
    if (big) { big.textContent = absV.toFixed(2); big.style.color = info.color; }

    // Badge delta (variation inter-séances)
    const deltaEl = document.getElementById('fz-delta');
    if (deltaEl) {
        if (prevValue != null) {
            const delta = absV - Math.abs(parseFloat(prevValue) || 0);
            const sign = delta > 0 ? '▲' : delta < 0 ? '▼' : '—';
            const dColor = delta > 0 ? '#ef4444' : delta < 0 ? '#22c55e' : 'var(--dim)';
            deltaEl.innerHTML = '<span style="color:' + dColor + '">' + sign + ' ' + (delta > 0 ? '+' : '') + delta.toFixed(2) + '</span>';
        } else {
            deltaEl.textContent = '';
        }
    }

    // Badge
    const badge = document.getElementById('fz-badge');
    if (badge) {
        badge.textContent = info.label;
        badge.className = 'fz-badge ' + info.badge;
    }

    // Arc SVG — max visible à Z=15 (étalonnage v3.1)
    const maxZ = 15;
    const ratio = Math.min(absV / maxZ, 1);
    const arcLen = 220;
    const fill = document.getElementById('fz-arc-fill');
    if (fill) {
        fill.style.strokeDashoffset = arcLen * (1 - ratio);
        fill.style.stroke = info.arcColor;
    }

    // Aiguille — -90° = Z=0, +90° = Z=5
    const needle = document.getElementById('fz-needle');
    if (needle) {
        const angle = -90 + ratio * 180;
        needle.style.transform = `rotate(${angle}deg)`;
    }

    // KPI card
    const kpiZ = document.getElementById('kpi-factorz');
    if (kpiZ) { kpiZ.textContent = absV.toFixed(2); kpiZ.style.color = info.color; }
}

// ============================================================================
// MAIN DASHBOARD
// ============================================================================
const SocialDashboard = {
    _allPosts: [],
    _currentFilter: 'all',
    _postsOffset: 0,
    _postsPerPage: 30,
    _stats: null,
    _history: [],

    async init() {
        await Promise.all([
            this.loadStats(),
            this.loadHistory(),
            this.loadSources(),
            this.loadRecentPosts(),
        ]);
        this.renderDashboard();
        this.renderComparisonHistory();
    },

    // ── CHARGEMENT POSTS AU DÉMARRAGE ──
    async loadRecentPosts() {
        try {
            const r = await fetch('/api/social/posts?days=7&limit=100');
            const d = await r.json();
            if (d.success && d.posts.length > 0) {
                this._allPosts = d.posts;
                this._postsOffset = 0;
                this.renderPostsList();
                const badge = document.getElementById('posts-badge');
                if (badge) badge.textContent = d.count || d.posts.length;
            }
        } catch(e) { console.error('loadRecentPosts', e); }
    },

    showTab(name) {
        document.querySelectorAll('.tab-content').forEach(el => el.classList.add('hidden'));
        document.querySelectorAll('.social-tab-btn').forEach(btn => btn.classList.remove('active'));
        const tab = document.getElementById('tab-' + name);
        if (tab) tab.classList.remove('hidden');
        const btn = document.querySelector(`[data-tab="${name}"]`);
        if (btn) btn.classList.add('active');
    },

    // ── STATS ──
    async loadStats() {
        try {
            const r = await fetch('/api/social/statistics?days=7');
            const d = await r.json();
            if (d.success) this._stats = d.statistics;
        } catch(e) { console.error('stats', e); }
    },

    // ── HISTORIQUE FACTEUR Z ──
    async loadHistory() {
        try {
            const r = await fetch('/api/social/comparison-history?limit=20');
            const d = await r.json();
            if (d.success) this._history = d.history || [];
        } catch(e) { console.error('history', e); }
    },

    // ── SOURCES ──
    async loadSources() {
        try {
            const r = await fetch('/api/social/sources');
            const d = await r.json();
            if (d.success) this.renderSources(d.sources);
        } catch(e) { console.error('sources', e); }
    },

    // ── DASHBOARD PRINCIPAL ──
    renderDashboard() {
        const loading = document.getElementById('dashboard-loading');
        const content = document.getElementById('dashboard-content');
        if (loading) loading.classList.add('hidden');
        if (content) content.classList.remove('hidden');

        const stats = this._stats;
        if (!stats) return;

        const total   = stats.total_posts || 0;
        const pos     = stats.sentiment_distribution?.positive || 0;
        const neg     = stats.sentiment_distribution?.negative || 0;
        const neutPos = stats.sentiment_distribution?.neutral_positive || 0;
        const neutNeg = stats.sentiment_distribution?.neutral_negative || 0;
        const neu     = neutPos + neutNeg;

        // KPIs
        const set = (id, v) => { const el = document.getElementById(id); if(el) el.textContent = v; };
        set('kpi-total',    total);
        set('kpi-positive', pos);
        set('kpi-negative', neg);
        set('kpi-neutral',  neu);
        const pct = (n) => total > 0 ? (n/total*100).toFixed(0)+'%' : '0%';
        set('kpi-pos-pct', pct(pos));
        set('kpi-neg-pct', pct(neg));
        set('kpi-neu-pct', pct(neu));
        set('kpi-period',  (window.i18n && window.i18n.t) ? window.i18n.t('social.kpi_period_7d') : '7 derniers jours');

        // Facteur Z depuis historique (avec delta inter-séances)
        if (this._history.length > 0) {
            const prev = this._history.length > 1 ? this._history[1].factor_z : null;
            updateFzGauge(this._history[0].factor_z || 0, prev);
        } else {
            updateFzGauge(0);
        }

        // Donut
        setTimeout(() => renderDonut('chart-sentiment-donut', pos, neg, neutPos, neutNeg), 50);

        // Courbe évolution temporelle sentiments (sous le donut)
        setTimeout(() => renderSentimentTimeline('chart-sentiment-timeline', stats.daily_sentiment || []), 80);

        // Breakdown par source
        this.renderSourceBreakdown(stats.source_distribution || []);

        // Activité quotidienne
        setTimeout(() => renderDailyChart('chart-daily', stats.daily_stats || []), 100);

        // Facteur Z timeline
        setTimeout(() => renderFactorZChart('chart-factorz', this._history), 150);

        // Status des sources
        this.updateSourceStatus(stats.source_distribution || []);
    },

    renderSourceBreakdown(sources) {
        const el = document.getElementById('source-breakdown');
        if (!el) return;
        if (!sources.length) {
            el.innerHTML = '<p class="text-gray-400 text-sm text-center py-4">Aucune donnée</p>';
            return;
        }
        const total = sources.reduce((s, r) => s + r.count, 0);
        const colorMap = { mastodon: '#6364ff', bluesky: '#3b82f6', reddit: '#f97316', redlib: '#f97316', youtube: '#ef4444', nitter: '#22c55e', telegram: '#0088cc', vkontakte: '#4680C2', gab: '#21cf7a', weibo: '#E6162D' };
        el.innerHTML = sources.map(s => {
            const pct = total > 0 ? (s.count/total*100).toFixed(0) : 0;
            const c = colorMap[s.type] || '#94a3b8';
            return `
            <div>
              <div class="flex justify-between text-xs mb-1">
                <span class="text-gray-600 font-medium">${escapeHtml(s.source || s.type)}</span>
                <span class="text-gray-400">${s.count} (${pct}%)</span>
              </div>
              <div class="compare-bar-wrap">
                <div class="compare-bar-fill" style="width:${pct}%;background:${c}"></div>
              </div>
            </div>`;
        }).join('');
    },

    updateSourceStatus(sources) {
        const types = sources.map(s => s.type);
        const setStatus = (id, type) => {
            const el = document.getElementById(id);
            if (!el) return;
            const dot = el.querySelector('.status-dot');
            if (!dot) return;
            if (types.includes(type)) {
                dot.className = 'status-dot online';
            } else {
                dot.className = 'status-dot offline';
            }
        };
        setStatus('status-mastodon', 'mastodon');
        setStatus('status-reddit',   'reddit');
        // Redlib = proxy Reddit sans OAuth — même indicateur
        if (!types.includes('reddit') && types.includes('redlib')) {
            const el = document.getElementById('status-reddit');
            if (el) { const d = el.querySelector('.status-dot'); if (d) d.className = 'status-dot online'; }
        }
        setStatus('status-youtube',  'youtube');
    },

    // ── COLLECTE ASYNCHRONE ──
    async collectAll() {
        const btn = document.getElementById('btn-refresh-all');
        if (btn) { btn.disabled = true; btn.innerHTML = '<i class="fas fa-spinner fa-spin mr-2"></i>Démarrage…'; }

        const postsLoading = document.getElementById('posts-loading');
        if (postsLoading) postsLoading.classList.remove('hidden');
        const postsList = document.getElementById('posts-list');
        if (postsList) postsList.innerHTML = '';

        this._showCollectionProgress('Démarrage de la collecte…', 5);

        try {
            // 1) Démarrer la collecte en arrière-plan (202 immédiat)
            const r = await fetch('/api/social/fetch-posts', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ days: 1 })
            });
            const d = await r.json();

            if (!d.success) {
                this.showToast('Erreur démarrage : ' + (d.error || 'inconnue'), 'error');
                return;
            }

            // 2) Polling jusqu'à completion
            await this._pollCollection(d.job_id, btn);

        } catch(e) {
            this.showToast('Erreur réseau : ' + e.message, 'error');
        } finally {
            if (btn) { btn.disabled = false; btn.innerHTML = '<i class="fas fa-sync-alt mr-2"></i>Actualiser'; }
            if (postsLoading) postsLoading.classList.add('hidden');
            this._hideCollectionProgress();
        }
    },

    async _pollCollection(jobId, btn) {
        const PHASE = {
            fetching:  { label: 'Récupération des posts…', pct: 25 },
            analyzing: { label: 'Analyse RoBERTa (sentiment)…', pct: 65 },
            saving:    { label: 'Sauvegarde en base…', pct: 88 },
            done:      { label: 'Collecte terminée !', pct: 100 },
            error:     { label: 'Erreur…', pct: 0 },
        };

        let attempts = 0;
        const maxAttempts = 80; // ~4 min max (sources parallélisées, 2 min global timeout serveur)

        while (attempts < maxAttempts) {
            await new Promise(res => setTimeout(res, 3000));
            try {
                const r = await fetch(`/api/social/collection-status/${jobId}`);
                if (r.status === 404) {
                    this.showToast('Collecte perdue (redémarrage serveur) — relancer', 'warning');
                    return;
                }
                const d = await r.json();
                if (!d.success) break;

                const info  = PHASE[d.phase] || { label: 'En cours…', pct: 10 };
                const count = d.posts_fetched ? ` (${d.posts_fetched} posts récupérés)` : '';
                if (btn) btn.innerHTML = `<i class="fas fa-spinner fa-spin mr-2"></i>${info.label.replace('…','')}`;
                this._showCollectionProgress(info.label + count, info.pct);

                if (d.status === 'done') {
                    this._allPosts = d.sample_posts || [];
                    this._postsOffset = 0;
                    this.renderPostsList();
                    const badge = document.getElementById('posts-badge');
                    if (badge) badge.textContent = d.posts_count || 0;
                    await this.loadStats();
                    this.renderDashboard();
                    this.showToast(
                        `✅ ${d.posts_saved || 0} posts sauvegardés · ${d.posts_analyzed || 0} analysés par RoBERTa`,
                        'success'
                    );
                    return;
                }

                if (d.status === 'error') {
                    this.showToast('Erreur collecte : ' + (d.error || 'inconnue'), 'error');
                    return;
                }

            } catch(e) { /* retry silencieux */ }
            attempts++;
        }
        this.showToast('Timeout (> 4 min) — vérifier le serveur', 'error');
    },

    _showCollectionProgress(msg, pct) {
        let bar = document.getElementById('collection-progress');
        if (!bar) {
            bar = document.createElement('div');
            bar.id = 'collection-progress';
            bar.style.cssText = 'margin:6px 0 2px;padding:6px 10px;background:#1e293b;border-radius:8px;border:1px solid #334155;';
            bar.innerHTML = `
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
                <span id="cp-label" style="font-size:12px;color:#94a3b8;"></span>
                <span id="cp-pct" style="font-size:11px;color:#64748b;font-weight:600;"></span>
              </div>
              <div style="height:4px;background:#334155;border-radius:2px;overflow:hidden;">
                <div id="cp-fill" style="height:100%;background:linear-gradient(90deg,#3b82f6,#6366f1);border-radius:2px;transition:width 0.5s ease;width:0%;"></div>
              </div>`;
            // Insérer après le bouton Actualiser
            const btnEl = document.getElementById('btn-refresh-all');
            if (btnEl && btnEl.parentElement) btnEl.parentElement.insertBefore(bar, btnEl.nextSibling);
            else document.body.appendChild(bar);
        }
        bar.style.display = 'block';
        const lbl = document.getElementById('cp-label');
        const pctEl = document.getElementById('cp-pct');
        const fill = document.getElementById('cp-fill');
        if (lbl) lbl.textContent = msg;
        if (pctEl) pctEl.textContent = pct + '%';
        if (fill) fill.style.width = pct + '%';
    },

    _hideCollectionProgress() {
        const bar = document.getElementById('collection-progress');
        if (bar) bar.style.display = 'none';
    },

    // ── POSTS ──
    filterPosts(filter) {
        this._currentFilter = filter;
        this._postsOffset = 0;

        document.querySelectorAll('[id^="filter-"]').forEach(b => b.style.fontWeight = '');
        const btn = document.getElementById('filter-' + filter);
        if (btn) btn.style.fontWeight = '700';

        this.renderPostsList();
    },

    getFilteredPosts() {
        const f = this._currentFilter;
        return this._allPosts.filter(p => {
            if (f === 'all') return true;
            if (f === 'positive' || f === 'negative' || f === 'neutral') return p.sentiment_type === f;
            return p.source_type === f;
        });
    },

    renderPostsList() {
        const el = document.getElementById('posts-list');
        if (!el) return;

        const filtered = this.getFilteredPosts();
        const page = filtered.slice(0, this._postsOffset + this._postsPerPage);

        if (!page.length) {
            el.innerHTML = `
            <div class="text-center py-12 text-gray-400">
              <i class="fas fa-filter text-3xl mb-3 block"></i>
              <p class="font-medium">Aucun post correspondant</p>
              <p class="text-sm mt-1">Essayez un autre filtre ou lancez une collecte</p>
            </div>`;
            document.getElementById('posts-more')?.classList.add('hidden');
            return;
        }

        el.innerHTML = page.map(p => this.buildPostCard(p)).join('');

        const more = document.getElementById('posts-more');
        if (more) {
            if (filtered.length > this._postsOffset + this._postsPerPage) {
                more.classList.remove('hidden');
            } else {
                more.classList.add('hidden');
            }
        }
    },

    loadMorePosts() {
        this._postsOffset += this._postsPerPage;
        this.renderPostsList();
    },

    buildPostCard(post) {
        const title   = escapeHtml(post.title || '');
        const content = escapeHtml((post.content || '').replace(/<[^>]*>/g,'').substring(0, 200));
        const author  = escapeHtml(post.author || 'inconnu');
        const date    = formatRelative(post.pub_date);
        const link    = post.link ? `href="${escapeHtml(post.link)}" target="_blank" rel="noopener"` : '';
        const eng     = post.engagement || {};
        const engHtml = Object.entries(eng).filter(([,v]) => v > 0)
            .map(([k,v]) => `<span class="text-gray-400 text-xs"><i class="fas fa-${k === 'likes' ? 'heart' : k === 'reposts' ? 'retweet' : k === 'comments' ? 'comment' : k === 'upvotes' ? 'arrow-up' : 'star'} mr-0.5"></i>${v}</span>`)
            .join('');

        return `
        <div class="post-card">
          <div class="flex gap-3">
            <div class="sentiment-dot ${post.sentiment_type || 'neutral'} mt-1"></div>
            <div class="flex-1 min-w-0">
              <div class="flex items-start justify-between gap-2 mb-1">
                <p class="text-sm font-medium text-gray-800 leading-snug">${title}</p>
                <span class="text-xs text-gray-400 whitespace-nowrap shrink-0">${date}</span>
              </div>
              ${content !== title ? `<p class="text-xs text-gray-500 mb-2 leading-relaxed">${content}…</p>` : ''}
              <div class="flex items-center gap-2 flex-wrap">
                ${srcBadgeHtml(post.source_type)}
                ${sentimentBadge(post.sentiment_type, post.sentiment_score)}
                <span class="text-xs text-gray-400">@${author}</span>
                ${engHtml}
                ${link ? `<a ${link} class="ml-auto text-blue-400 hover:text-blue-600 text-xs"><i class="fas fa-external-link-alt"></i></a>` : ''}
              </div>
            </div>
          </div>
        </div>`;
    },

    // ── COMPARAISON ──
    async runComparison() {
        const loading = document.getElementById('comparison-loading');
        if (loading) loading.classList.remove('hidden');

        try {
            const daysEl = document.getElementById('compare-days');
            const days = daysEl ? parseInt(daysEl.value, 10) : 7;
            const r = await fetch('/api/social/compare', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ days })
            });
            const d = await r.json();

            if (d.success) {
                await this.loadHistory();
                this.renderComparisonHistory();
                if (this._history.length) {
                    const prev = this._history.length > 1 ? this._history[1].factor_z : null;
                    updateFzGauge(this._history[0].factor_z || 0, prev);
                }
                this.showToast('Analyse terminée', 'success');
            } else {
                this.showToast(d.error || 'Erreur comparaison', 'error');
            }
        } catch(e) {
            this.showToast('Erreur : ' + e.message, 'error');
        } finally {
            if (loading) loading.classList.add('hidden');
        }
    },

    renderComparisonHistory() {
        const el = document.getElementById('comparison-history-list');
        const lastEl = document.getElementById('comparison-last');

        if (!el || !this._history.length) {
            if (el) el.innerHTML = '<p class="text-gray-400 text-sm text-center py-6">Aucune analyse disponible — cliquez sur "Analyser maintenant"</p>';
            return;
        }

        // Dernière comparaison en vedette
        const last = this._history[0];
        if (lastEl) {
            const info = fzClass(last.factor_z || 0);
            lastEl.innerHTML = `
            <div class="rounded-xl border-2 p-5" style="border-color:${info.color}20;background:${info.color}08">
              <div class="flex items-center justify-between mb-4">
                <div>
                  <h4 class="font-bold text-gray-800 text-lg">Dernière analyse</h4>
                  <p class="text-xs text-gray-400">${formatDateFR(last.timestamp)}</p>
                </div>
                <div class="text-right">
                  <div class="text-3xl font-black" style="color:${info.color}">${Math.abs(last.factor_z||0).toFixed(2)}</div>
                  <span class="fz-badge ${info.badge}">${info.label}</span>
                </div>
              </div>
              <div class="grid grid-cols-3 gap-3 text-center">
                <div class="bg-white rounded-lg p-3">
                  <div class="text-xl font-bold text-blue-600">${last.rss_count || '—'}</div>
                  <div class="text-xs text-gray-500">Articles RSS</div>
                </div>
                <div class="bg-white rounded-lg p-3">
                  <div class="text-xl font-bold text-green-600">${last.social_count || '—'}</div>
                  <div class="text-xs text-gray-500">Posts Sociaux</div>
                </div>
                <div class="bg-white rounded-lg p-3">
                  <div class="text-sm font-semibold text-gray-700">${escapeHtml(last.interpretation || '—')}</div>
                  <div class="text-xs text-gray-500">Interprétation</div>
                </div>
              </div>
            </div>`;
        }

        // Liste historique
        el.innerHTML = this._history.map((h, i) => {
            if (i === 0) return ''; // déjà affiché en vedette
            const info = fzClass(h.factor_z || 0);
            return `
            <div class="flex items-center justify-between py-2 px-3 rounded-lg hover:bg-gray-50 transition">
              <div class="flex items-center gap-3">
                <div class="w-2 h-8 rounded-full" style="background:${info.color}"></div>
                <div>
                  <span class="text-sm font-medium text-gray-700">${formatDateFR(h.timestamp)}</span>
                  <div class="text-xs text-gray-400">${h.rss_count||0} RSS · ${h.social_count||0} Social</div>
                </div>
              </div>
              <div class="flex items-center gap-2">
                <span class="text-sm font-bold" style="color:${info.color}">${Math.abs(h.factor_z||0).toFixed(2)}</span>
                <span class="fz-badge ${info.badge}">${info.label}</span>
              </div>
            </div>`;
        }).join('');
    },

    // ── SOURCES CONFIG ──
    renderSources(sources) {
        const el = document.getElementById('sources-list');
        if (!el || !sources) return;

        const typeIcon = { bluesky:'fas fa-cloud', reddit:'fab fa-reddit', redlib:'fab fa-reddit', youtube_api:'fab fa-youtube', nitter:'fab fa-twitter', telegram:'fab fa-telegram', vkontakte:'fab fa-vk', gab:'fas fa-frog', weibo:'fab fa-weibo' };
        const typeColor = { bluesky:'text-blue-600', reddit:'text-orange-500', redlib:'text-orange-500', youtube_api:'text-red-600', nitter:'text-gray-500', telegram:'text-blue-500', vkontakte:'text-blue-600', gab:'text-green-500', weibo:'text-red-600' };

        el.innerHTML = sources.map(s => {
            const icon = typeIcon[s.type] || 'fas fa-globe';
            const color = typeColor[s.type] || 'text-gray-500';
            const cfg = s.config || {};
            const detail = s.type === 'bluesky' ? `Requêtes: ${(cfg.queries||[]).slice(0,2).join(', ')}…`
                : s.type === 'redlib' ? `r/${cfg.subreddit || '?'} · sort: ${cfg.sort||'hot'} (Redlib)`
                : s.type === 'reddit' ? `${cfg.url || ''} · sort: ${cfg.sort||'hot'}`
                : s.type === 'youtube_api' ? `${cfg.max_videos||20} vidéos · ${cfg.max_comments_per_video||50} commentaires`
                : '';

            return `
            <div class="flex items-center justify-between p-4 bg-white rounded-xl border border-gray-100 shadow-sm">
              <div class="flex items-center gap-3">
                <div class="w-9 h-9 rounded-full bg-gray-50 flex items-center justify-center">
                  <i class="${icon} ${color}"></i>
                </div>
                <div>
                  <p class="font-medium text-gray-800 text-sm">${escapeHtml(s.name)}</p>
                  <p class="text-xs text-gray-400">${escapeHtml(detail)}</p>
                </div>
              </div>
              <div class="flex items-center gap-2">
                <span class="text-xs px-2 py-1 rounded-full ${s.enabled ? 'bg-green-50 text-green-700' : 'bg-gray-100 text-gray-400'}">
                  ${s.enabled ? '✓ Actif' : '✗ Inactif'}
                </span>
              </div>
            </div>`;
        }).join('');
    },

    // ── MODAL FACTEUR Z ──
    showFzModal() {
        const m = document.getElementById('fz-modal');
        if (m) m.classList.add('active');
    },

    closeFzModal() {
        const m = document.getElementById('fz-modal');
        if (m) m.classList.remove('active');
    },

    // ── TOAST ──
    showToast(msg, type = 'info') {
        let container = document.getElementById('toast-container');
        if (!container) {
            container = document.createElement('div');
            container.id = 'toast-container';
            container.style.cssText = 'position:fixed;bottom:1.5rem;right:1.5rem;z-index:9999;display:flex;flex-direction:column;gap:0.5rem;';
            document.body.appendChild(container);
        }
        const colors = { success:'bg-green-600', error:'bg-red-600', info:'bg-blue-600' };
        const icons  = { success:'fa-check-circle', error:'fa-exclamation-circle', info:'fa-info-circle' };
        const toast = document.createElement('div');
        toast.className = `${colors[type]||colors.info} text-white px-4 py-2.5 rounded-lg shadow-lg flex items-center gap-2 text-sm`;
        toast.innerHTML = `<i class="fas ${icons[type]||icons.info}"></i>${escapeHtml(msg)}`;
        container.appendChild(toast);
        setTimeout(() => toast.remove(), 4000);
    },
};

// Fermer modal en cliquant en dehors
document.addEventListener('DOMContentLoaded', () => {
    const fzModal = document.getElementById('fz-modal');
    if (fzModal) {
        fzModal.addEventListener('click', e => {
            if (e.target === fzModal) SocialDashboard.closeFzModal();
        });
    }
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape') SocialDashboard.closeFzModal();
    });
});

// Compatibilité legacy (autres parties du code qui utilisent SocialAggregatorManager)
const SocialAggregatorManager = {
    fetchRecentPosts: () => SocialDashboard.collectAll(),
    loadTopThemes:    () => SocialDashboard.showTab('dashboard'),
    compareWithRSS:   () => { SocialDashboard.showTab('comparaison'); SocialDashboard.runComparison(); },
    loadStatistics:   () => SocialDashboard.loadStats().then(() => SocialDashboard.renderDashboard()),
};
window.SocialAggregatorManager = SocialAggregatorManager;
window.SocialDashboard = SocialDashboard;
