"""
Flask/modules/archive/sources.py
Registre déclaratif des séries volatiles à archiver. L'archiveur lit ces sources telles qu'elles sont ; aucun producteur n'est
modifié. Le registre est la liste de ce qui expire : ajouter une série, c'est ajouter une ligne ici.

Formes lues (relevées dans le code des producteurs) :
- liste de points `{..., 'date': 'AAAA-MM-JJ'}` (un point par jour, le point du jour est réécrit à chaque exécution : 90 points,
  durée de vie de 7 jours renouvelée à chaque écriture) ;
- liste de points `{..., 'timestamp' | 'ts': ISO}` (relevés infra-journaliers) ;
- `strategic:deps:history` est écrite avec `redis_set(key, json.dumps(liste))` : la valeur est un TEXTE JSON dans du JSON, décodé
  une seconde fois. Depuis le 16/10/2026 c'est un journal des révisions de la référence statique (un point par changement
  observé), plus une photographie quotidienne identique.

Volontairement exclues : `omega:non_resonances` (état recalculé à chaque balayage, répété tel quel, pas une série),
`omega:node_history` (carte nœud -> première apparition), `maslow:*:history` (durée de vie réelle de 1 heure : rien à lire ;
défaut signalé en 22.13.2), journaux du Trade-Bot (formes à relever avant de les inscrire).
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Tuple

from Flask.modules.archive.store import Row

ROOT = Path(__file__).resolve().parents[3]
TS_FIELDS = ('date', 'ts', 'timestamp', 'time', 'recorded_at')


@dataclass(frozen=True)
class RedisSeries:
    label: str
    key: str                     # clé exacte, ou motif avec * (parcours SCAN)
    ts_fields: Tuple[str, ...] = TS_FIELDS


REDIS_SERIES: Tuple[RedisSeries, ...] = (
    RedisSeries('carry_trade', 'economic:carry_trade:history'),
    RedisSeries('cascade_index', 'economic:cascade_index:history'),
    RedisSeries('correlations', 'economic:correlations:history'),
    RedisSeries('market_regime', 'economic:market_regime:history'),
    RedisSeries('logistics_stress', 'economic:logistics_stress:history'),
    RedisSeries('breadth', 'economic:breadth:history'),
    RedisSeries('refuge_flow', 'economic:refuge_flow:history'),
    RedisSeries('concentration', 'economic:concentration:history'),
    RedisSeries('bond_equity_divergence', 'economic:bond_equity_divergence:history'),
    RedisSeries('icr', 'economic:icr:*:history'),
    RedisSeries('port_occupancy', 'port:occupancy:history'),
    RedisSeries('energy_esi', 'energy:esi:history'),
    RedisSeries('strategic_deps', 'strategic:deps:history'),
    RedisSeries('oil_refining', 'oil:refining:history'),
    RedisSeries('lsi_transit', 'lsi:transit:history'),
    RedisSeries('investo_facteur_z', 'investo:facteur_z:history'),
    # Signal d'OMEGA par pays (étude multi-blocs, addendum 103, P12) : un point par jour, réécrit à chaque passage
    RedisSeries('omega_country_signal', 'omega:country_signal:history'),
    RedisSeries('tradebot_market_wave', 'tradebot:market_wave:history'),
)


# --- SQLite ----------------------------------------------------------------------------------------------------------------

def instance_dirs() -> List[Path]:
    import os
    env = os.environ.get('GEOPOL_INSTANCE_DIR')
    return ([Path(env)] if env else []) + [ROOT / 'instance', ROOT / 'Flask' / 'instance']


@dataclass(frozen=True)
class SqliteSeries:
    """Une table SQLite copiée vers l'archive. `rows(conn, since)` rend des Row ; `since` est l'instant de reprise (None :
    tout lire). La reprise recule d'une marge (`overlap`) pour ne pas perdre un point écrit tard ou réécrit dans la journée."""
    label: str
    filename: str
    rows: Callable[[sqlite3.Connection, Optional[datetime]], Iterable[Row]]
    overlap_hours: int = 6
    # Purge des lignes sources déjà archivées, appelée après un passage réussi : (fichier, archivé jusqu'à, maintenant,
    # marge en heures) -> lignes supprimées
    purge: Optional[Callable[[Path, datetime, datetime, int], int]] = None

    def path(self) -> Optional[Path]:
        for directory in instance_dirs():
            candidate = directory / self.filename
            if candidate.exists():
                return candidate
        return None

    @property
    def source(self) -> str:
        return f'sqlite:{self.label}'


def _utc(text: str) -> Optional[datetime]:
    from Flask.modules.archive.runner import parse_ts
    parsed = parse_ts(text)
    return parsed[0] if parsed else None


