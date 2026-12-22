"""
Taches Celery Maslow Souverain — calcul pyramide sociale par pays.
Lit les caches Redis existants (pre-calcules par les autres taches),
calcule les 5 niveaux + effet ciseau + velocite + prediction cascade.
"""

import json
import logging
from datetime import datetime, timezone, date, timedelta
from functools import wraps

from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_set, redis_get, redis_conn

logger = logging.getLogger(__name__)


# ── Dedup (copie du pattern scheduled_tasks) ──────────────────────────────

def _task_dedup(lock_ttl=300):
    """Skip si instance identique en cours (verrou Redis)."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            lock_key = f"celery:lock:{fn.__name__}"
            _redis = None
            acquired = True
            try:
                _redis = redis_conn()
                if _redis:
                    acquired = _redis.set(lock_key, '1', nx=True, ex=lock_ttl)
                    if not acquired:
                        logger.debug("[DEDUP] Skip %s", fn.__name__)
                        return {'success': True, 'skipped': True, 'reason': 'dedup'}
            except Exception:
                _redis = None
            try:
                return fn(*args, **kwargs)
            finally:
                if _redis and acquired:
                    try:
                        _redis.delete(lock_key)
                    except Exception:
                        pass
        return wrapper
    return decorator


# ── App Flask cache ───────────────────────────────────────────────────────

_cached_app = None


def _get_app():
    """Cree/recupere l'app Flask (cache par worker)."""
    global _cached_app
    if _cached_app is not None:
        return _cached_app
    try:
        from flask import current_app
        return current_app._get_current_object()
    except RuntimeError:
        pass
    import os
    from Flask.app_factory import create_app
    worker_type = os.environ.get('CELERY_WORKER_TYPE')
    _cached_app = create_app(worker_type=worker_type)
    logger.info(f"[CELERY] App Flask créée (profil={worker_type or 'full'})")
    return _cached_app


# ── Constantes Redis ──────────────────────────────────────────────────────

_REDIS_KEYS_TO_FETCH = [
    # ── FR sources ──
    'economic:icr:FR:signals',        # L1 ICR + L1 fuel (energy component)
    'flux:prices:yf:all_materials',   # L1 food index
    'economic:imf:weo_snapshot',      # L5 trade balance
    'economic:bis:property_prices',   # L2 property + L4 gini fallback
    'economic:bis:credit_total',      # L2 credit total (FR + US)
    'economic:bis:credit_gap',        # L4 credit gap (FR + US)
    'maslow:fr:social_sentiment',     # L3 sentiment (bridge)
    'flux:macro:gdelt:risk',          # L3 GDELT tone (bridge)
    'maslow:fr:rss_social',           # L3 cohesion (bridge)
    'flux:prices:yf:all_indices',     # L5 CAC40 / S&P500
    # Phase 2B — connecteurs externes FR
    'maslow:fr:dares',                # L2 chomage DARES (1x/sem)
    'maslow:fr:dvf',                  # L2 accessibilite DVF (1x/sem, si API accessible)
    'maslow:fr:etat_civil',           # L3 nuptialite + natalite INSEE (1x/sem)
    # ── US sources (FRED) ──
    'economic:icr:US:signals',        # L1/L2 ICR US
    'flux:macro:fred:snapshot',       # L1 UNRATE
    'flux:macro:fred:consumer',       # L1 UMCSENT + L3 UMCSENT
    'flux:macro:fred:housing',        # L2 Case-Shiller
    'flux:macro:fred:labor_debt',     # L2/L4/L5 dette publique % PIB
    'flux:macro:fred:credit',         # L4 credit revolving
    'flux:macro:fred:trade',          # L5 balance commerciale
    'maslow:us:social_sentiment',     # L3 sentiment US (bridge social)
    # ── JP sources (BOJ) ──
    'economic:boj:snapshot',          # L1 policy_rate, L2 neer/reer, L4 usdjpy/reer
    'economic:boj:tankan',            # L1 mfg_di + L3 non_mfg_di
    'economic:boj:bop',               # L2/L5 current_account
    'economic:boj:money_stock',       # L2 m2_yoy
    'economic:boj:ppi',               # L1/L4 ppi yoy
    # ── DE sources ──
    'economic:icr:DE:signals',        # L1/L2 ICR DE
    'maslow:de:social_sentiment',     # L3 sentiment DE (bridge social)
    # ── CN sources ──
    'economic:icr:CN:signals',        # L1/L2 ICR CN
    'maslow:cn:social_sentiment',     # L3 sentiment CN (bridge social)
]

