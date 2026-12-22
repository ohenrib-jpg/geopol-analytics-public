/**
 * Constellation OSoME — rendu 3D du réseau de propagation, partagé entre le
 * module /osome et le panneau « Réseau OSoME » du dashboard.
 *
 * Dépendances (chargées par la page) : THREE, ForceGraph3D (3d-force-graph).
 * Les fonctions pures (échappement, catégories, cadrage) n'ont besoin de rien :
 * elles sont testées sous Node (static/js/tests/osome_constellation.test.js).
 *
 * Usage :
 *   const ctl = OsomeConstellation.mount(container, {
 *     preset: 'full' | 'panel',             // jeu de réglages (voir PRESETS) ; les options ci-dessous le surchargent
 *     t: (key, fallback) => ...,            // i18n (optionnel)
 *     onNodeClick: (node, ev, ctl) => {},   // clic sur un nœud
 *     onBackgroundClick: () => {},
 *     autoRotate: true,                     // lente rotation quand on n'interagit pas
 *   });
 *   ctl.setData(graphData, { preservePositions: true });
 *   ctl.fit(700);                           // recentre la caméra sur le nuage
 *   ctl.destroy();
 *
 * Pourquoi des préréglages : un réseau de propagation est fait d'environ 200 petites
 * cascades sans lien entre elles. Sans rappel vers le centre, la répulsion les disperse
 * indéfiniment : le nuage dépasse le cadre de la caméra et le graphe « disparaît ».
 * Le module et le dashboard utilisent donc les mêmes forces (rappel central, répulsion
 * modérée) ; seuls la taille des nœuds et la caméra diffèrent selon le panneau.
 */
