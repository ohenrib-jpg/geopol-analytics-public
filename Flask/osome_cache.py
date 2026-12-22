"""Cache des réponses du réseau OSoME (audit OSoME, A5).

Avant, la page `/osome` recalculait le réseau complet **quatre fois** à chaque chargement (le réseau, puis les
influenceurs, les patterns de cascade et les flux entre plateformes, chacun reconstruisant le même réseau depuis la base),
et chaque ouverture, changement de période ou clic sur ↺ recommençait.

Le réseau ne change que lorsqu'une analyse enregistre de nouvelles propagations. Le cache est donc valable tant que le
**numéro de version** (un compteur Redis incrémenté en fin d'analyse) ne change pas, et au plus `ttl` secondes (les fenêtres de
`days` jours glissent avec l'heure). Sans Redis, le numéro de version est inconnu : seul le délai court (`NO_REDIS_TTL`) s'applique.

Le cache est propre à chaque processus (aucune donnée de réseau n'est copiée dans Redis) : seul le numéro de version est partagé.
"""

import logging
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Hashable, Optional

logger = logging.getLogger(__name__)

VERSION_KEY = 'osome:network:version'
DEFAULT_TTL = 600           # secondes
NO_REDIS_TTL = 60           # sans numéro de version partagé, on se contente d'un délai court
MAX_ENTRIES = 32            # sujets libres et périodes : au plus 32 réponses par processus (la plus ancienne sort)


REDIS_RETRY_SECONDS = 30
_redis_down_until = 0.0


def _redis():
    """Client Redis, ou None. Un Redis injoignable est mis de côté REDIS_RETRY_SECONDS : sa tentative de connexion coûte
    plusieurs secondes, qu'on ne veut pas payer à chaque requête (le cache retombe alors sur son délai court)."""
    global _redis_down_until
    if time.monotonic() < _redis_down_until:
        return None
    try:
        from Flask.utils.redis_cache import redis_conn
    except ImportError:
        try:
            from utils.redis_cache import redis_conn
        except ImportError:
            return None
    try:
        client = redis_conn()
    except Exception:
        client = None
    if client is None:
        _redis_down_until = time.monotonic() + REDIS_RETRY_SECONDS
    return client


def get_version(redis_client=None) -> Optional[int]:
    """Numéro de version courant du réseau, ou None si Redis est indisponible."""
    r = redis_client if redis_client is not None else _redis()
    if r is None:
        return None
    try:
        raw = r.get(VERSION_KEY)
        return int(raw) if raw is not None else 0
    except Exception as e:
        logger.debug("[OSOME-CACHE] version illisible : %s", e)
        return None


def bump_version(redis_client=None) -> Optional[int]:
    """À appeler quand de nouvelles propagations sont enregistrées : toutes les réponses en cache deviennent périmées."""
    r = redis_client if redis_client is not None else _redis()
    if r is None:
        return None
    try:
        return int(r.incr(VERSION_KEY))
    except Exception as e:
        logger.warning("[OSOME-CACHE] version non incrémentée (les réponses en cache expireront d'elles-mêmes) : %s", e)
        return None


class ResponseCache:
    """Réponses calculées, indexées par une clé (sujet, période…), valables pour une version donnée du réseau."""

    def __init__(self, ttl: float = DEFAULT_TTL, max_entries: int = MAX_ENTRIES, clock: Callable[[], float] = time.monotonic):
        self.ttl = ttl
        self.max_entries = max_entries
        self._clock = clock
        self._items: 'OrderedDict[Hashable, tuple]' = OrderedDict()
        self._lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key: Hashable, version: Optional[int]):
        """(valeur, âge en secondes) si la réponse est encore valable, sinon None."""
        now = self._clock()
        with self._lock:
            entry = self._items.get(key)
            if entry is not None:
                value, stored_version, stored_at = entry
                limit = self.ttl if (version is not None and stored_version == version) else None
                if version is None and stored_version is None:
                    limit = min(self.ttl, NO_REDIS_TTL)
                if limit is not None and now - stored_at <= limit:
                    self._items.move_to_end(key)
                    self.hits += 1
                    return value, now - stored_at
                del self._items[key]                       # périmée (nouvelle version ou délai dépassé)
            self.misses += 1
            return None

    def put(self, key: Hashable, version: Optional[int], value: Any) -> None:
        with self._lock:
            self._items[key] = (value, version, self._clock())
            self._items.move_to_end(key)
            while len(self._items) > self.max_entries:
                self._items.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self):
        return len(self._items)
