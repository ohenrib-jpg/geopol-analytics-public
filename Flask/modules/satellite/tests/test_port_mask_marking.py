"""
Décision Q25 de l'auteur (10/12/2026) : `Flask/lib/port_mask_marking.py` marque absentes les occupations des ports
publiées sous les masques d'eau non validés (méthode `postes_reels`), dans la série vivante (Redis et son miroir), dans
l'archive et dans les observations des signaux faibles, comme Q1a pour les zéros thermiques.

Doublures : un faux Redis (WATCH compris), un vrai miroir SQLite (fichier temporaire, table `kv` de `redis_cache`) et
une fausse connexion PostgreSQL qui interprète en Python les requêtes du script, transaction comprise. Elles prouvent la
logique (ce qui est compté, marqué, supprimé, gardé, copié, restauré, refusé), pas le SQL sur un vrai PostgreSQL ni les
données du serveur : la simulation sur le serveur (commande en tête du module) lit les vraies lignes sans rien écrire,
et son rapport donne les comptes avant toute écriture.

Le script est un outil nouveau : il n'a pas d'ancienne version sur laquelle ces tests échoueraient d'abord.
"""

import copy
import json
import sqlite3
from datetime import date, datetime, timezone

import pytest
from redis.exceptions import WatchError

from Flask.lib import port_mask_marking as pmm
from Flask.modules.weak_signals.recorders import ARCHIVE_SERIES

UTC = timezone.utc
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)             # 11:00 à Paris : hors des balayages

OLD = {'date': '2026-10-30', 'global_index': 48.0, 'regional': {'asie': 50.0}, 'ports_measured': 12,
       'ports': {'CNSHA': 50.0}}                                                    # sans méthode : bande entière
BUSY = {'date': '2026-11-20', 'method': 'postes_reels', 'global_index': 61.2,
        'regional': {'asie': 64.0, 'mena': 55.5, 'europe': 58.0}, 'ports_measured': 4,
        'ports': {'CNSHA': 70.0, 'AEJEA': 41.0, 'AEKHL': 66.0, 'NLRTM': 58.0, 'ILHFA': 30.0},
        'passes': {'CNSHA': {'at': '2026-11-20T09:50:00Z', 'occupancy': 70.0},
                   'AEJEA': {'at': '2026-11-19T02:10:00Z', 'occupancy': 41.0}},
        'legacy_global_index': 44.0}
ONLY_JEBEL_ALI = {'date': '2026-11-21', 'method': 'postes_reels', 'global_index': 41.0, 'regional': {'mena': 41.0},
                  'ports_measured': 1, 'ports': {'AEJEA': 41.0}, 'passes': {}, 'legacy_global_index': 39.0}
NEW = {'date': '2026-12-12', 'method': 'postes_reels_controles', 'global_index': 57.0, 'regional': {'asie': 57.0},
       'ports_measured': 1, 'ports': {'CNSHA': 57.0}, 'passes': {}, 'legacy_global_index': 50.0}
HISTORY = [OLD, BUSY, ONLY_JEBEL_ALI, NEW]


def _ts(entry):
    return datetime.strptime(entry['date'], '%Y-%m-%d').replace(tzinfo=UTC)


def _weak_points(entry):
    return {(m, s): v for m, s, v in dict(ARCHIVE_SERIES)[pmm.HISTORY_KEY](entry)}


# --- Doublures --------------------------------------------------------------------------------------------------------

class FakeRedis:
    def __init__(self, history=HISTORY, on_exec=None):
        self.data = {pmm.HISTORY_KEY: json.dumps(history, ensure_ascii=False)} if history is not None else {}
        self.ttl = {}
        self.on_exec = on_exec                     # écriture concurrente simulée entre WATCH et EXEC

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True

    def setex(self, key, ttl, value):
        self.data[key], self.ttl[key] = value, ttl

    def delete(self, key):
        self.data.pop(key, None)

    def pipeline(self):
        return FakePipe(self)

    def history(self):
        return json.loads(self.data[pmm.HISTORY_KEY])


