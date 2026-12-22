"""
Trade-Bot v2.2 — décider au rythme de chaque actif (étape A2 du plan v2.2, livrée avec l'entrée d'OMEGA : S2, 14 octobre 2026).

L'étape A1 (inertia.py, organisation.py) mesure l'horizon propre h* de chaque actif, ses changements de vitesse et la
cohérence de l'organisation qui le porte. La v2.2 en fait le rythme du moteur v2 :

- Momentum : rendement sur l'horizon effectif h (h*, raccourci à la durée nominale de la couche accélérée), en écarts-types
  de ce même horizon, σ·√h. Un actif sans persistance mesurable n'a pas de momentum.
- Conviction lissée : moyenne exponentielle dont la demi-vie vaut SMOOTH_FRACTION de l'horizon de l'actif. Décisions et
  sorties se jugent sur elle, pas sur la lecture instantanée d'un scan (fin des allers-retours à 30 minutes d'écart).
- Candidats propres au v2 : un actif sans position dont la conviction lissée passe le seuil d'action est examiné s'il est
  nouveau, si son signal vient de franchir le seuil ou de changer de sens, si une accélération vient de s'activer, ou si
  son réexamen est dû (REVIEW_FRACTION de son horizon). Le v2 ne dépend plus des déclencheurs du v1.
- Stops et horizons : stop à STOP_SIGMAS·σ·√h, horizon de h séances (en jours calendaires), au lieu des 3/5/8 % et des
  3/7/14 jours fixés par couche. La taille par le risque (risk_v2) en découle : un actif agité reçoit une position plus
  petite.

Toutes les constantes sont fixées a priori, avant la période fantôme de la v2.2 ; les changer = une nouvelle version.

Module pur : ni Redis ni PostgreSQL.
"""

import math
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from . import inertia as I
from .engine_v2 import V2_THRESHOLDS

SMOOTH_FRACTION = 0.25        # demi-vie de la conviction lissée : un quart de l'horizon de l'actif
REVIEW_FRACTION = 0.5         # réexamen d'un actif sans position : à mi-horizon
STOP_SIGMAS = 2.0             # stop à deux écarts-types de l'horizon
STOP_MIN, STOP_MAX = 0.01, 0.25
HORIZON_MIN_DAYS, HORIZON_MAX_DAYS = 1, 90
CLOSES_KEEP = 61              # clôtures gardées dans la base d'inertie (h* ≤ 60 séances)
CLOSES_MAX_AGE_DAYS = 6       # dernière clôture plus ancienne : momentum coupé (archive en panne)
QUOTE_JUMP_MAX = 0.5          # |ln(cours / dernière clôture)| au-delà : le cours et l'archive ne parlent pas du même titre
RESET_HALF_LIVES = 3.0        # écart entre deux scans au-delà duquel la moyenne repart de la lecture du moment
MAX_CANDIDATES = 5            # comme le budget de contextes du v1 par scan


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _parse(text) -> Optional[datetime]:
    if isinstance(text, datetime):
        return _utc(text)
    if not text:
        return None
    try:
        return _utc(datetime.fromisoformat(str(text).replace('Z', '+00:00')))
    except ValueError:
        return None


# ── Horizon ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

def horizon_sessions(h_star: Optional[int], layer: Optional[str], steps: int = 0) -> int:
    """Horizon effectif en séances : h* ; une accélération le raccourcit à la durée nominale de la couche effective ; sans
    h*, la durée nominale de la couche (déclarée, épinglée ou accélérée)."""
    nominal = I.LAYER_SESSIONS.get(layer or 'medium', I.LAYER_SESSIONS['medium'])
    if not h_star:
        return nominal
    return max(1, min(int(h_star), nominal)) if steps else int(h_star)


def calendar_days(sessions: float, crypto: bool = False) -> float:
    return float(sessions) * (1.0 if crypto else I.CALENDAR_PER_SESSION)


def recent_closes(closes: Sequence[Tuple[date, float]], keep: int = CLOSES_KEEP) -> List[list]:
    """Dernières clôtures publiées dans la base d'inertie, pour le momentum de chaque scan : [[date ISO, cours]]."""
    return [[d.isoformat(), round(float(p), 6)] for d, p in list(closes)[-keep:]]


def momentum_input(base: dict, layer: Optional[str], steps: int, price: Optional[float],
                   today: Optional[date] = None) -> dict:
    """Entrée « rythme » du moteur pour un actif : {'h', 'sigma', 'ret', 'sessions', 'crypto', 'off'}.

    'ret' (rendement logarithmique sur h séances jusqu'au cours du scan) n'est donné que si l'actif a une persistance
    mesurée et que l'archive et le cours sont exploitables ; sinon 'off' dit pourquoi."""
    crypto = bool(base.get('crypto'))
    h_star = base.get('h_star')
    sessions = horizon_sessions(h_star, layer, steps)
    # v2.3 (B1) : horizon du momentum = persistance la plus positive (h_momentum), avec sa confiance ; une base antérieure
    # à la v2.3 n'a que h* (confiance pleine, horizon significatif)
    h_mom = base.get('h_momentum') if 'h_momentum' in base else h_star
    confidence = base.get('momentum_confidence') if 'h_momentum' in base else (1.0 if h_star else None)
    h = horizon_sessions(h_mom, layer, steps) if h_mom else None
    out = {'h': h, 'sigma': base.get('sigma'), 'ret': None, 'sessions': sessions, 'confidence': confidence,
           'crypto': crypto, 'off': None}
    if not base.get('momentum') or not h_mom:
        out['off'] = 'aucune persistance positive (retour à la moyenne)'
        return out
    closes = base.get('recent_closes') or []
    if not out['sigma'] or len(closes) < h or price is None or price <= 0:
        out['off'] = 'archive ou cours indisponible'
        return out
    try:
        last_day = date.fromisoformat(str(closes[-1][0])[:10])
        c_last, c0 = float(closes[-1][1]), float(closes[-h][1])
    except (TypeError, ValueError, IndexError):
        out['off'] = 'archive illisible'
        return out
    today = today or datetime.now(timezone.utc).date()
    if (today - last_day).days > CLOSES_MAX_AGE_DAYS or c_last <= 0 or c0 <= 0:
        out['off'] = 'archive périmée'
        return out
    if abs(math.log(price / c_last)) > QUOTE_JUMP_MAX:
        out['off'] = 'cours incohérent avec l\'archive'
        return out
    out['ret'] = round(math.log(price / c0), 6)
    return out


