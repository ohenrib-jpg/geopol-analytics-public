"""
Mesures datées des actes de l'UE (Flask/modules/economic/eu_measures.py) : publication horaire dans
economic:eu_measures:active, lue par le canal d'intrants d'OMEGA.

Dépôt durable sous SOURCES/UE_Actes (hors du dépôt git) : `measures_state.json` (première détection de chaque mesure,
qui fait courir les 48 heures de relecture) et `decisions.jsonl` (journal des décisions de l'auteur, ajout seul).
"""

import json
import logging
import os
from datetime import datetime, timezone

from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_conn

logger = logging.getLogger(__name__)

FX_SYMBOL = 'EURUSD=X'
FX_SOURCE = 'prices:yfinance'
FX_MAX_AGE_DAYS = 10
STATE_FILE = 'measures_state.json'
JOURNAL_FILE = 'decisions.jsonl'


def store_dir() -> str:
    from Flask.modules.economic.eu_acts import STORE_SUBDIR
    return os.path.join(os.environ.get('GEOPOL_BASE_DIR', '/var/www/geopol'), STORE_SUBDIR)


def read_journal(folder: str):
    path = os.path.join(folder, JOURNAL_FILE)
    out = []
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    logger.warning('[EU_MEASURES] ligne illisible dans le journal ignorée')
    return out


def append_decision(folder: str, record: dict):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, JOURNAL_FILE), 'a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False) + '\n')


def read_state(folder: str) -> dict:
    try:
        with open(os.path.join(folder, STATE_FILE), encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_state(folder: str, state: dict):
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, STATE_FILE + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(folder, STATE_FILE))


def eurusd(now: datetime):
    """Dernière clôture EUR/USD de l'archive des cours, datée ; None si absente ou plus vieille que 10 jours."""
    try:
        from Flask.modules.archive.store import PgArchiveStore
        closes = PgArchiveStore().closes(FX_SOURCE, FX_SYMBOL)
    except Exception as e:
        logger.warning('[EU_MEASURES] change EUR/USD illisible : %s', e)
        return None
    if not closes:
        return None
    day, value = closes[-1]
    if (now.date() - day).days > FX_MAX_AGE_DAYS:
        return None
    return {'usd_per_eur': float(value), 'date': day.isoformat(), 'source': f'{FX_SOURCE}:{FX_SYMBOL}'}


def refresh(rc, folder: str, fx, now: datetime) -> dict:
    from Flask.lib.omega_graph import scheduled_measures
    from Flask.modules.economic import eu_acts as ea, eu_measures as em

    def _get(key):
        raw = rc.get(key)
        try:
            return json.loads(raw) if raw else None
        except (TypeError, ValueError):
            return None

    index = _get(ea.REDIS_KEY) or {}
    prices = (_get('economic:agri_inputs:signals') or {}).get('prices') or {}
    payload, state = em.build(index, prices, fx, scheduled_measures(), read_journal(folder), read_state(folder),
                              now=now)
    payload['fx'] = fx
    write_state(folder, state)
    rc.setex(em.REDIS_KEY, em.REDIS_TTL, json.dumps(payload, ensure_ascii=False, default=str))
    return payload


@celery_app.task(name='geopol.economic.eu_measures_refresh', soft_time_limit=120, time_limit=180)
def refresh_eu_measures():
    """Recalcule les statuts (48 heures de relecture), les poids et les rendez-vous ; publie la clé."""
    rc = redis_conn()
    if rc is None:
        return {'success': False, 'error': 'redis indisponible'}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    payload = refresh(rc, store_dir(), eurusd(now), now)
    summary = {k: len(payload[k]) for k in ('measures', 'pending', 'rejected', 'superseded', 'unweighted',
                                            'rendezvous')}
    logger.info('[EU_MEASURES] %s', summary)
    return {'success': True, **summary, 'journal': payload['journal']}


def decide(measure_id: str, body: dict, author: str, now=None):
    """Consigne une décision de l'auteur (confirmer, corriger, rejeter) ; (enregistrement, erreur)."""
    from Flask.modules.economic import eu_measures as em
    record, error = em.validate_decision(body)
    if error:
        return None, error
    record.update(id=measure_id, by=author, at=(now or datetime.now(timezone.utc)).isoformat())
    append_decision(store_dir(), record)
    return record, None
