"""
Trade-Bot v2.2 — calcul et publication de l'inertie mesurée et du modèle organisationnel (PR A1).

Deux temps :
- chaque jour (tâche `geopol.tradebot.compute_inertia`, après l'archive des cours) : base de chaque actif suivi, couplage aux
  niveaux de l'organisation, ajustement, puis sens des flux du système depuis 1999 -> `tradebot:inertia:base` et
  `tradebot:organisation:flows` ;
- à chaque scan (v2_inputs.evaluate_all) : causes d'accélération du moment, mémoire des causes, couche effective et cohérence
  interne -> `tradebot:inertia:latest`, et archive des observations.

En A1, rien de cela ne changeait une décision. Depuis la v2.2 (S2), le moteur v2 décide au rythme mesuré (rhythm.py) :
le scan lit d'abord la couche effective et l'horizon de chaque actif (scan_rhythm), calcule ses contributions, puis ajoute la
cohérence de l'organisation et publie (finish_scan). Une couche peut toujours être épinglée à la main dans le tableau de bord
super-administrateur.
"""

import json
import logging
import time
from datetime import date, datetime, time as dtime, timezone
from typing import Callable, Dict, List, Optional

from Flask.lib import facteur_z

from . import inertia as I
from . import organisation as O
from .rhythm import recent_closes
from .utils import safe_json

logger = logging.getLogger(__name__)

PRICE_SOURCE = 'prices:yfinance'
KEY_BASE = 'tradebot:inertia:base'
KEY_FLOWS = 'tradebot:organisation:flows'
KEY_LATEST = 'tradebot:inertia:latest'
KEY_STATE = 'tradebot:inertia:state'
KEY_PINS = 'tradebot:inertia:pins'           # épinglages manuels : sans durée de vie
KEY_PIN_LOG = 'tradebot:inertia:pin_log'
BASE_TTL = 3 * 86400
LATEST_TTL = 2 * 3600
STATE_TTL = 30 * 86400
PIN_LOG_MAX = 200
ROW_LIMIT = 6000                              # 2015 à 2026 : environ 3 000 séances (4 300 pour une crypto)
FLOW_START = date(1998, 12, 1)
FLOW_ROW_LIMIT = 8000
FZ_KEY = facteur_z.FZ_KEY
FZ_HISTORY_KEY = facteur_z.FZ_HISTORY_KEY


def _utc(d: date) -> datetime:
    return datetime.combine(d, dtime(), tzinfo=timezone.utc)


def asset_symbol(cfg: dict) -> Optional[str]:
    tickers = (cfg or {}).get('tickers') or []
    return str(tickers[0]).strip().upper() if tickers else None


def asset_sector(cfg: dict, symbol: Optional[str]) -> Optional[str]:
    """Secteur du registre, sinon celui que le classifieur connaît pour le symbole (contrats à terme, ETF)."""
    sector = (cfg or {}).get('sector')
    if sector and sector != 'other':
        return sector
    try:
        from Flask.modules.economic.services.ticker_classifier import _ETF_SECTOR, _FUTURES_SECTOR
    except Exception:
        return None
    return _FUTURES_SECTOR.get(symbol) or _ETF_SECTOR.get(symbol)


def _closes(store, symbol: str, since: date, limit: int = ROW_LIMIT):
    try:
        return I.closes_from_rows(store.rows(PRICE_SOURCE, symbol, since=_utc(since), limit=limit))
    except Exception as exc:
        logger.warning('[INERTIE] %s : lecture de l\'archive impossible : %s', symbol, exc)
        return []


def _decode(v):
    return v.decode() if isinstance(v, bytes) else v


def load_pins(rc) -> Dict[str, str]:
    try:
        raw = rc.hgetall(KEY_PINS) or {}
    except Exception:
        return {}
    return {_decode(k): _decode(v) for k, v in raw.items() if _decode(v) in I.LAYER_ORDER}


