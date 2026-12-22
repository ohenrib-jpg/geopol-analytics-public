"""
Flask/tasks/pattern_tasks.py
Taches Celery pour le Causal Pattern Engine.
Phase 1 : record_causal_snapshot (declenchee par omega_sweep)
Phase 2 : check_causal_outcomes (Beat /6h)
"""

import json
import logging
from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_conn, redis_get

logger = logging.getLogger(__name__)


_cached_app = None


def _get_app():
    """Crée/récupère l'app Flask — cached par worker process."""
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


def _field(data, dotted):
    """Valeur au chemin « a.b.c » d'un dict publié ; None si un maillon manque (v1 : chemin lu comme une clé)."""
    for part in dotted.split('.'):
        if not isinstance(data, dict):
            return None
        data = data.get(part)
    return data


def _fetched_at():
    """Horodatage UTC de la lecture, publié avec la valeur (provenance du moteur de motifs)."""
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


# Tâches quotidiennes : la valeur doit durer jusqu'au passage suivant (avant : 2 h de vie, absente 22 h sur 24)
_DAILY_TTL = 93600      # 26 h


def _archive_store():
    from Flask.modules.archive.store import PgArchiveStore
    return PgArchiveStore()


def _evaluate_triggers(r):
    """
    Evalue les conditions de declenchement.
    Retourne la liste des triggers actifs [(name, detail), ...].
    """
    from Flask.modules.pattern_engine.models import TRIGGER_CONDITIONS

    active = []
    for tc in TRIGGER_CONDITIONS:
        try:
            raw = r.get(tc['redis_key'])
            if not raw:
                continue
            data = json.loads(raw) if isinstance(raw, str) else raw
            if not isinstance(data, dict):
                continue

            value = _field(data, tc['field'])
            if value is None:
                continue

            op = tc['op']
            threshold = tc['threshold']

            triggered = False
            if op == 'gt':
                triggered = float(value) > float(threshold)
            elif op == 'lt':
                triggered = float(value) < float(threshold)
            elif op == 'eq':
                triggered = str(value) == str(threshold)
            elif op == 'escalation':
                prev = r.get(tc.get('prev_key', ''))
                if not prev:
                    continue            # niveau précédent inconnu : pas d'escalade constatable (v1 : « STABLE »)
                if isinstance(prev, bytes):
                    prev = prev.decode()
                levels = ['STABLE', 'ELEVATED', 'HIGH', 'CRITICAL']
                try:
                    triggered = (
                        str(value) == str(threshold) and
                        levels.index(str(value)) > levels.index(prev)
                    )
                except ValueError:
                    pass

            if triggered:
                active.append((
                    tc['name'],
                    {
                        'source': tc['redis_key'],
                        'field': tc['field'],
                        'threshold': threshold,
                        'actual_value': value,
                        'description': tc['description'],
                    }
                ))
        except Exception as e:
            logger.debug("[PATTERN_ENGINE] trigger eval %s: %s", tc.get('name'), e)

    return active


