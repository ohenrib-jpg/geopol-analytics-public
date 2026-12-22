"""Cours yfinance : jamais de retour à une séance plus ancienne (correctif du 10 octobre 2026).

Constat (ADM, nuit du 9 au 10 octobre 2026) : entre 02 h 30 et 03 h 30 (heure du serveur, marché fermé), Yahoo a
renvoyé une série quotidienne arrêtée au 8 octobre. Les écrivains du cache prennent la dernière clôture non vide
(dropna().iloc[-1]) : 82,45 $ (clôture du 8) a remplacé 79,89 $ (clôture du 9), avec une variation de +1,36 % (8 contre 7)
au lieu de -3,10 %. Le carnet principal a vendu ADM à 82,45 $ sur ce prix. La clé de cache avait expiré (30 min) : un
contrôle à l'écriture n'avait rien à quoi comparer. D'où cette mémoire durable, par symbole, de la séance la plus
récente déjà publiée : un écrivain qui reçoit une séance plus ancienne republie la plus récente.
"""

import json
import logging
import math
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

KEY = 'yfinance:last_bar:{}'
TTL_S = 14 * 86400          # au-delà de deux semaines sans cours, la mémoire n'a plus d'objet


def bar_date(series) -> Optional[str]:
    """Date de la dernière séance (AAAA-MM-JJ, à l'heure de la place) d'une série indexée par dates ; None sinon."""
    try:
        return series.index[-1].date().isoformat()
    except Exception:
        return None


def newest(symbol: str, as_of: Optional[str], price: float, change_percent: float,
           rc=None) -> Tuple[Optional[str], float, float]:
    """Séance à publier pour `symbol` : celle reçue (as_of, price, change_percent) si elle n'est pas plus ancienne que
    la dernière publiée, sinon la dernière publiée. Retient la plus récente. Sans date ou sans Redis : celle reçue."""
    if not as_of or not math.isfinite(price):
        return as_of, price, change_percent
    if rc is None:
        try:
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
        except Exception:
            rc = None
    if rc is None:
        return as_of, price, change_percent
    key = KEY.format(symbol)
    try:
        raw = rc.get(key)
        known = json.loads(raw) if raw else None
        if isinstance(known, dict) and known.get('as_of') and as_of < known['as_of']:
            logger.warning("[YFINANCE] %s : séance du %s reçue après celle du %s, cours %.4f ignoré (%.4f conservé)",
                           symbol, as_of, known['as_of'], price, known['price'])
            return known['as_of'], float(known['price']), float(known.get('change_percent') or 0.0)
        rc.setex(key, TTL_S, json.dumps({'as_of': as_of, 'price': price, 'change_percent': change_percent}))
    except Exception as e:
        logger.debug("[YFINANCE] Mémoire de séance %s indisponible : %s", symbol, e)
    return as_of, price, change_percent
