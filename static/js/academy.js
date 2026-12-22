/**
 * GEOPOL Academy — Centre d'Entrainement Strategique
 * Lobby, catalog browser, course reader, localStorage progress
 * Multi-langue natif (fr/en/es/zh/ru) — aligne sur geopol_lang i18n
 */
(function() {
  'use strict';

  const STORAGE_KEY = 'geopol_academy_progress';
  const FALLBACK_LANG = 'fr';

  // ── Language detection (aligned with i18n.js) ──
  function getLang() {
    return localStorage.getItem('geopol_lang')
      || (document.documentElement.lang || '').substring(0, 2)
      || FALLBACK_LANG;
  }

  /**
   * Resolve a localized string from a title/label object.
   * Cascades: user lang -> en -> fr -> first available -> key
   */
  function loc(obj, fallbackStr) {
    if (!obj || typeof obj === 'string') return obj || fallbackStr || '';
    var lang = getLang();
    return obj[lang] || obj['en'] || obj['fr'] || obj[Object.keys(obj)[0]] || fallbackStr || '';
  }

  /**
   * Resolve content file URL with language suffix.
   * Convention: content_file = "economie/eco-001" (no extension)
   * Tries: eco-001.{lang}.md -> eco-001.en.md -> eco-001.fr.md
   * Returns: promise resolving to {url, lang} or null
   */
  function resolveContentUrl(contentFile, availableLangs) {
    var lang = getLang();
    var base = '/static/academy/courses/' + contentFile;

    // Build ordered list of candidates
    var candidates = [];
    // 1. User language
    if (availableLangs && availableLangs.includes(lang)) {
      candidates.push({ url: base + '.' + lang + '.md', lang: lang });
    } else {
      candidates.push({ url: base + '.' + lang + '.md', lang: lang });
    }
    // 2. English fallback (if not already tried)
    if (lang !== 'en') {
      candidates.push({ url: base + '.en.md', lang: 'en' });
    }
    // 3. French fallback (if not already tried)
    if (lang !== 'fr') {
      candidates.push({ url: base + '.fr.md', lang: 'fr' });
    }

    // Try each in sequence
    return candidates.reduce(function(chain, c) {
      return chain.then(function(found) {
        if (found) return found;
        return fetch(c.url, { method: 'HEAD' }).then(function(r) {
          return r.ok ? c : null;
        }).catch(function() { return null; });
      });
    }, Promise.resolve(null));
  }

  // ── Progress helpers ──
  function getCompleted() {
    try {
      return JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
    } catch { return []; }
  }

  function markComplete(courseId) {
    var list = getCompleted();
    if (!list.includes(courseId)) {
      list.push(courseId);
      localStorage.setItem(STORAGE_KEY, JSON.stringify(list));
    }
    return list;
  }

  function isComplete(courseId) {
    return getCompleted().includes(courseId);
  }

  // ── Lobby logic ──
  function initLobby() {
    var el = document.getElementById('acad-lobby');
    if (!el) return;

    var catalog = window.__ACAD_CATALOG__;
    if (!catalog) return;

    var completed = getCompleted();
    var allCourses = catalog.categories.flatMap(function(c) { return c.courses; });
    var totalCount = allCourses.length;
    var doneCount = allCourses.filter(function(c) { return completed.includes(c.id); }).length;
    var pct = totalCount ? Math.round((doneCount / totalCount) * 100) : 0;

    // Update global progress
    var fill = document.getElementById('acad-prog-fill');
    var label = document.getElementById('acad-prog-label');
    if (fill) fill.style.width = pct + '%';
    if (label) label.textContent = pct + '%';

    // Toggle missions/campaigns
    var btnMissions = document.getElementById('acad-btn-missions');
    var btnCampaigns = document.getElementById('acad-btn-campaigns');
    var secMissions = document.getElementById('acad-missions');
    var secCampaigns = document.getElementById('acad-campaigns');

    if (btnMissions && btnCampaigns) {
      btnMissions.addEventListener('click', function() {
        btnMissions.classList.add('active');
        btnCampaigns.classList.remove('active');
        if (secMissions) secMissions.style.display = '';
        if (secCampaigns) secCampaigns.style.display = 'none';
      });
      btnCampaigns.addEventListener('click', function() {
        btnCampaigns.classList.add('active');
        btnMissions.classList.remove('active');
        if (secMissions) secMissions.style.display = 'none';
        if (secCampaigns) secCampaigns.style.display = '';
      });
    }

    // Render campaigns (localized)
    renderCampaigns(catalog, completed);

    // Update sector ops counts + localized labels
    document.querySelectorAll('.acad-sector-card').forEach(function(card) {
      var catId = card.dataset.category;
      if (!catId) return;
      var cat = catalog.categories.find(function(c) { return c.id === catId; });
      if (!cat) return;
      var labelEl = card.querySelector('.acad-sector-label');
      if (labelEl) labelEl.textContent = loc(cat.label, catId).toUpperCase();
      var opsEl = card.querySelector('.acad-sector-ops');
      if (opsEl) {
        var done = cat.courses.filter(function(c) { return completed.includes(c.id); }).length;
        opsEl.textContent = done + ' / ' + cat.courses.length + ' OPS';
      }
    });

    // Tutorial button — localized label + count
    var tutCat = catalog.categories.find(function(c) { return c.id === 'tutoriels'; });
    var tutLabel = document.querySelector('.acad-tut-btn span:not(.acad-tut-count)');
    var tutCount = document.querySelector('.acad-tut-count');
    if (tutCat) {
      if (tutLabel) tutLabel.textContent = loc(tutCat.label, 'TUTORIELS').toUpperCase();
      if (tutCount) {
        var done = tutCat.courses.filter(function(c) { return completed.includes(c.id); }).length;
        tutCount.textContent = done + ' / ' + tutCat.courses.length + ' OPS';
      }
    }
  }

  function renderCampaigns(catalog, completed) {
    var container = document.getElementById('acad-campaigns-list');
    if (!container) return;

    container.innerHTML = '';
    (catalog.campaigns || []).forEach(function(camp) {
      var ids = camp.course_ids || [];
      var done = ids.filter(function(id) { return completed.includes(id); }).length;
      var pct = ids.length ? Math.round((done / ids.length) * 100) : 0;

      var div = document.createElement('div');
      div.className = 'acad-campaign-card';
      div.innerHTML =
        '<div class="acad-camp-header">' +
          '<i class="fas ' + escapeAttr(camp.icon || 'fa-flag') + '" style="color:' + escapeAttr(camp.color || '#b388ff') + '"></i>' +
          '<span class="acad-camp-title">' + escapeHtml(loc(camp.title, camp.id)) + '</span>' +
          '<span class="acad-camp-pct" style="color:' + escapeAttr(camp.color || '#b388ff') + '">' + pct + '%</span>' +
        '</div>' +
        '<div class="acad-camp-bar"><div class="acad-camp-fill" style="width:' + pct + '%;background:' + escapeAttr(camp.color || '#b388ff') + '"></div></div>' +
        '<div class="acad-camp-missions">' +
          ids.map(function(id, i) {
            var isDone = completed.includes(id);
            var isNext = !isDone && ids.slice(0, i).every(function(pid) { return completed.includes(pid); });
            var cls = isDone ? 'done' : isNext ? 'current' : '';
            var course = null;
            for (var ci = 0; ci < catalog.categories.length; ci++) {
              course = catalog.categories[ci].courses.find(function(c) { return c.id === id; });
              if (course) break;
            }
            var courseLabel = course ? loc(course.title, id) : id;
            var prefix = isDone ? '\u2713 ' : isNext ? '\u25B6 ' : '';
            return '<span class="acad-camp-mission ' + cls + '">' + prefix + escapeHtml(courseLabel) + '</span>';
          }).join('') +
        '</div>';

      div.addEventListener('click', function() {
        var nextId = ids.find(function(id) { return !completed.includes(id); });
        if (!nextId) nextId = ids[0];
        for (var ci = 0; ci < catalog.categories.length; ci++) {
          var course = catalog.categories[ci].courses.find(function(c) { return c.id === nextId; });
          if (course) {
            window.location.href = '/academy/' + catalog.categories[ci].id + '/' + nextId;
            return;
          }
        }
      });

      container.appendChild(div);
    });
  }

  // ── Category page logic ──
  function initCategory() {
    var el = document.getElementById('acad-category');
    if (!el) return;

    var completed = getCompleted();
    document.querySelectorAll('.acad-course-card').forEach(function(card) {
      var cid = card.dataset.courseId;
      if (cid && completed.includes(cid)) {
        var meta = card.querySelector('.acad-cc-meta');
        if (meta) {
          meta.innerHTML += ' <span class="acad-cc-done">\u2713 COMPLETE</span>';
        }
      }
    });
  }

  // ── Course reader logic ──
  function initReader() {
    var el = document.getElementById('acad-reader');
    if (!el) return;

    var courseId = el.dataset.courseId;
    var contentFile = el.dataset.contentFile;
    var availableLangs = [];
    try { availableLangs = JSON.parse(el.dataset.availableLangs || '[]'); } catch {}
    var body = document.getElementById('acad-briefing-body');
    var completeBtn = document.getElementById('acad-complete-btn');

    // Load markdown content with language resolution
    if (contentFile && body) {
      resolveContentUrl(contentFile, availableLangs).then(function(resolved) {
        if (!resolved) {
          showContentUnavailable(body);
          return;
        }
        return fetch(resolved.url).then(function(r) {
          if (!r.ok) throw new Error(r.status);
          return r.text();
        }).then(function(md) {
          if (typeof marked !== 'undefined') {
            marked.setOptions({ breaks: true, gfm: true });
            body.innerHTML = marked.parse(md);
          } else {
            body.textContent = md;
          }
          // Show language badge if served in a different language than user's
          var userLang = getLang();
          if (resolved.lang !== userLang) {
            var badge = document.createElement('div');
            badge.style.cssText = 'text-align:center;padding:8px;margin-bottom:12px;font-family:var(--mono);font-size:10px;color:rgba(232,244,240,.4);letter-spacing:.06em;border:1px solid rgba(255,255,255,.06);border-radius:4px;background:rgba(255,255,255,.02)';
            var langNames = { fr: 'Francais', en: 'English', es: 'Espanol', zh: '中文', ru: 'Русский' };
            badge.textContent = '\u26A0 ' + (langNames[resolved.lang] || resolved.lang).toUpperCase() + ' — ' +
              (userLang === 'fr' ? 'traduction bientot disponible' :
               userLang === 'es' ? 'traduccion disponible pronto' :
               userLang === 'zh' ? '翻译即将推出' :
               userLang === 'ru' ? 'перевод скоро будет доступен' :
               'translation coming soon');
            body.insertBefore(badge, body.firstChild);
          }
        });
      }).catch(function() {
        showContentUnavailable(body);
      });
    }

    // Complete button
    if (completeBtn && courseId) {
      if (isComplete(courseId)) {
        completeBtn.textContent = '\u2713 COMPLETE';
        completeBtn.classList.add('done');
      }

      completeBtn.addEventListener('click', function() {
        markComplete(courseId);
        completeBtn.textContent = '\u2713 COMPLETE';
        completeBtn.classList.add('done');
        updateReaderCampaign();
      });
    }

    updateReaderCampaign();
  }

  function showContentUnavailable(body) {
    var lang = getLang();
    var msg = lang === 'fr' ? 'Contenu en cours de redaction.<br>Ce briefing sera bientot disponible.' :
              lang === 'es' ? 'Contenido en preparacion.<br>Este briefing estara disponible pronto.' :
              lang === 'zh' ? '内容正在编写中。<br>此简报即将推出。' :
              lang === 'ru' ? 'Контент готовится.<br>Этот брифинг скоро будет доступен.' :
              'Content under preparation.<br>This briefing will be available soon.';
    body.innerHTML = '<p style="color:rgba(232,244,240,.4);text-align:center;padding:40px">' +
      '<i class="fas fa-file-alt" style="font-size:24px;display:block;margin-bottom:12px"></i>' + msg + '</p>';
  }

  function updateReaderCampaign() {
    var bar = document.getElementById('acad-rc-fill');
    var pctEl = document.getElementById('acad-rc-pct');
    if (!bar) return;

    var ids = [];
    try { ids = JSON.parse(bar.dataset.courseIds || '[]'); } catch {}
    var completed = getCompleted();
    var done = ids.filter(function(id) { return completed.includes(id); }).length;
    var pct = ids.length ? Math.round((done / ids.length) * 100) : 0;
    bar.style.width = pct + '%';
    if (pctEl) pctEl.textContent = pct + '%';
  }

  // ── Security helpers ──
  function escapeHtml(str) {
    var d = document.createElement('div');
    d.textContent = str || '';
    return d.innerHTML;
  }

  function escapeAttr(str) {
    return (str || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/'/g, '&#39;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  // ── Init on DOM ready ──
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  function init() {
    initLobby();
    initCategory();
    initReader();
  }
})();