@celery_app.task(
    name='Flask.tasks.pattern_tasks.record_causal_snapshot',
    time_limit=600,
    soft_time_limit=540,
)
def record_causal_snapshot():
    """
    Evalue les triggers et enregistre un snapshot si conditions remplies.
    Anti-flood : verrou Redis 4h entre deux snapshots.
    """
    from Flask.modules.pattern_engine.models import SNAPSHOT_COOLDOWN, REDIS_SNAPSHOT_LOCK

    r = redis_conn()
    if not r:
        logger.warning("[PATTERN_ENGINE] Redis indisponible — skip snapshot")
        return {'success': False, 'reason': 'no_redis'}

    # Anti-flood check
    lock_exists = r.get(REDIS_SNAPSHOT_LOCK)
    if lock_exists:
        logger.debug("[PATTERN_ENGINE] Cooldown actif — skip snapshot")
        return {'success': True, 'skipped': True, 'reason': 'cooldown'}

    # Evaluer les triggers
    triggers = _evaluate_triggers(r)
    if not triggers:
        return {'success': True, 'skipped': True, 'reason': 'no_trigger'}

    # Poser le verrou anti-flood
    r.set(REDIS_SNAPSHOT_LOCK, '1', ex=SNAPSHOT_COOLDOWN)

    # Enregistrer le snapshot
    trigger_name = triggers[0][0]  # premier trigger (prioritaire)
    trigger_detail = {
        'primary': triggers[0][1],
        'all_triggers': [t[0] for t in triggers],
        'trigger_count': len(triggers),
    }

    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.pattern_engine.snapshot_recorder import record_snapshot
            from Flask.database_pg import PostgresDatabaseManager
            import os
            db_url = os.environ.get('DATABASE_URL')
            if not db_url:
                logger.warning("[PATTERN_ENGINE] DATABASE_URL absent — skip snapshot")
                r.delete(REDIS_SNAPSHOT_LOCK)
                return {'success': False, 'reason': 'no_db'}

            db_manager = PostgresDatabaseManager(db_url)
            snapshot_id = record_snapshot(r, db_manager, trigger_name, trigger_detail, archive=_archive_store())

            if snapshot_id:
                logger.info(
                    "[PATTERN_ENGINE] Snapshot %s — triggers: %s",
                    snapshot_id, [t[0] for t in triggers],
                )
                return {
                    'success': True,
                    'snapshot_id': snapshot_id,
                    'triggers': [t[0] for t in triggers],
                }
            else:
                r.delete(REDIS_SNAPSHOT_LOCK)
                return {'success': False, 'reason': 'record_failed'}

    except Exception as e:
        logger.error("[PATTERN_ENGINE] record_causal_snapshot error: %s", e)
        try:
            r.delete(REDIS_SNAPSHOT_LOCK)
        except Exception:
            pass
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.check_causal_outcomes',
    time_limit=600,
    soft_time_limit=540,
)
def check_causal_outcomes():
    """
    Beat /6h : verifie les outcomes pour les snapshots pending
    dont un horizon (T+7/14/30) est echu, puis valide les chaines causales.
    """
    r = redis_conn()
    if not r:
        return {'success': False, 'reason': 'no_redis'}

    try:
        app = _get_app()
        with app.app_context():
            from Flask.database_pg import PostgresDatabaseManager
            import os
            db_url = os.environ.get('DATABASE_URL')
            if not db_url:
                return {'success': False, 'reason': 'no_db'}

            db_manager = PostgresDatabaseManager(db_url)

            from Flask.modules.pattern_engine.outcome_tracker import check_outcomes
            outcomes = check_outcomes(r, db_manager)

            from Flask.modules.pattern_engine.chain_validator import validate_outcomes
            chains = validate_outcomes(db_manager)

            # Cache les chaînes récentes dans Redis pour le RAG Indexer — chaînes v2 seulement : les héritées
            # reposent sur des lectures fausses et ne doivent plus nourrir les contextes LLM
            try:
                from Flask.modules.pattern_engine.models import ENGINE_VERSION
                conn = db_manager.get_connection()
                recent_chains = conn.execute("""
                    SELECT chain_id, pattern_type, confidence, horizon_days,
                           conditions_summary, outcome_summary, narrative, created_at
                    FROM validated_chains
                    WHERE engine_version = %s
                    ORDER BY created_at DESC LIMIT 30
                """, (ENGINE_VERSION,)).fetchall()
                chains_list = []
                for row in recent_chains:
                    chains_list.append({
                        'chain_id': row[0], 'pattern_type': row[1],
                        'confidence': row[2], 'horizon_days': row[3],
                        'conditions_summary': row[4], 'outcome_summary': row[5],
                        'narrative': row[6] or '',
                        'created_at': str(row[7]) if row[7] else '',
                    })
                if chains_list:
                    r.set('pattern:validated_chains:recent',
                          json.dumps(chains_list), ex=43200)  # TTL 12h
                else:
                    r.delete('pattern:validated_chains:recent')     # plus de liste héritée servie au RAG
            except Exception as cache_err:
                logger.debug("[PATTERN_ENGINE] chains cache: %s", cache_err)

            logger.info(
                "[PATTERN_ENGINE] check_causal_outcomes: %d outcomes, %d chains",
                outcomes, chains,
            )
            return {
                'success': True,
                'outcomes_recorded': outcomes,
                'chains_created': chains,
            }

    except Exception as e:
        logger.error("[PATTERN_ENGINE] check_causal_outcomes error: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.refresh_market_analogues',
    time_limit=1800,
    soft_time_limit=1740,
)
def refresh_market_analogues(evaluate=None):
    """P1 phase 2 : bibliothèque des séances depuis 1998 (espace de marché, archive des prix), analogues de la situation
    du jour, et évaluation glissante le dimanche. Beat : chaque jour à 2 h 10, après l'archive des cours de 0 h 50 ;
    le dimanche à 5 h 10 (évaluation, après la resynchronisation complète de 3 h 20). Lu par personne : injection
    suspendue jusqu'à preuve."""
    try:
        from Flask.modules.pattern_engine.analogues_runner import run_and_publish
        report = run_and_publish(evaluate=evaluate)
        logger.info("[PATTERN_ENGINE] analogues : %s, bibliothèque %s, évaluation %s, %s s%s",
                    report.get('status'), report.get('library'), report.get('evaluated'), report.get('seconds'),
                    f" — {report['error']}" if report.get('error') else '')
        return report
    except Exception as e:
        logger.error("[PATTERN_ENGINE] refresh_market_analogues error: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.rebuild_pattern_templates',
    time_limit=600,
    soft_time_limit=540,
)
def rebuild_pattern_templates():
    """Beat /24h : reconstruit les templates a partir des validated_chains."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.database_pg import PostgresDatabaseManager
            import os
            db_url = os.environ.get('DATABASE_URL')
            if not db_url:
                return {'success': False, 'reason': 'no_db'}

            db_manager = PostgresDatabaseManager(db_url)

            from Flask.modules.pattern_engine.template_builder import rebuild_templates
            count = rebuild_templates(db_manager)

            from Flask.modules.pattern_engine.concordance import update_stats
            r = redis_conn()
            update_stats(db_manager, r)

            logger.info("[PATTERN_ENGINE] rebuild_templates: %d templates", count)
            return {'success': True, 'templates_updated': count}

    except Exception as e:
        logger.error("[PATTERN_ENGINE] rebuild_templates error: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.compute_pattern_concordance',
    time_limit=600,
    soft_time_limit=540,
)
def compute_pattern_concordance():
    """
    Calcule la concordance entre la situation courante et les templates.
    Appele par omega_sweep si des templates existent.
    """
    r = redis_conn()
    if not r:
        return {'success': False, 'reason': 'no_redis'}

    try:
        app = _get_app()
        with app.app_context():
            from Flask.database_pg import PostgresDatabaseManager
            import os
            db_url = os.environ.get('DATABASE_URL')
            if not db_url:
                return {'success': False, 'reason': 'no_db'}

            db_manager = PostgresDatabaseManager(db_url)

            from Flask.modules.pattern_engine.snapshot_recorder import collect_system_state
            from Flask.modules.pattern_engine.models import build_feature_vector
            from Flask.modules.pattern_engine.concordance import compute_concordance

            state = collect_system_state(r, archive=_archive_store())
            current_vector = build_feature_vector(state)
            result = compute_concordance(current_vector, db_manager, r)

            if result.get('injection_ready'):
                logger.info(
                    "[PATTERN_ENGINE] Concordance READY: %.2f (%s)",
                    result['top_concordance'], result['top_pattern'],
                )

            return {'success': True, **result}

    except Exception as e:
        logger.error("[PATTERN_ENGINE] concordance error: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# DATA COLLECTION TASKS — Pensee8 (5 nouvelles dimensions)
# ============================================================================

@celery_app.task(
    name='Flask.tasks.pattern_tasks.fetch_sox_index',
    time_limit=600,
    soft_time_limit=540,
)
def fetch_sox_index():
    """1x/heure — récupère le SOX (Philadelphia Semiconductor Index) via yFinance."""
    from Flask.utils.redis_cache import redis_set
    try:
        import yfinance as yf
        ticker = yf.Ticker('^SOX')
        hist = ticker.history(period='5d')
        if hist.empty:
            return {'success': False, 'error': 'no SOX data'}

        close = float(hist['Close'].iloc[-1])
        prev_close = float(hist['Close'].iloc[-2]) if len(hist) >= 2 else None    # v1 : la clôture elle-même → 0 %
        ma200 = None
        try:
            h200 = ticker.history(period='1y')
            if len(h200) >= 200:
                ma200 = float(h200['Close'].tail(200).mean())
        except Exception:
            pass

        data = {
            'price': round(close, 2),
            'close': round(close, 2),
            'change_pct': round((close - prev_close) / prev_close * 100, 2) if prev_close else None,
            'below_ma200': close < ma200 if ma200 else None,
            'ma200': round(ma200, 2) if ma200 else None,
            'fetched_at': _fetched_at(),
        }
        redis_set('flux:prices:yf:sox', data, ttl=7200)
        logger.info("[PATTERN] SOX=%.0f, below_MA200=%s", close, data['below_ma200'])
        return {'success': True, **data}

    except Exception as e:
        logger.error("[PATTERN] fetch_sox_index error: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.fetch_bdi_proxy',
    time_limit=600,
    soft_time_limit=540,
)
def fetch_bdi_proxy():
    """1x/jour — récupère un proxy du Baltic Dry Index via ETF BDRY (yFinance)."""
    from Flask.utils.redis_cache import redis_set
    try:
        import yfinance as yf
        # BDRY = Breakwave Dry Bulk Shipping ETF (proxy BDI)
        # ^BDI delisted sur Yahoo Finance depuis 2026
        ticker = yf.Ticker('BDRY')
        hist = ticker.history(period='1mo')
        if hist.empty or len(hist) < 2:
            return {'success': False, 'error': 'no BDRY data'}

        close = float(hist['Close'].iloc[-1])
        close_5d_ago = float(hist['Close'].iloc[-6]) if len(hist) >= 6 else None
        # v1 : moins de 6 séances → la clôture elle-même, soit une variation de 0 % présentée comme mesurée
        change_5d = (close - close_5d_ago) / close_5d_ago * 100 if close_5d_ago else None

        data = {
            'value': round(close, 2),
            'price': round(close, 2),
            'change_5d_pct': round(change_5d, 2) if change_5d is not None else None,
            'symbol': 'BDRY',
            'fetched_at': _fetched_at(),
        }
        redis_set('flux:macro:fred:harpex', data, ttl=86400)
        logger.info("[PATTERN] BDI proxy (BDRY)=%.2f, 5d change=%s%%", close, data['change_5d_pct'])
        return {'success': True, **data}

    except Exception as e:
        logger.error("[PATTERN] fetch_bdi_proxy error: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.cache_per_forward',
    time_limit=600,
    soft_time_limit=540,
)
def cache_per_forward():
    """1x/jour — récupère le PER et PER Forward du NASDAQ via yFinance."""
    from Flask.utils.redis_cache import redis_set
    try:
        import yfinance as yf

        trailing_pe = None
        forward_pe = None

        # Cascade de tickers : QQQ (ETF Nasdaq, a souvent forwardPE) > SPY > ^IXIC
        for sym in ['QQQ', 'SPY', '^IXIC']:
            info = (yf.Ticker(sym).info or {})
            t = info.get('trailingPE')
            f = info.get('forwardPE')
            if t is not None:
                trailing_pe = trailing_pe or t
            if f is not None:
                forward_pe = forward_pe or f
            if trailing_pe and forward_pe:
                break

        spread = None
        if trailing_pe and forward_pe:
            spread = round(float(trailing_pe) - float(forward_pe), 2)

        data = {
            'trailing_pe': round(float(trailing_pe), 2) if trailing_pe else None,
            'forward_pe': round(float(forward_pe), 2) if forward_pe else None,
            'spread': spread,
            'fetched_at': _fetched_at(),
        }
        redis_set('economic:nasdaq:per_forward', data, ttl=86400)
        logger.info("[PATTERN] PER=%.1f, Forward=%.1f, spread=%.1f",
                    trailing_pe or 0, forward_pe or 0, spread or 0)
        return {'success': True, **data}

    except Exception as e:
        logger.error("[PATTERN] cache_per_forward error: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.compute_gold_rate_correlation',
    time_limit=600,
    soft_time_limit=540,
)
def compute_gold_rate_correlation():
    """1x/jour — calcule la corrélation rolling 30j entre l'or et le 10Y yield."""
    from Flask.utils.redis_cache import redis_set
    try:
        import yfinance as yf
        import numpy as np
        import pandas as pd

        # Gold futures (GC=F plus fiable que GLD ETF) et Treasury 10Y (^TNX)
        gold = yf.Ticker('GC=F').history(period='3mo')
        tnx = yf.Ticker('^TNX').history(period='3mo')

        # Fallback GLD si GC=F vide
        if gold.empty:
            gold = yf.Ticker('GLD').history(period='3mo')

        if gold.empty or tnx.empty:
            return {'success': False, 'error': 'no gold/tnx data'}

        # Normaliser les index (retirer timezone pour intersection propre)
        gold.index = gold.index.tz_localize(None) if gold.index.tz else gold.index
        tnx.index = tnx.index.tz_localize(None) if tnx.index.tz else tnx.index

        # Aligner par date (pas datetime) pour éviter les décalages horaires
        gold_daily = gold['Close'].resample('D').last().dropna()
        tnx_daily = tnx['Close'].resample('D').last().dropna()

        # Rendements quotidiens
        gold_returns = gold_daily.pct_change().dropna()
        tnx_returns = tnx_daily.pct_change().dropna()

        common_dates = gold_returns.index.intersection(tnx_returns.index)

        if len(common_dates) < 20:
            return {'success': False, 'error': f'insufficient overlap ({len(common_dates)} days)'}

        g = gold_returns.loc[common_dates].values[-30:]
        t = tnx_returns.loc[common_dates].values[-30:]

        # Prendre le minimum disponible
        n = min(len(g), len(t))
        if n < 15:
            return {'success': False, 'error': f'too few points ({n})'}

        corr = float(np.corrcoef(g[:n], t[:n])[0, 1])

        data = {
            'correlation': round(corr, 4),
            'window_days': n,
            'positive': corr > 0,
            'anomaly': corr > 0.3,  # historiquement négatif
            'fetched_at': _fetched_at(),
        }
        redis_set('economic:gold_rate_corr:30d', data, ttl=86400)
        logger.info("[PATTERN] Gold-10Y correlation=%.3f (%d jours, anomaly=%s)",
                    corr, n, data['anomaly'])
        return {'success': True, **data}

    except Exception as e:
        logger.error("[PATTERN] compute_gold_rate_correlation error: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.compute_sector_rotation',
    time_limit=600,
    soft_time_limit=540,
)
def compute_sector_rotation():
    """1x/jour — mesure la rotation tech→defensives (XLK vs XLP/XLV)."""
    from Flask.utils.redis_cache import redis_set
    try:
        import yfinance as yf
        import numpy as np

        # XLK = Tech, XLP = Consumer Staples, XLV = Healthcare
        tickers = yf.download(['XLK', 'XLP', 'XLV'], period='1mo', progress=False)
        if tickers.empty:
            return {'success': False, 'error': 'no sector ETF data'}

        close = tickers['Close']
        if close.empty or len(close) < 6:
            return {'success': False, 'error': 'insufficient sector data'}

        # Returns 5 jours
        ret_5d = close.iloc[-1] / close.iloc[-6] - 1

        # Les trois rendements doivent être mesurés : v1, un ETF absent valait 0 % (XLK absent → « rotation »)
        rets = {}
        for sym in ('XLK', 'XLP', 'XLV'):
            v = ret_5d.get(sym)
            rets[sym] = float(v) if v is not None and np.isfinite(v) else None
        missing = [s for s, v in rets.items() if v is None]
        if missing:
            logger.warning("[PATTERN] Sector rotation: rendement 5 j absent pour %s — pas de score", missing)
            return {'success': False, 'error': f'missing returns: {missing}'}
        xlk_ret, xlp_ret, xlv_ret = rets['XLK'], rets['XLP'], rets['XLV']

        # Score : si defensives surperforment tech → score élevé (max 100)
        defensive_avg = (xlp_ret + xlv_ret) / 2
        spread = defensive_avg - xlk_ret  # positif = rotation vers defensives
        # Normaliser : spread de 0% → 50, spread de +5% → 100, spread de -5% → 0
        score = max(0, min(100, 50 + spread * 1000))

        data = {
            'score': round(score, 1),
            'xlk_5d_ret': round(xlk_ret * 100, 2),
            'xlp_5d_ret': round(xlp_ret * 100, 2),
            'xlv_5d_ret': round(xlv_ret * 100, 2),
            'spread_pct': round(spread * 100, 2),
            # Pas d'horodatage ici pendant la période fantôme : le contrat du Trade-Bot en tirerait un âge réel
            # (aujourd'hui calculé sur la durée de vie restante, donc toujours « frais ») — changement à dater (V2)
        }
        redis_set('economic:sector_rotation:score', data, ttl=86400)
        logger.info("[PATTERN] Sector rotation score=%.0f (XLK=%.1f%%, XLP=%.1f%%)",
                    score, xlk_ret * 100, xlp_ret * 100)
        return {'success': True, **data}

    except Exception as e:
        logger.error("[PATTERN] compute_sector_rotation error: %s", e)
        return {'success': False, 'error': str(e)}


