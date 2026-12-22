/**
 * System Architecture Graph — 3D Sphere with module nodes
 * Three.js minimal, manual orbit, HTML popups
 * Container: #system-graph
 */
(function () {
  'use strict';

  var DEG = Math.PI / 180;
  var SPHERE_R = 5;

  // ── Spherical → Cartesian ────────────────────────────────────────
  function sph(thetaDeg, phiDeg) {
    var t = thetaDeg * DEG, p = phiDeg * DEG;
    return new THREE.Vector3(
      SPHERE_R * Math.sin(p) * Math.cos(t),
      SPHERE_R * Math.cos(p),
      SPHERE_R * Math.sin(p) * Math.sin(t)
    );
  }

  // ── Module data ──────────────────────────────────────────────────
  var MODULES = [
    {
      id: 'engine', label: 'Intelligence Engine', isCenter: true,
      color: '#64f0c8', url: '/omega/network',
      desc: [
        'The core algorithmic engine powering the entire platform.',
        'Processes, correlates, and synthesizes data streams from every module using deterministic pattern detection — not AI generation.',
        'Detects cross-domain resonances, causal chains, and anomalous convergences across geopolitics, markets, social media, and strategic supply chains.',
        'Operates continuously via distributed workers, building the OMEGA causal web that connects all intelligence layers.',
        'Every module feeds it data; it returns enriched correlations and pattern alerts to every module.',
        'The central sphere represents a future evolution: a fine-tuned model trained on the full accumulated intelligence corpus.',
        'Currently 20-dimensional feature vector with cosine concordance matching against validated historical patterns.',
        'This is the beating heart of the system — deterministic, transparent, auditable.'
      ]
    },
    {
      id: 'llm', label: 'LLM Processing', color: '#ff6b35', url: null,
      theta: 90, phi: 22,
      desc: [
        'Language model integration layer for report generation and analysis enrichment.',
        'Key principle: LLMs are logical exploiters of data, not creators. They interpret and synthesize — they do not produce intelligence.',
        'Generates structured reports across 5 domains (Economic, Eco-Strategic, Geo-Security, Social, Thematic) in multiple languages.',
        'Enriches the Archiviste temporal queries with contextual understanding.',
        'Produces DS_Agent daily intelligence briefs by synthesizing cross-domain signals.',
        'Supports multiple providers (Gemini, OpenRouter) with automatic fallback and quota management.',
        'Every LLM output is grounded in real data from the platform — never hallucinated analysis.',
        'Connected to: EMMA (briefs), Investo (reports), Archiviste (enrichment), Politico-Meter (interpretation).'
      ]
    },
    // ── Economic cluster ──
    {
      id: 'investo', label: 'Investo-Meter', color: '#2fd968', url: '/investo-meter',
      theta: 25, phi: 52,
      desc: [
        'Investment risk assessment combining geopolitical signals with real-time market data.',
        'Composite country risk scoring: sanctions exposure, conflict proximity, corruption index, energy security, supply chain vulnerability.',
        'Tracks sector rotation signals, Fear & Greed dynamics, and 15+ macro indicators across 160 countries.',
        'Risk appetite gauge calibrated on bond-equity divergence, carry trade pressure, and cascade index.',
        'Integrates FRED, IMF, BIS macro data with proprietary Facteur Z signal detection.',
        'Provides actionable perspectives for portfolio positioning — from individual assets to global allocation.',
        'Customizable dashboard with 14 toggleable panels and multi-language support.',
        'Real-time sparklines and trend detection for major indices and commodities.',
        'Receives enriched intelligence from the core engine; returns market signal data.'
      ]
    },
    {
      id: 'economic', label: 'Economic Terminal', color: '#2fd968', url: '/economic',
      theta: 65, phi: 48,
      desc: [
        'Financial terminal aggregating data from FRED, IMF, BIS, yFinance, AKShare, and COMTRADE.',
        'Bond market monitoring: yields (US10Y, US2Y, OAT, Bund, DE10Y), carry trade pressure index, bond-equity divergence.',
        'Sector rotation tracking: technology vs. defensives, semiconductor index (SOX), breadth analysis.',
        'Technical analysis engine: support/resistance detection, trendlines, Fibonacci levels, candlestick patterns.',
        'Currency and commodity dashboards with historical charts and correlation matrices.',
        'All data served from pre-computed cache — Celery workers refresh in background, zero blocking API calls.',
        'Regime detector identifies market phases: expansion, contraction, transition, crisis.',
        'Bidirectional data exchange with Investo-Meter and Flux Stratégiques.'
      ]
    },
    {
      id: 'flux', label: 'Strategic Flows', color: '#2fd968', url: '/flux-strategiques',
      theta: 45, phi: 72,
      desc: [
        'Strategic supply chain monitoring for 21 critical materials: lithium, cobalt, rare earths, copper, nickel, tungsten, and more.',
        'HHI concentration index tracking — identifies dangerous supplier monopolies and single-point-of-failure dependencies.',
        'COMTRADE trade flow analysis: import/export volumes, partner diversification, chokepoint exposure.',
        'Price volatility monitoring via yFinance and AKShare with anomaly detection.',
        'GDELT media risk scoring: real-time geopolitical event impact on supply chain stability.',
        'Sankey visualization of global trade flows by material and region.',
        'Geopolitical risk scoring combining 6 dimensions: supply concentration, demand elasticity, substitutability, geopolitical exposure, price volatility, and strategic importance.',
        'Alerts system for critical threshold breaches (HHI spikes, price anomalies, new sanctions).',
        'Feeds intelligence engine with material-level risk data; receives cross-domain correlation signals.'
      ]
    },
    // ── Analysis cluster ──
    {
      id: 'emma', label: 'EMMA Dashboard', color: '#4aa3ff', url: '/dashboard',
      theta: 150, phi: 42,
      desc: [
        'Central analytics dashboard — the primary operational view of the platform.',
        'Real-time intelligence briefs from DS_Agent: daily structured analysis of global risk landscape.',
        'Thematic analysis across 14 domains with automated trend detection and confidence scoring.',
        'Mini-globe visualization showing active conflict zones, seismic activity, and geopolitical hotspots.',
        'Corroboration matrix: cross-references multiple sources to validate emerging signals.',
        'Oracle prospective module: forward-looking event probability based on historical pattern matching.',
        'Facteur Z dissonance detector: identifies divergence between media narrative and quantitative signals.',
        'Report tabs with auto-generated economic, strategic, and security assessments.',
        'Candlestick charts for major indices with support/resistance and trendline overlays.',
        'The command center where all intelligence streams converge for human analysis.'
      ]
    },
    {
      id: 'archiviste', label: 'Archiviste v4', color: '#4aa3ff', url: '/archiviste-v4',
      theta: 180, phi: 68,
      desc: [
        'Historical intelligence search engine spanning 7 temporal data sources.',
        'Temporal queries: retrieve past intelligence by date range, theme, or pattern type.',
        'Cross-references RSS archives, social media history, GDELT events, economic snapshots, and validated causal chains.',
        'RAG (Retrieval-Augmented Generation) pipeline with FAISS vector indexing for semantic search across 600k+ documents.',
        'Bridges to Investo-Meter (macro context), IA Reports (historical enrichment), and Oracle (pattern precedents).',
        'Supports natural language queries: "What happened last time SOX broke support?" returns correlated historical events.',
        'Incremental reindexing every 30 minutes; full corpus rebuild weekly.',
        'Critical for pattern engine validation: provides historical precedents for newly detected causal chains.',
        'Bidirectional link with Intelligence Engine: feeds temporal intelligence, receives new pattern templates.'
      ]
    },
    {
      id: 'osome', label: 'OSoME Propagation', color: '#4aa3ff', url: '/osome',
      theta: 140, phi: 73,
      desc: [
        'Cross-platform viral propagation tracking inspired by Indiana University\'s OSoME research.',
        'Multi-hop cascade detection: tracks how narratives spread from initial source through successive platforms.',
        'D3.js force-directed graph visualization of diffusion networks.',
        'Theme-aware analysis: connects viral content to RSS-detected thematic trends.',
        'Influence scoring based on reach velocity, platform diversity, and sentiment polarity.',
        'Detects coordinated amplification patterns and narrative convergence across 8 social platforms.',
        'Integrates with Facteur Z to identify media/social dissonance signals.',
        'Feeds intelligence engine with propagation velocity data; receives cross-domain alerts for emerging narratives.',
        'Critical for early warning: viral propagation often precedes market moves by 24-72 hours.'
      ]
    },
    // ── Surveillance cluster ──
    {
      id: 'carto', label: 'Cartography', color: '#ff9f1c', url: '/map',
      theta: 235, phi: 48,
      desc: [
        'Interactive geopolitical map with 13+ data layers rendered on Leaflet 2D and Globe.gl 3D views.',
        'Conflict layer: ACLED + GDELT real-time events (armed conflicts, protests, political violence).',
        'Air traffic: military, NATO, and unidentified aircraft tracked via OpenSky network.',
        'Maritime traffic: AIS data for 12 strategic passages (Suez, Hormuz, Malacca, Panama, etc.).',
        'Submarine cables: 710 TeleGeography cables with ownership and landing point data.',
        'Weather overlays: animated wind fields (Leaflet-Velocity), rain radar, temperature heatmaps.',
        'Earthquake monitoring: USGS real-time seismic events, magnitude 5+ highlighted.',
        'Lightning detection via Blitzortung network with animated ring propagation.',
        'Nuclear radiation: Safecast monitoring stations with threshold alerts.',
        'Receives processed data from Satellite, SDR, Security, and Economic modules.'
      ]
    },
    {
      id: 'satellite', label: 'Satellite Imagery', color: '#ff9f1c', url: '/satellite',
      theta: 260, phi: 58,
      desc: [
        'Earth observation platform accessing Copernicus Sentinel-2 and NASA GIBS imagery.',
        'True-color and false-color composites for any location on Earth.',
        'YOLO-based object detection for satellite imagery analysis (VHR-10 model).',
        'Temporal comparison: side-by-side before/after views for change detection.',
        'Port occupancy monitoring: vessel density analysis at strategic ports.',
        'Spectral band selection for specialized analysis (vegetation health, urban expansion, water bodies).',
        'Quota-managed API access with Redis caching (50 requests/day).',
        'Imagery data feeds Cartography module for overlay visualization.',
        'Future roadmap: automated anomaly detection using temporal baselines.'
      ]
    },
    {
      id: 'sdr', label: 'SDR Network', color: '#ff9f1c', url: '/sdr/global',
      theta: 288, phi: 45,
      desc: [
        'Global Software-Defined Radio monitoring network using KiwiSDR receivers worldwide.',
        'Passive calibration against known time stations: WWV, CHU, RWM, BPM, YVTO.',
        'TDOA (Time Difference of Arrival) geolocation for unidentified transmissions using GPS power multilateration.',
        'MUF (Maximum Usable Frequency) tracking: passive ionospheric propagation analysis.',
        'Spectral anomaly detection with FFT analysis and quarantine system for persistent anomalies.',
        'Integration with SWPC (Space Weather Prediction Center) and TechTIDE ionospheric data.',
        'GIRO ionosonde network correlation for ionospheric condition verification.',
        'Feeds intelligence engine with spectral intelligence; anomalies trigger cross-domain correlation checks.',
        'Geolocation results displayed on Cartography module.',
        'The only open-source SIGINT-adjacent capability of its kind.'
      ]
    },
    // ── Social / Governance cluster ──
    {
      id: 'security', label: 'Security & Governance', color: '#8b6dff', url: '/security-governance',
      theta: 315, phi: 52,
      desc: [
        'Sanctions tracking across OFAC (US), EU, UN Security Council, and French national lists.',
        'CVE vulnerability monitoring via NVD with CVSS severity scoring.',
        'APT (Advanced Persistent Threat) group tracking: 8 major threat actors with campaign analysis.',
        'IOC (Indicators of Compromise) aggregation from OTX and ThreatFox feeds.',
        'Transparency International CPI (Corruption Perceptions Index) and World Bank governance indicators.',
        'Conflict analysis using ACLED event data and HDX humanitarian datasets.',
        'OCHA crisis monitoring for humanitarian emergencies.',
        'All data pre-cached via Celery workers — zero external API calls during page load.',
        'Feeds Cartography with conflict overlays; feeds Intelligence Engine with threat data.',
        'Critical input for Investo-Meter country risk scoring.'
      ]
    },
    {
      id: 'politico', label: 'Politico-Meter', color: '#8b6dff', url: '/politico-meter/',
      theta: 345, phi: 62,
      desc: [
        'Political sentiment gauge tracking 97 personalities across 5 countries (FR, US, RU, CN, EU).',
        'Net Opinion Index (NOI): composite sentiment derived from RSS coverage weighted by source credibility.',
        'SVG needle gauges showing real-time approval direction for each tracked personality.',
        'Media push detection: identifies when coverage volume diverges from organic interest.',
        'Configurable scope: national vs. international media coverage comparison.',
        'Anti-spam filtering with logarithmic dampening for media saturation events.',
        'RSS-based analysis (no social media bias) for institutional media perspective.',
        'Feeds intelligence engine with political sentiment signals; correlates with market moves.',
        'Scope selector allows switching between domestic and international media perception.'
      ]
    },
    {
      id: 'social', label: 'Social Watch', color: '#8b6dff', url: '/social',
      theta: 330, phi: 78,
      desc: [
        'Multi-platform social media aggregation across 8 sources: Reddit, Bluesky, Telegram, VK, YouTube, Nitter, Gab, and more.',
        'XLM-RoBERTa multilingual sentiment analysis for 5 languages (FR, EN, ES, RU, ZH).',
        'Tor SOCKS5 proxy integration for accessing restricted platforms.',
        'Trend detection with temporal windowing and volume spike alerts.',
        'Cross-platform narrative tracking: identifies when the same story propagates across platforms.',
        'Geopolitical focus: 4 thematic poles — Western/NATO, Russian/CIS, Chinese/Asian, Middle East/Africa.',
        'Feeds OSoME with raw social data for propagation analysis.',
        'Feeds Politico-Meter with sentiment source data.',
        'Bidirectional with Intelligence Engine: provides social signals, receives correlation alerts.'
      ]
    }
  ];

  // ── Link definitions ─────────────────────────────────────────────
  var LINKS = [
    // Engine ↔ modules (bidirectional) — cyan
    { from: 'engine', to: 'emma',      bidi: true, cat: 'core', desc: 'Core analytics loop: EMMA displays engine output; user analysis feeds back.' },
    { from: 'engine', to: 'investo',   bidi: true, cat: 'core', desc: 'Risk signals exchange: engine provides cross-domain patterns; Investo returns market data.' },
    { from: 'engine', to: 'archiviste',bidi: true, cat: 'core', desc: 'Temporal intelligence loop: Archiviste provides historical precedents; engine validates new patterns.' },
    { from: 'engine', to: 'flux',      bidi: true, cat: 'core', desc: 'Supply chain intelligence: engine correlates material risks; Flux returns HHI and trade data.' },
    { from: 'engine', to: 'osome',     bidi: false, cat: 'core', desc: 'Propagation velocity signals fed into cross-domain resonance detection.' },
    { from: 'engine', to: 'politico',  bidi: false, cat: 'core', desc: 'Political sentiment integrated into geopolitical risk assessment.' },
    { from: 'engine', to: 'sdr',       bidi: false, cat: 'core', desc: 'Spectral anomalies trigger cross-domain correlation checks.' },
    { from: 'engine', to: 'security',  bidi: false, cat: 'core', desc: 'Threat data (sanctions, CVE, conflicts) feeds risk matrix computation.' },

    // Economic cluster internal — green
    { from: 'economic', to: 'investo', bidi: true, cat: 'economic', desc: 'Market data sharing: bonds, indices, macro indicators, technical analysis.' },
    { from: 'economic', to: 'flux',    bidi: true, cat: 'economic', desc: 'Commodity prices and macro context ↔ supply chain risk scoring.' },

    // Surveillance → Cartography — amber
    { from: 'security', to: 'carto',   bidi: false, cat: 'surveillance', desc: 'Conflict events, sanctions zones, and threat data displayed as map overlays.' },
    { from: 'satellite', to: 'carto',  bidi: false, cat: 'surveillance', desc: 'Satellite imagery layers and port occupancy data for map visualization.' },
    { from: 'sdr', to: 'carto',        bidi: false, cat: 'surveillance', desc: 'TDOA geolocation results plotted on map; spectral anomaly markers.' },
    { from: 'flux', to: 'carto',       bidi: false, cat: 'surveillance', desc: 'Supply chain routes and chokepoint risk overlays on maritime passages.' },

    // LLM connections — orange-red
    { from: 'llm', to: 'emma',        bidi: false, cat: 'llm', desc: 'Generates intelligence briefs, DS_Agent reports, and thematic analyses.' },
    { from: 'llm', to: 'investo',     bidi: false, cat: 'llm', desc: 'Produces structured investment reports with macro context and risk narratives.' },
    { from: 'llm', to: 'archiviste',  bidi: false, cat: 'llm', desc: 'Enriches temporal queries with contextual understanding and pattern interpretation.' },
    { from: 'llm', to: 'politico',    bidi: false, cat: 'llm', desc: 'Interprets sentiment trends and generates political analysis narratives.' },

    // Social ecosystem — purple
    { from: 'social', to: 'osome',    bidi: false, cat: 'social', desc: 'Raw social media posts feed cross-platform propagation analysis.' },
    { from: 'social', to: 'politico', bidi: false, cat: 'social', desc: 'Social sentiment data supplements RSS-based political coverage analysis.' },
  ];

  // ── State ────────────────────────────────────────────────────────
  var scene, camera, renderer, graphGroup;
  var nodeMeshes = {};
  var linkLines = [];
  var isDragging = false, prevMouse = { x: 0, y: 0 };
  var autoRotate = true, autoSpeed = 0.0015;
  var raycaster, mouse;
  var popup, popupVisible = false;
  var labels = [];

  // ── Init ─────────────────────────────────────────────────────────
  function init() {
    var container = document.getElementById('system-graph');
    if (!container) return;

    var w = container.clientWidth;
    var h = 560;
    container.style.height = h + 'px';
    container.style.position = 'relative';

    // Scene
    scene = new THREE.Scene();
    camera = new THREE.PerspectiveCamera(48, w / h, 0.1, 100);
    camera.position.set(0, 3, 14);
    camera.lookAt(0, 0, 0);

    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(w, h);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.domElement.style.display = 'block';
    container.appendChild(renderer.domElement);

    graphGroup = new THREE.Group();
    scene.add(graphGroup);

    // Lighting
    scene.add(new THREE.AmbientLight(0x556677, 0.9));
    var dl = new THREE.DirectionalLight(0x88bbff, 0.5);
    dl.position.set(5, 8, 5);
    scene.add(dl);
    var dl2 = new THREE.DirectionalLight(0x64f0c8, 0.2);
    dl2.position.set(-5, -3, -5);
    scene.add(dl2);

    _buildCenter();
    _buildNodes();
    _buildLinks();
    _buildLabels(container);
    _createPopup(container);
    _setupControls(container);
    _animate(container);

    window.addEventListener('resize', function () {
      var nw = container.clientWidth;
      camera.aspect = nw / h;
      camera.updateProjectionMatrix();
      renderer.setSize(nw, h);
    });
  }

  // ── Glass sphere at center ───────────────────────────────────────
  function _buildCenter() {
    // Inner glow sphere
    var innerGeo = new THREE.SphereGeometry(1.2, 32, 32);
    var innerMat = new THREE.MeshPhongMaterial({
      color: 0x1a3a4a,
      transparent: true,
      opacity: 0.25,
      shininess: 120,
      specular: 0x64f0c8,
    });
    graphGroup.add(new THREE.Mesh(innerGeo, innerMat));

    // Glass shell
    var shellGeo = new THREE.SphereGeometry(1.55, 32, 32);
    var shellMat = new THREE.MeshPhongMaterial({
      color: 0x88ccee,
      transparent: true,
      opacity: 0.08,
      shininess: 200,
      specular: 0xffffff,
      side: THREE.DoubleSide,
    });
    graphGroup.add(new THREE.Mesh(shellGeo, shellMat));

    // Subtle wireframe
    var wireGeo = new THREE.SphereGeometry(1.58, 20, 20);
    var wireMat = new THREE.MeshBasicMaterial({
      color: 0x64f0c8, wireframe: true, transparent: true, opacity: 0.04,
    });
    graphGroup.add(new THREE.Mesh(wireGeo, wireMat));

    // Center label node (for raycasting)
    var centerMod = MODULES.find(function (m) { return m.isCenter; });
    if (centerMod) {
      var hitGeo = new THREE.SphereGeometry(1.5, 16, 16);
      var hitMat = new THREE.MeshBasicMaterial({ visible: false });
      var hitMesh = new THREE.Mesh(hitGeo, hitMat);
      hitMesh.userData = centerMod;
      graphGroup.add(hitMesh);
      nodeMeshes[centerMod.id] = hitMesh;
    }
  }

  // ── Module nodes on sphere surface ───────────────────────────────
  function _buildNodes() {
    MODULES.forEach(function (mod) {
      if (mod.isCenter) return;

      var pos = sph(mod.theta || 0, mod.phi || 45);

      // Node sphere
      var geo = new THREE.SphereGeometry(0.28, 16, 16);
      var mat = new THREE.MeshPhongMaterial({
        color: new THREE.Color(mod.color),
        emissive: new THREE.Color(mod.color),
        emissiveIntensity: 0.3,
        shininess: 80,
      });
      var mesh = new THREE.Mesh(geo, mat);
      mesh.position.copy(pos);
      mesh.userData = mod;
      graphGroup.add(mesh);
      nodeMeshes[mod.id] = mesh;

      // Glow ring
      var ringGeo = new THREE.RingGeometry(0.35, 0.55, 24);
      var ringMat = new THREE.MeshBasicMaterial({
        color: new THREE.Color(mod.color),
        transparent: true,
        opacity: 0.12,
        side: THREE.DoubleSide,
      });
      var ring = new THREE.Mesh(ringGeo, ringMat);
      ring.position.copy(pos);
      ring.lookAt(0, 0, 0);
      graphGroup.add(ring);
    });
  }

  // ── Links between modules ────────────────────────────────────────
  function _buildLinks() {
    LINKS.forEach(function (lk) {
      var fromMesh = nodeMeshes[lk.from];
      var toMesh = nodeMeshes[lk.to];
      if (!fromMesh || !toMesh) return;

      var start = fromMesh.position.clone();
      var end = toMesh.position.clone();

      // Curved arc: midpoint pulled toward center then pushed out
      var mid = start.clone().add(end).multiplyScalar(0.5);
      var dist = start.distanceTo(end);
      // Pull mid toward center proportional to distance
      var pullFactor = 0.6 + dist * 0.02;
      mid.multiplyScalar(pullFactor);

      var curve = new THREE.QuadraticBezierCurve3(start, mid, end);
      var points = curve.getPoints(32);

      var lineGeo = new THREE.BufferGeometry().setFromPoints(points);
      // Vivid colors per link category
      var catColors = {
        core:         { hex: 0x64f0c8, opacity: 0.45 },  // cyan — engine links
        economic:     { hex: 0x2fd968, opacity: 0.50 },   // green — market cluster
        surveillance: { hex: 0xffb347, opacity: 0.50 },   // amber — sensor→map
        llm:          { hex: 0xff6b35, opacity: 0.50 },   // orange — LLM output
        social:       { hex: 0xb47aff, opacity: 0.50 },   // purple — social feeds
      };
      var cc = catColors[lk.cat] || { hex: 0x64f0c8, opacity: 0.30 };
      var lineMat = new THREE.LineBasicMaterial({
        color: cc.hex,
        transparent: true,
        opacity: cc.opacity,
      });
      var line = new THREE.Line(lineGeo, lineMat);
      line.userData = lk;
      graphGroup.add(line);
      linkLines.push(line);

      // Arrow for directional links
      if (!lk.bidi) {
        var arrowPos = curve.getPoint(0.8);
        var arrowDir = curve.getPoint(0.82).sub(curve.getPoint(0.78)).normalize();
        var arrowGeo = new THREE.ConeGeometry(0.08, 0.25, 6);
        var arrowMat = new THREE.MeshBasicMaterial({ color: cc.hex, transparent: true, opacity: 0.55 });
        var arrow = new THREE.Mesh(arrowGeo, arrowMat);
        arrow.position.copy(arrowPos);
        arrow.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), arrowDir);
        graphGroup.add(arrow);
      }
    });
  }

  // ── HTML labels ──────────────────────────────────────────────────
  function _buildLabels(container) {
    MODULES.forEach(function (mod) {
      var el = document.createElement('div');
      el.className = 'sg-label';
      el.textContent = mod.label;
      el.style.color = mod.color;
      if (mod.isCenter) el.classList.add('sg-label-center');
      container.appendChild(el);
      labels.push({ el: el, mod: mod });
    });
  }

  function _updateLabels(container) {
    var w = container.clientWidth;
    var h = parseInt(container.style.height);

    labels.forEach(function (item) {
      var mesh = nodeMeshes[item.mod.id];
      if (!mesh) { item.el.style.display = 'none'; return; }

      var pos = new THREE.Vector3();
      mesh.getWorldPosition(pos);
      pos.project(camera);

      var x = (pos.x * 0.5 + 0.5) * w;
      var y = (-pos.y * 0.5 + 0.5) * h;

      // Hide if behind camera
      if (pos.z > 1) { item.el.style.display = 'none'; return; }

      item.el.style.display = '';
      item.el.style.left = x + 'px';
      item.el.style.top = (y + (item.mod.isCenter ? -20 : 16)) + 'px';
      item.el.style.opacity = pos.z < 0.98 ? '1' : '0.3';
    });
  }

  // ── Popup ────────────────────────────────────────────────────────
  function _createPopup(container) {
    popup = document.createElement('div');
    popup.className = 'sg-popup';
    popup.style.display = 'none';
    container.appendChild(popup);

    // Close on outside click
    renderer.domElement.addEventListener('click', function (e) {
      // Handled by raycaster — if no hit, close popup
    });
  }

  function _showPopup(data, screenX, screenY, container) {
    var w = container.clientWidth;
    var h = parseInt(container.style.height);

    var html = '<div class="sg-popup-close" onclick="this.parentElement.style.display=\'none\'">&times;</div>';
    if (data.label) {
      // Node popup
      html += '<div class="sg-popup-title" style="color:' + (data.color || '#fff') + '">' + data.label + '</div>';
      if (data.url) {
        html += '<a class="sg-popup-link" href="' + data.url + '">Open module &rarr;</a>';
      }
      html += '<div class="sg-popup-desc">';
      (data.desc || []).forEach(function (line) {
        html += '<p>' + line + '</p>';
      });
      html += '</div>';
    } else if (data.from) {
      // Link popup
      var fromMod = MODULES.find(function (m) { return m.id === data.from; }) || {};
      var toMod = MODULES.find(function (m) { return m.id === data.to; }) || {};
      var arrow = data.bidi ? ' ↔ ' : ' → ';
      html += '<div class="sg-popup-title">' + (fromMod.label || data.from) + arrow + (toMod.label || data.to) + '</div>';
      html += '<div class="sg-popup-direction">' + (data.bidi ? 'Bidirectional' : 'Directional') + '</div>';
      html += '<div class="sg-popup-desc"><p>' + (data.desc || '') + '</p></div>';
    }
    popup.innerHTML = html;

    // Position
    var px = Math.min(screenX + 15, w - 320);
    var py = Math.min(screenY - 10, h - 300);
    if (px < 10) px = 10;
    if (py < 10) py = 10;
    popup.style.left = px + 'px';
    popup.style.top = py + 'px';
    popup.style.display = 'block';
    popupVisible = true;
  }

  // ── Controls ─────────────────────────────────────────────────────
  function _setupControls(container) {
    var canvas = renderer.domElement;
    raycaster = new THREE.Raycaster();
    raycaster.params.Line = { threshold: 0.3 };
    mouse = new THREE.Vector2();

    // Drag rotation
    canvas.addEventListener('mousedown', function (e) {
      isDragging = true;
      autoRotate = false;
      prevMouse.x = e.clientX;
      prevMouse.y = e.clientY;
    });
    window.addEventListener('mousemove', function (e) {
      if (!isDragging) return;
      var dx = e.clientX - prevMouse.x;
      var dy = e.clientY - prevMouse.y;
      graphGroup.rotation.y += dx * 0.005;
      graphGroup.rotation.x = Math.max(-0.8, Math.min(0.8, graphGroup.rotation.x + dy * 0.005));
      prevMouse.x = e.clientX;
      prevMouse.y = e.clientY;
    });
    window.addEventListener('mouseup', function () {
      isDragging = false;
      // Resume auto-rotate after 3s
      setTimeout(function () { if (!isDragging) autoRotate = true; }, 3000);
    });

    // Zoom
    canvas.addEventListener('wheel', function (e) {
      e.preventDefault();
      camera.position.z = Math.max(8, Math.min(22, camera.position.z + e.deltaY * 0.01));
    }, { passive: false });

    // Click → raycast
    canvas.addEventListener('click', function (e) {
      var rect = canvas.getBoundingClientRect();
      mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
      mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

      raycaster.setFromCamera(mouse, camera);

      // Check nodes first
      var meshes = Object.values(nodeMeshes);
      var hits = raycaster.intersectObjects(meshes);
      if (hits.length > 0) {
        _showPopup(hits[0].object.userData, e.clientX - rect.left, e.clientY - rect.top, container);
        return;
      }

      // Check links
      var linkHits = raycaster.intersectObjects(linkLines);
      if (linkHits.length > 0) {
        _showPopup(linkHits[0].object.userData, e.clientX - rect.left, e.clientY - rect.top, container);
        return;
      }

      // No hit → close popup
      popup.style.display = 'none';
      popupVisible = false;
    });

    // Touch support
    canvas.addEventListener('touchstart', function (e) {
      if (e.touches.length === 1) {
        isDragging = true;
        autoRotate = false;
        prevMouse.x = e.touches[0].clientX;
        prevMouse.y = e.touches[0].clientY;
      }
    }, { passive: true });
    canvas.addEventListener('touchmove', function (e) {
      if (!isDragging || e.touches.length !== 1) return;
      var dx = e.touches[0].clientX - prevMouse.x;
      var dy = e.touches[0].clientY - prevMouse.y;
      graphGroup.rotation.y += dx * 0.005;
      graphGroup.rotation.x = Math.max(-0.8, Math.min(0.8, graphGroup.rotation.x + dy * 0.005));
      prevMouse.x = e.touches[0].clientX;
      prevMouse.y = e.touches[0].clientY;
    }, { passive: true });
    canvas.addEventListener('touchend', function () {
      isDragging = false;
      setTimeout(function () { if (!isDragging) autoRotate = true; }, 3000);
    }, { passive: true });
  }

  // ── Animation loop ───────────────────────────────────────────────
  function _animate(container) {
    requestAnimationFrame(function () { _animate(container); });

    if (autoRotate) {
      graphGroup.rotation.y += autoSpeed;
    }

    renderer.render(scene, camera);
    _updateLabels(container);
  }

  // ── Start ────────────────────────────────────────────────────────
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
