/**
 * OMEGA Network — Toile d'analyses croisees
 * 3d-force-graph + Three.js
 * Liens = sinusoides animees (freq/amp/speed par type)
 */
(function() {
  'use strict';

  const NODE_COLORS = {
    event:     '#ff4d2e',
    media:     '#8b6dff',
    market:    '#2fd968',
    finance:   '#ff9f1c',
    logistics: '#ffd23d',
    demand:    '#4aa3ff',
    resonance: '#00ffaa',
    energy:    '#ff6b35',
    causal:    '#e040fb',
    causal_historical: '#c9a04a',  // sepia/ambre — analogie historique
  };

  function _t(key, fallback) {
    // i18n lookup: window._i18n.omega.key or flat omega_key
    if (window._i18n) {
      var o = window._i18n.omega || {};
      if (o[key]) return o[key];
      var flat = window._i18n['omega_' + key];
      if (flat) return flat;
    }
    return fallback;
  }

  const NODE_LABELS = {
    event:     _t('type_event', 'Evenement'),
    media:     _t('type_media', 'Mediatique'),
    market:    _t('type_market', 'Marche'),
    finance:   _t('type_finance', 'Finance'),
    logistics: _t('type_logistics', 'Logistique'),
    demand:    _t('type_demand', 'Consommation'),
    resonance: _t('type_resonance', 'Resonance'),
    energy:    _t('type_energy', 'Energie'),
    causal:    _t('type_causal', 'Chaine causale'),
    causal_historical: _t('type_causal_hist', 'Analogie historique'),
  };

  // Fallback link visuals (overridden by API response)
  const DEFAULT_LINK_VIS = {
    color: '#ffffff30', width: 1, wave_freq: 3, wave_amp: 1.5,
    wave_speed: 1.0, dash: false
  };

  const WAVE_SEGMENTS = 64;

  // ── Catégories sémantiques des types de liens ──────────────────────────────
  // Permet de grouper visuellement : causalité, corrélation, influence, convergence,
  // propagation, héritage historique, temporalité, incertitude
  const LINK_SEMANTIC_CATEGORIES = {
    // CAUSALITÉ — relation cause→effet directe, validée
    causality: {
      label: 'CAUSALITÉ',
      color: '#ff4d2e',
      icon: '▸',
      types: ['causal', 'causal_trigger', 'causal_effect', 'causal_report', 'event_market', 'event_finance', 'event_logistics', 'media_event'],
      description: 'Relation cause→effet directe (Intelligence Engine, Archiviste, rapports IA)'
    },
    // CORRÉLATION — co-mouvement statistique sans direction causale affirmée
    correlation: {
      label: 'CORRÉLATION',
      color: '#00ffaa',
      icon: '⟷',
      types: ['resonates_with', 'cross_domain', 'correlation_regime', 'narrative_overlap', 'co_region'],
      description: 'Co-mouvement observé (Spearman ρ≥0.65) ou chevauchement narratif/géographique'
    },
    // INFLUENCE — pression, signal qui oriente sans causalité stricte
    influence: {
      label: 'INFLUENCE',
      color: '#ff9f1c',
      icon: '⤳',
      types: ['carry_pressure', 'cascade_pressure', 'logistics_stress', 'bond_signal', 'breadth_signal', 'refuge_signal', 'concentration_signal', 'energy_dependency', 'market_regime', 'sentiment_impact'],
      description: 'Signal de pression (carry, cascade, stress logistique, breadth, refuge, concentration, obligations)'
    },
    // CONVERGENCE — résonance multi-sources, boucle de rétroaction
    convergence: {
      label: 'CONVERGENCE',
      color: '#ff00ff',
      icon: '⇄',
      types: ['feedback_loop', 'media_logistics', 'media_market', 'market_finance', 'market_logistics', 'logistics_demand', 'demand_media'],
      description: 'Résonance cross-domaine, boucles de rétroaction, amplification multi-vecteurs'
    },
    // PROPAGATION — onde temporelle de transmission
    propagation: {
      label: 'PROPAGATION',
      color: '#5fe0ff',
      icon: '∼',
      types: ['propagation', 'causal_indirect', 'precursor', 'feeds', 'depends_on', 'produces'],
      description: 'Onde de propagation causale, effets de second ordre d\'une chaîne, précurseurs (lag), chaînes d\'approvisionnement'
    },
    // HÉRITAGE HISTORIQUE — analogie avec pattern passé
    historical: {
      label: 'HÉRITAGE HISTORIQUE',
      color: '#c9a04a',
      icon: '⏳',
      types: ['causal_historical'],
      description: 'Pattern causal analogue détecté dans l\'historique (Archiviste)'
    }
  };

  // Types de liens avec une direction causale / logique
  const DIRECTIONAL_TYPES = new Set([
    'causal', 'causal_trigger', 'causal_effect', 'event_market', 'feeds',
    'produces', 'depends_on', 'causal_report', 'carry_pressure', 'cascade_pressure',
    'correlation_regime', 'market_regime', 'logistics_stress', 'bond_signal',
    'breadth_signal', 'refuge_signal', 'concentration_signal', 'energy_dependency',
    'precursor', 'event_finance', 'event_logistics', 'media_event', 'demand_media',
    'causal_indirect', 'causal_historical'
  ]);

  let graph = null;
  let graphData = null;
  let linkVisuals = {};
  let selectedNode = null;
  let selectedLink = null;
  let autoRotate = true;
  let autoRotateAngle = 0;
  let linkObjects = [];  // [{obj, link}] pour animation continue
  let nodeObjects = [];  // groupes Three.js des noeuds pour pulse
  let nodeFilters = {};  // type -> bool
  let linkFilters = {};  // type -> bool
  let showLabels = true;

  // ── Phase 3 : Convergence & Résonance ──────────────────────────────────────
  let resonanceData = null;       // {score, correlations} from /api/omega/resonance
  let convergenceNodes = new Set();  // IDs des noeuds participant aux convergences
  let convergenceMode = false;       // Mode "mise en avant convergences"
  let convergenceHalos = [];         // Groupes Three.js pour les halos de convergence

  // ── Phase 4 : Chemins causaux ─────────────────────────────────────────────
  let causalFocusActive = false;     // Mode focus sur un chemin causal
  let causalFocusNodeIds = null;     // Set d'IDs des noeuds dans le chemin

  // ── Textures star (glow additif) ──────────────────────────────────────

  const _starTextureCache = {};

  function _hexToRgba(hex, alpha) {
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    return 'rgba(' + r + ',' + g + ',' + b + ',' + alpha + ')';
  }

  function _getStarTexture(color) {
    const key = 'star_' + color;
    if (_starTextureCache[key]) return _starTextureCache[key];

    const size = 128;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext('2d');

    const grad = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    grad.addColorStop(0, _hexToRgba(color, 1));
    grad.addColorStop(0.12, _hexToRgba(color, 0.9));
    grad.addColorStop(0.35, _hexToRgba(color, 0.3));
    grad.addColorStop(1, _hexToRgba(color, 0));

    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, size, size);

    const texture = new THREE.CanvasTexture(canvas);
    texture.minFilter = THREE.LinearFilter;
    texture.magFilter = THREE.LinearFilter;
    _starTextureCache[key] = texture;
    return texture;
  }

  // ── Initialisation ──────────────────────────────────────────────────

  function init() {
    buildLegend();
    loadGraph();
  }

  function buildLegend() {
    const el = document.getElementById('omega-legend');
    if (!el) return;
    let html = '';
    for (const [type, color] of Object.entries(NODE_COLORS)) {
      // Style special pour les noeuds historiques dans la legende
      var dotStyle = 'background:' + color + ';box-shadow:0 0 8px ' + color;
      var extraStyle = '';
      if (type === 'causal_historical') {
        dotStyle = 'background:' + color + ';opacity:0.6;box-shadow:0 0 4px ' + color;
        extraStyle = ' style="opacity:0.7"';
      }
      html += '<div class="omega-legend-row"' + extraStyle + '>' +
        '<span class="omega-legend-dot" style="' + dotStyle + '"></span>' +
        '<span class="omega-legend-label">' + (NODE_LABELS[type] || type) + '</span>' +
        '<span class="omega-legend-code">' + type.replace('causal_historical', 'hist') + '</span>' +
        '</div>';
    }
    el.innerHTML = html;
  }

  // ── Légende sémantique des types de liens ────────────────────────────────
  function buildLinkLegend() {
    const card = document.getElementById('omega-link-legend-card');
    const el = document.getElementById('omega-link-legend');
    const toggle = document.getElementById('omega-link-legend-toggle');
    if (!card || !el || !toggle) return;

    // Collecter les types de liens présents dans le graphe
    const presentTypes = new Set();
    if (graphData && graphData.links) {
      graphData.links.forEach(l => presentTypes.add(l.type || 'unknown'));
    }

    let html = '';
    for (const [catKey, cat] of Object.entries(LINK_SEMANTIC_CATEGORIES)) {
      // Filtrer seulement les types présents
      const catTypes = cat.types.filter(t => presentTypes.has(t));
      if (!catTypes.length) continue;

      html += '<div class="omega-link-cat" style="margin-bottom:12px">' +
        '<div class="omega-link-cat-header" style="display:flex;align-items:center;gap:6px;margin-bottom:6px;cursor:pointer" data-cat="' + catKey + '">' +
          '<span style="font-size:12px;color:' + cat.color + ';font-family:\'IBM Plex Mono\',monospace">' + cat.icon + '</span>' +
          '<span style="font-size:10px;letter-spacing:.8px;text-transform:uppercase;color:' + cat.color + ';font-family:\'IBM Plex Mono\',monospace;font-weight:600">' + cat.label + '</span>' +
          '<span style="margin-left:auto;font-size:9px;color:#67718a;font-family:\'IBM Plex Mono\',monospace">' + catTypes.length + ' type(s)</span>' +
        '</div>' +
        '<div class="omega-link-cat-items" style="display:none;padding-left:18px;border-left:1px solid ' + cat.color + '33">';

      for (const t of catTypes) {
        const vis = linkVisuals[t] || {};
        const color = (vis.color || '#888').substring(0, 7);
        const dash = vis.dash ? ' ⋯' : '';
        const width = vis.width || 1;
        const freq = vis.wave_freq || 0;
        const speed = vis.wave_speed || 0;
        html += '<div class="omega-link-legend-item" style="display:flex;align-items:center;gap:8px;margin-bottom:4px;font-size:11px;color:#aab3c5" data-type="' + escHtml(t) + '" title="' + escHtml(cat.description) + '">' +
          '<span style="width:10px;height:2px;background:' + color + ';opacity:.7' + (dash ? ';background-image:repeating-linear-gradient(90deg,'+color+','+color+' 4px,transparent 4px,transparent 8px)' : '') + '"></span>' +
          '<span style="flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">' + escHtml(t) + dash + '</span>' +
          '<span style="font-size:9px;color:#67718a;font-family:\'IBM Plex Mono\',monospace;opacity:.7">w:' + width + ' f:' + freq + ' s:' + speed + '</span>' +
        '</div>';
      }

      html += '</div></div>';
    }

    el.innerHTML = html;

    // Toggle catégories
    const headers = el.querySelectorAll('.omega-link-cat-header');
    headers.forEach(h => {
      h.addEventListener('click', function() {
        const cat = this.dataset.cat;
        const items = this.parentElement.querySelector('.omega-link-cat-items');
        const isOpen = items.style.display !== 'none';
        items.style.display = isOpen ? 'none' : 'block';
        this.style.opacity = isOpen ? '0.6' : '1';
      });
    });

    // Toggle global
    toggle.addEventListener('click', function() {
      const isHidden = el.style.display === 'none';
      el.style.display = isHidden ? 'block' : 'none';
      card.style.display = isHidden ? 'block' : 'none';
      this.textContent = isHidden ? '[masquer]' : '[afficher]';
    });

    // Show card by default after first load
    card.style.display = 'block';
  }

  function loadGraph() {
    // Charger le graphe principal
    fetch('/api/omega/network')
      .then(r => r.json())
      .then(data => {
        graphData = data;
        linkVisuals = data.link_visuals || {};
        initFilters(data);
        renderGraph(data);
        renderBrief(data.meta || {});
        updateStats(data);
        bindToolbar();
        buildLinkLegend();

        // Phase 3 : Charger les données de résonance pour convergence
        fetch('/api/omega/resonance')
          .then(r => r.json())
          .then(res => {
            resonanceData = res;
            computeConvergenceNodes();
            createConvergenceHalos();
            updateStats(data); // Refresh stats with resonance info
          })
          .catch(err => console.warn('[OMEGA] Resonance load failed:', err));
      })
      .catch(err => {
        console.error('[OMEGA] Load error:', err);
        const empty = document.getElementById('omega-empty');
        if (empty) empty.innerHTML = '<span style="color:var(--danger)">' + _t('error_loading', 'Erreur de chargement') + '</span>';
      });
  }

  function initFilters(data) {
    // Nœuds : types présents dans le graphe
    const nodeTypes = new Set((data.nodes || []).map(n => effectiveNodeType(n)));
    for (const t of nodeTypes) {
      if (nodeFilters[t] === undefined) nodeFilters[t] = true;
    }
    // Liens : types présents
    const linkTypes = new Set((data.links || []).map(l => l.type || 'unknown'));
    for (const t of linkTypes) {
      if (linkFilters[t] === undefined) linkFilters[t] = true;
    }
    buildFilters();
  }

  function effectiveNodeType(n) {
    return (n.type === 'causal' && n.is_historical) ? 'causal_historical' : (n.type || 'unknown');
  }

  function buildFilters() {
    const nodeEl = document.getElementById('omega-node-filters');
    const linkEl = document.getElementById('omega-link-filters');
    if (nodeEl) {
      nodeEl.innerHTML = Object.keys(nodeFilters).sort().map(t =>
        '<label class="omega-filter-row"><input type="checkbox" data-filter="node" data-type="' + escHtml(t) + '"' + (nodeFilters[t] ? ' checked' : '') + '>' +
        '<span>' + (NODE_LABELS[t] || t) + '</span></label>'
      ).join('');
      nodeEl.querySelectorAll('input').forEach(cb => {
        cb.addEventListener('change', function() {
          nodeFilters[this.dataset.type] = this.checked;
          applyFilters();
        });
      });
    }
    if (linkEl) {
      linkEl.innerHTML = Object.keys(linkFilters).sort().map(t => {
        const vis = linkVisuals[t] || {};
        const color = (vis.color || '#888').substring(0, 7);
        return '<label class="omega-filter-row"><input type="checkbox" data-filter="link" data-type="' + escHtml(t) + '"' + (linkFilters[t] ? ' checked' : '') + '>' +
        '<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:' + color + ';margin-right:4px"></span>' +
        '<span>' + escHtml(t) + '</span></label>';
      }).join('');
      linkEl.querySelectorAll('input').forEach(cb => {
        cb.addEventListener('change', function() {
          linkFilters[this.dataset.type] = this.checked;
          applyFilters();
        });
      });
    }
  }

  function bindToolbar() {
    const btnRotate = document.getElementById('omega-btn-rotate');
    const btnLabels = document.getElementById('omega-btn-labels');
    const btnReset = document.getElementById('omega-btn-reset');
    const btnConvergence = document.getElementById('omega-btn-convergence');
    if (btnRotate) {
      btnRotate.addEventListener('click', function() {
        autoRotate = !autoRotate;
        this.classList.toggle('active', autoRotate);
      });
    }
    if (btnLabels) {
      btnLabels.addEventListener('click', function() {
        showLabels = !showLabels;
        this.classList.toggle('active', showLabels);
        applyFilters();
      });
    }
    if (btnReset && graph) {
      btnReset.addEventListener('click', function() {
        autoRotateAngle = 0;
        graph.cameraPosition({ x: 0, y: 0, z: 420 }, { x: 0, y: 0, z: 0 }, 1000);
        clearSelection();
      });
    }
    // Phase 3 : Mode convergences
    if (btnConvergence) {
      btnConvergence.addEventListener('click', function() {
        convergenceMode = !convergenceMode;
        this.classList.toggle('active', convergenceMode);
        toggleConvergenceMode();
      });
    }
  }

  // Phase 3 : Active/désactive le mode convergences
  function toggleConvergenceMode() {
    if (!graphData) return;

    if (convergenceMode) {
      // Filtrer pour ne montrer que les nœuds et liens de convergence
      const convergenceLinkTypes = ['feedback_loop', 'cross_domain', 'media_logistics', 'media_market',
                                     'market_finance', 'market_logistics', 'logistics_demand', 'demand_media',
                                     'resonates_with', 'precursor'];
      const convNodes = new Set();
      const convLinks = (graphData.links || []).filter(l => {
        if (convergenceLinkTypes.includes(l.type)) {
          const sid = l.source?.id || l.source;
          const tid = l.target?.id || l.target;
          convNodes.add(sid);
          convNodes.add(tid);
          return true;
        }
        return false;
      });
      const convNodeData = (graphData.nodes || []).filter(n => convNodes.has(n.id));
      graph.graphData({ nodes: convNodeData, links: convLinks });
      graph.nodeLabel(n => showLabels ? (n.label || n.id) : '');
      updateStatus(convNodeData.length, convLinks.length);
    } else {
      // Restaurer la vue complète
      applyFilters();
    }
  }

  function applyFilters() {
    if (!graph || !graphData) return;
    const visibleNodes = new Set();
    for (const n of graphData.nodes) {
      if (nodeFilters[effectiveNodeType(n)] !== false) visibleNodes.add(n.id);
    }
    const visibleLinks = (graphData.links || []).filter(l => {
      const sid = l.source?.id || l.source;
      const tid = l.target?.id || l.target;
      return linkFilters[l.type || 'unknown'] !== false && visibleNodes.has(sid) && visibleNodes.has(tid);
    });
    graph.graphData({ nodes: graphData.nodes.filter(n => visibleNodes.has(n.id)), links: visibleLinks });
    graph.nodeLabel(n => showLabels ? (n.label || n.id) : '');
    updateStatus(visibleNodes.size, visibleLinks.length);
  }

  function updateStatus(nodeCount, linkCount) {
    const el = document.getElementById('omega-status');
    if (!el) return;
    el.textContent = nodeCount + ' noeuds · ' + linkCount + ' liens';
  }

  // ── Phase 3 : Convergence & Résonance ────────────────────────────────────
  // Identifie les nœuds participant aux convergences fortes
  function computeConvergenceNodes() {
    convergenceNodes.clear();
    if (!graphData || !graphData.links || !resonanceData) return;

    // 1. Nœuds liés par des liens CONVERGENCE (feedback_loop, cross-domain, etc.)
    const convergenceLinkTypes = ['feedback_loop', 'cross_domain', 'media_logistics', 'media_market',
                                   'market_finance', 'market_logistics', 'logistics_demand', 'demand_media'];
    for (const link of graphData.links) {
      if (convergenceLinkTypes.includes(link.type)) {
        const sid = link.source?.id || link.source;
        const tid = link.target?.id || link.target;
        convergenceNodes.add(sid);
        convergenceNodes.add(tid);
      }
    }

    // 2. Nœuds impliqués dans les résonances cross-domaine (rho >= 0.65)
    const correlations = resonanceData.correlations || [];
    const seriesToNode = buildSeriesToNodeMap();
    for (const corr of correlations) {
      const rho = Math.abs(corr.rho || 0);
      if (rho >= 0.65) {
        const src = seriesToNode[corr.series_a];
        const tgt = seriesToNode[corr.series_b];
        if (src) convergenceNodes.add(src);
        if (tgt) convergenceNodes.add(tgt);
      }
    }

    // 3. Nœuds avec précurseurs (lag correlations) - relation temporelle
    for (const link of graphData.links) {
      if (link.type === 'precursor' || link.lag_days) {
        const sid = link.source?.id || link.source;
        const tid = link.target?.id || link.target;
        convergenceNodes.add(sid);
        convergenceNodes.add(tid);
      }
    }

    console.log('[OMEGA] Convergence nodes:', convergenceNodes.size, Array.from(convergenceNodes));
  }

  // Mappe les noms de séries (vix, gold_price, etc.) vers les IDs de nœuds du graphe
  function buildSeriesToNodeMap() {
    const map = {};
    if (!graphData || !graphData.nodes) return map;

    // Mappings connus : série -> node_id (basé sur omega_graph.py section 7N)
    const knownMappings = {
      'vix': 'fin_fear_greed',
      'fear_and_greed': 'fin_fear_greed',
      'gold_price': 'res_gold_price',
      'oil_brent': 'res_oil_brent',
      'natural_gas': 'res_natural_gas',
      'copper': 'res_copper',
      'dgs10': 'res_dgs10',
      't10y2y_spread': 'res_t10y2y_spread',
      'media_volume': 'res_media_volume',
      'media_sentiment': 'res_media_sentiment',
      'flux_risk_global': 'res_flux_risk_global',
      'facteur_z': 'res_facteur_z',
    };

    for (const [series, nodeId] of Object.entries(knownMappings)) {
      if (graphData.nodes.some(n => n.id === nodeId)) {
        map[series] = nodeId;
      }
    }

    // Repli par mots entiers du libelle, pour les seules series sans noeud connu.
    // (Les sous-chaines rattachaient « Gaz naturel » au Facteur Z par son « z »,
    // « Corridor » a l'or par son « or », et ecrasaient les correspondances connues.)
    // Chaque alternative liste des mots tous requis.
    const fallbackWords = {
      'vix': [['vix'], ['fear']],
      'gold_price': [['or'], ['gold']],
      'oil_brent': [['brent'], ['petrole'], ['oil']],
      'natural_gas': [['gaz'], ['gas']],
      'copper': [['cuivre'], ['copper']],
      'dgs10': [['taux', '10y'], ['us', '10y'], ['dgs10']],
      't10y2y_spread': [['spread']],
      'media_volume': [['vol', 'medias'], ['volume', 'media']],
      'media_sentiment': [['sent', 'medias'], ['sentiment', 'media']],
      'flux_risk_global': [['risque', 'materiaux']],
      'facteur_z': [['facteur', 'z']],
    };
    const wordsOf = (label) => new Set(
      (label || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
        .split(/[^a-z0-9]+/).filter(Boolean));
    // Memes types de noeuds que le resolveur serveur (omega_graph._SERIES_NODE_TYPES) :
    // le « or » d'un titre de presse anglais n'est pas l'or.
    const seriesNodeTypes = new Set(['market', 'finance', 'logistics', 'energy', 'resonance']);
    for (const node of graphData.nodes) {
      if (!seriesNodeTypes.has(node.type)) continue;
      const words = wordsOf(node.label);
      for (const [series, alternatives] of Object.entries(fallbackWords)) {
        if (map[series]) continue;
        if (alternatives.some(alt => alt.every(w => words.has(w)))) map[series] = node.id;
      }
    }

    return map;
  }

  // Crée les halos de convergence (anneaux pulsants autour des nœuds convergents)
  function createConvergenceHalos() {
    if (!graph || !graphData) return;

    // Nettoyer les anciens halos
    for (const halo of convergenceHalos) {
      if (halo.parent) halo.parent.remove(halo);
      if (halo.geometry) halo.geometry.dispose();
      if (halo.material) halo.material.dispose();
    }
    convergenceHalos = [];

    const convergenceColor = 0xff00ff;  // Magenta pour convergence
    const pulseSpeed = 1.2;

    for (const nodeData of graphData.nodes) {
      if (!convergenceNodes.has(nodeData.id)) continue;

      // Trouver l'objet Three.js du nœud
      let nodeGroup = null;
      for (const obj of nodeObjects) {
        if (obj.__nodeData && obj.__nodeData.id === nodeData.id) {
          nodeGroup = obj;
          break;
        }
      }
      if (!nodeGroup) continue;

      const baseSize = nodeData.display_size || 5;
      const haloGeo = new THREE.RingGeometry(baseSize * 1.3, baseSize * 1.8, 32);
      const haloMat = new THREE.MeshBasicMaterial({
        color: convergenceColor,
        transparent: true,
        opacity: 0.15,
        side: THREE.DoubleSide,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
      });
      const halo = new THREE.Mesh(haloGeo, haloMat);
      halo.rotation.x = -Math.PI / 2;
      halo.__baseScale = 1.0;
      halo.__pulsePhase = Math.random() * Math.PI * 2;
      halo.__pulseSpeed = pulseSpeed + Math.random() * 0.5;
      halo.__nodeId = nodeData.id;

      nodeGroup.add(halo);
      convergenceHalos.push(halo);
    }
  }

  // Anime les halos de convergence
  function animateConvergenceHalos() {
    const now = Date.now() / 1000;
    for (const halo of convergenceHalos) {
      if (!halo.parent) continue;
      const pulse = 1.0 + Math.sin(now * halo.__pulseSpeed + halo.__pulsePhase) * 0.25;
      halo.scale.setScalar(pulse);
      // Opacité pulsante aussi
      if (halo.material) {
        halo.material.opacity = 0.10 + 0.12 * Math.sin(now * halo.__pulseSpeed + halo.__pulsePhase + Math.PI / 2);
      }
    }
  }

  // ── Helpers vecteurs ────────────────────────────────────────────────

  function getPerp(dx, dy, dz) {
    // Vecteur perpendiculaire pour le deplacement sinusoidal
    const len = Math.sqrt(dx*dx + dy*dy + dz*dz) || 1;
    const ux = dx/len, uy = dy/len, uz = dz/len;
    // Cross avec (0,1,0)
    let px = uz, py = 0, pz = -ux;
    const plen = Math.sqrt(px*px + py*py + pz*pz);
    if (plen < 0.001) { px = 1; py = 0; pz = 0; }
    else { px /= plen; py /= plen; pz /= plen; }
    return { px, py, pz };
  }

  function getLinkVis(link) {
    const base = linkVisuals[link.type] || DEFAULT_LINK_VIS;
    if (link.in_cycle && linkVisuals['feedback_loop']) {
      const fl = linkVisuals['feedback_loop'];
      return Object.assign({}, base, {
        color: fl.color,
        wave_speed: fl.wave_speed,
        wave_freq: fl.wave_freq,
      });
    }
    return base;
  }

  // ── Rendu 3D ────────────────────────────────────────────────────────

  function renderGraph(data) {
    const wrap = document.getElementById('omega-canvas-wrap');
    const empty = document.getElementById('omega-empty');
    if (!wrap) return;

    linkObjects = [];
    nodeObjects = [];
    const nodes = data.nodes || [];
    const links = data.links || [];

    if (!nodes.length) {
      if (empty) empty.innerHTML = _t('no_signal', 'Aucun signal actif — la toile est vide.');
      return;
    }
    if (empty) empty.style.display = 'none';

    // Creer le graphe 3d-force-graph
    graph = ForceGraph3D()(wrap)
      .graphData({ nodes: nodes, links: links })
      .backgroundColor('#00000000')
      .width(wrap.clientWidth)
      .height(wrap.clientHeight)
      // ── Noeuds
      .nodeVal(n => Math.max(2, n.display_size || ((n.value || 0.3) * 12)))
      .nodeColor(n => NODE_COLORS[n.type] || '#888')
      .nodeOpacity(0.92)
      .nodeLabel(n => showLabels ? (n.label || n.id) : '')
      // ── Liens : desactiver le rendu par defaut, on utilise linkThreeObject
      .linkWidth(0)
      .linkOpacity(0)
      // ── Interaction
      .onNodeClick(n => selectNode(n))
      .onNodeHover(n => { wrap.style.cursor = n ? 'pointer' : (selectedLink ? 'pointer' : 'grab'); })
      .onLinkClick(l => selectLink(l))
      .onLinkHover(l => { wrap.style.cursor = l ? 'pointer' : (selectedNode ? 'pointer' : 'grab'); })
      .onBackgroundClick(() => clearSelection())
      // ── Forces
      .d3AlphaDecay(0.015)
      .d3VelocityDecay(0.35)
      .warmupTicks(120)
      .cooldownTime(6000);

    // ── Repulsion entre noeuds pour aerer le graphe dense ──
    // Elle croit avec le nombre de noeuds (le graphe est passe de ~150 a ~250 noeuds
    // quand les plafonds de developpement ont ete leves).
    var chargeForce = graph.d3Force('charge');
    if (chargeForce) {
      var densityScale = Math.max(1, Math.sqrt(nodes.length / 120));
      chargeForce.strength(-380 * densityScale).distanceMax(700 * densityScale);
    }
    // Longueur et tension des liens selon leur nature : un enfant reste pres de son
    // parent (pays producteur → materiau, pays → clusters qui le citent), les liens
    // passifs (meme region, recoupement narratif) sont longs et laches.
    var nodeById = {};
    nodes.forEach(function(n) { nodeById[n.id] = n; });
    var endpoint = function(e) { return (e && e.id !== undefined) ? e : nodeById[e]; };
    var isParentLink = function(l) {
      if (l.type === 'produces' || l.type === 'depends_on') return true;
      if (l.type !== 'media_event') return false;
      var s = endpoint(l.source), t = endpoint(l.target);
      return !!((s && s.is_parent) || (t && t.is_parent));
    };
    var PASSIVE_LINK_TYPES = { co_region: 1, narrative_overlap: 1 };
    var linkForce = graph.d3Force('link');
    if (linkForce) {
      linkForce
        .distance(function(l) {
          if (isParentLink(l)) return 60;
          if (PASSIVE_LINK_TYPES[l.type]) return 220;
          return 140;
        })
        .strength(function(l) {
          if (isParentLink(l)) return 0.6;
          if (PASSIVE_LINK_TYPES[l.type]) return 0.04;
          return 0.25;
        });
    }
    // Force de collision plus ferme pour eviter le chevauchement
    graph.d3Force('collide', function() {
      var nodes = graph.graphData().nodes;
      for (var i = 0; i < nodes.length; i++) {
        var n = nodes[i];
        for (var j = i + 1; j < nodes.length; j++) {
          var m = nodes[j];
          var dx = m.x - n.x, dy = m.y - n.y, dz = m.z - n.z;
          var dist = Math.sqrt(dx*dx + dy*dy + dz*dz) || 1;
          var r1 = (n.display_size || 5) + 6;
          var r2 = (m.display_size || 5) + 6;
          var minDist = r1 + r2;
          if (dist < minDist) {
            var overlap = (minDist - dist) / dist * 0.12;
            var fx = dx * overlap, fy = dy * overlap, fz = dz * overlap;
            n.vx -= fx; n.vy -= fy; n.vz -= fz;
            m.vx += fx; m.vy += fy; m.vz += fz;
          }
        }
      }
    });

    // ── Liens sinusoidaux (custom Three.js) ───────────────────────────

    graph.linkThreeObject(link => {
      const vis = getLinkVis(link);
      const colorStr = vis.color || '#ffffff30';
      // Enlever l'alpha hex s'il y en a un (ex: '#ffffff20' -> '#ffffff')
      const cleanColor = colorStr.length === 9 ? colorStr.substring(0, 7) : colorStr;
      const alphaHex = colorStr.length === 9 ? parseInt(colorStr.substring(7), 16) / 255 : 0.6;
      // Opacite proportionnelle au poids du lien (confiance / impact)
      const weight = Math.max(0.2, Math.min(1, link.weight || 0.5));
      const linkOpacity = Math.min(0.5, weight * 0.35 + alphaHex * 0.35 + 0.08);

      const positions = new Float32Array((WAVE_SEGMENTS + 1) * 3);
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));

      let material;
      if (vis.dash) {
        material = new THREE.LineDashedMaterial({
          color: cleanColor,
          transparent: true,
          opacity: linkOpacity * 0.85,
          dashSize: 2,
          gapSize: 1.5,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        });
      } else {
        material = new THREE.LineBasicMaterial({
          color: cleanColor,
          transparent: true,
          opacity: linkOpacity,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        });
      }

      const group = new THREE.Group();
      const line = new THREE.Line(geometry, material);
      line.__phase = Math.random() * Math.PI * 2;  // phase initiale aleatoire
      line.__vis = vis;
      line.__isDash = !!vis.dash;
      line.__link = link;  // reference au lien pour animation manuelle
      group.add(line);

      // Fleche directionnelle pour les liens causaux / logiques
      if (DIRECTIONAL_TYPES.has(link.type)) {
        const arrowGeo = new THREE.ConeGeometry(0.55, 1.1, 8);
        const arrowMat = new THREE.MeshBasicMaterial({
          color: cleanColor,
          transparent: true,
          opacity: Math.min(0.6, linkOpacity + 0.15),
          blending: THREE.AdditiveBlending,
          depthWrite: false,
        });
        const arrow = new THREE.Mesh(arrowGeo, arrowMat);
        arrow.name = 'arrow';
        group.add(arrow);
      }

      // Reference pour animation : l'objet principal est la ligne
      group.__line = line;
      group.__phase = line.__phase;  // copier la phase initiale sur le group
      group.__vis = vis;
      group.__isDash = !!vis.dash;
      group.__link = link;
      linkObjects.push(group);
      return group;
    });

    graph.linkPositionUpdate((obj, { start, end }, link) => {
      if (!obj) return;
      var line = obj.__line || obj;
      if (!line.geometry) return;

      // 3d-force-graph ecrase notre buffer 65 pts par un buffer 2 pts.
      // On le recree a la bonne taille au premier appel.
      var posAttr = line.geometry.attributes.position;
      if (posAttr.count < WAVE_SEGMENTS + 1) {
        var newPos = new Float32Array((WAVE_SEGMENTS + 1) * 3);
        line.geometry.setAttribute('position', new THREE.BufferAttribute(newPos, 3));
        posAttr = line.geometry.attributes.position;
      }

      const vis = obj.__vis || DEFAULT_LINK_VIS;
      const freq = vis.wave_freq || 3;
      const amp = (vis.wave_amp || 1.5) * 0.35;
      const speed = vis.wave_speed || 1.0;

      obj.__phase += speed * 0.015;

      const positions = posAttr.array;
      const dx = end.x - start.x;
      const dy = end.y - start.y;
      const dz = end.z - start.z;
      const { px, py, pz } = getPerp(dx, dy, dz);
      const phase = obj.__phase;

      for (let i = 0; i <= WAVE_SEGMENTS; i++) {
        const t = i / WAVE_SEGMENTS;
        const envelope = Math.sin(t * Math.PI);
        const wave = Math.sin(t * freq * Math.PI * 2 - phase) * amp * envelope;

        positions[i * 3]     = start.x + dx * t + px * wave;
        positions[i * 3 + 1] = start.y + dy * t + py * wave;
        positions[i * 3 + 2] = start.z + dz * t + pz * wave;
      }

      posAttr.needsUpdate = true;
      if (obj.__isDash) {
        try { line.computeLineDistances(); } catch(e) {}
      }

      // Positionner et orienter la fleche si presente
      var arrow = null;
      for (var ci = 0; ci < obj.children.length; ci++) {
        if (obj.children[ci].name === 'arrow') { arrow = obj.children[ci]; break; }
      }
      if (arrow) {
        // Positionner a 92% du lien (pres de la cible)
        var t2 = 0.92;
        var envelope2 = Math.sin(t2 * Math.PI);
        var wave2 = Math.sin(t2 * freq * Math.PI * 2 - phase) * amp * envelope2;
        var ax = start.x + dx * t2 + px * wave2;
        var ay = start.y + dy * t2 + py * wave2;
        var az = start.z + dz * t2 + pz * wave2;
        arrow.position.set(ax, ay, az);

        // Orienter dans la direction du lien
        var dir = new THREE.Vector3(dx, dy, dz).normalize();
        var up = new THREE.Vector3(0, 1, 0);
        var quat = new THREE.Quaternion();
        quat.setFromUnitVectors(up, dir);
        arrow.quaternion.copy(quat);
      }
    });

    // ── Custom node objects avec glow ──────────────────────────────────

    graph.nodeThreeObject(node => {
      // Style constellation : sprite particule avec glow additif
      var isHistorical = node.is_historical || false;
      var effectiveType = (node.type === 'causal' && isHistorical) ? 'causal_historical' : node.type;
      const color = NODE_COLORS[effectiveType] || NODE_COLORS[node.type] || '#888';
      var priority = typeof node.visual_priority === 'number' ? node.visual_priority : 0.5;
      const r = Math.max(1.5, node.display_size || ((node.value || 0.3) * 6));

      const group = new THREE.Group();
      group.__nodeData = node;
      group.__pulse = (!isHistorical && priority > 0.72);

      // Sprite star : texture generee avec glow additif
      const starMat = new THREE.SpriteMaterial({
        map: _getStarTexture(color),
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        transparent: true,
      });
      const star = new THREE.Sprite(starMat);
      var starSize = Math.max(4, r * 2.4);
      if (isHistorical) starSize *= 0.75;
      star.__baseScale = starSize;
      star.scale.set(starSize, starSize, 1);
      star.name = 'star';
      group.add(star);

      // Anneau distinctif pour chaines causales ACTUELLES (discret)
      if (node.type === 'causal' && !isHistorical) {
        var ringGeo = new THREE.TorusGeometry(r * 0.9, 0.1, 8, 32);
        var ringMat = new THREE.MeshBasicMaterial({ color: '#e040fb', transparent: true, opacity: 0.3 });
        group.add(new THREE.Mesh(ringGeo, ringMat));
      }

      // Anneau sepia pointille pour historiques
      if (isHistorical) {
        var histRingGeo = new THREE.TorusGeometry(r * 1.0, 0.1, 8, 16);
        var histRingMat = new THREE.MeshBasicMaterial({ color: '#c9a04a', transparent: true, opacity: 0.22, wireframe: true });
        group.add(new THREE.Mesh(histRingGeo, histRingMat));
      }

      // Label texte (sprite) - visible et lisible
      const canvas = document.createElement('canvas');
      const ctx = canvas.getContext('2d');
      var labelText = node.label || node.id;
      if (isHistorical && node.historical_year) {
        labelText = '\u23F3 ' + node.historical_year + ' \u2014 ' + labelText;
      }
      const label = labelText;
      var isMajor = priority > 0.68;
      const fontSize = 22;
      const fontWeight = isMajor ? '600' : '400';
      ctx.font = fontWeight + ' ' + fontSize + 'px "Space Grotesk", sans-serif';
      const textWidth = ctx.measureText(label).width;
      canvas.width = textWidth + 16;
      canvas.height = fontSize + 10;
      ctx.font = fontWeight + ' ' + fontSize + 'px "Space Grotesk", sans-serif';
      ctx.fillStyle = isHistorical ? '#d4b876' : '#f0f4fc';
      ctx.globalAlpha = 0.9;
      ctx.shadowColor = 'rgba(0,0,0,.95)';
      ctx.shadowBlur = 10;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, canvas.width / 2, canvas.height / 2);

      const texture = new THREE.CanvasTexture(canvas);
      const labelMat = new THREE.SpriteMaterial({ map: texture, transparent: true, opacity: 0.9 });
      const labelSprite = new THREE.Sprite(labelMat);
      labelSprite.scale.set(canvas.width / 7, canvas.height / 7, 1);
      labelSprite.position.set(0, r + 4.5, 0);
      group.add(labelSprite);

      // Reference pour animation pulse
      nodeObjects.push(group);

      // Raycast sur le sprite star
      group.raycast = function(raycaster, intersects) {
        star.raycast(raycaster, intersects);
        for (var j = intersects.length - 1; j >= 0; j--) {
          if (intersects[j].object === star) {
            intersects[j].object = group;
          }
        }
      };

      return group;
    });

    // Auto-rotation + animation continue des liens sinusoidaux
    var engineStopped = false;
    graph.onEngineStop(() => { engineStopped = true; });
    // Debug: exposer l'etat pour diagnostic
    window.__omegaDebug = { get engineStopped() { return engineStopped; }, linkObjects: linkObjects, graph: graph };

    function animateLinks() {
      // Apres arret du moteur physique, linkPositionUpdate n'est plus
      // appele. On anime manuellement les geometries Three.js.
      for (var i = 0; i < linkObjects.length; i++) {
        var obj = linkObjects[i];
        if (!obj || !obj.__link) continue;
        var line = obj.__line || obj;
        if (!line.geometry) continue;
        var link = obj.__link;
        var src = link.source, tgt = link.target;
        if (!src || !tgt || src.x == null || tgt.x == null) continue;

        // Recréer le buffer si 3d-force-graph l'a ecrase (2 pts au lieu de 65)
        var posAttr = line.geometry.attributes.position;
        if (posAttr.count < WAVE_SEGMENTS + 1) {
          var newPos = new Float32Array((WAVE_SEGMENTS + 1) * 3);
          line.geometry.setAttribute('position', new THREE.BufferAttribute(newPos, 3));
          posAttr = line.geometry.attributes.position;
        }

        var vis = obj.__vis || DEFAULT_LINK_VIS;
        var freq = vis.wave_freq || 3;
        var amp = (vis.wave_amp || 1.5) * 0.35;
        var speed = vis.wave_speed || 1.0;

        obj.__phase += speed * 0.015;

        var positions = posAttr.array;
        var dx = tgt.x - src.x;
        var dy = tgt.y - src.y;
        var dz = tgt.z - src.z;
        var perp = getPerp(dx, dy, dz);
        var phase = obj.__phase;

        for (var s = 0; s <= WAVE_SEGMENTS; s++) {
          var t = s / WAVE_SEGMENTS;
          var envelope = Math.sin(t * Math.PI);
          var wave = Math.sin(t * freq * Math.PI * 2 - phase) * amp * envelope;
          positions[s * 3]     = src.x + dx * t + perp.px * wave;
          positions[s * 3 + 1] = src.y + dy * t + perp.py * wave;
          positions[s * 3 + 2] = src.z + dz * t + perp.pz * wave;
        }

        posAttr.needsUpdate = true;
        if (obj.__isDash) {
          try { line.computeLineDistances(); } catch(e) {}
        }
      }
    }

    function animateNodes() {
      // Pulsation douce des noeuds a haute priorite visuelle
      var now = Date.now() / 1000;
      for (var i = 0; i < nodeObjects.length; i++) {
        var grp = nodeObjects[i];
        if (!grp || !grp.__pulse) continue;
        var star = grp.children[0];
        if (!star || star.name !== 'star') continue;
        var baseScale = star.__baseScale || 1;
        var pulse = baseScale * (1 + Math.sin(now * 1.6 + (grp.__nodeData.id || '').length) * 0.07);
        star.scale.set(pulse, pulse, 1);
      }
    }

    function animate() {
      if (graph) {
        if (autoRotate) {
          autoRotateAngle += 0.001;
          var dist = graph.cameraPosition().z || 420;
          graph.cameraPosition({
            x: dist * Math.sin(autoRotateAngle),
            y: 40,
            z: dist * Math.cos(autoRotateAngle)
          });
        }
        // Animation continue, meme apres arret physique
        if (engineStopped) {
          animateLinks();
        }
        animateNodes();
        // Phase 3 : animer les halos de convergence
        animateConvergenceHalos();
      }
      requestAnimationFrame(animate);
    }
    animate();

    // Resize
    window.addEventListener('resize', () => {
      if (graph) graph.width(wrap.clientWidth).height(wrap.clientHeight);
    });

    // Appliquer les filtres initiaux puis selectionner le premier noeud visible
    applyFilters();
    const visibleNodes = graph.graphData().nodes;
    if (visibleNodes.length > 0) {
      setTimeout(() => selectNode(visibleNodes[0]), 500);
    }
  }

  // ── Selection de noeud ───────────────────────────────────────────────

  function selectNode(node) {
    selectedNode = node;
    autoRotate = false;

    // Si on quitte un focus causal en cliquant sur un noeud non-causal
    if (causalFocusActive && node.type !== 'causal') {
      clearCausalFocus();
    }

    if (graph) {
      const dist = 80;
      graph.cameraPosition(
        { x: node.x + dist, y: node.y + 20, z: node.z + dist },
        { x: node.x, y: node.y, z: node.z },
        1000
      );
    }

    renderDetail(node);

    // Phase 4 : noeud causal → charger la chaine et activer le focus
    if (node.type === 'causal') {
      const chainId = node.id.replace('causal_', '');
      const pathData = traceCausalPath(node.id, 4);

      // Activer le focus sur le chemin causal
      if (pathData.nodes.length > 1) {
        activateCausalFocus(pathData.nodes);
      }

      // Charger les details depuis l'API et afficher le panneau (sauf si un autre
      // noeud a ete selectionne entre-temps : sa reponse arriverait apres)
      fetchCausalChainDetails(chainId).then(() => {
        if (selectedNode === node) renderCausalChainPanel(node, pathData);
      });
    } else {
      // Masquer le panneau propagation pour les noeuds non-causaux
      const propSection = document.getElementById('omega-propagation-section');
      if (propSection) propSection.style.display = 'none';
    }
  }

  function clearSelection() {
    selectedNode = null;
    selectedLink = null;
    autoRotate = true;
    if (causalFocusActive) clearCausalFocus();
    const el = document.getElementById('omega-detail');
    if (el) el.innerHTML = '<div style="color:#6f7a90;font-size:12px">' + _t('click_node', 'Cliquez sur un noeud pour voir ses details.') + '</div>';
    const propSection = document.getElementById('omega-propagation-section');
    if (propSection) propSection.style.display = 'none';
  }

  function selectLink(link) {
    selectedLink = link;
    selectedNode = null;
    autoRotate = false;
    renderLinkDetail(link);
  }

  function renderLinkDetail(link) {
    const section = document.getElementById('omega-propagation-section');
    const content = document.getElementById('omega-propagation-content');
    const detail = document.getElementById('omega-detail');
    if (!section || !content) return;

    const sid = link.source?.id || link.source;
    const tid = link.target?.id || link.target;
    const src = (graphData.nodes || []).find(n => n.id === sid) || { label: sid, type: 'event' };
    const tgt = (graphData.nodes || []).find(n => n.id === tid) || { label: tid, type: 'event' };
    const vis = getLinkVis(link);

    let html = '<div style="margin-bottom:8px;font-weight:600;color:#f0f4fc">' + escHtml(link.type || 'lien') + '</div>';
    html += '<div style="margin-bottom:8px">' + escHtml(src.label) + ' <span style="color:#67718a">→</span> ' + escHtml(tgt.label) + '</div>';
    if (link.label) {
      html += '<div style="margin-bottom:8px;color:#8b93a6;font-size:10px">' + escHtml(link.label) + '</div>';
    }
    html += '<div class="omega-prop-row"><span>Poids</span><b>' + (link.weight || 0).toFixed(2) + '</b></div>';
    if (link.latency_h !== undefined) {
      html += '<div class="omega-prop-row"><span>Latence</span><b>' + link.latency_h + ' h</b></div>';
    }
    if (link.half_life_d !== undefined) {
      html += '<div class="omega-prop-row"><span>Demi-vie</span><b>' + link.half_life_d + ' j</b></div>';
    }
    if (link.in_cycle) {
      html += '<div style="margin-top:8px;color:#ff00ff;font-size:10px">&#x27F3; Boucle de rétroaction</div>';
    }

    content.innerHTML = html;
    section.style.display = 'block';

    if (detail) {
      detail.innerHTML = '<div style="color:#6f7a90;font-size:12px">Lien sélectionné : <span style="color:#5fe0ff">' + escHtml(link.type || 'lien') + '</span></div>';
    }
  }

  // ── Phase 4 : Focus causal path ─────────────────────────────────────────────

  function activateCausalFocus(nodeIds) {
    if (!graph || !graphData) return;
    causalFocusActive = true;
    causalFocusNodeIds = new Set(nodeIds);

    const causalLinkTypes = ['causal', 'causal_trigger', 'causal_effect', 'causal_indirect', 'causal_historical', 'causal_report', 'precursor'];
    const focusLinks = (graphData.links || []).filter(l => {
      const sid = l.source?.id || l.source;
      const tid = l.target?.id || l.target;
      return causalFocusNodeIds.has(sid) && causalFocusNodeIds.has(tid) && causalLinkTypes.includes(l.type);
    });
    // Ajouter aussi les liens non-causaux entre noeuds du chemin pour le contexte
    const contextLinks = (graphData.links || []).filter(l => {
      const sid = l.source?.id || l.source;
      const tid = l.target?.id || l.target;
      return causalFocusNodeIds.has(sid) && causalFocusNodeIds.has(tid);
    });

    const focusNodeData = (graphData.nodes || []).filter(n => causalFocusNodeIds.has(n.id));
    graph.graphData({ nodes: focusNodeData, links: contextLinks });
    graph.nodeLabel(n => n.label || n.id);
    updateStatus(focusNodeData.length, contextLinks.length);

    // Center camera on the barycenter of the focused nodes
    if (focusNodeData.length > 0) {
      var cx = 0, cy = 0, cz = 0;
      focusNodeData.forEach(n => { cx += n.x || 0; cy += n.y || 0; cz += n.z || 0; });
      cx /= focusNodeData.length; cy /= focusNodeData.length; cz /= focusNodeData.length;
      // Distance based on spread of nodes
      var maxDist = 0;
      focusNodeData.forEach(n => {
        var d = Math.sqrt(Math.pow((n.x||0)-cx,2) + Math.pow((n.y||0)-cy,2) + Math.pow((n.z||0)-cz,2));
        if (d > maxDist) maxDist = d;
      });
      var camDist = Math.max(maxDist * 2.2, 120);
      graph.cameraPosition(
        { x: cx + camDist * 0.6, y: cy + camDist * 0.3, z: cz + camDist * 0.7 },
        { x: cx, y: cy, z: cz },
        1200
      );
    }
  }

  function clearCausalFocus() {
    if (!causalFocusActive) return;
    causalFocusActive = false;
    causalFocusNodeIds = null;
    applyFilters();
  }

  // ── Phase 4 : Chemins causaux et preuves ────────────────────────────────────
  let causalChainCache = {};  // chain_id -> full chain data from API
  let causalPanelState = null;  // {node, pathData} du panneau de chaine affiche

  // Charge les détails complets d'une chaîne causale depuis l'API Archiviste
  async function fetchCausalChainDetails(chainId) {
    if (causalChainCache[chainId]) return causalChainCache[chainId];

    try {
      const resp = await fetch('/archiviste-v4/api/causal-chains?chain_id=' + encodeURIComponent(chainId) + '&limit=1&include_expired=1');
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      const data = await resp.json();
      if (data.success && data.chains && data.chains.length > 0) {
        causalChainCache[chainId] = data.chains[0];
        return data.chains[0];
      }
    } catch (e) {
      console.warn('[OMEGA] Fetch causal chain failed:', e);
    }
    return null;
  }

  // Trace un chemin causal multi-sauts (BFS depuis un nœud causal)
  function traceCausalPath(startNodeId, maxDepth = 4) {
    if (!graphData || !graphData.links) return { path: [], nodes: [] };

    const causalLinkTypes = ['causal', 'causal_trigger', 'causal_effect', 'causal_indirect', 'causal_historical', 'causal_report', 'precursor', 'resonates_with'];
    const visited = new Set([startNodeId]);
    const path = [];
    const queue = [{ nodeId: startNodeId, depth: 0 }];

    while (queue.length > 0) {
      const { nodeId, depth } = queue.shift();
      if (depth >= maxDepth) continue;

      // Bidirectional: outgoing + incoming causal links
      const connectedLinks = (graphData.links || []).filter(l => {
        const sid = l.source?.id || l.source;
        const tid = l.target?.id || l.target;
        return (sid === nodeId || tid === nodeId) && causalLinkTypes.includes(l.type);
      });

      for (const link of connectedLinks) {
        const sid = link.source?.id || link.source;
        const tid = link.target?.id || link.target;
        const neighborId = sid === nodeId ? tid : sid;
        if (visited.has(neighborId)) continue;
        visited.add(neighborId);

        const nextNode = (graphData.nodes || []).find(n => n.id === neighborId);
        if (!nextNode) continue;

        path.push({ from: nodeId, to: neighborId, link, depth: depth + 1, node: nextNode });
        queue.push({ nodeId: neighborId, depth: depth + 1 });
      }
    }

    return { path, nodes: Array.from(visited) };
  }

  // Affiche le panneau de chaîne causale dans la sidebar droite
  function renderCausalChainPanel(node, pathData) {
    const section = document.getElementById('omega-propagation-section');
    const content = document.getElementById('omega-propagation-content');
    const detail = document.getElementById('omega-detail');
    if (!section || !content) return;

    const chainId = node.id.replace('causal_', '');
    const chain = causalChainCache[chainId] || {};
    causalPanelState = { node, pathData };
    const mechanism = node.mechanism || chain.mechanism || '?';
    const confidence = node.value || chain.confidence || 0;
    const sourceType = node.source_type || chain.source_type || 'seeded';
    const historicalYear = node.historical_year || '';
    const valCount = chain.validation_count != null ? chain.validation_count : (node.validation_count || 0);
    const invalCount = chain.invalidation_count != null ? chain.invalidation_count : (node.invalidation_count || 0);
    const causeText = chain.cause || node.blurb?.split('→')[0]?.replace('[Boyer ', '')?.split(']')[0]?.trim() || '?';
    const effectText = chain.effect || node.blurb?.split('→')[1]?.split('(')[0]?.trim() || '?';
    const historicalExamples = chain.historical_examples || [];
    const keywords = chain.keywords || [];

    let html = '';

    // Bouton retour si focus actif
    if (causalFocusActive) {
      html += '<button id="omega-exit-causal-focus" class="omega-btn" style="width:100%;margin-bottom:10px;background:rgba(224,64,251,.12);border-color:rgba(224,64,251,.3);color:#e040fb;font-size:10px">' +
        '\u2190 Exit causal focus</button>';
    }

    // Header chaîne
    html += '<div style="margin-bottom:12px;padding-bottom:8px;border-bottom:1px solid rgba(255,255,255,.08)">' +
      '<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px">' +
        '<span style="font-size:16px;color:#e040fb">\u26D3</span>' +
        '<span style="font-size:11px;letter-spacing:.8px;text-transform:uppercase;color:#e040fb;font-family:\'IBM Plex Mono\',monospace;font-weight:600">CAUSAL CHAIN</span>' +
        '<span style="margin-left:auto;font-size:10px;color:#67718a;font-family:\'IBM Plex Mono\',monospace">' + sourceType.toUpperCase() + '</span>' +
      '</div>' +
      '<div style="font-size:13px;color:#f0f4fc;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="' + escHtml(causeText) + '">' + escHtml(causeText) + '</div>' +
      '<div style="margin:4px 0;color:#67718a;font-size:11px">\u2192</div>' +
      '<div style="font-size:13px;color:#f0f4fc;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="' + escHtml(effectText) + '">' + escHtml(effectText) + '</div>' +
      (historicalYear ? '<div style="margin-top:4px;font-size:10px;color:#c9a04a;font-family:\'IBM Plex Mono\',monospace">⏳ Historical ref: ' + historicalYear + '</div>' : '') +
    '</div>';

    // Métriques
    const confColor = confidence >= 0.7 ? '#5cff95' : (confidence >= 0.4 ? '#ffb84c' : '#ff7a7a');
    // Truncate mechanism to short label (first 20 chars or before first ':')
    var mechShort = mechanism;
    if (mechShort.length > 20) {
      var colonIdx = mechShort.indexOf(':');
      mechShort = colonIdx > 0 && colonIdx < 20 ? mechShort.substring(0, colonIdx) : mechShort.substring(0, 18) + '\u2026';
    }
    html += '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:12px;padding:8px;background:rgba(224,64,251,.08);border:1px solid rgba(224,64,251,.2);border-radius:6px;overflow:hidden">' +
      '<div style="flex:none"><span style="font-size:9px;color:#67718a;font-family:\'IBM Plex Mono\',monospace">CONFIDENCE</span><br>' +
        '<span style="font-size:18px;font-weight:600;color:' + confColor + '">' + (confidence * 100).toFixed(0) + '%</span></div>' +
      '<div style="flex:1;min-width:0;overflow:hidden"><span style="font-size:9px;color:#67718a;font-family:\'IBM Plex Mono\',monospace">MECHANISM</span><br>' +
        '<span style="font-size:12px;font-weight:500;color:#f0f4fc" title="' + escHtml(mechanism) + '">' + escHtml(mechShort) + '</span></div>' +
      '<div style="flex:none"><span style="font-size:9px;color:#67718a;font-family:\'IBM Plex Mono\',monospace">VALID.</span><br>' +
        '<span style="font-size:16px;font-weight:600;color:#5cff95">+' + valCount + '</span>' +
        '<span style="color:#ff7a7a"> -' + invalCount + '</span></div>' +
    '</div>';

    // Chemin causal tracé dans le graphe
    if (pathData && pathData.path && pathData.path.length > 0) {
      html += '<div style="margin-bottom:12px">' +
        '<div style="font-size:9px;letter-spacing:.8px;text-transform:uppercase;color:#6f7a90;font-family:\'IBM Plex Mono\',monospace;margin-bottom:6px">CAUSAL PATH DETECTED (' + pathData.path.length + ' hops)</div>';
      // Short link type labels
      var _ltShort = {causal_trigger:'trig',causal_effect:'effect',causal_indirect:'2nd',causal_historical:'hist',causal_report:'report',resonates_with:'reson.',precursor:'prec.',causal:'causal'};
      pathData.path.slice(0, 15).forEach((step, i) => {
        const stepNode = step.node;
        const stepLink = step.link;
        const stepColor = NODE_COLORS[stepNode.type] || '#888';
        const ltLabel = _ltShort[stepLink.type] || stepLink.type?.substring(0, 6) || '?';
        // Use label, fallback to truncated ID
        var nodeLabel = stepNode.label || stepNode.id;
        if (nodeLabel.length > 30) nodeLabel = nodeLabel.substring(0, 28) + '\u2026';
        html += '<div style="display:flex;align-items:center;gap:6px;padding:5px 8px;margin-bottom:3px;background:rgba(255,255,255,.03);border-radius:6px;border-left:2px solid ' + stepColor + '">' +
          '<span style="font-size:10px;color:#67718a;font-family:\'IBM Plex Mono\',monospace;flex:none;width:18px">' + (i + 1) + '.</span>' +
          '<span style="width:7px;height:7px;border-radius:50%;background:' + stepColor + ';flex:none"></span>' +
          '<span style="flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:11px;color:#f0f4fc" title="' + escHtml(stepNode.label || stepNode.id) + '">' + escHtml(nodeLabel) + '</span>' +
          '<span style="font-size:8px;color:#67718a;font-family:\'IBM Plex Mono\',monospace;flex:none">' + escHtml(ltLabel) + '</span>' +
        '</div>';
      });
      html += '</div>';
    }

    // Exemples historiques
    if (historicalExamples && historicalExamples.length > 0) {
      html += '<div style="margin-bottom:12px">' +
        '<div style="font-size:9px;letter-spacing:.8px;text-transform:uppercase;color:#6f7a90;font-family:\'IBM Plex Mono\',monospace;margin-bottom:6px">HISTORICAL EVIDENCE</div>';
      historicalExamples.slice(0, 3).forEach(ex => {
        const desc = ex.description || ex;
        const rho = ex.rho !== undefined ? ' (ρ=' + ex.rho + ')' : '';
        const lag = ex.lag_days !== undefined ? ' lag=' + ex.lag_days + 'j' : '';
        const year = ex.year || ex.promoted_at?.substring(0, 4) || '';
        html += '<div style="font-size:10px;color:#aab3c5;padding:6px 8px;background:rgba(201,160,74,.06);border-radius:4px;margin-bottom:4px;border-left:2px solid #c9a04a">' +
          (year ? '<span style="color:#c9a04a;font-family:\'IBM Plex Mono\',monospace">[' + year + ']</span> ' : '') +
          escHtml(desc) + rho + lag +
        '</div>';
      });
      html += '</div>';
    }

    // Mots-clés
    if (keywords && keywords.length > 0) {
      html += '<div style="margin-bottom:12px">' +
        '<div style="font-size:9px;letter-spacing:.8px;text-transform:uppercase;color:#6f7a90;font-family:\'IBM Plex Mono\',monospace;margin-bottom:6px">KEYWORDS</div>' +
        '<div style="display:flex;flex-wrap:wrap;gap:4px">' +
        keywords.slice(0, 8).map(k => '<span style="font-size:10px;padding:2px 6px;background:rgba(224,64,251,.15);border:1px solid rgba(224,64,251,.3);border-radius:12px;color:#e040fb">' + escHtml(k) + '</span>').join('') +
        '</div></div>';
    }

    // Boutons validation (feedback loop)
    html += '<div style="display:flex;gap:8px;padding-top:8px;border-top:1px solid rgba(255,255,255,.08)">' +
      '<button id="omega-validate-chain" class="omega-btn" style="flex:1;background:rgba(47,217,104,.18);border-color:rgba(47,217,104,.45);color:#5cff95" data-chain-id="' + escHtml(chainId) + '" data-validated="true">' +
        '✓ Validate' +
      '</button>' +
      '<button id="omega-invalidate-chain" class="omega-btn" style="flex:1;background:rgba(255,77,46,.18);border-color:rgba(255,77,46,.45);color:#ff7a7a" data-chain-id="' + escHtml(chainId) + '" data-validated="false">' +
        '✗ Invalidate' +
      '</button>' +
    '</div>' +
    '<div id="omega-chain-feedback" role="status" aria-live="polite" style="min-height:14px;margin-top:6px;font-size:10px;font-family:\'IBM Plex Mono\',monospace"></div>';

    content.innerHTML = html;
    section.style.display = 'block';

    // Bind validation buttons
    const btnVal = document.getElementById('omega-validate-chain');
    const btnInv = document.getElementById('omega-invalidate-chain');
    if (btnVal) btnVal.addEventListener('click', () => validateCausalChain(btnVal.dataset.chainId, true));
    if (btnInv) btnInv.addEventListener('click', () => validateCausalChain(btnInv.dataset.chainId, false));

    // Bind exit focus button
    const btnExit = document.getElementById('omega-exit-causal-focus');
    if (btnExit) btnExit.addEventListener('click', () => {
      clearCausalFocus();
      const propSection = document.getElementById('omega-propagation-section');
      if (propSection) propSection.style.display = 'none';
    });

    if (detail) {
      detail.innerHTML = '<div style="color:#6f7a90;font-size:12px">Causal chain: <span style="color:#e040fb">' + escHtml(node.label) + '</span></div>';
    }
  }

  function showChainFeedback(text, ok) {
    const el = document.getElementById('omega-chain-feedback');
    if (!el) return;
    el.textContent = text;
    el.style.color = ok ? '#5cff95' : '#ff7a7a';
  }

  // Envoie validation/invalidation à l'API (feedback loop). Les compteurs et la
  // confiance affichés sont ceux que renvoie l'Archiviste ; tout refus est affiché.
  async function validateCausalChain(chainId, validated) {
    const buttons = ['omega-validate-chain', 'omega-invalidate-chain']
      .map(id => document.getElementById(id)).filter(Boolean);
    buttons.forEach(b => { b.disabled = true; });
    showChainFeedback('Enregistrement…', true);
    let ok = false;
    let message;
    try {
      const resp = await fetch('/archiviste-v4/api/causal-chains/validate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ chain_id: chainId, validated: validated })
      });
      let data = {};
      try { data = await resp.json(); } catch (_) { /* reponse non JSON (proxy, page d'erreur) */ }
      if (resp.ok && data.success) {
        ok = true;
        const server = data.chain || {};
        causalChainCache[chainId] = Object.assign(causalChainCache[chainId] || {}, server);
        const node = (graphData.nodes || []).find(n => n.id === 'causal_' + chainId);
        if (node) {
          node.validation_count = server.validation_count;
          node.invalidation_count = server.invalidation_count;
          if (typeof server.confidence === 'number') node.value = server.confidence;
          node.delta = (server.validation_count || 0) - (server.invalidation_count || 0);
        }
        message = (validated ? '✓ Validation enregistrée' : '✗ Invalidation enregistrée') +
          ' (+' + (server.validation_count || 0) + ' / -' + (server.invalidation_count || 0) + ')';
      } else if (resp.status === 401 || resp.status === 403) {
        message = data.error || 'Connexion requise pour valider une chaîne';
      } else {
        message = data.error || ('Erreur ' + resp.status);
      }
    } catch (e) {
      console.error('[OMEGA] Validate chain error:', e);
      message = 'Serveur injoignable : réessayez';
    }
    // Panneau a jour (compteurs, confiance) si la chaine est toujours affichee
    const state = causalPanelState;
    if (ok && state && state.node.id === 'causal_' + chainId && selectedNode === state.node) {
      renderCausalChainPanel(state.node, state.pathData);
    } else {
      buttons.forEach(b => { b.disabled = false; });
    }
    showChainFeedback(message, ok);
  }

  function renderDetail(node) {
    const el = document.getElementById('omega-detail');
    if (!el || !node) return;

    var _isHist = node.is_historical || false;
    var _effType = (node.type === 'causal' && _isHist) ? 'causal_historical' : node.type;
    const color = NODE_COLORS[_effType] || NODE_COLORS[node.type] || '#888';
    const typeLabel = NODE_LABELS[_effType] || NODE_LABELS[node.type] || node.type;
    const deltaColor = (node.delta || 0) >= 0 ? '#5cff95' : '#ff7a7a';
    const deltaSign = (node.delta || 0) >= 0 ? '+' : '';
    const deltaDir = (node.delta || 0) >= 0 ? _t('amplification', 'amplification') : _t('damping', 'amortissement');

    // Connexions
    const links = graphData ? (graphData.links || []) : [];
    const conns = links.filter(l => {
      const sid = l.source?.id || l.source;
      const tid = l.target?.id || l.target;
      return sid === node.id || tid === node.id;
    }).map(l => {
      const sid = l.source?.id || l.source;
      const tid = l.target?.id || l.target;
      const out = sid === node.id;
      const otherId = out ? tid : sid;
      const other = (graphData.nodes || []).find(n => n.id === otherId) || { label: otherId, type: 'event' };
      const vis = getLinkVis(l);
      return {
        label: other.label || otherId,
        color: NODE_COLORS[other.type] || '#888',
        dir: out ? '\u2192' : '\u2190',
        weight: l.weight || 0,
        linkLabel: l.label || '',
        linkType: l.type || '',
        linkColor: vis.color || '#888',
        inCycle: !!l.in_cycle,
        latencyH: l.latency_h,
        halfLifeD: l.half_life_d,
      };
    });

    let html = '';

    // Header noeud
    html += '<div style="display:flex;align-items:center;gap:10px;margin-bottom:14px">' +
      '<div style="width:38px;height:38px;border-radius:10px;display:grid;place-items:center;font-size:17px;font-weight:600;color:#04101a;background:' + color + ';box-shadow:0 0 18px ' + color + '">' +
        '<span style="font-size:13px">\u25CF</span></div>' +
      '<div style="min-width:0">' +
        '<div class="omega-detail-title">' + escHtml(node.label) + '</div>' +
        '<div class="omega-detail-tag" style="background:' + color + '18;border:1px solid ' + color + '44;color:' + color + '">' +
          '<span style="width:6px;height:6px;border-radius:50%;background:' + color + '"></span> ' + typeLabel +
        '</div>' +
        (_isHist && node.historical_year
          ? '<div style="margin-top:4px;font-size:10px;color:#c9a04a;font-family:\'IBM Plex Mono\',monospace">' +
              '\u23F3 Pattern analogue detect\u00e9 \u2014 r\u00e9f\u00e9rence ' + node.historical_year +
            '</div>'
          : (node.type === 'causal' && node.source_type === 'discovered'
            ? '<div style="margin-top:4px;font-size:10px;color:#e040fb;font-family:\'IBM Plex Mono\',monospace">' +
                '\u25C6 D\u00e9tect\u00e9 par le moteur d\'intelligence</div>'
            : '')
        ) +
      '</div></div>';

    // Stats
    html += '<div style="display:flex;gap:8px;margin-bottom:14px">' +
      '<div class="omega-stat-box">' +
        '<div class="omega-stat-label">' + _t('stat_centrality', 'Centralite') + '</div>' +
        '<div class="omega-stat-val">' + Math.round((node.value || 0) * 100) + '%</div>' +
        '<div class="omega-bar"><div class="omega-bar-fill" style="width:' + Math.round((node.value || 0) * 100) + '%;background:' + color + '"></div></div>' +
      '</div>' +
      '<div class="omega-stat-box">' +
        '<div class="omega-stat-label">Delta</div>' +
        '<div class="omega-stat-val" style="color:' + deltaColor + '">' + deltaSign + ((node.delta || 0) * 100).toFixed(0) + '%</div>' +
        '<div style="font-size:10px;color:#7b8499;margin-top:4px">' + deltaDir + '</div>' +
      '</div></div>';

    // Blurb
    if (node.blurb) {
      html += '<div style="font-size:12px;color:#aab3c5;line-height:1.5;padding:10px;border-radius:10px;background:rgba(95,224,255,.05);border:1px solid rgba(95,224,255,.12);margin-bottom:14px">' +
        escHtml(node.blurb) + '</div>';
    }

    // Connexions avec type de lien
    html += '<div class="omega-section-title">' + _t('section_connections', 'CONNEXIONS') + ' \u00B7 ' + conns.length + '</div>';
    conns.forEach(c => {
      let title = escHtml(c.linkLabel || c.linkType);
      if (c.latencyH !== undefined) title += ' — latence ' + c.latencyH + 'h';
      if (c.halfLifeD !== undefined) title += ' — demi-vie ' + c.halfLifeD + 'j';
      html += '<div class="omega-conn-row">' +
        '<span class="omega-conn-dir">' + c.dir + '</span>' +
        '<span class="omega-conn-dot" style="background:' + c.color + ';box-shadow:0 0 6px ' + c.color + '"></span>' +
        '<span class="omega-conn-label" title="' + title + '">' + escHtml(c.label) + '</span>' +
        (c.inCycle ? '<span style="color:#ff00ff;font-size:11px" title="Boucle de r\u00e9troaction">\u27F3</span>' : '') +
        '<span class="omega-conn-weight" style="color:' + c.linkColor + '">' + c.weight.toFixed(2) + '</span>' +
        '</div>';
    });

    el.innerHTML = html;
  }

  // ── Brief DS_Agent ──────────────────────────────────────────────────

  function renderBrief(meta) {
    const section = document.getElementById('omega-brief-section');
    const textEl = document.getElementById('omega-brief-text');
    const timeEl = document.getElementById('omega-brief-time');
    if (!section || !textEl) return;

    const brief = meta.ds_agent_brief || '';
    if (!brief) return;

    textEl.textContent = brief;
    if (timeEl && meta.ds_agent_timestamp) {
      timeEl.textContent = '— ' + (meta.ds_agent_timestamp || '').substring(11, 16) + ' UTC';
    }
    section.style.display = 'block';
  }

  // ── Stats ───────────────────────────────────────────────────────────

  function updateStats(data) {
    const el = document.getElementById('omega-graph-stats');
    if (!el) return;
    const meta = data.meta || {};
    const riskColor = { CRITICAL: 'var(--danger)', HIGH: '#ff8a50', ELEVATED: '#ffb84c', STABLE: 'var(--accent)' };
    const risk = meta.risk_level || 'N/D';   // niveau absent : non disponible, pas « STABLE » (O0)

    // Compter les types de liens
    const linkTypes = {};
    (data.links || []).forEach(l => { linkTypes[l.type] = (linkTypes[l.type]||0)+1; });
    let ltHtml = '';
    for (const [t, c] of Object.entries(linkTypes)) {
      const vis = linkVisuals[t] || {};
      const col = vis.color || '#888';
      ltHtml += '<div style="display:flex;align-items:center;gap:4px;margin-top:2px">' +
        '<span style="width:6px;height:6px;border-radius:50%;background:' + col + '"></span>' +
        '<span>' + t + ': ' + c + '</span></div>';
    }

    // Phase 3 : Info résonance
    let resonanceHtml = '';
    if (resonanceData && resonanceData.score) {
      const amp = resonanceData.score.amplitude || 0;
      const paths = resonanceData.score.convergent_paths || 0;
      const corrCount = (resonanceData.correlations || []).length;
      if (amp > 0 || paths > 0) {
        resonanceHtml = '<div style="margin-top:8px;padding:8px;background:rgba(255,0,255,.08);border:1px solid rgba(255,0,255,.2);border-radius:6px">' +
          '<div style="font-size:9px;color:#ff00ff;font-family:\'IBM Plex Mono\',monospace;text-transform:uppercase;letter-spacing:.8px;margin-bottom:4px">R\u00c9SONANCE CROSS-DOMAINE</div>' +
          '<div style="display:flex;flex-wrap:wrap;gap:4px 12px;font-size:11px;color:#aab3c5">' +
            '<span>Ampl: <b style="color:#ff00ff">' + amp.toFixed(2) + '</b></span>' +
            '<span>Chem: <b style="color:#ff00ff">' + paths + '</b></span>' +
            '<span>Corr: <b style="color:#ff00ff">' + corrCount + '</b></span>' +
          '</div>' +
        '</div>';
      }
    }

    // Convergence nodes count
    const convCount = convergenceNodes ? convergenceNodes.size : 0;
    let convergenceHtml = '';
    if (convCount > 0) {
      convergenceHtml = '<div style="margin-top:6px;color:#ff00ff;font-size:11px">&#x2297; ' + convCount + ' noeuds en convergence</div>';
    }

    el.innerHTML =
      '<div>' + (meta.node_count || 0) + ' ' + _t('stats_nodes', 'noeuds') + ' \u00B7 ' + (meta.link_count || 0) + ' ' + _t('stats_links', 'liens') + '</div>' +
      '<div style="margin-top:6px">' + _t('stats_risk', 'Risque:') + ' <span style="color:' + (riskColor[risk] || 'var(--dim)') + ';font-weight:600">' + risk + '</span></div>' +
      ltHtml +
      (meta.cycle_count ? '<div style="margin-top:6px;color:#ff00ff;font-weight:600">\u27F3 ' + meta.cycle_count + ' ' + _t('stats_loops', 'boucle(s) d\u00e9tect\u00e9e(s)') + '</div>' : '') +
      resonanceHtml +
      convergenceHtml +
      '<div style="margin-top:4px;font-size:10px;color:#5a6378">' + (meta.generated_at || '').substring(11, 19) + ' UTC</div>';
  }

  // ── Utils ───────────────────────────────────────────────────────────

  function escHtml(s) {
    if (!s) return '';
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }

  // ── Lancement ───────────────────────────────────────────────────────
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
