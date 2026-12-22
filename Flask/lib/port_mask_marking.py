"""
Flask/lib/port_mask_marking.py
Décision Q25 de l'auteur (10/12/2026) : les occupations des ports publiées sous les masques d'eau que le contrôle contre
WorldCover n'a pas validés sont marquées absentes, comme les zéros thermiques de Q1a. Elles portent la méthode
`postes_reels` (déployée le 02/11/2026 à 20:44 UTC, PR #187, jusqu'au déploiement de S33). Les masques en service sur
toute la période, construits les 02 et 03/11, ont été contrôlés le 10/12/2026 (audit satellite, § 37.12) : 18 non
validés, Jebel Ali (AEJEA) seul validé. Ses valeurs restent ; celles des 18 autres ports, et tout indice qu'elles ont
nourri, deviennent absents.

Où sont ces valeurs :
- `port:occupancy:history` (Redis, miroir SQLite `redis_tier2.db`, 90 relevés quotidiens, réécrit par chaque balayage) :
  chaque relevé `postes_reels` est réécrit marqué ; ce qui avait été écrit reste lisible dans sa marque
  (`marked_absent.written`) et n'est plus une mesure ;
- `series_archive` (PostgreSQL ; source `redis`, clé `port:occupancy:history`, un point par jour) : la même marque.
  L'archiveur recopie la série vivante dans l'archive à chaque passage : un relevé resté non marqué dans Redis
  effacerait la marque. Les deux sont donc marqués dans la même opération ;
- `signal_observations` (PostgreSQL, signaux faibles) : la mesure `log.port_berth_occupancy` recopie depuis l'archive
  l'indice global et les indices régionaux de ces relevés. `value` y est NOT NULL : les lignes dont la valeur devient
  absente sont supprimées (après copie), et la relecture de l'archive marquée ne les recrée pas.

Marque d'un relevé (méthode `postes_reels`) :
- `ports` et `passes` ne gardent que les ports au masque validé ;
- `global_index` et chaque indice de `regional` deviennent None, sauf si tous les ports qui les ont nourris (mesurés au
  radar, capacité sourcée, `compute_port_activity_index`) sont validés ;
- `legacy_global_index` (bande entière, même fréquence d'eau fautive) devient None ;
- `method`, `date` et `ports_measured` (un compte du balayage) restent ;
- `marked_absent` : raison, décision, contrôle, instant du marquage, ports gardés, valeurs écrites retirées.

Hors décision, jamais touchés : les indices qui en ont été tirés et gardent leur propre histoire (tension du fret
`logistics:freight_tension:history`, statistiques de la composante « ports » de l'Oracle), les détections des signaux
faibles (`signal_events`, comptées), les valeurs courantes (`port:occupancy:*`, remplacées par le premier balayage de
S33) et `tradebot_v2_observations` : l'archive des observations garde ce que les moteurs ont vu ; la bascule y est notée
par l'auteur, pas réécrite.

Garde-fous :
- S33 doit tourner : le dernier relevé de l'historique doit porter une autre méthode que `postes_reels` (un balayage du
  nouveau moteur a eu lieu), sinon l'ancien moteur écrirait encore des relevés non marqués ;
- aucune écriture pendant un balayage des ports (06:30, 14:30, 22:30, heure de Paris, 16 min au plus) ni quand son
  verrou est posé ; le verrou du balayage est pris le temps de l'écriture ;
- la série vivante est réécrite seulement si elle n'a pas changé depuis sa lecture (WATCH de Redis) ; la mise à jour de
  PostgreSQL est préparée dans une transaction ouverte avant, validée après ;
- relecture après écriture ; le script est idempotent (un relevé déjà marqué n'est pas réécrit) : le relancer complète.

Commandes (sur le serveur, après le déploiement de S33 et un premier balayage) :
    cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 -m Flask.lib.port_mask_marking
        simulation : compte, n'écrit rien
    ... .venv/bin/python3 -m Flask.lib.port_mask_marking --commit
        copie (le rapport donne le dossier), puis écriture
    ... .venv/bin/python3 -m Flask.lib.port_mask_marking --restore <dossier de la copie> [--commit]
        remet la série vivante, l'archive et les observations telles que la copie les a gardées
"""

