/* ============================================================
   GEOPOL Analytics — Economic Dashboard Main JS
   v20260625b — Macro enrichi + Palmarès + Obligations
   ============================================================ */

const API = '/economic/api';
const MACRO = '/economic/api/macro';

function escH(s){ const d=document.createElement('div');d.textContent=String(s??'');return d.innerHTML; }

// Date d'observation d'un taux (lot 8 : taux en points datés) : « 18/12 » ; moyenne mensuelle : « moy. 11/2026 »
function fmtObsDate(p){
  if(!p||!p.date)return '';
  const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(String(p.date));
  if(!m)return '';
  return p.freq==='M' ? 'moy. '+m[2]+'/'+m[1] : m[3]+'/'+m[2];
}
function fmtNum(v){
  if(v==null||v==='')return '--';
  const n=parseFloat(v); if(isNaN(n))return '--';
  if(Math.abs(n)>=10000) return n.toLocaleString('fr-FR',{maximumFractionDigits:0});
  if(Math.abs(n)>=100)   return n.toLocaleString('fr-FR',{maximumFractionDigits:1});
  return n.toLocaleString('fr-FR',{minimumFractionDigits:2,maximumFractionDigits:2});
}

function badge(change){
  const c=parseFloat(change)||0;
  const cls = c>0?'eco-badge-up':(c<0?'eco-badge-down':'eco-badge-flat');
  const sign= c>=0?'+':''; const arrow=c>=0?'\u25B2':'\u25BC';
  return '<span class="eco-mini-badge '+cls+'">'+arrow+' '+sign+Math.abs(c).toFixed(2)+'%</span>';
}

function miniCard(name, value, unit, change){
  const unitEl = unit && unit!=='points' ? ' <span style="font-size:8px;color:var(--dim)">'+escH(unit)+'</span>' : '';
  return '<div class="eco-mini-card">' +
    '<span class="eco-mini-name" title="'+escH(name)+'">'+escH(name)+'</span>' +
    '<div style="display:flex;align-items:center;gap:4px">' +
      '<span class="eco-mini-val">'+fmtNum(value)+unitEl+'</span>' +
      (change != null ? badge(change) : '') +
    '</div>' +
  '</div>';
}

// ── State ──
let _moversData = null;

// Ligne du bandeau : variation absente (None côté serveur) → « — » sans flèche, jamais +0,00 % (audit en ligne, S2)
function tickerItemHTML(t){
  const pct=(typeof t.change_pct==='number'&&isFinite(t.change_pct))?t.change_pct:null;
  const cls=pct===null?'':(pct>=0?'ticker-up':'ticker-down');
  const chg=pct===null?'\u2014':((pct>=0?'\u25B2 +':'\u25BC ')+pct.toFixed(2)+'%');
  return '<div class="ticker-item">' +
    '<span class="ticker-name">'+escH(t.name)+'</span>' +
    '<span class="ticker-price">'+fmtNum(t.price)+'</span>' +
    '<span class="ticker-change '+cls+'">'+chg+'</span>' +
  '</div>';
}
let _activeTab = 'active';
let _chartInstance = null;