class FakePipe:
    def __init__(self, redis):
        self.r, self.watched, self.ops = redis, None, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def watch(self, key):
        self.watched = (key, self.r.data.get(key))

    def get(self, key):
        return self.r.data.get(key)

    def multi(self):
        pass

    def setex(self, key, ttl, value):
        self.ops.append((key, ttl, value))

    def execute(self):
        if self.r.on_exec:
            self.r.on_exec(self.r)
        key, seen = self.watched
        if self.r.data.get(key) != seen:
            raise WatchError('watched key changed')
        for key, ttl, value in self.ops:
            self.r.setex(key, ttl, value)


def _mirror(directory, history=HISTORY):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / 'redis_tier2.db'
    conn = sqlite3.connect(str(path))
    with conn:
        conn.execute('CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL, ttl INTEGER DEFAULT 0, '
                     'ts REAL NOT NULL)')
        conn.execute('INSERT INTO kv VALUES (?, ?, ?, ?)', (pmm.HISTORY_KEY, json.dumps(history), 604800, 0.0))
        conn.execute('INSERT INTO kv VALUES (?, ?, ?, ?)', ('autre:cle', '{"v": 1}', 60, 0.0))
    conn.close()
    return path


def _mirror_value(path, key=pmm.HISTORY_KEY):
    conn = sqlite3.connect(str(path))
    try:
        return json.loads(conn.execute('SELECT value FROM kv WHERE key = ?', (key,)).fetchone()[0])
    finally:
        conn.close()


OBS = [(m, s, date(2026, 11, 20), v) for (m, s), v in _weak_points(BUSY).items() if v is not None] + \
      [(m, s, date(2026, 11, 21), v) for (m, s), v in _weak_points(ONLY_JEBEL_ALI).items() if v is not None] + \
      [('log.port_berths_checked', 'system:ports-global', date(2026, 12, 12), 57.0),
       ('log.port_activity', 'system:ports-global', date(2026, 10, 30), 48.0)]


class FakePg:
    """series_archive, signal_observations et signal_events en mémoire ; une transaction."""

    def __init__(self, history=HISTORY):
        self.archive = {(pmm.ARCHIVE_SOURCE, pmm.HISTORY_KEY, _ts(h)): {'granularity': 'day', 'value': copy.deepcopy(h),
                                                                        'first': 'F', 'last': 'L'} for h in history}
        other = {'date': '2026-11-20', 'method': 'postes_reels'}              # une autre clé : jamais touchée
        self.archive[('redis', 'lsi:transit:history', _ts(BUSY))] = {'granularity': 'day', 'value': other,
                                                                     'first': 'F', 'last': 'L'}
        self.obs = {(m, s, d): {'value': v, 'n': 1, 'quality': {}, 'first': 'F', 'last': 'L'} for m, s, d, v in OBS}
        self.events = [('log.port_berth_occupancy', 'system:ports-global', date(2026, 11, 20)),
                       ('log.port_berths_checked', 'system:ports-global', date(2026, 12, 12))]
        self.committed = copy.deepcopy((self.archive, self.obs))
        self.statements = []

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed = copy.deepcopy((self.archive, self.obs))

    def rollback(self):
        self.archive, self.obs = copy.deepcopy(self.committed)

    def close(self):
        self.rollback()

    def archive_values(self, key=pmm.HISTORY_KEY):
        return {ts: row['value'] for (s, k, ts), row in sorted(self.committed[0].items(), key=lambda kv: kv[0][2])
                if k == key}

    def observations(self):
        return {k: row['value'] for k, row in self.committed[1].items()}