import copy
import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable, List, Optional

HISTORY_KEY = 'port:occupancy:history'
HISTORY_TTL = 86400 * 7                      # celui du balayage (`scan_port_occupancy`)
ARCHIVE_SOURCE = 'redis'
FAULTY_METHOD = 'postes_reels'
WEAK_METRIC = 'log.port_berth_occupancy'
SCAN_LOCK = 'celery:lock:scan_port_occupancy'
LOCK_TTL = 120
SCAN_HOURS = (6, 14, 22)                     # heure de Paris (`celery_app`, minute 30, 960 s au plus)
SCAN_WINDOW = (25, 50)                       # minutes de ces heures où rien n'est écrit
DECISION = 'auteur, 10/12/2026 (Q25)'
CHECK = 'contrôle A contre WorldCover 2021, serveur, 10/12/2026 18:01 UTC (audit satellite, § 37.12)'
VALIDATED = frozenset({'AEJEA'})             # seul masque en service validé par ce contrôle
REASON = ("masque d'eau du moteur non validé contre WorldCover 2021 (postes réels en partie sur la terre) : occupation "
          "publiée sous la méthode postes_reels, pas une mesure du port")
UNTOUCHED = ('logistics:freight_tension:history', "statistiques de la composante « ports » de l'Oracle",
             'signal_events', 'port:occupancy:* (valeurs courantes)', 'tradebot_v2_observations')
HISTORY_FILE = 'port_occupancy_history.json'
ARCHIVE_FILE = 'series_archive_port_occupancy.json'
OBSERVATIONS_FILE = 'signal_observations_port_berth_occupancy.json'


class Refused(Exception):
    pass


# --- Un relevé --------------------------------------------------------------------------------------------------------

def is_marked(entry) -> bool:
    return isinstance(entry, dict) and ((entry.get('marked_absent') or {}).get('decision') == DECISION)


def is_target(entry) -> bool:
    return isinstance(entry, dict) and entry.get('method') == FAULTY_METHOD and not is_marked(entry)


def _ports_meta():
    from Flask.modules.satellite.port_occupancy import STRATEGIC_PORTS
    return {p['code']: p for p in STRATEGIC_PORTS}


def _fed(entry, meta) -> List[str]:
    """Ports qui ont nourri les indices du relevé : mesurés au radar (`ports`) et de capacité sourcée."""
    return [c for c in (entry.get('ports') or {})
            if isinstance((meta.get(c) or {}).get('capacity_teu'), (int, float))]


def mark_entry(entry: dict, now: datetime, meta: Optional[dict] = None) -> Optional[dict]:
    """Relevé marqué, ou None s'il n'y a rien à marquer (autre méthode, déjà marqué, rien d'écrit à retirer)."""
    if not is_target(entry):
        return None
    meta = meta if meta is not None else _ports_meta()
    out, written = copy.deepcopy(entry), {}
    ports, passes = entry.get('ports') or {}, entry.get('passes') or {}
    removed = {c: v for c, v in ports.items() if c not in VALIDATED}
    removed_passes = {c: v for c, v in passes.items() if c not in VALIDATED}
    out['ports'] = {c: v for c, v in ports.items() if c in VALIDATED}
    out['passes'] = {c: v for c, v in passes.items() if c in VALIDATED}
    if removed:
        written['ports'] = removed
    if removed_passes:
        written['passes'] = removed_passes
    fed = _fed(entry, meta)
    if entry.get('global_index') is not None and not (fed and set(fed) <= VALIDATED):
        written['global_index'], out['global_index'] = entry['global_index'], None
    regional = entry.get('regional')
    if isinstance(regional, dict):
        for name, value in regional.items():
            fed_r = [c for c in fed if (meta.get(c) or {}).get('region') == name]
            if value is not None and not (fed_r and set(fed_r) <= VALIDATED):
                written.setdefault('regional', {})[name] = value
                out['regional'][name] = None
    if entry.get('legacy_global_index') is not None:
        written['legacy_global_index'], out['legacy_global_index'] = entry['legacy_global_index'], None
    if not written:
        return None
    out['marked_absent'] = {'reason': REASON, 'decision': DECISION, 'check': CHECK, 'marked_at': now.isoformat(),
                            'kept': sorted(out['ports']), 'written': written}
    return out


