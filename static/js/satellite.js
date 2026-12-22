
// ============================================================================
// SECURITE : ECHAPPEMENT HTML
// ============================================================================

// Mêmes caractères que l'échappement du navigateur (textContent puis innerHTML) : &, < et >, sans dépendre du DOM
function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

// Textes du panneau dans la langue du site (audit satellite 3.10) : le français est écrit ici, comme source et repli ;
// les autres langues sont dans les dictionnaires du site, sous `sat_ui.<clé>`. {nom} : valeur insérée. Les raisons
// envoyées par le serveur et les traces de la console restent en français.
function satLang() {
    const i = typeof window !== 'undefined' ? window.i18n : null;
    return i && typeof i.currentLang === 'function' ? i.currentLang() : 'fr';
}

function satT(key, fr, vars) {
    let s = fr;
    const i = typeof window !== 'undefined' ? window.i18n : null;
    if (satLang() !== 'fr' && i && typeof i.t === 'function') {
        const v = i.t(`sat_ui.${key}`);
        if (v && v !== `sat_ui.${key}`) s = v;
    }
    return s.replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] !== undefined && vars[k] !== null ? String(vars[k]) : m));
}

// Dates et nombres à la manière de la langue : jour/mois/année partout ; virgule décimale sauf en anglais et en chinois
const SAT_LOCALES = { fr: 'fr-FR', en: 'en-GB', es: 'es-ES', zh: 'zh-CN', ru: 'ru-RU' };
function satDecimal(text) {
    return ['en', 'zh'].includes(satLang()) ? String(text) : String(text).replace('.', ',');
}

// Plage de zoom de la carte du panneau, commune à toutes les couches (audit satellite du 07/12/2026, 1.2). Une couche est
// affichée jusqu'au maximum de la carte : au-delà de son dernier niveau servi (native_zoom du catalogue), Leaflet agrandit
// les tuiles de ce niveau (maxNativeZoom) au lieu de retirer la couche, et le bandeau de zoom le dit.
const SAT_MAP_MIN_ZOOM = 0;
const SAT_MAP_MAX_ZOOM = 18;
// Choix de période et de plafond de nuages des images Copernicus (audit satellite 3.1) : le serveur accepte toute
// période de 366 jours au plus et tout plafond de 0 à 100 ; le panneau en propose quelques-uns, que les liens reprennent
const CDSE_DAYS = [1, 7, 30, 90, 365];
const CDSE_MAXCC = [10, 30, 50, 100];
// Pastille d'une détection sans puissance radiative publiée : grise, hors de toute classe (jamais « < 10 MW »)
const FRP_UNPUBLISHED_COLOR = '#9e9e9e';
// Fichier PMTiles du fond local (même fichier que /map)
const LOCAL_PMTILES_URL = '/static/data/basemap.pmtiles';
// Couches de points dessinées sur le fond : ses noms et frontières restent visibles, pas de calque d'étiquettes
const POINT_LAYER_TYPES = ['firms_api', 'eumetview_frp'];

/**
 * Satellite Panel - Frontend JavaScript
 *
 * Gere l'interface utilisateur du panneau satellite :
 * - Chargement et affichage des couches par use case
 * - Navigation temporelle pour couches GIBS
 * - Mode comparaison (deux dates)
 * - Integration Leaflet avec support WMTS/WMS/XYZ
 * - Gestion mode avance Copernicus
 */

class SatellitePanel {
    constructor(config = {}) {
        this.config = {
            mapElementId: config.mapElementId || 'map',
            apiBaseUrl: config.apiBaseUrl || '/satellite/api',
            defaultCenter: config.defaultCenter || [48.8566, 2.3522],
            defaultZoom: config.defaultZoom || 5,
            ...config
        };

        // Etat
        this.map = null;
        this.baseLayer = null;       // Couche de fond (basemap), independante des overlays
        this.currentLayer = null;
        this.activeLayerObject = null;
        this.currentVintage = null;   // millésime choisi d'une mosaïque annuelle (null : celui par défaut de la couche)
        // Période des images Copernicus (audit satellite 3.1) : fin (null : aujourd'hui, UTC), durée en jours, plafond
        // de nuages ; dates d'acquisition de la vue lues sur le catalogue public (_acq : dernière lecture)
        this.cdsePeriod = { to: null, days: 30, maxcc: 30 };
        this._acq = null;
        this._selectionSeq = 0;       // numéro de la dernière sélection : une réponse plus ancienne n'affiche rien
        this._bannerTarget = null;    // zoom proposé par le bouton du bandeau (retour dans la plage exploitable)
        this.advancedMode = false;
        this.allLayersData = {};
        this.currentUseCase = 'all';
        this.currentSource = 'all';

        // Date navigation
        const yesterday = new Date();
        yesterday.setDate(yesterday.getDate() - 1);
        this.currentDate = yesterday.toISOString().split('T')[0];
        this._servedDate = null;   // date de l'image servie par GIBS, quand elle diffère de la date demandée

        // Compare mode
        this.compareMode = false;
        this.compareLayerA = null;
        this.compareLayerB = null;

        // Vue des ports (protocole C des masques d'eau, S35) : liste lue au chargement, port affiché, calque des zones
        this._ports = null;
        this._port = null;
        this._portOverlay = null;
        this._portSeq = 0;
        this._portZonesOn = true;
        this._portOpacity = 0.7;

        // YOLO / Zone drawing
        this._drawMode = false;
        this._drawStart = null;
        this._drawRect = null;
        this._drawDetectionLayer = null;


        console.log('[SAT] SatellitePanel initialise');
    }

    async init() {
        try {
            this._link = SatellitePanel._readPermalink(typeof location !== 'undefined' ? location.search : '');
            // Dictionnaire chargé ou langue changée : noms et descriptions des couches redits (audit 3.9)
            if (typeof document !== 'undefined' && document.addEventListener) {
                document.addEventListener('i18n:ready', () => this._onLangChange());
            }
            this.initMap();
            await this.loadLayers();
            await this.checkAdvancedStatus();
            this.loadSourceHealth();
            this.loadPorts();
            this.initDatePicker();
            this._restoreControlsState();
            this._refreshYoloQuota();
            await this._applyPermalink(this._link);
            return true;
        } catch (error) {
            console.error('[SAT] Erreur initialisation:', error);
            this.showToast(satT('init_error', 'Erreur d\'initialisation du panneau', {}), 'error');
            return false;
        }
    }

    _restoreControlsState() {
        if (localStorage.getItem('satelliteControlsCollapsed') === 'true') {
            const panel = document.getElementById('controlsPanel');
            if (panel) panel.classList.add('collapsed');
        }
        const labels = document.getElementById('labelsToggle');   // case « Noms et frontières » : le choix retenu
        if (labels) labels.checked = this._labelsWanted();
    }

    toggleControlsPanel() {
        const panel = document.getElementById('controlsPanel');
        if (!panel) return;
        panel.classList.toggle('collapsed');
        localStorage.setItem('satelliteControlsCollapsed', panel.classList.contains('collapsed'));
        setTimeout(() => this.map?.invalidateSize(), 350);
    }

    initMap() {
        // Maximum propre à la carte : sans lui, Leaflet prend le plus grand maxZoom des couches (le fond local n'en
        // déclare pas), et la carte restait bridée au niveau natif de la couche affichée
        const view = this._link && this._link.view;   // vue d'un permalien valide : la carte s'ouvre dessus
        this.map = L.map(this.config.mapElementId, {
            minZoom: SAT_MAP_MIN_ZOOM,
            maxZoom: SAT_MAP_MAX_ZOOM,
        }).setView(
            view ? view.center : this.config.defaultCenter,
            view ? view.zoom : this.config.defaultZoom
        );
        var bp = this.map.createPane('basemapPane');
        bp.style.zIndex = 100; bp.style.pointerEvents = 'none';
        // Fond par défaut : le modèle local servi par le site (même fichier que /map)
        this.baseLayer = this._localBaseLayer();
        this.baseLayer.addTo(this.map);
        this.map.on('zoomend', () => this._updateZoomBanner());
        // Feux FIRMS : rechargés quand la vue sort de ce qui est chargé, ou passage grille ↔ points (audit 3.6)
        this.map.on('moveend', () => this._onFIRMSMove());
        // Copernicus : dates d'acquisition relues quand la vue sort de l'emprise lue (audit 3.1)
        this.map.on('moveend', () => this._onCdseMove());
        // Couche GIBS à table de couleurs officielle : un clic lit la valeur du point, en intervalle (audit 3.8)
        this.map.on('click', ev => this._onValueClick(ev));
    }

    _localBaseLayer(layer) {
        layer = layer || {};
        return protomapsL.leafletLayer({
            url: layer.pmtiles_url || LOCAL_PMTILES_URL,
            flavor: layer.flavor || 'dark',
            attribution: layer.attribution || '&copy; OpenStreetMap | Protomaps',
            pane: 'basemapPane',
        });
    }

    // Couches du catalogue, fond par défaut (local) en tête de liste
    _orderedLayers() {
        return Object.entries(this.allLayersData || {})
            .sort((a, b) => (b[1].default === true) - (a[1].default === true));
    }

    _isBasemap(layer) {
        return !!layer && (layer.category === 'basemap' || layer.type === 'basemap');
    }

    // Plage exploitable d'une couche, lue dans le catalogue : min_zoom (niveau le plus large exploitable, où la sélection
    // la démarre) et native_zoom (dernier niveau servi par la source). Un champ absent reste absent (null) : pas de
    // départ imposé, pas de limite de tuiles inventée.
    _zoomRange(layer) {
        const int = v => (Number.isInteger(v) ? v : null);
        return { min: int(layer && layer.min_zoom), native: int(layer && layer.native_zoom) };
    }

    // Options Leaflet d'une couche tuilée : affichée jusqu'au maximum de la carte ; au-delà de son natif, tuiles de ce
    // niveau agrandies (maxNativeZoom). Une source à quota (Copernicus, EOS) ne reçoit aucune requête sous son min_zoom ;
    // une source qui ne sert rien sous un niveau (`source_min_zoom`, WorldCover : 6) non plus.
    _tileOptions(layer, extra = {}) {
        const { min, native } = this._zoomRange(layer);
        const opts = { ...extra, maxZoom: SAT_MAP_MAX_ZOOM };
        if (native !== null) opts.maxNativeZoom = Math.min(native, SAT_MAP_MAX_ZOOM);
        if (layer && layer.requires_auth && min !== null) opts.minZoom = min;
        const floor = Number.isInteger(layer && layer.source_min_zoom) ? layer.source_min_zoom : null;
        if (floor !== null) opts.minZoom = Math.max(opts.minZoom || 0, floor);
        return opts;
    }

    // La sélection démarre la couche à son niveau le plus large exploitable, centre conservé, quel que soit le zoom
    // d'où l'on part (demande de l'auteur du 07/12/2026). Résout une fois le zoom fini : l'emprise lue ensuite (FIRMS,
    // Copernicus) est celle de ce niveau, pas celle d'avant l'animation. Leaflet ignore un zoom demandé pendant un zoom
    // animé (molette, double clic) : la fin de ce zoom-là résout la première attente, d'où une seconde demande, une seule.
    _startAtMinZoom(layer, token) {
        // Couche ouverte par un permalien : la vue du lien est gardée (pour Copernicus, aucune tuile demandée au
        // zoom de départ avant de sauter au zoom du lien) ; le bandeau dit si elle est hors de la plage de la couche
        if (this._keepLinkView) return Promise.resolve();
        const { min } = this._zoomRange(layer);
        if (min === null) return Promise.resolve();
        const target = Math.max(this.map.getMinZoom(), Math.min(this.map.getMaxZoom(), min));
        const reached = () => this.map.getZoom() === target || this._stale(token);
        const zoomTo = () => new Promise(resolve => {
            this.map.once('zoomend', () => resolve());
            this.map.setZoom(target);
        });
        if (reached()) return Promise.resolve();
        return zoomTo().then(() => (reached() ? undefined : zoomTo()));
    }

    // Une sélection plus récente a remplacé celle-ci : sa réponse n'est pas affichée
    _stale(token) {
        return token !== undefined && token !== this._selectionSeq;
    }

    // ========================================
    // DATE NAVIGATION
    // ========================================

    initDatePicker() {
        const dateInput = document.getElementById('dateInput');
        if (dateInput) {
            dateInput.value = this.currentDate;
            this._updateDateLabel();
        }
    }

    setDate(date) {
        if (this.compareLayerA) this._clearCompareLayers();   // le rideau montrait d'autres dates : il se retire
        this.currentDate = date;
        this._servedDate = null;
        const dateInput = document.getElementById('dateInput');
        if (dateInput) dateInput.value = date;
        this._updateDateLabel();

        // Recharger la couche GIBS active : nouvelle demande, qui rend caduque toute réponse plus ancienne (date
        // précédente, ou couche choisie entre-temps)
        if (this.currentLayer && this.allLayersData[this.currentLayer]) {
            const layer = this.allLayersData[this.currentLayer];
            if (layer.type === 'gibs_wmts' && layer.date_support) {
                const token = ++this._selectionSeq;
                this.loadGIBSLayer(this.currentLayer, date, token)
                    .then(() => { if (!this._stale(token)) this._updateZoomBanner(); });
            }
        }
    }

    // Bornes des sélecteurs de dates : début de la série et dernière image servie, lus sur GIBS par le serveur (audit
    // satellite, 0.4). Une borne non lue reste vide, jamais devinée ; l'info-bulle dit la période ou ce qui manque.
    _setDateBounds(data) {
        const fr = iso => (iso ? String(iso).slice(0, 10).split('-').reverse().join('/') : null);
        const first = fr(data.first_date), last = fr(data.latest_date);
        const title = first && last ? satT('date_range', 'Images servies du {first} au {last}', { first, last })
            : [first ? satT('series_start', 'Série commencée le {first}', { first })
                : satT('series_start_unread', 'Début de la série non lu', {})
                    + (data.first_date_reason ? ` (${data.first_date_reason})` : ''),
               last ? satT('latest_served', 'dernière image servie le {last}', { last })
                : satT('latest_unread', 'dernière image servie non lue', {})].join(' ; ');
        ['dateInput', 'compareDateA', 'compareDateB'].forEach(id => {
            const input = document.getElementById(id);
            if (!input) return;
            input.min = data.first_date || '';
            input.max = data.latest_date || '';
            input.title = title;
        });
    }