_REDIS_TTL = 86400  # 24h
_HISTORY_MAX = 52   # semaines


# ── Tache principale ──────────────────────────────────────────────────────

@celery_app.task(
    name='geopol.maslow.compute_pyramid',
    bind=True,
    time_limit=900,
    soft_time_limit=840,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=600)
def compute_pyramid(self, country='FR'):
    """
    Tache quotidienne : calcule les 5 niveaux Maslow + ciseau + cascade.
    Lit uniquement les caches Redis existants (aucun appel API externe).
    Ecrit dans Redis + PostgreSQL.
    """
    logger.info("[MASLOW] compute_pyramid(%s) START", country)

    from Flask.modules.maslow.engine import MaslowEngine
    from Flask.modules.maslow.config import HISTORY_MAX_WEEKS

    # 1. Collecter toutes les sources depuis Redis
    redis_data = {}
    for key in _REDIS_KEYS_TO_FETCH:
        data = redis_get(key)
        if data:
            redis_data[key] = data

    n_sources = len(redis_data)
    logger.info("[MASLOW] %d/%d sources Redis disponibles", n_sources, len(_REDIS_KEYS_TO_FETCH))

    if n_sources == 0:
        logger.warning("[MASLOW] Aucune source Redis — skip")
        return {'success': False, 'error': 'no_redis_data'}

    # 2. Calculer les niveaux
    engine = MaslowEngine(country=country)
    result = engine.compute_all_levels(redis_data)

    # 3. Historique : lire, calculer velocite, append
    history_key = f'maslow:{country.lower()}:history'
    history = redis_get(history_key) or []

    if result['gap'] is not None:
        gap_velocity = engine.compute_gap_velocity(result['gap'], history)
        result['gap_velocity'] = gap_velocity
        result['tension'] = engine.classify_tension(result['gap'], gap_velocity)

    # Prediction cascade
    history_with_levels = []
    for h in history:
        history_with_levels.append(h)
    if result['levels'].get(1, {}).get('score') is not None:
        cascade_risk = engine.compute_cascade_risk(history_with_levels)
        result['cascade_risk'] = cascade_risk

    # 4. Stocker dans Redis
    # Pyramide complete
    redis_set(f'maslow:{country.lower()}:pyramid', result, ttl=_REDIS_TTL)

    # Niveaux individuels
    for n in range(1, 6):
        level_data = result['levels'].get(n, {})
        redis_set(f'maslow:{country.lower()}:level_{n}', level_data, ttl=_REDIS_TTL)

    # Historique (append + trim)
    today_str = date.today().isoformat()
    history_entry = {
        'date': today_str,
        'level_1': result['levels'].get(1, {}).get('score'),
        'level_2': result['levels'].get(2, {}).get('score'),
        'level_3': result['levels'].get(3, {}).get('score'),
        'level_4': result['levels'].get(4, {}).get('score'),
        'level_5': result['levels'].get(5, {}).get('score'),
        'gap': result['gap'],
        'gap_velocity': result['gap_velocity'],
        'tension': result['tension'],
    }

    # Eviter les doublons pour le meme jour
    if history and history[0].get('date') == today_str:
        history[0] = history_entry
    else:
        history.insert(0, history_entry)

    # Trim
    history = history[:_HISTORY_MAX]
    redis_set(history_key, history)  # pas de TTL, persistant

    # 5. PostgreSQL snapshot
    _store_pg_snapshot(country, result)

    # Resume
    scores = {n: result['levels'].get(n, {}).get('score') for n in range(1, 6)}
    logger.info(
        "[MASLOW] %s OK — L1=%s L2=%s L3=%s L4=%s L5=%s gap=%s tension=%s",
        country, scores[1], scores[2], scores[3], scores[4], scores[5],
        result['gap'], result['tension'],
    )

    return {
        'success': True,
        'country': country,
        'scores': scores,
        'gap': result['gap'],
        'tension': result['tension'],
        'sources_available': n_sources,
    }


