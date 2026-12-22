/**
 * Globe3DManager — EMMA Intelligence Platform
 * Visualisation 3D des données OSINT sur globe interactif Globe.gl.
 * Fonctionne en mode mini (EMMA Dashboard) et plein écran (page /map).
 *
 * Usage :
 *   const gm = new Globe3DManager();
 *   gm.init('globeViz');
 *   gm.loadVisible();          // charge les couches visibles (les autres se chargent à leur activation)
 *   gm.toggleLayer('sdr', true); // charge la couche si elle n'a pas encore de données
 *   gm.setDays(14);            // fenêtre temporelle des couches qui en ont une (même réglage que la 2D)
 *   gm.resize();               // appeler sur window.resize
 *   gm.destroy();              // nettoyage complet
 *
 * Singleton global : window.globe3d = new Globe3DManager()
 *
 * Couches (16) :
 *   air, conflicts, earthquakes, lightning, sdr, entities,
 *   narratives, weather, maritime, localConflicts, marketAnomalies,
 *   submarineCables, rssGeo, cableLandings, activeFires, osomeFlows
 *
 * Notes format API :
 *   - earthquakes / lightning → {success, geojson:{features}}   → raw.geojson.features
 *   - air / maritime / conflicts / sdr / entities / narratives   → {features:[...]}   → raw.features
 *   - localConflicts / marketAnomalies                           → {geojson:{features}} ou {features}
 *   - activeFires (grille FIRMS 0,5°)                             → {success, data:{features}, metadata} → raw.data.features
 *   - osomeFlows                                                  → {flows:{platform_flows|cross_flows:[...]}}
 */

'use strict';

