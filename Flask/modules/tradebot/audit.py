"""
Journal d'audit du Trade-Bot (tradebot_audit_log) avec file de reprise (A05, audit du 14 octobre 2026 ; plan T3).

Une ecriture qui echouait etait perdue en silence (debug) : le journal, cense etre immuable et complet, avait des trous
quand PostgreSQL etait lent ou indisponible. Desormais une ecriture echouee part dans une file Redis bornee
(tradebot:audit:dlq) avec sa date d'origine ; la file est rejouee, par lots, apres chaque ecriture reussie. Sa
longueur est publiee dans la sante du Trade-Bot.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

DLQ_KEY = 'tradebot:audit:dlq'
DLQ_MAX = 5000
REPLAY_BATCH = 100
_INSERT = """INSERT INTO tradebot_audit_log (event_type, ticker, action, detail, created_at)
              VALUES (%s, %s, %s, %s, %s)"""


def _redis(rc=None):
    if rc is not None:
        return rc
    try:
        from Flask.utils.redis_cache import redis_conn
        return redis_conn()
    except Exception:
        return None


def _write(cur, entry: dict):
    cur.execute(_INSERT, (entry['event_type'], entry.get('ticker'), entry.get('action'),
                          json.dumps(entry.get('detail'), default=str, ensure_ascii=False), entry['at']))


def persist(event_type: str, ticker: Optional[str], action: Optional[str], detail, rc=None) -> bool:
    """Ecrit une ligne d'audit ; en cas d'echec, la met en file de reprise. True si ecrite tout de suite."""
    from . import pg
    entry = {'event_type': event_type, 'ticker': ticker, 'action': action, 'detail': detail,
             'at': datetime.now(timezone.utc).isoformat()}
    try:
        with pg.cursor(dict_rows=False) as cur:
            _write(cur, entry)
    except Exception as e:
        r = _redis(rc)
        queued = False
        if r is not None:
            try:
                r.lpush(DLQ_KEY, json.dumps(entry, default=str, ensure_ascii=False))
                r.ltrim(DLQ_KEY, 0, DLQ_MAX - 1)
                queued = True
            except Exception:
                pass
        logger.warning("[TRADEBOT-AUDIT] Ecriture %s/%s echouee (%s)%s", event_type, ticker, e,
                       ' : mise en file de reprise' if queued else ' : PERDUE (Redis indisponible)')
        return False
    replay(rc)
    return True


def replay(rc=None, limit: int = REPLAY_BATCH) -> int:
    """Rejoue les plus anciennes lignes en attente (au plus `limit`) ; s'arrete au premier echec. Nombre rejoue."""
    from . import pg
    r = _redis(rc)
    if r is None:
        return 0
    done = 0
    while done < limit:
        try:
            raw = r.rpop(DLQ_KEY)
        except Exception:
            return done
        if raw is None:
            break
        try:
            entry = json.loads(raw)
        except (TypeError, ValueError):
            continue                                  # ligne illisible : rien a rejouer
        try:
            with pg.cursor(dict_rows=False) as cur:
                _write(cur, entry)
            done += 1
        except Exception as e:
            try:
                r.rpush(DLQ_KEY, raw)                     # remise en tete de file (la plus ancienne)
            except Exception:
                pass
            logger.warning("[TRADEBOT-AUDIT] Reprise interrompue apres %d ligne(s) : %s", done, e)
            break
    if done:
        logger.info("[TRADEBOT-AUDIT] %d ligne(s) d'audit rejouee(s)", done)
    return done


def dlq_size(rc=None) -> Optional[int]:
    r = _redis(rc)
    try:
        return int(r.llen(DLQ_KEY)) if r is not None else None
    except Exception:
        return None