def _store_pg_snapshot(country: str, result: dict):
    """Insere le snapshot quotidien dans PostgreSQL."""
    try:
        app = _get_app()
        with app.app_context():
            pg = app.config.get('db_manager')
            if pg and getattr(pg, 'db_path', 'x') is None:
                today = date.today().isoformat()
                levels = result.get('levels', {})
                conn = pg.get_connection()
                conn.execute(
                    """
                    INSERT INTO maslow_snapshots
                        (country, snapshot_date, level_1, level_2, level_3, level_4, level_5,
                         gap, gap_velocity, tension_status, raw_components)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (country, snapshot_date) DO UPDATE SET
                        level_1 = EXCLUDED.level_1,
                        level_2 = EXCLUDED.level_2,
                        level_3 = EXCLUDED.level_3,
                        level_4 = EXCLUDED.level_4,
                        level_5 = EXCLUDED.level_5,
                        gap = EXCLUDED.gap,
                        gap_velocity = EXCLUDED.gap_velocity,
                        tension_status = EXCLUDED.tension_status,
                        raw_components = EXCLUDED.raw_components
                    """,
                    (
                        country, today,
                        levels.get(1, {}).get('score'),
                        levels.get(2, {}).get('score'),
                        levels.get(3, {}).get('score'),
                        levels.get(4, {}).get('score'),
                        levels.get(5, {}).get('score'),
                        result.get('gap'),
                        result.get('gap_velocity'),
                        result.get('tension'),
                        json.dumps(result.get('levels', {}), default=str),
                    )
                )
                conn.commit()
                logger.debug("[MASLOW] PostgreSQL snapshot stored for %s", country)
    except Exception as e:
        logger.warning("[MASLOW] PostgreSQL snapshot error: %s", e)


# ── Bridge taches — alimentent les cles Redis pour L3 ────────────────────

@celery_app.task(
    name='geopol.maslow.compute_social_bridge',
    bind=True,
    time_limit=900,
    soft_time_limit=840,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=300)
def compute_social_bridge(self):
    """
    Bridge sentiment social : agrege sentiment_score depuis social_posts (SQLite).
    Ecrit maslow:fr:social_sentiment (TTL 4h).
    """
    logger.info("[MASLOW] compute_social_bridge START")
    app = _get_app()
    with app.app_context():
        try:
            pg = app.config.get('db_manager')
            if not pg:
                return {'success': False, 'error': 'no_db_manager'}
            conn = pg.get_connection()
            cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
            cursor = conn.execute(
                """SELECT AVG(sentiment_score) as avg_s, COUNT(*) as n
                   FROM social_posts
                   WHERE pub_date > %s AND sentiment_score IS NOT NULL
                   AND sentiment_score != 0.0""",
                (cutoff,)
            )
            row = cursor.fetchone()

            avg_sentiment = float(row[0]) if row and row[0] is not None else None
            n_posts = int(row[1]) if row else 0

            if avg_sentiment is None:
                logger.warning("[MASLOW] social_bridge: aucun post avec sentiment")
                return {'success': False, 'error': 'no_sentiment_data'}

            result = {
                'avg_sentiment': round(avg_sentiment, 4),
                'n_posts': n_posts,
                'computed_at': datetime.now(timezone.utc).isoformat(),
            }
            redis_set('maslow:fr:social_sentiment', result, ttl=14400)
            logger.info("[MASLOW] social_bridge OK — avg=%.4f n=%d", avg_sentiment, n_posts)
            return {'success': True, 'avg_sentiment': avg_sentiment, 'n_posts': n_posts}
        except Exception as e:
            logger.warning("[MASLOW] social_bridge error: %s", e)
            return {'success': False, 'error': str(e)}


