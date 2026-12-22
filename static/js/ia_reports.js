// static/js/ia_reports.js - Rapports IA automatiques + consultation
// Auto-generation sur timer, persistance serveur, consultation pour tous.
// Generation personnalisee : uniquement /ia-analysis (utilisateurs enregistres).
// v2 — boutons FR/EN cote-a-cote

// ============================================================================
// CONFIGURATION DES RAPPORTS
// ============================================================================
const IA_REPORTS_CONFIG = {
    'eco-strategic': {
        label: '📈 Éco & Stratégie',
        interval: 14400, // 4 heures
        schedule: '4x/j',
        query: "Rapport économique et stratégique intégré : marchés, commodités, dépendances, restrictions export, chaînes causales cross-domaines.",
        domain: 'eco-strategic',
        charts: ['market_indices', 'commodities_evolution', 'fear_greed_gauge', 'snapshot_indices', 'snapshot_commodities', 'facteur_z_table', 'quant_lab_summary']
    },
    'geo-security': {
        label: '🌍 Géopol & Sécurité',
        interval: 43200, // 12 heures
        schedule: '2x/j',
        query: "Rapport géopolitique et sécuritaire intégré : conflits, menaces cyber, sanctions, diplomatie, trajectoires et chaînes causales.",
        domain: 'geo-security',
        charts: ['sentiment_timeline', 'theme_distribution', 'sentiment_distribution', 'fear_greed_gauge']
    }
};

// Cle localStorage pour horodatage de derniere generation
const IA_REPORTS_TS_KEY = 'geopol_ia_reports_ts_v2';

// ============================================================================
// UTILITAIRES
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