class FakeCursor:
    def __init__(self, pg):
        self.pg, self.rowcount, self._rows = pg, -1, []

    def execute(self, sql, params):
        pg = self.pg
        pg.statements.append(sql)
        if sql == pmm.Pg.SELECT_ARCHIVE:
            source, key = params
            self._rows = [(ts, r['granularity'], copy.deepcopy(r['value']), r['first'], r['last'])
                          for (s, k, ts), r in sorted(pg.archive.items(), key=lambda kv: kv[0][2])
                          if s == source and k == key]
        elif sql == pmm.Pg.MARK:
            value, source, key, ts, method = params
            row = pg.archive.get((source, key, ts))
            ok = row is not None and row['value'].get('method') == method and 'marked_absent' not in row['value']
            if ok:
                row['value'], row['last'] = json.loads(value), 'NOW'
            self.rowcount = int(ok)
        elif sql == pmm.Pg.RESTORE_ARCHIVE:
            value, source, key, ts, decision = params
            row = pg.archive.get((source, key, ts))
            ok = row is not None and (row['value'].get('marked_absent') or {}).get('decision') == decision
            if ok:
                row['value'], row['last'] = json.loads(value), 'NOW'
            self.rowcount = int(ok)
        elif sql == pmm.Pg.SELECT_OBS:
            (metric,) = params
            self._rows = [(m, s, d, r['value'], r['n'], copy.deepcopy(r['quality']), r['first'], r['last'])
                          for (m, s, d), r in sorted(pg.obs.items()) if m == metric]
        elif sql == pmm.Pg.DELETE_OBS:
            self.rowcount = int(pg.obs.pop(tuple(params), None) is not None)
        elif sql == pmm.Pg.INSERT_OBS:
            m, s, d, v, n, quality, first, last = params
            d = d if isinstance(d, date) else date.fromisoformat(d)
            if (m, s, d) in pg.obs:
                self.rowcount = 0
            else:
                pg.obs[(m, s, d)] = {'value': v, 'n': n, 'quality': json.loads(quality), 'first': first, 'last': last}
                self.rowcount = 1
        elif sql == pmm.Pg.COUNT_EVENTS:
            self._rows = [(sum(1 for e in pg.events if e[0] == params[0]),)]
        else:
            raise AssertionError(f'requête inattendue : {sql}')

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0]


def _run(tmp_path, redis=None, pg=None, commit=True, now=NOW):
    redis = redis or FakeRedis()
    pg = pg or FakePg()
    mirror = _mirror(tmp_path)
    report = pmm.run(commit=commit, client=redis, mirror=mirror, connect=lambda: pg, backup_root=tmp_path, now=now)
    return report, redis, pg, mirror


# --- Un relevé --------------------------------------------------------------------------------------------------------

def test_a_faulty_entry_keeps_only_the_validated_port_and_says_what_was_written():
    marked = pmm.mark_entry(BUSY, NOW)
    assert marked['ports'] == {'AEJEA': 41.0} and set(marked['passes']) == {'AEJEA'}
    assert marked['global_index'] is None and marked['legacy_global_index'] is None
    # « mena » : Jebel Ali et Khalifa (non validé) l'ont nourri ; Haïfa n'entre pas dans l'indice (capacité non sourcée)
    assert marked['regional'] == {'asie': None, 'mena': None, 'europe': None}
    assert (marked['method'], marked['date'], marked['ports_measured']) == ('postes_reels', '2026-11-20', 4)
    mark = marked['marked_absent']
    assert mark['decision'] == 'auteur, 10/12/2026 (Q25)' and mark['kept'] == ['AEJEA']
    assert mark['written']['ports'] == {'CNSHA': 70.0, 'AEKHL': 66.0, 'NLRTM': 58.0, 'ILHFA': 30.0}
    assert mark['written']['global_index'] == 61.2 and mark['written']['regional'] == BUSY['regional']
    assert pmm.original_of(marked) == {**BUSY}                       # ce qui avait été écrit reste lisible


def test_an_index_fed_only_by_the_validated_port_stays():
    marked = pmm.mark_entry(ONLY_JEBEL_ALI, NOW)
    assert marked['global_index'] == 41.0 and marked['regional'] == {'mena': 41.0}
    assert marked['legacy_global_index'] is None                      # bande entière : même fréquence d'eau fautive
    assert marked['marked_absent']['written'] == {'legacy_global_index': 39.0}


def test_other_methods_and_marked_entries_are_never_targets():
    assert pmm.mark_entry(OLD, NOW) is None and pmm.mark_entry(NEW, NOW) is None
    assert pmm.mark_entry(pmm.mark_entry(BUSY, NOW), NOW) is None