def set_pin(rc, asset_id: str, layer: Optional[str], author: str = '', note: str = '') -> dict:
    """Épingle (ou désépingle, layer=None) la couche d'un actif ; chaque geste est journalisé."""
    if layer is not None and layer not in I.LAYER_ORDER:
        raise ValueError('couche inconnue')
    previous = load_pins(rc).get(asset_id)
    if layer is None:
        rc.hdel(KEY_PINS, asset_id)
    else:
        rc.hset(KEY_PINS, asset_id, layer)
    entry = {'at': datetime.now(timezone.utc).isoformat(), 'asset_id': asset_id, 'from': previous, 'to': layer,
             'author': author[:80], 'note': note[:300]}
    rc.lpush(KEY_PIN_LOG, json.dumps(entry, ensure_ascii=False))
    rc.ltrim(KEY_PIN_LOG, 0, PIN_LOG_MAX - 1)
    # Effet immédiat sur la base publiée, sans attendre le calcul quotidien
    base = safe_json(rc.get(KEY_BASE))
    b = (base or {}).get('assets', {}).get(asset_id) if isinstance(base, dict) else None
    if isinstance(b, dict):
        if layer is not None:
            b.update(pin=layer, layer_base=layer, source='pin')
        else:
            b.update(pin=None, layer_base=b.get('layer_measured') or b.get('layer_declared') or 'medium',
                     source='measured' if b.get('layer_measured') else 'declared')
        rc.setex(KEY_BASE, BASE_TTL, json.dumps(base, ensure_ascii=False, default=str))
    return entry


# ── Base quotidienne ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _factor_returns(store, since: date) -> Dict[str, Dict[date, float]]:
    out = {}
    for name, symbol in O.FACTOR_SYMBOLS.items():
        out[name] = O.returns_by_date(_closes(store, symbol, since), level=symbol in O.LEVEL_FACTORS)
    return out


