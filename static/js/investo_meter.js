/**
 * Investo-Meter V2 — Vanilla JS IIFE
 * S1: Core (data, helpers, state, router, KPI strip, ticker, tabbar)
 */
(function(){
'use strict';

const API = '/investo-meter/api';

// ═══════════════════════════════════════════════════════════════
// Mock data (mirrors inv-data.js for offline/dev)
// ═══════════════════════════════════════════════════════════════
var INV_COUNTRIES=[
  {code:"FR",label:"France",flag:"FR",risk:28,riskDelta:+1,lat:46.5,lon:2.5},
  {code:"DE",label:"Allemagne",flag:"DE",risk:24,riskDelta:0,lat:51,lon:10},
  {code:"US",label:"\u00c9tats-Unis",flag:"US",risk:46,riskDelta:+4,lat:39,lon:-98},
  {code:"CN",label:"Chine",flag:"CN",risk:71,riskDelta:+5,lat:35,lon:105},
  {code:"RU",label:"Russie",flag:"RU",risk:88,riskDelta:-2,lat:60,lon:90},
  {code:"SA",label:"Arabie saoud.",flag:"SA",risk:62,riskDelta:+1,lat:24,lon:45},
  {code:"BR",label:"Br\u00e9sil",flag:"BR",risk:49,riskDelta:-1,lat:-10,lon:-55},
  {code:"AU",label:"Australie",flag:"AU",risk:18,riskDelta:0,lat:-25,lon:135},
  {code:"CD",label:"RDC",flag:"CD",risk:81,riskDelta:+3,lat:-2,lon:23},
  {code:"TW",label:"Ta\u00efwan",flag:"TW",risk:74,riskDelta:+2,lat:23.5,lon:121},
];

var INV_SECTORS=[
  {id:"energy",label:"\u00c9nergie",short:"ENRG",color:"var(--inv-warn)"},
  {id:"metals",label:"M\u00e9taux critiques",short:"METL",color:"var(--inv-aia)"},
  {id:"rare",label:"Terres rares",short:"RARE",color:"var(--inv-risk-mod)"},
  {id:"semi",label:"Semi-conducteurs",short:"SEMI",color:"#a78bfa"},
  {id:"agri",label:"Agriculture",short:"AGRI",color:"#34d399"},
  {id:"defense",label:"D\u00e9fense",short:"DEFN",color:"var(--inv-danger)"},
  {id:"health",label:"Sant\u00e9 & Pharma",short:"HLTH",color:"#38bdf8"},
  {id:"finance",label:"Finance",short:"FIN",color:"#f59e0b",heatmap:false},
  {id:"real_estate",label:"Immobilier",short:"RE",color:"#c084fc",heatmap:false},
  {id:"telecom",label:"T\u00e9l\u00e9com & M\u00e9dia",short:"TEL",color:"#60a5fa",heatmap:false},
  {id:"consumer",label:"Consommation",short:"CONS",color:"#fb7185",heatmap:false},
  {id:"industrial",label:"Industrie",short:"INDU",color:"#94a3b8",heatmap:false},
  {id:"tech",label:"Tech & Logiciel",short:"TECH",color:"#818cf8",heatmap:false},
];

var INV_HEATMAP_DELTAS={};  // {FR:{energy:+5,metals:-3},...} — deltas depuis le dernier cycle
var INV_OMEGA=null;          // {risk_level:'HIGH',factor:1.08} — modulateur systemique

var INV_HEATMAP={
  FR:{energy:38,metals:22,rare:12,semi:28,agri:64,defense:71,health:62},
  DE:{energy:52,metals:41,rare:18,semi:44,agri:38,defense:58,health:58},
  US:{energy:71,metals:62,rare:48,semi:84,agri:76,defense:92,health:85},
  CN:{energy:88,metals:91,rare:96,semi:88,agri:72,defense:84,health:68},
  RU:{energy:94,metals:78,rare:58,semi:14,agri:67,defense:88,health:22},
  SA:{energy:96,metals:12,rare:8,semi:6,agri:22,defense:41,health:15},
  BR:{energy:62,metals:71,rare:41,semi:18,agri:88,defense:28,health:35},
  AU:{energy:58,metals:84,rare:71,semi:12,agri:64,defense:36,health:45},
  CD:{energy:32,metals:92,rare:88,semi:4,agri:18,defense:12,health:5},
  TW:{energy:18,metals:24,rare:12,semi:98,agri:22,defense:64,health:42},
};

var INV_ASSETS=[
  {ticker:"BRENT",name:"Brent crude oil",cls:"commodity",price:null,ccy:"USD/bbl",chg:null,chg7d:null,spark:[],expo:["RU","SA","US"],sector:"energy",geoScore:null},
  {ticker:"NG",name:"Natural gas (Henry)",cls:"commodity",price:null,ccy:"USD/MMBtu",chg:null,chg7d:null,spark:[],expo:["US","RU","QA"],sector:"energy",geoScore:null},
  {ticker:"CU",name:"Copper (LME 3M)",cls:"commodity",price:null,ccy:"USD/t",chg:null,chg7d:null,spark:[],expo:["CN","CD","CL"],sector:"metals",geoScore:null},
  {ticker:"LI",name:"Lithium carbonate",cls:"commodity",price:null,ccy:"CNY/t",chg:null,chg7d:null,spark:[],expo:["CN","AU","CL"],sector:"metals",geoScore:null},
  {ticker:"NDPR",name:"Neodymium-praseodymium",cls:"commodity",price:null,ccy:"CNY/t",chg:null,chg7d:null,spark:[],expo:["CN","AU"],sector:"rare",geoScore:null},
  {ticker:"DYS",name:"Dysprosium oxide",cls:"commodity",price:null,ccy:"USD/kg",chg:null,chg7d:null,spark:[],expo:["CN"],sector:"rare",geoScore:null},
  {ticker:"URA",name:"Uranium ETF",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["CA","AU","RU"],sector:"energy",geoScore:null},
  {ticker:"REMX",name:"Rare Earth/Strat. ETF",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["CN","AU","US"],sector:"rare",geoScore:null},
  {ticker:"ITA",name:"Aerospace & Defense",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["US","FR","GB"],sector:"defense",geoScore:null},
  {ticker:"SOXX",name:"Semiconductor ETF",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["TW","US","KR"],sector:"semi",geoScore:null},
  {ticker:"OAT 10Y",name:"France 10Y sov.",cls:"bond",price:null,ccy:"%",chg:null,chg7d:null,spark:[],expo:["FR"],sector:"\u2014",geoScore:null},
  {ticker:"BUND 10Y",name:"Germany 10Y sov.",cls:"bond",price:null,ccy:"%",chg:null,chg7d:null,spark:[],expo:["DE"],sector:"\u2014",geoScore:null},
  {ticker:"UST 10Y",name:"US Treasury 10Y",cls:"bond",price:null,ccy:"%",chg:null,chg7d:null,spark:[],expo:["US"],sector:"\u2014",geoScore:null},
  {ticker:"JGB 10Y",name:"Japan 10Y sov.",cls:"bond",price:null,ccy:"%",chg:null,chg7d:null,spark:[],expo:["JP"],sector:"\u2014",geoScore:null},
  {ticker:"BTC",name:"Bitcoin",cls:"crypto",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["\u2014"],sector:"\u2014",geoScore:null},
  {ticker:"ETH",name:"Ethereum",cls:"crypto",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["\u2014"],sector:"\u2014",geoScore:null},
  {ticker:"XLF",name:"Financial Select ETF",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["US","GB"],sector:"finance",geoScore:null},
  {ticker:"VNQ",name:"Real Estate ETF",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["US"],sector:"real_estate",geoScore:null},
  {ticker:"XLC",name:"Communication Svc ETF",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["US","CN"],sector:"telecom",geoScore:null},
  {ticker:"XLP",name:"Consumer Staples ETF",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["US","DE"],sector:"consumer",geoScore:null},
  {ticker:"XLI",name:"Industrials ETF",cls:"etf",price:null,ccy:"USD",chg:null,chg7d:null,spark:[],expo:["US","DE","CN"],sector:"industrial",geoScore:null},
];

var INV_INSIGHT=null; // loaded from API

var INV_ALERTS=[]; // loaded from API
var INV_ALERTS_META={computed_at:null,warming:false}; // date du dernier calcul serveur (« calmes » ≠ « pas encore calculées »)

var INV_REPORTS=[]; // loaded from API

var INV_WEAK_SIGNALS=[]; // loaded from API

var INV_RISK_INDEX_HISTORY=[]; // loaded from API /risk-history

// ── Visual customization — themes, density, accent palette ──
var INV_THEMES={
  'default':{},
  bloomberg:{
    '--inv-bg':'#0a0e1a','--inv-bg2':'#0d1220',
    '--inv-accent':'#3b82f6','--inv-text':'#dce4f0','--inv-dim':'#6a7a9a',
    '--inv-warn':'#f59e0b','--inv-danger':'#ef4444',
    '--inv-panel':'rgba(14,20,36,.72)','--inv-border':'rgba(255,255,255,.07)',
    '--inv-up':'#22c55e','--inv-down':'#ef4444','--inv-flat':'#6a7a9a',
    '--inv-aia':'#a78bfa',
    '--inv-risk-low':'#22c55e','--inv-risk-mod':'#3b82f6',
    '--inv-risk-high':'#f59e0b','--inv-risk-crit':'#ef4444',
    '--inv-topbar-bg':'rgba(10,14,26,.92)'
  },
  trading:{
    '--inv-bg':'#12100a','--inv-bg2':'#18140e',
    '--inv-accent':'#f59e0b','--inv-text':'#ece4d8','--inv-dim':'#8a7a5a',
    '--inv-warn':'#fb923c','--inv-danger':'#ef4444',
    '--inv-panel':'rgba(28,24,14,.72)','--inv-border':'rgba(255,255,255,.08)',
    '--inv-up':'#22c55e','--inv-down':'#ef4444','--inv-flat':'#8a7a5a',
    '--inv-aia':'#d4a4ff',
    '--inv-risk-low':'#22c55e','--inv-risk-mod':'#f59e0b',
    '--inv-risk-high':'#fb923c','--inv-risk-crit':'#ef4444',
    '--inv-topbar-bg':'rgba(18,16,10,.92)'
  },
  light:{
    '--inv-bg':'#f5f5f0','--inv-bg2':'#eaeae5',
    '--inv-accent':'#0d9488','--inv-text':'#1a1a1a','--inv-dim':'#6b7280',
    '--inv-warn':'#d97706','--inv-danger':'#dc2626',
    '--inv-panel':'rgba(255,255,255,.85)','--inv-border':'rgba(0,0,0,.1)',
    '--inv-up':'#16a34a','--inv-down':'#dc2626','--inv-flat':'#6b7280',
    '--inv-aia':'#7c3aed',
    '--inv-risk-low':'#16a34a','--inv-risk-mod':'#2563eb',
    '--inv-risk-high':'#d97706','--inv-risk-crit':'#dc2626',
    '--inv-topbar-bg':'rgba(245,245,240,.95)'
  }
};
// zoom : la plupart des tailles sont en px dans le HTML genere, --inv-fs seul
// ne changeait presque rien a l'affichage
var INV_DENSITIES={
  compact:{'--inv-fs':'12px',zoom:0.92},
  normal:{'--inv-fs':'13px',zoom:1},
  comfortable:{'--inv-fs':'14px',zoom:1.1}
};
var INV_ACCENT_PALETTE=['#64f0c8','#3b82f6','#f59e0b','#ef4444','#a78bfa','#22c55e','#ec4899','#06b6d4'];
var INV_THEME_LABELS={'default':'Terminal','bloomberg':'Bloomberg','trading':'Trading','light':'Light'};

var INV_TIMELINE_EVENTS=[]; // populated from alerts after API load

// (portefeuille fictif INV_PORTFOLIO retire : jamais utilise)

// KPI sparklines — empty until API loads
var INV_VIX_HISTORY=[];
var INV_FG_HISTORY=[];
var INV_SIGNALS_HISTORY=[];
var INV_ALERTS_HISTORY=[];

var INV_KPI={
  riskIndex:{label:"Indice de risque",value:null,unit:"/100",history:[],kind:"risk"},
  signals:{label:"Signaux faibles",value:null,unit:"actifs",history:[],kind:"count-amber"},
  alerts:{label:"Alertes",value:null,unit:"actives",history:[],kind:"count-alert"},
  vix:{label:"VIX",value:null,unit:"vol. S&P",history:[],kind:"vix"},
  fearGreed:{label:"Fear & Greed",value:null,unit:"composite",history:[],kind:"fg"},
};

// Search universe
var INV_SEARCH_EXTRA=[
  {ticker:"GOLD",name:"Or \u2014 spot",cls:"commodity",price:null,ccy:"USD/oz",sector:"metals",geoScore:41},
  {ticker:"SILVER",name:"Argent \u2014 spot",cls:"commodity",price:null,ccy:"USD/oz",sector:"metals",geoScore:38},
  {ticker:"WHEAT",name:"Bl\u00e9 (CBOT)",cls:"commodity",price:null,ccy:"USc/bu",sector:"agri",geoScore:56},
  {ticker:"CORN",name:"Ma\u00efs (CBOT)",cls:"commodity",price:null,ccy:"USc/bu",sector:"agri",geoScore:44},
  {ticker:"COBALT",name:"Cobalt (LME)",cls:"commodity",price:null,ccy:"USD/t",sector:"metals",geoScore:86},
  {ticker:"NVDA",name:"NVIDIA Corp.",cls:"equity",price:null,ccy:"USD",sector:"semi",geoScore:64},
  {ticker:"TSM",name:"TSMC (ADR)",cls:"equity",price:null,ccy:"USD",sector:"semi",geoScore:88},
  {ticker:"LMT",name:"Lockheed Martin",cls:"equity",price:null,ccy:"USD",sector:"defense",geoScore:36},
  {ticker:"RTX",name:"RTX Corp.",cls:"equity",price:null,ccy:"USD",sector:"defense",geoScore:34},
  {ticker:"XOM",name:"ExxonMobil",cls:"equity",price:null,ccy:"USD",sector:"energy",geoScore:52},
  {ticker:"MP",name:"MP Materials",cls:"equity",price:null,ccy:"USD",sector:"rare",geoScore:74},
  {ticker:"LYC",name:"Lynas Rare Earths",cls:"equity",price:null,ccy:"AUD",sector:"rare",geoScore:68},
];
var INV_SEARCH_UNIVERSE=(function(){
  var seen={},out=[];
  INV_ASSETS.concat(INV_SEARCH_EXTRA).forEach(function(a){
    if(seen[a.ticker]) return;
    seen[a.ticker]=1;
    out.push({ticker:a.ticker,name:a.name,cls:a.cls,price:a.price,ccy:a.ccy,sector:a.sector,geoScore:a.geoScore});
  });
  return out;
})();

const INV_DEFAULT_WATCHLIST=[];
const INV_DEFAULT_PORTFOLIO=[];

// Simulator — populated from countries API risk_breakdown
var INV_COUNTRY_FACTORS={};
const INV_SIM_PRESETS=[
  {id:"balance",label:"\u00c9quilibre",w:{corruption:0.25,sanctions:0.25,conflicts:0.25,governance:0.25}},
  {id:"sanctions",label:"Focus sanctions",w:{corruption:0.10,sanctions:0.60,conflicts:0.20,governance:0.10}},
  {id:"conflicts",label:"Focus conflits",w:{corruption:0.10,sanctions:0.20,conflicts:0.60,governance:0.10}},
  {id:"esg",label:"Focus ESG",w:{corruption:0.40,sanctions:0.10,conflicts:0.10,governance:0.40}},
  {id:"investor",label:"Investisseur",w:{corruption:0.20,sanctions:0.35,conflicts:0.30,governance:0.15}},
];
function invSimScore(code,weights){
  var f=INV_COUNTRY_FACTORS[code];if(!f) return 0;
  var sum=0,ws=0;
  var keys=['corruption','sanctions','conflicts','governance'];
  for(var i=0;i<keys.length;i++){
    if(f[keys[i]]!=null){sum+=f[keys[i]]*weights[keys[i]];ws+=weights[keys[i]];}
  }
  return ws>0?Math.round(sum/ws):0;
}

// Facteur Z — loaded from API
var INV_FACTEUR_Z=[];

// Macro Pulse — loaded from API
var INV_MACRO_PULSE=[];

// Sector sentiment (loaded from API)
var INV_SECTOR_SENTIMENT=[];
// Emerging signals (loaded from API)
var INV_EMERGING_SIGNALS=[];

// Country macro & sites (loaded on-demand in S6, stubbed here)
const INV_COUNTRY_SITES={CN:{sectors:["rare","semi","metals","energy"],sites:[],flux:[],outline:"M22,18 L34,10 L52,8 L68,12 L80,22 L88,38 L86,54 L78,68 L62,76 L42,78 L26,72 L16,58 L12,40 L14,28 Z"},_default:{sectors:[],sites:[],flux:[],outline:"M22,22 L60,18 L80,32 L78,58 L60,74 L28,72 L14,52 Z"}};
// Valeurs inconnues = null (affichees « — ») : les anciens defauts (structure 60/30/10,
// taux 10 ans 0 %, dette detenue par non-residents 0 %) passaient pour des donnees
var INV_COUNTRY_MACRO={_default:{industrialProd:{},structure:null,fdi:{outward:null,inward:null,ytd:null,seriesOut:[],rank:null},debt:{gdpRatio:null,foreignHeld:null,yield10y:null,rating:"\u2014",series:[],ratingSource:"\u2014"}}};

// ═══════════════════════════════════════════════════════════════
// Helpers
// ═══════════════════════════════════════════════════════════════
/** Echappe le HTML, guillemets compris (utilisable dans les attributs "…"). */
function escH(s){
  if(s===null||s===undefined) return '';
  return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});
}
/** URL sure pour un href : http(s) uniquement, sinon '#'. */
function safeUrl(u){
  var s=String(u||'').trim();
  return /^https?:\/\//i.test(s)?s:'#';
}

/** Assainit du HTML serveur (rapports IA) : balises de texte en liste blanche,
 *  aucun attribut hormis href http(s) ; script/style/iframe supprimes avec leur contenu. */
var _SAFE_TAGS={P:1,BR:1,H1:1,H2:1,H3:1,H4:1,H5:1,H6:1,UL:1,OL:1,LI:1,STRONG:1,B:1,EM:1,I:1,A:1,
  TABLE:1,THEAD:1,TBODY:1,TR:1,TH:1,TD:1,BLOCKQUOTE:1,SPAN:1,DIV:1,HR:1,CODE:1,PRE:1,SUP:1,SUB:1,SECTION:1,ARTICLE:1};
var _DROP_TAGS={SCRIPT:1,STYLE:1,IFRAME:1,OBJECT:1,EMBED:1,LINK:1,META:1,FORM:1,INPUT:1,BUTTON:1,TEXTAREA:1,SELECT:1,SVG:1,MATH:1,TEMPLATE:1,NOSCRIPT:1};
function sanitizeHtml(html){
  var doc;
  try{doc=new DOMParser().parseFromString('<div>'+String(html||'')+'</div>','text/html');}catch(e){return escH(html);}
  var root=doc.body.firstChild;
  (function clean(node){
    Array.prototype.slice.call(node.childNodes).forEach(function(ch){
      if(ch.nodeType===3) return;
      if(ch.nodeType!==1){node.removeChild(ch);return;}
      if(_DROP_TAGS[ch.tagName]){node.removeChild(ch);return;}
      clean(ch);
      if(!_SAFE_TAGS[ch.tagName]){
        while(ch.firstChild) node.insertBefore(ch.firstChild,ch);
        node.removeChild(ch);return;
      }
      var href=ch.tagName==='A'?safeUrl(ch.getAttribute('href')):null;
      Array.prototype.slice.call(ch.attributes).forEach(function(at){ch.removeAttribute(at.name);});
      if(href){ch.setAttribute('href',href);ch.setAttribute('target','_blank');ch.setAttribute('rel','noopener noreferrer');}
    });
  })(root);
  return root.innerHTML;
}

/** fetch + JSON avec delai maximal (AbortController).
 *  acceptErrorJson : renvoie aussi le corps JSON d'une reponse 4xx/5xx
 *  (messages « connexion requise », « quota atteint »...), sinon rejette. */
function fetchJSON(url,opts,timeoutMs,acceptErrorJson){
  opts=opts||{};
  var ctrl=typeof AbortController!=='undefined'?new AbortController():null;
  var timer=ctrl?setTimeout(function(){ctrl.abort();},timeoutMs||15000):null;
  if(ctrl&&!opts.signal) opts.signal=ctrl.signal;
  return fetch(url,opts).then(function(r){
    if(timer) clearTimeout(timer);
    if(r.ok) return r.json();
    if(acceptErrorJson) return r.json().catch(function(){return {success:false,status:r.status};});
    throw new Error('HTTP '+r.status);
  },function(err){if(timer) clearTimeout(timer);throw err;});
}

/** Rapport API → entree d'affichage (conserve domain/topic/sector/country). */
function mapReport(r){
  var scopeMap={general:'Global',sector:t('inv.scope_sector','Secteur'),country:t('inv.scope_country','Pays'),asset:t('inv.scope_asset','Actif')};
  var date=r.date;
  if(!date&&r.generated){
    var d=new Date(r.generated);
    if(!isNaN(d.getTime())){
      var diffH=Math.round((Date.now()-d.getTime())/3600000);
      var hm=String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
      if(diffH<1) date=t('inv.report_just_now','à l\'instant');
      else if(diffH<24) date=t('inv.report_today','aujourd\'hui')+' '+hm;
      else if(diffH<48) date=t('inv.report_yesterday','hier')+' '+hm;
      else date=d.toLocaleDateString();
    } else date=r.generated;
  }
  var size=r.size||(typeof r.context_sources==='number'?r.context_sources+' source'+(r.context_sources!==1?'s':''):'—');
  return {
    id:r.id,title:r.title||null,topic:r.topic||'general',scope:r.scope||scopeMap[r.topic]||'Global',
    date:date||'—',size:size,status:r.status||'ready',
    sector:r.sector||null,country:r.country||null,domain:r.domain||null,
    content:r.content||null,model:r.model||null,provider:r.provider||null,lang:r.lang||null
  };
}

/** Libelles serveur (francais) traduits pour les autres langues : secteurs via
 *  les cles inv.sector_<id>, pays via Intl.DisplayNames (natif du navigateur). */
function localizeSector(sct){
  if(getInvLang()==='fr'||!sct||!sct.id) return sct;
  var lbl=t('inv.sector_'+sct.id,sct.label);
  return lbl===sct.label?sct:Object.assign({},sct,{label:lbl});
}
var _regionNames=null;
function localizeCountry(c){
  var lang=getInvLang();
  if(lang==='fr'||!c||!c.code||typeof Intl==='undefined'||!Intl.DisplayNames) return c;
  try{
    if(!_regionNames||_regionNames.lang!==lang) _regionNames={lang:lang,dn:new Intl.DisplayNames([lang],{type:'region'})};
    var name=_regionNames.dn.of(c.code);
    return name&&name!==c.code?Object.assign({},c,{label:name}):c;
  }catch(e){return c;}
}

function sectorLabel(id){var sct=INV_SECTORS.find(function(x){return x.id===id;});return sct?sct.label:(id||'');}
/** Interpretation du Facteur Z dans la langue de l'interface (cle envoyee par le serveur). */
function fzInterp(z){
  if(!z) return '';
  var key=z.interp_key||(z.source==='unavailable'?'fz_insufficient':'');
  return key?t('inv.'+key,z.interp||''):(z.interp||'');
}
function countryLabel(code){var c=INV_COUNTRIES.find(function(x){return x.code===code;});return c?c.label:(code||'');}

// Minimal markdown renderer (headings, bold, lists, hr, paragraphs)
function simpleMd(txt){
  if(!txt) return '';
  var html=escH(txt);
  // Headings
  html=html.replace(/^### (.+)$/gm,'<h4 style="margin:10px 0 4px;font-size:11px;font-family:var(--inv-mono);font-weight:600;letter-spacing:.1em;color:var(--inv-accent);text-transform:uppercase">$1</h4>');
  html=html.replace(/^## (.+)$/gm,'<h3 style="margin:12px 0 6px;font-size:12px;font-family:var(--inv-mono);font-weight:600;letter-spacing:.1em;color:var(--inv-accent);text-transform:uppercase">$1</h3>');
  html=html.replace(/^# (.+)$/gm,'<h2 style="margin:14px 0 8px;font-size:14px;font-weight:600;color:var(--inv-text)">$1</h2>');
  // Bold
  html=html.replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>');
  // Lists
  html=html.replace(/^[-*] (.+)$/gm,'<div style="padding-left:14px;position:relative"><span style="position:absolute;left:2px;color:var(--inv-dim)">·</span>$1</div>');
  // HR
  html=html.replace(/^---+$/gm,'<hr style="border:0;border-top:1px solid var(--inv-border);margin:8px 0">');
  // Paragraphs
  html=html.replace(/\n\n/g,'</p><p style="margin:6px 0">');
  html=html.replace(/\n/g,'<br>');
  return '<div style="line-height:1.65">'+html+'</div>';
}

function fmt(n,dec){
  if(n==null||isNaN(n)) return '\u2014';
  dec=dec!=null?dec:2;
  if(Math.abs(n)>=1e9) return (n/1e9).toFixed(1)+'B';
  if(Math.abs(n)>=1e6) return (n/1e6).toFixed(1)+'M';
  if(Math.abs(n)>=1e3) return (n/1e3).toFixed(1)+'K';
  return Number(n).toFixed(dec);
}

function riskColor(v){
  if(v>=80) return 'var(--inv-risk-crit)';
  if(v>=60) return 'var(--inv-risk-high)';
  if(v>=40) return 'var(--inv-risk-mod)';
  return 'var(--inv-risk-low)';
}

function cssAlpha(token,a){
  // Dynamic: resolve CSS var or hex to rgba with alpha
  var raw=token;
  if(token.indexOf('var(')===0){
    var prop=token.replace(/var\(|\)/g,'');
    raw=getComputedStyle(document.documentElement).getPropertyValue(prop).trim();
  }
  if(raw&&raw.charAt(0)==='#'&&raw.length>=7){
    var r=parseInt(raw.slice(1,3),16),g=parseInt(raw.slice(3,5),16),b=parseInt(raw.slice(5,7),16);
    return 'rgba('+r+','+g+','+b+','+a+')';
  }
  if(raw&&raw.indexOf('rgb')===0){
    var nums=raw.match(/[\d.]+/g);
    if(nums&&nums.length>=3) return 'rgba('+nums[0]+','+nums[1]+','+nums[2]+','+a+')';
  }
  return 'rgba(100,240,200,'+a+')';
}

function kpiColor(kind,v){
  switch(kind){
    case 'risk': return v>=80?'var(--inv-risk-crit)':v>=60?'var(--inv-risk-high)':v>=40?'var(--inv-risk-mod)':'var(--inv-risk-low)';
    case 'count-amber': return v>10?'var(--inv-danger)':v>5?'var(--inv-warn)':'var(--inv-accent)';
    case 'count-alert': return v>=3?'var(--inv-danger)':v>=1?'var(--inv-warn)':'var(--inv-risk-low)';
    case 'vix': return v>30?'var(--inv-danger)':v>=15?'var(--inv-warn)':'var(--inv-up)';
    case 'fg': return v>=55?'var(--inv-up)':v>=45?'var(--inv-warn)':'var(--inv-danger)';
    default: return 'var(--inv-accent)';
  }
}

function sevHTML(level){
  var labels={critical:'CRIT',high:'HIGH',moderate:'MOD',low:'LOW'};
  return '<span class="inv-sev inv-sev-'+(level||'low')+'"><span class="inv-sev-dot"></span>'+(labels[level]||'LOW')+'</span>';
}

function tagHTML(text,color){
  color=color||'var(--inv-dim)';
  return '<span class="inv-tag" style="color:'+color+';border:1px solid '+cssAlpha(color,0.3)+';background:'+cssAlpha(color,0.08)+'">'+escH(text)+'</span>';
}

function countryBadgeHTML(code){
  return '<span class="inv-cbadge">'+escH(code)+'</span>';
}

/** « il y a N min » traduit (ago_s / ago_min / ago_h / ago_d). */
function timeAgo(seconds){
  var n,key,fb;
  if(seconds<60){n=Math.max(0,seconds);key='inv.ago_s';fb='il y a {n} s';}
  else if(seconds<3600){n=Math.floor(seconds/60);key='inv.ago_min';fb='il y a {n} min';}
  else if(seconds<86400){n=Math.floor(seconds/3600);key='inv.ago_h';fb='il y a {n} h';}
  else{n=Math.floor(seconds/86400);key='inv.ago_d';fb='il y a {n} j';}
  return t(key,fb).replace('{n}',n);
}

function fmtTS(iso){
  if(!iso) return '\u2014';
  try{
    var d=new Date(iso);if(isNaN(d)) return String(iso).substring(0,16);
    var now=new Date();var diff=Math.floor((now-d)/1000);
    if(diff<604800) return timeAgo(diff);
    var dd=String(d.getDate()).padStart(2,'0');
    var mm=String(d.getMonth()+1).padStart(2,'0');
    var hh=String(d.getHours()).padStart(2,'0');
    var mi=String(d.getMinutes()).padStart(2,'0');
    return dd+'/'+mm+' '+hh+':'+mi;
  }catch(e){return String(iso).substring(0,16);}
}

function deltaHTML(v,dec,suffix){
  if(v==null||!isFinite(v)) return '<span class="inv-delta inv-delta-flat">\u2014</span>';
  dec=dec!=null?dec:2;
  suffix=suffix!=null?suffix:'%';
  var cls=v>0.01?'inv-delta-up':v<-0.01?'inv-delta-down':'inv-delta-flat';
  var arrow=v>0.01?'\u25b2':v<-0.01?'\u25bc':'\u25ac';
  var sign=v>0?'+':'';
  return '<span class="inv-delta '+cls+'"><span class="inv-delta-arrow">'+arrow+'</span>'+sign+Number(v).toFixed(dec)+escH(suffix)+'</span>';
}

function tickerColor(cls){
  return cls==='crypto'?'var(--inv-warn)':cls==='bond'?'var(--inv-aia)':cls==='etf'?'var(--inv-accent)':'var(--inv-risk-mod)';
}

/** Resolve asset from INV_ASSETS or INV_SEARCH_UNIVERSE, add spark if missing */
/** Forme canonique d'un ticker = symbole yFinance ('BRENT' → 'BZ=F', 'GOLD' → 'GC=F').
 *  Les listes (watchlist, portefeuille) sont stockees sous cette forme. */
function canonTicker(tk){
  var t0=String(tk||'').trim();
  var up=t0.toUpperCase();
  if(typeof TICKER_MIGRATION!=='undefined'&&TICKER_MIGRATION[up]) return TICKER_MIGRATION[up];
  if(typeof TICKER_MAP_REV!=='undefined'&&TICKER_MAP_REV[up]) return TICKER_MAP_REV[up];
  return up;
}

/** Actif par ticker, sous sa forme yFinance OU d'affichage : la watchlist migree
 *  ('BZ=F') ne retrouvait plus l'actif charge sous 'BRENT' (valeur 0 apres reload). */
function invResolveAsset(ticker){
  var canon=canonTicker(ticker);
  var display=(typeof TICKER_MAP!=='undefined'&&TICKER_MAP[canon])||canon;
  var keys=[ticker,canon,display];
  function find(list){
    for(var i=0;i<keys.length;i++){
      var k=keys[i];
      var hit=list.find(function(x){return x.ticker===k;});
      if(hit) return hit;
    }
    return null;
  }
  var a=find(INV_ASSETS);
  if(a) return a;
  var s=find(INV_SEARCH_UNIVERSE);
  if(!s) return null;
  // Score geo inconnu : null (affiche « — »), et non un 50 invente
  return Object.assign({chg:null,chg7d:null,spark:[],expo:[]},s,{geoScore:typeof s.geoScore==='number'?s.geoScore:null});
}

// ═══════════════════════════════════════════════════════════════
// SVG & HTML chart components (S2)
// ═══════════════════════════════════════════════════════════════

/** Sparkline — small inline SVG */
function sparkSVG(data,opts){
  if(!data||!data.length) return '';
  opts=opts||{};
  var w=opts.width||120,h=opts.height||20,stroke=opts.stroke||'currentColor',sw=opts.strokeWidth||1.2,area=!!opts.area;
  var mn=Infinity,mx=-Infinity;
  for(var i=0;i<data.length;i++){if(data[i]<mn)mn=data[i];if(data[i]>mx)mx=data[i];}
  var range=mx-mn||1,stepX=w/(data.length-1||1),pts=[];
  for(var i=0;i<data.length;i++){
    pts.push((i*stepX).toFixed(2)+','+(h-((data[i]-mn)/range)*(h-2)-1).toFixed(2));
  }
  var path=pts.map(function(p,i){return(i===0?'M':'L')+p;}).join(' ');
  var lp=pts[pts.length-1].split(',');
  var s='<svg viewBox="0 0 '+w+' '+h+'" width="100%" height="'+h+'" preserveAspectRatio="none" style="display:block;overflow:visible">';
  if(area) s+='<path d="'+path+' L'+w+','+h+' L0,'+h+' Z" fill="'+stroke+'" opacity="0.12"/>';
  s+='<path d="'+path+'" fill="none" stroke="'+stroke+'" stroke-width="'+sw+'" stroke-linejoin="round" stroke-linecap="round"/>';
  s+='<circle cx="'+lp[0]+'" cy="'+lp[1]+'" r="1.6" fill="'+stroke+'"/>';
  s+='</svg>';
  return s;
}

/** Area chart with optional event markers */
function areaChartSVG(data,opts){
  if(!data||!data.length) return '';
  opts=opts||{};
  var w=opts.width||720,h=opts.height||160,stroke=opts.stroke||'var(--inv-accent)',showAxis=opts.showAxis!==false;
  var events=opts.events||[];
  var mn=Infinity,mx=-Infinity;
  for(var i=0;i<data.length;i++){if(data[i]<mn)mn=data[i];if(data[i]>mx)mx=data[i];}
  var range=mx-mn||1,padY=16,ih=h-padY*2,stepX=w/(data.length-1||1);
  var pts=[];
  for(var i=0;i<data.length;i++){
    pts.push((i*stepX).toFixed(2)+','+(padY+ih-((data[i]-mn)/range)*ih).toFixed(2));
  }
  var path=pts.map(function(p,i){return(i===0?'M':'L')+p;}).join(' ');
  function evColor(sev){
    return sev==='critical'?'var(--inv-risk-crit)':sev==='high'?'var(--inv-risk-high)':sev==='moderate'?'var(--inv-risk-mod)':'var(--inv-risk-low)';
  }
  var s='<svg viewBox="0 0 '+w+' '+h+'" width="100%" height="'+h+'" preserveAspectRatio="none" style="display:block;overflow:visible">';
  if(showAxis){
    [0.25,0.5,0.75].forEach(function(p){
      var gy=(padY+ih*p).toFixed(1);
      s+='<line x1="0" y1="'+gy+'" x2="'+w+'" y2="'+gy+'" stroke="rgba(255,255,255,.05)" stroke-dasharray="2,3"/>';
    });
  }
  s+='<path d="'+path+' L'+w+','+h+' L0,'+h+' Z" fill="'+stroke+'" opacity="0.14"/>';
  s+='<path d="'+path+'" fill="none" stroke="'+stroke+'" stroke-width="1.4"/>';
  events.forEach(function(e){
    var x=(e.day*stepX).toFixed(2);
    var ec=evColor(e.sev);
    s+='<line x1="'+x+'" y1="'+padY+'" x2="'+x+'" y2="'+h+'" stroke="'+ec+'" stroke-width="0.8" stroke-dasharray="2,2" opacity="0.5"/>';
    s+='<circle cx="'+x+'" cy="'+(padY-2)+'" r="2.5" fill="'+ec+'"/>';
  });
  s+='</svg>';
  return s;
}

/** Candlestick chart SVG — chandeliers japonais OHLC */
function candlestickSVG(data,opts){
  if(!data||!data.length) return '';
  opts=opts||{};
  var w=opts.width||720,h=opts.height||220,padY=24,padX=2;
  var ih=h-padY*2;
  // Filtrer les donnees valides
  var bars=data.filter(function(d){return d.open&&d.high&&d.low&&d.close;});
  if(bars.length<3) return areaChartSVG(data.map(function(d){return d.close||0;}),opts);
  // Trouver min/max global
  var mn=Infinity,mx=-Infinity;
  for(var i=0;i<bars.length;i++){
    if(bars[i].low<mn) mn=bars[i].low;
    if(bars[i].high>mx) mx=bars[i].high;
  }
  var range=mx-mn||1;
  // Dimensions bougies
  var gap=1,totalW=w-padX*2;
  var candleW=Math.max(2,Math.min(10,(totalW/bars.length)-gap));
  var step=(totalW-candleW)/(bars.length-1||1);
  function yPos(v){return padY+ih-((v-mn)/range)*ih;}
  var s='<svg viewBox="0 0 '+w+' '+h+'" width="100%" height="'+h+'" preserveAspectRatio="none" style="display:block;overflow:visible">';
  // Grid lines
  [0.25,0.5,0.75].forEach(function(p){
    var gy=(padY+ih*p).toFixed(1);
    var val=(mx-range*p).toFixed(2);
    s+='<line x1="0" y1="'+gy+'" x2="'+w+'" y2="'+gy+'" stroke="rgba(255,255,255,.06)" stroke-dasharray="2,3"/>';
    s+='<text x="'+(w-2)+'" y="'+(parseFloat(gy)-2)+'" fill="rgba(255,255,255,.25)" font-size="7" font-family="monospace" text-anchor="end">'+val+'</text>';
  });
  // Bougies
  for(var i=0;i<bars.length;i++){
    var b=bars[i];
    var x=padX+i*step;
    var cx=x+candleW/2;
    var bull=b.close>=b.open;
    var bodyTop=yPos(bull?b.close:b.open);
    var bodyBot=yPos(bull?b.open:b.close);
    var bodyH=Math.max(1,bodyBot-bodyTop);
    var wickTop=yPos(b.high);
    var wickBot=yPos(b.low);
    var col=bull?'var(--inv-up,#22c55e)':'var(--inv-down,#ef4444)';
    // Meche (wick)
    s+='<line x1="'+cx.toFixed(1)+'" y1="'+wickTop.toFixed(1)+'" x2="'+cx.toFixed(1)+'" y2="'+wickBot.toFixed(1)+'" stroke="'+col+'" stroke-width="0.8"/>';
    // Corps (body)
    s+='<rect x="'+x.toFixed(1)+'" y="'+bodyTop.toFixed(1)+'" width="'+candleW.toFixed(1)+'" height="'+bodyH.toFixed(1)+'" fill="'+(bull?'none':col)+'" stroke="'+col+'" stroke-width="0.7" rx="0.3"/>';
  }
  // Volume bars en bas (optionnel, si donnees volume presentes)
  var hasVol=bars.some(function(b){return b.volume>0;});
  if(hasVol){
    var maxVol=0;
    for(var i=0;i<bars.length;i++){if(bars[i].volume>maxVol) maxVol=bars[i].volume;}
    if(maxVol>0){
      var volH=ih*0.15;
      for(var i=0;i<bars.length;i++){
        var b=bars[i];
        var x=padX+i*step;
        var bh=(b.volume/maxVol)*volH;
        var bull=b.close>=b.open;
        s+='<rect x="'+x.toFixed(1)+'" y="'+(h-padY+2).toFixed(1)+'" width="'+candleW.toFixed(1)+'" height="'+bh.toFixed(1)+'" fill="'+(bull?'rgba(34,197,94,.18)':'rgba(239,68,68,.18)')+'" transform="translate(0,'+(-(bh)).toFixed(1)+')"/>';
      }
    }
  }
  s+='</svg>';
  return s;
}

/** Heatmap table — countries × sectors */
function heatmapHTML(opts){
  opts=opts||{};
  var rows=opts.rows||INV_COUNTRIES;
  var cols=opts.cols||INV_SECTORS;
  // null = pays sans valeur : affiche « — » et non un 0 qui passerait pour une exposition nulle
  var getValue=opts.getValue||function(r,c){var v=(INV_HEATMAP[r.code]||{})[c.id];return typeof v==='number'?v:null;};
  var filteredRows=rows;
  if(opts.filterCountries){
    var fc=opts.filterCountries;
    filteredRows=rows.filter(function(r){return fc.indexOf(r.code)!==-1;});
  }
  if(opts.filterSectors){
    var fs=opts.filterSectors;
    cols=cols.filter(function(c){return fs.indexOf(c.id)!==-1;});
  }
  var s='<div class="inv-hm-scroll"><table class="inv-hm" style="width:100%;border-collapse:collapse">';
  s+='<thead><tr><th class="row-label">'+escH(t('inv.heatmap_col_pays','Pays'))+'</th>';
  cols.forEach(function(c){
    s+='<th style="color:'+c.color+'">'+escH(c.short)+'</th>';
  });
  s+='</tr></thead><tbody>';
  filteredRows.forEach(function(r){
    s+='<tr>';
    s+='<td class="row-label" data-action="country" data-id="'+escH(r.code)+'" style="cursor:pointer">'+countryBadgeHTML(r.code)+' '+escH(r.label)+'</td>';
    cols.forEach(function(c){
      var v=getValue(r,c);
      if(v==null){
        s+='<td style="color:var(--inv-dim)" data-action="heatcell" data-country="'+escH(r.code)+'" data-sector="'+escH(c.id)+'" ';
        s+='title="'+escH(r.label)+' · '+escH(c.label)+' : '+escH(t('inv.heatmap_no_data','non renseigné'))+'">—</td>';
        return;
      }
      var intensity=v/100;
      var col=riskColor(v);
      var bg=cssAlpha(col,Math.round(intensity*60)/100);
      var fg=intensity>0.55?'#0a100c':'var(--inv-text)';
      var delta=(INV_HEATMAP_DELTAS[r.code]||{})[c.id]||0;
      var blinkCls=delta>0?' inv-hm-up':delta<0?' inv-hm-down':'';
      var deltaLabel=delta?(delta>0?' (+'+delta+')':' ('+delta+')'):'';
      s+='<td class="'+blinkCls.trim()+'" style="background:'+bg+';color:'+fg+';font-weight:'+(intensity>0.55?'600':'400')+'" ';
      s+='data-action="heatcell" data-country="'+escH(r.code)+'" data-sector="'+escH(c.id)+'" ';
      s+='title="'+escH(r.label)+' \u00b7 '+escH(c.label)+' : '+v+deltaLabel+'">'+v+'</td>';
    });
    s+='</tr>';
  });
  s+='</tbody></table></div>';
  // Au-dela d'une quinzaine de lignes, la boite defile : on le dit
  if(filteredRows.length>15) s+='<div class="inv-hm-count">'+escH(t('inv.heatmap_scroll_hint','{n} pays · faites défiler le tableau').replace('{n}',filteredRows.length))+'</div>';
  return s;
}

/** Country mini-map SVG — radar-style with sites and flux lines */
function countryMiniMapSVG(countryCode,opts){
  opts=opts||{};
  var data=INV_COUNTRY_SITES[countryCode]||INV_COUNTRY_SITES._default;
  var w=opts.width||480,h=opts.height||320;
  function px(x){return 30+(x/100)*(w-60);}
  function py(y){return 24+(y/100)*(h-48);}
  function stressCol(st){return st==='high'?'var(--inv-risk-crit)':st==='moderate'?'var(--inv-risk-high)':'var(--inv-risk-low)';}
  function kindCol(k){return k==='production'?'var(--inv-accent)':k==='logistic'?'var(--inv-aia)':k==='energy'?'var(--inv-warn)':'var(--inv-text)';}

  var s='<svg viewBox="0 0 '+w+' '+h+'" width="100%" height="'+h+'" style="display:block">';
  // defs
  s+='<defs><pattern id="invdotgrid" width="6" height="6" patternUnits="userSpaceOnUse">';
  s+='<circle cx="1" cy="1" r="0.5" fill="'+cssAlpha('var(--inv-accent)',0.18)+'"/></pattern>';
  s+='<filter id="invglow"><feGaussianBlur stdDeviation="2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>';
  // background
  s+='<rect width="'+w+'" height="'+h+'" fill="rgba(0,0,0,.3)"/>';
  // corner crosshairs
  [[6,6],[w-18,6],[6,h-18],[w-18,h-18]].forEach(function(c){
    s+='<g stroke="'+cssAlpha('var(--inv-accent)',0.3)+'" stroke-width="0.8" fill="none">';
    s+='<line x1="'+c[0]+'" y1="'+(c[1]+6)+'" x2="'+(c[0]+12)+'" y2="'+(c[1]+6)+'"/>';
    s+='<line x1="'+(c[0]+6)+'" y1="'+c[1]+'" x2="'+(c[0]+6)+'" y2="'+(c[1]+12)+'"/></g>';
  });
  // outline
  var sx=((w-60)/100).toFixed(4),sy=((h-48)/100).toFixed(4);
  s+='<g transform="translate(30,24) scale('+sx+','+sy+')">';
  s+='<path d="'+data.outline+'" fill="url(#invdotgrid)" stroke="var(--inv-accent)" stroke-width="0.4" opacity="0.95"/>';
  s+='<path d="'+data.outline+'" fill="none" stroke="var(--inv-accent)" stroke-width="0.3" opacity="0.5" stroke-dasharray="0.8,1.4"/>';
  s+='</g>';
  // flux lines
  (data.flux||[]).forEach(function(f){
    var a=data.sites[f.from],b=data.sites[f.to];
    if(!a||!b) return;
    s+='<line x1="'+px(a.x).toFixed(1)+'" y1="'+py(a.y).toFixed(1)+'" x2="'+px(b.x).toFixed(1)+'" y2="'+py(b.y).toFixed(1)+'" stroke="'+stressCol(f.stress)+'" stroke-width="0.8" stroke-dasharray="3,3" opacity="0.7"/>';
  });
  // sites
  (data.sites||[]).forEach(function(si){
    var cx=px(si.x).toFixed(1),cy=py(si.y).toFixed(1);
    var haloR=6+si.weight*14;
    var col=kindCol(si.kind);
    s+='<circle cx="'+cx+'" cy="'+cy+'" r="'+haloR.toFixed(1)+'" fill="none" stroke="'+col+'" stroke-width="0.6" opacity="0.25"/>';
    s+='<circle cx="'+cx+'" cy="'+cy+'" r="'+(haloR*0.55).toFixed(1)+'" fill="none" stroke="'+col+'" stroke-width="0.8" opacity="0.45"/>';
    s+='<circle cx="'+cx+'" cy="'+cy+'" r="2.4" fill="'+col+'" filter="url(#invglow)"/>';
  });
  // site labels
  (data.sites||[]).forEach(function(si){
    var cx=px(si.x).toFixed(1),cy=py(si.y).toFixed(1);
    var right=si.x<60;
    var lx=right?(+cx+18):(+cx-18);
    s+='<line x1="'+cx+'" y1="'+cy+'" x2="'+(right?(+cx+16):(+cx-16)).toFixed(1)+'" y2="'+cy+'" stroke="var(--inv-dim)" stroke-width="0.4" opacity="0.5"/>';
    s+='<text x="'+lx.toFixed(1)+'" y="'+cy+'" font-size="8" font-family="var(--inv-mono)" fill="var(--inv-text)" text-anchor="'+(right?'start':'end')+'" dominant-baseline="middle" letter-spacing="0.04em">'+escH(si.label)+'</text>';
  });
  // footer
  s+='<text x="12" y="'+(h-6)+'" font-size="7.5" font-family="var(--inv-mono)" fill="var(--inv-dim)" letter-spacing="0.12em">SITES \u00b7 '+data.sites.length+' \u00b7 FLUX \u00b7 '+data.flux.length+' \u00b7 SRC \u00b7 COMTRADE/GDELT/INTERNE</text>';
  s+='</svg>';
  return s;
}

/** Risk gauge — half-circle with colored segments and needle */
function riskGaugeSVG(value,opts){
  opts=opts||{};
  var max=opts.max||100,size=opts.size||130,label=opts.label||'';
  var cx=size/2,cy=size*0.7,r=size*0.42;
  var startA=Math.PI,endA=0;
  // Valeur inconnue : aiguille au repos et « — » (et non « null » ni un 50 invente)
  var known=typeof value==='number'&&isFinite(value);
  var pct=known?Math.min(1,Math.max(0,value/max)):0;
  var angle=startA-(startA-endA)*pct;
  var valX=cx+r*Math.cos(angle),valY=cy-r*Math.sin(angle);
  var stops=[{p:0,c:'var(--inv-risk-low)'},{p:0.4,c:'var(--inv-risk-mod)'},{p:0.65,c:'var(--inv-risk-high)'},{p:0.85,c:'var(--inv-risk-crit)'}];
  function segPath(p0,p1){
    var a0=startA-(startA-endA)*p0,a1=startA-(startA-endA)*p1;
    var x0=cx+r*Math.cos(a0),y0=cy-r*Math.sin(a0);
    var x1=cx+r*Math.cos(a1),y1=cy-r*Math.sin(a1);
    return 'M'+x0.toFixed(2)+','+y0.toFixed(2)+' A'+r+','+r+' 0 0 1 '+x1.toFixed(2)+','+y1.toFixed(2);
  }
  var sh=size*0.85;
  var s='<svg viewBox="0 0 '+size+' '+sh.toFixed(0)+'" width="'+size+'" height="'+sh.toFixed(0)+'" style="display:block">';
  // bg arc
  s+='<path d="'+segPath(0,1)+'" stroke="rgba(255,255,255,.06)" stroke-width="9" fill="none" stroke-linecap="round"/>';
  // colored segments
  stops.forEach(function(st,i){
    var next=stops[i+1]?stops[i+1].p:1;
    s+='<path d="'+segPath(st.p,next)+'" stroke="'+st.c+'" stroke-width="9" fill="none" opacity="0.85"/>';
  });
  // needle
  s+='<line x1="'+cx+'" y1="'+cy+'" x2="'+valX.toFixed(2)+'" y2="'+valY.toFixed(2)+'" stroke="var(--inv-text)" stroke-width="1.2"/>';
  s+='<circle cx="'+cx+'" cy="'+cy+'" r="3" fill="var(--inv-text)"/>';
  // value text
  var fs1=(size*0.2).toFixed(0),fs2=(size*0.075).toFixed(1);
  s+='<text x="'+cx+'" y="'+(cy-16)+'" font-family="var(--inv-mono)" font-weight="500" font-size="'+fs1+'" fill="var(--inv-text)" text-anchor="middle">'+(known?value:'\u2014')+'</text>';
  s+='<text x="'+cx+'" y="'+(cy+2)+'" font-family="var(--inv-mono)" font-size="'+fs2+'" fill="var(--inv-dim)" text-anchor="middle" letter-spacing="0.12em">/ '+max+'</text>';
  if(label) s+='<text x="'+cx+'" y="'+(cy+18)+'" font-family="var(--inv-mono)" font-size="9" fill="var(--inv-dim)" text-anchor="middle" letter-spacing="0.12em">'+escH(label)+'</text>';
  s+='</svg>';
  return s;
}

/** Mini gauge — 270-degree arc (Macro Pulse) */
function miniGaugeSVG(value,opts){
  opts=opts||{};
  var fill=opts.fill!=null?opts.fill:50,unit=opts.unit||'',color=opts.color||'var(--inv-accent)',size=opts.size||62;
  var cx=size/2,cy=size/2,r=size*0.4;
  var startDeg=135,sweepDeg=270;
  var pct=Math.min(1,Math.max(0,fill/100));
  function polar(deg){var a=deg*Math.PI/180;return[cx+r*Math.cos(a),cy-r*Math.sin(a)];}
  function arc(p0,p1){
    var a0=startDeg-sweepDeg*p0,a1=startDeg-sweepDeg*p1;
    var c0=polar(a0),c1=polar(a1);
    var large=(a0-a1)>180?1:0;
    return 'M'+c0[0].toFixed(2)+','+c0[1].toFixed(2)+' A'+r+','+r+' 0 '+large+' 1 '+c1[0].toFixed(2)+','+c1[1].toFixed(2);
  }
  var dot=polar(startDeg-sweepDeg*pct);
  var s='<svg viewBox="0 0 '+size+' '+size+'" width="'+size+'" height="'+size+'" style="display:block">';
  s+='<path d="'+arc(0,1)+'" stroke="rgba(255,255,255,.07)" stroke-width="5" fill="none" stroke-linecap="round"/>';
  s+='<path d="'+arc(0,pct)+'" stroke="'+color+'" stroke-width="5" fill="none" stroke-linecap="round" style="filter:drop-shadow(0 0 4px '+color+')"/>';
  s+='<circle cx="'+dot[0].toFixed(2)+'" cy="'+dot[1].toFixed(2)+'" r="3.2" fill="'+color+'"/>';
  var fs1=(size*0.26).toFixed(0),fs2=(size*0.12).toFixed(0);
  s+='<text x="'+cx+'" y="'+(cy+1)+'" font-family="var(--inv-mono)" font-weight="600" font-size="'+fs1+'" fill="var(--inv-text)" text-anchor="middle" dominant-baseline="middle">'+value+'</text>';
  if(unit) s+='<text x="'+cx+'" y="'+(cy+size*0.2)+'" font-family="var(--inv-mono)" font-size="'+fs2+'" fill="var(--inv-dim)" text-anchor="middle" dominant-baseline="middle" letter-spacing="0.06em">'+escH(unit)+'</text>';
  s+='</svg>';
  return s;
}

/** Ring chart — donut for portfolio allocation */
function ringChartSVG(data,opts){
  opts=opts||{};
  var size=opts.size||160,thickness=opts.thickness||16,centerHTML=opts.center||'';
  var total=0;
  data.forEach(function(d){total+=d.value;});
  total=total||1;
  var r=size/2-thickness/2-2,cx=size/2,cy=size/2;
  var acc=0;
  var s='<svg viewBox="0 0 '+size+' '+size+'" width="'+size+'" height="'+size+'" style="display:block">';
  data.forEach(function(d){
    var a0=(acc/total)*Math.PI*2-Math.PI/2;
    acc+=d.value;
    var a1=(acc/total)*Math.PI*2-Math.PI/2;
    var x0=cx+r*Math.cos(a0),y0=cy+r*Math.sin(a0);
    var x1=cx+r*Math.cos(a1),y1=cy+r*Math.sin(a1);
    var large=(a1-a0)>Math.PI?1:0;
    s+='<path d="M'+x0.toFixed(2)+','+y0.toFixed(2)+' A'+r+','+r+' 0 '+large+' 1 '+x1.toFixed(2)+','+y1.toFixed(2)+'" stroke="'+d.color+'" stroke-width="'+thickness+'" fill="none"/>';
  });
  if(centerHTML){
    var fo=thickness+2,dim=size-thickness*2-4;
    s+='<foreignObject x="'+fo+'" y="'+fo+'" width="'+dim+'" height="'+dim+'">';
    s+='<div xmlns="http://www.w3.org/1999/xhtml" style="width:100%;height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;color:var(--inv-text)">'+centerHTML+'</div>';
    s+='</foreignObject>';
  }
  s+='</svg>';
  return s;
}

/** Bar — horizontal fill bar */
function barHTML(value,opts){
  opts=opts||{};
  var max=opts.max||100,h=opts.height||4,color=opts.color||'var(--inv-accent)';
  var pct=Math.min(100,(value/max)*100);
  return '<div class="inv-bar" style="height:'+h+'px"><div class="inv-bar-fill" style="width:'+pct.toFixed(1)+'%;background:'+color+'"></div></div>';
}

/** Segmented control — inline button group */
function segmentedHTML(value,options,name){
  name=name||'seg';
  var s='<div class="inv-segmented" data-seg="'+escH(name)+'">';
  options.forEach(function(o){
    var active=o.value===value;
    s+='<button class="inv-seg-btn'+(active?' active':'')+'" data-seg-name="'+escH(name)+'" data-seg-value="'+escH(o.value)+'">'+escH(o.label)+'</button>';
  });
  s+='</div>';
  return s;
}

// ═══════════════════════════════════════════════════════════════
// Causal Graph 3D (3d-force-graph + Three.js) — OMEGA-style
// ═══════════════════════════════════════════════════════════════

var CG_COLORS = {
  causal:  '#e040fb',
  actor:   '#4fc3f7',
  material:'#ffb300',
  event:   '#ff4d2e',
  country: '#42a5f5'
};
var CG_LAYER_COLORS = {0:'#26a69a',1:'#66bb6a',2:'#ffa726',3:'#42a5f5',4:'#ab47bc'};

var _cgStarCache = {};
function _cgHex2Rgba(hex,a){
  var r=parseInt(hex.slice(1,3),16),g=parseInt(hex.slice(3,5),16),b=parseInt(hex.slice(5,7),16);
  return 'rgba('+r+','+g+','+b+','+a+')';
}
function _cgStarTexture(color){
  var key='cg_'+color;
  if(_cgStarCache[key]) return _cgStarCache[key];
  var sz=128,c=document.createElement('canvas');
  c.width=sz;c.height=sz;
  var ctx=c.getContext('2d');
  var grad=ctx.createRadialGradient(sz/2,sz/2,0,sz/2,sz/2,sz/2);
  grad.addColorStop(0,_cgHex2Rgba(color,1));
  grad.addColorStop(0.12,_cgHex2Rgba(color,0.9));
  grad.addColorStop(0.35,_cgHex2Rgba(color,0.3));
  grad.addColorStop(1,_cgHex2Rgba(color,0));
  ctx.fillStyle=grad;ctx.fillRect(0,0,sz,sz);
  var tex=new THREE.CanvasTexture(c);
  tex.minFilter=THREE.LinearFilter;tex.magFilter=THREE.LinearFilter;
  _cgStarCache[key]=tex;
  return tex;
}

var _causalGraph3D = null;

var _causalGraphResize=null;
function _destroyCausalGraph(){
  if(_causalGraphResize){
    try{_causalGraphResize.disconnect();}catch(e){}
    _causalGraphResize=null;
  }
  if(_causalGraph3D){
    var g=_causalGraph3D;
    _causalGraph3D=null;
    // Liberer textures, materiaux et contexte WebGL : a force de naviguer d'actif en
    // actif, le navigateur atteignait sa limite de contextes WebGL actifs
    try{
      var scene=g.scene&&g.scene();
      if(scene) scene.traverse(function(obj){
        if(obj.geometry&&obj.geometry.dispose) obj.geometry.dispose();
        var mats=obj.material?(Array.isArray(obj.material)?obj.material:[obj.material]):[];
        mats.forEach(function(m){if(m.map&&m.map.dispose) m.map.dispose();if(m.dispose) m.dispose();});
      });
    }catch(e){}
    try{g._destructor();}catch(e){}
    try{
      var r=g.renderer&&g.renderer();
      if(r){r.dispose();if(r.forceContextLoss) r.forceContextLoss();}
    }catch(e){}
  }
}

function renderCausalGraph3D(container, data){
  if(!container||!data||!data.nodes||!data.nodes.length) return;
  if(typeof ForceGraph3D==='undefined') return;

  _destroyCausalGraph();

  var linkVisuals = data.link_visuals||{};

  // ── BFS tension propagation (Sprint 3 intégré)
  var tensionMap={};
  data.nodes.forEach(function(n){
    if(n.type==='event' && n.roberta!==null && n.roberta!==undefined && n.roberta<0.4){
      tensionMap[n.id]=1.0;
    }
    if(n.tension_score && n.tension_score>65){
      tensionMap[n.id]=Math.max(tensionMap[n.id]||0, n.tension_score/100);
    }
  });
  for(var d=0;d<3;d++){
    var next={};
    data.links.forEach(function(lk){
      var sid=typeof lk.source==='object'?lk.source.id:lk.source;
      var tid=typeof lk.target==='object'?lk.target.id:lk.target;
      var sv=tensionMap[sid]||0;
      var tv=tensionMap[tid]||0;
      if(sv>0.1) next[tid]=Math.max(next[tid]||0,sv*0.7);
      if(tv>0.1) next[sid]=Math.max(next[sid]||0,tv*0.7);
    });
    Object.keys(next).forEach(function(k){tensionMap[k]=Math.max(tensionMap[k]||0,next[k]);});
  }
  data.nodes.forEach(function(n){n._tension=tensionMap[n.id]||0;});

  // ── Init graph
  var graph = ForceGraph3D()(container)
    .backgroundColor('#00000000')
    .width(container.clientWidth)
    .height(360)
    .showNavInfo(false)
    .enableNavigationControls(true)
    .d3AlphaDecay(0.04)
    .d3VelocityDecay(0.35)
    .warmupTicks(40)
    .cooldownTicks(80);

  var nodeObjects=[];

  // ── Node rendering — OMEGA constellation sprites
  graph.nodeThreeObject(function(node){
    var color;
    if(node.type==='actor'){
      color=CG_LAYER_COLORS[node.layer]||CG_COLORS.actor;
    } else {
      color=CG_COLORS[node.type]||'#888888';
    }

    // Blend toward red if tense
    if(node._tension>0.3){
      var t=Math.min(1,node._tension);
      var rc=parseInt(color.slice(1,3),16),gc_=parseInt(color.slice(3,5),16),bc=parseInt(color.slice(5,7),16);
      rc=Math.round(rc+(255-rc)*t*0.6);
      gc_=Math.round(gc_*(1-t*0.5));
      bc=Math.round(bc*(1-t*0.5));
      color='#'+('0'+rc.toString(16)).slice(-2)+('0'+gc_.toString(16)).slice(-2)+('0'+bc.toString(16)).slice(-2);
    }

    var val=node.value||0.3;
    var r=2+val*4;
    var group=new THREE.Group();
    group.__nodeData=node;
    group.__pulse=(node._tension>0.3);

    // Star sprite
    var starMat=new THREE.SpriteMaterial({
      map:_cgStarTexture(color),
      blending:THREE.AdditiveBlending,
      depthWrite:false,
      transparent:true
    });
    var star=new THREE.Sprite(starMat);
    var starSize=Math.max(3,r*2.2);
    if(node._tension>0.3) starSize*=1+node._tension*0.5;
    star.__baseScale=starSize;
    star.scale.set(starSize,starSize,1);
    star.name='star';
    group.add(star);

    // Causal ring (magenta)
    if(node.type==='causal'){
      var rGeo=new THREE.TorusGeometry(r*0.9,0.08,8,24);
      var rMat=new THREE.MeshBasicMaterial({color:'#e040fb',transparent:true,opacity:0.35});
      group.add(new THREE.Mesh(rGeo,rMat));
    }

    // Current ticker — white ring
    if(node.is_current){
      var wGeo=new THREE.TorusGeometry(r*1.1,0.12,8,24);
      var wMat=new THREE.MeshBasicMaterial({color:'#ffffff',transparent:true,opacity:0.5});
      group.add(new THREE.Mesh(wGeo,wMat));
    }

    // Tension ring (red)
    if(node._tension>0.3){
      var tGeo=new THREE.TorusGeometry(r*1.3,0.06,8,24);
      var tMat=new THREE.MeshBasicMaterial({color:'#ff1744',transparent:true,opacity:node._tension*0.4});
      group.add(new THREE.Mesh(tGeo,tMat));
    }

    // Label sprite
    var canvas=document.createElement('canvas');
    var ctx=canvas.getContext('2d');
    var labelText=node.label||node.id;
    var fontSize=18;
    ctx.font='400 '+fontSize+'px "Space Grotesk",sans-serif';
    var tw=ctx.measureText(labelText).width;
    canvas.width=tw+12;canvas.height=fontSize+8;
    ctx.font='400 '+fontSize+'px "Space Grotesk",sans-serif';
    ctx.fillStyle='#f0f4fc';
    ctx.globalAlpha=0.85;
    ctx.shadowColor='rgba(0,0,0,.9)';ctx.shadowBlur=8;
    ctx.textAlign='center';ctx.textBaseline='middle';
    ctx.fillText(labelText,canvas.width/2,canvas.height/2);
    var labelTex=new THREE.CanvasTexture(canvas);
    var labelMat=new THREE.SpriteMaterial({map:labelTex,transparent:true,opacity:0.85});
    var labelSpr=new THREE.Sprite(labelMat);
    labelSpr.scale.set(canvas.width/6,canvas.height/6,1);
    labelSpr.position.set(0,r+3.5,0);
    group.add(labelSpr);

    nodeObjects.push(group);

    // Raycast
    group.raycast=function(raycaster,intersects){
      star.raycast(raycaster,intersects);
      for(var j=intersects.length-1;j>=0;j--){
        if(intersects[j].object===star) intersects[j].object=group;
      }
    };
    return group;
  });

  // ── Link rendering — colored lines
  graph.linkColor(function(link){
    var vis=linkVisuals[link.type];
    return vis?vis.color:'#444444';
  });
  graph.linkWidth(function(link){
    var base=0.3+((link.weight||0.5)*1.2);
    // Tense links = thicker
    var sid=typeof link.source==='object'?link.source.id:(link.__src||link.source);
    var tid=typeof link.target==='object'?link.target.id:(link.__tgt||link.target);
    var tense=Math.min((tensionMap[sid]||0),(tensionMap[tid]||0));
    if(tense>0.2) base+=tense*2;
    return base;
  });
  graph.linkOpacity(0.45);

  // ── Tooltip
  var tooltipEl=document.createElement('div');
  tooltipEl.style.cssText='position:absolute;display:none;background:rgba(7,11,22,.92);border:1px solid rgba(255,255,255,.15);border-radius:6px;padding:6px 10px;font-size:10px;color:#c9d0e0;pointer-events:none;z-index:1000;max-width:280px;line-height:1.4;font-family:"Space Grotesk",monospace';
  container.style.position='relative';
  container.appendChild(tooltipEl);

  graph.onNodeHover(function(node){
    if(!node){tooltipEl.style.display='none';container.style.cursor='default';return;}
    container.style.cursor='pointer';
    var lines=[];
    if(node.type==='causal'){
      lines.push('<b style="color:#e040fb">'+escH(node.cause||'')+'</b>');
      lines.push('<span style="color:#888">\u2192</span> '+escH(node.effect||''));
      if(node.mechanism) lines.push('<span style="color:#888">'+escH(t('inv.causal_mechanism','M\u00e9canisme'))+' '+escH(node.mechanism)+'</span>');
      lines.push(escH(t('inv.confidence_label','Confiance'))+' : <b>'+Math.round((node.confidence||0)*100)+'%</b>');
    } else if(node.type==='actor'){
      lines.push('<b style="color:'+( CG_LAYER_COLORS[node.layer]||CG_COLORS.actor)+'">'+escH(node.label||'')+'</b>'+(node.ticker?' ('+escH(node.ticker)+')':''));
      var layerNames={0:t('inv.layer_producer','Producteur'),1:t('inv.layer_refiner','Raffineur'),2:t('inv.layer_transformer','Transformateur'),3:t('inv.layer_user','Utilisateur'),4:t('inv.layer_financial','Financier')};
      lines.push(escH(t('inv.layer_label','Couche'))+' : '+escH(layerNames[node.layer]||'?'));
      if(node.tension_score) lines.push(escH(t('inv.tension_label','Tension'))+' : <span style="color:'+riskColor(node.tension_score)+'">'+node.tension_score+'</span>');
    } else if(node.type==='event'){
      lines.push('<b style="color:#ff4d2e">'+escH(node.label||'')+'</b>');
      if(node.date) lines.push('<span style="color:#888">'+escH(node.date)+'</span>');
      if(node.roberta!==null&&node.roberta!==undefined) lines.push('Sentiment: <span style="color:'+(node.roberta>=0.5?'var(--inv-up)':'var(--inv-down)')+'">'+node.roberta.toFixed(2)+'</span>');
    } else if(node.type==='material'){
      lines.push('<b style="color:#ffb300">'+escH(node.label||'')+'</b>');
      if(node.tension_score) lines.push(escH(t('inv.tension_label','Tension'))+' : <span style="color:'+riskColor(node.tension_score)+'">'+node.tension_score+'</span>');
    } else {
      lines.push('<b>'+escH(node.label||node.id)+'</b>');
    }
    if(node._tension>0.3) lines.push('<span style="color:#ff1744">\u26a0 '+escH(t('inv.propagation_label','Propagation'))+' : '+Math.round(node._tension*100)+'%</span>');
    tooltipEl.innerHTML=lines.join('<br>');
    tooltipEl.style.display='block';
    tooltipEl.style.left='10px';tooltipEl.style.bottom='10px';
  });

  // ── Click — navigate to actor ticker
  graph.onNodeClick(function(node){
    if(node && node.type==='actor' && node.ticker && !node.is_current){
      var dest=TICKER_MAP[node.ticker]||node.ticker;
      setHash('asset/'+dest);goAsset(dest);
    }
  });

  // ── Camera + auto-rotation
  graph.cameraPosition({x:0,y:0,z:120});
  setTimeout(function(){
    if(graph.controls){
      var ctrl=graph.controls();
      if(ctrl){ctrl.autoRotate=true;ctrl.autoRotateSpeed=0.3;}
    }
  },100);

  // ── Pulse animation for tense nodes
  var startTime=Date.now();
  graph.onEngineTick(function(){
    var elapsed=(Date.now()-startTime)/1000;
    nodeObjects.forEach(function(grp){
      if(!grp.__pulse) return;
      var star=grp.getObjectByName('star');
      if(!star||!star.__baseScale) return;
      var n=grp.__nodeData;
      var pulse=0.5+0.5*Math.sin(elapsed*3+(n._tension||0)*10);
      var scale=star.__baseScale*(1+pulse*0.15*(n._tension||0));
      star.scale.set(scale,scale,1);
    });
  });

  // ── graphData EN DERNIER (feedback forcegraph_data_last)
  // Store source/target as strings before 3d-force-graph overwrites them
  data.links.forEach(function(lk){lk.__src=lk.source;lk.__tgt=lk.target;});
  graph.graphData({nodes:data.nodes,links:data.links});

  _causalGraph3D=graph;

  // Resize handler (deconnecte par _destroyCausalGraph)
  if(typeof ResizeObserver!=='undefined'){
    _causalGraphResize=new ResizeObserver(function(entries){
      var w=entries[0].contentRect.width;
      if(w>0 && _causalGraph3D===graph) graph.width(w);
    });
    _causalGraphResize.observe(container);
  }
}

/** Supply chain bubble graph — vertical layered layout */
function supplyChainSVG(data,opts){
  opts=opts||{};
  var nodes=(data.nodes||[]).slice(),edges=(data.edges||[]).slice();
  if(!nodes.length) return '';
  var highlight=(opts.highlight||'').toUpperCase();

  // Layer config
  var isWikiOnly=!!data.wiki_only;
  var layerKeys=isWikiOnly?['subsidiaries','production','company','shareholders','peers']:['extraction','refining','processing','product','financial'];
  var layerFb=isWikiOnly?['FILIALES','PRODUCTION','ENTREPRISE','ACTIONNAIRES','PAIRS SECTEUR']:['EXTRACTION','RAFFINAGE','TRANSFO','PRODUIT','FINANCIER'];
  var layerLabels=layerKeys.map(function(k,i){return t('inv.layer_'+k,layerFb[i]).toUpperCase();});

  // Corporate graph: sector peers from the registry fill the last column
  if(isWikiOnly&&data.sector_peers&&data.sector_peers.length){
    var cur=nodes.find(function(n){return n.is_current;});
    data.sector_peers.forEach(function(p){
      if(nodes.some(function(n){return n.id===p.id;})) return;
      nodes.push(Object.assign({},p,{layer:4}));
      if(cur) edges.push({source:cur.id,target:p.id,material:'_PEER',criticality:30});
    });
  }
  var layerX=[55,170,295,420,555];
  var W=620;

  // Group nodes by layer
  var byLayer={};
  nodes.forEach(function(n){
    var l=n.layer!=null?n.layer:3;
    if(!byLayer[l]) byLayer[l]=[];
    byLayer[l].push(n);
  });

  // Compute height
  var maxPerLayer=0;
  for(var l in byLayer){if(byLayer[l].length>maxPerLayer) maxPerLayer=byLayer[l].length;}
  var rowH=48;
  var H=Math.max(280,maxPerLayer*rowH+80);
  var topY=50;

  // Assign positions
  var posMap={};
  for(var l in byLayer){
    var col=byLayer[l];
    var x=layerX[parseInt(l)]||300;
    var totalH=(col.length-1)*rowH;
    var startY=topY+(H-topY-30)/2-totalH/2;
    col.forEach(function(n,i){
      posMap[n.id]={x:x,y:startY+i*rowH};
    });
  }

  // Bubble radius by market_cap
  function bRadius(mc){return mc==='large'?16:mc==='small'?9:12;}
  // Truncate name
  function shortName(nm){return nm.length>14?nm.substring(0,12)+'\u2026':nm;}
  // Chemical symbol for material
  var matSymbols={LITHIUM:'Li',COBALT:'Co',COPPER:'Cu',NICKEL:'Ni',GRAPHITE:'C',
    MANGANESE:'Mn',SILICON:'Si',GALLIUM:'Ga',GERMANIUM:'Ge',INDIUM:'In',
    NEODYMIUM:'Nd',DYSPROSIUM:'Dy',TERBIUM:'Tb',TUNGSTEN:'W',VANADIUM:'V',
    TITANIUM:'Ti',SELENIUM:'Se',TELLURIUM:'Te',ANTIMONY:'Sb',ARSENIC:'As',
    EUROPIUM:'Eu',LANTHANUM:'La',CERIUM:'Ce',PRASEODYMIUM:'Pr',
    BISMUTH:'Bi',FLUORSPAR:'F',HAFNIUM:'Hf',SCANDIUM:'Sc'};

  var svg='<svg viewBox="0 0 '+W+' '+H+'" width="100%" height="'+H+'" style="display:block;overflow:visible">';

  // Layer labels
  for(var li=0;li<5;li++){
    if(!byLayer[li]&&li>0) continue;
    svg+='<text x="'+layerX[li]+'" y="22" text-anchor="middle" fill="var(--inv-dim)" font-family="var(--inv-mono)" font-size="7" letter-spacing=".12em">'+layerLabels[li]+'</text>';
    // Vertical guide line
    svg+='<line x1="'+layerX[li]+'" y1="32" x2="'+layerX[li]+'" y2="'+(H-10)+'" stroke="var(--inv-border)" stroke-width="0.5" stroke-dasharray="3,4" opacity="0.4"/>';
  }

  // Edges (behind nodes)
  edges.forEach(function(e){
    var sp=posMap[e.source],tp=posMap[e.target];
    if(!sp||!tp) return;
    var isWiki=e.material==='_WIKI';
    var isPeer=e.material==='_PEER';
    var crit=e.criticality||50;
    var opacity=isPeer?0.3:(isWiki?0.35:(0.15+crit/100*0.45));
    var tensCol='var(--inv-dim)';
    if(!isWiki&&data.tensions&&data.tensions[e.material]){
      var rs=data.tensions[e.material].risk_score||50;
      tensCol=riskColor(rs);
    }
    if(isWiki) tensCol='var(--inv-accent)';
    // Cubic bezier
    var dx=(tp.x-sp.x)*0.45;
    var d='M'+sp.x+','+sp.y+' C'+(sp.x+dx)+','+sp.y+' '+(tp.x-dx)+','+tp.y+' '+tp.x+','+tp.y;
    var dash=isPeer?' stroke-dasharray="2,3"':(isWiki?' stroke-dasharray="4,3"':'');
    svg+='<path d="'+d+'" fill="none" stroke="'+tensCol+'" stroke-width="'+(isWiki||isPeer?'1':'1.5')+'"'+dash+' opacity="'+opacity.toFixed(2)+'"/>';
    // Badge at midpoint
    var sym=isWiki||isPeer?'':(matSymbols[e.material]||'');
    var badgeLabel=isWiki?(e.relation==='parent'?'\u2191':(e.relation==='subsidiary'?'\u2193':(e.relation==='owner'?'\u2190':'~'))):sym;
    if(badgeLabel){
      var mx=(sp.x+tp.x)/2,my=(sp.y+tp.y)/2;
      svg+='<rect x="'+(mx-8)+'" y="'+(my-6)+'" width="16" height="12" rx="3" fill="var(--inv-bg2)" stroke="'+tensCol+'" stroke-width="0.5" opacity="0.85"/>';
      svg+='<text x="'+mx+'" y="'+(my+3)+'" text-anchor="middle" fill="'+tensCol+'" font-family="var(--inv-mono)" font-size="7" font-weight="600">'+badgeLabel+'</text>';
    }
  });

  // Nodes
  nodes.forEach(function(n){
    var p=posMap[n.id];
    if(!p) return;
    var r=bRadius(n.market_cap);
    var col=riskColor(n.tension_score||50);
    var isCurrent=n.is_current||(n.ticker||'').toUpperCase()===highlight;
    var isWikiNode=n.source==='wikidata';
    var isPeerNode=n.source==='sector_peer';
    var strokeW=isCurrent?2.5:(isWikiNode?1:1);
    var strokeCol=isCurrent?'var(--inv-accent)':(isWikiNode?'var(--inv-accent)':(isPeerNode?'var(--inv-dim)':col));
    var fillOpacity=isCurrent?0.35:(isWikiNode||isPeerNode?0.1:0.2);
    var dashNode=isWikiNode?' stroke-dasharray="3,2"':'';

    var clickable=n.ticker&&n.ticker.length>0;
    var displayTk=(typeof TICKER_MAP!=='undefined'&&TICKER_MAP[n.ticker])?TICKER_MAP[n.ticker]:n.ticker;
    svg+='<g'+(clickable?' data-action="asset" data-id="'+escH(displayTk)+'" style="cursor:pointer"':' style="cursor:default"')+'>';
    // Glow for current
    if(isCurrent){
      svg+='<circle cx="'+p.x+'" cy="'+p.y+'" r="'+(r+5)+'" fill="var(--inv-accent)" opacity="0.1">';
      svg+='<animate attributeName="opacity" values="0.1;0.25;0.1" dur="2s" repeatCount="indefinite"/>';
      svg+='</circle>';
    }
    svg+='<circle cx="'+p.x+'" cy="'+p.y+'" r="'+r+'" fill="'+col+'" fill-opacity="'+fillOpacity+'" stroke="'+strokeCol+'" stroke-width="'+strokeW+'"'+dashNode+'/>';
    // Country flag dot
    if(n.country){
      svg+='<circle cx="'+(p.x+r-2)+'" cy="'+(p.y-r+2)+'" r="3" fill="var(--inv-bg2)" stroke="var(--inv-border)" stroke-width="0.5"/>';
      svg+='<text x="'+(p.x+r-2)+'" y="'+(p.y-r+4.5)+'" text-anchor="middle" font-size="4">'+escH(n.country)+'</text>';
    }
    // Ticker label
    svg+='<text x="'+p.x+'" y="'+(p.y+r+11)+'" text-anchor="middle" fill="'+(isCurrent?'var(--inv-accent)':'var(--inv-text)')+'" font-family="var(--inv-mono)" font-size="'+(isCurrent?'9':'8')+'" font-weight="'+(isCurrent?'700':'500')+'">'+escH(n.ticker)+'</text>';
    // Name
    svg+='<text x="'+p.x+'" y="'+(p.y+r+21)+'" text-anchor="middle" fill="var(--inv-dim)" font-family="var(--inv-mono)" font-size="6.5">'+escH(shortName(n.name))+'</text>';
    svg+='</g>';
  });

  svg+='</svg>';
  return svg;
}

/** Panel — card wrapper with optional accent border and title */
/** Ordre enregistre des panneaux + ceux apparus depuis (sinon un nouveau panneau,
 *  absent de l'ordre sauvegarde, n'etait jamais affiche). */
var PANEL_DEFAULTS={
  situation:['heatmap','signals','alerts','sentiment','facteur_z','emerging'],
  marches:['macro','watchlist','sectors'],
  portfolio:['positions','allocation','geo_expo','simulator','reports']
};
function panelOrderFor(tab,defaults){
  defaults=defaults||PANEL_DEFAULTS[tab]||[];
  var saved=Array.isArray(state.panelOrder&&state.panelOrder[tab])?state.panelOrder[tab]:[];
  var order=saved.filter(function(id){return defaults.indexOf(id)!==-1;});
  defaults.forEach(function(id){if(order.indexOf(id)===-1) order.push(id);});
  return order;
}
function isPanelHidden(pid){return pid&&state.hiddenPanels.indexOf(pid)!==-1;}
function panelHTML(opts,bodyHTML){
  opts=opts||{};
  var accent=opts.accent||'',title=opts.title||'',badge=opts.badge||'',dense=!!opts.dense,pad=opts.pad!=null?opts.pad:12;
  var pid=opts.pid||'';
  if(pid&&isPanelHidden(pid)) return '';
  var borderStyle=accent?'border-left:2px solid '+accent+';':'';
  var draggable=pid?' draggable="true"':'';
  var s='<div class="inv-panel"'+(pid?' data-panel-id="'+escH(pid)+'"':'')+draggable+' style="'+borderStyle+'">';
  if(title){
    s+='<div class="inv-panel-head"'+(dense?' style="padding:6px 10px"':'')+'>';
    if(pid) s+='<span class="inv-drag-grip" title="'+t('inv.drag_reorder','Glisser pour réordonner')+'">⠿</span>';
    s+='<div style="display:flex;align-items:center;gap:8px;min-width:0">';
    s+='<span class="inv-panel-title" style="color:'+(accent||'var(--inv-dim)')+'">'+escH(title)+'</span>';
    if(badge) s+='<span class="inv-panel-badge" style="color:'+(accent||'var(--inv-dim)')+';border-color:'+(accent||'var(--inv-border)')+'">'+badge+'</span>';
    s+='</div>';
    if(opts.action) s+=opts.action;
    s+='</div>';
  }
  s+='<div class="inv-panel-body" style="padding:'+pad+'px">';
  s+=bodyHTML||'';
  s+='</div></div>';
  return s;
}

// ═══════════════════════════════════════════════════════════════
// State — localStorage backed
// ═══════════════════════════════════════════════════════════════
var state={
  tab:'situation',       // situation | marches | portfolio
  detail:null,           // {type:'country|sector|asset|alerts|reports', id:string|null}
  mode:'pro',            // pro | amateur
  sidebarOpen:false,
  filters:{
    countries:INV_COUNTRIES.map(function(c){return c.code;}),
    sectors:INV_SECTORS.map(function(s){return s.id;}),
    riskMin:0,riskMax:100,period:'30j',
  },
  watchlist:INV_DEFAULT_WATCHLIST.slice(),
  portfolio:[],
  theme:'default',       // default | bloomberg | trading | light
  density:'normal',      // compact | normal | comfortable
  accentColor:null,      // null = theme default, or hex from palette
  hiddenPanels:[],       // panel IDs hidden by user (L2.5)
  panelOrder:{           // L3 — custom panel order per tab
    situation:['heatmap','signals','alerts','sentiment','facteur_z','emerging'],
    marches:['watchlist','sectors','macro'],
    portfolio:['positions','allocation','geo_expo','simulator','reports']
  },
};

// ── Migration tickers : anciens noms humains → tickers yFinance ──
var TICKER_MIGRATION={
  'BRENT':'BZ=F','CRUDE':'CL=F','OIL':'CL=F','PETROLE':'CL=F',
  'GOLD':'GC=F','OR':'GC=F','SILVER':'SI=F','ARGENT':'SI=F',
  'PLATINUM':'PL=F','PALLADIUM':'PA=F',
  'CU':'HG=F','COPPER':'HG=F','CUIVRE':'HG=F',
  'WHEAT':'ZW=F','BLE':'ZW=F','CORN':'ZC=F','MAIS':'ZC=F','SOYBEAN':'ZS=F','SOJA':'ZS=F',
  'COCOA':'CC=F','CACAO':'CC=F','COFFEE':'KC=F','CAFE':'KC=F',
  'GAS':'NG=F','GAZ':'NG=F',
  'BTC':'BTC-USD','ETH':'ETH-USD','SOL':'SOL-USD',
  'EURO':'EURUSD=X','EURJPY':'EURJPY=X',
  'DXY':'DX-Y.NYB','DOLLAR':'DX-Y.NYB',
  'SP500':'^GSPC','SPX':'^GSPC','DOW':'^DJI','NASDAQ':'^IXIC',
  'CAC':'^FCHI','CAC40':'^FCHI','DAX':'^GDAXI','FTSE':'^FTSE',
  'NIKKEI':'^N225','HSI':'^HSI','HANGSENG':'^HSI',
};
function _migrateTickers(list){
  if(!list||!list.length) return list;
  var changed=false;
  var result=list.map(function(tk){
    var upper=tk.toUpperCase();
    if(TICKER_MIGRATION[upper]){changed=true;return TICKER_MIGRATION[upper];}
    return tk;
  });
  // Deduplicate
  var seen={},deduped=[];
  result.forEach(function(tk){if(!seen[tk]){seen[tk]=1;deduped.push(tk);}});
  return deduped;
}

function loadState(){
  try{
    var keys=['investo_tab','investo_sidebar','investo_filters','investo_watchlist','investo_portfolio','investo_mode','investo_theme','investo_density','investo_accentColor','investo_hiddenPanels','investo_panelOrder'];
    var defaults=[state.tab,state.sidebarOpen,state.filters,state.watchlist,state.portfolio,state.mode,state.theme,state.density,state.accentColor,state.hiddenPanels,state.panelOrder];
    var targets=['tab','sidebarOpen','filters','watchlist','portfolio','mode','theme','density','accentColor','hiddenPanels','panelOrder'];
    for(var i=0;i<keys.length;i++){
      var raw=localStorage.getItem(keys[i]);
      if(raw!=null){try{state[targets[i]]=JSON.parse(raw);}catch(e){}}
    }
    // Migrer les anciens noms de tickers dans watchlist et portfolio
    if(state.watchlist&&state.watchlist.length){
      var migrated=_migrateTickers(state.watchlist);
      if(migrated.join(',')!==state.watchlist.join(',')){
        state.watchlist=migrated;
        saveKey('investo_watchlist',state.watchlist);
      }
    }
    if(state.portfolio&&state.portfolio.length){
      state.portfolio.forEach(function(p){
        var upper=(p.ticker||'').toUpperCase();
        if(TICKER_MIGRATION[upper]) p.ticker=TICKER_MIGRATION[upper];
      });
      saveKey('investo_portfolio',state.portfolio);
    }
  }catch(e){}
}

function saveKey(key,value){
  try{localStorage.setItem(key,JSON.stringify(value));}catch(e){}
}

// Filters saved before knownSectors/knownCountries existed were built from these lists
var LEGACY_FILTER_SECTORS=['energy','metals','rare','semi','agri','defense','health'];
var LEGACY_FILTER_COUNTRIES=['FR','DE','US','CN','RU','SA','BR','AU','CD','TW'];
// New sectors/countries start checked; ones the user unchecked stay unchecked.
function _reconcileFilters(){
  var f=state.filters,changed=false;
  [
    ['sectors','knownSectors',INV_SECTORS.map(function(s){return s.id;}),LEGACY_FILTER_SECTORS],
    ['countries','knownCountries',INV_COUNTRIES.map(function(c){return c.code;}),LEGACY_FILTER_COUNTRIES]
  ].forEach(function(e){
    var sel=e[0],kn=e[1],all=e[2];
    if(!Array.isArray(f[sel])){f[sel]=all.slice();changed=true;}
    var known=Array.isArray(f[kn])?f[kn]:e[3];
    all.forEach(function(id){
      if(known.indexOf(id)===-1&&f[sel].indexOf(id)===-1){f[sel].push(id);changed=true;}
    });
    if(!Array.isArray(f[kn])||f[kn].join(',')!==all.join(',')){f[kn]=all.slice();changed=true;}
  });
  if(changed){saveKey('investo_filters',f);_syncSettingsToServer();}
}

// ── Visual prefs — capture CSS defaults & apply theme/density/accent ──
var _rootTokens=['--inv-bg','--inv-bg2','--inv-accent','--inv-text','--inv-dim',
  '--inv-warn','--inv-danger','--inv-panel','--inv-border','--inv-up','--inv-down',
  '--inv-flat','--inv-aia','--inv-risk-low','--inv-risk-mod','--inv-risk-high',
  '--inv-risk-crit','--inv-topbar-bg','--inv-fs'];
var _rootDefaults={};
(function(){
  var cs=getComputedStyle(document.documentElement);
  _rootTokens.forEach(function(k){
    var v=cs.getPropertyValue(k).trim();
    if(v) _rootDefaults[k]=v;
  });
  // topbar-bg may not exist in :root yet — set fallback
  if(!_rootDefaults['--inv-topbar-bg']) _rootDefaults['--inv-topbar-bg']='rgba(10,16,12,.85)';
  if(!_rootDefaults['--inv-fs']) _rootDefaults['--inv-fs']='13px';
})();

function applyVisualPrefs(){
  var root=document.documentElement;
  // 1. Reset all tokens to defaults
  _rootTokens.forEach(function(k){
    if(_rootDefaults[k]) root.style.setProperty(k,_rootDefaults[k]);
  });
  // 2. Apply theme overrides
  var theme=INV_THEMES[state.theme]||{};
  Object.keys(theme).forEach(function(k){root.style.setProperty(k,theme[k]);});
  // 3. Apply density
  var dens=INV_DENSITIES[state.density]||INV_DENSITIES['normal'];
  root.style.setProperty('--inv-fs',dens['--inv-fs']);
  var app=document.getElementById('invApp');
  if(app) app.style.zoom=dens.zoom===1?'':String(dens.zoom);
  // 4. Accent override (takes priority over theme)
  if(state.accentColor) root.style.setProperty('--inv-accent',state.accentColor);
  // 5. Body background
  document.body.style.background=getComputedStyle(root).getPropertyValue('--inv-bg').trim();
  // 6. Update settings panel active states if open
  renderSettingsPanel();
}

function renderSettingsPanel(){
  var el=document.getElementById('invSettingsPopover');
  if(!el||getComputedStyle(el).display==='none') return;
  var html='';
  // Theme
  html+='<div style="margin-bottom:12px"><div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:6px">'+t('inv.settings_theme','Thème')+'</div>';
  html+='<div style="display:flex;gap:6px;flex-wrap:wrap">';
  Object.keys(INV_THEMES).forEach(function(tid){
    var active=state.theme===tid;
    var bg=INV_THEMES[tid]['--inv-bg']||_rootDefaults['--inv-bg'];
    var ac=INV_THEMES[tid]['--inv-accent']||_rootDefaults['--inv-accent'];
    html+='<div data-action="inv-set-theme" data-theme="'+tid+'" style="cursor:pointer;width:56px;padding:6px 4px;border-radius:6px;text-align:center;border:1.5px solid '+(active?ac:'transparent')+';background:rgba(255,255,255,.04);transition:all .2s">';
    html+='<div style="width:32px;height:18px;border-radius:3px;margin:0 auto 4px;background:'+bg+';border:1px solid '+ac+'"></div>';
    html+='<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.06em;color:'+(active?'var(--inv-accent)':'var(--inv-dim)')+'">'+escH(INV_THEME_LABELS[tid]||tid)+'</div>';
    html+='</div>';
  });
  html+='</div></div>';
  // Density
  html+='<div style="margin-bottom:12px"><div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:6px">'+t('inv.settings_density','Densité')+'</div>';
  html+='<div style="display:flex;gap:4px">';
  var densLabels={compact:t('inv.density_compact','Compact'),normal:t('inv.density_normal','Normal'),comfortable:t('inv.density_comfortable','Confort')};
  Object.keys(INV_DENSITIES).forEach(function(did){
    var active=state.density===did;
    html+='<div data-action="inv-set-density" data-density="'+did+'" style="cursor:pointer;flex:1;padding:5px 8px;border-radius:4px;text-align:center;font-size:9px;font-family:var(--inv-mono);letter-spacing:.06em;border:1px solid '+(active?'var(--inv-accent)':'var(--inv-border)')+';color:'+(active?'var(--inv-accent)':'var(--inv-dim)')+';background:'+(active?cssAlpha('var(--inv-accent)',0.06):'transparent')+';transition:all .2s">'+escH(densLabels[did])+'</div>';
  });
  html+='</div></div>';
  // Accent
  html+='<div><div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:6px">'+t('inv.settings_accent','Accent')+'</div>';
  html+='<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">';
  // "Auto" option = use theme default
  var autoActive=!state.accentColor;
  html+='<div data-action="inv-set-accent" data-accent="" style="cursor:pointer;width:22px;height:22px;border-radius:50%;border:2px solid '+(autoActive?'var(--inv-text)':'var(--inv-border)')+';display:flex;align-items:center;justify-content:center;font-size:8px;color:var(--inv-dim);background:transparent" title="Auto">A</div>';
  INV_ACCENT_PALETTE.forEach(function(hex){
    var active=state.accentColor===hex;
    html+='<div data-action="inv-set-accent" data-accent="'+hex+'" style="cursor:pointer;width:22px;height:22px;border-radius:50%;background:'+hex+';border:2px solid '+(active?'#fff':'transparent')+';box-shadow:'+(active?'0 0 8px '+hex:'none')+';transition:all .2s" title="'+hex+'"></div>';
  });
  html+='</div></div>';
  // ── Mode d'affichage (la mise en page simplifiee n'etait accessible que depuis
  //    une page de test) ──
  html+='<div style="margin-top:12px"><div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:6px">'+escH(t('inv.settings_mode','Mode d\u2019affichage'))+'</div>';
  html+='<div style="display:flex;gap:4px">';
  [{id:'pro',label:t('inv.mode_pro','TRADER PRO')},{id:'amateur',label:t('inv.mode_simple','SIMPLIFI\u00c9')}].forEach(function(m){
    var active=state.mode===m.id;
    html+='<button type="button" data-action="inv-set-mode" data-mode="'+m.id+'" aria-pressed="'+active+'" style="cursor:pointer;flex:1;padding:5px 8px;border-radius:4px;text-align:center;font-size:9px;font-family:var(--inv-mono);letter-spacing:.06em;border:1px solid '+(active?'var(--inv-accent)':'var(--inv-border)')+';color:'+(active?'var(--inv-accent)':'var(--inv-dim)')+';background:'+(active?cssAlpha('var(--inv-accent)',0.06):'transparent')+'">'+escH(m.label)+'</button>';
  });
  html+='</div></div>';
  // ── Panels toggle (L2.5) ──
  var _panelDefs=[
    {tab:'situation',panels:[
      {id:'heatmap',label:t('inv.panel_heatmap','Heatmap')},
      {id:'signals',label:t('inv.panel_signals','Signaux faibles')},
      {id:'alerts',label:t('inv.panel_alerts','Alertes')},
      {id:'sentiment',label:t('inv.panel_sentiment','Sentiment RSS')},
      {id:'facteur_z',label:t('inv.panel_facteur_z','Facteur Z')},
      {id:'emerging',label:t('inv.panel_emerging','Émergents')}
    ]},
    {tab:'marches',panels:[
      {id:'watchlist',label:t('inv.panel_watchlist','Watchlist')},
      {id:'sectors',label:t('inv.panel_sectors','Secteurs')},
      {id:'macro',label:t('inv.panel_macro','Macro Pulse')}
    ]},
    {tab:'portfolio',panels:[
      {id:'positions',label:t('inv.panel_positions','Positions')},
      {id:'allocation',label:t('inv.panel_allocation','Allocation')},
      {id:'geo_expo',label:t('inv.panel_geo_expo','Expo. géo')},
      {id:'simulator',label:t('inv.panel_simulator','Simulateur')},
      {id:'reports',label:t('inv.panel_reports','Rapports IA')}
    ]}
  ];
  html+='<div style="margin-top:12px;border-top:1px solid var(--inv-border);padding-top:10px">';
  html+='<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:8px">'+t('inv.settings_panels','Panneaux visibles')+'</div>';
  _panelDefs.forEach(function(grp){
    var tabLabel={situation:'Situation',marches:t('inv.tab_markets','Marchés'),portfolio:'Portfolio'}[grp.tab]||grp.tab;
    html+='<div style="margin-bottom:6px"><div style="font-size:8px;color:var(--inv-dim);margin-bottom:3px;font-family:var(--inv-mono)">'+escH(tabLabel)+'</div>';
    html+='<div style="display:flex;flex-wrap:wrap;gap:3px">';
    grp.panels.forEach(function(p){
      var visible=state.hiddenPanels.indexOf(p.id)===-1;
      html+='<div data-action="inv-toggle-panel" data-panel="'+p.id+'" style="cursor:pointer;padding:3px 7px;border-radius:3px;font-size:8px;font-family:var(--inv-mono);letter-spacing:.04em;border:1px solid '+(visible?'var(--inv-accent)':'var(--inv-border)')+';color:'+(visible?'var(--inv-accent)':'var(--inv-dim)')+';background:'+(visible?cssAlpha('var(--inv-accent)',0.08):'transparent')+';opacity:'+(visible?'1':'.5')+';transition:all .2s">'+escH(p.label)+'</div>';
    });
    html+='</div></div>';
  });
  html+='<div style="margin-top:8px"><button data-action="inv-reset-order" style="cursor:pointer;padding:4px 9px;border-radius:999px;font-size:8px;font-family:var(--inv-mono);letter-spacing:.06em;border:1px solid var(--inv-border);color:var(--inv-dim);background:transparent;transition:all .15s">'+t('inv.settings_reset_order','Réinitialiser l\'ordre des panneaux')+'</button></div>';
  html+='</div>';
  el.innerHTML=html;
}

function toggleSettingsPanel(){
  var el=document.getElementById('invSettingsPopover');
  if(!el) return;
  var visible=getComputedStyle(el).display!=='none';
  if(visible){
    el.style.display='none';
  } else {
    el.style.display='block';
    renderSettingsPanel();
  }
}

// Server sync — authenticated users get watchlist/portfolio persisted in Redis
var _userAuthenticated=false;
function _syncWatchlistToServer(){
  if(!_userAuthenticated) return;
  fetch(API+'/user/watchlist',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({watchlist:state.watchlist})}).catch(function(){});
}
function _syncPortfolioToServer(){
  if(!_userAuthenticated) return;
  fetch(API+'/user/portfolio',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:state.portfolio})}).catch(function(){});
}
var _settingsSyncTimer=null;
function _syncSettingsToServer(){
  if(!_userAuthenticated) return;
  if(_settingsSyncTimer) clearTimeout(_settingsSyncTimer);
  _settingsSyncTimer=setTimeout(function(){
    _settingsSyncTimer=null;
    fetch(API+'/user/settings',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({settings:{tab:state.tab,mode:state.mode,sidebarOpen:state.sidebarOpen,filters:state.filters,theme:state.theme,density:state.density,accentColor:state.accentColor,hiddenPanels:state.hiddenPanels,panelOrder:state.panelOrder}})}).catch(function(){});
  },2000);
}
function _loadServerPrefs(){
  // Visiteur non connecté (état injecté par le gabarit) : pas d'appel, donc pas de 401 dans la console à chaque visite
  if(typeof window!=='undefined'&&window.GEOPOL_USER&&window.GEOPOL_USER.authenticated===false) return;
  fetch(API+'/user/prefs').then(function(r){return r.ok?r.json():null;}).then(function(d){
    if(!d||!d.success) return;
    _userAuthenticated=true;
    var changed=false;
    // Appareil deja synchronise : le serveur fait foi (une suppression faite sur un
    // autre appareil n'est plus annulee par la liste locale perimee). Premiere
    // synchronisation sur cet appareil : union, pour importer les ajouts locaux.
    var synced=false;
    try{synced=localStorage.getItem('investo_server_synced')==='1';}catch(e){}
    var serverWatch=_migrateTickers((d.watchlist||[]).filter(function(x){return typeof x==='string';}));
    var serverPf=(d.portfolio||[]).filter(function(p){return p&&typeof p.ticker==='string';});
    if(synced){
      if(serverWatch.join(',')!==state.watchlist.join(',')){state.watchlist=serverWatch;changed=true;}
      if(JSON.stringify(serverPf)!==JSON.stringify(state.portfolio)){state.portfolio=serverPf;changed=true;}
    } else {
      serverWatch.forEach(function(tk){
        if(!state.watchlist.some(function(x){return canonTicker(x)===canonTicker(tk);})){state.watchlist.push(tk);changed=true;}
      });
      serverPf.forEach(function(p){
        if(!state.portfolio.some(function(x){return canonTicker(x.ticker)===canonTicker(p.ticker);})){state.portfolio.push(p);changed=true;}
      });
    }
    if(changed){saveKey('investo_watchlist',state.watchlist);saveKey('investo_portfolio',state.portfolio);}
    // Merge settings: server wins for scalars
    if(d.settings&&typeof d.settings==='object'){
      var s=d.settings;
      // Onglet serveur seulement si l'URL n'en impose pas un et que l'utilisateur
      // n'a pas deja change d'onglet pendant le chargement
      if(s.tab&&['situation','marches','portfolio'].indexOf(s.tab)!==-1&&!parseHash()&&!_tabTouched){
        state.tab=s.tab;saveKey('investo_tab',s.tab);changed=true;
      }
      if(s.mode&&(s.mode==='pro'||s.mode==='amateur')){
        state.mode=s.mode;saveKey('investo_mode',s.mode);changed=true;
      }
      if(typeof s.sidebarOpen==='boolean'){
        state.sidebarOpen=s.sidebarOpen;saveKey('investo_sidebar',s.sidebarOpen);changed=true;
      }
      if(s.filters&&typeof s.filters==='object'){
        var sf=s.filters;
        if(sf.countries) state.filters.countries=sf.countries;
        if(sf.sectors) state.filters.sectors=sf.sectors;
        if(typeof sf.riskMin==='number') state.filters.riskMin=sf.riskMin;
        if(typeof sf.riskMax==='number') state.filters.riskMax=sf.riskMax;
        if(sf.period) state.filters.period=sf.period;
        if(sf.knownSectors) state.filters.knownSectors=sf.knownSectors;
        if(sf.knownCountries) state.filters.knownCountries=sf.knownCountries;
        saveKey('investo_filters',state.filters);
        if(_apiLoaded) _reconcileFilters();
        changed=true;
      }
      // Visual prefs: theme, density, accent
      if(s.theme&&INV_THEMES[s.theme]){
        state.theme=s.theme;saveKey('investo_theme',s.theme);changed=true;
      }
      if(s.density&&INV_DENSITIES[s.density]){
        state.density=s.density;saveKey('investo_density',s.density);changed=true;
      }
      if(s.accentColor&&INV_ACCENT_PALETTE.indexOf(s.accentColor)!==-1){
        state.accentColor=s.accentColor;saveKey('investo_accentColor',s.accentColor);changed=true;
      }
      if(Array.isArray(s.hiddenPanels)){
        state.hiddenPanels=s.hiddenPanels;saveKey('investo_hiddenPanels',s.hiddenPanels);changed=true;
      }
      if(s.panelOrder&&typeof s.panelOrder==='object'){
        state.panelOrder=s.panelOrder;saveKey('investo_panelOrder',s.panelOrder);changed=true;
      }
    }
    if(changed){applyVisualPrefs();if(_apiLoaded)render();}
    // Premiere synchronisation : pousser l'union ; ensuite le serveur fait foi
    if(!synced){
      _syncWatchlistToServer();
      _syncPortfolioToServer();
      try{localStorage.setItem('investo_server_synced','1');}catch(e){}
    }
  }).catch(function(){});
}

/** Get user language from i18n system (geopol_lang) or browser, default 'fr' */
function getInvLang(){
  // i18n.js stocke la langue en chaine brute ('en') ; JSON.parse echouait et la
  // langue du navigateur l'emportait toujours
  try{
    var l=localStorage.getItem('geopol_lang');
    if(l){l=l.replace(/^"|"$/g,'');if(['fr','en','es','ru','zh'].indexOf(l)!==-1) return l;}
  }catch(e){}
  var nav=(navigator.language||'fr').slice(0,2).toLowerCase();
  var supported=['fr','en','es','ru','zh'];
  return supported.indexOf(nav)!==-1?nav:'fr';
}

/** i18n translation helper — wraps global i18n.t() with fallback */
function t(key,fb){
  if(window.i18n&&window.i18n.t){var v=window.i18n.t(key);return v!==key?v:(fb||key);}
  return fb||key;
}

/** Render compact language selector dropdown in topbar */
function renderLangSelector(){
  var el=document.getElementById('invLangSelector');
  if(!el) return;
  var cur=getInvLang().toUpperCase();
  var LANGS=[
    {code:'fr',label:'Fran\u00e7ais'},
    {code:'en',label:'English'},
    {code:'es',label:'Espa\u00f1ol'},
    {code:'zh',label:'\u4e2d\u6587'},
    {code:'ru',label:'\u0420\u0443\u0441\u0441\u043a\u0438\u0439'}
  ];
  var html='<div style="position:relative">';
  html+='<button data-action="inv-lang-toggle" title="Language" style="background:none;border:1px solid '+cssAlpha('var(--inv-accent)',0.25)+';border-radius:4px;color:var(--inv-accent);font-family:var(--inv-mono);font-size:9px;padding:3px 6px;cursor:pointer;letter-spacing:.08em;display:flex;align-items:center;gap:3px;transition:all .2s">';
  html+='<span id="invLangLabel">'+cur+'</span><span style="font-size:7px;opacity:.6">\u25be</span></button>';
  html+='<div id="invLangMenu" style="display:none;position:absolute;top:calc(100% + 4px);right:0;z-index:9999;background:var(--inv-panel);border:1px solid '+cssAlpha('var(--inv-accent)',0.25)+';border-radius:6px;padding:4px 0;min-width:90px;box-shadow:0 4px 16px rgba(0,0,0,.5);backdrop-filter:blur(8px)">';
  LANGS.forEach(function(l){
    var sel=l.code===getInvLang();
    html+='<div data-action="inv-lang-pick" data-lang="'+l.code+'" style="padding:5px 12px;cursor:pointer;font-family:var(--inv-mono);font-size:9px;letter-spacing:.06em;color:'+(sel?'var(--inv-accent)':'var(--inv-dim)')+';display:flex;align-items:center;gap:6px;transition:all .15s">'+l.code.toUpperCase()+' <span style="opacity:.5;font-size:8px">'+escH(l.label)+'</span></div>';
  });
  html+='</div></div>';
  el.innerHTML=html;
}

var _tabTouched=false;
function setTab(id){
  _tabTouched=true;
  state.tab=id;state.detail=null;
  saveKey('investo_tab',id);
  _syncSettingsToServer();
  render();
}

function setDetail(d){
  state.detail=d;
  render();
  window.scrollTo(0,0);
}

function goCountry(code){setDetail({type:'country',id:code});}
function goSector(id){setDetail({type:'sector',id:id});}
function goAsset(tk){setDetail({type:'asset',id:tk});}
function goAlerts(){setDetail({type:'alerts',id:null});}
function goReportsView(){setDetail({type:'reports',id:null});}
function back(){setDetail(null);}

// ── Requetes de detail : une seule a la fois par ressource ; apres un echec,
//    nouvel essai au plus tot 60 s plus tard (sinon chaque rendu relancait la
//    requete : jusqu'a 4 appels /asset identiques de ~20 s pour un ticker froid)
var _inflight={},_failedAt={};
function _canFetch(key){
  return !_inflight[key]&&!(_failedAt[key]&&Date.now()-_failedAt[key]<60000);
}
function _guardedFetch(key,url,timeoutMs,onData,onDone){
  if(!_canFetch(key)) return;
  _inflight[key]=true;
  fetchJSON(url,{},timeoutMs||30000).then(function(resp){
    if(resp&&resp.success!==false){delete _failedAt[key];onData(resp);}
    else _failedAt[key]=Date.now();
  }).catch(function(){_failedAt[key]=Date.now();})
  .then(function(){delete _inflight[key];if(onDone) onDone();});
}
/** La vue affichee depend-elle de ce ticker ? (sinon pas de re-rendu en arriere-plan,
 *  qui detruisait et recreait le graphe 3D et refermait les menus ouverts) */
function _viewShowsTicker(tk){
  if(!state.detail) return state.tab==='marches'||state.tab==='portfolio';
  return state.detail.type==='asset'&&canonTicker(state.detail.id)===canonTicker(tk);
}

// /asset can take ~20s when cold: at most 2 in flight, the rest queued
var _hydrating={},_hydrateQueue=[],_hydrateActive=0;
function _hydrateAsset(tk){
  if(_hydrating[tk]) return;
  _hydrating[tk]=1;
  if(!INV_SEARCH_UNIVERSE.some(function(x){return x.ticker===tk;})){
    // Devise inconnue tant que la fiche n'est pas chargee (pas de conversion supposee en USD)
    INV_SEARCH_UNIVERSE.push({ticker:tk,name:tk,cls:'stock',price:null,ccy:'',sector:'other',geoScore:null});
  }
  _hydrateQueue.push(tk);
  _pumpHydrate();
}
function _pumpHydrate(){
  while(_hydrateActive<2&&_hydrateQueue.length){
    _hydrateActive++;
    _fetchAssetStub(_hydrateQueue.shift());
  }
}
function _fetchAssetStub(tk){
  var stub=INV_SEARCH_UNIVERSE.find(function(x){return x.ticker===tk;});
  stub._failed=false;
  var key='asset:'+tk;
  if(_inflight[key]){_hydrating[tk]=2;_hydrateActive--;_pumpHydrate();return;}
  _inflight[key]=true;
  fetchJSON(API+'/asset/'+encodeURIComponent(tk),{},45000)
    .then(function(resp){
      if(!resp||!resp.success) throw new Error('asset '+tk);
      var d=resp.asset||resp;
      if(typeof d.price==='number') stub.price=d.price;
      if(typeof d.chg==='number') stub.chg=d.chg;
      if(typeof d.chg7d==='number') stub.chg7d=d.chg7d;
      if(Array.isArray(d.spark)&&d.spark.length) stub.spark=d.spark;
      if(typeof d.geoScore==='number') stub.geoScore=d.geoScore;
      if(d.name) stub.name=d.name;
      if(d.ccy) stub.ccy=d.ccy;
      if(d.sector&&d.sector!=='unknown') stub.sector=d.sector;
      _assetDetailCache[tk]=d;
    })
    .catch(function(){stub._failed=true;_failedAt[key]=Date.now();})
    .then(function(){
      delete _inflight[key];
      _hydrating[tk]=2;_hydrateActive--;_pumpHydrate();
      if(_viewShowsTicker(tk)) renderView();
    });
}

function addWatch(tk){
  tk=canonTicker(tk);
  // Comparaison sous forme canonique : 'GOLD' ne s'ajoute plus a cote de 'GC=F'
  if(state.watchlist.some(function(x){return canonTicker(x)===tk;})) return;
  state.watchlist.push(tk);
  saveKey('investo_watchlist',state.watchlist);
  _syncWatchlistToServer();
  // Hydratation relancee par le rendu de la watchlist ; seulement reautorisee
  // si une tentative precedente a echoue (evite une double requete /asset)
  var a=invResolveAsset(tk);
  if((!a||a.price==null)&&_hydrating[tk]===2) delete _hydrating[tk];
  render();
}
function removeWatch(tk){
  var canon=canonTicker(tk);
  state.watchlist=state.watchlist.filter(function(x){return canonTicker(x)!==canon;});
  saveKey('investo_watchlist',state.watchlist);
  _syncWatchlistToServer();
  render();
}
function addPosition(tk){
  tk=canonTicker(tk);
  if(state.portfolio.some(function(p){return canonTicker(p.ticker)===tk;})) return;
  var a=invResolveAsset(tk);
  var price=a&&typeof a.price==='number'&&a.price>0?a.price:null;
  // Prix inconnu : 1 unite, prix de revient fixe au premier prix reel (fixCostBasis).
  // Un prix fictif a 100 produisait un faux P&L des l'arrivee de la vraie cotation.
  var qty=price==null?1:price>=1000?+(5000/price).toFixed(2):Math.max(1,Math.round(5000/price));
  state.portfolio.push({ticker:tk,qty:qty,avg:price});
  saveKey('investo_portfolio',state.portfolio);
  _syncPortfolioToServer();
  render();
}
function removePosition(tk){
  var canon=canonTicker(tk);
  state.portfolio=state.portfolio.filter(function(p){return canonTicker(p.ticker)!==canon;});
  saveKey('investo_portfolio',state.portfolio);
  _syncPortfolioToServer();
  render();
}

function toggleMode(){
  state.mode=state.mode==='pro'?'amateur':'pro';
  saveKey('investo_mode',state.mode);
  _syncSettingsToServer();
  renderModeBadge();
  renderView();
}

// ═══════════════════════════════════════════════════════════════
// Hash router
// ═══════════════════════════════════════════════════════════════
function parseHash(){
  var h=location.hash.replace(/^#/,'');
  if(!h) return null;
  var parts=h.split('/');
  var type=parts[0],id=parts[1]?decodeURIComponent(parts[1]):null;
  // Resolve API ticker to display ticker (BZ=F → BRENT)
  if(id&&type==='asset'&&typeof TICKER_MAP!=='undefined'&&TICKER_MAP[id]){id=TICKER_MAP[id];}
  if(['situation','marches','portfolio'].indexOf(type)!==-1){
    return{tab:type,detail:null};
  }
  if(['country','sector','asset','alerts','reports'].indexOf(type)!==-1){
    return{tab:state.tab,detail:{type:type,id:id}};
  }
  return null;
}

function applyHash(){
  var p=parseHash();
  if(!p){
    // Retour a l'URL sans ancre : vue par defaut de l'onglet (la fiche restait affichee)
    if(state.detail){state.detail=null;render();}
    return;
  }
  if(p.detail){
    state.detail=p.detail;
  } else {
    state.tab=p.tab;
    state.detail=null;
    saveKey('investo_tab',state.tab);
    _syncSettingsToServer();
  }
  render();
}

function setHash(path){
  // Identifiant encode (tickers ^GSPC, BZ=F, BRK.B...) ; parseHash le decode
  var i=path.indexOf('/');
  var h=i===-1?path:path.slice(0,i+1)+encodeURIComponent(path.slice(i+1));
  history.pushState(null,null,'#'+h);
}

// ═══════════════════════════════════════════════════════════════
// Render — KPI Strip
// ═══════════════════════════════════════════════════════════════
function renderKPIStrip(){
  var el=document.getElementById('invKPIStrip');
  if(!el) return;
  var kpiKeys=['riskIndex','signals','alerts','vix','fearGreed'];
  var kpiI18n={
    riskIndex:{label:t('inv.kpi_risk','Indice de risque'),unit:t('inv.kpi_risk_unit','/100')},
    signals:{label:t('inv.kpi_signals','Signaux faibles'),unit:t('inv.kpi_signals_unit','actifs')},
    alerts:{label:t('inv.kpi_alerts','Alertes'),unit:t('inv.kpi_alerts_unit','actives')},
    vix:{label:t('inv.kpi_vix','VIX'),unit:t('inv.kpi_vix_unit','vol. S&P')},
    fearGreed:{label:t('inv.kpi_fg','Fear & Greed'),unit:t('inv.kpi_fg_unit','composite')}
  };
  var kpis=kpiKeys.map(function(key){var k=INV_KPI[key];return{label:kpiI18n[key].label,unit:kpiI18n[key].unit,value:k.value,history:k.history,kind:k.kind,_warn:k._hasAnyFallback||false};});
  var html='';
  kpis.forEach(function(k){
    var col=kpiColor(k.kind,k.value);
    var colAlpha14=cssAlpha(col,0.14);
    var colAlpha12=cssAlpha(col,0.12);
    var blink=(k.kind==='count-alert'&&k.value>=3)?'animation:inv-blink 1.6s ease-in-out infinite;':'';
    html+='<div class="inv-kpi-pill" style="border-color:'+col+';background:radial-gradient(120% 140% at 18% 0%,'+colAlpha14+',transparent 62%),var(--inv-panel);box-shadow:0 0 10px '+colAlpha12+'">';
    html+='<div style="display:flex;align-items:center;gap:7px">';
    html+='<span style="width:7px;height:7px;border-radius:999px;background:'+col+';box-shadow:0 0 7px '+col+';flex-shrink:0;'+blink+'"></span>';
    html+='<span class="inv-kpi-pill-label">'+escH(k.label)+'</span>';
    html+='</div>';
    html+='<div class="inv-kpi-pill-row">';
    html+='<span class="inv-kpi-pill-value" style="color:'+col+'">'+(k.value!=null?k.value:'\u2026')+'</span>';
    if(k._warn) html+='<span style="font-size:8px;color:#f5a623;margin-left:4px" title="Certaines données sont estimées">\u26a0 ESTIMÉ</span>';
    html+='<span class="inv-kpi-pill-sub">'+escH(k.unit)+'</span>';
    html+='</div>';
    html+='<div class="inv-kpi-pill-extra">'+sparkSVG(k.history,{height:16,stroke:col,strokeWidth:1.1,area:true})+'</div>';
    html+='</div>';
  });
  el.innerHTML=html;
}

// ═══════════════════════════════════════════════════════════════
// Render — Alerts Ticker
// ═══════════════════════════════════════════════════════════════
function renderTicker(){
  var el=document.getElementById('invTicker');
  if(!el) return;
  var critical=INV_ALERTS.filter(function(a){return a.severity==='critical'||a.severity==='high';}).slice(0,5);
  if(!critical.length){el.innerHTML='';return;}
  var html='<span class="inv-ticker-live">\u25cf LIVE</span>';
  html+='<div class="inv-ticker-scroll">';
  critical.forEach(function(a){
    html+='<span class="inv-ticker-item" data-action="country" data-id="'+escH(a.country)+'">';
    html+=sevHTML(a.severity)+' '+countryBadgeHTML(a.country)+' ';
    html+='<span style="overflow:hidden;text-overflow:ellipsis;max-width:360px">'+escH(a.title)+'</span>';
    html+='<span style="color:var(--inv-dim);font-size:9px">\u00b7 '+fmtTS(a.ts)+'</span>';
    html+='</span>';
  });
  html+='</div>';
  html+='<button class="inv-ticker-all" data-action="alerts">'+t('inv.ticker_all','Tout voir \u2192')+'</button>';
  el.innerHTML=html;
}

// ═══════════════════════════════════════════════════════════════
// Render — Tab Bar
// ═══════════════════════════════════════════════════════════════
function renderTabBar(){
  var tabs=['situation','marches','portfolio'];
  var labels=['Situation','March\u00e9s','Portfolio'];
  var inDetail=!!state.detail;
  // update active class — dim all when in detail view (alerts, country, etc.)
  var btns=document.querySelectorAll('#invTabBar .inv-tabbar-btn');
  btns.forEach(function(btn){
    var t=btn.getAttribute('data-tab');
    if(!inDetail&&t===state.tab) btn.classList.add('active');
    else btn.classList.remove('active');
  });
  // position highlight — hide when in detail view
  var hl=document.getElementById('invTabHL');
  if(hl) hl.style.opacity=inDetail?'0':'1';
  if(!inDetail) updateTabHighlight();
}

function updateTabHighlight(){
  var bar=document.getElementById('invTabBar');
  var hl=document.getElementById('invTabHL');
  if(!bar||!hl) return;
  var btns=bar.querySelectorAll('.inv-tabbar-btn');
  var idx=0;
  btns.forEach(function(b,i){if(b.getAttribute('data-tab')===state.tab) idx=i;});
  if(!btns.length) return;
  var btn=btns[idx];
  hl.style.left=btn.offsetLeft+'px';
  hl.style.width=btn.offsetWidth+'px';
}

// ═══════════════════════════════════════════════════════════════
// Render — Breadcrumb
// ═══════════════════════════════════════════════════════════════
function renderBreadcrumb(){
  var el=document.getElementById('invBreadcrumb');
  if(!el) return;
  if(!state.detail){el.innerHTML='';return;}
  var d=state.detail;
  var label='';
  if(d.type==='country'){
    var c=INV_COUNTRIES.find(function(c){return c.code===d.id;});
    label=t('inv.breadcrumb_country','Pays')+' \u00b7 '+(c?c.label:d.id);
  } else if(d.type==='sector'){
    var s=INV_SECTORS.find(function(s){return s.id===d.id;});
    label=t('inv.breadcrumb_sector','Secteur')+' \u00b7 '+(s?s.label:d.id);
  } else if(d.type==='asset'){
    label=t('inv.breadcrumb_asset','Actif')+' \u00b7 '+d.id;
  } else if(d.type==='alerts'){
    label=t('inv.breadcrumb_alerts',"Centre d'alertes");
  } else if(d.type==='reports'){
    label=t('inv.breadcrumb_reports','Briefings IA');
  }
  el.innerHTML='<button class="inv-breadcrumb" data-action="back"><span style="font-size:13px">\u2190</span> '+t('inv.back','retour')+' \u00b7 <span style="color:var(--inv-text)">'+escH(label)+'</span></button>';
}

// ═══════════════════════════════════════════════════════════════
// Render — Mode badge
// ═══════════════════════════════════════════════════════════════
function renderModeBadge(){
  var el=document.getElementById('invModeBadge');
  if(!el) return;
  var isPro=state.mode==='pro';
  el.className='inv-mode-badge '+(isPro?'pro':'amateur');
  el.innerHTML='<span class="inv-mode-dot" style="background:'+(isPro?'var(--inv-accent)':'var(--inv-aia)')+'"></span>'+(isPro?t('inv.mode_pro','TRADER PRO'):t('inv.mode_amateur','AMATEUR'));
}

// ═══════════════════════════════════════════════════════════════
// Render — View (tab content or detail) — stubs for S3-S6
// ═══════════════════════════════════════════════════════════════
function renderView(){
  var el=document.getElementById('invView');
  if(!el) return;
  // Quitter la fiche actif libere le graphe 3D (son animation tournait sinon sur
  // un canevas detache)
  if(!state.detail||state.detail.type!=='asset') _destroyCausalGraph();

  if(state.detail){
    renderDetailView(el);
    a11yEnhance(el);
    return;
  }

  switch(state.tab){
    case 'situation': renderSituationTab(el); break;
    case 'marches':   renderMarchesTab(el);   break;
    case 'portfolio': renderPortfolioTab(el); break;
    default:          el.innerHTML='<div class="inv-placeholder">'+t('inv.view_unknown','Vue inconnue')+'</div>';
  }
  a11yEnhance(el);
}

// ═══════════════════════════════════════════════════════════════
// S3 — Onglet Situation
// ═══════════════════════════════════════════════════════════════

function renderInsight(){
  var ins=INV_INSIGHT;
  if(!ins||!ins.text){
    return '<div class="inv-insight" style="text-align:center;padding:20px;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">\u2026 '+t('inv.insight_loading','Chargement de l\u2019analyse IA')+' \u2026</div>';
  }
  var s='<div class="inv-insight">';
  // icon
  s+='<div class="inv-insight-icon"><svg width="18" height="18" viewBox="0 0 24 24" fill="none"><path d="M12 2L15.09 8.26L22 9.27L17 14.14L18.18 21.02L12 17.77L5.82 21.02L7 14.14L2 9.27L8.91 8.26L12 2Z" fill="var(--inv-aia)" opacity="0.9"/></svg></div>';
  // body
  s+='<div class="inv-insight-body">';
  s+='<div class="inv-insight-meta">';
  s+='<span class="inv-insight-model">'+escH(ins.model)+'</span>';
  s+=tagHTML(ins.generated,'var(--inv-aia)')+' '+tagHTML(t('inv.insight_conf','Conf.')+' '+ins.confidence+'%','var(--inv-aia)')+' '+tagHTML(ins.sources+' '+t('inv.insight_sources','sources'),'var(--inv-dim)');
  s+='</div>';
  s+='<p class="inv-insight-text">'+escH(ins.text)+'</p>';
  s+='<div class="inv-insight-tags">';
  ins.tags.forEach(function(t){s+=tagHTML(t,'var(--inv-aia)');});
  s+='</div></div>';
  // actions
  s+='<div class="inv-insight-actions">';
  s+='<button class="inv-btn-aia" data-action="reports">'+t('inv.insight_report_btn','Rapport complet \u2192')+'</button>';
  s+='<button type="button" class="inv-btn-ghost" data-action="copy-insight" style="font-size:9px;padding:4px 8px">'+t('inv.insight_copy_btn','Copier')+'</button>';
  s+='</div>';
  s+='</div>';
  return s;
}

function renderAlertsList(alerts){
  if(!alerts.length) return '<div style="padding:16px;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">\u2014 aucune alerte ne correspond aux filtres \u2014</div>';
  var s='<div style="display:flex;flex-direction:column;gap:6px">';
  alerts.forEach(function(a){
    var sev=a.severity;
    var borderCol=sev==='critical'?'var(--inv-risk-crit)':sev==='high'?'var(--inv-risk-high)':sev==='moderate'?'var(--inv-risk-mod)':'var(--inv-risk-low)';
    s+='<div style="display:flex;flex-direction:column;gap:4px;padding:8px 10px;background:rgba(0,0,0,.18);border:1px solid var(--inv-border);border-left:2px solid '+borderCol+';border-radius:4px;cursor:pointer" data-action="country" data-id="'+escH(a.country)+'">';
    s+='<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">';
    s+=sevHTML(a.severity)+' '+countryBadgeHTML(a.country);
    s+='<span style="font-size:10px;color:var(--inv-dim);font-family:var(--inv-mono)">'+fmtTS(a.ts)+'</span>';
    var sec=INV_SECTORS.find(function(x){return x.id===a.sector;});
    if(sec) s+=tagHTML(sec.short,sec.color);
    s+='</div>';
    s+='<div style="font-size:11px;color:var(--inv-text);line-height:1.4">'+escH(a.title)+'</div>';
    s+='<div style="font-size:9.5px;color:var(--inv-dim);line-height:1.3">'+escH(t('inv.alert_impact','Impact'))+(getInvLang()==='fr'?' : ':': ')+escH(a.impact)+'</div>';
    s+='<div style="display:flex;justify-content:space-between;font-size:8.5px;font-family:var(--inv-mono);color:var(--inv-dim)">';
    s+='<span>'+escH(a.source)+'</span><span>'+t('inv.alerts_conf','Conf.')+' '+Math.round(a.conf*100)+'%</span>';
    s+='</div>';
    s+='</div>';
  });
  s+='</div>';
  return s;
}

function isWeakSignal(s){
  // Presse : niveaux du module des signaux faibles ; structurel : niveau de son seuil (addendum 128)
  return s.structural?(s.level==='high'||s.level==='critical'):(s.level==='watch'||s.level==='active'||s.level==='extreme');
}

function renderWeakSignals(signals){
  if(!signals.length) return '<div style="padding:16px;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">— aucun signal pour les secteurs filtrés —</div>';
  var LVL={watch:t('inv.signal_watch','à surveiller'),active:t('inv.signal_active','actif'),extreme:t('inv.signal_extreme','extrême')};
  var STATUS={building:t('inv.signal_building','en constitution'),stale:t('inv.signal_stale','périmée'),no_dispersion:t('inv.signal_no_dispersion','sans dispersion'),low_level:t('inv.signal_low_level','effectif faible'),no_value:t('inv.signal_no_value','sans valeur')};
  var s='<div style="display:flex;flex-direction:column;gap:4px">';
  signals.forEach(function(sig){
    var sec=INV_SECTORS.find(function(x){return x.id===sig.sector;});
    var lv=sig.level;
    var col=(lv==='extreme'||lv==='critical')?'var(--inv-risk-crit)':(lv==='active'||lv==='high')?'var(--inv-risk-high)':(lv==='watch'||lv==='moderate')?'var(--inv-risk-mod)':'var(--inv-risk-low)';
    s+='<div style="display:flex;align-items:center;gap:8px;padding:6px 8px;border-radius:3px;border-left:2px solid '+col+'">';
    if(sec) s+=tagHTML(sec.short,sec.color);
    s+='<span style="flex:1;font-size:11px;color:var(--inv-text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap"'+(sig.limits?' title="'+escH(sig.limits)+'"':'')+'>'+escH(sig.title)+'</span>';
    var mono='font-family:var(--inv-mono);font-size:10px;font-variant-numeric:tabular-nums';
    if(sig.error){
      // un état non publié, un secteur non mesuré, une source illisible : dit, jamais une valeur
      s+='<span style="'+mono+';color:var(--inv-dim)" title="'+escH(sig.error)+'">'+escH(t('inv.signal_failed','illisible'))+'</span>';
    }else if(sig.structural){
      s+='<span style="'+mono+';color:var(--inv-dim)">'+escH(sig.source||'')+'</span>';
    }else{
      var share=typeof sig.share==='number'&&isFinite(sig.share)?sig.share.toFixed(2)+' %':'—';
      s+='<span style="'+mono+';color:var(--inv-dim)">'+share+'</span>';
      if(sig.status==='ok'){
        var z=typeof sig.z==='number'&&isFinite(sig.z)?(sig.z>0?'+':'')+sig.z.toFixed(1):'—';
        s+='<span style="'+mono+';color:'+col+';min-width:28px;text-align:right" title="'+escH(t('inv.signal_z','écart robuste à la médiane de 28 jours'))+'">'+z+'</span>';
        if(LVL[lv]) s+='<span style="'+mono+';color:'+col+'">'+escH(LVL[lv])+'</span>';
      }else{
        var st=STATUS[sig.status]||sig.status||'—';
        if(sig.status==='building'&&sig.n!=null&&sig.needed!=null) st+=' '+sig.n+'/'+sig.needed;
        s+='<span style="'+mono+';color:var(--inv-dim)">'+escH(st)+'</span>';
      }
    }
    s+='</div>';
  });
  s+='</div>';
  return s;
}

function renderFacteurZ(){
  // Secteurs sans mesure (z null) en fin de liste
  var sorted=INV_FACTEUR_Z.slice().sort(function(a,b){
    var za=typeof a.z==='number'?Math.abs(a.z):-1,zb=typeof b.z==='number'?Math.abs(b.z):-1;
    return zb-za;
  });
  var flagged=sorted.filter(function(z){return z.diverge;}).length;
  var s='<div style="display:flex;flex-direction:column;gap:9px">';
  // legend
  s+='<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">';
  s+='<div style="display:flex;gap:12px;font-size:8.5px;font-family:var(--inv-mono);color:var(--inv-dim);letter-spacing:.06em;align-items:center">';
  s+='<span style="display:inline-flex;align-items:center;gap:4px"><span style="width:8px;height:8px;border-radius:2px;background:var(--inv-risk-mod)"></span>RSS / presse</span>';
  s+='<span style="display:inline-flex;align-items:center;gap:4px"><span style="width:8px;height:8px;border-radius:2px;background:var(--inv-aia)"></span>Social</span>';
  s+='</div>';
  s+='<span style="font-size:8.5px;font-family:var(--inv-mono);color:'+(flagged?'var(--inv-warn)':'var(--inv-dim)')+';letter-spacing:.06em">'+flagged+' divergence'+(flagged>1?'s':'')+' \u2265 1,2</span>';
  s+='</div>';

  sorted.forEach(function(z){
    var sec=INV_SECTORS.find(function(x){return x.id===z.id;});
    var lo=Math.min(z.rss,z.social),hi=Math.max(z.rss,z.social);
    var zColor=z.diverge?'var(--inv-warn)':'var(--inv-dim)';
    var bg=z.diverge?cssAlpha('var(--inv-warn)',0.05):'rgba(0,0,0,.18)';
    var borderC=z.diverge?cssAlpha('var(--inv-warn)',0.22):'var(--inv-border)';
    s+='<div style="display:flex;flex-direction:column;gap:6px;text-align:left;cursor:pointer;background:'+bg+';border:1px solid '+borderC+';border-radius:6px;padding:9px 11px" data-action="sector" data-id="'+escH(z.id)+'" title="'+escH(fzInterp(z))+'">';
    // header row
    s+='<div style="display:flex;align-items:center;gap:8px">';
    if(sec) s+=tagHTML(sec.short,sec.color);
    s+='<span style="font-size:10.5px;color:var(--inv-text);flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+(sec?escH(sec.label):'')+'</span>';
    if(z.diverge) s+='<span style="font-size:7.5px;font-family:var(--inv-mono);color:var(--inv-warn);letter-spacing:.1em;padding:1px 5px;border:1px solid '+cssAlpha('var(--inv-warn)',0.4)+';border-radius:999px">'+t('inv.fz_divergence','DIVERGENCE')+'</span>';
    var zKnown=typeof z.z==='number';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;font-weight:600;color:'+zColor+';font-variant-numeric:tabular-nums;min-width:42px;text-align:right">'+(zKnown?(z.z>=0?'+':'')+z.z:'\u2014')+'</span>';
    s+='</div>';
    // sentiment axis (absent sans mesure : evitait « +nullσ » et un CSS invalide)
    if(zKnown&&typeof z.rss==='number'&&typeof z.social==='number'){
    s+='<div style="position:relative;height:14px">';
    s+='<div style="position:absolute;top:5px;left:0;right:0;height:4px;background:rgba(255,255,255,.06);border-radius:2px"></div>';
    s+='<div style="position:absolute;top:5px;height:4px;border-radius:2px;left:'+lo+'%;width:'+(hi-lo)+'%;background:'+(z.diverge?cssAlpha('var(--inv-warn)',0.45):cssAlpha('var(--inv-aia)',0.3))+'"></div>';
    s+='<div style="position:absolute;top:1px;left:calc('+z.rss+'% - 6px);width:12px;height:12px;border-radius:999px;background:var(--inv-risk-mod);border:2px solid var(--inv-bg2);box-shadow:0 0 6px '+cssAlpha('var(--inv-risk-mod)',0.5)+'"></div>';
    s+='<div style="position:absolute;top:1px;left:calc('+z.social+'% - 6px);width:12px;height:12px;border-radius:999px;background:var(--inv-aia);border:2px solid var(--inv-bg2);box-shadow:0 0 6px '+cssAlpha('var(--inv-aia)',0.5)+'"></div>';
    s+='</div>';
    }
    // footer
    s+='<div style="display:flex;align-items:center;justify-content:space-between;gap:8px">';
    s+='<span style="font-size:9.5px;color:var(--inv-dim);line-height:1.35;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(fzInterp(z))+'</span>';
    s+='<span style="font-family:var(--inv-mono);font-size:8.5px;color:var(--inv-dim);white-space:nowrap;flex-shrink:0">'+(z.rssVol||0)+' '+escH(t('inv.fz_articles_short','art.'))+' \u00b7 '+fmt(z.socVol||0,0)+' '+escH(t('inv.fz_mentions_short','ment.'))+'</span>';
    s+='</div>';
    s+='</div>';
  });
  s+='</div>';
  return s;
}

// ── Sector Sentiment (barres horizontales par secteur) ──
function renderSectorSentiment(){
  if(!INV_SECTOR_SENTIMENT||!INV_SECTOR_SENTIMENT.length){
    return '<div style="padding:16px;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">Chargement sentiment sectoriel\u2026</div>';
  }
  var s='<div style="display:flex;flex-direction:column;gap:8px;padding:4px 0">';
  INV_SECTOR_SENTIMENT.forEach(function(sec){
    // sentiment is -1..+1, map to 0..100 for bar
    var pct=Math.max(0,Math.min(100,Math.round((sec.sentiment+1)*50)));
    var barColor=sec.sentiment>0.05?'var(--inv-up)':sec.sentiment<-0.05?'var(--inv-risk-high)':'var(--inv-dim)';
    var trendIcon=sec.trend_label==='up'?'\u25b2':sec.trend_label==='down'?'\u25bc':'\u25cf';
    var trendColor=sec.trend_label==='up'?'var(--inv-up)':sec.trend_label==='down'?'var(--inv-risk-high)':'var(--inv-dim)';

    s+='<div style="display:flex;align-items:center;gap:8px">';
    // Label
    s+='<span style="width:90px;flex-shrink:0;font-size:10px;color:var(--inv-text);font-family:var(--inv-mono);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(sec.label)+'</span>';
    // Bar
    s+='<div style="flex:1;height:14px;background:rgba(255,255,255,.06);border-radius:3px;overflow:hidden;position:relative">';
    s+='<div style="width:'+pct+'%;height:100%;background:'+barColor+';border-radius:3px;transition:width .4s"></div>';
    s+='</div>';
    // Score + trend
    s+='<span style="width:48px;text-align:right;font-family:var(--inv-mono);font-size:10px;color:var(--inv-text)">'+(sec.sentiment>=0?'+':'')+sec.sentiment.toFixed(2)+'</span>';
    s+='<span style="width:16px;text-align:center;font-size:9px;color:'+trendColor+'">'+trendIcon+'</span>';
    // Volume
    s+='<span style="width:40px;text-align:right;font-family:var(--inv-mono);font-size:9px;color:var(--inv-dim)">'+sec.count+'</span>';
    s+='</div>';

    // Top keywords (if any)
    if(sec.top_keywords&&sec.top_keywords.length>0){
      s+='<div style="margin-left:98px;margin-top:-2px;margin-bottom:2px">';
      sec.top_keywords.slice(0,4).forEach(function(kw){
        s+='<span style="display:inline-block;padding:1px 5px;margin:0 3px 2px 0;font-size:8px;font-family:var(--inv-mono);background:rgba(255,255,255,.06);border-radius:3px;color:var(--inv-dim)">'+escH(kw.keyword)+' ('+kw.count+')</span>';
      });
      s+='</div>';
    }
  });
  s+='</div>';
  return s;
}

// ── Emerging Signals (cards compactes par pattern) ──
function renderEmergingSignals(){
  if(!INV_EMERGING_SIGNALS||!INV_EMERGING_SIGNALS.length){
    return '<div style="padding:16px;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">'+escH(t('inv.emerging_none','Aucun signal \u00e9mergent (7 j)'))+'</div>';
  }
  var icons={supply_disruption:'\u26a0\ufe0f',regulation:'\u2696\ufe0f',price_signal:'\ud83d\udcc8',deal:'\ud83e\udd1d',conflict:'\u2694\ufe0f',transition:'\ud83c\udf3f'};
  var patternColors={supply_disruption:'var(--inv-danger)',regulation:'var(--inv-warn)',price_signal:'var(--inv-risk-mod)',deal:'var(--inv-risk-mod)',conflict:'var(--inv-danger)',transition:'var(--inv-accent)'};

  // Group by pattern
  var grouped={};
  INV_EMERGING_SIGNALS.forEach(function(sig){
    if(!grouped[sig.pattern]) grouped[sig.pattern]={label:t('inv.pattern_'+sig.pattern,sig.pattern_label||sig.pattern),items:[]};
    grouped[sig.pattern].items.push(sig);
  });

  var s='<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">';
  Object.keys(grouped).forEach(function(pid){
    var grp=grouped[pid];
    var icon=icons[pid]||'\ud83d\udccc';
    var color=patternColors[pid]||'var(--inv-accent)';
    s+='<div style="border-left:2px solid '+color+';padding-left:8px">';
    s+='<div style="font-size:10px;font-weight:600;color:'+color+';margin-bottom:4px">'+icon+' '+escH(grp.label)+' <span style="color:var(--inv-dim);font-weight:400">('+grp.items.length+')</span></div>';
    grp.items.slice(0,3).forEach(function(item){
      var sentColor=item.sentiment>0.1?'var(--inv-up)':item.sentiment<-0.1?'var(--inv-risk-high)':'var(--inv-dim)';
      var sectorBadge=item.sector?'<span style="display:inline-block;padding:0 4px;font-size:7.5px;background:rgba(255,255,255,.08);border-radius:2px;color:var(--inv-dim);margin-left:4px;vertical-align:middle">'+item.sector.toUpperCase()+'</span>':'';
      s+='<div style="font-size:10px;color:var(--inv-text);line-height:1.4;margin-bottom:2px">';
      s+='<span style="color:var(--inv-dim);font-family:var(--inv-mono);font-size:8.5px">'+escH(item.source)+'</span> ';
      s+=escH(item.title.length>80?item.title.substring(0,77)+'\u2026':item.title);
      s+=sectorBadge;
      s+=' <span style="color:'+sentColor+';font-family:var(--inv-mono);font-size:8.5px">'+(item.sentiment>=0?'+':'')+item.sentiment.toFixed(2)+'</span>';
      s+='</div>';
    });
    if(grp.items.length>3){
      s+='<div style="font-size:8.5px;color:var(--inv-dim);font-family:var(--inv-mono)">+'+(grp.items.length-3)+' autres</div>';
    }
    s+='</div>';
  });
  s+='</div>';
  return s;
}

function renderSituationTab(el){
  var f=state.filters;
  var rows=INV_COUNTRIES.filter(function(c){return f.countries.indexOf(c.code)!==-1&&c.risk>=f.riskMin&&c.risk<=f.riskMax;});
  var cols=INV_SECTORS.filter(function(s){return f.sectors.indexOf(s.id)!==-1&&s.heatmap!==false;});
  var alerts=INV_ALERTS.filter(function(a){return (!a.country||f.countries.indexOf(a.country)!==-1)&&(a.sector==='\u2014'||!a.sector||f.sectors.indexOf(a.sector)!==-1);}).slice(0,8);
  var signals=INV_WEAK_SIGNALS.filter(function(s){return f.sectors.indexOf(s.sector)!==-1;});

  // Build panels map
  var hmLegend='<div style="display:flex;gap:4px;font-size:8px;font-family:var(--inv-mono);color:var(--inv-dim);letter-spacing:.08em;align-items:center">';
  [[t('inv.heatmap_low','faible'),'var(--inv-risk-low)'],[t('inv.heatmap_mod','mod\u00e9r\u00e9e'),'var(--inv-risk-mod)'],[t('inv.heatmap_high','forte'),'var(--inv-risk-high)'],[t('inv.heatmap_crit','dominante'),'var(--inv-risk-crit)']].forEach(function(x){
    hmLegend+='<span style="display:inline-flex;align-items:center;gap:3px"><span style="width:9px;height:9px;background:'+x[1]+'"></span>'+x[0]+'</span>';
  });
  if(INV_OMEGA&&INV_OMEGA.factor>1.0){
    var omCol=INV_OMEGA.risk_level==='CRITICAL'?'var(--inv-risk-crit)':'var(--inv-risk-high)';
    hmLegend+='<span style="font-size:8px;font-family:var(--inv-mono);color:'+omCol+';margin-left:8px">OMEGA '+INV_OMEGA.risk_level+' \u00d7'+INV_OMEGA.factor.toFixed(2)+'</span>';
  }
  hmLegend+='</div>';
  var hmBody=(rows.length&&cols.length)?heatmapHTML({rows:rows,cols:cols,filterCountries:f.countries,filterSectors:f.sectors}):'<div style="padding:24px;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">\u2014 '+escH(t('inv.heatmap_none_selected','aucun pays / secteur s\u00e9lectionn\u00e9 dans les filtres'))+' \u2014</div>';
  if(INV_HEATMAP&&!INV_HEATMAP._enriched) hmBody+='<div style="text-align:right;font-size:8px;color:#f5a623;margin-top:4px;font-family:var(--inv-mono)">\u26a0 '+escH(t('inv.heatmap_structural','Valeurs structurelles de r\u00e9f\u00e9rence \u2014 non pond\u00e9r\u00e9es par le risque live'))+'</div>';

  var pMap={};
  pMap.heatmap=panelHTML({pid:'heatmap',title:t('inv.heatmap_title','Heatmap exposition \u00b7 pays \u00d7 secteurs'),accent:'var(--inv-accent)',badge:t('inv.heatmap_badge','PAYS \u00d7 SECTEURS'),action:hmLegend},hmBody);
  pMap.signals=panelHTML({pid:'signals',title:t('inv.signals_title','Signaux faibles \u00b7 par secteur'),accent:'var(--inv-warn)'},renderWeakSignals(signals));
  pMap.alerts=panelHTML({pid:'alerts',title:t('inv.alerts_title','Alertes actives')+' \u00b7 '+t('inv.alerts_top','top')+' '+alerts.length,accent:'var(--inv-risk-crit)'},renderAlertsList(alerts));
  pMap.sentiment=panelHTML({pid:'sentiment',title:t('inv.sector_sentiment_title','Sentiment sectoriel \u00b7 RSS 7j'),accent:'var(--inv-up)',badge:INV_SECTOR_SENTIMENT.length?INV_SECTOR_SENTIMENT.reduce(function(s,x){return s+x.count;},0)+' art.':''},renderSectorSentiment());
  pMap.facteur_z=panelHTML({pid:'facteur_z',title:t('inv.facteur_z_title','Facteur Z \u00b7 dissonance RSS / social'),accent:'var(--inv-aia)',badge:t('inv.facteur_z_badge','LIVE')},renderFacteurZ());
  pMap.emerging=panelHTML({pid:'emerging',title:t('inv.emerging_title','Signaux \u00e9mergents \u00b7 7j'),accent:'var(--inv-risk-mod)',badge:escH(INV_EMERGING_SIGNALS.length+' '+t('inv.detected','d\u00e9tect\u00e9s'))},renderEmergingSignals());

  var html='<div style="display:flex;flex-direction:column;gap:12px">';
  html+=renderInsight();
  html+='<div class="inv-board" data-tab="situation" style="display:flex;flex-direction:column;gap:12px">';
  var order=panelOrderFor('situation',['heatmap','signals','alerts','sentiment','facteur_z','emerging']);
  order.forEach(function(pid){if(pMap[pid]) html+=pMap[pid];});
  html+='</div>';
  html+='</div>';
  el.innerHTML=html;
}
// ═══════════════════════════════════════════════════════════════
// S4 — Onglet Marchés
// ═══════════════════════════════════════════════════════════════

// ── TickerSearch (autocomplete dropdown) ──
function renderTickerSearch(containerId){
  // The search is interactive — we inject the HTML and bind events post-render
  var label=t('inv.search_placeholder','Rechercher un ticker…');
  return '<div id="'+containerId+'" class="inv-search" style="position:relative">'
    +'<div style="display:flex;align-items:center;gap:9px;background:rgba(0,0,0,.3);border:1px solid var(--inv-border);border-radius:999px;padding:7px 14px;transition:border-color .2s">'
    +'<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true" style="flex-shrink:0;opacity:.6"><circle cx="11" cy="11" r="7" stroke="var(--inv-dim)" stroke-width="2"/><line x1="16.5" y1="16.5" x2="21" y2="21" stroke="var(--inv-dim)" stroke-width="2" stroke-linecap="round"/></svg>'
    +'<input type="text" id="'+containerId+'Input" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="'+containerId+'Results" aria-label="'+escH(label)+'" placeholder="'+escH(label)+'" style="flex:1;min-width:0;background:transparent;border:0;outline:none;color:var(--inv-text);font-family:var(--inv-mono);font-size:12px" autocomplete="off"/>'
    +'<button type="button" class="inv-search-clear" aria-label="'+escH(t('inv.search_clear','Effacer la recherche'))+'" style="background:transparent;border:0;color:var(--inv-dim);font-size:14px;padding:0;line-height:1;display:none">×</button>'
    +'</div>'
    +'<div id="'+containerId+'Results" class="inv-search-results" role="listbox" style="position:absolute;top:calc(100% + 6px);left:0;right:0;z-index:40;background:var(--inv-bg2);border:1px solid var(--inv-border);border-radius:10px;box-shadow:0 16px 40px rgba(0,0,0,.5);overflow:hidden;display:none"></div>'
    +'</div>';
}

// Fermeture des listes de resultats au clic exterieur : UN seul ecouteur pour la page
// (il etait ajoute a chaque rendu et retenait les anciens arbres DOM)
var _searchOutsideBound=false;
function _bindSearchOutsideClick(){
  if(_searchOutsideBound) return;
  _searchOutsideBound=true;
  document.addEventListener('mousedown',function(e){
    document.querySelectorAll('.inv-search').forEach(function(w){
      if(!w.contains(e.target)){
        var r=w.querySelector('.inv-search-results');
        if(r) r.style.display='none';
        var i=w.querySelector('input');
        if(i) i.setAttribute('aria-expanded','false');
      }
    });
  });
}

function bindTickerSearch(containerId,onAdd,checkAdded){
  containerId=containerId||'invTickerSearchWrap';
  onAdd=onAdd||addWatch;
  checkAdded=checkAdded||function(tk){return state.watchlist.some(function(x){return canonTicker(x)===canonTicker(tk);});};
  var wrap=document.getElementById(containerId);
  if(!wrap) return;
  var input=wrap.querySelector('input[type="text"]');
  var results=wrap.querySelector('.inv-search-results');
  var clearBtn=wrap.querySelector('.inv-search-clear');
  if(!input||!results) return;
  _bindSearchOutsideClick();

  var _searchTimer=null;
  var _active=-1;

  function show(html){
    results.innerHTML=html;
    results.style.display='block';
    input.setAttribute('aria-expanded','true');
    _active=-1;
  }
  function hide(){
    results.style.display='none';
    input.setAttribute('aria-expanded','false');
    _active=-1;
  }
  function message(text){
    show('<div style="padding:12px;text-align:center;color:var(--inv-dim);font-size:11px">'+escH(text)+'</div>');
  }

  function renderResultItems(matches, fromCatalogue){
    var html='';
    matches.forEach(function(a){
      var sec=INV_SECTORS.find(function(s){return s.id===a.sector;});
      var added=checkAdded(a.ticker);
      var col=tickerColor(a.cls);
      var priceStr=typeof a.price==='number'?(a.price>=1000?fmt(a.price,0):a.price.toFixed(2)):'—';
      html+='<div class="inv-search-item" role="option" aria-selected="false" style="display:grid;grid-template-columns:78px 1fr 96px 34px;gap:8px;align-items:center;padding:8px 12px;border-bottom:1px solid rgba(255,255,255,.04);cursor:pointer" data-ticker="'+escH(a.ticker)+'" data-name="'+escH(a.name||'')+'" data-catalogue="'+(fromCatalogue?'1':'')+'">';
      html+='<span style="font-family:var(--inv-mono);font-size:11px;font-weight:600;color:'+col+';overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(a.ticker)+'</span>';
      html+='<span style="display:flex;align-items:center;gap:6px;min-width:0"><span style="font-size:11px;color:var(--inv-text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(a.name)+'</span>';
      if(sec) html+='<span style="width:6px;height:6px;border-radius:2px;background:'+sec.color+';flex-shrink:0"></span>';
      if(fromCatalogue) html+='<span style="font-size:8px;color:var(--inv-dim);background:rgba(255,255,255,.06);padding:1px 4px;border-radius:3px;flex-shrink:0">SEC</span>';
      html+='</span>';
      html+='<span style="font-family:var(--inv-mono);font-size:11px;text-align:right;color:var(--inv-text);font-variant-numeric:tabular-nums">'+priceStr+'</span>';
      html+='<span style="display:flex;justify-content:center"><span style="width:26px;height:26px;border-radius:999px;border:1px solid '+(added?'var(--inv-border)':cssAlpha('var(--inv-accent)',0.5))+';background:'+(added?'transparent':cssAlpha('var(--inv-accent)',0.12))+';color:'+(added?'var(--inv-dim)':'var(--inv-accent)')+';font-size:14px;display:flex;align-items:center;justify-content:center">'+(added?'✓':'+')+'</span></span>';
      html+='</div>';
    });
    return html;
  }

  function choose(item){
    var tk=item.getAttribute('data-ticker');
    var nm=item.getAttribute('data-name')||'';
    var isCat=item.getAttribute('data-catalogue')==='1';
    if(!tk) return;
    // Stub immediat (invResolveAsset le retrouve), hydrate ensuite par la file /asset
    if(!INV_SEARCH_UNIVERSE.some(function(x){return x.ticker===tk;})){
      INV_SEARCH_UNIVERSE.push({ticker:tk,name:nm||tk,cls:'stock',price:null,ccy:'',sector:'other',geoScore:null});
    }
    // Ticker d'un catalogue (SEC ou Yahoo) : inscription au registre (bootstrap de l'historique) ; un ticker vu par la
    // recherche Yahoo est vérifié sur la réponse gardée en Redis, sans nouvel appel
    if(isCat){
      fetchJSON('/economic/api/tickers/register',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ticker:tk,name:nm})},15000,true).catch(function(){});
    }
    onAdd(tk);
    var a=invResolveAsset(tk);
    if(!a||a.price==null) _hydrateAsset(tk);
    hide();
    input.value='';
    if(clearBtn) clearBtn.style.display='none';
  }

  // Un seul ecouteur par liste (delegation) ; stopPropagation : le gestionnaire
  // global ajoutait aussi le ticker a la watchlist depuis la recherche du portefeuille
  results.addEventListener('click',function(e){
    var item=e.target.closest('.inv-search-item');
    if(!item) return;
    e.stopPropagation();
    choose(item);
  });

  function highlight(idx){
    var items=results.querySelectorAll('.inv-search-item');
    if(!items.length) return;
    _active=(idx+items.length)%items.length;
    items.forEach(function(it,i){
      it.setAttribute('aria-selected',i===_active?'true':'false');
      it.style.background=i===_active?cssAlpha('var(--inv-accent)',0.08):'';
    });
    items[_active].scrollIntoView({block:'nearest'});
  }

  function doSearch(){
    var q=input.value.trim().toLowerCase();
    if(clearBtn) clearBtn.style.display=q?'block':'none';
    if(q.length<2){hide();return;}
    // 1. Recherche locale (instantanee)
    var localMatches=INV_SEARCH_UNIVERSE.filter(function(a){
      return a.ticker.toLowerCase().indexOf(q)!==-1||(a.name||'').toLowerCase().indexOf(q)!==-1;
    }).slice(0,7);
    if(localMatches.length>0) show(renderResultItems(localMatches,false));
    else message(t('inv.search_searching','Recherche…'));
    // 2. Recherche catalogue SEC (debounced, si < 5 resultats locaux)
    if(localMatches.length<5){
      clearTimeout(_searchTimer);
      _searchTimer=setTimeout(function(){
        if(input.value.trim().toLowerCase()!==q) return; // query changed
        fetchJSON('/economic/api/tickers/search?q='+encodeURIComponent(q)+'&limit=10',{},8000)
        .then(function(data){
          if(input.value.trim().toLowerCase()!==q) return; // stale
          var apiResults=(data.results||[]).filter(function(r){
            var tk=r.ticker||r.symbol||'';
            return tk&&!localMatches.some(function(lm){return lm.ticker===tk;});
          }).slice(0,7-localMatches.length).map(function(r){
            return {ticker:r.ticker||r.symbol,name:r.name||r.title||'',cls:'stock',price:null,sector:'other'};
          });
          if(apiResults.length>0){
            var html=renderResultItems(localMatches,false);
            if(localMatches.length>0){
              html+='<div style="padding:4px 12px;font-size:8px;letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;background:rgba(0,0,0,.2)">'+escH(t('inv.search_catalogue','Catalogues SEC et Yahoo'))+'</div>';
            }
            show(html+renderResultItems(apiResults,true));
          } else if(!localMatches.length){
            message(t('inv.search_no_result','Aucun résultat'));
          }
        })
        .catch(function(){
          // « Recherche... » restait affiche indefiniment en cas d'erreur
          if(input.value.trim().toLowerCase()===q&&!localMatches.length) message(t('inv.search_unavailable','Recherche indisponible pour le moment'));
        });
      },300); // 300ms debounce
    }
  }

  input.addEventListener('input',doSearch);
  input.addEventListener('focus',doSearch);
  input.addEventListener('keydown',function(e){
    if(e.key==='ArrowDown'){e.preventDefault();if(results.style.display!=='block') doSearch();highlight(_active+1);}
    else if(e.key==='ArrowUp'){e.preventDefault();highlight(_active-1);}
    else if(e.key==='Enter'){
      var items=results.querySelectorAll('.inv-search-item');
      if(items.length){e.preventDefault();choose(items[_active>=0?_active:0]);}
    }
    else if(e.key==='Escape'){hide();}
  });
  if(clearBtn) clearBtn.addEventListener('click',function(){input.value='';hide();clearBtn.style.display='none';input.focus();});
}

// ── Watchlist table ──
function renderWatchlist(){
  // Explicit user choices: never hidden by sector filters, unknown tickers get hydrated
  var rows=state.watchlist.map(function(tk){
    var a=invResolveAsset(tk);
    if(!_apiLoaded) return a;
    if(!a||(a.price==null&&!a._failed)) _hydrateAsset(tk);
    return a||invResolveAsset(tk);
  }).filter(Boolean);

  if(!rows.length) return '<div style="padding:22px;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">\u2014 watchlist vide \u00b7 ajoute un ticker via la recherche \u2014</div>';

  var cols='70px 1fr 92px 64px 64px 56px 70px 24px';
  var s='<div style="display:grid;grid-template-columns:'+cols+';gap:8px;padding:6px 10px;background:rgba(0,0,0,.2)">';
  s+='<span style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase">'+t('inv.watchlist_col_ticker','TICKER')+'</span>';
  s+='<span style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase">'+t('inv.watchlist_col_name','NOM')+'</span>';
  s+='<span style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;text-align:right">'+t('inv.watchlist_col_price','PRIX')+'</span>';
  s+='<span style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;text-align:right">'+t('inv.watchlist_col_var','VAR. J')+'</span>';
  s+='<span style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;text-align:right">'+t('inv.watchlist_col_7d','7 J')+'</span>';
  s+='<span style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;text-align:right">'+t('inv.watchlist_col_geo','G\u00c9O')+'</span>';
  s+='<span style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;text-align:center">'+t('inv.watchlist_col_spark','30 J')+'</span>';
  s+='<span></span></div>';

  rows.forEach(function(a){
    var col=tickerColor(a.cls);
    var priceStr=typeof a.price==='number'?(a.price>=1000?fmt(a.price,0):a.price.toFixed(2)):'\u2014';
    var isLoading=a.price==null&&(!a.spark||!a.spark.length)&&!a._failed;
    var geoCol=riskColor(a.geoScore);
    var sparkCol=a.chg7d>=0?'var(--inv-up)':'var(--inv-down)';
    s+='<div style="display:grid;grid-template-columns:'+cols+';gap:8px;align-items:center;padding:7px 10px;border-bottom:1px solid rgba(255,255,255,.04);cursor:pointer'+(isLoading?';opacity:.55':'')+'" data-action="asset" data-id="'+escH(a.ticker)+'">';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;font-weight:600;color:'+col+';overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(a.ticker)+'</span>';
    if(isLoading){
      s+='<span style="display:flex;align-items:center;gap:6px;font-size:11px;color:var(--inv-dim);font-family:var(--inv-mono)"><span style="width:10px;height:10px;border:1.5px solid var(--inv-border);border-top-color:var(--inv-accent);border-radius:50%;animation:inv-spin .8s linear infinite;flex-shrink:0"></span>'+t('inv.watchlist_loading','Chargement...')+'</span>';
      s+='<span></span><span></span><span></span><span></span><span></span>';
    } else {
      s+='<span style="font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--inv-text)">'+escH(a.name)+'</span>';
      s+='<span style="font-family:var(--inv-mono);font-size:11px;text-align:right;font-variant-numeric:tabular-nums;color:var(--inv-text)">'+priceStr+'</span>';
      s+='<span style="text-align:right">'+deltaHTML(a.chg)+'</span>';
      s+='<span style="text-align:right">'+deltaHTML(a.chg7d,1)+'</span>';
      s+='<span style="text-align:right;font-family:var(--inv-mono);font-size:11px;font-variant-numeric:tabular-nums;color:'+geoCol+'">'+(a.geoScore!=null?a.geoScore:'\u2014')+'</span>';
      s+='<span>'+sparkSVG(a.spark,{height:18,stroke:sparkCol,area:true})+'</span>';
    }
    s+='<span style="display:flex;justify-content:center"><button style="width:20px;height:20px;border-radius:999px;background:transparent;border:1px solid var(--inv-border);color:var(--inv-dim);font-size:12px;display:flex;align-items:center;justify-content:center" data-action="watch-remove" data-ticker="'+escH(a.ticker)+'" title="'+escH(t('inv.remove','Retirer'))+'" aria-label="'+escH(t('inv.remove','Retirer')+' '+a.ticker)+'">\u00d7</button></span>';
    s+='</div>';
  });
  // Defilement horizontal sur mobile (colonnes fixes), au lieu d'elargir la page
  return '<div class="inv-table-scroll"><div class="inv-table" style="min-width:560px">'+s+'</div></div>';
}

// ── Sector focus cards ──
function renderSectorCards(){
  var list=INV_SECTORS.filter(function(s){return state.filters.sectors.indexOf(s.id)!==-1;});
  var s='<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px">';
  // Valeurs de la heatmap non pondérées par le risque du jour : la carte le dit, comme le panneau de la heatmap
  var structural=!(INV_HEATMAP&&INV_HEATMAP._enriched);
  list.forEach(function(sec){
    // Moyenne sur les pays renseignes : un pays sans valeur ne compte pas pour 0. Un secteur hors heatmap n'a pas
    // d'indice de tension, ni un secteur sans pays renseigné : « — » (addendum 132 ; un indice 50 + 5 × variation des
    // actifs sur 7 jours était fabriqué sous le nom « tension moy. », et un secteur sans valeur affichait 0)
    var vals=sec.heatmap===false?[]:INV_COUNTRIES.map(function(c){return(INV_HEATMAP[c.code]||{})[sec.id];}).filter(function(v){return typeof v==='number';});
    var avg=vals.length?Math.round(vals.reduce(function(a,v){return a+v;},0)/vals.length):null;
    // écart de la part du secteur dans la presse, lu dans le module des signaux faibles ; aucun : pas d'écart (addendum 128)
    var press=INV_WEAK_SIGNALS.find(function(w){return w.sector===sec.id&&!w.structural&&w.status==='ok'&&typeof w.z==='number'&&isFinite(w.z);});
    var sig=press?press.z:null;
    var col=avg===null?'var(--inv-dim)':riskColor(avg);
    // mini trend — use heatmap values across countries as real data points
    var trend=vals;
    s+='<div style="background:rgba(0,0,0,.2);border:1px solid var(--inv-border);border-top:2px solid '+sec.color+';border-radius:6px;padding:10px 11px;cursor:pointer;display:flex;flex-direction:column;gap:7px" data-action="sector" data-id="'+escH(sec.id)+'">';
    s+='<div style="display:flex;align-items:center;justify-content:space-between;gap:6px">';
    s+='<span style="font-size:11px;color:var(--inv-text);font-weight:500">'+escH(sec.label)+'</span>';
    s+=tagHTML(sec.short,sec.color);
    s+='</div>';
    s+='<div style="display:flex;align-items:baseline;gap:6px">';
    s+='<span style="font-family:var(--inv-mono);font-size:22px;font-weight:600;color:'+col+';line-height:1;font-variant-numeric:tabular-nums">'+(avg===null?'\u2014':avg)+'</span>';
    s+='<span style="font-size:8px;font-family:var(--inv-mono);color:var(--inv-dim)"'+(avg!==null&&structural?' title="'+escH(t('inv.heatmap_structural','Valeurs structurelles de r\u00e9f\u00e9rence \u2014 non pond\u00e9r\u00e9es par le risque live'))+'"':'')+'>'+escH(avg===null?t('inv.sector_index_none','non mesur\u00e9'):t('inv.sector_index','tension moy.'))+(avg!==null&&structural?' \u26a0':'')+'</span>';
    s+='<span style="flex:1"></span>';
    s+=deltaHTML(sig,1,'');
    s+='</div>';
    s+=sparkSVG(trend,{height:22,stroke:sec.color,area:true});
    s+='</div>';
  });
  s+='</div>';
  return s;
}

// ── Macro Pulse ──
var _macroPulseSelected=INV_MACRO_PULSE.length>0?INV_MACRO_PULSE[0].id:'pmi';

function renderMacroPulse(){
  if(!INV_MACRO_PULSE||INV_MACRO_PULSE.length===0){
    return '<div style="text-align:center;padding:20px;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">\u2026 '+t('inv.macro_loading','Chargement des indicateurs')+' \u2026</div>';
  }
  var s='<div style="display:flex;flex-direction:column;gap:12px">';
  // gauge buttons — grid adaptatif selon le nombre d'indicateurs
  var _mpCols=INV_MACRO_PULSE.length<=6?6:INV_MACRO_PULSE.length<=9?Math.ceil(INV_MACRO_PULSE.length/2):6;
  s+='<div class="inv-gauge-grid" style="display:grid;grid-template-columns:repeat('+_mpCols+',minmax(0,1fr));gap:8px">';
  INV_MACRO_PULSE.forEach(function(m){
    var on=m.id===_macroPulseSelected;
    var bg=on?cssAlpha(m.color,0.08):'rgba(0,0,0,.18)';
    var border=on?cssAlpha(m.color,0.45):'var(--inv-border)';
    s+='<div style="display:flex;flex-direction:column;align-items:center;gap:6px;padding:11px 4px 9px;border-radius:8px;cursor:pointer;background:'+bg+';border:1px solid '+border+';transition:all .2s" data-action="macro-select" data-id="'+escH(m.id)+'">';
    s+=miniGaugeSVG(m.value==null?'\u2014':m.value,{fill:m.fill==null?0:m.fill,unit:m.unit,color:m.color,size:62});
    s+='<span style="font-size:8.5px;font-family:var(--inv-mono);letter-spacing:.04em;color:'+(on?'var(--inv-text)':'var(--inv-dim)')+';text-align:center;line-height:1.25">'+escH(m.label)+'</span>';
    s+='<span style="font-size:7.5px;font-family:var(--inv-mono);letter-spacing:.06em;text-transform:uppercase;color:'+m.color+';padding:1px 5px;border-radius:999px;background:'+cssAlpha(m.color,0.1)+';border:1px solid '+cssAlpha(m.color,0.3)+';white-space:nowrap">'+escH(m.status_key?t('inv.macro_'+m.status_key,m.status):m.status)+'</span>';
    if(m.source==='fallback') s+='<span style="font-size:6.5px;font-family:var(--inv-mono);color:var(--inv-risk-mod);opacity:.7;letter-spacing:.06em" title="'+t('inv.fallback_tooltip','Donn\u00e9e estim\u00e9e \u2014 source indisponible')+'">\u26a0 '+t('inv.fallback_label','ESTIM\u00c9')+'</span>';
    if(m.source==='unavailable') s+='<span style="font-size:6.5px;font-family:var(--inv-mono);color:var(--inv-dim);letter-spacing:.06em" title="'+t('inv.unavailable_tooltip','Source indisponible \u2014 aucune valeur publi\u00e9e')+'">'+t('inv.unavailable_label','NON DISPONIBLE')+'</span>';
    s+='</div>';
  });
  s+='</div>';
  // detail panel
  var active=INV_MACRO_PULSE.find(function(m){return m.id===_macroPulseSelected;})||INV_MACRO_PULSE[0];
  s+='<div class="inv-stack" style="display:grid;grid-template-columns:1fr 160px;gap:14px;align-items:center;padding:11px 14px;background:rgba(0,0,0,.2);border:1px solid var(--inv-border);border-left:2px solid '+active.color+';border-radius:6px">';
  s+='<div style="min-width:0">';
  s+='<div style="display:flex;align-items:baseline;gap:8px;margin-bottom:4px">';
  s+='<span style="font-size:12px;color:var(--inv-text);font-weight:500">'+escH(active.label)+'</span>';
  s+='<span style="font-family:var(--inv-mono);font-size:16px;font-weight:600;color:'+active.color+';font-variant-numeric:tabular-nums">'+(active.value==null?'\u2014':active.value)+'</span>';
  s+='<span style="font-size:9px;font-family:var(--inv-mono);color:var(--inv-dim)">'+escH(active.unit)+'</span>';
  s+='</div>';
  s+='<p style="margin:0;font-size:11px;color:var(--inv-dim);line-height:1.5">'+escH(active.note_key?t('inv.macro_'+active.note_key,active.note):active.note)+'</p>';
  if(active.source==='fallback') s+='<div style="margin-top:4px;font-size:8px;font-family:var(--inv-mono);color:var(--inv-risk-mod);opacity:.8">\u26a0 '+t('inv.fallback_detail','Source indisponible \u2014 valeur estim\u00e9e, non fiable pour la prise de d\u00e9cision')+'</div>';
  s+='</div>';
  s+='<div style="opacity:.95">'+sparkSVG(active.history,{height:40,stroke:active.color,area:true,strokeWidth:1.3})+'</div>';
  s+='</div>';
  s+='</div>';
  return s;
}

function renderMarchesTab(el){
  // Build panels map
  var pMap={};
  pMap.watchlist='<div style="display:flex;flex-direction:column;gap:12px">'+renderTickerSearch('invTickerSearchWrap')+panelHTML({pid:'watchlist',title:t('inv.watchlist_title','Watchlist'),accent:'var(--inv-accent)',badge:t('inv.watchlist_badge','PERSONNALIS\u00c9E'),pad:0},renderWatchlist())+'</div>';
  pMap.sectors=panelHTML({pid:'sectors',title:t('inv.sectors_title','Secteurs \u00b7 focus'),accent:'var(--inv-accent)',badge:escH(INV_SECTORS.length+' '+t('inv.sectors_badge_unit','SECTEURS'))},renderSectorCards());
  pMap.macro=panelHTML({pid:'macro',title:t('inv.macro_title','Macro pulse \u00b7 indicateurs prospectifs'),accent:'var(--inv-warn)',badge:INV_MACRO_PULSE.length+' '+t('inv.macro_badge','INDICATEURS')},renderMacroPulse());

  var html='<div style="display:flex;flex-direction:column;gap:12px">';
  html+='<div class="inv-board" data-tab="marches" style="display:flex;flex-direction:column;gap:12px">';
  var order=panelOrderFor('marches',['macro','watchlist','sectors']);
  order.forEach(function(pid){if(pMap[pid]) html+=pMap[pid];});
  html+='</div>';
  html+='</div>';
  el.innerHTML=html;

  // bind search after DOM is set
  bindTickerSearch('invTickerSearchWrap',addWatch);
}
// ═══════════════════════════════════════════════════════════════
// S5 — Portfolio helpers
// ═══════════════════════════════════════════════════════════════
var _simWeights={corruption:25,sanctions:25,conflicts:25,governance:25};
var _simPreset='balance';

// ── Valorisation en EUR ─────────────────────────────────────────
var INV_FX=null; // {base:'EUR', rates:{USD:0.92,...}} — /api/fx (Beat)

/** Devise d'une cotation et diviseur d'unite : 'USD/bu' → USD ; 'GBp'/'GBX'
 *  (pence), 'USX'/'USc' (cents : cereales CBOT), 'ZAc', 'ILA' → ÷100.
 *  null si ce n'est pas une devise (ex. '%' pour un rendement obligataire). */
function quoteCurrency(ccy){
  var raw=String(ccy||'').split('/')[0].trim();
  var sub={GBp:['GBP',100],GBX:['GBP',100],USX:['USD',100],USc:['USD',100],ZAc:['ZAR',100],ILA:['ILS',100]};
  if(sub[raw]) return {code:sub[raw][0],div:sub[raw][1]};
  var up=raw.toUpperCase();
  return /^[A-Z]{3}$/.test(up)?{code:up,div:1}:null;
}

/** Montant cote → EUR ; null si la devise ou son taux est inconnu. */
function toEUR(amount,ccy){
  if(typeof amount!=='number'||!isFinite(amount)) return null;
  var q=quoteCurrency(ccy);
  if(!q) return null;
  if(q.code==='EUR') return amount/q.div;
  var rate=INV_FX&&INV_FX.rates?INV_FX.rates[q.code]:null;
  return typeof rate==='number'?amount/q.div*rate:null;
}

function fmtEUR(v){return typeof v==='number'&&isFinite(v)?fmt(v,0)+' \u20ac':'\u2014';}

/** Portefeuille valorise en EUR. Les prix de l'API /portfolio sont fusionnes
 *  AVANT le calcul (valeurs et poids restaient a 0 sinon) ; une position cotee
 *  dans une devise sans taux est « non convertie » et exclue des totaux au lieu
 *  d'additionner USD, CNY et cents sous le symbole €. */
function computePortfolio(apiAssets){
  var apiMap={};
  (apiAssets||[]).forEach(function(a){apiMap[a.ticker]=a;apiMap[TICKER_MAP[a.ticker]||a.ticker]=a;});
  var positions=state.portfolio.map(function(pos){
    var a=invResolveAsset(pos.ticker);
    var api=apiMap[pos.ticker]||apiMap[TICKER_MAP_REV[pos.ticker]||'']||null;
    var price=a&&typeof a.price==='number'?a.price:(api&&typeof api.price==='number'&&api.price>0?api.price:null);
    var ccy=(a&&a.ccy)||(api&&api.ccy)||'';
    var qty=typeof pos.qty==='number'&&isFinite(pos.qty)?pos.qty:null;
    var avg=typeof pos.avg==='number'&&isFinite(pos.avg)?pos.avg:null;
    var value=qty!=null&&price!=null?toEUR(qty*price,ccy):null;
    var pnl=value!=null&&avg!=null?toEUR((price-avg)*qty,ccy):null;
    var geo=a&&typeof a.geoScore==='number'?a.geoScore:(api&&typeof api.geoScore==='number'?api.geoScore:null);
    return {ticker:pos.ticker,qty:pos.qty,avg:avg,asset:a,price:price,ccy:ccy,value:value,pnl:pnl,
            priced:price!=null,converted:value!=null,geoScore:geo,sector:(a&&a.sector)||(api&&api.sector)||'\u2014'};
  });
  var counted=positions.filter(function(p){return p.value!=null;});
  var totalValue=counted.reduce(function(s,p){return s+p.value;},0);
  positions.forEach(function(p){p.weight=p.value!=null&&totalValue>0?+((p.value/totalValue)*100).toFixed(1):null;});
  // Risque geo moyen pondere par la valeur (moyenne simple a defaut)
  var withGeo=positions.filter(function(p){return typeof p.geoScore==='number';});
  var wGeo=withGeo.filter(function(p){return p.value!=null;});
  var avgRisk=null;
  if(wGeo.length&&totalValue>0){
    var wsum=wGeo.reduce(function(s,p){return s+p.value;},0);
    avgRisk=Math.round(wGeo.reduce(function(s,p){return s+p.geoScore*p.value;},0)/(wsum||1));
  } else if(withGeo.length){
    avgRisk=Math.round(withGeo.reduce(function(s,p){return s+p.geoScore;},0)/withGeo.length);
  }
  var withPnl=positions.filter(function(p){return p.pnl!=null;});
  var totalPnl=withPnl.length?withPnl.reduce(function(s,p){return s+p.pnl;},0):null;
  var cost=withPnl.reduce(function(s,p){return s+(p.value-p.pnl);},0);
  var perfPct=totalPnl!=null&&cost>0?+((totalPnl/cost)*100).toFixed(1):null;
  var hhi=counted.reduce(function(s,p){return s+Math.pow((p.weight||0)/100,2);},0);
  var diversification=counted.length?Math.round((1-hhi)*100):null;
  // sectors
  var bySector={};
  counted.forEach(function(p){var k=p.sector||'\u2014';bySector[k]=(bySector[k]||0)+p.value;});
  var sectorColorMap={crypto:'#f7931a','\u2014':'#6a8a82'};
  INV_SECTORS.forEach(function(sec){sectorColorMap[sec.id]=sec.color;});
  var ringData=[];
  for(var k in bySector){
    if(!bySector.hasOwnProperty(k)) continue;
    var lbl=null;
    INV_SECTORS.forEach(function(sec){if(sec.id===k) lbl=sec.label;});
    if(!lbl) lbl=(k==='\u2014'?t('inv.sovereign_crypto','Souverain / crypto'):k);
    ringData.push({label:lbl,value:bySector[k],color:sectorColorMap[k]||'#8bb9a0'});
  }
  ringData.sort(function(a,b){return b.value-a.value;});
  var unconverted=positions.filter(function(p){return p.priced&&!p.converted;}).length;
  return{positions:positions,totalValue:counted.length?totalValue:null,avgRisk:avgRisk,totalPnl:totalPnl,
         perfPct:perfPct,diversification:diversification,ringData:ringData,unconverted:unconverted};
}

/** Prix de revient fixe au premier prix reel connu (plus de prix fictif a 100). */
function fixCostBasis(c){
  var changed=false;
  c.positions.forEach(function(p){
    var pos=state.portfolio.find(function(x){return x.ticker===p.ticker;});
    if(pos&&(pos.avg===null||pos.avg===undefined)&&p.price!=null){pos.avg=p.price;changed=true;}
  });
  if(changed){saveKey('investo_portfolio',state.portfolio);_syncPortfolioToServer();}
  return changed;
}

function renderPortfolioKPIs(c){
  var kpis=[
    {l:t('inv.portfolio_positions','Positions'),v:c.positions.length,color:'var(--inv-text)'},
    {l:t('inv.portfolio_geo_risk','Risque g\u00e9o moyen'),v:c.avgRisk==null?'\u2014':c.avgRisk,color:c.avgRisk==null?'var(--inv-dim)':c.avgRisk>=60?'var(--inv-risk-high)':c.avgRisk>=40?'var(--inv-risk-mod)':'var(--inv-risk-low)'},
    {l:t('inv.portfolio_perf','Perf. globale'),v:c.perfPct==null?'\u2014':(c.perfPct>=0?'+':'')+c.perfPct+' %',color:c.perfPct==null?'var(--inv-dim)':c.perfPct>=0?'var(--inv-up)':'var(--inv-down)'},
    {l:t('inv.portfolio_diversification','Diversification'),v:c.diversification==null?'\u2014':c.diversification+' %',color:'var(--inv-accent)'}
  ];
  var s='<div class="inv-tiles" style="display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--inv-border);border:1px solid var(--inv-border);border-radius:6px;overflow:hidden">';
  kpis.forEach(function(k){
    s+='<div style="background:var(--inv-panel);padding:12px 15px">';
    s+='<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:5px">'+escH(k.l)+'</div>';
    s+='<div style="font-family:var(--inv-mono);font-size:23px;font-weight:600;color:'+k.color+';font-variant-numeric:tabular-nums">'+escH(String(k.v))+'</div>';
    s+='</div>';
  });
  s+='</div>';
  return s;
}

function renderPositionsTable(positions){
  if(!positions||positions.length===0){
    return '<div style="padding:30px 20px;text-align:center;border:1px dashed var(--inv-border);border-radius:6px;margin:8px 0">'
      +'<div style="font-size:13px;color:var(--inv-text);margin-bottom:8px">'+t('inv.portfolio_empty_title','Composez votre portefeuille')+'</div>'
      +'<div style="font-size:11px;color:var(--inv-dim);line-height:1.5;max-width:420px;margin:0 auto">'
      +t('inv.portfolio_empty_msg','Utilisez la recherche ci-dessus pour ajouter des actifs et simuler l\u2019exposition g\u00e9opolitique de votre mix. Aucune recommandation n\u2019est formul\u00e9e \u2014 les r\u00e9sultats d\u00e9pendent enti\u00e8rement de votre s\u00e9lection.')
      +'</div></div>';
  }
  var cols='70px 1fr 56px 84px 78px 44px 24px';
  var s='';
  // header
  s+='<div style="display:grid;grid-template-columns:'+cols+';gap:8px;padding:6px 10px;background:rgba(0,0,0,.2)">';
  [t('inv.portfolio_col_ticker','Ticker'),t('inv.portfolio_col_name','Nom'),t('inv.portfolio_col_weight','Poids'),t('inv.portfolio_col_value','Valeur'),t('inv.portfolio_col_pnl','P&L'),t('inv.portfolio_col_geo','G\u00e9o'),''].forEach(function(h,i){
    var ta=i>=2&&i<=5?'right':'left';
    s+='<span style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;text-align:'+ta+'">'+escH(h)+'</span>';
  });
  s+='</div>';
  // rows
  positions.forEach(function(p){
    var col=p.geoScore==null?'var(--inv-dim)':riskColor(p.geoScore);
    var pnlCol=p.pnl==null?'var(--inv-dim)':p.pnl>=0?'var(--inv-up)':'var(--inv-down)';
    s+='<div style="display:grid;grid-template-columns:'+cols+';gap:8px;align-items:center;padding:8px 10px;border-bottom:1px solid rgba(255,255,255,.04);cursor:pointer" data-action="asset" data-id="'+escH(p.ticker)+'">';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;font-weight:600;color:var(--inv-text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(p.ticker)+'</span>';
    s+='<span style="font-size:11px;color:var(--inv-text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'
      +escH(p.asset?p.asset.name:p.ticker)
      +'<span style="color:var(--inv-dim);font-size:9px;font-family:var(--inv-mono);margin-left:5px">\u00d7'+escH(String(p.qty))+'</span></span>';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;text-align:right;color:var(--inv-text);font-variant-numeric:tabular-nums">'+(p.weight==null?'\u2014':p.weight+' %')+'</span>';
    if(p.priced&&!p.converted){
      // Cotee dans une devise sans taux (ou en %) : pas d'addition sous le symbole €
      s+='<span title="'+escH(t('inv.portfolio_unconverted_hint','Devise sans taux de conversion vers l\u2019euro'))+' ('+escH(p.ccy||'?')+')" style="font-family:var(--inv-mono);font-size:9px;text-align:right;color:var(--inv-warn)">'+escH(t('inv.portfolio_unconverted','non convertie'))+'</span>';
    } else {
      s+='<span style="font-family:var(--inv-mono);font-size:11px;text-align:right;color:var(--inv-text);font-variant-numeric:tabular-nums">'+fmtEUR(p.value)+'</span>';
    }
    s+='<span style="font-family:var(--inv-mono);font-size:11px;text-align:right;color:'+pnlCol+';font-variant-numeric:tabular-nums">'+(p.pnl==null?'\u2014':(p.pnl>=0?'+':'')+fmt(p.pnl,0))+'</span>';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;text-align:right;color:'+col+';font-variant-numeric:tabular-nums">'+(p.geoScore!=null?p.geoScore:'\u2014')+'</span>';
    s+='<span style="display:flex;justify-content:center"><button style="width:20px;height:20px;border-radius:999px;background:transparent;border:1px solid var(--inv-border);color:var(--inv-dim);font-size:12px;display:flex;align-items:center;justify-content:center" data-action="pos-remove" data-ticker="'+escH(p.ticker)+'" title="'+escH(t('inv.remove','Retirer'))+'" aria-label="'+escH(t('inv.remove','Retirer')+' '+p.ticker)+'">\u00d7</button></span>';
    s+='</div>';
  });
  // Defilement horizontal sur mobile (colonnes fixes), au lieu d'elargir la page
  return '<div class="inv-table-scroll"><div class="inv-table" style="min-width:520px">'+s+'</div></div>';
}

function renderAllocationRing(ringData,totalValue,count){
  var centerHTML='<div style="font-family:var(--inv-mono);font-size:17px;font-weight:600">'+fmtEUR(totalValue)+'</div>'
    +'<div style="font-family:var(--inv-mono);font-size:8.5px;color:var(--inv-dim);letter-spacing:.1em;margin-top:2px">'+count+' '+escH(t('inv.portfolio_positions_unit','POSITIONS'))+'</div>';
  var s='<div class="inv-stack" style="display:grid;grid-template-columns:170px 1fr;gap:18px;align-items:center">';
  s+='<div style="display:flex;justify-content:center">'+ringChartSVG(ringData,{size:170,thickness:20,center:centerHTML})+'</div>';
  s+='<div style="display:flex;flex-direction:column;gap:5px">';
  ringData.forEach(function(d){
    var pct=((d.value/(totalValue||1))*100).toFixed(1);
    s+='<div style="display:grid;grid-template-columns:10px 1fr 56px;gap:8px;align-items:center;font-size:11px">';
    s+='<span style="width:8px;height:8px;border-radius:2px;background:'+d.color+'"></span>';
    s+='<span style="color:var(--inv-text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(d.label)+'</span>';
    s+='<span style="font-family:var(--inv-mono);text-align:right;color:var(--inv-dim);font-variant-numeric:tabular-nums">'+pct+' %</span>';
    s+='</div>';
  });
  s+='</div></div>';
  return s;
}

function renderSimSlider(key,value,color){
  return '<div style="position:relative;height:18px;cursor:pointer" data-action="sim-drag" data-key="'+escH(key)+'">'
    +'<div style="position:absolute;top:7px;left:0;right:0;height:4px;background:rgba(255,255,255,.08);border-radius:2px"></div>'
    +'<div style="position:absolute;top:7px;left:0;width:'+value+'%;height:4px;background:'+color+';border-radius:2px"></div>'
    +'<div style="position:absolute;top:2px;left:calc('+value+'% - 7px);width:14px;height:14px;border-radius:999px;background:'+color+';border:2px solid var(--inv-bg2);box-shadow:0 0 8px '+cssAlpha(color,0.5)+'"></div>'
    +'</div>';
}

function renderSimulator(){
  var factors=[
    {key:'corruption',label:t('inv.sim_corruption','Corruption'),color:'var(--inv-warn)'},
    {key:'sanctions',label:t('inv.sim_sanctions','Sanctions'),color:'var(--inv-risk-crit)'},
    {key:'conflicts',label:t('inv.sim_conflicts','Conflits'),color:'#ff8a4c'},
    {key:'governance',label:t('inv.sim_governance','Gouvernance'),color:'var(--inv-aia)'}
  ];
  var s='<div style="display:flex;flex-direction:column;gap:14px">';
  // presets
  s+='<div style="display:flex;gap:5px;flex-wrap:wrap">';
  INV_SIM_PRESETS.forEach(function(p){
    var on=_simPreset===p.id;
    s+='<button data-action="sim-preset" data-id="'+escH(p.id)+'" style="padding:4px 9px;background:'+(on?cssAlpha('var(--inv-accent)',0.14):'rgba(0,0,0,.25)')+';border:1px solid '+(on?cssAlpha('var(--inv-accent)',0.4):'var(--inv-border)')+';color:'+(on?'var(--inv-accent)':'var(--inv-dim)')+';border-radius:999px;font-family:var(--inv-mono);font-size:9.5px;cursor:pointer">'+escH(t('inv.sim_preset_'+p.id,p.label))+'</button>';
  });
  s+='</div>';
  // sliders
  s+='<div style="display:flex;flex-direction:column;gap:11px">';
  factors.forEach(function(fct){
    s+='<div>';
    s+='<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:3px">';
    s+='<span style="font-size:10.5px;color:var(--inv-text)">'+escH(fct.label)+'</span>';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;color:'+fct.color+';font-variant-numeric:tabular-nums">'+_simWeights[fct.key]+' %</span>';
    s+='</div>';
    s+=renderSimSlider(fct.key,_simWeights[fct.key],fct.color);
    s+='</div>';
  });
  s+='</div>';
  // ranking
  var baseW={corruption:0.25,sanctions:0.25,conflicts:0.25,governance:0.25};
  var ranking=INV_COUNTRIES.map(function(c){
    var score=invSimScore(c.code,_simWeights);
    var base=invSimScore(c.code,baseW);
    return{code:c.code,flag:c.flag,label:c.label,score:score,delta:score-base};
  }).sort(function(a,b){return b.score-a.score;});
  s+='<div>';
  s+='<div style="font-size:8.5px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:7px">'+escH(t('inv.sim_weighted_rank','Classement risque pond\u00e9r\u00e9'))+'</div>';
  s+='<div style="display:flex;flex-direction:column;gap:4px">';
  ranking.forEach(function(c,i){
    var col=riskColor(c.score);
    var dCol=c.delta>0?'var(--inv-down)':c.delta<0?'var(--inv-up)':'var(--inv-dim)';
    s+='<div data-action="country" data-id="'+escH(c.code)+'" style="display:grid;grid-template-columns:20px 84px 1fr 38px 44px;gap:7px;align-items:center;background:rgba(0,0,0,.2);border:1px solid var(--inv-border);border-left:2px solid '+col+';border-radius:3px;padding:5px 9px;cursor:pointer;text-align:left">';
    s+='<span style="font-family:var(--inv-mono);font-size:9px;color:var(--inv-dim)">#'+(i+1)+'</span>';
    s+='<span style="display:flex;gap:5px;align-items:center;min-width:0">'+countryBadgeHTML(c.flag)+'<span style="font-size:10.5px;color:var(--inv-text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(c.label)+'</span></span>';
    s+=barHTML(c.score,{color:col,height:4});
    s+='<span style="font-family:var(--inv-mono);font-size:11px;color:'+col+';text-align:right;font-variant-numeric:tabular-nums">'+c.score+'</span>';
    s+='<span style="font-family:var(--inv-mono);font-size:9px;text-align:right;color:'+dCol+';font-variant-numeric:tabular-nums">'+(c.delta>0?'+':'')+c.delta+'</span>';
    s+='</div>';
  });
  s+='</div></div></div>';
  return s;
}

function renderReportsMini(){
  var s='<div style="display:flex;flex-direction:column;gap:10px">';
  s+='<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">';
  s+='<span style="font-size:11px;color:var(--inv-dim);line-height:1.5;max-width:520px">'+t('inv.reports_ia_desc','Rapports structur\u00e9s g\u00e9n\u00e9r\u00e9s \u00e0 partir des donn\u00e9es agr\u00e9g\u00e9es GeopolAnalytics.')+'</span>';
  s+='<button data-action="reports" style="background:'+cssAlpha('var(--inv-aia)',0.14)+';border:1px solid '+cssAlpha('var(--inv-aia)',0.4)+';color:var(--inv-aia);padding:7px 14px;border-radius:999px;font-family:var(--inv-mono);font-size:11px;letter-spacing:.06em;cursor:pointer">'+t('inv.reports_generate','\uff0b G\u00e9n\u00e9rer un rapport')+'</button>';
  s+='</div>';
  s+='<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:8px">';
  INV_REPORTS.slice(0,6).forEach(function(r,idx){
    var running=r.status==='running';
    s+='<div data-action="report-select" data-idx="'+idx+'" style="background:rgba(0,0,0,.2);border:1px solid var(--inv-border);border-left:2px solid var(--inv-aia);border-radius:4px;padding:9px 11px;display:flex;flex-direction:column;gap:5px;cursor:pointer;transition:border-color .2s" onmouseover="this.style.borderColor=\'var(--inv-aia)\'" onmouseout="this.style.borderColor=\'var(--inv-border)\'">';
    s+='<div style="display:flex;justify-content:space-between;align-items:baseline;gap:6px">';
    s+='<span style="font-size:11px;color:var(--inv-text);line-height:1.35">'+escH(reportTitle(r))+'</span>';
    if(running) s+=tagHTML(t('inv.report_running','en cours'),'var(--inv-warn)');
    s+='</div>';
    s+='<div style="display:flex;gap:6px;font-size:9px;font-family:var(--inv-mono);color:var(--inv-dim);align-items:center">';
    s+=tagHTML(r.scope,'var(--inv-dim)');
    s+='<span>'+escH(r.size)+'</span><span>\u00b7 '+escH(r.date)+'</span>';
    s+='</div></div>';
  });
  if(INV_REPORTS.length>6){
    s+='<div style="text-align:center;padding:4px"><button data-action="reports" style="background:none;border:none;color:var(--inv-aia);font-size:11px;font-family:var(--inv-mono);cursor:pointer;text-decoration:underline">'+t('inv.reports_see_all','Voir tous les rapports')+' ('+INV_REPORTS.length+')</button></div>';
  }
  s+='</div></div>';
  return s;
}

function bindSimSliders(container){
  var tracks=container.querySelectorAll('[data-action="sim-drag"]');
  for(var i=0;i<tracks.length;i++){
    (function(track){
      function handleDrag(e){
        e.preventDefault();
        var rect=track.getBoundingClientRect();
        function move(ev){
          var cx=ev.touches?ev.touches[0].clientX:ev.clientX;
          var v=Math.round(((cx-rect.left)/rect.width)*100);
          v=Math.min(100,Math.max(0,v));
          var key=track.getAttribute('data-key');
          _simWeights[key]=v;
          _simPreset=null;
          if(state.tab==='portfolio') renderView();
        }
        function up(){
          document.removeEventListener('mousemove',move);
          document.removeEventListener('mouseup',up);
          document.removeEventListener('touchmove',move);
          document.removeEventListener('touchend',up);
        }
        document.addEventListener('mousemove',move);
        document.addEventListener('mouseup',up);
        document.addEventListener('touchmove',move,{passive:false});
        document.addEventListener('touchend',up);
        move(e);
      }
      track.addEventListener('mousedown',handleDrag);
      track.addEventListener('touchstart',handleDrag,{passive:false});
    })(tracks[i]);
  }
}

var _portfolioApiCache=null;
var _portfolioApiTickers='';
function renderPortfolioTab(el){
  // Async API enrichment — fetch when tickers change
  var currentTickers=state.portfolio.map(function(p){return TICKER_MAP_REV[p.ticker]||p.ticker;}).sort().join(',');
  if(currentTickers&&currentTickers!==_portfolioApiTickers){
    _portfolioApiTickers=currentTickers;
    _portfolioApiCache=null;
    var requested=currentTickers;
    fetchJSON(API+'/portfolio?tickers='+encodeURIComponent(currentTickers),{},20000).then(function(resp){
      // Reponse perimee (portefeuille modifie entre-temps) : ignoree
      if(requested!==_portfolioApiTickers||!resp||!resp.success) return;
      _portfolioApiCache=resp;
      if(state.tab==='portfolio'&&!state.detail) renderView();
    }).catch(function(){
      // Echec : autoriser une nouvelle tentative au prochain rendu
      if(requested===_portfolioApiTickers) _portfolioApiTickers='';
    });
  }

  var c=computePortfolio(_portfolioApiCache&&_portfolioApiCache.assets);
  fixCostBasis(c);

  // Merge API summary into computed data
  if(_portfolioApiCache&&_portfolioApiCache.summary){
    var s=_portfolioApiCache.summary;
    if(c.avgRisk==null&&typeof s.avg_geo_risk==='number') c.avgRisk=Math.round(s.avg_geo_risk);
    if(typeof s.avg_change==='number') c.avgChgApi=s.avg_change;
    if(typeof s.diversification==='number') c.diversificationSectors=s.diversification;
    if(s.top_countries) c.topCountries=s.top_countries;
  }

  // Build panels map
  var pMap={};
  pMap.positions='<div style="display:flex;flex-direction:column;gap:12px">'+renderTickerSearch('invPortfolioSearchWrap')+panelHTML({pid:'positions',title:t('inv.portfolio_positions','Positions'),accent:'var(--inv-accent)',pad:0},renderPositionsTable(c.positions))+'</div>';
  pMap.allocation=panelHTML({pid:'allocation',title:t('inv.allocation_title','Allocation \u00b7 par secteur'),accent:'var(--inv-accent)',pad:14},renderAllocationRing(c.ringData,c.totalValue,c.positions.length));
  // Top countries from API
  var tcBody='';
  if(c.topCountries&&c.topCountries.length){
    tcBody='<div style="display:flex;flex-direction:column;gap:4px">';
    c.topCountries.forEach(function(tc,i){
      var col=riskColor(tc.count*20);
      tcBody+='<div data-action="country" data-id="'+escH(tc.code)+'" style="display:flex;align-items:center;gap:8px;padding:6px 8px;background:rgba(0,0,0,.2);border:1px solid var(--inv-border);border-left:2px solid '+col+';border-radius:3px;cursor:pointer">';
      tcBody+='<span style="font-family:var(--inv-mono);font-size:10px;color:var(--inv-dim)">#'+(i+1)+'</span>';
      tcBody+=countryBadgeHTML(tc.code);
      tcBody+='<span style="font-size:11px;color:var(--inv-text);flex:1">'+escH(tc.label)+'</span>';
      tcBody+='<span style="font-family:var(--inv-mono);font-size:11px;color:'+col+'">'+tc.count+' '+t('inv.portfolio_assets_short','actifs')+'</span>';
      tcBody+='</div>';
    });
    tcBody+='</div>';
  }
  pMap.geo_expo=panelHTML({pid:'geo_expo',title:t('inv.portfolio_top_countries','Exposition g\u00e9ographique'),accent:'var(--inv-aia)',pad:10},tcBody||'<div style="padding:12px;text-align:center;color:var(--inv-dim);font-size:11px">\u2014</div>');
  pMap.simulator=panelHTML({pid:'simulator',title:t('inv.simulator_title','Simulateur \u00b7 pond\u00e9ration risque'),accent:'var(--inv-aia)',badge:t('inv.simulator_badge','4 FACTEURS')},renderSimulator());
  pMap.reports=panelHTML({pid:'reports',title:t('inv.reports_ia_title','Rapports IA'),accent:'var(--inv-aia)'},renderReportsMini());

  var html='<div style="display:flex;flex-direction:column;gap:12px">';
  html+=renderPortfolioKPIs(c);
  html+='<div class="inv-board" data-tab="portfolio" style="display:flex;flex-direction:column;gap:12px">';
  var order=panelOrderFor('portfolio',['positions','allocation','geo_expo','simulator','reports']);
  order.forEach(function(pid){if(pMap[pid]) html+=pMap[pid];});
  html+='</div>';
  html+='</div>';
  el.innerHTML=html;
  // bind search
  bindTickerSearch('invPortfolioSearchWrap',function(tk){addPosition(tk);},function(tk){return state.portfolio.some(function(p){return canonTicker(p.ticker)===canonTicker(tk);});});
  // bind sim sliders
  bindSimSliders(el);
}

// ═══════════════════════════════════════════════════════════════
// S6 — Detail views dispatcher
// ═══════════════════════════════════════════════════════════════
function renderDetailView(el){
  var d=state.detail;
  if(!d){el.innerHTML='';return;}
  switch(d.type){
    case 'country': renderCountryView(el,d.id); break;
    case 'sector':  renderSectorView(el,d.id);  break;
    case 'asset':   renderAssetView(el,d.id);   break;
    case 'alerts':  renderAlertsView(el);       break;
    case 'reports': renderReportsView(el);      break;
    default: el.innerHTML='<div class="inv-placeholder">'+t('inv.view_unknown','Vue inconnue')+' : '+escH(d.type)+'</div>';
  }
}

// ── Country View ──
// Cache for API country details
var _countryDetailCache={};

function renderCountryView(el,code){
  var country=INV_COUNTRIES.find(function(c){return c.code===code;});
  if(!country){
    // Pays hors referentiel : message explicite (la fiche France s'affichait a la place)
    el.innerHTML='<div class="inv-placeholder">'+escH(t('inv.country_unknown','Pays non couvert par l\u2019Investo-Meter'))+' : '+escH(code||'')+'</div>';
    return;
  }
  var heat=INV_HEATMAP[country.code]||{};
  var relatedAssets=INV_ASSETS.filter(function(a){return a.expo&&a.expo.indexOf(country.code)!==-1;});
  var relatedAlerts=INV_ALERTS.filter(function(a){return a.country===country.code;});
  var rc=riskColor(country.risk);
  var macro=INV_COUNTRY_MACRO[country.code]||INV_COUNTRY_MACRO._default;

  // Fetch live country detail from API (async enrichment)
  if(!_countryDetailCache[code]&&_canFetch('country:'+code)){
    _inflight['country:'+code]=true;
    fetchJSON(API+'/country/'+encodeURIComponent(code),{},30000).then(function(resp){
      delete _inflight['country:'+code];
      if(!resp||!resp.success){_failedAt['country:'+code]=Date.now();return;}
      var data=resp.country||resp;
      _countryDetailCache[code]=data;
      // Enrich macro data — map API flat format to render structure
      if(data.macro){
        var src=data.macro;
        INV_COUNTRY_MACRO[code]=INV_COUNTRY_MACRO[code]||JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default));
        var m=INV_COUNTRY_MACRO[code];
        if(src.gdp_b) m.gdp_b=src.gdp_b;
        if(src.pop_m) m.pop_m=src.pop_m;
        if(src.key_exports) m.key_exports=src.key_exports;
        // Live enrichment from IMF WEO / BIS
        if(src.inflation!=null) m.inflation=src.inflation;
        if(src.gdp_growth_pct!=null) m.gdp_growth_pct=src.gdp_growth_pct;
        if(src.gdp_growth_next_pct!=null) m.gdp_growth_next_pct=src.gdp_growth_next_pct;
        if(src.current_account_pct!=null) m.current_account_pct=src.current_account_pct;
        if(src.credit_gap!=null) m.credit_gap=src.credit_gap;
        if(src.reer!=null) m.reer=src.reer;
        if(src._source) m._source=src._source;
        // Map to debt sub-object
        if(!m.debt) m.debt=JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default.debt));
        if(src.debt_pct!=null) m.debt.gdpRatio=src.debt_pct;
        if(src.rating) { m.debt.rating=src.rating; m.debt.ratingSource='S&P/Fitch'; }
        // Map to structure sub-object
        if(src.gdp_sectors){
          m.structure={services:src.gdp_sectors.services||0,industry:(src.gdp_sectors.industry||0)+(src.gdp_sectors.construction||0)+(src.gdp_sectors.energy||0)+(src.gdp_sectors.other||0),agriculture:src.gdp_sectors.agri||src.gdp_sectors.agriculture||0};
        }
      }
      // Enrich FDI from World Bank or FRED
      if(data.fdi&&(data.fdi.outward||data.fdi.inward)){
        INV_COUNTRY_MACRO[code]=INV_COUNTRY_MACRO[code]||JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default));
        var mf=INV_COUNTRY_MACRO[code];
        if(!mf.fdi) mf.fdi=JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default.fdi));
        if(data.fdi.outward){
          mf.fdi.outward=data.fdi.outward.latest||0;
          if(data.fdi.outward.series) mf.fdi.seriesOut=data.fdi.outward.series;
        }
        if(data.fdi.inward){
          mf.fdi.inward=data.fdi.inward.latest||0;
        }
      } else if(data.fred&&data.fred.fdi_out!=null){
        INV_COUNTRY_MACRO[code]=INV_COUNTRY_MACRO[code]||JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default));
        var mf2=INV_COUNTRY_MACRO[code];
        if(!mf2.fdi) mf2.fdi=JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default.fdi));
        mf2.fdi.outward=data.fred.fdi_out;
        if(data.fred.fdi_in!=null) mf2.fdi.inward=data.fred.fdi_in;
      }
      // Update risk
      if(data.risk!=null){
        var ci=INV_COUNTRIES.find(function(c){return c.code===code;});
        if(ci) ci.risk=data.risk;
      }
      // Re-render if still viewing this country
      if(state.detail&&state.detail.type==='country'&&state.detail.id===code){
        renderView();
      }
    }).catch(function(){
      delete _inflight['country:'+code];
      _failedAt['country:'+code]=Date.now();
    });
  }

  var html='<div style="display:flex;flex-direction:column;gap:12px">';

  // Country tabs
  html+='<div style="display:flex;gap:0;border-bottom:1px solid var(--inv-border);overflow:auto">';
  INV_COUNTRIES.forEach(function(c){
    var on=c.code===country.code;
    html+='<div data-action="country-switch" data-id="'+escH(c.code)+'" style="background:'+(on?cssAlpha('var(--inv-accent)',0.08):'transparent')+';border:0;color:'+(on?'var(--inv-accent)':'var(--inv-dim)')+';padding:8px 12px;font-size:11px;font-family:var(--inv-mono);letter-spacing:.06em;border-bottom:'+(on?'2px solid var(--inv-accent)':'2px solid transparent')+';margin-bottom:-1px;cursor:pointer;display:flex;align-items:center;gap:6px;white-space:nowrap;font-weight:'+(on?'600':'400')+'">';
    html+=countryBadgeHTML(c.flag)+'<span>'+escH(c.label)+'</span>';
    html+='<span style="width:6px;height:6px;border-radius:999px;background:'+riskColor(c.risk)+'"></span>';
    html+='</div>';
  });
  html+='</div>';

  // Header: info + gauge
  html+='<div class="inv-stack" style="display:grid;grid-template-columns:1fr 220px;gap:12px;align-items:stretch">';
  html+='<div style="background:var(--inv-panel);border:1px solid var(--inv-border);border-radius:4px;padding:14px">';
  html+='<div style="display:flex;align-items:flex-start;gap:16px">';
  html+='<div style="width:72px;height:56px;background:rgba(0,0,0,.35);border:1px solid var(--inv-border);border-radius:4px;display:flex;align-items:center;justify-content:center;font-family:var(--inv-mono);font-size:18px;font-weight:700;color:var(--inv-text);letter-spacing:.06em;flex-shrink:0">'+escH(country.flag)+'</div>';
  html+='<div style="flex:1;min-width:0">';
  html+='<div style="display:flex;align-items:baseline;gap:10px;margin-bottom:4px"><span style="font-size:20px;font-weight:600;color:var(--inv-text)">'+escH(country.label)+'</span>';
  html+='<span style="font-family:var(--inv-mono);font-size:10px;color:var(--inv-dim);letter-spacing:.1em">ISO \u00b7 '+escH(country.code)+'</span></div>';
  // Secteurs les plus exposes, tires de la heatmap (et non d'une liste de demonstration)
  var topSectors=INV_SECTORS.filter(function(x){return x.heatmap!==false&&typeof heat[x.id]==='number'&&heat[x.id]>=50;})
    .sort(function(a,b){return heat[b.id]-heat[a.id];}).slice(0,3);
  if(topSectors.length){
    html+='<div style="display:flex;gap:6px;margin-bottom:8px;flex-wrap:wrap">';
    topSectors.forEach(function(x){html+=tagHTML(x.label+' '+heat[x.id],x.color);});
    html+='</div>';
  }
  html+='</div></div></div>';
  // Gauge
  html+='<div style="background:var(--inv-panel);border:1px solid var(--inv-border);border-radius:4px;padding:10px;text-align:center">';
  html+=riskGaugeSVG(country.risk,{size:150,label:t('inv.country_risk','RISQUE PAYS')});
  if(country.risk_source==='fallback') html+='<div style="margin-top:2px;font-size:8px;color:#f5a623">\u26a0 '+t('inv.estimated','ESTIMÉ — données indisponibles')+'</div>';
  else if(country.risk_source==='partial') html+='<div style="margin-top:2px;font-size:8px;color:#f5a623">\u26a0 '+t('inv.partial','PARTIEL — sources incomplètes')+'</div>';
  // Formule publiee (E-1) : version, couverture, et en infobulle les poids nominaux et effectifs de chaque composante
  var rf=country.risk_formula;
  if(rf&&rf.components){
    var tip=rf.components.map(function(c){
      return c.label+' : '+(c.status==='measured'
        ?Math.round(c.weight*100)+' % → '+Math.round(c.effective_weight*100)+' % ('+c.value+'/100)'
        :t('inv.formula_missing','absente')+' ('+Math.round(c.weight*100)+' %)');
    }).join('\n');
    html+='<div title="'+escH(tip)+'" style="margin-top:2px;font-size:8px;color:var(--inv-dim);font-family:var(--inv-mono);cursor:help">'
      +escH(t('inv.formula','Formule'))+' '+escH(rf.version)+' · '+escH(t('inv.coverage','couverture'))+' '+Math.round((rf.coverage||0)*100)+' %</div>';
  }
  html+='<div style="margin-top:4px">'+deltaHTML(country.riskDelta,1,' pts ('+t('inv.days_7','7 j')+')')+'</div>';
  html+='</div></div>';

  // Exposition sectorielle
  var gridCls=state.mode==='amateur'?'':'inv-grid-17-1';
  html+='<div class="'+gridCls+'">';
  // Left: sectors
  var secHtml='<div style="display:flex;flex-direction:column;gap:6px">';
  INV_SECTORS.forEach(function(s){
    var v=heat[s.id]||0;var col=riskColor(v);
    secHtml+='<div data-action="sector" data-id="'+escH(s.id)+'" style="cursor:pointer;display:flex;flex-direction:column;gap:3px">';
    secHtml+='<div style="display:flex;justify-content:space-between;align-items:baseline"><span style="font-size:10.5px;color:var(--inv-text)">'+escH(s.label)+'</span>';
    secHtml+='<span style="font-family:var(--inv-mono);font-size:11px;color:'+col+';font-variant-numeric:tabular-nums">'+v+'</span></div>';
    secHtml+=barHTML(v,{color:col,height:3});
    secHtml+='</div>';
  });
  secHtml+='</div>';
  html+=panelHTML({title:t('inv.country_exposure','Exposition sectorielle (vs monde)'),accent:'var(--inv-warn)',pad:10},secHtml);

  // Right: macro indicators
  var macroHtml='<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">';
  var _gdpVal=macro.gdp_b?String(Math.round(macro.gdp_b)):'—';
  var _gdpGrowth=macro.gdp_growth_pct!=null?((macro.gdp_growth_pct>=0?'+':'')+macro.gdp_growth_pct.toFixed(1)+' %'):'—';
  var _inflVal=macro.inflation!=null?(macro.inflation).toFixed(1)+' %':(macro.debt&&macro.debt.yield10y?macro.debt.yield10y.toFixed(1)+' %':'—');
  var _debtVal=macro.debt&&macro.debt.gdpRatio?macro.debt.gdpRatio.toFixed(1)+' %':'—';
  var _ratingVal=macro.debt&&macro.debt.rating?macro.debt.rating:'—';
  var _ratingSrc=macro.debt&&macro.debt.ratingSource?macro.debt.ratingSource:'—';
  var _caVal=macro.current_account_pct!=null?((macro.current_account_pct>=0?'+':'')+macro.current_account_pct.toFixed(1)+' %'):'—';
  var _srcTag=macro._source==='live'?'IMF WEO':'static';
  var macroKpis=[
    {l:t('inv.country_gdp','PIB (Md USD)'),v:_gdpVal,s:'Worldbank'},
    {l:t('inv.country_gdp_growth','Croissance PIB'),v:_gdpGrowth,s:_srcTag},
    {l:t('inv.country_inflation','Inflation (a/a)'),v:_inflVal,s:_srcTag},
    {l:t('inv.country_debt_gdp','Dette/PIB'),v:_debtVal,s:'IMF'},
    {l:t('inv.country_current_account','Balance courante'),v:_caVal,s:_srcTag},
    {l:t('inv.country_rating','Rating'),v:_ratingVal,s:_ratingSrc}
  ];
  macroKpis.forEach(function(m){
    macroHtml+='<div style="background:rgba(0,0,0,.25);padding:7px 9px;border-radius:3px;border:1px solid var(--inv-border)">';
    macroHtml+='<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:3px">'+escH(m.l)+'</div>';
    macroHtml+='<div style="font-family:var(--inv-mono);font-size:14px;color:var(--inv-text);font-variant-numeric:tabular-nums">'+escH(m.v)+'</div>';
    macroHtml+='<div style="font-size:8px;font-family:var(--inv-mono);color:'+(m.s==='static'?'var(--inv-risk-mod)':'var(--inv-dim)')+';margin-top:2px">'+escH(m.s)+(m.s==='static'?' \u26a0':'')+'</div>';
    macroHtml+='</div>';
  });
  macroHtml+='</div>';
  html+=panelHTML({title:t('inv.country_macro','Indicateurs \u00e9conomiques'),badge:macro._source==='static'?escH('\u26a0 '+t('inv.fallback_label','ESTIM\u00c9')):'',accent:'var(--inv-accent)',pad:10},macroHtml);
  html+='</div>';

  // Structure + FDI + Dette
  var gridCls3=state.mode==='amateur'?'':'inv-grid-3eq';
  html+='<div class="'+gridCls3+'"'+(state.mode==='amateur'?' style="display:flex;flex-direction:column;gap:12px"':'')+'>';
  // Structure PIB
  if(macro.structure&&typeof macro.structure.services==='number'){
    var structData=[{label:t('inv.country_services','Services'),value:macro.structure.services,color:'var(--inv-aia)'},{label:t('inv.country_industry','Industrie'),value:macro.structure.industry,color:'var(--inv-accent)'},{label:t('inv.country_agriculture','Agriculture'),value:macro.structure.agriculture,color:'var(--inv-warn)'}];
    var structCenter='<div style="font-family:var(--inv-mono);font-size:17px;font-weight:500;color:var(--inv-aia)">'+macro.structure.services.toFixed(1)+' %</div><div style="font-family:var(--inv-mono);font-size:8.5px;color:var(--inv-dim);letter-spacing:.12em;margin-top:2px">'+escH(t('inv.services_upper','SERVICES'))+'</div>';
    var structBody='<div style="display:flex;justify-content:center;padding-top:2px">'+ringChartSVG(structData,{size:140,thickness:16,center:structCenter})+'</div>';
    structBody+='<div style="display:flex;flex-direction:column;gap:5px;margin-top:12px">';
    structData.forEach(function(d){
      structBody+='<div style="display:grid;grid-template-columns:10px 1fr 50px;gap:8px;align-items:center;font-size:11px">';
      structBody+='<span style="width:8px;height:8px;border-radius:2px;background:'+d.color+'"></span>';
      structBody+='<span style="color:var(--inv-text)">'+escH(d.label)+'</span>';
      structBody+='<span style="font-family:var(--inv-mono);text-align:right;color:var(--inv-text);font-variant-numeric:tabular-nums">'+d.value.toFixed(1)+' %</span></div>';
    });
    structBody+='</div>';
    html+=panelHTML({title:t('inv.country_structure','Structure \u00e9conomique \u00b7 part du PIB'),accent:'var(--inv-aia)'},structBody);
  }
  // FDI
  if(macro.fdi&&typeof macro.fdi.outward==='number'){
    var fdi=macro.fdi;
    var num1=function(v){return typeof v==='number'&&isFinite(v)?v.toFixed(1):'\u2014';};
    var fdiNet=typeof fdi.inward==='number'?fdi.outward-fdi.inward:null;
    var fdiBody='<div style="display:flex;align-items:baseline;gap:8px;flex-wrap:wrap">';
    fdiBody+='<span style="font-family:var(--inv-mono);font-size:26px;font-weight:500;color:var(--inv-text);font-variant-numeric:tabular-nums;line-height:1">'+num1(fdi.outward)+'</span>';
    fdiBody+='<span style="font-size:11px;font-family:var(--inv-mono);color:var(--inv-dim)">'+t('inv.country_fdi_unit','Md USD/an')+'</span>';
    fdiBody+='<span style="flex:1"></span>'+deltaHTML(fdi.ytd)+'</div>';
    fdiBody+='<div style="display:flex;gap:10px;font-size:10px;font-family:var(--inv-mono);color:var(--inv-dim);margin-top:6px">';
    fdiBody+='<span>'+t('inv.country_fdi_in','entrant')+' <span style="color:var(--inv-text)">'+num1(fdi.inward)+'</span></span>';
    if(fdiNet!=null) fdiBody+='<span>'+t('inv.country_fdi_net','solde net')+' <span style="color:'+(fdiNet>=0?'var(--inv-up)':'var(--inv-down)')+'">'+(fdiNet>=0?'+':'')+fdiNet.toFixed(1)+'</span></span>';
    if(fdi.rank) fdiBody+='<span>'+escH(t('inv.country_fdi_rank','rang mondial'))+' <span style="color:var(--inv-text)">#'+escH(fdi.rank)+'</span></span>';
    fdiBody+='</div>';
    // Bar chart
    if(fdi.seriesOut&&fdi.seriesOut.length){
      var fdiMax=Math.max.apply(null,fdi.seriesOut);
      fdiBody+='<div style="display:flex;gap:3px;align-items:flex-end;height:56px;background:rgba(0,0,0,.15);padding:4px 6px;border-radius:3px;border:1px solid var(--inv-border);margin-top:10px">';
      fdi.seriesOut.forEach(function(v,i){
        var h=(Math.abs(v)/(fdiMax||1))*100;var last=i===fdi.seriesOut.length-1;
        fdiBody+='<div style="flex:1;height:'+Math.max(8,h)+'%;background:'+(last?'var(--inv-accent)':v>=0?cssAlpha('var(--inv-accent)',0.5):cssAlpha('var(--inv-danger)',0.55))+';border-radius:1px 1px 0 0;min-height:2px" title="'+v.toFixed(1)+' Md USD"></div>';
      });
      fdiBody+='</div>';
      fdiBody+='<div style="display:flex;justify-content:space-between;font-size:8px;font-family:var(--inv-mono);color:var(--inv-dim);margin-top:3px;letter-spacing:.06em"><span>'+escH(t('inv.minus_10y','\u221210 ANS'))+'</span><span>'+escH(t('inv.today_upper','AUJOURD\u2019HUI'))+'</span></div>';
    }
    html+=panelHTML({title:t('inv.country_fdi','IDE sortant'),accent:'var(--inv-accent)'},fdiBody);
  }
  // Debt
  if(macro.debt&&typeof macro.debt.gdpRatio==='number'&&macro.debt.gdpRatio>0){
    var debt=macro.debt;var dRatioCol=riskColor(debt.gdpRatio>=100?80:debt.gdpRatio>=80?60:debt.gdpRatio>=60?40:20);
    var ratingCol=/AAA|^AA/.test(debt.rating)?'var(--inv-up)':/^A/.test(debt.rating)?'var(--inv-risk-mod)':/^BB/.test(debt.rating)?'var(--inv-warn)':'var(--inv-down)';
    var debtBody='<div style="display:flex;align-items:baseline;gap:8px;flex-wrap:wrap">';
    debtBody+='<span style="font-family:var(--inv-mono);font-size:26px;font-weight:500;color:'+dRatioCol+';font-variant-numeric:tabular-nums;line-height:1">'+debt.gdpRatio.toFixed(1)+'</span>';
    debtBody+='<span style="font-size:11px;font-family:var(--inv-mono);color:var(--inv-dim)">'+escH(t('inv.pct_gdp','% du PIB'))+'</span>';
    debtBody+='<span style="flex:1"></span>';
    debtBody+='<span style="font-family:var(--inv-mono);font-size:11px;font-weight:600;color:'+ratingCol+';border:1px solid '+cssAlpha(ratingCol,0.33)+';background:'+cssAlpha(ratingCol,0.08)+';padding:2px 7px;border-radius:2px;letter-spacing:.08em">'+escH(debt.rating)+'</span></div>';
    debtBody+='<div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:10px">';
    var pctOrDash=function(v,d){return typeof v==='number'&&isFinite(v)?v.toFixed(d)+' %':'\u2014';};
    debtBody+='<div><div style="font-size:8px;font-family:var(--inv-mono);color:var(--inv-dim);letter-spacing:.1em;text-transform:uppercase">'+escH(t('inv.debt_foreign_held','D\u00e9tenue par non-r\u00e9s.'))+'</div><div style="font-family:var(--inv-mono);font-size:13px;color:var(--inv-text);font-variant-numeric:tabular-nums">'+pctOrDash(debt.foreignHeld,1)+'</div></div>';
    debtBody+='<div><div style="font-size:8px;font-family:var(--inv-mono);color:var(--inv-dim);letter-spacing:.1em;text-transform:uppercase">'+escH(t('inv.yield_10y','Taux 10 ans'))+'</div><div style="font-family:var(--inv-mono);font-size:13px;color:var(--inv-text);font-variant-numeric:tabular-nums">'+pctOrDash(debt.yield10y,2)+'</div></div>';
    debtBody+='</div>';
    if(debt.series&&debt.series.length){
      debtBody+='<div style="margin-top:10px"><div style="font-size:8px;font-family:var(--inv-mono);color:var(--inv-dim);letter-spacing:.1em;margin-bottom:3px">DETTE / PIB \u00b7 10 ANS</div>';
      debtBody+=sparkSVG(debt.series,{stroke:dRatioCol,area:true,height:26});
      debtBody+='</div>';
    }
    html+=panelHTML({title:t('inv.country_debt','Dette souveraine'),accent:'var(--inv-warn)'},debtBody);
  }
  html+='</div>';

  // Related assets
  var assetsBody='';
  if(relatedAssets.length){
    assetsBody=renderWatchlistCompact(relatedAssets);
  } else {
    assetsBody='<div style="padding:24px;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">\u2014 '+escH(t('inv.country_no_assets','aucun actif suivi rattach\u00e9 \u00e0 ce pays'))+' \u2014</div>';
  }
  html+=panelHTML({title:t('inv.country_assets','Actifs expos\u00e9s')+' \u00b7 '+country.label,accent:'var(--inv-aia)',pad:0},assetsBody);

  // Related alerts
  var alertsBody=renderAlertsList(relatedAlerts);
  if(!relatedAlerts.length) alertsBody='<div style="padding:12px 0;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">'+t('inv.country_no_alerts','\u2014 pas d\'alertes actives \u2014')+'</div>';
  html+=panelHTML({title:t('inv.country_alerts','Alertes')+' \u00b7 '+country.label,accent:'var(--inv-risk-crit)'},alertsBody);

  html+='</div>';
  el.innerHTML=html;
}

// Compact watchlist table (reused in detail views)
function renderWatchlistCompact(assets){
  var cols='70px 1fr 90px 70px 70px 70px';
  var s='<div style="display:grid;grid-template-columns:'+cols+';gap:8px;padding:6px 10px;background:rgba(0,0,0,.2);font-size:8px;font-family:var(--inv-mono);letter-spacing:.12em;color:var(--inv-dim);text-transform:uppercase">';
  [t('inv.portfolio_col_ticker','Ticker'),t('inv.portfolio_col_name','Nom'),t('inv.watchlist_col_price','Prix'),t('inv.watchlist_col_var','Var. j'),t('inv.watchlist_col_7d','7 j'),t('inv.watchlist_col_geo','G\u00e9o')].forEach(function(h,i){
    s+='<span style="text-align:'+(i>=2?'right':'left')+'">'+escH(h)+'</span>';
  });
  s+='</div>';
  assets.forEach(function(a){
    var geoKnown=typeof a.geoScore==='number';
    var col=geoKnown?riskColor(a.geoScore):'var(--inv-dim)';var tcol=tickerColor(a.cls);
    s+='<div style="display:grid;grid-template-columns:'+cols+';gap:8px;padding:7px 10px;border-bottom:1px solid rgba(255,255,255,.04);cursor:pointer;align-items:center" data-action="asset" data-id="'+escH(a.ticker)+'">';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;font-weight:600;color:'+tcol+'">'+escH(a.ticker)+'</span>';
    s+='<span style="font-size:11px;color:var(--inv-text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(a.name)+'</span>';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;text-align:right;color:var(--inv-text);font-variant-numeric:tabular-nums">'+(typeof a.price==='number'?a.price.toFixed(2):'\u2014')+'</span>';
    s+='<span style="text-align:right">'+deltaHTML(a.chg)+'</span>';
    s+='<span style="text-align:right">'+deltaHTML(a.chg7d)+'</span>';
    s+='<span style="font-family:var(--inv-mono);font-size:11px;text-align:right;color:'+col+';font-variant-numeric:tabular-nums">'+(geoKnown?a.geoScore:'\u2014')+'</span>';
    s+='</div>';
  });
  // Defilement horizontal sur mobile (colonnes fixes), au lieu d'elargir la page
  return '<div class="inv-table-scroll"><div class="inv-table" style="min-width:480px">'+s+'</div></div>';
}

// ── Sector View ──
var _sectorDetailCache={};
var _assetDetailCache={};
function renderSectorView(el,sectorId){
  var sector=INV_SECTORS.find(function(s){return s.id===sectorId;});
  if(!sector){
    el.innerHTML='<div class="inv-placeholder">'+escH(t('inv.sector_unknown','Secteur inconnu'))+' : '+escH(sectorId||'')+'</div>';
    return;
  }
  var cached=_sectorDetailCache[sectorId];
  var relatedAssets=cached&&cached.assets?cached.assets.map(function(a){var dt=TICKER_MAP[a.ticker]||a.ticker;return{ticker:dt,name:a.name,cls:a.cls||'commodity',price:a.price!=null?a.price:null,ccy:a.ccy||'',chg:a.chg!=null?a.chg:null,chg7d:a.chg7d!=null?a.chg7d:null,spark:a.spark||[],expo:a.expo||[],sector:a.sector||sectorId,geoScore:typeof a.geoScore==='number'?a.geoScore:null};}):INV_ASSETS.filter(function(a){return a.sector===sector.id;});
  var relatedAlerts=cached&&cached.alerts?cached.alerts:INV_ALERTS.filter(function(a){return a.sector===sector.id;});
  // Exposition inconnue (null) : pays retiré du classement, pas compté 0 (audit I1)
  var ranking=(cached&&cached.country_ranking?cached.country_ranking.map(function(c){return{code:c.code,flag:c.flag,label:c.label,expo:typeof c.expo==='number'?c.expo:(typeof c.score==='number'?c.score:null)};}):INV_COUNTRIES.map(function(c){var v=(INV_HEATMAP[c.code]||{})[sector.id];return{code:c.code,flag:c.flag,label:c.label,expo:typeof v==='number'?v:null};})).filter(function(c){return c.expo!==null;}).sort(function(a,b){return b.expo-a.expo;});

  // Fetch live sector detail from API (async enrichment)
  if(!_sectorDetailCache[sectorId]){
    _guardedFetch('sector:'+sectorId,API+'/sector/'+encodeURIComponent(sectorId),30000,function(resp){
      _sectorDetailCache[sectorId]=resp.sector||resp;
    },function(){
      if(state.detail&&state.detail.type==='sector'&&state.detail.id===sectorId) renderView();
    });
  }

  var html='<div style="display:flex;flex-direction:column;gap:12px">';

  // Sector tabs
  html+='<div style="display:flex;gap:0;border-bottom:1px solid var(--inv-border);overflow:auto">';
  INV_SECTORS.forEach(function(s){
    var on=s.id===sector.id;
    html+='<div data-action="sector-switch" data-id="'+escH(s.id)+'" style="background:'+(on?cssAlpha(s.color,0.08):'transparent')+';border:0;color:'+(on?s.color:'var(--inv-dim)')+';padding:8px 14px;font-size:11px;font-family:var(--inv-mono);letter-spacing:.06em;border-bottom:'+(on?'2px solid '+s.color:'2px solid transparent')+';margin-bottom:-1px;cursor:pointer;white-space:nowrap;font-weight:'+(on?'600':'400')+';display:flex;align-items:center;gap:6px">';
    html+=tagHTML(s.short,s.color)+'<span>'+escH(s.label)+'</span></div>';
  });
  html+='</div>';

  // KPIs — enriched with API data when available
  var kpis=cached&&cached.kpis?cached.kpis:null;
  var avgTension=kpis&&typeof kpis.avg_exposure==='number'?Math.round(kpis.avg_exposure):(ranking.length?Math.round(ranking.reduce(function(s,c){return s+c.expo;},0)/ranking.length):'\u2014');
  var volatility=kpis&&kpis.volatility&&kpis.volatility!=='N/A'?kpis.volatility:null;
  html+='<div class="inv-tiles" style="display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--inv-border);border:1px solid var(--inv-border);border-radius:4px;overflow:hidden">';
  var nbAssets=kpis&&typeof kpis.nb_assets==='number'?kpis.nb_assets:relatedAssets.length;
  [{l:t('inv.sector_index','Indice secteur'),v:avgTension,sf:'/100'},{l:volatility?t('inv.asset_volatility','Volatilit\u00e9'):t('inv.sector_assets_count','Actifs suivis'),v:volatility||nbAssets,sf:''},{l:t('inv.sector_alerts_count','Alertes actives'),v:relatedAlerts.length,sf:''},{l:t('inv.sector_countries','Pays expos\u00e9s'),v:ranking.filter(function(c){return c.expo>0;}).length,sf:''}].forEach(function(k){
    html+='<div style="background:var(--inv-panel);padding:12px 14px"><div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:4px">'+escH(k.l)+'</div><div style="font-family:var(--inv-mono);font-size:22px;font-weight:500;color:var(--inv-text);font-variant-numeric:tabular-nums">'+k.v+'<span style="font-size:11px;color:var(--inv-dim)">'+escH(k.sf)+'</span></div></div>';
  });
  html+='</div>';

  // Ranking + Assets
  var gridCls=state.mode==='amateur'?'':'inv-grid-2';
  html+='<div class="'+gridCls+'">';
  // Country ranking
  var rkHtml='<div style="display:flex;flex-direction:column;gap:6px">';
  ranking.forEach(function(c,i){
    var col=riskColor(c.expo);
    rkHtml+='<div data-action="country" data-id="'+escH(c.code)+'" style="background:rgba(0,0,0,.2);border:1px solid var(--inv-border);border-left:2px solid '+col+';border-radius:3px;padding:8px 10px;display:grid;grid-template-columns:24px 90px 1fr 50px;gap:8px;align-items:center;cursor:pointer">';
    rkHtml+='<span style="font-family:var(--inv-mono);font-size:10px;color:var(--inv-dim)">#'+(i+1)+'</span>';
    rkHtml+='<span style="display:flex;gap:6px;align-items:center">'+countryBadgeHTML(c.flag)+'<span style="font-size:11px;color:var(--inv-text)">'+escH(c.label)+'</span></span>';
    rkHtml+=barHTML(c.expo,{color:col,height:4});
    rkHtml+='<span style="font-family:var(--inv-mono);font-size:12px;color:'+col+';font-variant-numeric:tabular-nums;text-align:right">'+c.expo+'</span>';
    rkHtml+='</div>';
  });
  rkHtml+='</div>';
  html+=panelHTML({title:t('inv.sector_ranking','Pays expos\u00e9s')+' \u00b7 '+sector.label,accent:sector.color},rkHtml);

  // Assets + Alerts
  html+='<div style="display:flex;flex-direction:column;gap:12px">';
  if(relatedAssets.length){
    html+=panelHTML({title:t('inv.sector_assets','Actifs du secteur')+' \u00b7 '+sector.label,accent:sector.color,pad:0},renderWatchlistCompact(relatedAssets));
  }
  var aBody=relatedAlerts.length?renderAlertsList(relatedAlerts):'<div style="padding:12px 0;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">'+t('inv.country_no_alerts','\u2014 pas d\'alertes actives \u2014')+'</div>';
  html+=panelHTML({title:t('inv.sector_alerts','Alertes du secteur'),accent:'var(--inv-risk-high)'},aBody);
  html+='</div></div>';

  html+='</div>';
  el.innerHTML=html;
}

// ── Asset View ──
/** Couleur de la pastille de sentiment d'un article (memes seuils que le backend). */
function sentimentColor(score){
  if(typeof score!=='number') return 'var(--inv-dim)';
  if(score>0.15) return 'var(--inv-up)';
  if(score>=0) return 'var(--inv-risk-mod)';
  if(score>=-0.15) return 'var(--inv-warn)';
  return 'var(--inv-down)';
}

/** Panneau presse de la fiche actif : memes articles que la barre de sentiment. */
function renderAssetPress(pressData,profile){
  var arts=pressData&&pressData.articles?pressData.articles:null;
  if(!arts&&profile&&profile.news) arts=profile.news;
  arts=arts||[];
  var terms=(pressData&&pressData.terms)||(profile&&profile.news_terms)||[];
  var n30=pressData&&typeof pressData.count_30d==='number'?pressData.count_30d:null;
  var nAll=pressData&&typeof pressData.count_total==='number'?pressData.count_total:arts.length;
  var body='<div style="display:flex;flex-direction:column">';
  if(arts.length){
    arts.forEach(function(n){
      body+='<a href="'+escH(safeUrl(n.link))+'" target="_blank" rel="noopener noreferrer" class="inv-press-item">';
      body+='<span class="inv-press-dot" style="background:'+sentimentColor(n.score)+'"></span>';
      body+='<span class="inv-press-main"><span class="inv-press-title">'+escH(n.title)+'</span>';
      body+='<span class="inv-press-meta">'+escH(n.source||'')+(n.pub_date?' · '+escH(String(n.pub_date).substring(0,10)):'');
      if(n.historical) body+=' · <span class="inv-press-hist">'+escH(t('inv.asset_press_historical','historique'))+'</span>';
      if(n.scored===false) body+=' · <span class="inv-press-hist">'+escH(t('inv.asset_unscored_one','non analysé'))+'</span>';
      body+='</span></span></a>';
    });
  } else if(!pressData&&profile===null){
    body+='<div class="inv-press-empty">'+escH(t('inv.loading','Chargement...'))+'</div>';
  } else {
    body+='<div class="inv-press-empty">'+escH(t('inv.asset_no_news','Aucun article pertinent trouvé pour cet actif'));
    if(terms.length) body+='<div style="margin-top:6px;font-size:10px">'+escH(t('inv.asset_press_terms','Termes recherchés'))+' : '+escH(terms.join(', '))+'</div>';
    body+='</div>';
  }
  body+='</div>';
  var badge=n30!==null?escH(n30+' · 30 '+t('inv.days_short','j')):'';
  if(nAll>arts.length) badge+=(badge?' · ':'')+escH(arts.length+'/'+nAll);
  return panelHTML({title:t('inv.asset_news','Presse'),accent:'var(--inv-accent)',badge:badge,pad:0},body);
}

// Explication du score d'exposition d'un actif (Investo-mètre, 20/12/2026) : pays comptés avec leur case pays × secteur
// et sa décomposition (référence structurelle × facteur de risque × facteur OMEGA), puis les autres pays rattachés, avec
// leur provenance, qui n'entrent pas dans le score.
function geoExposureExplainHTML(list,gx,score){
  var fx=function(v,d){return typeof v==='number'?Number(v).toFixed(d):'\u2014';};   // même écriture que le reste de la fiche
  var lab=function(ec){return escH(localizeCountry({code:ec.code,label:ec.label||ec.code}).label);};
  var head=function(txt){return '<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin:8px 0 5px">'+escH(txt)+'</div>';};
  var counted=list.filter(function(ec){return ec.counted;});
  var linked=list.filter(function(ec){return !ec.counted;});
  var h='';
  var secLabel=gx&&gx.sector_label?gx.sector_label:'';
  var nCells=gx&&typeof gx.counted_with_cell==='number'?gx.counted_with_cell:counted.length;
  h+='<div style="font-size:10px;line-height:1.5;color:var(--inv-text);margin-bottom:4px">';
  if(typeof score==='number'){
    h+=escH(t('inv.geo_explain_mean','Score = moyenne des cases \u00ab pays \u00d7 secteur \u00bb de la carte d\u2019exposition'))
      +(secLabel?' ('+escH(secLabel)+')':'')+', '+nCells+' '+escH(nCells>1?t('inv.geo_explain_countries','pays compt\u00e9s'):t('inv.geo_explain_country','pays compt\u00e9'))+'.';
  } else {
    h+=escH(t('inv.geo_explain_none','Pas de score : aucun pays compt\u00e9 n\u2019a de case dans la carte d\u2019exposition pour ce secteur.'));
  }
  h+='</div>';
  if(counted.length){
    h+=head(t('inv.geo_counted2','Pays compt\u00e9s (si\u00e8ge social et filiales)'));
    counted.forEach(function(ec){
      var c=ec.cell, line;
      if(c&&typeof c.base==='number'&&typeof c.risk_factor==='number'){
        line=fx(c.base,0)+' '+escH(t('inv.geo_ref','r\u00e9f.'))+' \u00d7 '+fx(c.risk_factor,3)+' ('+escH(t('inv.geo_risk','risque'))+' '+fx(ec.risk,1)+')'
          +(typeof c.omega_factor==='number'?' \u00d7 '+fx(c.omega_factor,2)+' (OMEGA)':'')+' = <b>'+fx(ec.sector_score,1)+'</b>';
      } else if(c&&typeof c.base==='number'){
        line=fx(c.base,0)+' '+escH(t('inv.geo_ref','r\u00e9f.'))+(typeof c.omega_factor==='number'&&c.omega_factor!==1?' \u00d7 '+fx(c.omega_factor,2)+' (OMEGA)':'')+' = <b>'+fx(ec.sector_score,1)+'</b> \u00b7 '+escH(t('inv.geo_static','risque pays non mesur\u00e9'));
      } else {
        line=escH(t('inv.geo_no_cell','pas de case pour ce secteur : non compt\u00e9'));
      }
      h+='<div data-action="country" data-id="'+escH(ec.code)+'" style="cursor:pointer;font-size:10px;font-family:var(--inv-mono);color:var(--inv-text);padding:3px 0;border-bottom:1px solid var(--inv-border)">'
        +countryBadgeHTML(ec.code)+' '+lab(ec)+' <span style="color:var(--inv-dim)">\u00b7 '+escH((ec.sources||[]).join(', '))+'</span><br>'
        +'<span style="color:var(--inv-dim)">'+line+'</span></div>';
    });
  }
  if(linked.length){
    h+=head(t('inv.geo_linked','Autres pays rattach\u00e9s (non compt\u00e9s)'));
    h+='<div style="display:flex;gap:5px;flex-wrap:wrap">';
    linked.forEach(function(ec){
      h+='<div data-action="country" data-id="'+escH(ec.code)+'" title="'+escH((ec.sources||[]).join(', '))+'" style="display:inline-flex;align-items:center;gap:5px;background:rgba(0,0,0,.25);border:1px solid var(--inv-border);border-radius:2px;padding:3px 7px;cursor:pointer;font-size:10px;font-family:var(--inv-mono);color:var(--inv-text)">'
        +countryBadgeHTML(ec.code)+'<span>'+lab(ec)+'</span><span style="font-size:9px;color:var(--inv-dim)">'+escH((ec.sources||[]).join(', '))+'</span></div>';
    });
    h+='</div>';
  } else {
    h+='<div style="font-size:9px;color:var(--inv-dim);margin-top:6px">'+escH(t('inv.geo_no_link2','Aucun autre pays rattach\u00e9 connu (maison m\u00e8re et actionnaires : Wikidata ; d\u00e9tenteurs : profil Yahoo ; 13F : SEC).'))+'</div>';
  }
  h+='<div style="font-size:9px;color:var(--inv-dim);margin-top:8px;line-height:1.4">'+escH(t('inv.geo_sub_note','Chaque pays compte une fois, quel que soit le nombre de filiales : leur taille n\u2019est pas connue. Filiales : les dix premi\u00e8res list\u00e9es par Wikidata.'))+'</div>';
  h+='<div style="font-size:9px;color:var(--inv-dim);margin-top:4px;line-height:1.4">'+escH(t('inv.geo_ref_note','La r\u00e9f\u00e9rence par pays et secteur est une valeur structurelle \u00e9crite dans le logiciel, pond\u00e9r\u00e9e par le risque pays mesur\u00e9 (0,6 + 0,4 \u00d7 risque/100) et par le niveau d\u2019OMEGA ; elle n\u2019est pas une mesure.'))+'</div>';
  return h;
}

function renderAssetView(el,ticker){
  var a=INV_ASSETS.find(function(x){return x.ticker===ticker;});
  if(!a){a=invResolveAsset(ticker);}
  if(!a){
    // Ticker decouvert (noeud graphe) non pre-recherche : stub minimal.
    // On ne bloque plus ici — les fetchs d'enrichissement ci-dessous
    // peuplent le prix + le secteur reels (depuis /api/asset).
    a={ticker:ticker,name:ticker,cls:'stock',price:null,ccy:'USD',chg:null,chg7d:null,spark:[],expo:[],sector:'other',geoScore:null};
  }

  // Async enrichment from API
  var apiTicker=TICKER_MAP_REV[ticker]||ticker;
  var cached=_assetDetailCache[apiTicker];
  var rerenderIfShown=function(){
    if(state.detail&&state.detail.type==='asset'&&state.detail.id===ticker) renderView();
  };
  if(!_assetDetailCache[apiTicker]){
    _guardedFetch('asset:'+apiTicker,API+'/asset/'+encodeURIComponent(apiTicker),45000,function(resp){
      _assetDetailCache[apiTicker]=resp.asset||resp;
    },rerenderIfShown);
  }
  // Async profile enrichment (yFinance fundamentals + Wikipedia)
  var profileKey='_profile_'+apiTicker;
  if(!_assetDetailCache[profileKey]){
    _guardedFetch('profile:'+apiTicker,'/economic/api/tickers/profile/'+encodeURIComponent(apiTicker),30000,function(prof){
      if(prof&&!prof.error) _assetDetailCache[profileKey]=prof;
    },rerenderIfShown);
  }
  var profile=typeof _assetDetailCache[profileKey]==='object'?_assetDetailCache[profileKey]:null;
  // Echec du profil : « indisponible » au lieu d'un chargement sans fin
  var profileLoading=!profile&&!!_inflight['profile:'+apiTicker];

  // Merge API data into asset if available
  if(cached){
    if(cached.price) a.price=cached.price;
    if(typeof cached.chg==='number') a.chg=cached.chg;
    // Score de la fiche, même absent (null) : c'est celui que l'explication décompose (avant : le score du tableau
    // restait affiché quand la fiche n'en calculait pas)
    if('geoScore' in cached) a.geoScore=cached.geoScore;
    if(cached.expo) a.expo=cached.expo;
    if(cached.sector && cached.sector!=='other') a.sector=cached.sector;
  }

  var sec=INV_SECTORS.find(function(s){return s.id===a.sector;});
  var tcol=tickerColor(a.cls);
  // Price history: prefer API OHLC history, then spark (closes only)
  var ohlcData=[];  // full OHLC for candlestick
  var long=[];      // closes only for fallback/metrics
  if(cached&&cached.history&&cached.history.length>5){
    ohlcData=cached.history;
    long=cached.history.map(function(h){return h.close;});
  } else if(a.spark&&a.spark.length>5){
    long=a.spark;
  }

  var html='<div style="display:flex;flex-direction:column;gap:12px">';

  // Header
  html+='<div style="background:var(--inv-panel);border:1px solid var(--inv-border);border-radius:4px;padding:14px">';
  html+='<div class="inv-stack" style="display:grid;grid-template-columns:1fr auto;gap:14px;align-items:center">';
  html+='<div>';
  html+='<div style="display:flex;align-items:baseline;gap:12px;margin-bottom:6px;flex-wrap:wrap">';
  html+='<span style="font-family:var(--inv-mono);font-size:22px;font-weight:600;color:'+tcol+';letter-spacing:.04em">'+escH(a.ticker)+'</span>';
  html+='<span style="font-size:16px;color:var(--inv-text)">'+escH(a.name)+'</span>';
  html+=tagHTML(a.cls.toUpperCase(),'var(--inv-dim)');
  if(sec) html+=tagHTML(sec.label,sec.color);
  html+='</div>';
  html+='<div style="display:flex;align-items:baseline;flex-wrap:wrap;gap:6px 12px">';
  html+='<span style="font-family:var(--inv-mono);font-size:30px;font-weight:500;color:var(--inv-text);font-variant-numeric:tabular-nums;line-height:1">'+(typeof a.price==='number'?a.price.toFixed(a.price<10?3:2):'\u2014')+'</span>';
  html+='<span style="font-family:var(--inv-mono);font-size:11px;color:var(--inv-dim)">'+escH(a.ccy)+'</span>';
  html+=deltaHTML(a.chg)+' <span style="font-family:var(--inv-mono);font-size:10px;color:var(--inv-dim)">'+escH(t('inv.period_7d','7j'))+'</span> '+deltaHTML(a.chg7d);
  html+='</div></div>';
  html+='<div style="display:flex;gap:8px">';
  html+='<button class="inv-btn-aia" data-action="watch-add-asset" data-ticker="'+escH(a.ticker)+'">'+t('inv.asset_watchlist_add','+ Watchlist')+'</button>';
  html+='<button class="inv-btn-ghost" data-action="reports">'+t('inv.asset_report_btn','G\u00e9n\u00e9rer rapport')+'</button>';
  html+='</div></div></div>';

  // ── Profile panel (Bloomberg-like fundamentals + Wikipedia) ──
  if(profile && profile.fundamentals){
    var f=profile.fundamentals;
    var profHtml='<div style="display:flex;flex-direction:column;gap:10px">';
    // Description + Wikipedia
    if(f.description){
      profHtml+='<div style="font-size:11px;line-height:1.5;color:var(--inv-text)">'+escH(f.description)+'</div>';
    }
    if(profile.wikipedia && profile.wikipedia.summary){
      profHtml+='<div style="font-size:10px;line-height:1.4;color:var(--inv-dim);border-left:2px solid var(--inv-border);padding-left:8px">'+escH(profile.wikipedia.summary)+'</div>';
      if(profile.wikipedia.url){
        profHtml+='<a href="'+escH(safeUrl(profile.wikipedia.url))+'" target="_blank" rel="noopener noreferrer" style="font-size:9px;color:var(--inv-accent);text-decoration:none;font-family:var(--inv-mono)">Wikipedia &rarr;</a>';
      }
    }
    // Fundamentals grid
    var fundItems=[];
    if(f.industry) fundItems.push({l:t('inv.country_industry','Industrie'),v:f.industry});
    if(f.country) fundItems.push({l:t('inv.scope_country','Pays'),v:f.country});
    if(f.market_cap) fundItems.push({l:t('inv.market_cap','Capitalisation'),v:f.market_cap>=1e12?(f.market_cap/1e12).toFixed(1)+'T':f.market_cap>=1e9?(f.market_cap/1e9).toFixed(1)+'B':f.market_cap>=1e6?(f.market_cap/1e6).toFixed(0)+'M':f.market_cap.toLocaleString()});
    if(f.pe_ratio) fundItems.push({l:'P/E',v:f.pe_ratio.toFixed(1)});
    if(f.forward_pe) fundItems.push({l:t('inv.fund_pe_fwd','PER pr\u00e9visionnel'),v:f.forward_pe.toFixed(1)});
    if(f.dividend_yield) fundItems.push({l:t('inv.dividend','Dividende'),v:(f.dividend_yield*100).toFixed(2)+'%'});
    if(f.beta) fundItems.push({l:'Beta',v:f.beta.toFixed(2)});
    if(f.employees) fundItems.push({l:t('inv.fund_employees','Employ\u00e9s'),v:f.employees.toLocaleString()});
    if(f.fifty_two_week_high) fundItems.push({l:t('inv.fund_high_52w','Plus haut 52 s'),v:f.fifty_two_week_high.toFixed(2)});
    if(f.fifty_two_week_low) fundItems.push({l:t('inv.fund_low_52w','Plus bas 52 s'),v:f.fifty_two_week_low.toFixed(2)});
    if(f.exchange) fundItems.push({l:t('inv.fund_exchange','Bourse'),v:f.exchange});
    if(fundItems.length){
      profHtml+='<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:6px">';
      fundItems.forEach(function(m){
        profHtml+='<div><div style="font-size:7px;font-family:var(--inv-mono);letter-spacing:.12em;color:var(--inv-dim);text-transform:uppercase">'+escH(m.l)+'</div>';
        profHtml+='<div style="font-family:var(--inv-mono);font-size:12px;color:var(--inv-text);font-variant-numeric:tabular-nums;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(String(m.v))+'</div></div>';
      });
      profHtml+='</div>';
    }
    if(f.website){
      profHtml+='<a href="'+escH(safeUrl(f.website))+'" target="_blank" rel="noopener noreferrer" style="font-size:9px;color:var(--inv-accent);text-decoration:none;font-family:var(--inv-mono)">'+escH(f.website)+' &rarr;</a>';
    }
    profHtml+='</div>';
    html+=panelHTML({title:t('inv.profile','Profil')+' '+(f.name||a.ticker),accent:'var(--inv-aia)',pad:12},profHtml);
  } else if(profileLoading){
    html+=panelHTML({title:t('inv.profile','Profil')+' '+a.ticker,accent:'var(--inv-aia)',pad:12},
      '<div style="display:flex;align-items:center;gap:8px;padding:12px 0;color:var(--inv-dim);font-family:var(--inv-mono);font-size:11px">'+
      '<div style="width:14px;height:14px;border:2px solid var(--inv-border);border-top-color:var(--inv-accent);border-radius:50%;animation:inv-spin .8s linear infinite"></div>'+
      t('inv.asset_loading_profile','Chargement du profil et des fondamentaux...')+
      '</div>');
  } else if(!profile){
    html+=panelHTML({title:t('inv.profile','Profil')+' '+a.ticker,accent:'var(--inv-aia)',pad:12},
      '<div style="padding:12px 0;color:var(--inv-dim);font-family:var(--inv-mono);font-size:11px">'+
      escH(t('inv.asset_profile_unavailable','Profil indisponible pour le moment.'))+'</div>');
  }

  // ── Price chart (full width) ──
  var chartTitle=ohlcData.length>5?t('inv.asset_candles_chart','Chandeliers \u00b7 90 j'):t('inv.asset_price_chart','Courbe prix \u00b7 90 j');
  var chartSVG=ohlcData.length>5?candlestickSVG(ohlcData,{height:220}):areaChartSVG(long,{height:200,stroke:a.chg7d>=0?'var(--inv-up)':'var(--inv-down)'});
  html+=panelHTML({title:chartTitle,accent:'var(--inv-accent)',pad:14},chartSVG);

  // ── GeoScore + Causal Graph 3D (side by side) ──
  // Fetch causal graph async
  var cgKey='_causalgraph_'+apiTicker;
  var cg=_assetDetailCache[cgKey];
  if(cg===undefined){
    _assetDetailCache[cgKey]='loading';
    fetch(API+'/causal-graph/'+encodeURIComponent(apiTicker))
      .then(function(r){return r.ok?r.json():null;})
      .then(function(d){
        _assetDetailCache[cgKey]=d&&d.success?d:null;
        if(state.detail&&state.detail.type==='asset'&&state.detail.id===ticker) renderView();
      })
      .catch(function(){_assetDetailCache[cgKey]=null;});
  }

  var gridClsCG=state.mode==='amateur'?'':'inv-grid-1-25';
  html+='<div class="'+gridClsCG+'">';

  // Left: GeoScore compact
  var geoBody='<div style="text-align:center;margin-bottom:8px">'+riskGaugeSVG(a.geoScore,{size:130,label:'EXPOSITION'})+'</div>';
  var expoCountries=cached&&cached.exposed_countries?cached.exposed_countries:null;
  var gx=cached&&cached.geo_explain?cached.geo_explain:null;
  if(expoCountries&&expoCountries.length){
    geoBody+=geoExposureExplainHTML(expoCountries,gx,a.geoScore);
  } else if(a.expo&&a.expo.length){
    geoBody+='<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:6px">'+t('inv.asset_geo_exposure','Pays d\'exposition')+'</div>';
    geoBody+='<div style="display:flex;gap:5px;flex-wrap:wrap">';
    a.expo.forEach(function(code){
      var c=INV_COUNTRIES.find(function(x){return x.code===code;});
      var borderCol=c?riskColor(c.risk):'var(--inv-dim)';
      geoBody+='<div data-action="country" data-id="'+escH(code)+'" style="display:inline-flex;align-items:center;gap:5px;background:rgba(0,0,0,.25);border:1px solid var(--inv-border);border-left:2px solid '+borderCol+';border-radius:2px;padding:3px 7px;cursor:pointer;font-size:10px;font-family:var(--inv-mono);color:var(--inv-text)">';
      geoBody+=countryBadgeHTML(code)+'<span>'+escH(localizeCountry({code:code,label:c?c.label:code}).label)+'</span></div>';
    });
    geoBody+='</div>';
  } else if(a.cls==='stock'||a.cls==='etf'){
    geoBody+='<div style="font-size:10px;color:var(--inv-dim);font-family:var(--inv-mono)">'+escH(t('inv.asset_expo_pending','Pays d\u2019exposition en cours de classification (profil Yahoo)'))+'</div>';
  }
  html+=panelHTML({title:t('inv.asset_geo_link','Lien g\u00e9opolitique'),accent:'var(--inv-aia)',pad:12},geoBody);

  // Right: Causal Graph 3D
  if(cg==='loading'){
    html+=panelHTML({title:t('inv.causal_intelligence','Intelligence Causale'),accent:'#e040fb',pad:12},
      '<div style="display:flex;align-items:center;justify-content:center;height:320px;color:var(--inv-dim);font-family:var(--inv-mono);font-size:11px">'+
      '<div style="width:14px;height:14px;border:2px solid var(--inv-border);border-top-color:#e040fb;border-radius:50%;animation:inv-spin .8s linear infinite;margin-right:8px"></div>'+
      t('inv.causal_loading','Construction du graphe causal...')+
      '</div>');
  } else if(cg&&cg.nodes&&cg.nodes.length>0){
    var cgBadge=cg.nodes.length+' '+escH(t('inv.causal_nodes','n\u0153uds'));
    if(cg.tension_summary&&cg.tension_summary.negative_events>0){
      cgBadge+=' \u00b7 <span style="color:#ff1744">'+cg.tension_summary.negative_events+' '+escH(t('inv.causal_alerts','alertes'))+'</span>';
    }
    html+=panelHTML({title:t('inv.causal_intelligence','Intelligence Causale'),accent:'#e040fb',badge:cgBadge,pad:0},
      '<div id="inv-causal-3d" style="height:360px;border-radius:6px;overflow:hidden;background:rgba(0,0,0,.3)"></div>'+
      '<div style="display:flex;flex-wrap:wrap;gap:4px 10px;padding:6px 10px;font-family:var(--inv-mono);font-size:8px;letter-spacing:.08em;color:var(--inv-dim)">'+
      '<span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#e040fb;margin-right:3px;vertical-align:middle"></span>'+escH(t('inv.legend_causal','Causal'))+'</span>'+
      '<span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#4fc3f7;margin-right:3px;vertical-align:middle"></span>'+escH(t('inv.legend_actor','Acteur'))+'</span>'+
      '<span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#ffb300;margin-right:3px;vertical-align:middle"></span>'+escH(t('inv.legend_material','Mat\u00e9riau'))+'</span>'+
      '<span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#ff4d2e;margin-right:3px;vertical-align:middle"></span>'+escH(t('inv.legend_event','\u00c9v\u00e9nement'))+'</span>'+
      '<span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#42a5f5;margin-right:3px;vertical-align:middle"></span>'+escH(t('inv.legend_country','Pays'))+'</span>'+
      '</div>');
  } else {
    html+=panelHTML({title:t('inv.causal_intelligence','Intelligence Causale'),accent:'#e040fb',pad:12},
      '<div style="display:flex;align-items:center;justify-content:center;height:200px;color:var(--inv-dim);font-family:var(--inv-mono);font-size:11px">'+
      t('inv.causal_no_data','Graphe causal non disponible pour ce ticker')+
      '</div>');
  }
  html+='</div>';

  // ── Supply Chain panel ──
  var sc=_assetDetailCache['_supplychain_'+apiTicker];
  if(sc===undefined){
    _assetDetailCache['_supplychain_'+apiTicker]='loading';
    fetch(API+'/supply-chain/'+encodeURIComponent(apiTicker))
      .then(function(r){return r.ok?r.json():null;})
      .then(function(d){
        _assetDetailCache['_supplychain_'+apiTicker]=d&&d.success?d:null;
        if(state.detail&&state.detail.type==='asset'&&state.detail.id===ticker) renderView();
      })
      .catch(function(){_assetDetailCache['_supplychain_'+apiTicker]=null;});
  }
  if(sc==='loading'){
    html+=panelHTML({title:t('inv.supply_chain','Cha\u00eene d\'approvisionnement'),accent:'var(--inv-warn)',pad:12},
      '<div style="display:flex;align-items:center;gap:8px;padding:12px 0;color:var(--inv-dim);font-family:var(--inv-mono);font-size:11px">'+
      '<div style="width:14px;height:14px;border:2px solid var(--inv-border);border-top-color:var(--inv-warn);border-radius:50%;animation:inv-spin .8s linear infinite"></div>'+
      t('inv.supply_chain_loading','Chargement de la cha\u00eene d\'approvisionnement...')+
      '</div>');
  } else if(sc&&sc.nodes&&sc.nodes.length>0){
    var scBody=supplyChainSVG(sc,{highlight:ticker});
    // LSI mini-gauge
    if(sc.lsi&&typeof sc.lsi.score==='number'){
      var lsiCol=riskColor(sc.lsi.score);
      scBody+='<div style="display:flex;align-items:center;gap:8px;margin-top:8px;padding:6px 10px;background:rgba(0,0,0,.2);border-radius:4px;font-family:var(--inv-mono);font-size:10px">';
      scBody+='<span style="color:var(--inv-dim)">LSI</span>';
      scBody+='<div style="flex:1;height:4px;background:rgba(255,255,255,.06);border-radius:2px"><div style="width:'+Math.min(100,sc.lsi.score)+'%;height:100%;background:'+lsiCol+';border-radius:2px"></div></div>';
      scBody+='<span style="color:'+lsiCol+'">'+sc.lsi.score+'</span>';
      scBody+='<span style="color:var(--inv-dim)">'+escH(sc.lsi.level)+'</span>';
      scBody+='</div>';
    }
    // Tension du fret conteneurs (indice maison : reroutage AIS, armateurs, ports), en écarts-types
    if(sc.freight&&typeof sc.freight.z==='number'){
      var fz=sc.freight.z, fCol=fz>=2?'#ef4444':fz>=1?'#f97316':fz<=-1?'#22c55e':'#94a3b8';
      scBody+='<div style="display:flex;align-items:center;gap:8px;margin-top:4px;padding:6px 10px;background:rgba(0,0,0,.2);border-radius:4px;font-family:var(--inv-mono);font-size:10px">';
      scBody+='<span style="color:var(--inv-dim)">'+escH(t('inv.freight_tension','Fret conteneurs'))+'</span>';
      scBody+='<span style="color:'+fCol+'">'+(fz>0?'+':'')+fz.toFixed(1)+'\u03c3</span>';
      scBody+='<span style="color:var(--inv-dim)">'+escH(sc.freight.level||'')+'</span>';
      if(typeof sc.freight.cape_share==='number'){
        scBody+='<span style="color:var(--inv-dim)">'+escH(t('inv.freight_cape','via le Cap'))+' '+Math.round(sc.freight.cape_share*100)+'%</span>';
      }
      scBody+='</div>';
    }
    // Tension badges per material
    if(sc.tensions){
      scBody+='<div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px">';
      Object.keys(sc.tensions).forEach(function(mat){
        var t_=sc.tensions[mat];
        var rs=t_.risk_score||50;
        var col=riskColor(rs);
        scBody+='<span style="display:inline-flex;align-items:center;gap:4px;padding:2px 7px;background:rgba(0,0,0,.25);border:1px solid var(--inv-border);border-left:2px solid '+col+';border-radius:2px;font-family:var(--inv-mono);font-size:9px;color:var(--inv-text)">';
        scBody+=escH(mat)+'<span style="color:'+col+'">'+rs+'</span></span>';
      });
      scBody+='</div>';
    }
    // Co-occurrences RSS
    if(sc.cooccurrences&&sc.cooccurrences.length>0){
      scBody+='<div style="margin-top:10px;border-top:1px solid var(--inv-border);padding-top:8px">';
      scBody+='<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:6px">'+t('inv.cooccurrences','Co-mentions presse')+'<span style="margin-left:6px;color:var(--inv-text)">'+sc.cooccurrences.length+'</span></div>';
      sc.cooccurrences.slice(0,6).forEach(function(co){
        var sCol=co.roberta!==null&&co.roberta!==undefined?(co.roberta>=0.6?'var(--inv-up)':co.roberta<=0.4?'var(--inv-down)':'var(--inv-dim)'):'var(--inv-dim)';
        scBody+='<div style="display:flex;gap:6px;align-items:baseline;margin-bottom:3px;font-family:var(--inv-mono);font-size:9px;line-height:1.35">';
        scBody+='<span style="color:var(--inv-dim);flex-shrink:0">'+escH(co.date||'')+'</span>';
        scBody+='<span style="flex:1;color:var(--inv-text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(co.title||'')+'</span>';
        scBody+='<span style="flex-shrink:0;display:inline-flex;gap:3px">';
        co.actors.forEach(function(a_){scBody+='<span style="padding:0 3px;background:rgba(255,255,255,.06);border-radius:2px;color:'+sCol+'">'+escH(a_)+'</span>';});
        scBody+='</span></div>';
      });
      scBody+='</div>';
    }
    // Chaines causales Boyer
    if(sc.causal_chains&&sc.causal_chains.length>0){
      scBody+='<div style="margin-top:10px;border-top:1px solid var(--inv-border);padding-top:8px">';
      scBody+='<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:6px">'+t('inv.causal_chains','M\u00e9canismes causaux')+'<span style="margin-left:6px;color:var(--inv-text)">'+sc.causal_chains.length+'</span></div>';
      sc.causal_chains.slice(0,5).forEach(function(ch){
        var relBadge=ch.relevance==='material'?'var(--inv-warn)':ch.relevance==='crisis'?'var(--inv-down)':'var(--inv-dim)';
        scBody+='<div style="margin-bottom:5px;padding:4px 8px;background:rgba(0,0,0,.2);border-left:2px solid '+relBadge+';border-radius:2px;font-family:var(--inv-mono);font-size:9px;line-height:1.4">';
        scBody+='<div style="color:var(--inv-text)">'+escH(ch.cause)+' <span style="color:var(--inv-dim)">\u2192</span> '+escH(ch.effect)+'</div>';
        if(ch.mechanism)scBody+='<div style="color:var(--inv-dim);font-size:8px;margin-top:1px">'+escH(ch.mechanism)+'</div>';
        scBody+='<div style="display:flex;gap:6px;margin-top:2px">';
        scBody+='<span style="color:var(--inv-dim)">'+escH(ch.match_term||'')+'</span>';
        scBody+='<span style="color:'+relBadge+'">'+Math.round((ch.confidence||0)*100)+'%</span>';
        scBody+='</div></div>';
      });
      scBody+='</div>';
    }
    var scTitle=sc.wiki_only?t('inv.corporate_graph','Structure corporative'):t('inv.supply_chain','Cha\u00eene d\'approvisionnement');
    var scBadge=(sc.nodes.length+(sc.wiki_only&&sc.sector_peers?sc.sector_peers.length:0))+' '+t('inv.actors','acteurs');
    if(sc.cooccurrences&&sc.cooccurrences.length)scBadge+=' \u00b7 '+sc.cooccurrences.length+' '+t('inv.mentions','mentions');
    scBadge=escH(scBadge);
    html+=panelHTML({title:scTitle,accent:sc.wiki_only?'var(--inv-accent)':'var(--inv-warn)',badge:scBadge,pad:8},scBody);
  }

  // Metrics + Sentiment + News
  html+='<div class="inv-grid-auto">';
  // Market metrics — use API history for high/low when available
  // Sans historique : « — » (et non prix x 1,15 / x 0,82, des valeurs inventees)
  var histHigh='\u2014',histLow='\u2014';
  if(long&&long.length>5){
    var prices=long.filter(function(v){return typeof v==='number'&&v>0;});
    if(prices.length){histHigh=Math.max.apply(null,prices).toFixed(2);histLow=Math.min.apply(null,prices).toFixed(2);}
  }
  var chg7dVal=cached&&typeof cached.chg7d==='number'?cached.chg7d+'%':a.chg7d?a.chg7d+'%':'—';
  var metricsBody='<div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">';
  [{l:t('inv.asset_geo_score','Score g\u00e9o'),v:typeof a.geoScore==='number'?a.geoScore+'/100':'\u2014'},{l:t('inv.asset_sector','Secteur'),v:sec?sec.label:'—'},{l:t('inv.asset_chg7d','\u03947j'),v:chg7dVal},{l:t('inv.asset_chg_day','\u0394 jour'),v:typeof a.chg==='number'?a.chg.toFixed(2)+'%':'—'},{l:t('inv.asset_high_52w','Plus haut (hist)'),v:histHigh},{l:t('inv.asset_low_52w','Plus bas (hist)'),v:histLow}].forEach(function(m){
    metricsBody+='<div><div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase">'+escH(m.l)+'</div>';
    metricsBody+='<div style="font-family:var(--inv-mono);font-size:13px;color:var(--inv-text);font-variant-numeric:tabular-nums">'+escH(m.v)+'</div></div>';
  });
  metricsBody+='</div>';
  html+=panelHTML({title:t('inv.asset_metrics','M\u00e9triques march\u00e9'),accent:'var(--inv-accent)',pad:12},metricsBody);

  // Sentiment — calcule sur les MEMES articles que le panneau presse (moteur unique)
  var snt=cached&&cached.sentiment?cached.sentiment:null;
  var pressData=cached&&cached.press?cached.press:null;
  var sPo=snt?snt.positive:0,sNp=snt?snt.neutral_positive:0,sNn=snt?snt.neutral_negative:0,sNe=snt?snt.negative:0;
  var sArt=snt?snt.articles_count:0,sSoc=snt&&snt.social_count?snt.social_count:0,sSrc=snt?snt.sources_count:0;
  var sTotal=sArt+sSoc;
  var sWindow=snt&&snt.window_days?snt.window_days+' '+t('inv.days_short','j'):t('inv.asset_press_all_time','historique');
  var sentBody='<div style="display:flex;flex-direction:column;gap:8px">';
  sentBody+='<div><div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:4px">'+escH(t('inv.asset_sentiment_label_short','Sentiment presse / social'))+' · '+escH(sWindow)+'</div>';
  if(snt&&sTotal>0){
    sentBody+='<div style="display:flex;height:8px;border-radius:2px;overflow:hidden;background:rgba(255,255,255,.04)">';
    sentBody+='<div style="width:'+sPo+'%;background:var(--inv-up)"></div><div style="width:'+sNp+'%;background:var(--inv-risk-mod)"></div><div style="width:'+sNn+'%;background:var(--inv-warn)"></div><div style="width:'+sNe+'%;background:var(--inv-down)"></div></div>';
    sentBody+='<div style="display:flex;justify-content:space-between;font-family:var(--inv-mono);font-size:9px;color:var(--inv-dim);margin-top:4px">';
    sentBody+='<span style="color:var(--inv-up)">'+sPo+'% '+t('inv.asset_sentiment_pos','pos')+'</span><span style="color:var(--inv-risk-mod)">'+sNp+'% '+t('inv.asset_sentiment_neup','neu+')+'</span><span style="color:var(--inv-warn)">'+sNn+'% '+t('inv.asset_sentiment_neun','neu−')+'</span><span style="color:var(--inv-down)">'+sNe+'% '+t('inv.asset_sentiment_neg','nég')+'</span></div></div>';
    sentBody+='<div><div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.1em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:4px">'+t('inv.asset_sources','Sources couvertes')+'</div>';
    var srcDetail=sArt+' '+t('inv.asset_articles','articles');
    if(sSoc>0) srcDetail+=' + '+sSoc+' '+t('inv.asset_social_posts','posts sociaux');
    srcDetail+=' · '+sSrc+' '+t('inv.insight_sources','sources');
    if(snt.unscored_count>0) srcDetail+=' · '+snt.unscored_count+' '+t('inv.asset_unscored','non analysés');
    sentBody+='<div style="font-family:var(--inv-mono);font-size:11px;color:var(--inv-text)">'+escH(srcDetail)+'</div></div>';
  } else if(snt&&snt.unscored_count>0){
    sentBody+='<div style="font-family:var(--inv-mono);font-size:11px;color:var(--inv-dim);padding:8px 0">'+escH(t('inv.asset_all_unscored','Articles et posts trouvés mais pas encore analysés'))+' : '+snt.unscored_count+'</div>';
  } else {
    sentBody+='<div style="font-family:var(--inv-mono);font-size:11px;color:var(--inv-dim);padding:8px 0">'+t('inv.asset_no_sentiment','Pas assez de données RSS pour cet actif')+'</div>';
  }
  sentBody+='</div>';
  html+=panelHTML({title:t('inv.asset_sentiment','Sentiment & signaux'),accent:'var(--inv-warn)',pad:12},sentBody);

  // Actifs comparables (API)
  var peersFromApi=cached&&cached.peers&&cached.peers.length?cached.peers:null;
  var alertsFromApi=cached&&cached.alerts&&cached.alerts.length?cached.alerts:null;
  if(peersFromApi){
    var peersBody='<div style="display:flex;flex-direction:column">';
    peersFromApi.forEach(function(p){
      var dt=TICKER_MAP[p.ticker]||p.ticker;
      var pChg=typeof p.chg==='number'?p.chg:null;
      var pCol=pChg===null?'var(--inv-dim)':(pChg>=0?'var(--inv-up)':'var(--inv-down)');
      peersBody+='<div data-action="asset" data-id="'+escH(dt)+'" style="padding:8px 12px;border-bottom:1px solid rgba(255,255,255,.04);display:grid;grid-template-columns:70px 1fr 80px 60px;gap:8px;align-items:center;cursor:pointer">';
      peersBody+='<span style="font-family:var(--inv-mono);font-size:11px;font-weight:600;color:var(--inv-accent)">'+escH(dt)+'</span>';
      peersBody+='<span style="font-size:10px;color:var(--inv-dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(p.name||dt)+'</span>';
      peersBody+='<span style="font-family:var(--inv-mono);font-size:12px;color:var(--inv-text);text-align:right;font-variant-numeric:tabular-nums">'+(typeof p.price==='number'?p.price.toFixed(2):'—')+'</span>';
      peersBody+='<span style="font-family:var(--inv-mono);font-size:11px;color:'+pCol+';text-align:right">'+(pChg===null?'—':(pChg>=0?'+':'')+pChg.toFixed(2)+'%')+'</span>';
      peersBody+='</div>';
    });
    peersBody+='</div>';
    html+=panelHTML({title:t('inv.asset_peers','Actifs comparables')+' · '+(sec?sec.label:''),accent:sec?sec.color:'var(--inv-accent)',pad:0},peersBody);
  }
  html+='</div>';

  // Presse : TOUJOURS affichee (auparavant masquee des qu'il existait des pairs)
  html+=renderAssetPress(pressData,profile);

  // API alerts for this asset's sector
  if(alertsFromApi&&alertsFromApi.length){
    html+=panelHTML({title:t('inv.sector_alerts','Alertes du secteur'),accent:'var(--inv-risk-high)'},renderAlertsList(alertsFromApi));
  }

  html+='</div>';

  // Destroy previous causal graph before re-render
  _destroyCausalGraph();

  el.innerHTML=html;

  // Post-render: graphe 3D, bibliotheques chargees a la demande (fiche actif seulement)
  if(cg&&cg.nodes&&cg.nodes.length>0){
    ensureGraphLibs().then(function(){
      var wrap=document.getElementById('inv-causal-3d');
      if(wrap&&state.detail&&state.detail.type==='asset'&&state.detail.id===ticker) renderCausalGraph3D(wrap,cg);
    }).catch(function(){
      var wrap=document.getElementById('inv-causal-3d');
      if(wrap) wrap.innerHTML='<div class="inv-press-empty">'+escH(t('inv.causal_no_data','Graphe causal non disponible pour ce ticker'))+'</div>';
    });
  }
}

/** three.js + 3d-force-graph (~1,4 Mo) : charges seulement a l'ouverture d'une fiche
 *  actif, au lieu de bloquer chaque visite de l'Investo-Meter. */
var _graphLibsPromise=null;
var GRAPH_LIBS=[
  'https://unpkg.com/three@0.160.0/build/three.min.js',
  'https://unpkg.com/3d-force-graph@1.73.4/dist/3d-force-graph.min.js'
];
function ensureGraphLibs(){
  if(typeof ForceGraph3D!=='undefined'&&typeof THREE!=='undefined') return Promise.resolve();
  if(_graphLibsPromise) return _graphLibsPromise;
  function load(src){
    return new Promise(function(resolve,reject){
      var sc=document.createElement('script');
      sc.src=src;sc.async=false;
      sc.onload=resolve;
      sc.onerror=function(){reject(new Error('script '+src));};
      document.head.appendChild(sc);
    });
  }
  // three.js d'abord : 3d-force-graph s'appuie sur la meme instance
  _graphLibsPromise=GRAPH_LIBS.reduce(function(p,src){return p.then(function(){return load(src);});},Promise.resolve())
    .catch(function(e){_graphLibsPromise=null;throw e;});
  return _graphLibsPromise;
}

// ── Alerts Center View ──
var _alertsSevFilter='all',_alertsSectorFilter='all';

function renderAlertsView(el){
  var filtered=INV_ALERTS.filter(function(a){
    return(_alertsSevFilter==='all'||a.severity===_alertsSevFilter)&&(_alertsSectorFilter==='all'||a.sector===_alertsSectorFilter);
  });
  var counts={critical:0,high:0,moderate:0,low:0};
  INV_ALERTS.forEach(function(a){if(counts[a.severity]!=null) counts[a.severity]++;});

  var html='<div style="display:flex;flex-direction:column;gap:12px">';

  // Severity KPIs
  html+='<div class="inv-tiles" style="display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--inv-border);border:1px solid var(--inv-border);border-radius:4px;overflow:hidden">';
  [{l:t('inv.alerts_sev_critical','Critiques'),v:counts.critical,color:'var(--inv-risk-crit)',level:'critical'},{l:t('inv.alerts_sev_high','\u00c9lev\u00e9es'),v:counts.high,color:'var(--inv-risk-high)',level:'high'},{l:t('inv.alerts_sev_moderate','Mod\u00e9r\u00e9es'),v:counts.moderate,color:'var(--inv-risk-mod)',level:'moderate'},{l:t('inv.alerts_sev_low','Faibles'),v:counts.low,color:'var(--inv-risk-low)',level:'low'}].forEach(function(k){
    var on=_alertsSevFilter===k.level;
    html+='<div data-action="alert-sev-filter" data-level="'+escH(k.level)+'" aria-pressed="'+on+'" style="background:'+(on?cssAlpha(k.color,0.1):'var(--inv-panel)')+';padding:12px 14px;cursor:pointer;border-top:'+(on?'2px solid '+k.color:'2px solid transparent')+'">';
    html+='<div style="font-size:8px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-dim);text-transform:uppercase;margin-bottom:4px">'+escH(k.l)+'</div>';
    html+='<div style="font-family:var(--inv-mono);font-size:28px;font-weight:500;color:'+k.color+';font-variant-numeric:tabular-nums">'+k.v+'</div></div>';
  });
  html+='</div>';

  // Sector filter
  html+='<div style="background:var(--inv-panel);border:1px solid var(--inv-border);border-radius:4px;padding:10px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">';
  html+=segmentedHTML(_alertsSevFilter,[{value:'all',label:t('inv.alerts_all','toutes')},{value:'critical',label:t('inv.alerts_sev_critical','critiques').toLowerCase()},{value:'high',label:t('inv.alerts_sev_high','\u00e9lev\u00e9es').toLowerCase()},{value:'moderate',label:t('inv.alerts_sev_moderate','mod\u00e9r\u00e9es').toLowerCase()},{value:'low',label:t('inv.alerts_sev_low','faibles').toLowerCase()}],'alert-sev');
  html+=segmentedHTML(_alertsSectorFilter,[{value:'all',label:t('inv.alerts_all_sectors','tous secteurs')}].concat(INV_SECTORS.map(function(s){return{value:s.id,label:s.short};})),'alert-sec');
  html+='<span style="flex:1"></span><span style="font-size:10px;font-family:var(--inv-mono);color:var(--inv-dim)">'+filtered.length+' / '+INV_ALERTS.length+' '+t('inv.alerts_count','alertes')+'</span>';
  html+='</div>';
  // Fraîcheur : cache vide = calcul pas encore passé ; sinon l'heure du dernier calcul (la source peut être vieille d'une heure)
  var _am=INV_ALERTS_META||{};
  var _amText=_am.warming?t('inv.alerts_warming','Alertes en cours de calcul côté serveur : une liste vide ne veut pas dire « aucune alerte ».')
    :(_am.computed_at?t('inv.alerts_computed','Calculées le')+' '+new Date(_am.computed_at).toLocaleString():'');
  if(_amText) html+='<div style="font-size:10px;font-family:var(--inv-mono);color:'+(_am.warming?'var(--inv-risk-high)':'var(--inv-dim)')+'" role="status">'+escH(_amText)+'</div>';

  // Alert list
  var listBody=filtered.length?renderAlertsList(filtered):'<div style="padding:30px;text-align:center;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">\u2014 '+escH(t('inv.alerts_no_match','aucune alerte ne correspond aux filtres'))+' \u2014</div>';
  html+=panelHTML({title:t('inv.alerts_flux','Flux d\'alertes'),accent:'var(--inv-risk-crit)'},listBody);

  html+='</div>';
  el.innerHTML=html;
}

// ── Reports View ──
var _selectedReportId=null;
var _reportHtmlCache={};   // id → HTML assaini des rapports Beat
var _reportFlash=null;     // {type:'error'|'ok', text}

function reportTitle(r){
  var labels={general:t('inv.report_general','Briefing global'),sector:t('inv.report_sector','Analyse sectorielle'),country:t('inv.report_country','Risque pays')};
  var title=r.title||labels[r.topic]||r.topic||r.id;
  if(!r.title&&r.sector) title+=' · '+sectorLabel(r.sector);
  if(!r.title&&r.country) title+=' · '+countryLabel(r.country);
  return title;
}

function renderReportsView(el){
  if(INV_REPORTS.length&&!INV_REPORTS.some(function(r){return r.id===_selectedReportId;})) _selectedReportId=INV_REPORTS[0].id;
  var open=INV_REPORTS.find(function(r){return r.id===_selectedReportId;})||null;

  var html='<div style="display:flex;flex-direction:column;gap:12px">';

  // Header
  var modelLabel=open&&open.model&&open.model!=='unknown'?open.model:null;
  html+='<div style="background:linear-gradient(180deg,'+cssAlpha('var(--inv-aia)',0.08)+',var(--inv-panel));border:1px solid var(--inv-border);border-left:2px solid var(--inv-aia);border-radius:4px;padding:12px">';
  html+='<div style="display:flex;flex-direction:column;gap:8px">';
  html+='<div style="font-size:9px;font-family:var(--inv-mono);letter-spacing:.14em;color:var(--inv-aia);text-transform:uppercase">'+escH(t('inv.btn_reports','Briefings IA'))+(modelLabel?' · '+escH(modelLabel):'')+'</div>';
  html+='<div style="font-size:13px;color:var(--inv-text);margin-bottom:4px">'+t('inv.reports_ia_desc','Rapports structurés générés à partir des données agrégées GeopolAnalytics.')+'</div>';
  // Report type cards : cible (secteur / pays) choisie ici, et non plus deduite d'une fiche ouverte
  var sectorOpts=INV_SECTORS.map(function(x){return '<option value="'+escH(x.id)+'">'+escH(x.label)+'</option>';}).join('');
  var countryOpts=INV_COUNTRIES.slice().sort(function(a,b){return a.label.localeCompare(b.label);}).map(function(c){return '<option value="'+escH(c.code)+'">'+escH(c.label)+'</option>';}).join('');
  var reportTypes=[
    {topic:'general',icon:'\u{1F310}',label:t('inv.report_general','Briefing global'),desc:t('inv.report_general_desc','Risques, matières premières, signaux'),select:''},
    {topic:'sector',icon:'\u{1F4CA}',label:t('inv.report_sector','Analyse sectorielle'),desc:t('inv.report_sector_desc','Un secteur en profondeur'),select:'<select class="inv-report-target" id="invReportSector" aria-label="'+escH(t('inv.report_sector','Analyse sectorielle'))+'">'+sectorOpts+'</select>'},
    {topic:'country',icon:'\u{1F3F3}',label:t('inv.report_country','Risque pays'),desc:t('inv.report_country_desc','Fiche pays détaillée'),select:'<select class="inv-report-target" id="invReportCountry" aria-label="'+escH(t('inv.report_country','Risque pays'))+'">'+countryOpts+'</select>'}
  ];
  html+='<div style="display:flex;gap:8px;flex-wrap:wrap">';
  reportTypes.forEach(function(rt){
    html+='<div style="flex:1;min-width:180px;background:rgba(0,0,0,.2);border:1px solid var(--inv-border);border-radius:6px;padding:10px 12px;display:flex;flex-direction:column;gap:6px">';
    html+='<div style="font-size:12px;font-weight:500;color:var(--inv-text)">'+rt.icon+' '+escH(rt.label)+'</div>';
    html+='<div style="font-size:10px;color:var(--inv-dim);line-height:1.4">'+escH(rt.desc)+'</div>';
    html+=rt.select;
    html+='<div style="display:flex;gap:4px;margin-top:auto">';
    html+='<button type="button" class="inv-report-gen inv-report-gen-fr" data-action="generate-report" data-topic="'+rt.topic+'" data-lang="fr">\u{1F1EB}\u{1F1F7} FR</button>';
    html+='<button type="button" class="inv-report-gen inv-report-gen-en" data-action="generate-report" data-topic="'+rt.topic+'" data-lang="en">\u{1F1EC}\u{1F1E7} EN</button>';
    html+='</div></div>';
  });
  html+='</div>';
  if(_reportFlash){
    html+='<div role="status" class="inv-report-flash inv-report-flash-'+_reportFlash.type+'">'+escH(_reportFlash.text)+'</div>';
  }
  html+='</div></div>';

  // List + reader
  html+='<div class="inv-grid-reports">';

  // History list
  var listHtml='<div style="display:flex;flex-direction:column">';
  if(!INV_REPORTS.length){
    listHtml+='<div style="padding:14px;color:var(--inv-dim);font-size:11px;font-family:var(--inv-mono)">'+escH(t('inv.reports_none','Aucun rapport pour le moment.'))+'</div>';
  }
  INV_REPORTS.forEach(function(r){
    var on=open&&r.id===open.id;
    var rTitle=reportTitle(r);
    if(!r.title&&r.lang){var lf=r.lang==='fr'?'\u{1F1EB}\u{1F1F7}':r.lang==='en'?'\u{1F1EC}\u{1F1E7}':r.lang.toUpperCase();rTitle=lf+' '+rTitle;}
    listHtml+='<div data-action="report-select" data-id="'+escH(r.id)+'" style="padding:10px 12px;background:'+(on?cssAlpha('var(--inv-aia)',0.08):'transparent')+';border-left:'+(on?'2px solid var(--inv-aia)':'2px solid transparent')+';border-bottom:1px solid rgba(255,255,255,.04);cursor:pointer;display:flex;flex-direction:column;gap:4px">';
    listHtml+='<div style="display:flex;justify-content:space-between;align-items:baseline;gap:6px"><span style="font-size:11px;color:var(--inv-text);line-height:1.4">'+escH(rTitle)+'</span>';
    if(r.status==='running') listHtml+=tagHTML(t('inv.report_running','en cours'),'var(--inv-warn)');
    listHtml+='</div>';
    listHtml+='<div style="display:flex;gap:6px;font-size:9px;font-family:var(--inv-mono);color:var(--inv-dim);flex-wrap:wrap">'+tagHTML(r.scope||'Global','var(--inv-dim)')+(r.lang?tagHTML(r.lang.toUpperCase(),'var(--inv-dim)'):'')+'<span>· '+escH(r.size||'—')+'</span><span>· '+escH(r.date||'')+'</span></div>';
    listHtml+='</div>';
  });
  listHtml+='</div>';
  html+=panelHTML({title:t('inv.reports_history','Historique')+' ('+INV_REPORTS.length+')',accent:'var(--inv-aia)',pad:0},listHtml);

  // Report reader
  var readerHtml='';
  if(open){
    var openTarget=open.sector?sectorLabel(open.sector):(open.country?countryLabel(open.country):'—');
    readerHtml+='<div style="display:flex;align-items:baseline;gap:10px;margin-bottom:16px;flex-wrap:wrap">';
    readerHtml+='<h2 style="margin:0;font-size:18px;font-weight:600;color:var(--inv-text)">'+escH(reportTitle(open))+'</h2>';
    readerHtml+=tagHTML((open.scope||'Global')+' · '+openTarget,'var(--inv-aia)');
    if(open.lang) readerHtml+=tagHTML(open.lang.toUpperCase(),'var(--inv-dim)');
    readerHtml+='<span style="font-size:10px;font-family:var(--inv-mono);color:var(--inv-dim)">'+escH(open.date||'')+' · '+escH(open.size||'')+'</span></div>';
  }
  readerHtml+='<div style="display:flex;flex-direction:column;gap:14px;max-width:720px;font-size:12.5px;line-height:1.6;color:var(--inv-text)">';
  if(open&&(open.content||open.body)){
    // Rapport Investo (markdown)
    readerHtml+='<div class="inv-report-body">'+simpleMd(open.content||open.body)+'</div>';
  } else if(open&&open.domain&&_reportHtmlCache[open.id]){
    readerHtml+='<div class="inv-report-body">'+_reportHtmlCache[open.id]+'</div>';
  } else if(open&&open.domain){
    // Rapport Beat (HTML) : charge a la demande, assaini, rattache a SON identifiant
    readerHtml+='<div class="inv-report-loader" data-report-id="'+escH(open.id)+'" style="padding:20px;text-align:center;color:var(--inv-dim);font-family:var(--inv-mono);font-size:11px">⏳ '+escH(t('inv.report_loading','Chargement du rapport...'))+'</div>';
    loadBeatReport(open.id);
  } else {
    readerHtml+='<div style="padding:20px;text-align:center;color:var(--inv-dim);font-family:var(--inv-mono);font-size:12px">'+t('inv.reports_empty','Aucun rapport disponible. Cliquez sur Générer pour créer un briefing.')+'</div>';
  }
  // Disclaimer
  readerHtml+='<div style="margin-top:4px;padding:10px 12px;background:'+cssAlpha('var(--inv-warn)',0.06)+';border:1px solid '+cssAlpha('var(--inv-warn)',0.3)+';border-radius:3px;font-size:11px;font-family:var(--inv-mono);color:var(--inv-warn);letter-spacing:.04em;line-height:1.6">';
  readerHtml+=t('inv.reports_disclaimer','Avertissement')+' — '+t('inv.reports_disclaimer_text','ce rapport est généré automatiquement. Il ne constitue pas un conseil en investissement.')+'</div>';
  readerHtml+='</div>';
  html+='<div style="background:var(--inv-panel);border:1px solid var(--inv-border);border-radius:4px;padding:20px;min-width:0">'+readerHtml+'</div>';
  html+='</div>';

  html+='</div>';
  el.innerHTML=html;
}

var _beatReportLoading={};
function loadBeatReport(id){
  if(_beatReportLoading[id]) return;
  _beatReportLoading[id]=true;
  function fill(content,isError){
    // Ne remplir que le lecteur de CE rapport (un clic rapide sur un autre rapport
    // affichait sinon le contenu du premier sous le titre du second)
    var loader=document.querySelector('.inv-report-loader[data-report-id="'+(window.CSS&&CSS.escape?CSS.escape(id):id)+'"]');
    if(!loader) return;
    if(isError) loader.textContent=content;
    else loader.outerHTML='<div class="inv-report-body">'+content+'</div>';
  }
  fetchJSON(API+'/reports/'+encodeURIComponent(id),{},20000).then(function(d){
    delete _beatReportLoading[id];
    if(d&&d.success&&d.content){
      _reportHtmlCache[id]=sanitizeHtml(d.content);
      fill(_reportHtmlCache[id],false);
    } else {
      fill(t('inv.report_unavailable','Rapport indisponible.'),true);
    }
  }).catch(function(){
    delete _beatReportLoading[id];
    fill(t('inv.report_load_error','Erreur de chargement.'),true);
  });
}

// ═══════════════════════════════════════════════════════════════
// S7 — Sidebar filtres
// ═══════════════════════════════════════════════════════════════
function toggleSidebar(){
  state.sidebarOpen=!state.sidebarOpen;
  saveKey('investo_sidebar',state.sidebarOpen);
  _syncSettingsToServer();
  renderSidebar();
}

function toggleFilter(key,val){
  var arr=state.filters[key];
  var idx=arr.indexOf(val);
  if(idx!==-1) arr.splice(idx,1); else arr.push(val);
  saveKey('investo_filters',state.filters);
  _syncSettingsToServer();
  renderSidebar();
  renderView();
}

function resetFilters(){
  state.filters={
    countries:INV_COUNTRIES.map(function(c){return c.code;}),
    sectors:INV_SECTORS.map(function(s){return s.id;}),
    riskMin:0,riskMax:100,period:'30j'
  };
  saveKey('investo_filters',state.filters);
  _syncSettingsToServer();
  renderSidebar();
  renderView();
}

function filterCheckHTML(checked,label,opts){
  var badge=opts&&opts.badge?opts.badge:'';
  var dot=opts&&opts.dotColor?'<span style="width:8px;height:8px;border-radius:2px;background:'+opts.dotColor+';flex-shrink:0"></span>':'';
  var checkBox='<span style="width:15px;height:15px;border-radius:4px;flex-shrink:0;border:1px solid '+(checked?'var(--inv-accent)':'var(--inv-border)')+';background:'+(checked?'var(--inv-accent)':'transparent')+';display:flex;align-items:center;justify-content:center;transition:all .15s">'
    +(checked?'<svg width="9" height="9" viewBox="0 0 12 12"><path d="M2 6 L5 9 L10 3" stroke="#0a100c" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>':'')
    +'</span>';
  var badgeHtml=badge?'<span style="font-family:var(--inv-mono);font-size:8px;font-weight:700;color:var(--inv-text);background:rgba(0,0,0,.35);border:1px solid var(--inv-border);border-radius:2px;padding:1px 4px;flex-shrink:0">'+escH(badge)+'</span>':'';
  return '<div style="display:flex;align-items:center;gap:8px;width:100%;padding:5px 4px;cursor:pointer;border-radius:4px">'
    +checkBox+dot+badgeHtml
    +'<span style="font-size:11px;color:'+(checked?'var(--inv-text)':'var(--inv-dim)')+';overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+escH(label)+'</span>'
    +'</div>';
}

function renderSidebar(){
  var el=document.getElementById('invSidebar');
  if(!el) return;

  var f=state.filters;

  // Collapsed state
  if(!state.sidebarOpen){
    el.innerHTML='<div data-action="sidebar-toggle" style="flex-shrink:0;width:34px;align-self:stretch;background:var(--inv-panel);border:1px solid var(--inv-border);border-radius:8px;color:var(--inv-dim);cursor:pointer;display:flex;flex-direction:column;align-items:center;gap:10px;padding:12px 0" title="'+t('inv.sidebar_title','Filtres')+'">'
      +'<span style="font-size:13px">\u25b6</span>'
      +'<span style="writing-mode:vertical-rl;text-orientation:mixed;font-family:var(--inv-mono);font-size:9px;letter-spacing:.2em;text-transform:uppercase;color:var(--inv-dim)">'+t('inv.sidebar_title','Filtres')+'</span>'
      +'</div>';
    return;
  }

  var html='<aside style="flex-shrink:0;width:224px;align-self:flex-start;background:var(--inv-panel);border:1px solid var(--inv-border);border-radius:8px;display:flex;flex-direction:column;position:sticky;top:58px;max-height:calc(100vh - 72px);overflow:auto">';

  // Header
  html+='<header style="display:flex;align-items:center;justify-content:space-between;padding:10px 12px;border-bottom:1px solid var(--inv-border);position:sticky;top:0;background:var(--inv-panel);z-index:1">';
  html+='<span style="font-size:9px;font-family:var(--inv-mono);font-weight:600;letter-spacing:.16em;color:var(--inv-accent);text-transform:uppercase">'+t('inv.sidebar_title','Filtres')+'</span>';
  html+='<span data-action="sidebar-toggle" style="background:transparent;border:0;color:var(--inv-dim);cursor:pointer;font-size:13px" title="Replier">\u25c0</span>';
  html+='</header>';

  html+='<div style="padding:12px;display:flex;flex-direction:column;gap:16px">';

  // — Pays
  var secLabel='font-size:8.5px;font-family:var(--inv-mono);letter-spacing:.16em;color:var(--inv-dim);text-transform:uppercase;margin:0 0 7px;display:flex;align-items:center;justify-content:space-between';
  html+='<div>';
  html+='<div style="'+secLabel+'"><span>'+t('inv.sidebar_countries','Pays')+'</span><span style="color:var(--inv-accent)">'+f.countries.length+'/'+INV_COUNTRIES.length+'</span></div>';
  html+='<div class="inv-filter-countries" style="display:flex;flex-direction:column;gap:1px">';
  INV_COUNTRIES.forEach(function(c){
    var on=f.countries.indexOf(c.code)!==-1;
    html+='<div data-action="filter-country" data-id="'+escH(c.code)+'">';
    html+=filterCheckHTML(on,c.label,{badge:c.flag||c.code});
    html+='</div>';
  });
  html+='</div></div>';

  // — Secteurs
  html+='<div>';
  html+='<div style="'+secLabel+'"><span>'+t('inv.sidebar_sectors','Secteurs')+'</span><span style="color:var(--inv-accent)">'+f.sectors.length+'/'+INV_SECTORS.length+'</span></div>';
  html+='<div style="display:flex;flex-direction:column;gap:1px">';
  INV_SECTORS.forEach(function(s){
    var on=f.sectors.indexOf(s.id)!==-1;
    html+='<div data-action="filter-sector" data-id="'+escH(s.id)+'">';
    html+=filterCheckHTML(on,s.label,{dotColor:s.color});
    html+='</div>';
  });
  html+='</div></div>';

  // — Risque range
  html+='<div>';
  html+='<div style="'+secLabel+'"><span>'+t('inv.sidebar_risk','Risque')+'</span><span style="color:var(--inv-accent);font-variant-numeric:tabular-nums">'+f.riskMin+'\u2013'+f.riskMax+'</span></div>';
  html+='<div id="invRiskRange" style="position:relative;height:18px;margin:4px 7px 0">';
  html+='<div style="position:absolute;top:7px;left:0;right:0;height:4px;background:rgba(255,255,255,.08);border-radius:2px"></div>';
  html+='<div style="position:absolute;top:7px;left:'+f.riskMin+'%;right:'+(100-f.riskMax)+'%;height:4px;background:var(--inv-accent);border-radius:2px"></div>';
  html+='<div data-action="risk-lo" role="slider" tabindex="0" aria-label="'+escH(t('inv.risk_min','Risque minimum'))+'" aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+f.riskMin+'" style="position:absolute;top:2px;left:calc('+f.riskMin+'% - 7px);width:14px;height:14px;border-radius:999px;background:var(--inv-accent);border:2px solid var(--inv-bg2);box-shadow:0 0 8px '+cssAlpha('var(--inv-accent)',0.5)+';cursor:pointer"></div>';
  html+='<div data-action="risk-hi" role="slider" tabindex="0" aria-label="'+escH(t('inv.risk_max','Risque maximum'))+'" aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+f.riskMax+'" style="position:absolute;top:2px;left:calc('+f.riskMax+'% - 7px);width:14px;height:14px;border-radius:999px;background:var(--inv-accent);border:2px solid var(--inv-bg2);box-shadow:0 0 8px '+cssAlpha('var(--inv-accent)',0.5)+';cursor:pointer"></div>';
  html+='</div></div>';

  // (filtre « Période » retire : aucune vue ne le lisait)

  // — Reset
  html+='<button data-action="filter-reset" style="background:transparent;border:1px solid var(--inv-border);color:var(--inv-dim);padding:7px 0;border-radius:4px;font-family:var(--inv-mono);font-size:10px;letter-spacing:.08em;cursor:pointer;text-transform:uppercase">'+t('inv.sidebar_reset','R\u00e9initialiser')+'</button>';

  html+='</div></aside>';
  el.innerHTML=html;

  // Bind risk range drag
  bindRiskRange();
}

function bindRiskRange(){
  var track=document.getElementById('invRiskRange');
  if(!track) return;
  var thumbs=track.querySelectorAll('[data-action="risk-lo"],[data-action="risk-hi"]');
  thumbs.forEach(function(thumb){
    var which=thumb.getAttribute('data-action')==='risk-lo'?'lo':'hi';
    var setValue=function(v){
      v=Math.min(100,Math.max(0,v));
      if(which==='lo') state.filters.riskMin=Math.min(v,state.filters.riskMax-1);
      else state.filters.riskMax=Math.max(v,state.filters.riskMin+1);
      saveKey('investo_filters',state.filters);
    };
    // Clavier : fleches (±1), Page (±10), Debut/Fin
    thumb.addEventListener('keydown',function(ev){
      var cur=which==='lo'?state.filters.riskMin:state.filters.riskMax;
      var step={ArrowLeft:-1,ArrowDown:-1,ArrowRight:1,ArrowUp:1,PageDown:-10,PageUp:10}[ev.key];
      if(ev.key==='Home') step=-cur;
      if(ev.key==='End') step=100-cur;
      if(step===undefined) return;
      ev.preventDefault();
      setValue(cur+step);
      renderSidebar();
      var again=document.querySelector('#invRiskRange [data-action="risk-'+which+'"]');
      if(again) again.focus();
      _syncSettingsToServer();
      renderView();
    });
    var startDrag=function(e){
      e.preventDefault();
      // Mesure unique au debut du glisse : renderSidebar() remplace la piste, et un
      // element detache mesure 0 px (le curseur sautait a 100 des le premier pixel)
      var rect=track.getBoundingClientRect();
      var move=function(ev){
        var clientX=ev.touches?ev.touches[0].clientX:ev.clientX;
        if(!rect.width) return;
        setValue(Math.round(((clientX-rect.left)/rect.width)*100));
        renderSidebar();
      };
      var up=function(){
        document.removeEventListener('mousemove',move);
        document.removeEventListener('mouseup',up);
        document.removeEventListener('touchmove',move);
        document.removeEventListener('touchend',up);
        _syncSettingsToServer();
        renderView();
      };
      document.addEventListener('mousemove',move);
      document.addEventListener('mouseup',up);
      document.addEventListener('touchmove',move,{passive:false});
      document.addEventListener('touchend',up);
    };
    thumb.addEventListener('mousedown',startDrag);
    thumb.addEventListener('touchstart',startDrag,{passive:false});
  });
}

// ═══════════════════════════════════════════════════════════════
// Master render
// ═══════════════════════════════════════════════════════════════
/** Accessibilite : les elements cliquables generes (div/span data-action) deviennent
 *  des boutons atteignables au clavier (Tab), activables par Entree / Espace. */
function a11yEnhance(root){
  (root||document.getElementById('invApp')||document).querySelectorAll('[data-action]').forEach(function(el){
    var tag=el.tagName;
    if(tag==='BUTTON'||tag==='A'||tag==='INPUT'||tag==='SELECT'||tag==='TEXTAREA') return;
    if(!el.hasAttribute('role')) el.setAttribute('role','button');
    if(!el.hasAttribute('tabindex')) el.setAttribute('tabindex','0');
  });
}

function render(){
  renderKPIStrip();
  renderTicker();
  renderTabBar();
  renderBreadcrumb();
  renderModeBadge();
  renderLangSelector();
  renderSidebar();
  renderStatus();
  renderMarketStatus();
  if(_loadError) renderLoadError(); else renderView();
  a11yEnhance();
}

/** Bandeau d'etat : caches en cours de calcul (premier demarrage). */
function renderStatus(){
  var el=document.getElementById('invStatus');
  if(!el) return;
  el.innerHTML=_warming?'<span class="inv-status-dot"></span>'+escH(t('inv.warming','Donn\u00e9es en cours de calcul par le moteur \u2014 actualisation automatique.')):'';
  el.style.display=_warming?'flex':'none';
}

/** Horaires reels (jours ouvres, hors jours feries) au lieu d'un « MARCHE OUVERT » fige. */
var MARKETS=[
  {id:'NYSE',tz:'America/New_York',open:570,close:960},      // 9:30-16:00
  {id:'EURONEXT',tz:'Europe/Paris',open:540,close:1050}      // 9:00-17:30
];
function marketIsOpen(m,now){
  try{
    var parts=new Intl.DateTimeFormat('en-US',{timeZone:m.tz,weekday:'short',hour:'2-digit',minute:'2-digit',hour12:false}).formatToParts(now||new Date());
    var get=function(type){var p=parts.find(function(x){return x.type===type;});return p?p.value:'';};
    var day=get('weekday');
    if(day==='Sat'||day==='Sun') return false;
    var mins=(parseInt(get('hour'),10)%24)*60+parseInt(get('minute'),10);
    return mins>=m.open&&mins<m.close;
  }catch(e){return false;}
}
function renderMarketStatus(){
  var el=document.getElementById('invMarketStatus');
  if(!el) return;
  var open=MARKETS.filter(function(m){return marketIsOpen(m);});
  var label=open.length?open.map(function(m){return m.id;}).join(' \u00b7 ')+' '+t('inv.market_open_short','OUVERT'):t('inv.markets_closed','MARCH\u00c9S FERM\u00c9S');
  el.classList.toggle('closed',!open.length);
  el.innerHTML='<span class="inv-market-dot"></span>'+escH(label);
  el.title=MARKETS.map(function(m){return m.id+' : '+(marketIsOpen(m)?t('inv.market_open_short','OUVERT'):t('inv.market_closed_short','FERM\u00c9'));}).join(' \u2014 ');
}

// ═══════════════════════════════════════════════════════════════
// Event delegation
// ═══════════════════════════════════════════════════════════════
function initEvents(){
  var app=document.getElementById('invApp');
  if(!app) return;

  // Clavier : Entree / Espace activent les pseudo-boutons (role=button)
  app.addEventListener('keydown',function(e){
    if(e.key!=='Enter'&&e.key!==' ') return;
    var el=e.target;
    if(!el||el.getAttribute('role')!=='button'||el.tagName==='BUTTON'||el.tagName==='A') return;
    e.preventDefault();
    el.click();
  });
  // Echap ferme les menus ouverts (reglages, langue, resultats de recherche)
  document.addEventListener('keydown',function(e){
    if(e.key!=='Escape') return;
    var pop=document.getElementById('invSettingsPopover');
    if(pop&&getComputedStyle(pop).display!=='none') pop.style.display='none';
    var lm=document.getElementById('invLangMenu');
    if(lm) lm.style.display='none';
    document.querySelectorAll('.inv-search-results').forEach(function(r){r.style.display='none';});
  });

  app.addEventListener('click',function(e){
    var target=e.target;

    // Copier l'insight IA (le bouton n'avait aucun gestionnaire)
    var copyBtn=target.closest('[data-action="copy-insight"]');
    if(copyBtn){
      var txt=(INV_INSIGHT&&INV_INSIGHT.text)||'';
      var done=function(ok){
        var prev=copyBtn.textContent;
        copyBtn.textContent=ok?t('inv.copied','Copi\u00e9'):t('inv.copy_failed','\u00c9chec');
        setTimeout(function(){copyBtn.textContent=prev;},1500);
      };
      if(navigator.clipboard&&navigator.clipboard.writeText){
        navigator.clipboard.writeText(txt).then(function(){done(true);},function(){done(false);});
      } else done(false);
      return;
    }

    // Nouvel essai de chargement apres une erreur reseau/serveur
    if(target.closest('[data-action="retry-load"]')){
      _loadError=false;
      var v=document.getElementById('invView');
      if(v) v.innerHTML='<div class="inv-loading">'+escH(t('inv.loading','Chargement...'))+'</div>';
      loadFromAPI();
      return;
    }

    // Tab bar buttons
    var tabBtn=target.closest('.inv-tabbar-btn');
    if(tabBtn){
      var tab=tabBtn.getAttribute('data-tab');
      if(tab){setHash(tab);setTab(tab);}
      return;
    }

    // Settings panel toggle
    if(target.closest('[data-action="inv-settings-toggle"]')){
      toggleSettingsPanel();return;
    }
    // Set theme
    var themeBtn=target.closest('[data-action="inv-set-theme"]');
    if(themeBtn){
      var tid=themeBtn.getAttribute('data-theme');
      if(tid&&INV_THEMES[tid]!==undefined){
        state.theme=tid;saveKey('investo_theme',tid);
        // Reset accent when changing theme (auto)
        state.accentColor=null;saveKey('investo_accentColor',null);
        applyVisualPrefs();_syncSettingsToServer();render();
      }
      return;
    }
    // Set density
    var densBtn=target.closest('[data-action="inv-set-density"]');
    if(densBtn){
      var did=densBtn.getAttribute('data-density');
      if(did&&INV_DENSITIES[did]){
        state.density=did;saveKey('investo_density',did);
        applyVisualPrefs();_syncSettingsToServer();updateTabHighlight();
      }
      return;
    }
    // Mode d'affichage
    var modeBtn=target.closest('[data-action="inv-set-mode"]');
    if(modeBtn){
      var md=modeBtn.getAttribute('data-mode');
      if((md==='pro'||md==='amateur')&&md!==state.mode) toggleMode();
      renderSettingsPanel();
      return;
    }
    // Set accent
    var accBtn=target.closest('[data-action="inv-set-accent"]');
    if(accBtn){
      var hex=accBtn.getAttribute('data-accent');
      state.accentColor=hex||null;
      saveKey('investo_accentColor',state.accentColor);
      // Re-rendu : les couleurs calculees (cssAlpha) gardaient l'ancien accent
      applyVisualPrefs();_syncSettingsToServer();render();
      return;
    }
    // Panel toggle (L2.5)
    var panelToggle=target.closest('[data-action="inv-toggle-panel"]');
    if(panelToggle){
      var pid=panelToggle.getAttribute('data-panel');
      var idx=state.hiddenPanels.indexOf(pid);
      if(idx===-1) state.hiddenPanels.push(pid); else state.hiddenPanels.splice(idx,1);
      saveKey('investo_hiddenPanels',state.hiddenPanels);
      renderSettingsPanel();render();_syncSettingsToServer();
      return;
    }
    // Reset panel order (L3)
    if(target.closest('[data-action="inv-reset-order"]')){
      state.panelOrder={
        situation:['heatmap','signals','alerts','sentiment','facteur_z','emerging'],
        marches:['watchlist','sectors','macro'],
        portfolio:['positions','allocation','geo_expo','simulator','reports']
      };
      saveKey('investo_panelOrder',state.panelOrder);
      render();_syncSettingsToServer();
      return;
    }
    // Close settings popover when clicking outside
    var pop=document.getElementById('invSettingsPopover');
    if(pop&&getComputedStyle(pop).display!=='none'&&!target.closest('#invSettingsPopover')&&!target.closest('[data-action="inv-settings-toggle"]')){
      pop.style.display='none';
    }

    // Breadcrumb back
    if(target.closest('[data-action="back"]')){
      back();
      history.pushState(null,null,'#'+state.tab);
      return;
    }

    // Sector navigation
    var sectorBtn=target.closest('[data-action="sector"]');
    if(sectorBtn){
      var sid=sectorBtn.getAttribute('data-id');
      if(sid){setHash('sector/'+sid);goSector(sid);}
      return;
    }

    // Heatmap cell click
    var hmCell=target.closest('[data-action="heatcell"]');
    if(hmCell){
      var hCode=hmCell.getAttribute('data-country');
      if(hCode){setHash('country/'+hCode);goCountry(hCode);}
      return;
    }

    // Country navigation (ticker items, alert cards, etc.)
    var tickerItem=target.closest('[data-action="country"]');
    if(tickerItem){
      var code=tickerItem.getAttribute('data-id');
      if(code){setHash('country/'+code);goCountry(code);}
      return;
    }

    // "Tout voir" / alerts navigation
    if(target.closest('[data-action="alerts"]')){
      setHash('alerts');goAlerts();
      return;
    }

    // Reports navigation
    if(target.closest('[data-action="reports"]')){
      setHash('reports');goReportsView();
      return;
    }

    // Generate report via API (FR|EN buttons with topic)
    if(target.closest('[data-action="generate-report"]')){
      var btn=target.closest('[data-action="generate-report"]');
      if(btn.disabled) return;
      var topic=btn.getAttribute('data-topic')||'general';
      var lang=btn.getAttribute('data-lang')||getInvLang();
      var origHTML=btn.innerHTML;
      btn.disabled=true;
      btn.innerHTML='⏳';
      var payload={topic:topic,lang:lang};
      if(topic==='sector'){var ss=document.getElementById('invReportSector');payload.sector=ss?ss.value:null;}
      if(topic==='country'){var cs=document.getElementById('invReportCountry');payload.country=cs?cs.value:null;}
      _reportFlash=null;
      fetchJSON(API+'/report/generate',{
        method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify(payload)
      },420000,true).then(function(data){
        if(data&&data.success&&data.report){
          INV_REPORTS.unshift(mapReport(data.report));
          if(INV_REPORTS.length>20) INV_REPORTS.pop();
          _selectedReportId=INV_REPORTS[0].id;
          _reportFlash={type:'ok',text:t('inv.report_generated','Rapport généré.')};
        } else if(data&&data.code==='AUTH_REQUIRED'){
          _reportFlash={type:'error',text:t('inv.report_login_required','Connectez-vous pour générer un rapport IA.')};
        } else {
          _reportFlash={type:'error',text:(data&&data.error)||t('inv.report_failed','La génération a échoué. Réessayez plus tard.')};
        }
      }).catch(function(){
        _reportFlash={type:'error',text:t('inv.report_failed','La génération a échoué. Réessayez plus tard.')};
      }).then(function(){
        btn.disabled=false;
        btn.innerHTML=origHTML;
        if(state.detail&&state.detail.type==='reports') renderView();
      });
      return;
    }

    // S4 — Watchlist: remove ticker (AVANT asset nav pour éviter conflit)
    var watchRm=target.closest('[data-action="watch-remove"]');
    if(watchRm){
      e.stopPropagation(); e.preventDefault();
      var tk2=watchRm.getAttribute('data-ticker');
      if(tk2) removeWatch(tk2);
      return;
    }

    // S5 — Portfolio: remove position (AVANT asset nav pour éviter conflit)
    var posRm=target.closest('[data-action="pos-remove"]');
    if(posRm){
      e.stopPropagation(); e.preventDefault();
      var tk3=posRm.getAttribute('data-ticker');
      if(tk3) removePosition(tk3);
      return;
    }

    // S4 — Asset detail navigation
    var assetBtn=target.closest('[data-action="asset"]');
    if(assetBtn){
      var aid=assetBtn.getAttribute('data-id');
      if(aid){setHash('asset/'+aid);goAsset(aid);}
      return;
    }

    // S4 — Macro pulse indicator select
    var macroBtn=target.closest('[data-action="macro-select"]');
    if(macroBtn){
      var mid=macroBtn.getAttribute('data-id');
      if(mid){
        _macroPulseSelected=mid;
        if(state.tab==='marches') renderView();
      }
      return;
    }

    // S5 — Simulator preset
    var presetBtn=target.closest('[data-action="sim-preset"]');
    if(presetBtn){
      var pid=presetBtn.getAttribute('data-id');
      var preset=null;
      INV_SIM_PRESETS.forEach(function(p){if(p.id===pid) preset=p;});
      if(preset){
        _simPreset=preset.id;
        _simWeights={
          corruption:Math.round(preset.w.corruption*100),
          sanctions:Math.round(preset.w.sanctions*100),
          conflicts:Math.round(preset.w.conflicts*100),
          governance:Math.round(preset.w.governance*100)
        };
        if(state.tab==='portfolio') renderView();
      }
      return;
    }

    // S6 — Country view: switch country tab
    var countrySw=target.closest('[data-action="country-switch"]');
    if(countrySw){
      var cc=countrySw.getAttribute('data-id');
      if(cc){setHash('country/'+cc);goCountry(cc);}
      return;
    }

    // S6 — Sector view: switch sector tab
    var sectorSw=target.closest('[data-action="sector-switch"]');
    if(sectorSw){
      var sid=sectorSw.getAttribute('data-id');
      if(sid){setHash('sector/'+sid);goSector(sid);}
      return;
    }

    // S6 — Alerts: severity filter
    var sevFlt=target.closest('[data-action="alert-sev-filter"]');
    if(sevFlt){
      var lv=sevFlt.getAttribute('data-level');
      // Second clic sur la meme tuile : retour a « toutes » ('all', et non null
      // qui ne correspondait a aucune alerte)
      _alertsSevFilter=(_alertsSevFilter===lv)?'all':lv;
      renderView();
      return;
    }

    // S6 — Alerts: segmented controls (sector filter)
    var segBtn=target.closest('[data-seg-value]');
    if(segBtn){
      var segName=segBtn.getAttribute('data-seg-name');
      var segVal=segBtn.getAttribute('data-seg-value');
      if(segName==='alert-sev'){_alertsSevFilter=segVal||'all';renderView();}
      if(segName==='alert-sec'){_alertsSectorFilter=segVal||'all';renderView();}
      return;
    }

    // S6 — Reports: select a report
    var repSel=target.closest('[data-action="report-select"]');
    if(repSel){
      var rid=repSel.getAttribute('data-id');
      var ridx=repSel.getAttribute('data-idx');
      if(rid){_selectedReportId=rid;}
      else if(ridx!=null&&INV_REPORTS[parseInt(ridx)]){_selectedReportId=INV_REPORTS[parseInt(ridx)].id;}
      setHash('reports');goReportsView();
      return;
    }

    // S6 — Asset view: add to watchlist
    var watchAddAsset=target.closest('[data-action="watch-add-asset"]');
    if(watchAddAsset){
      var wt=watchAddAsset.getAttribute('data-ticker');
      if(wt) addWatch(wt);
      return;
    }

    // TopBar buttons
    if(target.closest('#btnAlerts')){
      setHash('alerts');goAlerts();
      return;
    }
    if(target.closest('#btnReports')){
      setHash('reports');goReportsView();
      return;
    }

    // Mode badge toggle
    if(target.closest('#invModeBadge')){
      toggleMode();
      return;
    }

    // i18n — Lang selector toggle
    if(target.closest('[data-action="inv-lang-toggle"]')){
      var lm=document.getElementById('invLangMenu');
      if(lm) lm.style.display=lm.style.display==='none'?'block':'none';
      return;
    }
    // i18n — Lang pick
    var langPick=target.closest('[data-action="inv-lang-pick"]');
    if(langPick){
      var lang=langPick.getAttribute('data-lang');
      if(lang&&window.i18n&&window.i18n.switchLang){
        window.i18n.switchLang(lang).then(function(){render();renderLangSelector();});
      }
      var lm2=document.getElementById('invLangMenu');
      if(lm2) lm2.style.display='none';
      return;
    }

    // S7 — Sidebar toggle
    if(target.closest('[data-action="sidebar-toggle"]')){
      toggleSidebar();
      return;
    }

    // S7 — Sidebar: country filter
    var fCountry=target.closest('[data-action="filter-country"]');
    if(fCountry){
      var fc=fCountry.getAttribute('data-id');
      if(fc) toggleFilter('countries',fc);
      return;
    }

    // S7 — Sidebar: sector filter
    var fSector=target.closest('[data-action="filter-sector"]');
    if(fSector){
      var fs=fSector.getAttribute('data-id');
      if(fs) toggleFilter('sectors',fs);
      return;
    }

    // S7 — Sidebar: reset
    if(target.closest('[data-action="filter-reset"]')){
      resetFilters();
      return;
    }
  });

  // Close lang menu on outside click
  document.addEventListener('click',function(e){
    var lm=document.getElementById('invLangMenu');
    if(lm&&lm.style.display!=='none'&&!e.target.closest('[data-action="inv-lang-toggle"]')&&!e.target.closest('#invLangMenu')){
      lm.style.display='none';
    }
  });

  // ── L3 Drag & Drop panel reordering ──
  var _dragPid=null;
  app.addEventListener('dragstart',function(e){
    var panel=e.target.closest('.inv-panel[data-panel-id]');
    if(!panel) return;
    _dragPid=panel.getAttribute('data-panel-id');
    panel.classList.add('inv-dragging');
    e.dataTransfer.effectAllowed='move';
    e.dataTransfer.setData('text/plain',_dragPid);
  });
  app.addEventListener('dragend',function(e){
    var panel=e.target.closest('.inv-panel[data-panel-id]');
    if(panel) panel.classList.remove('inv-dragging');
    _dragPid=null;
    // Remove all drop indicators
    var indicators=app.querySelectorAll('.inv-drop-indicator');
    for(var i=0;i<indicators.length;i++) indicators[i].classList.remove('inv-drop-indicator');
  });
  app.addEventListener('dragover',function(e){
    if(!_dragPid) return;
    var board=e.target.closest('.inv-board');
    if(!board) return;
    e.preventDefault();
    e.dataTransfer.dropEffect='move';
    // Find closest panel to cursor
    var panels=board.querySelectorAll('.inv-panel[data-panel-id]');
    var closest=null,closestDist=Infinity,insertAfter=false;
    for(var i=0;i<panels.length;i++){
      var rect=panels[i].getBoundingClientRect();
      var midY=rect.top+rect.height/2;
      var dist=Math.abs(e.clientY-midY);
      if(dist<closestDist){closestDist=dist;closest=panels[i];insertAfter=e.clientY>midY;}
    }
    // Show drop indicator
    for(var j=0;j<panels.length;j++) panels[j].classList.remove('inv-drop-indicator','inv-drop-above');
    if(closest&&closest.getAttribute('data-panel-id')!==_dragPid){
      closest.classList.add(insertAfter?'inv-drop-indicator':'inv-drop-above');
    }
  });
  app.addEventListener('drop',function(e){
    if(!_dragPid) return;
    var board=e.target.closest('.inv-board');
    if(!board) return;
    e.preventDefault();
    var tab=board.getAttribute('data-tab');
    if(!tab||!PANEL_DEFAULTS[tab]) return;
    // Find drop target
    var panels=board.querySelectorAll('.inv-panel[data-panel-id]');
    var targetPid=null,insertAfter=false;
    var closestDist=Infinity;
    for(var i=0;i<panels.length;i++){
      var rect=panels[i].getBoundingClientRect();
      var midY=rect.top+rect.height/2;
      var dist=Math.abs(e.clientY-midY);
      if(dist<closestDist){closestDist=dist;targetPid=panels[i].getAttribute('data-panel-id');insertAfter=e.clientY>midY;}
    }
    if(!targetPid||targetPid===_dragPid) return;
    // Reorder
    var order=panelOrderFor(tab);
    var fromIdx=order.indexOf(_dragPid);
    if(fromIdx===-1) return;
    order.splice(fromIdx,1);
    var toIdx=order.indexOf(targetPid);
    if(toIdx===-1) return;
    if(insertAfter) toIdx++;
    order.splice(toIdx,0,_dragPid);
    state.panelOrder[tab]=order;
    saveKey('investo_panelOrder',state.panelOrder);
    _dragPid=null;
    renderView();
  });

  // Hash changes
  window.addEventListener('hashchange',applyHash);
}

// ═══════════════════════════════════════════════════════════════
// API data loading (replaces hardcoded demo data with live data)
// ═══════════════════════════════════════════════════════════════

// Map backend yFinance tickers → frontend display tickers
var TICKER_MAP={
  'BZ=F':'BRENT','NG=F':'NG','HG=F':'CU','GC=F':'GOLD','SI=F':'SILVER',
  'ZW=F':'WHEAT','ZC=F':'CORN','BTC-USD':'BTC','ETH-USD':'ETH'
};
var TICKER_MAP_REV={};
Object.keys(TICKER_MAP).forEach(function(k){TICKER_MAP_REV[TICKER_MAP[k]]=k;});

var _apiLoaded=false;

function loadFromAPI(){
  // Only attempt when served from Flask (API prefix exists)
  var endpoints=[
    {key:'countries', url:API+'/countries'},
    {key:'sectors',   url:API+'/sectors'},
    {key:'heatmap',   url:API+'/heatmap'},
    {key:'assets',    url:API+'/assets'},
    {key:'alerts',    url:API+'/alerts?limit=200'},
    {key:'insight',   url:API+'/insight'},
    {key:'signals',   url:API+'/weak-signals'},
    {key:'reports',   url:API+'/reports'},
    {key:'macro_pulse', url:API+'/macro-pulse'},
    {key:'facteur_z',  url:API+'/facteur-z'},
    {key:'risk_history', url:API+'/risk-history'},
    {key:'sector_sentiment', url:API+'/sector-sentiment'},
    {key:'emerging_signals', url:API+'/emerging-signals'},
    {key:'fx', url:API+'/fx'},
  ];

  // Delai maximal par ressource : une route bloquee ne fige plus la page
  var promises=endpoints.map(function(ep){
    return fetchJSON(ep.url,{},20000).then(function(data){
      return{key:ep.key,data:data};
    }).catch(function(){
      return{key:ep.key,data:null};
    });
  });

  Promise.all(promises).then(function(results){
    var raw={};
    results.forEach(function(r){raw[r.key]=r.data;});
    var okCount=results.filter(function(r){return r.data&&r.data.success;}).length;
    var warmingCount=results.filter(function(r){return r.data&&r.data.warming;}).length;
    if(okCount===0){
      // Aucune donnee (serveur ou cache indisponible) : etat d'erreur explicite
      // au lieu d'un « Chargement... » infini
      _loadError=true;
      renderLoadError();
      return;
    }
    _loadError=false;
    // Caches en cours de calcul (premier demarrage, Redis vide) : nouvel essai
    if(warmingCount>=3&&!_warmingRetry){
      _warmingRetry=setTimeout(function(){_warmingRetry=null;loadFromAPI();},60000);
    }
    _warming=warmingCount>=3;

    // Extract data from wrapped responses {success, countries/sectors/...}
    var loaded={};
    loaded.countries=raw.countries&&raw.countries.success?raw.countries.countries:null;
    loaded.sectors=raw.sectors&&raw.sectors.success?raw.sectors.sectors:null;
    loaded.heatmap=raw.heatmap&&raw.heatmap.success?raw.heatmap.heatmap:null;
    loaded.assets=raw.assets&&raw.assets.success?raw.assets.assets:null;
    loaded.alerts=raw.alerts&&raw.alerts.success?raw.alerts.alerts:null;
    loaded.insight=raw.insight&&raw.insight.success?raw.insight.insight:null;
    loaded.signals=raw.signals&&raw.signals.success?raw.signals.signals:null;
    loaded.reports=raw.reports&&raw.reports.success?raw.reports.reports:null;
    loaded.macro_pulse=raw.macro_pulse&&raw.macro_pulse.success?raw.macro_pulse.macro_pulse:null;
    loaded.facteur_z=raw.facteur_z&&raw.facteur_z.success?raw.facteur_z.facteur_z:null;
    loaded.risk_history=raw.risk_history&&raw.risk_history.success?raw.risk_history.history:null;
    loaded.sector_sentiment=raw.sector_sentiment&&raw.sector_sentiment.success?raw.sector_sentiment.sectors:null;
    loaded.emerging_signals=raw.emerging_signals&&raw.emerging_signals.success?raw.emerging_signals.signals:null;
    loaded.fx=raw.fx&&raw.fx.success?raw.fx.fx:null;

    var changed=false;

    // --- Taux de change vers l'EUR (valorisation du portefeuille) ---
    if(loaded.fx&&loaded.fx.rates){INV_FX=loaded.fx;changed=true;}

    // --- Countries ---
    if(loaded.countries&&Array.isArray(loaded.countries)&&loaded.countries.length>0){
      INV_COUNTRIES=loaded.countries.map(localizeCountry);
      // Propager risk_breakdown dans INV_COUNTRY_FACTORS pour le simulateur
      loaded.countries.forEach(function(c){
        if(c.risk_breakdown){
          INV_COUNTRY_FACTORS[c.code]=c.risk_breakdown;
        }
      });
      // Propager macro live dans INV_COUNTRY_MACRO pour pré-remplir la vue pays
      loaded.countries.forEach(function(c){
        if(c.macro){
          var m=INV_COUNTRY_MACRO[c.code]||JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default));
          if(c.macro.gdp_b) m.gdp_b=c.macro.gdp_b;
          if(c.macro.pop_m) m.pop_m=c.macro.pop_m;
          if(c.macro.key_exports) m.key_exports=c.macro.key_exports;
          if(c.macro.inflation!=null) m.inflation=c.macro.inflation;
          if(c.macro.gdp_growth_pct!=null) m.gdp_growth_pct=c.macro.gdp_growth_pct;
          if(c.macro.current_account_pct!=null) m.current_account_pct=c.macro.current_account_pct;
          if(c.macro.credit_gap!=null) m.credit_gap=c.macro.credit_gap;
          if(c.macro.reer!=null) m.reer=c.macro.reer;
          if(c.macro.debt_pct!=null){if(!m.debt) m.debt=JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default.debt));m.debt.gdpRatio=c.macro.debt_pct;}
          if(c.macro.rating){if(!m.debt) m.debt=JSON.parse(JSON.stringify(INV_COUNTRY_MACRO._default.debt));m.debt.rating=c.macro.rating;m.debt.ratingSource='S&P/Fitch';}
          if(c.macro._source) m._source=c.macro._source;
          INV_COUNTRY_MACRO[c.code]=m;
        }
      });
      changed=true;
    }

    // --- Sectors ---
    if(loaded.sectors&&Array.isArray(loaded.sectors)&&loaded.sectors.length>0){
      INV_SECTORS=loaded.sectors.map(localizeSector);
    }

    // --- Heatmap ---
    if(loaded.heatmap&&typeof loaded.heatmap==='object'&&Object.keys(loaded.heatmap).length>0){
      INV_HEATMAP_DELTAS=loaded.heatmap._deltas||{};
      INV_OMEGA=loaded.heatmap._omega||null;
      delete loaded.heatmap._deltas;
      delete loaded.heatmap._omega;
      INV_HEATMAP=loaded.heatmap;
      changed=true;
    }

    // --- Assets (merge live prices into frontend display tickers) ---
    if(loaded.assets&&Array.isArray(loaded.assets)&&loaded.assets.length>0){
      var apiByTicker={};
      loaded.assets.forEach(function(a){
        var displayTicker=TICKER_MAP[a.ticker]||a.ticker;
        apiByTicker[displayTicker]=a;
      });
      INV_ASSETS.forEach(function(fa){
        var api=apiByTicker[fa.ticker];
        if(api){
          if(api.price!=null) fa.price=api.price;
          if(api.chg!=null) fa.chg=api.chg;
          if(api.chg7d!=null) fa.chg7d=api.chg7d;
          if(api.geoScore!=null) fa.geoScore=api.geoScore;
          if(api.spark&&api.spark.length>0) fa.spark=api.spark;
          if(api.expo&&api.expo.length>0) fa.expo=api.expo;
          if(api.sector&&fa.sector==='\u2014') fa.sector=api.sector;
          if(api.name&&fa.name!==api.name&&api.name.length>1) fa.name=api.name;
          // Devise du registre (ex. USX pour les cereales en cents) prioritaire sur l'unite indicative
          if(api.ccy) fa.ccy=api.ccy;
        }
      });
      // Add API assets not in frontend (new assets from backend)
      var frontendTickers={};
      INV_ASSETS.forEach(function(a){frontendTickers[a.ticker]=true;});
      loaded.assets.forEach(function(a){
        var dt=TICKER_MAP[a.ticker]||a.ticker;
        if(!frontendTickers[dt]){
          INV_ASSETS.push({
            ticker:dt,name:a.name||dt,cls:a.cls||'commodity',
            price:a.price!=null?a.price:null,ccy:a.ccy||'',
            chg:a.chg!=null?a.chg:null,chg7d:a.chg7d!=null?a.chg7d:null,
            spark:a.spark||[],
            expo:a.expo||[],sector:a.sector||'\u2014',
            geoScore:typeof a.geoScore==='number'?a.geoScore:null
          });
        }
      });
      changed=true;
    }

    // --- Alerts ---
    if(loaded.alerts&&Array.isArray(loaded.alerts)){
      INV_ALERTS=loaded.alerts;
      INV_ALERTS_META={computed_at:(raw.alerts&&raw.alerts.computed_at)||null,warming:!!(raw.alerts&&raw.alerts.warming)};
      changed=true;
    }
    if(raw.alerts&&raw.alerts.severity_counts){
      INV_KPI.alerts._serverCounts=raw.alerts.severity_counts;
      INV_KPI.alerts._serverTotal=raw.alerts.total||0;
    }

    // --- Insight ---
    if(loaded.insight&&loaded.insight.text){
      // Format model name → readable label
      var rawModel=loaded.insight.model||'';
      var modelLabel='Briefing GeopolAnalytics';
      if(rawModel.indexOf('/')>=0){
        var parts=rawModel.split('/');
        var name=parts[parts.length-1].replace(/:free$/i,'').replace(/:.*$/,'');
        // Capitalize and clean
        name=name.split('-').map(function(w){return w.charAt(0).toUpperCase()+w.slice(1);}).join(' ');
        modelLabel='Briefing GeopolAnalytics';
      }
      loaded.insight.model=modelLabel;
      // Format generated timestamp → relative time
      if(loaded.insight.generated&&loaded.insight.generated.indexOf('T')>=0){
        try{
          var gd=new Date(loaded.insight.generated);
          var now=new Date();
          var diffMin=Math.round((now-gd)/60000);
          if(diffMin<1) loaded.insight.generated=t('inv.report_just_now','\u00e0 l\'instant');
          else loaded.insight.generated=timeAgo(diffMin*60);
        }catch(e){}
      }
      INV_INSIGHT=loaded.insight;
      changed=true;
    }

    // --- Weak signals ---
    if(loaded.signals&&Array.isArray(loaded.signals)){
      INV_WEAK_SIGNALS=loaded.signals;
      changed=true;
    }

    // --- Reports (map API fields → display fields) ---
    if(loaded.reports&&Array.isArray(loaded.reports)&&loaded.reports.length>0){
      INV_REPORTS=loaded.reports.map(mapReport);
      changed=true;
    }

    // --- Facteur Z ---
    if(loaded.facteur_z&&Array.isArray(loaded.facteur_z)&&loaded.facteur_z.length>0){
      INV_FACTEUR_Z=loaded.facteur_z;
      changed=true;
    }

    // --- Sector Sentiment ---
    if(loaded.sector_sentiment&&Array.isArray(loaded.sector_sentiment)&&loaded.sector_sentiment.length>0){
      INV_SECTOR_SENTIMENT=loaded.sector_sentiment;
      changed=true;
    }

    // --- Emerging Signals ---
    if(loaded.emerging_signals&&Array.isArray(loaded.emerging_signals)){
      INV_EMERGING_SIGNALS=loaded.emerging_signals;
      changed=true;
    }

    // --- Risk History ---
    if(loaded.risk_history&&Array.isArray(loaded.risk_history)&&loaded.risk_history.length>0){
      INV_RISK_INDEX_HISTORY=loaded.risk_history.map(function(s){return s.value;});
      // Also feed KPI riskIndex sparkline
      INV_KPI.riskIndex.history=INV_RISK_INDEX_HISTORY.slice(-30);
      changed=true;
    }

    // --- Build timeline events from alerts ---
    if(INV_ALERTS.length>0){
      var now=Date.now();
      INV_TIMELINE_EVENTS=[];
      INV_ALERTS.forEach(function(a){
        if(a.severity==='critical'||a.severity==='high'){
          var ts=a.ts||a.timestamp||a.created_at||'';
          var daysAgo=0;
          if(ts){
            try{
              var d=new Date(ts);
              if(!isNaN(d.getTime())) daysAgo=Math.max(0,Math.round((now-d.getTime())/86400000));
            }catch(e){}
          }
          INV_TIMELINE_EVENTS.push({day:daysAgo,label:(a.title||'').substring(0,30),sev:a.severity});
        }
      });
      // Sort by day (most recent last) and keep max 10
      INV_TIMELINE_EVENTS.sort(function(a,b){return a.day-b.day;});
      INV_TIMELINE_EVENTS=INV_TIMELINE_EVENTS.slice(-10);
    }

    // --- Macro Pulse ---
    if(loaded.macro_pulse&&Array.isArray(loaded.macro_pulse)&&loaded.macro_pulse.length>0){
      INV_MACRO_PULSE=loaded.macro_pulse;
      // Update KPI vix/fg from macro pulse live data
      var _fgSet=false;
      loaded.macro_pulse.forEach(function(m){
        if(m.value==null) return;   // indicateur non disponible : le KPI garde son état, pas de valeur inventée
        if(m.id==='vix'&&INV_KPI.vix){INV_KPI.vix.value=m.value;if(m.history&&m.history.length)INV_KPI.vix.history=m.history;}
        if(m.id==='fg_market'&&INV_KPI.fearGreed){INV_KPI.fearGreed.value=m.value;if(m.history&&m.history.length)INV_KPI.fearGreed.history=m.history;_fgSet=true;}
      });
      if(!_fgSet){loaded.macro_pulse.forEach(function(m){if(m.id==='fg'&&m.value!=null&&INV_KPI.fearGreed&&!_fgSet){INV_KPI.fearGreed.value=m.value;if(m.history&&m.history.length)INV_KPI.fearGreed.history=m.history;_fgSet=true;}});}
      changed=true;
    }

    // --- Recompute KPIs from live data ---
    // Rendu meme si rien n'a change (tout en « warming ») : la page quittait
    // jamais l'etat « Chargement... »
    if(changed||!_apiLoaded){
      var avgRisk=0;
      if(INV_COUNTRIES.length>0){
        var totalRisk=0;
        INV_COUNTRIES.forEach(function(c){totalRisk+=(c.risk||0);});
        avgRisk=Math.round(totalRisk/INV_COUNTRIES.length);
      }
      INV_KPI.riskIndex.value=avgRisk||INV_KPI.riskIndex.value;
      // Flag si au moins un pays est en fallback risk — ou si les pays viennent
      // encore des valeurs de demonstration (cache serveur en cours de calcul)
      var countriesLive=!!(loaded.countries&&loaded.countries.length);
      INV_KPI.riskIndex._hasAnyFallback=!countriesLive||INV_COUNTRIES.some(function(c){return c.risk_source==='fallback';});
      INV_KPI.alerts.value=INV_KPI.alerts._serverTotal
        ?INV_KPI.alerts._serverTotal
        :INV_ALERTS.length;
      INV_KPI.signals.value=INV_WEAK_SIGNALS.filter(isWeakSignal).length;

      // Rebuild search universe
      var seen={};
      var newUniverse=[];
      INV_ASSETS.concat(INV_SEARCH_EXTRA).forEach(function(a){
        if(seen[a.ticker]) return;
        seen[a.ticker]=1;
        newUniverse.push({ticker:a.ticker,name:a.name,cls:a.cls,price:a.price,ccy:a.ccy,sector:a.sector,geoScore:a.geoScore});
      });
      // Keep stubs of tickers added from the SEC catalogue (not yet in /assets)
      INV_SEARCH_UNIVERSE.forEach(function(a){
        if(seen[a.ticker]) return;
        seen[a.ticker]=1;
        newUniverse.push(a);
      });
      // Replace universe (it's const so we mutate in-place)
      INV_SEARCH_UNIVERSE.length=0;
      newUniverse.forEach(function(a){INV_SEARCH_UNIVERSE.push(a);});

      _apiLoaded=true;
      _reconcileFilters();
      render();
    }
  });
}

var _loadError=false,_warming=false,_warmingRetry=null;
function renderLoadError(){
  var el=document.getElementById('invView');
  if(!el) return;
  el.innerHTML='<div class="inv-load-error" role="alert">'
    +'<div style="font-size:13px;color:var(--inv-text);margin-bottom:6px">'+escH(t('inv.load_error_title','Donn\u00e9es momentan\u00e9ment indisponibles'))+'</div>'
    +'<div style="font-size:11px;color:var(--inv-dim);margin-bottom:12px">'+escH(t('inv.load_error_msg','Le serveur ne r\u00e9pond pas. V\u00e9rifiez votre connexion ou r\u00e9essayez dans un instant.'))+'</div>'
    +'<button type="button" class="inv-retry-btn" data-action="retry-load">'+escH(t('inv.retry','R\u00e9essayer'))+'</button></div>';
}

// ═══════════════════════════════════════════════════════════════
// Init
// ═══════════════════════════════════════════════════════════════
function init(){
  loadState();
  applyVisualPrefs();
  // Apply hash if present
  var p=parseHash();
  if(p){
    if(p.detail) state.detail=p.detail;
    else{state.tab=p.tab;state.detail=null;}
  }
  initEvents();
  // Dictionnaire i18n arrive apres le premier rendu (1re visite, nouvelle version,
  // changement de langue via l'en-tete du site) : re-rendu dans la bonne langue
  document.addEventListener('i18n:ready',function(){if(_apiLoaded||_loadError) render();});
  renderMarketStatus();
  setInterval(renderMarketStatus,60000);
  // Start loading server prefs in parallel (will merge before API render)
  _loadServerPrefs();
  // Load live API data (async — single render when ready, no mock flash)
  loadFromAPI();
  // Re-measure tab highlight after fonts loaded
  if(document.fonts&&document.fonts.ready){
    document.fonts.ready.then(function(){updateTabHighlight();});
  }
}

if(document.readyState==='loading'){
  document.addEventListener('DOMContentLoaded',init);
} else {
  init();
}

// Export for other segments
window.INV={
  state:state,render:render,escH:escH,fmt:fmt,riskColor:riskColor,cssAlpha:cssAlpha,
  kpiColor:kpiColor,sevHTML:sevHTML,tagHTML:tagHTML,countryBadgeHTML:countryBadgeHTML,
  deltaHTML:deltaHTML,tickerColor:tickerColor,invResolveAsset:invResolveAsset,
  invSimScore:invSimScore,getInvLang:getInvLang,
  // S2 charts
  sparkSVG:sparkSVG,areaChartSVG:areaChartSVG,candlestickSVG:candlestickSVG,heatmapHTML:heatmapHTML,
  countryMiniMapSVG:countryMiniMapSVG,riskGaugeSVG:riskGaugeSVG,
  miniGaugeSVG:miniGaugeSVG,ringChartSVG:ringChartSVG,
  barHTML:barHTML,segmentedHTML:segmentedHTML,panelHTML:panelHTML,
  // navigation
  goCountry:goCountry,goSector:goSector,goAsset:goAsset,goAlerts:goAlerts,
  goReportsView:goReportsView,back:back,setTab:setTab,setHash:setHash,
  addWatch:addWatch,removeWatch:removeWatch,addPosition:addPosition,removePosition:removePosition,
  // data
  COUNTRIES:INV_COUNTRIES,SECTORS:INV_SECTORS,HEATMAP:INV_HEATMAP,ASSETS:INV_ASSETS,
  INSIGHT:INV_INSIGHT,ALERTS:INV_ALERTS,REPORTS:INV_REPORTS,WEAK_SIGNALS:INV_WEAK_SIGNALS,
  RISK_HISTORY:INV_RISK_INDEX_HISTORY,TIMELINE_EVENTS:INV_TIMELINE_EVENTS,
  KPI:INV_KPI,SEARCH_UNIVERSE:INV_SEARCH_UNIVERSE,
  COUNTRY_FACTORS:INV_COUNTRY_FACTORS,SIM_PRESETS:INV_SIM_PRESETS,
  FACTEUR_Z:INV_FACTEUR_Z,MACRO_PULSE:INV_MACRO_PULSE,
  COUNTRY_SITES:INV_COUNTRY_SITES,COUNTRY_MACRO:INV_COUNTRY_MACRO,
};

})();