@celery_app.task(
    name='geopol.maslow.compute_social_bridge_us',
    bind=True,
    time_limit=900,
    soft_time_limit=840,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=300)
def compute_social_bridge_us(self):
    """
    Bridge sentiment social US : agrege sentiment depuis Reddit, Bluesky, Gab, YouTube.
    Ecrit maslow:us:social_sentiment (TTL 4h).
    """
    logger.info("[MASLOW] compute_social_bridge_us START")
    app = _get_app()
    with app.app_context():
        try:
            pg = app.config.get('db_manager')
            if not pg:
                return {'success': False, 'error': 'no_db_manager'}
            conn = pg.get_connection()
            cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
            # Sources US : Reddit, Bluesky, Gab, YouTube
            cursor = conn.execute(
                """SELECT AVG(sentiment_score) as avg_s, COUNT(*) as n
                   FROM social_posts
                   WHERE pub_date > %s AND sentiment_score IS NOT NULL
                   AND sentiment_score != 0.0
                   AND source_type IN ('reddit', 'bluesky', 'gab', 'youtube')""",
                (cutoff,)
            )
            row = cursor.fetchone()

            avg_sentiment = float(row[0]) if row and row[0] is not None else None
            n_posts = int(row[1]) if row else 0

            if avg_sentiment is None or n_posts < 5:
                logger.warning("[MASLOW] social_bridge_us: %d posts, sentiment insuffisant", n_posts)
                return {'success': False, 'error': 'insufficient_data', 'n_posts': n_posts}

            result = {
                'avg_sentiment': round(avg_sentiment, 4),
                'n_posts': n_posts,
                'computed_at': datetime.now(timezone.utc).isoformat(),
            }
            redis_set('maslow:us:social_sentiment', result, ttl=14400)
            logger.info("[MASLOW] social_bridge_us OK — avg=%.4f n=%d", avg_sentiment, n_posts)
            return {'success': True, 'avg_sentiment': avg_sentiment, 'n_posts': n_posts}
        except Exception as e:
            logger.warning("[MASLOW] social_bridge_us error: %s", e)
            return {'success': False, 'error': str(e)}


@celery_app.task(
    name='geopol.maslow.compute_gdelt_macro_bridge',
    bind=True,
    time_limit=900,
    soft_time_limit=840,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=300)
