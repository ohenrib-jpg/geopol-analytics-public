# Flask/database_pg.py
"""
Gestionnaire PostgreSQL — interface identique à DatabaseManager (SQLite).
Wrappers PgRow/PgCursor/PgConnection : le code appelant fonctionne sans modification.
Phase 1 : rss_analyzer.db → PostgreSQL.
"""

import os
import re
import logging
from typing import Optional, List, Dict, Any

logger = logging.getLogger(__name__)

try:
    import psycopg2
    import psycopg2.errors
    HAS_PSYCOPG2 = True
except ImportError:
    HAS_PSYCOPG2 = False
    logger.warning("[PGDB] psycopg2 non disponible")


# ── Adapter sqlite3-compatible ────────────────────────────────────────────────

class PgRow:
    """Accès par index entier OU par nom de colonne — mimics sqlite3.Row."""
    __slots__ = ('_columns', '_values', '_dict')

    def __init__(self, columns: list, values: list):
        self._columns = columns
        self._values  = values
        self._dict    = dict(zip(columns, values))

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return self._dict[key]

    def __iter__(self):     return iter(self._values)
    def __len__(self):      return len(self._values)
    def keys(self):         return self._columns
    def get(self, k, d=None): return self._dict.get(k, d)


class PgCursor:
    """Traduit ? → %s, retourne PgRow, fournit lastrowid."""

    def __init__(self, pg_conn):
        self._conn      = pg_conn
        self._cursor    = pg_conn.cursor()
        self.lastrowid  = None
        self.rowcount   = 0

    # Traductions SQLite → PostgreSQL appliquées à chaque requête DDL/DML
    _DDL_SUBS = [
        # AUTOINCREMENT : INTEGER PRIMARY KEY AUTOINCREMENT → SERIAL PRIMARY KEY
        (r'(?i)INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT', 'SERIAL PRIMARY KEY'),
        # AUTOINCREMENT résiduel
        (r'(?i)\bAUTOINCREMENT\b', ''),
        # DATETIME → TIMESTAMP (SQLite accepte DATETIME, PostgreSQL non)
        (r'(?i)\bDATETIME\b', 'TIMESTAMP'),
        # COLLATE NOCASE (PostgreSQL gère la casse différemment)
        (r'(?i)\bCOLLATE\s+NOCASE\b', ''),
        # sqlite_master → information_schema
        (r'(?i)\bsqlite_master\b',
         "information_schema.tables WHERE table_schema='public' -- "),
        # sqlite_sequence → pg_sequences (rarement utilisé directement)
        (r'(?i)\bsqlite_sequence\b', 'pg_sequences'),
    ]

    @classmethod
    def _translate(cls, q: str) -> str:
        import re
        # Détecter upserts SQLite avant toute transformation
        has_or_ignore  = bool(re.search(r'(?i)\bINSERT\s+OR\s+IGNORE\b', q))
        has_or_replace = bool(re.search(r'(?i)\bINSERT\s+OR\s+REPLACE\b', q))
        has_replace_into = bool(re.search(r'(?i)\bREPLACE\s+INTO\b', q))

        # Paramètres : hors des littéraux '...', les %s natifs restent, les ? SQLite deviennent %s et les autres %
        # sont doublés. Dans un littéral, tout % est doublé et un ? reste un ?. Avant (jusqu'au 22/10/2026), la
        # protection des %s natifs s'appliquait aussi aux littéraux : LIKE '%strike%' ou '%soldier%' devenaient des
        # paramètres fantômes et la requête échouait (comptage OMEGA conflict_events vide sur le serveur).
        def _params(part):
            part = part.replace('%s', '\x00PS\x00').replace('%', '%%').replace('?', '%s')
            return part.replace('\x00PS\x00', '%s')
        pieces = re.split(r"('(?:[^']|'')*')", q)
        q = ''.join(p.replace('%', '%%') if i % 2 else _params(p) for i, p in enumerate(pieces))

        # INSERT OR IGNORE / INSERT OR REPLACE / REPLACE INTO → INSERT INTO
        q = re.sub(r'(?i)\bINSERT\s+OR\s+IGNORE\b',  'INSERT', q)
        q = re.sub(r'(?i)\bINSERT\s+OR\s+REPLACE\b', 'INSERT', q)
        q = re.sub(r'(?i)\bREPLACE\s+INTO\b', 'INSERT INTO', q)

        # SQLite date functions → PostgreSQL
        # DATE('now', '-30 days') → CURRENT_DATE - INTERVAL '30 days'
        q = re.sub(
            r"DATE\s*\(\s*'now'\s*,\s*'-(\d+)\s+(days?|hours?|minutes?)'\s*\)",
            r"(CURRENT_DATE - INTERVAL '\1 \2')",
            q, flags=re.IGNORECASE
        )
        # DATE('now') → CURRENT_DATE
        q = re.sub(r"DATE\s*\(\s*'now'\s*\)", 'CURRENT_DATE', q, flags=re.IGNORECASE)

        # DATETIME('now', '-N days/hours') → NOW() - INTERVAL (S3 fix)
        q = re.sub(
            r"datetime\s*\(\s*'now'\s*,\s*'-(\d+)\s+(days?|hours?|minutes?)'\s*\)",
            r"(NOW() - INTERVAL '\1 \2')",
            q, flags=re.IGNORECASE
        )
        # DATETIME('now') → NOW()
        q = re.sub(r"datetime\s*\(\s*'now'\s*\)", 'NOW()', q, flags=re.IGNORECASE)

        for pattern, repl in cls._DDL_SUBS:
            q = re.sub(pattern, repl, q)

        # Ajouter la clause de conflit PostgreSQL en fin d'instruction
        if has_or_ignore or has_or_replace or has_replace_into:
            q = q.rstrip().rstrip(';').rstrip()
            q += ' ON CONFLICT DO NOTHING'

        return q

    @property
    def description(self):
        """Expose cursor.description for compatibility with sqlite3 cursor."""
        return self._cursor.description

    def _cols(self) -> list:
        return [d[0] for d in self._cursor.description] if self._cursor.description else []

    def execute(self, query: str, params=()):
        stripped = query.lstrip().upper()
        # PRAGMA → no-op silencieux en PostgreSQL
        if stripped.startswith('PRAGMA'):
            self.rowcount = 0
            return
        query = self._translate(query)
        self._cursor.execute(query, params)
        self.rowcount = self._cursor.rowcount
        if stripped.startswith('INSERT'):
            self.lastrowid = self._last_insert_id(query)

    # Table cible d'un INSERT (éventuellement qualifiée : public.articles)
    _INSERT_TARGET = re.compile(r'(?is)^\s*INSERT\s+INTO\s+((?:"[^"]+"|[A-Za-z_][\w$]*)(?:\.(?:"[^"]+"|[A-Za-z_][\w$]*))?)')

    def _last_insert_id(self, translated_query: str):
        """Identifiant généré par le dernier INSERT (équivalent de sqlite3 cursor.lastrowid).

        Lit la séquence de la colonne `id` de la table cible : `lastval()` renvoie la
        dernière séquence utilisée dans la session, quelle qu'elle soit. Or les triggers
        RAG (fn_rag_enqueue, retirés le 17/12/2026) inséraient dans rag_reindex_queue à chaque INSERT
        sur articles, social_posts et demographic_data : lastval() renvoyait alors l'id de la file
        RAG et non celui de l'article, si bien que l'étiquetage thématique des nouveaux articles
        visait un mauvais identifiant. Tout déclencheur qui insère ailleurs ferait de même.
        """
        if self.rowcount == 0:
            return None      # ON CONFLICT DO NOTHING : rien n'a été inséré
        match = self._INSERT_TARGET.match(translated_query)
        try:
            lv = self._conn.cursor()
            lv.execute("SAVEPOINT _lv")
            value = None
            try:
                if match:
                    lv.execute("SELECT currval(pg_get_serial_sequence(%s, 'id'))", (match.group(1),))
                    row = lv.fetchone()
                    value = row[0] if row else None
            except Exception:
                # currval non défini (id fourni explicitement) ou table sans séquence « id » :
                # on revient à l'état du savepoint avant le repli ci-dessous
                lv.execute("ROLLBACK TO SAVEPOINT _lv")
            if value is None:
                # Tables dont la clé auto-incrémentée ne s'appelle pas « id » : comportement historique
                try:
                    lv.execute("SELECT lastval()")
                    row = lv.fetchone()
                    value = row[0] if row else None
                except Exception:
                    lv.execute("ROLLBACK TO SAVEPOINT _lv")
                    value = None
            lv.execute("RELEASE SAVEPOINT _lv")
            lv.close()
            return value
        except Exception:
            try:
                self._conn.cursor().execute("ROLLBACK TO SAVEPOINT _lv")
            except Exception:
                pass
            return None

    def executemany(self, query: str, params_list):
        self._cursor.executemany(self._translate(query), params_list)

    def fetchall(self) -> list:
        cols = self._cols()
        return [PgRow(cols, list(r)) for r in self._cursor.fetchall()]

    def fetchone(self) -> Optional[PgRow]:
        row = self._cursor.fetchone()
        return None if row is None else PgRow(self._cols(), list(row))

    def fetchmany(self, size=None):
        cols = self._cols()
        rows = self._cursor.fetchmany(size) if size else self._cursor.fetchmany()
        return [PgRow(cols, list(r)) for r in rows]

    def close(self):
        self._cursor.close()

    def __iter__(self):
        cols = self._cols()
        for row in self._cursor:
            yield PgRow(cols, list(row))


