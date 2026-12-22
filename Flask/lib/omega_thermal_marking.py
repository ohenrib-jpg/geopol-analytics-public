"""
Flask/lib/omega_thermal_marking.py
Décision Q1a de l'auteur (08/12/2026) : les zéros de `thermal_total` écrits par l'ancien collecteur d'OMEGA depuis l'arrêt
de Suomi NPP (02/11/2026, 13:00 UTC selon FIRMS) sont marqués absents dans la série d'OMEGA.

Où est la série :
- `omega_timeseries` (SQLite `omega.db`, 7 jours glissants, purgée par OMEGA) : `value` y est NOT NULL, un point absent
  n'a pas de ligne. Les zéros depuis l'arrêt sont supprimés, après une copie de toute la base.
- `series_archive` (PostgreSQL ; source `sqlite:omega_timeseries`, clé `omega_timeseries:thermal_total`) : la copie à long
  terme garde chaque ligne, dont la valeur devient {'v': None, 'absent': raison, 'written_value': 0.0, 'marked_absent_at':
  instant, 'decision': 'auteur, 08/12/2026 (Q1a)'} : ce qui avait été écrit reste lisible, et n'est plus une mesure. Les
  lignes changées sont copiées avant (fichier JSON). Aucun code ne lit cette série dans l'archive (relevé du 08/12/2026).

Hors décision, jamais touchés : `omega_runs` et les archives JSON froides d'OMEGA (instantanés vus par le moteur), et
`tradebot_v2_observations` : l'archive des observations garde ce que les moteurs ont vu ; la bascule y est notée par
l'auteur (tableau des bascules), pas réécrite.

Ordre et garde-fous :
- l'archiveur relit `omega_timeseries` depuis son dernier point archivé moins 6 h et remet à jour une ligne dont la valeur
  diffère : un zéro resté dans la série vivante effacerait la marque. La série vivante est donc vidée de ses zéros dans la
  même opération. La mise à jour de l'archive est préparée dans une transaction ouverte avant la suppression (une erreur
  SQL n'efface alors rien) et validée après ;
- le nouveau collecteur (PR S1) doit être déployé : un zéro écrit dans les 30 dernières minutes (deux balayages) vient de
  l'ancien, et le script refuse d'écrire ;
- relecture après écriture : une ligne de l'archive remise à zéro par un archivage concurrent (01:25, 07:25, 13:25, 19:25)
  est comptée ; relancer le script la marque (il est idempotent : une ligne déjà marquée n'est pas réécrite).

Zéros antérieurs à l'arrêt : hors décision, comptés, laissés. L'ancien collecteur comptait les détections du jour UTC en
cours : juste après minuit le compte valait zéro le temps que FIRMS traite les premières acquisitions (3 h environ), et une
lecture en échec rendait zéro aussi. Ni l'un ni l'autre n'est une mesure ; le rapport les compte, dont ceux des trois
premières heures du jour UTC, pour une décision à venir.

Commandes (sur le serveur, après le déploiement de S1 et le redémarrage des workers) :
    cd /var/www/geopol && set -a && . ./.env && set +a && .venv/bin/python3 -m Flask.lib.omega_thermal_marking
        simulation : compte, n'écrit rien
    ... .venv/bin/python3 -m Flask.lib.omega_thermal_marking --commit
        copie (le rapport donne le dossier), puis écriture
    ... .venv/bin/python3 -m Flask.lib.omega_thermal_marking --restore <dossier de la copie> [--commit]
        remet la série vivante et l'archive telles que la copie les a gardées
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, List, Optional

from Flask.modules.archive.runner import open_readonly, parse_ts
from Flask.modules.archive.sources import SQLITE_SERIES
from Flask.modules.archive.store import dump

METRIC = 'thermal_total'
ARCHIVE_SOURCE = 'sqlite:omega_timeseries'
ARCHIVE_KEY = f'omega_timeseries:{METRIC}'
STOP_AT = datetime(2026, 11, 2, 13, 0, tzinfo=timezone.utc)      # arrêt de Suomi NPP (VIIRS_SNPP_NRT), selon FIRMS
DECISION = 'auteur, 08/12/2026 (Q1a)'
REASON = ("FIRMS Suomi NPP arrêté le 02/11/2026 (13:00 UTC selon FIRMS) : zéro écrit par l'ancien collecteur d'OMEGA "
          "sur une source muette, pas une mesure")
RECENT = timedelta(minutes=30)        # deux balayages d'OMEGA : un zéro plus récent vient de l'ancien collecteur
LATENCY_HOURS = 3                     # latence de traitement de FIRMS (3 h environ)
LIVE_FILE = 'omega_timeseries_thermal_total.json'
ARCHIVE_FILE = 'series_archive_thermal_total.json'
DB_COPY = 'omega.db'
UNTOUCHED = ('omega_runs', "archives JSON froides d'OMEGA", 'tradebot_v2_observations')

SELECT_LIVE = 'SELECT timestamp, value FROM omega_timeseries WHERE metric_key = ? ORDER BY timestamp'
DELETE_LIVE = 'DELETE FROM omega_timeseries WHERE metric_key = ? AND timestamp = ? AND value = 0'
INSERT_LIVE = 'INSERT OR IGNORE INTO omega_timeseries (metric_key, timestamp, value) VALUES (?,?,?)'


def is_zero(value) -> bool:
    """Un zéro écrit : un nombre égal à 0 (0 ou 0.0 ; un booléen ou une valeur absente n'en est pas un)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0


def is_marked(value) -> bool:
    return isinstance(value, dict) and value.get('decision') == DECISION and value.get('v') is None


def marked_value(value: dict, now: datetime) -> dict:
    return {'v': None, 'absent': REASON, 'written_value': value.get('v'), 'marked_absent_at': now.isoformat(),
            'decision': DECISION}


def _iso(ts) -> Optional[str]:
    return ts.isoformat() if isinstance(ts, datetime) else ts


def classify(points: Iterable[dict]) -> dict:
    """Comptes d'une série ; chaque point : {'ts': instant UTC ou None, 'v': valeur écrite, 'marked': bool}."""
    out = {'points': 0, 'undated': 0,
           'before_stop': {'zeros': 0, 'zeros_first_3h_utc': 0, 'nonzero': 0, 'other': 0},
           'since_stop': {'zeros': 0, 'marked': 0, 'nonzero': 0, 'other': 0, 'first_zero': None, 'last_zero': None}}
    first = last = None
    for p in points:
        out['points'] += 1
        ts, v = p['ts'], p['v']
        if ts is None:
            out['undated'] += 1
            continue
        side = out['before_stop'] if ts < STOP_AT else out['since_stop']
        if ts >= STOP_AT and p.get('marked'):
            side['marked'] += 1
        elif is_zero(v):
            side['zeros'] += 1
            if ts < STOP_AT:
                side['zeros_first_3h_utc'] += ts.hour < LATENCY_HOURS
            else:
                first, last = min(first or ts, ts), max(last or ts, ts)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            side['nonzero'] += 1
        else:
            side['other'] += 1
    out['since_stop']['first_zero'], out['since_stop']['last_zero'] = _iso(first), _iso(last)
    return out


# --- Série vivante (SQLite) ------------------------------------------------------------------------------------------------

def omega_db_path() -> Optional[Path]:
    """La base que lit l'archiveur (même recherche : GEOPOL_INSTANCE_DIR, instance/, Flask/instance/)."""
    for spec in SQLITE_SERIES:
        if spec.label == 'omega_timeseries':
            return spec.path()
    return None


def live_points(conn: sqlite3.Connection) -> List[dict]:
    """[{'stamp': horodatage tel qu'écrit, 'ts': instant UTC (lu comme l'archiveur le lit), 'v': valeur}]"""
    out = []
    for stamp, value in conn.execute(SELECT_LIVE, (METRIC,)):
        parsed = parse_ts(stamp)
        out.append({'stamp': stamp, 'ts': parsed[0] if parsed else None, 'v': value, 'marked': False})
    return out


# --- Archive (PostgreSQL) --------------------------------------------------------------------------------------------------

class PgArchive:
    """Lignes de thermal_total dans series_archive, dans une seule transaction (validée ou annulée par l'appelant)."""

    SELECT = ("SELECT ts, granularity, value, first_archived_at, archived_at FROM series_archive "
              "WHERE source = %s AND key = %s ORDER BY ts")
    # Garde : la ligne porte encore un zéro écrit (un archivage concurrent a pu la changer depuis la lecture).
    MARK = ("UPDATE series_archive SET value = %s::jsonb, archived_at = NOW() "
            "WHERE source = %s AND key = %s AND ts = %s "
            "AND CASE WHEN jsonb_typeof(value->'v') = 'number' THEN (value->>'v')::numeric = 0 ELSE false END")
    # Garde : la ligne porte encore la marque de Q1a.
    RESTORE = ("UPDATE series_archive SET value = %s::jsonb, archived_at = NOW() "
               "WHERE source = %s AND key = %s AND ts = %s AND value->>'decision' = %s")

    def __init__(self, conn):
        self.conn = conn

    def rows(self) -> List[dict]:
        cur = self.conn.cursor()
        cur.execute(self.SELECT, (ARCHIVE_SOURCE, ARCHIVE_KEY))
        out = []
        for ts, granularity, value, first_archived, archived in cur.fetchall():
            value = json.loads(value) if isinstance(value, str) else value
            v = value.get('v') if isinstance(value, dict) else None
            out.append({'ts': ts.astimezone(timezone.utc), 'granularity': granularity, 'value': value, 'v': v,
                        'marked': is_marked(value), 'first_archived_at': _iso(first_archived), 'archived_at': _iso(archived)})
        return out

    def mark(self, targets: List[dict], now: datetime) -> int:
        cur, done = self.conn.cursor(), 0
        for row in targets:
            cur.execute(self.MARK, (dump(marked_value(row['value'], now)), ARCHIVE_SOURCE, ARCHIVE_KEY, row['ts']))
            done += cur.rowcount
        return done

    def restore(self, saved: List[dict]) -> int:
        cur, done = self.conn.cursor(), 0
        for row in saved:
            cur.execute(self.RESTORE, (dump(row['value']), ARCHIVE_SOURCE, ARCHIVE_KEY, row['ts'], DECISION))
            done += cur.rowcount
        return done


def pg_connect():
    from Flask.modules.archive.store import PgArchiveStore
    return PgArchiveStore._default_connect()        # DATABASE_URL, comme l'archiveur


# --- Opérations ------------------------------------------------------------------------------------------------------------

def _copy_database(path: Path, target: Path) -> None:
    """Copie cohérente de toute la base (API de sauvegarde de SQLite, lisible pendant que les workers écrivent)."""
    src, dst = sqlite3.connect(str(path), timeout=30), sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding='utf-8')


