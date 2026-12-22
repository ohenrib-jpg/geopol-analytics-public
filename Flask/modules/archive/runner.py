"""
Flask/modules/archive/runner.py
Un passage de l'archiveur : lit chaque source volatile du registre (Redis, SQLite), inscrit les points dans `series_archive`
(PostgreSQL) et publie un compte rendu (`archive:status`).

Garanties :
- aucune lecture de repli : on lit Redis lui-même, jamais le miroir SQLite de `redis_get` (une copie plus ancienne ne doit pas
  remplacer un point plus récent) ; Redis indisponible = passage en échec, rien n'est écrit ;
- une source (ou une clé) illisible est comptée et n'arrête pas les autres ;
- un point sans date lisible n'est jamais daté « maintenant » : il est écarté et compté (`no_ts`) ; une date hors de
  [2000, année prochaine] aussi (`bad_ts`) ;
- une clé absente n'est pas une erreur (une série qui n'a pas encore été écrite) mais est listée ;
- l'archive est la seule chose écrite : les sources ne sont jamais modifiées ni purgées.
"""

import json
import logging
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from Flask.modules.archive import sources as src
from Flask.modules.archive.store import MIN_YEAR, Row

logger = logging.getLogger(__name__)

KEY_STATUS = 'archive:status'
STATUS_TTL = 3 * 86400
_DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
_FRACTION = re.compile(r'\.\d+')


def normalise_iso(text: str) -> str:
    """Python 3.10 (CI) n'accepte que 3 ou 6 chiffres de fraction de seconde et pas le suffixe Z : on les ramène à 6 chiffres
    et à +00:00."""
    return _FRACTION.sub(lambda m: (m.group(0) + '000000')[:7], text.replace('Z', '+00:00'))


def parse_ts(value, now: Optional[datetime] = None) -> Optional[Tuple[datetime, str]]:
    """(instant UTC, granularité) ou None. Date seule = 'day' (minuit UTC) ; sans fuseau = UTC ; nombre = secondes depuis 1970."""
    now = now or datetime.now(timezone.utc)
    parsed: Optional[datetime] = None
    granularity = 'instant'
    try:
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, (int, float)):
            if value != value or not 1e9 <= value < 1e11:
                return None
            parsed = datetime.fromtimestamp(float(value), tz=timezone.utc)
        elif isinstance(value, str):
            text = value.strip()
            if _DAY.match(text):
                parsed, granularity = datetime.strptime(text, '%Y-%m-%d').replace(tzinfo=timezone.utc), 'day'
            else:
                parsed = datetime.fromisoformat(normalise_iso(text))
                parsed = parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
        else:
            return None
    except (ValueError, OverflowError, OSError):
        return None
    if not MIN_YEAR <= parsed.year <= now.year + 1:
        return None
    return parsed, granularity


def decode(raw) -> object:
    """JSON du producteur ; un texte JSON dans du JSON (`strategic:deps:history`) est décodé une seconde fois."""
    value = json.loads(raw)
    if isinstance(value, str):
        value = json.loads(value)
    return value


def points_of(value, ts_fields: Iterable[str], key: str, now: Optional[datetime] = None) -> Tuple[List[Row], Dict[str, int]]:
    """Lignes d'archive d'une liste de points. Rend (lignes, {'points', 'no_ts', 'bad_ts', 'not_a_point'})."""
    counts = {'points': 0, 'no_ts': 0, 'bad_ts': 0, 'not_a_point': 0}
    rows: List[Row] = []
    if not isinstance(value, list):
        raise ValueError(f'liste attendue, {type(value).__name__} lu')
    for point in value:
        if not isinstance(point, dict):
            counts['not_a_point'] += 1
            continue
        counts['points'] += 1
        field = next((f for f in ts_fields if point.get(f) not in (None, '')), None)
        if field is None:
            counts['no_ts'] += 1
            continue
        parsed = parse_ts(point[field], now)
        if parsed is None:
            counts['bad_ts'] += 1
            continue
        rows.append(Row('redis', key, parsed[0], parsed[1], point))
    return rows, counts


def _keys(client, pattern: str) -> List[str]:
    if '*' not in pattern:
        return [pattern]
    return sorted(k if isinstance(k, str) else k.decode() for k in client.scan_iter(match=pattern, count=500))


def archive_redis(store, client, series=src.REDIS_SERIES, now: Optional[datetime] = None) -> Dict[str, dict]:
    report: Dict[str, dict] = {}
    for spec in series:
        out = report[spec.label] = {'keys': 0, 'points': 0, 'inserted': 0, 'updated': 0, 'unchanged': 0, 'no_ts': 0,
                                   'bad_ts': 0, 'not_a_point': 0, 'absent': [], 'errors': []}
        try:
            keys = _keys(client, spec.key)
        except Exception as exc:
            out['errors'].append(f'{spec.key} : {type(exc).__name__}: {exc}'[:200])
            continue
        for key in keys:
            try:
                raw = client.get(key)
                if raw is None:
                    out['absent'].append(key)
                    continue
                rows, counts = points_of(decode(raw), spec.ts_fields, key, now)
                written = store.upsert_many(rows)
            except Exception as exc:
                out['errors'].append(f'{key} : {type(exc).__name__}: {exc}'[:200])
                logger.warning('[ARCHIVE] %s : %s', key, exc)
                continue
            out['keys'] += 1
            for name in ('points', 'no_ts', 'bad_ts', 'not_a_point'):
                out[name] += counts[name]
            for name in ('inserted', 'updated', 'unchanged'):
                out[name] += written[name]
        if '*' in spec.key and not keys:
            out['absent'].append(spec.key)
    return report