# ── Conviction lissée ─────────────────────────────────────────────────────────────────────────────────────────────────────

def half_life_hours(sessions: float, crypto: bool = False) -> float:
    return max(0.5, SMOOTH_FRACTION * calendar_days(sessions, crypto) * 24.0)


def smooth(prev: Optional[dict], raw: float, now: datetime, half_life_h: float) -> dict:
    """Moyenne exponentielle en temps continu : {'value', 'raw', 'at'}. Sans état, ou après une interruption de plus de
    RESET_HALF_LIVES demi-vies, elle repart de la lecture du moment."""
    now = _utc(now)
    prev_at = _parse((prev or {}).get('at'))
    prev_value = (prev or {}).get('value')
    if prev_at is None or prev_value is None:
        value = raw
    else:
        dt_h = (now - prev_at).total_seconds() / 3600.0
        if dt_h < 0 or dt_h > RESET_HALF_LIVES * half_life_h:
            value = raw
        else:
            alpha = 1.0 - 0.5 ** (dt_h / half_life_h)
            value = float(prev_value) + alpha * (raw - float(prev_value))
    return {'value': round(value, 4), 'raw': round(raw, 4), 'at': now.isoformat()}


# ── Candidats ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

def review_due(last_at: Optional[datetime], now: datetime, sessions: float, crypto: bool = False) -> bool:
    if last_at is None:
        return True
    return (_utc(now) - _utc(last_at)) >= timedelta(days=REVIEW_FRACTION * calendar_days(sessions, crypto))


def candidate_reason(entry: dict, last: Optional[dict], now: datetime) -> Optional[str]:
    """Pourquoi examiner un actif sans position à ce scan (None : pas maintenant).

    entry : {'conviction' (lissée), 'sessions', 'crypto', 'new_acceleration'} ; last : dernier examen {'at', 'conv'}."""
    c = entry.get('conviction')
    act = V2_THRESHOLDS['act']
    if c is None or abs(c) < act:
        return None
    last = last or {}
    last_at = _parse(last.get('at'))
    last_conv = last.get('conv')
    if last_at is None:
        return 'nouveau'
    if entry.get('new_acceleration'):
        return 'acceleration'
    if last_conv is None or abs(float(last_conv)) < act or float(last_conv) * c < 0:
        return 'franchissement'
    if review_due(last_at, now, entry.get('sessions') or I.LAYER_SESSIONS['medium'], bool(entry.get('crypto'))):
        return 'rythme'
    return None


def select_candidates(entries: Dict[str, dict], last_reviews: Dict[str, dict], held: Sequence[str], now: datetime,
                      max_n: int = MAX_CANDIDATES, freed: Sequence[str] = ()) -> List[Tuple[str, str]]:
    """[(actif, motif)] des actifs à examiner à ce scan, conviction lissée la plus forte d'abord, au plus max_n.

    freed : actifs refusés faute de place quand le carnet était plus plein qu'aujourd'hui (blocked_orders.due, O3 du
    11/11/2026) ; réexaminés (« place_libre ») si leur conviction dépasse encore le seuil d'action."""
    held, freed = set(held or ()), set(freed or ())
    ranked = []
    for aid, entry in entries.items():
        if aid in held:
            continue
        reason = candidate_reason(entry, last_reviews.get(aid), now)
        c = entry.get('conviction')
        if not reason and aid in freed and c is not None and abs(c) >= V2_THRESHOLDS['act']:
            reason = 'place_libre'
        if reason:
            ranked.append((-abs(entry['conviction']), aid, reason))
    ranked.sort()
    return [(aid, reason) for _, aid, reason in ranked[:max_n]]


# ── Stops et horizons ─────────────────────────────────────────────────────────────────────────────────────────────────────

def stop_and_horizon(sigma: Optional[float], sessions: Optional[float], crypto: bool = False) -> Optional[dict]:
    """{'stop_pct' (fraction), 'horizon_days'} au rythme de l'actif, ou None sans σ ni horizon (règles par couche)."""
    if not sigma or not sessions or sigma <= 0 or sessions <= 0:
        return None
    stop = min(STOP_MAX, max(STOP_MIN, STOP_SIGMAS * float(sigma) * math.sqrt(float(sessions))))
    days = int(math.ceil(calendar_days(sessions, crypto)))
    return {'stop_pct': round(stop, 5), 'horizon_days': min(HORIZON_MAX_DAYS, max(HORIZON_MIN_DAYS, days))}