def run(commit: bool = False, db_path: Optional[Path] = None, connect: Callable = pg_connect,
        backup_root: Optional[Path] = None, now: Optional[datetime] = None) -> dict:
    """Compte (simulation), ou copie puis marque (commit). Rend le rapport ; 'refused' dit pourquoi rien n'est écrit."""
    now = now or datetime.now(timezone.utc)
    report = {'decision': DECISION, 'stop_at': STOP_AT.isoformat(), 'mode': 'écriture' if commit else 'simulation',
              'untouched': list(UNTOUCHED), 'live': None, 'archive': None, 'latest_zero_written': None,
              'collector_still_writing_zeros': None, 'to_delete_live': 0, 'to_mark_archive': 0, 'backup': None,
              'written': None, 'after': None, 'refused': None}
    db_path = Path(db_path) if db_path else omega_db_path()
    if db_path is None or not Path(db_path).exists():
        report['refused'] = 'omega.db introuvable (GEOPOL_INSTANCE_DIR, instance/, Flask/instance/) : rien n\'est écrit'
        return report
    conn = open_readonly(db_path)
    try:
        live = live_points(conn)
    finally:
        conn.close()
    report['live'] = {'file': str(db_path), **classify(live)}
    zeros = [p['ts'] for p in live if p['ts'] is not None and is_zero(p['v'])]
    latest = max(zeros) if zeros else None
    report['latest_zero_written'] = _iso(latest)
    report['collector_still_writing_zeros'] = bool(latest and latest >= now - RECENT)
    live_targets = [p for p in live if p['ts'] is not None and p['ts'] >= STOP_AT and is_zero(p['v'])]
    report['to_delete_live'] = len(live_targets)

    try:
        pg = connect()
    except Exception as exc:
        report['refused'] = f'archive inaccessible ({type(exc).__name__}: {str(exc)[:160]}) : rien n\'est écrit'
        return report
    try:
        archive = PgArchive(pg)
        rows = archive.rows()
        report['archive'] = {'source': ARCHIVE_SOURCE, 'key': ARCHIVE_KEY, **classify(rows)}
        targets = [r for r in rows if r['ts'] >= STOP_AT and not r['marked'] and is_zero(r['v'])]
        report['to_mark_archive'] = len(targets)
        if not commit:
            return report
        if report['collector_still_writing_zeros']:
            report['refused'] = (f'un zéro a été écrit à {report["latest_zero_written"]} : l\'ancien collecteur tourne '
                                 'encore ; déployer S1 et redémarrer les workers avant d\'écrire')
            return report
        if not live_targets and not targets:
            report['written'] = {'live_deleted': 0, 'archive_marked': 0}
            return report

        folder = Path(backup_root or Path(db_path).parent) / f'omega_q1a_{now:%Y%m%dT%H%M%SZ}'
        folder.mkdir(parents=True, exist_ok=False)
        _copy_database(Path(db_path), folder / DB_COPY)
        _write_json(folder / LIVE_FILE, [{'stamp': p['stamp'], 'value': p['v']} for p in live_targets])
        _write_json(folder / ARCHIVE_FILE, [{k: (_iso(r[k]) if k == 'ts' else r[k]) for k in
                                             ('ts', 'granularity', 'value', 'first_archived_at', 'archived_at')}
                                            for r in targets])
        report['backup'] = str(folder)

        marked = archive.mark(targets, now)             # transaction ouverte, pas encore validée
        try:
            live_conn = sqlite3.connect(str(db_path), timeout=30)
            try:
                with live_conn:
                    deleted = sum(live_conn.execute(DELETE_LIVE, (METRIC, p['stamp'])).rowcount for p in live_targets)
            finally:
                live_conn.close()
        except Exception:
            pg.rollback()
            raise
        pg.commit()
        report['written'] = {'live_deleted': deleted, 'archive_marked': marked}

        conn = open_readonly(db_path)
        try:
            live_after = classify(live_points(conn))
        finally:
            conn.close()
        archive_after = classify(PgArchive(pg).rows())
        report['after'] = {'live_zeros_since_stop': live_after['since_stop']['zeros'],
                           'archive_zeros_since_stop': archive_after['since_stop']['zeros'],
                           'archive_marked_since_stop': archive_after['since_stop']['marked']}
        return report
    finally:
        pg.close()


