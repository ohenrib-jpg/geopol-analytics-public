"""
Trade-Bot v2.2 — inertie MESURÉE de chaque actif (PR A1, 10 octobre 2026).

Jusqu'ici, la couche d'inertie (rapide, moyenne, lente) était DÉCLARÉE : écrite à la main pour les actifs statiques, fixée par
la stratégie de découverte pour ceux du registre. Elle règle pourtant l'horizon (3, 7 ou 14 jours) et les stops (3, 5 ou 8 %)
du carnet v2. Ce module la mesure sur la série de chaque actif et détecte ses changements de vitesse, « le cœur du moteur ».

Base (depuis le 1er janvier 2025, séances closes de `series_archive`)
- σ : écart-type robuste des rendements logarithmiques quotidiens (1,4826 × écart absolu médian).
- Profil de persistance : pour chaque h de HORIZONS, corrélation entre le rendement des h séances passées et celui des h
  suivantes (momentum en série temporelle, Moskowitz, Ooi et Pedersen, 2012). Les fenêtres glissent d'une séance : le nombre
  effectif de paires indépendantes vaut environ (N − 2h) / h.
- A priori : le même profil sur l'historique long de l'actif (2015 à 2024), pondéré par son nombre effectif de paires mais
  plafonné à celui de la base : la période 2025-2026 garde au moins la moitié du poids. Puis le secteur, poids K :
      ρ_h = (n_base·ρ_base + min(n_long, n_base)·ρ_long + K·médiane du secteur) / (n_base + min(n_long, n_base) + K).
- Horizon propre h* = l'horizon où ρ_h est le plus fort parmi ceux qui sont SIGNIFICATIFS : t = ρ_h·√n ≥ 2, n étant le
  nombre effectif de paires retenues. Un horizon long demande beaucoup d'historique pour être établi ; le bruit d'une série
  à retour à la moyenne ne passe pas. Sans horizon significatif, l'actif n'a pas de persistance mesurable : le momentum n'a
  pas de sens pour lui.
- v2.3 (décision B1 du 21/10/2026) : le MOMENTUM ne dépend plus de la significativité. Son horizon est h* s'il existe
  (confiance 1), sinon l'horizon de persistance positive la mieux établie (t le plus fort) ; sa confiance min(1, t / 2)
  réduit son poids (engine_v2). Avec h* seul, presque aucun actif n'avait de
  momentum (environ 200 séances de base), et la couche tactique du moteur était vide depuis le 16/10/2026.
- Couche mesurée : h* ≤ 5 séances → rapide ; ≤ 20 → moyenne ; au-delà → lente. Sans h*, la couche déclarée reste en vigueur,
  marquée comme telle. Un épinglage manuel (super-administrateur) l'emporte sur tout.

Accélération (changement de vitesse)
- volatilité : σ des 20 dernières séances / σ de base ≥ 1,5 → une couche plus rapide ; ≥ 2,5 → deux ;
- Facteur Z du secteur (Investo-Meter) : |z| ≥ 1,2 (dissonance presse / réseaux) ou |Δz sur 24 h| ≥ 1 → une couche ;
- flambée de presse sur l'actif : articles sur 3 jours ≥ 3 × sa moyenne propre, et au moins 3 → une couche (une annonce
  comme celle d'un vaccin) ;
- OMEGA : appréciation directionnelle de force ≥ 0,5 sur l'actif → une couche ;
- v2.2 : découplage de l'actif d'avec son organisation (organisation.fit_index) → une couche ; inversion du sens des flux
  (les groupes mènent le système) → une couche pour tous les actifs.
- Une cause qui cesse garde son effet pendant une demi-vie (h* séances), puis s'éteint : accélération TEMPORAIRE. Une cause
  active depuis plus de 3·h* séances est DURABLE (changement de régime) : la base glissante finira par l'absorber.
- Les causes ne s'additionnent pas : la plus forte fixe le décalage, plafonné à deux couches.

Module pur : ni Redis ni PostgreSQL (lecture et publication : Flask/modules/tradebot/inertia_runner.py).
"""

import math
from datetime import date, datetime
from statistics import median
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