def test_the_weak_signals_read_nothing_from_a_marked_entry():
    points = _weak_points(pmm.mark_entry(BUSY, NOW))
    assert points and all(v is None for v in points.values())        # la relecture de l'archive ne recrée rien


# --- Simulation, écriture ---------------------------------------------------------------------------------------------

def test_the_simulation_counts_and_writes_nothing(tmp_path):
    report, redis, pg, mirror = _run(tmp_path, commit=False)
    assert report['refused'] is None and report['mode'] == 'simulation'
    live = report['live']
    assert (live['entries'], live['targets'], live['first'], live['last']) == (4, 2, '2026-11-20', '2026-11-21')
    assert live['port_values_removed'] == {'CNSHA': 1, 'AEKHL': 1, 'NLRTM': 1, 'ILHFA': 1}
    assert live['kept_values'] == {'AEJEA': 2} and live['global_removed'] == 1 and live['legacy_removed'] == 2
    assert report['archive']['targets'] == 2 and report['archive']['targets_outside_live'] == 0
    assert report['observations']['to_delete'] == len(_weak_points(BUSY))
    assert report['events_untouched'] == 1 and report['latest_method'] == 'postes_reels_controles'
    assert redis.history() == HISTORY and _mirror_value(mirror) == HISTORY
    assert pg.archive_values()[_ts(BUSY)] == BUSY and not list(tmp_path.glob('ports_q25_*'))


def test_the_commit_marks_the_live_series_its_mirror_the_archive_and_the_weak_signals(tmp_path):
    report, redis, pg, mirror = _run(tmp_path)
    assert report['refused'] is None
    assert report['written'] == {'live_marked': 2, 'archive_marked': 2, 'observations_deleted': len(_weak_points(BUSY))}
    assert report['after'] == {'live_unmarked': 0, 'archive_unmarked': 0, 'observations_left': 0}

    live = redis.history()
    assert live[0] == OLD and live[3] == NEW                          # autres méthodes : intactes
    assert live[1] == pmm.mark_entry(BUSY, NOW) and live[2] == pmm.mark_entry(ONLY_JEBEL_ALI, NOW)
    assert redis.ttl[pmm.HISTORY_KEY] == pmm.HISTORY_TTL and _mirror_value(mirror) == live
    assert _mirror_value(mirror, 'autre:cle') == {'v': 1}
    # L'archive porte exactement les relevés vivants marqués : l'archiveur, qui recopie Redis, n'a rien à changer
    archive = pg.archive_values()
    assert [archive[_ts(h)] for h in live] == live
    assert pg.archive_values('lsi:transit:history')[_ts(BUSY)] == {'date': '2026-11-20', 'method': 'postes_reels'}
    obs = pg.observations()
    assert not any(k[2] == date(2026, 11, 20) for k in obs)
    assert obs[('log.port_berth_occupancy', 'system:ports-global', date(2026, 11, 21))] == 41.0   # Jebel Ali seul
    assert ('log.port_berths_checked', 'system:ports-global', date(2026, 12, 12)) in obs
    assert ('log.port_activity', 'system:ports-global', date(2026, 10, 30)) in obs
    assert len(pg.events) == 2 and not any('signal_events' in s and 'DELETE' in s for s in pg.statements)
    assert redis.get(pmm.SCAN_LOCK) is None                           # verrou rendu


def test_a_second_run_writes_nothing(tmp_path):
    _, redis, pg, _ = _run(tmp_path)
    report = pmm.run(commit=True, client=redis, mirror=_mirror(tmp_path / 'again', redis.history()),
                     connect=lambda: pg, backup_root=tmp_path, now=NOW)
    assert report['refused'] is None and report['live']['targets'] == 0
    assert report['written'] == {'live_marked': 0, 'archive_marked': 0, 'observations_deleted': 0}


