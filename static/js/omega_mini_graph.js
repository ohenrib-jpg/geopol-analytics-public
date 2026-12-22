/**
 * OMEGA Mini-Graph — Canvas 2D force-directed preview
 * Compact visualization of the OMEGA causal network for the dashboard.
 * Pure JS force simulation + native Canvas 2D rendering (no D3 dependency).
 */
(function () {
  'use strict';

  var NODE_COLORS = {
    event:     '#ff4d2e',
    media:     '#8b6dff',
    market:    '#2fd968',
    finance:   '#ffc107',
    logistics: '#00d4ff',
    demand:    '#ff6b9d',
    resonance: '#00ffaa',
    causal:    '#e040fb',
    causal_historical: '#c9a04a'
  };
  var DEFAULT_COLOR = '#888';

  /* ── Minimal force simulation ─────────────────────────────── */
  function ForceLayout(nodes, links, w, h) {
    this.nodes = nodes;
    this.links = links;
    this.w = w;
    this.h = h;
    this.alpha = 1.0;
    this.alphaDecay = 0.06;
    this.velocityDecay = 0.5;

    // Build adjacency (link indices by source/target id)
    var idMap = {};
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      n.x = w / 2 + (Math.random() - 0.5) * w * 0.6;
      n.y = h / 2 + (Math.random() - 0.5) * h * 0.6;
      n.vx = 0;
      n.vy = 0;
      idMap[n.id] = i;
    }
    // Resolve link source/target to node refs
    for (var j = 0; j < links.length; j++) {
      var lk = links[j];
      lk._si = idMap[typeof lk.source === 'object' ? lk.source.id : lk.source];
      lk._ti = idMap[typeof lk.target === 'object' ? lk.target.id : lk.target];
      lk.source = lk._si !== undefined ? nodes[lk._si] : lk.source;
      lk.target = lk._ti !== undefined ? nodes[lk._ti] : lk.target;
    }
  }

  ForceLayout.prototype.tick = function () {
    if (this.alpha < 0.001) return false;
    var nodes = this.nodes, links = this.links;
    var cx = this.w / 2, cy = this.h / 2;
    var i, j, n, m, dx, dy, dist, force;

    // Centering force
    for (i = 0; i < nodes.length; i++) {
      n = nodes[i];
      n.vx += (cx - n.x) * 0.01 * this.alpha;
      n.vy += (cy - n.y) * 0.01 * this.alpha;
    }

    // Repulsion (charge)
    for (i = 0; i < nodes.length; i++) {
      n = nodes[i];
      for (j = i + 1; j < nodes.length; j++) {
        m = nodes[j];
        dx = m.x - n.x;
        dy = m.y - n.y;
        dist = Math.sqrt(dx * dx + dy * dy) || 1;
        if (dist > 80) continue;
        force = -15 * this.alpha / (dist * dist);
        var fx = dx / dist * force;
        var fy = dy / dist * force;
        n.vx -= fx;
        n.vy -= fy;
        m.vx += fx;
        m.vy += fy;
      }
    }

    // Link attraction
    for (j = 0; j < links.length; j++) {
      var lk = links[j];
      if (!lk.source || !lk.target || lk.source.x === undefined || lk.target.x === undefined) continue;
      dx = lk.target.x - lk.source.x;
      dy = lk.target.y - lk.source.y;
      dist = Math.sqrt(dx * dx + dy * dy) || 1;
      force = (dist - 20) * 0.4 * this.alpha / dist;
      var lfx = dx * force * 0.5;
      var lfy = dy * force * 0.5;
      lk.source.vx += lfx;
      lk.source.vy += lfy;
      lk.target.vx -= lfx;
      lk.target.vy -= lfy;
    }

    // Collision (radius 4)
    for (i = 0; i < nodes.length; i++) {
      n = nodes[i];
      for (j = i + 1; j < nodes.length; j++) {
        m = nodes[j];
        dx = m.x - n.x;
        dy = m.y - n.y;
        dist = Math.sqrt(dx * dx + dy * dy) || 1;
        if (dist < 8) {
          var overlap = (8 - dist) * 0.5;
          var ox = dx / dist * overlap;
          var oy = dy / dist * overlap;
          n.x -= ox; n.y -= oy;
          m.x += ox; m.y += oy;
        }
      }
    }

    // Apply velocities
    for (i = 0; i < nodes.length; i++) {
      n = nodes[i];
      n.vx *= (1 - this.velocityDecay);
      n.vy *= (1 - this.velocityDecay);
      n.x += n.vx;
      n.y += n.vy;
      // Clamp to bounds
      n.x = Math.max(6, Math.min(this.w - 6, n.x));
      n.y = Math.max(6, Math.min(this.h - 6, n.y));
    }

    this.alpha *= (1 - this.alphaDecay);
    return true;
  };

  /* ── OmegaMiniGraph ───────────────────────────────────────── */
  function OmegaMiniGraph() {
    this._canvas = null;
    this._ctx = null;
    this._layout = null;
    this._nodes = [];
    this._links = [];
    this._linkVisuals = {};
    this._raf = null;
    this._phase = 0;
    this._settled = false;
    this._frameCount = 0;
    this._w = 0;
    this._h = 0;
    this._loaded = false;
  }

  OmegaMiniGraph.prototype.init = function (canvasId) {
    if (this._loaded) { this._resume(); return; }
    this._canvas = document.getElementById(canvasId);
    if (!this._canvas) return;

    var self = this;
    this._canvas.style.cursor = 'pointer';
    this._canvas.addEventListener('click', function () {
      window.location.href = '/omega/network';
    });

    // Tooltip simple au survol
    this._tooltip = document.createElement('div');
    this._tooltip.style.cssText = 'position:fixed;display:none;background:rgba(7,11,22,.92);border:1px solid rgba(255,255,255,.15);border-radius:6px;padding:5px 8px;font-size:10px;color:#c9d0e0;pointer-events:none;z-index:1000;white-space:nowrap';
    document.body.appendChild(this._tooltip);
    this._canvas.addEventListener('mousemove', function (e) { self._onHover(e); });
    this._canvas.addEventListener('mouseleave', function () { self._hideTooltip(); });

    this._setupCanvas();
    this._loadData();
  };

  OmegaMiniGraph.prototype._onHover = function (e) {
    if (!this._nodes.length) return;
    var rect = this._canvas.getBoundingClientRect();
    var x = e.clientX - rect.left;
    var y = e.clientY - rect.top;
    var closest = null, best = 12;
    for (var i = 0; i < this._nodes.length; i++) {
      var n = this._nodes[i];
      if (n.x === undefined) continue;
      var dx = n.x - x, dy = n.y - y;
      var d = Math.sqrt(dx * dx + dy * dy);
      if (d < best) { best = d; closest = n; }
    }
    if (closest) {
      this._tooltip.style.display = 'block';
      this._tooltip.style.left = (e.clientX + 10) + 'px';
      this._tooltip.style.top = (e.clientY + 10) + 'px';
      this._tooltip.textContent = (closest.label || closest.id) + ' · ' + (closest.type || '?');
    } else {
      this._hideTooltip();
    }
  };

  OmegaMiniGraph.prototype._hideTooltip = function () {
    if (this._tooltip) this._tooltip.style.display = 'none';
  };

  OmegaMiniGraph.prototype._setupCanvas = function () {
    var rect = this._canvas.getBoundingClientRect();
    var dpr = window.devicePixelRatio || 1;
    this._w = rect.width;
    this._h = rect.height;
    this._canvas.width = this._w * dpr;
    this._canvas.height = this._h * dpr;
    this._ctx = this._canvas.getContext('2d');
    this._ctx.scale(dpr, dpr);

    var self = this;
    if (typeof ResizeObserver !== 'undefined') {
      new ResizeObserver(function () { self._onResize(); }).observe(this._canvas.parentElement);
    }
  };

  OmegaMiniGraph.prototype._onResize = function () {
    if (!this._canvas) return;
    var rect = this._canvas.getBoundingClientRect();
    if (rect.width === this._w && rect.height === this._h) return;
    var dpr = window.devicePixelRatio || 1;
    this._w = rect.width;
    this._h = rect.height;
    this._canvas.width = this._w * dpr;
    this._canvas.height = this._h * dpr;
    this._ctx = this._canvas.getContext('2d');
    this._ctx.scale(dpr, dpr);
    if (this._layout) {
      this._layout.w = this._w;
      this._layout.h = this._h;
    }
  };

  OmegaMiniGraph.prototype._loadData = function () {
    var self = this;
    var url = '/api/omega/network';
    var fetcher = typeof fetchCached === 'function'
      ? fetchCached(url, 120000, 15000)
      : fetch(url).then(function (r) { return r.json(); });

    fetcher.then(function (data) {
      if (!data || !data.nodes || !data.nodes.length) {
        self._drawEmpty();
        return;
      }
      self._linkVisuals = data.link_visuals || {};
      self._nodes = data.nodes.map(function (n) {
        return { id: n.id, label: n.label, type: n.type, value: n.value || 0.3, __po: Math.random() * 6.28 };
      });
      self._links = data.links.map(function (l) {
        return { source: l.source, target: l.target, type: l.type };
      });
      self._loaded = true;
      self._startSimulation();
    }).catch(function () {
      self._drawEmpty();
    });
  };

  OmegaMiniGraph.prototype._startSimulation = function () {
    this._settled = false;
    this._phase = 0;
    this._frameCount = 0;
    this._layout = new ForceLayout(this._nodes, this._links, this._w, this._h);
    this._tickLoop();
  };

  OmegaMiniGraph.prototype._tickLoop = function () {
    var self = this;
    function step() {
      var running = self._layout.tick();
      self._render();
      if (running) {
        self._raf = requestAnimationFrame(step);
      } else {
        self._settled = true;
        self._animatePulse();
      }
    }
    this._raf = requestAnimationFrame(step);
  };

  OmegaMiniGraph.prototype._render = function () {
    var ctx = this._ctx;
    var w = this._w, h = this._h;
    ctx.clearRect(0, 0, w, h);

    // Links
    ctx.lineWidth = 1.2;
    for (var i = 0; i < this._links.length; i++) {
      var lk = this._links[i];
      var s = lk.source, t = lk.target;
      if (!s || !t || s.x === undefined || t.x === undefined) continue;
      var vis = this._linkVisuals[lk.type];
      var avgZ = ((s._z || 0) + (t._z || 0)) * 0.5;
      ctx.globalAlpha = 0.25 + (avgZ + 1) * 0.2; // 0.25..0.65
      ctx.strokeStyle = (vis && vis.color) ? vis.color.substring(0, 7) : '#6a8';
      ctx.beginPath();
      ctx.moveTo(s.x, s.y);
      ctx.lineTo(t.x, t.y);
      ctx.stroke();
    }

    // Nodes — sorted by depth (far first, near on top)
    var sorted = this._nodes.slice().sort(function (a, b) {
      return (a._z || 0) - (b._z || 0);
    });
    var phase = this._phase;
    for (var j = 0; j < sorted.length; j++) {
      var nd = sorted[j];
      if (nd.x === undefined) continue;
      var z = nd._z || 0;                    // -1 (far) .. +1 (near)
      var depthScale = 0.6 + (z + 1) * 0.35; // 0.6 .. 1.3
      var r = (2 + nd.value * 3) * depthScale;
      var col = (nd.type === 'causal' && nd.is_historical) ? NODE_COLORS.causal_historical : (NODE_COLORS[nd.type] || DEFAULT_COLOR);

      ctx.globalAlpha = 0.4 + (z + 1) * 0.3; // 0.4 .. 1.0

      if (nd.value > 0.5 && z > 0.3) {
        ctx.shadowColor = col;
        ctx.shadowBlur = 4 + z * 6;
      } else {
        ctx.shadowBlur = 0;
      }

      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.arc(nd.x, nd.y, r, 0, 6.2832);
      ctx.fill();
    }
    ctx.shadowBlur = 0;

    // Legend (bottom)
    var types = [];
    var seen = {};
    for (var k = 0; k < this._nodes.length; k++) {
      var t = this._nodes[k].type;
      if (t && !seen[t]) { seen[t] = true; types.push(t); }
    }
    if (types.length) {
      ctx.globalAlpha = 0.7;
      ctx.font = '7px monospace';
      ctx.textAlign = 'left';
      var lx = 6;
      var ly = h - 6;
      for (var m = 0; m < types.length; m++) {
        var tc = NODE_COLORS[types[m]] || DEFAULT_COLOR;
        ctx.fillStyle = tc;
        ctx.fillRect(lx, ly - 5, 6, 6);
        ctx.fillStyle = 'rgba(255,255,255,.6)';
        ctx.fillText(types[m], lx + 8, ly);
        lx += ctx.measureText(types[m]).width + 14;
        if (lx > w - 30) { lx = 6; ly -= 10; }
      }
      ctx.globalAlpha = 1;
    }
  };

  OmegaMiniGraph.prototype._animatePulse = function () {
    var self = this;
    // Snapshot settled positions for idle drift
    for (var i = 0; i < this._nodes.length; i++) {
      var nd = this._nodes[i];
      nd._ox = nd.x;
      nd._oy = nd.y;
      nd._pxy = Math.random() * 6.28;   // phase x/y drift
      nd._pz  = Math.random() * 6.28;   // phase z depth
      nd._spd = 0.3 + Math.random() * 0.5; // speed multiplier
    }
    function tick() {
      self._frameCount++;
      if (self._frameCount % 2 === 0) {
        self._phase += 0.012;
        // Drift nodes around their settled position + depth
        for (var j = 0; j < self._nodes.length; j++) {
          var n = self._nodes[j];
          var t = self._phase * n._spd;
          n.x = n._ox + Math.sin(t + n._pxy) * 8;
          n.y = n._oy + Math.cos(t * 0.7 + n._pxy + 1.5) * 5;
          n._z = Math.sin(t * 0.5 + n._pz);  // -1..1 depth
        }
        self._render();
      }
      self._raf = requestAnimationFrame(tick);
    }
    this._raf = requestAnimationFrame(tick);
  };

  OmegaMiniGraph.prototype._drawEmpty = function () {
    var ctx = this._ctx;
    ctx.clearRect(0, 0, this._w, this._h);
    ctx.fillStyle = 'rgba(255,255,255,.15)';
    ctx.font = '9px monospace';
    ctx.textAlign = 'center';
    var _wt = (window._i18n && window._i18n.omega && window._i18n.omega.waiting_graph) || 'En attente du graphe OMEGA\u2026';
    ctx.fillText(_wt, this._w / 2, this._h / 2);
  };

  OmegaMiniGraph.prototype._resume = function () {
    if (this._settled && !this._raf) {
      this._animatePulse();
    }
  };

  OmegaMiniGraph.prototype.pause = function () {
    if (this._raf) {
      cancelAnimationFrame(this._raf);
      this._raf = null;
    }
  };

  OmegaMiniGraph.prototype.destroy = function () {
    this.pause();
    if (this._tooltip && this._tooltip.parentNode) {
      this._tooltip.parentNode.removeChild(this._tooltip);
    }
    this._layout = null;
    this._nodes = [];
    this._links = [];
    this._loaded = false;
  };

  window.omegaMiniGraph = new OmegaMiniGraph();
})();
