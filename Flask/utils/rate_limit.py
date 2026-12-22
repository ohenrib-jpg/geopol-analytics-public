"""
Limiteur de débit minimal (compteur Redis INCR + EXPIRE, fenêtre fixe).

Sans Redis, les requêtes sont autorisées (fail-open) : la limite protège des
abus, elle ne doit pas rendre le site indisponible.
"""

import logging

from flask import request

from Flask.utils.redis_cache import redis_conn

logger = logging.getLogger(__name__)

_LOOPBACK = {'127.0.0.1', '::1', ''}


def client_ip() -> str:
    """IP du client. Derrière le reverse-proxy local (aucun ProxyFix), remote_addr
    vaut 127.0.0.1 : on lit alors X-Real-IP / X-Forwarded-For, posés par le proxy.
    Ces en-têtes ne sont pas pris en compte pour une connexion directe.
    Dans X-Forwarded-For, seule la dernière adresse (ajoutée par nginx) est fiable :
    les précédentes viennent du client."""
    ip = request.remote_addr or ''
    if ip in _LOOPBACK:
        forwarded = (request.headers.get('X-Real-IP')
                     or (request.headers.get('X-Forwarded-For') or '').split(',')[-1])
        if forwarded and forwarded.strip():
            return forwarded.strip()
    return ip or 'unknown'


def hit(bucket: str, identity: str, limit: int, window_s: int) -> bool:
    """Compte une requête ; True si elle reste sous `limit` sur la fenêtre."""
    r = redis_conn()
    if not r:
        return True
    key = f'ratelimit:{bucket}:{identity}'
    try:
        count = r.incr(key)
        if count == 1:
            r.expire(key, window_s)
        return count <= limit
    except Exception as e:
        logger.debug("[RATE_LIMIT] %s: %s", key, e)
        return True


def count(bucket: str, identity: str) -> int:
    """Valeur du compteur sans l'incrémenter (0 si absent ou sans Redis)."""
    r = redis_conn()
    if not r:
        return 0
    try:
        return int(r.get(f'ratelimit:{bucket}:{identity}') or 0)
    except Exception:
        return 0


def remaining_ttl(bucket: str, identity: str) -> int:
    """Secondes avant la réinitialisation du compteur (0 si inconnu)."""
    r = redis_conn()
    if not r:
        return 0
    try:
        ttl = r.ttl(f'ratelimit:{bucket}:{identity}')
        return max(0, int(ttl or 0))
    except Exception:
        return 0