# ── Dead-Read Fix : tier3:timeseries:{ASSET}:price ──────────────────────────
# Alimente le super-cycle detector avec 6 mois d'historique prix yfinance.

@celery_app.task(
    name='Flask.tasks.pattern_tasks.refresh_price_timeseries',
    time_limit=600,
    soft_time_limit=540,
)
def refresh_price_timeseries():
    """1x/jour — historique 6 mois prix pour les actifs super-cycle.

    Ecrit tier3:timeseries:{ASSET}:price au format attendu par
    DecisionFramework._check_price_velocity().
    """
    from Flask.utils.redis_cache import redis_set
    try:
        import yfinance as yf

        # Mapping asset_id -> ticker yfinance (depuis config.TRACKED_ASSETS)
        asset_tickers = {
            'COPPER': 'HG=F', 'URA': 'URA', 'LIT': 'LIT', 'REMX': 'REMX',
            'GOLD': 'GC=F', 'SILVER': 'SI=F',
            'WHEAT': 'ZW=F', 'COFFEE': 'KC=F', 'COCOA': 'CC=F',
            'WTI': 'CL=F', 'BRENT': 'BZ=F', 'NAT_GAS': 'NG=F',
        }

        success_count = 0
        errors = []

        for asset_id, ticker in asset_tickers.items():
            try:
                t = yf.Ticker(ticker)
                hist = t.history(period='6mo', interval='1d')
                if hist.empty or len(hist) < 10:
                    errors.append(f"{asset_id}: insufficient data")
                    continue

                # Format attendu : {"values": [{"value": float, "date": str}, ...]}
                values = []
                for date, row in hist.iterrows():
                    close = row.get('Close')
                    if close is not None and close > 0:
                        values.append({
                            'value': round(float(close), 4),
                            'date': date.strftime('%Y-%m-%d'),
                        })

                if len(values) < 10:
                    errors.append(f"{asset_id}: only {len(values)} valid points")
                    continue

                redis_set(
                    f'tier3:timeseries:{asset_id}:price',
                    {'values': values, 'ticker': ticker, 'points': len(values)},
                    ttl=86400,
                )
                success_count += 1

            except Exception as e:
                errors.append(f"{asset_id}: {e}")

        logger.info("[PATTERN] Price timeseries: %d/%d assets OK%s",
                    success_count, len(asset_tickers),
                    f", errors: {errors}" if errors else "")
        return {'success': True, 'count': success_count, 'errors': errors}

    except Exception as e:
        logger.error("[PATTERN] refresh_price_timeseries error: %s", e)
        return {'success': False, 'error': str(e)}