class PgConnection:
    """Wraps psycopg2 connection — compatible sqlite3.Connection."""

    def __init__(self, pg_conn):
        self._conn       = pg_conn
        self.row_factory = None   # ignoré, compat sqlite3

    def cursor(self) -> PgCursor:
        return PgCursor(self._conn)

    def execute(self, query: str, params=()) -> PgCursor:
        cur = PgCursor(self._conn)
        cur.execute(query, params)
        return cur

    def commit(self):   self._conn.commit()
    def rollback(self): self._conn.rollback()
    def close(self):    self._conn.close()

    def __enter__(self): return self
    def __exit__(self, exc_type, *_):
        self._conn.rollback() if exc_type else self._conn.commit()
        self._conn.close()
        return False


# ── PostgresDatabaseManager ───────────────────────────────────────────────────

class PostgresDatabaseManager:
    """
    Interface identique à DatabaseManager.
    get_connection() retourne PgConnection → code existant fonctionne sans modif.
    """

    def __init__(self, db_url: str = None):
        if not HAS_PSYCOPG2:
            raise ImportError("psycopg2 requis : pip install psycopg2-binary")
        self.db_url  = db_url or os.environ.get('DATABASE_URL', '')
        self.db_path = None   # compat attribut DatabaseManager
        if not self.db_url:
            raise ValueError("[PGDB] DATABASE_URL non définie")
        self._init_db()

    def get_connection(self) -> PgConnection:
        return PgConnection(psycopg2.connect(self.db_url))

    # ── File RAG retirée (audit fonctionnel du 17/12/2026, B1.4) ──────────────

    RAG_QUEUE_TRIGGERS = tuple((f'rag_trg_{table}_{event}', table)
                               for table in ('articles', 'demographic_data', 'social_posts')
                               for event in ('insert', 'update'))

    def _drop_rag_queue(self) -> bool:
        """Supprime la file RAG PostgreSQL, si elle existe encore : six déclencheurs, leur fonction, la table.

        Les déclencheurs ajoutaient une ligne à `rag_reindex_queue` à chaque insertion et à chaque mise à jour d'un
        article, d'un message social ou d'une donnée démographique ; depuis la migration vers PostgreSQL, rien ne lisait
        cette table (la réindexation passe par Celery, `Flask/tasks/rag_tasks.py`). Une transaction à part, après le
        schéma : un échec n'empêche pas le démarrage. Supprimer un déclencheur verrouille sa table ; l'attente est
        bornée à 5 s, et un démarrage suivant réessaie. Renvoie True quand plus rien ne reste.
        """
        conn = psycopg2.connect(self.db_url)
        try:
            cur = conn.cursor()
            cur.execute("SET lock_timeout = '5s'")
            for name, table in self.RAG_QUEUE_TRIGGERS:
                cur.execute("SELECT 1 FROM pg_trigger WHERE tgname = %s AND tgrelid = to_regclass(%s)", (name, table))
                if cur.fetchone():
                    cur.execute(f'DROP TRIGGER IF EXISTS {name} ON {table}')
            cur.execute('DROP FUNCTION IF EXISTS fn_rag_enqueue() CASCADE')
            cur.execute('DROP TABLE IF EXISTS rag_reindex_queue')
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            logger.warning(f"[PGDB] File RAG non supprimée ({e}) : nouvel essai au prochain démarrage")
            return False
        finally:
            conn.close()

    # ── Schéma complet ────────────────────────────────────────────────────────

    def _init_db(self):
        conn = psycopg2.connect(self.db_url)
        try:
            cur = conn.cursor()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS articles (
                    id                       SERIAL PRIMARY KEY,
                    title                    TEXT NOT NULL,
                    content                  TEXT,
                    link                     TEXT UNIQUE,
                    pub_date                 TIMESTAMP,
                    sentiment_type           TEXT,
                    sentiment_score          REAL,
                    detailed_sentiment       TEXT,
                    roberta_score            REAL,
                    analysis_model           TEXT,
                    feed_url                 TEXT,
                    created_at               TIMESTAMP DEFAULT NOW(),
                    sentiment_confidence     REAL DEFAULT 0.5,
                    bayesian_confidence      REAL DEFAULT 0.0,
                    bayesian_evidence_count  INTEGER DEFAULT 0,
                    original_sentiment_score REAL,
                    analyzed_at              TIMESTAMP,
                    harmonized               INTEGER DEFAULT 0,
                    cluster_size             INTEGER DEFAULT 1,
                    analysis_metadata        TEXT,
                    global_score             REAL DEFAULT 0.0,
                    source_id                INTEGER
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS themes (
                    id          TEXT PRIMARY KEY,
                    name        TEXT NOT NULL,
                    keywords    TEXT,
                    color       TEXT DEFAULT '#6366f1',
                    description TEXT,
                    active      INTEGER DEFAULT 1,
                    created_at  TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS theme_analyses (
                    id         SERIAL PRIMARY KEY,
                    article_id INTEGER REFERENCES articles(id),
                    theme_id   TEXT REFERENCES themes(id),
                    confidence REAL,
                    created_at TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS rss_sources (
                    id               SERIAL PRIMARY KEY,
                    name             TEXT NOT NULL,
                    url              TEXT UNIQUE NOT NULL,
                    credibility      REAL DEFAULT 0.7,
                    category         TEXT DEFAULT 'general',
                    language         TEXT DEFAULT 'en',
                    country          TEXT,
                    bias             TEXT,
                    active           INTEGER DEFAULT 1,
                    created_at       TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS rss_feeds (
                    id         SERIAL PRIMARY KEY,
                    url        TEXT UNIQUE NOT NULL,
                    name       TEXT NOT NULL,
                    category   TEXT DEFAULT 'general',
                    quality    TEXT DEFAULT 'medium',
                    language   TEXT DEFAULT 'fr',
                    country    VARCHAR(4),
                    enabled    BOOLEAN DEFAULT TRUE,
                    is_default BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS social_propagation (
                    propagation_id          TEXT PRIMARY KEY,
                    origin_post_id          TEXT NOT NULL,
                    origin_source           TEXT,
                    origin_timestamp        TIMESTAMP,
                    node_post_id            TEXT NOT NULL,
                    node_source             TEXT,
                    node_timestamp          TIMESTAMP,
                    node_author             TEXT,
                    hop_distance            INTEGER,
                    propagation_speed_hours REAL,
                    engagement_score        REAL,
                    virality_coefficient    REAL,
                    sentiment_shift         REAL,
                    confidence              REAL
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS osome_networks (
                    network_id          TEXT PRIMARY KEY,
                    topic               TEXT,
                    start_date          TIMESTAMP,
                    end_date            TIMESTAMP,
                    node_count          INTEGER,
                    edge_count          INTEGER,
                    max_depth           INTEGER,
                    avg_hop_time        REAL,
                    network_density     REAL,
                    propagation_pattern TEXT,
                    cascade_type        TEXT,
                    graph_data          TEXT,
                    analysis_metadata   TEXT,
                    created_at          TIMESTAMP
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS migrations (
                    name        TEXT PRIMARY KEY,
                    checksum    TEXT,
                    applied_at  TIMESTAMP DEFAULT NOW(),
                    description TEXT
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS article_corroborations (
                    id                 SERIAL PRIMARY KEY,
                    article_id         INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
                    similar_article_id INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
                    similarity_score   REAL NOT NULL,
                    created_at         TIMESTAMP DEFAULT NOW(),
                    UNIQUE(article_id, similar_article_id)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS geopolitical_entities (
                    id               SERIAL PRIMARY KEY,
                    entity_text      TEXT NOT NULL,
                    entity_type      TEXT NOT NULL,
                    category         TEXT NOT NULL,
                    first_seen       TIMESTAMP DEFAULT NOW(),
                    last_seen        TIMESTAMP DEFAULT NOW(),
                    occurrence_count INTEGER DEFAULT 1,
                    UNIQUE(entity_text, entity_type)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS article_entities (
                    id             SERIAL PRIMARY KEY,
                    article_id     INTEGER NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
                    entity_id      INTEGER NOT NULL REFERENCES geopolitical_entities(id) ON DELETE CASCADE,
                    position_start INTEGER,
                    position_end   INTEGER,
                    context        TEXT,
                    extracted_at   TIMESTAMP DEFAULT NOW(),
                    UNIQUE(article_id, entity_id)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS entity_relations (
                    id            SERIAL PRIMARY KEY,
                    entity1_id    INTEGER NOT NULL REFERENCES geopolitical_entities(id) ON DELETE CASCADE,
                    entity2_id    INTEGER NOT NULL REFERENCES geopolitical_entities(id) ON DELETE CASCADE,
                    relation_type TEXT DEFAULT 'co-occurrence',
                    strength      REAL DEFAULT 1.0,
                    article_count INTEGER DEFAULT 1,
                    created_at    TIMESTAMP DEFAULT NOW(),
                    updated_at    TIMESTAMP DEFAULT NOW(),
                    UNIQUE(entity1_id, entity2_id, relation_type)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS entity_temporal_stats (
                    id            SERIAL PRIMARY KEY,
                    entity_id     INTEGER NOT NULL REFERENCES geopolitical_entities(id) ON DELETE CASCADE,
                    date          DATE NOT NULL,
                    mention_count INTEGER DEFAULT 1,
                    sentiment_avg REAL,
                    UNIQUE(entity_id, date)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS theme_keywords_weighted (
                    id         SERIAL PRIMARY KEY,
                    theme_id   TEXT NOT NULL REFERENCES themes(id) ON DELETE CASCADE,
                    keyword    TEXT NOT NULL,
                    weight     REAL DEFAULT 1.0,
                    category   TEXT DEFAULT 'primary',
                    created_at TIMESTAMP DEFAULT NOW(),
                    UNIQUE(theme_id, keyword)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS theme_synonyms (
                    id            SERIAL PRIMARY KEY,
                    theme_id      TEXT NOT NULL REFERENCES themes(id) ON DELETE CASCADE,
                    original_word TEXT NOT NULL,
                    synonym       TEXT NOT NULL,
                    created_at    TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS theme_context (
                    id            SERIAL PRIMARY KEY,
                    theme_id      TEXT NOT NULL REFERENCES themes(id) ON DELETE CASCADE,
                    context_type  TEXT NOT NULL,
                    context_value TEXT NOT NULL,
                    metadata      TEXT,
                    created_at    TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS theme_learning_stats (
                    id          SERIAL PRIMARY KEY,
                    theme_id    TEXT NOT NULL REFERENCES themes(id) ON DELETE CASCADE,
                    keyword     TEXT NOT NULL,
                    usage_count INTEGER DEFAULT 0,
                    accuracy    REAL DEFAULT 0.0,
                    last_used   TIMESTAMP,
                    UNIQUE(theme_id, keyword)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS api_keys (
                    id             SERIAL PRIMARY KEY,
                    service        TEXT UNIQUE NOT NULL,
                    service_name   TEXT,
                    encrypted_data TEXT NOT NULL,
                    is_active      INTEGER DEFAULT 1,
                    created_at     TIMESTAMP DEFAULT NOW(),
                    updated_at     TIMESTAMP DEFAULT NOW(),
                    last_used      TIMESTAMP
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_cache_metrics (
                    id                     SERIAL PRIMARY KEY,
                    cache_source           TEXT NOT NULL,
                    cache_type             TEXT NOT NULL,
                    hits                   INTEGER DEFAULT 0,
                    misses                 INTEGER DEFAULT 0,
                    sets                   INTEGER DEFAULT 0,
                    invalidations          INTEGER DEFAULT 0,
                    avg_response_time_ms   REAL DEFAULT 0,
                    total_response_time_ms REAL DEFAULT 0,
                    request_count          INTEGER DEFAULT 0,
                    total_size_bytes       INTEGER DEFAULT 0,
                    entry_count            INTEGER DEFAULT 0,
                    period_start           TIMESTAMP DEFAULT NOW(),
                    period_end             TIMESTAMP DEFAULT NOW(),
                    last_updated           TIMESTAMP DEFAULT NOW(),
                    UNIQUE(cache_source, cache_type, period_start)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_cache_metrics_daily (
                    id                  SERIAL PRIMARY KEY,
                    metric_date         DATE NOT NULL,
                    cache_source        TEXT NOT NULL,
                    cache_type          TEXT NOT NULL,
                    total_hits          INTEGER DEFAULT 0,
                    total_misses        INTEGER DEFAULT 0,
                    total_sets          INTEGER DEFAULT 0,
                    total_invalidations INTEGER DEFAULT 0,
                    hit_rate            REAL DEFAULT 0,
                    avg_response_time_ms REAL DEFAULT 0,
                    total_size_bytes    INTEGER DEFAULT 0,
                    entry_count         INTEGER DEFAULT 0,
                    created_at          TIMESTAMP DEFAULT NOW(),
                    UNIQUE(metric_date, cache_source, cache_type)
                )""")

            cur.execute("""
                CREATE OR REPLACE VIEW v_cache_stats_summary AS
                SELECT cache_source, cache_type,
                    SUM(hits) AS total_hits, SUM(misses) AS total_misses,
                    SUM(sets) AS total_sets, SUM(invalidations) AS total_invalidations,
                    CASE WHEN SUM(hits + misses) > 0
                        THEN CAST(SUM(hits) AS REAL) / (SUM(hits) + SUM(misses)) * 100
                        ELSE 0 END AS hit_rate_percent,
                    AVG(avg_response_time_ms) AS avg_response_time_ms,
                    SUM(total_size_bytes) / 1024.0 / 1024.0 AS total_size_mb,
                    SUM(entry_count) AS total_entries,
                    MAX(last_updated) AS last_updated
                FROM economic_cache_metrics
                GROUP BY cache_source, cache_type
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS learning_feedback (
                    id                  SERIAL PRIMARY KEY,
                    article_id          INTEGER REFERENCES articles(id),
                    predicted_sentiment TEXT,
                    corrected_sentiment TEXT,
                    confidence          REAL,
                    text_content        TEXT,
                    processed           BOOLEAN DEFAULT FALSE,
                    created_at          TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id            SERIAL PRIMARY KEY,
                    email         TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at    TEXT NOT NULL,
                    is_active     INTEGER NOT NULL DEFAULT 1
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS mailing_subscriptions (
                    id         SERIAL PRIMARY KEY,
                    user_id    INTEGER NOT NULL REFERENCES users(id),
                    sub_alerts INTEGER NOT NULL DEFAULT 0,
                    sub_weekly INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS user_alerts (
                    id             SERIAL PRIMARY KEY,
                    user_id        INTEGER NOT NULL REFERENCES users(id),
                    type           TEXT NOT NULL,
                    params_json    TEXT NOT NULL DEFAULT '{}',
                    created_at     TEXT NOT NULL,
                    is_active      INTEGER NOT NULL DEFAULT 1,
                    last_triggered TEXT
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS demographic_data (
                    id           SERIAL PRIMARY KEY,
                    indicator_id TEXT NOT NULL,
                    country_code TEXT NOT NULL,
                    country_name TEXT,
                    value        REAL,
                    year         INTEGER,
                    source       TEXT,
                    category     TEXT,
                    unit         TEXT,
                    metadata     TEXT,
                    last_update  TIMESTAMP DEFAULT NOW(),
                    UNIQUE(indicator_id, country_code, year, source)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS global_settings (
                    id            SERIAL PRIMARY KEY,
                    category      TEXT NOT NULL,
                    setting_key   TEXT NOT NULL,
                    setting_value TEXT,
                    setting_type  TEXT DEFAULT 'string',
                    encrypted     BOOLEAN DEFAULT FALSE,
                    updated_at    TIMESTAMP DEFAULT NOW(),
                    UNIQUE(category, setting_key)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS social_posts (
                    id                   TEXT PRIMARY KEY,
                    title                TEXT,
                    content              TEXT,
                    link                 TEXT,
                    pub_date             TIMESTAMP,
                    source               TEXT,
                    source_type          TEXT,
                    author               TEXT,
                    sentiment_score      REAL,
                    sentiment_type       TEXT,
                    sentiment_confidence REAL,
                    engagement           TEXT,
                    created_at           TIMESTAMP DEFAULT NOW()
                )""")

            # ── Index ─────────────────────────────────────────────────────────
            for idx, tbl, cols in [
                ("idx_articles_date",               "articles",                "pub_date"),
                ("idx_articles_sentiment",           "articles",                "sentiment_type"),
                ("idx_articles_detailed_sentiment",  "articles",                "detailed_sentiment"),
                ("idx_articles_analysis_model",      "articles",                "analysis_model"),
                ("idx_articles_bayesian_conf",       "articles",                "bayesian_confidence"),
                ("idx_theme_analyses_theme_id",      "theme_analyses",          "theme_id"),
                ("idx_theme_analyses_confidence",    "theme_analyses",          "confidence"),
                ("idx_theme_analyses_article_id",    "theme_analyses",          "article_id"),
                ("idx_rss_feeds_enabled",            "rss_feeds",               "enabled"),
                ("idx_rss_feeds_category",           "rss_feeds",               "category"),
                ("idx_social_posts_date",            "social_posts",            "pub_date"),
                ("idx_social_posts_sentiment",       "social_posts",            "sentiment_type"),
                ("idx_social_posts_source_type",     "social_posts",            "source_type"),
                ("idx_social_posts_created_id",      "social_posts",            "created_at, id"),   # suivi d'analyse OSoME (osome_pipeline.py)
                ("idx_social_propagation_timestamp", "social_propagation",      "node_timestamp"),
                ("idx_social_propagation_origin",    "social_propagation",      "origin_post_id"),
                ("idx_social_propagation_node",      "social_propagation",      "node_post_id"),
                ("idx_osome_networks_topic",         "osome_networks",          "topic"),
                ("idx_osome_networks_created",       "osome_networks",          "created_at"),
                ("idx_corr_article",                 "article_corroborations",  "article_id"),
                ("idx_corr_similar",                 "article_corroborations",  "similar_article_id"),
                ("idx_corr_score",                   "article_corroborations",  "similarity_score"),
                ("idx_entities_text",                "geopolitical_entities",   "entity_text"),
                ("idx_entities_type",                "geopolitical_entities",   "entity_type"),
                ("idx_entities_category",            "geopolitical_entities",   "category"),
                ("idx_article_entities_article",     "article_entities",        "article_id"),
                ("idx_article_entities_entity",      "article_entities",        "entity_id"),
                ("idx_entity_relations_entities",    "entity_relations",        "entity1_id, entity2_id"),
                ("idx_temporal_date",                "entity_temporal_stats",   "date"),
                ("idx_theme_keywords_theme_id",      "theme_keywords_weighted", "theme_id"),
                ("idx_theme_synonyms_theme_id",      "theme_synonyms",          "theme_id"),
                ("idx_theme_context_theme_id",       "theme_context",           "theme_id"),
                ("idx_theme_learning_theme_id",      "theme_learning_stats",    "theme_id"),
                ("idx_api_keys_service",             "api_keys",                "service"),
                ("idx_api_keys_active",              "api_keys",                "is_active"),
                ("idx_cache_metrics_source",         "economic_cache_metrics",  "cache_source"),
                ("idx_cache_metrics_type",           "economic_cache_metrics",  "cache_type"),
                ("idx_cache_metrics_updated",        "economic_cache_metrics",  "last_updated"),
                ("idx_cache_metrics_daily_date",     "economic_cache_metrics_daily", "metric_date"),
                ("idx_feedback_processed",           "learning_feedback",       "processed"),
                ("idx_feedback_article",             "learning_feedback",       "article_id"),
                ("idx_demographic_country",          "demographic_data",        "country_code, year"),
                ("idx_demographic_indicator",        "demographic_data",        "indicator_id, year"),
                ("idx_settings_category",            "global_settings",         "category"),
            ]:
                cur.execute(f"CREATE INDEX IF NOT EXISTS {idx} ON {tbl}({cols})")

            # File RAG PostgreSQL (rag_reindex_queue, fonction fn_rag_enqueue, déclencheurs rag_trg_*) : retirée le
            # 17/12/2026 (audit fonctionnel, B1.4). Rien ne la lisait depuis la migration vers PostgreSQL ; elle avait
            # atteint 8 millions de lignes. Les restes sont supprimés par _drop_rag_queue(), après ce schéma.

            # ── Tables économiques (Phase 2 — geopol.db → PostgreSQL) ──────────

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_indicators (
                    id           SERIAL PRIMARY KEY,
                    country_code TEXT NOT NULL,
                    indicator_code TEXT NOT NULL,
                    year         INTEGER NOT NULL,
                    value        REAL,
                    source       TEXT,
                    created_at   TIMESTAMP DEFAULT NOW(),
                    UNIQUE(country_code, indicator_code, year)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_alerts (
                    id                     SERIAL PRIMARY KEY,
                    name                   TEXT NOT NULL,
                    description            TEXT,
                    indicator_id           TEXT NOT NULL,
                    indicator_type         TEXT NOT NULL,
                    condition              TEXT NOT NULL,
                    threshold              REAL NOT NULL,
                    threshold_type         TEXT NOT NULL,
                    active                 BOOLEAN DEFAULT TRUE,
                    user_id                INTEGER,
                    email_notification     BOOLEAN DEFAULT TRUE,
                    dashboard_notification BOOLEAN DEFAULT TRUE,
                    created_at             TIMESTAMP DEFAULT NOW(),
                    updated_at             TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS triggered_economic_alerts (
                    id                   SERIAL PRIMARY KEY,
                    alert_id             INTEGER NOT NULL REFERENCES economic_alerts(id),
                    indicator_id         TEXT NOT NULL,
                    indicator_type       TEXT NOT NULL,
                    actual_value         REAL NOT NULL,
                    threshold            REAL NOT NULL,
                    condition            TEXT NOT NULL,
                    triggered_at         TIMESTAMP DEFAULT NOW(),
                    notified             BOOLEAN DEFAULT FALSE,
                    notification_sent_at TIMESTAMP
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_activity_logs (
                    id            SERIAL PRIMARY KEY,
                    activity_type TEXT NOT NULL,
                    data_source   TEXT,
                    status        TEXT,
                    message       TEXT,
                    metadata      TEXT,
                    created_at    TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS gdelt_cache (
                    query_days   INTEGER PRIMARY KEY,
                    events_json  TEXT NOT NULL,
                    events_count INTEGER DEFAULT 0,
                    fetched_at   TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS flux_strategiques_alerts (
                    id              SERIAL PRIMARY KEY,
                    material_code   TEXT,
                    title           TEXT NOT NULL,
                    description     TEXT,
                    severity        TEXT DEFAULT 'warning',
                    category        TEXT DEFAULT 'supply_chain',
                    source          TEXT DEFAULT 'GDELT',
                    region          TEXT DEFAULT 'EU27',
                    score           REAL,
                    metadata        TEXT,
                    created_at      TIMESTAMP DEFAULT NOW(),
                    acknowledged    BOOLEAN DEFAULT FALSE,
                    acknowledged_at TIMESTAMP
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS precomputed_scores (
                    id                      SERIAL PRIMARY KEY,
                    material_code           TEXT NOT NULL,
                    region                  TEXT NOT NULL DEFAULT 'EU27',
                    composite_score         REAL,
                    risk_category           TEXT,
                    concentration_score     REAL,
                    geopolitical_score      REAL,
                    price_volatility_score  REAL,
                    trade_dependency_score  REAL,
                    indicators_json         TEXT,
                    data_sources_used       TEXT,
                    risk_drivers_json       TEXT,
                    recommendations_json    TEXT,
                    analysis_timestamp      TIMESTAMP NOT NULL,
                    expiry_datetime         TIMESTAMP NOT NULL,
                    computation_method      TEXT DEFAULT 'academic',
                    created_at              TIMESTAMP DEFAULT NOW(),
                    updated_at              TIMESTAMP DEFAULT NOW(),
                    UNIQUE(material_code, region, analysis_timestamp)
                )""")

            cur.execute("""
                CREATE OR REPLACE VIEW v_latest_precomputed_scores AS
                SELECT DISTINCT ON (material_code, region)
                    id, material_code, region, composite_score, risk_category,
                    concentration_score, geopolitical_score, price_volatility_score,
                    trade_dependency_score, indicators_json, data_sources_used,
                    risk_drivers_json, recommendations_json,
                    analysis_timestamp, expiry_datetime, computation_method,
                    created_at, updated_at
                FROM precomputed_scores
                ORDER BY material_code, region, analysis_timestamp DESC
            """)

            # ── Tables économiques manquantes (migration 005 SQLite → PostgreSQL) ──
            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_cache (
                    id              SERIAL PRIMARY KEY,
                    cache_key       TEXT UNIQUE NOT NULL,
                    data_source     TEXT NOT NULL,
                    data_type       TEXT NOT NULL,
                    data_value      TEXT NOT NULL,
                    metadata        TEXT,
                    timestamp       TIMESTAMP DEFAULT NOW(),
                    expiry_datetime TIMESTAMP NOT NULL,
                    is_fresh        INTEGER DEFAULT 1,
                    created_at      TIMESTAMP DEFAULT NOW(),
                    updated_at      TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_watchlist (
                    id             SERIAL PRIMARY KEY,
                    symbol         TEXT NOT NULL,
                    name           TEXT NOT NULL,
                    watchlist_type TEXT NOT NULL,
                    data_source    TEXT DEFAULT 'yfinance',
                    enabled        INTEGER DEFAULT 1,
                    display_order  INTEGER DEFAULT 0,
                    created_at     TIMESTAMP DEFAULT NOW(),
                    updated_at     TIMESTAMP DEFAULT NOW(),
                    UNIQUE(symbol, watchlist_type)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_alert_history (
                    id             SERIAL PRIMARY KEY,
                    alert_id       INTEGER NOT NULL,
                    trigger_value  REAL NOT NULL,
                    trigger_context TEXT,
                    email_sent     INTEGER DEFAULT 0,
                    email_status   TEXT,
                    triggered_at   TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_crypto_watchlist (
                    id                      SERIAL PRIMARY KEY,
                    symbol                  TEXT UNIQUE NOT NULL,
                    name                    TEXT NOT NULL,
                    enabled                 INTEGER DEFAULT 1,
                    alert_threshold_percent REAL DEFAULT 5.0,
                    display_order           INTEGER DEFAULT 0,
                    created_at              TIMESTAMP DEFAULT NOW(),
                    updated_at              TIMESTAMP DEFAULT NOW()
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_rag_snapshots (
                    id              SERIAL PRIMARY KEY,
                    snapshot_date   DATE NOT NULL,
                    data_category   TEXT NOT NULL,
                    normalized_data TEXT NOT NULL,
                    data_hash       TEXT,
                    created_at      TIMESTAMP DEFAULT NOW(),
                    UNIQUE(snapshot_date, data_category)
                )""")

            for idx, tbl, cols in [
                ("idx_eco_indicators_country",   "economic_indicators",         "country_code"),
                ("idx_eco_indicators_indicator",  "economic_indicators",         "indicator_code"),
                ("idx_eco_alerts_active",         "economic_alerts",             "active"),
                ("idx_triggered_alerts_alert",    "triggered_economic_alerts",   "alert_id"),
                ("idx_triggered_alerts_at",       "triggered_economic_alerts",   "triggered_at"),
                ("idx_eco_logs_created",          "economic_activity_logs",      "created_at"),
                ("idx_gdelt_cache_days",          "gdelt_cache",                 "query_days"),
                ("idx_flux_alerts_created",       "flux_strategiques_alerts",    "created_at"),
                ("idx_flux_alerts_material",      "flux_strategiques_alerts",    "material_code"),
                ("idx_flux_alerts_severity",      "flux_strategiques_alerts",    "severity"),
                ("idx_precomp_material",          "precomputed_scores",          "material_code"),
                ("idx_precomp_region",            "precomputed_scores",          "region"),
                ("idx_precomp_timestamp",         "precomputed_scores",          "analysis_timestamp"),
                ("idx_precomp_expiry",            "precomputed_scores",          "expiry_datetime"),
                ("idx_eco_cache_key",             "economic_cache",              "cache_key"),
                ("idx_eco_cache_expiry",          "economic_cache",              "expiry_datetime"),
                ("idx_eco_watchlist_enabled",     "economic_watchlist",          "enabled"),
                ("idx_eco_watchlist_type",        "economic_watchlist",          "watchlist_type"),
                ("idx_eco_alert_hist_alert",      "economic_alert_history",      "alert_id"),
                ("idx_eco_alert_hist_at",         "economic_alert_history",      "triggered_at"),
                ("idx_eco_rag_date",              "economic_rag_snapshots",      "snapshot_date"),
                ("idx_eco_rag_category",          "economic_rag_snapshots",      "data_category"),
            ]:
                cur.execute(f"CREATE INDEX IF NOT EXISTS {idx} ON {tbl}({cols})")

            # ── Tables métriques cache économique (créées aussi par CacheManager) ──
            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_cache_metrics (
                    id              SERIAL PRIMARY KEY,
                    cache_source    TEXT NOT NULL,
                    cache_type      TEXT NOT NULL,
                    hits            INTEGER DEFAULT 0,
                    misses          INTEGER DEFAULT 0,
                    sets            INTEGER DEFAULT 0,
                    invalidations   INTEGER DEFAULT 0,
                    avg_response_time_ms  REAL DEFAULT 0,
                    total_response_time_ms REAL DEFAULT 0,
                    request_count   INTEGER DEFAULT 0,
                    total_size_bytes INTEGER DEFAULT 0,
                    entry_count     INTEGER DEFAULT 0,
                    period_start    TIMESTAMP DEFAULT NOW(),
                    period_end      TIMESTAMP DEFAULT NOW(),
                    last_updated    TIMESTAMP DEFAULT NOW(),
                    UNIQUE(cache_source, cache_type, period_start)
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS economic_cache_metrics_daily (
                    id              SERIAL PRIMARY KEY,
                    metric_date     DATE NOT NULL,
                    cache_source    TEXT NOT NULL,
                    cache_type      TEXT NOT NULL,
                    total_hits      INTEGER DEFAULT 0,
                    total_misses    INTEGER DEFAULT 0,
                    total_sets      INTEGER DEFAULT 0,
                    total_invalidations INTEGER DEFAULT 0,
                    hit_rate        REAL DEFAULT 0,
                    avg_response_time_ms REAL DEFAULT 0,
                    total_size_bytes INTEGER DEFAULT 0,
                    entry_count     INTEGER DEFAULT 0,
                    created_at      TIMESTAMP DEFAULT NOW(),
                    UNIQUE(metric_date, cache_source, cache_type)
                )""")

            cur.execute("""
                CREATE OR REPLACE VIEW v_cache_stats_summary AS
                SELECT
                    cache_source,
                    cache_type,
                    SUM(hits) as total_hits,
                    SUM(misses) as total_misses,
                    SUM(sets) as total_sets,
                    SUM(invalidations) as total_invalidations,
                    CASE
                        WHEN SUM(hits + misses) > 0 THEN
                            CAST(SUM(hits) AS REAL) / (SUM(hits) + SUM(misses)) * 100
                        ELSE 0
                    END as hit_rate_percent,
                    AVG(avg_response_time_ms) as avg_response_time_ms,
                    SUM(total_size_bytes) / 1024.0 / 1024.0 as total_size_mb,
                    SUM(entry_count) as total_entries,
                    MAX(last_updated) as last_updated
                FROM economic_cache_metrics
                GROUP BY cache_source, cache_type
            """)

            for idx, tbl, cols in [
                ("idx_cache_metrics_source",  "economic_cache_metrics",       "cache_source"),
                ("idx_cache_metrics_type",    "economic_cache_metrics",       "cache_type"),
                ("idx_cache_metrics_updated", "economic_cache_metrics",       "last_updated"),
                ("idx_cache_metrics_daily_date", "economic_cache_metrics_daily", "metric_date"),
            ]:
                cur.execute(f"CREATE INDEX IF NOT EXISTS {idx} ON {tbl}({cols})")

            # ── Tables utilisateurs (Phase 3 — users.db → PostgreSQL) ─────────
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id            SERIAL PRIMARY KEY,
                    email         TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at    TEXT NOT NULL,
                    is_active     INTEGER NOT NULL DEFAULT 1
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS mailing_subscriptions (
                    id          SERIAL PRIMARY KEY,
                    user_id     INTEGER NOT NULL REFERENCES users(id),
                    sub_alerts  INTEGER NOT NULL DEFAULT 0,
                    sub_weekly  INTEGER NOT NULL DEFAULT 0,
                    updated_at  TEXT NOT NULL
                )""")

            cur.execute("""
                CREATE TABLE IF NOT EXISTS user_alerts (
                    id              SERIAL PRIMARY KEY,
                    user_id         INTEGER NOT NULL REFERENCES users(id),
                    type            TEXT NOT NULL,
                    params_json     TEXT NOT NULL DEFAULT '{}',
                    created_at      TEXT NOT NULL,
                    is_active       INTEGER NOT NULL DEFAULT 1,
                    last_triggered  TEXT
                )""")

            for idx, tbl, cols in [
                ("idx_users_email",          "users",                "email"),
                ("idx_users_active",         "users",                "is_active"),
                ("idx_mail_subs_user",       "mailing_subscriptions", "user_id"),
                ("idx_user_alerts_user",     "user_alerts",          "user_id"),
                ("idx_user_alerts_active",   "user_alerts",          "is_active"),
            ]:
                cur.execute(f"CREATE INDEX IF NOT EXISTS {idx} ON {tbl}({cols})")

            # ── ALTER TABLE supprimé (2026-07-25) ──────────────────────────
            # global_score et source_id sont déjà dans le CREATE TABLE
            # initial (lignes 238-239). Les ALTER prenaient un
            # AccessExclusiveLock à chaque démarrage, provoquant des
            # deadlocks avec les workers RSS concurrents.

            conn.commit()
            logger.info("[PGDB] Schema PostgreSQL initialise")

        except Exception as e:
            conn.rollback()
            logger.error(f"[PGDB] Erreur init schema: {e}")
            raise
        finally:
            conn.close()

        self._drop_rag_queue()
        self.migrate_default_feeds_if_empty()

    # ── CRUD — interface identique à DatabaseManager ──────────────────────────

    def execute_query(self, query: str, params: tuple = ()) -> list:
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(query, params)
            return cur.fetchall()
        finally:
            conn.close()

    def execute_update(self, query: str, params: tuple = ()) -> bool:
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(query, params)
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            logger.error(f"[PGDB] execute_update: {e}")
            return False
        finally:
            conn.close()

    def get_article_count(self) -> int:
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM articles")
            row = cur.fetchone()
            return row[0] if row else 0
        except Exception as e:
            logger.error(f"[PGDB] get_article_count: {e}")
            return 0
        finally:
            conn.close()

    def get_themes(self) -> List[Dict[str, Any]]:
        import json
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, name, keywords, color, description, created_at FROM themes ORDER BY name")
            themes = []
            for row in cur.fetchall():
                try:
                    kw = json.loads(row['keywords']) if row['keywords'] else []
                except Exception:
                    kw = row['keywords'].split(',') if row['keywords'] else []
                themes.append({
                    'id': row['id'], 'name': row['name'], 'keywords': kw,
                    'color': row['color'], 'description': row['description'],
                    'created_at': row['created_at'],
                })
            return themes
        except Exception as e:
            logger.error(f"[PGDB] get_themes: {e}")
            return []
        finally:
            conn.close()

    def get_themes_weighted(self) -> Dict[str, Dict[str, Any]]:
        """Retourne les thèmes avec keywords pondérés depuis theme_keywords_weighted.
        Fallback sur themes.keywords (JSON) si aucun keyword pondéré n'existe."""
        import json
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            # Charger les thèmes de base
            cur.execute("SELECT id, name, color, description FROM themes WHERE active = 1 ORDER BY name")
            themes = {}
            for row in cur.fetchall():
                themes[row['id']] = {
                    'name': row['name'], 'color': row['color'],
                    'description': row['description'], 'keywords': []
                }

            # Charger les keywords pondérés
            cur.execute("""
                SELECT theme_id, keyword, weight, category
                FROM theme_keywords_weighted
                ORDER BY theme_id, weight DESC
            """)
            weighted_count = 0
            for row in cur.fetchall():
                tid = row['theme_id']
                if tid in themes:
                    themes[tid]['keywords'].append({
                        'word': row['keyword'],
                        'weight': row['weight'] or 1.0,
                        'category': row['category'] or 'primary',
                    })
                    weighted_count += 1

            # Fallback : thèmes sans keywords pondérés → lire le JSON blob
            themes_without_kw = [tid for tid, data in themes.items() if not data['keywords']]
            if themes_without_kw:
                cur.execute("SELECT id, keywords FROM themes WHERE active = 1")
                for row in cur.fetchall():
                    tid = row['id']
                    if tid in themes and not themes[tid]['keywords']:
                        try:
                            kw_list = json.loads(row['keywords']) if row['keywords'] else []
                        except Exception:
                            kw_list = []
                        themes[tid]['keywords'] = [
                            {'word': kw, 'weight': 1.0, 'category': 'primary'}
                            for kw in kw_list
                        ]

            # Supprimer les thèmes sans keywords
            themes = {tid: data for tid, data in themes.items() if data['keywords']}
            logger.info(f"[PGDB] {len(themes)} thèmes chargés ({weighted_count} keywords pondérés)")
            return themes
        except Exception as e:
            logger.error(f"[PGDB] get_themes_weighted: {e}")
            return {}
        finally:
            conn.close()

    def get_propagation_count(self) -> int:
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM social_propagation")
            row = cur.fetchone()
            return row[0] if row else 0
        finally:
            conn.close()

    def get_network_count(self) -> int:
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM osome_networks")
            row = cur.fetchone()
            return row[0] if row else 0
        finally:
            conn.close()

    def get_rss_feeds(self, enabled_only: bool = False) -> List[Dict[str, Any]]:
        """Flux RSS configurés, avec leur pays déclaré (`country`, code ISO, None tant qu'il n'est pas renseigné).

        La colonne `country` est ajoutée aux bases existantes par la migration du Politico-Meter : sans elle, le pays
        reste None (absent), et les flux sont rendus quand même."""
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            where = "WHERE enabled = TRUE" if enabled_only else ""
            try:
                cur.execute(f"""
                    SELECT id, url, name, category, quality, language, country,
                           enabled, is_default, created_at, updated_at
                    FROM rss_feeds {where} ORDER BY is_default DESC, name ASC
                """)
            except Exception as e:
                logger.warning(f"[PGDB] get_rss_feeds : pays des flux illisible ({e}) ; pays absents")
                conn.rollback()
                cur.execute(f"""
                    SELECT id, url, name, category, quality, language, NULL AS country,
                           enabled, is_default, created_at, updated_at
                    FROM rss_feeds {where} ORDER BY is_default DESC, name ASC
                """)
            return [{
                'id': r['id'], 'url': r['url'], 'name': r['name'],
                'category': r['category'], 'quality': r['quality'],
                'language': r['language'], 'country': r['country'] or None,
                'enabled': bool(r['enabled']),
                'is_default': bool(r['is_default']),
                'created_at': r['created_at'], 'updated_at': r['updated_at'],
            } for r in cur.fetchall()]
        except Exception as e:
            logger.error(f"[PGDB] get_rss_feeds: {e}")
            return []
        finally:
            conn.close()

    def add_rss_feed(self, url: str, name: str, category: str = 'general',
                     quality: str = 'medium', language: str = 'fr',
                     is_default: bool = False, country: Optional[str] = None) -> Optional[int]:
        conn = psycopg2.connect(self.db_url)
        try:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO rss_feeds (url, name, category, quality, language, is_default, country)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id
            """, (url, name, category, quality, language, is_default, country))
            feed_id = cur.fetchone()[0]
            conn.commit()
            logger.info(f"[PGDB] Flux ajouté: {name}")
            return feed_id
        except psycopg2.errors.UniqueViolation:
            conn.rollback()
            logger.warning(f"[PGDB] Flux déjà existant: {url}")
            return None
        except Exception as e:
            conn.rollback()
            logger.error(f"[PGDB] add_rss_feed: {e}")
            return None
        finally:
            conn.close()

    def update_rss_feed(self, feed_id: int, **kwargs) -> bool:
        allowed = ['url', 'name', 'category', 'quality', 'language', 'country', 'enabled']
        updates, values = [], []
        for field, value in kwargs.items():
            if field in allowed:
                updates.append(f"{field} = %s")
                values.append(value)
        if not updates:
            return False
        updates.append("updated_at = NOW()")
        values.append(feed_id)
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute(f"UPDATE rss_feeds SET {', '.join(updates)} WHERE id = %s", tuple(values))
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            logger.error(f"[PGDB] update_rss_feed: {e}")
            return False
        finally:
            conn.close()

    def delete_rss_feed(self, feed_id: int) -> bool:
        conn = self.get_connection()
        try:
            cur = conn.cursor()
            cur.execute("DELETE FROM rss_feeds WHERE id = %s", (feed_id,))
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            logger.error(f"[PGDB] delete_rss_feed: {e}")
            return False
        finally:
            conn.close()

    def reset_rss_feeds_to_default(self) -> bool:
        try:
            try:
                from Flask.rss_aggregator import RSSAggregator
            except ImportError:
                from rss_aggregator import RSSAggregator
            conn = psycopg2.connect(self.db_url)
            cur  = conn.cursor()
            cur.execute("DELETE FROM rss_feeds")
            aggregator = RSSAggregator()
            for _, fd in aggregator.FEEDS_CATALOG.items():
                cur.execute("""
                    INSERT INTO rss_feeds (url, name, category, quality, language, is_default)
                    VALUES (%s, %s, %s, %s, %s, TRUE)
                    ON CONFLICT (url) DO NOTHING
                """, (fd['url'], fd['name'],
                      fd.get('category','general'), fd.get('quality','medium'),
                      fd.get('language','en')))
            conn.commit()
            conn.close()
            logger.info("[PGDB] Flux RSS réinitialisés")
            return True
        except Exception as e:
            logger.error(f"[PGDB] reset_rss_feeds: {e}")
            return False

    def migrate_default_feeds_if_empty(self) -> None:
        try:
            conn = psycopg2.connect(self.db_url)
            cur  = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM rss_feeds")
            count = cur.fetchone()[0]
            conn.close()
            if count == 0:
                logger.info("[PGDB] rss_feeds vide — migration des flux par défaut")
                self.reset_rss_feeds_to_default()
        except Exception as e:
            logger.error(f"[PGDB] migrate_default_feeds: {e}")