def open_readonly(path) -> sqlite3.Connection:
    """Base SQLite d'un autre module, ouverte en lecture seule (le WAL d'un écrivain actif se lit sans le gêner)."""
    conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=10)
    conn.execute('PRAGMA busy_timeout=10000')
    return conn


CHUNK_ROWS = 20000


def chunks(rows, size: int):
    """Découpe un itérable en listes de `size` éléments au plus."""
    block = []
    for row in rows:
        block.append(row)
        if len(block) >= size:
            yield block
            block = []
    if block:
        yield block


def archive_sqlite(store, series=src.SQLITE_SERIES, now: Optional[datetime] = None) -> Dict[str, dict]:
    report: Dict[str, dict] = {}
    for spec in series:
        out = report[spec.label] = {'file': None, 'points': 0, 'inserted': 0, 'updated': 0, 'unchanged': 0, 'resumed_from': None,
                                   'absent': False, 'error': None}
        if spec.purge is not None:
            out.update(purged=0, purge_error=None)
        path = spec.path()
        if path is None:
            out['absent'] = True
            continue
        out['file'] = str(path)
        try:
            last = store.max_ts(spec.source)
            since = last - timedelta(hours=spec.overlap_hours) if last else None
            out['resumed_from'] = since.isoformat() if since else None
            conn = open_readonly(path)
            try:
                # Par morceaux : le premier passage d'une grosse table (agrégats horaires du SDR) ne tient pas en mémoire d'un
                # coup. Les séries rendent leurs lignes par date croissante : si un morceau échoue, ceux déjà écrits sont les
                # plus anciens, et la reprise (dernière date archivée moins la marge) ne saute rien.
                for chunk in chunks(spec.rows(conn, since), CHUNK_ROWS):
                    out['points'] += len(chunk)
                    written = store.upsert_many(chunk)
                    for name in ('inserted', 'updated', 'unchanged'):
                        out[name] += written[name]
            finally:
                conn.close()
        except Exception as exc:
            out['error'] = f'{type(exc).__name__}: {exc}'[:200]
            logger.warning('[ARCHIVE] %s : %s', spec.label, exc)
            continue
        # Purge des lignes sources déjà copiées, seulement après un passage réussi et jusqu'à la dernière heure archivée
        if spec.purge is not None:
            try:
                archived = store.max_ts(spec.source)
                if archived is not None:
                    out['purged'] = spec.purge(path, archived, now or datetime.now(timezone.utc), spec.overlap_hours)
            except Exception as exc:
                out['purge_error'] = f'{type(exc).__name__}: {exc}'[:200]
                logger.warning('[ARCHIVE] purge %s : %s', spec.label, exc)
    return report


def run(store, client, redis_series=src.REDIS_SERIES, sqlite_series=src.SQLITE_SERIES, now: Optional[datetime] = None) -> dict:
    """Un passage. `client` : client Redis (ou None s'il est indisponible)."""
    started = time.monotonic()
    now = now or datetime.now(timezone.utc)
    report = {'generated_at': now.isoformat(), 'ok': True, 'error': None, 'redis': {}, 'sqlite': {}, 'archive': {}}
    if client is None:
        report['ok'], report['error'] = False, 'redis_indisponible'
    else:
        report['redis'] = archive_redis(store, client, redis_series, now)
    report['sqlite'] = archive_sqlite(store, sqlite_series, now)
    errors = [e for s in report['redis'].values() for e in s['errors']] + \
             [f"{name} : {s['error']}" for name, s in report['sqlite'].items() if s['error']]
    if errors:
        report['ok'] = False
        report['error'] = report['error'] or f'{len(errors)} source(s) en erreur : {errors[0]}'
    report['errors'] = errors[:20]
    report['new_points'] = sum(s['inserted'] for s in report['redis'].values()) + \
        sum(s['inserted'] for s in report['sqlite'].values())
    try:
        report['archive'] = store.stats()
    except Exception as exc:
        report['archive'] = {'error': f'{type(exc).__name__}: {exc}'[:200]}
    report['seconds'] = round(time.monotonic() - started, 1)
    return report


def run_and_publish(store=None, client=None, sink: Optional[Callable] = None, now: Optional[datetime] = None) -> dict:
    if store is None:
        from Flask.modules.archive.store import PgArchiveStore
        store = PgArchiveStore()
    if client is None:
        from Flask.utils.redis_cache import redis_conn
        client = redis_conn()
    if sink is None:
        from Flask.utils.redis_cache import redis_set as sink
    report = run(store, client, now=now)
    try:
        sink(KEY_STATUS, report, STATUS_TTL)
    except Exception as exc:
        logger.warning('[ARCHIVE] état non publié : %s', exc)
    return report