def compute_base(store, tracked: Dict[str, dict], pins: Optional[Dict[str, str]] = None,
                 now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    pins = pins or {}
    symbols = {aid: asset_symbol(cfg) for aid, cfg in tracked.items()}
    sectors = {aid: asset_sector(cfg, symbols[aid]) for aid, cfg in tracked.items()}
    closes = {aid: _closes(store, sym, I.LONG_START) for aid, sym in symbols.items() if sym}
    raws = {aid: I.raw_measure(c) for aid, c in closes.items() if c}
    priors = I.sector_priors(raws, sectors)

    # Facteurs : le système (premier symbole qui a une base), les niveaux mécaniste et professionnel, les secteurs
    system_symbol, system_closes = None, []
    for sym in O.SYSTEM_SYMBOLS:
        c = _closes(store, sym, I.LONG_START)
        if len([1 for d, _ in c if d >= I.BASE_START]) >= I.MIN_SESSIONS:
            system_symbol, system_closes = sym, c
            break
    factors = _factor_returns(store, I.LONG_START)
    factors['sys'] = O.returns_by_date(system_closes)
    system_base = I.finalize(I.raw_measure(system_closes), 'medium') if system_closes else {}
    system_h = system_base.get('h_star')
    sector_returns: Dict[str, Dict[date, float]] = {}

    assets = {}
    for aid, cfg in tracked.items():
        sym, sector, cls = symbols[aid], sectors[aid], (cfg or {}).get('class', '')
        raw = raws.get(aid)
        if raw is None:
            pin = pins.get(aid)
            declared = cfg.get('layer') if cfg.get('layer') in I.LAYER_ORDER else 'medium'
            base = {'sessions': 0, 'h_star': None, 'momentum': False, 'layer_measured': None, 'layer_declared': declared,
                    'pin': pin, 'layer_base': pin or declared, 'source': 'pin' if pin else 'declared',
                    'reason': 'aucune séance archivée'}
        else:
            base = I.finalize(raw, cfg.get('layer'), priors.get(sector), pins.get(aid))
        etf = O.SECTOR_ETF.get(sector) if cls in O.DIVISIONAL_CLASSES else None
        if etf == sym:
            etf = None
        if etf and etf not in sector_returns:
            sector_returns[etf] = O.returns_by_date(_closes(store, etf, I.LONG_START))
        rets = O.returns_by_date(closes.get(aid) or [])
        sec = sector_returns.get(etf) if etf else None
        c_base = O.coupling(rets, factors, sec, start=I.BASE_START)
        c_recent = O.coupling(rets, factors, sec, last_n=O.RECENT_SESSIONS)
        fam, share = O.dominant(c_base['shares']) if c_base else (None, None)
        rhythm = O.structural_rhythm(fam, base.get('h_star'), system_h)
        # v2.2 : dernières clôtures, pour le momentum de chaque scan à l'horizon propre de l'actif (rhythm.momentum_input)
        assets[aid] = dict(base, symbol=sym, sector=sector, asset_class=cls, crypto=cls == 'crypto',
                           recent_closes=recent_closes(closes.get(aid) or []), organisation={
            'coupling': c_base, 'fit': O.fit_index(c_base, c_recent), 'dominant': fam, 'dominant_share': share,
            'sector_factor': etf, 'rhythm': rhythm, 'rhythm_layer': I.layer_of(rhythm),
            'a_priori': O.a_priori_exposure(aid, cfg, has_fz_sector=bool(I.FZ_SECTOR.get(sector or ''))),
        })
    return {'computed_at': now.isoformat(), 'base_start': I.BASE_START.isoformat(), 'long_start': I.LONG_START.isoformat(),
            'system': {'symbol': system_symbol, 'h_star': system_h, 'layer': system_base.get('layer_measured')},
            'assets': assets}


def compute_flows(store) -> dict:
    """Sens des flux du système depuis 1999 : S&P 500 et ETF sectoriels SPDR, en semaines."""
    system = O.weekly_returns(_closes(store, O.FLOW_SYSTEM, FLOW_START, FLOW_ROW_LIMIT))
    groups = {s: O.weekly_returns(_closes(store, s, FLOW_START, FLOW_ROW_LIMIT)) for s in O.GROUP_SYMBOLS}
    groups = {s: g for s, g in groups.items() if g}
    series = O.flow_series(system, groups)
    return {'system': O.FLOW_SYSTEM, 'groups': sorted(groups), 'window_weeks': O.FLOW_WINDOW,
            'regime': O.flow_regime(series), 'series': [[p['week'], p['common'], p['asym']] for p in series]}


def run_and_publish(store=None, rc=None, tracked: Optional[dict] = None, now: Optional[datetime] = None) -> dict:
    started = time.monotonic()
    if store is None:
        from Flask.modules.archive.store import PgArchiveStore
        store = PgArchiveStore()
    if rc is None:
        from Flask.utils.redis_cache import redis_conn
        rc = redis_conn()
    if tracked is None:
        from .config import get_tracked_assets
        tracked = get_tracked_assets()
    now = now or datetime.now(timezone.utc)
    base = compute_base(store, tracked, load_pins(rc), now)
    flows = compute_flows(store)
    flows['computed_at'] = now.isoformat()
    regime = flows['regime']
    base['flow'] = {k: regime.get(k) for k in ('regime', 'week', 'asym', 'z', 'common', 'common_percentile')}
    rc.setex(KEY_BASE, BASE_TTL, json.dumps(base, ensure_ascii=False, default=str))
    rc.setex(KEY_FLOWS, BASE_TTL, json.dumps(flows, ensure_ascii=False, default=str))
    sources: Dict[str, int] = {}
    for a in base['assets'].values():
        sources[a['source']] = sources.get(a['source'], 0) + 1
    return {'ok': True, 'assets': len(base['assets']), 'sources': sources, 'system': base['system'],
            'flow_regime': flows['regime'].get('regime'), 'flow_points': len(flows['series']),
            'seconds': round(time.monotonic() - started, 1)}


# ── À chaque scan ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def fz_readings(rc, now: Optional[datetime] = None) -> Dict[str, dict]:
    """{secteur Facteur Z: {'z', 'dz_24h'}} : niveau actuel et variation sur 24 h (historique par secteur), par le
    lecteur unique du Facteur Z ; {} si le Facteur Z est absent ou périmé (contrat Investo-Meter, I-1 : la cause
    d'accélération est retirée plutôt que servie sur une valeur ancienne)."""
    now = now or datetime.now(timezone.utc)
    return {sid: {'z': info['z'], 'dz_24h': info.get('dz_24h')}
            for sid, info in facteur_z.fresh_sectors(rc, now).items()}


def scan_rhythm(rc, contexts: Dict[str, dict], now: Optional[datetime] = None) -> dict:
    """Couche effective de chaque actif au scan, AVANT ses contributions : couche de base, causes d'accélération du moment
    et leur mémoire, horizon effectif.

    contexts : {actif: {'news_total', 'news_mean', 'omega', 'country_press'}}.
    Rend {'assets': {actif: lecture compacte}, 'flow': régime du sens des flux, 'states': mémoire des causes à écrire,
    'base': base de chaque actif} ; {} sans base publiée."""
    now = now or datetime.now(timezone.utc)
    base = safe_json(rc.get(KEY_BASE))
    if not isinstance(base, dict) or not isinstance(base.get('assets'), dict):
        return {}
    fz = fz_readings(rc, now)
    flow = base.get('flow')
    try:
        raw_state = rc.hgetall(KEY_STATE) or {}
    except Exception:
        raw_state = {}
    states = {_decode(k): safe_json(v) for k, v in raw_state.items()}
    out, new_states, bases = {}, {}, {}
    stamp = now.isoformat()
    for aid, ctx in contexts.items():
        b = base['assets'].get(aid)
        if not isinstance(b, dict):
            continue
        bases[aid] = b
        sector = I.FZ_SECTOR.get(b.get('sector') or '')
        f = fz.get(sector) or {}
        org = b.get('organisation') or {}
        causes = [I.vol_cause(b.get('vol_ratio')),
                  I.fz_cause(f.get('z'), f.get('dz_24h'), sector) if sector else None,
                  I.press_cause(ctx.get('news_total'), ctx.get('news_mean')),
                  I.country_press_cause(ctx.get('country_press')),
                  I.omega_cause(ctx.get('omega')),
                  I.decoupling_cause(org.get('fit')),
                  I.flow_cause(flow)]
        state, effective = I.update_state(states.get(aid), [c for c in causes if c], now,
                                          I.half_life_days(b, crypto=bool(b.get('crypto'))))
        new_states[aid] = state
        eff = I.effective_layer(b.get('layer_base') or 'medium', effective)
        out[aid] = {'declared': b.get('layer_declared'), 'base': b.get('layer_base'), 'source': b.get('source'),
                    'layer': eff['layer'], 'steps': eff['steps'], 'durable': eff['durable'], 'h_star': b.get('h_star'),
                    'causes': [[c['cause'], c['steps'], c['status'], c['durable']] for c in effective],
                    'new_acceleration': any(c['status'] == 'active' and c['since'] == stamp for c in effective),
                    'coherence': None,
                    'decoupled': bool((org.get('fit') or {}).get('decoupled')), 'dominant': org.get('dominant')}
    return {'assets': out, 'flow': flow, 'states': new_states, 'base': bases}


def add_coherence(reading: dict, base_asset: dict, contributions) -> Optional[float]:
    """Cohérence interne de l'organisation sur l'actif, pondérée par son couplage mesuré et son exposition déclarée."""
    org = (base_asset or {}).get('organisation') or {}
    weights = dict((org.get('coupling') or {}).get('shares') or {})
    weights.update(org.get('a_priori') or {})
    coh = O.coherence(contributions or [], weights)
    reading['coherence'] = coh['value'] if coh else None
    return reading['coherence']


def finish_scan(rc, scan: dict, now: Optional[datetime] = None) -> None:
    """Publie la lecture du scan (tradebot:inertia:latest) et la mémoire des causes."""
    if not scan or not scan.get('assets'):
        return
    now = now or datetime.now(timezone.utc)
    try:
        pipe = rc.pipeline()
        for aid, state in (scan.get('states') or {}).items():
            if state:
                pipe.hset(KEY_STATE, aid, json.dumps(state, ensure_ascii=False))
            else:
                pipe.hdel(KEY_STATE, aid)
        pipe.expire(KEY_STATE, STATE_TTL)
        pipe.setex(KEY_LATEST, LATEST_TTL, json.dumps({'computed_at': now.isoformat(), 'flow': scan.get('flow'),
                                                       'assets': scan['assets']}, ensure_ascii=False))
        pipe.execute()
    except Exception as exc:
        logger.debug('[INERTIE] publication du scan : %s', exc)


def scan_update(rc, contexts: Dict[str, dict], persist: bool = True, now: Optional[datetime] = None) -> dict:
    """Les trois temps d'un scan à la suite (rythme, cohérence, publication), pour un appelant qui a déjà ses contributions.

    contexts : {actif: {'news_total', 'news_mean', 'omega', 'contributions'}}.
    Rend {'assets': {actif: lecture compacte}, 'flow': régime du sens des flux} ({} sans base publiée)."""
    now = now or datetime.now(timezone.utc)
    scan = scan_rhythm(rc, contexts, now)
    if not scan:
        return {}
    for aid, reading in scan['assets'].items():
        add_coherence(reading, scan['base'].get(aid), (contexts.get(aid) or {}).get('contributions'))
    if persist:
        finish_scan(rc, scan, now)
    return {'assets': scan['assets'], 'flow': scan['flow']}


# ── Tableau de bord super-administrateur ──────────────────────────────────────────────────────────────────────────────────

def dashboard_payload(rc, tracked: Dict[str, dict]) -> dict:
    """Base du jour, lecture du dernier scan et journal des épinglages, par actif suivi (tableau de bord)."""
    base = safe_json(rc.get(KEY_BASE)) or {}
    latest = safe_json(rc.get(KEY_LATEST)) or {}
    b_assets = base.get('assets') or {}
    l_assets = latest.get('assets') or {}
    rows = []
    for aid, cfg in sorted(tracked.items()):
        b = b_assets.get(aid) or {}
        org = b.get('organisation') or {}
        coupling = org.get('coupling') or {}
        rows.append({
            'asset_id': aid, 'label': (cfg or {}).get('label') or aid, 'symbol': b.get('symbol') or asset_symbol(cfg),
            'sector': b.get('sector'), 'asset_class': (cfg or {}).get('class'),
            'declared': b.get('layer_declared') or (cfg or {}).get('layer'), 'measured': b.get('layer_measured'),
            'base': b.get('layer_base'), 'source': b.get('source'), 'pin': b.get('pin'), 'reason': b.get('reason'),
            'h_star': b.get('h_star'), 'rho_star': b.get('rho_star'), 'significant': b.get('significant') or [],
            'sessions': b.get('sessions'), 'sigma': b.get('sigma'), 'vol_ratio': b.get('vol_ratio'),
            'dominant': org.get('dominant'), 'dominant_share': org.get('dominant_share'),
            'shares': coupling.get('shares'), 'r2': coupling.get('r2'), 'fit': org.get('fit'),
            'rhythm': org.get('rhythm'), 'rhythm_layer': org.get('rhythm_layer'), 'a_priori': org.get('a_priori'),
            'sector_factor': org.get('sector_factor'), 'latest': l_assets.get(aid),
        })
    try:
        log = [safe_json(x) for x in (rc.lrange(KEY_PIN_LOG, 0, 19) or [])]
    except Exception:
        log = []
    return {'computed_at': base.get('computed_at'), 'scanned_at': latest.get('computed_at'),
            'base_start': base.get('base_start'), 'system': base.get('system'), 'flow': base.get('flow'),
            'families': O.FAMILIES, 'layers': I.LAYER_LABELS, 'assets': rows, 'pin_log': [e for e in log if e]}