function formatTime(seconds) {
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = Math.floor(seconds % 60);
    return `${h.toString().padStart(2, '0')}:${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
}

// ============================================================================
// HORODATAGE LOCAL (seulement les timestamps, pas le contenu)
// ============================================================================
class IaReportsTimestamps {
    static get() {
        try {
            const raw = localStorage.getItem(IA_REPORTS_TS_KEY);
            return raw ? JSON.parse(raw) : {};
        } catch (e) { return {}; }
    }
    static set(data) {
        try { localStorage.setItem(IA_REPORTS_TS_KEY, JSON.stringify(data)); } catch (e) {}
    }
    static getLastTime(reportType) {
        return this.get()[reportType] || null;
    }
    static setLastTime(reportType, ts) {
        const d = this.get();
        d[reportType] = ts || Date.now();
        this.set(d);
    }
}

// ============================================================================
// MANAGER PRINCIPAL
// ============================================================================
class IaReportsManager {
    static timers = {};
    static _generating = new Set();
    // Metadonnees serveur (disponibilite + date) — chargees au init
    static serverMeta = {};

    static init() {
        console.log('[IA Reports] Init — auto-generation + consultation serveur');
        this.fetchServerMeta();   // charger l'etat serveur (rapports existants)
        this.startAllTimers();
        this.attachClickHandlers();
        this.checkPendingReports();
    }

    // -----------------------------------------------------------------
    // Chargement des metadonnees serveur (quels rapports sont disponibles)
    // -----------------------------------------------------------------
    static async fetchServerMeta() {
        try {
            const resp = await fetch('/api/ia/last-reports');
            if (!resp.ok) return;
            const data = await resp.json();
            if (data.success && data.reports) {
                this.serverMeta = data.reports;
                // Si le serveur a un rapport plus recent que notre timestamp local,
                // synchroniser pour eviter une re-generation inutile
                Object.keys(IA_REPORTS_CONFIG).forEach(rt => {
                    const info = this.serverMeta[rt];
                    if (info && info.available && info.generated_at) {
                        const serverTs = new Date(info.generated_at).getTime();
                        const localTs = IaReportsTimestamps.getLastTime(rt);
                        if (!localTs || serverTs > localTs) {
                            IaReportsTimestamps.setLastTime(rt, serverTs);
                        }
                    }
                });
                // Mettre a jour les badges de disponibilite EN
                this._updateLangBadges();
            }
        } catch (err) {
            console.warn('[IA Reports] Erreur chargement meta serveur:', err.message);
        }
    }

    // -----------------------------------------------------------------
    // Badges de disponibilite langue sur les boutons
    // -----------------------------------------------------------------
    static _updateLangBadges() {
        Object.keys(IA_REPORTS_CONFIG).forEach(rt => {
            const meta = this.serverMeta[rt];
            if (!meta) return;
            const langs = meta.langs || [];
            const hasEn = langs.includes('en');
            const hasFr = meta.available;
            // Bouton FR
            const frBtn = document.querySelector(`.ia-report-btn[data-report="${rt}"][data-lang="fr"]`);
            if (frBtn) {
                frBtn.classList.toggle('report-available', !!hasFr);
                frBtn.style.opacity = hasFr ? '1' : '0.5';
            }
            // Bouton EN
            const enBtn = document.querySelector(`.ia-report-btn[data-report="${rt}"][data-lang="en"]`);
            if (enBtn) {
                enBtn.classList.toggle('report-available', hasEn);
                enBtn.style.opacity = hasEn ? '1' : '0.5';
            }
        });
    }

    // -----------------------------------------------------------------
    // Timers / Countdown — sur les .ia-report-row
    // -----------------------------------------------------------------
    static startAllTimers() {
        Object.keys(IA_REPORTS_CONFIG).forEach(rt => this.startTimer(rt));
    }

    static startTimer(reportType) {
        if (this.timers[reportType]) clearInterval(this.timers[reportType]);

        const update = () => {
            const config = IA_REPORTS_CONFIG[reportType];
            const serverGenAt = this.serverMeta[reportType]?.generated_at;
            const lastTime = serverGenAt
                ? new Date(serverGenAt).getTime()
                : IaReportsTimestamps.getLastTime(reportType);
            const now = Date.now();
            const elapsed = lastTime ? Math.floor((now - lastTime) / 1000) : config.interval;
            const remaining = Math.max(0, config.interval - elapsed);

            this.updateTimerUI(reportType, remaining, config.interval);
        };

        update();
        this.timers[reportType] = setInterval(update, 1000);
    }

    static updateTimerUI(reportType, remainingSeconds, totalSeconds) {
        // Chercher le .ia-report-row parent (nouvelle structure)
        const row = document.querySelector(`.ia-report-row[data-report="${reportType}"]`);
        if (!row) return;

        const timerEl = row.querySelector('.ia-report-timer');
        const progressBar = row.querySelector('.ia-report-progress-bar');
        const statusEl = row.querySelector('.ia-report-status');

        const hasServerReport = this.serverMeta[reportType]?.available;
        const langs = this.serverMeta[reportType]?.langs || [];
        const hasEn = langs.includes('en');

        if (this._generating.has(reportType)) {
            if (timerEl) timerEl.textContent = '...';
            if (progressBar) progressBar.style.width = '100%';
            if (statusEl) {
                statusEl.textContent = 'Génération en cours...';
                statusEl.style.color = 'var(--warning)';
            }
        } else if (remainingSeconds > 0) {
            if (timerEl) timerEl.textContent = formatTime(remainingSeconds);
            const pct = 100 - (remainingSeconds / totalSeconds * 100);
            if (progressBar) progressBar.style.width = `${pct}%`;
            if (statusEl) {
                if (hasServerReport) {
                    const meta = this.serverMeta[reportType];
                    const curLang = typeof window.i18n?.currentLang === 'function' ? window.i18n.currentLang() : (window.i18n?.currentLang || 'fr');
                    const locale = curLang === 'fr' ? 'fr-FR' : 'en-GB';
                    const dateStr = meta.generated_at
                        ? new Date(meta.generated_at).toLocaleString(locale, { day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit' })
                        : '';
                    const frLabel = 'FR';
                    const enLabel = hasEn ? ' + EN' : '';
                    statusEl.textContent = dateStr ? `${frLabel}${enLabel} — ${dateStr}` : `${frLabel}${enLabel}`;
                    statusEl.style.color = 'var(--accent)';
                } else {
                    const curLang = typeof window.i18n?.currentLang === 'function' ? window.i18n.currentLang() : (window.i18n?.currentLang || 'fr');
                    statusEl.textContent = curLang === 'fr' ? 'Prochaine génération...' : 'Next generation...';
                    statusEl.style.color = 'var(--dim)';
                }
            }
        } else {
            if (timerEl) timerEl.textContent = IA_REPORTS_CONFIG[reportType].schedule;
            if (progressBar) progressBar.style.width = '100%';
            if (statusEl) {
                if (hasServerReport) {
                    const curLang = typeof window.i18n?.currentLang === 'function' ? window.i18n.currentLang() : (window.i18n?.currentLang || 'fr');
                    statusEl.textContent = curLang === 'fr' ? 'Rapport disponible' : 'Report available';
                    statusEl.style.color = 'var(--accent)';
                } else {
                    const curLang = typeof window.i18n?.currentLang === 'function' ? window.i18n.currentLang() : (window.i18n?.currentLang || 'fr');
                    statusEl.textContent = curLang === 'fr' ? 'Génération serveur imminente...' : 'Server generation imminent...';
                    statusEl.style.color = 'var(--dim)';
                }
            }
        }
    }

    // -----------------------------------------------------------------
    // Auto-generation async : POST -> task_id -> poll GET /api/ia/task/<id>
    // -----------------------------------------------------------------
    static async triggerReportGeneration(reportType) {
        if (this._generating.has(reportType)) return;
        this._generating.add(reportType);
        console.log(`[IA] Génération async rapport ${reportType}`);

        const config = IA_REPORTS_CONFIG[reportType];

        try {
            const launchResp = await fetch('/api/ia/analyze', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    query: config.query,
                    domain: config.domain,
                    use_rag: true,
                    deep_analysis: true,
                    charts: config.charts,
                    provider: 'openrouter',
                    model: 'auto'
                })
            });
            if (!launchResp.ok) throw new Error('HTTP ' + launchResp.status);
            const launchData = await launchResp.json();

            if (launchData.html_content !== undefined) {
                if (!launchData.success && !launchData.html_content)
                    throw new Error(launchData.error || 'Erreur inconnue');
                this._onReportSuccess(reportType, launchData);
                return;
            }

            const taskId = launchData.task_id;
            if (!taskId) throw new Error('Pas de task_id dans la réponse');
            console.log(`[IA] Tâche lancée task_id=${taskId} — polling...`);

            const MAX_POLLS = 60;
            for (let i = 0; i < MAX_POLLS; i++) {
                await new Promise(r => setTimeout(r, 5000));
                let pollData;
                try {
                    const pollResp = await fetch(`/api/ia/task/${taskId}`);
                    if (!pollResp.ok) continue;
                    pollData = await pollResp.json();
                } catch (_) { continue; }

                const st = pollData.status;
                if (st === 'success') {
                    this._onReportSuccess(reportType, pollData);
                    return;
                }
                if (st === 'error') {
                    throw new Error(pollData.error || 'Erreur tâche Celery');
                }
            }
            throw new Error('Timeout polling (5 min)');

        } catch (error) {
            console.warn(`[IA] Échec rapport ${reportType}: ${error.message}`);
            const retryTs = Date.now() - (config.interval - 1800) * 1000;
            IaReportsTimestamps.setLastTime(reportType, retryTs);
        } finally {
            this._generating.delete(reportType);
        }
    }

    static _onReportSuccess(reportType, data) {
        IaReportsTimestamps.setLastTime(reportType);
        this.serverMeta[reportType] = {
            available: true,
            generated_at: new Date().toISOString(),
            model: data.model || 'openrouter',
            articles_used: data.articles_used || 0,
            rag_docs: data.rag_docs || 0,
            langs: ['fr']  // FR vient d'etre genere, EN suivra via Celery
        };
        this._updateLangBadges();
        console.log(`Rapport ${reportType} généré — model=${data.model} articles=${data.articles_used}`);
        // Rafraichir les meta apres 30s pour capter la traduction EN
        setTimeout(() => this.fetchServerMeta(), 30000);
    }

    // -----------------------------------------------------------------
    // Click -> consultation du dernier rapport (FR ou EN selon le bouton)
    // -----------------------------------------------------------------
    static attachClickHandlers() {
        document.addEventListener('click', (e) => {
            const btn = e.target.closest('.ia-report-btn');
            if (!btn) return;
            const reportType = btn.getAttribute('data-report');
            const lang = btn.getAttribute('data-lang') || (typeof window.i18n?.currentLang === 'function' ? window.i18n.currentLang() : (window.i18n?.currentLang || 'en'));
            if (!reportType) return;

            // Ouvrir le rapport dans la langue demandee
            if (this.serverMeta[reportType]?.available) {
                this.openReport(reportType, lang);
            } else {
                // Feedback visuel si rapport pas encore disponible
                const row = document.querySelector(`.ia-report-row[data-report="${reportType}"]`);
                const statusEl = row ? row.querySelector('.ia-report-status') : null;
                if (statusEl) {
                    const curLang = typeof window.i18n?.currentLang === 'function' ? window.i18n.currentLang() : (window.i18n?.currentLang || 'fr');
                    statusEl.textContent = curLang === 'fr'
                        ? 'Rapport non encore généré — prochaine génération automatique en cours...'
                        : 'Report not yet generated — next automatic generation pending...';
                    statusEl.style.color = '#ff9800';
                    setTimeout(() => { statusEl.style.color = 'var(--dim)'; }, 4000);
                }
            }
        });
    }

    static async openReport(reportType, lang = 'en') {
        try {
            const resp = await fetch(`/api/ia/last-report/${reportType}?lang=${lang}`);
            if (!resp.ok) throw new Error('HTTP ' + resp.status);
            const data = await resp.json();
            if (!data.success || !data.html_content) {
                throw new Error(data.error || 'Rapport vide');
            }
            // Si la langue servie differe de la langue demandee, traduction en cours
            if (data.lang && data.lang !== lang) {
                data._translating = true;
            }
            data._requestedLang = lang;
            this.openReportModal(reportType, data);
        } catch (err) {
            console.warn('[IA Reports] Erreur lecture rapport:', err.message);
        }
    }

    // -----------------------------------------------------------------
    // Modal d'affichage
    // -----------------------------------------------------------------
    static openReportModal(reportType, reportData) {
        const config = IA_REPORTS_CONFIG[reportType];
        const lang = reportData._requestedLang || 'fr';

        let modal = document.getElementById('ia-report-modal');
        if (!modal) {
            modal = this.createModal();
            document.body.appendChild(modal);
        }

        const langBadge = lang === 'en' ? ' (EN)' : ' (FR)';
        modal.querySelector('.modal-title').textContent = config.label + langBadge;

        // Bandeau traduction en cours si la langue servie differe de la langue demandee
        let translatingBanner = '';
        if (reportData._translating) {
            const servedLang = (reportData.lang || 'en').toUpperCase();
            const wantedLang = lang.toUpperCase();
            translatingBanner = '<div style="background:rgba(255,180,50,.15);border:1px solid rgba(255,180,50,.3);border-radius:6px;padding:6px 12px;margin-bottom:10px;font-size:11px;color:#ffb432">'
              + `<i class="fas fa-language"></i> ${wantedLang} translation in progress. Showing ${servedLang} version.`
              + '</div>';
        }
        modal.querySelector('.modal-body').innerHTML = translatingBanner + reportData.html_content;

        const locale = lang === 'fr' ? 'fr-FR' : 'en-GB';
        const genDate = reportData.generated_at
            ? new Date(reportData.generated_at).toLocaleString(locale)
            : '—';
        const pool = reportData.articles_pool && reportData.articles_pool > (reportData.articles_used || 0)
            ? ` / ${reportData.articles_pool}` : '';
        modal.querySelector('.modal-meta').innerHTML = safeHTML`
            <div style="display:flex;gap:12px;font-size:11px;color:var(--dim)">
                <span>Domaine: ${reportData.domain || config.domain}</span>
                <span>Articles lus: ${(reportData.articles_used || 0) + pool}</span>
                <span>RAG docs: ${reportData.rag_docs || 0}</span>
                <span>${genDate}</span>
                <span style="margin-left:auto;font-weight:600">${lang.toUpperCase()}</span>
            </div>
        `;

        modal.dataset.currentReport = reportType;
        modal.dataset.currentLang = lang;
        // Identifiant du rapport archivé (page permanente + impression PDF) : absent pour une version traduite à la volée
        modal.dataset.archiveId = reportData.archive_id ? String(reportData.archive_id) : '';
        const archiveLink = modal.querySelector('.modal-archive-link');
        if (archiveLink) {
            archiveLink.href = reportData.archive_id ? `/rapport/${reportData.archive_id}` : '/rapports';
            const label = (window.i18n && window.i18n.t) ? window.i18n.t('reports_archive.link') : '';
            archiveLink.textContent = (label && label !== 'reports_archive.link') ? label : 'Archives des rapports →';
        }
        modal.style.display = 'flex';
    }

    static createModal() {
        const modal = document.createElement('div');
        modal.id = 'ia-report-modal';
        modal.className = 'modal-overlay';
        modal.innerHTML = `
            <div class="modal-content" style="max-width:980px;max-height:92vh;display:flex;flex-direction:column">
                <div class="modal-header">
                    <h3 class="modal-title"></h3>
                    <button class="modal-close" onclick="IaReportsManager.closeModal()">&times;</button>
                </div>
                <div class="modal-meta" style="padding:8px 16px;background:rgba(0,0,0,.2);border-bottom:1px solid var(--border);font-size:11px"></div>
                <div class="modal-body" style="flex:1;overflow-y:auto;padding:16px"></div>
                <div class="modal-footer" style="padding:12px 16px;border-top:1px solid var(--border);display:flex;justify-content:space-between">
                    <button class="btn-emma" onclick="IaReportsManager.exportReportPdf()" style="font-size:11px;padding:4px 12px">⬇ Exporter PDF</button>
                    <a class="modal-archive-link" href="/rapports" style="font-size:11px;align-self:center;color:var(--accent)">Archives des rapports →</a>
                    <button class="btn-emma" onclick="IaReportsManager.closeModal()" style="font-size:11px;padding:4px 12px">Fermer</button>
                </div>
            </div>
        `;
        modal.style.cssText = `
            position:fixed; top:0; left:0; width:100%; height:100%;
            background:rgba(0,0,0,0.85); backdrop-filter:blur(4px);
            z-index:9999; display:none; align-items:center; justify-content:center;
        `;
        modal.querySelector('.modal-content').style.cssText = `
            background:var(--bg); border:1px solid var(--border);
            border-radius:var(--radius2); width:100%; max-width:980px;
            max-height:92vh; display:flex; flex-direction:column;
            box-shadow:0 20px 60px rgba(0,0,0,0.5);
        `;
        return modal;
    }

    static closeModal() {
        const modal = document.getElementById('ia-report-modal');
        if (modal) modal.style.display = 'none';
    }

    static exportReportPdf() {
        const modal = document.getElementById('ia-report-modal');
        if (!modal) return;
        const lang = modal.dataset.currentLang || 'fr';
        const archiveId = modal.dataset.archiveId || '';
        const title = modal.querySelector('.modal-title').textContent;
        if (!window.GeopolReportPrint) {
            alert('Export PDF indisponible : rechargez la page.');
            return;
        }
        // Rapport archivé : PDF du serveur (/rapport/<id>.pdf ; repli : impression de la page du rapport).
        // Sinon (version traduite à la volée) : impression locale du document affiché.
        const doc = modal.querySelector('.modal-body .gp-report');
        GeopolReportPrint.print({
            archiveId: archiveId,
            html: doc ? doc.outerHTML : modal.querySelector('.modal-body').innerHTML,
            title: 'GEOPOL — ' + title + ' — ' + new Date().toISOString().slice(0, 10),
            lang: lang
        });
    }

    // -----------------------------------------------------------------
    // Pending reports au demarrage
    // -----------------------------------------------------------------
    static checkPendingReports() {
        this.fetchServerMeta();
    }

    static refreshAll() {
        Object.keys(this.timers).forEach(rt => clearInterval(this.timers[rt]));
        this.timers = {};
        this.fetchServerMeta();
        this.startAllTimers();
        console.log('[IA Reports] Rafraîchi');
    }
}

// ============================================================================
// FONCTIONS GLOBALES
// ============================================================================
function refreshIaReports() {
    IaReportsManager.refreshAll();
}

document.addEventListener('DOMContentLoaded', () => {
    if (document.querySelector('.ia-report-btn') || document.querySelector('.ia-report-row')) {
        IaReportsManager.init();
    }
});