def original_of(entry: dict) -> dict:
    """Le relevé tel qu'écrit avant la marque (pour la restauration et les observations)."""
    if not is_marked(entry):
        return entry
    out = copy.deepcopy(entry)
    written = out.pop('marked_absent').get('written') or {}
    out['ports'] = {**(out.get('ports') or {}), **(written.get('ports') or {})}
    out['passes'] = {**(out.get('passes') or {}), **(written.get('passes') or {})}
    for name in ('global_index', 'legacy_global_index'):
        if name in written:
            out[name] = written[name]
    for name, value in (written.get('regional') or {}).items():
        out.setdefault('regional', {})[name] = value
    return out


def _day(entry) -> Optional[date]:
    try:
        return datetime.strptime(str(entry.get('date')), '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def observation_targets(entries) -> List[tuple]:
    """(mesure, sujet, jour) des signaux faibles dont la valeur devient absente, tirés par l'extracteur des signaux
    faibles lui-même (`recorders.ARCHIVE_SERIES`) du relevé d'origine et du relevé marqué."""
    from Flask.modules.weak_signals.recorders import ARCHIVE_SERIES
    extract = dict(ARCHIVE_SERIES)[HISTORY_KEY]
    out = set()
    meta = _ports_meta()
    now = datetime.now(timezone.utc)
    for entry in entries:
        if not isinstance(entry, dict) or entry.get('method') != FAULTY_METHOD or _day(entry) is None:
            continue
        original = original_of(entry)
        marked = entry if is_marked(entry) else mark_entry(entry, now, meta)
        if marked is None:
            continue
        after = {(m, s): v for m, s, v in extract(marked)}
        for metric, subject, value in extract(original):
            if value is not None and after.get((metric, subject)) is None:
                out.add((metric, subject, _day(entry)))
    return sorted(out)


def summarise(entries) -> dict:
    out = {'entries': 0, 'by_method': {}, 'targets': 0, 'marked': 0, 'first': None, 'last': None,
           'port_values_removed': {}, 'global_removed': 0, 'regional_removed': 0, 'legacy_removed': 0,
           'kept_values': {}}
    now, meta = datetime.now(timezone.utc), _ports_meta()
    days = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        out['entries'] += 1
        method = str(entry.get('method'))
        out['by_method'][method] = out['by_method'].get(method, 0) + 1
        if is_marked(entry):
            out['marked'] += 1
        marked = mark_entry(entry, now, meta)
        if marked is None:
            continue
        out['targets'] += 1
        days.append(str(entry.get('date')))
        written = marked['marked_absent']['written']
        for code in written.get('ports') or {}:
            out['port_values_removed'][code] = out['port_values_removed'].get(code, 0) + 1
        for code in marked['ports']:
            out['kept_values'][code] = out['kept_values'].get(code, 0) + 1
        out['global_removed'] += 'global_index' in written
        out['regional_removed'] += len(written.get('regional') or {})
        out['legacy_removed'] += 'legacy_global_index' in written
    out['first'], out['last'] = (min(days), max(days)) if days else (None, None)
    return out


# --- Série vivante (Redis et son miroir SQLite) -----------------------------------------------------------------------

def tier2_path() -> Path:
    from Flask.utils import redis_cache
    return Path(redis_cache._DB_PATH)


class LiveHistory:
    """`port:occupancy:history` lu dans Redis lui-même (jamais le miroir) ; réécrit comme `redis_set` (Redis, puis
    miroir), seulement si Redis n'a pas changé depuis la lecture."""

    def __init__(self, client, mirror: Optional[Path]):
        self.client, self.mirror = client, mirror

    def read(self):
        raw = self.client.get(HISTORY_KEY)
        if raw is None:
            return None, None
        value = json.loads(raw)
        return (value if isinstance(value, list) else None), raw

    def write(self, history: list, expected_raw) -> None:
        payload = json.dumps(history, default=str, ensure_ascii=False)
        from redis.exceptions import WatchError
        with self.client.pipeline() as pipe:
            try:
                pipe.watch(HISTORY_KEY)
                if pipe.get(HISTORY_KEY) != expected_raw:
                    raise Refused('historique réécrit depuis sa lecture (un balayage ?) : rien n\'est écrit, relancer')
                pipe.multi()
                pipe.setex(HISTORY_KEY, HISTORY_TTL, payload)
                pipe.execute()
            except WatchError:
                raise Refused('historique réécrit pendant l\'écriture : rien n\'est écrit, relancer')
        if self.mirror is not None and Path(self.mirror).exists():
            conn = sqlite3.connect(str(self.mirror), timeout=60)
            try:
                with conn:
                    conn.execute('INSERT OR REPLACE INTO kv (key, value, ttl, ts) VALUES (?, ?, ?, ?)',
                                 (HISTORY_KEY, payload, HISTORY_TTL, datetime.now(timezone.utc).timestamp()))
            finally:
                conn.close()


def redis_client():
    from Flask.utils.redis_cache import redis_conn
    client = redis_conn()
    if client is None:
        raise RuntimeError('Redis injoignable')
    return client


# --- PostgreSQL : archive et observations des signaux faibles ---------------------------------------------------------

class Pg:
    """Une transaction (validée ou annulée par l'appelant)."""

    SELECT_ARCHIVE = ("SELECT ts, granularity, value, first_archived_at, archived_at FROM series_archive "
                      "WHERE source = %s AND key = %s ORDER BY ts")
    # Garde : la ligne porte encore la méthode fautive sans la marque (un archivage concurrent a pu la changer).
    MARK = ("UPDATE series_archive SET value = %s::jsonb, archived_at = NOW() "
            "WHERE source = %s AND key = %s AND ts = %s "
            "AND value->>'method' = %s AND value->'marked_absent' IS NULL")
    RESTORE_ARCHIVE = ("UPDATE series_archive SET value = %s::jsonb, archived_at = NOW() "
                       "WHERE source = %s AND key = %s AND ts = %s AND value->'marked_absent'->>'decision' = %s")
    SELECT_OBS = ("SELECT metric, subject, day, value, n, quality, first_recorded_at, recorded_at "
                  "FROM signal_observations WHERE metric = %s ORDER BY subject, day")
    DELETE_OBS = "DELETE FROM signal_observations WHERE metric = %s AND subject = %s AND day = %s"
    INSERT_OBS = ("INSERT INTO signal_observations "
                  "(metric, subject, day, value, n, quality, first_recorded_at, recorded_at) "
                  "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s) ON CONFLICT (metric, subject, day) DO NOTHING")
    COUNT_EVENTS = "SELECT COUNT(*) FROM signal_events WHERE metric = %s"

    def __init__(self, conn):
        self.conn = conn

    def archive_rows(self) -> List[dict]:
        cur = self.conn.cursor()
        cur.execute(self.SELECT_ARCHIVE, (ARCHIVE_SOURCE, HISTORY_KEY))
        out = []
        for ts, granularity, value, first, last in cur.fetchall():
            value = json.loads(value) if isinstance(value, str) else value
            out.append({'ts': ts.astimezone(timezone.utc), 'granularity': granularity, 'value': value,
                        'first_archived_at': _iso(first), 'archived_at': _iso(last)})
        return out

    def mark(self, rows: List[dict]) -> int:
        from Flask.modules.archive.store import dump
        cur, done = self.conn.cursor(), 0
        for row in rows:
            cur.execute(self.MARK, (dump(row['marked']), ARCHIVE_SOURCE, HISTORY_KEY, row['ts'], FAULTY_METHOD))
            done += cur.rowcount
        return done

    def restore_archive(self, saved: List[dict]) -> int:
        from Flask.modules.archive.store import dump
        cur, done = self.conn.cursor(), 0
        for row in saved:
            cur.execute(self.RESTORE_ARCHIVE, (dump(row['value']), ARCHIVE_SOURCE, HISTORY_KEY, row['ts'], DECISION))
            done += cur.rowcount
        return done

    def observations(self) -> List[dict]:
        cur = self.conn.cursor()
        cur.execute(self.SELECT_OBS, (WEAK_METRIC,))
        out = []
        for metric, subject, day, value, n, quality, first, last in cur.fetchall():
            out.append({'metric': metric, 'subject': subject, 'day': day, 'value': value, 'n': n,
                        'quality': json.loads(quality) if isinstance(quality, str) else quality,
                        'first_recorded_at': _iso(first), 'recorded_at': _iso(last)})
        return out

    def delete_observations(self, targets) -> int:
        cur, done = self.conn.cursor(), 0
        for metric, subject, day in targets:
            cur.execute(self.DELETE_OBS, (metric, subject, day))
            done += cur.rowcount
        return done

    def insert_observations(self, saved: List[dict]) -> int:
        cur, done = self.conn.cursor(), 0
        for o in saved:
            cur.execute(self.INSERT_OBS, (o['metric'], o['subject'], o['day'], o['value'], o['n'],
                                          json.dumps(o['quality'] or {}), o['first_recorded_at'], o['recorded_at']))
            done += cur.rowcount
        return done

    def count_events(self) -> int:
        cur = self.conn.cursor()
        cur.execute(self.COUNT_EVENTS, (WEAK_METRIC,))
        return int(cur.fetchone()[0])


def pg_connect():
    from Flask.modules.archive.store import PgArchiveStore
    return PgArchiveStore._default_connect()        # DATABASE_URL, comme l'archiveur et les signaux faibles


# --- Opérations -------------------------------------------------------------------------------------------------------

def _iso(ts) -> Optional[str]:
    return ts.isoformat() if isinstance(ts, (datetime, date)) else ts


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding='utf-8')


