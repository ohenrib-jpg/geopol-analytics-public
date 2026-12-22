"""
Flask/lib/stream_owner.py
Un seul propriétaire pour un flux continu (WebSocket) dans un worker Celery à plusieurs processus (audit, addendum 61).

Constat du 01/11/2026 : le WebSocket AIS vivait dans le processus qui avait pris le verrou `ais:ws_owner` (12 min), mais
ce verrou n'était renouvelé que lorsque la tâche planifiée retombait sur ce même processus (une fois sur N). Le verrou
expirait, un autre processus le prenait, ouvrait une seconde connexion et publiait l'état de son connecteur à peine
démarré (0 message, non connecté, aucun navire), pendant que l'ancien continuait de recevoir sans publier. Résultat
relevé : `ais:passage_stats` vide, les neuf passages « sans couverture », le journal montrant pourtant des milliers de
positions reçues.

Principe : le propriétaire renouvelle lui-même son verrou et publie depuis son propre fil (`heartbeat`), quel que soit
le processus qui reçoit la tâche planifiée ; un processus qui n'est pas (ou plus) propriétaire n'ouvre rien et arrête
le connecteur qu'il aurait encore.
"""

import logging
import threading
from typing import Callable

logger = logging.getLogger(__name__)


def _text(raw):
    return raw.decode() if isinstance(raw, bytes) else raw


def claim(rc, key: str, owner: str, ttl: int) -> bool:
    """True si `owner` détient le verrou (renouvelé) ou vient de le prendre ; False s'il appartient à un autre."""
    current = _text(rc.get(key))
    if current == owner:
        rc.expire(key, ttl)
        return True
    if current is None:
        return bool(rc.set(key, owner, nx=True, ex=ttl))
    return False


def heartbeat(rc_factory: Callable, key: str, owner: str, ttl: int, interval: float,
              publish: Callable[[], None], on_lost: Callable[[], None], stop: threading.Event) -> None:
    """Boucle du propriétaire : renouvelle le verrou puis publie, toutes les `interval` secondes. Verrou perdu (pris par
    un autre après un gel de ce processus) : `on_lost` puis fin de la boucle."""
    while not stop.is_set():
        try:
            held = claim(rc_factory(), key, owner, ttl)
        except Exception as e:                       # Redis injoignable : on réessaie, sans publier
            logger.warning('[STREAM] %s : verrou illisible (%s)', key, e)
            stop.wait(interval)
            continue
        if not held:
            logger.warning('[STREAM] %s : verrou perdu par %s, connecteur arrêté', key, owner)
            on_lost()
            return
        try:
            publish()
        except Exception as e:
            logger.error('[STREAM] %s : publication en échec : %s', key, e, exc_info=True)
        stop.wait(interval)


def start_heartbeat(rc_factory, key, owner, ttl, interval, publish, on_lost, name: str):
    """Démarre `heartbeat` dans un fil démon ; rend (fil, évènement d'arrêt)."""
    stop = threading.Event()
    thread = threading.Thread(target=heartbeat, name=name, daemon=True,
                              args=(rc_factory, key, owner, ttl, interval, publish, on_lost, stop))
    thread.start()
    return thread, stop