# ── Dead-Read Fix : futures:curve:{ASSET} ────────────────────────────────────
# Calcule le spread contango/backwardation pour les commodites avec futures.

@celery_app.task(
    name='Flask.tasks.pattern_tasks.refresh_futures_curve',
    time_limit=600,
    soft_time_limit=540,
)
def refresh_futures_curve():
    """1x/jour — spread contango/backwardation pour commodites futures.

    Methode : compare front-month Close vs Close il y a ~60j.
    Si le prix spot recule vs le prix future lointain = contango (stockage).
    Si le spot est superieur = backwardation (penurie physique).

    Ecrit futures:curve:{ASSET} au format attendu par
    DecisionFramework._check_futures_curve().
    """
    from Flask.utils.redis_cache import redis_set
    try:
        import yfinance as yf

        # Seules les vraies commodites futures (pas ETFs)
        futures_assets = {
            'GOLD': 'GC=F', 'SILVER': 'SI=F', 'COPPER': 'HG=F',
            'WTI': 'CL=F', 'BRENT': 'BZ=F', 'NAT_GAS': 'NG=F',
            'WHEAT': 'ZW=F', 'COFFEE': 'KC=F', 'COCOA': 'CC=F',
        }

        success_count = 0
        errors = []

        for asset_id, ticker in futures_assets.items():
            try:
                t = yf.Ticker(ticker)
                hist = t.history(period='3mo', interval='1d')
                if hist.empty or len(hist) < 40:
                    errors.append(f"{asset_id}: insufficient futures data")
                    continue

                # Prix recent (derniers 5j moyenne) vs prix il y a 60j (5j moyenne)
                recent = hist['Close'].iloc[-5:].mean()
                past = hist['Close'].iloc[:5].mean()

                if past <= 0:
                    errors.append(f"{asset_id}: past price <= 0")
                    continue

                # Spread = (recent - past) / past
                # Positif = prix monte (demand pull) ; Negatif = prix baisse
                # Pour contango: compare terme vs spot — ici on approxime
                # via la pente de la courbe temporelle
                spread = (recent - past) / past

                structure = 'contango' if spread > 0 else 'backwardation'
                severity = 'strong' if abs(spread) > 0.10 else 'moderate'

                data = {
                    'spread': round(spread, 4),
                    'contango_pct': round(spread, 4),
                    'structure': structure,
                    'severity': severity,
                    'recent_price': round(float(recent), 2),
                    'past_price': round(float(past), 2),
                    'window_days': len(hist),
                }
                redis_set(f'futures:curve:{asset_id}', data, ttl=86400)
                success_count += 1

            except Exception as e:
                errors.append(f"{asset_id}: {e}")

        logger.info("[PATTERN] Futures curve: %d/%d assets OK%s",
                    success_count, len(futures_assets),
                    f", errors: {errors}" if errors else "")
        return {'success': True, 'count': success_count, 'errors': errors}

    except Exception as e:
        logger.error("[PATTERN] refresh_futures_curve error: %s", e)
        return {'success': False, 'error': str(e)}


