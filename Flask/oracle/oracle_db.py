# Flask/oracle/oracle_db.py
"""
Base de données Oracle — SQLite en WAL mode.
Tables : signals_history, forecast_history, forecast_outcome, events, event_signals

signals_history accepte l'absence (audit, addendum 58) : un composite non mesuré est NULL, jamais 0,5. Chaque ligne
porte sa méthode (`components.METHOD`) ; les lignes antérieures à la bascule sont copiées telles quelles, marquées
'legacy', et ne servent ni à la validation, ni aux poids, ni à la calibration des lignes actuelles.
"""

import os
import sqlite3
import json
import logging
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

_INSTANCE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    'instance'
)
DB_PATH = os.path.join(_INSTANCE, 'oracle_signals.db')

# ──────────────────────────────────────────────────────────────────────────────
# DDL
# ──────────────────────────────────────────────────────────────────────────────

from Flask.oracle.components import DOMAINS, LEGACY_METHOD, METHOD

# Poids a priori des domaines (somme 1), avant toute précision mesurée sous la méthode en cours
DEFAULT_WEIGHTS = {'economic': 0.21, 'supply': 0.21, 'political': 0.21, 'emotional': 0.21, 'game_theory': 0.16}

_SIGNALS_DDL = """
    CREATE TABLE IF NOT EXISTS signals_history (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp        TEXT    NOT NULL,
        method           TEXT,
        -- Composites par domaine (0-1, 0,5 = niveau habituel des sources) ; NULL = non mesuré
        eco_composite    REAL,
        sup_composite    REAL,
        pol_composite    REAL,
        emo_composite    REAL,
        gt_composite     REAL,
        gt_nash_deviation REAL,
        gt_escalation    REAL,
        coverage         TEXT,      -- JSON {domaine: part des poids mesurée}
        components       TEXT,      -- JSON {domaine: {composante: {raw, z, value, status, source, age_s}}}
        -- Méthode 'legacy' (lignes antérieures à la bascule, conservées telles quelles)
        eco_volatility   REAL,
        eco_commodity    REAL,
        eco_trade        REAL,
        pol_gdelt        REAL,
        pol_acled        REAL,
        pol_sanctions    REAL,
        emo_sentiment    REAL,
        emo_propagation  REAL,
        emo_negative     REAL,
        -- Méta
        data_quality     REAL,
        sources_used     TEXT,
        raw_data         TEXT
    )
"""
_SIGNALS_COLUMNS = ('id', 'timestamp', 'method', 'eco_composite', 'sup_composite', 'pol_composite', 'emo_composite',
                    'gt_composite', 'gt_nash_deviation', 'gt_escalation', 'coverage', 'components',
                    'eco_volatility', 'eco_commodity', 'eco_trade', 'pol_gdelt', 'pol_acled', 'pol_sanctions',
                    'emo_sentiment', 'emo_propagation', 'emo_negative', 'data_quality', 'sources_used', 'raw_data')