def compute_gdelt_macro_bridge(self, store=None):
    """
    Bridge GDELT macro : publie `flux:macro:gdelt:risk` (ton moyen, ton par pays, score de risque moyen des matériaux).

    Le ton vient des fichiers d'événements ouverts du module Relations (`relations.tone.open_files_tone`) : l'API de documents
    n'en porte pas, et le ton « 0.0 par défaut » des articles alimentait ce flux (donc les entrées `gdelt_tone_*` de Maslow).
    `by_country` donne à chaque pays son propre ton. Sans ton mesuré (aucun jour valide, base inaccessible), rien n'est écrit :
    la clé existante expire, les lecteurs la lisent absente.
    """
    logger.info("[MASLOW] compute_gdelt_macro_bridge START")
    try:
        from Flask.fluxStrategiques.materials import STRATEGIC_MATERIALS
        from Flask.fluxStrategiques.gdelt_severity import measured_score
        from Flask.modules.relations.daily_store import PgDailyStore
        from Flask.modules.relations.tone import open_files_tone
    except ImportError:
        logger.warning("[MASLOW] gdelt_bridge: import failed")
        return {'success': False, 'error': 'import_failed'}

    tone = open_files_tone(store or PgDailyStore())
    if not tone.get('success') or tone.get('avg_tone') is None:
        reason = tone.get('error') or tone.get('reason') or 'ton absent'
        logger.warning("[MASLOW] gdelt_bridge: aucun ton mesuré (%s)", reason)
        return {'success': False, 'error': 'no_gdelt_tone', 'reason': reason}

    risk_scores = []
    for code in STRATEGIC_MATERIALS:
        data = redis_get(f'flux:gdelt:risk:{code}')
        risk = measured_score(data) if isinstance(data, dict) else None      # score mesuré uniquement (sinon absent)
        if risk is not None:
            risk_scores.append(risk)

    macro_result = {
        'avg_tone': round(tone['avg_tone'], 2),
        'by_country': {c: {'avg_tone': round(v['avg_tone'], 2), 'n_events': v['n_events']}
                       for c, v in tone['by_country'].items()},
        'n_events': tone['n_events'],
        'days_used': tone['days_used'],
        'days_expected': tone['days_expected'],
        'window': tone['window'],
        'tone_source': tone['source'],
        'avg_risk_score': round(sum(risk_scores) / len(risk_scores), 1) if risk_scores else None,
        'n_materials_scored': len(risk_scores),
        'computed_at': datetime.now(timezone.utc).isoformat(),
    }
    # 14 h : le pont tourne à 8 h 30 et 20 h 30 (12 h d'écart) ; avec 8 h la clé manquait 4 h sur 12 pour le stress composite, qui lit Redis seul
    redis_set('flux:macro:gdelt:risk', macro_result, ttl=50400)
    logger.info("[MASLOW] gdelt_bridge OK — tone=%.2f (%d événements, %d jours)", macro_result['avg_tone'],
                macro_result['n_events'], macro_result['days_used'])
    return {'success': True, **macro_result}


@celery_app.task(
    name='geopol.maslow.compute_rss_cohesion_bridge',
    bind=True,
    time_limit=900,
    soft_time_limit=840,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=300)
def compute_rss_cohesion_bridge(self):
    """
    Bridge cohesion RSS : ratio keywords solidarite vs conflit dans social_posts.
    Ecrit maslow:fr:rss_social (TTL 24h).
    """
    logger.info("[MASLOW] compute_rss_cohesion_bridge START")
    app = _get_app()
    with app.app_context():
        try:
            pg = app.config.get('db_manager')
            if not pg:
                return {'success': False, 'error': 'no_db_manager'}
            conn = pg.get_connection()
            cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
            cursor = conn.execute(
                """SELECT title, content, sentiment_score FROM social_posts
                   WHERE pub_date > %s ORDER BY pub_date DESC LIMIT 500""",
                (cutoff,)
            )
            rows = cursor.fetchall()

            if not rows:
                logger.warning("[MASLOW] rss_cohesion: aucun article recent")
                return {'success': False, 'error': 'no_data'}

            CONFLICT_KW = [
                'greve', 'grève', 'manifestation', 'emeute', 'émeute', 'violence',
                'tension', 'conflit', 'crise', 'fracture', 'division', 'inegalite',
                'inégalité', 'contestation', 'blocage', 'affrontement',
            ]
            COHESION_KW = [
                'solidarite', 'solidarité', 'entraide', 'benevole', 'bénévole',
                'communaute', 'communauté', 'lien', 'cohesion', 'cohésion',
                'partage', 'union', 'fraternite', 'fraternité', 'collectif',
                'cooperation', 'coopération',
            ]

            conflict_hits = 0
            cohesion_hits = 0
            for row in rows:
                text = ((row[0] or '') + ' ' + (row[1] or '')).lower()
                if any(k in text for k in CONFLICT_KW):
                    conflict_hits += 1
                if any(k in text for k in COHESION_KW):
                    cohesion_hits += 1

            n = len(rows)
            cohesion_ratio = cohesion_hits / n
            conflict_ratio = conflict_hits / n
            cohesion_score = max(0.0, min(100.0,
                50.0 + (cohesion_ratio - conflict_ratio) * 200.0
            ))

            result = {
                'cohesion_score': round(cohesion_score, 1),
                'n_articles': n,
                'cohesion_hits': cohesion_hits,
                'conflict_hits': conflict_hits,
                'computed_at': datetime.now(timezone.utc).isoformat(),
            }
            redis_set('maslow:fr:rss_social', result, ttl=86400)
            logger.info(
                "[MASLOW] rss_cohesion OK — score=%.1f cohesion=%d conflict=%d n=%d",
                cohesion_score, cohesion_hits, conflict_hits, n,
            )
            return {'success': True, 'cohesion_score': cohesion_score}
        except Exception as e:
            logger.warning("[MASLOW] rss_cohesion error: %s", e)
            return {'success': False, 'error': str(e)}


