"""
Ordres refusés faute de place, réexaminés quand une place se libère (O3, décision de l'auteur du 11/11/2026).

Constat (export du 11/11/2026) : le 09/11 à l'ouverture américaine, les 13 ordres en attente du v2 ont été refusés par
le plafond de 8 positions ; trois positions ont fermé ensuite, mais aucun de ces actifs n'est revenu : un actif déjà
examiné ne revient qu'à l'échéance de son rythme (rhythm.candidate_reason), et le refus à l'exécution ne compte pas
comme un « non-examen ». Le v1 n'avait aucun retour non plus : un actif ne revenait qu'à un nouveau déclenchement.

Règle, la même pour les deux carnets : un refus de capacité (plafond total, par couche, par moteur dominant, par
scénario, part investie, caisse) est noté avec le nombre de positions ouvertes à ce moment. Dès que ce nombre baisse,
l'actif est réexaminé une fois, par la décision normale de son moteur (jamais l'exécution de l'ancien ordre) : le
plafond par moteur dominant s'y applique, le réexamen ne rouvre donc pas un secteur déjà plein. Une note de plus de
sept jours est oubliée.
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Optional

logger = logging.getLogger(__name__)

KEY = 'tradebot:blocked:{book}'
TTL_S = 7 * 86400
MAX_AGE = timedelta(days=7)
CAPACITY_REASONS = ('max_positions', 'driver_limit', 'layer_limit', 'scenario_limit', 'max_invested', 'size',
                    'insufficient_cash', 'cash')


def is_capacity(reason: Optional[str]) -> bool:
    return bool(reason) and str(reason).startswith(CAPACITY_REASONS)


def _redis(rc):
    if rc is not None:
        return rc
    from Flask.utils.redis_cache import redis_conn
    return redis_conn()


def mark(book: str, asset_id: str, action: str, reason: Optional[str], open_count: int, rc=None,
         now: Optional[datetime] = None) -> bool:
    """Note un refus de capacité (True si noté). Les autres refus (position déjà ouverte...) ne le sont pas."""
    if not is_capacity(reason):
        return False
    try:
        rc = _redis(rc)
        key = KEY.format(book=book)
        rc.hset(key, asset_id, json.dumps({'at': (now or datetime.now(timezone.utc)).isoformat(), 'action': action,
                                           'reason': reason, 'open': int(open_count)}))
        rc.expire(key, TTL_S)
        return True
    except Exception as e:
        logger.warning("[TRADEBOT] Refus de capacité %s [%s] non noté : %s", asset_id, book, e)
        return False


def due(book: str, open_count: int, rc=None, now: Optional[datetime] = None, limit: Optional[int] = None,
        skip=()) -> List[str]:
    """Actifs refusés faute de place quand le carnet comptait plus de positions qu'aujourd'hui : une place s'est libérée.
    Les plus anciens refus d'abord, au plus `limit` ; ceux-là sont retirés de la note (un réexamen par libération ; un
    nouveau refus les y remet), les autres attendent le scan suivant. skip : actifs déjà examinés à ce scan."""
    now = now or datetime.now(timezone.utc)
    try:
        rc = _redis(rc)
        key = KEY.format(book=book)
        raw = rc.hgetall(key) or {}
    except Exception as e:
        logger.warning("[TRADEBOT] Refus de capacité [%s] illisibles : %s", book, e)
        return []
    out, forget = [], []
    for asset_id, value in raw.items():
        asset_id = asset_id.decode() if isinstance(asset_id, bytes) else asset_id
        try:
            note = json.loads(value)
            at = datetime.fromisoformat(note['at'])
            at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
            held_then = int(note['open'])
        except (TypeError, ValueError, KeyError):
            forget.append(asset_id)
            continue
        if now - at > MAX_AGE:
            forget.append(asset_id)
        elif open_count < held_then:
            out.append((at, asset_id))
    out.sort()
    freed = [a for _at, a in out if a not in set(skip)]
    if limit is not None:
        freed = freed[:max(0, limit)]
    if forget or freed:
        try:
            rc.hdel(key, *(forget + freed))
        except Exception as e:
            logger.debug("[TRADEBOT] Refus de capacité [%s] : %s", book, e)
    return freed