def omega_timeseries_rows(conn: sqlite3.Connection, since: Optional[datetime]) -> Iterable[Row]:
    """`omega_timeseries(metric_key, timestamp TEXT ISO, value REAL)` : purgée à 7 jours côté OMEGA."""
    sql, params = 'SELECT metric_key, timestamp, value FROM omega_timeseries', ()
    if since is not None:
        sql, params = sql + ' WHERE timestamp >= ?', (since.replace(tzinfo=None).isoformat(),)
    for metric, stamp, value in conn.execute(sql + ' ORDER BY timestamp', params):
        ts = _utc(stamp)
        if ts is not None and value is not None:
            yield Row('sqlite:omega_timeseries', f'omega_timeseries:{metric}', ts, 'instant', {'v': value})


def sdr_fft_daily_rows(conn: sqlite3.Connection, since: Optional[datetime]) -> Iterable[Row]:
    """`sdr_fft_daily` : une ligne par jour et fréquence, réécrite au fil de la journée ; aucune purge côté SDR."""
    cursor = conn.cursor()
    sql, params = 'SELECT * FROM sdr_fft_daily', ()
    if since is not None:
        sql, params = sql + ' WHERE scan_date >= ?', (since.date().isoformat(),)
    cursor.execute(sql + ' ORDER BY scan_date', params)
    names = [d[0] for d in cursor.description]
    for values in cursor.fetchall():
        record = dict(zip(names, values))
        ts = _utc(str(record.get('scan_date') or ''))
        if ts is None or record.get('frequency_khz') is None:
            continue
        record.pop('id', None)
        yield Row('sqlite:sdr_fft_daily', f"sdr_fft_daily:{record['frequency_khz']:g}", ts, 'day', record)


STATION_MAX = 120


# Ne sont pas des observations : jamais archivées en agrégat horaire (elles restent dans le fichier SQLite d'origine).
EXCLUDED_KHZ = (121500.0,)           # fréquence interdite à la surveillance par le SDR (détresse aérienne) : voir FORBIDDEN_FREQUENCIES_KHZ
EXCLUDED_SOURCES = ('simulation',)   # données simulées par une ancienne version (février-mars 2026)
LEGACY_STATION_SOURCES = ('real',)   # ancienne version : mesure réelle dont la station n'a pas été conservée -> station « inconnue »


def sdr_fft_hourly_rows(conn: sqlite3.Connection, since: Optional[datetime]) -> Iterable[Row]:
    """`sdr_fft_activity` : un relevé par station, fréquence et passage (toutes les 10 minutes), sans purge ni sauvegarde, donc
    des millions de lignes par an. L'archive en garde l'AGRÉGAT HORAIRE par station (colonne `source`) et fréquence : nombre de
    relevés, relevés réels (`data_state` = 'real'), signaux, niveaux moyen / minimal / maximal en dB, rapport signal / bruit et
    plancher de bruit moyens, relevés actifs. Le plancher de bruit et le rapport signal / bruit sont les grandeurs utiles à une
    référence par station et par heure (22.13.6). La moyenne est une moyenne de niveaux en dB.

    Écartés : les lignes simulées (`source` = « simulation ») et la fréquence interdite 121,5 MHz. Les lignes de l'ancienne version
    (`source` = « real », station perdue) sont rangées sous la station « inconnue », comme une base sans colonne `source`.

    Colonnes ajoutées après coup côté SDR (`source`, `data_state`, `snr_db`, `noise_floor_db`) : absentes d'une base ancienne,
    elles valent alors NULL. La reprise est alignée sur le début d'heure : une heure n'est jamais recalculée à partir d'un
    morceau seulement de ses relevés."""
    present = {row[1] for row in conn.execute('PRAGMA table_info(sdr_fft_activity)')}

    def col(name, default='NULL'):
        return name if name in present else default

    real = f"COALESCE({col('data_state', 'NULL')}, 'real') = 'real'"
    legacy = "'" + "', '".join(LEGACY_STATION_SOURCES) + "'"
    excluded_khz = ', '.join(repr(f) for f in EXCLUDED_KHZ)
    excluded_sources = "'" + "', '".join(EXCLUDED_SOURCES) + "'"
    sql = f"""
        SELECT strftime('%Y-%m-%dT%H:00:00', scan_time) AS hour,
               COALESCE(NULLIF({col('source')}, {legacy}), 'inconnue') AS station,
               frequency_khz,
               COUNT(*) AS n,
               SUM(CASE WHEN {real} THEN 1 ELSE 0 END) AS n_real,
               SUM(CASE WHEN {real} THEN COALESCE(signal_count, 0) ELSE 0 END) AS signals,
               MAX(CASE WHEN {real} THEN signal_count END) AS signals_max,
               ROUND(AVG(CASE WHEN {real} THEN avg_power_db END), 3) AS power_mean_db,
               ROUND(MIN(CASE WHEN {real} THEN avg_power_db END), 3) AS power_min_db,
               ROUND(MAX(CASE WHEN {real} THEN max_power_db END), 3) AS power_max_db,
               ROUND(AVG(CASE WHEN {real} THEN {col('snr_db')} END), 3) AS snr_mean_db,
               ROUND(AVG(CASE WHEN {real} THEN {col('noise_floor_db')} END), 3) AS noise_floor_mean_db,
               SUM(CASE WHEN {real} AND COALESCE(activity_level, 'none') NOT IN ('none', 'unknown') THEN 1 ELSE 0 END) AS n_active,
               SUM(CASE WHEN {real} AND COALESCE({col('is_anomaly', '0')}, 0) != 0 THEN 1 ELSE 0 END) AS n_anomaly
        FROM sdr_fft_activity
        WHERE scan_time IS NOT NULL AND frequency_khz IS NOT NULL AND frequency_khz NOT IN ({excluded_khz})
          AND COALESCE({col('source')}, '') NOT IN ({excluded_sources})"""  # nosec B608 : noms et constantes tirés de listes fermées
    params: tuple = ()
    if since is not None:
        sql += ' AND scan_time >= ?'
        params = (since.replace(minute=0, second=0, microsecond=0, tzinfo=None).strftime('%Y-%m-%d %H:%M:%S'),)
    sql += ' GROUP BY hour, station, frequency_khz ORDER BY hour'
    names = ('n', 'n_real', 'signals', 'signals_max', 'power_mean_db', 'power_min_db', 'power_max_db', 'snr_mean_db',
             'noise_floor_mean_db', 'n_active', 'n_anomaly')
    for hour, station, freq, *values in conn.execute(sql, params):
        ts = _utc(hour)
        if ts is None:
            continue
        station = ' '.join(str(station).split())[:STATION_MAX] or 'inconnue'
        yield Row('sqlite:sdr_fft_hourly', f'sdr_fft_hourly:{station}:{freq:g}', ts, 'hour', dict(zip(names, values)))


