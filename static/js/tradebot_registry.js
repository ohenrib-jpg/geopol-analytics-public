/*
 * Trade-Bot F-1 : panneau « Candidats du registre » du tableau de bord super-administrateur (arbitrage du 15/10/2026).
 * Un ticker ajouté depuis la recherche de l'Investo-Meter passe 7 jours en quarantaine, puis devient candidat s'il a un
 * prix et une classification ; il n'entre dans l'univers du Trade-Bot que validé ici.
 * Données : /tradebot/api/registry/candidates ; actions : /tradebot/api/registry/candidates/validate|reject (journalisées).
 * Tout texte venu des données est posé par textContent : rien n'est interprété comme du HTML.
 */
(function () {
  'use strict';

  var API = '/tradebot/api/registry/candidates';
  var LAYER = { fast: 'rapide', medium: 'moyenne', slow: 'lente' };
  var EXPO = { unknown: 'pays inconnu', global: 'marché mondial', unverified: 'à vérifier' };

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function setText(id, text) { var e = document.getElementById(id); if (e) e.textContent = text; }
  function day(iso) { return iso ? String(iso).substring(0, 10) : 'n/d'; }
  function price(v) { return v == null || isNaN(v) ? 'n/d' : Number(v).toLocaleString('fr-FR', { maximumFractionDigits: 4 }); }
  function expo(c) {
    if (c.country_expo && c.country_expo.length) return c.country_expo.join(', ');
    return EXPO[c.expo_status] || 'n/d';
  }
  function fill(id, items) {
    var ul = document.getElementById(id);
    if (ul) ul.replaceChildren.apply(ul, items.length ? items : [el('li', 'tb-in-sub', 'Aucun')]);
  }

  async function act(action, ticker, row) {
    var note = '';
    if (action === 'reject') {
      note = window.prompt('Écarter ' + ticker + ' : il restera suivi par l\'Investo-Meter. Motif (facultatif) :', '');
      if (note === null) return;
    } else if (!window.confirm('Faire entrer ' + ticker + ' dans l\'univers du Trade-Bot ?')) {
      return;
    }
    row.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
    try {
      var r = await fetch(API + '/' + action, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ticker: ticker, note: note })
      });
      var data = await r.json().catch(function () { return {}; });
      if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
      await load();
    } catch (e) {
      setText('rg-status', ticker + ' : ' + e.message);
      row.querySelectorAll('button').forEach(function (b) { b.disabled = false; });
    }
  }

  function renderEligible(list) {
    var tbody = document.getElementById('rg-tbody');
    if (!tbody) return;
    var rows = list.map(function (c) {
      var tr = el('tr');
      var name = el('td');
      name.appendChild(el('strong', null, c.ticker));
      if (c.name && c.name !== c.ticker) name.appendChild(el('div', 'tb-in-sub', c.name));
      tr.appendChild(name);
      tr.appendChild(el('td', null, String(c.requests)));
      tr.appendChild(el('td', null, day(c.registered_at)));
      tr.appendChild(el('td', null, price(c.price)));
      tr.appendChild(el('td', null, (c.sector || 'n/d') + ' · ' + (c.asset_class || 'n/d')));
      tr.appendChild(el('td', null, LAYER[c.inertia_layer] || c.inertia_layer || 'n/d'));
      tr.appendChild(el('td', null, expo(c)));
      var cell = el('td');
      var ok = el('button', 'tb-btn sm', 'Valider');
      var no = el('button', 'tb-btn sm', 'Écarter');
      no.style.marginLeft = '6px';
      ok.addEventListener('click', function () { act('validate', c.ticker, tr); });
      no.addEventListener('click', function () { act('reject', c.ticker, tr); });
      cell.appendChild(ok); cell.appendChild(no);
      tr.appendChild(cell);
      return tr;
    });
    if (!rows.length) {
      var tr = el('tr'), td = el('td', 'tb-in-sub', 'Aucun candidat éligible');
      td.colSpan = 8;
      tr.appendChild(td);
      rows = [tr];
    }
    tbody.replaceChildren.apply(tbody, rows);
  }

  function render(data) {
    var eligible = data.eligible || [], incomplete = data.incomplete || [], quarantine = data.quarantine || [];
    var manual = data.manual_to_review || [];
    setText('rg-status', 'lu à ' + (data.computed_at || '').substring(11, 16) + ' UTC · quarantaine de ' + (data.quarantine_days || 7) + ' jours');
    setText('rg-eligible', String(eligible.length));
    setText('rg-incomplete', String(incomplete.length));
    setText('rg-quarantine', String(quarantine.length));
    setText('rg-quarantine-sub', quarantine.length ? 'prochaine sortie le ' + day(quarantine[0].quarantine_until) : 'aucune');
    setText('rg-rejected', String(data.rejected || 0));
    setText('rg-incomplete-n', String(incomplete.length));
    setText('rg-quarantine-n', String(quarantine.length));
    setText('rg-manual-n', String(manual.length));
    renderEligible(eligible);
    fill('rg-incomplete-list', incomplete.map(function (c) {
      var li = el('li');
      li.appendChild(el('span', null, c.ticker + ' · ' + c.requests + ' demande(s) · inscrit le ' + day(c.registered_at)));
      li.appendChild(el('span', 'tb-in-sub', (c.missing || []).join(' ; ')));
      return li;
    }));
    fill('rg-quarantine-list', quarantine.map(function (c) {
      var li = el('li');
      li.appendChild(el('span', null, c.ticker + ' · ' + c.requests + ' demande(s)'));
      li.appendChild(el('span', 'tb-in-sub', 'fin de quarantaine le ' + day(c.quarantine_until)));
      return li;
    }));
    fill('rg-manual-list', manual.map(function (m) {
      var li = el('li');
      li.appendChild(el('span', null, m.ticker + (m.name && m.name !== m.ticker ? ' · ' + m.name : '')));
      li.appendChild(el('span', 'tb-in-sub', 'inscrit le ' + day(m.registered_at) + ' · statut ' + (m.status || 'n/d')));
      return li;
    }));
  }

  async function load() {
    try {
      var r = await fetch(API);
      if (!r.ok) throw new Error('HTTP ' + r.status);
      render(await r.json());
    } catch (e) {
      setText('rg-status', 'indisponible (' + e.message + ')');
    }
  }

  window.addEventListener('DOMContentLoaded', function () {
    if (!document.getElementById('registry-section')) return;
    load();
    setInterval(load, 15 * 60 * 1000);
  });
})();
