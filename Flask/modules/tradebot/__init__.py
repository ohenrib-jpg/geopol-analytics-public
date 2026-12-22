"""
Module Trade-Bot P0
Moteur d'intelligence de trading augmente par LLM.
Architecture event-driven : Signal Aggregator -> Context Builder -> Meta Analyst.
Super-admin only.
"""

import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_tradebot(ctx: AppContext) -> AppContext:
    """
    Initialise le module Trade-Bot P0.

    1. Cree le SignalAggregator (veille continue, scores tension)
    2. Cree le ContextBuilder (assemblage dossier JSON)
    3. Cree le MetaAnalyst (convocation LLM)
    4. Enregistre le blueprint (routes API super-admin)
    """
    logger.info("[MODULE] Initialisation module Trade-Bot P0...")

    try:
        from .signal_aggregator import SignalAggregator
        from .context_builder import ContextBuilder
        from .meta_analyst import MetaAnalyst
        from .routes import create_tradebot_blueprint

        aggregator = SignalAggregator()
        context_builder = ContextBuilder()
        meta_analyst = MetaAnalyst(ctx)

        logger.info("[OK] SignalAggregator initialise")
        logger.info("[OK] ContextBuilder initialise")
        logger.info("[OK] MetaAnalyst initialise")

        bp = create_tradebot_blueprint(ctx, aggregator, context_builder, meta_analyst)
        ctx.app.register_blueprint(bp)
        logger.info("[OK] Blueprint tradebot enregistre")
        logger.info("     Routes: /tradebot/api/*")

        ctx.set_component('tradebot_aggregator', aggregator)
        ctx.set_component('tradebot_context_builder', context_builder)
        ctx.set_component('tradebot_meta_analyst', meta_analyst)

        # ── Bug #1 FIX: Enregistrer hybrid_llm_service depuis le contexte global ─────
        hybrid_llm = getattr(ctx, 'hybrid_llm_service', None) or ctx.app.config.get('HYBRID_LLM_SERVICE')
        if hybrid_llm:
            ctx.set_component('hybrid_llm_service', hybrid_llm)
            logger.info("[OK] HybridLLMService enregistre dans le contexte Trade-Bot")
        else:
            logger.warning("[TRADEBOT] HybridLLMService non disponible dans le contexte global")

        ctx.set_component('tradebot_initialized', True)

        # Creer la table PostgreSQL pour l'historique des recommandations
        _ensure_pg_tables(ctx)

        logger.info("[OK] Module Trade-Bot P0 initialise avec succes")
        return ctx

    except Exception as e:
        logger.error("[ERROR] Echec initialisation Trade-Bot: %s", e, exc_info=True)
        ctx.set_component('tradebot_initialized', False)
        return ctx