SDR_RAW_KEEP_DAYS = 30          # lignes brutes gardées dans sdr.db : 4 fois la plus longue fenêtre lue (référence radio, 7 jours)
SDR_PURGE_BATCH = 20000         # par lot, pour ne pas tenir le verrou d'écriture pendant le scan du SDR (toutes les 10 minutes)
SDR_PURGE_MAX_PER_PASS = 400000


def purge_sdr_fft_activity(path: Path, archived_until: datetime, now: datetime, overlap_hours: int) -> int:
    """Supprime de `sdr_fft_activity` les relevés bruts déjà archivés en agrégat horaire et âgés de plus de
    `SDR_RAW_KEEP_DAYS` jours. La table n'avait ni purge ni index : des millions de lignes, relues en entier à chaque
    référence. Borne : la plus ancienne de (dernière heure archivée − marge de reprise) et (maintenant − 30 jours) ; une
    archive en retard ne laisse donc rien supprimer qu'elle n'ait copié. Par lots ; au plus `SDR_PURGE_MAX_PER_PASS` lignes
    par passage. Rend le nombre de lignes supprimées."""
    def naive_utc(d: datetime) -> datetime:
        return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d

    cutoff = min(naive_utc(archived_until) - timedelta(hours=overlap_hours),
                 naive_utc(now) - timedelta(days=SDR_RAW_KEEP_DAYS))
    bound = cutoff.strftime('%Y-%m-%d %H:%M:%S')
    conn = sqlite3.connect(str(path), timeout=30)
    conn.execute('PRAGMA busy_timeout=15000')
    deleted = 0
    try:
        while deleted < SDR_PURGE_MAX_PER_PASS:
            cur = conn.execute('DELETE FROM sdr_fft_activity WHERE id IN (SELECT id FROM sdr_fft_activity '
                               'WHERE scan_time < ? LIMIT ?)', (bound, SDR_PURGE_BATCH))
            conn.commit()
            if cur.rowcount <= 0:
                break
            deleted += cur.rowcount
    finally:
        conn.close()
    return deleted


SQLITE_SERIES: Tuple[SqliteSeries, ...] = (
    SqliteSeries('omega_timeseries', 'omega.db', omega_timeseries_rows),
    SqliteSeries('sdr_fft_daily', 'sdr.db', sdr_fft_daily_rows, overlap_hours=48),
    SqliteSeries('sdr_fft_hourly', 'sdr.db', sdr_fft_hourly_rows, overlap_hours=6, purge=purge_sdr_fft_activity),
)