_DDL = [
    _SIGNALS_DDL,
    """
    CREATE TABLE IF NOT EXISTS forecast_history (
        id                      INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp_t             TEXT    NOT NULL,
        signal_snapshot_id      INTEGER,
        tension_score           REAL    NOT NULL,
        confidence              REAL    NOT NULL,
        horizon_weeks           INTEGER NOT NULL DEFAULT 4,
        scenario_optimiste      TEXT,
        scenario_neutre         TEXT,
        scenario_pessimiste     TEXT,
        ds_bel_tension          REAL,
        ds_pl_tension           REAL,
        ds_bel_stable           REAL,
        ds_pl_stable            REAL,
        corroborations          TEXT,
        contradictions          TEXT,
        llm_model               TEXT,
        rag_used                INTEGER DEFAULT 0,
        FOREIGN KEY (signal_snapshot_id) REFERENCES signals_history(id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS forecast_outcome (
        id                      INTEGER PRIMARY KEY AUTOINCREMENT,
        forecast_id             INTEGER NOT NULL,
        timestamp_validation    TEXT    NOT NULL,
        reality_tension         REAL,
        delta                   REAL,
        precision_score         REAL,
        scenario_realized       TEXT,
        lora_exported           INTEGER DEFAULT 0,
        notes                   TEXT,
        FOREIGN KEY (forecast_id) REFERENCES forecast_history(id)
    )
    """,
    # Index pour requêtes temporelles
    "CREATE INDEX IF NOT EXISTS idx_signals_ts ON signals_history(timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_forecast_ts ON forecast_history(timestamp_t)",

    # ── EVENT LAYER (Phase 2) ─────────────────────────────────────────────────
    # Événements géopolitiques détectés par pattern matching + validation LLM.
    # status : active / resolved / merged
    # Déduplication : même (type, location) dans fenêtre 6h → UPDATE confidence
    """
    CREATE TABLE IF NOT EXISTS events (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        type             TEXT    NOT NULL,
        label            TEXT,
        location         TEXT,
        confidence       REAL    NOT NULL DEFAULT 0.5,
        status           TEXT    NOT NULL DEFAULT 'active',
        importance_level TEXT    NOT NULL DEFAULT 'ponctuel',  -- ponctuel / structurel / systemique
        half_life_days   REAL    NOT NULL DEFAULT 2.0,         -- demi-vie en jours
        domain           TEXT    NOT NULL DEFAULT 'geopolitique', -- geopolitique / economique / securite / social
        signals          TEXT,           -- JSON : liste des signaux déclencheurs
        article_count    INTEGER NOT NULL DEFAULT 0,
        created_at       TEXT    NOT NULL,
        updated_at       TEXT    NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS event_signals (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id     INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
        source_type  TEXT    NOT NULL,  -- omega / rss / market
        reference_id TEXT,              -- ID article, metric name, etc.
        value        REAL,
        created_at   TEXT    NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_events_status     ON events(status)",
    "CREATE INDEX IF NOT EXISTS idx_events_type_loc   ON events(type, location)",
    "CREATE INDEX IF NOT EXISTS idx_events_created    ON events(created_at)",
    "CREATE INDEX IF NOT EXISTS idx_events_domain     ON events(domain)",
    "CREATE INDEX IF NOT EXISTS idx_evtsig_event_id   ON event_signals(event_id)",
]

# Migrations ajout colonnes Intelligence Engine (idempotent)
_MIGRATIONS = [
    ("importance_level", "ALTER TABLE events ADD COLUMN importance_level TEXT NOT NULL DEFAULT 'ponctuel'"),
    ("half_life_days",   "ALTER TABLE events ADD COLUMN half_life_days REAL NOT NULL DEFAULT 2.0"),
    ("domain",           "ALTER TABLE events ADD COLUMN domain TEXT NOT NULL DEFAULT 'geopolitique'"),
    ("article_count",    "ALTER TABLE events ADD COLUMN article_count INTEGER NOT NULL DEFAULT 0"),
]



# ──────────────────────────────────────────────────────────────────────────────
# Connexion
# ──────────────────────────────────────────────────────────────────────────────

def get_connection() -> sqlite3.Connection:
    os.makedirs(_INSTANCE, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def init_db() -> None:
    """Crée les tables si elles n'existent pas (idempotent)."""
    conn = get_connection()
    try:
        # Phase 1 : CREATE TABLE (sans index sur colonnes migrées)
        for stmt in _DDL:
            try:
                conn.execute(stmt)
            except sqlite3.OperationalError as e:
                # Index sur colonne pas encore migrée → on réessaiera après
                if "no such column" in str(e):
                    logger.debug("[ORACLE:DB] DDL différé (migration pending): %s", e)
                    continue
                raise
        conn.commit()
        # Phase 2 : Migrations colonnes Intelligence Engine
        existing = {row[1] for row in conn.execute("PRAGMA table_info(events)").fetchall()}
        for col_name, alter_stmt in _MIGRATIONS:
            if col_name not in existing:
                try:
                    conn.execute(alter_stmt)
                    conn.commit()
                    logger.info("[ORACLE:DB] Migration: ajout colonne events.%s", col_name)
                except sqlite3.OperationalError:
                    pass  # Colonne déjà présente
        # Phase 2b : signals_history à l'ancien schéma (colonnes NOT NULL DEFAULT 0.5) → reconstruite
        _rebuild_signals_history(conn)
        # Phase 3 : Réessayer les index après migrations
        for stmt in _DDL:
            if "CREATE INDEX" in stmt:
                try:
                    conn.execute(stmt)
                except sqlite3.OperationalError:
                    pass  # Index déjà créé
        conn.commit()
        logger.info("[ORACLE:DB] Initialisée : %s", DB_PATH)
    finally:
        conn.close()


def _rebuild_signals_history(conn: sqlite3.Connection) -> bool:
    """Reconstruit signals_history si elle n'accepte pas l'absence. Les lignes sont copiées telles quelles (mêmes
    identifiants : les prévisions gardent leur lien), marquées 'legacy'. Rend True si la table a été reconstruite."""
    def needs_rebuild():
        cols = {row[1]: row for row in conn.execute("PRAGMA table_info(signals_history)").fetchall()}
        return cols, not ('method' in cols and not cols.get('eco_composite', (0, 0, 0, 0))[3])

    if not needs_rebuild()[1]:
        return False
    # Verrou d'écriture avant de relire le schéma : init_db tourne dans plusieurs tâches (pipeline, détecteur)
    conn.execute("BEGIN IMMEDIATE")
    cols, needed = needs_rebuild()
    if not needed:
        conn.rollback()
        return False
    common = [c for c in _SIGNALS_COLUMNS if c in cols and c != 'method']
    conn.execute("DROP TABLE IF EXISTS signals_history_rebuild")
    conn.execute(_SIGNALS_DDL.replace('IF NOT EXISTS signals_history', 'signals_history_rebuild'))
    names = ', '.join(common)
    conn.execute(f"INSERT INTO signals_history_rebuild ({names}, method) "  # nosec B608 : colonnes du schéma
                 f"SELECT {names}, ? FROM signals_history", (LEGACY_METHOD,))
    n = conn.execute("SELECT COUNT(*) FROM signals_history_rebuild").fetchone()[0]
    conn.execute("DROP TABLE signals_history")
    conn.execute("ALTER TABLE signals_history_rebuild RENAME TO signals_history")
    conn.commit()
    logger.warning("[ORACLE:DB] signals_history reconstruite (absence acceptée) : %d ligne(s) conservée(s) en '%s'",
                   n, LEGACY_METHOD)
    return True


# ──────────────────────────────────────────────────────────────────────────────
# signals_history
# ──────────────────────────────────────────────────────────────────────────────

def _r4(v):
    return round(v, 4) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def insert_signals(s: dict) -> int:
    """Insère un snapshot (méthode en cours), retourne l'ID. Un domaine non mesuré est enregistré NULL."""
    gt = s.get('game_theory') or {}
    comp = {d: (s.get(d) or {}).get('components') for d in DOMAINS if (s.get(d) or {}).get('components')}
    conn = get_connection()
    try:
        cur = conn.execute("""
            INSERT INTO signals_history
            (timestamp, method, eco_composite, sup_composite, pol_composite, emo_composite,
             gt_composite, gt_nash_deviation, gt_escalation, coverage, components,
             data_quality, sources_used, raw_data)
            VALUES (?,?, ?,?,?,?, ?,?,?, ?,?, ?,?,?)
        """, (
            s.get('timestamp', datetime.now().isoformat()), METHOD,
            *(_r4((s.get(d) or {}).get('composite')) for d in ('economic', 'supply', 'political', 'emotional')),
            _r4(gt.get('composite')), _r4(gt.get('nash_deviation_max')), _r4(gt.get('escalation_pressure')),
            json.dumps(s.get('coverage', {})),
            json.dumps(comp, default=str),
            _r4(s.get('data_quality')),
            json.dumps(s.get('sources_used', [])),
            json.dumps(s.get('raw', {}), default=str),
        ))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_recent_signals(limit: int = 48) -> list:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM signals_history ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_signals_mean(hours: int = 24) -> dict:
    """Moyenne des composites mesurés (méthode en cours) sur les N dernières heures ; None si aucun."""
    conn = get_connection()
    try:
        row = conn.execute("""
            SELECT
                AVG(eco_composite) AS eco,
                AVG(sup_composite) AS sup,
                AVG(pol_composite) AS pol,
                AVG(emo_composite) AS emo,
                AVG(gt_composite)  AS gt,
                COUNT(*) AS n
            FROM signals_history
            WHERE julianday(timestamp) >= julianday('now', 'localtime', ? || ' hours') AND method = ?
        """, (f'-{hours}', METHOD)).fetchone()
        d = dict(row) if row else {}
        return {k: d.get(k) for k in ('eco', 'sup', 'pol', 'emo', 'gt')} | {'n': d.get('n') or 0}
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# forecast_history
# ──────────────────────────────────────────────────────────────────────────────

def insert_forecast(f: dict) -> int:
    conn = get_connection()
    try:
        cur = conn.execute("""
            INSERT INTO forecast_history
            (timestamp_t, signal_snapshot_id, tension_score, confidence, horizon_weeks,
             scenario_optimiste, scenario_neutre, scenario_pessimiste,
             ds_bel_tension, ds_pl_tension, ds_bel_stable, ds_pl_stable,
             corroborations, contradictions, llm_model, rag_used)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            f.get('timestamp_t', datetime.now().isoformat()),
            f.get('signal_snapshot_id'),
            f.get('tension_score', 0.5),
            f.get('confidence', 0.5),
            f.get('horizon_weeks', 4),
            json.dumps(f.get('scenario_optimiste', {}), default=str),
            json.dumps(f.get('scenario_neutre', {}), default=str),
            json.dumps(f.get('scenario_pessimiste', {}), default=str),
            f.get('ds_bel_tension'), f.get('ds_pl_tension'),
            f.get('ds_bel_stable'),  f.get('ds_pl_stable'),
            json.dumps(f.get('corroborations', [])),
            json.dumps(f.get('contradictions', [])),
            f.get('llm_model', ''),
            int(bool(f.get('rag_used', False))),
        ))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_recent_forecasts(limit: int = 10) -> list:
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT fh.*,
                      sh.eco_composite, sh.sup_composite, sh.pol_composite, sh.emo_composite,
                      sh.gt_composite, sh.method AS signal_method, sh.timestamp AS signal_ts
               FROM forecast_history fh
               LEFT JOIN signals_history sh ON sh.id = fh.signal_snapshot_id
               ORDER BY fh.id DESC LIMIT ?""", (limit,)
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            for k in ('scenario_optimiste', 'scenario_neutre', 'scenario_pessimiste',
                      'corroborations', 'contradictions'):
                try:
                    d[k] = json.loads(d[k]) if d[k] else ({} if 'scenario' in k else [])
                except Exception:
                    pass
            # Reconstituer domain_scores depuis signals_history
            d['domain_scores'] = {
                'economic':    d.pop('eco_composite', None),
                'supply':      d.pop('sup_composite', None),
                'political':   d.pop('pol_composite', None),
                'emotional':   d.pop('emo_composite', None),
                'game_theory': d.pop('gt_composite', None),
            }
            result.append(d)
        return result
    finally:
        conn.close()


def outcome_notes(rows) -> list:
    """Notes de validation exploitables : méthode en cours, validation concluante."""
    out = []
    for row in rows:
        try:
            data = json.loads(row['notes']) if isinstance(row['notes'], str) else row['notes']
        except Exception:
            continue
        if isinstance(data, dict) and data.get('method') == METHOD and not data.get('inconclusive'):
            out.append(data)
    return out


def weights_from_precision(notes: list, min_samples: int = 5) -> Optional[dict]:
    """Poids = précision moyenne normalisée, plancher 0,10. None tant que chaque domaine n'a pas `min_samples`
    précisions mesurées sous la méthode en cours (un domaine sans précision n'en reçoit pas une inventée)."""
    per = {d: [] for d in DOMAINS}
    for data in notes:
        for d, p in (data.get('domain_precision') or {}).items():
            if d in per and isinstance(p, (int, float)):
                per[d].append(float(p))
    if any(len(v) < min_samples for v in per.values()):
        return None
    avg = {d: round(sum(v) / len(v), 4) for d, v in per.items()}
    raw = {d: max(0.10, a) for d, a in avg.items()}
    total = sum(raw.values())
    return {**{d: round(v / total, 4) for d, v in raw.items()}, 'avg_precision': avg,
            'sample_size': len(notes), 'method': METHOD}


def get_forecast_source_weights() -> dict:
    """
    Poids de fiabilité par domaine (somme 1).
    Redis (oracle:source_weights, calculé par P4 sous la méthode en cours) → base → poids a priori.
    """
    try:
        import redis as _redis
        r = _redis.from_url(
            os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0'),
            decode_responses=True, socket_connect_timeout=1,
        )
        cached = r.get('oracle:source_weights')
        if cached:
            data = json.loads(cached)
            if data.get('method') == METHOD and all(isinstance(data.get(d), (int, float)) for d in DOMAINS):
                return {d: float(data[d]) for d in DOMAINS}
    except Exception:
        pass

    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT notes FROM forecast_outcome
            WHERE notes IS NOT NULL
            ORDER BY id DESC LIMIT 30
        """).fetchall()
        w = weights_from_precision(outcome_notes(rows))
        return {d: w[d] for d in DOMAINS} if w else dict(DEFAULT_WEIGHTS)
    except Exception as e:
        logger.debug("[ORACLE:DB] get_forecast_source_weights: %s", e)
        return dict(DEFAULT_WEIGHTS)
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# forecast_outcome — lecture
# ──────────────────────────────────────────────────────────────────────────────

def get_recent_outcomes(limit: int = 30) -> list:
    """Retourne les derniers résultats de validation P4."""
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT fo.*, fh.timestamp_t, fh.tension_score AS predicted_tension,
                   fh.horizon_weeks, fh.llm_model
            FROM forecast_outcome fo
            JOIN forecast_history fh ON fh.id = fo.forecast_id
            ORDER BY fo.id DESC LIMIT ?
        """, (limit,)).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            if d.get('notes'):
                try:
                    d['notes'] = json.loads(d['notes'])
                except Exception:
                    pass
            result.append(d)
        return result
    finally:
        conn.close()


def get_validation_stats() -> dict:
    """Statistiques globales de validation pour le dashboard."""
    conn = get_connection()
    try:
        row = conn.execute("""
            SELECT
                COUNT(*) AS total,
                AVG(precision_score) AS avg_precision,
                MIN(precision_score) AS min_precision,
                MAX(precision_score) AS max_precision,
                SUM(CASE WHEN scenario_realized = 'optimiste' THEN 1 ELSE 0 END) AS n_optimiste,
                SUM(CASE WHEN scenario_realized = 'neutre' THEN 1 ELSE 0 END) AS n_neutre,
                SUM(CASE WHEN scenario_realized = 'pessimiste' THEN 1 ELSE 0 END) AS n_pessimiste
            FROM forecast_outcome
        """).fetchone()
        d = dict(row) if row else {}
        return {
            'total_validated':   d.get('total', 0),
            'avg_precision':     round(d['avg_precision'], 4) if d.get('avg_precision') else None,
            'min_precision':     round(d['min_precision'], 4) if d.get('min_precision') else None,
            'max_precision':     round(d['max_precision'], 4) if d.get('max_precision') else None,
            'scenarios_realized': {
                'optimiste':  d.get('n_optimiste', 0),
                'neutre':     d.get('n_neutre', 0),
                'pessimiste': d.get('n_pessimiste', 0),
            },
        }
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# Export LoRA — paires (input, output) pour fine-tuning P5
# ──────────────────────────────────────────────────────────────────────────────

def _fmt(v, nd: str = 'n/d') -> str:
    return f'{v:.3f}' if isinstance(v, (int, float)) and not isinstance(v, bool) else nd


def export_lora_pairs(min_precision: float = 0.0) -> list:
    """
    Paires d'entraînement depuis les prévisions validées sous la méthode en cours.

    input  = composites des cinq domaines (« n/d » quand un domaine n'est pas mesuré) + tension DS
    output = scénario réalisé + tension réelle

    Les prévisions de méthode 'legacy' ne sont pas exportées : leurs composites valaient 0,5 en l'absence de données.
    Retourne une liste de dicts {'input': str, 'output': str, 'precision': float}.
    """
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT fh.*, fo.reality_tension, fo.precision_score,
                   fo.scenario_realized, fo.notes,
                   sh.eco_composite, sh.sup_composite, sh.pol_composite, sh.emo_composite, sh.gt_composite
            FROM forecast_outcome fo
            JOIN forecast_history fh ON fh.id = fo.forecast_id
            JOIN signals_history sh ON sh.id = fh.signal_snapshot_id
            WHERE fo.precision_score >= ?
              AND fo.lora_exported = 0
              AND sh.method = ?
              AND fo.scenario_realized != 'inconclusive'
            ORDER BY fh.id ASC
        """, (min_precision, METHOD)).fetchall()

        pairs = []
        for r in rows:
            d = dict(r)
            input_text = (
                f"Date: {d.get('timestamp_t', '?')}\n"
                f"Horizon: {d.get('horizon_weeks') or 4} semaines\n"
                f"Composites: économique={_fmt(d.get('eco_composite'))} "
                f"approvisionnement={_fmt(d.get('sup_composite'))} "
                f"politique={_fmt(d.get('pol_composite'))} "
                f"émotionnel={_fmt(d.get('emo_composite'))} "
                f"théorie des jeux={_fmt(d.get('gt_composite'))}\n"
                f"Tension DS: {_fmt(d.get('tension_score'))} "
                f"confiance: {_fmt(d.get('confidence'))}"
            )

            notes_data = {}
            if d.get('notes'):
                try:
                    notes_data = json.loads(d['notes']) if isinstance(d['notes'], str) else d['notes']
                except Exception:
                    pass
            reality = notes_data.get('reality_domains') or {}

            output_text = (
                f"Tension réelle: {_fmt(d.get('reality_tension'))}\n"
                f"Scénario réalisé: {d.get('scenario_realized') or 'n/d'}\n"
                f"Précision: {_fmt(d.get('precision_score'))}\n"
                f"Réalité " + ' '.join(f"{k}={_fmt(reality.get(k))}" for k in DOMAINS)
            )

            pairs.append({
                'input': input_text,
                'output': output_text,
                'precision': d.get('precision_score'),
                'forecast_id': d.get('forecast_id') or d.get('id'),
            })

        logger.info("[ORACLE:LORA] %d paires exportées (seuil précision=%.2f)", len(pairs), min_precision)
        return pairs

    finally:
        conn.close()


def mark_lora_exported(forecast_ids: list) -> int:
    """Marque les outcomes comme exportés pour éviter les doublons."""
    if not forecast_ids:
        return 0
    conn = get_connection()
    try:
        placeholders = ','.join('?' * len(forecast_ids))
        cur = conn.execute(
            f"UPDATE forecast_outcome SET lora_exported = 1 WHERE forecast_id IN ({placeholders})",
            forecast_ids
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────────────────────
# EVENT LAYER — CRUD
# ──────────────────────────────────────────────────────────────────────────────

def active_stories(continuity_hours: float) -> set:
    """Couples (type, lieu) des événements actifs mis à jour dans les `continuity_hours` dernières heures : les
    histoires que le détecteur d'articles nourrit (même règle de continuité que `upsert_event`)."""
    conn = get_connection()
    try:
        rows = conn.execute("""
            SELECT DISTINCT type, location FROM events
            WHERE status = 'active' AND julianday(updated_at) >= julianday('now', 'localtime', ?)
        """, (f'-{float(continuity_hours)} hours',)).fetchall()
        return {(r['type'], r['location']) for r in rows}
    finally:
        conn.close()


def upsert_event(event_type: str, location: str, label: str,
                 confidence: float, signals: list,
                 importance_level: str = 'ponctuel',
                 domain: str = 'geopolitique',
                 article_count: int = 0,
                 continuity_hours: Optional[float] = None,
                 refresh_label: bool = False,
                 max_confidence: Optional[float] = None,
                 latest_confidence: bool = False) -> tuple[int, bool]:
    """
    Insère un nouvel event ou met à jour un event identique (même type + même location) encore actif :
    - par défaut, créé dans les 6 dernières heures (déduplication, capteurs radio et spatiaux) ;
    - avec `continuity_hours`, mis à jour dans ces heures-là : une histoire qui reçoit des articles reste un seul
      événement (le détecteur d'articles en créait un nouveau chaque jour pour la même guerre).
    Dates en heure locale du serveur, comparées à l'heure locale.

    refresh_label : à la mise à jour, remplace aussi le libellé. Pour les événements de capteurs, dont le libellé porte la
    dernière valeur lue (probabilité SEP, Kp, niveau radio) : sans cela il garde celle de la création. Les histoires issues
    d'articles gardent le leur (le détecteur les nomme une fois).

    max_confidence : plafond de la confiance, à la création comme à la mise à jour. Le détecteur d'articles plafonne à ce
    que ses sources indépendantes peuvent établir (addendum 77) : une histoire née sous l'ancienne règle (0,9 ou 0,95,
    la note du modèle) gardait sa confiance par le max tant qu'elle recevait des articles. Sans plafond (capteurs), le
    max seul.

    latest_confidence : à la mise à jour, la valeur est celle de la dernière lecture et non le maximum. Pour les anomalies
    radio (décision de l'auteur du 21/12/2026, S1 de l'audit en ligne) : leur valeur est une estimation par seuils du
    dernier relevé (niveau × confirmation spatiale) ; le maximum gardait celle d'un relevé « majeur » antérieur sous un
    libellé et un niveau « modérés » (0,88 affiché pour « modérée »), et la valeur entrait dans OMEGA et l'Oracle.

    importance_level: ponctuel (demi-vie 2j), structurel (10j), systemique (30j)
    domain: geopolitique, economique, securite, social

    Retourne (event_id, created) où created=True si nouvel event, False si mis à jour.
    """
    HALF_LIVES = {'ponctuel': 2.0, 'structurel': 10.0, 'systemique': 30.0}
    half_life = HALF_LIVES.get(importance_level, 2.0)

    now = datetime.now().isoformat()
    signals_json = json.dumps(signals, default=str)

    conn = get_connection()
    try:
        if continuity_hours:
            existing = conn.execute("""
                SELECT id, confidence, article_count FROM events
                WHERE type = ? AND location = ? AND status = 'active'
                  AND julianday(updated_at) >= julianday('now', 'localtime', ?)
                ORDER BY updated_at DESC LIMIT 1
            """, (event_type, location, f'-{float(continuity_hours)} hours')).fetchone()
        else:
            existing = conn.execute("""
                SELECT id, confidence, article_count FROM events
                WHERE type = ? AND location = ? AND status = 'active'
                  AND julianday(created_at) >= julianday('now', 'localtime', '-6 hours')
                ORDER BY id DESC LIMIT 1
            """, (event_type, location)).fetchone()

        if existing:
            # UPDATE : la confidence la plus haute (max), ou celle de la dernière lecture (latest_confidence)
            new_conf = float(confidence) if latest_confidence else max(float(existing['confidence']), confidence)
            if max_confidence is not None:
                new_conf = min(new_conf, float(max_confidence))
            new_conf = round(new_conf, 4)
            new_count = (existing['article_count'] or 0) + article_count
            conn.execute("""
                UPDATE events
                SET confidence = ?, updated_at = ?, signals = ?,
                    importance_level = ?, half_life_days = ?, domain = ?,
                    article_count = ?, label = CASE WHEN ? THEN ? ELSE label END
                WHERE id = ?
            """, (new_conf, now, signals_json, importance_level, half_life,
                  domain, new_count, 1 if refresh_label else 0, label, existing['id']))
            conn.commit()
            logger.debug("[ORACLE:EVENTS] Dédupliqué event id=%d (%s/%s) conf %.3f→%.3f",
                         existing['id'], event_type, location, existing['confidence'], new_conf)
            return existing['id'], False

        # INSERT : nouvel event
        if max_confidence is not None:
            confidence = min(confidence, float(max_confidence))
        cur = conn.execute("""
            INSERT INTO events (type, label, location, confidence, status,
                               importance_level, half_life_days, domain, article_count,
                               signals, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?)
        """, (event_type, label, location, round(confidence, 4),
              importance_level, half_life, domain, article_count,
              signals_json, now, now))
        conn.commit()
        event_id = cur.lastrowid
        logger.info("[ORACLE:EVENTS] Nouvel event id=%d type=%s loc=%s conf=%.3f importance=%s half_life=%.0fj",
                    event_id, event_type, location, confidence, importance_level, half_life)
        return event_id, True

    finally:
        conn.close()


def add_event_signal(event_id: int, source_type: str,
                     reference_id: str = None, value: float = None, unique: bool = False) -> int:
    """Lie un signal source à un event (enrichissement traçabilité). Avec `unique`, un même signal (source,
    référence) n'est lié qu'une fois à l'event : rend l'id existant."""
    now = datetime.now().isoformat()
    conn = get_connection()
    try:
        if unique and reference_id is not None:
            row = conn.execute("""
                SELECT id FROM event_signals WHERE event_id = ? AND source_type = ? AND reference_id = ? LIMIT 1
            """, (event_id, source_type, reference_id)).fetchone()
            if row:
                return row['id']
        cur = conn.execute("""
            INSERT INTO event_signals (event_id, source_type, reference_id, value, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (event_id, source_type, reference_id, value, now))
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def get_active_events(limit: int = 50) -> list:
    """
    Retourne les events actifs triés par confidence décroissante.
    Inclut le nombre de signaux sources pour chaque event.
    Fenêtre = 24h (rétro-compatible, pour UI Oracle).
    """
    return get_strategic_events(limit=limit, max_age_days=1.0, min_persistence=0.0)


_EVENTS_SCAN_CAP = 5000       # protection : nombre maximal d'événements actifs lus pour le classement par persistance


def get_strategic_events(limit: int = 20, max_age_days: float = 60.0,
                         min_persistence: float = 0.05,
                         domain_filter: str = None) -> list:
    """
    Intelligence Engine — retourne les événements stratégiques actifs
    avec leur score de persistance calculé : persistence = confidence × 2^(-age/half_life).

    Un événement systémique (half_life=30j) reste visible 60 jours.
    Un événement ponctuel (half_life=2j) disparaît après ~10 jours.
    """
    import math

    conn = get_connection()
    try:
        # Horodatages écrits en heure locale du serveur (datetime.now()) : comparés à l'heure locale, pas à l'UTC de
        # SQLite (2 h d'âge en trop en été, 1 h en hiver)
        query = """
            SELECT e.*,
                   COUNT(es.id) AS signal_count,
                   julianday('now', 'localtime') - julianday(e.created_at) AS age_days,
                   SUM(CASE WHEN julianday(es.created_at) >= julianday('now', 'localtime', '-1 day') THEN 1 ELSE 0 END)
                       AS signals_24h,
                   SUM(CASE WHEN julianday(es.created_at) >= julianday('now', 'localtime', '-8 days')
                             AND julianday(es.created_at) < julianday('now', 'localtime', '-1 day') THEN 1 ELSE 0 END)
                       AS signals_prev_7d
            FROM events e
            LEFT JOIN event_signals es ON es.event_id = e.id
            WHERE e.status = 'active'
              AND julianday(e.created_at) >= julianday('now', 'localtime', ? || ' days')
        """
        params = [f'-{max_age_days:.0f}']

        if domain_filter:
            query += " AND e.domain = ?"
            params.append(domain_filter)

        # Pas de pré-limite sur la confiance brute : le classement final se fait par persistance (confiance × décroissance),
        # et les `3 × limit` premiers par confiance brute écartaient les événements récents de confiance plus basse. La
        # fenêtre d'âge borne déjà le nombre de lignes ; le plafond n'est qu'une protection.
        query += """
            GROUP BY e.id
            ORDER BY e.updated_at DESC
            LIMIT ?
        """
        params.append(_EVENTS_SCAN_CAP)

        rows = conn.execute(query, params).fetchall()

        result = []
        for r in rows:
            d = dict(r)
            age = d.get('age_days', 0) or 0
            half_life = d.get('half_life_days', 2.0) or 2.0
            confidence = d.get('confidence')     # NOT NULL en base ; un 0.0 est une confiance, pas « absente » (avant : 0.5)

            # Score de persistance : décroissance exponentielle
            d['persistence_score'] = round(confidence * math.pow(2, -age / half_life), 4) if confidence is not None else None

            if d['persistence_score'] is None or d['persistence_score'] < min_persistence:
                continue

            if d.get('signals'):
                try:
                    d['signals'] = json.loads(d['signals'])
                except Exception:
                    d['signals'] = []
            result.append(d)

        # Trier par persistence_score décroissant
        result.sort(key=lambda x: x['persistence_score'], reverse=True)
        return result[:limit]
    finally:
        conn.close()


# Début de la série de signaux comparable (heure locale du serveur) : déploiement du détecteur corrigé (#122). Avant,
# un cycle liait au plus 5 articles et relisait la même fenêtre ; après, chaque article une fois et sans plafond. Les
# deux séries ne se comparent pas : le rythme passé ne se mesure que sur la série nouvelle.
SIGNALS_COMPARABLE_SINCE = '2026-10-23T01:42:00'


def get_story_activity(event_types) -> list:
    """Activité de chaque histoire (type, lieu) sur **tous** ses événements actifs : âge du premier, signaux des
    dernières 24 h et des 7 jours précédents. Le détecteur crée un nouvel événement pour la même histoire dès que le
    précédent a plus de 6 h : mesurée sur un seul événement, une guerre de plusieurs mois paraît née d'hier et son
    rythme passé paraît nul (relevé du 22/10/2026). Un article compte une fois par histoire, même lié plusieurs fois
    (28 072 liens en double dans la base du 23/10/2026). Seuls comptent les signaux de la série comparable
    (`SIGNALS_COMPARABLE_SINCE`) ; `prev_window_days` dit combien de jours de la fenêtre « 7 jours précédents » elle
    couvre pour l'histoire (après sa naissance et le début de la série). Horodatages en heure locale du serveur,
    comparés à l'heure locale."""
    types = set(event_types or [])
    if not types:
        return []
    if not os.path.exists(DB_PATH):
        raise FileNotFoundError(DB_PATH)          # base absente : le dire, ne pas en créer une vide
    conn = get_connection()
    try:
        since = SIGNALS_COMPARABLE_SINCE
        rows = conn.execute("""
            SELECT e.type, e.location, COUNT(DISTINCT e.id) AS events,
                   julianday('now', 'localtime') - julianday(MIN(e.created_at)) AS age_days,
                   COUNT(DISTINCT CASE WHEN julianday(es.created_at) >= julianday('now', 'localtime', '-1 day')
                                        AND julianday(es.created_at) >= julianday(?)
                                       THEN es.source_type || ':' || COALESCE(es.reference_id, es.id) END)
                       AS signals_24h,
                   COUNT(DISTINCT CASE WHEN julianday(es.created_at) >= julianday('now', 'localtime', '-8 days')
                                        AND julianday(es.created_at) < julianday('now', 'localtime', '-1 day')
                                        AND julianday(es.created_at) >= julianday(?)
                                       THEN es.source_type || ':' || COALESCE(es.reference_id, es.id) END)
                       AS signals_prev_7d,
                   MAX(0.0, julianday('now', 'localtime', '-1 day')
                            - MAX(julianday('now', 'localtime', '-8 days'), julianday(MIN(e.created_at)),
                                  julianday(?))) AS prev_window_days
            FROM events e
            LEFT JOIN event_signals es ON es.event_id = e.id
            WHERE e.status = 'active'
            GROUP BY e.type, e.location
        """, (since, since, since)).fetchall()
        return [dict(r) for r in rows if r['type'] in types]
    finally:
        conn.close()


def resolve_event(event_id: int) -> bool:
    """Passe un event en status='resolved'."""
    conn = get_connection()
    try:
        cur = conn.execute(
            "UPDATE events SET status='resolved', updated_at=? WHERE id=?",
            (datetime.now().isoformat(), event_id)
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_events_summary() -> dict:
    """Résumé compact pour enrichir le signal_extractor (Phase 4)."""
    conn = get_connection()
    try:
        row = conn.execute("""
            SELECT
                COUNT(*) AS total_active,
                AVG(confidence) AS avg_confidence,
                MAX(confidence) AS max_confidence
            FROM events
            WHERE status = 'active'
              AND julianday(created_at) >= julianday('now', 'localtime', '-24 hours')
        """).fetchone()
        d = dict(row) if row else {}

        # Top 3 events par confidence pour contexte Oracle
        top_rows = conn.execute("""
            SELECT type, label, location, confidence FROM events
            WHERE status = 'active'
              AND julianday(created_at) >= julianday('now', 'localtime', '-24 hours')
            ORDER BY confidence DESC LIMIT 3
        """).fetchall()

        # Fenêtre vide : 0 événement, et moyenne et maximum à 0.0 comme avant (le boost politique est alors nul : n = 0).
        # Les horodatages sont en heure locale du serveur (`datetime.now()`), comparés à l'heure locale.
        return {
            'total_active':   d.get('total_active') or 0,
            'avg_confidence': round(d['avg_confidence'], 3) if d.get('avg_confidence') is not None else 0.0,
            'max_confidence': round(d['max_confidence'], 3) if d.get('max_confidence') is not None else 0.0,
            'top_events':     [dict(r) for r in top_rows],
        }
    finally:
        conn.close()
