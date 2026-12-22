/**
 * Satellite Intelligence Manager
 *
 * Integre les couches satellite GIBS/FIRMS dans la carte geopolitique principale.
 * Fournit des toggles pour :
 * - Feux actifs (grille FIRMS calculée par le serveur : VIIRS NOAA-20 et NOAA-21, 24 dernières heures)
 * - Lumières nocturnes (mosaïque annuelle VIIRS Black Marble, année dite)
 * - Imagerie VIIRS du jour (NOAA-21)
 */

// Textes traduits (static/js/map_i18n.js) ; sans lui, le français d'origine
const _satTr = (key, fallback, vars) => (typeof window !== 'undefined' && window.MapI18n)
    ? window.MapI18n.tr(key, fallback, vars)
    : String(fallback).replace(/\{(\w+)\}/g, (m, n) => (vars && vars[n] != null ? vars[n] : m));
const _satNum = (v, d, signed) => (typeof window !== 'undefined' && window.MapI18n) ? window.MapI18n.num(v, d, signed) : String(Number(v).toFixed(d === undefined ? 2 : d));

// « Voir en imagerie » d'une cellule de feux (audit satellite 4.1) : panneau satellite, VIIRS NOAA-21 en fausses
// couleurs (M11-I2-I1 : surfaces brûlées en brun-rouge, végétation en vert), au zoom natif de la couche (9), où la
// cellule de 0,5° tient à l'écran
const FIRE_IMAGERY_LAYER = 'gibs_viirs_n21_m11i2i1';
const FIRE_IMAGERY_ZOOM = 9;

// Pastille d'état de la case (fonction globale de geopol_map.js)
function _satStatus(id, state, tip) {
    if (typeof _setToggleStatus === 'function') _setToggleStatus(id, state, tip);
}

// Options d'une couche GIBS : affichée jusqu'au maximum de la carte, tuiles de son dernier niveau (max_zoom de la réponse,
// celui du TileMatrixSet) agrandies au-delà. Avec maxZoom = ce niveau, Leaflet retirait la couche au-delà, sans le dire
// (audit satellite du 07/12/2026, 1.4).
// Ce que dit le point d'état d'une couche GIBS : l'image servie, lue sur GIBS par le serveur (audit satellite du
// 07/12/2026, B1 et B7 ; PR S5) — date (et heure) de l'image, ou année d'une mosaïque ; « non vérifiée » sinon.
function _gibsServedTip(name, data) {
    const fr = iso => String(iso).slice(0, 10).split('-').reverse().join('/');
    if (data.served_check !== 'verified' || !data.date) {
        const why = data.unverified_reason ? ` (${data.unverified_reason})` : '';
        return { state: 'warn', tip: _satTr('map.gibs_unverified', "{name} : date de l'image non vérifiée", { name }) + why };
    }
    if (data.date_support === false && !data.time) {
        return { state: 'on', tip: _satTr('map.gibs_mosaic', "{name} : mosaïque de {year}, pas l'état actuel",
            { name, year: String(data.date).slice(0, 4) }) };
    }
    const tip = _satTr('map.gibs_image_of', '{name} : image du {date}', { name, date: fr(data.date) });
    if (data.stale_series) {
        return { state: 'warn', tip: _satTr('map.gibs_stale',
            '{tip} ; dernière image servie, au-delà du délai habituel : série en retard ou arrêtée', { tip }) };
    }
    return { state: 'on', tip };
}

function _gibsTileOptions(map, data, extra) {
    const opts = Object.assign({}, extra, { maxZoom: map.getMaxZoom() });
    if (Number.isInteger(data.max_zoom)) opts.maxNativeZoom = data.max_zoom;
    return opts;
}

class SatelliteIntelligenceManager {
    constructor(map) {
        this.map = map;
        this.firesLayer = null;
        this.nightlightsLayer = null;
        this.dailyImageryLayer = null;
        this.firesEnabled = false;
        this.nightlightsEnabled = false;
        this.dailyImageryEnabled = false;

        // API base
        this.apiBase = '/satellite/api';

        console.log('[SAT-INTEL] SatelliteIntelligenceManager initialise');
    }