def _ensure_pg_tables(ctx: AppContext):
    """Cree la table tradebot_recommendations si elle n'existe pas."""
    try:
        db_manager = ctx.get_component('db_manager')
        if not db_manager:
            logger.debug("[TRADEBOT] Pas de db_manager, table PG non creee")
            return

        db_manager.execute_update("""
            CREATE TABLE IF NOT EXISTS tradebot_recommendations (
                id              BIGSERIAL PRIMARY KEY,
                asset_id        VARCHAR(32) NOT NULL,
                action          VARCHAR(16) NOT NULL DEFAULT 'UNKNOWN',
                confidence      REAL,
                tension_score   REAL,
                delta           REAL,
                analysis_text   TEXT,
                recommendation_json JSONB,
                risk_profile    VARCHAR(32) DEFAULT 'moderate',
                model_used      VARCHAR(128),
                decision_path   VARCHAR(16) DEFAULT 'algo',
                ghost_mode      BOOLEAN DEFAULT TRUE,
                created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        # Migrations : ajouter les colonnes si table existait deja
        _migrate_columns = [
            ("decision_path", "VARCHAR(16) DEFAULT 'algo'"),
            ("archiviste_sections_count", "INTEGER DEFAULT 0"),
            ("causal_chains_found", "INTEGER DEFAULT 0"),
            ("rebuttal_applied", "BOOLEAN DEFAULT FALSE"),
            ("confidence_before_rebuttal", "REAL"),
            ("confidence_after_rebuttal", "REAL"),
            ("supporting_evidence", "JSONB"),
            ("contradicting_evidence", "JSONB"),
            # Axe amelioration : semantique confiance + categories WATCH
            ("confidence_status", "VARCHAR(24) DEFAULT 'resolved'"),
            ("watch_reason", "VARCHAR(32)"),
            # Axe 4 : hypotheses contradictoires
            ("net_assessment", "VARCHAR(16)"),
            # Phase V : feedback loop
            ("price_at_recommendation", "REAL"),
            ("price_at_evaluation", "REAL"),
            ("outcome", "VARCHAR(16)"),
            ("outcome_pct_change", "REAL"),
            ("outcome_evaluated_at", "TIMESTAMPTZ"),
            ("causal_chain_ids", "JSONB"),
            # Arbitrage 2026-10-01 : version du moteur + age du prix de reference
            ("engine_version", "VARCHAR(16)"),
            ("price_age_s", "INTEGER"),
            # PR 2 : carnet ('main' publie, 'v2' fantome) + lecture signee du moteur v2
            ("book", "VARCHAR(8) NOT NULL DEFAULT 'main'"),
            ("conviction", "REAL"),
            ("v2_evidence", "JSONB"),
        ]
        _add_missing_columns(db_manager, 'tradebot_recommendations', _migrate_columns)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_rec_asset_time
            ON tradebot_recommendations (asset_id, created_at DESC)
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_rec_action
            ON tradebot_recommendations (action, created_at DESC)
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_rec_outcome
            ON tradebot_recommendations (outcome, created_at DESC)
        """)
        logger.info("[OK] Table tradebot_recommendations prete")

        # ── Table audit_log : tracabilite legale immutable ──────────────
        db_manager.execute_update("""
            CREATE TABLE IF NOT EXISTS tradebot_audit_log (
                id          BIGSERIAL PRIMARY KEY,
                event_type  VARCHAR(32) NOT NULL,
                ticker      VARCHAR(32),
                action      VARCHAR(16),
                detail      JSONB,
                created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_audit_type_time
            ON tradebot_audit_log (event_type, created_at DESC)
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_audit_ticker
            ON tradebot_audit_log (ticker, created_at DESC)
        """)
        logger.info("[OK] Table tradebot_audit_log prete")

        # ── Table decision_episodes : regroupement des evaluations repetees ──
        db_manager.execute_update("""
            CREATE TABLE IF NOT EXISTS tradebot_decision_episodes (
                id              BIGSERIAL PRIMARY KEY,
                asset_id        VARCHAR(32) NOT NULL,
                action          VARCHAR(16) NOT NULL,
                first_seen      TIMESTAMPTZ NOT NULL,
                last_seen       TIMESTAMPTZ NOT NULL,
                n_evaluations   INTEGER DEFAULT 1,
                confidence_first REAL,
                confidence_last  REAL,
                confidence_min   REAL,
                confidence_max   REAL,
                confidence_trend VARCHAR(16) DEFAULT 'stable',
                tension_first   REAL,
                tension_last    REAL,
                watch_reason_dominant VARCHAR(32),
                is_open         BOOLEAN DEFAULT TRUE,
                closed_by_action VARCHAR(16),
                closed_at       TIMESTAMPTZ
            )
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_ep_asset_open
            ON tradebot_decision_episodes (asset_id, is_open)
            WHERE is_open = TRUE
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_ep_last_seen
            ON tradebot_decision_episodes (last_seen DESC)
        """)
        logger.info("[OK] Table tradebot_decision_episodes prete")

        # ── Table portefeuille virtuel (singleton) ─────────────────────────
        db_manager.execute_update("""
            CREATE TABLE IF NOT EXISTS tradebot_portfolio (
                id              BIGSERIAL PRIMARY KEY,
                cash            REAL NOT NULL DEFAULT 100000.0,
                total_value     REAL NOT NULL DEFAULT 100000.0,
                peak_value      REAL NOT NULL DEFAULT 100000.0,
                drawdown_pct    REAL NOT NULL DEFAULT 0.0,
                circuit_breaker BOOLEAN DEFAULT FALSE,
                cb_activated_at TIMESTAMPTZ,
                updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        logger.info("[OK] Table tradebot_portfolio prete")

        # ── Table trades (journal des positions) ───────────────────────────
        db_manager.execute_update("""
            CREATE TABLE IF NOT EXISTS tradebot_trades (
                id              BIGSERIAL PRIMARY KEY,
                asset_id        VARCHAR(32) NOT NULL,
                action          VARCHAR(8) NOT NULL,
                entry_price     REAL NOT NULL,
                quantity        REAL NOT NULL,
                position_value  REAL NOT NULL,
                layer           VARCHAR(16) NOT NULL,
                recommendation_id BIGINT,
                exit_price      REAL,
                exit_reason     VARCHAR(32),
                pnl             REAL,
                pnl_pct         REAL,
                is_open         BOOLEAN DEFAULT TRUE,
                opened_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                closed_at       TIMESTAMPTZ,
                last_mark_price REAL,
                last_mark_at    TIMESTAMPTZ
            )
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_trades_asset_open
            ON tradebot_trades (asset_id, is_open)
            WHERE is_open = TRUE
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_trades_opened
            ON tradebot_trades (opened_at DESC)
        """)
        _add_missing_columns(db_manager, 'tradebot_trades', [
            ("engine_version", "VARCHAR(16)"),
            ("book", "VARCHAR(8) NOT NULL DEFAULT 'main'"),
            # Moteur v2 : stop suiveur et horizon prolongeable
            ("stop_price", "REAL"),
            ("risk_per_unit", "REAL"),
            ("horizon_days", "INTEGER"),
            # Modele de couts (costs.py) : pnl devient le resultat net, pnl_gross le brut
            ("pnl_gross", "REAL"),
            ("fees_paid", "REAL"),
            ("slippage_paid", "REAL"),
            ("borrow_paid", "REAL"),
            ("margin_locked", "REAL"),
            ("cost_model", "VARCHAR(16)"),
            # v2.2 : horizon de base fixe a l'ouverture, au rythme de l'actif (prolongeable jusqu'au double)
            ("horizon_base_days", "INTEGER"),
            # A04 (15/10/2026) : dernier marquage fait sans cours frais (le prix affiche est l'ancien)
            ("mark_stale", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ])
        _add_missing_columns(db_manager, 'tradebot_portfolio', [
            ("max_drawdown_pct", "REAL NOT NULL DEFAULT 0.0"),
            ("book", "VARCHAR(8) NOT NULL DEFAULT 'main'"),
            # Capital memorise a la creation du carnet (TRADEBOT_CAPITAL, 15/10/2026)
            ("initial_capital", "REAL"),
        ])
        from .config import LEGACY_CAPITAL
        db_manager.execute_update(
            "UPDATE tradebot_portfolio SET initial_capital = %s WHERE initial_capital IS NULL", (LEGACY_CAPITAL,))
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_rec_book_time
            ON tradebot_recommendations (book, created_at DESC)
        """)
        logger.info("[OK] Table tradebot_trades prete")

        # Ordres decides marche ferme, executes a l'ouverture de la seance suivante (27/10/2026)
        from .pending_orders import ensure_table as _ensure_pending_orders
        _ensure_pending_orders(db_manager)
        logger.info("[OK] Table tradebot_pending_orders prete")

        _migrate_legacy_rows(db_manager)

        # ── Table fiabilite causale (boucle d'apprentissage P0) ───────────
        db_manager.execute_update("""
            CREATE TABLE IF NOT EXISTS tradebot_causal_reliability (
                chain_id        VARCHAR(128) PRIMARY KEY,
                validations     REAL NOT NULL DEFAULT 1.0,
                invalidations   REAL NOT NULL DEFAULT 1.0,
                reliability     REAL NOT NULL DEFAULT 0.5,
                total_outcomes  INTEGER NOT NULL DEFAULT 0,
                last_outcome    VARCHAR(16),
                updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_causal_rel_reliability
            ON tradebot_causal_reliability (reliability DESC)
        """)
        logger.info("[OK] Table tradebot_causal_reliability prete")

        # ── Archive des lectures brutes du moteur v2 (une ligne par scan) ──
        # Sert la boucle de validation : les appreciations (moteur d'intelligence,
        # moteur analytique v2) sont jugees sur ce qui s'est passe ensuite (§5.7, §5.7b).
        # Valeurs brutes, sans aucun signe suppose ; conservee sans limite de duree.
        db_manager.execute_update("""
            CREATE TABLE IF NOT EXISTS tradebot_v2_observations (
                id              BIGSERIAL PRIMARY KEY,
                observed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                readings        JSONB NOT NULL,
                assets          JSONB NOT NULL
            )
        """)
        db_manager.execute_update("""
            CREATE INDEX IF NOT EXISTS idx_tradebot_v2_obs_time
            ON tradebot_v2_observations (observed_at)
        """)
        logger.info("[OK] Table tradebot_v2_observations prete")

        # ── Livre « secteurs » (protocole sector_rotation_omega.md, 02/12/2026) : son état, une seule ligne ──
        # Registre en valeur propre au livre (sector_live.py) ; la comptabilité des carnets v1 et v2 n'y passe pas
        db_manager.execute_update("""
            CREATE TABLE IF NOT EXISTS tradebot_sector_book (
                id          SMALLINT PRIMARY KEY,
                state       JSONB NOT NULL,
                updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        logger.info("[OK] Table tradebot_sector_book prete")
    except Exception as e:
        logger.warning("[TRADEBOT] Table PG creation failed (non-bloquant): %s", e)


def _add_missing_columns(db_manager, table: str, columns):
    """Ajoute seulement les colonnes absentes.

    Un ALTER TABLE, meme « IF NOT EXISTS », prend un verrou exclusif sur la
    table : on lit d'abord information_schema pour ne rien verrouiller quand
    le schema est deja a jour (cas de tous les redemarrages ordinaires).
    """
    try:
        rows = db_manager.execute_query(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s",
            (table,))
        existing = {(r['column_name'] if isinstance(r, dict) else r[0]) for r in (rows or [])}
    except Exception as e:
        logger.warning("[TRADEBOT] Lecture du schema %s impossible: %s", table, e)
        existing = set()
    for col_name, col_type in columns:
        if col_name in existing:
            continue
        try:
            db_manager.execute_update(
                f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col_name} {col_type}")
        except Exception as e:
            logger.warning("[TRADEBOT] Migration colonne %s.%s echouee: %s", table, col_name, e)


def _migrate_legacy_rows(db_manager):
    """Reprise des donnees anterieures a l'arbitrage du 2026-10-01. Idempotent.

    1. Horodatage : record_recommendation inserait datetime.utcnow() sans fuseau
       dans une colonne TIMESTAMPTZ ; PostgreSQL l'interpretait dans le fuseau de
       la session (Europe/Paris), d'ou des decisions datees 1 a 2 h trop tot.
       On recale ces lignes en meme temps qu'on leur attribue la version
       LEGACY_ENGINE_VERSION : la condition « engine_version IS NULL » garantit
       qu'une ligne n'est recalee qu'une fois, meme si plusieurs processus
       demarrent ensemble (UPDATE concurrents : le second ne voit plus de NULL).
    2. Alias : un meme sous-jacent etait enregistre sous deux noms (BZ=F et
       BRENT...). Decisions, trades et episodes passent au nom canonique ;
       le journal d'audit, trace legale immuable, reste tel quel.
    """
    from .config import ASSET_ALIASES, LEGACY_ENGINE_VERSION
    db_manager.execute_update("""
        UPDATE tradebot_recommendations
        SET created_at = (created_at AT TIME ZONE current_setting('TimeZone')) AT TIME ZONE 'UTC',
            engine_version = %s
        WHERE engine_version IS NULL
    """, (LEGACY_ENGINE_VERSION,))
    db_manager.execute_update(
        "UPDATE tradebot_trades SET engine_version = %s WHERE engine_version IS NULL",
        (LEGACY_ENGINE_VERSION,))

    aliases = list(ASSET_ALIASES.keys())
    if not aliases:
        return
    case = ' '.join('WHEN %s THEN %s' for _ in aliases)
    params = []
    for alias in aliases:
        params.extend([alias, ASSET_ALIASES[alias]])
    for table in ('tradebot_recommendations', 'tradebot_trades', 'tradebot_decision_episodes'):
        # Bandit B608 : nom de table pris dans le tuple fixe ci-dessus, valeurs en parametres
        sql = f"UPDATE {table} SET asset_id = CASE asset_id {case} ELSE asset_id END WHERE asset_id = ANY(%s)"  # nosec B608
        db_manager.execute_update(sql, tuple(params) + (aliases,))