def test_the_copy_holds_what_changed_and_the_restore_puts_it_back(tmp_path):
    redis, pg = FakeRedis(), FakePg()
    original_archive, original_obs = copy.deepcopy(pg.archive_values()), copy.deepcopy(pg.observations())
    report, _, _, mirror = _run(tmp_path, redis=redis, pg=pg)
    folder = tmp_path / 'ports_q25_20261212T100000Z'
    assert report['backup'] == str(folder)
    assert json.loads((folder / pmm.HISTORY_FILE).read_text(encoding='utf-8')) == HISTORY
    saved = json.loads((folder / pmm.ARCHIVE_FILE).read_text(encoding='utf-8'))
    assert [r['value'] for r in saved] == [BUSY, ONLY_JEBEL_ALI]
    assert len(json.loads((folder / pmm.OBSERVATIONS_FILE).read_text(encoding='utf-8'))) == len(_weak_points(BUSY))

    dry = pmm.restore(folder, commit=False, client=redis, mirror=mirror, connect=lambda: pg)
    assert dry['written'] is None and redis.history() != HISTORY
    done = pmm.restore(folder, commit=True, client=redis, mirror=mirror, connect=lambda: pg)
    assert done['written'] == {'live_restored': 2, 'archive_restored': 2,
                               'observations_inserted': len(_weak_points(BUSY))}
    assert redis.history() == HISTORY and _mirror_value(mirror) == HISTORY
    assert pg.archive_values() == original_archive and pg.observations() == original_obs


# --- Refus ------------------------------------------------------------------------------------------------------------

def _unchanged(redis, pg, mirror):
    return redis.history() == HISTORY and _mirror_value(mirror) == HISTORY and pg.archive_values()[_ts(BUSY)] == BUSY \
        and len(pg.observations()) == len(OBS)


def test_nothing_is_written_before_the_new_engine_has_scanned(tmp_path):
    history = HISTORY[:3]                                              # dernier relevé : postes_reels
    redis, pg = FakeRedis(history), FakePg(history)
    report, _, _, mirror = _run(tmp_path, redis=redis, pg=pg)
    assert 'S33' in report['refused'] and redis.history() == history and report['backup'] is None


@pytest.mark.parametrize('hour,minute', [(5, 25), (13, 40), (21, 49)])  # 06:25, 14:40, 22:49 à Paris (UTC+1)
def test_nothing_is_written_during_a_port_scan(tmp_path, hour, minute):
    report, redis, pg, mirror = _run(tmp_path, now=NOW.replace(hour=hour, minute=minute))
    assert 'balayage' in report['refused'] and _unchanged(redis, pg, mirror)


def test_nothing_is_written_while_the_scan_lock_is_held(tmp_path):
    redis = FakeRedis()
    redis.set(pmm.SCAN_LOCK, '1')
    report, _, pg, mirror = _run(tmp_path, redis=redis)
    assert 'verrou' in report['refused'] and _unchanged(redis, pg, mirror) and redis.get(pmm.SCAN_LOCK) == '1'


def test_a_scan_writing_the_history_meanwhile_cancels_everything(tmp_path):
    def concurrent(r):
        r.data[pmm.HISTORY_KEY] = json.dumps(HISTORY + [{'date': '2026-12-13', 'method': 'postes_reels_controles'}])
    redis = FakeRedis(on_exec=concurrent)
    report, _, pg, mirror = _run(tmp_path, redis=redis)
    assert 'relancer' in report['refused']
    assert pg.archive_values()[_ts(BUSY)] == BUSY and len(pg.observations()) == len(OBS)     # transaction annulée
    assert _mirror_value(mirror) == HISTORY and redis.get(pmm.SCAN_LOCK) is None


def test_an_absent_history_or_unreachable_archive_writes_nothing(tmp_path):
    report, _, _, _ = _run(tmp_path, redis=FakeRedis(history=None))
    assert 'absent' in report['refused']

    def down():
        raise OSError('connexion refusée')
    redis = FakeRedis()
    report = pmm.run(commit=True, client=redis, mirror=_mirror(tmp_path / 'down'), connect=down, backup_root=tmp_path,
                     now=NOW)
    assert 'PostgreSQL inaccessible' in report['refused'] and redis.history() == HISTORY