    initPanes() {
        if (!this.map) return;

        // Pane pour imagerie satellite (fond, juste au-dessus du tile-pane 200)
        if (!this.map.getPane('satelliteImageryPane')) {
            const pane = this.map.createPane('satelliteImageryPane');
            pane.style.zIndex = 210;
        }

        // Pane pour overlay feux (entre weather 500 et earthquakes 550)
        if (!this.map.getPane('satelliteFiresPane')) {
            const pane = this.map.createPane('satelliteFiresPane');
            pane.style.zIndex = 525;
        }

        console.log('[SAT-INTEL] Panes satellite initialises (210, 525)');
    }

    // ========================================
    // FEUX ACTIFS
    // ========================================

    async toggleFires(enabled) {
        this.firesEnabled = enabled;

        if (!enabled) {
            if (this.firesLayer) {
                this.map.removeLayer(this.firesLayer);
                this.firesLayer = null;
            }
            clearTimeout(this._firesRetry); this._firesRetry = null;
            this._updateFiresCount(0);
            this._updateStatus('satellite-intel');
            _satStatus('status-fires', '');
            return;
        }

        _satStatus('status-fires', 'loading');
        try {
            await this._loadFiresGeoJSON();
        } catch (e) {
            console.error('[SAT-INTEL] Erreur feux:', e);
            this._firesUnavailable('network');
        }
        this._updateStatus('satellite-intel');
    }

    /** « 33 » (HHMM sans zéro initial) → « 00:33 UTC » */
    static _hhmm(t) {
        const d = String(t == null ? '' : t).replace(/\D/g, '');
        if (!d) return '';
        const p = d.padStart(4, '0').slice(-4);
        return `${p.slice(0, 2)}:${p.slice(2)} UTC`;
    }

