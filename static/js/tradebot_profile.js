/*
 * Trade-Bot : profil des carnets (addendum 105). Un seul contrôle, le menu de l'en-tête (#risk-profile) : profil de
 * capacité commun aux deux carnets (v1, v2), que suit aussi l'analyse manuelle du LLM ; chaque bascule est journalisée
 * (tradebot_audit_log, profile_switch). Le panneau « Profil des carnets » affiche l'état ; la vague du détecteur y est
 * montrée en observation : elle ne bascule rien.
 * Données : GET /tradebot/api/profile ; action : POST /tradebot/api/profile. Texte posé par textContent.
 */
(function () {
  'use strict';

  var API = '/tradebot/api/profile';
  var WAVE = { haussiere: 'haussiere', baissiere: 'baissiere', aucune: 'aucune' };

  function setText(id, text) { var e = document.getElementById(id); if (e) e.textContent = text; }
  function day(iso) { return iso ? String(iso).substring(0, 16).replace('T', ' ') : 'n/d'; }

  function render(data) {
    var st = data.state || {};
    var prof = (data.profiles || {})[st.profile] || {};
    setText('pf-current', (prof.label || st.profile || 'n/d') + (st.wave ? ' (' + st.wave + ')' : ''));
    setText('pf-since', st.status === 'regle' ? 'depuis ' + day(st.set_at) + ' par ' + (st.set_by || 'n/d')
      : st.status === 'illisible' ? 'reglage illisible : equilibre applique' : 'jamais regle : equilibre');
    setText('pf-capacity', prof.max_positions != null ? prof.max_positions + ' positions' : 'n/d');
    setText('pf-capacity-sub', prof.max_invested_pct != null ? Math.round(prof.max_invested_pct * 100) + ' % investis'
      : 'n/d');
    var w = data.market_wave;
    if (!w) {
      setText('pf-wave', 'non publiee');
      setText('pf-wave-sub', 'tache quotidienne de 2 h 35 UTC');
    } else if (!w.success) {
      setText('pf-wave', 'non mesuree');
      setText('pf-wave-sub', w.reason || 'n/d');
    } else {
      setText('pf-wave', WAVE[w.wave] || 'n/d');
      var semi = (w.sectors || {}).semi;
      setText('pf-wave-sub', 'seance du ' + w.as_of + ', confirmation ' + w.confirm + ' seances'
        + (semi ? ' ; semi-conducteurs (SOXX) : ' + (semi.success ? (WAVE[semi.wave] || 'n/d') : 'non mesuree') : ''));
    }
    var select = document.getElementById('risk-profile');
    if (select) {
      select.value = st.profile + (st.wave ? ':' + st.wave : '');
      select.dataset.current = select.value;
    }
    setText('pf-status', 'commun aux carnets v1 et v2');
  }

  async function load() {
    try {
      var r = await fetch(API);
      if (!r.ok) throw new Error('HTTP ' + r.status);
      render(await r.json());
    } catch (e) {
      setText('pf-status', 'indisponible (' + e.message + ')');
    }
  }

  async function switchTo(select) {
    var parts = select.value.split(':');
    var profile = parts[0], wave = parts[1] || null;
    var label = select.options[select.selectedIndex].textContent;
    var note = window.prompt('Basculer les deux carnets en « ' + label + ' » ? La bascule est journalisee, et '
      + 'l\'analyse manuelle du LLM suivra ce profil. Motif (facultatif) :', '');
    if (note === null) { select.value = select.dataset.current || 'equilibre'; return; }
    select.disabled = true;
    try {
      var r = await fetch(API, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile: profile, wave: wave || null, note: note })
      });
      var data = await r.json().catch(function () { return {}; });
      if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
      await load();
    } catch (e) {
      setText('pf-status', label + ' : ' + e.message);
      select.value = select.dataset.current || 'equilibre';
    } finally {
      select.disabled = false;
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    var select = document.getElementById('risk-profile');
    if (select) select.addEventListener('change', function () { switchTo(select); });
    load();
  });
})();