def in_scan_window(now: datetime) -> bool:
    from zoneinfo import ZoneInfo
    local = now.astimezone(ZoneInfo('Europe/Paris'))
    return local.hour in SCAN_HOURS and SCAN_WINDOW[0] <= local.minute < SCAN_WINDOW[1]


def _latest_method(history: list) -> Optional[str]:
    dated = [h for h in history if isinstance(h, dict) and _day(h) is not None]
    return max(dated, key=_day).get('method') if dated else None


def run(commit: bool = False, client=None, mirror: Optional[Path] = None, connect: Callable = pg_connect,
        backup_root: Optional[Path] = None, now: Optional[datetime] = None) -> dict:
    """Compte (simulation), ou copie puis marque (commit). Rend le rapport ; 'refused' dit pourquoi rien n'est écrit."""
    now = now or datetime.now(timezone.utc)
    report = {'decision': DECISION, 'check': CHECK, 'validated_ports_kept': sorted(VALIDATED),
              'mode': 'écriture' if commit else 'simulation', 'untouched': list(UNTOUCHED), 'live': None,
              'archive': None, 'observations': None, 'events_untouched': None, 'latest_method': None, 'backup': None,
              'written': None, 'after': None, 'refused': None}
    try:
        client = client if client is not None else redis_client()
        mirror = mirror if mirror is not None else tier2_path()
        live = LiveHistory(client, mirror)
        history, raw = live.read()
    except Exception as exc:
        report['refused'] = f'Redis illisible ({type(exc).__name__}: {str(exc)[:160]}) : rien n\'est écrit'
        return report
    if history is None:
        report['refused'] = f'{HISTORY_KEY} absent de Redis ou illisible : rien n\'est écrit'
        return report
    report['live'] = summarise(history)
    report['latest_method'] = _latest_method(history)
    live_marked = [mark_entry(h, now) if is_target(h) else h for h in history]
    live_marked = [m if m is not None else h for m, h in zip(live_marked, history)]
    live_changed = sum(1 for a, b in zip(history, live_marked) if a is not b)

    try:
        pg = connect()
    except Exception as exc:
        report['refused'] = f'PostgreSQL inaccessible ({type(exc).__name__}: {str(exc)[:160]}) : rien n\'est écrit'
        return report
    try:
        db = Pg(pg)
        rows = db.archive_rows()
        report['archive'] = {'source': ARCHIVE_SOURCE, 'key': HISTORY_KEY, **summarise([r['value'] for r in rows])}
        live_days = {str(h.get('date')) for h in history if isinstance(h, dict)}
        report['archive']['targets_outside_live'] = sum(
            1 for r in rows if is_target(r['value']) and str(r['value'].get('date')) not in live_days)
        archive_targets = []
        for r in rows:
            marked = mark_entry(r['value'], now) if is_target(r['value']) else None
            if marked is not None:
                archive_targets.append(dict(r, marked=marked))
        obs = db.observations()
        targets = set(observation_targets(history + [r['value'] for r in rows]))
        obs_targets = [o for o in obs if (o['metric'], o['subject'], o['day']) in targets]
        report['observations'] = {'metric': WEAK_METRIC, 'rows': len(obs), 'to_delete': len(obs_targets),
                                  'subjects': sorted({o['subject'] for o in obs_targets})}
        report['events_untouched'] = db.count_events()
        if not commit:
            return report

        if report['latest_method'] in (None, FAULTY_METHOD):
            report['refused'] = ('le dernier relevé porte encore la méthode postes_reels : déployer S33 et attendre un '
                                 'balayage du nouveau moteur avant d\'écrire')
            return report
        if in_scan_window(now):
            report['refused'] = 'balayage des ports en cours ou imminent (06:30, 14:30, 22:30, Paris) : réessayer après'
            return report
        if not live_changed and not archive_targets and not obs_targets:
            report['written'] = {'live_marked': 0, 'archive_marked': 0, 'observations_deleted': 0}
            return report
        if not client.set(SCAN_LOCK, 'q25', nx=True, ex=LOCK_TTL):
            report['refused'] = f'verrou du balayage posé ({SCAN_LOCK}) : balayage en cours, réessayer après'
            return report
        try:
            folder = Path(backup_root or Path(mirror).parent) / f'ports_q25_{now:%Y%m%dT%H%M%SZ}'
            folder.mkdir(parents=True, exist_ok=False)
            _write_json(folder / HISTORY_FILE, history)
            _write_json(folder / ARCHIVE_FILE, [{k: (_iso(r[k]) if k == 'ts' else r[k]) for k in
                                                 ('ts', 'granularity', 'value', 'first_archived_at', 'archived_at')}
                                                for r in archive_targets])
            _write_json(folder / OBSERVATIONS_FILE, obs_targets)
            report['backup'] = str(folder)

            marked = db.mark(archive_targets)                       # transaction ouverte, pas encore validée
            deleted = db.delete_observations([(o['metric'], o['subject'], o['day']) for o in obs_targets])
            try:
                if live_changed:
                    live.write(live_marked, raw)
            except Exception as exc:
                pg.rollback()
                report['refused'] = (str(exc) if isinstance(exc, Refused)
                                     else f'écriture de Redis en échec ({type(exc).__name__}: {str(exc)[:160]})')
                report['written'] = {'live_marked': 0, 'archive_marked': 0, 'observations_deleted': 0}
                return report
            pg.commit()
        finally:
            if client.get(SCAN_LOCK) == 'q25':
                client.delete(SCAN_LOCK)
        report['written'] = {'live_marked': live_changed, 'archive_marked': marked, 'observations_deleted': deleted}

        after, _ = live.read()
        db_after = Pg(pg)
        rows_after = db_after.archive_rows()
        left = set(observation_targets((after or []) + [r['value'] for r in rows_after]))
        report['after'] = {
            'live_unmarked': sum(1 for h in after or [] if mark_entry(h, now) is not None),
            'archive_unmarked': sum(1 for r in rows_after if mark_entry(r['value'], now) is not None),
            'observations_left': sum(1 for o in db_after.observations()
                                     if (o['metric'], o['subject'], o['day']) in left)}
        return report
    finally:
        pg.close()