    /**
     * Lien « voir en imagerie » d'une cellule de feux (audit satellite 4.1), lu par les permaliens du panneau (3.7) :
     * barycentre des détections de la cellule (pondéré par leur puissance, calculé par le serveur), image du jour de la
     * dernière acquisition (date UTC de FIRMS, jour UTC de GIBS). Sans position ou sans date lisible, pas de lien :
     * rien n'est mis à leur place (ni date du jour, ni centre de la cellule).
     */
    static fireImageryLink(lat, lon, acqDate) {
        if (lat == null || lon == null || lat === '' || lon === '') return null;      // Number(null) vaudrait 0
        lat = Number(lat); lon = Number(lon);
        if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return null;
        const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(acqDate == null ? '' : acqDate));
        if (!m) return null;
        const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
        if (d.getUTCFullYear() !== +m[1] || d.getUTCMonth() !== +m[2] - 1 || d.getUTCDate() !== +m[3]) return null;
        return `/satellite/?layer=${FIRE_IMAGERY_LAYER}&date=${acqDate}&lat=${lat.toFixed(5)}&lon=${lon.toFixed(5)}`
            + `&z=${FIRE_IMAGERY_ZOOM}`;
    }

    /** Raison d'indisponibilité de la grille des feux : code du serveur → texte (le code inconnu est montré tel quel). */
    static firesReason(code) {
        const known = {
            no_map_key: () => _satTr('map.fires_reason_no_map_key', 'clé NASA FIRMS absente du serveur'),
            empty: () => _satTr('map.fires_reason_empty', 'aucune détection reçue des satellites en 24 h'),
            sources: () => _satTr('map.fires_reason_sources', 'sources FIRMS en échec'),
            exception: () => _satTr('map.fires_reason_exception', 'erreur de la tâche du serveur'),
            network: () => _satTr('map.fires_reason_network', 'serveur injoignable'),
            warming: () => _satTr('map.fires_reason_warming', 'calcul toujours en cours'),
        };
        return known[code] ? known[code]() : String(code || '?');
    }

    /**
     * Feux indisponibles : on le dit, avec la raison, et rien n'est affiché à la place. Avant (audit satellite du
     * 07/12/2026, B2) : repli sur MODIS_Terra_Thermal_Anomalies_Day, produit de Terra (arrêté), servi en tuiles
     * vectorielles que Leaflet n'affiche pas, demandé sur un mauvais jeu de tuiles ; le statut disait « tuiles affichées ».
     */
    _firesUnavailable(code, detail) {
        if (this.firesLayer) { this.map.removeLayer(this.firesLayer); this.firesLayer = null; }
        this._updateFiresCount(0);
        const reason = SatelliteIntelligenceManager.firesReason(code);
        _satStatus('status-fires', 'warn',
            _satTr('map.fires_unavailable', 'Feux indisponibles ({reason})', { reason }) + (detail ? ` — ${detail}` : ''));
    }

    /**
     * Feux actifs : grille de 0,5° agrégée CÔTÉ SERVEUR (tâche Celery → Redis, audit /map A4), la même réponse qu'en 3D.
     * Plus de détections brutes (12 Mo) ni de tri dans le navigateur : une cellule = un point (nombre de détections,
     * puissance radiative totale et maximale en MW, dernière acquisition) ; les détections de confiance faible sont
     * écartées par le serveur ET comptées dans les métadonnées. Sans grille, le serveur dit pourquoi (metadata.status).
     */
    async _loadFiresGeoJSON(_attempt) {
        _attempt = _attempt || 0;
        clearTimeout(this._firesRetry); this._firesRetry = null;
        const resp = await fetch(`${this.apiBase}/firms/grid`);
        let data = null;
        try { data = await resp.json(); } catch (_) { data = null; }
        if (!this.firesEnabled) return;                       // case décochée pendant la requête
        const meta = (data && data.metadata) || {};

        if (!data) { this._firesUnavailable(resp.ok ? 'network' : 'exception'); return; }
        if (meta.status === 'warming') {
            // Cache froid : la tâche du serveur calcule la grille ; nouvel essai automatique, puis on le dit
            if (_attempt < 4) {
                _satStatus('status-fires', 'loading', _satTr('map.fires_warming', 'Calcul en cours côté serveur'));
                this._firesRetry = setTimeout(() => this._loadFiresGeoJSON(_attempt + 1), 45000);
            } else {
                this._firesUnavailable('warming');
            }
            return;
        }
        if (!data.success || !data.data || !Array.isArray(data.data.features)) {
            this._firesUnavailable(meta.reason || (resp.ok ? 'network' : 'exception'), meta.detail);
            return;
        }

        if (this.firesLayer) this.map.removeLayer(this.firesLayer);
        const S = window.FirmsStyle;
        const cells = data.data.features;

        // Rendu canvas (des milliers de marqueurs SVG saturent le navigateur), posé dans le pane des feux
        if (!this._fireRenderer) this._fireRenderer = L.canvas({ padding: 0.5, pane: 'satelliteFiresPane' });

        this.firesLayer = L.geoJSON({ type: 'FeatureCollection', features: cells }, {
            pointToLayer: (feature, latlng) => {
                const frp = Number((feature.properties || {}).frp_total) || 0;
                const klass = S.classify(frp);
                return L.circleMarker(latlng, {
                    renderer: this._fireRenderer,
                    radius: S.radius2d(frp),
                    fillColor: klass.color,
                    color: '#fff',
                    weight: 1,
                    opacity: 0.8,
                    fillOpacity: 0.72
                });
            },
            onEachFeature: (feature, layer) => {
                const p = feature.properties || {};
                const popup = document.createElement('div');
                popup.style.minWidth = '170px';

                const title = document.createElement('strong');
                title.textContent = _satTr('map.fires_popup_title', 'Feux actifs (cellule de {deg}°)', { deg: _satNum(meta.cell_deg || 0.5, 1) });
                popup.appendChild(title);

                const info = document.createElement('div');
                info.style.fontSize = '12px';
                info.style.marginTop = '5px';
                const add = text => { const line = document.createElement('div'); line.textContent = text; info.appendChild(line); };

                add(_satTr('map.fires_popup_count', '{n} détections', { n: p.count }));
                add(_satTr('map.fires_popup_power', 'Puissance totale : {t} MW (max {m} MW)', { t: _satNum(p.frp_total, 1), m: _satNum(p.frp_max, 1) }));
                if (p.high_confidence) add(_satTr('map.fires_popup_high', 'dont {n} de confiance élevée', { n: p.high_confidence }));
                if (p.acq_date) add(_satTr('map.fires_popup_acq', 'Dernière acquisition : {d} {t}', { d: p.acq_date, t: SatelliteIntelligenceManager._hhmm(p.acq_time) }).trim());

                popup.appendChild(info);

                const [lon, lat] = (feature.geometry && feature.geometry.coordinates) || [];
                const href = SatelliteIntelligenceManager.fireImageryLink(lat, lon, p.acq_date);
                if (href) {
                    const link = document.createElement('a');
                    link.href = href;
                    link.target = '_blank';
                    link.rel = 'noopener';
                    link.style.fontSize = '12px';
                    link.style.whiteSpace = 'nowrap';                 // la date ne se coupe pas à son tiret
                    link.textContent = _satTr('map.fires_popup_imagery', 'Voir en imagerie (VIIRS du {d})', { d: p.acq_date });
                    link.title = _satTr('map.fires_popup_imagery_tip', 'VIIRS NOAA-21 en fausses couleurs (M11-I2-I1), image du {d}, dans le panneau satellite', { d: p.acq_date });
                    const line = document.createElement('div');
                    line.style.marginTop = '6px';
                    line.appendChild(link);
                    popup.appendChild(line);
                }
                layer.bindPopup(popup);
            }
        }).addTo(this.map);

        this._updateFiresCount(cells.length, meta.detections_total, meta);
        // Fenêtre, satellites, échec partiel, grille conservée après un calcul en échec : tout est dit dans l'état
        const sats = Object.entries(meta.by_satellite || {}).map(([sat, n]) => `${sat} (${n})`).join(' + ');
        const failed = Object.values(meta.sources || {}).filter(st => st && st.success === false).map(st => st.satellite);
        const parts = [cells.length
            ? _satTr('map.fires_status', '{cells} cellules ({n} détections, {low} de confiance faible écartées)', { cells: cells.length, n: meta.detections_total != null ? meta.detections_total : '?', low: meta.low_confidence_dropped || 0 })
            : _satTr('map.fires_none', 'Aucun feu détecté')];
        // Grille plafonnée par le serveur (firms_grid.MAX_CELLS) : les cellules les plus faibles ne sont pas servies, le dire
        if (Number.isFinite(meta.cells_total) && meta.cells_total > cells.length) {
            parts.push(_satTr('map.fires_capped', 'les {shown} cellules les plus puissantes sur {total} : les autres ne sont pas dessinées', { shown: cells.length, total: meta.cells_total }));
        }
        if (sats) parts.push(_satTr('map.fires_window', '24 dernières heures : {sats} ; grille de {time} UTC', { sats, time: String(meta.generated_at || '').slice(11, 16) || '?' }));
        if (failed.length) parts.push(_satTr('map.fires_partial', 'en échec : {sats}', { sats: failed.join(', ') }));
        if (meta.refresh_error) parts.push(_satTr('map.fires_stale', 'dernier calcul en échec ({reason}) : grille précédente conservée', { reason: SatelliteIntelligenceManager.firesReason(meta.refresh_error.reason) }));
        _satStatus('status-fires', cells.length && !failed.length && !meta.refresh_error ? 'on' : 'warn', parts.join(' — '));
        console.log(`[SAT-INTEL] ${cells.length} cellules de feux (${meta.detections_total} détections)`);
    }

    _updateFiresCount(cells, detections) {
        const el = document.getElementById('fires-count');
        if (el) el.textContent = detections != null
            ? _satTr('map.fires_grid_count', '{cells} cellules · {n} détections', { cells, n: detections })
            : String(cells);
        // Le bloc du compteur (et la légende qu'il porte) n'était jamais affiché (audit /map)
        const box = document.getElementById('fires-count-display');
        if (box) box.style.display = cells > 0 ? '' : 'none';
    }

    // ========================================
    // LUMIERES NOCTURNES
    // ========================================

    async toggleNightlights(enabled) {
        this.nightlightsEnabled = enabled;

        if (!enabled) {
            if (this.nightlightsLayer) {
                this.map.removeLayer(this.nightlightsLayer);
                this.nightlightsLayer = null;
            }
            this._updateStatus('satellite-intel');
            _satStatus('status-nightlights', '');
            return;
        }

        _satStatus('status-nightlights', 'loading');
        try {
            // Mosaïque annuelle Black Marble (VIIRS, sans nuages) : l'année servie est dite dans le point d'état
            const resp = await fetch(
                `${this.apiBase}/layer-url/gibs_viirs_nightlights`
            );
            const data = await resp.json();

            if (data.success && data.url) {
                if (this.nightlightsLayer) this.map.removeLayer(this.nightlightsLayer);

                this.nightlightsLayer = L.tileLayer(data.url, _gibsTileOptions(this.map, data, {
                    attribution: '&copy; NASA EOSDIS GIBS',
                    opacity: 0.7,
                    pane: 'satelliteImageryPane'
                })).addTo(this.map);

                const served = _gibsServedTip('VIIRS Black Marble', data);
                console.log(`[SAT-INTEL] Lumieres nocturnes : ${served.tip}`);
                _satStatus('status-nightlights', served.state, served.tip);
            } else {
                _satStatus('status-nightlights', 'warn', data.error || 'Adresse de tuiles indisponible');
            }

            this._updateStatus('satellite-intel');
        } catch (e) {
            console.error('[SAT-INTEL] Erreur lumieres nocturnes:', e);
            _satStatus('status-nightlights', 'err');
        }
    }

    // ========================================
    // IMAGERIE QUOTIDIENNE (VIIRS NOAA-21)
    // ========================================

    async toggleDailyImagery(enabled) {
        this.dailyImageryEnabled = enabled;

        if (!enabled) {
            if (this.dailyImageryLayer) {
                this.map.removeLayer(this.dailyImageryLayer);
                this.dailyImageryLayer = null;
            }
            this._updateStatus('satellite-intel');
            _satStatus('status-modis', '');
            return;
        }

        _satStatus('status-modis', 'loading');
        try {
            // Couleurs naturelles VIIRS NOAA-21 de la veille (MODIS Terra, arrêté le 01/12/2026, ne sert plus d'image)
            const resp = await fetch(
                `${this.apiBase}/layer-url/gibs_viirs_n21_truecolor`
            );
            const data = await resp.json();

            if (data.success && data.url) {
                if (this.dailyImageryLayer) this.map.removeLayer(this.dailyImageryLayer);

                this.dailyImageryLayer = L.tileLayer(data.url, _gibsTileOptions(this.map, data, {
                    attribution: '&copy; NASA EOSDIS GIBS',
                    opacity: 0.6,
                    pane: 'satelliteImageryPane'
                })).addTo(this.map);

                const served = _gibsServedTip('VIIRS NOAA-21', data);
                console.log(`[SAT-INTEL] Imagerie du jour : ${served.tip}`);
                _satStatus('status-modis', served.state, served.tip);
            } else {
                _satStatus('status-modis', 'warn', data.error || 'Adresse de tuiles indisponible');
            }

            this._updateStatus('satellite-intel');
        } catch (e) {
            console.error('[SAT-INTEL] Erreur imagerie du jour:', e);
            _satStatus('status-modis', 'err');
        }
    }

    // ========================================
    // UTILITAIRES
    // ========================================

    _updateStatus(sectionId) {
        const statusEl = document.getElementById(sectionId + '-status');
        if (!statusEl) return;

        const anyActive = this.firesEnabled || this.nightlightsEnabled || this.dailyImageryEnabled;
        statusEl.className = anyActive ? 'section-status layer-status active' : 'section-status layer-status inactive';
        statusEl.style.color = anyActive ? '#4caf50' : '#666';
    }
}

window.SatelliteIntelligenceManager = SatelliteIntelligenceManager;
