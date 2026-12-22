/**
 * static/economic/market-analogues.js
 * Analogues historiques de la situation de marché du jour (moteur de motifs, P1 phase 2).
 *
 * Décision de l'auteur du projet (17/10/2026, option a) : CONTEXTE DESCRIPTIF SEUL. L'évaluation glissante depuis
 * 2007 ne montre aucune habileté face à la référence naïve (climatologie) : les analogues n'entrent dans aucun calcul
 * (Trade-Bot, OMEGA, rapports, contextes LLM). Ce fichier est le seul lecteur côté navigateur, en affichage.
 */
(function () {
  'use strict';

  const API = '/api/patterns/analogues';
  const HORIZONS = ['7', '14', '30', '90'];

  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));
  const pct = (v) => (v == null ? '—' : (v > 0 ? '+' : '') + Number(v).toFixed(1) + ' %');
  const share = (v) => (v == null ? '—' : Math.round(v * 100) + ' %');
  const skill = (v) => (v == null ? '—' : (v > 0 ? '+' : '') + Number(v).toFixed(3));

  function unavailable(el, reason) {
    el.innerHTML = `<span class="dim">Non disponible${reason ? ' : ' + esc(reason) : ''}</span>`;
  }

  function evaluationBlock(ev) {
    if (!ev || !ev.horizons) return '<div class="dim">Évaluation : pas encore calculée.</div>';
    const cells = HORIZONS.filter(h => ev.horizons[h]).map(h => {
      const e = ev.horizons[h];
      const color = e.brier_skill != null && e.brier_skill > 0 ? '#4ade80' : '#f97316';
      return `<span style="margin-right:12px">T+${h} : <b style="color:${color}">${skill(e.brier_skill)}</b>`
        + ` <span class="dim">(${esc(e.years_better)}/${esc(e.years_scored)} ans)</span></span>`;
    }).join('');
    return `<div style="margin:4px 0 8px">Habileté de Brier contre la référence (0 = aussi bon que la référence,
      &lt; 0 = moins bon) : ${cells}<span class="dim">évaluation du ${esc((ev.run_at || '').slice(0, 10))}</span></div>`;
  }

  function horizonRow(h, d) {
    if (!d || !d.n) {
      return `<tr><td>T+${h}</td><td colspan="5" class="dim">aucune situation comparable</td></tr>`;
    }
    const a = d.spy || {}, c = (d.climatology || {}).spy || {};
    const pa = d.probabilities || {}, pc = (d.climatology || {}).probabilities || {};
    return `<tr>
      <td>T+${h}</td>
      <td>${esc(d.n)}</td>
      <td>${pct(a.p50)} <span class="dim">[${pct(a.p10)} ; ${pct(a.p90)}]</span></td>
      <td>${pct(c.p50)} <span class="dim">[${pct(c.p10)} ; ${pct(c.p90)}]</span></td>
      <td>${share(pa.down)} / ${share(pa.neutral)} / ${share(pa.up)}</td>
      <td class="dim">${share(pc.down)} / ${share(pc.neutral)} / ${share(pc.up)}</td>
    </tr>`;
  }

  function nearest(d) {
    const rows = ((d && d.analogues) || []).slice().sort((x, y) => y.similarity - x.similarity).slice(0, 5);
    if (!rows.length) return '';
    return '<div style="margin-top:6px">Situations les plus proches (suite à 30 jours du S&amp;P 500) : '
      + rows.map(r => `<span style="margin-right:10px">${esc(r.day)} <span class="dim">(${pct(r.spy)})</span></span>`)
        .join('') + '</div>';
  }

  async function refresh(targetId) {
    const el = document.getElementById(targetId);
    if (!el) return;
    let data;
    try {
      const resp = await fetch(API);
      data = await resp.json();
    } catch (e) {
      unavailable(el, 'route injoignable');
      return;
    }
    if (!data || data.status === 'no_data' || data.status === 'unavailable') {
      unavailable(el, data && data.reason);
      return;
    }
    let html = `<div style="padding:6px 8px;border:1px solid #f97316;border-radius:4px;margin-bottom:6px">
      Contexte descriptif : ces analogues n'entrent dans aucun calcul (Trade-Bot, OMEGA, rapports).
      L'évaluation depuis 2007 ne montre aucune habileté face à la répartition habituelle des mouvements.</div>`;
    html += evaluationBlock(data.evaluation);
    if (data.status !== 'ok') {
      el.innerHTML = html + `<div class="dim">${esc(data.reason || data.status)}</div>`;
      return;
    }
    html += `<div class="dim" style="margin-bottom:4px">Situation du ${esc(data.day)}, mesurée à
      ${share(data.coverage)} ; ${esc((data.library || {}).comparable_days)} séances comparables depuis
      ${esc((data.library || {}).first_comparable_day)}.</div>`;
    html += `<table class="ql-table" style="width:100%"><thead><tr><th>Horizon</th><th>Analogues</th>
      <th>S&amp;P 500, analogues (médiane [p10 ; p90])</th><th>Référence</th>
      <th>Baisse / stable / hausse</th><th>Référence</th></tr></thead><tbody>`;
    html += HORIZONS.map(h => horizonRow(h, (data.horizons || {})[h])).join('');
    html += '</tbody></table>';
    html += nearest((data.horizons || {})['30']);
    el.innerHTML = html;
  }

  window.MarketAnalogues = { refresh };
})();