(function (global) {
  'use strict';

  // ── Préréglages ────────────────────────────────────────────────────────────
  const PRESETS = {
    // Petit panneau du dashboard : nœuds plus gros pour rester lisibles de loin
    panel: {
      gravity: 0.08, charge: -40, linkDistance: 26, nodeScale: 3.2,
      linkOpacity: 0.9, linkMinWidth: 0.8, fitPadding: 0.10, cameraDistance: 300, cooldownTime: 9000
    },
    // Page /osome (pleine page)
    full: {
      gravity: 0.06, charge: -40, linkDistance: 26, nodeScale: 2.6,
      linkOpacity: 0.85, linkMinWidth: 0.7, fitPadding: 0.10, cameraDistance: 400, cooldownTime: 9000
    }
  };

  // ── Catégories de sources ──────────────────────────────────────────────────
  const CAT_COLORS = {
    thinktank: '#1f77b4', media: '#ff7f0e', social: '#2ca02c',
    forum: '#d62728', video: '#9467bd', unknown: '#64748b'
  };

  // Mots entiers (jamais des sous-chaînes : « rand » ne reconnaît plus « grande », « gab » plus « gabon »).
  // Ordre de test : les plateformes sociales d'abord, pour que « Mastodon - World News » reste du social.
  const CATEGORY_TOKENS = [
    ['social', 'twitter x mastodon bluesky facebook instagram linkedin telegram vkontakte vk nitter weibo gab'],
    ['forum', 'reddit hackernews forum discourse 4chan'],
    ['video', 'youtube dailymotion twitch tiktok video rumble invidious'],
    ['thinktank', 'brookings carnegie rand chatham ecfr montaigne think thinktank institute atlantic'],
    ['media', 'news journal bbc cnn reuters afp lemonde figaro liberation france24 media']
  ].map(function (c) { return [c[0], new Set(c[1].split(' '))]; });

  function getCategory(src) {
    const tokens = String(src || '').toLowerCase().split(/[^a-z0-9à-ÿ]+/).filter(Boolean);
    for (let i = 0; i < CATEGORY_TOKENS.length; i++) {
      const set = CATEGORY_TOKENS[i][1];
      for (let j = 0; j < tokens.length; j++) if (set.has(tokens[j])) return CATEGORY_TOKENS[i][0];
    }
    return 'unknown';
  }

  function nodeColor(d) {
    return CAT_COLORS[getCategory(d._platform || d.source)] || CAT_COLORS.unknown;
  }

  // Rôle d'un nœud dans la propagation : graine → relais → récepteur
  function roleOf(n) {
    const inD = n.in_degree || 0;
    const outD = n.out_degree || 0;
    if (outD > 0 && inD === 0) return 'seed';
    if (outD > 0 && inD > 0) return 'relay';
    if (inD > 0) return 'leaf';
    return 'isolated';
  }

  // ── Confiance d'un lien (audit OSoME, A7) ───────────────────────────────────
  // La confiance d'un lien est la similarité entre le post et son origine : 0,7 × mots communs + 0,3 × entités nommées
  // (voir propagation_detector.py). Sous 0,50 elle repose surtout sur des entités partagées : le lien est à lire avec prudence.
  const CONFIDENCE_BANDS = { high: 0.70, medium: 0.50 };

  function confidenceBand(value) {
    if (value == null || value === '') return 'unknown';
    const x = Number(value);
    if (!isFinite(x)) return 'unknown';
    return x >= CONFIDENCE_BANDS.high ? 'high' : x >= CONFIDENCE_BANDS.medium ? 'medium' : 'low';
  }

  // Opacité du trait selon la bande : un lien fragile s'efface sans disparaître
  const BAND_ALPHA = { high: 1, medium: 0.7, low: 0.35, unknown: 0.7 };

  function hexToRgba(hex, alpha) {
    const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || ''));
    if (!m) return hex;
    const n = parseInt(m[1], 16);
    return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + alpha + ')';
  }

  // ── Recherche, comptes et cascades (fonctions pures, utilisées par la navigation et le tableau accessible) ──
  function plain(s) {
    return String(s == null ? '' : s).normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  }

  function endId(x) { return x && typeof x === 'object' ? x.id : x; }

  /** Auteurs correspondant à une recherche (≥ 2 caractères) : préfixe d'abord, puis contient, puis titre ou identifiant.
   *  Un auteur n'apparaît qu'une fois (avec son nombre de posts) ; son nœud le plus connecté sert de cible. */
  function searchNodes(nodes, query, limit) {
    const q = plain(query).trim();
    if (q.length < 2) return [];
    const best = new Map();
    (nodes || []).forEach(function (n) {
      const author = plain(n.author), title = plain(n.title), id = plain(n.id);
      const rank = author.indexOf(q) === 0 ? 0 : author.indexOf(q) > 0 ? 1 : title.indexOf(q) >= 0 ? 2 : id.indexOf(q) >= 0 ? 3 : -1;
      if (rank < 0) return;
      const key = plain(n.author) || String(n.id);
      const deg = (n.in_degree || 0) + (n.out_degree || 0);
      const cur = best.get(key);
      if (!cur) best.set(key, { id: n.id, author: n.author || String(n.id), platform: n._platform || n.source || '', role: n._role || roleOf(n), degree: deg, posts: 1, rank: rank });
      else {
        cur.posts += 1;
        if (rank < cur.rank || (rank === cur.rank && deg > cur.degree)) Object.assign(cur, { id: n.id, degree: deg, rank: rank });
      }
    });
    return Array.from(best.values()).sort(function (a, b) { return a.rank - b.rank || b.degree - a.degree || b.posts - a.posts; }).slice(0, limit || 8);
  }

  /** Nombre de nœuds par catégorie de source. */
  function categoryCounts(nodes) {
    const out = {};
    (nodes || []).forEach(function (n) {
      const c = getCategory(n._platform || n.source || n.platform);
      out[c] = (out[c] || 0) + 1;
    });
    return out;
  }

  /** Principales cascades : composantes connexes, de la plus grande à la plus petite. Pour chacune : l'origine (nœud sans
   *  parent le plus diffusé), sa taille, sa profondeur (plus long chemin orienté depuis l'origine) et ses catégories de sources.
   *  C'est l'alternative textuelle du graphe 3D (tableau). */
  function topCascades(nodes, edges, limit) {
    const byId = new Map();
    (nodes || []).forEach(function (n) { byId.set(n.id, n); });
    const parent = new Map();
    const find = function (x) {
      while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); }
      return x;
    };
    byId.forEach(function (_n, id) { parent.set(id, id); });
    const children = new Map();
    (edges || []).forEach(function (e) {
      const a = endId(e.source != null ? e.source : e.from), b = endId(e.target != null ? e.target : e.to);
      if (!byId.has(a) || !byId.has(b)) return;
      parent.set(find(a), find(b));
      if (!children.has(a)) children.set(a, []);
      children.get(a).push(b);
    });
    const groups = new Map();
    byId.forEach(function (n, id) {
      const r = find(id);
      if (!groups.has(r)) groups.set(r, []);
      groups.get(r).push(n);
    });
    const out = [];
    groups.forEach(function (members) {
      if (members.length < 2) return;                                   // un nœud isolé n'est pas une cascade
      const roots = members.filter(function (n) { return (n.out_degree || 0) > 0 && !(n.in_degree || 0); });
      const pool = roots.length ? roots : members;
      const seed = pool.slice().sort(function (a, b) { return (b.out_degree || 0) - (a.out_degree || 0) || (b.engagement || 0) - (a.engagement || 0); })[0];
      let depth = 0, frontier = [seed.id];
      const seen = new Set(frontier);
      while (frontier.length && depth < 12) {
        const next = [];
        frontier.forEach(function (id) { (children.get(id) || []).forEach(function (c) { if (!seen.has(c)) { seen.add(c); next.push(c); } }); });
        if (!next.length) break;
        frontier = next; depth++;
      }
      const cats = {};
      members.forEach(function (n) { const c = getCategory(n._platform || n.source); cats[c] = (cats[c] || 0) + 1; });
      out.push({ seed: { id: seed.id, author: seed.author || String(seed.id), platform: seed._platform || seed.source || '' },
                 size: members.length, depth: depth, categories: cats });
    });
    return out.sort(function (a, b) { return b.size - a.size || b.depth - a.depth; }).slice(0, limit || 10);
  }

  /** Un nœud est affiché si sa catégorie n'est pas masquée. */
  function nodeVisible(node, hiddenCategories) {
    return !hiddenCategories || !hiddenCategories.has(getCategory(node._platform || node.source || node.platform));
  }

  /** Un lien est affiché si ses deux extrémités le sont et si sa confiance atteint le minimum demandé (un lien sans confiance connue reste). */
  function linkVisible(link, hiddenCategories, minConfidence) {
    const a = link.source, b = link.target;
    if (a && typeof a === 'object' && !nodeVisible(a, hiddenCategories)) return false;
    if (b && typeof b === 'object' && !nodeVisible(b, hiddenCategories)) return false;
    if (minConfidence > 0 && link.confidence != null && Number(link.confidence) < minConfidence) return false;
    return true;
  }

  // ── Sécurité : le texte des posts vient de réseaux sociaux, il n'est pas fiable ──
  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  /** Lien affichable : seulement http(s) absolu (jamais javascript:, data:…). Sinon ''. */
  function safeUrl(u) {
    const s = String(u == null ? '' : u).trim();
    return /^https?:\/\/[^\s"'<>]+$/i.test(s) ? s : '';
  }

  // ── Cadrage de la caméra (fonction pure) ───────────────────────────────────
  /**
   * Centre et distance de caméra pour voir un nuage de points.
   * Le centre est la médiane (et non (0,0,0)) ; le rayon est un percentile (quelques nœuds
   * éloignés ne dictent pas la distance) ; la distance est bornée.
   *   points : [[x, y, z], …]  ·  opts : { fov (degrés), aspect, padding (fraction),
   *   percentile (0–1), minDistance, maxDistance }
   * Renvoie { center: {x,y,z}, radius, distance } ou null s'il n'y a aucun point valide.
   */
  function computeFit(points, opts) {
    opts = opts || {};
    const pts = (points || []).filter(function (p) { return p && isFinite(p[0]) && isFinite(p[1]) && isFinite(p[2]); });
    if (!pts.length) return null;
    const median = function (k) {
      const v = pts.map(function (p) { return p[k]; }).sort(function (a, b) { return a - b; });
      const m = v.length >> 1;
      return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
    };
    const c = { x: median(0), y: median(1), z: median(2) };
    const radii = pts.map(function (p) { return Math.hypot(p[0] - c.x, p[1] - c.y, p[2] - c.z); }).sort(function (a, b) { return a - b; });
    const pct = opts.percentile != null ? opts.percentile : 0.98;
    const radius = (pts.length < 20 ? radii[radii.length - 1] : radii[Math.min(radii.length - 1, Math.floor(pct * radii.length))]) || 1;
    const fov = (opts.fov || 40) * Math.PI / 180;
    const aspect = opts.aspect || 1.6;
    // demi-angle limitant : la hauteur ou la largeur, selon le format du cadre
    const half = Math.min(fov / 2, Math.atan(Math.tan(fov / 2) * aspect));
    const pad = opts.padding != null ? opts.padding : 0.1;
    let distance = (radius * (1 + pad)) / Math.sin(half);
    distance = Math.max(opts.minDistance || 60, Math.min(opts.maxDistance || 4000, distance));
    return { center: c, radius: radius, distance: distance };
  }

  // ── Textures (mises en cache, bornées) ─────────────────────────────────────
  const _glowTexCache = {};
  function getGlowTexture(color) {
    if (_glowTexCache[color]) return _glowTexCache[color];
    const size = 128;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = size;
    const ctx = canvas.getContext('2d');
    const gradient = ctx.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
    gradient.addColorStop(0, color);
    gradient.addColorStop(0.15, color + 'cc');
    gradient.addColorStop(0.4, color + '44');
    gradient.addColorStop(1, 'transparent');
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, size, size);
    const tex = new THREE.CanvasTexture(canvas);
    tex.needsUpdate = true;
    _glowTexCache[color] = tex;
    return tex;
  }

  let _textTexCache = {};
  let _textTexCount = 0;
  const TEXT_TEX_MAX = 400;
  function makeTextTexture(text, color) {
    const key = color + '|' + text;
    if (_textTexCache[key]) return _textTexCache[key];
    if (_textTexCount >= TEXT_TEX_MAX) {                 // cache borné : on libère tout plutôt que de grossir sans fin
      Object.keys(_textTexCache).forEach(function (k) { _textTexCache[k].dispose(); });
      _textTexCache = {}; _textTexCount = 0;
    }
    const canvas = document.createElement('canvas');
    canvas.width = 256; canvas.height = 64;
    const ctx = canvas.getContext('2d');
    ctx.font = 'bold 22px monospace';
    ctx.fillStyle = color || '#ffffff';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text.substring(0, 20), 128, 32);
    const tex = new THREE.CanvasTexture(canvas);
    tex.needsUpdate = true;
    _textTexCache[key] = tex;
    _textTexCount++;
    return tex;
  }

  // ── Construction du nœud 3D (halo, graine, relais, étiquette) ──────────────
  // Chaque matériau mémorise son opacité de base (`__base`) : l'atténuation d'une cascade
  // sélectionnée s'en déduit, et la désélection la restaure exactement.
  function buildNodeObject(n, scale) {
    scale = scale || 1;
    const deg = (n.in_degree || 0) + (n.out_degree || 0);
    const color = nodeColor(n);
    const group = new THREE.Group();

    let glowSize;
    if (n._role === 'seed') glowSize = Math.max(6, Math.sqrt(deg) * 1.8 + 5);
    else if (n._role === 'relay') glowSize = Math.max(3, Math.sqrt(deg) * 0.8 + 2);
    else if (n._role === 'leaf') glowSize = 2;
    else glowSize = 1.4;
    glowSize *= scale;

    const sprite = function (hex, opacity, size, pulse) {
      const mat = new THREE.SpriteMaterial({
        map: getGlowTexture(hex),
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        transparent: true,
        opacity: opacity
      });
      mat.__base = opacity;
      const s = new THREE.Sprite(mat);
      s.scale.set(size, size, 1);
      if (pulse) s.__baseScale = size;
      return s;
    };

    group.add(sprite(color, 1, glowSize, true));

    if (n._role === 'seed') {
      group.add(sprite('#64f0c8', 0.3, glowSize * 1.8, true));       // halo externe diffus
      group.add(sprite('#ffffff', 0.7, glowSize * 0.35, false));     // point central
      const ringMat = new THREE.MeshBasicMaterial({ color: 0x64f0c8, transparent: true, opacity: 0.45 });
      ringMat.__base = 0.45;
      group.add(new THREE.Mesh(new THREE.TorusGeometry(glowSize * 0.35, 0.1, 8, 32), ringMat));   // anneau
    }
    if (n._role === 'relay') {
      group.add(sprite('#ffffff', 0.4, glowSize * 0.25, false));     // petit point central
    }

    // Étiquette pour les graines et les relais importants
    if (n._role === 'seed' || (n._role === 'relay' && deg >= 3)) {
      const label = (n.author || n._platform || '?').substring(0, 18);
      const labelMat = new THREE.SpriteMaterial({
        map: makeTextTexture(label, n._role === 'seed' ? '#64f0c8' : '#c8d6e5'),
        transparent: true, depthWrite: false
      });
      labelMat.__base = 1;
      const labelSprite = new THREE.Sprite(labelMat);
      labelSprite.scale.set(16 * scale, 4 * scale, 1);
      labelSprite.position.y = glowSize * 0.6 + 3 * scale;
      group.add(labelSprite);
    }

    group.__pulse = (n._role === 'seed');
    group.__nodeRole = n._role;
    return group;
  }

  function clock() { return performance.now(); }

  // ── Montage ────────────────────────────────────────────────────────────────
  function mount(container, userOpts) {
    userOpts = userOpts || {};
    const opts = Object.assign({}, PRESETS[userOpts.preset || 'full'] || PRESETS.full, userOpts);
    const t = opts.t || function (key, fallback) { return fallback || key; };

    let graph = null;
    let graphData = null;
    let adjacency = null;        // id -> voisins, pour tracer une cascade
    let cascade = null;          // Set d'ids de la cascade mise en évidence
    let fadeDirty = false;       // l'opacité des nœuds doit rejoindre sa cible
    let running = true;
    let loopToken = 0;           // identifie la boucle d'animation active (une seule à la fois)
    let lastInteraction = 0;     // horodatage de la dernière action utilisateur
    let fitTimer = null;         // premier cadrage différé (le cadrage final a lieu à l'arrêt de la simulation)
    let cameraTimer = null;      // approche initiale de la caméra
    let resizeObserver = null;
    let clusterTicks = 0;        // âge de la force de regroupement (remis à zéro à chaque chargement)
    let hiddenCats = new Set();  // catégories de sources masquées (légende cliquable)
    let minConfidence = 0;       // les liens moins fiables sont masqués
    const reduced = typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let motion = opts.motion !== undefined ? !!opts.motion : !reduced;   // rotation, particules, pulsation (A6 : réduire les animations)

    function buildAdjacency(links) {
      const adj = new Map();
      const add = function (a, b) { if (!adj.has(a)) adj.set(a, []); adj.get(a).push(b); };
      links.forEach(function (l) {
        const s = l.source && l.source.id !== undefined ? l.source.id : l.source;
        const d = l.target && l.target.id !== undefined ? l.target.id : l.target;
        add(s, d); add(d, s);
      });
      return adj;
    }

    // Parcours en largeur : tous les nœuds reliés à un nœud de départ
    function traceCascade(startId, maxDepth) {
      if (!adjacency) return new Set([startId]);
      maxDepth = maxDepth || 8;
      const visited = new Set([startId]);
      let frontier = [startId];
      for (let depth = 0; depth < maxDepth && frontier.length; depth++) {
        const next = [];
        frontier.forEach(function (id) {
          (adjacency.get(id) || []).forEach(function (nb) {
            if (!visited.has(nb)) { visited.add(nb); next.push(nb); }
          });
        });
        frontier = next;
      }
      return visited;
    }

    function size() {
      return {
        w: container.clientWidth || Math.max(300, window.innerWidth - 360),
        h: container.clientHeight || Math.max(300, window.innerHeight - 80)
      };
    }

    // Cadrage : centre sur le nuage, distance déduite de son rayon (voir computeFit)
    function fit(ms) {
      if (!graph) return false;
      const nodes = graph.graphData().nodes;
      let pool = nodes.filter(function (n) { return n._role !== 'isolated'; });
      if (pool.length < 10) pool = nodes;                  // peu de liens : on cadre tout
      const cam = graph.camera();
      const sz = size();
      const fitted = computeFit(pool.map(function (n) { return [n.x, n.y, n.z]; }), {
        fov: cam.fov, aspect: sz.w / Math.max(1, sz.h), padding: opts.fitPadding
      });
      if (!fitted) return false;
      const controls = graph.controls && graph.controls();
      const target = (controls && controls.target) || { x: 0, y: 0, z: 0 };
      // On garde la direction de vue actuelle (la rotation automatique ne saute pas)
      let dx = cam.position.x - target.x, dy = cam.position.y - target.y, dz = cam.position.z - target.z;
      const len = Math.hypot(dx, dy, dz) || 1;
      dx /= len; dy /= len; dz /= len;
      const c = fitted.center;
      graph.cameraPosition(
        { x: c.x + dx * fitted.distance, y: c.y + dy * fitted.distance, z: c.z + dz * fitted.distance },
        c, ms == null ? 700 : ms);
      return true;
    }

    function particleCount(l) { return motion ? ((l.virality || 0) > 0.5 ? 2 : 1) : 0; }

    function build() {
      container.innerHTML = '';
      const g = ForceGraph3D()(container);
      const sz = size();
      g.backgroundColor(opts.backgroundColor || '#040508');
      g.width(sz.w);
      g.height(sz.h);

      g.nodeThreeObject(function (n) { return buildNodeObject(n, opts.nodeScale); });
      g.nodeThreeObjectExtend(false);
      // Le texte affiché vient de réseaux sociaux : 3d-force-graph l'insère comme HTML, donc on l'échappe
      g.nodeLabel(function (n) {
        const deg = (n.in_degree || 0) + (n.out_degree || 0);
        return escapeHtml((n._role || '') + ' | ' + (n._platform || '?') + ' | ' + (n.author || '') + ' | ' +
          t('osome.metrics_links', 'Liens') + ': ' + deg);
      });

      const linkCat = function (l) {
        const src = typeof l.source === 'object' ? l.source : null;
        return CAT_COLORS[src ? getCategory(src._platform || src.source || '') : 'unknown'] || CAT_COLORS.unknown;
      };
      // Le trait garde la couleur de la source d'origine ; son opacité dit la confiance du lien (A7)
      g.linkColor(function (l) { return hexToRgba(linkCat(l), BAND_ALPHA[confidenceBand(l.confidence)]); });
      g.linkLabel(function (l) {
        if (l.confidence == null) return '';
        const band = confidenceBand(l.confidence);
        const names = { high: t('osome.conf_high', 'forte'), medium: t('osome.conf_medium', 'moyenne'), low: t('osome.conf_low', 'faible') };
        return escapeHtml(t('osome.link_confidence', 'Similarité {0} : confiance {1}').replace('{0}', Number(l.confidence).toFixed(2)).replace('{1}', names[band] || ''));
      });
      g.nodeVisibility(function (n) { return nodeVisible(n, hiddenCats); });
      g.linkVisibility(function (l) { return linkVisible(l, hiddenCats, minConfidence); });
      // La viralité n'est pas bornée (jusqu'à plus de 400 dans les données) : prise telle quelle
      // comme largeur, elle dessinait des rubans géants. Échelle logarithmique bornée.
      const minW = opts.linkMinWidth != null ? opts.linkMinWidth : 0.3;
      g.linkWidth(function (l) { return Math.min(2.5 + minW, minW + Math.log1p(Math.max(0, l.virality || l.value || 0)) * 0.45); });
      g.linkCurvature(0.15);
      g.linkDirectionalArrowLength(3);
      g.linkDirectionalArrowRelPos(1);
      g.linkDirectionalParticles(particleCount);
      g.linkDirectionalParticleSpeed(0.004);
      g.linkDirectionalParticleWidth(1.5);
      g.linkDirectionalParticleColor(linkCat);
      g.linkOpacity(opts.linkOpacity != null ? opts.linkOpacity : 0.6);

      // La simulation s'arrête d'elle-même ; on recadre alors la caméra sur le nuage définitif
      g.cooldownTime(opts.cooldownTime || 9000);
      g.onEngineStop(function () {
        if (clock() - lastInteraction > 2500) fit(700);
      });

      g.onNodeClick(function (node, ev) {
        lastInteraction = performance.now();
        if (opts.onNodeClick) opts.onNodeClick(node, ev, ctl);
      });
      g.onBackgroundClick(function () {
        if (cascade) { cascade = null; fadeDirty = true; }
        if (opts.onBackgroundClick) opts.onBackgroundClick();
      });

      return g;
    }

    function applyForces() {
      graph.d3Force('charge').strength(opts.charge != null ? opts.charge : -60);
      graph.d3Force('link').distance(opts.linkDistance != null ? opts.linkDistance : 35);

      // Rappel vers le centre. Un réseau de propagation est fait de nombreuses petites cascades
      // sans lien entre elles : sans cette force la répulsion les disperse sans fin, le nuage
      // dépasse le cadre de la caméra et le centre reste vide.
      if (opts.gravity) {
        graph.d3Force('gravity', function (alpha) {
          const k = opts.gravity * alpha, nodes = graph.graphData().nodes;
          for (let i = 0; i < nodes.length; i++) {
            const nd = nodes[i];
            nd.vx = (nd.vx || 0) - (nd.x || 0) * k;
            nd.vy = (nd.vy || 0) - (nd.y || 0) * k;
            nd.vz = (nd.vz || 0) - (nd.z || 0) * k;
          }
        });
      }

      // Regroupement léger par catégorie (galaxies). Proportionnel à `alpha` : il s'éteint avec la
      // simulation (constant, il faisait imploser le graphe en quelques îlots) et son âge est remis
      // à zéro à chaque chargement de données.
      graph.d3Force('cluster', function (alpha) {
        clusterTicks++;
        if (clusterTicks < 40) return;
        const k = 0.02 * alpha;
        const nodes = graph.graphData().nodes;
        const centroids = {};
        for (let i = 0; i < nodes.length; i++) {
          const cat = getCategory(nodes[i]._platform || '');
          const c = centroids[cat] || (centroids[cat] = { x: 0, y: 0, z: 0, count: 0 });
          c.x += nodes[i].x || 0; c.y += nodes[i].y || 0; c.z += nodes[i].z || 0; c.count++;
        }
        Object.keys(centroids).forEach(function (key) {
          const c = centroids[key];
          c.x /= c.count; c.y /= c.count; c.z /= c.count;
        });
        for (let j = 0; j < nodes.length; j++) {
          const nd = nodes[j];
          const ctr = centroids[getCategory(nd._platform || '')];
          if (!ctr || ctr.count < 3) continue;
          nd.vx = (nd.vx || 0) + (ctr.x - (nd.x || 0)) * k;
          nd.vy = (nd.vy || 0) + (ctr.y - (nd.y || 0)) * k;
          nd.vz = (nd.vz || 0) + (ctr.z - (nd.z || 0)) * k;
        }
      });
    }

    // Animation : pulsation des graines, atténuation hors cascade, rotation lente
    function startAnimation() {
      const token = ++loopToken;
      (function frame() {
        if (!running || token !== loopToken) return;   // détruit, vidé ou remplacé
        requestAnimationFrame(frame);
        animateFrame();
      })();
    }

    function animateFrame() {
      if (!graph) return;
      // Onglet masqué ou panneau caché (display:none) : rien à animer
      if (document.hidden || !container.offsetParent) return;

      const now = performance.now();
      const time = now * 0.001;
      const gd = graph.graphData();
      if (!gd || !gd.nodes) return;
      const hasCascade = cascade && cascade.size > 0;
      let settled = true;

      for (let i = 0; i < gd.nodes.length; i++) {
        const n = gd.nodes[i];
        if (!n.__threeObj) continue;
        const group = n.__threeObj;
        const children = group.children;

        // Opacité : cible = opacité de base, divisée par 12 hors de la cascade sélectionnée
        if (fadeDirty) {
          const factor = hasCascade && !cascade.has(n.id) ? 0.08 : 1;
          for (let d = 0; d < children.length; d++) {
            const m = children[d].material;
            if (!m || m.__base === undefined) continue;
            const target = m.__base * factor;
            if (Math.abs(m.opacity - target) > 0.01) { m.opacity += (target - m.opacity) * 0.15; settled = false; }
            else m.opacity = target;
          }
        }

        if (hasCascade && !cascade.has(n.id)) continue;
        if (!group.__pulse || !motion) continue;
        for (let j = 0; j < children.length; j++) {
          if (children[j].__baseScale) {
            const p = 1.0 + Math.sin(time * 1.5 + i * 0.7) * 0.1;
            const s = children[j].__baseScale * p;
            children[j].scale.set(s, s, 1);
          }
        }
      }
      if (fadeDirty && settled) fadeDirty = false;

      // Rotation lente autour du centre quand personne ne touche au graphe
      if (opts.autoRotate && motion && now - lastInteraction > 4000) {
        const cam = graph.camera();
        const target = (graph.controls() && graph.controls().target) || { x: 0, y: 0, z: 0 };
        const a = 0.0007;
        const x = cam.position.x - target.x, z = cam.position.z - target.z;
        cam.position.x = target.x + x * Math.cos(a) - z * Math.sin(a);
        cam.position.z = target.z + x * Math.sin(a) + z * Math.cos(a);
      }
    }

    // Les interactions manuelles suspendent la rotation automatique et le recadrage
    ['pointerdown', 'wheel', 'touchstart'].forEach(function (evt) {
      container.addEventListener(evt, function () { lastInteraction = performance.now(); }, { passive: true });
    });

    // Suit la taille du panneau (le dashboard le masque/affiche au changement d'onglet)
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(function () {
        if (!graph || !container.clientWidth || !container.clientHeight) return;
        const sz = size();
        graph.width(sz.w);
        graph.height(sz.h);
      });
      resizeObserver.observe(container);
    }

    /**
     * Charge (ou recharge) un graphe { nodes, edges|links }.
     * preservePositions : les nœuds déjà présents gardent leur place (rafraîchissement
     * en direct : le réseau « respire » au lieu de repartir de zéro).
     */
    function setData(gd, options) {
      options = options || {};
      const previous = new Map();
      if (options.preservePositions && graph) {
        graph.graphData().nodes.forEach(function (n) { previous.set(n.id, n); });
      }

      const nodes = (gd.nodes || []).map(function (d) {
        // Copier source → _platform AVANT ForceGraph3D (qui écrase .source pour les liens)
        const n = Object.assign({}, d, { _platform: d.source || d.platform || '' });
        n._role = roleOf(n);
        const old = previous.get(n.id);
        if (old) {
          n.x = old.x; n.y = old.y; n.z = old.z;
          n.vx = old.vx; n.vy = old.vy; n.vz = old.vz;
        }
        return n;
      });
      const links = (gd.edges || gd.links || []).map(function (d) {
        return Object.assign({}, d, {
          source: d.source != null ? d.source : d.from,
          target: d.target != null ? d.target : d.to
        });
      });

      graphData = { nodes: nodes, links: links };
      adjacency = buildAdjacency(links);
      cascade = null;
      fadeDirty = false;
      if (!nodes.length) return false;

      const fresh = !graph;
      if (fresh) {
        graph = build();
        applyForces();
      }
      clusterTicks = 0;
      graph.graphData({ nodes: nodes, links: links });   // données en dernier

      if (fresh) {
        lastInteraction = performance.now();
        if (cameraTimer) clearTimeout(cameraTimer);
        cameraTimer = setTimeout(function () {
          cameraTimer = null;
          if (graph) graph.cameraPosition({ x: 0, y: 0, z: opts.cameraDistance || 400 }, { x: 0, y: 0, z: 0 }, 1200);
        }, 600);
        startAnimation();
      }
      // Premier cadrage rapide (on voit le graphe tout de suite) ; le cadrage définitif a lieu
      // à l'arrêt de la simulation (onEngineStop).
      if (fresh || !options.preservePositions) {
        if (fitTimer) clearTimeout(fitTimer);
        fitTimer = setTimeout(function () {
          fitTimer = null;
          if (graph && clock() - lastInteraction > 2500) fit(900);
        }, 2200);
      }
      return true;
    }

    function clear() {
      if (fitTimer) { clearTimeout(fitTimer); fitTimer = null; }
      if (cameraTimer) { clearTimeout(cameraTimer); cameraTimer = null; }
      loopToken++;     // arrête la boucle d'animation en cours
      const g = graph;
      graph = null;
      graphData = null;
      adjacency = null;
      cascade = null;
      fadeDirty = false;
      // Libère le contexte WebGL : sans cela chaque cycle vide ou en erreur en laissait un ouvert
      if (g && typeof g._destructor === 'function') {
        try { g._destructor(); } catch (e) { /* déjà libéré */ }
      }
      container.innerHTML = '';
    }

    function destroy() {
      running = false;
      if (resizeObserver) resizeObserver.disconnect();
      clear();
    }

    const ctl = {
      setData: setData,
      clear: clear,
      destroy: destroy,
      fit: fit,
      hasGraph: function () { return !!graph; },
      // Met en évidence (ou retire) la cascade issue d'un nœud ; renvoie le Set, ou null
      toggleCascade: function (nodeId) {
        cascade = (cascade && cascade.has(nodeId)) ? null : traceCascade(nodeId);
        fadeDirty = true;
        return cascade;
      },
      clearCascade: function () { cascade = null; fadeDirty = true; },
      get graph() { return graph; },

      // ── Navigation (A4) ──
      // Légende cliquable : masque ou montre une catégorie de sources ; renvoie l'ensemble des catégories masquées
      toggleCategory: function (cat) {
        if (hiddenCats.has(cat)) hiddenCats.delete(cat); else hiddenCats.add(cat);
        if (graph) graph.refresh();
        return new Set(hiddenCats);
      },
      hiddenCategories: function () { return new Set(hiddenCats); },
      // Confiance minimale des liens affichés (0 : tous)
      setMinConfidence: function (value) {
        minConfidence = Math.max(0, Number(value) || 0);
        if (graph) graph.refresh();
      },
      search: function (query, limit) { return searchNodes(graphData && graphData.nodes, query, limit); },
      categoryCounts: function () { return categoryCounts(graphData && graphData.nodes); },
      cascades: function (limit) { return topCascades(graphData && graphData.nodes, graphData && graphData.links, limit); },
      // Amène la caméra près d'un nœud et met en évidence sa cascade ; renvoie le nœud, ou null
      focusNode: function (nodeId, ms) {
        if (!graph) return null;
        const n = graph.graphData().nodes.filter(function (x) { return x.id === nodeId; })[0];
        if (!n || !isFinite(n.x)) return null;
        lastInteraction = performance.now();
        const cam = graph.camera();
        let dx = cam.position.x - n.x, dy = cam.position.y - n.y, dz = cam.position.z - n.z;
        const len = Math.hypot(dx, dy, dz) || 1;
        const dist = 90;
        graph.cameraPosition({ x: n.x + dx / len * dist, y: n.y + dy / len * dist, z: n.z + dz / len * dist }, { x: n.x, y: n.y, z: n.z }, ms == null ? 800 : ms);
        cascade = traceCascade(n.id);
        fadeDirty = true;
        return n;
      },

      // ── Animations (A6) : rotation lente, pulsation des origines et particules ──
      setMotion: function (on) {
        motion = !!on;
        if (graph) graph.linkDirectionalParticles(particleCount);
        fadeDirty = true;
      },
      motion: function () { return motion; }
    };
    return ctl;
  }

  const api = {
    PRESETS: PRESETS,
    CAT_COLORS: CAT_COLORS,
    getCategory: getCategory,
    nodeColor: nodeColor,
    roleOf: roleOf,
    escapeHtml: escapeHtml,
    safeUrl: safeUrl,
    computeFit: computeFit,
    confidenceBand: confidenceBand,
    CONFIDENCE_BANDS: CONFIDENCE_BANDS,
    hexToRgba: hexToRgba,
    searchNodes: searchNodes,
    categoryCounts: categoryCounts,
    topCascades: topCascades,
    nodeVisible: nodeVisible,
    linkVisible: linkVisible,
    mount: mount
  };
  global.OsomeConstellation = api;
  if (typeof module === 'object' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