# ── Phase 2B — Taches fetch connecteurs externes ────────────────────────

@celery_app.task(
    name='geopol.maslow.fetch_dares_chomage',
    bind=True,
    time_limit=600,
    soft_time_limit=540,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=300)
def fetch_dares_chomage(self):
    """Fetch chomage national cat. ABC depuis DARES Open Data."""
    logger.info("[MASLOW] fetch_dares_chomage START")
    try:
        from Flask.modules.maslow.connectors.dares_connector import DARESConnector
        connector = DARESConnector()
        data = connector.get_chomage_national()
        if not data:
            return {'success': False, 'error': 'no_data'}
        data['computed_at'] = datetime.now(timezone.utc).isoformat()
        redis_set('maslow:fr:dares', data, ttl=604800)  # 7 jours
        logger.info("[MASLOW] dares_chomage OK — value=%s date=%s", data['value'], data['date'])
        return {'success': True, **data}
    except Exception as e:
        logger.warning("[MASLOW] dares_chomage error: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='geopol.maslow.fetch_melodi_etat_civil',
    bind=True,
    time_limit=600,
    soft_time_limit=540,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=300)
def fetch_melodi_etat_civil(self):
    """Fetch nuptialite + natalite depuis INSEE Melodi (fallback valeurs 2023)."""
    logger.info("[MASLOW] fetch_melodi_etat_civil START")
    try:
        from Flask.modules.maslow.connectors.insee_melodi import INSEEMelodiConnector
        connector = INSEEMelodiConnector()
        data = connector.get_etat_civil()
        if not data:
            return {'success': False, 'error': 'no_data'}
        data['computed_at'] = datetime.now(timezone.utc).isoformat()
        redis_set('maslow:fr:etat_civil', data, ttl=2592000)  # 30 jours
        logger.info(
            "[MASLOW] etat_civil OK — marriages=%.1f births=%.1f source=%s",
            data.get('marriages_rate', 0), data.get('births_rate', 0), data.get('source'),
        )
        return {'success': True, **data}
    except Exception as e:
        logger.warning("[MASLOW] etat_civil error: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='geopol.maslow.fetch_dvf_affordability',
    bind=True,
    time_limit=600,
    soft_time_limit=540,
    queue='data',
    max_retries=0,
)
@_task_dedup(lock_ttl=300)
def fetch_dvf_affordability(self):
    """Fetch accessibilite immobiliere depuis DVF Cerema (graceful si 403)."""
    logger.info("[MASLOW] fetch_dvf_affordability START")
    try:
        from Flask.modules.maslow.connectors.dvf_cerema import DVFCeremaConnector
        connector = DVFCeremaConnector()
        data = connector.get_affordability()
        if not data:
            logger.info("[MASLOW] dvf_affordability: API inaccessible, skip")
            return {'success': False, 'error': 'api_unavailable'}
        data['computed_at'] = datetime.now(timezone.utc).isoformat()
        redis_set('maslow:fr:dvf', data, ttl=604800)  # 7 jours
        logger.info(
            "[MASLOW] dvf_affordability OK — score=%.1f median=%s source=%s",
            data.get('affordability_score', 0), data.get('median_price_sqm'), data.get('source'),
        )
        return {'success': True, **data}
    except Exception as e:
        logger.warning("[MASLOW] dvf_affordability error: %s", e)
        return {'success': False, 'error': str(e)}