class Globe3DManager {
    constructor() {
        this._globe       = null;
        this._container   = null;
        this._popupEl     = null;
        this._rotateTimer = null;
        this._ready       = false;

        // ── Définition des 8 couches ────────────────────────────────────────
        this._layerDefs = {
            air: {
                visible: false, type: 'html',
                // Altitude globale proportionnelle à l'altitude réelle (m → 0.008–0.08)
                altFn:     d => Math.max(0.008, Math.min(0.08, parseFloat(d.meta.altitude) / 150000 || 0.03)),
                // Cap de vol : "X.XX°" → float (0 = Nord, 90 = Est)
                headingFn: d => parseFloat((d.meta.true_track || '0').toString().replace('°', '')) || 0,
                // Couleur par nationalité
                colorFn:   d => this._airColor(d.meta.origin_country || ''),
                api: '/api/geopol/air-traffic/geojson',          // même échantillon mondial que la 2D
                label: '✈ Trafic Aérien'
            },
            conflicts: {
                visible: false, type: 'rings',
                color: 'rgba(255,95,99,0.88)', size: 2.5,
                api: '/api/signals/conflicts/geojson?days={days}&limit=300',
                label: '⚔ Conflits'
            },
            earthquakes: {
                visible: false, type: 'rings',
                // Couleur ∝ magnitude
                colorFn: d => {
                    const mag = d.meta?.magnitude || 1;
                    if (mag >= 6) return 'rgba(255,60,60,0.92)';
                    if (mag >= 5) return 'rgba(255,140,0,0.88)';
                    if (mag >= 4) return 'rgba(255,210,0,0.82)';
                    return 'rgba(255,235,120,0.72)';
                },
                // Rayon de propagation ∝ magnitude (en degrés globe)
                maxRadiusFn: d => Math.max(0.4, Math.min(3.5, (d.meta?.magnitude || 1) * 0.5)),
                // Vitesse de propagation ∝ magnitude
                speedFn: d => Math.max(1.2, (d.meta?.magnitude || 1) * 0.9),
                api: '/api/earthquakes/geojson',
                label: '⌀ Séismes'
            },
            lightning: {
                visible: false, type: 'points',
                colorFn: d => {
                    const age   = d.meta?.age_minutes || 180;
                    const alpha = Math.max(0.08, (1 - age / 220)).toFixed(2);
                    if (age < 5) return `rgba(255,230,100,${alpha})`;
                    return `rgba(190,215,255,${alpha})`;
                },
                sizeFn: d => {
                    const age = d.meta?.age_minutes || 180;
                    if (age < 5)  return 0.25;
                    if (age < 30) return 0.15;
                    return 0.07;
                },
                alt: d => {
                    const age = d.meta?.age_minutes || 180;
                    return age < 5 ? 0.005 : 0.001;
                },
                // Audit /map A7 : 36 603 frappes / 14 Mo → 6 000 (densité éclaircie côté serveur, couverture ≈ 80 % des cellules de 0,1°)
                // et ~1 Mo ; un maillage par point : au-delà de quelques milliers le globe saccade. Filet de sécurité côté navigateur.
                maxItems: 9000,
                rankFn: m => -(m.age_minutes != null ? m.age_minutes : 180),     // les plus récentes d'abord
                api: '/api/lightning/geojson?max_age_minutes=180&max_features=6000&compact=1',
                label: '⚡ Foudre'
            },
            sdr: {
                visible: false, type: 'points',
                color: 'rgba(68,204,255,0.65)', size: 0.32,
                api: '/api/sdr-network/geojson',
                label: '📡 SDR'
            },
            entities: {
                visible: false, type: 'labels',
                color: 'rgba(179,136,255,0.92)', size: 0.55,
                api: '/api/geopol/geopolitical-entities',
                label: '◈ Entités géopolitiques'
            },
            narratives: {
                visible: false, type: 'points',
                color: 'rgba(255,184,76,0.82)', size: 0.35,
                api: '/api/geo-narrative/geojson?days={days}&min_countries=2',
                label: '◎ Narratifs'
            },
            weather: {
                visible: false, type: 'html',
                kind: 'weather',
                alt: 0.005,
                api: '/api/weather/stations',
                label: '☁ Météo'
            },
            maritime: {
                visible: false, type: 'html',
                kind: 'ship',
                altFn:     () => 0.002,
                headingFn: d => d.meta?.heading || 0,
                colorFn:   d => d.meta?.color   || 'rgba(100,200,255,0.88)',
                api: '/api/geopol/maritime-traffic/geojson',
                label: '⛵ Maritime'
            },
            localConflicts: {
                // Réponse encapsulée : {geojson: {features: [...]}}
                visible: false, type: 'points',
                sizeFn:  d => Math.max(0.12, Math.min(0.50, (d.meta?.tension_score || 20) / 200)),
                colorFn: d => d.meta?.color || 'rgba(255,140,60,0.82)',
                alt: 0.008,
                api: '/api/signals/local-conflicts/geojson?days={days}&min_articles=1',
                label: '🔥 Conflits locaux'
            },
            marketAnomalies: {
                // Réponse plate : {features: [...]}
                visible: false, type: 'points',
                sizeFn:  d => Math.max(0.14, Math.min(0.55, Math.abs(d.meta?.z_score || 0) / 9)),
                colorFn: d => d.meta?.color || 'rgba(255,220,50,0.82)',
                alt: 0.006,
                api: '/api/signals/market-anomalies/geojson',
                label: '📊 Anomalies marché'
            },
            submarineCables: {
                // MultiLineString → paths globe.gl
                visible: false, type: 'paths',
                color: 'rgba(64,180,255,0.55)',
                api: '/api/geopol/submarine-cables/geojson',
                label: '🌐 Câbles sous-marins'
            },
            rssGeo: {
                visible: false, type: 'points',
                color: 'rgba(34,211,238,0.72)', size: 0.22,
                alt: 0.004,
                api: '/api/signals/rss-geo/geojson?days={days}&limit=200',
                label: '📰 Couverture RSS'
            },
            cableLandings: {
                visible: false, type: 'points',
                color: 'rgba(64,180,255,0.82)', size: 0.18,
                alt: 0.003,
                api: '/api/geopol/submarine-cables/landing-points/geojson',
                label: '📍 Points d\'atterrissage'
            },
            activeFires: {
                visible: false, type: 'points',
                // Cellules de 0,5° agrégées côté serveur (tâche Celery → Redis, audit A4) : la couleur et la taille suivent
                // la puissance radiative TOTALE de la cellule (MW), mêmes classes que la 2D (static/js/firms_style.js)
                colorFn: d => { const S = Globe3DManager._firms(); return S ? S.classify(d.meta?.frp_total).rgba : 'rgba(255,140,0,0.85)'; },
                sizeFn: d => { const S = Globe3DManager._firms(); return S ? S.size3d(d.meta?.frp_total) : 0.14; },
                labelFn: () => Globe3DManager._tr('map.g3d_fires', 'Feux actifs'),
                // Filet de sécurité seulement : le serveur plafonne déjà (6 000 cellules, les plus puissantes d'abord)
                rankFn: m => m.frp_total || 0,
                maxItems: 6000,
                alt: 0.003,
                api: '/satellite/api/firms/grid',
                label: '🔥 Feux actifs'
            },
            osomeFlows: {
                visible: false, type: 'arcs',
                api: '/api/osome/cross-platform?days={days}',
                label: '🕸 Flux OSoME'
            },
        };

        // Données normalisées {lat, lng, alt, label, color, size, meta}
        this._data = {};
        // Fenêtre temporelle (jours) des couches dont l'URL porte « {days} » : même réglage que la 2D
        this._days = 7;
        // Requêtes en vol par couche (une seule requête même si toggleLayer et refreshLayer se croisent)
        this._inflight = {};
        // Par couche : { total, shown } quand un plafond a réduit l'affichage
        this._meta = {};
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // INIT
    // ═══════════════════════════════════════════════════════════════════════════

    /**
     * Initialise Globe.gl dans le conteneur DOM.
     * @param {string} containerId — id de l'élément hôte
     * @returns {boolean} true si succès
     */
    init(containerId) {
        if (typeof Globe === 'undefined') {
            console.warn('[Globe3D] Globe.gl non chargé — CDN manquant ?');
            return false;
        }
        this._container = document.getElementById(containerId);
        if (!this._container) {
            console.warn('[Globe3D] Conteneur introuvable:', containerId);
            return false;
        }

        this._globe = Globe({ animateIn: true })
            // ── Fond & atmosphère
            .globeImageUrl('//unpkg.com/three-globe/example/img/earth-night.jpg')
            .bumpImageUrl('//unpkg.com/three-globe/example/img/earth-topology.png')
            .backgroundColor('rgba(0,0,0,0)')
            .atmosphereColor('#64f0c8')
            .atmosphereAltitude(0.18)
            .showGraticules(true)
            // ── Points
            .pointsData([])
            .pointLat(d => d.lat)
            .pointLng(d => d.lng)
            .pointAltitude(d => d.alt || 0.01)
            .pointRadius(d => d.size || 0.25)
            .pointColor(d => d.color)
            .onPointClick((d, ev) => this._onPointClick(d, ev))
            .onPointHover((d, ev) => d ? this._onHover(d, ev) : this.hidePopup())
            // ── Rings (conflits + séismes pulsants)
            .ringsData([])
            .ringLat(d => d.lat)
            .ringLng(d => d.lng)
            .ringColor(d => () => d.color)
            .ringMaxRadius(d => d.maxRadius || 2.5)
            .ringPropagationSpeed(d => d.speed || 3)
            .ringRepeatPeriod(Globe3DManager._reducedMotion() ? 0 : 800)   // 0 = une seule onde (« réduire les animations »)
            // ── HTML Elements (avions + navires orientés par cap)
            .htmlElementsData([])
            .htmlLat(d => d.lat)
            .htmlLng(d => d.lng)
            .htmlAltitude(d => d.alt || 0.03)
            .htmlElement(d => {
                if (d.kind === 'ship') return this._makeShipEl(d);
                if (d.kind === 'weather') return this._makeWeatherEl(d);
                return this._makePlaneEl(d);
            })
            // ── Labels (entités géopolitiques)
            .labelsData([])
            .labelLat(d => d.lat)
            .labelLng(d => d.lng)
            .labelText(d => d.label)
            .labelColor(d => d.color)
            .labelSize(d => d.size || 0.6)
            .labelResolution(3)
            .labelDotRadius(0.2)
            .onLabelClick((d, ev) => this._onPointClick(d, ev))
            // ── Paths (câbles sous-marins — MultiLineString)
            .pathsData([])
            .pathPoints(d => d.points)
            .pathPointLat(p => p[1])
            .pathPointLng(p => p[0])
            .pathColor(d => d.color)
            .pathStroke(2.0)
            // ── Arcs (flux cross-plateforme OSoME)
            .arcsData([])
            .arcStartLat(d => d.startLat)
            .arcStartLng(d => d.startLng)
            .arcEndLat(d => d.endLat)
            .arcEndLng(d => d.endLng)
            .arcColor(d => d.color)
            .arcLabel(d => Globe3DManager._escape(d.label))
            .arcAltitude(d => d.altitude)
            .arcAltitudeAutoScale(0.4)
            .arcStroke(d => d.stroke || 0.6)
            .arcDashLength(0.4)
            .arcDashGap(0.2)
            .arcDashAnimateTime(Globe3DManager._reducedMotion() ? 0 : 2000)
            (this._container);

        this._addStars();
        this._addPopupEl();
        this._bindAutoRotate();
        this.startAutoRotate();
        this._ready = true;
        console.log('[Globe3D] Initialisé ✓');
        return true;
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // STARS
    // ═══════════════════════════════════════════════════════════════════════════

    _addStars() {
        if (typeof THREE === 'undefined') return;
        try {
            const scene = this._globe.scene();
            const geo   = new THREE.BufferGeometry();
            const pos   = new Float32Array(2000 * 3);
            for (let i = 0; i < 6000; i++) pos[i] = (Math.random() - 0.5) * 2000;
            geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
            const mat = new THREE.PointsMaterial({ color: 0xffffff, size: 0.7, sizeAttenuation: true });
            scene.add(new THREE.Points(geo, mat));
        } catch (e) {
            console.warn('[Globe3D] Stars skipped:', e.message);
        }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // POPUP
    // ═══════════════════════════════════════════════════════════════════════════

    _addPopupEl() {
        const el = document.createElement('div');
        el.style.cssText = [
            'position:absolute', 'z-index:200',
            'background:rgba(2,4,8,0.94)',
            'border:1px solid #64f0c8',
            'border-radius:4px',
            'padding:7px 11px',
            'pointer-events:none',
            'font:11px/1.55 "IBM Plex Mono",monospace',
            'color:#e0e0e0',
            'max-width:240px',
            'display:none',
            'white-space:pre-wrap',
            'line-height:1.5',
        ].join(';');
        if (getComputedStyle(this._container).position === 'static') {
            this._container.style.position = 'relative';
        }
        this._container.appendChild(el);
        this._popupEl = el;
    }

    showPopup(x, y, head, text) {
        if (!this._popupEl) return;
        const safeHead = String(head || '').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        const safeText = String(text || '').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        this._popupEl.innerHTML =
            `<span style="color:#64f0c8;font-weight:bold">${safeHead}</span>` +
            (safeText ? `\n${safeText}` : '');
        this._popupEl.style.display = 'block';
        const maxX = (this._container.clientWidth  || 600) - 250;
        const maxY = (this._container.clientHeight || 400) - 80;
        this._popupEl.style.left = Math.min(Math.max(x + 12, 5), maxX) + 'px';
        this._popupEl.style.top  = Math.min(Math.max(y - 40, 5), maxY) + 'px';
    }

    hidePopup() {
        if (this._popupEl) this._popupEl.style.display = 'none';
    }

    _onHover(d, ev) {
        if (!ev) return;
        const rect = this._container.getBoundingClientRect();
        this.showPopup(
            ev.clientX - rect.left,
            ev.clientY - rect.top,
            d.label || '',
            d.meta?.text || d.meta?.place || d.meta?.callsign || d.meta?.name || ''
        );
    }

    _onPointClick(d, ev) {
        this.stopAutoRotate();
        this._scheduleResumeRotate();
        if (!ev) return;
        const rect = this._container.getBoundingClientRect();
        const m = d.meta || {};
        const title = d.label || m.location || Globe3DManager._tr('map.g3d_event', 'Événement');
        const typeTag = d.layerLabel ? `[${d.layerLabel}] ` : '';
        // Construire le détail depuis les champs disponibles selon le type d'événement
        const detailParts = [
            m.event_type,
            m.severity,
            m.text,
            m.place,
            m.callsign,
            m.tension_score != null ? Globe3DManager._tr('map.g3d_tension', 'tension : {n}', { n: m.tension_score }) : null,
            m.article_count ? Globe3DManager._tr('map.pop_articles_count', '{n} articles', { n: m.article_count }) : null,
            m.fatalities ? Globe3DManager._tr('map.g3d_fatalities', '{n} victimes', { n: m.fatalities }) : null,
            m.magnitude ? `M${m.magnitude}` : null,
            m.frp_total != null ? `${Globe3DManager._tr('map.fires_popup_count', '{n} détections', { n: m.count || 0 })} · ${Globe3DManager._tr('map.fires_popup_power', 'Puissance totale : {t} MW (max {m} MW)', { t: m.frp_total, m: m.frp_max })}` : null,
            m.frp != null ? `${m.frp} MW` : null,
            m.acq_date ? `${m.acq_date}${Globe3DManager._hhmm(m.acq_time)}` : null,
            m.name && m.name !== title ? m.name : null
        ].filter(Boolean);
        const detail = detailParts.join(' · ').slice(0, 150) || '—';
        this.showPopup(
            ev.clientX - rect.left,
            ev.clientY - rect.top,
            typeTag + title,
            detail
        );
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // AUTO-ROTATE
    // ═══════════════════════════════════════════════════════════════════════════

    startAutoRotate(speed = 0.3) {
        const ctrl = this._globe?.controls?.();
        // Préférence « réduire les animations » : le globe ne tourne jamais tout seul (audit /map, A9)
        if (ctrl) { ctrl.autoRotate = !Globe3DManager._reducedMotion(); ctrl.autoRotateSpeed = speed; }
    }

    stopAutoRotate() {
        clearTimeout(this._rotateTimer);
        const ctrl = this._globe?.controls?.();
        if (ctrl) ctrl.autoRotate = false;
    }

    _scheduleResumeRotate(delay = 10000) {
        clearTimeout(this._rotateTimer);
        this._rotateTimer = setTimeout(() => this.startAutoRotate(), delay);
    }

    _bindAutoRotate() {
        this._container.addEventListener('mousedown',  () => { this.stopAutoRotate(); this.hidePopup(); });
        this._container.addEventListener('mouseup',    () => this._scheduleResumeRotate());
        this._container.addEventListener('touchstart', () => { this.stopAutoRotate(); this.hidePopup(); }, { passive: true });
        this._container.addEventListener('touchend',   () => this._scheduleResumeRotate(), { passive: true });
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // GESTION DES COUCHES
    // ═══════════════════════════════════════════════════════════════════════════

    /**
     * Injecte des données GeoJSON brutes dans une couche.
     * @param {string} layerName
     * @param {object} geojsonData — FeatureCollection ou format custom
     */
    setData(layerName, geojsonData) {
        const def = this._layerDefs[layerName];
        if (!def) return;
        this._data[layerName] = this._parseLayer(layerName, geojsonData);
        this._rebuild();
    }

    /**
     * Montre / cache une couche. Une couche rendue visible sans données les charge (chargement différé :
     * FIRMS pèse 7,7 Mo et la foudre compte ~33 000 points, inutile de les télécharger si personne ne les coche).
     */
    toggleLayer(layerName, visible) {
        const def = this._layerDefs[layerName];
        if (!def) return;
        def.visible = visible;
        this._rebuild();
        if (visible && !this._data[layerName]) this.refreshLayer(layerName);
    }

    /** Fenêtre temporelle (jours) partagée avec la 2D ; recharge les couches visibles qui en dépendent. */
    setDays(days) {
        days = Math.max(1, Math.min(90, parseInt(days, 10) || 7));
        if (days === this._days) return Promise.resolve();
        this._days = days;
        const jobs = [];
        for (const [name, def] of Object.entries(this._layerDefs)) {
            if (!String(def.api).includes('{days}')) continue;
            if (def.visible) jobs.push(this.refreshLayer(name));
            else delete this._data[name];                  // rechargée à la prochaine activation
        }
        return Promise.all(jobs);
    }

    getLayers() {
        return Object.entries(this._layerDefs).map(([k, d]) => ({
            key: k, label: this._layerName(k), visible: d.visible, count: (this._data[k] || []).length,
            meta: this._meta[k] || null
        }));
    }

    _url(def) {
        return String(def.api).replace('{days}', this._days);
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // AVION EN PAPIER (HTML element Globe.gl)
    // ═══════════════════════════════════════════════════════════════════════════

    /**
     * Crée un <div> SVG paper plane orienté selon le cap de vol.
     * Le SVG pointe vers le Nord (0°) par défaut — la rotation CSS applique le cap.
     */
    _makePlaneEl(d) {
        const el = document.createElement('div');
        el.style.cssText = `
            pointer-events: auto;
            cursor: pointer;
            transform: rotate(${d.heading || 0}deg);
            transform-origin: center;
            line-height: 0;
            user-select: none;
        `;
        // SVG origami plane pointant vers le haut (Nord = 0°)
        // Ailes arrière + corps triangulaire = silhouette reconnaissable
        el.innerHTML = `
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 22" width="13" height="16">
                <!-- Corps principal (triangle pointant vers le haut) -->
                <polygon points="9,0 2,18 9,14 16,18"
                         fill="${d.color}" stroke="rgba(255,255,255,0.35)" stroke-width="0.6"
                         opacity="0.92"/>
                <!-- Pli central (ligne de fuselage) -->
                <line x1="9" y1="14" x2="9" y2="18"
                      stroke="rgba(255,255,255,0.3)" stroke-width="0.8"/>
                <!-- Ailes repliées -->
                <polygon points="9,14 2,18 9,22"
                         fill="${d.color}" opacity="0.45"/>
                <polygon points="9,14 16,18 9,22"
                         fill="${d.color}" opacity="0.45"/>
            </svg>`;
        el.title = `${d.meta?.callsign || '?'} (${d.meta?.origin_country || '?'}) — ${d.meta?.altitude || '?'}`;
        el.addEventListener('click', ev => this._onPointClick(d, ev));
        return el;
    }

    /**
     * Crée un <div> SVG navire orienté selon le cap.
     * Silhouette de proue pointant vers le Nord (0°) par défaut.
     */
    _makeShipEl(d) {
        const el = document.createElement('div');
        el.style.cssText = `
            pointer-events: auto;
            cursor: pointer;
            transform: rotate(${d.heading || 0}deg);
            transform-origin: center;
            line-height: 0;
            user-select: none;
        `;
        el.innerHTML = `
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 14 18" width="10" height="13">
                <!-- Coque principale, proue pointant vers le haut -->
                <polygon points="7,0 13,14 7,11 1,14"
                         fill="${d.color}" stroke="rgba(255,255,255,0.45)" stroke-width="0.6"/>
                <!-- Poupe -->
                <rect x="3" y="13" width="8" height="3" rx="1.5"
                      fill="${d.color}" opacity="0.7"/>
            </svg>`;
        const cat  = d.meta?.category || d.meta?.vessel_type || '?';
        const sog  = d.meta?.sog != null ? `${(+d.meta.sog).toFixed(1)} kn` : '';
        const pass = d.meta?.passage ? ` — ${d.meta.passage}` : '';
        el.title = `${d.meta?.name || d.label || '?'} (${cat}) ${sog}${pass}`;
        el.addEventListener('click', ev => this._onPointClick(d, ev));
        return el;
    }

    /** Couleur de l'avion selon le pays d'origine (6 palettes EMMA). */
    _airColor(country) {
        const c = (country || '').toLowerCase();
        if (/united states|canada/.test(c))                          return 'rgba(64,196,255,0.92)';   // bleu US/CA
        if (/france|germany|spain|italy|netherlands|belgium|switzerland|united kingdom|austria|sweden|norway|denmark|finland|poland/.test(c))
                                                                      return 'rgba(100,240,200,0.90)';   // teal EMMA Europe
        if (/russia|china|north korea|iran|belarus/.test(c))         return 'rgba(255,95,99,0.88)';    // rouge alertes
        if (/turkey|egypt|israel|saudi|emirates|qatar|kuwait|bahrain|jordan/.test(c))
                                                                      return 'rgba(255,213,79,0.90)';   // jaune Moyen-Orient
        if (/india|pakistan|bangladesh|sri lanka/.test(c))           return 'rgba(255,171,64,0.88)';   // orange Asie du Sud
        return 'rgba(200,225,255,0.82)';                                                               // blanc-bleu défaut
    }

    /**
     * Crée un élément HTML pour une station météo sur le globe.
     * Cercle coloré par température + label texte.
     */
    _makeWeatherEl(d) {
        const el = document.createElement('div');
        const temp = d.meta?.metrics?.temperature;
        const wind = d.meta?.metrics?.wind;
        const name = Globe3DManager._escape(d.meta?.name || d.label || '?');

        const tempVal = temp ? temp.value : null;
        const tempColor = temp ? temp.color : '#81D4FA';
        const windVal = wind ? `${wind.value}` : '';
        const displayTemp = tempVal != null ? `${tempVal}°` : '';

        el.style.cssText = `
            pointer-events: auto; cursor: pointer;
            display: flex; align-items: center; gap: 3px;
            font-family: system-ui, sans-serif;
            user-select: none; white-space: nowrap;
        `;
        el.innerHTML = `
            <div style="width:8px;height:8px;border-radius:50%;background:${tempColor};
                        box-shadow:0 0 4px ${tempColor};flex-shrink:0"></div>
            <span style="font-size:8px;color:${tempColor};font-weight:700;
                         text-shadow:0 0 3px #000,0 0 6px #000">${displayTemp}</span>
            <span style="font-size:7px;color:rgba(200,230,224,0.7);
                         text-shadow:0 0 2px #000">${name}</span>`;

        const details = [];
        if (tempVal != null) details.push(`${tempVal}°C`);
        if (windVal) details.push(`${windVal} km/h`);
        el.title = `${d.meta?.name || d.label || '?'}: ${details.join(', ')}`;     // attribut : pas de HTML
        el.addEventListener('click', ev => this._onPointClick(d, ev));
        return el;
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // PARSER GeoJSON
    // ═══════════════════════════════════════════════════════════════════════════

    /**
     * Calcule le centroïde approximatif d'un anneau GeoJSON (moyenne des sommets).
     * @param {Array} ring — tableau de [lng,lat]
     * @returns {[number,number]} [lng_centroid, lat_centroid]
     */
    _ringCentroid(ring) {
        if (!ring || !ring.length) return [0, 0];
        const sum = ring.reduce((a, p) => [a[0] + p[0], a[1] + p[1]], [0, 0]);
        return [sum[0] / ring.length, sum[1] / ring.length];
    }

    _parseGeoJSON(name, raw, def) {
        if (!raw) return [];
        const items = [];

        // Identifier la liste source — supporte les formats encapsulés {success, geojson:{features}}
        // et les formats spéciaux ({patterns} pour narratives, {stations} pour météo, etc.)
        const features =
            (Array.isArray(raw?.geojson?.features) ? raw.geojson.features : null) || // séismes, foudre
            (Array.isArray(raw.features)  ? raw.features  : null) ||
            (Array.isArray(raw.entities)  ? raw.entities  : null) ||
            (Array.isArray(raw.stations)  ? raw.stations  : null) ||
            (Array.isArray(raw?.data?.features) ? raw.data.features : null) || // FIRMS : data = FeatureCollection
            (Array.isArray(raw.data)      ? raw.data      : null) ||
            (Array.isArray(raw)           ? raw            : []);

        const layerLabel = this._layerName(name);          // une fois par couche, pas par point (jusqu'à 9 000)
        features.forEach(f => {
            let lat, lng, meta = {}, label = '';

            if (f?.geometry?.coordinates) {
                const gtype = f.geometry.type || 'Point';
                if (gtype === 'Point') {
                    // GeoJSON standard : [longitude, latitude]
                    [lng, lat] = f.geometry.coordinates;
                } else if (gtype === 'Polygon') {
                    // Outer ring = coordinates[0]
                    [lng, lat] = this._ringCentroid(f.geometry.coordinates[0]);
                } else if (gtype === 'MultiPolygon') {
                    // Premier polygone, outer ring = coordinates[0][0]
                    [lng, lat] = this._ringCentroid(
                        f.geometry.coordinates[0]?.[0] || []
                    );
                } else {
                    // LineString, GeometryCollection, etc. — non supportés
                    return;
                }
                meta  = f.properties || {};
                label = meta.name || meta.callsign || meta.label ||
                        meta.title || meta.country || meta.location || '';
                if (def.labelFn) label = def.labelFn({ meta });
            } else if (f?.lat !== undefined && (f?.lng !== undefined || f?.lon !== undefined)) {
                lat = f.lat; lng = f.lng ?? f.lon;
                meta = f; label = f.name || f.label || f.location || '';
            } else if (f?.latitude !== undefined && f?.longitude !== undefined) {
                lat = f.latitude; lng = f.longitude;
                meta = f; label = f.name || f.station_name || f.location || '';
            } else {
                return;
            }

            lat = parseFloat(lat); lng = parseFloat(lng);
            if (isNaN(lat) || isNaN(lng)) return;
            if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return;
            if (def.filterFn && !def.filterFn(meta)) return;

            const size      = def.sizeFn      ? def.sizeFn({ meta })      : (def.size      || 0.25);
            const color     = def.colorFn     ? def.colorFn({ meta })     : (def.color     || 'rgba(255,255,255,0.8)');
            const maxRadius = def.maxRadiusFn ? def.maxRadiusFn({ meta }) : (def.maxRadius || 2.5);
            const speed     = def.speedFn     ? def.speedFn({ meta })     : (def.speed     || 3);
            const alt       = def.altFn       ? def.altFn({ meta })       : (def.alt       || 0.01);
            const heading   = def.headingFn   ? def.headingFn({ meta })   : 0;
            const kind = def.kind || 'default';
            items.push({ lat, lng, alt, label, color, size, maxRadius, speed, heading, kind, meta, layerLabel });
        });
        // Plafond d'affichage : on garde les éléments les mieux classés (ex. feux les plus puissants)
        if (def.maxItems && items.length > def.maxItems) {
            const rank = def.rankFn || (() => 0);
            items.sort((a, b) => rank(b.meta) - rank(a.meta));
            items.length = def.maxItems;
        }
        // « shown sur total » : total = tout ce que l'API a envoyé (avant filtre de confiance et plafond)
        const md = raw && raw.metadata;
        if (raw && typeof raw.total === 'number' && raw.total > features.length) {
            // Le serveur a éclairci la densité (foudre) : « shown sur total », total = tout ce que la source avait
            this._meta[name] = { total: raw.total, shown: items.length };
        } else if (md && (md.status === 'warming' || md.status === 'error') && !features.length) {
            // Grille pas encore calculée, ou tâche du serveur en échec : l'état est dit tel quel (jamais « aucune donnée »)
            this._meta[name] = { kind: 'state', status: md.status, reason: md.reason || null };
        } else if (md && md.detections_total != null) {
            // Grille agrégée (FIRMS) : « N cellules · M détections » (les détections de confiance faible écartées sont comptées à part)
            this._meta[name] = { kind: 'grid', cells: items.length, total: md.detections_total, shown: items.length,
                                 droppedLow: md.low_confidence_dropped || 0, acqLatest: md.acq_latest || null };
        } else if (items.length < features.length) this._meta[name] = { total: features.length, shown: items.length };
        else delete this._meta[name];
        return items;
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // PARSER GeoJSON → PATHS (MultiLineString / LineString)
    // ═══════════════════════════════════════════════════════════════════════════

    /**
     * Parse un GeoJSON contenant des features LineString/MultiLineString
     * en tableau {points, color, label, meta} pour globe.gl pathsData.
     */
    _parsePaths(name, raw, def) {
        const features =
            (Array.isArray(raw?.geojson?.features) ? raw.geojson.features : null) ||
            (Array.isArray(raw?.features)           ? raw.features          : null) || [];

        const items = [];
        // Convertit une couleur hex (#rrggbb) en rgba avec opacité pour la visibilité 3D
        const _boostHex = (c, a) => {
            if (!c || !c.startsWith('#') || c.length < 7) return c;
            const r = parseInt(c.slice(1,3),16), g = parseInt(c.slice(3,5),16), b = parseInt(c.slice(5,7),16);
            return `rgba(${r},${g},${b},${a})`;
        };
        features.forEach(f => {
            if (!f?.geometry?.coordinates) return;
            const props = f.properties || {};
            const rawColor = props.color || def.color || 'rgba(64,180,255,0.85)';
            const color = _boostHex(rawColor, 0.85) || rawColor;
            const label = props.name  || props.label || '';
            const meta  = props;
            const gtype = f.geometry.type;

            const layerLabel = def.label || '';
            if (gtype === 'LineString') {
                items.push({ points: f.geometry.coordinates, color, label, meta, layerLabel });
            } else if (gtype === 'MultiLineString') {
                f.geometry.coordinates.forEach(line => {
                    items.push({ points: line, color, label, meta, layerLabel });
                });
            }
        });
        return items;
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // PARSER OSoME → ARCS (flux cross-plateforme)
    // ═══════════════════════════════════════════════════════════════════════════

    /**
     * Flux inter-plateformes : l'API renvoie `flows.platform_flows` (chemin normal, analyseur) ou
     * `flows.cross_flows` (repli base de données). Le globe ne lisait que la seconde : aucun arc (audit /map, C11).
     */
    static _flowsOf(raw) {
        const f = raw?.flows || {};
        return Array.isArray(f.platform_flows) ? f.platform_flows
             : Array.isArray(f.cross_flows)    ? f.cross_flows : [];
    }

    /** Texte traduit (static/js/map_i18n.js, 5 langues) ; sans lui — hors navigateur, tests Node — le français d'origine. */
    static _tr(key, fallback, vars) {
        const T = Globe3DManager.i18n || (typeof window !== 'undefined' ? window.MapI18n : null);
        if (T && T.tr) return T.tr(key, fallback, vars);
        return String(fallback).replace(/\{(\w+)\}/g, (m, n) => (vars && vars[n] != null ? vars[n] : m));
    }

    /** Nom d'une couche dans la langue de la page (clé map.g3d_layer_<couche>). */
    _layerName(key) {
        const def = this._layerDefs[key];
        return Globe3DManager._tr('map.g3d_layer_' + key, def ? (def.label || key) : key);
    }

    /** L'utilisateur demande-t-il moins de mouvement ? (`Globe3DManager.reduced` force la valeur : tests Node.) */
    static _reducedMotion() {
        if (typeof Globe3DManager.reduced === 'boolean') return Globe3DManager.reduced;
        try {
            return typeof window !== 'undefined' && !!window.matchMedia
                && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        } catch (e) { return false; }
    }

    /** Classes de puissance des feux (static/js/firms_style.js), partagées avec la 2D et la légende. */
    static _firms() {
        return Globe3DManager.firms || (typeof window !== 'undefined' ? window.FirmsStyle : null) || null;
    }

    /** Table des blocs de plateformes (static/js/osome_platform_blocs.js), partagée avec la 2D. */
    static _blocs() {
        return Globe3DManager.blocs || (typeof window !== 'undefined' ? window.OSOME_PLATFORM_BLOCS : null) || null;
    }

    /** Angle au centre (degrés) entre deux points {lat,lng}. */
    static _centralAngle(a, b) {
        const r = Math.PI / 180;
        const c = Math.sin(a.lat * r) * Math.sin(b.lat * r)
                + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.cos((b.lng - a.lng) * r);
        return Math.acos(Math.max(-1, Math.min(1, c))) / r;
    }

    /** Heure d'acquisition FIRMS (HHMM sans zéro initial : « 33 » = 00:33) → ' 00:33 UTC'. */
    static _hhmm(t) {
        const d = String(t == null ? '' : t).replace(/\D/g, '');
        if (!d) return '';
        const p = d.padStart(4, '0').slice(-4);
        return ` ${p.slice(0, 2)}:${p.slice(2)} UTC`;
    }

    static _escape(text) {
        return String(text == null ? '' : text)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    /**
     * Un arc par flux (origine → destination), posé entre les blocs symboliques des deux plateformes.
     * Couleur = plateforme d'origine (vive) vers la destination (estompée) ; épaisseur ∝ nombre de liens ;
     * altitude ∝ distance, et le sens retour d'une paire passe plus haut (les deux sens restent lisibles).
     */
    _parseArcs(name, raw) {
        const flows = Globe3DManager._flowsOf(raw).filter(f => f && f.from && f.to && f.from !== f.to);
        const B = Globe3DManager._blocs();
        if (!flows.length || !B) return [];

        const maxCount = Math.max(1, ...flows.map(f => f.count || 1));
        const exists = new Set(flows.map(f => B.norm(f.from) + '>' + B.norm(f.to)));

        return flows.map(f => {
            const src = B.resolve(f.from), dst = B.resolve(f.to);
            const count = f.count || 1;
            const reverse = exists.has(B.norm(f.to) + '>' + B.norm(f.from)) && B.norm(f.from) > B.norm(f.to);
            const dist = Globe3DManager._centralAngle(src, dst);
            return {
                startLat: src.lat, startLng: src.lng,
                endLat:   dst.lat, endLng:   dst.lng,
                color:    [B.rgba(src.color, 0.85), B.rgba(src.color, 0.25)],
                stroke:   0.3 + (count / maxCount) * 2.0,
                altitude: 0.06 + (dist / 180) * 0.45 + (reverse ? 0.07 : 0),
                label:    `${src.label} → ${dst.label} : ${count} lien${count > 1 ? 's' : ''} (${src.bloc} → ${dst.bloc})`,
                layerLabel: this._layerDefs[name]?.label || '',
                meta:     f,
            };
        });
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // REBUILD (agrège toutes les couches visibles → Globe.gl)
    // ═══════════════════════════════════════════════════════════════════════════

    _rebuild() {
        if (!this._globe || !this._ready) return;
        const points = [];
        const rings  = [];
        const labels = [];
        const htmls  = [];
        const paths  = [];
        const arcs   = [];

        for (const [name, def] of Object.entries(this._layerDefs)) {
            if (!def.visible) continue;
            const items = this._data[name] || [];
            switch (def.type) {
                case 'rings':  items.forEach(it => rings.push(it));  break;
                case 'labels': items.forEach(it => labels.push(it)); break;
                case 'html':   items.forEach(it => htmls.push(it));  break;
                case 'paths':  items.forEach(it => paths.push(it));  break;
                case 'arcs':   items.forEach(it => arcs.push(it));   break;
                default:       items.forEach(it => points.push(it)); break;
            }
        }

        this._globe
            .pointsData(points)
            .ringsData(rings)
            .labelsData(labels)
            .htmlElementsData(htmls)
            .pathsData(paths)
            .arcsData(arcs);
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // CHARGEMENT DES COUCHES
    // ═══════════════════════════════════════════════════════════════════════════

    _parseLayer(name, raw) {
        const def = this._layerDefs[name];
        if (def.type === 'paths') return this._parsePaths(name, raw, def);
        if (def.type === 'arcs')  return this._parseArcs(name, raw);
        return this._parseGeoJSON(name, raw, def);
    }

    /** Une seule requête par couche à la fois : toggleLayer et refreshLayer peuvent se croiser. */
    _fetchLayer(layerName) {
        const def = this._layerDefs[layerName];
        if (!def) return Promise.resolve(false);
        if (this._inflight[layerName]) return this._inflight[layerName];
        const job = (async () => {
            try {
                const r = await fetch(this._url(def), { headers: { Accept: 'application/json' } });
                if (!r.ok) { console.warn(`[Globe3D] ${layerName}: HTTP ${r.status} (api=${def.api})`); return false; }
                const raw = await r.json();
                this._data[layerName] = this._parseLayer(layerName, raw);
                const n = this._data[layerName].length;
                if (n === 0) {
                    // Aider le débogage : affiche les clés de la réponse brute si vide
                    console.warn(`[Globe3D] ${layerName}: 0 items (api=${def.api}, raw keys=${raw ? Object.keys(raw).join(',') : 'null'})`);
                } else {
                    const m = this._meta[layerName];
                    console.log(`[Globe3D] ${layerName}: ${n} items ✓` + (m ? ` (sur ${m.total})` : ''));
                }
                this._rebuild();
                return true;
            } catch (e) {
                console.warn('[Globe3D] ' + layerName + ': requête échouée —', e.message);
                return false;
            } finally {
                delete this._inflight[layerName];
            }
        })();
        this._inflight[layerName] = job;
        return job;
    }

    /** Charge TOUTES les couches (conservé pour compatibilité ; préférer loadVisible). */
    async loadAll() {
        if (!this._ready) return {};
        await Promise.all(Object.keys(this._layerDefs).map(n => this._fetchLayer(n)));
        const stats = this.getStats();
        console.log('[Globe3D] loadAll ✓', stats);
        return stats;
    }

    /** Charge les couches visibles ; les autres se chargent à leur activation (toggleLayer). */
    async loadVisible() {
        if (!this._ready) return {};
        const names = Object.entries(this._layerDefs).filter(([, d]) => d.visible).map(([n]) => n);
        await Promise.all(names.map(n => this._fetchLayer(n)));
        return this.getStats();
    }

    /** Rafraîchit une seule couche depuis son API. */
    async refreshLayer(layerName) {
        await this._fetchLayer(layerName);
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // RESIZE / STATS / DESTROY
    // ═══════════════════════════════════════════════════════════════════════════

    resize() {
        if (!this._globe || !this._container) return;
        this._globe
            .width(this._container.clientWidth)
            .height(this._container.clientHeight);
    }

    getStats() {
        const s = {};
        for (const name of Object.keys(this._layerDefs)) {
            s[name] = (this._data[name] || []).length;
        }
        return s;
    }

    destroy() {
        this.stopAutoRotate();
        if (this._popupEl) this._popupEl.remove();
        if (this._globe) {
            try { this._globe.renderer().dispose(); } catch (_) {}
            if (this._container) this._container.innerHTML = '';
        }
        this._globe = null;
        this._ready = false;
    }
}

// ── Singleton global ──────────────────────────────────────────────────────────
if (typeof window !== 'undefined') {
    window.Globe3DManager = Globe3DManager;
    window.globe3d = new Globe3DManager();
}
// Tests Node (static/js/tests/globe3d.test.js) : analyseurs purs, sans Globe.gl ni DOM
if (typeof module === 'object' && module.exports) module.exports = Globe3DManager;