HORIZONS = (1, 2, 3, 5, 10, 20, 40, 60)
BASE_START = date(2025, 1, 1)
LONG_START = date(2015, 1, 1)  # a priori propre à l'actif : la décennie précédant la base
MIN_SESSIONS = 120            # environ six mois de séances : en deçà, pas de mesure
MIN_PAIRS = 10                # paires minimales pour une corrélation à un horizon
SHRINK_K = 8.0
T_MIN = 2.0
LAYER_ORDER = ('fast', 'medium', 'slow')
LAYER_LABELS = {'fast': 'rapide', 'medium': 'moyenne', 'slow': 'lente'}
LAYER_SESSIONS = {'fast': 3, 'medium': 10, 'slow': 30}     # demi-vie par défaut quand l'actif n'a pas de h*
VOL_WINDOW = 20
VOL_STEPS = ((2.5, 2), (1.5, 1))
FZ_DIVERGE = 1.2
FZ_JUMP = 1.0
PRESS_RATIO = 3.0
PRESS_MIN = 3
OMEGA_SCORE = 0.5
DURABLE_FACTOR = 3.0
MAX_STEPS = 2
CALENDAR_PER_SESSION = 7.0 / 5.0     # séances de bourse → jours calendaires (les cryptos cotent tous les jours)

# Secteurs du Trade-Bot → secteurs du Facteur Z de l'Investo-Meter (investo:facteur_z)
FZ_SECTOR = {'tech': 'tech', 'semi': 'semi', 'energy': 'energy', 'metals': 'metals', 'rare': 'rare', 'agri': 'agri',
             'defense': 'defense', 'health': 'health', 'telecom': 'tech'}


# ── Séries ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _finite(x) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def closes_from_rows(rows: Iterable[dict]) -> List[Tuple[date, float]]:
    """Clôtures (ajustées de préférence) des séances closes d'une série `series_archive`, dans l'ordre chronologique.
    Une séance provisoire (`partial`) ou un cours non positif est écarté : le logarithme en a besoin."""
    out = {}
    for row in rows or ():
        value = row.get('value') if isinstance(row, dict) else None
        if not isinstance(value, dict) or value.get('partial'):
            continue
        price = _finite(value.get('adj_close'))
        if price is None or price <= 0:
            price = _finite(value.get('close'))
        if price is None or price <= 0:
            continue
        ts = row.get('ts')
        day = ts.date() if isinstance(ts, datetime) else ts
        if isinstance(day, date):
            out[day] = price
    return sorted(out.items())


def log_returns(prices: Sequence[float]) -> List[float]:
    return [math.log(prices[i] / prices[i - 1]) for i in range(1, len(prices))]


def robust_sigma(returns: Sequence[float]) -> Optional[float]:
    """1,4826 × écart absolu médian : insensible aux quelques séances extrêmes qui gonflent l'écart-type."""
    if len(returns) < 10:
        return None
    med = median(returns)
    mad = median(abs(r - med) for r in returns)
    return 1.4826 * mad if mad > 0 else None


def _corr(x: Sequence[float], y: Sequence[float]) -> Optional[float]:
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx <= 0 or syy <= 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def persistence_profile(prices: Sequence[float], horizons: Sequence[int] = HORIZONS) -> Dict[int, dict]:
    """{h: {'rho', 'n_eff'}} : corrélation entre le rendement des h séances passées et celui des h suivantes."""
    lp = [math.log(p) for p in prices]
    n = len(lp)
    out = {}
    for h in horizons:
        pairs = n - 2 * h
        if pairs < MIN_PAIRS:
            out[h] = {'rho': None, 'n_eff': 0.0}
            continue
        past = [lp[i - h] - lp[i - 2 * h] for i in range(2 * h, n)]
        nxt = [lp[i] - lp[i - h] for i in range(2 * h, n)]
        out[h] = {'rho': _corr(past, nxt), 'n_eff': pairs / h}
    return out


def blend(base: Dict[int, dict], long: Optional[Dict[int, dict]] = None, prior: Optional[Dict[int, float]] = None,
          k: float = SHRINK_K) -> Dict[int, dict]:
    """{h: {'rho', 'n', 't'}} : profil de la base rapproché de l'historique long de l'actif (poids plafonné à celui de la
    base) puis de la médiane du secteur (poids K, 0 sans secteur connu)."""
    long, prior = long or {}, prior or {}
    out = {}
    for h, info in base.items():
        rho_b, n_b = info.get('rho'), info.get('n_eff') or 0.0
        if rho_b is None:
            continue
        num, n = n_b * rho_b, n_b
        lg = long.get(h) or {}
        if lg.get('rho') is not None:
            w = min(lg.get('n_eff') or 0.0, n_b)
            num, n = num + w * lg['rho'], n + w
        rho = (num + k * float(prior.get(h, 0.0))) / (n + k)
        out[h] = {'rho': rho, 'n': n, 't': rho * math.sqrt(n)}
    return out