# ── Sequence 2 : Bridge tasks — snapshot & credit ──────────────────

@celery_app.task(
    name='Flask.tasks.pattern_tasks.refresh_snapshot_markets',
    time_limit=300,
    soft_time_limit=240,
)
def refresh_snapshot_markets():
    """1x/jour — SPY/DJI/NDX → economic:markets:us pour snapshot_recorder."""
    import yfinance as yf
    from Flask.utils.redis_cache import redis_set

    tickers_map = {
        'SPY': 'SPY', '^GSPC': 'S&P 500', '^DJI': 'Dow Jones', '^IXIC': 'NASDAQ',
    }
    indices = []
    errors = []
    for symbol, name in tickers_map.items():
        try:
            t = yf.Ticker(symbol)
            info = t.fast_info if hasattr(t, 'fast_info') else {}
            price = getattr(info, 'last_price', None)
            prev = getattr(info, 'previous_close', None)
            if price is None:
                hist = t.history(period='5d', interval='1d')
                if not hist.empty:
                    price = float(hist['Close'].iloc[-1])
                    if len(hist) >= 2:
                        prev = float(hist['Close'].iloc[-2])
            if price is not None:
                change_pct = round((price - prev) / prev * 100, 2) if prev else None   # v1 : 0 sans clôture précédente
                indices.append({
                    'symbol': symbol,
                    'name': name,
                    'price': round(float(price), 2),
                    'change_pct': change_pct,
                })
        except Exception as e:
            errors.append(f"{symbol}: {e}")

    if indices:
        payload = {'indices': indices, 'data': indices, 'fetched_at': _fetched_at()}
        redis_set('economic:markets:us', payload, ttl=_DAILY_TTL)
        redis_set('markets:us:latest', payload, ttl=_DAILY_TTL)
        logger.info("[PATTERN] snapshot_markets: %d indices OK", len(indices))
    return {'success': bool(indices), 'count': len(indices), 'errors': errors}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.refresh_snapshot_crypto',
    time_limit=300,
    soft_time_limit=240,
)
def refresh_snapshot_crypto():
    """1x/jour — BTC/ETH → economic:crypto:latest pour snapshot_recorder."""
    import yfinance as yf
    from Flask.utils.redis_cache import redis_set

    crypto_map = {'BTC-USD': 'BTC', 'ETH-USD': 'ETH'}
    coins = []
    errors = []
    for symbol, short in crypto_map.items():
        try:
            t = yf.Ticker(symbol)
            hist = t.history(period='5d', interval='1d')
            if not hist.empty:
                price = float(hist['Close'].iloc[-1])
                prev = float(hist['Close'].iloc[-2]) if len(hist) >= 2 else None
                change_pct = round((price - prev) / prev * 100, 2) if prev else None   # v1 : 0 %
                coins.append({
                    'symbol': short,
                    'name': short,
                    'price': round(price, 2),
                    'change_pct': change_pct,
                })
        except Exception as e:
            errors.append(f"{symbol}: {e}")

    if coins:
        payload = {'coins': coins, 'data': coins, 'fetched_at': _fetched_at()}
        redis_set('economic:crypto:latest', payload, ttl=_DAILY_TTL)
        # Fallback individuel BTC
        for c in coins:
            if c['symbol'] == 'BTC':
                redis_set('economic:crypto:BTC', {**c, 'fetched_at': payload['fetched_at']}, ttl=_DAILY_TTL)
        logger.info("[PATTERN] snapshot_crypto: %d coins OK", len(coins))
    return {'success': bool(coins), 'count': len(coins), 'errors': errors}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.refresh_snapshot_commodities',
    time_limit=300,
    soft_time_limit=240,
)
def refresh_snapshot_commodities():
    """1x/jour — Gold/Silver/Oil → economic:commodities:latest pour snapshot_recorder."""
    import yfinance as yf
    from Flask.utils.redis_cache import redis_set

    commod_map = {
        'GC=F': 'Gold', 'SI=F': 'Silver', 'CL=F': 'WTI Crude Oil',
        'BZ=F': 'Brent Crude Oil', 'HG=F': 'Copper',
    }
    items = []
    errors = []
    for symbol, name in commod_map.items():
        try:
            t = yf.Ticker(symbol)
            hist = t.history(period='5d', interval='1d')
            if not hist.empty:
                price = float(hist['Close'].iloc[-1])
                prev = float(hist['Close'].iloc[-2]) if len(hist) >= 2 else None
                change_pct = round((price - prev) / prev * 100, 2) if prev else None   # v1 : 0 %
                items.append({
                    'symbol': symbol,
                    'name': name,
                    'price': round(price, 2),
                    'change_pct': change_pct,
                })
        except Exception as e:
            errors.append(f"{symbol}: {e}")

    if items:
        payload = {'commodities': items, 'data': items, 'fetched_at': _fetched_at()}
        redis_set('economic:commodities:latest', payload, ttl=_DAILY_TTL)
        logger.info("[PATTERN] snapshot_commodities: %d items OK", len(items))
    return {'success': bool(items), 'count': len(items), 'errors': errors}