def restore(folder: Path, commit: bool = False, client=None, mirror: Optional[Path] = None,
            connect: Callable = pg_connect) -> dict:
    """Remet ce que la copie a gardé : relevés vivants qui portent encore la marque de Q25 (remplacés par le relevé
    d'origine du même jour), lignes d'archive qui la portent encore, observations supprimées (si elles manquent)."""
    folder = Path(folder)
    saved_history = json.loads((folder / HISTORY_FILE).read_text(encoding='utf-8'))
    saved_archive = json.loads((folder / ARCHIVE_FILE).read_text(encoding='utf-8'))
    saved_obs = json.loads((folder / OBSERVATIONS_FILE).read_text(encoding='utf-8'))
    for row in saved_archive:
        row['ts'] = datetime.fromisoformat(row['ts'])
    originals = {str(h.get('date')): h for h in saved_history if isinstance(h, dict)}
    report = {'mode': 'écriture' if commit else 'simulation', 'backup': str(folder),
              'history_saved': len(saved_history), 'archive_saved': len(saved_archive),
              'observations_saved': len(saved_obs), 'written': None, 'refused': None}
    if not commit:
        return report
    client = client if client is not None else redis_client()
    mirror = mirror if mirror is not None else tier2_path()
    live = LiveHistory(client, mirror)
    history, raw = live.read()
    if history is None:
        report['refused'] = f'{HISTORY_KEY} absent de Redis : rien n\'est écrit'
        return report
    restored_live = [originals.get(str(h.get('date')), h) if is_marked(h) else h for h in history]
    live_restored = sum(1 for a, b in zip(history, restored_live) if a is not b)
    pg = connect()
    try:
        db = Pg(pg)
        restored = db.restore_archive(saved_archive)
        inserted = db.insert_observations(saved_obs)
        try:
            if live_restored:
                live.write(restored_live, raw)
        except Exception as exc:
            pg.rollback()
            report['refused'] = str(exc)
            return report
        pg.commit()
        report['written'] = {'live_restored': live_restored, 'archive_restored': restored,
                             'observations_inserted': inserted}
        return report
    finally:
        pg.close()


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        description='Décision Q25 : occupations des ports sous masques non validés marquées absentes')
    parser.add_argument('--commit', action='store_true', help='écrire (sans : simulation)')
    parser.add_argument('--restore', metavar='DOSSIER', help='remettre ce que la copie DOSSIER a gardé')
    parser.add_argument('--backup-root', metavar='DOSSIER',
                        help='où créer la copie (sinon : le dossier de redis_tier2.db)')
    args = parser.parse_args(argv)
    if args.restore:
        report = restore(Path(args.restore), commit=args.commit)
    else:
        report = run(commit=args.commit, backup_root=args.backup_root)
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    return 1 if report.get('refused') else 0


if __name__ == '__main__':
    raise SystemExit(main())