def own_horizon(blended: Dict[int, dict]) -> Tuple[Optional[int], Optional[float]]:
    """(h*, ρ*) : la persistance la plus forte parmi les horizons significatifs ; (None, ρ max) s'il n'y en a pas."""
    if not blended:
        return None, None
    significant = {h: v['rho'] for h, v in blended.items() if v['t'] >= T_MIN and v['rho'] > 0}
    if not significant:
        return None, max(v['rho'] for v in blended.values())
    h = max(significant, key=lambda k: (significant[k], -k))
    return h, significant[h]


def momentum_horizon(blended: Dict[int, dict]) -> Tuple[Optional[int], Optional[float], Optional[float]]:
    """v2.3 (décision B1 du 21/10/2026) : (h, ρ, confiance) du momentum. Un horizon significatif (h*) donne la confiance
    pleine ; sinon, l'horizon de persistance positive la mieux établie (t le plus fort), avec la confiance min(1, t / T_MIN)
    qui réduit le poids du momentum au lieu de le couper. Aucune persistance positive : actif à retour à la moyenne, pas de
    momentum (None)."""
    h_star, rho_star = own_horizon(blended)
    if h_star is not None:
        return h_star, rho_star, 1.0
    positive = {h: v for h, v in blended.items() if v['rho'] > 0}
    if not positive:
        return None, None, None
    # Sans horizon significatif : la persistance la mieux établie (t le plus fort), pas le ρ le plus fort, que le bruit
    # des horizons longs (peu de paires indépendantes) gonfle
    h = max(positive, key=lambda k: (positive[k]['t'], -k))
    return h, positive[h]['rho'], round(min(1.0, max(0.0, positive[h]['t'] / T_MIN)), 3)


def layer_of(h_sessions: Optional[float]) -> Optional[str]:
    if h_sessions is None:
        return None
    return 'fast' if h_sessions <= 5 else 'medium' if h_sessions <= 20 else 'slow'


def shift(layer: str, steps: int) -> str:
    """Couche décalée de `steps` crans vers la plus rapide."""
    idx = LAYER_ORDER.index(layer) if layer in LAYER_ORDER else 1
    return LAYER_ORDER[max(0, idx - max(0, int(steps)))]


# ── Base ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def raw_measure(closes: Sequence[Tuple[date, float]], base_start: date = BASE_START, long_start: date = LONG_START) -> dict:
    """Mesure propre à l'actif, avant tout rapprochement : séances, σ, profils de persistance (base et historique long),
    rapport de volatilité récente."""
    window = [(d, p) for d, p in closes if d >= base_start]
    older = [p for d, p in closes if long_start <= d < base_start]
    prices = [p for _, p in window]
    rets = log_returns(prices)
    sigma = robust_sigma(rets)
    recent = log_returns([p for _, p in closes[-(VOL_WINDOW + 1):]])
    sigma_recent = robust_sigma(recent)
    return {
        'sessions': len(window),
        'sessions_long': len(older),
        'first': window[0][0].isoformat() if window else None,
        'last': window[-1][0].isoformat() if window else None,
        'sigma': sigma,
        'sigma_recent': sigma_recent,
        'vol_ratio': (sigma_recent / sigma) if sigma and sigma_recent else None,
        'profile': persistence_profile(prices) if len(window) >= MIN_SESSIONS else {},
        'profile_long': persistence_profile(older) if len(older) >= MIN_SESSIONS else {},
    }


def sector_priors(raws: Dict[str, dict], sector_of: Dict[str, str]) -> Dict[str, Dict[int, float]]:
    """Profil médian de chaque secteur, sur les actifs du secteur qui ont une mesure."""
    by_sector: Dict[str, Dict[int, List[float]]] = {}
    for asset_id, raw in raws.items():
        sector = sector_of.get(asset_id)
        if not sector:
            continue
        for h, info in (raw.get('profile') or {}).items():
            if info.get('rho') is not None:
                by_sector.setdefault(sector, {}).setdefault(h, []).append(info['rho'])
    return {s: {h: median(v) for h, v in hs.items()} for s, hs in by_sector.items()}