    _updateDateLabel() {
        const label = document.getElementById('dateLabel');
        if (!label) return;
        const long = iso => {
            const d = new Date(iso + 'T00:00:00Z');
            return Number.isNaN(d.getTime()) ? iso
                : d.toLocaleDateString(SAT_LOCALES[satLang()] || 'fr-FR',
                    { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
        };
        // Date demandée, et date de l'image que GIBS sert quand elle en diffère (composite, dernière image disponible)
        label.textContent = this._servedDate && this._servedDate !== this.currentDate
            ? `${long(this.currentDate)} · ${satT('image_of', 'image du {date}', { date: long(this._servedDate) })}`
            : long(this.currentDate);
    }

    // Message d'une couche GIBS : la date de l'image servie, lue sur GIBS par le serveur, et non la date demandée
    // (audit satellite du 07/12/2026, B1 et B7 ; PR S5) ; dite non vérifiée quand GIBS n'a pas répondu ; une dernière
    // image plus ancienne que le délai habituel du produit est dite (série en retard ou arrêtée).
    _gibsServedMessage(layer, data) {
        const fr = iso => {
            if (!iso) return null;
            const [y, m, d] = String(iso).slice(0, 10).split('-');
            return `${d}/${m}/${y}`;
        };
        if (data.served_check !== 'verified') {
            const why = data.unverified_reason ? ` : ${data.unverified_reason}` : '';
            return { type: 'warning',
                text: `${SatellitePanel._text(layer, 'name')} — ${fr(data.date) || satT('latest_image', 'dernière image', {})} `
                    + `(${satT('served_unverified', 'date servie non vérifiée', {})}${why})` };
        }
        let when = satT('image_of', 'image du {date}', { date: fr(data.date) });
        if (data.time) {
            when = satT('image_of_time', 'image du {date} à {time} UTC',
                { date: fr(data.time), time: String(data.time).slice(11, 16) });
        }
        // Référence millésimée (GPW : « estimation pour 2020 ») : son millésime ; mosaïque sans date lisible (temps fictif
        // d'une couche intemporelle, écarté par le serveur) : dite non datée, jamais « mosaïque de 2899 » (audit § 29)
        else if (!layer.date_support) {
            when = data.vintage_label
                || (data.date ? satT('mosaic_of', 'mosaïque de {year}', { year: String(data.date).slice(0, 4) })
                    : satT('mosaic_undated', 'mosaïque non datée par GIBS', {}));
        }
        let text = `${SatellitePanel._text(layer, 'name')} — ${when}`;
        let type = 'success';
        if (data.requested_date && data.requested_date !== data.date) {
            text += ` (${satT('requested', 'demandée : {date}', { date: fr(data.requested_date) })})`;
            type = 'info';
        }
        if (data.stale_series) {
            text += ' ; ' + satT('stale', 'dernière image servie le {date}, au-delà du délai habituel : série en retard ou arrêtée',
                { date: fr(data.latest_date) });
            type = 'warning';
        }
        if (layer.gibs_colormap) text += ' — ' + satT('click_reads', 'clic sur la carte : valeur du point, en intervalle', {});
        return { text, type };
    }

    _showDateBar(show) {
        const bar = document.getElementById('dateControlBar');
        if (bar) bar.classList.toggle('visible', show);
    }

    // ── Mosaïque annuelle (Sentinel-2 cloudless d'EOX, audit satellite 3.3) ──
    // Une mosaïque sans nuages par année : l'image d'une année, pas l'état actuel. Le panneau dit l'année montrée, les
    // années de ses données quand elles diffèrent (2018 contient aussi 2017) et sa licence ; l'attribution d'EOX suit
    // le millésime.

    /** Millésime demandé s'il existe, sinon celui par défaut de la couche (le plus récent) ; null sans millésimes. */
    static _vintageOf(layer, year) {
        const list = layer && Array.isArray(layer.vintages) ? layer.vintages : [];
        if (!list.length) return null;
        return list.find(v => v.year === Number(year)) || list.find(v => v.year === layer.vintage) || list[0];
    }

    _xyzLayer(layer, vintage, extra = {}) {
        return L.tileLayer((vintage || layer).url_template, this._tileOptions(layer, {
            attribution: (vintage && vintage.attribution) || layer.attribution || '',
            subdomains: layer.subdomains || ['a', 'b', 'c'],
            ...extra,
        }));
    }

    _showVintageBar(layer, vintage) {
        const bar = document.getElementById('vintageControlBar');
        if (bar) bar.classList.toggle('visible', !!vintage);
        if (!vintage) return;
        const select = document.getElementById('vintageSelect');
        if (select) {
            select.replaceChildren(...layer.vintages.map(v => {
                const option = document.createElement('option');
                option.value = String(v.year);
                option.textContent = String(v.year);
                return option;
            }));
            select.value = String(vintage.year);
        }
        const info = document.getElementById('vintageInfo');
        if (info) {
            const data = vintage.data_years !== String(vintage.year)
                ? ` (${satT('vintage_data', 'données {years}', {
                    years: String(vintage.data_years).replace(' & ', satT('and', ' et ', {})) })})` : '';
            info.textContent = `${satT('mosaic_year', 'mosaïque {year}', { year: vintage.year })}${data}`;    // la licence : infobulle et attribution (la barre
                                                                     // passerait sous le panneau des contrôles)
            info.title = vintage.license.includes('NC')
                ? satT('licence_nc', 'Licence {licence} : usage non commercial, avec attribution à EOX', { licence: vintage.license })
                : satT('licence_free', 'Licence {licence} : libre, avec attribution à EOX', { licence: vintage.license });
        }
    }

    /** Change le millésime affiché, sans changer la vue ni l'opacité choisie. */
    setVintage(year) {
        const layer = this.currentLayer ? this.allLayersData[this.currentLayer] : null;
        const vintage = SatellitePanel._vintageOf(layer, year);
        if (!vintage || vintage.year !== Number(year)) {
            this.showToast(satT('vintage_absent', 'Millésime {year} absent de cette couche', { year }), 'warning');
            return;
        }
        this.currentVintage = vintage.year;
        if (this.compareLayerA) this._clearCompareLayers();   // le rideau montrait d'autres millésimes : il se retire
        if (this.activeLayerObject) this.map.removeLayer(this.activeLayerObject);
        this.activeLayerObject = this._xyzLayer(layer, vintage, {
            opacity: Number.isFinite(this._opacity) ? this._opacity : 1,
        }).addTo(this.map);
        this._showVintageBar(layer, vintage);
        this._updateLabels();
        this.showToast(satT('vintage_loaded', 'Mosaïque {year} chargée', { year: vintage.year }), 'success');
    }

    // ========================================
    // VALEUR D'UN POINT (audit satellite 3.8)
    // ========================================

    // Une couche GIBS dont les tuiles n'ont que les couleurs de sa table officielle (`gibs_colormap`, 17 couches) se lit
    // en un point : le serveur prend le pixel au niveau natif de l'image servie et rend l'intervalle (ou la classe) de
    // sa couleur. Le panneau l'affiche tel quel, avec la date de l'image et la taille du pixel ; rien n'est arrondi en
    // un nombre unique. Pas de lecture pendant une comparaison ni pendant le tracé d'une zone.

    static _num(v, digits = 4) {
        const n = Number(v);
        if (!Number.isFinite(n)) return String(v);
        return satDecimal(String(Number(n.toFixed(digits))));
    }

    static _unitFr(u) {
        return ({ 'mm/hr': 'mm/h', 'persons / km²': satT('unit_people', 'hab./km²', {}),
            DU: satT('unit_du', 'DU (unités Dobson)', {}) })[u] || u || '';
    }

    /** Intervalle lu, en français : « 18,9 à 19,05 °C », « moins de 1,5 DU », « 4,5 DU et plus » ; K : aussi en °C. */
    static _intervalText(r) {
        const unit = SatellitePanel._unitFr(r.units);
        const u = unit ? ` ${unit}` : '';
        const n = SatellitePanel._num;
        let text;
        if (r.min === null && r.max === null) text = satT('any_value', 'toute valeur', {});
        else if (r.min === null) text = satT('less_than', 'moins de {max}', { max: n(r.max) + u });
        else if (r.max === null) text = satT('and_more', '{min} et plus', { min: n(r.min) + u });
        else if (r.min === r.max) text = `${n(r.min)}${u}`;
        else text = satT('range', '{min} à {max}', { min: n(r.min), max: n(r.max) + u });
        if (r.units === 'K' && r.min !== null && r.max !== null) {
            text += ` (${satT('range', '{min} à {max}', { min: n(r.min - 273.15, 2), max: `${n(r.max - 273.15, 2)} °C` })})`;
        }
        return text;
    }

    static _classFr(label) {
        const known = {
            'No Water': () => satT('cls_no_water', 'pas d\'eau', {}),
            'Surface Water': () => satT('cls_surface_water', 'eau de surface habituelle', {}),
            'Recurring Flood': () => satT('cls_recurring_flood', 'inondation récurrente', {}),
            'Flood': () => satT('cls_flood', 'inondation', {}),
            'Insufficient Data': () => satT('cls_insufficient', 'données insuffisantes', {}),
            'No Disturbance': () => satT('cls_no_disturbance', 'observé, sans perturbation', {}),
            'First Detection < 50%': () => satT('cls_first_lt50', 'première détection, perte < 50 %', {}),
            'Provisional < 50%': () => satT('cls_prov_lt50', 'provisoire, perte < 50 %', {}),
            'Confirmed < 50%': () => satT('cls_conf_lt50', 'confirmée, perte < 50 %', {}),
            'First Detection >= 50%': () => satT('cls_first_ge50', 'première détection, perte ≥ 50 %', {}),
            'Provisional >= 50%': () => satT('cls_prov_ge50', 'provisoire, perte ≥ 50 %', {}),
            'Confirmed >= 50%': () => satT('cls_conf_ge50', 'confirmée, perte ≥ 50 %', {}),
            'Confirmed < 50% finished': () => satT('cls_conf_lt50_done', 'confirmée, perte < 50 %, terminée', {}),
            'Confirmed >= 50% finished': () => satT('cls_conf_ge50_done', 'confirmée, perte ≥ 50 %, terminée', {}),
            'No Data': () => satT('cls_no_data', 'pas de donnée', {}),
            'Fill': () => satT('cls_no_data', 'pas de donnée', {}),
            'Insignificant': () => satT('cls_insignificant', 'négligeable', {}),
        };
        return known[label] ? known[label]() : satT('nasa_label', '{label} (libellé NASA)', { label });
    }

    /** Texte de la lecture d'un point (réponse de /gibs/value), en lignes. */
    static _valueLines(layer, data) {
        const lines = [SatellitePanel._text(layer, 'name')];
        if (!data || !data.success) {
            lines.push(satT('no_value_read', 'Aucune valeur lue : {reason}',
                { reason: (data && data.error) || satT('not_available', 'non disponible', {}) }));
            return lines;
        }
        if (data.state === 'value') {
            const r = data.reading;
            lines.push(r.kind === 'class' ? SatellitePanel._classFr(r.label) : SatellitePanel._intervalText(r));
        } else {
            const what = (data.transparent || []).map(t => (t.kind === 'nodata' || !t.interval
                ? SatellitePanel._classFr(t.label || 'No Data')
                : SatellitePanel._intervalText({ ...t.interval, units: t.units })));
            lines.push(satT('no_value_readable', 'Aucune valeur lisible : {list} (indiscernables : la table ne les colore pas)',
                { list: [...new Set(what)].join(satT('or', ', ou ', {})) }));
        }
        const fr = SatellitePanel._frDate;
        const when = data.vintage_label || (data.date ? satT('image_of', 'image du {date}', { date: fr(data.date) })
            : satT('image_undated', 'image non datée', {}));
        const checked = data.served_check === 'verified' ? '' : ` (${satT('served_unverified', 'date servie non vérifiée', {})})`;
        lines.push(`${when}${checked} · ${satT('pixel_size', 'pixel d\'environ {m} m', { m: data.pixel_m })} · `
            + satT('official_table', 'table officielle GIBS {name}', { name: data.colormap.name }));
        return lines;
    }

    async _onValueClick(ev) {
        const layerId = this.currentLayer;
        const layer = layerId ? this.allLayersData[layerId] : null;
        if (!layer || !layer.gibs_colormap || this._drawMode || this.compareLayerA || !ev || !ev.latlng) return;
        const lat = ev.latlng.lat;
        const lon = ((ev.latlng.lng + 180) % 360 + 360) % 360 - 180;      // la carte peut faire plusieurs tours du monde
        const q = new URLSearchParams({ layer: layerId, lat: lat.toFixed(5), lon: lon.toFixed(5) });
        if (layer.date_support) q.set('date', this.currentDate);
        let data = null;
        try {
            const resp = await fetch(`${this.config.apiBaseUrl}/gibs/value?${q.toString()}`);
            try { data = await resp.json(); } catch (_) { data = null; }
        } catch (error) {
            data = { success: false, error: satT('server_unreachable', 'serveur injoignable ({detail})', { detail: error.message }) };
        }
        if (this.currentLayer !== layerId) return;                          // couche changée entre-temps
        const lines = SatellitePanel._valueLines(layer, data);
        const html = `<b>${escapeHtml(lines[0])}</b><br>${lines.slice(1).map(l => escapeHtml(l)).join('<br>')}`;
        this._valuePopup = L.popup({ maxWidth: 320 }).setLatLng(ev.latlng).setContent(html).openOn(this.map);
    }

    // ========================================
    // RIDEAU DE COMPARAISON (audit satellite 3.2)
    // ========================================

    // Deux images de la même couche, côte à côte de part et d'autre d'un rideau que l'on fait glisser : deux dates
    // GIBS, deux périodes Copernicus (même durée, même plafond de nuages), deux millésimes Sentinel-2 cloudless. Chaque
    // côté dit sa date (celle de l'image servie pour GIBS). Pendant la comparaison, la couche active est retirée de la
    // carte (elle passait sous les deux images, à demi visibles : on ne savait plus ce que l'on regardait) ; elle revient
    // à la sortie. Avant : deux images GIBS superposées en transparence, et rien pour les autres sources.

    /** Ce que l'on peut comparer d'une couche : 'gibs' (dates), 'cdse' (périodes), 'vintage' (millésimes), ou null. */
    static _compareKind(layerId, layer) {
        if (!layer) return null;
        if (layer.type === 'gibs_wmts' && layer.date_support) return 'gibs';
        if (SatellitePanel._isCdse(layerId, layer)) return 'cdse';
        if (Array.isArray(layer.vintages) && layer.vintages.length > 1) return 'vintage';
        return null;
    }

    _showCompareBar(show) {
        const bar = document.getElementById('compareControl');
        if (bar) bar.classList.toggle('visible', show);
        // Replier le contenu quand on cache la barre
        if (!show) {
            this.compareMode = false;
            const content = document.getElementById('compareModeContent');
            if (content) content.style.display = 'none';
            const btn = document.getElementById('compareModeBtn');
            if (btn) btn.style.background = '';
            this._clearCompareLayers();
        }
    }

    toggleCompareMode() {
        const layer = this.currentLayer ? this.allLayersData[this.currentLayer] : null;
        const kind = SatellitePanel._compareKind(this.currentLayer, layer);
        if (!this.compareMode && !kind) {
            this.showToast(satT('cmp_choose_layer',
                'Comparaison : choisir une couche GIBS datée, une couche Copernicus ou la mosaïque Sentinel-2 cloudless', {}),
            'warning');
            return;
        }
        this.compareMode = !this.compareMode;
        const btn = document.getElementById('compareModeBtn');
        const content = document.getElementById('compareModeContent');
        if (!this.compareMode) {
            if (btn) btn.style.background = '';
            if (content) content.style.display = 'none';
            this._clearCompareLayers();
            return;
        }
        if (btn) btn.style.background = '#7b1fa2';
        if (content) content.style.display = 'block';
        const label = document.getElementById('compareLayerLabel');
        if (label) label.textContent = SatellitePanel._text(layer, 'name');
        const show = (id, on) => { const el = document.getElementById(id); if (el) el.style.display = on ? '' : 'none'; };
        show('compareDates', kind !== 'vintage');
        show('compareYears', kind === 'vintage');
        const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
        const minus = (iso, n) => {
            const d = new Date(iso + 'T00:00:00Z');
            d.setUTCDate(d.getUTCDate() - n);
            return d.toISOString().slice(0, 10);
        };
        if (kind === 'gibs') {
            set('compareDateA', minus(this.currentDate, 30));
            set('compareDateB', this.currentDate);
        } else if (kind === 'cdse') {
            // Deux périodes de même durée, la seconde finissant à la fin de la période affichée, la première avant
            const p = SatellitePanel._cdsePeriodOf(this.cdsePeriod, SatellitePanel._todayUTC());
            set('compareDateA', minus(p.to, Math.max(p.days, 30)));
            set('compareDateB', p.to);
        } else {
            const years = layer.vintages.map(v => String(v.year));
            for (const id of ['compareYearA', 'compareYearB']) {
                const select = document.getElementById(id);
                if (!select) continue;
                select.replaceChildren(...years.map(y => Object.assign(document.createElement('option'),
                    { value: y, textContent: y })));
            }
            const shown = SatellitePanel._vintageOf(layer, this.currentVintage);
            set('compareYearA', years[years.length - 1]);
            set('compareYearB', String(shown.year));
        }
        this.showToast(satT('cmp_howto', 'Comparaison : choisir les deux dates, puis « Mettre à jour » ; faire glisser le rideau', {}),
            'info');
    }

    /** Les deux côtés du rideau : {url, label, options} chacun, ou {error}. */
    async _compareSides(kind, layer) {
        const val = id => (document.getElementById(id) || {}).value;
        const fr = SatellitePanel._frDate;
        if (kind === 'gibs') {
            const out = [];
            for (const [side, date] of [['A', val('compareDateA')], ['B', val('compareDateB')]]) {
                if (!date) return { error: satT('cmp_date_missing', 'date {side} absente', { side }) };
                let data = null;
                try {
                    const resp = await fetch(`${this.config.apiBaseUrl}/layer-url/${this.currentLayer}?date=${date}`);
                    data = await resp.json();
                } catch (e) {
                    return { error: satT('cmp_side', 'côté {side} : {reason}',
                        { side, reason: satT('server_unreachable', 'serveur injoignable ({detail})', { detail: e.message }) }) };
                }
                if (!data || !data.success) {
                    return { error: satT('cmp_side', 'côté {side} : {reason}',
                        { side, reason: (data && data.error) || satT('not_available', 'non disponible', {}) }) };
                }
                const verified = data.served_check === 'verified';
                const when = verified ? satT('image_of', 'image du {date}', { date: fr(data.date) })
                    : `${fr(date)} (${satT('served_unverified', 'date servie non vérifiée', {})})`;
                const asked = verified && data.date !== date ? ` (${satT('requested', 'demandée : {date}', { date: fr(date) })})` : '';
                out.push({ url: data.url, label: `${side} — ${when}${asked}`,
                    options: { attribution: layer.attribution || '&copy; NASA EOSDIS GIBS' } });
            }
            return { sides: out };
        }
        if (kind === 'cdse') {
            if (!this._cdseBaseUrl) return { error: satT('cmp_cdse_not_loaded', 'couche Copernicus non chargée', {}) };
            const today = SatellitePanel._todayUTC();
            const out = [];
            for (const [side, to] of [['A', val('compareDateA')], ['B', val('compareDateB')]]) {
                if (!/^\d{4}-\d{2}-\d{2}$/.test(String(to || '')) || to > today) {
                    return { error: satT('cmp_end_invalid', 'fin de période {side} invalide (AAAA-MM-JJ, au plus aujourd\'hui)', { side }) };
                }
                const p = SatellitePanel._cdsePeriodOf({ ...this.cdsePeriod, to }, today);
                const when = p.days === 1 ? satT('image_of', 'image du {date}', { date: fr(p.to) })
                    : satT('from_to', 'du {from} au {to}', { from: fr(p.from), to: fr(p.to) });
                out.push({ url: `${this._cdseBaseUrl}?${SatellitePanel._cdseQuery(p)}`, period: p,
                    label: `${side} — ${when}, ${satT('clouds_max', 'nuages ≤ {pct} %', { pct: p.maxcc })}`,
                    options: { tileSize: 512, zoomOffset: -1, attribution: layer.attribution || '&copy; Copernicus Sentinel Data' } });
            }
            return { sides: out };
        }
        const out = [];
        for (const [side, year] of [['A', val('compareYearA')], ['B', val('compareYearB')]]) {
            const v = SatellitePanel._vintageOf(layer, year);
            if (!v || v.year !== Number(year)) return { error: satT('cmp_vintage_absent', 'millésime {side} absent de la couche', { side }) };
            out.push({ url: v.url_template, label: `${side} — ${satT('mosaic_year', 'mosaïque {year}', { year: v.year })}`,
                options: { attribution: v.attribution || layer.attribution || '', subdomains: layer.subdomains || ['a', 'b', 'c'] } });
        }
        return { sides: out };
    }

    async updateCompare() {
        if (!this.compareMode || !this.currentLayer) return;
        const layerId = this.currentLayer;
        const layer = this.allLayersData[layerId];
        const kind = SatellitePanel._compareKind(layerId, layer);
        if (!kind) {
            this.showToast(satT('cmp_not_comparable', 'Cette couche ne se compare pas', {}), 'warning');
            return;
        }
        const got = await this._compareSides(kind, layer);
        if (this.currentLayer !== layerId || !this.compareMode) return;      // couche changée entre-temps
        if (got.error) {
            this.showToast(satT('cmp_impossible', 'Comparaison impossible : {reason}', { reason: got.error }), 'warning');
            return;
        }
        this._clearCompareLayers();
        // La couche active sort de la carte le temps de la comparaison
        if (this.activeLayerObject && this.map.hasLayer(this.activeLayerObject)) {
            this.map.removeLayer(this.activeLayerObject);
            this._compareHidActive = this.activeLayerObject;
        }
        // La barre du millésime parle de la couche retirée : elle se masque le temps de la comparaison
        const vbar = document.getElementById('vintageControlBar');
        if (kind === 'vintage' && vbar) vbar.classList.toggle('visible', false);
        const [a, b] = got.sides.map(side => L.tileLayer(side.url, this._tileOptions(layer, { ...side.options, opacity: 1 }))
            .addTo(this.map));
        if (kind === 'cdse') {
            [a, b].forEach(t => {
                t.on('tileerror', ev => this._onCopernicusTileError(layer, ev));
                t.on('tileload', () => this._refreshQuotaSoon());
            });
        }
        this.compareLayerA = a;
        this.compareLayerB = b;
        this._compareLabels = got.sides.map(sd => sd.label);
        this._showCurtain(true);
        this._onCompareMove = () => this._clipCompare();
        this.map.on('move', this._onCompareMove);
        this.map.on('zoomend', this._onCompareMove);
        this.map.on('resize', this._onCompareMove);
        this._clipCompare();
        this.showToast(satT('cmp_shown', 'Comparaison : {sides}', { sides: got.sides.map(sd => sd.label).join(' | ') })
            + (kind === 'cdse' ? ' ; ' + satT('cmp_quota_both', 'deux images : leurs tuiles sont comptées l\'une et l\'autre dans le quota', {})
                : ''), 'info');
    }

    /** Position du rideau, de 0 (tout B) à 100 (tout A). */
    updateCompareSlider(value) {
        const v = Number(value);
        if (!Number.isFinite(v)) return;
        this._curtain = Math.min(1, Math.max(0, v / 100));
        this._clipCompare();
    }

    // Chaque image est coupée à la verticale du rideau : A à gauche, B à droite. Le découpage suit la carte (les
    // tuiles sont posées en coordonnées de calque, qui glissent avec elle), d'où son recalcul à chaque déplacement.
    _clipCompare() {
        const a = this.compareLayerA, b = this.compareLayerB;
        if (!a || !b || !this.map) return;
        const f = Number.isFinite(this._curtain) ? this._curtain : 0.5;
        const size = this.map.getSize();
        const nw = this.map.containerPointToLayerPoint([0, 0]);
        const se = this.map.containerPointToLayerPoint([size.x, size.y]);
        const x = nw.x + size.x * f;
        const ca = a.getContainer && a.getContainer(), cb = b.getContainer && b.getContainer();
        if (ca) ca.style.clip = `rect(${nw.y}px, ${x}px, ${se.y}px, ${nw.x}px)`;
        if (cb) cb.style.clip = `rect(${nw.y}px, ${se.x}px, ${se.y}px, ${x}px)`;
        const line = this._curtainEls && this._curtainEls.line;
        if (line) line.style.left = `${f * 100}%`;
    }

    // Le rideau : une ligne et sa poignée, posées sur la carte, et les étiquettes des deux côtés. La poignée se fait
    // glisser (la carte ne bouge pas pendant ce temps) ; le curseur de la barre fait de même.
    _showCurtain(on) {
        const host = this.map && this.map.getContainer ? this.map.getContainer() : null;
        if (!on) {
            if (this._curtainEls) Object.values(this._curtainEls).forEach(el => el && el.remove && el.remove());
            this._curtainEls = null;
            return;
        }
        if (!host || this._curtainEls) {
            this._labelCurtain();
            return;
        }
        const mk = cls => { const el = document.createElement('div'); el.className = cls; host.appendChild(el); return el; };
        const line = mk('sat-curtain');
        const handle = document.createElement('div');
        handle.className = 'sat-curtain-handle';
        handle.title = satT('curtain_drag', 'Faire glisser le rideau', {});
        line.appendChild(handle);
        const labelA = mk('sat-curtain-label sat-curtain-a');
        const labelB = mk('sat-curtain-label sat-curtain-b');
        this._curtainEls = { line, labelA, labelB };
        const move = ev => {
            const r = host.getBoundingClientRect();
            if (!r.width) return;
            this.updateCompareSlider(((ev.clientX - r.left) / r.width) * 100);
            const slider = document.getElementById('compareSlider');
            if (slider) slider.value = String(Math.round(this._curtain * 100));
        };
        const stop = () => {
            document.removeEventListener('pointermove', move);
            document.removeEventListener('pointerup', stop);
            if (this.map.dragging) this.map.dragging.enable();
        };
        handle.addEventListener('pointerdown', ev => {
            if (ev.preventDefault) ev.preventDefault();
            if (ev.stopPropagation) ev.stopPropagation();
            if (this.map.dragging) this.map.dragging.disable();
            document.addEventListener('pointermove', move);
            document.addEventListener('pointerup', stop);
        });
        this._labelCurtain();
    }

    _labelCurtain() {
        const els = this._curtainEls;
        if (!els) return;
        const [la, lb] = this._compareLabels || ['A', 'B'];
        els.labelA.textContent = la;
        els.labelB.textContent = lb;
    }

    _clearCompareLayers() {
        if (this.compareLayerA) { this.map.removeLayer(this.compareLayerA); this.compareLayerA = null; }
        if (this.compareLayerB) { this.map.removeLayer(this.compareLayerB); this.compareLayerB = null; }
        if (this._onCompareMove && this.map) {
            this.map.off('move', this._onCompareMove);
            this.map.off('zoomend', this._onCompareMove);
            this.map.off('resize', this._onCompareMove);
            this._onCompareMove = null;
        }
        this._showCurtain(false);
        // La couche active revient, si elle est toujours celle de la sélection
        const hid = this._compareHidActive;
        this._compareHidActive = null;
        if (hid && hid === this.activeLayerObject && this.map && !this.map.hasLayer(hid)) {
            hid.addTo(this.map);
            const layer = this.currentLayer ? this.allLayersData[this.currentLayer] : null;
            const vintage = SatellitePanel._vintageOf(layer, this.currentVintage);
            if (vintage) this._showVintageBar(layer, vintage);
        }
    }

    // ========================================
    // LAYERS - CHARGEMENT
    // ========================================

    async loadLayers() {
        try {
            this.showLoading(true);
            const response = await fetch(`${this.config.apiBaseUrl}/layers?limit=200`);
            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const data = await response.json();
            if (!data.success) throw new Error(data.error || 'Erreur chargement couches');

            this.allLayersData = data.layers;
            this.advancedMode = data.advanced_enabled;

            this.displayLayersByUseCase('all');
            this.updateLayerSelect();

            const layerCount = data.pagination?.total || Object.keys(data.layers || {}).length;
            console.log(`[SAT] ${layerCount} couches chargees`);
            this.showToast(satT('layers_available', '{n} couches disponibles', { n: layerCount }), 'success');
        } catch (error) {
            console.error('[SAT] Erreur chargement couches:', error);
            this.showToast(satT('layers_failed', 'Impossible de charger les couches', {}), 'error');
        } finally {
            this.showLoading(false);
        }
    }

    // Santé mesurée des sources (audit satellite, 0.6 ; défaut B6) : ce que le serveur a mesuré, et quand, au lieu d'un
    // compte de couches déclarées (le « ✓ » de FIRMS s'affichait pendant que FIRMS ne renvoyait rien).
    async loadSourceHealth() {
        const healthDiv = document.getElementById('sourceHealth');
        if (!healthDiv) return;
        const colors = { ok: '#4caf50', partial: '#ff9800', failed: '#f44336', unknown: '#777', not_configured: '#777' };
        const words = { ok: satT('h_ok', 'opérationnelle', {}), partial: satT('h_partial', 'partielle', {}),
                        failed: satT('h_failed', 'en échec', {}), unknown: satT('h_unknown', 'non mesurée', {}),
                        not_configured: satT('h_not_configured', 'non configurée', {}) };
        let data = null;
        try {
            const resp = await fetch(`${this.config.apiBaseUrl}/sources/health`);
            try { data = await resp.json(); } catch (_) { data = null; }
            if (!resp.ok || !data || !data.success) throw new Error((data && data.error) || `HTTP ${resp.status}`);
        } catch (error) {
            healthDiv.textContent = satT('h_unavailable', 'Santé des sources non disponible ({detail})', { detail: error.message });
            return;
        }
        healthDiv.textContent = '';
        ['firms', 'eumetview', 'gibs', 'worldcover', 'copernicus'].forEach(id => {
            const s = (data.sources || {})[id];
            if (!s) return;
            const item = document.createElement('span');
            item.dataset.source = id;
            item.dataset.state = s.state;
            item.style.marginRight = '10px';
            const dot = document.createElement('span');
            dot.style.cssText = `display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:3px;` +
                `background:${colors[s.state] || '#777'};`;
            const label = document.createElement('span');
            label.textContent = `${s.label} : ${words[s.state] || s.state}`;
            item.appendChild(dot);
            item.appendChild(label);
            item.title = this._sourceHealthDetail(id, s, data.checked_at);
            healthDiv.appendChild(item);
        });
    }

    _sourceHealthDetail(id, s, checkedAt) {
        const age = m => (m == null ? null : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}`);
        const at = iso => (iso ? String(iso).replace('T', ' ').replace(/:\d\d(\.\d+)?Z$/, '') + ' UTC' : null);
        const loc = SAT_LOCALES[satLang()] || 'fr-FR';
        const fmt = n => (n == null ? null : Number(n).toLocaleString(loc));
        const lines = [];
        if (s.reason) lines.push(s.reason);
        if (id === 'firms') {
            Object.entries(s.satellites || {}).forEach(([sat, e]) => {
                if (!e.success) { lines.push(`${sat} : ${satT('h_failed', 'en échec', {})}${e.error ? ` (${e.error})` : ''}`); return; }
                const last = e.latest_acquisition
                    ? ', ' + satT('h_last_acq', 'dernière acquisition {at} (il y a {age})', { at: at(e.latest_acquisition), age: age(e.age_minutes) })
                    : (e.latest_reason ? ` (${e.latest_reason})` : '');
                lines.push(`${sat} : ${satT('h_detections_24h', '{n} détections en 24 h', { n: fmt(e.count) })}${last}`);
            });
            if (s.grid_generated_at) {
                lines.push(satT('h_grid', 'Grille mondiale calculée {at} (il y a {age})', { at: at(s.grid_generated_at), age: age(s.grid_age_minutes) }));
            }
            const cc = s.cross_check;
            if (cc && cc.success) {
                // Parts publiées telles quelles : ni seuil ni verdict (méthodologie, § 1.12)
                const pct = x => (x == null ? satT('h_not_computed', 'non calculée', {})
                    : `${(x * 100).toLocaleString(loc, { maximumFractionDigits: 1 })} %`);
                lines.push(satT('h_cross', 'Contrôle croisé avec Sentinel-3 SLSTR (24 h, cellules de {cell}°) : {a} des {na} détections SLSTR '
                    + 'dans une cellule FIRMS, {b} des {nb} détections FIRMS dans une cellule SLSTR', {
                    cell: satDecimal(cc.cell_deg), a: pct(cc.slstr_in_firms_cells.share), na: fmt(cc.slstr.detections),
                    b: pct(cc.firms_in_slstr_cells.share), nb: fmt(cc.firms.detections) })
                    + (cc.partial ? ` (${satT('h_partial_list', 'partiel : {list}', { list: (cc.incomplete || []).join(' ; ') })})` : ''));
            } else if (cc) {
                lines.push(satT('h_cross_unavailable', 'Contrôle croisé avec Sentinel-3 SLSTR non disponible ({reason})',
                    { reason: cc.error || satT('h_reason_unknown', 'raison inconnue', {}) }));
            }
        } else if (id === 'eumetview') {
            Object.values(s.layers || {}).forEach(l => {
                lines.push(l.success
                    ? `${l.satellite} : ${satT('h_last_obs', 'dernière observation {at} (il y a {age})', { at: at(l.latest_observation), age: age(l.age_minutes) })}`
                    : `${l.satellite} : ${l.error || satT('h_failed', 'en échec', {})}`);
            });
        } else if (id === 'gibs') {
            lines.push(satT('h_gibs_verified', '{v} couche(s) sur {n} avec une image servie vérifiée', { v: s.verified || 0, n: s.layers_checked || 0 }));
            (s.stale || []).forEach(x => lines.push(satT('h_stale', 'En retard ou arrêtée : {layer} (dernière image {date})',
                { layer: x.layer, date: x.latest_date })));
            (s.no_data || []).forEach(x => lines.push(satT('h_no_image', 'Sans image : {layer}', { layer: x })));
            (s.unverified || []).forEach(x => lines.push(satT('h_unverified', 'Non vérifiée : {layer}', { layer: x.layer })
                + (x.reason ? ` (${x.reason})` : '')));
        } else if (id === 'worldcover') {
            if (s.vintage) {
                lines.push(satT('h_wc_vintage', 'Carte de {year} (pas l\'état présent)', { year: s.vintage }) + (s.source ? `, ${s.source}` : ''));
            }
            if (s.state === 'ok') lines.push(satT('h_wc_witness', 'Tuile témoin servie aux couleurs de la légende officielle', {}));
        } else if (id === 'copernicus') {
            if (s.token_age_minutes != null) {
                lines.push(satT('h_token', 'Jeton du serveur obtenu il y a {age}, valable encore {left}',
                    { age: age(s.token_age_minutes), left: age(s.token_expires_in_minutes) }));
            }
            if (s.last_refresh && !s.last_refresh.success) {
                lines.push(satT('h_refresh_failed', 'Dernier renouvellement en échec ({reason}) à {at}',
                    { reason: s.last_refresh.error || satT('h_reason_unknown', 'raison inconnue', {}), at: at(s.last_refresh.at) }));
            }
            if (s.last_tile) {
                lines.push(s.last_tile.success
                    ? satT('h_tile_ok', 'Dernière tuile demandée à Copernicus par le serveur : servie, il y a {age}', { age: age(s.last_tile.age_minutes) })
                    : satT('h_tile_failed', 'Dernière tuile demandée à Copernicus par le serveur : {reason}, il y a {age}',
                        { reason: s.last_tile.error || satT('h_failed', 'en échec', {}), age: age(s.last_tile.age_minutes) }));
            } else if (s.tiles) {
                lines.push(satT('h_tiles', 'Tuiles : {state}', { state: s.tiles }));
            }
        }
        if (checkedAt) lines.push(satT('h_measured', 'Mesuré {at}', { at: at(checkedAt) }));
        return lines.join('\n');
    }

    // ========================================
    // LAYERS - AFFICHAGE PAR USE CASE
    // ========================================

    switchUseCase(useCase, clickedElement) {
        // Désactiver uniquement les tabs du même groupe
        const tabsContainer = clickedElement?.parentElement;
        if (tabsContainer) {
            tabsContainer.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
        }
        if (clickedElement) clickedElement.classList.add('active');
        this.currentUseCase = useCase;
        this.refreshLayerDisplay();
    }

    switchSource(source, clickedElement) {
        const tabsContainer = clickedElement?.parentElement;
        if (tabsContainer) {
            tabsContainer.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
        }
        if (clickedElement) clickedElement.classList.add('active');
        this.currentSource = source;
        this.refreshLayerDisplay();
    }

    refreshLayerDisplay() {
        this.displayLayersByUseCase(this.currentUseCase || 'all', this.currentSource || 'all');
    }

    _getSourceGroup(layerId, layer) {
        if (layerId.startsWith('gibs_') || layerId.startsWith('nasa_')) return 'nasa';
        if (layerId.startsWith('copernicus_')) return 'copernicus';
        if (layerId.startsWith('eos_')) return 'eos';
        if (layer.type === 'basemap' || layer.category === 'basemap') return 'basemap';
        return 'other';
    }

    displayLayersByUseCase(useCase, source) {
        const container = document.getElementById('layersList');
        if (!container) return;
        container.textContent = '';
        source = source || this.currentSource || 'all';

        let filteredLayers = this._orderedLayers();

        // Filtre use_case
        if (useCase !== 'all') {
            filteredLayers = filteredLayers.filter(([id, layer]) => {
                if (useCase === 'satellite') {
                    return layer.category === 'satellite' || layer.type === 'satellite';
                }
                if (useCase === 'basemap') {
                    return layer.category === 'basemap' || layer.type === 'basemap';
                }
                return (layer.use_case || []).includes(useCase);
            });
        }

        // Filtre source
        if (source !== 'all') {
            filteredLayers = filteredLayers.filter(([id, layer]) =>
                this._getSourceGroup(id, layer) === source
            );
        }

        if (filteredLayers.length === 0) {
            const p = document.createElement('p');
            p.style.cssText = 'color: #b0b0b0; text-align: center; padding: 20px;';
            p.textContent = satT('no_layer', 'Aucune couche disponible', {});
            container.appendChild(p);
            return;
        }

        // Grouper par provider si disponible
        const byProvider = {};
        filteredLayers.forEach(([layerId, layer]) => {
            const prov = layer.provider || '';
            if (!byProvider[prov]) byProvider[prov] = [];
            byProvider[prov].push([layerId, layer]);
        });

        Object.entries(byProvider).forEach(([provider, layers]) => {
            if (provider && Object.keys(byProvider).length > 1) {
                const header = document.createElement('div');
                header.style.cssText = 'color: #64f0c8; font-size: 11px; font-family: "IBM Plex Mono", monospace; text-transform: uppercase; letter-spacing: 1px; padding: 8px 4px 4px; border-bottom: 1px solid #1a3a2a; margin-top: 6px;';
                header.textContent = provider;
                container.appendChild(header);
            }
            layers.forEach(([layerId, layer]) => {
                const card = this.createLayerCard(layerId, layer);
                container.appendChild(card);
            });
        });
    }

    // ========================================
    // NOMS ET DESCRIPTIONS DANS LA LANGUE DU SITE (audit satellite 3.9)
    // ========================================

    // Le serveur joint à chaque couche ses traductions (`i18n`), seulement si elles rendent le français actuel
    // (empreinte vérifiée) ; à défaut, ou en français, le texte du catalogue. Les messages du panneau restent en
    // français, et y nomment la couche en français.

    static _lang() {
        const i = typeof window !== 'undefined' ? window.i18n : null;
        return i && typeof i.currentLang === 'function' ? i.currentLang() : 'fr';
    }

    static _text(layer, field) {
        const lang = SatellitePanel._lang();
        const tr = layer && layer.i18n && lang !== 'fr' ? layer.i18n[lang] : null;
        return (tr && tr[field]) || (layer && layer[field]) || '';
    }

    /** Langue changée : cartes, liste de la couche active et libellé de la comparaison redits, sélection gardée. */
    _onLangChange() {
        if (this._port) this._showPortPanel(this._port);
        if (!this.allLayersData || !Object.keys(this.allLayersData).length) return;
        this.refreshLayerDisplay();
        this.updateLayerSelect();
        const select = document.getElementById('activeLayerSelect');
        if (select && this.currentLayer) select.value = this.currentLayer;
        if (this._baseLayerId) this._markSelected(this._baseLayerId, true);
        if (this.currentLayer) this._markSelected(this.currentLayer, false);
        const label = document.getElementById('compareLayerLabel');
        if (label && this.compareMode && this.currentLayer) {
            label.textContent = SatellitePanel._text(this.allLayersData[this.currentLayer], 'name');
        }
    }

    createLayerCard(layerId, layer) {
        const card = document.createElement('div');
        card.className = 'layer-card';
        card.dataset.layerId = layerId;

        const nameDiv = document.createElement('div');
        nameDiv.className = 'layer-name';
        nameDiv.textContent = SatellitePanel._text(layer, 'name');

        const descDiv = document.createElement('div');
        descDiv.className = 'layer-description';
        descDiv.textContent = SatellitePanel._text(layer, 'description');

        card.appendChild(nameDiv);
        card.appendChild(descDiv);

        // Badges
        const badgeContainer = document.createElement('div');

        // Badge categorie
        const catBadge = document.createElement('span');
        catBadge.className = `layer-badge badge-${layer.category || 'satellite'}`;
        catBadge.textContent = this.getCategoryText(layer.category);
        badgeContainer.appendChild(catBadge);

        // Badge GIBS pour les couches avec navigation temporelle
        if (layer.type === 'gibs_wmts') {
            const gibsBadge = document.createElement('span');
            gibsBadge.className = 'layer-badge badge-intelligence';
            gibsBadge.textContent = 'GIBS';
            badgeContainer.appendChild(gibsBadge);
        }

        // Badge DATE pour les couches avec navigation temporelle
        if (layer.date_support) {
            const dateBadge = document.createElement('span');
            dateBadge.className = 'layer-badge badge-date';
            dateBadge.textContent = 'DATE';
            badgeContainer.appendChild(dateBadge);
        }

        // Badge des années d'une mosaïque annuelle (Sentinel-2 cloudless)
        if (Array.isArray(layer.vintages) && layer.vintages.length) {
            const years = layer.vintages.map(v => v.year);
            const vintageBadge = document.createElement('span');
            vintageBadge.className = 'layer-badge badge-date';
            vintageBadge.textContent = `${Math.min(...years)}–${Math.max(...years)}`;
            vintageBadge.title = satT('badge_vintage', 'Mosaïque annuelle : une image par année, au choix', {});
            badgeContainer.appendChild(vintageBadge);
        }

        // Badge LIVE pour les feux temps reel
        if (layer.update_frequency === 'Temps reel') {
            const liveBadge = document.createElement('span');
            liveBadge.className = 'layer-badge badge-live';
            liveBadge.textContent = 'LIVE';
            badgeContainer.appendChild(liveBadge);
        }

        // Badge avance/lock
        if (layer.requires_auth) {
            const advBadge = document.createElement('span');
            advBadge.className = 'layer-badge badge-locked';
            const icon = document.createElement('i');
            icon.className = 'fas fa-lock';
            advBadge.appendChild(icon);
            advBadge.append(' ' + satT('badge_advanced', 'Avancé', {}));
            badgeContainer.appendChild(advBadge);
        }

        // Resolution avec icône et couleur selon la qualité
        if (layer.resolution) {
            const resBadge = document.createElement('span');
            resBadge.className = 'layer-badge';
            // Couleur selon résolution : vert = haute (<50m), jaune = moyenne, gris = basse
            const resNum = parseFloat(layer.resolution);
            const resColor = !isNaN(resNum) ? (resNum <= 20 ? '#2e7d32' : resNum <= 100 ? '#f57f17' : '#455a64') : '#455a64';
            resBadge.style.cssText = `background: ${resColor}; color: #fff;`;
            const resIcon = document.createElement('i');
            resIcon.className = 'fas fa-ruler-combined';
            resIcon.style.marginRight = '3px';
            resBadge.appendChild(resIcon);
            resBadge.append(` ${layer.resolution}`);
            badgeContainer.appendChild(resBadge);
        }

        // Plage de zoom exploitable (couleur selon le niveau de départ) ; pas de badge pour un fond de carte
        const { min: minZoom, native: nativeZoom } = this._zoomRange(layer);
        if (!this._isBasemap(layer) && minZoom !== null) {
            const zoomBadge = document.createElement('span');
            zoomBadge.className = 'layer-badge';
            const zoomColor = minZoom >= 10 ? '#c62828'    // rouge : haute résolution
                             : minZoom >= 6  ? '#f57f17'   // jaune : moyenne résolution
                             : '#2e7d32';                    // vert : basse résolution
            zoomBadge.style.cssText = `background: ${zoomColor}; color: #fff;`;
            // Une source plus fine que la carte (Google : 20) s'arrête au maximum de la carte
            const lastZoom = nativeZoom !== null ? Math.min(nativeZoom, SAT_MAP_MAX_ZOOM) : null;
            zoomBadge.textContent = lastZoom !== null ? `zoom ${minZoom}–${lastZoom}` : `zoom ${minZoom}+`;
            zoomBadge.title = (lastZoom === null
                ? satT('zoom_from', 'Exploitable à partir du zoom {min}', { min: minZoom })
                : nativeZoom > SAT_MAP_MAX_ZOOM
                    ? satT('zoom_range_cap', 'Plage exploitable : zoom {min} à {last}, maximum de la carte (la source sert jusqu\'au zoom {native})',
                        { min: minZoom, last: lastZoom, native: nativeZoom })
                    : satT('zoom_range', 'Plage exploitable : zoom {min} à {last} ; au-delà, image agrandie sans détail supplémentaire',
                        { min: minZoom, last: lastZoom }))
                + (layer.requires_auth ? ' ; ' + satT('zoom_quota', 'aucune tuile demandée sous le zoom {min} (quota)', { min: minZoom }) : '');
            badgeContainer.appendChild(zoomBadge);
        }

        card.appendChild(badgeContainer);

        card.addEventListener('click', () => this.selectLayer(layerId));
        return card;
    }

    getCategoryText(category) {
        const categories = {
            'satellite': () => satT('cat_satellite', 'Satellite', {}),
            'basemap': () => satT('cat_basemap', 'Fond de carte', {}),
            'thematic': () => satT('cat_thematic', 'Thématique', {}),
            'intelligence': () => satT('cat_intelligence', 'Renseignement', {}),
        };
        return categories[category] ? categories[category]() : satT('cat_other', 'Autre', {});
    }

    // ========================================
    // LAYERS - SELECTION & CHARGEMENT
    // ========================================

    async selectLayer(layerId) {
        const layer = this.allLayersData[layerId];
        if (!layer) return;
        const base = this._isBasemap(layer);
        // Un fond ne remplace que le fond : il ne compte pas comme sélection de couche
        const token = base ? undefined : ++this._selectionSeq;
        try {
            this._markSelected(layerId, base);
            if (base) this._baseLayerId = layerId;
            if (!base) {
                this.currentLayer = layerId;
                const select = document.getElementById('activeLayerSelect');
                if (select) select.value = layerId;
            }
            await this.loadLayerOnMap(layerId, token);
        } catch (error) {
            console.error('[SAT] Erreur selection couche:', error);
            this.showToast(satT('layer_load_error', 'Erreur de chargement de la couche', {}), 'error');
        }
        if (!this._stale(token)) {
            this._updateZoomBanner();
            this._updateLabels();
        }
    }

    // ========================================
    // VUE DES PORTS (protocole C des masques d'eau, audit satellite S35)
    // ========================================

    // Pour chaque port que mesure le moteur Sentinel-1 : son emprise et, par-dessus l'image choisie, les zones de la
    // mesure lues dans le cache du moteur (bord du bassin, postes réels, rade, eau permanente), avec la date du masque
    // et le verdict de son contrôle contre WorldCover 2021. Aucune requête à Copernicus, hors la couche Copernicus que
    // l'on choisit (comptée dans le quota). Un masque absent ou que le moteur n'emploie pas n'est pas dessiné : la
    // raison est dite. Changer d'image garde la vue du port (comme un permalien), au lieu de repartir du zoom minimal.
    static PORT_IMAGES = ['s2cloudless', 'copernicus_s2_falsecolor', 'nisar', 'esa_worldcover'];

    static _portImageText(kind) {
        switch (kind) {
            case 's2cloudless': return satT('port_img_cloudless', 'Sentinel-2 cloudless', {});
            case 'copernicus_s2_falsecolor': return satT('port_img_copernicus', 'Copernicus infrarouge (daté)', {});
            case 'nisar': return satT('port_img_nisar', 'NISAR, dernier passage', {});
            default: return satT('port_img_worldcover', 'WorldCover 2021', {});
        }
    }

    static _portZoneText(zone) {
        switch (zone) {
            case 'edge': return satT('port_zone_edge', 'bord du bassin (0 à 20 m), écarté de la mesure', {});
            case 'open': return satT('port_zone_open', 'rade (au-delà de 80 m du bord)', {});
            case 'permanent': return satT('port_zone_permanent', 'eau permanente (aucun navire vu)', {});
            case 'berth': return satT('port_zone_berth', 'postes réels (20 à 80 m du bord)', {});
            default: return String(zone);
        }
    }

    async loadPorts() {
        const select = document.getElementById('portSelect');
        if (!select) return;
        try {
            const resp = await fetch(`${this.config.apiBaseUrl}/ports`);
            const body = await resp.json();
            if (!resp.ok || !body.success) throw new Error(body.error || `HTTP ${resp.status}`);
            this._ports = {};
            for (const p of body.ports) {
                this._ports[p.code] = p;
                const opt = document.createElement('option');
                opt.value = p.code;
                opt.textContent = `${p.name} (${p.code})`;
                select.appendChild(opt);
            }
            select.disabled = false;
            if (this._port) select.value = this._port.code;
        } catch (e) {
            this._ports = null;
            select.disabled = true;
            select.title = satT('ports_unavailable', 'Liste des ports non disponible ({why})', { why: e.message });
        }
    }

    async selectPort(code, { keepView = false } = {}) {
        const token = ++this._portSeq;
        this._removePortOverlay();
        if (!code) { this._showPortPanel(null); return; }
        let info;
        try {
            const resp = await fetch(`${this.config.apiBaseUrl}/ports/${encodeURIComponent(code)}`);
            info = await resp.json();
            if (!resp.ok || !info.success) throw new Error(info.error || `HTTP ${resp.status}`);
        } catch (e) {
            if (token !== this._portSeq) return;
            this._showPortPanel(null);
            this.showToast(satT('port_error', 'Port {code} non disponible : {why}', { code, why: e.message }), 'error');
            return;
        }
        if (token !== this._portSeq) return;          // un autre port a été choisi entre-temps
        this._port = info;
        const [w, s, e, n] = info.bbox;
        const bounds = [[s, w], [n, e]];
        // Le port à gauche des contrôles et de l'encart du port, qui occupent la droite de la carte
        const size = typeof this.map.getSize === 'function' ? this.map.getSize() : null;
        const right = size ? Math.min(360, Math.round(size.x / 3)) : 20;
        if (!keepView) this.map.fitBounds(bounds, { paddingTopLeft: [20, 20], paddingBottomRight: [right, 20] });
        if (info.mask && info.mask.state === 'ready') {
            const url = `${this.config.apiBaseUrl}/ports/${encodeURIComponent(info.code)}/zones.png`
                + `?built=${encodeURIComponent(info.mask.built_at || '')}`;
            this._portOverlay = L.imageOverlay(url, bounds,
                { opacity: this._portOpacity, interactive: false, className: 'port-zones-overlay' });
            if (this._portZonesOn) this._portOverlay.addTo(this.map);
        }
        this._showPortPanel(info);
    }

    _removePortOverlay() {
        if (this._portOverlay) this.map.removeLayer(this._portOverlay);
        this._portOverlay = null;
        this._port = null;
    }

    togglePortZones(on) {
        this._portZonesOn = !!on;
        if (!this._portOverlay) return;
        if (on) this._portOverlay.addTo(this.map);
        else this.map.removeLayer(this._portOverlay);
    }

    setPortOpacity(value) {
        this._portOpacity = Math.max(0, Math.min(100, Number(value))) / 100;
        if (this._portOverlay) this._portOverlay.setOpacity(this._portOpacity);
    }

    async showPortImage(kind) {
        if (!this._port) return;
        const layerId = kind === 'nisar' ? 'gibs_nisar_gcov' : kind;
        if (!this.allLayersData[layerId]) {
            this.showToast(satT('port_image_unavailable', 'Image non disponible dans ce panneau', {}), 'warning');
            return;
        }
        if (kind === 'nisar') {
            // Date du dernier passage NISAR sur l'emprise, lue au catalogue public d'ASF par le serveur ; GIBS sert
            // l'image quelques jours après : sans image à cette date, la couche le dit
            let last = null, why = null;
            try {
                const resp = await fetch(`${this.config.apiBaseUrl}/ports/${encodeURIComponent(this._port.code)}/nisar`);
                const body = await resp.json();
                last = body.success && body.passes && body.passes.length ? body.passes[0] : null;
                why = body.error || null;
            } catch (e) {
                why = e.message;
            }
            if (!last) {
                this.showToast(satT('port_nisar_error', 'Dernier passage NISAR non lu : {why}',
                    { why: why || satT('port_nisar_none', 'aucun passage au catalogue', {}) }), 'warning');
                return;
            }
            this._portNisar = last;
            if (this.compareLayerA) this._clearCompareLayers();
            this.currentDate = last.date;
            this._servedDate = null;
            const input = document.getElementById('dateInput');
            if (input) input.value = last.date;
            this._updateDateLabel();
        }
        this._keepLinkView = true;
        try {
            await this.selectLayer(layerId);
        } finally {
            this._keepLinkView = false;
        }
        if (this._port) this._showPortPanel(this._port);
    }

    _pct(x) {
        return x === null || x === undefined ? '—'
            : `${(x * 100).toLocaleString(SAT_LOCALES[satLang()] || 'fr-FR', { maximumFractionDigits: 0 })} %`;
    }

    _utcText(iso) {
        if (!iso) return '—';
        const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`);
        if (Number.isNaN(d.getTime())) return String(iso);
        return `${d.toLocaleDateString(SAT_LOCALES[satLang()] || 'fr-FR', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })} `
            + `${d.toISOString().slice(11, 16)} UTC`;
    }

    _showPortPanel(info) {
        const box = document.getElementById('portPanel');
        if (!box) return;
        if (!info) { box.style.display = 'none'; box.innerHTML = ''; return; }
        box.style.display = '';
        box.innerHTML = this._portPanelHtml(info);
    }

    // Mesure publiée du port, telle que le Quant-Lab (onglet Logistique) la montre : occupation du passage radar et
    // écart à ses passages précédents, ou raison de l'absence ; estimation et dernier passage du cycle, hors indice
    static _portWhy(code) {
        switch (code) {
            case 'mask_not_validated': return satT('port_why_mask', 'masque d\'eau non validé', {});
            case 'no_water_mask': return satT('port_why_nomask', 'pas de masque d\'eau', {});
            case 'no_acquisition': case 'no_radar': return satT('port_why_nopass', 'aucun passage radar sur 7 jours', {});
            case 'insufficient_view': return satT('port_why_view', 'vue du bassin insuffisante', {});
            case 'engine_unavailable': case 'request_failed': return satT('port_why_engine', 'requête du moteur en échec', {});
            case 'too_few_passes': return satT('port_why_few', 'trop peu de passages connus', {});
            case 'undated_measurement': return satT('port_why_undated', 'mesure non datée', {});
            default: return code ? String(code) : satT('port_why_unknown', 'raison non donnée', {});
        }
    }

    _portMeasureLines(m) {
        if (!m) return [`<div class="pp-measure">${escapeHtml(satT('port_measure_absent', 'Mesure publiée : aucun balayage en cache', {}))}</div>`];
        const n1 = v => satDecimal(String(v));
        const out = [];
        if (m.method === 'sar' && m.occupancy !== null && m.occupancy !== undefined) {
            out.push(`<div class="pp-measure">${escapeHtml(satT('port_measure_value', 'Occupation publiée : {occ} % (radar, passage du {date})',
                { occ: n1(m.occupancy), date: this._utcText(m.acquired_at) }))}</div>`);
            const v = m.variation;
            if (v && v.points !== null && v.points !== undefined) {
                out.push(`<div>${escapeHtml(satT('port_measure_variation', 'Écart à ses passages précédents : {points} points (moyenne {baseline} % sur {n} passages)',
                    { points: `${v.points > 0 ? '+' : ''}${n1(v.points)}`, baseline: n1(v.baseline), n: v.n }))}</div>`);
            } else if (m.variation_reason) {
                out.push(`<div>${escapeHtml(satT('port_measure_novar', 'Écart à ses passages précédents : non calculé ({reason})',
                    { reason: SatellitePanel._portWhy(m.variation_reason) }))}</div>`);
            }
        } else {
            out.push(`<div class="pp-measure pp-bad">${escapeHtml(satT('port_measure_none', 'Pas de valeur publiée : {reason}',
                { reason: SatellitePanel._portWhy(m.error) }))}</div>`);
            const maskIssue = ['mask_not_validated', 'no_water_mask'].includes(m.error);
            const e = m.estimate;
            if (!maskIssue && e && e.value !== null && e.value !== undefined) {
                out.push(`<div>${escapeHtml(satT('port_measure_estimate', 'Estimation par ses passages connus, hors indice : {value} % ({low} à {high} %, {n} passages)',
                    { value: n1(e.value), low: n1(e.low), high: n1(e.high), n: e.n }))}</div>`);
            }
            const c = m.last_cycle;
            if (!maskIssue && c && c.occupancy !== null && c.occupancy !== undefined) {
                out.push(`<div>${escapeHtml(satT('port_measure_cycle', 'Dernier passage du cycle radar, hors indice : {occ} % le {date}',
                    { occ: n1(c.occupancy), date: this._utcText(c.acquired_at) }))}</div>`);
            }
        }
        if (m.scanned_at) {
            out.push(`<div class="pp-note">${escapeHtml(satT('port_measure_scan', 'Balayage du {date}', { date: this._utcText(m.scanned_at) }))}</div>`);
        }
        return out;
    }

    _portPanelHtml(info) {
        const mask = info.mask || {};
        const lines = [`<div class="pp-title">${escapeHtml(info.name)} (${escapeHtml(info.code)})</div>`,
            ...this._portMeasureLines(info.measure)];
        if (mask.state === 'ready') {
            lines.push(`<div>${escapeHtml(satT('port_mask_built', 'Masque d\'eau construit le {date}, sur les {days} jours précédents',
                { date: this._utcText(mask.built_at), days: mask.window_days ?? '—' }))}</div>`);
            const c = mask.check;
            if (c) {
                const verdict = c.validated
                    ? satT('port_check_ok', 'Contrôle contre WorldCover 2021 : validé', {})
                    : satT('port_check_bad', 'Contrôle contre WorldCover 2021 : non validé, le port n\'a pas de valeur ({reason})',
                        { reason: c.reason || '—' });
                lines.push(`<div class="${c.validated ? 'pp-ok' : 'pp-bad'}">${escapeHtml(verdict)}</div>`);
                if (c.T_p !== undefined && c.T_p !== null) {
                    lines.push(`<div>${escapeHtml(satT('port_check_shares',
                        'Sur la terre de WorldCover : postes {tp}, bassin {tb}, rade {tr} ; eau manquée {em}',
                        { tp: this._pct(c.T_p), tb: this._pct(c.T_b), tr: this._pct(c.T_r), em: this._pct(c.E_m) }))}</div>`);
                }
            } else {
                lines.push(`<div class="pp-bad">${escapeHtml(satT('port_check_none', 'Contrôle : {reason}',
                    { reason: mask.check_reason || '—' }))}</div>`);
            }
            const items = (info.legend || []).map(z => {
                const area = info.zones && info.zones[z.zone]
                    ? ` · ${satDecimal(String(info.zones[z.zone].hectares))} ha` : '';
                const [r, g, b, a] = z.rgba;
                return `<span class="pp-item"><span class="pp-swatch" style="background:rgba(${r},${g},${b},${(a / 255).toFixed(2)})"></span>`
                    + `${escapeHtml(SatellitePanel._portZoneText(z.zone))}${area}</span>`;
            });
            lines.push(`<div class="pp-legend">${items.join('')}</div>`);
            lines.push(`<label class="pp-row"><input type="checkbox" ${this._portZonesOn ? 'checked' : ''} `
                + `onchange="satellitePanel.togglePortZones(this.checked)"> ${escapeHtml(satT('port_zones_toggle', 'Zones du moteur', {}))}</label>`);
            lines.push(`<label class="pp-row">${escapeHtml(satT('port_zones_opacity', 'Opacité des zones', {}))} `
                + `<input type="range" min="0" max="100" value="${Math.round(this._portOpacity * 100)}" `
                + `oninput="satellitePanel.setPortOpacity(this.value)"></label>`);
        } else {
            lines.push(`<div class="pp-bad">${escapeHtml(satT('port_mask_none', 'Zones non dessinées : {reason}',
                { reason: mask.reason || '—' }))}</div>`);
        }
        const buttons = SatellitePanel.PORT_IMAGES.map(kind => {
            const id = kind === 'nisar' ? 'gibs_nisar_gcov' : kind;
            const ok = !!this.allLayersData[id];
            const active = this.currentLayer === id ? ' active' : '';
            return `<button class="sat-btn pp-img${active}" ${ok ? '' : 'disabled'} `
                + `title="${escapeHtml(ok ? '' : satT('port_image_unavailable', 'Image non disponible dans ce panneau', {}))}" `
                + `onclick="satellitePanel.showPortImage('${kind}')">${escapeHtml(SatellitePanel._portImageText(kind))}</button>`;
        });
        lines.push(`<div class="pp-images">${buttons.join('')}</div>`);
        if (this.currentLayer === 'gibs_nisar_gcov' && this._portNisar) {
            lines.push(`<div>${escapeHtml(satT('port_nisar_pass', 'Dernier passage NISAR au catalogue d\'ASF : {date}',
                { date: this._utcText(this._portNisar.at) }))}</div>`);
        }
        lines.push(`<div class="pp-note">${escapeHtml(satT('port_compare_hint',
            'Deux dates ou deux millésimes d\'une même image : mode comparaison', {}))}</div>`);
        return lines.join('');
    }

    // ========================================
    // PERMALIENS (audit satellite 3.7, constat D7)
    // ========================================

    // Une vue (couche, date, centre, zoom) se partage par un lien, et un rapport, une alerte ou /map peuvent y
    // renvoyer : /satellite/?layer=gibs_viirs_truecolor&date=2026-12-08&lat=30.6&lon=31.2&z=7. Chaque valeur lue est
    // vérifiée ; une valeur invalide est ignorée et dite, rien n'est mis à sa place (la vue par défaut reste, ou la
    // date du jour précédent). Une mosaïque annuelle porte son millésime (`year=2019`). Le fond, le mode comparaison et la
    // détection ne font pas partie du lien.
    // L'adresse n'est pas réécrite pendant la navigation : la mesure d'audience (GA4, à la configuration par défaut)
    // peut compter une page vue à chaque changement d'adresse par l'historique, donc à chaque déplacement. Le lien de
    // la vue du moment se copie par le bouton des contrôles ; l'adresse garde le lien ouvert.
    static _readPermalink(search) {
        const q = new URLSearchParams(search || '');
        const out = { view: null, layer: null, date: null, problems: [] };
        const has = k => q.has(k) && q.get(k) !== '';
        if (has('lat') || has('lon') || has('z')) {
            const num = k => (has(k) && /^-?\d+(\.\d+)?$/.test(q.get(k).trim()) ? Number(q.get(k)) : NaN);
            const lat = num('lat'), lon = num('lon'), z = num('z');
            if (Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && z >= SAT_MAP_MIN_ZOOM && z <= SAT_MAP_MAX_ZOOM) {
                out.view = { center: [lat, lon], zoom: z };
            } else {
                out.problems.push(satT('link_view_invalid',
                    'position ou zoom invalides (lat −90 à 90, lon −180 à 180, z {zmin} à {zmax}, les trois ensemble), vue par défaut',
                    { zmin: SAT_MAP_MIN_ZOOM, zmax: SAT_MAP_MAX_ZOOM }));
            }
        }
        if (has('date')) {
            const d = q.get('date').trim();
            const t = /^\d{4}-\d{2}-\d{2}$/.test(d) ? new Date(d + 'T00:00:00Z') : null;
            if (t && !Number.isNaN(t.getTime()) && t.toISOString().slice(0, 10) === d) out.date = d;
            else out.problems.push(satT('link_date_invalid', 'date « {value} » invalide (AAAA-MM-JJ), ignorée', { value: d }));
        }
        if (has('days')) {                     // période d'une image Copernicus (audit 3.1)
            const d = q.get('days').trim();
            if (/^\d+$/.test(d) && CDSE_DAYS.includes(Number(d))) out.days = Number(d);
            else out.problems.push(satT('link_days_invalid', 'période « {value} » invalide ({choices} jours), ignorée', { value: d, choices: CDSE_DAYS.join(', ') }));
        }
        if (has('maxcc')) {
            const c = q.get('maxcc').trim();
            if (/^\d+$/.test(c) && CDSE_MAXCC.includes(Number(c))) out.maxcc = Number(c);
            else out.problems.push(satT('link_maxcc_invalid', 'plafond de nuages « {value} » invalide ({choices} %), ignoré', { value: c, choices: CDSE_MAXCC.join(', ') }));
        }
        if (has('year')) {                     // millésime d'une mosaïque annuelle (Sentinel-2 cloudless, audit 3.3)
            const y = q.get('year').trim();
            if (/^\d{4}$/.test(y)) out.year = Number(y);
            else out.problems.push(satT('link_year_invalid', 'année « {value} » invalide (AAAA), ignorée', { value: y }));
        }
        if (has('layer')) out.layer = q.get('layer').trim();
        if (has('port')) {                     // vue d'un port (S35), ouverte depuis le Quant-Lab
            const code = q.get('port').trim().toUpperCase();
            if (/^[A-Z]{5}$/.test(code)) out.port = code;
            else out.problems.push(satT('link_port_invalid', 'port « {value} » invalide (code de cinq lettres), ignoré', { value: q.get('port').trim() }));
        }
        return out;
    }

    async _applyPermalink(link) {
        if (!link) return;
        // Le lien de l'adresse est lu au tout début, avant que le dictionnaire de la langue soit chargé : ses problèmes
        // sont redits maintenant, dans la langue du site (audit 3.10)
        const fromAddress = link === this._link && typeof location !== 'undefined';
        const problems = (fromAddress ? SatellitePanel._readPermalink(location.search) : link).problems.slice();
        const layer = link.layer ? this.allLayersData[link.layer] : null;
        if (link.layer && !layer) problems.push(satT('link_layer_absent', 'couche « {layer} » absente du catalogue, ignorée', { layer: link.layer }));
        else if (layer && this._isBasemap(layer)) {
            problems.push(satT('link_layer_basemap', '« {layer} » est un fond de carte, pas une couche : ignorée', { layer: link.layer }));
        }
        const usable = layer && !this._isBasemap(layer);
        const cdse = usable && SatellitePanel._isCdse(link.layer, layer);
        if (link.date) {
            const today = SatellitePanel._todayUTC();
            if (cdse && link.date <= today) this.cdsePeriod.to = link.date === today ? null : link.date;
            else if (cdse) problems.push(satT('link_date_future', 'date {date} ignorée : après aujourd\'hui, période jusqu\'à aujourd\'hui', { date: link.date }));
            else if (usable && layer.date_support) this.setDate(link.date);
            else {
                problems.push(usable ? satT('link_date_nodate', 'date {date} ignorée : la couche n\'a pas de date', { date: link.date })
                    : satT('link_date_nolayer', 'date {date} ignorée : aucune couche datée', { date: link.date }));
            }
        }
        for (const k of ['days', 'maxcc']) {
            if (link[k] == null) continue;
            if (cdse) this.cdsePeriod[k] = link[k];
            else {
                problems.push(k === 'days' ? satT('link_days_ignored', 'période ignorée : couche sans période', {})
                    : satT('link_maxcc_ignored', 'plafond de nuages ignoré : couche sans période', {}));
            }
        }
        if (link.year != null) {
            const v = usable ? SatellitePanel._vintageOf(layer, link.year) : null;
            if (v && v.year === link.year) {
                this.currentVintage = link.year;
            } else if (v) {
                const years = layer.vintages.map(x => x.year);
                problems.push(satT('link_year_out', 'année {year} ignorée : millésimes de {first} à {last}, {shown} affiché',
                    { year: link.year, first: Math.min(...years), last: Math.max(...years), shown: v.year }));
            } else {
                problems.push(usable ? satT('link_year_novintage', 'année {year} ignorée : la couche n\'a pas de millésimes', { year: link.year })
                    : satT('link_year_nolayer', 'année {year} ignorée : aucune couche à millésimes', { year: link.year }));
            }
        }
        if (link.port) {
            await this.selectPort(link.port, { keepView: !!link.view });
            const select = document.getElementById('portSelect');
            if (select && this._port) select.value = this._port.code;
        }
        if (usable) {
            this._keepLinkView = !!link.view || !!this._port;
            try {
                await this.selectLayer(link.layer);
            } finally {
                this._keepLinkView = false;
            }
        }
        if (this._port) this._showPortPanel(this._port);
        if (problems.length) this.showToast(satT('link_problems', 'Lien : {list}', { list: problems.join(' ; ') }), 'warning');
    }

    /** Lien de la vue du moment : couche, date (couche datée) ou millésime (mosaïque annuelle), centre, zoom ; les autres
     *  paramètres de l'adresse restent. */
    permalink() {
        const url = new URL(location.href);
        const q = url.searchParams;
        const layer = this.currentLayer ? this.allLayersData[this.currentLayer] : null;
        if (layer) q.set('layer', this.currentLayer); else q.delete('layer');
        const cdse = SatellitePanel._isCdse(this.currentLayer, layer);
        if (layer && layer.date_support) q.set('date', this.currentDate);
        else if (cdse) q.set('date', SatellitePanel._cdsePeriodOf(this.cdsePeriod, SatellitePanel._todayUTC()).to);
        else q.delete('date');
        if (cdse) { q.set('days', String(this.cdsePeriod.days)); q.set('maxcc', String(this.cdsePeriod.maxcc)); }
        else { q.delete('days'); q.delete('maxcc'); }
        const vintage = SatellitePanel._vintageOf(layer, this.currentVintage);
        if (vintage) q.set('year', String(vintage.year)); else q.delete('year');
        if (this._port) q.set('port', this._port.code); else q.delete('port');
        const c = this.map.getCenter();
        const lon = ((c.lng + 180) % 360 + 360) % 360 - 180;     // la carte peut faire plusieurs tours du monde
        q.set('lat', c.lat.toFixed(5));
        q.set('lon', lon.toFixed(5));
        q.set('z', String(Math.round(this.map.getZoom() * 100) / 100));
        return `${url.origin}${url.pathname}?${q.toString()}`;
    }

    async copyPermalink() {
        const link = this.permalink();
        try {
            await navigator.clipboard.writeText(link);
            this.showToast(satT('link_copied', 'Lien de la vue copié', {}), 'success');
        } catch (e) {
            // Presse-papiers refusé (permission, contexte non sécurisé) : le lien est montré, à copier à la main
            if (typeof window.prompt === 'function') window.prompt(satT('link_view', 'Lien de la vue', {}), link);
            else this.showToast(satT('link_view_is', 'Lien de la vue : {link}', { link }), 'info');
        }
    }

    // ========================================
    // NOMS ET FRONTIÈRES AU-DESSUS DE L'IMAGERIE (audit satellite 3.4, constat D1)
    // ========================================

    // L'imagerie recouvre le fond local, donc ses noms et ses frontières : sur une vue VIIRS au zoom 9, rien ne disait
    // où l'on était. Un calque tiré du même fichier PMTiles, sans fond, ne dessine que les frontières et les noms ; il
    // se place au-dessus des tuiles et sous les points. Il n'accompagne que l'imagerie : une couche de points est
    // dessinée sur le fond, dont les noms restent visibles. Masquable ; le choix est retenu.
    //
    // Les règles du style sombre ne conviennent pas : texte gris foncé (#3d3d3d à #7a7a7a) prévu pour un fond sombre,
    // et sans liseré pour les eaux, les pays et les villes (relevé sur la bibliothèque servie, 09/12/2026) ; sur un
    // désert ou des nuages, il disparaît. Les règles ci-dessous reprennent celles de la bibliothèque (labelRules et
    // paintRules de protomaps-leaflet : mêmes couches, mêmes filtres, mêmes seuils de zoom, mêmes noms « name:en » que
    // le fond), avec ses classes publiques, mais chaque nom en texte clair cerné de sombre, et chaque frontière de pays
    // en trait clair doublé d'un trait sombre.
    static _imageryLabelRules(P, lang = 'en') {
        const C = { text: '#f4f4f4', water: '#d6e6ff', halo: 'rgba(0, 0, 0, 0.8)', border: '#f4f4f4', casing: 'rgba(0, 0, 0, 0.55)' };
        const names = [`name:${lang}`, 'name'];
        const kind = f => (typeof f.props.kind === 'string' ? f.props.kind : '');
        const halo = { stroke: C.halo, width: 3 };
        // Ordre d'affichage des villes : celui de la bibliothèque (seuil d'apparition, absent en tête) ; il ne règle
        // que la priorité entre étiquettes, aucune valeur n'en sort
        const minZoom = p => (typeof p.min_zoom === 'number' ? p.min_zoom : 0);
        const borderLevel = f => (typeof f.props.kind_detail === 'number' ? f.props.kind_detail : null);
        return {
            labelRules: [
                { dataLayer: 'roads', minzoom: 16, filter: (z, f) => ['minor_road', 'other', 'path'].includes(kind(f)),
                    symbolizer: new P.LineLabelSymbolizer({ labelProps: names, fill: C.text, font: '400 12px sans-serif', ...halo }) },
                { dataLayer: 'roads', minzoom: 12, filter: (z, f) => ['highway', 'major_road'].includes(kind(f)),
                    symbolizer: new P.LineLabelSymbolizer({ labelProps: names, fill: C.text, font: '400 12px sans-serif', ...halo }) },
                { dataLayer: 'water', filter: (z, f) => f.geomType === 1 && ['ocean', 'bay', 'strait', 'fjord'].includes(kind(f)),
                    symbolizer: new P.CenteredTextSymbolizer({ labelProps: names, fill: C.water, ...halo, lineHeight: 1.5,
                        letterSpacing: 1, textTransform: 'uppercase',
                        font: z => `400 ${P.linear([[3, 10], [10, 12]])(z)}px sans-serif` }) },
                { dataLayer: 'water', filter: (z, f) => f.geomType === 1 && ['sea', 'lake', 'water'].includes(kind(f)),
                    symbolizer: new P.CenteredTextSymbolizer({ labelProps: names, fill: C.water, ...halo, lineHeight: 1.5,
                        letterSpacing: 1, font: z => `400 ${P.linear([[3, 10], [6, 12], [10, 12]])(z)}px sans-serif` }) },
                { dataLayer: 'places', filter: (z, f) => f.props.kind === 'region',
                    symbolizer: new P.CenteredTextSymbolizer({ labelProps: z => (z < 6 ? [`ref:${lang}`, 'ref'] : names),
                        fill: C.text, ...halo, lineHeight: 1.5, font: '400 12px sans-serif', textTransform: 'uppercase' }) },
                { dataLayer: 'places', filter: (z, f) => f.props.kind === 'country',
                    symbolizer: new P.CenteredTextSymbolizer({ labelProps: names, fill: C.text, ...halo, lineHeight: 1.5,
                        font: '600 12px sans-serif', textTransform: 'uppercase' }) },
                { dataLayer: 'places', minzoom: 9, filter: (z, f) => f.props.kind === 'locality',
                    sort: (a, b) => minZoom(a) - minZoom(b),
                    symbolizer: new P.CenteredTextSymbolizer({ labelProps: names, fill: C.text, ...halo, lineHeight: 1.5,
                        font: (z, f) => {
                            if (!f) return '400 12px sans-serif';
                            const mz = f.props.min_zoom, rank = f.props.population_rank;
                            return `${mz && mz <= 5 ? 600 : 400} ${rank && rank > 9 ? 16 : 12}px sans-serif`;
                        } }) },
                { dataLayer: 'places', maxzoom: 8, filter: (z, f) => f.props.kind === 'locality',
                    symbolizer: new P.GroupSymbolizer([
                        new P.CircleSymbolizer({ radius: 2, fill: C.text, stroke: C.halo, width: 1.5 }),
                        new P.OffsetTextSymbolizer({ labelProps: names, fill: C.text, ...halo, offsetX: 6, offsetY: 4.5,
                            font: '400 12px sans-serif' }),
                    ]) },
            ],
            paintRules: [
                { dataLayer: 'boundaries', filter: (z, f) => borderLevel(f) !== null && borderLevel(f) <= 2,
                    symbolizer: new P.LineSymbolizer({ color: C.casing, width: 3 }) },
                { dataLayer: 'boundaries', filter: (z, f) => borderLevel(f) !== null && borderLevel(f) <= 2,
                    symbolizer: new P.LineSymbolizer({ color: C.border, width: 1.2 }) },
                { dataLayer: 'boundaries', filter: (z, f) => borderLevel(f) !== null && borderLevel(f) > 2,
                    symbolizer: new P.LineSymbolizer({ color: C.border, width: 0.6, opacity: 0.7 }) },
            ],
        };
    }

    _labelsLayer() {
        if (!this._labels) {
            const pane = this.map.createPane('labelsPane');
            pane.style.zIndex = 350;               // au-dessus des tuiles (200), sous les points et les bulles (400+)
            pane.style.pointerEvents = 'none';
            const rules = SatellitePanel._imageryLabelRules(protomapsL);
            this._labels = protomapsL.leafletLayer({ url: LOCAL_PMTILES_URL, pane: 'labelsPane', ...rules });
        }
        return this._labels;
    }

    _labelsWanted() {
        return localStorage.getItem('satelliteLabels') !== 'false';
    }

    _updateLabels() {
        const layer = this.currentLayer ? this.allLayersData[this.currentLayer] : null;
        const imagery = !!(layer && this.activeLayerObject && !POINT_LAYER_TYPES.includes(layer.type));
        const show = imagery && this._labelsWanted();
        const toggle = document.getElementById('labelsToggle');
        if (toggle) toggle.checked = this._labelsWanted();
        if (show) {
            let labels = null;
            try {
                labels = this._labelsLayer();
            } catch (e) {                          // bibliothèque sans ces classes : l'imagerie reste, sans les noms
                console.warn('[SAT] Noms et frontières non disponibles :', e);
                return;
            }
            if (!this.map.hasLayer(labels)) labels.addTo(this.map);
        } else if (this._labels && this.map.hasLayer(this._labels)) {
            this.map.removeLayer(this._labels);
        }
    }

    toggleLabels(on) {
        localStorage.setItem('satelliteLabels', on ? 'true' : 'false');
        this._updateLabels();
    }

    // Carte sélectionnée : une pour le fond, une pour la couche, chacune dans son groupe
    _markSelected(layerId, base) {
        document.querySelectorAll('.layer-card').forEach(card => {
            if (this._isBasemap(this.allLayersData[card.dataset.layerId]) === base) card.classList.remove('selected');
        });
        const card = document.querySelector(`.layer-card[data-layer-id="${layerId}"]`);
        if (card) card.classList.add('selected');
    }

    // Fond de carte : remplace le fond seul ; la couche active reste (constat D3) et le zoom ne change pas
    _setBasemap(layer) {
        if (this.baseLayer) this.map.removeLayer(this.baseLayer);
        if (layer.pmtiles_url) {
            this.baseLayer = this._localBaseLayer(layer).addTo(this.map);
        } else {
            this.baseLayer = L.tileLayer(layer.url_template, this._tileOptions(layer, {
                attribution: layer.attribution || '',
                subdomains: layer.subdomains || [],
                pane: 'basemapPane'
            })).addTo(this.map);
        }
        this.showToast(satT('basemap_loaded', 'Fond de carte « {name} » chargé', { name: SatellitePanel._text(layer, 'name') }), 'success');
    }

    async loadLayerOnMap(layerId, token) {
        const layer = this.allLayersData[layerId];
        if (!layer) return;

        if (this._isBasemap(layer)) {
            this._setBasemap(layer);
            return;
        }

        // Retirer la couche active précédente, puis démarrer la nouvelle à son niveau le plus large exploitable
        if (this.activeLayerObject) {
            this.map.removeLayer(this.activeLayerObject);
            this.activeLayerObject = null;
        }
        this._endFIRMS();
        this._showVintageBar(null, null);
        this._showCdsePeriodBar(false);
        this._showCompareBar(false);          // le rideau d'une autre couche se retire (barre remise par chaque type)
        await this._startAtMinZoom(layer, token);
        if (this._stale(token)) return;

        // Couche FIRMS GeoJSON (API temps réel, WMS FIRMS déprécié)
        if (layer.type === 'firms_api') {
            this._showDateBar(false);
            this._showCompareBar(false);
            await this.loadFIRMSLayer(layerId, layer, token);
            return;
        }

        // Points chauds EUMETView (Sentinel-3 SLSTR, MTG) : source européenne, servie à part de FIRMS (audit satellite, 0.9)
        if (layer.type === 'eumetview_frp') {
            this._showDateBar(false);
            this._showCompareBar(false);
            await this.loadEUMETViewFRPLayer(layerId, layer, token);
            return;
        }

        // Couche GIBS WMTS (type explicite ou produit GIBS)
        if (layer.type === 'gibs_wmts' || layer.gibs_product) {
            await this.loadGIBSLayer(layerId, this.currentDate, token);
            if (this._stale(token)) return;
            this._showDateBar(!!layer.date_support);
            this._showCompareBar(!!layer.date_support);
            return;
        }

        // Masquer la barre de date pour les couches non-GIBS
        this._showDateBar(false);
        this._showCompareBar(false);

        // Mosaïque dont le serveur vérifie l'adresse (ESA WorldCover, audit satellite 0.7)
        if (layer.type === 'pc_mosaic') {
            await this.loadVerifiedTileLayer(layerId, layer, token);
            return;
        }

        // Couche XYZ ; mosaïque annuelle : le millésime choisi (le plus récent par défaut), son année dite
        if (layer.url_template) {
            const vintage = SatellitePanel._vintageOf(layer, this.currentVintage);
            this.activeLayerObject = this._xyzLayer(layer, vintage).addTo(this.map);
            this._showVintageBar(layer, vintage);
            this._showCompareBar(!!SatellitePanel._compareKind(layerId, layer));
            const shownName = SatellitePanel._text(layer, 'name');
            this.showToast(vintage ? satT('layer_loaded_vintage', 'Couche « {name} » chargée : mosaïque {year}', { name: shownName, year: vintage.year })
                : satT('layer_loaded', 'Couche « {name} » chargée', { name: shownName }), 'success');
            return;
        }

        // Couche Copernicus : tuiles servies par le serveur (le jeton n'en sort pas)
        if (layer.requires_auth) {
            await this.loadAdvancedLayer(layerId, layer, token);
            return;
        }

        // Couche WMS proxy (contournement CORS)
        if (layer.type === 'wms_proxy' || layer.use_proxy) {
            await this.loadProxyWMSLayer(layerId, layer, token);
            return;
        }

        // Couche WMS publique
        if (layer.type === 'wms') {
            await this.loadWMSLayer(layerId, layer, token);
            return;
        }
    }

    async loadGIBSLayer(layerId, date, token) {
        const layer = this.allLayersData[layerId];
        if (!layer) return;

        try {
            const resp = await fetch(
                `${this.config.apiBaseUrl}/layer-url/${layerId}?date=${date}`
            );
            const data = await resp.json();
            if (this._stale(token)) return;
            if (layer.date_support) this._setDateBounds(data);

            if (!data.success) {
                // Aucune image pour cette date : la couche d'une autre date (ou d'une autre couche) ne reste pas
                // affichée sous un nom qui n'est plus le sien
                if (this.activeLayerObject) {
                    this.map.removeLayer(this.activeLayerObject);
                    this.activeLayerObject = null;
                }
                this._servedDate = null;
                this._updateDateLabel();
                this._updateLabels();          // plus d'imagerie : le fond montre ses propres noms
                this.showToast(data.error_code ? `${SatellitePanel._text(layer, 'name')} : ${data.error}`
                    : satT('gibs_load_error', 'Erreur de chargement de la couche GIBS', {}),
                data.error_code ? 'warning' : 'error');
                return;
            }

            if (this.activeLayerObject) {
                this.map.removeLayer(this.activeLayerObject);
            }

            // Attribution du catalogue (fournisseur du produit, données Copernicus modifiées des HLS Sentinel-2) ;
            // celle de GIBS seulement à défaut (audit satellite, § 29)
            this.activeLayerObject = L.tileLayer(data.url, this._tileOptions(layer, {
                attribution: layer.attribution || '&copy; NASA EOSDIS GIBS',
                opacity: 1.0
            })).addTo(this.map);

            this._servedDate = layer.date_support && data.served_check === 'verified' ? data.date : null;
            this._updateDateLabel();
            this._updateLabels();              // changement de date : l'imagerie revient, ses noms aussi
            const served = this._gibsServedMessage(layer, data);
            console.log(`[SAT] Couche GIBS ${layerId} chargee (${served.text})`);
            this.showToast(served.text, served.type);

        } catch (e) {
            console.error('[SAT] Erreur GIBS:', e);
            this.showToast(satT('gibs_error', 'Erreur de chargement GIBS', {}), 'error');
        }
    }

    // Couche dont le serveur fournit l'adresse après avoir vérifié qu'une tuile témoin répond : source en échec,
    // « non disponible » avec sa raison, et aucune couche à l'écran sous ce nom (la précédente est déjà retirée).
    async loadVerifiedTileLayer(layerId, layer, token) {
        let data = null;
        try {
            const resp = await fetch(`${this.config.apiBaseUrl}/layer-url/${layerId}`);
            try { data = await resp.json(); } catch (_) { data = null; }
        } catch (error) {
            data = { success: false, error: `${satT('not_available', 'non disponible', {})} : `
                + satT('server_unreachable', 'serveur injoignable ({detail})', { detail: error.message }) };
        }
        if (this._stale(token)) return;
        if (!data || !data.success) {
            this.showToast(`${SatellitePanel._text(layer, 'name')} : ${(data && data.error) || satT('not_available', 'non disponible', {})}`,
                'warning');
            return;
        }
        this.activeLayerObject = L.tileLayer(data.url, this._tileOptions(layer, {
            attribution: data.attribution || layer.attribution || ''
        })).addTo(this.map);
        this.showToast(satT('wc_loaded', '{name} : carte de {year}, source vérifiée',
            { name: SatellitePanel._text(layer, 'name'), year: data.vintage || layer.vintage }), 'success');
    }

    async loadWMSLayer(layerId, layer, token) {
        try {
            const wmsUrl = layer.wms_url;
            if (!wmsUrl) {
                this.showToast(satT('wms_url_missing', 'Adresse WMS non disponible', {}), 'error');
                return;
            }
            if (this._stale(token)) return;

            this.activeLayerObject = L.tileLayer.wms(wmsUrl, this._tileOptions(layer, {
                layers: layer.wms_layers,
                format: layer.wms_format || 'image/png',
                transparent: true,
                attribution: layer.attribution || ''
            })).addTo(this.map);

            console.log(`[SAT] Couche WMS ${layerId} chargee (${wmsUrl})`);
            this.showToast(satT('layer_loaded', 'Couche « {name} » chargée', { name: SatellitePanel._text(layer, 'name') }), 'success');
        } catch (error) {
            console.error('[SAT] Erreur WMS:', error);
            this.showToast(satT('wms_error', 'Erreur de chargement de la couche WMS', {}), 'error');
        }
    }

    async loadProxyWMSLayer(layerId, layer, token) {
        try {
            const resp = await fetch(`${this.config.apiBaseUrl}/layer-url/${layerId}`);
            const data = await resp.json();
            if (this._stale(token)) return;
            if (!data.success) {
                this.showToast(satT('proxy_url_error', 'Adresse du relais non obtenue', {}), 'error');
                return;
            }

            // Le proxy URL est une route Flask qui relaie la requête WMS
            const proxyBase = data.url;  // ex: /satellite/api/proxy/wms/nasa_ocean_color
            const wmsVersion = data.wms_version || layer.wms_version || '1.3.0';
            const crsParam = wmsVersion === '1.3.0' ? 'CRS' : 'SRS';

            this.activeLayerObject = L.tileLayer.wms(proxyBase, this._tileOptions(layer, {
                layers: data.wms_layers || layer.wms_layers,
                format: data.wms_format || layer.wms_format || 'image/png',
                transparent: true,
                version: wmsVersion,
                [crsParam]: 'EPSG:3857',
                attribution: layer.attribution || ''
            })).addTo(this.map);

            console.log(`[SAT] Couche WMS proxy ${layerId} chargee (${proxyBase})`);
            this.showToast(satT('layer_loaded_proxy', 'Couche « {name} » chargée (par le relais du serveur)', { name: SatellitePanel._text(layer, 'name') }), 'success');
        } catch (error) {
            console.error('[SAT] Erreur WMS proxy:', error);
            this.showToast(satT('proxy_error', 'Erreur de chargement de la couche par le relais', {}), 'error');
        }
    }

    // ========================================
    // ZOOM BANNER
    // ========================================

    // Ce que le zoom courant fait à la couche, hors de sa plage exploitable ; null dans la plage
    _zoomAdvice(layer, zoom) {
        const { min, native } = this._zoomRange(layer);
        if (min !== null && zoom < min) {
            const name = SatellitePanel._text(layer, 'name');
            const text = layer.requires_auth
                ? satT('zb_quota', '« {name} » : aucune tuile demandée sous le zoom {min} (quota de la source)', { name, min })
                : Number.isInteger(layer.source_min_zoom) && zoom < layer.source_min_zoom
                    ? satT('zb_source', '« {name} » : la source ne sert aucune tuile sous le zoom {min}', { name, min: layer.source_min_zoom })
                    : satT('zb_unreadable', '« {name} » : peu lisible à cette échelle (plage exploitable à partir du zoom {min})', { name, min });
            return { text, button: satT('zb_button', 'Zoom {z}', { z: min }), target: min };
        }
        if (native !== null && zoom > native) {
            return {
                text: satT('zb_native', 'Au-delà de la résolution native (zoom {z}) : image agrandie, sans détail supplémentaire', { z: native }),
                button: satT('zb_button', 'Zoom {z}', { z: native }), target: native
            };
        }
        return null;
    }

    // Réévalué à chaque fin de zoom et après chaque sélection
    _updateZoomBanner() {
        const banner = document.getElementById('zoomBanner');
        if (!banner) return;
        const layer = this.currentLayer ? this.allLayersData[this.currentLayer] : null;
        const advice = layer && this.activeLayerObject ? this._zoomAdvice(layer, this.map.getZoom()) : null;
        this._bannerTarget = advice ? advice.target : null;
        if (!advice) {
            banner.style.display = 'none';
            return;
        }
        const text = document.getElementById('zoomBannerText');
        if (text) text.textContent = advice.text;
        const button = document.getElementById('zoomBannerBtn');
        if (button) button.textContent = advice.button;
        banner.style.display = 'flex';
    }

    // Bouton du bandeau : revenir dans la plage exploitable de la couche active
    zoomIntoRange() {
        if (Number.isInteger(this._bannerTarget)) this.map.setZoom(this._bannerTarget);
    }

    // ========================================
    // FIRMS (audit satellite 3.6 : au niveau de /map)
    // ========================================

    // Une couche qui déclare la grille du serveur (`firms_grid` : mêmes satellites, mêmes 24 h) montre ses cellules de
    // 0,5° sous `firms_points_min_zoom`, sans appel à FIRMS (grille du monde recalculée toutes les 30 min). Au-delà, et
    // pour les autres couches, les détections une à une de l'emprise élargie de moitié de chaque côté, rechargées quand
    // la vue en sort. Rendu canvas ; couleur et taille selon la puissance radiative, table commune à /map
    // (firms_style.js). Avant : les points de l'emprise du moment, jamais rechargés, en marqueurs SVG (D2).
    _firmsMode(layer) {
        const from = Number.isInteger(layer.firms_points_min_zoom) ? layer.firms_points_min_zoom : null;
        return layer.firms_grid && from !== null && this.map.getZoom() < from ? 'grid' : 'points';
    }

    // Emprise de la vue élargie de `pad` (part de sa largeur et de sa hauteur) de chaque côté, bornée au monde comme le
    // serveur la borne : l'emprise retenue comme chargée est celle qui a été servie
    _firmsBbox(pad) {
        const b = this.map.getBounds();
        const w = b.getWest(), e = b.getEast(), s = b.getSouth(), n = b.getNorth();
        const dx = (e - w) * pad, dy = (n - s) * pad;
        return [Math.max(-180, w - dx), Math.max(-90, s - dy), Math.min(180, e + dx), Math.min(90, n + dy)];
    }

    _firmsCovered(loaded) {
        if (!loaded) return false;
        const [w, s, e, n] = this._firmsBbox(0);
        return w >= loaded[0] && s >= loaded[1] && e <= loaded[2] && n <= loaded[3];
    }

    async loadFIRMSLayer(layerId, layer, token) {
        if (this._firms) clearTimeout(this._firms.retryTimer);
        this._firms = { layerId, layer, token, mode: null, loaded: null, seq: 0, warming: 0, retryTimer: null };
        await this._refreshFIRMS();
    }

    // Fin d'un déplacement ou d'un zoom : la couche FIRMS active est rechargée si la vue sort de ce qui est chargé (ou en
    // cours de chargement), ou si le zoom fait passer de la grille aux points (ou l'inverse). Une rafale de déplacements
    // ne fait qu'une demande ; la fin du zoom de départ, que Leaflet signale aussi, n'en refait pas une seconde.
    _onFIRMSMove() {
        clearTimeout(this._firmsMoveTimer);
        const delay = Number.isFinite(this.config.firmsMoveDelayMs) ? this.config.firmsMoveDelayMs : 300;
        this._firmsMoveTimer = setTimeout(() => {
            const st = this._firms;
            if (!st || this._stale(st.token) || this.currentLayer !== st.layerId) return;
            const mode = this._firmsMode(st.layer);
            const target = st.inflight || { mode: st.mode, bbox: st.loaded };
            if (mode === target.mode && (mode === 'grid' || this._firmsCovered(target.bbox))) return;
            this._refreshFIRMS();
        }, delay);
    }

    _firmsReason(code) {
        return ({
            no_map_key: satT('fr_no_key', 'clé NASA FIRMS absente du serveur', {}),
            empty: satT('fr_empty', 'aucune détection reçue des satellites en 24 h', {}),
            sources: satT('fr_sources', 'sources FIRMS en échec', {}),
            exception: satT('fr_exception', 'erreur de la tâche du serveur', {}),
        })[code] || String(code || satT('fr_no_reason', 'raison non donnée', {}));
    }

    async _refreshFIRMS() {
        const st = this._firms;
        if (!st) return;
        const seq = ++st.seq;
        clearTimeout(st.retryTimer);
        const mode = this._firmsMode(st.layer);
        const announce = mode !== st.mode;          // première vue, ou passage grille ↔ points : dit ; sinon, silencieux
        const api = this.config.apiBaseUrl;
        let url, bbox = null;
        if (mode === 'grid') {
            url = `${api}/firms/grid`;
        } else {
            bbox = this._firmsBbox(0.5);
            const params = new URLSearchParams({ bbox: bbox.map(v => v.toFixed(4)).join(','),
                days: String(st.layer.firms_days || 1) });
            // Sans source déclarée, le serveur prend NOAA-20 et NOAA-21 (Suomi NPP est arrêté depuis le 02/11/2026)
            if (st.layer.firms_api_source) params.set('source', st.layer.firms_api_source);
            url = `${api}/firms/active?${params}`;
        }
        let data = null, status = 0;
        st.inflight = { mode, bbox };
        try {
            const resp = await fetch(url);
            status = resp.status;
            try { data = await resp.json(); } catch (_) { data = null; }
        } catch (error) {
            data = { success: false, error: satT('server_unreachable', 'serveur injoignable ({detail})', { detail: error.message }) };
        }
        if (this._stale(st.token) || this._firms !== st || seq !== st.seq) return;
        st.inflight = null;
        const meta = (data && data.metadata) || {};

        // Grille froide : la tâche du serveur la calcule ; quatre nouveaux essais espacés de 45 s, puis on le dit
        if (mode === 'grid' && data && data.success === false && meta.status === 'warming') {
            this._dropFIRMSLayer(st);
            if (st.warming < 4) {
                st.warming += 1;
                st.retryTimer = setTimeout(() => this._refreshFIRMS(), 45000);
                if (announce) {
                    this.showToast(satT('fr_warming', 'Feux FIRMS : grille du monde en cours de calcul par le serveur, nouvel essai dans 45 s', {}),
                        'warning');
                }
            } else {
                this.showToast(satT('fr_still_warming', 'Feux FIRMS indisponibles : grille toujours en cours de calcul', {}), 'error');
            }
            st.mode = mode;
            return;
        }
        if (!data || !data.success || !data.data || !Array.isArray(data.data.features)) {
            // Rien à la place : ni les points d'une autre emprise, ni la grille d'une autre échelle
            this._dropFIRMSLayer(st);
            st.mode = null; st.loaded = null;
            const reason = (data && data.error)
                ? data.error + (meta.reason && meta.status === 'error' ? ` (${this._firmsReason(meta.reason)})` : '')
                : `HTTP ${status}`;
            const detail = meta.detail ? ` — ${meta.detail}` : '';
            this.showToast(satT('fr_unavailable', 'Feux FIRMS indisponibles : {reason}', { reason: reason + detail }), 'error');
            return;
        }
        st.warming = 0;
        const features = data.data.features;
        let next;
        try {
            next = mode === 'grid' ? this._firmsGridLayer(features, meta) : this._firmsPointsLayer(features);
        } catch (error) {
            this._dropFIRMSLayer(st);
            st.mode = null; st.loaded = null;
            this.showToast(satT('fr_unavailable', 'Feux FIRMS indisponibles : {reason}', { reason: error.message }), 'error');
            return;
        }
        this._dropFIRMSLayer(st);
        this.activeLayerObject = next.addTo(this.map);
        st.mode = mode; st.loaded = bbox;
        this._showFiresLegend(true, mode);

        const failed = Object.values(meta.sources || {}).filter(x => x && x.success === false).map(x => x.satellite);
        const hours = meta.window_hours || (st.layer.firms_days || 1) * 24;
        const parts = [];
        if (mode === 'grid') {
            const sats = Object.entries(meta.by_satellite || {}).map(([sat, n]) => `${sat} (${n})`).join(' + ');
            const time = String(meta.generated_at || '').slice(11, 16);
            parts.push(satT('fr_cells', '{n} cellules de {cell}° ({det} détections, dont {low} de confiance faible écartées)', {
                n: features.length, cell: satDecimal('0.5'), det: meta.detections_total != null ? meta.detections_total : '?',
                low: meta.low_confidence_dropped != null ? meta.low_confidence_dropped : '?' }));
            // Grille plafonnée par le serveur (firms_grid.MAX_CELLS) : les cellules les plus faibles ne sont pas servies
            if (Number.isFinite(meta.cells_total) && meta.cells_total > features.length) {
                parts.push(satT('fr_capped', 'les {n} cellules les plus puissantes sur {total} : les autres ne sont pas dessinées',
                    { n: features.length, total: meta.cells_total }));
            }
            parts.push(satT('fr_last24', '24 dernières heures', {}) + (sats ? ' : ' + sats : '')
                + (time ? ' ; ' + satT('fr_grid_time', 'grille de {time} UTC', { time }) : ''));
            if (meta.refresh_error) {
                parts.push(satT('fr_refresh_failed', 'dernier calcul en échec ({reason}) : grille précédente conservée',
                    { reason: this._firmsReason(meta.refresh_error.reason) }));
            }
            parts.push(satT('fr_points_from', 'détections une à une à partir du zoom {z}', { z: st.layer.firms_points_min_zoom }));
        } else {
            parts.push(features.length
                ? satT('fr_active', '{n} feux actifs ({hours} dernières heures)', { n: features.length, hours })
                : satT('fr_none', 'Aucun feu actif détecté dans cette zone ({hours} dernières heures)', { hours }));
        }
        if (failed.length) parts.push(satT('fr_failed_list', 'en échec : {list}', { list: failed.join(', ') }));
        console.log(`[SAT] FIRMS ${st.layerId} (${mode}) : ${features.length} objets`, meta.sources || {});
        if (announce || failed.length) {
            const kind = failed.length || meta.refresh_error || !features.length ? 'warning' : 'success';
            this.showToast(parts.join(' ; '), kind);
        }
    }

    // Couche retirée ou remplacée : plus de rechargement ni de nouvel essai, plus de légende
    _endFIRMS() {
        if (this._firms) clearTimeout(this._firms.retryTimer);
        clearTimeout(this._firmsMoveTimer);
        this._firms = null;
        this._showFiresLegend(false);
    }

    // Retire la couche FIRMS affichée, si c'est bien celle de cette sélection
    _dropFIRMSLayer(st) {
        if (this._firms === st && this.activeLayerObject && this.activeLayerObject._firmsLayer) {
            this.map.removeLayer(this.activeLayerObject);
            this.activeLayerObject = null;
        }
    }

    /** Valeur numérique publiée, ou null : une puissance absente reste absente (jamais 0, jamais « < 10 MW »). */
    static _published(v) {
        if (v === null || v === undefined || v === '') return null;
        const f = Number(v);
        return Number.isFinite(f) ? f : null;
    }

    /** Pastille d'une puissance radiative (MW) : couleur et taille de la table commune ; sans valeur publiée, grise. */
    _frpMarker(latlng, frp) {
        const S = window.FirmsStyle;
        if (!S) throw new Error('table des classes de puissance non chargée (firms_style.js)');
        const known = SatellitePanel._published(frp);
        return L.circleMarker(latlng, {
            renderer: this._frpRenderer(),
            radius: known === null ? 3 : S.radius2d(known),
            fillColor: known === null ? FRP_UNPUBLISHED_COLOR : S.classify(known).color,
            color: '#fff',
            weight: 1,
            ...this._pointOpacity()
        });
    }

    _firmsGridLayer(cells, meta) {
        const layer = L.geoJSON({ type: 'FeatureCollection', features: cells }, {
            attribution: '© NASA FIRMS',
            pointToLayer: (feature, latlng) => this._frpMarker(latlng, (feature.properties || {}).frp_total),
            onEachFeature: (feature, featureLayer) => {
                const p = feature.properties || {};
                const total = SatellitePanel._published(p.frp_total), max = SatellitePanel._published(p.frp_max);
                featureLayer.bindPopup(
                    `<b>${escapeHtml(satT('fp_cell_title', 'Feux actifs FIRMS — cellule de {cell}°', { cell: satDecimal(meta.cell_deg || 0.5) }))}</b><br>` +
                    escapeHtml(p.count > 1 ? satT('fp_det_many', '{n} détections en 24 h', { n: p.count })
                        : satT('fp_det_one', '{n} détection en 24 h', { n: p.count })) +
                    (p.high_confidence ? escapeHtml(` (${satT('fp_high_conf', 'dont {n} de confiance élevée', { n: p.high_confidence })})`) : '') + '<br>' +
                    escapeHtml(satT('fp_total', 'Puissance totale : {v}', { v: total === null ? satT('unpublished_f', 'non publiée', {}) : total.toFixed(1) + ' MW' })) +
                    (max === null ? '' : ` (max ${max.toFixed(1)} MW)`) + '<br>' +
                    escapeHtml(satT('fp_last_acq', 'Dernière acquisition : {v}', { v: p.acq_date || satT('unpublished_f', 'non publiée', {}) }))
                    + (p.acq_date ? ' ' + SatellitePanel._hhmm(p.acq_time) : '')
                );
            }
        });
        layer._firmsLayer = true;
        return layer;
    }

    _firmsPointsLayer(features) {
        const layer = L.geoJSON({ type: 'FeatureCollection', features }, {
            attribution: '© NASA FIRMS',
            pointToLayer: (feature, latlng) => this._frpMarker(latlng, (feature.properties || {}).frp),
            onEachFeature: (feature, featureLayer) => {
                const p = feature.properties || {};
                const frp = SatellitePanel._published(p.frp);
                featureLayer.bindPopup(
                    `<b>${escapeHtml(satT('fp_point_title', 'Feu actif FIRMS', {}))}</b><br>` +
                    escapeHtml(satT('fp_acq', 'Acquisition : {v}', { v: p.acq_date || satT('unpublished_f', 'non publiée', {}) }))
                    + `${p.acq_date ? ' ' + SatellitePanel._hhmm(p.acq_time) : ''}<br>` +
                    escapeHtml(satT('fp_sat', 'Satellite : {v}', { v: p.satellite || satT('unpublished_m', 'non publié', {}) })) + '<br>' +
                    escapeHtml(satT('fp_conf', 'Confiance : {v}', {
                        v: String(p.confidence == null || p.confidence === '' ? satT('unpublished_f', 'non publiée', {}) : p.confidence) })) + '<br>' +
                    escapeHtml(satT('fp_frp', 'Puissance radiative (FRP) : {v}', { v: frp === null ? satT('unpublished_f', 'non publiée', {}) : `${frp} MW` }))
                );
            }
        });
        layer._firmsLayer = true;
        return layer;
    }

    /** « 33 » (HHMM sans zéro initial) → « 00:33 UTC » ; heure absente : chaîne vide. */
    static _hhmm(t) {
        const d = String(t == null ? '' : t).replace(/\D/g, '');
        if (!d) return '';
        const p = d.padStart(4, '0').slice(-4);
        return `${p.slice(0, 2)}:${p.slice(2)} UTC`;
    }

    // Légende des puissances radiatives : couches FIRMS et EUMETView ; la note dit ce que porte une pastille
    _showFiresLegend(on, mode) {
        const box = document.getElementById('firesLegend');
        if (!box) return;
        box.style.display = on ? '' : 'none';
        const note = document.getElementById('firesLegendNote');
        if (note && on) {
            note.textContent = mode === 'grid'
                ? satT('legend_cell', 'Pastille : cellule de {cell}°, puissance totale de ses détections', { cell: satDecimal('0.5') })
                : satT('legend_point', 'Pastille : une détection, sa puissance', {});
        }
    }

    // ========================================
    // EUMETView : points chauds Sentinel-3 SLSTR et MTG (audit satellite, 0.9)
    // ========================================


    /** Un seul canevas pour les points (plusieurs milliers à petite échelle) ; sans L.canvas, le rendu par défaut. */
    _frpRenderer() {
        if (!this._frpCanvas && typeof L.canvas === 'function') this._frpCanvas = L.canvas();
        return this._frpCanvas;
    }

    _frpPopup(p, demo) {
        const num = v => (v == null || !Number.isFinite(v) ? null : v);
        const frp = num(p.frp), err = num(p.frp_err), conf = num(p.confidence);
        const when = p.observed_at
            ? escapeHtml(String(p.observed_at).replace('T', ' ').replace(/:\d\d(\.\d+)?Z$/, '')) + ' UTC'
            : escapeHtml(satT('unpublished_f', 'non publiée', {}));
        const power = frp == null ? satT('unpublished_f', 'non publiée', {})
            : `${frp.toFixed(1)} MW` + (err == null ? ` (${satT('hp_err_unpublished', 'incertitude non publiée', {})})` : ` ± ${err.toFixed(1)} MW`);
        return `<b>${escapeHtml(satT('hp_title', 'Point chaud — {sat}', { sat: String(p.satellite || satT('hp_sat_unknown', 'satellite non précisé', {})) }))}</b>` +
            (demo ? ` <i>(${escapeHtml(satT('hp_demo', 'produit en démonstration', {}))})</i>` : '') + '<br>' +
            `${escapeHtml(satT('hp_obs', 'Observation : {v}', { v: '' }))}${when}<br>` +
            escapeHtml(satT('fp_frp', 'Puissance radiative (FRP) : {v}', { v: power })) + '<br>' +
            escapeHtml(satT('hp_conf', 'Confiance publiée : {v}', { v: conf == null ? satT('unpublished_f', 'non publiée', {}) : String(conf) })) +
            (p.channel ? `<br>${escapeHtml(satT('hp_channel', 'Canal : {v}', { v: String(p.channel) }))}` : '') +
            `<br><small>${escapeHtml(satT('hp_kind', 'Feu, torchère ou volcan : le produit ne les distingue pas.', {}))}</small>`;
    }

    async loadEUMETViewFRPLayer(layerId, layer, token) {
        const demo = layer.product_status === 'demonstration';
        try {
            // Emprise lue après la fin du zoom de départ, comme FIRMS
            const bounds = this.map.getBounds();
            const bbox = [bounds.getWest(), bounds.getSouth(), bounds.getEast(), bounds.getNorth()]
                .map(v => v.toFixed(4)).join(',');
            const params = new URLSearchParams({ product: layer.frp_product, bbox });
            if (layer.frp_hours) params.set('hours', String(layer.frp_hours));

            const resp = await fetch(`/satellite/api/eumetview/frp?${params}`);
            let data = null;
            try { data = await resp.json(); } catch (_) { data = null; }
            if (this._stale(token)) return;
            const meta = (data && data.metadata) || {};
            if (data && data.success === false && meta.outside_disk) {
                // Zone que le satellite ne voit pas : ni une panne, ni « aucun point chaud »
                this.showToast(`${layer.name} : ${data.error}`, 'warning');
                return;
            }
            if (!resp.ok || !data || !data.success) {
                throw new Error((data && data.error) || `HTTP ${resp.status}`);
            }

            const count = data.count || 0;
            const hours = meta.window_hours || layer.frp_hours;
            const sats = Object.values(meta.satellites || {}).filter(Boolean);
            const failed = sats.filter(st => st.success === false).map(st => st.satellite);
            const capped = sats.filter(st => st.truncated).map(st => st.satellite);

            this.activeLayerObject = L.geoJSON(data.data, {
                attribution: meta.attribution || layer.attribution || '',
                // Même table que FIRMS (firms_style.js) : une légende pour les deux sources
                pointToLayer: (feature, latlng) => this._frpMarker(latlng, (feature.properties || {}).frp),
                onEachFeature: (feature, featureLayer) => {
                    featureLayer.bindPopup(this._frpPopup(feature.properties || {}, demo));
                }
            }).addTo(this.map);
            this._showFiresLegend(true, 'points');

            const label = meta.label || SatellitePanel._text(layer, 'name');
            const parts = [count > 1 ? satT('hs_many', '{n} points chauds {label} ({hours} h)', { n: count, label, hours })
                : satT('hs_one', '{n} point chaud {label} ({hours} h)', { n: count, label, hours })];
            if (demo) parts.push(satT('hp_demo', 'produit en démonstration', {}));
            if (failed.length) parts.push(satT('fr_failed_list', 'en échec : {list}', { list: failed.join(', ') }));
            if (capped.length) {
                parts.push(satT('hs_capped', 'plafond atteint ({list}) : seules les détections les plus récentes', { list: capped.join(', ') }));
            }
            if (count === 0 && !failed.length) {
                parts.push(layer.frp_product === 'slstr'
                    ? satT('hs_none_slstr', 'aucune détection : les nuages masquent le sol, et une zone n\'est pas survolée à chaque heure', {})
                    : satT('hs_none', 'aucune détection : les nuages masquent le sol', {}));
            }
            console.log(`[SAT] EUMETView ${layerId}: ${count} détections (${hours} h)`, meta.satellites || {});
            this.showToast(parts.join(' ; '), failed.length || capped.length || count === 0 ? 'warning' : 'success');
        } catch (error) {
            console.error('[SAT] Erreur EUMETView:', error);
            this.showToast(satT('eu_unavailable', 'EUMETView indisponible : {reason}', { reason: error.message }), 'error');
        }
    }

    // Tuiles Copernicus servies par le serveur (audit satellite 2.1) : le jeton du compte reste sur le serveur, qui tient
    // le quota en tuiles réellement demandées à Copernicus. Tuiles de 512 px un niveau plus haut (zoomOffset -1) : même
    // netteté, quatre fois moins de requêtes. Le serveur refuse une tuile quand ses appels à Copernicus sont tous pris
    // (503) : elle est redemandée deux fois ; un échec définitif est expliqué par la réponse du serveur (raison, ou quota
    // atteint), une fois toutes les 15 s au plus.
    async loadAdvancedLayer(layerId, layer, selection) {
        if (!this.advancedMode) {
            this.showToast(satT('advanced_required', 'Mode avancé requis pour cette couche', {}), 'warning');
            return;
        }
        let data = null;
        try {
            const resp = await fetch(`${this.config.apiBaseUrl}/layer-url/${layerId}`);
            try { data = await resp.json(); } catch (_) { data = null; }
        } catch (error) {
            data = { success: false, error: `${satT('not_available', 'non disponible', {})} : `
                + satT('server_unreachable', 'serveur injoignable ({detail})', { detail: error.message }) };
        }
        if (this._stale(selection)) return;
        if (!data || !data.success || data.type !== 'copernicus_tiles') {
            this.showToast(`${SatellitePanel._text(layer, 'name')} : ${(data && data.error) || satT('not_available', 'non disponible', {})}`,
                'warning');
            return;
        }
        const period = SatellitePanel._cdsePeriodOf(this.cdsePeriod, SatellitePanel._todayUTC());
        this._cdseBaseUrl = data.url;
        const tiles = L.tileLayer(`${data.url}?${SatellitePanel._cdseQuery(period)}`, this._tileOptions(layer, {
            tileSize: data.tile_size,
            zoomOffset: data.zoom_offset,
            attribution: data.attribution || layer.attribution || '&copy; Copernicus Sentinel Data'
        }));
        tiles.on('tileerror', ev => this._onCopernicusTileError(layer, ev));
        tiles.on('tileload', () => this._refreshQuotaSoon());
        this.activeLayerObject = tiles.addTo(this.map);
        this._showCdsePeriodBar(true, period);
        this._showCompareBar(true);
        this.showToast(`${SatellitePanel._text(layer, 'name')} — ${SatellitePanel._cdsePeriodText(period)} ; `
            + satT('cdse_tiles_quota', 'tuiles servies par le serveur, dans le quota', {}), 'success');
        this._refreshAcquisitions(true);
    }

    // ========================================
    // COPERNICUS DATÉ (audit satellite 3.1)
    // ========================================

    // Chaque tuile Copernicus est demandée pour une période (du jour `from` au jour `to`, inclus) et sous un plafond de
    // nuages : en chaque point, l'acquisition la plus récente de la période qui le couvre. Sans période, Copernicus
    // rendait « la dernière image valide », sans date. Les acquisitions qui recoupent la vue sont lues sur le
    // catalogue public de Copernicus (hors quota des tuiles) et dites ; un clic sur l'une affiche ce seul jour.

    static _todayUTC() {
        return new Date().toISOString().slice(0, 10);
    }

    static _isCdse(layerId, layer) {
        return !!layer && !!layer.requires_auth && String(layerId || '').startsWith('copernicus_');
    }

    /** Période complète ({from, to, days, maxcc}) d'un choix {to|null, days, maxcc} ; `to` nul : aujourd'hui (UTC). */
    static _cdsePeriodOf(choice, today) {
        const to = choice.to || today;
        const start = new Date(to + 'T00:00:00Z');
        start.setUTCDate(start.getUTCDate() - (choice.days - 1));
        return { from: start.toISOString().slice(0, 10), to, days: choice.days, maxcc: choice.maxcc };
    }

    static _cdseQuery(period) {
        return `from=${period.from}&to=${period.to}&maxcc=${period.maxcc}`;
    }

    static _frDate(iso) {
        return String(iso).slice(0, 10).split('-').reverse().join('/');
    }

    static _cdsePeriodText(period) {
        const when = period.days === 1 ? satT('image_of', 'image du {date}', { date: SatellitePanel._frDate(period.to) })
            : satT('period_from_to', 'période du {from} au {to}',
                { from: SatellitePanel._frDate(period.from), to: SatellitePanel._frDate(period.to) });
        return `${when}, ${satT('clouds_max_product', 'nuages ≤ {pct} % (moyenne de chaque produit, pas de la vue)', { pct: period.maxcc })}`;
    }

    _showCdsePeriodBar(show, period) {
        const bar = document.getElementById('cdsePeriodBar');
        if (bar) bar.classList.toggle('visible', !!show);
        if (!show) {
            const info = document.getElementById('cdseAcqInfo');
            if (info) info.replaceChildren();
            this._acq = null;
            return;
        }
        const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = String(v); };
        set('cdseTo', period.to);
        set('cdseDays', period.days);
        set('cdseMaxcc', period.maxcc);
        const to = document.getElementById('cdseTo');
        if (to) to.max = SatellitePanel._todayUTC();
    }

    /** Change la période ou le plafond (valeurs vérifiées ; une valeur invalide est refusée et dite), sans changer la
     *  vue ni l'opacité choisie ; les dates d'acquisition sont relues. */
    setCdsePeriod(change) {
        const layer = this.currentLayer ? this.allLayersData[this.currentLayer] : null;
        const next = { ...this.cdsePeriod };
        const today = SatellitePanel._todayUTC();
        if (change.to !== undefined) {
            const d = String(change.to || '');
            if (!/^\d{4}-\d{2}-\d{2}$/.test(d) || d > today) {
                this.showToast(satT('cdse_date_refused', 'Date {value} refusée : AAAA-MM-JJ, au plus aujourd\'hui ({today})',
                    { value: d || satT('empty', 'vide', {}), today: SatellitePanel._frDate(today) }), 'warning');
                this._showCdsePeriodBar(true, SatellitePanel._cdsePeriodOf(this.cdsePeriod, today));
                return;
            }
            next.to = d === today ? null : d;
        }
        if (change.days !== undefined) next.days = Number(change.days);
        if (change.maxcc !== undefined) next.maxcc = Number(change.maxcc);
        if (!CDSE_DAYS.includes(next.days) || !CDSE_MAXCC.includes(next.maxcc)) {
            this.showToast(satT('cdse_choice_out', 'Période ou plafond de nuages hors des choix proposés', {}), 'warning');
            return;
        }
        this.cdsePeriod = next;
        if (this.compareLayerA) this._clearCompareLayers();   // le rideau montrait d'autres périodes : il se retire
        const period = SatellitePanel._cdsePeriodOf(next, today);
        this._showCdsePeriodBar(true, period);
        if (!SatellitePanel._isCdse(this.currentLayer, layer) || !this.activeLayerObject || !this._cdseBaseUrl) return;
        this.activeLayerObject.setUrl(`${this._cdseBaseUrl}?${SatellitePanel._cdseQuery(period)}`);
        this.showToast(`${layer.name} — ${SatellitePanel._cdsePeriodText(period)}`, 'info');
        this._refreshAcquisitions(true);
    }

    _onCdseMove() {
        const layer = this.currentLayer ? this.allLayersData[this.currentLayer] : null;
        if (!SatellitePanel._isCdse(this.currentLayer, layer)) return;
        clearTimeout(this._acqTimer);
        this._acqTimer = setTimeout(() => this._refreshAcquisitions(false), 700);
    }

    /** Acquisitions Sentinel-2 qui recoupent la vue, dans la période et sous le plafond. Relues quand la vue sort de
     *  l'emprise lue (vue agrandie d'un quart de chaque côté) ou que la période change. */
    async _refreshAcquisitions(force) {
        const layerId = this.currentLayer;
        const layer = layerId ? this.allLayersData[layerId] : null;
        if (!SatellitePanel._isCdse(layerId, layer) || !this.map) return;
        const period = SatellitePanel._cdsePeriodOf(this.cdsePeriod, SatellitePanel._todayUTC());
        const key = SatellitePanel._cdseQuery(period);
        const b = this.map.getBounds();
        const view = { w: b.getWest(), e: b.getEast(), s: b.getSouth(), n: b.getNorth() };
        const prev = this._acq;
        const inside = r => r && view.w >= r.w && view.e <= r.e && view.s >= r.s && view.n <= r.n;
        if (!force && prev && prev.key === key && inside(prev.box)) return;
        const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
        const dx = (view.e - view.w) / 4, dy = (view.n - view.s) / 4;     // vue agrandie d'un quart de chaque côté
        const box = { w: clamp(view.w - dx, -180, 180), e: clamp(view.e + dx, -180, 180),
            s: clamp(view.s - dy, -90, 90), n: clamp(view.n + dy, -90, 90) };
        const { w, e, s: sth, n } = box;
        const info = document.getElementById('cdseAcqInfo');
        if (e - w > 5 || n - sth > 5) {
            this._acq = null;
            if (info) info.textContent = satT('acq_zoom_in', 'Dates d\'acquisition : rapprocher la vue (5° de côté au plus) pour les lire', {});
            return;
        }
        const seq = (this._acqSeq = (this._acqSeq || 0) + 1);
        let body = null;
        try {
            const bbox = [w, sth, e, n].map(v => v.toFixed(4)).join(',');
            const resp = await fetch(`${this.config.apiBaseUrl}/copernicus/acquisitions?bbox=${bbox}&${key}`);
            try { body = await resp.json(); } catch (_) { body = null; }
        } catch (error) {
            body = { success: false, error: `${satT('not_available', 'non disponible', {})} : `
                + satT('server_unreachable', 'serveur injoignable ({detail})', { detail: error.message }) };
        }
        if (seq !== this._acqSeq || this.currentLayer !== layerId) return;     // une lecture plus récente l'emporte
        this._acq = body && body.success ? { key, box } : null;
        this._showAcquisitions(body, period);
    }

    static _acqLabel(a) {
        const sat = String(a.platform || '').replace(/^sentinel-/i, 'S').toUpperCase();
        const clouds = (a.tiles || []).map(t => t.cloud_cover).filter(v => typeof v === 'number');
        const lo = Math.min(...clouds), hi = Math.max(...clouds);
        const cc = !clouds.length ? satT('acq_clouds_unpublished', 'nuages non publiés', {})
            : (Math.round(lo) === Math.round(hi) ? `${Math.round(lo)} %` : `${Math.round(lo)}–${Math.round(hi)} %`);
        return `${SatellitePanel._frDate(a.date)} ${String(a.datetime).slice(11, 16)} UTC ${sat} (${cc})`;
    }

    _showAcquisitions(body, period) {
        const info = document.getElementById('cdseAcqInfo');
        if (!info) return;
        if (!body || !body.success) {
            info.textContent = satT('acq_unavailable', 'Dates d\'acquisition {reason} : l\'image n\'est pas datée',
                { reason: (body && body.error) || satT('acq_not_available', 'non disponibles', {}) });
            return;
        }
        const list = body.acquisitions || [];
        if (!list.length) {
            info.textContent = satT('acq_none', 'Aucune acquisition de la période sous {pct} % de nuages dans la vue : l\'image est vide ; '
                + 'élargir la période ou le plafond', { pct: period.maxcc });
            return;
        }
        const head = document.createElement('span');
        head.textContent = (period.days === 1 ? satT('acq_one', 'Acquisition', {})
            : satT('acq_most_recent', 'En chaque point, la plus récente qui le couvre parmi', {}))
            + (body.truncated ? ` (${satT('acq_truncated', '100 produits au moins : les plus récents', {})})` : '') + ' : ';
        const chips = list.slice(0, 6).map(a => {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'cdse-acq';
            b.textContent = SatellitePanel._acqLabel(a);
            b.title = (a.tiles || []).map(t => satT('acq_tile_clouds', '{tile} : {pct} % de nuages', { tile: t.tile, pct: satDecimal(t.cloud_cover) }))
                .join(' ; ') + (period.days === 1 ? '' : ' — ' + satT('acq_click_day', 'cliquer pour n\'afficher que ce jour', {}));
            b.onclick = () => this.setCdsePeriod({ to: a.date, days: 1 });
            return b;
        });
        const more = list.length > 6 ? [Object.assign(document.createElement('span'),
            { textContent: ` et ${list.length - 6} autre${list.length - 6 > 1 ? 's' : ''}` })] : [];
        info.replaceChildren(head, ...chips, ...more);
    }

    _onCopernicusTileError(layer, ev) {
        const tile = ev && ev.tile;
        if (!tile) return;
        if (this._copernicusQuotaUntil && Date.now() < this._copernicusQuotaUntil) return;   // quota atteint : déjà dit
        const src = String(tile.src || '');
        // L'adresse garde sa période (audit 3.1) : seul le compteur d'essais change
        const base = src.replace(/([?&])retry=\d+(&|$)/, (m, a, b) => (b ? a : '')).replace(/[?&]$/, '');
        const tries = Number((tile.dataset && tile.dataset.retries) || 0);
        if (base && tries < 2) {
            tile.dataset.retries = String(tries + 1);
            // Une tuile retirée entre-temps (carte déplacée) n'est pas redemandée : elle coûterait du quota pour rien
            setTimeout(() => {
                if (tile.src === src && tile.isConnected !== false) {
                    tile.src = `${base}${base.includes('?') ? '&' : '?'}retry=${tries + 1}`;
                }
            }, 1000 * (tries + 1));
            return;
        }
        this._explainCopernicusFailure(layer, base);
    }

    async _explainCopernicusFailure(layer, url) {
        const now = Date.now();
        if (!url || (this._copernicusDiagAt && now - this._copernicusDiagAt < 15000)) return;
        this._copernicusDiagAt = now;
        let body = null;
        try {
            const resp = await fetch(url);
            if (resp.ok) return;                       // servie entre-temps : appels du serveur libérés
            try { body = await resp.json(); } catch (_) { body = null; }
        } catch (error) {
            body = { error: satT('server_unreachable', 'serveur injoignable ({detail})', { detail: error.message }) };
        }
        const reason = (body && body.error) || satT('tile_not_served', 'tuile non servie', {});
        if (body && body.quota_exceeded) {
            this._copernicusQuotaUntil = Date.now() + 1000 * (Number(body.retry_after) || 3600);
            if (typeof showQuotaExceededBanner === 'function') showQuotaExceededBanner(reason, body.retry_after);
        }
        this.showToast(`${layer.name} : ${reason}`, 'warning');
        if (typeof loadQuota === 'function') loadQuota();
    }

    // Compteur de tuiles du panneau relu au plus toutes les 5 s pendant le chargement d'une vue
    _refreshQuotaSoon() {
        if (this._quotaTimer || typeof loadQuota !== 'function') return;
        this._quotaTimer = setTimeout(() => { this._quotaTimer = null; loadQuota(); }, 5000);
    }

    // ========================================
    // CONTROLS
    // ========================================

    // Une couche de points (FIRMS, EUMETView) n'a pas de setOpacity, seulement setStyle : le curseur levait une erreur
    // sur elle. L'opacité choisie vaut aussi pour les points rechargés au déplacement.
    changeOpacity(value) {
        this._opacity = value / 100;
        const layer = this.activeLayerObject;
        if (layer) {
            if (typeof layer.setOpacity === 'function') layer.setOpacity(this._opacity);
            else if (typeof layer.setStyle === 'function') layer.setStyle(this._pointOpacity());
            document.getElementById('opacityValue').textContent = value;
        }
    }

    _pointOpacity() {
        const k = Number.isFinite(this._opacity) ? this._opacity : 1;
        return { opacity: 0.8 * k, fillOpacity: 0.78 * k };
    }

    changeActiveLayer(layerId) {
        if (layerId) {
            this.selectLayer(layerId);
        } else {
            this.clearLayer();
        }
    }

    clearLayer() {
        this._selectionSeq++;         // une réponse encore attendue n'affichera rien
        if (this.activeLayerObject) {
            this.map.removeLayer(this.activeLayerObject);
            this.activeLayerObject = null;
        }
        this._endFIRMS();
        this.currentLayer = null;
        this._updateLabels();
        this._showDateBar(false);
        this._showCompareBar(false);
        this._showVintageBar(null, null);
        this._showCdsePeriodBar(false);
        this._updateZoomBanner();

        // Le fond choisi reste sélectionné
        document.querySelectorAll('.layer-card').forEach(card => {
            if (!this._isBasemap(this.allLayersData[card.dataset.layerId])) card.classList.remove('selected');
        });
        document.getElementById('activeLayerSelect').value = '';
        document.getElementById('opacitySlider').value = 100;
        document.getElementById('opacityValue').textContent = '100';
        this._opacity = 1;

        this.showToast(satT('layer_removed', 'Couche retirée', {}), 'info');
    }

    updateLayerSelect() {
        const select = document.getElementById('activeLayerSelect');
        if (!select) return;
        select.textContent = '';
        const defaultOpt = document.createElement('option');
        defaultOpt.value = '';
        defaultOpt.textContent = satT('none', 'Aucune', {});
        select.appendChild(defaultOpt);

        this._orderedLayers().filter(([, layer]) => !this._isBasemap(layer)).forEach(([layerId, layer]) => {
            const option = document.createElement('option');
            option.value = layerId;
            option.textContent = SatellitePanel._text(layer, 'name');
            select.appendChild(option);
        });
    }

    searchLayers(query) {
        query = query.toLowerCase().trim();
        document.querySelectorAll('.layer-card').forEach(card => {
            const layerId = card.dataset.layerId;
            const layer = this.allLayersData[layerId];
            if (!layer) { card.style.display = 'none'; return; }

            // Le nom et la description affichés, et ceux du catalogue (une recherche en français trouve toujours)
            const texts = [SatellitePanel._text(layer, 'name'), SatellitePanel._text(layer, 'description'),
                layer.name || '', layer.description || '', layerId];
            const match = query === '' || texts.some(t => t.toLowerCase().includes(query));
            card.style.display = match ? 'block' : 'none';
        });
    }

    // ========================================
    // MODE AVANCE
    // ========================================

    async checkAdvancedStatus() {
        try {
            const response = await fetch(`${this.config.apiBaseUrl}/advanced/status`);
            if (!response.ok) return;
            const data = await response.json();
            this.advancedMode = data.success && data.enabled;
            // Nombre de couches servi par le serveur, ou rien : aucun nombre fabriqué
            this.copernicusLayersCount = Number.isInteger(data.copernicus_layers_count) ? data.copernicus_layers_count : null;
            this.updateAdvancedUI(this.advancedMode);
        } catch (error) {
            console.error('[SAT] Erreur verification mode avance:', error);
        }
    }

    updateAdvancedUI(enabled) {
        const indicator = document.getElementById('advancedIndicator');
        const statusText = document.getElementById('advancedStatusText');
        const button = document.getElementById('toggleAdvancedBtn');

        // Le bouton n'existe que pour les utilisateurs authentifiés.
        // Ne pas modifier le point de statut pour les non-membres (évite la contradiction
        // "Mode Avancé Actif" affiché en vert + "réservé aux membres" en dessous).
        if (!button) return;

        if (enabled) {
            if (indicator) indicator.classList.add('active');
            if (statusText) statusText.textContent = satT('cdse_active', 'Copernicus actif', {});
            button.innerHTML = safeHTML`<i class="fas fa-satellite-dish"></i> ${satT('cdse_layers_btn', 'Couches Copernicus', {})}`;
            button.onclick = () => this.toggleAdvancedMode();
        } else {
            if (indicator) indicator.classList.remove('active');
            if (statusText) statusText.textContent = satT('cdse_unavailable', 'Copernicus indisponible', {});
            button.innerHTML = safeHTML`<i class="fas fa-satellite-dish"></i> ${satT('cdse_layers_btn', 'Couches Copernicus', {})}`;
            button.onclick = () => this.showToast(satT('cdse_not_configured', 'Copernicus non configuré sur ce serveur', {}), 'warning');
        }
    }

    // Actif, le bouton dit où sont les couches ; il ne coupe plus le mode avancé, qui valait pour tous les visiteurs
    // (audit satellite du 07/12/2026, constat C2, PR S3 : la coupure est réservée au superadmin, par l'API).
    toggleAdvancedMode() {
        if (this.advancedMode) {
            const n = this.copernicusLayersCount;
            this.showToast(n ? satT('cdse_active_n', 'Copernicus actif : {n} couches Copernicus dans la liste des couches', { n })
                : satT('cdse_active', 'Copernicus actif', {}), 'info');
        } else {
            if (typeof openAdvancedModal === 'function') {
                openAdvancedModal();
            } else {
                document.getElementById('advancedModal').classList.remove('hidden');
            }
        }
    }

    async activateAdvancedMode() {
        const clientId = document.getElementById('clientIdInput').value.trim();
        const clientSecret = document.getElementById('clientSecretInput').value.trim();
        const errorDiv = document.getElementById('advancedError');

        if (!clientId || !clientSecret) {
            errorDiv.textContent = satT('adv_ids_required', 'Client ID et Client Secret requis', {});
            errorDiv.style.display = 'block';
            return;
        }
        errorDiv.style.display = 'none';

        try {
            const response = await fetch(`${this.config.apiBaseUrl}/advanced/enable`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ client_id: clientId, client_secret: clientSecret })
            });
            const data = await response.json();

            if (data.success) {
                if (typeof closeAdvancedModal === 'function') closeAdvancedModal();
                else document.getElementById('advancedModal').classList.add('hidden');

                this.advancedMode = true;
                this.updateAdvancedUI(true);
                await this.loadLayers();
                this.showToast(satT('adv_enabled', 'Mode avancé activé', {}), 'success');
            } else {
                errorDiv.textContent = data.error || satT('adv_failed', 'Échec de l\'activation', {});
                errorDiv.style.display = 'block';
            }
        } catch (error) {
            console.error('[SAT] Erreur activation mode avance:', error);
            errorDiv.textContent = satT('network_error', 'Erreur réseau', {});
            errorDiv.style.display = 'block';
        }
    }

    // ========================================
    // UTILITAIRES
    // ========================================

    showLoading(show) {
        document.querySelectorAll('.loading-spinner').forEach(loader => {
            loader.style.display = show ? 'block' : 'none';
        });
    }

    showProgress(show, message = satT('processing', 'Traitement en cours…', {}), percent = null) {
        let progressContainer = document.getElementById('progressContainer');
        if (!progressContainer) {
            progressContainer = document.createElement('div');
            progressContainer.id = 'progressContainer';
            progressContainer.setAttribute('role', 'dialog');
            progressContainer.setAttribute('aria-modal', 'true');
            progressContainer.setAttribute('aria-label', 'Progression');
            progressContainer.style.cssText = `
                position: fixed; top: 0; left: 0; width: 100%; height: 100%;
                background: rgba(0,0,0,0.7); display: none; justify-content: center;
                align-items: center; z-index: 9999; flex-direction: column;
            `;
            const progressCard = document.createElement('div');
            progressCard.style.cssText = `
                background: white; padding: 30px; border-radius: 10px;
                box-shadow: 0 5px 15px rgba(0,0,0,0.3); text-align: center;
                min-width: 300px; max-width: 500px;
            `;
            const spinner = document.createElement('div');
            spinner.className = 'loading-spinner';
            spinner.style.cssText = `
                border: 5px solid #f3f3f3; border-top: 5px solid #3498db;
                border-radius: 50%; width: 50px; height: 50px; animation: spin 1s linear infinite;
                margin: 0 auto 20px;
            `;
            const text = document.createElement('div');
            text.id = 'progressText';
            text.textContent = message;
            text.setAttribute('aria-live', 'polite');
            text.style.cssText = 'margin-bottom: 20px; font-size: 16px;';
            const barContainer = document.createElement('div');
            barContainer.style.cssText = `
                height: 6px; background: #eee; border-radius: 3px; overflow: hidden;
            `;
            const barFill = document.createElement('div');
            barFill.id = 'progressBarFill';
            barFill.setAttribute('role', 'progressbar');
            barFill.setAttribute('aria-valuemin', '0');
            barFill.setAttribute('aria-valuemax', '100');
            barFill.setAttribute('aria-valuenow', '0');
            barFill.setAttribute('aria-labelledby', 'progressText');
            barFill.style.cssText = `
                height: 100%; background: #3498db; width: 0%; transition: width 0.3s;
            `;
            barContainer.appendChild(barFill);
            progressCard.appendChild(spinner);
            progressCard.appendChild(text);
            progressCard.appendChild(barContainer);
            progressContainer.appendChild(progressCard);
            document.body.appendChild(progressContainer);

            // Ajouter l'animation spin si elle n'existe pas
            if (!document.querySelector('#spinStyle')) {
                const style = document.createElement('style');
                style.id = 'spinStyle';
                style.textContent = `
                    @keyframes spin { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }
                `;
                document.head.appendChild(style);
            }
        }

        if (show) {
            progressContainer.style.display = 'flex';
            const text = document.getElementById('progressText');
            if (text) text.textContent = message;
            const fill = document.getElementById('progressBarFill');
            if (fill) {
                if (percent !== null) {
                    fill.style.width = `${percent}%`;
                    fill.setAttribute('aria-valuenow', percent);
                } else {
                    // Animation simulée
                    fill.style.width = '0%';
                    fill.setAttribute('aria-valuenow', 0);
                    setTimeout(() => {
                        fill.style.width = '70%';
                        fill.setAttribute('aria-valuenow', 70);
                    }, 300);
                }
            }
        } else {
            progressContainer.style.display = 'none';
        }
    }

    showYoloLoading(show) {
        const status = document.getElementById('yoloStatus');
        const btn = document.getElementById('yoloDrawBtn');
        if (!status || !btn) return;

        if (show) {
            status.textContent = satT('analysis_running', 'Analyse en cours…', {});
            btn.style.background = '#666';
            btn.innerHTML = `<i class="fas fa-spinner fa-spin"></i> ${escapeHtml(satT('analysis_running_btn', 'Analyse en cours', {}))}`;
            btn.onclick = null;
        } else {
            // La restauration du bouton est déjà gérée dans _runYoloDetection
        }
    }

    showToast(message, type = 'info') {
        const container = document.getElementById('toastContainer');
        if (!container) return;

        const toast = document.createElement('div');
        toast.className = `custom-toast toast-${type}`;
        // Configuration ARIA pour accessibilité
        const ariaConfig = {
            'error': { role: 'alert', live: 'assertive' },
            'warning': { role: 'alert', live: 'assertive' },
            'success': { role: 'status', live: 'polite' },
            'info': { role: 'status', live: 'polite' }
        };
        const config = ariaConfig[type] || ariaConfig.info;
        toast.setAttribute('role', config.role);
        toast.setAttribute('aria-live', config.live);
        toast.setAttribute('aria-atomic', 'true');

        const iconName = { success: 'check-circle', error: 'exclamation-circle', info: 'info-circle', warning: 'exclamation-triangle' }[type] || 'info-circle';
        toast.innerHTML = safeHTML`
            <div style="display: flex; align-items: center; gap: 10px;">
                <i class="fas fa-${iconName}" aria-hidden="true"></i>
                <span>${message}</span>
            </div>
        `;
        container.appendChild(toast);

        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transition = 'opacity 0.3s';
            setTimeout(() => { if (toast.parentNode) toast.parentNode.removeChild(toast); }, 300);
        }, 3000);
    }

    // ========================================
    // YOLO - DETECTION SUR ZONE
    // ========================================

    startZoneDrawing() {
        if (this._drawMode) return;
        this._drawMode = true;
        this._drawStart = null;
        this._drawRect = null;
        this.map.getContainer().style.cursor = 'crosshair';
        this.map.dragging.disable();

        const status = document.getElementById('yoloStatus');
        if (status) status.textContent = satT('draw_first_corner', 'Cliquer le premier coin de la zone…', {});

        const btn = document.getElementById('yoloDrawBtn');
        if (btn) {
            btn.style.background = '#b71c1c';
            btn.innerHTML = `<i class="fas fa-times"></i> ${escapeHtml(satT('cancel', 'Annuler', {}))}`;
            btn.onclick = () => this._cancelZoneDrawing();
        }

        this._onMapMouseDown = (e) => {
            this._drawStart = e.latlng;
            if (status) status.textContent = satT('draw_drag', 'Faire glisser pour définir la zone…', {});
        };

        this._onMapMouseMove = (e) => {
            if (!this._drawStart) return;
            if (this._drawRect) this.map.removeLayer(this._drawRect);
            this._drawRect = L.rectangle([this._drawStart, e.latlng], {
                color: '#f57c00', weight: 2,
                fillColor: '#ff9800', fillOpacity: 0.2
            }).addTo(this.map);
        };

        this._onMapMouseUp = (e) => {
            if (!this._drawStart) return;
            const bounds = L.latLngBounds(this._drawStart, e.latlng);
            const latDiff = Math.abs(bounds.getNorth() - bounds.getSouth());
            const lngDiff = Math.abs(bounds.getEast() - bounds.getWest());
            if (latDiff < 0.001 || lngDiff < 0.001) {
                this._cancelZoneDrawing();
                return;
            }
            this._finishZoneDrawing(bounds);
        };

        this.map.on('mousedown', this._onMapMouseDown);
        this.map.on('mousemove', this._onMapMouseMove);
        this.map.on('mouseup', this._onMapMouseUp);
    }

    _cancelZoneDrawing() {
        this._drawMode = false;
        this.map.dragging.enable();
        this.map.getContainer().style.cursor = '';
        this.map.off('mousedown', this._onMapMouseDown);
        this.map.off('mousemove', this._onMapMouseMove);
        this.map.off('mouseup', this._onMapMouseUp);

        if (this._drawRect) { this.map.removeLayer(this._drawRect); this._drawRect = null; }
        this._drawStart = null;

        const btn = document.getElementById('yoloDrawBtn');
        if (btn) {
            btn.style.background = '#37474f';
            btn.innerHTML = `<i class="fas fa-draw-polygon"></i> ${escapeHtml(satT('analyse_zone', 'Analyser une zone', {}))}`;
            btn.onclick = () => satellitePanel.startZoneDrawing();
        }
        const status = document.getElementById('yoloStatus');
        if (status) status.textContent = '';
    }

    _finishZoneDrawing(bounds) {
        this._drawMode = false;
        this.map.dragging.enable();
        this.map.getContainer().style.cursor = '';
        this.map.off('mousedown', this._onMapMouseDown);
        this.map.off('mousemove', this._onMapMouseMove);
        this.map.off('mouseup', this._onMapMouseUp);
        this._drawStart = null;

        const status = document.getElementById('yoloStatus');
        if (status) status.textContent = satT('analysis_running', 'Analyse en cours…', {});

        this._runYoloDetection(bounds);
    }

    async _runYoloDetection(bounds) {
        const status = document.getElementById('yoloStatus');
        const btn = document.getElementById('yoloDrawBtn');
        const zoom = this.map.getZoom();
        const bboxStr = `${bounds.getWest()},${bounds.getSouth()},${bounds.getEast()},${bounds.getNorth()}`;

        this.showYoloLoading(true);
        this.showProgress(true, satT('yolo_running', 'Analyse YOLO en cours…', {}));

        try {
            const resp = await fetch(`${this.config.apiBaseUrl}/yolo/detect`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    layer_id: this.currentLayer,
                    bounds: bboxStr,
                    zoom
                })
            });
            const data = await resp.json();

            if (data.success) {
                this._displayDetections(data.detections, bounds, data.temporal_comparison);
                this._displayTemporalComparison(data.temporal_comparison);
                if (status) {
                    status.textContent = data.count > 0
                        ? satT('yolo_found', '{n} détection(s) trouvée(s)', { n: data.count })
                        : satT('yolo_none', 'Aucune détection dans cette zone', {});
                }
            } else {
                const errMsg = data.error || satT('unknown_error', 'Erreur inconnue', {});
                if (status) status.textContent = errMsg.includes('ultralytics')
                    ? satT('yolo_missing', 'Non disponible (module de détection absent du serveur)', {})
                    : satT('error_is', 'Erreur : {reason}', { reason: errMsg });
                if (this._drawRect) { this.map.removeLayer(this._drawRect); this._drawRect = null; }
            }
        } catch (e) {
            console.error('[SAT] Erreur YOLO:', e);
            if (status) status.textContent = satT('network_error', 'Erreur réseau', {});
            if (this._drawRect) { this.map.removeLayer(this._drawRect); this._drawRect = null; }
        } finally {
            this.showYoloLoading(false);
            this.showProgress(false);
        }

        // Restaurer le bouton
        if (btn) {
            btn.style.background = '#37474f';
            btn.innerHTML = `<i class="fas fa-draw-polygon"></i> ${escapeHtml(satT('analyse_zone', 'Analyser une zone', {}))}`;
            btn.onclick = () => satellitePanel.startZoneDrawing();
        }

        // Rafraîchir le quota après la détection
        this._refreshYoloQuota();
    }

    _refreshYoloQuota() {
        const el = document.getElementById('yoloQuota');
        if (!el) return;
        fetch(`${this.config.apiBaseUrl}/yolo/quota`)
            .then(r => r.json())
            .then(d => {
                if (d.success) {
                    el.textContent = satT('yolo_quota', 'Quota : {left}/{limit} analyses restantes aujourd\'hui', { left: d.remaining, limit: d.limit });
                    el.style.color = d.remaining < 5 ? '#ffb74d' : 'var(--dim)';
                }
            })
            .catch(() => {});
    }

    _displayDetections(detections, zoneBounds, comparison = null) {
        // Supprimer les detections precedentes
        if (this._drawDetectionLayer) {
            this.map.removeLayer(this._drawDetectionLayer);
            this._drawDetectionLayer = null;
        }
        if (this._drawRect) {
            this.map.removeLayer(this._drawRect);
            this._drawRect = null;
        }

        const colors = {
            'car': '#e53935', 'truck': '#8e24aa', 'bus': '#1e88e5',
            'airplane': '#00acc1', 'boat': '#43a047', 'person': '#fb8c00',
            'train': '#6d4c41', 'motorcycle': '#e91e63',
            'default': '#fdd835'
        };

        // Couleurs pour le suivi temporel
        const trackingColors = {
            'new': '#43a047',      // vert: nouvelle détection
            'disappeared': '#e53935', // rouge: disparue (ne s'applique pas aux détections actuelles)
            'matched': '#1e88e5',  // bleu: appariée avec précédent
            'default': '#fdd835'   // jaune: pas d'info
        };

        const group = L.layerGroup();

        // Zone analysee (contour pointille)
        L.rectangle(zoneBounds, {
            color: '#f57c00', weight: 2,
            fill: false, dashArray: '6,4'
        }).addTo(group);

        // Déterminer les indices des détections nouvelles (non appariées)
        let newDetectionIndices = [];
        if (comparison && comparison.object_tracking && comparison.object_tracking.unmatched2) {
            newDetectionIndices = comparison.object_tracking.unmatched2;
        }

        detections.forEach((det, index) => {
            if (det.error) return;
            let color = colors[det.class] || colors.default;
            let trackingStatus = 'default';
            if (newDetectionIndices.includes(index)) {
                trackingStatus = 'new';
                color = trackingColors.new;
            } else if (comparison && comparison.object_tracking && comparison.object_tracking.matches) {
                // Vérifier si cette détection est appariée
                const isMatched = comparison.object_tracking.matches.some(match => match.index2 === index);
                if (isMatched) {
                    trackingStatus = 'matched';
                    color = trackingColors.matched;
                }
            }
            const rect = L.rectangle(
                [[det.lat_min, det.lng_min], [det.lat_max, det.lng_max]],
                { color, weight: 2, fillColor: color, fillOpacity: 0.35 }
            );
            let popupContent = `<b>${escapeHtml(String(det.class))}</b><br>`
                + escapeHtml(satT('fp_conf', 'Confiance : {v}', { v: `${satDecimal((det.confidence * 100).toFixed(1))} %` }));
            if (trackingStatus === 'new') {
                popupContent += `<br><i>${escapeHtml(satT('yolo_new', 'Nouvelle détection', {}))}</i>`;
            } else if (trackingStatus === 'matched') {
                popupContent += `<br><i>${escapeHtml(satT('yolo_matched', 'Appariée à une détection précédente', {}))}</i>`;
            }
            rect.bindPopup(popupContent);
            group.addLayer(rect);
        });

        this._drawDetectionLayer = group.addTo(this.map);
    }

    _displayTemporalComparison(comparison) {
        /** Affiche les métriques de comparaison temporelle dans un panneau thème EMMA. */
        const panel = document.getElementById('temporalComparisonPanel');
        if (!comparison || !comparison.comparison_available) {
            if (panel) panel.style.display = 'none';
            return;
        }

        // Créer le panneau si absent
        if (!panel) {
            const newPanel = document.createElement('div');
            newPanel.id = 'temporalComparisonPanel';
            newPanel.style.cssText = [
                'position:absolute', 'bottom:80px', 'right:12px',
                'width:260px', 'max-height:380px', 'overflow-y:auto',
                'background:rgba(8,16,14,.92)', 'backdrop-filter:blur(12px)',
                'border:1px solid rgba(100,240,200,.22)', 'border-radius:8px',
                'padding:12px', 'box-shadow:0 8px 32px rgba(0,0,0,.5)',
                'z-index:1100', 'font-family:var(--mono,monospace)', 'font-size:10px',
                'color:rgba(220,240,235,.85)', 'position:absolute',
            ].join(';');
            const mapEl = document.getElementById('satellite-map') || document.body;
            mapEl.appendChild(newPanel);
        }

        const displayPanel = document.getElementById('temporalComparisonPanel');
        displayPanel.style.display = 'block';

        const _esc = s => { const d = document.createElement('div'); d.textContent = String(s ?? ''); return d.innerHTML; };
        const _sign = n => n > 0 ? `+${n}` : `${n}`;

        // Bouton fermer (dans le html pour ne pas être écrasé par innerHTML)
        let html = `<button onclick="this.closest('#temporalComparisonPanel').style.display='none'"
            style="position:absolute;top:6px;right:8px;background:none;border:none;color:rgba(255,255,255,.35);cursor:pointer;font-size:11px">✕</button>`;
        html += `<div style="font-size:9px;letter-spacing:.1em;color:rgba(100,240,200,.7);margin-bottom:6px;padding-right:16px">COMPARAISON TEMPORELLE</div>`;
        if (comparison.summary) {
            html += `<div style="margin-bottom:6px;line-height:1.4">${_esc(comparison.summary)}</div>`;
        }
        if (comparison.changes && comparison.changes.length) {
            html += `<ul style="margin:0 0 6px 0;padding-left:14px">`;
            comparison.changes.forEach(c => { html += `<li style="margin-bottom:2px">${_esc(c)}</li>`; });
            html += `</ul>`;
        }

        // Métriques par classe
        if (comparison.metrics) {
            html += `<div style="font-size:9px;color:rgba(100,240,200,.6);margin:6px 0 3px">MÉTRIQUES</div>`;
            const cm = comparison.metrics.class_metrics || {};
            for (const [cls, m] of Object.entries(cm)) {
                const cc = m.count_change || 0;
                const col = cc > 0 ? '#ff8a50' : cc < 0 ? '#64f0c8' : 'rgba(255,255,255,.4)';
                html += `<div style="display:flex;justify-content:space-between;margin-bottom:2px">
                    <span>${_esc(cls)}</span>
                    <span style="color:${col}">${_sign(cc)} obj</span>
                </div>`;
            }
            const tc = comparison.metrics.total_count_change || 0;
            html += `<div style="border-top:1px solid rgba(255,255,255,.1);margin-top:4px;padding-top:4px;display:flex;justify-content:space-between">
                <span>Total</span><span style="color:${tc > 0 ? '#ff8a50' : tc < 0 ? '#64f0c8' : 'inherit'}">${_sign(tc)}</span>
            </div>`;
        }

        // Suivi d'objets
        if (comparison.object_tracking) {
            const ot = comparison.object_tracking;
            const matched = (ot.matches || []).length;
            const appeared = (ot.unmatched2 || []).length;
            const disappeared = (ot.unmatched1 || []).length;
            html += `<div style="font-size:9px;color:rgba(100,240,200,.6);margin:6px 0 3px">SUIVI</div>`;
            html += `<div style="display:flex;gap:8px;font-size:9px">
                <span title="Objets appariés">≡ ${matched}</span>
                <span style="color:#ff8a50" title="Apparus">▲ ${appeared}</span>
                <span style="color:#64f0c8" title="Disparus">▼ ${disappeared}</span>
            </div>`;
        }

        // Analyse spatiale
        if (comparison.spatial_analysis && comparison.spatial_analysis.changes) {
            const sc = comparison.spatial_analysis.changes;
            html += `<div style="font-size:9px;color:rgba(100,240,200,.6);margin:6px 0 3px">SPATIAL</div>`;
            html += `<div>Dispersion: ${_sign((sc.spread_change || 0).toFixed(0))} m</div>`;
            html += `<div>Clusters: ${_sign(sc.cluster_count_change || 0)}</div>`;
        }

        // Score sévérité
        if (comparison.severity_score !== undefined) {
            const score = comparison.severity_score;
            const pct   = (score * 100).toFixed(1);
            let sCol = '#64f0c8', sLabel = 'FAIBLE';
            if (score > 0.7) { sCol = '#ff5f63'; sLabel = 'ÉLEVÉE'; }
            else if (score > 0.3) { sCol = '#ff8a50'; sLabel = 'MODÉRÉE'; }
            html += `<div style="margin-top:8px;padding:5px 7px;border-radius:4px;background:rgba(0,0,0,.3);border-left:2px solid ${sCol};display:flex;justify-content:space-between;align-items:center">
                <span style="font-size:9px;color:rgba(255,255,255,.5)">SÉVÉRITÉ</span>
                <span style="color:${sCol};font-size:11px;font-weight:600">${pct}% ${sLabel}</span>
            </div>`;
        }

        displayPanel.innerHTML = html;

        // Afficher un toast avec le score de sévérité
        if (comparison.severity_score !== undefined) {
            const score = comparison.severity_score;
            if (score > 0.5) {
                this.showToast(satT('yolo_changes', 'Changements importants détectés ({pct} %)', { pct: (score * 100).toFixed(0) }), 'warning');
            }
        }
    }

    destroy() {
        if (this.map) { this.map.remove(); this.map = null; }
        this.activeLayerObject = null;
        this._clearCompareLayers();
    }
}

window.SatellitePanel = SatellitePanel;