const DashboardEco = {

  async refresh(){
    document.getElementById('last-update-time').textContent='Chargement...';
    await Promise.all([
      this.loadTickerBand(),
      this.loadMarketMovers(),
      this.loadFearGreed(),
      this.loadKeyIndicators(),
      this.loadBankrate(),
      this.loadTrending(),
      this.loadRegional(),
      this.loadBondSignals(),
      this.loadSovereignYields(),
      this.loadFedPolicy(),
      this.loadPalmares(),
      this.loadWeoSnapshot(),
    ]);
    const now=new Date().toLocaleTimeString('fr-FR',{hour:'2-digit',minute:'2-digit',second:'2-digit'});
    document.getElementById('last-update-time').textContent='MaJ : '+now;
  },

  // ── Ticker Band ───────────────────────────────────
  async loadTickerBand(){
    try{
      const d=await fetch(MACRO+'/ticker-band').then(r=>r.json());
      if(!d.success||!d.data?.length)return;
      const band=document.getElementById('ticker-band');
      band.innerHTML=d.data.map(tickerItemHTML).join('');
    }catch(e){/* silent */}
  },

  // ── Market Movers ─────────────────────────────────
  async loadMarketMovers(){
    try{
      const d=await fetch(MACRO+'/movers').then(r=>r.json());
      if(!d.success)return;
      _moversData=d;
      this._renderMovers();
    }catch(e){
      document.getElementById('movers-body').innerHTML='<tr><td colspan="4" style="color:var(--dim);font-size:10px;padding:8px">Donn\u00e9es indisponibles</td></tr>';
    }
  },

  _renderMovers(){
    if(!_moversData)return;
    const list=_moversData[_activeTab]||[];
    const body=document.getElementById('movers-body');
    if(!list.length){
      // « Plus actifs » sans volume mesuré : la raison, pas une liste triée sur des zéros (audit en ligne, S2)
      const note=(_activeTab==='active'&&_moversData.active_note)?escH(_moversData.active_note):'--';
      body.innerHTML='<tr><td colspan="4" style="color:var(--dim);font-size:10px;padding:8px">'+note+'</td></tr>';
      return;
    }
    body.innerHTML=list.map(function(m){
      const pct=m.change_pct||0;
      const cls=pct>0?'ticker-up':(pct<0?'ticker-down':'');
      const sym=m.symbol||'';
      return '<tr>' +
        '<td>'+escH(m.name)+' <span class="sym">'+escH(sym)+'</span></td>' +
        '<td style="text-align:right">'+fmtNum(m.last)+'</td>' +
        '<td style="text-align:right" class="'+cls+'">'+(pct>=0?'+':'')+pct.toFixed(2)+'%</td>' +
        '<td style="text-align:center"><button onclick="DashboardEco.openChart(\''+escH(sym)+'\')" style="background:none;border:none;color:var(--dim);cursor:pointer;font-size:11px" title="Voir graphique">\u{1F4C8}</button></td>' +
      '</tr>';
    }).join('');
  },

  // ── Fear & Greed (Market composite — PAS crypto) ──
  async loadFearGreed(){
    try{
      // Market F&G composite (calculé par Celery depuis VIX, momentum, breadth, etc.)
      let d;
      try {
        d = await fetch(MACRO+'/market-fear-greed').then(r=>r.json());
      } catch(e) {}
      // Fallback crypto F&G uniquement si market indisponible
      if(!d || (d.value == null && !d.success) || d.warming) {
        d = await fetch(API+'/international/fear-greed').then(r=>r.json());
      }
      if(d.value==null||d.status==='warming')return;
      const v=d.value;
      const offset=110-(v/100)*110;
      const arc=document.getElementById('fg-arc');
      arc.style.strokeDashoffset=offset;
      const color=v<=25?'#f87171':v<=45?'#fbbf24':v<=55?'#94a3b8':v<=75?'#4ade80':'#22c55e';
      arc.style.stroke=color;
      document.getElementById('fg-val').textContent=v;
      document.getElementById('fg-val').style.color=color;
      const clsEl=document.getElementById('fg-class');
      clsEl.textContent=d.classification||'--';
      clsEl.style.background=color+'22';clsEl.style.color=color;
      if(d.fetched_at){
        clsEl.title='Mis \u00e0 jour: '+new Date(d.fetched_at).toLocaleString('fr-FR');
      }
      this._drawFgSparkline(d.history||[],color);
    }catch(e){/* silent */}
  },

  _drawFgSparkline(history, color){
    const canvas=document.getElementById('fg-spark');
    if(!canvas||!history.length)return;
    const ctx=canvas.getContext('2d');
    const dpr=window.devicePixelRatio||1;
    const w=canvas.clientWidth; const h=canvas.clientHeight;
    canvas.width=w*dpr; canvas.height=h*dpr;
    ctx.scale(dpr,dpr);
    const pts=history.slice().reverse();
    const len=pts.length; const pad=2;
    const xStep=(w-pad*2)/(len-1||1);
    ctx.clearRect(0,0,w,h);
    const grad=ctx.createLinearGradient(0,0,0,h);
    grad.addColorStop(0,color+'44');grad.addColorStop(1,color+'00');
    ctx.beginPath();
    ctx.moveTo(pad, h-pad-(pts[0].value/100)*(h-pad*2));
    for(let i=1;i<len;i++) ctx.lineTo(pad+i*xStep, h-pad-(pts[i].value/100)*(h-pad*2));
    ctx.lineTo(pad+(len-1)*xStep, h);ctx.lineTo(pad,h);ctx.closePath();
    ctx.fillStyle=grad;ctx.fill();
    ctx.beginPath();
    ctx.moveTo(pad, h-pad-(pts[0].value/100)*(h-pad*2));
    for(let i=1;i<len;i++) ctx.lineTo(pad+i*xStep, h-pad-(pts[i].value/100)*(h-pad*2));
    ctx.strokeStyle=color;ctx.lineWidth=1.5;ctx.stroke();
    const last=pts[len-1];
    const lx=pad+(len-1)*xStep; const ly=h-pad-(last.value/100)*(h-pad*2);
    ctx.beginPath();ctx.arc(lx,ly,2.5,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();
  },

  // ── Key Indicators (sidebar) ──────────────────────
  async loadKeyIndicators(){
    const el=document.getElementById('key-indicators');
    try{
      const d=await fetch(API+'/international/dashboard-summary').then(r=>r.json());
      if(!d.success||!d.data?.indicators?.length)throw new Error('empty');
      el.innerHTML=d.data.indicators.slice(0,6).map(function(i){
        return miniCard(i.name, i.value, i.unit==='points'?'':(i.unit||''), i.change_percent);
      }).join('');
    }catch(e){el.innerHTML='<div style="font-size:10px;color:var(--dim);padding:4px">--</div>';}
  },

  // ── Bankrate Monitor ──────────────────────────────
  async loadBankrate(){
    const el=document.getElementById('bankrate-panel');
    try{
      const d=await fetch(MACRO+'/fred/bankrate').then(r=>r.json());
      if(!d.success||!d.data)throw new Error('empty');
      const data=d.data;
      const LABELS={
        MORTGAGE30US:'Hyp. 30Y', MORTGAGE15US:'Hyp. 15Y', DPRIME:'Prime',
        CD6NRNJ:'CD 6M', MMNRNJ:'Money Mkt', TERMCBCCALLNS:'Carte Cr.'
      };
      const keys=Object.keys(data);
      if(!keys.length)throw new Error('empty');
      el.innerHTML=keys.map(function(k){
        const s=data[k];
        if(!s||!s.latest_value)return '';
        const label=LABELS[k]||s.title||k;
        return miniCard(label, s.latest_value, '%', null);
      }).filter(Boolean).join('');
    }catch(e){el.innerHTML='<div style="font-size:10px;color:var(--dim);padding:4px">En attente...</div>';}
  },

  // ── Bond Signals (obligations) ────────────────────
  async loadBondSignals(){
    const yieldsEl=document.getElementById('bond-yields');
    const signalsEl=document.getElementById('bond-signals');
    try{
      const d=await fetch(MACRO+'/bonds/signals').then(r=>r.json());
      if(!d.success)throw new Error('empty');

      // Rendements
      const summary=d.summary||[];
      if(summary.length){
        yieldsEl.innerHTML=summary.map(function(s){
          const when=fmtObsDate(s);
          const src=s.source&&s.source!=='calc'?s.source:'';
          return '<div class="bond-yield-row" title="'+escH(src+(s.date?' · '+s.date:''))+'">' +
            '<span style="color:var(--dim)">'+escH(s.name)+(when?' <span style="font-size:9px">'+escH(when)+'</span>':'')+'</span>' +
            '<span style="color:var(--text);font-weight:600">'+fmtNum(s.value)+' '+escH(s.unit)+'</span>' +
          '</div>';
        }).join('');
      } else {
        yieldsEl.innerHTML='<div style="font-size:10px;color:var(--dim);padding:4px">En attente...</div>';
      }

      // Signaux d'interprétation
      const signals=d.signals||[];
      if(signals.length){
        signalsEl.innerHTML=signals.map(function(s){
          return '<div class="bond-signal" style="background:'+s.color+'22;color:'+s.color+'" title="'+escH(s.description)+'">' +
            s.badge +
          '</div>';
        }).join('');
      } else {
        signalsEl.innerHTML='<div style="font-size:9px;color:var(--dim);padding:2px">Pas de signal actif</div>';
      }
    }catch(e){
      yieldsEl.innerHTML='<div style="font-size:10px;color:var(--dim);padding:4px">En attente...</div>';
      signalsEl.innerHTML='';
    }
  },

  // ── Rendements Souverains G7 ───────────────────────
  async loadSovereignYields(){
    const yEl=document.getElementById('sovereign-yields-panel');
    const sEl=document.getElementById('sovereign-spreads-panel');
    if(!yEl)return;
    try{
      const d=await fetch(MACRO+'/bonds/sovereign').then(r=>r.json());
      if(!d.success)throw new Error('empty');

      const yields=d.yields||{};
      const points=d.yield_points||{};
      const monthly=d.monthly||{};
      const LABELS={
        us_10y:'US Treasury',us_2y:'US 2Y',us_5y:'US 5Y',us_30y:'US 30Y',
        fr_10y:'OAT France',de_10y:'Bund Allemagne',jp_10y:'JGB Japon',
        gb_10y:'Gilt Royaume-Uni',it_10y:'BTP Italie',es_10y:'Bonos Espagne',
        ca_10y:'Canada 10Y'
      };
      const FLAGS={
        us_10y:'\uD83C\uDDFA\uD83C\uDDF8',fr_10y:'\uD83C\uDDEB\uD83C\uDDF7',
        de_10y:'\uD83C\uDDE9\uD83C\uDDEA',jp_10y:'\uD83C\uDDEF\uD83C\uDDF5',
        gb_10y:'\uD83C\uDDEC\uD83C\uDDE7',it_10y:'\uD83C\uDDEE\uD83C\uDDF9',
        es_10y:'\uD83C\uDDEA\uD83C\uDDF8',ca_10y:'\uD83C\uDDE8\uD83C\uDDE6'
      };
      const ORDER=['us_10y','de_10y','fr_10y','gb_10y','jp_10y','it_10y','es_10y','ca_10y'];

      // Taux quotidien frais si publié, sinon moyenne mensuelle OCDE, chacun avec sa date
      const rows=ORDER.map(function(k){
        const p=yields[k]!=null?(points[k]||{value:yields[k]}):monthly[k];
        if(!p||p.value==null)return '';
        const when=fmtObsDate(p);
        return '<div class="bond-yield-row" style="justify-content:space-between" title="'+escH((p.source||'')+(p.series?' · '+p.series:''))+'">'+
          '<span style="color:var(--dim)">'+(FLAGS[k]||'')+' '+(LABELS[k]||k)+(when?' <span style="font-size:9px">'+escH(when)+'</span>':'')+'</span>'+
          '<span style="color:var(--text);font-weight:600">'+fmtNum(p.value)+' %</span>'+
        '</div>';
      }).join('');
      yEl.innerHTML=rows||'<div style="font-size:10px;color:var(--dim);padding:4px">En attente...</div>';

      // Spreads vs Bund
      const spreads=d.spreads_vs_bund||{};
      const spreadPts=d.spread_points||{};
      const spreadKeys=Object.keys(spreads);
      if(sEl && spreadKeys.length){
        sEl.innerHTML='<div style="font-size:9px;color:var(--dim);margin-bottom:2px">Spreads vs Bund (bps)</div>'+
          spreadKeys.map(function(k){
            const v=spreads[k];
            const col=v>150?'#ef4444':(v>80?'#fbbf24':'#4ade80');
            const when=fmtObsDate(spreadPts[k]);
            return '<div class="bond-yield-row" style="justify-content:space-between">'+
              '<span style="color:var(--dim)">'+escH(k)+(when?' <span style="font-size:9px">'+escH(when)+'</span>':'')+'</span>'+
              '<span style="color:'+col+';font-weight:600">'+v.toFixed(0)+' bps</span>'+
            '</div>';
          }).join('');
      }
    }catch(e){
      yEl.innerHTML='<div style="font-size:10px;color:var(--dim);padding:4px">En attente...</div>';
    }
  },

  // ── FED Policy & Taux Reels ──────────────────────
  async loadFedPolicy(){
    const el=document.getElementById('fed-policy-panel');
    if(!el)return;
    try{
      const [rr,be,fp]=await Promise.all([
        fetch(MACRO+'/fred/real-rates').then(function(r){return r.json()}).catch(function(){return {}}),
        fetch(MACRO+'/fred/breakeven').then(function(r){return r.json()}).catch(function(){return {}}),
        fetch(MACRO+'/fred/fed-policy').then(function(r){return r.json()}).catch(function(){return {}})
      ]);

      var html='';

      // Taux reels TIPS
      var rrData=(rr.data||rr);
      if(rrData && typeof rrData==='object'){
        var TIPS_LABELS={'DFII5':'TIPS 5Y','DFII10':'TIPS 10Y','DFII20':'TIPS 20Y','DFII30':'TIPS 30Y'};
        html+='<div style="font-size:9px;color:var(--dim);margin-bottom:2px">Taux reels TIPS</div>';
        ['DFII5','DFII10','DFII20','DFII30'].forEach(function(k){
          var s=rrData[k];
          if(s && s.latest_value!=null){
            var v=parseFloat(s.latest_value);
            var col=v<0?'#ef4444':'#4ade80';
            html+='<div class="bond-yield-row" style="justify-content:space-between">'+
              '<span style="color:var(--dim)">'+(TIPS_LABELS[k]||k)+'</span>'+
              '<span style="color:'+col+';font-weight:600">'+v.toFixed(2)+' %</span>'+
            '</div>';
          }
        });
      }

      // Breakeven inflation
      var beData=(be.data||be);
      if(beData && typeof beData==='object'){
        var BE_LABELS={'T5YIE':'Breakeven 5Y','T10YIE':'Breakeven 10Y','T5YIFR':'Forward 5Y-5Y'};
        html+='<div style="font-size:9px;color:var(--dim);margin:4px 0 2px">Anticipations inflation</div>';
        ['T5YIE','T10YIE','T5YIFR'].forEach(function(k){
          var s=beData[k];
          if(s && s.latest_value!=null){
            var v=parseFloat(s.latest_value);
            var col=(v>3||v<1.5)?'#fbbf24':'#4ade80';
            html+='<div class="bond-yield-row" style="justify-content:space-between">'+
              '<span style="color:var(--dim)">'+(BE_LABELS[k]||k)+'</span>'+
              '<span style="color:'+col+';font-weight:600">'+v.toFixed(2)+' %</span>'+
            '</div>';
          }
        });
      }

      // FED policy (bilan + SOFR + term premium)
      var fpData=(fp.data||fp);
      if(fpData && typeof fpData==='object'){
        html+='<div style="font-size:9px;color:var(--dim);margin:4px 0 2px">Politique FED</div>';
        var FP_LABELS={
          'WALCL':'Bilan FED ($Md)',
          'RRPONTSYD':'Reverse Repo ($Md)',
          'SOFR':'SOFR',
          'ACMTP10':'Term Premium 10Y'
        };
        ['WALCL','RRPONTSYD','SOFR','ACMTP10'].forEach(function(k){
          var s=fpData[k];
          if(s && s.latest_value!=null){
            var v=parseFloat(s.latest_value);
            var display;
            if(k==='WALCL'||k==='RRPONTSYD'){
              display=(v/1000).toFixed(1)+' T$';
            } else if(k==='SOFR'||k==='ACMTP10'){
              display=v.toFixed(2)+' %';
            } else {
              display=fmtNum(v);
            }
            html+='<div class="bond-yield-row" style="justify-content:space-between">'+
              '<span style="color:var(--dim)">'+(FP_LABELS[k]||k)+'</span>'+
              '<span style="color:var(--text);font-weight:600">'+display+'</span>'+
            '</div>';
          }
        });
      }

      el.innerHTML=html||'<div style="font-size:10px;color:var(--dim);padding:4px">En attente...</div>';
    }catch(e){
      el.innerHTML='<div style="font-size:10px;color:var(--dim);padding:4px">En attente...</div>';
    }
  },

  // ── Palmarès Top 10 Hausse / Baisse ───────────────
  async loadPalmares(){
    const el=document.getElementById('palmares-container');
    try{
      const d=await fetch(MACRO+'/movers').then(r=>r.json());
      if(!d.success)throw new Error('empty');
      const gainers=(d.gainers||[]).slice(0,10);
      const losers=(d.losers||[]).slice(0,10);

      function renderCol(items, isUp){
        if(!items.length) return '<div style="font-size:10px;color:var(--dim);padding:4px">--</div>';
        return items.map(function(m,i){
          const pct=m.change_pct||0;
          const cls=isUp?'ticker-up':'ticker-down';
          const sym=m.symbol||'';
          return '<div class="palmares-item">' +
            '<span style="color:var(--dim);width:16px">'+(i+1)+'.</span>' +
            '<span style="color:var(--text);flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="'+escH(m.name)+'">'+escH(m.name||sym)+'</span>' +
            '<span style="margin:0 6px;color:var(--text)">'+fmtNum(m.last)+'</span>' +
            '<span class="'+cls+'" style="font-weight:700;min-width:60px;text-align:right">'+(pct>=0?'+':'')+pct.toFixed(2)+'%</span>' +
            '<button onclick="DashboardEco.openChart(\''+escH(sym)+'\')" style="background:none;border:none;color:var(--dim);cursor:pointer;font-size:10px;margin-left:4px" title="Chart">\u{1F4C8}</button>' +
          '</div>';
        }).join('');
      }

      el.innerHTML =
        '<div class="palmares-col">' +
          '<div class="eco-section-title" style="color:#4ade80">\u25B2 TOP HAUSSE</div>' +
          renderCol(gainers, true) +
        '</div>' +
        '<div class="palmares-col">' +
          '<div class="eco-section-title" style="color:#f87171">\u25BC TOP BAISSE</div>' +
          renderCol(losers, false) +
        '</div>';
    }catch(e){
      el.innerHTML='<div style="font-size:10px;color:var(--dim);padding:8px;grid-column:1/-1">En attente du cache...</div>';
    }
  },

  // ── WEO Snapshot (macro pulse aside) ──────────────
  async loadWeoSnapshot(){
    const el=document.getElementById('weo-snapshot');
    try{
      const d=await fetch(MACRO+'/imf/weo').then(r=>r.json());
      if(!d.data)throw new Error('empty');
      const countries=d.data;
      const keys=Object.keys(countries).slice(0,8);
      if(!keys.length)throw new Error('empty');
      el.innerHTML=keys.map(function(code){
        const c=countries[code];
        const gdp=c.gdp_growth!=null?(typeof c.gdp_growth==='object'?c.gdp_growth.value:c.gdp_growth).toFixed(1)+'%':'--';
        const inf=c.inflation!=null?(typeof c.inflation==='object'?c.inflation.value:c.inflation).toFixed(1)+'%':'--';
        return '<a href="/economic/country/'+escH(code)+'" class="eco-mini-card" style="text-decoration:none;cursor:pointer">' +
          '<span class="eco-mini-name" title="Fiche '+escH(code)+'">'+escH(code)+'</span>' +
          '<div style="display:flex;gap:8px;font-family:var(--mono);font-size:9px">' +
            '<span style="color:var(--accent)" title="PIB">'+gdp+'</span>' +
            '<span style="color:var(--warn)" title="Inflation">'+inf+'</span>' +
          '</div>' +
        '</a>';
      }).join('');
    }catch(e){el.innerHTML='<div style="font-size:10px;color:var(--dim);padding:4px">En attente...</div>';}
  },

  // ── Trending ──────────────────────────────────────
  async loadTrending(){
    const el=document.getElementById('trending-list');
    try{
      const d=await fetch(API+'/markets/dashboard').then(r=>r.text()).then(function(t){return JSON.parse(t.replace(/\bNaN\b/g,'null').replace(/\bInfinity\b/g,'null'));});
      if(!d.success)throw new Error('empty');
      this._renderConnectors(d.connector_status||{});
      const items=(d.indices||[]).slice(0,8);
      if(!items.length)throw new Error('empty');
      el.innerHTML=items.map(function(i){
        const pct=parseFloat(i.change_pct)||0;
        const cls=pct>=0?'ticker-up':'ticker-down';
        return '<div class="trending-item">' +
          '<span class="trending-name">'+escH(i.name||i.symbol)+'</span>' +
          '<span class="trending-pct '+cls+'">'+(pct>=0?'+':'')+pct.toFixed(2)+'%</span>' +
        '</div>';
      }).join('');
    }catch(e){el.innerHTML='<div style="font-size:10px;color:var(--dim);padding:4px">--</div>';}
  },

  // ── Regional Summary ──────────────────────────────
  async loadRegional(){
    const el=document.getElementById('regional-summary');
    try{
      const d=await fetch(API+'/markets/dashboard').then(r=>r.text()).then(function(t){return JSON.parse(t.replace(/\bNaN\b/g,'null').replace(/\bInfinity\b/g,'null'));});
      if(!d.success)throw new Error('empty');
      const indices=d.indices||[];
      const REGION_MAP={USA:'us',europe:'eu',UK:'eu',asia:'asia'};
      const grouped={us:[],eu:[],asia:[]};
      indices.forEach(function(i){
        var bucket=REGION_MAP[i.region||'']||null;
        if(bucket) grouped[bucket].push(i);
      });
      var FLAGS={us:'\uD83C\uDDFA\uD83C\uDDF8',eu:'\uD83C\uDDEA\uD83C\uDDFA',asia:'\uD83C\uDDE8\uD83C\uDDF3'};
      var LABELS={us:'US',eu:'EU',asia:'ASIA'};
      var html=[];
      ['us','eu','asia'].forEach(function(reg){
        var items=grouped[reg];
        if(!items||!items.length)return;
        var row='<div class="region-row"><span class="region-flag">'+(FLAGS[reg]||'')+'</span><span style="font-size:9px;font-family:var(--mono);color:var(--dim);width:32px">'+(LABELS[reg]||reg)+'</span><div class="region-items">';
        items.slice(0,4).forEach(function(i){
          var pct=parseFloat(i.change_pct)||0;
          var cls=pct>=0?'ticker-up':'ticker-down';
          row+='<span class="region-item"><span style="color:var(--text)">'+escH(i.name||i.symbol)+'</span> <span class="'+cls+'">'+(pct>=0?'+':'')+pct.toFixed(1)+'%</span></span>';
        });
        row+='</div></div>';
        html.push(row);
      });
      el.innerHTML=html.join('')||'<div style="font-size:10px;color:var(--dim)">--</div>';
    }catch(e){el.innerHTML='<div style="font-size:10px;color:var(--dim)">--</div>';}
  },

  // ── Chart Modal (graphique progression) ───────────
  async openChart(ticker){
    if(!ticker)return;
    const modal=document.getElementById('chart-modal');
    const title=document.getElementById('chart-modal-title');
    const canvas=document.getElementById('chart-modal-canvas');
    title.textContent=ticker+' — Historique 30 jours';
    modal.classList.add('active');

    try{
      const d=await fetch(MACRO+'/history/'+encodeURIComponent(ticker)).then(r=>r.json());
      if(!d.success||!d.data?.length){
        title.textContent=ticker+' — Pas de donn\u00e9es historiques';
        return;
      }
      const labels=d.data.map(function(p){return p.date.slice(5);});
      const values=d.data.map(function(p){return p.close;});

      if(_chartInstance) _chartInstance.destroy();
      _chartInstance=new Chart(canvas,{
        type:'line',
        data:{
          labels:labels,
          datasets:[{
            label:ticker,
            data:values,
            borderColor:'#64f0c8',
            backgroundColor:'rgba(100,240,200,0.1)',
            fill:true,
            tension:0.3,
            pointRadius:1,
            borderWidth:2,
          }]
        },
        options:{
          responsive:true,
          maintainAspectRatio:false,
          plugins:{legend:{display:false}},
          scales:{
            x:{ticks:{color:'#6a8a82',font:{size:9,family:"'IBM Plex Mono'"}},grid:{color:'rgba(100,240,200,0.06)'}},
            y:{ticks:{color:'#6a8a82',font:{size:9,family:"'IBM Plex Mono'"}},grid:{color:'rgba(100,240,200,0.06)'}},
          }
        }
      });
    }catch(e){
      title.textContent=ticker+' — Erreur chargement';
    }
  },

  closeChart(){
    document.getElementById('chart-modal').classList.remove('active');
    if(_chartInstance){_chartInstance.destroy();_chartInstance=null;}
  },

  _renderConnectors(status){
    const c=document.getElementById('connector-status-header');
    if(!c||!Object.keys(status).length)return;
    c.innerHTML=Object.entries(status).map(function(e){
      var n=e[0],info=e[1];
      var s=info.status||(info.available?'ok':'down');
      var cls=s==='ok'?'conn-ok':(s==='degraded'?'conn-deg':'conn-down');
      return '<span><span class="conn-dot '+cls+'"></span><span style="font-size:8px">'+escH(n)+'</span></span>';
    }).join('');
  }
};

// ── Movers tab switching ──
document.querySelectorAll('.movers-tab').forEach(function(btn){
  btn.addEventListener('click',function(){
    document.querySelectorAll('.movers-tab').forEach(function(b){b.classList.remove('active');});
    btn.classList.add('active');
    _activeTab=btn.getAttribute('data-tab');
    DashboardEco._renderMovers();
  });
});

// ── Close chart on overlay click ──
document.addEventListener('click',function(e){
  if(e.target.classList.contains('chart-modal-overlay')) DashboardEco.closeChart();
});

// ── Init ──
document.addEventListener('DOMContentLoaded',function(){DashboardEco.refresh();});