def finalize(raw: dict, declared: Optional[str], prior: Optional[Dict[int, float]] = None, pin: Optional[str] = None) -> dict:
    """Mesure de base publiée : couche mesurée, couche retenue et sa source (épinglage, mesure, déclaration)."""
    declared = declared if declared in LAYER_ORDER else 'medium'
    blended = blend(raw.get('profile') or {}, raw.get('profile_long'), prior)
    h_star, rho_star = own_horizon(blended)
    h_mom, rho_mom, conf_mom = momentum_horizon(blended) if raw.get('sessions', 0) >= MIN_SESSIONS else (None, None, None)
    measured = layer_of(h_star)
    if raw.get('sessions', 0) < MIN_SESSIONS:
        reason = f"historique insuffisant ({raw.get('sessions', 0)} séances, {MIN_SESSIONS} requises)"
    elif h_star is None:
        reason = 'aucun horizon de persistance significatif'
    else:
        reason = None
    if pin in LAYER_ORDER:
        layer, source = pin, 'pin'
    elif measured:
        layer, source = measured, 'measured'
    else:
        layer, source = declared, 'declared'
    return {
        'sessions': raw.get('sessions', 0), 'first': raw.get('first'), 'last': raw.get('last'),
        'sigma': _round(raw.get('sigma'), 6), 'sigma_recent': _round(raw.get('sigma_recent'), 6),
        'vol_ratio': _round(raw.get('vol_ratio'), 3),
        'sessions_long': raw.get('sessions_long', 0),
        'profile': {str(h): _round(info.get('rho'), 4) for h, info in (raw.get('profile') or {}).items()},
        'profile_long': {str(h): _round(info.get('rho'), 4) for h, info in (raw.get('profile_long') or {}).items()},
        'profile_blended': {str(h): _round(v['rho'], 4) for h, v in blended.items()},
        't_stats': {str(h): _round(v['t'], 2) for h, v in blended.items()},
        'significant': sorted(h for h, v in blended.items() if v['t'] >= T_MIN and v['rho'] > 0),
        'h_star': h_star, 'rho_star': _round(rho_star, 4), 'momentum': h_mom is not None,
        # v2.3 (B1) : horizon du momentum (persistance la plus positive) et sa confiance ; la couche reste sur h*
        'h_momentum': h_mom, 'rho_momentum': _round(rho_mom, 4), 'momentum_confidence': conf_mom,
        'layer_measured': measured, 'layer_declared': declared, 'pin': pin if pin in LAYER_ORDER else None,
        'layer_base': layer, 'source': source, 'reason': reason,
    }


def half_life_days(base: dict, crypto: bool = False) -> float:
    """Demi-vie d'une accélération, en jours calendaires : h* séances, ou la durée nominale de la couche retenue."""
    sessions = base.get('h_star') or LAYER_SESSIONS.get(base.get('layer_base'), 10)
    return float(sessions) * (1.0 if crypto else CALENDAR_PER_SESSION)


# ── Causes d'accélération ─────────────────────────────────────────────────────────────────────────────────────────────────

def vol_cause(vol_ratio: Optional[float]) -> Optional[dict]:
    if vol_ratio is None:
        return None
    for limit, steps in VOL_STEPS:
        if vol_ratio >= limit:
            return {'cause': 'volatilite', 'steps': steps, 'detail': f'σ 20 séances / σ de base = {vol_ratio:.2f}'}
    return None


def fz_cause(z: Optional[float], dz_24h: Optional[float], sector: Optional[str]) -> Optional[dict]:
    if z is not None and abs(z) >= FZ_DIVERGE:
        return {'cause': 'facteur_z', 'steps': 1, 'detail': f'Facteur Z {sector} = {z:+.2f}'}
    if dz_24h is not None and abs(dz_24h) >= FZ_JUMP:
        return {'cause': 'facteur_z', 'steps': 1, 'detail': f'Facteur Z {sector} : {dz_24h:+.2f} en 24 h'}
    return None


def press_cause(total: Optional[float], mean: Optional[float]) -> Optional[dict]:
    if total is None or mean is None or total < PRESS_MIN or mean <= 0:
        return None
    if total >= PRESS_RATIO * mean:
        return {'cause': 'presse', 'steps': 1, 'detail': f'{total:.0f} articles en 3 jours (moyenne propre {mean:.1f})'}
    return None