def restore(folder: Path, commit: bool = False, db_path: Optional[Path] = None, connect: Callable = pg_connect) -> dict:
    """Remet ce que la copie a gardé : lignes vivantes supprimées (si elles manquent encore) et valeurs d'archive d'origine
    (seulement sur une ligne qui porte encore la marque de Q1a)."""
    folder = Path(folder)
    saved_live = json.loads((folder / LIVE_FILE).read_text(encoding='utf-8'))
    saved_archive = json.loads((folder / ARCHIVE_FILE).read_text(encoding='utf-8'))
    for row in saved_archive:
        row['ts'] = datetime.fromisoformat(row['ts'])
    report = {'mode': 'écriture' if commit else 'simulation', 'backup': str(folder), 'live_saved': len(saved_live),
              'archive_saved': len(saved_archive), 'written': None, 'refused': None}
    db_path = Path(db_path) if db_path else omega_db_path()
    if db_path is None or not Path(db_path).exists():
        report['refused'] = 'omega.db introuvable : rien n\'est écrit'
        return report
    if not commit:
        return report
    pg = connect()
    try:
        restored = PgArchive(pg).restore(saved_archive)
        try:
            live_conn = sqlite3.connect(str(db_path), timeout=30)
            try:
                with live_conn:
                    inserted = sum(live_conn.execute(INSERT_LIVE, (METRIC, r['stamp'], r['value'])).rowcount
                                   for r in saved_live)
            finally:
                live_conn.close()
        except Exception:
            pg.rollback()
            raise
        pg.commit()
        report['written'] = {'live_inserted': inserted, 'archive_restored': restored}
        return report
    finally:
        pg.close()


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description='Décision Q1a : zéros de thermal_total depuis le 02/11/2026 marqués absents')
    parser.add_argument('--commit', action='store_true', help='écrire (sans : simulation)')
    parser.add_argument('--restore', metavar='DOSSIER', help='remettre ce que la copie DOSSIER a gardé')
    parser.add_argument('--omega-db', metavar='CHEMIN', help='omega.db (sinon : celle que lit l\'archiveur)')
    parser.add_argument('--backup-root', metavar='DOSSIER', help='où créer la copie (sinon : le dossier d\'omega.db)')
    args = parser.parse_args(argv)
    if args.restore:
        report = restore(Path(args.restore), commit=args.commit, db_path=args.omega_db)
    else:
        report = run(commit=args.commit, db_path=args.omega_db, backup_root=args.backup_root)
    print(json.dumps(report, ensure_ascii=False, indent=1, default=str))
    return 1 if report.get('refused') else 0


if __name__ == '__main__':
    raise SystemExit(main())
