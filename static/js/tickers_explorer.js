/**
 * Explorateur de Tickers — recherche catalogue SEC + registre dynamique
 */
(function(){
'use strict';

const API = '/economic/api/tickers';
const searchInput = document.getElementById('tkSearch');
const resultsDiv = document.getElementById('tkResults');
const watchedDiv = document.getElementById('tkWatched');
const countSpan = document.getElementById('tkWatchedCount');
const catInfo = document.getElementById('tkCatalogueInfo');

let debounceTimer = null;
let bootstrapPollers = {};

// ── Recherche ──────────────────────────────────────────────────────────

searchInput.addEventListener('input', function(){
  clearTimeout(debounceTimer);
  const q = this.value.trim();
  if(q.length < 1){ resultsDiv.style.display='none'; return; }
  debounceTimer = setTimeout(()=> doSearch(q), 300);
});

async function doSearch(q){
  try {
    const r = await fetch(`${API}/search?q=${encodeURIComponent(q)}&limit=20`);
    const data = await r.json();
    if(catInfo && data.catalogue){
      // Date du catalogue : un ticker introduit en bourse après elle n'y est pas
      const c = data.catalogue;
      const day = s => new Date(s).toLocaleDateString('fr-FR');
      const when = c.downloaded_at ? `téléchargé de la SEC le ${day(c.downloaded_at)}`
        : (c.file_modified_at ? `fichier du ${day(c.file_modified_at)}, date de téléchargement inconnue` : 'fichier absent');
      const last = c.last_attempt && c.last_attempt.success === false
        ? ` — dernière mise à jour échouée le ${day(c.last_attempt.at)} : ${c.last_attempt.reason}` : '';
      const y = data.yahoo;
      const yahoo = y ? (y.success ? ' ; Yahoo interrogé' : ` ; Yahoo indisponible : ${y.reason}`) : '';
      catInfo.textContent = `Catalogue : ${(c.count || 0).toLocaleString('fr-FR')} tickers SEC, ${when}${last}${yahoo}`;
    }
    renderResults(data.results || []);
  } catch(e){
    console.error('[TICKERS] search error:', e);
  }
}

function renderResults(results){
  if(!results.length){
    resultsDiv.innerHTML = '<div class="tk-empty">Aucun resultat</div>';
    resultsDiv.style.display='block';
    return;
  }
  resultsDiv.innerHTML = results.map(r => `
    <div class="tk-result-card">
      <div class="tk-result-info">
        <div class="tk-result-ticker">${esc(r.ticker)}</div>
        <div class="tk-result-name">${esc(r.name)}</div>
        <div class="tk-result-source">${esc(r.source)}${r.exchange_name ? ' · ' + esc(r.exchange_name) : ''}${r.candidate === false ? ' · hors calendrier du Trade-Bot' : ''}</div>
      </div>
      <button class="tk-btn" onclick="tkRegister('${esc(r.ticker)}','${esc(r.name).replace(/'/g,"\\'")}')">+ Ajouter</button>
    </div>
  `).join('');
  resultsDiv.style.display='grid';
}

// ── Register / Unregister ──────────────────────────────────────────────

window.tkRegister = async function(ticker, name){
  try {
    const r = await fetch(`${API}/register`, {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ticker, name})
    });
    const data = await r.json();
    if(data.success){
      if(data.not_candidate) alert(`${ticker} inscrit, mais pas candidat pour le Trade-Bot : ${data.not_candidate}`);
      loadWatched();
      if(data.bootstrap === 'dispatched'){
        startBootstrapPoller(ticker);
      }
    } else {
      alert(data.error || 'Erreur inscription');
    }
  } catch(e){
    console.error('[TICKERS] register error:', e);
  }
};

window.tkUnregister = async function(ticker){
  try {
    const r = await fetch(`${API}/unregister`, {
      method:'DELETE',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ticker})
    });
    const data = await r.json();
    if(data.success) loadWatched();
  } catch(e){
    console.error('[TICKERS] unregister error:', e);
  }
};

// ── Watched tickers ────────────────────────────────────────────────────

async function loadWatched(){
  try {
    const r = await fetch(`${API}/watched`);
    const data = await r.json();
    renderWatched(data.tickers || []);
    if(countSpan) countSpan.textContent = `(${data.count || 0})`;
  } catch(e){
    console.error('[TICKERS] load watched error:', e);
  }
}

function renderWatched(tickers){
  if(!tickers.length){
    watchedDiv.innerHTML = '<div class="tk-empty">Aucun ticker suivi. Recherchez et ajoutez des tickers ci-dessus.</div>';
    return;
  }
  watchedDiv.innerHTML = tickers.map(t => {
    const price = t.current_price != null ? t.current_price.toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2}) : '\u2014';
    const change = t.change_percent != null ? t.change_percent : null;
    const changeStr = change != null ? (change >= 0 ? `+${change}%` : `${change}%`) : '\u2014';
    const changeCls = change != null ? (change > 0 ? 'up' : change < 0 ? 'down' : 'stable') : 'stable';
    const statusCls = t.status || 'pending';
    const statusLabel = {active:'ACTIF', bootstrapping:'CHARGEMENT...', pending:'EN ATTENTE', error:'ERREUR'}[statusCls] || statusCls.toUpperCase();
    const spinner = statusCls === 'bootstrapping' ? '<span class="tk-spinner"></span>' : '';

    return `
    <div class="tk-watched-card">
      <div class="tk-watched-header">
        <div>
          <div class="tk-watched-ticker">${esc(t.ticker)}</div>
          <div class="tk-watched-name">${esc(t.name)}</div>
        </div>
        <button class="tk-btn danger" onclick="tkUnregister('${esc(t.ticker)}')">Retirer</button>
      </div>
      <div style="display:flex;align-items:baseline;gap:4px;margin-bottom:6px;">
        <span class="tk-watched-price">${price}</span>
        <span class="tk-watched-change ${changeCls}">${changeStr}</span>
      </div>
      <span class="tk-watched-status ${statusCls}">${spinner}${statusLabel}</span>
    </div>`;
  }).join('');

  tickers.forEach(t => {
    if(t.status === 'bootstrapping' || t.status === 'pending'){
      startBootstrapPoller(t.ticker);
    }
  });
}

// ── Bootstrap poller ───────────────────────────────────────────────────

function startBootstrapPoller(ticker){
  if(bootstrapPollers[ticker]) return;
  let attempts = 0;
  bootstrapPollers[ticker] = setInterval(async ()=>{
    attempts++;
    if(attempts > 60){ // 5 min max
      clearInterval(bootstrapPollers[ticker]);
      delete bootstrapPollers[ticker];
      return;
    }
    try {
      const r = await fetch(`${API}/watched`);
      const data = await r.json();
      const t = (data.tickers||[]).find(x => x.ticker === ticker);
      if(t && (t.status === 'active' || t.status === 'error')){
        clearInterval(bootstrapPollers[ticker]);
        delete bootstrapPollers[ticker];
        loadWatched();
      }
    } catch(e){}
  }, 5000);
}

// ── Utils ──────────────────────────────────────────────────────────────

function esc(s){
  if(!s) return '';
  const d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}

// ── Init ───────────────────────────────────────────────────────────────

loadWatched();
setInterval(loadWatched, 300000); // refresh auto 5min

})();