def country_press_cause(surges) -> Optional[dict]:
    """Flambée de presse sur un pays d'exposition de l'actif (Flask/lib/country_press.py) : un cran, aucun sens. Le v1
    applique le même cran à sa couche déclarée (signal_aggregator)."""
    if not surges:
        return None
    parts = [f"{s['country']} {s['articles']} articles en 24 h, "
             + (f"part {s['ratio']:g} fois sa médiane" if s.get('ratio') is not None else 'pays absent d\'ordinaire')
             for s in surges]
    return {'cause': 'presse_pays', 'steps': 1, 'detail': ' ; '.join(parts)}


def omega_cause(entry) -> Optional[dict]:
    """entry : forme compacte des directions OMEGA [sens, force, cohérence, couche]."""
    if not isinstance(entry, (list, tuple)) or len(entry) < 2:
        return None
    score = _finite(entry[1])
    if score is None or abs(score) < OMEGA_SCORE:
        return None
    return {'cause': 'omega', 'steps': 1, 'detail': f'appréciation OMEGA de force {abs(score):.2f}'}


def decoupling_cause(fit: Optional[dict]) -> Optional[dict]:
    """v2.2 : l'actif décroche de l'organisation qui le portait (organisation.fit_index) : son rythme passé ne vaut plus."""
    if not isinstance(fit, dict) or not fit.get('decoupled'):
        return None
    return {'cause': 'decouplage', 'steps': 1,
            'detail': f"ajustement {fit.get('r2_base')} → {fit.get('r2_recent')} (63 séances)"}


def flow_cause(flow: Optional[dict]) -> Optional[dict]:
    """v2.2 : inversion du sens des flux (les groupes mènent le système, hypothèse H2) : tous les rythmes s'accélèrent."""
    if not isinstance(flow, dict) or flow.get('regime') != 'ascendant':
        return None
    return {'cause': 'inversion_des_flux', 'steps': 1, 'detail': f"asymétrie z = {flow.get('z')} (semaine {flow.get('week')})"}


def update_state(prev: Optional[dict], causes: Iterable[dict], now: datetime, half_life: float) -> Tuple[dict, List[dict]]:
    """Mémoire des causes d'un actif : {cause: {first, last, steps, detail}}. Rend (nouvel état, causes en vigueur).

    Une cause présente est ACTIVE ; absente depuis moins d'une demi-vie, elle reste RÉSIDUELLE ; au-delà, elle s'éteint.
    Une cause active depuis plus de DURABLE_FACTOR demi-vies est durable."""
    prev = prev if isinstance(prev, dict) else {}
    state, effective = {}, []
    present = {c['cause']: c for c in causes if c}
    for name, cause in present.items():
        old = prev.get(name) if isinstance(prev.get(name), dict) else {}
        first = _parse(old.get('first')) or now
        state[name] = {'first': first.isoformat(), 'last': now.isoformat(), 'steps': int(cause['steps']),
                       'detail': cause.get('detail')}
        active_days = (now - first).total_seconds() / 86400.0
        effective.append({'cause': name, 'steps': int(cause['steps']), 'status': 'active', 'since': first.isoformat(),
                          'durable': active_days >= DURABLE_FACTOR * half_life, 'detail': cause.get('detail')})
    for name, old in prev.items():
        if name in present or not isinstance(old, dict):
            continue
        last = _parse(old.get('last'))
        if last is None or (now - last).total_seconds() / 86400.0 > half_life:
            continue
        state[name] = old
        effective.append({'cause': name, 'steps': int(old.get('steps') or 1), 'status': 'residual',
                          'since': old.get('first'), 'durable': False, 'detail': old.get('detail')})
    return state, effective


def effective_layer(base_layer: str, causes: Sequence[dict]) -> dict:
    steps = min(MAX_STEPS, max((int(c.get('steps') or 0) for c in causes), default=0))
    return {'layer': shift(base_layer, steps), 'steps': steps, 'accelerated': steps > 0,
            'durable': any(c.get('durable') for c in causes)}


def _parse(text) -> Optional[datetime]:
    if not text:
        return None
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        return None


def _round(x, nd):
    x = _finite(x)
    return None if x is None else round(x, nd)