@celery_app.task(
    name='Flask.tasks.pattern_tasks.refresh_fred_credit',
    time_limit=300,
    soft_time_limit=240,
)
def refresh_fred_credit():
    """1x/jour — FRED TOTBKCR + M2SL → fred:*:latest pour credit_expansion."""
    import os
    import requests
    from Flask.utils.redis_cache import redis_set

    api_key = os.environ.get('FRED_API_KEY', '')
    if not api_key:
        logger.warning("[PATTERN] FRED_API_KEY absent — skip credit refresh")
        return {'success': False, 'error': 'no FRED_API_KEY'}

    series = {
        'TOTBKCR': 'Total Bank Credit',
        'M2SL': 'M2 Money Supply',
    }
    results = {}
    errors = []

    for series_id, label in series.items():
        try:
            url = (
                f"https://api.stlouisfed.org/fred/series/observations"
                f"?series_id={series_id}&api_key={api_key}"
                f"&file_type=json&sort_order=desc&limit=24"
                f"&frequency=m"
            )
            resp = requests.get(url, timeout=30)
            if resp.status_code != 200:
                errors.append(f"{series_id}: HTTP {resp.status_code}")
                continue

            obs = resp.json().get('observations', [])
            values = []
            for o in obs:
                try:
                    values.append(float(o['value']))
                except (ValueError, TypeError):
                    continue

            if len(values) >= 2:
                latest = values[0]
                prev = values[1]
                yoy_prev = values[12] if len(values) > 12 else values[-1]
                change_pct = round((latest - prev) / prev * 100, 2) if prev else 0
                growth = round((latest - yoy_prev) / yoy_prev * 100, 2) if yoy_prev else 0

                payload = {
                    'value': latest,
                    'change_pct': change_pct,
                    'growth': growth,
                    'label': label,
                    'series_id': series_id,
                }
                redis_set(f'fred:{series_id}:latest', payload, ttl=86400)
                results[series_id] = payload
                logger.info("[PATTERN] FRED %s: %.2f (YoY %.1f%%)",
                            series_id, latest, growth)
        except Exception as e:
            errors.append(f"{series_id}: {e}")

    return {'success': bool(results), 'count': len(results), 'errors': errors}
