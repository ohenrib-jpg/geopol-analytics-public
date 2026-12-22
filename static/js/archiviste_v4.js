// Archiviste v5 — Frontend JavaScript
// Une seule recherche : les bases du système répondent d'abord (actualité, documents,
// chaînes causales), puis les archives externes s'ajoutent à mesure que chaque source
// répond (flux NDJSON). Toutes les recherches sont mémorisées côté serveur.

// ============================================================================
// SECURITE : ECHAPPEMENT HTML
// ============================================================================

function escapeHtml(text) {
    if (typeof text !== 'string') return String(text == null ? '' : text);
    var d = document.createElement('div');
    d.textContent = text;
    return d.innerHTML;
}

function stripTags(html) {
    if (!html) return '';
    if (typeof html !== 'string') return String(html);
    var t = document.createElement('div');
    t.innerHTML = html;
    return (t.textContent || t.innerText || '').trim();
}

// ============================================================================
// CLASSE PRINCIPALE
// ============================================================================

var ArchivisteV5 = (function() {

    var BASE = '/archiviste-v4';
    var _map = null;
    var _mapLayer = null;
    var _countryCenters = null;     // promesse {ISO2: [lat, lon]}
    var _chart = null;
    var _fast = null;               // réponse temporal-query
    var _archives = null;           // état des archives externes de la recherche en cours
    var _previous = [];             // recherches antérieures de la même requête
    var _activeTab = 'all';
    var _themesData = null;
    var _searchSeq = 0;             // une réponse d'une recherche remplacée est ignorée
    var _archiveAbort = null;

    var SOURCE_LABELS = {
        google_custom_search: 'Google', wayback_machine: 'Internet Archive',
        chronicling_america: 'Chronicling America', europeana_newspapers: 'Europeana',
        wikidata_events: 'Wikidata', dbpedia_events: 'DBpedia', energy_history_owid: 'OWID Énergie',
        nber: 'NBER', imf_elibrary: 'FMI', herodote: 'Hérodote', persee: 'Persée'
    };
    var STATUS_LABELS = { ok: 'résultats', empty: 'aucun résultat', timeout: 'délai dépassé',
                          error: 'erreur', pending: 'en cours' };

    function fmtYear(y) {
        var n = parseInt(y, 10);
        if (isNaN(n)) return '';
        return n < 0 ? (-n) + ' av. J.-C.' : String(n);
    }

    function fmtDate(iso) {
        if (!iso) return '';
        var d = new Date(String(iso).replace(' ', 'T'));
        return isNaN(d) ? String(iso).slice(0, 10) : d.toLocaleDateString('fr-FR');
    }

    // ── Init ──────────────────────────────────────────────────

    function init() {
        loadPeriods();
        loadThemes();
        loadStats();
        setupEvents();
    }

    function setupEvents() {
        var input = document.getElementById('av5Query');
        var btn = document.getElementById('av5SearchBtn');
        if (input) input.addEventListener('keydown', function(e) {
            if (e.key === 'Enter') { e.preventDefault(); doSearch(); }
        });
        if (btn) btn.addEventListener('click', doSearch);

        document.querySelectorAll('.av5-tab').forEach(function(t) {
            t.addEventListener('click', function() { switchTab(t.dataset.tab); });
        });
        document.querySelectorAll('.av5-ctx-btn').forEach(function(b) {
            b.addEventListener('click', function() { switchContext(b.dataset.ctx); });
        });

        var memToggle = document.getElementById('av5MemoryToggle');
        if (memToggle) memToggle.addEventListener('click', toggleMemory);
        var memBtn = document.getElementById('av5MemoryBtn');
        if (memBtn) memBtn.addEventListener('click', showMemoryStats);
        var srcBtn = document.getElementById('av5SourcesBtn');
        if (srcBtn) srcBtn.addEventListener('click', showSourcesStatus);
    }

    // ── Filtres ───────────────────────────────────────────────

    function loadPeriods() {
        fetch(BASE + '/api/periods').then(function(r) { return r.json(); }).then(function(d) {
            if (!d.success) return;
            var sel = document.getElementById('av5Period');
            if (!sel) return;
            // Groupes par société (cycles de Turchin, dynasties chinoises) ; un cycle,
            // puis ses phases en retrait
            var groups = {};
            var order = [];
            Object.entries(d.periods).forEach(function(e) {
                var key = e[0], p = e[1];
                var society = p.society || 'Autres périodes';
                if (!groups[society]) { groups[society] = []; order.push(society); }
                groups[society].push([key, p]);
            });
            order.forEach(function(society) {
                var og = document.createElement('optgroup');
                og.label = society;
                groups[society].forEach(function(kp) {
                    var opt = document.createElement('option');
                    opt.value = kp[0];
                    opt.textContent = (kp[1].phase ? ' ↳ ' : '') + kp[1].name;
                    if (kp[1].reference) opt.title = kp[1].reference + (kp[1].description ? ' — ' + kp[1].description : '');
                    og.appendChild(opt);
                });
                sel.appendChild(og);
            });
        }).catch(function() {});
    }

    function loadThemes() {
        fetch(BASE + '/api/themes').then(function(r) { return r.json(); }).then(function(d) {
            if (!d.success) return;
            _themesData = d.themes;
            var sel = document.getElementById('av5Theme');
            if (!sel) return;
            d.themes.forEach(function(t) {
                var opt = document.createElement('option');
                opt.value = t.id;
                opt.textContent = t.name;
                sel.appendChild(opt);
            });
        }).catch(function() {});
    }

    function loadStats() {
        fetch(BASE + '/api/memory-stats').then(function(r) { return r.json(); }).then(function(d) {
            if (!d.success) return;
            var s = d.stats || {};
            var ie = d.intelligence_engine || {};
            setBadge('av5StatDocs', ie.total_documents || s.total_articles || 0, 'documents');
            setBadge('av5StatChains', ie.total_chains || 0, 'chaînes causales');
        }).catch(function() {});

        fetch(BASE + '/api/sources/status').then(function(r) { return r.json(); }).then(function(d) {
            if (!d.success) return;
            if (d.tested_sources) setBadge('av5StatSources', (d.active_sources || 0) + '/' + (d.total_sources || 0),
                                           'sources ont répondu');
            else setBadge('av5StatSources', d.total_sources || 0, 'sources (non encore interrogées)');
        }).catch(function() {});
    }

    function setBadge(id, value, label) {
        var el = document.getElementById(id);
        if (!el) return;
        var icon = el.querySelector('i');
        el.innerHTML = (icon ? '<i class="' + icon.className + '"></i> ' : '') +
            '<strong>' + escapeHtml(String(value)) + '</strong> ' + escapeHtml(label);
    }

    // ── Recherche ─────────────────────────────────────────────

    function doSearch() {
        var query = (document.getElementById('av5Query').value || '').trim();
        if (!query) return;
        var seq = ++_searchSeq;
        _fast = null;
        _previous = [];
        _archives = { bySource: {}, status: {}, skipped: [], memory: null, selection: null,
                      done: false, message: '' };
        _activeTab = 'all';

        document.getElementById('av5EmptyState').style.display = 'none';
        document.getElementById('av5Tabs').style.display = 'flex';
        document.getElementById('av5ResultsArea').style.display = 'flex';
        activateTab('all');

        doFastSearch(query, seq);
        doArchiveSearch(query, seq);
        fetchOmegaContext(query);
    }

    function doFastSearch(query, seq) {
        var days = parseInt(document.getElementById('av5Days').value, 10) || 30;
        showLoading('Recherche dans les bases du système…',
                    'Actualité, réseaux sociaux, documents, chaînes causales, Politico, sécurité');
        updateProgress(30);
        fetch(BASE + '/api/temporal-query', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query: query, days: days, limit: 20, with_sentiment: true })
        })
        .then(function(r) { return r.json(); })
        .then(function(d) {
            hideLoading();
            if (seq !== _searchSeq) return;
            if (!d.success) { showError(d.error || 'Erreur de recherche'); return; }
            _fast = d;
            _previous = d.previous || [];
            renderAll();
        })
        .catch(function(e) { hideLoading(); if (seq === _searchSeq) showError('Erreur : ' + e.message); });
    }

    // ── Archives externes (flux source par source) ────────────

    function doArchiveSearch(query, seq) {
        if (_archiveAbort) { try { _archiveAbort.abort(); } catch (e) {} }
        var controller = new AbortController();
        _archiveAbort = controller;
        var periodKey = document.getElementById('av5Period').value || '';
        var themeId = document.getElementById('av5Theme').value || '';
        var theme = _themesData ? _themesData.find(function(t) { return String(t.id) === String(themeId); }) : null;
        _archives.message = 'Archives externes : interrogation en cours…';
        renderArchiveStatus();

        fetch(BASE + '/api/archive-search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query: query, period_key: periodKey, theme_id: themeId || null,
                                   keywords: theme ? (theme.keywords || []) : [], max_results: 30 }),
            signal: controller.signal
        }).then(function(resp) {
            if (seq !== _searchSeq) return;
            if (resp.status === 401) {
                _archives.message = 'Archives externes : connexion requise pour interroger les 11 sources.';
                _archives.done = true; renderArchiveStatus(); return;
            }
            if (!resp.ok) {
                return resp.json().catch(function() { return {}; }).then(function(d) {
                    _archives.message = 'Archives externes : ' + (d.error || ('erreur ' + resp.status));
                    _archives.done = true; renderArchiveStatus();
                });
            }
            return readStream(resp, function(event) {
                if (seq === _searchSeq) handleArchiveEvent(event);
            });
        }).catch(function(e) {
            if (e.name === 'AbortError' || seq !== _searchSeq) return;
            _archives.message = 'Archives externes : ' + e.message;
            _archives.done = true; renderArchiveStatus();
        });
    }

    // Lit une réponse NDJSON ligne par ligne, à mesure de son arrivée
    function readStream(resp, onEvent) {
        function parse(line) {
            line = line.trim();
            if (!line) return;
            try { onEvent(JSON.parse(line)); } catch (e) { console.warn('[ARCHIVISTE] ligne illisible', e); }
        }
        if (!resp.body || !resp.body.getReader) {
            return resp.text().then(function(t) { t.split('\n').forEach(parse); });
        }
        var reader = resp.body.getReader();
        var decoder = new TextDecoder();
        var buffer = '';
        function pump() {
            return reader.read().then(function(res) {
                if (res.done) { parse(buffer); return; }
                buffer += decoder.decode(res.value, { stream: true });
                var lines = buffer.split('\n');
                buffer = lines.pop();
                lines.forEach(parse);
                return pump();
            });
        }
        return pump();
    }

    function handleArchiveEvent(ev) {
        var a = _archives;
        if (ev.type === 'start') {
            a.period = ev.period;
            (ev.sources || []).forEach(function(s) { a.status[s.source] = { status: 'pending', range: s.range }; });
            a.skipped = ev.skipped || [];
            if (ev.memory && ev.memory.results && ev.memory.results.length) {
                a.memory = { at: ev.memory.created_at, results: ev.memory.results };
            }
            a.message = (ev.sources || []).length + ' sources interrogées' +
                (a.period && a.period.key ? ' — ' + a.period.name : ' — toutes époques');
        } else if (ev.type === 'source') {
            a.status[ev.source] = { status: ev.status, count: ev.count, elapsed: ev.elapsed, error: ev.error };
            a.bySource[ev.source] = ev.articles || [];
        } else if (ev.type === 'done') {
            a.selection = ev.selection || [];
            a.rag = ev.rag_enrichment || [];
            a.done = true;
            a.message = a.selection.length + ' archives retenues en ' + ev.elapsed + ' s';
        } else if (ev.type === 'error') {
            a.done = true;
            a.message = 'Archives externes : ' + (ev.error || 'erreur');
        }
        renderArchiveStatus();
        renderAll();
    }

    function renderArchiveStatus() {
        var el = document.getElementById('av5ArchiveStatus');
        if (!el || !_archives) return;
        el.style.display = 'flex';
        var html = '<span><i class="fas fa-archive" style="color:#6366f1"></i> ' + escapeHtml(_archives.message || '') + '</span>';
        Object.keys(_archives.status).forEach(function(name) {
            var s = _archives.status[name];
            var detail = s.status === 'pending' ? '…' :
                (s.status === 'ok' ? s.count : (STATUS_LABELS[s.status] || s.status)) +
                (s.elapsed != null ? ' · ' + s.elapsed + ' s' : '');
            html += '<span class="av5-src-chip ' + escapeHtml(s.status) + '" title="' +
                escapeHtml((STATUS_LABELS[s.status] || s.status) + (s.error ? ' : ' + s.error : '') +
                           (s.range ? ' (' + fmtYear(s.range[0]) + ' – ' + fmtYear(s.range[1]) + ')' : '')) + '">' +
                escapeHtml(SOURCE_LABELS[name] || name) + ' ' + escapeHtml(String(detail)) + '</span>';
        });
        (_archives.skipped || []).forEach(function(s) {
            html += '<span class="av5-src-chip skipped" title="Hors période : ' + escapeHtml(s.reason) + '">' +
                escapeHtml(SOURCE_LABELS[s.source] || s.source) + ' —</span>';
        });
        el.innerHTML = html;
    }

    function archiveItems() {
        if (!_archives) return [];
        var items = [];
        if (_archives.selection) {
            items = _archives.selection.slice();
        } else {
            Object.keys(_archives.bySource).forEach(function(k) { items = items.concat(_archives.bySource[k]); });
            items.sort(function(x, y) { return (y.relevance_score || 0) - (x.relevance_score || 0); });
        }
        // Résultats mémorisés d'une recherche antérieure : affichés aussitôt, sans doublon
        if (_archives.memory) {
            var seen = {};
            items.forEach(function(i) { seen[i.id || i.url] = true; });
            _archives.memory.results.forEach(function(m) {
                if (seen[m.id || m.url]) return;
                items.push({ id: m.id, title: m.title, url: m.url, year: m.date, source: m.source,
                             relevance_score: m.score, remembered: _archives.memory.at });
            });
        }
        return items;
    }

    // ── Rendu ─────────────────────────────────────────────────

    function renderAll() {
        var d = _fast || { results: {} };
        var r = d.results || {};
        var cards = [];

        (r.rss || []).forEach(function(a) {
            cards.push(createCard({ type: 'rss', tab: 'rss', title: a.title,
                meta: [(a.date || '').split('T')[0], (a.source || '').replace(/https?:\/\/(www\.)?/, '').split('/')[0]],
                snippet: a.snippet, sentiment: a.sentiment_type, score: a.global_score, url: a.url }));
        });
        (r.social || []).forEach(function(a) {
            cards.push(createCard({ type: 'social', tab: 'rss', title: (a.content || '').substring(0, 200),
                meta: [a.platform, (a.date || '').split('T')[0], a.author] }));
        });
        (r.source_documents || []).forEach(function(doc) {
            cards.push(createCard({ type: 'doc', tab: 'documents',
                title: doc.section_title || doc.source_file,
                meta: [doc.source_file, doc.page ? 'p. ' + doc.page : ''].concat(
                    (doc.mechanisms || []).map(function(m) { return 'Boyer ' + m; })),
                snippet: doc.text }));
        });
        (r.rag || []).forEach(function(a) {
            cards.push(createCard({ type: 'rag', tab: 'documents', title: a.title,
                meta: [a.domain, 'score ' + a.relevance, (a.date || '').split('T')[0]], snippet: a.text }));
        });
        (r.causal_chains || []).forEach(function(c) {
            cards.push(createChainCard(c));
        });
        (r.patterns || []).forEach(function(p) {
            cards.push(createCard({ type: 'pattern', tab: 'chains',
                title: (p.conditions || p.pattern_type || '') + ' → ' + (p.outcome || ''),
                meta: ['Pattern Engine', p.pattern_type, 'confiance ' + Math.round((p.confidence || 0) * 100) + '%',
                       p.horizon_days ? p.horizon_days + ' j' : ''],
                snippet: p.narrative }));
        });
        archiveItems().forEach(function(a) {
            cards.push(createCard({ type: 'archive', tab: 'archives', title: stripTags(a.title || 'Sans titre'),
                meta: [fmtYear(a.year) || (a.date || ''), SOURCE_LABELS[a.source] || stripTags(a.newspaper || a.source || ''),
                       a.relevance_score != null ? 'score ' + Math.round((a.relevance_score || 0) * 100) + '%' : '',
                       a.remembered ? 'mémorisé le ' + fmtDate(a.remembered) : ''],
                snippet: stripTags((a.description || '').substring(0, 220)), url: a.url }));
        });
        ((_archives && _archives.rag) || []).forEach(function(rd) {
            cards.push(createCard({ type: 'rag', tab: 'documents', title: rd.title || 'Sans titre',
                meta: ['archive', rd.date || '', rd.relevance_score ? 'score ' + Math.round(rd.relevance_score * 100) + '%' : ''],
                snippet: (rd.text || '').substring(0, 200) }));
        });
        (r.politico || []).forEach(function(p) {
            cards.push(createCard({ type: 'politico', tab: 'other', title: p.name + ' — ' + (p.country || ''),
                meta: [p.role, p.affiliation, 'score ' + p.composite_score, p.mentions + ' mentions'] }));
        });
        (r.security || []).forEach(function(s) {
            if (s.type === 'overview') {
                cards.push(createCard({ type: 'security', tab: 'other', title: 'Vue globale sécurité',
                    meta: ['Conflits : ' + s.active_conflicts, 'Sanctions : ' + s.recent_sanctions, 'Corruption : ' + s.corruption_index] }));
            } else if (s.type === 'cve') {
                cards.push(createCard({ type: 'security', tab: 'other', title: s.id, severity: s.severity,
                    meta: ['CVSS : ' + s.cvss, (s.date || '').split('T')[0]], snippet: s.description }));
            } else if (s.type === 'apt') {
                cards.push(createCard({ type: 'security', tab: 'other', title: 'APT : ' + s.name + ' (' + (s.country || '?') + ')',
                    meta: s.targets ? ['Cibles : ' + s.targets.join(', ')] : [], snippet: s.description }));
            }
        });
        (r.strategic || []).forEach(function(m) {
            cards.push(createCard({ type: 'strategic', tab: 'other', title: (m.code || '').replace(/_/g, ' '),
                severity: m.criticality, meta: ['Producteurs : ' + (m.main_producers || []).join(', '), 'HHI : ' + (m.hhi || 0)],
                snippet: (m.applications || []).join(' · ') }));
        });

        var list = document.getElementById('av5ResultsList');
        list._allCards = cards;
        var count = function(tab) { return cards.filter(function(c) { return c.dataset.tab === tab; }).length; };
        setTabCount('av5CountAll', cards.length);
        setTabCount('av5CountRss', count('rss'));
        setTabCount('av5CountArchives', count('archives'));
        setTabCount('av5CountDocs', count('documents'));
        setTabCount('av5CountChains', count('chains'));
        showTabCards();

        updateMap();
        updateTimeline();
        renderMemoryPanel();
    }

    function createCard(opts) {
        var div = document.createElement('div');
        var sentClass = opts.sentiment === 'positive' ? ' sent-pos' : opts.sentiment === 'negative' ? ' sent-neg' : '';
        div.className = 'av5-card ' + opts.type + sentClass;
        div.dataset.type = opts.type;
        div.dataset.tab = opts.tab || opts.type;

        var html = '<div class="av5-card-title">';
        if (opts.severity) {
            var cls = String(opts.severity).toLowerCase();
            cls = (cls === 'critical' || cls === 'high') ? cls : 'medium';
            html += '<span class="av5-sev-badge ' + cls + '">' + escapeHtml(opts.severity) + '</span> ';
        }
        html += escapeHtml(opts.title) + '</div>';
        var meta = (opts.meta || []).filter(Boolean);
        if (meta.length || opts.score) {
            html += '<div class="av5-card-meta">';
            meta.forEach(function(m) { html += '<span>' + escapeHtml(m) + '</span>'; });
            if (opts.score) html += '<span style="color:#bda4ff">score ' + parseFloat(opts.score).toFixed(1) + '</span>';
            html += '</div>';
        }
        if (opts.snippet) html += '<div class="av5-card-snippet">' + escapeHtml(opts.snippet) + '</div>';
        if (opts.url) html += '<a href="' + escapeHtml(opts.url) + '" target="_blank" rel="noopener" class="av5-card-link"><i class="fas fa-external-link-alt"></i> Consulter</a>';
        div.innerHTML = html;
        return div;
    }

    function exampleText(e) {
        if (!e) return '';
        if (typeof e === 'string') return e;
        return (e.year ? '[' + e.year + '] ' : '') + (e.description || '');
    }

    function createChainCard(c) {
        var examples = (c.historical_examples || []).slice(0, 2).map(exampleText).filter(Boolean);
        var div = createCard({
            type: 'chain', tab: 'chains',
            title: (c.cause || '') + ' → ' + (c.effect || ''),
            meta: [c.mechanism ? 'Boyer ' + c.mechanism : '', 'confiance ' + Math.round((c.confidence || 0) * 100) + '%',
                   c.source_type || '', '+' + (c.validation_count || 0) + ' / −' + (c.invalidation_count || 0)],
            snippet: examples.join(' · ')
        });
        var link = document.createElement('a');
        link.href = '/omega/network';
        link.className = 'av5-card-link';
        link.innerHTML = '<i class="fas fa-project-diagram"></i> Voir et valider dans la toile OMEGA';
        div.appendChild(link);
        return div;
    }

    // ── Onglets ───────────────────────────────────────────────

    function switchTab(tab) { _activeTab = tab; activateTab(tab); showTabCards(); }

    function activateTab(tab) {
        document.querySelectorAll('.av5-tab').forEach(function(t) {
            t.classList.toggle('active', t.dataset.tab === tab);
        });
    }

    function showTabCards() {
        var list = document.getElementById('av5ResultsList');
        var allCards = list._allCards || [];
        while (list.firstChild) list.removeChild(list.firstChild);
        allCards.forEach(function(card) {
            if (_activeTab === 'all' || card.dataset.tab === _activeTab) list.appendChild(card);
        });
        if (!list.firstChild) {
            var empty = document.createElement('div');
            empty.className = 'av5-empty';
            empty.style.padding = '24px';
            var pending = _activeTab === 'archives' && _archives && !_archives.done;
            empty.innerHTML = '<i class="fas ' + (pending ? 'fa-spinner fa-spin' : 'fa-search') + '" style="font-size:1.5rem"></i><p>' +
                (pending ? 'Archives externes : réponses en cours…' : 'Aucun résultat dans cet onglet') + '</p>';
            list.appendChild(empty);
        }
    }

    function setTabCount(id, count) {
        var el = document.getElementById(id);
        if (el) el.textContent = count;
    }

    // ── Panneau contextuel ────────────────────────────────────

    function switchContext(ctx) {
        document.querySelectorAll('.av5-ctx-btn').forEach(function(b) {
            b.classList.toggle('active', b.dataset.ctx === ctx);
        });
        document.querySelectorAll('.av5-ctx-pane').forEach(function(p) {
            p.classList.toggle('active', p.id === 'av5Ctx' + ctx.charAt(0).toUpperCase() + ctx.slice(1));
        });
        if (ctx === 'map' && _map) setTimeout(function() { _map.invalidateSize(); }, 100);
        if (ctx === 'timeline' && _chart) setTimeout(function() { _chart.resize(); }, 50);
    }

    function ensureMap() {
        if (_map || typeof L === 'undefined') return _map;
        var container = document.getElementById('av5Map');
        if (!container) return null;
        _map = L.map(container, { worldCopyJump: true }).setView([30, 10], 2);
        var bp = _map.createPane('basemapPane');
        bp.style.zIndex = 100;
        bp.style.pointerEvents = 'none';
        try {
            protomapsL.leafletLayer({ url: '/static/data/basemap.pmtiles', flavor: 'dark',
                                      attribution: '&copy; OpenStreetMap | Protomaps', pane: 'basemapPane' }).addTo(_map);
        } catch (e) {
            console.warn('[ARCHIVISTE] Fond de carte local indisponible :', e);
        }
        _mapLayer = L.layerGroup().addTo(_map);
        return _map;
    }

    // Centres des pays, tirés du fond GeoJSON du site (mêmes codes que la carte principale)
    function countryCenters() {
        if (_countryCenters) return _countryCenters;
        _countryCenters = fetch('/static/data/countries_simplified.geojson')
            .then(function(r) { return r.ok ? r.json() : { features: [] }; })
            .then(function(geo) {
                var centers = {};
                (geo.features || []).forEach(function(f) {
                    var p = f.properties || {};
                    var code = [p.WB_A2, p.ISO_A2_EH, p.FIPS_10, p.iso_a2, p.ISO2, p.ISO_A2]
                        .find(function(c) { return c && c !== '-99' && String(c).length === 2; });
                    if (!code || centers[code]) return;
                    try {
                        var c = L.geoJSON(f).getBounds().getCenter();
                        centers[String(code).toUpperCase()] = [c.lat, c.lng];
                    } catch (e) {}
                });
                return centers;
            })
            .catch(function() { return {}; });
        return _countryCenters;
    }

    function updateMap() {
        if (!ensureMap()) return;
        var byCountry = {};
        function add(item, title) {
            (item.countries || []).forEach(function(cc) {
                (byCountry[cc] = byCountry[cc] || []).push(title);
            });
        }
        var r = (_fast && _fast.results) || {};
        (r.rss || []).forEach(function(a) { add(a, a.title); });
        (r.social || []).forEach(function(a) { add(a, (a.content || '').substring(0, 80)); });
        (r.rag || []).forEach(function(a) { add(a, a.title); });
        (r.source_documents || []).forEach(function(a) { add(a, a.section_title || a.source_file); });
        archiveItems().forEach(function(a) { add(a, stripTags(a.title || '')); });

        countryCenters().then(function(centers) {
            if (!_mapLayer) return;
            _mapLayer.clearLayers();
            Object.keys(byCountry).forEach(function(cc) {
                var center = centers[cc];
                if (!center) return;
                var titles = byCountry[cc];
                var pop = document.createElement('div');
                var head = document.createElement('strong');
                head.textContent = cc + ' — ' + titles.length + ' résultat' + (titles.length > 1 ? 's' : '');
                pop.appendChild(head);
                titles.slice(0, 5).forEach(function(t) {
                    var line = document.createElement('div');
                    line.style.fontSize = '11px';
                    line.textContent = '• ' + t;
                    pop.appendChild(line);
                });
                L.circleMarker(center, { radius: 4 + Math.sqrt(titles.length) * 3, color: '#bda4ff',
                                         weight: 1, fillColor: '#bda4ff', fillOpacity: 0.45 })
                    .bindPopup(pop).addTo(_mapLayer);
            });
        });
    }

    // ── Timeline ──────────────────────────────────────────────

    var TQ_COLORS = {
        rss: { bg: 'rgba(100,240,200,.6)', border: '#64f0c8' },
        social: { bg: 'rgba(68,204,255,.6)', border: '#44ccff' },
        rag: { bg: 'rgba(255,184,76,.6)', border: '#ffb84c' },
        cve: { bg: 'rgba(255,95,99,.6)', border: '#ff5f63' }
    };
    var TQ_Y = { rss: 4, social: 3, rag: 2, cve: 1 };
    var TQ_LABELS = { 4: 'RSS', 3: 'Social', 2: 'RAG', 1: 'Sécu' };
    var AXIS = { color: 'rgba(255,255,255,.4)', font: { size: 9, family: 'JetBrains Mono, monospace' } };
    var GRID = { color: 'rgba(255,255,255,.05)' };

    // Archives datées : histogramme par année ; sinon, l'actualité sur la fenêtre choisie
    function updateTimeline() {
        if (typeof Chart === 'undefined') return;
        var canvas = document.getElementById('av5TimelineCanvas');
        if (!canvas) return;
        if (_chart) { _chart.destroy(); _chart = null; }
        var years = {};
        archiveItems().forEach(function(a) {
            var y = parseInt(a.year, 10);
            if (!isNaN(y) && y !== 0) years[y] = (years[y] || 0) + 1;
        });
        var sorted = Object.keys(years).map(Number).sort(function(a, b) { return a - b; });
        if (sorted.length) {
            _chart = new Chart(canvas, {
                type: 'bar',
                data: { labels: sorted.map(fmtYear),
                        datasets: [{ label: 'Archives par année', data: sorted.map(function(y) { return years[y]; }),
                                     backgroundColor: 'rgba(189,164,255,.45)', borderColor: '#bda4ff', borderWidth: 1 }] },
                options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } },
                           scales: { y: { beginAtZero: true, grid: GRID, ticks: AXIS }, x: { grid: GRID, ticks: AXIS } } }
            });
            return;
        }
        var d = _fast;
        if (!d) return;
        var datasets = [];
        function addPts(items, src, labelFn) {
            var pts = [];
            (items || []).forEach(function(item) {
                if (!item.date) return;
                var dt = new Date(item.date);
                if (isNaN(dt)) return;
                pts.push({ x: dt, y: TQ_Y[src], label: labelFn(item) });
            });
            if (pts.length) datasets.push({ label: src.toUpperCase(), data: pts, backgroundColor: TQ_COLORS[src].bg,
                                            borderColor: TQ_COLORS[src].border, borderWidth: 1, pointRadius: 5, pointHoverRadius: 8 });
        }
        addPts(d.results.rss, 'rss', function(a) { return (a.title || '').substring(0, 60); });
        addPts(d.results.social, 'social', function(a) { return (a.content || '').substring(0, 60); });
        addPts(d.results.rag, 'rag', function(a) { return (a.title || '').substring(0, 60); });
        addPts((d.results.security || []).filter(function(s) { return s.type === 'cve'; }), 'cve',
               function(a) { return a.id + ' (' + a.severity + ')'; });
        if (!datasets.length) return;
        _chart = new Chart(canvas, {
            type: 'scatter',
            data: { datasets: datasets },
            options: {
                responsive: true, maintainAspectRatio: false,
                scales: {
                    x: { type: 'time', time: { unit: d.days <= 30 ? 'day' : d.days <= 180 ? 'week' : 'month', tooltipFormat: 'dd MMM yyyy' },
                         grid: GRID, ticks: AXIS },
                    y: { min: 0.5, max: 4.5, grid: GRID, ticks: Object.assign({ stepSize: 1, callback: function(v) { return TQ_LABELS[v] || ''; } }, AXIS) }
                },
                plugins: { legend: { display: false },
                           tooltip: { callbacks: { title: function(ctx) { return ctx[0].dataset.label; },
                                                   label: function(ctx) { return ctx.raw.label || ''; } } } }
            }
        });
    }

    // ── Contexte OMEGA ────────────────────────────────────────

    function fetchOmegaContext(query) {
        var container = document.getElementById('av5OmegaContent');
        if (!container) return;
        container.innerHTML = '<div style="text-align:center;padding:20px;color:var(--dim)"><i class="fas fa-spinner fa-spin"></i> Interrogation de la toile OMEGA…</div>';
        fetch(BASE + '/api/omega-context?q=' + encodeURIComponent(query))
            .then(function(r) { return r.json(); })
            .then(function(d) {
                if (!d.success || !d.available) {
                    container.innerHTML = '<div style="text-align:center;padding:20px;color:var(--dim)">La toile OMEGA n\'est pas encore calculée.</div>';
                    return;
                }
                var html = '<div style="margin-bottom:8px">' + escapeHtml(String(d.total_matched)) + ' nœud(s) liés à « ' +
                    escapeHtml(query) + ' » sur ' + escapeHtml(String(d.graph_nodes)) + '</div>';
                (d.nodes || []).forEach(function(n) {
                    html += '<div class="av5-card omega" style="margin-bottom:4px"><div class="av5-card-title">' + escapeHtml(n.label) + '</div>' +
                        '<div class="av5-card-meta"><span>' + escapeHtml(n.type) + '</span><span>' + n.degree + ' liens</span>' +
                        (n.neighbours.length ? '<span>↔ ' + escapeHtml(n.neighbours.join(', ')) + '</span>' : '') + '</div></div>';
                });
                html += '<a class="av5-card-link" href="' + escapeHtml(d.page || '/omega/network') + '"><i class="fas fa-project-diagram"></i> Ouvrir la toile OMEGA</a>';
                container.innerHTML = html;
            })
            .catch(function() {
                container.innerHTML = '<div style="text-align:center;padding:20px;color:var(--dim)">Toile OMEGA indisponible.</div>';
            });
    }

    // ── Mémoire des recherches (panneau du bas) ───────────────

    function renderMemoryPanel() {
        var content = document.getElementById('av5MemoryContent');
        var toggle = document.getElementById('av5MemoryToggle');
        if (!content || !toggle) return;
        var lines = [];
        _previous.forEach(function(p) {
            lines.push('Recherche du ' + fmtDate(p.created_at) + ' : ' + p.total + ' résultat(s) dans les bases du système');
        });
        if (_archives && _archives.memory) {
            lines.push('Archives déjà interrogées le ' + fmtDate(_archives.memory.at) + ' : ' +
                       _archives.memory.results.length + ' résultat(s), réaffichés et complétés');
        }
        var badge = document.getElementById('av5MemoryBadge');
        if (badge) badge.textContent = lines.length;
        // Le panneau ne s'ouvre plus de lui-même : ouvert, il réduisait la liste des
        // résultats à quelques pixels sur un écran d'ordinateur portable
        toggle.style.display = lines.length ? 'flex' : 'none';
        content.innerHTML = lines.length
            ? lines.map(function(l) { return '<div class="av5-chain-card" style="font-size:11px">' + escapeHtml(l) + '</div>'; }).join('')
            : '';
    }

    function toggleMemory() {
        var panel = document.getElementById('av5MemoryPanel');
        var toggle = document.getElementById('av5MemoryToggle');
        if (panel) panel.classList.toggle('open');
        if (toggle) toggle.classList.toggle('open');
    }

    // ── Chargement ────────────────────────────────────────────

    function showLoading(title, msg) {
        var el = document.getElementById('av5Loading');
        var t = document.getElementById('av5LoadTitle');
        var m = document.getElementById('av5LoadMsg');
        var bar = document.getElementById('av5ProgressBar');
        if (t) t.textContent = title || 'Recherche en cours…';
        if (m) m.textContent = msg || '';
        if (bar) bar.style.width = '0%';
        if (el) el.classList.add('active');
    }

    function hideLoading() {
        var el = document.getElementById('av5Loading');
        if (el) el.classList.remove('active');
    }

    function updateProgress(pct) {
        var bar = document.getElementById('av5ProgressBar');
        if (bar) bar.style.width = pct + '%';
    }

    // ── Modaux ────────────────────────────────────────────────

    function showMemoryStats() {
        fetch(BASE + '/api/memory-stats').then(function(r) { return r.json(); }).then(function(d) {
            if (!d.success) return;
            var s = d.stats || {};
            var ie = d.intelligence_engine || {};
            var content = document.getElementById('av5MemoryModalContent');
            if (!content) return;
            var html = '<div style="display:flex;gap:16px;flex-wrap:wrap;margin-bottom:16px">';
            html += statBox(s.total_memories || 0, 'Mémoires', '#bda4ff');
            html += statBox(s.avg_reuse || 0, 'Réutilisations moy.', '#64f0c8');
            html += statBox(s.total_articles || 0, 'Articles', '#44ccff');
            html += statBox(ie.total_documents || 0, 'Documents', '#ffb84c');
            html += statBox(ie.total_chains || 0, 'Chaînes causales', '#e879f9');
            html += '</div>';
            if (s.source_distribution) {
                html += '<div style="font-family:var(--mono);font-size:9px;color:var(--dim);margin-bottom:6px;letter-spacing:.06em">DISTRIBUTION PAR SOURCE</div>';
                html += '<div style="display:flex;gap:6px;flex-wrap:wrap">';
                Object.entries(s.source_distribution).forEach(function(e) {
                    html += '<span class="av5-badge"><strong>' + escapeHtml(String(e[1])) + '</strong> ' + escapeHtml(e[0]) + '</span>';
                });
                html += '</div>';
            }
            content.innerHTML = html;
            document.getElementById('av5MemoryModal').classList.remove('hidden');
        }).catch(function() { showError('Erreur de connexion'); });
    }

    function statBox(val, label, color) {
        return '<div style="text-align:center;padding:10px 16px;border:1px solid var(--border);border-radius:var(--radius);min-width:100px">' +
            '<div style="font-size:20px;font-weight:600;color:' + color + ';font-family:var(--mono)">' + escapeHtml(String(val)) + '</div>' +
            '<div style="font-size:9px;color:var(--dim);font-family:var(--mono);margin-top:2px">' + escapeHtml(label) + '</div></div>';
    }

    // État mesuré : dernier appel de chaque source (statut, délai), part des réponses
    // utiles sur les dernières recherches, années couvertes
    function showSourcesStatus() {
        fetch(BASE + '/api/sources/status').then(function(r) { return r.json(); }).then(function(d) {
            if (!d.success) return;
            var content = document.getElementById('av5SourcesModalContent');
            if (!content) return;
            var html = '<div style="font-family:var(--mono);font-size:10px;color:var(--dim);margin-bottom:10px">' +
                '<strong style="color:var(--text)">' + (d.active_sources || 0) + '</strong> / ' + (d.total_sources || 0) +
                ' sources ont répondu à leur dernier appel</div>';
            Object.keys(d.sources || {}).forEach(function(key) {
                var info = d.sources[key];
                var last = info.last_call;
                var state = !last ? 'non testée' : (STATUS_LABELS[last.status] || last.status);
                var ok = last && (last.status === 'ok' || last.status === 'empty');
                var cov = info.coverage || [null, null];
                html += '<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:8px 10px;margin-bottom:4px;' +
                    'border:1px solid ' + (ok ? 'rgba(100,240,200,.25)' : 'var(--border)') + ';border-radius:var(--radius)">' +
                    '<div><div style="font-size:11px;color:var(--text)">' + escapeHtml(SOURCE_LABELS[key] || key) + '</div>' +
                    '<div style="font-family:var(--mono);font-size:9px;color:var(--dim)">couvre ' +
                    escapeHtml(cov[0] == null ? '…' : fmtYear(cov[0])) + ' – ' + escapeHtml(cov[1] == null ? 'aujourd’hui' : fmtYear(cov[1])) +
                    (info.calls ? ' · réponses utiles ' + Math.round((info.useful_rate || 0) * 100) + '% sur ' + info.calls + ' appels' : '') +
                    '</div></div>' +
                    '<span class="av5-src-chip ' + (last ? escapeHtml(last.status) : 'pending') + '">' + escapeHtml(state) +
                    (last && last.elapsed != null ? ' · ' + last.elapsed + ' s' : '') + '</span></div>';
            });
            content.innerHTML = html;
            document.getElementById('av5SourcesModal').classList.remove('hidden');
        }).catch(function() { showError('Erreur de connexion'); });
    }

    // ── Notifications ─────────────────────────────────────────

    function showError(msg) {
        var toast = document.createElement('div');
        toast.setAttribute('role', 'alert');
        toast.style.cssText = 'position:fixed;top:12px;right:12px;z-index:300;background:#ff5f63;color:#fff;' +
            'padding:10px 16px;border-radius:6px;font-family:var(--mono);font-size:11px;max-width:400px;' +
            'box-shadow:0 4px 16px rgba(0,0,0,.4);display:flex;align-items:center;gap:8px';
        toast.innerHTML = '<span style="flex:1">' + escapeHtml(msg) + '</span>' +
            '<button style="background:none;border:none;color:#fff;cursor:pointer;font-size:14px" onclick="this.parentNode.remove()"><i class="fas fa-times"></i></button>';
        document.body.appendChild(toast);
        setTimeout(function() { if (toast.parentNode) toast.remove(); }, 6000);
    }

    return { init: init };

})();

document.addEventListener('DOMContentLoaded', function() {
    ArchivisteV5.init();
});
