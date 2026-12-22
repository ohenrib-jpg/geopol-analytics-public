"""
Tâches Celery planifiées — remplacent scheduled_jobs.py (APScheduler).
Toutes les tâches lourdes tournent dans les workers Celery, pas dans gunicorn.
"""

import logging
from functools import wraps
from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

from Flask.utils.redis_cache import redis_set, redis_get, redis_conn


# ============================================================================
# HELPER — verrou dedup Redis (évite accumulation en queue)
# ============================================================================

def _task_dedup(lock_ttl=300):
    """Décorateur : skip la tâche si une instance identique est déjà en cours.

    Pose un verrou Redis ``celery:lock:<task_name>`` au début, le libère à la fin.
    Si le verrou existe déjà → la tâche retourne immédiatement sans exécuter.
    TTL par défaut 5 min (sécurité si le worker crash sans libérer).
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            lock_key = f"celery:lock:{fn.__name__}"
            try:
                _redis = redis_conn()
                if _redis:
                    acquired = _redis.set(lock_key, '1', nx=True, ex=lock_ttl)
                    if not acquired:
                        logger.debug("[DEDUP] Skip %s — déjà en cours", fn.__name__)
                        return {'success': True, 'skipped': True, 'reason': 'dedup'}
                else:
                    acquired = True  # fallback : exécuter quand même si Redis down
            except Exception:
                _redis = None
                acquired = True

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


# ============================================================================
# HELPER — contexte Flask pour les tâches qui en ont besoin
# ============================================================================

_cached_app = None


def _get_app():
    """Crée/récupère l'app Flask — cached par worker process.

    Lit CELERY_WORKER_TYPE pour ne charger que les modules nécessaires.
    """
    global _cached_app
    if _cached_app is not None:
        return _cached_app
    # Vérifier si une app existe déjà dans le contexte
    try:
        from flask import current_app
        return current_app._get_current_object()
    except RuntimeError:
        pass
    # Premier appel dans ce worker — créer avec profil adapté
    import os
    from Flask.app_factory import create_app
    worker_type = os.environ.get('CELERY_WORKER_TYPE')
    _cached_app = create_app(worker_type=worker_type)
    logger.info(f"[CELERY] App Flask créée (profil={worker_type or 'full'})")
    return _cached_app


# ============================================================================
# MARCHÉS & ÉCONOMIE
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.batch_refresh_yfinance',
                 soft_time_limit=120, time_limit=180)
@_task_dedup(lock_ttl=300)
def batch_refresh_yfinance():
    """Batch yFinance — recupere TOUS les symboles en 1 requete HTTP.

    Peuple le cache ConnectorBase (cles yfinance_any_*, yfinance_index_*,
    yfinance_commodity_*, yfinance_stock_*) avec TTL 30min.
    Les taches update_markets_data et update_commodities_cache liront
    ensuite le cache sans refaire d'appels API.
    Investo-Meter lira aussi ce cache via get_any_symbol_price().
    """
    try:
        logger.info("[CELERY] [JOB] Batch yFinance — tous symboles en 1 requete...")
        app = _get_app()
        with app.app_context():
            yf_connector = app.config.get('yfinance_connector')
            if not yf_connector:
                logger.warning("[CELERY] yfinance_connector introuvable dans app.config")
                return {'success': False, 'error': 'yfinance_connector not available'}

            if not hasattr(yf_connector, 'batch_fetch_prices'):
                logger.warning("[CELERY] yFinance connector sans batch_fetch_prices")
                return {'success': False, 'error': 'batch_fetch_prices not available'}

            # Ajouter les tickers Investo-Meter qui ne sont pas dans les catalogues
            investo_extra = [
                'AA', 'SOXX', 'ITA', 'LMT', 'XLV', 'PFE', 'JNJ',
                'DX-Y.NYB',  # DXY pour Investo macro
            ]
            # Couverture du livre « secteurs » (marché mondial), hors du registre : sans elle, ACWI n'avait aucun cours
            # pendant la séance et ne se réévaluait qu'à sa clôture archivée, la nuit (addendum 139). Même requête,
            # aucun appel de plus.
            from Flask.modules.tradebot.sector_book import HEDGE
            tradebot_extra = [HEDGE]

            results = yf_connector.batch_fetch_prices(
                include_indices=True,
                include_commodities=True,
                include_stocks=True,
                extra_symbols=investo_extra + tradebot_extra,
            )
            count = len(results)
            logger.info(f"[OK] [CELERY] Batch yFinance: {count} symboles en cache")
            return {'success': True, 'count': count}
    except Exception as e:
        logger.error(f"[CELERY] Erreur batch yFinance: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.update_markets_data',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def update_markets_data():
    """Actualisation marchés financiers — écrit dans la DB cache partagée (gunicorn)"""
    try:
        logger.info("[CELERY] [JOB] Actualisation marchés financiers (via market_service)...")
        app = _get_app()
        with app.app_context():
            market_service = app.config.get('market_service')
            if not market_service:
                logger.warning("[CELERY] market_service introuvable dans app.config")
                return {'success': False, 'error': 'market_service not available'}

            # force_refresh=True → appelle yFinance ET écrit dans geopol.db (cache partagé)
            indices = market_service.get_all_indices(force_refresh=True)
            updated = len([i for i in indices if i])
            logger.info(f"[OK] [CELERY] Marchés yFinance: {updated} indices en cache DB")
            return {'success': True, 'updated': updated}
    except Exception as e:
        logger.error(f"[CELERY] Erreur marchés: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.update_asian_markets_data',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def update_asian_markets_data():
    """Actualisation indices asiatiques — écrit dans la DB cache partagée"""
    try:
        logger.info("[CELERY] [JOB] Actualisation indices asiatiques (via market_service)...")
        app = _get_app()
        with app.app_context():
            market_service = app.config.get('market_service')
            if not market_service:
                logger.warning("[CELERY] market_service introuvable dans app.config")
                return {'success': False, 'error': 'market_service not available'}

            # force_refresh=True → appelle AKShare ET écrit dans geopol.db
            indices = market_service.get_asian_indices(force_refresh=True)
            updated = len([i for i in indices if i])
            logger.info(f"[OK] [CELERY] Indices asiatiques: {updated} en cache DB")
            return {'success': True, 'updated': updated}
    except Exception as e:
        logger.error(f"[CELERY] Erreur indices asiatiques: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.update_commodities_cache',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def update_commodities_cache():
    """Actualisation commodités — écrit dans la DB cache partagée"""
    try:
        logger.info("[CELERY] [JOB] Actualisation commodités (via commodity_service)...")
        app = _get_app()
        with app.app_context():
            commodity_service = app.config.get('commodity_service')
            if not commodity_service:
                logger.warning("[CELERY] commodity_service introuvable dans app.config")
                return {'success': False, 'error': 'commodity_service not available'}

            result = commodity_service.get_all_commodities(force_refresh=True)
            count = len([c for c in result if c])
            logger.info(f"[OK] [CELERY] Commodités: {count} entrées en cache DB")
            return {'success': True, 'count': count}
    except Exception as e:
        logger.error(f"[CELERY] Erreur futures commodités: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_fear_greed_index',
                 time_limit=30, soft_time_limit=25, queue='celery', max_retries=0)
def fetch_fear_greed_index():
    """
    Fear & Greed Index (alternative.me) — sentiment marché crypto.
    Valeur 0-100 : Extreme Fear → Extreme Greed.
    Redis: economic:fear_greed:latest TTL 3h.
    Aussi fetch l'historique 30 jours pour le sparkline dashboard.
    """
    import urllib.request
    import json as _json

    logger.info("[CELERY] [JOB] Fetch Fear & Greed Index...")
    try:
        # Valeur actuelle + historique 30 jours
        url = 'https://api.alternative.me/fng/?limit=30&format=json'
        req = urllib.request.Request(url, headers={'User-Agent': 'GEOPOL/1.0'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = _json.loads(resp.read())

        entries = data.get('data', [])
        if not entries:
            logger.warning("[CELERY] Fear & Greed: réponse vide")
            return {'success': False, 'error': 'empty response'}

        current = entries[0]
        value = int(current.get('value', 50))
        classification = current.get('value_classification', 'Neutral')

        payload = {
            'value': value,
            'classification': classification,
            'timestamp': current.get('timestamp'),
            'time_until_update': current.get('time_until_update'),
            'fetched_at': __import__('datetime').datetime.utcnow().isoformat() + 'Z',
            'history': [
                {'value': int(e.get('value', 50)),
                 'classification': e.get('value_classification', ''),
                 'timestamp': e.get('timestamp')}
                for e in entries[:30]
            ],
        }

        # Publication Redis + tier-2
        redis_set('economic:fear_greed:latest', payload, 86400)  # TTL 24h
        # Tier-3
        try:
            from Flask.utils.redis_cache import persist_indicator
            persist_indicator('fng_crypto', {'value': value, 'classification': classification},
                              redis_key='ts:fng_crypto', ttl=86400)
        except Exception:
            pass

        logger.info("[OK] [CELERY] Fear & Greed Index: %d (%s)", value, classification)
        return {'success': True, 'value': value, 'classification': classification}

    except Exception as e:
        logger.error("[CELERY] Fear & Greed erreur: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.compute_market_fear_greed',
                 time_limit=30, soft_time_limit=25, queue='celery', max_retries=0)
def compute_market_fear_greed():
    """
    Fear & Greed composite marché (actions) — calculé depuis les données déjà en cache Redis.
    Inspiré CNN : VIX (25%), Momentum S&P (25%), Safe Haven/Or (20%), Breadth (15%), Facteur Z (15%).
    Redis: economic:market_fear_greed:latest TTL 4h.
    """
    import json as _json

    logger.info("[CELERY] [JOB] Compute Market Fear & Greed composite...")
    try:
        scores = {}
        weights = {}
        inputs = {}          # valeurs de marché qui ont produit chaque sous-score (affichées dans les rapports)

        # 1. VIX (25%) — yFinance ^VIX (intraday), FRED VIXCLS fallback (J-1)
        vix_val = None
        # Source 1 : yFinance cache indices (temps reel heures marche)
        yf_indices = redis_get('flux:prices:yf:all_indices')
        if yf_indices and isinstance(yf_indices, dict):
            _idx = yf_indices.get('data', {})
            if isinstance(_idx, dict):
                _idx = _idx.get('indices', _idx)
            _vix_entry = _idx.get('^VIX') if isinstance(_idx, dict) else None
            if isinstance(_vix_entry, dict):
                vix_val = _vix_entry.get('current_price') or _vix_entry.get('price')
        # Source 2 : FRED VIXCLS (end-of-day, fallback)
        if vix_val is None:
            vix_raw = redis_get('flux:macro:fred:risk')
            if vix_raw and isinstance(vix_raw, dict):
                vix_data = vix_raw.get('data', vix_raw)
                if isinstance(vix_data, dict) and 'VIXCLS' in vix_data:
                    vix_val = vix_data['VIXCLS'].get('latest_value')
        if vix_val is not None:
            vix_val = float(vix_val)
            inputs['vix'] = round(vix_val, 2)
            # VIX 12→90 (greed), 20→50, 30→10 (fear), >40→0
            if vix_val <= 12:
                scores['vix'] = 90
            elif vix_val >= 40:
                scores['vix'] = 5
            else:
                scores['vix'] = max(5, min(90, 90 - (vix_val - 12) * (85 / 28)))
            weights['vix'] = 0.25

        # 2. S&P 500 Momentum (25%) — hausse=Greed, baisse=Fear
        indices_raw = redis_get('flux:prices:yf:all_indices')
        sp_chg = None
        major_changes = []
        if indices_raw and isinstance(indices_raw, dict):
            inner = indices_raw.get('data', {})
            if isinstance(inner, dict):
                idx_dict = inner.get('indices', inner)
            else:
                idx_dict = {}
            for sym, idx in idx_dict.items():
                if not isinstance(idx, dict):
                    continue
                chg = idx.get('change_percent', idx.get('change_pct'))
                if chg is None:
                    continue
                if sym == '^GSPC':
                    sp_chg = float(chg)
                # Indices majeurs pour breadth
                if sym in ('^GSPC', '^DJI', '^IXIC', '^FCHI', '^GDAXI', '^FTSE', '^N225', '^HSI'):
                    major_changes.append(float(chg))

        if sp_chg is not None:
            inputs['momentum'] = round(sp_chg, 2)
            # +2%→85, 0→50, -2%→15
            scores['momentum'] = max(5, min(95, 50 + sp_chg * 17.5))
            weights['momentum'] = 0.25

        # 3. Safe Haven — Or (20%) — hausse or = Fear (fuite vers valeur refuge)
        gold_chg = None
        commod_raw = redis_get('flux:prices:yf:all_materials')
        if commod_raw and isinstance(commod_raw, dict):
            inner_c = commod_raw.get('data', {})
            if isinstance(inner_c, dict):
                commod_dict = inner_c.get('commodities', inner_c)
            else:
                commod_dict = {}
            for sym, c in commod_dict.items():
                if not isinstance(c, dict):
                    continue
                if sym == 'GC=F' or (c.get('name') and 'or' in c.get('name', '').lower()):
                    gold_chg = c.get('change_percent', c.get('change_pct'))
                    break
        if gold_chg is not None:
            gold_chg = float(gold_chg)
            inputs['safe_haven'] = round(gold_chg, 2)
            # Or +2%→15 (fear), 0→50, -2%→85 (greed) — inversé
            scores['safe_haven'] = max(5, min(95, 50 - gold_chg * 17.5))
            weights['safe_haven'] = 0.20

        # 4. Market Breadth (15%) — % d'indices majeurs en hausse
        if len(major_changes) >= 3:
            up_pct = sum(1 for c in major_changes if c > 0) / len(major_changes)
            inputs['breadth'] = [sum(1 for c in major_changes if c > 0), len(major_changes)]   # indices en hausse / indices observés
            scores['breadth'] = max(5, min(95, up_pct * 90 + 5))
            weights['breadth'] = 0.15

        # 5. Facteur Z (15%) — Z élevé = divergence = Fear
        fz_raw = redis_get('investo:facteur_z')
        if fz_raw and isinstance(fz_raw, list):
            z_vals = [abs(float(s.get('z', 0))) for s in fz_raw if isinstance(s, dict) and s.get('z') is not None]
            if z_vals:
                fz_abs = sum(z_vals) / len(z_vals)  # moyenne absolue des Z sectoriels
                inputs['factor_z'] = round(fz_abs, 2)
                # Z=0→80 (consensus=greed), Z=5→50, Z=10→10 (fear)
                scores['factor_z'] = max(5, min(90, 80 - fz_abs * 7))
                weights['factor_z'] = 0.15

        if not weights:
            logger.warning("[CELERY] Market F&G: aucune donnée disponible")
            return {'success': False, 'error': 'no data'}

        # Score composite pondéré (normaliser les poids aux composants disponibles)
        total_weight = sum(weights.values())
        composite = sum(scores[k] * weights[k] for k in scores) / total_weight
        composite = round(composite)

        # Classification
        if composite < 25:
            classification = 'Extreme Fear'
        elif composite < 45:
            classification = 'Fear'
        elif composite < 55:
            classification = 'Neutral'
        elif composite < 75:
            classification = 'Greed'
        else:
            classification = 'Extreme Greed'

        payload = {
            'value': composite,
            'classification': classification,
            'components': {k: round(scores[k]) for k in scores},
            'weights_used': weights,
            'inputs': inputs,
            'data_coverage': round(total_weight * 100),
            'fetched_at': __import__('datetime').datetime.utcnow().isoformat() + 'Z',
        }

        redis_set('economic:market_fear_greed:latest', payload, 14400)  # TTL 4h
        # Tier-3
        try:
            from Flask.utils.redis_cache import persist_indicator
            persist_indicator('fng_market', {'value': composite, 'classification': classification},
                              redis_key='ts:fng_market', ttl=86400)
        except Exception:
            pass

        logger.info("[OK] [CELERY] Market Fear & Greed: %d (%s) — %d%% coverage",
                    composite, classification, round(total_weight * 100))
        return {'success': True, 'value': composite, 'classification': classification}

    except Exception as e:
        logger.error("[CELERY] Market Fear & Greed erreur: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.update_agricultural_data',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def update_agricultural_data():
    """Actualisation commodités agricoles (yFinance + Alpha Vantage fallback) — cache DB"""
    try:
        logger.info("[CELERY] [JOB] Actualisation commodités agricoles...")
        app = _get_app()
        with app.app_context():
            commodity_service = app.config.get('commodity_service')
            if not commodity_service:
                logger.warning("[CELERY] commodity_service introuvable dans app.config")
                return {'success': False, 'error': 'commodity_service not available'}

            result = commodity_service.get_agricultural_commodities(force_refresh=True)
            count = len([c for c in result if c])
            logger.info(f"[OK] [CELERY] Agricole: {count} commodités en cache DB")
            return {'success': True, 'count': count}
    except Exception as e:
        logger.error(f"[CELERY] Erreur agricole: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.update_chinese_futures',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def update_chinese_futures():
    """Actualisation futures chinois (AkShare SHFE/DCE/CZCE) — cache DB"""
    try:
        logger.info("[CELERY] [JOB] Actualisation futures chinois...")
        app = _get_app()
        with app.app_context():
            commodity_service = app.config.get('commodity_service')
            if not commodity_service:
                logger.warning("[CELERY] commodity_service introuvable dans app.config")
                return {'success': False, 'error': 'commodity_service not available'}

            # get_all_commodities rafraîchit toutes les catégories y compris les futures AkShare
            result = commodity_service.get_all_commodities(force_refresh=True)
            futures = [c for c in result if c and c.get('source') == 'akshare']
            logger.info(f"[OK] [CELERY] Futures chinois: {len(futures)} en cache DB")
            return {'success': True, 'count': len(futures)}
    except Exception as e:
        logger.error(f"[CELERY] Erreur futures chinois: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ===========================================================================
# Couches carte géopolitique — Celery pre-computation (Redis map:*)
# ===========================================================================

from Flask.utils.redis_cache import redis_set as _map_redis_set_task, redis_get as _map_redis_get, redis_conn as _map_redis_conn


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_conflicts_snapshot',
                 time_limit=600, soft_time_limit=570)
@_task_dedup(lock_ttl=600)
def fetch_conflicts_snapshot():
    """Met à jour UNIQUEMENT la couche ACLED dans map:conflicts:geojson.

    GDELT est désormais injecté par update_gdelt_conflicts (tâche unifiée */30min).
    Cette tâche ne fait AUCUN appel GDELT — elle rafraîchit ACLED HDX et
    fusionne avec les features GDELT existantes dans Redis.
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.geopolitical.signals_routes import (
                CONFLICT_COLORS, _ACLED_PRIORITY, _ACLED_HDX_TO_ISO2, _get_acled_hdx
            )
            from Flask.modules.geopolitical.geo_coding import COUNTRY_COORDS
            from datetime import datetime
            import json as _j

            source_stats = {}

            # Lire les features GDELT existantes depuis Redis+tier2 (injectées par update_gdelt_conflicts)
            gdelt_feats = []
            try:
                old = redis_get('map:conflicts:geojson')
                if old:
                    gdelt_feats = [
                        f for f in old.get('features', [])
                        if f.get('properties', {}).get('source') == 'GDELT'
                    ]
                source_stats['gdelt'] = {'status': 'preserved', 'count': len(gdelt_feats)}
            except Exception as e:
                logger.warning(f"[MAP:CELERY] Redis read GDELT: {e}")
                source_stats['gdelt'] = {'status': 'error', 'error': str(e)[:80]}

            # ACLED HDX — seul appel réseau de cette tâche
            acled_feats = []
            try:
                hdx = _get_acled_hdx()
                result = hdx.get_recent_conflicts(months=1, countries=_ACLED_PRIORITY)
                if result.get('success'):
                    for entry in result.get('top_countries', []):
                        country_name = entry.get('country', '')
                        count = int(entry.get('count', 0))
                        fatalities = int(entry.get('fatalities', 0))
                        if count == 0:
                            continue
                        iso2 = _ACLED_HDX_TO_ISO2.get(country_name)
                        coords = COUNTRY_COORDS.get(iso2) if iso2 else None
                        if not coords:
                            continue
                        lat, lon = coords
                        acled_feats.append({
                            'type': 'Feature',
                            'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                            'properties': {
                                'id': f'acled_hdx_{iso2}', 'source': 'ACLED',
                                'event_type': 'Battles',
                                'title': f'{country_name} — {count} évènements, {fatalities} victimes (30j)',
                                'country': country_name,
                                'date': result.get('updated_at', '')[:10],
                                'fatalities': fatalities, 'confidence': 1.0,
                                'color': CONFLICT_COLORS.get('Battles', '#ef4444'),
                                'url': '', 'actors': '',
                            }
                        })
                    source_stats['acled'] = {'status': 'ok', 'count': len(acled_feats), 'source': 'acled_hdx'}
            except Exception as e:
                logger.warning(f"[MAP:CELERY] ACLED: {e}")
                source_stats['acled'] = {'status': 'error', 'error': str(e)[:80]}

            features = gdelt_feats + acled_feats
            geojson = {
                'type': 'FeatureCollection',
                'features': features[:500],
                'metadata': {
                    'total': len(features),
                    'days': 7,
                    'sources': source_stats,
                    'timestamp': datetime.utcnow().isoformat(),
                }
            }
            _map_redis_set_task('map:conflicts:geojson', geojson, 7200)
            logger.info(
                "[OK] [MAP:CELERY] conflicts — %d features (GDELT:%d preserved, ACLED:%d fresh)",
                len(features), len(gdelt_feats), len(acled_feats)
            )
            return {'success': True, 'count': len(features)}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_conflicts_snapshot: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# Durée de vie des instantanés de la carte dans Redis : deux intervalles du planificateur plus 10 minutes, pour qu'un
# passage manqué ou tué à sa limite ne vide pas la carte, et que la page des stations météo ne retombe pas sur un appel
# en direct depuis le site (audit fonctionnel du 18/12/2026, lot 4). Les anciennes durées (30 min, 35 min, 1 h) égalaient
# à peu près l'intervalle : un seul passage tué suffisait. Les données gardent leur date (`timestamp`, `captured_at`).
MAP_EARTHQUAKES_TTL = 2 * 3600 + 600        # rafraîchi toutes les heures
MAP_WEATHER_STATIONS_TTL = 2 * 3600 + 600   # toutes les heures
MAP_SAFECAST_TTL = 2 * 7200 + 600           # toutes les 2 heures


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_earthquakes_snapshot',
                 time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def fetch_earthquakes_snapshot():
    """Pré-calcule séismes USGS → Redis map:earthquakes:geojson (durée de vie : MAP_EARTHQUAKES_TTL)"""
    try:
        app = _get_app()
        with app.app_context():
            from datetime import datetime
            earthquake_integration = app.config.get('EARTHQUAKE_INTEGRATION') or app.config.get('earthquake_integration')
            if not earthquake_integration:
                logger.warning("[MAP:CELERY] EARTHQUAKE_INTEGRATION absent de app.config")
                return {'success': False, 'error': 'integration not in app.config'}

            geojson = earthquake_integration.generate_geojson()
            result = {
                'success': True,
                'geojson': geojson,
                'count': len(geojson.get('features', [])),
                'config': {
                    'min_magnitude': earthquake_integration.layer.min_magnitude,
                    'time_period': earthquake_integration.layer.time_period,
                    'max_results': earthquake_integration.layer.max_results,
                },
                'timestamp': datetime.utcnow().isoformat(),
            }
            _map_redis_set_task('map:earthquakes:geojson', result, MAP_EARTHQUAKES_TTL)
            logger.info(f"[OK] [MAP:CELERY] earthquakes — {result['count']} séismes en cache")
            return {'success': True, 'count': result['count']}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_earthquakes_snapshot: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_market_anomalies_snapshot',
                 time_limit=600, soft_time_limit=570)
@_task_dedup(lock_ttl=600)
def fetch_market_anomalies_snapshot():
    """Pré-calcule anomalies de prix matières premières → Redis map:market_anomalies:geojson (TTL 2h)

    Audit /map C1-C2 : l'indicateur doit recevoir un client yFinance (sinon aucun z-score, GeoJSON vide).
    Le calcul est dans Flask/modules/geopolitical/market_anomalies.py (testé sans Celery ni Redis).
    Un résultat « sans données » (Yahoo indisponible) ne remplace PAS un bon instantané encore valide ;
    à défaut, il est gardé 10 min seulement, avec status=no_data, pour que la carte l'explique.
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.geopolitical.geo_coding import COUNTRY_COORDS
            from Flask.modules.geopolitical.market_anomalies import (
                compute_market_anomalies, invert_country_materials, load_material_tickers, STATUS_OK)
            from Flask.fluxStrategiques.intelligence_crossover import COUNTRY_TO_MATERIALS

            yf_client = app.config.get('yfinance_connector')
            if not yf_client:
                from Flask.modules.economic.connectors.yfinance import YFinanceConnector
                yf_client = YFinanceConnector()

            material_tickers = load_material_tickers(logger)

            geojson = compute_market_anomalies(
                yf_client, invert_country_materials(COUNTRY_TO_MATERIALS),
                material_tickers, COUNTRY_COORDS, logger=logger)
            meta = geojson['metadata']

            if meta['status'] == STATUS_OK:
                _map_redis_set_task('map:market_anomalies:geojson', geojson, 7200)
            else:
                previous = _map_redis_get('map:market_anomalies:geojson')
                if previous and (previous.get('metadata') or {}).get('status') == STATUS_OK:
                    logger.warning("[MAP:CELERY] market_anomalies — aucun cours lu, instantané précédent conservé")
                    return {'success': False, 'error': 'no_data', 'kept_previous': True}
                _map_redis_set_task('map:market_anomalies:geojson', geojson, 600)

            logger.info(f"[OK] [MAP:CELERY] market_anomalies — {len(geojson['features'])} features, "
                        f"{meta['anomalies']} matériaux signalés ({meta['independent_signals']} signaux boursiers indépendants), "
                        f"{meta['materials_analyzed']}/{meta['materials_total']} matériaux analysés, "
                        f"{meta['tickers_analyzed']}/{meta['tickers_total']} proxys lus, méthode {meta['method']} seuil {meta['threshold']} "
                        f"(status={meta['status']}" + (f", raison={meta['reason']}" if meta.get('reason') else '') + ")")
            return {'success': meta['status'] == STATUS_OK, 'count': len(geojson['features']),
                    'status': meta['status'], 'analyzed': meta['materials_analyzed']}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_market_anomalies_snapshot: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


def _firms_report(reason=None, detail=None):
    """Trace du dernier passage de la tâche FIRMS dans Redis (`map:firms:status`, 30 min).

    Sans elle, une grille qui ne se calcule jamais (clé NASA absente du processus Celery, sources muettes ou en échec,
    exception) ressemble à « en calcul » pour toujours : la route lit cette trace et répond `error` + la raison (et le
    détail par source). Un succès l'efface.
    """
    try:
        if reason is None:
            r = _map_redis_conn()
            if r:
                r.delete('map:firms:status')
        else:
            from datetime import datetime
            trace = {'status': 'error', 'reason': reason, 'at': datetime.utcnow().isoformat() + 'Z'}
            if detail:
                trace['detail'] = str(detail)[:400]
            _map_redis_set_task('map:firms:status', trace, 1800)
    except Exception as e:
        logger.debug(f"[MAP:CELERY] firms — trace d'état non écrite: {e}")


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_firms_snapshot', time_limit=300, soft_time_limit=240)
@_task_dedup(lock_ttl=600)
def fetch_firms_snapshot():
    """Feux actifs NASA FIRMS (VIIRS NOAA-20 et NOAA-21, 24 dernières heures glissantes) agrégés en grille de 0,5°
    → Redis map:firms:grid (TTL 2 h).

    Audit /map A4 : la 2D et la 3D lisaient chacune les ~58 000 détections brutes (12 Mo) et n'en affichaient que
    8 000 après un tri dans le navigateur ; elles lisent désormais LA MÊME grille (~5 600 cellules, ~1 Mo).
    Audit satellite du 07/12/2026 (0.1) : la tâche lisait Suomi NPP (arrêté le 02/11/2026) sur le jour UTC calendaire ;
    elle lit NOAA-20 et NOAA-21 sur 24 h glissantes, et une source muette sur le monde entier est en échec.
    Le calcul est dans Flask/modules/satellite/firms_grid.py (build_world_grid, testé sans Celery ni Redis). Un échec ne
    remplace PAS une bonne grille encore valide, mais il laisse sa trace : la route le dit à côté de la grille conservée.
    Les métadonnées portent le contrôle croisé avec Sentinel-3 SLSTR (`cross_check`, audit satellite 0.6) ; un échec
    d'EUMETView ne touche pas la grille.
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.satellite.services.firms_service import FIRMSService
            from Flask.modules.satellite.services.eumetview_frp_service import EUMETViewFRPService
            from Flask.modules.satellite.firms_grid import build_world_grid

            service = FIRMSService()
            if not service.api_available:
                logger.warning("[MAP:CELERY] firms — NASA_FIRMS_MAP_KEY absente de l'environnement de CE processus Celery : "
                               "pas de grille (la carte dit « feux indisponibles »)")
                _firms_report('no_map_key')
                return {'success': False, 'error': 'no_map_key'}

            # monde entier, 24 h glissantes, NOAA-20 et NOAA-21 ; contrôle croisé avec Sentinel-3 SLSTR (audit satellite 0.6)
            built = build_world_grid(service, slstr_service=EUMETViewFRPService())
            if built['grid'] is None:
                reason = built['reason']             # 'empty' (sources muettes) ou 'sources' (sources en échec)
                _firms_report(reason, built['detail'])
                previous = _map_redis_get('map:firms:grid')
                if previous and previous.get('features'):
                    logger.warning(f"[MAP:CELERY] firms — {reason} ({built['detail']}), grille précédente conservée")
                    return {'success': False, 'error': reason, 'kept_previous': True}
                logger.warning(f"[MAP:CELERY] firms — pas de grille : {reason} ({built['detail']})")
                return {'success': False, 'error': reason}

            grid = built['grid']
            grid['success'] = True
            _map_redis_set_task('map:firms:grid', grid, 7200)
            _firms_report(None)
            m = grid['metadata']
            failed = [s for s, st in (built['sources'] or {}).items() if not st.get('success')]
            logger.info(f"[OK] [MAP:CELERY] firms — {m['detections_total']} détections {m.get('by_satellite')} → "
                        f"{m['cells_total']} cellules ({m['low_confidence_dropped']} de confiance faible écartées, "
                        f"dernière acquisition {m['acq_latest']})" + (f" ; en échec : {', '.join(failed)}" if failed else ''))
            cc = m.get('cross_check') or {}
            if cc.get('success'):
                logger.info(f"[MAP:CELERY] firms — contrôle croisé SLSTR : {cc['slstr_in_firms_cells']['share']:.1%} des "
                            f"{cc['slstr']['detections']} détections SLSTR dans une cellule FIRMS, "
                            f"{cc['firms_in_slstr_cells']['share']:.1%} des {cc['firms']['detections']} détections FIRMS "
                            "dans une cellule SLSTR" + (f" (partiel : {' ; '.join(cc['incomplete'])})" if cc['partial'] else ''))
            else:
                logger.warning(f"[MAP:CELERY] firms — contrôle croisé SLSTR absent : {cc.get('error')}")
            return {'success': True, 'cells': m['cells_total'], 'detections': m['detections_total'], 'failed_sources': failed}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_firms_snapshot: {e.__class__.__name__}", exc_info=True)
        _firms_report('exception', e.__class__.__name__)
        return {'success': False, 'error': e.__class__.__name__}


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_who_snapshot')
@_task_dedup(lock_ttl=300)
def fetch_who_snapshot():
    """Pré-calcule alertes OMS/WHO → Redis map:who:geojson (TTL 2h)"""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.geopolitical.connectors.who import who_connector
            geojson = who_connector.get_alerts_geojson(max_items=50)
            result = {'success': True, 'type': 'FeatureCollection', **geojson}
            _map_redis_set_task('map:who:geojson', result, 7200)
            count = len(geojson.get('features', []))
            logger.info(f"[OK] [MAP:CELERY] who — {count} alertes OMS en cache")
            return {'success': True, 'count': count}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_who_snapshot: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_safecast_snapshot')
@_task_dedup(lock_ttl=300)
def fetch_safecast_snapshot():
    """Pré-calcule mesures radiologiques Safecast → Redis map:safecast:geojson (durée de vie : MAP_SAFECAST_TTL)"""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.geopolitical.connectors.safecast import safecast_connector
            geojson = safecast_connector.get_measurements_geojson(bbox=None, limit=200, anomalies_only=False)
            result = {'success': True, 'type': 'FeatureCollection', **geojson}
            _map_redis_set_task('map:safecast:geojson', result, MAP_SAFECAST_TTL)
            count = len(geojson.get('features', []))
            logger.info(f"[OK] [MAP:CELERY] safecast — {count} mesures en cache")
            return {'success': True, 'count': count}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_safecast_snapshot: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_wind_grid_snapshot')
@_task_dedup(lock_ttl=300)
def fetch_wind_grid_snapshot():
    """Pré-calcule grille vent mondiale U/V → Redis map:wind:grid
    Primaire : NOAA GFS 1° (65K pts, 1 download GRIB2)
    Fallback : Open-Meteo 10° (2.5K pts, 13 batch API)
    """
    try:
        app = _get_app()
        with app.app_context():
            velocity_data = None
            source = None

            # ── 1. Primaire : NOAA GFS (pas de rate-limit, résolution 1°) ──
            try:
                from Flask.modules.satellite.connectors.noaa_gfs_connector import NOAAGFSConnector
                noaa = NOAAGFSConnector()
                velocity_data = noaa.get_wind_grid()
                if velocity_data:
                    source = 'NOAA-GFS'
            except ImportError:
                logger.warning("[MAP:CELERY] wind-grid: eccodes non installé, fallback Open-Meteo")
            except Exception as e:
                logger.warning(f"[MAP:CELERY] wind-grid NOAA failed: {e}")

            # ── 2. Fallback : Open-Meteo (si NOAA indisponible) ──
            if not velocity_data:
                # Vérifier le backoff Open-Meteo
                try:
                    _rdb = redis_conn()
                    if _rdb and _rdb.get('openmeteo:backoff'):
                        logger.info("[MAP:CELERY] wind-grid: NOAA down + backoff Open-Meteo actif, skip")
                        return {'success': False, 'error': 'both sources unavailable'}
                except Exception:
                    pass

                meteo = app.config.get('METEO_INTEGRATION') or app.config.get('meteo_integration')
                if not meteo:
                    from Flask.modules.satellite.connectors.open_meteo import OpenMeteoConnector
                    meteo = OpenMeteoConnector()
                velocity_data = meteo.get_wind_grid(resolution_deg=10)
                source = 'Open-Meteo'

            # ── Validation ──
            total_pts = len(velocity_data[0]['data']) if velocity_data else 0
            nonzero = sum(1 for v in velocity_data[0]['data'] if v != 0.0) if velocity_data else 0

            if nonzero == 0:
                logger.warning(f"[MAP:CELERY] wind-grid ({source}) — {total_pts} pts, 0 non-zéro, cache préservé")
                if source == 'Open-Meteo':
                    try:
                        _rc = redis_conn()
                        if _rc:
                            _rc.setex('openmeteo:backoff', 3600, '1')
                    except Exception:
                        pass
                return {'success': False, 'error': 'all-zeros grid, keeping old cache'}

            _map_redis_set_task('map:wind:grid', velocity_data, 21600)  # TTL 6h (cycle GFS)
            logger.info(f"[OK] [MAP:CELERY] wind-grid ({source}) — {total_pts} points, {nonzero} non-zéro")
            return {'success': True, 'source': source, 'points': total_pts, 'nonzero': nonzero}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_wind_grid_snapshot: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_cloud_cover_grid',
                 time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=300)
def fetch_cloud_cover_grid():
    """Pré-calcule grille couverture nuageuse mondiale → Redis map:clouds:grid (TTL 1h, ~12KB)"""
    # Backoff partagé Open-Meteo
    try:
        _rdb = redis_conn()
        if _rdb and _rdb.get('openmeteo:backoff'):
            logger.info("[MAP:CELERY] cloud-grid: backoff Open-Meteo actif, skip")
            return {'success': False, 'error': 'backoff active'}
    except Exception:
        pass
    try:
        app = _get_app()
        with app.app_context():
            meteo = app.config.get('METEO_INTEGRATION') or app.config.get('meteo_integration')
            if not meteo:
                from Flask.modules.satellite.connectors.open_meteo import OpenMeteoConnector
                meteo = OpenMeteoConnector()

            cloud_data = meteo.get_cloud_cover_grid(resolution_deg=10, past_hours=6)
            n_pts = cloud_data['grid']['rows'] * cloud_data['grid']['cols']
            n_frames = len(cloud_data.get('times', []))
            # Ne pas écraser le cache avec des données vides
            if n_frames == 0 or not cloud_data.get('data'):
                logger.warning(f"[MAP:CELERY] cloud-grid — données vides, cache préservé (backoff 1h)")
                try:
                    _rc = redis_conn()
                    if _rc:
                        _rc.setex('openmeteo:backoff', 3600, '1')
                except Exception:
                    pass
                return {'success': False, 'error': 'empty cloud data, keeping old cache'}
            _map_redis_set_task('map:clouds:grid', cloud_data, 7200)  # TTL 2h
            logger.info(f"[OK] [MAP:CELERY] cloud-grid — {n_pts} points, {n_frames} frames")
            return {'success': True, 'points': n_pts, 'frames': n_frames}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_cloud_cover_grid: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_weather_stations_snapshot',
                 time_limit=1200, soft_time_limit=1140)
@_task_dedup(lock_ttl=300)
def fetch_weather_stations_snapshot():
    """Pré-calcule météo capitales → Redis map:weather:stations (durée de vie : MAP_WEATHER_STATIONS_TTL)
    Rafraîchi toutes les heures, à :15 (lot 4 de l'audit fonctionnel ; 2 fois par heure auparavant).
    Primaire : OpenWeatherMap (données enrichies : gust, visibility, feels_like)
    Fallback : Open-Meteo batch
    AQI : toujours Open-Meteo Air Quality API (séparé)
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.satellite.weather_routes import (
                WEATHER_CAPITALS, _CURRENT_FIELD_MAP, _fetch_aqi
            )
            from datetime import datetime
            import os

            stations = []
            source = None

            # ── 1. Primaire : OpenWeatherMap (pas de rate-limit problématique) ──
            owm_key = app.config.get('OWM_API_KEY') or os.environ.get('OWM_API_KEY', '')
            if owm_key:
                try:
                    from Flask.modules.satellite.connectors.owm_connector import OWMConnector
                    owm = OWMConnector(api_key=owm_key)
                    stations = owm.get_stations(WEATHER_CAPITALS)
                    ok_count = sum(1 for s in stations if s.get('metrics'))
                    if ok_count >= len(WEATHER_CAPITALS) * 0.5:
                        source = 'OWM'
                    else:
                        logger.warning(f"[MAP:CELERY] OWM: seulement {ok_count}/{len(WEATHER_CAPITALS)} OK, fallback")
                        stations = []
                except Exception as e:
                    logger.warning(f"[MAP:CELERY] OWM failed: {e}")
                    stations = []

            # ── 2. Fallback : Open-Meteo batch (si OWM indisponible) ──
            if not stations:
                # Vérifier le backoff Open-Meteo
                try:
                    _rdb = redis_conn()
                    if _rdb and _rdb.get('openmeteo:backoff'):
                        logger.info("[MAP:CELERY] weather-stations: OWM down + backoff Open-Meteo, skip")
                        return {'success': False, 'error': 'both sources unavailable'}
                except Exception:
                    pass

                meteo = app.config.get('METEO_INTEGRATION') or app.config.get('meteo_integration')
                if not meteo:
                    from Flask.modules.satellite.connectors.open_meteo import OpenMeteoConnector
                    meteo = OpenMeteoConnector()

                timestamp = datetime.utcnow().isoformat()
                lat_str = ','.join(f"{cap[1]:.2f}" for cap in WEATHER_CAPITALS)
                lon_str = ','.join(f"{cap[2]:.2f}" for cap in WEATHER_CAPITALS)
                current_fields = ','.join(set(fk for fk, _, _ in _CURRENT_FIELD_MAP.values()))

                try:
                    params = {
                        'latitude': lat_str,
                        'longitude': lon_str,
                        'current': current_fields,
                    }
                    resp = meteo.session.get(
                        f"{meteo.BASE_URL}/forecast", params=params, timeout=30
                    )
                    if resp.status_code == 429:
                        logger.warning("[MAP:CELERY] weather-stations: Open-Meteo 429, backoff 1h")
                        try:
                            _rc = redis_conn()
                            if _rc:
                                _rc.setex('openmeteo:backoff', 3600, '1')
                        except Exception:
                            pass
                        return {'success': False, 'error': '429 rate-limited'}
                    resp.raise_for_status()
                    data = resp.json()
                    batch_results = data if isinstance(data, list) else [data]
                except Exception as e:
                    logger.error(f"[MAP:CELERY] weather-stations Open-Meteo batch: {e}")
                    return {'success': False, 'error': str(e)}

                for idx, (country_code, lat, lon, name) in enumerate(WEATHER_CAPITALS):
                    station = {
                        'country_code': country_code,
                        'name': name,
                        'lat': lat,
                        'lon': lon,
                        'metrics': {},
                        'timestamp': timestamp,
                    }
                    if idx < len(batch_results):
                        current = (batch_results[idx] or {}).get('current', {})
                        for layer_id, (field_key, color_fn, unit) in _CURRENT_FIELD_MAP.items():
                            value = current.get(field_key)
                            if value is not None:
                                station['metrics'][layer_id] = {
                                    'value': round(value, 1) if isinstance(value, float) else value,
                                    'unit': unit,
                                    'color': color_fn(value),
                                }
                    stations.append(station)
                source = 'Open-Meteo'

            # ── 3. AQI batch : toujours Open-Meteo Air Quality (séparé, pas rate-limited) ──
            try:
                lat_str = ','.join(f"{cap[1]:.2f}" for cap in WEATHER_CAPITALS)
                lon_str = ','.join(f"{cap[2]:.2f}" for cap in WEATHER_CAPITALS)
                import requests as _req
                aqi_resp = _req.get(
                    'https://air-quality-api.open-meteo.com/v1/air-quality',
                    params={
                        'latitude': lat_str,
                        'longitude': lon_str,
                        'current': 'european_aqi,pm2_5,pm10',
                    },
                    timeout=30,
                    headers={'User-Agent': 'GEOPOL-Analytics/2.0'},
                )
                if aqi_resp.status_code == 200:
                    aqi_data = aqi_resp.json()
                    aqi_results = aqi_data if isinstance(aqi_data, list) else [aqi_data]
                    for idx, aqi_item in enumerate(aqi_results):
                        if idx >= len(stations):
                            break
                        aqi_current = (aqi_item or {}).get('current', {})
                        aqi_val = aqi_current.get('european_aqi')
                        if aqi_val is not None:
                            from Flask.modules.satellite.weather_routes import _aqi_color
                            stations[idx]['metrics']['air_quality'] = {
                                'value': round(aqi_val),
                                'unit': 'AQI',
                                'color': _aqi_color(aqi_val),
                                'pm2_5': aqi_current.get('pm2_5'),
                                'pm10': aqi_current.get('pm10'),
                            }
                    logger.info(f"[OK] [MAP:CELERY] AQI batch — {sum(1 for s in stations if 'air_quality' in s.get('metrics', {}))} stations")
                else:
                    logger.warning(f"[MAP:CELERY] AQI batch: HTTP {aqi_resp.status_code}")
            except Exception as e:
                logger.warning(f"[MAP:CELERY] AQI batch failed (non-blocking): {e}")

            result = {
                'success': True,
                'stations': stations,
                'count': len(stations),
                'timestamp': datetime.utcnow().isoformat(),
                'source': source,
            }
            _map_redis_set_task('map:weather:stations', result, MAP_WEATHER_STATIONS_TTL)
            logger.info(f"[OK] [MAP:CELERY] weather-stations ({source}) — {len(stations)} stations en cache")
            return {'success': True, 'source': source, 'count': len(stations)}
    except Exception as e:
        logger.error(f"[MAP:CELERY] fetch_weather_stations_snapshot: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.update_insee_data',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def update_insee_data():
    """Actualisation des indicateurs « INSEE » (19h00), servis par Eurostat depuis la migration.

    Utilise le connecteur Eurostat de l'application (`app.config['eurostat_connector']`, construit avec ses dépendances
    dans `Flask/init/services.py`), comme `update_eurostat_data`. Jusqu'au 17/12/2026, la tâche construisait un
    `INSEEAPIWrapperMigrated()` dont le connecteur exige deux arguments : elle échouait à chaque passage (relevé A15),
    et elle appelait une méthode absente de ce wrapper. Le compte publié est celui des indicateurs obtenus ; aucun
    indicateur obtenu est un échec (règle 4 de REGLES_DU_PROJET.md).
    """
    try:
        logger.info("[CELERY] [JOB] Actualisation INSEE (via Eurostat)...")
        app = _get_app()
        with app.app_context():
            connector = app.config.get('eurostat_connector')
            if not connector:
                logger.warning("[CELERY] eurostat_connector absent du contexte")
                return {'success': False, 'error': 'no connector'}
            result = connector.get_all_indicators() or {}
        summary = result.get('summary') or {}
        obtained = summary.get('successful')
        if obtained is None:
            obtained = sum(1 for r in (result.get('indicators') or {}).values() if isinstance(r, dict) and r.get('success'))
        if not obtained:
            logger.warning("[CELERY] INSEE (via Eurostat) : aucun indicateur obtenu")
            return {'success': False, 'error': 'aucun indicateur obtenu', 'requested': summary.get('total')}
        logger.info(f"[OK] [CELERY] INSEE (via Eurostat) : {obtained} indicateurs obtenus sur {summary.get('total')}")
        return {'success': True, 'indicators': obtained, 'failed': summary.get('failed'), 'requested': summary.get('total')}
    except Exception as e:
        logger.error(f"[CELERY] Erreur INSEE: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.update_eurostat_data',
                 soft_time_limit=300, time_limit=360)
@_task_dedup(lock_ttl=400)
def update_eurostat_data():
    """Actualisation données Eurostat EU dashboard (19h30) — 5 indicateurs × 8 pays"""
    try:
        logger.info("[CELERY] [JOB] Actualisation Eurostat EU dashboard...")
        app = _get_app()
        with app.app_context():
            connector = app.config.get('eurostat_connector')
            if not connector:
                logger.warning("[CELERY] eurostat_connector absent du contexte")
                return {'success': False, 'error': 'no connector'}

            dashboard = connector.get_eu_dashboard()
            successful = dashboard.get('summary', {}).get('successful', 0)

            # Stocker dans Redis+tier2 pour consommation cache-only par les routes
            try:
                redis_set('eurostat:eu_dashboard', dashboard, 86400)  # TTL 24h
                logger.info(f"[OK] [CELERY] Eurostat EU dashboard → Redis ({successful} indicateurs)")
            except Exception as re:
                logger.warning(f"[CELERY] Redis store eurostat failed: {re}")

            logger.info(f"[OK] [CELERY] Eurostat: {successful} indicateurs réussis")
            return {'success': True, 'indicators': successful, 'summary': dashboard.get('summary')}
    except Exception as e:
        logger.error(f"[CELERY] Erreur Eurostat: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# RSS & SOCIAL
# ============================================================================

RSS_PASS_BUDGET_S = 1100    # secondes : voir fetch_rss_auto (limite souple 1 500 s, dure 1 800 s)
RSS_PASS_DEADLINE_S = 1440  # secondes : plus aucun article traité au-delà (lot 5 de l'audit fonctionnel, 20/12/2026)


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_rss_auto',
                 time_limit=1800, soft_time_limit=1500)
@_task_dedup(lock_ttl=1800)       # = time_limit : à 600 s, le verrou expirait pendant une collecte longue (chevauchement possible)
def fetch_rss_auto():
    """Collecte automatique flux RSS (toutes les 2h)"""
    try:
        logger.info("[CELERY] [JOB] Collecte flux RSS...")
        app = _get_app()
        with app.app_context():
            rss_manager = app.config.get('RSS_MANAGER') or app.config.get('rss_manager')
            if not rss_manager:
                return {'success': False, 'error': 'rss_manager non disponible'}

            db_feeds = rss_manager.db_manager.get_rss_feeds(enabled_only=True)
            feed_urls = [f['url'] for f in db_feeds if f.get('url')]

            if not feed_urls:
                return {'success': True, 'feeds': 0, 'new_articles': 0}

            # Budget du passage (audit fonctionnel du 17/12/2026, lot 2) : aucun paquet de flux ne commence après
            # RSS_PASS_BUDGET_S. Échéance (lot 5, 20/12/2026) : aucun article n'est plus traité après
            # RSS_PASS_DEADLINE_S, même au milieu d'un paquet, 60 s avant la limite souple de 1 500 s. Le journal du 19/12
            # montrait un seul paquet traité en 1 534 à 1 674 s et 10 passages sur 12 tués à 1 800 s. Les flux reportés
            # passent en tête au passage suivant.
            results = rss_manager.update_feeds(feed_urls, budget_s=RSS_PASS_BUDGET_S, deadline_s=RSS_PASS_DEADLINE_S)
            saved = results.get('new_articles', 0)
            logger.info(f"[OK] [CELERY] RSS: {saved} nouveaux articles depuis {len(feed_urls)} flux "
                        f"({results.get('failed', 0)} en échec, {results.get('skipped', 0)} sautés, "
                        f"{results.get('deferred', 0)} reportés)")

            # Sentiment : desormais score inline par le data-worker (analyzers dans profil).
            # Le chainage vers slow-worker est SUPPRIME — plus de dependance au slow-worker
            # pour le scoring d'articles RSS. Le reanalyze_articles_sentiment reste disponible
            # en CLI pour un backfill historique si necessaire.

            # Déclenchement conditionnel DS_Agent si activité significative
            if saved >= 30:
                try:
                    from Flask.tasks.ds_agent_tasks import maybe_trigger_ds_agent
                    maybe_trigger_ds_agent(saved)
                except Exception as _e:
                    logger.debug('[CELERY] RSS→DS_Agent trigger: %s', _e)

            return {'success': True, 'feeds': len(feed_urls), 'new_articles': saved,
                    'feeds_due': results.get('due'), 'feeds_processed': results.get('processed'),
                    'feeds_deferred': results.get('deferred'), 'complete': not results.get('deferred'),
                    'failed': results.get('failed', 0), 'skipped': results.get('skipped', 0),
                    'auto_disabled': len(results.get('auto_disabled', []))}
    except Exception as e:
        logger.error(f"[CELERY] Erreur RSS: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.rss_feed_housekeeping',
                 time_limit=1200, soft_time_limit=1140)
@_task_dedup(lock_ttl=1500)
def rss_feed_housekeeping():
    """Entretien quotidien des flux RSS (voir Flask/rss_health.py) : date du dernier article par flux, sonde
    hebdomadaire des flux écartés automatiquement (un flux redevenu joignable est signalé, jamais réactivé
    seul), bilan dans le journal. Ne supprime rien."""
    try:
        from Flask import rss_health
        app = _get_app()
        with app.app_context():
            db = app.config.get('db_manager')
            if not db:
                return {'success': False, 'error': 'db_manager indisponible'}
            refreshed = rss_health.refresh_last_articles(db)
            now = rss_health.utc_now()
            states = rss_health.load_states(db)
            feeds = db.get_rss_feeds()
            known = {f['url'] for f in feeds}
            to_probe = [u for u, st in states.items() if u in known and rss_health.probe_due(st, now)]
            recovered = 0
            for url, res in rss_health.fetch_many(to_probe).items():
                new_state, events = rss_health.apply_outcome(states[url], res, 0, now)
                rss_health.save_state(db, url, new_state)
                if 'recovered' in events:
                    recovered += 1
                    logger.warning("[RSS-HEALTH] Flux écarté de nouveau joignable (à réactiver si souhaité) : %s", url)
            totals = rss_health.summary(feeds, rss_health.load_states(db), now)['totals']
            logger.info("[RSS-HEALTH] Bilan : %s", totals)
            return {'success': True, 'refreshed': refreshed, 'probed': len(to_probe), 'recovered': recovered, 'totals': totals}
    except Exception as e:
        if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
            raise
        logger.error("[CELERY] Erreur rss_feed_housekeeping: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.rss_feed_probe', time_limit=1500, soft_time_limit=1440)
def rss_feed_probe(apply=False):
    """Sonde tous les flux actifs en parallèle et dit lesquels échouent, et pourquoi. **Lecture seule par défaut**
    (`apply=False`) : rien n'est enregistré. Avec `apply=True`, le résultat compte comme un passage de collecte
    (échec ou succès enregistré dans l'état de chaque flux), ce qui préremplit l'état sans attendre plusieurs jours.
    Lancée à la main, sur la file `slow` : elle ne doit pas occuper l'une des deux places de la file `data`."""
    try:
        import time
        from Flask import rss_health
        app = _get_app()
        with app.app_context():
            db = app.config.get('db_manager')
            if not db:
                return {'success': False, 'error': 'db_manager indisponible'}
            t0 = time.monotonic()
            feeds = db.get_rss_feeds(enabled_only=True)
            results = rss_health.fetch_many([f['url'] for f in feeds])
            now = rss_health.utc_now()
            failing = [dict(results[f['url']].brief(), id=f['id'], name=f['name'])
                       for f in feeds if not results[f['url']].ok]
            if apply:
                states = rss_health.load_states(db)
                for f in feeds:
                    new_state, _ = rss_health.apply_outcome(states.get(f['url']) or rss_health.new_state(), results[f['url']], 0, now)
                    rss_health.save_state(db, f['url'], new_state)
            by_outcome, by_kind = {}, {}
            for r in failing:
                by_outcome[r['outcome']] = by_outcome.get(r['outcome'], 0) + 1
                by_kind[r['kind']] = by_kind.get(r['kind'], 0) + 1
            return {'success': True, 'apply': bool(apply), 'feeds': len(feeds), 'failing_count': len(failing),
                    'by_outcome': by_outcome, 'by_kind': by_kind,
                    'failing': sorted(failing, key=lambda r: (r['kind'] or '', r['outcome'], r['name'] or '')),
                    'seconds': round(time.monotonic() - t0, 1)}
    except Exception as e:
        if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
            raise
        logger.error("[CELERY] Erreur rss_feed_probe: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


# Point de reprise de l'étiquetage thématique (dernier id d'article examiné).
# Redis le conserve entre les redémarrages ; sans Redis, repli sur la mémoire du worker.
THEME_TAG_WATERMARK_KEY = 'themes:tag_watermark'
THEME_TAG_OVERLAP = 500      # recouvrement : un id bas peut être validé après un id plus haut
_theme_tag_watermark_local = None


@celery_app.task(name='Flask.tasks.scheduled_tasks.tag_recent_articles_themes',
                 soft_time_limit=1500, time_limit=1800)
@_task_dedup(lock_ttl=1800)
def tag_recent_articles_themes(backfill_days=30, batch_size=1000, max_batches=60, reset=False):
    """Classe par thèmes les articles arrivés depuis le dernier passage (toutes les heures).

    Filet de sécurité de l'étiquetage fait à l'ingestion : si celui-ci s'arrête
    (thèmes non chargés, erreur silencieuse...), les graphiques par thème du
    dashboard se vident sans qu'aucune alerte ne soit levée. Cette tâche rattrape
    les articles manquants, par lots (insertion groupée), en reprenant au dernier
    id examiné.

    Premier passage (ou reset=True) : reprise au premier article des
    `backfill_days` derniers jours. Quand le plafond de lots est atteint, la
    tâche se relance seule tant qu'elle progresse (rattrapage d'un long retard).
    """
    global _theme_tag_watermark_local
    from datetime import datetime, timedelta
    try:
        app = _get_app()
        with app.app_context():
            theme_analyzer = app.config.get('theme_analyzer')
            db_manager = app.config.get('db_manager')
            if not theme_analyzer or not db_manager:
                return {'success': False, 'error': 'theme_analyzer/db_manager indisponible'}

            rds = None
            try:
                rds = redis_conn()
            except Exception:
                rds = None

            watermark = None
            if not reset:
                if rds:
                    try:
                        raw = rds.get(THEME_TAG_WATERMARK_KEY)
                        watermark = int(raw) if raw is not None else None
                    except Exception:
                        watermark = None
                else:
                    watermark = _theme_tag_watermark_local

            if watermark is None:
                conn = db_manager.get_connection()
                cur = conn.cursor()
                cutoff = datetime.now() - timedelta(days=int(backfill_days))
                cur.execute("SELECT MIN(id) FROM articles WHERE pub_date >= ?", (cutoff,))
                first = cur.fetchone()[0]
                if first is None:
                    cur.execute("SELECT COALESCE(MAX(id), 0) FROM articles")
                    watermark = cur.fetchone()[0]
                else:
                    watermark = first - 1
                conn.close()
                logger.info("[THEMES] Etiquetage : reprise initiale à l'id %s (%s derniers jours)",
                            watermark, backfill_days)

            after_id = max(0, watermark - THEME_TAG_OVERLAP)
            scanned = tagged = 0
            caught_up = False
            for _ in range(int(max_batches)):
                res = theme_analyzer.tag_articles_batch(after_id, int(batch_size))
                if res.get('error'):
                    logger.warning("[THEMES] Etiquetage interrompu : %s", res['error'])
                    return {'success': False, 'error': res['error'], 'scanned': scanned, 'tagged': tagged}
                if not res['scanned']:
                    caught_up = True
                    break
                scanned += res['scanned']
                tagged += res['tagged']
                after_id = res['last_id']
                if rds:
                    try:
                        rds.set(THEME_TAG_WATERMARK_KEY, after_id)
                    except Exception:
                        pass
                _theme_tag_watermark_local = after_id

            logger.info("[OK] [CELERY] Etiquetage thèmes : %s articles examinés, %s classés (jusqu'à l'id %s)%s",
                        scanned, tagged, after_id, '' if caught_up else ' — suite programmée')

            if not caught_up and scanned:
                tag_recent_articles_themes.apply_async(
                    kwargs={'backfill_days': backfill_days, 'batch_size': batch_size,
                            'max_batches': max_batches},
                    countdown=5, queue='data')
            return {'success': True, 'scanned': scanned, 'tagged': tagged,
                    'last_id': after_id, 'caught_up': caught_up}
    except Exception as e:
        logger.error(f"[CELERY] Erreur tag_recent_articles_themes: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.repair_misattributed_themes',
                 soft_time_limit=1500, time_limit=1800)
@_task_dedup(lock_ttl=1800)
def repair_misattributed_themes(since='2026-04-23', dry_run=True):
    """Remet d'équerre les étiquettes de thèmes posées sur de mauvais articles par le bug
    `lastrowid` (voir ThemeAnalyzer.repair_misattributed_tags). Lancée à la main, une fois :
    d'abord en simulation (`dry_run=True`, défaut : compte sans écrire), puis `dry_run=False`.
    `since` : date d'arrivée du trigger RAG (dernier article classé : 23/04/2026)."""
    try:
        app = _get_app()
        with app.app_context():
            theme_analyzer = app.config.get('theme_analyzer')
            if not theme_analyzer:
                return {'success': False, 'error': 'theme_analyzer indisponible'}
            res = theme_analyzer.repair_misattributed_tags(since, dry_run=bool(dry_run))
            logger.warning("[THEMES] Réparation des étiquettes (%s) : %s candidats, %s mal étiquetés, %s corrigés",
                           'simulation' if dry_run else 'écriture', res['candidates'], res['wrong'], res['fixed'])
            return {'success': 'error' not in res, **res}
    except Exception as e:
        logger.error(f"[CELERY] Erreur repair_misattributed_themes: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.repair_article_dates',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=600)
def repair_article_dates_job():
    """Filet de sécurité des horodatages : remet à la date d'ingestion les articles ET les
    publications sociales dont `pub_date` est dans le futur ou antérieure à 2000, quel que soit
    le chemin d'insertion (voir Flask/article_dates.py). Remplace la correction manuelle après
    coup : ces dates bloquaient le traitement des sentiments. Les sources fautives sont
    journalisées pour pouvoir être corrigées ou désactivées à la source."""
    try:
        from Flask.article_dates import repair_article_dates
        app = _get_app()
        with app.app_context():
            db_manager = app.config.get('db_manager')
            if not db_manager:
                return {'success': False, 'error': 'db_manager indisponible'}
            out = {'success': True}
            for table, group_by in (('articles', 'feed_url'), ('social_posts', 'source')):
                conn = db_manager.get_connection()
                try:
                    res = repair_article_dates(conn, table=table, group_by=group_by)
                except Exception as e:                      # table absente sur ce déploiement, etc.
                    logger.warning("[DATES] %s : %s", table, e)
                    res = {'repaired': 0, 'feeds': [], 'error': str(e)}
                finally:
                    conn.close()
                if res['repaired']:
                    logger.warning("[DATES] %s : %s ligne(s) redatée(s) ; sources les plus fautives : %s",
                                   table, res['repaired'], res['feeds'])
                out[table] = res
            return out
    except Exception as e:
        logger.error(f"[CELERY] Erreur repair_article_dates: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.fetch_social_auto',
                 time_limit=900, soft_time_limit=840)
def fetch_social_auto():
    """Collecte automatique réseaux sociaux (toutes les 2h) — délègue à social_tasks"""
    from Flask.tasks.social_tasks import fetch_and_analyze
    return fetch_and_analyze()


@celery_app.task(name='Flask.tasks.scheduled_tasks.build_osome_cache',
                 time_limit=2400, soft_time_limit=2340)
def build_osome_cache():
    """Reconstruit le cache Redis OSoME dashboard (toutes les 2h).
    Filet de sécurité : si la dernière analyse de propagation est ancienne (> 8 h, d'après l'état
    enregistré en base), relance l'analyse avant de reconstruire le cache. Ceci compense le fait
    que analyze_propagation peut ne pas être consommé."""
    try:
        logger.info("[CELERY] build_osome_cache START")
        app = _get_app()
        with app.app_context():
            _auto_heal_propagation(app)
            _build_osome_dashboard_cache(app)
            logger.info("[CELERY] build_osome_cache OK")
            return {'success': True}
    except Exception as e:
        logger.error("[CELERY] build_osome_cache erreur: %s", e)
        return {'success': False, 'error': str(e)}


def _get_propagation_detector(app):
    """Détecteur de propagation de l'application, ou une instance autonome."""
    detector = app.config.get('propagation_detector')
    if detector:
        return detector
    try:
        from Flask.propagation_detector import get_propagation_detector
        db_manager = app.config.get('db_manager')
        if db_manager:
            return get_propagation_detector(db_manager)
    except Exception as e:
        logger.warning("[OSOME] Impossible de créer le PropagationDetector: %s", e)
    return None


ANALYSIS_LOCK = 'osome:analysis:lock'
BACKFILL_LOCK = 'osome:backfill:lock'
# Le rattrapage tourne sur la file des tâches lourdes (> 300 s), servie par le slow-worker : sur la file
# `data` (2 places, partagée avec le bot de trading, les marchés, la sécurité…), chaque tronçon de 15 min
# aurait retiré une place à des tâches sensibles au temps.
BACKFILL_QUEUE = 'slow'


def _run_propagation_analysis(app, trigger, max_seconds=1500):
    """Analyse incrémentale des posts insérés depuis le dernier passage, sous verrou (une seule
    analyse à la fois). Renvoie le résumé, ou {'skipped': ...} si une analyse est déjà en cours."""
    from Flask import osome_pipeline
    detector = _get_propagation_detector(app)
    if not detector:
        return {'success': False, 'error': 'Aucun analyseur disponible'}
    with osome_pipeline.exclusive_run(redis_conn(), ANALYSIS_LOCK, ttl=2700) as acquired:
        if not acquired:
            logger.info("[OSOME] Analyse déjà en cours — passage ignoré (%s)", trigger)
            return {'success': True, 'skipped': 'analyse déjà en cours'}
        return detector.analyze_recent_posts(max_seconds=max_seconds, trigger=trigger)


def _auto_heal_propagation(app):
    """Relance l'analyse si la dernière est terminée depuis plus de ANALYSIS_STALE_HOURS (ou n'a jamais
    eu lieu), d'après l'état enregistré en base. Budget limité : le prochain passage continue au besoin."""
    from Flask import osome_pipeline
    try:
        db_manager = app.config.get('db_manager')
        if not db_manager:
            return
        last = osome_pipeline.get_state(db_manager, osome_pipeline.LAST_ANALYSIS_KEY)
        finished = osome_pipeline.to_dt((last or {}).get('finished_at'))
        age_h = (osome_pipeline.utc_now() - finished).total_seconds() / 3600 if finished else None
        if age_h is not None and age_h <= osome_pipeline.ANALYSIS_STALE_HOURS:
            logger.info("[OSOME-HEAL] Dernière analyse il y a %.1fh — pas de rattrapage", age_h)
            return
        logger.warning("[OSOME-HEAL] Dernière analyse: %s — lancement d'une analyse de rattrapage",
                       'jamais' if age_h is None else 'il y a %.1fh' % age_h)
        result = _run_propagation_analysis(app, trigger='watchdog', max_seconds=1200)
        logger.info("[OSOME-HEAL] Rattrapage: %s", result)
    except Exception as e:
        if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
            raise
        logger.error("[OSOME-HEAL] Erreur auto-heal: %s", e)


@celery_app.task(name='Flask.tasks.scheduled_tasks.analyze_propagation',
                 time_limit=2100, soft_time_limit=2040)
def analyze_propagation(trigger='beat'):
    """Analyse de propagation OSoME (4x/jour, et à la demande depuis la page : trigger='manual').
    Analyse les posts insérés depuis le dernier passage (suivi en base, voir Flask/osome_pipeline.py),
    puis reconstruit le cache dashboard. build_osome_cache sert de watchdog."""
    import traceback as tb_mod
    try:
        logger.info("[CELERY] [JOB] ====== ANALYSE PROPAGATION SOCIALE START ======")
        app = _get_app()
        with app.app_context():
            result = _run_propagation_analysis(app, trigger=trigger, max_seconds=1500)
            logger.info("[CELERY] Propagation: %s", result)
            if result.get('success') and not result.get('skipped'):
                _build_osome_dashboard_cache(app)
            return {'success': bool(result.get('success')),
                    'skipped': result.get('skipped'),
                    'detected': result.get('propagations_saved', 0),
                    'analyzed': result.get('posts_analyzed', 0),
                    'caught_up': result.get('caught_up'), 'backlog': result.get('backlog'),
                    'status': result.get('status'), 'seconds': result.get('seconds'),
                    'error': result.get('error')}
    except Exception as e:
        if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
            logger.warning("[CELERY] Propagation: limite de temps atteinte — le suivi est enregistré, le prochain passage reprend")
            raise
        logger.error("[CELERY] Erreur propagation: %s\n%s", e, tb_mod.format_exc())
        return {'success': False, 'error': str(e)}


def _requeue_backfill(since, until):
    """Remet le rattrapage en file d'attente pour le tronçon suivant (reprend où le curseur s'est arrêté)."""
    backfill_propagation.apply_async(kwargs={'since': since, 'until': until, 'dry_run': False},
                                     countdown=30, queue=BACKFILL_QUEUE)


@celery_app.task(name='Flask.tasks.scheduled_tasks.backfill_propagation', bind=True,
                 time_limit=1200, soft_time_limit=1140)
def backfill_propagation(self, since, until, dry_run=True):
    """Rattrapage : analyse les posts PUBLIÉS entre `since` (inclus) et `until` (exclu), au format
    AAAA-MM-JJ, quels que soient leur date d'insertion et le suivi d'avancement. Lancée à la main
    (page OSoME ou ligne de commande). `dry_run=True` (défaut) : n'écrit rien, estime le travail.
    Sinon la tâche travaille par tronçons de 15 min et se remet en file d'attente (file BACKFILL_QUEUE)
    jusqu'à la fin de la période : les autres tâches de cette file passent entre deux tronçons."""
    from Flask import osome_pipeline
    try:
        since_dt, until_dt = osome_pipeline.to_dt(since), osome_pipeline.to_dt(until)
        if not since_dt or not until_dt or not since_dt < until_dt:
            return {'success': False, 'error': "dates invalides : attendu AAAA-MM-JJ, 'since' < 'until'"}
        app = _get_app()
        with app.app_context():
            detector = _get_propagation_detector(app)
            if not detector:
                return {'success': False, 'error': 'Aucun analyseur disponible'}
            db_manager = app.config.get('db_manager')
            if dry_run:                  # la simulation n'écrit rien : pas de verrou, jamais « déjà en cours »
                result = osome_pipeline.backfill(detector, db_manager, since_dt, until_dt,
                                                 dry_run=True, max_seconds=900, sample=300)
            else:
                with osome_pipeline.exclusive_run(redis_conn(), BACKFILL_LOCK, ttl=1500) as acquired:
                    if not acquired:
                        return {'success': True, 'skipped': 'un rattrapage est déjà en cours'}
                    result = osome_pipeline.backfill(detector, db_manager, since_dt, until_dt,
                                                     dry_run=False, max_seconds=900, sample=300)
        if not dry_run and not result.get('done'):
            _requeue_backfill(since, until)
            result['chained'] = True
        result['success'] = True
        return result
    except Exception as e:
        if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
            if not dry_run:
                _requeue_backfill(since, until)
            raise
        logger.error("[CELERY] Erreur backfill_propagation: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.compare_candidate_modes', bind=True,
                 time_limit=1200, soft_time_limit=1140)
def compare_candidate_modes(self, since, until, sample=200, variants=True):
    """Simulation (n'écrit rien) : compare la recherche d'origine sur les 500 posts les plus récents (méthode d'origine) et
    sur toute la fenêtre temporelle (index en mémoire) pour un même échantillon de posts publiés entre `since` et
    `until` (AAAA-MM-JJ). Lancée à la main avant de modifier OSOME_CANDIDATE_MODE (`window` par défaut depuis le 5 octobre 2026),
    OSOME_ENTITY_MATCH, OSOME_MIN_LEXICAL ou les seuils (`variants=True` : le score est rejoué avec ces réglages)."""
    from Flask import osome_pipeline
    try:
        since_dt, until_dt = osome_pipeline.to_dt(since), osome_pipeline.to_dt(until)
        if not since_dt or not until_dt or not since_dt < until_dt:
            return {'success': False, 'error': "dates invalides : attendu AAAA-MM-JJ, 'since' < 'until'"}
        app = _get_app()
        with app.app_context():
            detector = _get_propagation_detector(app)
            if not detector:
                return {'success': False, 'error': 'Aucun analyseur disponible'}
            result = osome_pipeline.compare_candidate_modes(detector, app.config.get('db_manager'), since_dt, until_dt,
                                                            sample=int(sample), variants=bool(variants))
        result['success'] = True
        return result
    except Exception as e:
        if type(e).__name__ in ('SoftTimeLimitExceeded', 'TimeLimitExceeded'):
            raise
        logger.error("[CELERY] Erreur compare_candidate_modes: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


def _build_osome_dashboard_cache(app):
    """Construit le cache Redis osome:dashboard:latest et osome:propagation:latest
    après une analyse de propagation (au lieu de tout supprimer)."""
    import json
    from datetime import datetime
    try:
        r = redis_conn()
        if not r:
            logger.warning("[OSOME] Redis indisponible — cache dashboard non construit")
            return

        db_manager = app.config.get('db_manager')
        if not db_manager:
            logger.warning("[OSOME] db_manager absent — cache dashboard non construit")
            return

        # Dashboard : stats récentes
        dashboard = {'generated': datetime.utcnow().isoformat()}
        conn = None
        try:
            conn = db_manager.get_connection()
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM social_posts WHERE created_at > NOW() - INTERVAL '24 hours'")
            dashboard['posts_24h'] = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM social_propagation")
            dashboard['total_propagations'] = cur.fetchone()[0]
            cur.execute("SELECT AVG(propagation_speed_hours) FROM social_propagation")
            row = cur.fetchone()
            dashboard['avg_speed_hours'] = round(row[0], 2) if row[0] else 0
            cur.execute("""SELECT COUNT(*) FROM social_propagation
                          WHERE node_timestamp > NOW() - INTERVAL '7 days'""")
            dashboard['propagations_7d'] = cur.fetchone()[0]
        except Exception as e:
            logger.warning("[OSOME] Dashboard build erreur DB: %s", e)
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass

        redis_set('osome:dashboard:latest', dashboard, 21600)
        logger.info("[OSOME] Cache osome:dashboard:latest écrit (%d clés)", len(dashboard))
        # Tier-3
        try:
            from Flask.utils.redis_cache import persist_indicator
            persist_indicator('osome_dashboard', {
                'posts_24h': dashboard.get('posts_24h', 0),
                'propagations_7d': dashboard.get('propagations_7d', 0),
                'avg_speed_hours': dashboard.get('avg_speed_hours', 0),
            }, redis_key='ts:osome_dashboard', ttl=86400)
        except Exception:
            pass

        # Propagation : dernières détections
        try:
            conn = db_manager.get_connection()
            cur = conn.cursor()
            cur.execute("""
                SELECT origin_source, node_source, hop_distance,
                       propagation_speed_hours, node_timestamp
                FROM social_propagation
                ORDER BY node_timestamp DESC LIMIT 20
            """)
            rows = cur.fetchall()
            conn.close()
            propagations = []
            for row in rows:
                propagations.append({
                    'origin': row[0], 'node': row[1],
                    'hops': row[2], 'speed_h': row[3],
                    'ts': row[4].isoformat() if row[4] else None,
                })
            redis_set('osome:propagation:latest', propagations, 21600)
        except Exception as e:
            logger.warning("[OSOME] Propagation build erreur: %s", e)

        # Invalider les vieux caches
        r.delete('osome:stats')
        logger.info("[CELERY] Cache osome:dashboard:latest + osome:propagation:latest construits")
    except Exception as e:
        logger.warning("[CELERY] _build_osome_dashboard_cache: %s", e)


# ============================================================================
# OMEGA ENGINE
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.omega_sweep',
                 time_limit=1200, soft_time_limit=1140)
@_task_dedup(lock_ttl=300)
def omega_sweep():
    """Omega Engine sweep (toutes les 15 min)"""
    try:
        app = _get_app()
        with app.app_context():
            # Initialiser les singletons Omega avec l'app Flask
            # (nécessaire dans le worker Celery où init_app n'est pas appelé)
            from Flask.lib.omega_memory import omega_memory
            from Flask.lib.omega_collector import omega_collector
            if not omega_memory._ready:
                omega_memory.init_app(app)
            if not omega_collector._app:
                omega_collector.init_app(app)

            result = omega_collector.run_sweep()
        direction  = result.get('direction', 'STABLE')
        n_critical = result.get('critical_count', 0)
        n_high     = result.get('high_count', 0)

        # Phase 0 : écrire omega:latest dans Redis AVANT le rebuild graphe. Le niveau n'est pas encore calculé : absent,
        # statut 'pending' (O0, audit du 22/10/2026 ; avant : « STABLE » écrit d'office, lu comme une mesure par le
        # graphe, l'Investo-Meter et le tableau de bord pendant la reconstruction). Le niveau final est dans
        # omega:risk_level:last.
        result['risk_level'] = None
        result['risk_level_status'] = 'pending'
        try:
            redis_set('omega:latest', result, ttl=1800)
        except Exception as _ol:
            logger.debug('[CELERY] omega:latest Redis write: %s', _ol)

        # Rebuild du graphe causal (Toile OMEGA) + score de résonance
        resonance = None
        try:
            from Flask.lib.omega_graph import build_omega_graph
            graph = build_omega_graph()
            redis_set('omega:network_graph', graph, 2400)  # TTL 40 min (2.5× Beat interval)

            # Appreciations directionnelles servies au Trade-Bot (§5.7 : les
            # directions viennent du moteur d'intelligence)
            try:
                from Flask.lib.omega_directions import publish_directions
                publish_directions(graph)
            except Exception as _dir_err:
                logger.warning('[CELERY] omega directions: %s', _dir_err)

            # Signal d'OMEGA par pays, un point par jour (étude multi-blocs, addendum 103, P12) : lu par l'archive
            try:
                from Flask.lib.omega_country_signal import record as _record_country_signal
                _record_country_signal(graph, redis_get, redis_set)
            except Exception as _cs_err:
                logger.warning('[CELERY] omega country signal: %s', _cs_err)

            # Persistance disque — rechargeable après restart système
            try:
                import json as _json
                from pathlib import Path as _Path
                _disk = _Path(__file__).parent.parent / 'instance' / 'omega_graph_cache.json'
                _disk.parent.mkdir(parents=True, exist_ok=True)
                _disk.write_text(_json.dumps(graph, ensure_ascii=False, default=str), encoding='utf-8')
            except Exception as _de:
                logger.debug('[CELERY] omega graph disk persist: %s', _de)

            # Phase 5 : Historique temporel + Score de résonance
            from Flask.lib.omega_resonance_scorer import compute_resonance_score, update_node_history
            update_node_history(graph.get('nodes', []))
            resonance = compute_resonance_score(graph)
            redis_set('omega:resonance:score', resonance.to_dict(), ttl=1800)
            result['resonance'] = {
                'amplitude': resonance.amplitude,
                'convergent_paths': resonance.convergent_paths,
                'vibrating_count': resonance.vibrating_count,
                'temporal_decay_active': resonance.temporal_decay_active,
            }
        except Exception as _ge:
            logger.debug('[CELERY] omega graph/resonance: %s', _ge)

        # ── Phase III-3 : Validation Archiviste ─────────────────────────
        archiviste_validation = None
        archiviste_boost = 0
        try:
            from Flask.lib.omega_engine import validate_with_archiviste
            archiviste_validation = validate_with_archiviste(
                result.get('changes', []), direction
            )
            archiviste_boost = archiviste_validation.get('archiviste_boost', 0)
            # Chaque precedent reconnu devient une chaine causale actuelle (analogie),
            # integree au graphe OMEGA et reliee a son analogue historique
            analogies = []
            try:
                from Flask.lib.omega_engine import record_analogy_chains
                analogies = record_analogy_chains(archiviste_validation)
            except Exception as _an:
                logger.debug('[CELERY] Analogies III-3: %s', _an)

            if archiviste_validation.get('precedents_found', 0) or archiviste_validation.get('novel_patterns', 0):
                result['archiviste'] = {
                    'precedents': archiviste_validation['precedents_found'],
                    'novel': archiviste_validation['novel_patterns'],
                    'boost': archiviste_boost,
                    'external_hits': archiviste_validation.get('external_hits', 0),
                    'analogies': [
                        {'chain_id': a['chain_id'],
                         'metric': a['historical_examples'][0]['metric'],
                         'analogue': a['historical_examples'][0]['analogue_chain_id'],
                         'confidence': a['confidence']}
                        for a in analogies
                    ],
                }

            # Déclencher recherche externe async pour patterns sans précédent local
            if archiviste_validation.get('novel_patterns', 0) > 0:
                for d in archiviste_validation.get('details', []):
                    if d.get('status') == 'novel_pattern' and d.get('external_results', 0) == 0:
                        try:
                            omega_archiviste_deep_search.apply_async(
                                args=[d['metric'], d['severity']],
                                queue='data',
                                expires=600,
                            )
                            logger.info('[CELERY] Deep search lancé pour %s (%s)',
                                        d['metric'], d['severity'])
                        except Exception:
                            pass
        except Exception as _av:
            logger.debug('[CELERY] Archiviste validation: %s', _av)

        # Calculer risk_level unifié (delta + résonance + corrélations V2 + Archiviste III-3)
        # Seuls les changements qui vont vers le risque fondent le niveau (O0) : une baisse ou un compteur neutre ne le
        # relèvent plus (critical_count et high_count, publiés tels quels, comptent tous les changements)
        from Flask.lib.omega_engine import compute_risk_level, escalation_counts
        esc_critical, esc_high = escalation_counts(result.get('changes', []))
        result['escalation_counts'] = {'critical': esc_critical, 'high': esc_high}
        risk_level = compute_risk_level(
            esc_critical, esc_high, direction,
            resonance_amplitude=resonance.amplitude if resonance else 0.0,
            convergent_paths=resonance.convergent_paths if resonance else 0,
            changes=result.get('changes', []),
            archiviste_boost=archiviste_boost,
        )
        result['risk_level'] = risk_level
        result['risk_level_status'] = 'final'

        # Re-écrire omega:latest avec le risk_level final
        try:
            redis_set('omega:latest', result, ttl=1800)
        except Exception:
            pass

        # Tier-3 : archiver les indicateurs OMEGA pour pattern detection
        try:
            from Flask.utils.redis_cache import persist_indicator
            persist_indicator('omega_risk', {
                'risk_level': risk_level, 'direction': direction,
                'critical_count': n_critical, 'high_count': n_high,
                'resonance_amplitude': resonance.amplitude if resonance else 0,
                'convergent_paths': resonance.convergent_paths if resonance else 0,
            }, redis_key='ts:omega_risk', ttl=86400)
            if resonance:
                persist_indicator('omega_resonance', resonance.to_dict(),
                                  redis_key='ts:omega_resonance', ttl=86400)
        except Exception as _t3:
            logger.debug('[CACHE:T3] omega persist: %s', _t3)

        _res_str = f" resonance={resonance.amplitude:.2f}/{resonance.convergent_paths}conv" if resonance else ''
        logger.info(f"[OK] [CELERY] Omega sweep: direction={direction} risk={risk_level} critical={n_critical} high={n_high}{_res_str}")

        # ── Phase III : log des alertes ESCALATING pour hit rate ─────────────
        if direction == 'ESCALATING' and risk_level in ('HIGH', 'CRITICAL'):
            try:
                from Flask.lib.omega_engine import log_escalation_event
                # Extraire les métriques déclencheuses
                trigger_metrics = {}
                for c in result.get('changes', []):
                    if isinstance(c, dict) and c.get('severity') in ('critical', 'high'):
                        trigger_metrics[c['key']] = c.get('pct_change', c.get('abs_change', 0))
                # Snapshot des valeurs actuelles
                snap = {}
                for c in result.get('changes', []):
                    if isinstance(c, dict) and c.get('key'):
                        snap[c['key']] = c.get('current', 0)
                log_escalation_event(direction, risk_level, snap, trigger_metrics)
            except Exception as _hr:
                logger.debug('[CELERY] Hit rate log: %s', _hr)

        # ── Déclenchement DS_Agent si escalade de niveau ─────────────────────
        _lvls = ['STABLE', 'ELEVATED', 'HIGH', 'CRITICAL']
        try:
            _r2 = redis_conn()
            last_level = (_r2.get('omega:risk_level:last') if _r2 else None) or 'STABLE'
            if _r2:
                _r2.set('omega:risk_level:last', risk_level, ex=3600)
            if _lvls.index(risk_level) > _lvls.index(last_level):
                logger.info(
                    '[CELERY] Omega level escalade %s→%s — déclenchement DS_Agent',
                    last_level, risk_level,
                )
                from Flask.tasks.ds_agent_tasks import ds_agent_cycle
                ds_agent_cycle.apply_async(queue='llm')
        except Exception as _te:
            logger.debug('[CELERY] Omega level trigger DS_Agent: %s', _te)

        # SSE notification
        try:
            from Flask.modules.core.omega_routes import notify_sse_clients
            notify_sse_clients(result)
        except Exception:
            pass

        # ── Pattern Engine : enregistrement snapshot causal si triggers ──
        try:
            from Flask.tasks.pattern_tasks import record_causal_snapshot
            record_causal_snapshot.apply_async(queue='data', expires=600)
        except Exception as _pe:
            logger.debug('[CELERY] Pattern Engine trigger: %s', _pe)

        # ── Pattern Engine : concordance avec templates valides ──
        try:
            from Flask.tasks.pattern_tasks import compute_pattern_concordance
            compute_pattern_concordance.apply_async(queue='data', expires=600)
        except Exception as _pc:
            logger.debug('[CELERY] Pattern Engine concordance: %s', _pc)

        # Alertes push Telegram + Discord
        try:
            from Flask.lib.alerts.alert_evaluator import alert_evaluator
            from Flask.lib.alerts.telegram_bot import telegram_alerter
            from Flask.lib.alerts.discord_bot import discord_alerter
            decision = alert_evaluator.evaluate(result, resonance=result.get('resonance'))
            if decision.should_alert:
                tg_ok = telegram_alerter.send_alert(decision)
                dc_ok = discord_alerter.send_alert(decision)
                logger.info(f"[CELERY] Alerte envoyée tier={decision.tier} tg={tg_ok} dc={dc_ok}")
        except Exception as e:
            logger.debug(f"[CELERY] Alertes push non envoyées: {e}")

        # ── Pattern Engine : injecter concordance dans omega:latest ──
        try:
            conc = redis_get('pattern:concordance:latest')
            if conc and conc.get('injection_ready'):
                top = conc['matches'][0]
                result['pattern_concordance'] = {
                    'type': top['pattern_type'],
                    'score': top['concordance_score'],
                    'chains': top.get('chain_count', 0),
                    'outcome': top.get('avg_outcome', {}),
                }
                redis_set('omega:latest', result, ttl=1800)
        except Exception:
            pass

        return {'success': True, 'direction': direction, 'risk_level': risk_level}
    except Exception as e:
        logger.error(f"[CELERY] Erreur Omega sweep: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.scheduled_tasks.evaluate_omega_hit_rate_task',
    time_limit=120,
    soft_time_limit=100,
)
@_task_dedup(lock_ttl=120)
def evaluate_omega_hit_rate_task():
    """Evalue le hit rate des alertes ESCALATING (1x/jour 6h00)."""
    try:
        from Flask.lib.omega_engine import evaluate_hit_rate
        result = evaluate_hit_rate()
        # Archiver en Tier-3 pour historique
        if result.get('total', 0) > 0:
            from Flask.utils.redis_cache import persist_indicator
            persist_indicator('omega_alert_accuracy', result,
                              redis_key='ts:omega_alert_accuracy', ttl=604800)
        logger.info('[OK] [CELERY] Hit rate: %d alerts, %.1f%% hits',
                    result.get('total', 0), result.get('hit_rate', 0) * 100)
        return result
    except Exception as e:
        logger.error('[CELERY] Hit rate evaluation error: %s', e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.scheduled_tasks.omega_archiviste_deep_search',
    time_limit=120,
    soft_time_limit=100,
)
def omega_archiviste_deep_search(metric_key: str, severity: str):
    """III-3 externe : Recherche de précédents historiques via 7 APIs Archiviste.

    Appelé quand OMEGA détecte un pattern significatif sans précédent local.
    Résultats cachés dans Redis (TTL 48h) pour les sweeps suivants.
    """
    try:
        from Flask.lib.omega_engine import search_external_precedents, \
            EXTERNAL_PRECEDENT_KEY_PREFIX, EXTERNAL_PRECEDENT_TTL
        result = search_external_precedents(metric_key, severity)
        if result.get('total_results', 0) > 0:
            redis_set(
                f'{EXTERNAL_PRECEDENT_KEY_PREFIX}{metric_key}',
                result,
                EXTERNAL_PRECEDENT_TTL,
            )
        logger.info('[OK] [CELERY] Archiviste deep search %s: %d résultats de %s',
                    metric_key, result.get('total_results', 0),
                    ', '.join(result.get('sources', [])))
        return result
    except Exception as e:
        logger.error('[CELERY] Archiviste deep search %s error: %s', metric_key, e)
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.scheduled_tasks.recalibrate_omega_thresholds_task',
    time_limit=120,
    soft_time_limit=100,
)
@_task_dedup(lock_ttl=120)
def recalibrate_omega_thresholds_task():
    """III-4 : Recalibre les seuils OMEGA à partir du hit rate (1x/jour après hit rate)."""
    try:
        from Flask.lib.omega_engine import recalibrate_thresholds
        result = recalibrate_thresholds()
        logger.info('[OK] [CELERY] Seuils recalibrés: %d ajustements, miss_rate=%.1f%%',
                    result.get('adjustments', 0), result.get('miss_rate', 0) * 100)
        return result
    except Exception as e:
        logger.error('[CELERY] Threshold recalibration error: %s', e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# FLUX STRATÉGIQUES
# ============================================================================

def _flux_alerts_trace(stats=None, error=None):
    """Trace du dernier passage du générateur d'alertes des flux (`flux:alerts:last_run`, 7 jours) : sans elle, « a tourné sans
    rien produire » est indiscernable de « n'a jamais tourné » (page des alertes : bandeau + état vide honnête)."""
    try:
        from datetime import datetime
        payload = {'at': datetime.utcnow().isoformat() + 'Z', 'error': error}
        if stats:
            payload['stats'] = {k: v for k, v in stats.items() if k != 'unavailable'}
            payload['unavailable'] = list(stats.get('unavailable') or [])
        redis_set('flux:alerts:last_run', payload, 7 * 86400)
    except Exception as e:
        logger.debug(f"[CELERY] trace flux alertes non écrite: {e}")


@celery_app.task(
    name='Flask.tasks.scheduled_tasks.generate_flux_alerts',
    time_limit=600,
    soft_time_limit=540,
)
@_task_dedup(lock_ttl=600)
def generate_flux_alerts():
    """Génération alertes Flux Stratégiques (2x/jour 8h15+20h15, après GDELT signals)"""
    try:
        logger.info("[CELERY] [JOB] Alertes Flux Stratégiques...")
        from Flask.fluxStrategiques.alerts_generator import FluxAlertsGenerator, PRIORITY_MATERIALS
        # Avec le contexte de l'application (avant : générateur « sans app » partagé par le processus → orchestrateur de
        # prix, connecteur GDELT et base partagée introuvables, 3 sources sur 4 muettes) + trace du passage dans Redis
        app = _get_app()
        with app.app_context():
            generator = FluxAlertsGenerator(app)
            stats = generator.run()
        if stats:
            total = stats["gdelt_alerts"] + stats["rss_alerts"] + stats["price_alerts"] + stats["risk_alerts"]
            logger.info(f"[OK] [CELERY] Flux alertes: {total}")
            _flux_alerts_trace(stats)

        # Pré-chauffer le cache Redis GDELT par matériau (TTL 6h)
        # Permet aux routes /api/gdelt/alerts/<code> de répondre en <1ms
        try:
            from Flask.fluxStrategiques.gdelt_severity import severity_from_tone, severity_score
            _type_map = {
                "shortage": "Penurie", "shortfall": "Deficit",
                "disruption": "Perturbation", "embargo": "Embargo",
                "sanction": "Sanction", "export ban": "Restriction export",
                "import ban": "Restriction import", "supply chain": "Chaine logistique",
                "crisis": "Crise", "rationing": "Rationnement",
                "stockout": "Rupture stock", "production halt": "Arret production",
                "mine closure": "Fermeture mine", "labor strike": "Greve",
                "logistics issue": "Probleme logistique",
            }
            # Pré-chauffer flux:gdelt:alerts:{CODE} depuis flux:gdelt:risk:{CODE}
            # (données déjà pré-calculées par precompute_flux_gdelt_signals → 0 appel API)
            warmed = 0
            for _code in PRIORITY_MATERIALS:
                try:
                    _risk_data = redis_get(f"flux:gdelt:risk:{_code}")
                    if not _risk_data:
                        continue
                    _fmt = []
                    for detail in _risk_data.get('details', []):
                        sev = severity_from_tone(detail.get('tone'))      # ton absent : gravité absente (avant : « MEDIUM »)
                        _fmt.append({
                            "event_type": _type_map.get(sev.lower(), "Evenement") if sev else "Evenement",
                            "location": detail.get("country", "Source inconnue"),
                            "severity": severity_score(sev),
                            "description": detail.get("title", ""),
                            "impact": sev.lower() if sev else None,
                            "source_url": detail.get("source_url", ""),
                            "date": detail.get("date", ""),
                        })
                    _payload = {
                        "success": True, "material": _code,
                        "alerts": _fmt, "count": len(_fmt),
                        "source": "GDELT Project"
                    }
                    redis_set(f"flux:gdelt:alerts:{_code}", _payload, 21600)
                    warmed += 1
                except Exception as _e:
                    logger.debug("[CELERY] GDELT Redis pre-warm %s: %s", _code, _e)
            logger.info("[OK] [CELERY] GDELT alerts Redis: %d/%d matériaux (depuis cache risk)",
                        warmed, len(PRIORITY_MATERIALS))
        except Exception as _e:
            logger.debug("[CELERY] Redis pré-warm GDELT global: %s", _e)

        return {'success': True, 'stats': stats}
    except Exception as e:
        logger.error(f"[CELERY] Erreur flux alertes: {e}", exc_info=True)
        _flux_alerts_trace(error=str(e))
        return {'success': False, 'error': str(e)}


@celery_app.task(
    name='Flask.tasks.scheduled_tasks.precompute_flux_prices',
    time_limit=600,
    soft_time_limit=540,
)
@_task_dedup(lock_ttl=600)
def precompute_flux_prices():
    """
    Pré-calcule les prix YFinance (all-indices, all-materials) et Alpha Vantage
    (COPPER, ALUMINUM, WTI, NICKEL, ZINC) pour les routes Flux Stratégiques.
    Toutes les 2h à :15. Stocke dans Redis TTL 3h.
    """
    try:
        logger.info("[CELERY] [JOB] Pré-calcul flux prices (YF + AV)...")
        app = _get_app()
        with app.app_context():
            computed, errors = 0, 0

            # ── YFinance all-indices ──────────────────────────────────────────
            try:
                from Flask.modules.economic.connectors.yfinance import YFinanceConnector
                yf = YFinanceConnector()
                data = yf.get_all_indices()
                if data:
                    redis_set("flux:prices:yf:all_indices", {"success": True, "data": data}, 10800)
                    computed += 1
            except Exception as e:
                logger.warning(f"[CELERY] flux prices yf all-indices: {e}")
                errors += 1

            # ── YFinance all-materials ────────────────────────────────────────
            try:
                data = yf.get_all_strategic_materials()
                if data:
                    redis_set("flux:prices:yf:all_materials", {"success": True, "data": data}, 10800)
                    computed += 1
            except Exception as e:
                logger.warning(f"[CELERY] flux prices yf all-materials: {e}")
                errors += 1

            # ── Commodités via yFinance (remplace Alpha Vantage, sans quota) ─
            try:
                import time as _time
                import yfinance as _yf
                # Mapping AV commodity name → yFinance ticker + unit
                _AV_TO_YF = {
                    'COPPER':      ('HG=F', 'USD/lb'),
                    'ALUMINUM':    ('ALI=F', 'USD/metric ton'),
                    'WTI':         ('CL=F', 'USD/barrel'),
                    'BRENT':       ('BZ=F', 'USD/barrel'),
                    'NATURAL_GAS': ('NG=F', 'USD/MMBtu'),
                    'WHEAT':       ('ZW=F', 'USD/bushel'),
                    'CORN':        ('ZC=F', 'USD/bushel'),
                    'SUGAR':       ('SB=F', 'USD/lb'),
                    'COFFEE':      ('KC=F', 'USD/lb'),
                    'COTTON':      ('CT=F', 'USD/lb'),
                }
                for av_name, (yf_ticker, unit) in _AV_TO_YF.items():
                    try:
                        ticker = _yf.Ticker(yf_ticker)
                        hist = ticker.history(period='5d')
                        if hist is not None and not hist.empty and len(hist) >= 1:
                            price = float(hist['Close'].iloc[-1])
                            prev = float(hist['Close'].iloc[-2]) if len(hist) >= 2 else price
                            change_pct = ((price - prev) / prev * 100) if prev else 0.0
                            av_compat = {
                                'price': round(price, 4),
                                'value': round(price, 4),
                                'unit': unit,
                                'change_percent': round(change_pct, 2),
                                'date': hist.index[-1].strftime('%Y-%m-%d'),
                                'source': 'yfinance',
                                'yf_ticker': yf_ticker,
                            }
                            redis_set(f"flux:prices:av:{av_name}", {"success": True, "data": av_compat}, 14400)
                            computed += 1
                        _time.sleep(0.3)
                    except Exception as e:
                        logger.debug(f"[CELERY] flux prices yf->av {av_name} ({yf_ticker}): {e}")
                        errors += 1

                # ETFs materiaux + chimiques via yFinance
                _ETF_LIST = ['LIT', 'REMX', 'BATT', 'SOXX', 'URA', 'COPX', 'IYM', 'XLB']
                for etf_sym in _ETF_LIST:
                    try:
                        ticker = _yf.Ticker(etf_sym)
                        hist = ticker.history(period='5d')
                        if hist is not None and not hist.empty and len(hist) >= 1:
                            price = float(hist['Close'].iloc[-1])
                            prev = float(hist['Close'].iloc[-2]) if len(hist) >= 2 else price
                            change_pct = ((price - prev) / prev * 100) if prev else 0.0
                            etf_data = {
                                'price': round(price, 2),
                                'change_percent': round(change_pct, 2),
                                'date': hist.index[-1].strftime('%Y-%m-%d'),
                                'source': 'yfinance',
                            }
                            redis_set(f"flux:prices:av:etf:{etf_sym}", {"success": True, "data": etf_data}, 14400)
                            computed += 1
                        _time.sleep(0.3)
                    except Exception as e:
                        logger.debug(f"[CELERY] flux prices yf ETF {etf_sym}: {e}")
                        errors += 1

                logger.info(f"[CELERY] Commodites+ETFs via yFinance: {computed} cles")
            except Exception as e:
                logger.warning(f"[CELERY] flux prices yFinance commodites: {e}")
                errors += 1

            logger.info(f"[OK] [CELERY] flux prices: {computed} clés Redis peuplées, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_flux_prices: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_flux_macro',
                 soft_time_limit=300, time_limit=360)
@_task_dedup(lock_ttl=600)
def precompute_flux_macro():
    """
    Pré-calcule les 4 endpoints FRED agrégés (snapshot, risk, trade, commodities).
    Toutes les 6h à :00. Stocke dans Redis TTL 25h.
    """
    try:
        logger.info("[CELERY] [JOB] Pré-calcul flux macro FRED...")
        app = _get_app()
        with app.app_context():
            computed, errors = 0, 0

            try:
                from Flask.fluxStrategiques.indicators.fred_connector import FREDConnector
                fred = FREDConnector()

                # Appel unique par endpoint — évite double appel API dans les lambdas
                tasks_fred = [
                    ("flux:macro:fred:snapshot",   "snapshot", fred.get_economic_snapshot),
                    ("flux:macro:fred:risk",        "data",     fred.get_risk_indicators),
                    ("flux:macro:fred:trade",       "data",     fred.get_trade_balance),
                    ("flux:macro:fred:commodities", "data",     fred.get_commodity_indices),
                ]
                for rk, field, fn in tasks_fred:
                    try:
                        raw = fn()  # un seul appel API
                        payload = {"success": True, field: raw}
                        if isinstance(raw, list):
                            payload["count"] = len(raw)
                        redis_set(rk, payload, 90000)  # TTL 25h
                        computed += 1
                        logger.debug(f"[CELERY] flux macro: {rk} peuplé")
                    except Exception as e:
                        logger.warning(f"[CELERY] flux macro {rk}: {e}")
                        errors += 1
            except Exception as e:
                logger.warning(f"[CELERY] FREDConnector init: {e}")
                errors += 1

            logger.info(f"[OK] [CELERY] flux macro FRED: {computed}/4 clés peuplées, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_flux_macro: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# TERMINAL FINANCIER — Ticker Band & Market Movers (zéro appel API externe)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_ticker_band',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=120)
def precompute_ticker_band():
    """Assemble le bandeau ticker à partir des données d'indices déjà en cache."""
    import json
    TICKER_SYMBOLS = [
        ('^DJI',      'US 30'),
        ('^GSPC',     'S&P 500'),
        ('^IXIC',     'Nasdaq'),
        ('^FCHI',     'CAC 40'),
        ('^GDAXI',    'DAX'),
        ('^FTSE',     'FTSE 100'),
        ('^N225',     'Nikkei'),
        ('^VIX',      'VIX'),
        ('DX-Y.NYB',  'DXY'),
        ('GC=F',      'Gold'),
        ('CL=F',      'WTI'),
        ('BTC-USD',   'BTC'),
    ]
    try:
        app = _get_app()
        with app.app_context():
            market_service = app.config.get('market_service')
            commodity_service = app.config.get('commodity_service')
            if not market_service:
                return {'success': False, 'error': 'market_service not available'}

            # Lire les indices depuis le cache DB (pas d'appel API)
            indices = market_service.get_all_indices(cache_only=True) or []
            commodities = (commodity_service.get_all_commodities(cache_only=True) or []) if commodity_service else []

            # Construire un lookup symbol → données
            lookup = {}
            for item in indices + commodities:
                sym = item.get('symbol', '')
                lookup[sym] = item

            # VIX fallback FRED — seulement si yFinance n'a pas fourni ^VIX
            if '^VIX' not in lookup:
                vix_raw = redis_get('flux:macro:fred:risk')
                if vix_raw and isinstance(vix_raw, dict):
                    vix_data = vix_raw.get('data', vix_raw)
                    if isinstance(vix_data, dict) and 'VIXCLS' in vix_data:
                        vix_info = vix_data['VIXCLS']
                        # Variation inconnue (une seule observation FRED lue) : absente, jamais 0 (audit en ligne, S2)
                        lookup['^VIX'] = {
                            'symbol': '^VIX', 'name': 'VIX',
                            'current_price': vix_info.get('latest_value'),
                        }

            # BTC-USD depuis yfinance (absent des indices/commodités)
            if 'BTC-USD' not in lookup:
                try:
                    from Flask.modules.economic.connectors.yfinance import YFinanceConnector
                    yf = YFinanceConnector()
                    btc = yf.get_index_data('BTC-USD')
                    if btc.get('success'):
                        lookup['BTC-USD'] = btc
                except Exception as e:
                    logger.warning(f"[CELERY] BTC-USD fallback yfinance: {e}")

            band = ticker_band_rows(lookup, TICKER_SYMBOLS)

            redis_set('economic:ticker_band', {'success': True, 'data': band}, 43200)
            logger.info(f"[OK] [CELERY] Ticker band: {len(band)} items en cache Redis")
            return {'success': True, 'count': len(band)}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_ticker_band: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


def _finite(v):
    """Nombre fini, ou None : une valeur absente ou illisible ne devient jamais 0 (règle 1)."""
    import math
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _first_finite(item, *keys):
    """Première valeur numérique parmi les clés ; un 0 mesuré est gardé (pas de `or`)."""
    for k in keys:
        v = _finite(item.get(k))
        if v is not None:
            return v
    return None


def ticker_band_rows(lookup, symbols):
    """Lignes du bandeau : prix, variation et variation en % lus tels quels, None quand la source ne les donne pas.
    Audit en ligne du 21/12/2026 (S2) : `... or 0` affichait +0,00 % pour toute variation absente (VIX : 0 écrit)."""
    band = []
    for sym, display_name in symbols:
        item = lookup.get(sym)
        if not isinstance(item, dict):
            continue
        price = _first_finite(item, 'current_price', 'price', 'latest_value')
        if price is None:
            continue                    # sans prix, pas de ligne
        band.append({
            'symbol': sym,
            'name': display_name,
            'price': price,
            'change': _first_finite(item, 'change', 'price_change'),
            'change_pct': _first_finite(item, 'change_pct', 'change_percent'),
        })
    return band


def movers_payload(items):
    """Hausses, baisses et « plus actifs ». Les plus actifs ne se classent que sur des volumes mesurés ; sans volume
    (indices, contrats continus), la liste est vide et le dit. Audit en ligne du 21/12/2026 (S2) : volume absent → 0,
    et la liste était triée sur des zéros."""
    all_items = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        pct = _first_finite(item, 'change_pct', 'change_percent')
        if pct is None:
            continue
        vol = _finite(item.get('volume'))
        all_items.append({
            'name': item.get('name') or item.get('symbol', '?'),
            'symbol': item.get('symbol', ''),
            'last': _first_finite(item, 'current_price', 'price'),
            'change_pct': round(pct, 2),
            'volume': int(vol) if vol is not None and vol > 0 else None,
        })
    gainers = sorted([i for i in all_items if i['change_pct'] > 0], key=lambda x: x['change_pct'], reverse=True)[:15]
    losers = sorted([i for i in all_items if i['change_pct'] < 0], key=lambda x: x['change_pct'])[:15]
    with_volume = [i for i in all_items if i['volume'] is not None]
    active = sorted(with_volume, key=lambda x: x['volume'], reverse=True)[:15]
    payload = {
        'success': True,
        'gainers': gainers,
        'losers': losers,
        'active': active,
        'total': len(all_items),
    }
    if not active:
        payload['active_note'] = 'Volumes non disponibles : indices et matières premières en cache sans volume échangé.'
    return payload


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_market_movers',
                 soft_time_limit=60, time_limit=90)
@_task_dedup(lock_ttl=120)
def precompute_market_movers():
    """Trie les indices/commodités en cache par variation et volume → gainers/losers/active."""
    try:
        app = _get_app()
        with app.app_context():
            market_service = app.config.get('market_service')
            commodity_service = app.config.get('commodity_service')
            if not market_service:
                return {'success': False, 'error': 'market_service not available'}

            indices = market_service.get_all_indices(cache_only=True) or []
            commodities = (commodity_service.get_all_commodities(cache_only=True) or []) if commodity_service else []

            payload = movers_payload(indices + commodities)
            redis_set('economic:movers:all', payload, 43200)
            logger.info(f"[OK] [CELERY] Market movers: {len(payload['gainers'])}g/{len(payload['losers'])}l/"
                        f"{len(payload['active'])}a sur {payload['total']} items")
            return {'success': True, 'total': payload['total']}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_market_movers: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_fred_bankrate',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def precompute_fred_bankrate():
    """Pré-calcule les séries FRED Bankrate Monitor + coûts travail + dette."""
    try:
        logger.info("[CELERY] [JOB] Pré-calcul FRED bankrate/labor/debt...")
        app = _get_app()
        with app.app_context():
            computed, errors = 0, 0
            try:
                from Flask.modules.economic.connectors.fred import FREDConnector
                fred = FREDConnector()

                # Bankrate Monitor
                try:
                    bankrate = fred.get_bankrate_monitor()
                    redis_set('flux:macro:fred:bankrate', {'success': True, 'data': bankrate}, 90000)
                    computed += 1
                except Exception as e:
                    logger.warning(f"[CELERY] FRED bankrate: {e}")
                    errors += 1

                # Labor + Debt
                try:
                    labor_debt = fred.get_labor_and_debt()
                    redis_set('flux:macro:fred:labor_debt', {'success': True, 'data': labor_debt}, 90000)
                    computed += 1
                except Exception as e:
                    logger.warning(f"[CELERY] FRED labor_debt: {e}")
                    errors += 1

                # Treasury curve
                try:
                    curve = fred.get_treasury_curve()
                    redis_set('flux:macro:fred:treasury_curve', {'success': True, 'data': curve}, 90000)
                    computed += 1
                except Exception as e:
                    logger.warning(f"[CELERY] FRED treasury_curve: {e}")
                    errors += 1

            except Exception as e:
                logger.warning(f"[CELERY] FREDConnector init: {e}")
                errors += 1

            logger.info(f"[OK] [CELERY] FRED bankrate: {computed}/3 clés peuplées, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_fred_bankrate: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_fred_us_macro',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def precompute_fred_us_macro():
    """Pré-calcule les séries FRED US macro : CPI components, consumer, manufacturing, credit, TIC, housing, energy."""
    try:
        logger.info("[CELERY] [JOB] Pré-calcul FRED US macro (7 groupes)...")
        app = _get_app()
        with app.app_context():
            computed, errors = 0, 0
            try:
                from Flask.modules.economic.connectors.fred import FREDConnector
                fred = FREDConnector()

                groups = [
                    ('flux:macro:fred:cpi_components', 'get_us_cpi_components'),
                    ('flux:macro:fred:consumer', 'get_consumer_indicators'),
                    ('flux:macro:fred:manufacturing', 'get_manufacturing'),
                    ('flux:macro:fred:credit', 'get_consumer_credit'),
                    ('flux:macro:fred:tic', 'get_tic_flows'),
                    ('flux:macro:fred:housing', 'get_housing'),
                    ('flux:macro:fred:energy', 'get_group'),
                ]

                for redis_key, method_name in groups:
                    try:
                        if method_name == 'get_group':
                            data = fred.get_group('energy')
                        else:
                            data = getattr(fred, method_name)()
                        redis_set(redis_key, {'success': True, 'data': data}, 90000)
                        computed += 1
                    except Exception as e:
                        logger.warning(f"[CELERY] FRED {redis_key}: {e}")
                        errors += 1

            except Exception as e:
                logger.warning(f"[CELERY] FREDConnector init: {e}")
                errors += 1

            logger.info(f"[OK] [CELERY] FRED US macro: {computed}/7 clés peuplées, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_fred_us_macro: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_fred_real_rates',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def precompute_fred_real_rates():
    """Pre-calcule taux reels TIPS, breakeven inflation et politique FED (bilan, reverse repo, SOFR, term premium).
    Chaine causale Trade-Bot : FED policy -> taux reels -> fuite actifs reels -> smart money -> contagion."""
    try:
        logger.info("[CELERY] [JOB] Pre-calcul FRED real rates + FED policy (3 groupes)...")
        app = _get_app()
        with app.app_context():
            computed, errors = 0, 0
            try:
                from Flask.modules.economic.connectors.fred import FREDConnector
                fred = FREDConnector()

                groups = [
                    ('flux:macro:fred:real_rates', 'real_rates'),
                    ('flux:macro:fred:breakeven', 'breakeven_inflation'),
                    ('flux:macro:fred:fed_policy', 'fed_policy'),
                ]

                for redis_key, group_name in groups:
                    try:
                        data = fred.get_group(group_name)
                        # FI-02 : TTL 25h (au lieu de 6h) — Beat tourne 1x/jour, evite 18h sans donnee
                        redis_set(redis_key, {'success': True, 'data': data, 'group': group_name}, 90000)
                        computed += 1
                    except Exception as e:
                        logger.warning(f"[CELERY] FRED {redis_key}: {e}")
                        errors += 1

            except Exception as e:
                logger.warning(f"[CELERY] FREDConnector init: {e}")
                errors += 1

            logger.info(f"[OK] [CELERY] FRED real rates: {computed}/3 cles peuplees, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_fred_real_rates: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_fred_sovereign_bonds',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def precompute_fred_sovereign_bonds():
    """Collecte rendements souverains G7 + taux carry via FRED.
    Alimente precompute_bond_signals (sovereign_bonds) et precompute_carry_trade (carry_rates)."""
    try:
        logger.info("[CELERY] [JOB] FRED sovereign bonds + carry rates (2 groupes)...")
        app = _get_app()
        with app.app_context():
            from Flask.modules.economic.connectors.fred import FREDConnector
            fred = FREDConnector()
            computed, errors = 0, 0

            groups = [
                ('flux:macro:fred:sovereign_bonds', 'sovereign_bonds'),
                ('flux:macro:fred:carry_rates', 'carry_rates'),
            ]

            for redis_key, group_name in groups:
                try:
                    data = fred.get_group(group_name)
                    redis_set(redis_key, {'success': True, 'data': data, 'group': group_name}, 90000)
                    computed += 1
                    logger.info(f"[OK] [CELERY] FRED {group_name}: {len(data)} series")
                except Exception as e_g:
                    errors += 1
                    logger.warning(f"[CELERY] FRED {group_name}: {e_g}")

            logger.info(f"[OK] [CELERY] FRED sovereign+carry: {computed}/2 cles peuplees, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_fred_sovereign_bonds: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_imf_bis',
                 soft_time_limit=600, time_limit=660)
@_task_dedup(lock_ttl=1800)
def precompute_imf_bis():
    """Pré-calcule WEO+IFS (IMF) + credit gap/REER/immobilier/credit (BIS).

    Redis partagé : les connecteurs écrivent dans imf:*/bis:* (lu par Investo),
    et cette tâche écrit les snapshots agrégés dans economic:imf:*/economic:bis:*.
    """
    try:
        logger.info("[CELERY] [JOB] Pré-calcul IMF WEO+IFS + BIS macro...")
        app = _get_app()
        with app.app_context():
            import time as _time
            rc = redis_conn()
            computed, errors = 0, 0
            countries = ['FR', 'DE', 'US', 'CN', 'JP', 'GB', 'BR', 'IN', 'AU', 'RU']

            # ── IMF WEO snapshot ──
            try:
                from Flask.modules.economic.connectors.imf_connector import IMFConnector
                imf = IMFConnector(redis_client=rc)
                weo = imf.get_multi_country_snapshot(countries)
                if weo:
                    redis_set('economic:imf:weo_snapshot', {'success': True, 'data': weo}, 604800)
                    computed += 1
                    logger.debug(f"[CELERY] IMF WEO: {len(weo)} pays")
            except Exception as e:
                logger.warning(f"[CELERY] IMF WEO: {e}")
                errors += 1

            # ── IMF IFS snapshot (CPI + production industrielle multi-pays) ──
            try:
                from Flask.modules.economic.connectors.imf_connector import IMFConnector
                imf_ifs = IMFConnector(redis_client=rc)
                ifs = imf_ifs.get_multi_country_ifs(countries[:8])
                if ifs:
                    redis_set('economic:imf:ifs_snapshot', {'success': True, 'data': ifs}, 604800)
                    computed += 1
                    logger.debug(f"[CELERY] IMF IFS: {len(ifs)} pays")
            except Exception as e:
                logger.warning(f"[CELERY] IMF IFS: {e}")
                errors += 1

            # ── BIS (une seule instance, redis partagé) ──
            try:
                from Flask.modules.economic.connectors.bis_connector import BISConnector
                bis = BISConnector(redis_client=rc)

                # Credit gap multi-pays
                credit_gap = bis.get_multi_country_credit_gap(countries[:8])
                if credit_gap:
                    redis_set('economic:bis:credit_gap', {'success': True, 'data': credit_gap}, 604800)
                    computed += 1
                    logger.debug(f"[CELERY] BIS credit gap: {len(credit_gap)} pays")

                _time.sleep(1)

                # REER multi-pays
                reer_data = {}
                for c in countries[:8]:
                    try:
                        r = bis.get_reer(c)
                        if r:
                            reer_data[c] = r
                    except Exception:
                        pass
                if reer_data:
                    redis_set('economic:bis:reer', {'success': True, 'data': reer_data}, 604800)
                    computed += 1

                _time.sleep(1)

                # Property Prices multi-pays
                pp_data = {}
                for c in countries[:8]:
                    try:
                        r = bis.get_series(c, 'property_prices', periods=20)
                        if r:
                            pp_data[c] = r
                    except Exception:
                        pass
                if pp_data:
                    redis_set('economic:bis:property_prices', {'success': True, 'data': pp_data}, 604800)
                    computed += 1

                _time.sleep(1)

                # Credit Total multi-pays
                ct_data = {}
                for c in countries[:8]:
                    try:
                        r = bis.get_series(c, 'credit_total', periods=20)
                        if r:
                            ct_data[c] = r
                    except Exception:
                        pass
                if ct_data:
                    redis_set('economic:bis:credit_total', {'success': True, 'data': ct_data}, 604800)
                    computed += 1

            except Exception as e:
                logger.warning(f"[CELERY] BIS: {e}")
                errors += 1

            logger.info(f"[OK] [CELERY] IMF/BIS macro: {computed}/6 clés peuplées, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_imf_bis: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_flux_trade',
                 soft_time_limit=300, time_limit=360)
@_task_dedup(lock_ttl=600)
def precompute_flux_trade():
    """
    Pré-calcule les données COMTRADE pour les 6 matériaux prioritaires.
    Quotidien à 7h. Stocke dans Redis TTL 25h.
    Cooldown 2h entre batches pour eviter ban quota (500 req/h) apres restart.
    """
    PRIORITY_MATERIALS_CT = [
        # Tier 1 — restrictions export actives ou HHI critique
        'NEODYMIUM', 'SILICON', 'GALLIUM', 'GERMANIUM', 'COBALT', 'LITHIUM',
        # Tier 2 — HHI eleve, pas encore couverts
        'INDIUM', 'ARSENIC', 'DYSPROSIUM', 'TERBIUM', 'NICKEL', 'GRAPHITE',
    ]
    try:
        logger.info("[CELERY] [JOB] Pré-calcul COMTRADE matériaux prioritaires...")
        app = _get_app()
        with app.app_context():
            computed, errors = 0, 0

            try:
                from Flask.modules.economic.connectors.comtrade import ComtradeConnector
                from Flask.fluxStrategiques.app_integration import (
                    _safe_get_material_with_category
                )
                rc = redis_conn()

                # Cooldown post-restart : ne pas relancer si un batch a tourne dans les 2h
                last_batch = rc.get('comtrade:last_batch_ts') if rc else None
                if last_batch:
                    import time as _t
                    elapsed = _t.time() - float(last_batch)
                    if elapsed < 7200:
                        logger.info(f"[CELERY] COMTRADE cooldown — dernier batch il y a {int(elapsed)}s (<2h), skip")
                        return {'success': True, 'skipped': True, 'reason': 'cooldown'}

                comtrade = ComtradeConnector(redis_client=rc)

                for code in PRIORITY_MATERIALS_CT:
                    try:
                        result = _safe_get_material_with_category(code)
                        if not result:
                            continue
                        material, _ = result
                        cn_code = material.get("eurostat_cn_code", "280530")
                        from datetime import datetime as _dt
                        data = comtrade.get_trade_by_cn(cn_code, "EU27", _dt.now().year - 1)
                        if data and data.get('success'):
                            payload = {"success": True, "material": code, "data": data}
                            redis_set(f"flux:trade:comtrade:{code}", payload, 90000)
                            computed += 1
                    except Exception as e:
                        logger.debug(f"[CELERY] COMTRADE {code}: {e}")
                        errors += 1
            except Exception as e:
                logger.warning(f"[CELERY] ComtradeConnector init: {e}")
                errors += 1

            # Marquer le timestamp du batch pour le cooldown
            if rc and computed > 0:
                import time as _t
                rc.setex('comtrade:last_batch_ts', 7200, str(_t.time()))

            logger.info(f"[OK] [CELERY] flux trade COMTRADE: {computed}/{len(PRIORITY_MATERIALS_CT)} peuplés, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_flux_trade: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.compute_trade_alerts',
                 soft_time_limit=600, time_limit=660)
@_task_dedup(lock_ttl=900)
def compute_trade_alerts():
    """
    Alertes commerciales calibrées et croissance des importations de l'UE (audit du 14/10/2026, A06).
    Quotidien à 7h30. Un appel COMTRADE par pays (toutes années et tous produits), plus un pour les matières du
    Trade-Bot ; les séries sont gardées 7 jours (Redis et base), si bien que la plupart des jours ne coûtent aucun
    appel. Chaque appel passe par le gouverneur de quotas.
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.modules.economic import import_growth, trade_alerts
            from Flask.modules.economic.connectors.comtrade import ComtradeConnector
            rc = redis_conn()
            connector = ComtradeConnector(redis_client=rc, db_manager=app.config.get('economic_db_manager'))

            alerts = trade_alerts.compute(connector)
            if alerts.get('computed'):
                trade_alerts.publish(rc, connector, alerts)
            cov = alerts.get('coverage') or {}
            growth = import_growth.compute_and_publish(connector, rc)
            logger.info(f"[OK] [CELERY] Alertes commerciales : {len(alerts.get('alerts', []))} alerte(s), "
                        f"{cov.get('series_measured', 0)}/{cov.get('series_requested', 0)} séries ; "
                        f"croissance des importations UE : {growth.get('published', 0)} matière(s)")
            return {'success': True, 'computed': alerts.get('computed'), 'alerts': len(alerts.get('alerts', [])),
                    'coverage': {k: v for k, v in cov.items() if k.startswith('series_')},
                    'import_growth': growth}
    except Exception as e:
        logger.error(f"[CELERY] Erreur compute_trade_alerts: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_hhi_temporal',
                 soft_time_limit=600, time_limit=660)
@_task_dedup(lock_ttl=700)
def precompute_hhi_temporal():
    """
    Pré-calcule l'évolution HHI 2018→2023 pour les matériaux prioritaires.
    Hebdomadaire (dimanche 3h). Stocke dans Redis TTL 8 jours.
    """
    PRIORITY_MATERIALS = ['NEODYMIUM', 'SILICON', 'GALLIUM', 'GERMANIUM', 'COBALT', 'LITHIUM']
    try:
        logger.info("[CELERY] [JOB] Pré-calcul HHI temporel (2018→2023)...")
        app = _get_app()
        with app.app_context():
            computed, errors = 0, 0

            try:
                from Flask.modules.economic.connectors.comtrade import ComtradeConnector
                from Flask.fluxStrategiques.indicators.hhi import HHITemporalAnalyzer
                from Flask.fluxStrategiques.app_integration import (
                    _safe_get_material_with_category
                )
                rc = redis_conn()

                # Cooldown : ne pas relancer si COMTRADE batch a tourne recemment
                last_batch = rc.get('comtrade:last_batch_ts') if rc else None
                if last_batch:
                    import time as _t
                    elapsed = _t.time() - float(last_batch)
                    if elapsed < 7200:
                        logger.info(f"[CELERY] HHI cooldown — COMTRADE batch il y a {int(elapsed)}s (<2h), skip")
                        return {'success': True, 'skipped': True, 'reason': 'cooldown'}

                comtrade = ComtradeConnector(redis_client=rc)
                analyzer = HHITemporalAnalyzer(comtrade_connector=comtrade)

                for code in PRIORITY_MATERIALS:
                    try:
                        result = _safe_get_material_with_category(code)
                        if not result:
                            continue
                        material, _ = result
                        hs_code = material.get("eurostat_cn_code", "280530")

                        temporal = analyzer.get_temporal_hhi(
                            hs_code=hs_code, reporter='EU27',
                            start_year=2018, end_year=2023
                        )
                        if temporal.get('success'):
                            temporal['material'] = code
                            redis_set(f"flux:hhi_temporal:{code}", temporal, 691200)  # TTL 8 jours
                            computed += 1
                            trend = temporal.get('trend', {}).get('direction', '?')
                            n_sig = len(temporal.get('substitution_signals', []))
                            logger.info(
                                f"[OK] HHI-T {code}: {len(temporal.get('series',[]))} pts, "
                                f"trend={trend}, {n_sig} signal(s)"
                            )
                    except Exception as e:
                        logger.debug(f"[CELERY] HHI-T {code}: {e}")
                        errors += 1

            except Exception as e:
                logger.warning(f"[CELERY] HHI temporal init: {e}")
                errors += 1

            # CB-12 : ecrire flux:hhi:latest (agregat global = max HHI parmi tous les materiaux)
            # Le decision_framework lisait cette cle (toujours None) avant de fallback SCAN
            if computed > 0:
                try:
                    max_hhi, max_mat = None, 'unknown'
                    for code in PRIORITY_MATERIALS:
                        d = redis_get(f"flux:hhi_temporal:{code}")
                        if d and isinstance(d, dict):
                            series = d.get('series', [])
                            if series:
                                last_hhi = series[-1].get('hhi') if isinstance(series[-1], dict) else None
                                if last_hhi is not None and (max_hhi is None or last_hhi > max_hhi):
                                    max_hhi = last_hhi
                                    max_mat = code
                    if max_hhi is not None:
                        redis_set('flux:hhi:latest', {
                            'hhi': max_hhi,
                            'sector': max_mat,
                            'computed_from': computed,
                            'timestamp': __import__('datetime').datetime.utcnow().isoformat(),
                        }, 691200)  # meme TTL que les temporels
                        logger.info(f"[OK] flux:hhi:latest = {max_hhi:.4f} ({max_mat})")
                except Exception as e:
                    logger.debug(f"[CELERY] flux:hhi:latest aggregation: {e}")

            logger.info(
                f"[OK] [CELERY] HHI temporel: {computed}/{len(PRIORITY_MATERIALS)} "
                f"peuplés, {errors} erreurs"
            )
            return {'success': True, 'computed': computed, 'errors': errors}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_hhi_temporal: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.compute_stress_index',
                 soft_time_limit=30, time_limit=45)
@_task_dedup(lock_ttl=60)
def compute_stress_index():
    """Calcule le Stress Index composite (4×/jour). Lit Redis, écrit Redis."""
    try:
        logger.info("[CELERY] [JOB] Calcul Stress Index composite...")
        r = redis_conn()
        from Flask.fluxStrategiques.indicators.stress_index import StressIndex
        engine = StressIndex(redis_client=r)
        result = engine.compute()

        # Le résultat est publié même en échec (« aucune source disponible », score None) : sinon la dernière valeur
        # (jusqu'à 7 h) resterait servie comme si elle était courante.
        redis_set('stress:index', result, 25200)  # 7h (marge 1h vs beat cycle 6h)
        if result.get('success'):
            score = result.get('score')
            level = result.get('level', '?')
            quality = result.get('data_quality', {}).get('available_sources', 0)
            # Tier-3
            try:
                from Flask.utils.redis_cache import persist_indicator
                persist_indicator('stress_index', {'score': score, 'level': level},
                                  redis_key='ts:stress_index', ttl=86400)
            except Exception:
                pass
            logger.info(f"[OK] [CELERY] Stress Index: {score}/100 ({level}), {quality}/4 sources")
        else:
            logger.warning("[CELERY] Stress Index sans score : %s", result.get('error'))
        return result

    except Exception as e:
        logger.error(f"[CELERY] Erreur compute_stress_index: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_flux_akshare',
                 soft_time_limit=300, time_limit=360)
@_task_dedup(lock_ttl=600)
def precompute_flux_akshare():
    """
    Pré-calcule AKShare (summary, main-indices, futures:all).
    Toutes les 3h à :20. Stocke dans Redis TTL 4h.
    """
    try:
        logger.info("[CELERY] [JOB] Pré-calcul AKShare...")
        app = _get_app()
        with app.app_context():
            computed, errors = 0, 0

            try:
                from Flask.modules.economic.connectors.akshare import AKShareConnector
                ak = AKShareConnector()

                tasks_ak = [
                    ("flux:prices:ak:summary",      lambda: {"success": True, "data": ak.get_market_summary()}),
                    ("flux:prices:ak:main_indices",  lambda: {"success": True, "data": ak.get_all_main_indices()}),
                    ("flux:prices:ak:futures:all",   lambda: {"success": True, "data": ak.get_all_commodity_futures()}),
                ]
                for rk, fn in tasks_ak:
                    try:
                        payload = fn()
                        redis_set(rk, payload, 14400)  # TTL 4h
                        computed += 1
                        logger.debug(f"[CELERY] AKShare: {rk} peuplé")
                    except Exception as e:
                        logger.warning(f"[CELERY] AKShare {rk}: {e}")
                        errors += 1
            except Exception as e:
                logger.warning(f"[CELERY] AKShareConnector init: {e}")
                errors += 1

            logger.info(f"[OK] [CELERY] flux AKShare: {computed}/3 clés peuplées, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_flux_akshare: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_akshare_strategic',
                 soft_time_limit=300, time_limit=360)
@_task_dedup(lock_ttl=600)
def precompute_akshare_strategic():
    """
    Pré-calcule terres rares + matériaux stratégiques via AKShare futures.
    Marché ouvert asiatique : toutes les 30min (1h-9h UTC).
    Marché fermé : toutes les 2h.
    Retry résilient : 3 tentatives avec backoff exponentiel.
    """
    STRATEGIC_CATEGORIES = ['tech_metals', 'base_metals', 'precious_metals']
    try:
        logger.info("[CELERY] [JOB] AKShare matériaux stratégiques...")
        app = _get_app()
        with app.app_context():
            from Flask.modules.economic.connectors.akshare import AKShareConnector
            ak_conn = AKShareConnector()
            computed, errors = 0, 0

            import time as _time
            # Futures stratégiques par catégorie
            for cat in STRATEGIC_CATEGORIES:
                rk = f"flux:prices:ak:futures:{cat}"
                for attempt in range(3):
                    try:
                        data = ak_conn.get_all_commodity_futures(categories=[cat])
                        if data:
                            redis_set(rk, {"success": True, "data": data}, 7200)
                            computed += 1
                            break
                    except Exception as e:
                        if attempt < 2:
                            _time.sleep(2 ** (attempt + 1))
                        else:
                            logger.warning(f"[CELERY] AKShare strategic {cat}: {e} (3 retries)")
                            errors += 1

            # Summary + indices (idem precompute_flux_akshare mais sans futures:all)
            try:
                summary = ak_conn.get_market_summary()
                redis_set("flux:prices:ak:summary", {"success": True, "data": summary}, 7200)
                indices = ak_conn.get_all_main_indices()
                redis_set("flux:prices:ak:main_indices", {"success": True, "data": indices}, 7200)
                computed += 2
            except Exception as e:
                logger.warning(f"[CELERY] AKShare summary/indices: {e}")
                errors += 1

            logger.info(f"[OK] [CELERY] AKShare strategic: {computed} clés, {errors} erreurs")
            return {'success': True, 'computed': computed, 'errors': errors}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_akshare_strategic: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_akshare_carry_trade',
                 soft_time_limit=180, time_limit=240)
@_task_dedup(lock_ttl=600)
def precompute_akshare_carry_trade():
    """
    Pré-calcule les données inter-bourse pour analyse carry trade (Quant_Lab).
    22h UTC — fenêtre entre clôture Asie et ouverture US.
    Spreads taux, futures rollover, indices de clôture.
    """
    try:
        logger.info("[CELERY] [JOB] AKShare carry trade inter-bourse...")
        app = _get_app()
        with app.app_context():
            from Flask.modules.economic.connectors.akshare import AKShareConnector
            ak_conn = AKShareConnector()
            computed = 0

            from datetime import datetime as _dt
            # Indices de clôture asiatiques (snapshot)
            try:
                indices = ak_conn.get_all_main_indices()
                redis_set("flux:carry:ak:closing_indices", {
                    "success": True,
                    "data": indices,
                    "snapshot_utc": _dt.utcnow().isoformat()
                }, 43200)  # TTL 12h
                computed += 1
            except Exception as e:
                logger.warning(f"[CELERY] Carry trade indices: {e}")

            # Futures énergie + métaux (spread analysis)
            carry_categories = ['energy', 'base_metals', 'precious_metals']
            for cat in carry_categories:
                try:
                    data = ak_conn.get_all_commodity_futures(categories=[cat])
                    if data:
                        redis_set(f"flux:carry:ak:futures:{cat}", {
                            "success": True, "data": data
                        }, 43200)
                        computed += 1
                except Exception as e:
                    logger.warning(f"[CELERY] Carry trade {cat}: {e}")

            logger.info(f"[OK] [CELERY] AKShare carry trade: {computed} snapshots")
            return {'success': True, 'computed': computed}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_akshare_carry_trade: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_akshare_strategic_indices',
                 soft_time_limit=300, time_limit=360)
@_task_dedup(lock_ttl=600)
def precompute_akshare_strategic_indices():
    """
    Pré-calcule les indices stratégiques (3 tiers) pour RAG/OMEGA/Investo.
    - Tier 1 : 17 secteurs CN géopolitiques (défense, terres rares, semi-conducteurs, BRI...)
    - Tier 2 : 12 indices macro globaux (BDI, RTS, Nikkei, KOSPI, TAIEX, CRB...)
    - Tier 3 : 7 sectoriels HK (Red Chip, SOE, Finance, Immobilier...)

    Beat : 3x/jour (2h45, 8h45, 14h45 UTC) — couvre ouverture Asie + Europe + US.
    Les indices low-inertia (métaux, charbon) sont aussi rafraîchis par le beat
    akshare-market-open (toutes les 30min pendant horaires CN).
    """
    try:
        logger.info("[CELERY] [JOB] AKShare indices stratégiques (3 tiers)...")
        app = _get_app()
        with app.app_context():
            from Flask.modules.economic.connectors.akshare import AKShareConnector
            ak_conn = AKShareConnector()

            data = ak_conn.get_strategic_indices()
            if data and data.get('success'):
                # Clé principale — tout en un
                redis_set("flux:indices:strategic", data, 14400)  # TTL 4h

                # Clés par tier — pour consommateurs ciblés (OMEGA, Investo, RAG)
                for tier_key, tier_data in data.get('tiers', {}).items():
                    redis_set(f"flux:indices:strategic:{tier_key}", tier_data, 14400)

                # Indices globaux complets (56+) — utilisé par Quant-Lab
                global_data = ak_conn.get_global_indices()
                if global_data and global_data.get('success'):
                    redis_set("flux:indices:global", global_data, 14400)

                total = data.get('total_count', 0)
                global_count = global_data.get('count', 0) if global_data else 0
                logger.info(
                    f"[OK] [CELERY] Indices stratégiques: {total} indices 3 tiers "
                    f"+ {global_count} indices globaux"
                )
                return {'success': True, 'strategic_count': total, 'global_count': global_count}

            return {'success': False, 'error': 'No data returned'}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_akshare_strategic_indices: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# Risques des matériaux (décision de l'auteur du 06/12/2026, addendum 144). Relevé A7 du 06/12 : 7 passages horaires sur
# 15 tués par la limite dure ; la limite souple, attrapée comme une erreur de matériau, ne les arrêtait pas, et les
# matériaux non atteints expiraient sans que rien ne le dise, puis quittaient le graphe d'OMEGA. Désormais : les clés les
# plus anciennes d'abord, un budget de temps sous la limite souple, l'arrêt propre avec la liste des clés non
# rafraîchies, la durée de chaque calcul lent, et une date de mesure (stored_at, UTC) que lit OMEGA.
FLUX_RISK_TTL_S = 3 * 3600          # = âge maximal lu par OMEGA (omega_graph.FLUX_RISK_MAX_AGE_S)
FLUX_RUN_BUDGET_S = 1000            # sous la limite souple (1 080 s) : aucun calcul ne commence au-delà
FLUX_SLOW_S = 30                    # un calcul plus long est inscrit au journal
FLUX_CALC_LIMIT_S = 180             # un calcul plus long est abandonné : sa clé garde sa dernière mesure datée


class FluxCalcAbandoned(Exception):
    """Calcul de matériau abandonné à sa limite de temps (FLUX_CALC_LIMIT_S)."""


def _bounded_calc(func, limit):
    """Exécute un calcul de matériau dans son propre fil, borné à `limit` secondes (relevés A9 et A10 du 12/12/2026,
    addendum 145). Au-delà : TimeoutError ; le fil finit en arrière-plan et sa réponse est ignorée. Le fil principal
    attend ici, dans notre code : la limite souple de Celery (signal reçu par le fil principal) y est levée et arrêtée
    proprement, au lieu d'être avalée par un `except Exception` du calcul (passage du silicium tué le 11/12). Le calcul
    reçoit le contexte de l'appelant (contexte d'application Flask compris). Une erreur levée par le calcul lui-même,
    TimeoutError comprise, remonte telle quelle."""
    import contextvars
    from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='flux-calc')
    future = pool.submit(contextvars.copy_context().run, func)
    try:
        return future.result(timeout=limit)
    except FutureTimeout:
        if future.done():                    # levée par le calcul, pas par la limite
            raise
        raise FluxCalcAbandoned(f"calcul abandonné après {limit} s") from None
    finally:
        pool.shutdown(wait=False)


def _stored_at(value):
    """Date de mesure d'une clé flux:risk (datetime UTC), ou None : clé absente, sans date ou illisible."""
    from datetime import datetime as _dt, timezone as _tz
    raw = value.get('stored_at') if isinstance(value, dict) else None
    try:
        dt = _dt.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=_tz.utc)


def flux_risk_order(pairs, stored):
    """Ordre de calcul : les clés les plus anciennes d'abord ; une clé absente ou sans date passe en tête. pairs :
    [(matériau, région)] ; stored : {(matériau, région): valeur lue}. Un passage écourté ne prive donc pas toujours les
    mêmes matériaux (le gallium, 9e sur 27, n'était atteint qu'après les terres rares)."""
    def key(pair):
        at = _stored_at(stored.get(pair))
        return (0, '') if at is None else (1, at.isoformat())
    return sorted(pairs, key=key)


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_flux_risk',
                 soft_time_limit=1080, time_limit=1200)
@_task_dedup(lock_ttl=1200)
def precompute_flux_risk():
    """
    Pré-calcul des scores de risque pour tous les matériaux stratégiques.
    Stocke les résultats dans Redis (FLUX_RISK_TTL_S, 3 h) pour servir les routes HTTP
    sans appels API externes bloquants (~10-30s → <100ms).
    Tournée toutes les heures via Celery Beat.
    """
    import time as _time
    from datetime import datetime as _dt, timezone as _tz
    from celery.exceptions import SoftTimeLimitExceeded
    try:
        logger.info("[CELERY] [JOB] Pré-calcul risques Flux Stratégiques...")
        app = _get_app()

        with app.app_context():
            from Flask.fluxStrategiques.app_integration import (
                get_aggregator, STRATEGIC_MATERIALS, _add_producers_to_indicators, risk_color_label
            )
            aggregator = get_aggregator()
            if aggregator is None:
                logger.error("[CELERY] precompute_flux_risk: aggregator non initialisé "
                             "(blueprint pas encore créé). Skip.")
                return {'success': False, 'error': 'aggregator not initialized'}

            regions = ['EU27', 'AMERICAS', 'ASIAPAC']
            materials = list(STRATEGIC_MATERIALS.keys())
            computed, errors, abandoned = 0, 0, []
            pairs = [(code, region) for code in materials for region in regions]
            order = flux_risk_order(pairs, {pair: redis_get(f"flux:risk:{pair[0]}:{pair[1]}") for pair in pairs})
            started, slow = _time.monotonic(), []

            def stopped(left, reason):
                not_refreshed = [f"{c}:{r}" for c, r in left]
                logger.warning("[CELERY] precompute_flux_risk arrêté (%s) : %d/%d clés non rafraîchies : %s",
                               reason, len(left), len(pairs), ', '.join(not_refreshed))
                return {'success': False, 'reason': reason, 'computed': computed, 'errors': errors,
                        'abandoned': abandoned, 'not_refreshed': not_refreshed, 'slow': slow}

            for n, (code, region) in enumerate(order):
                if _time.monotonic() - started > FLUX_RUN_BUDGET_S:
                    return stopped(order[n:], 'budget')
                redis_key = f"flux:risk:{code}:{region}"
                one = _time.monotonic()
                result = None
                try:
                    result = _bounded_calc(lambda c=code, r=region: aggregator.analyze_material_risk(c, region=r),
                                           FLUX_CALC_LIMIT_S)
                    composite_score = result.get("composite_score")      # None : aucun indicateur mesuré
                    risk_category = result.get("risk_category", "UNKNOWN")
                    # Enrichir indicators.concentration avec 'producers' (champ attendu par le frontend)
                    _inds = result.get("indicators")
                    if _inds is not None:
                        _mat_info = STRATEGIC_MATERIALS.get(code, {})
                        _add_producers_to_indicators(_inds, _mat_info)

                    risk_color, risk_label = risk_color_label(composite_score)

                    data_source = result.get("data_source")         # provenance réelle (audit F9)
                    payload = {
                        "success": True, "material_code": code, "region": region,
                        "risk_score": composite_score, "risk_category": risk_category,
                        "risk_color": risk_color, "risk_label": risk_label,
                        "indicators": result.get("indicators", {}),
                        "updated_at": result.get("analysis_timestamp"),
                        "stored_at": _dt.now(_tz.utc).isoformat(),      # date de mesure, lue par OMEGA
                        "timeouts": result.get("timeouts") or [],        # étapes coupées par leur délai
                        "data_source": data_source,
                        "source": data_source,
                    }
                    redis_set(redis_key, payload, FLUX_RISK_TTL_S)
                    computed += 1
                    logger.debug("[CELERY] flux:risk:%s:%s calculé (score=%s)", code, region, composite_score)

                except SoftTimeLimitExceeded:
                    return stopped(order[n:], 'soft_time_limit')
                except FluxCalcAbandoned:
                    abandoned.append(f"{code}:{region}")
                    logger.warning("[CELERY] flux:risk:%s:%s : calcul abandonné après %d s ; la clé garde sa dernière "
                                   "mesure datée", code, region, FLUX_CALC_LIMIT_S)
                except Exception as exc:
                    errors += 1
                    logger.warning("[CELERY] Erreur calcul risque %s/%s: %s", code, region, exc)
                finally:
                    took = _time.monotonic() - one
                    if took > FLUX_SLOW_S:
                        # Durée de chaque étape (production, gouvernance, prix, commerce, médias, narratif) et étapes
                        # coupées : l'appel qui ralentit se lit dans le journal (addendum 144, § 8)
                        stages = (result or {}).get("timings") if isinstance(result, dict) else None
                        cut = (result or {}).get("timeouts") if isinstance(result, dict) else None
                        slow.append((f"{code}:{region}", round(took)))
                        logger.info("[CELERY] flux:risk:%s:%s : calcul lent, %.0f s ; étapes %s ; coupées %s",
                                    code, region, took, stages, cut or [])

            logger.info("[OK] [CELERY] Flux risk pré-calculé: %d/%d matériaux (%d erreurs, %d abandonnés)",
                        computed, len(pairs), errors, len(abandoned))
            return {'success': True, 'computed': computed, 'errors': errors, 'abandoned': abandoned, 'slow': slow}

    except Exception as e:
        logger.error("[CELERY] Erreur precompute_flux_risk: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# FLUX STRATEGIQUES — GDELT PAR MATERIAU
# ============================================================================

@celery_app.task(
    name='Flask.tasks.scheduled_tasks.precompute_flux_gdelt_signals',
    time_limit=1800,       # 30 min hard — 20 matériaux × 20s pause + ~10s/appel
    soft_time_limit=1620,  # 27 min soft
)
@_task_dedup(lock_ttl=1800)
def precompute_flux_gdelt_signals():
    """
    Pré-calcul des signaux GDELT par matériau stratégique (2×/jour : 8h et 20h).

    Pause de 20s entre matériaux pour respecter les limites de l'API publique GDELT.
    Le rate_limiter natif du client gère les 429 le cas échéant.

    Stocke :
      flux:gdelt:risk:{CODE}   TTL 8h  → lu par _compute_media_intelligence()
      flux:gdelt:alerts:{CODE} TTL 2h  → lu par /api/gdelt/alerts/{code}
    """
    import time

    try:
        logger.info("[CELERY] [JOB] Pré-calcul signaux GDELT matériaux stratégiques...")
        app = _get_app()

        with app.app_context():
            from Flask.fluxStrategiques.materials import STRATEGIC_MATERIALS
            from Flask.fluxStrategiques.app_integration import get_aggregator

            aggregator = get_aggregator()
            if aggregator is None or not aggregator.gdelt_client:
                logger.warning("[CELERY] precompute_flux_gdelt_signals: gdelt_client indisponible")
                return {'success': False, 'error': 'gdelt_client not available'}

            gdelt = aggregator.gdelt_client

            computed, errors = 0, 0
            materials = list(STRATEGIC_MATERIALS.keys())

            for i, code in enumerate(materials):
                try:
                    risk_data = gdelt.get_geopolitical_risk(code, days=30)
                    if risk_data and risk_data.get('success'):
                        redis_set(f"flux:gdelt:risk:{code}", risk_data, 28800)  # TTL 8h
                        computed += 1
                        logger.debug(
                            "[CELERY] GDELT risk:%s → score=%s (%d articles)",
                            code, risk_data.get('risk_score', 'N/A'),
                            risk_data.get('events_count', 0)
                        )

                    # Pause entre matériaux — respecte le rate limit API GDELT publique
                    if i < len(materials) - 1:
                        time.sleep(20)

                    elif risk_data:
                        # Échec explicite : on n'écrase pas la dernière mesure par une réponse d'échec, et on le compte
                        errors += 1
                        logger.warning("[CELERY] GDELT signals %s: échec (%s)", code, risk_data.get('error'))

                except Exception as e:
                    errors += 1
                    logger.warning("[CELERY] GDELT signals %s: %s", code, e)
                    time.sleep(10)

            logger.info(
                "[OK] [CELERY] GDELT signals pré-calculés: %d/%d matériaux (%d erreurs)",
                computed, len(materials), errors
            )
            return {'success': True, 'computed': computed, 'errors': errors}

    except Exception as e:
        logger.error("[CELERY] Erreur precompute_flux_gdelt_signals: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# MAINTENANCE
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.health_check')
def health_check():
    """Vérification santé système (toutes les 6h)"""
    try:
        health = {}

        # Redis
        try:
            r = redis_conn()
            if r:
                r.ping()
                health['redis'] = True
            else:
                health['redis'] = False
        except Exception:
            health['redis'] = False

        # yfinance
        try:
            from Flask.modules.economic.connectors.yfinance import YFinanceConnector
            yf = YFinanceConnector()
            health['yfinance'] = yf is not None
        except Exception:
            health['yfinance'] = False

        # DB principale (PostgreSQL ou SQLite)
        try:
            from flask import current_app
            db_manager = current_app.config.get('db_manager')
            if db_manager:
                conn = db_manager.get_connection()
                conn.cursor().execute('SELECT 1')
                conn.close()
                health['db_main'] = True
            else:
                health['db_main'] = False
        except Exception:
            health['db_main'] = False

        active = sum(health.values())
        total = len(health)
        logger.info(f"[OK] [CELERY] Health check: {active}/{total} — {health}")
        return {'success': True, 'active_sources': active, 'details': health}
    except Exception as e:
        logger.error(f"[CELERY] Erreur health check: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.check_sdr_servers')
def check_sdr_servers():
    """Vérification serveurs WebSDR (toutes les 30 min)"""
    try:
        from Flask.sdr.services.websdr_checker import WebSDRChecker
        checker = WebSDRChecker()
        results = checker.check_all_servers()
        online = sum(1 for r in results if r.get('status') == 'online')
        logger.info(f"[OK] [CELERY] SDR: {online}/{len(results)} online")
        return {'success': True, 'online': online, 'total': len(results)}
    except Exception as e:
        logger.error(f"[CELERY] Erreur SDR check: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# AIS MARITIME — WebSocket persistant dans le worker Celery
# ============================================================================

_ais_connector = None

# ============================================================================
# LIGHTNING (Blitzortung) — WebSocket persistant dans le worker Celery
# ============================================================================

_lightning_connector = None


AIS_LOCK_KEY = 'ais:ws_owner'
AIS_LOCK_TTL = 180            # le propriétaire renouvelle toutes les AIS_PUBLISH_S secondes depuis son propre fil
AIS_PUBLISH_S = 60
AIS_TYPES_KEY = 'ais:ship_types'   # registre durable MMSI → type AIS (addendum 70)
AIS_TYPES_TTL = 180 * 86400
_ais_heartbeat = None         # (fil, évènement d'arrêt) du propriétaire, dans son processus


def ais_save_types(connector, rc=None) -> int:
    """Enregistre dans le registre durable les types appris depuis la dernière publication."""
    new = connector.drain_new_types()
    if not new:
        return 0
    try:
        rc = rc or redis_conn()
        pipe = rc.pipeline()
        pipe.hset(AIS_TYPES_KEY, mapping={k: int(v) for k, v in new.items()})
        pipe.expire(AIS_TYPES_KEY, AIS_TYPES_TTL)
        pipe.execute()
    except Exception as e:
        logger.warning('[AIS] registre des types non enregistré (%d types) : %s', len(new), e)
        connector.requeue_new_types(new)           # remis en file pour la publication suivante
        return 0
    return len(new)


def ais_load_types(connector, rc=None) -> int:
    """Charge le registre durable des types dans un connecteur qui démarre."""
    try:
        rc = rc or redis_conn()
        return connector.load_known_types(rc.hgetall(AIS_TYPES_KEY) or {})
    except Exception as e:
        logger.warning('[AIS] registre des types illisible : %s', e)
        return 0


def ais_publish(connector) -> dict:
    """Publie l'état du connecteur AIS dans Redis. La santé est toujours publiée ; les données (carte, passages, ports)
    seulement quand le connecteur a reçu des positions : un connecteur qui démarre n'a rien vu, et publier son état vide
    déclarerait les passages sans couverture (les valeurs précédentes expirent alors par leur TTL)."""
    from datetime import datetime as _dt
    ais_save_types(connector)
    health = connector.health()
    health['known_types'] = connector.known_types_count()
    redis_set('ais:health', health, 900)
    if not health.get('total_positions'):
        logger.info('[AIS] connecteur sans position reçue (%s) : données non publiées', health.get('status'))
        return {'published': False, 'health': health.get('status')}

    geojson = connector.get_geojson()
    redis_set('ais:geojson', geojson, 900)   # TTL 15 min
    # Comptages des passages sur tous les navires (ais:geojson est plafonné à 500 navires pour la carte)
    redis_set('ais:passage_stats', connector.get_passage_stats(), 900)

    port_counts = connector.get_port_counts()
    if port_counts:
        port_snapshot = {
            'timestamp': _dt.utcnow().isoformat(),
            'ports': port_counts,
            'total_ports_with_ships': sum(1 for c in port_counts.values() if c['total'] > 0),
        }
        redis_set('ais:port_counts', port_snapshot, 900)
        for code, data in port_counts.items():
            redis_set(f'ais:port:{code}', data, 1800)
        # Historique (S30) : l'état des postes à l'heure d'un passage radar passé (validation de la mesure sur NISAR)
        try:
            from Flask.modules.satellite.port_occupancy import ais_history_append
            ais_history_append(redis_conn(), port_snapshot)
        except Exception as e:
            logger.warning('[AIS] historique des relevés non écrit : %s', e.__class__.__name__)
    return {'published': True, 'vessel_count': geojson.get('vessel_count', 0),
            'ports_with_ships': len(port_counts) if port_counts else 0}


def _ais_release() -> None:
    """Ce processus n'est plus propriétaire : il ferme son connecteur et arrête de publier."""
    global _ais_connector, _ais_heartbeat
    if _ais_heartbeat is not None:
        _ais_heartbeat[1].set()
        _ais_heartbeat = None
    if _ais_connector is not None:
        _ais_connector.stop()
        _ais_connector = None


@celery_app.task(name='Flask.tasks.scheduled_tasks.ais_snapshot')
def ais_snapshot():
    """
    Garde le WebSocket AIS ouvert dans un seul processus du worker (AISStream gratuit : une connexion par clé), toutes
    les 10 min. Le propriétaire renouvelle son verrou et publie toutes les minutes depuis son propre fil (stream_owner) :
    la tâche n'a plus besoin de retomber sur lui pour que le verrou tienne (audit, addendum 61). Un processus qui n'est
    pas propriétaire n'ouvre rien et ferme le connecteur qu'il aurait encore.
    """
    global _ais_connector, _ais_heartbeat
    try:
        import os
        from Flask.lib import stream_owner

        api_key = os.environ.get('AISSTREAM_API_KEY', '')
        if not api_key:
            return {'success': False, 'error': 'AISSTREAM_API_KEY manquante'}

        worker_id = f'ais-ws-{os.getpid()}'
        if not stream_owner.claim(redis_conn(), AIS_LOCK_KEY, worker_id, AIS_LOCK_TTL):
            if _ais_connector is not None:
                logger.warning('[CELERY] AIS : verrou détenu par un autre processus, connecteur local fermé (%s)',
                               worker_id)
                _ais_release()
            return {'success': True, 'skipped': True}

        # ── Ce processus est propriétaire du WebSocket AIS ────────────
        if _ais_connector is None:
            from Flask.modules.geopolitical.connectors.aisstream import AISStreamConnector
            _ais_connector = AISStreamConnector(api_key=api_key)
            loaded = ais_load_types(_ais_connector)
            logger.info('[CELERY] AISStreamConnector créé (owner=%s, %d types connus)', worker_id, loaded)
        if _ais_connector._ws_thread is None or not _ais_connector._ws_thread.is_alive():
            _ais_connector.start()
            logger.info('[CELERY] AISStream thread (re)démarré (owner=%s)', worker_id)
        if _ais_heartbeat is None or not _ais_heartbeat[0].is_alive():
            connector = _ais_connector
            _ais_heartbeat = stream_owner.start_heartbeat(
                redis_conn, AIS_LOCK_KEY, worker_id, AIS_LOCK_TTL, AIS_PUBLISH_S,
                publish=lambda: ais_publish(connector), on_lost=_ais_release, name='ais-heartbeat')
            logger.info('[CELERY] AIS : publication autonome démarrée (owner=%s)', worker_id)
        return {'success': True, 'owner': worker_id}
    except Exception as e:
        logger.error(f'[CELERY] Erreur AIS snapshot: {e}', exc_info=True)
        return {'success': False, 'error': str(e)}


LIGHTNING_LOCK_KEY = 'lightning:ws_owner'
LIGHTNING_LOCK_TTL = 180
LIGHTNING_PUBLISH_S = 60
_lightning_heartbeat = None


def lightning_publish(connector) -> dict:
    """Fusionne les frappes nouvelles du connecteur dans lightning:geojson (3 h glissantes) et publie la santé."""
    from datetime import datetime, timedelta
    health = connector.health_check()
    now = datetime.utcnow()
    TTL = 10800  # 3h
    cutoff = now - timedelta(hours=3)
    cutoff_iso = cutoff.isoformat()

    # ── Architecture incrémentale ──────────────────────────────────
    # 1. Lire le dernier timestamp de snapshot depuis Redis
    # 2. Ne récupérer que les frappes NOUVELLES (depuis le dernier snapshot)
    # 3. Merger avec le GeoJSON existant en Redis (purger > 3h)
    # → Après restart : Redis conserve les données (TTL 3h), carte jamais vide
    # → En régime : ne sérialise que les ~50-200 nouvelles frappes, pas 10k

    last_ts_raw = redis_get('lightning:last_snapshot_ts')
    if last_ts_raw:
        try:
            last_snapshot_dt = datetime.fromisoformat(last_ts_raw)
            # Frappes depuis le dernier snapshot + 1 min de marge
            since_minutes = max(1.0, (now - last_snapshot_dt).total_seconds() / 60.0 + 1.0)
        except (ValueError, TypeError):
            since_minutes = 15.0  # fallback
    else:
        # Premier snapshot ou Redis vidé → récupérer les 3h complètes
        since_minutes = 180.0

    new_strikes = connector.fetch_strikes(max_age_minutes=since_minutes)

    # Construire les features pour les nouvelles frappes uniquement
    new_features = []
    new_ids = set()
    for s in new_strikes:
        new_ids.add(s.id)
        new_features.append({
            'type': 'Feature',
            'geometry': {'type': 'Point', 'coordinates': [s.longitude, s.latitude]},
            'properties': {
                'id': s.id,
                'time': s.time.isoformat() if s.time else None,
                'age_minutes': round(s.get_age_minutes(), 1),
                'age_category': s.get_age_category(),
                'polarity': s.polarity,
                'signal_strength': s.signal_strength,
                'signal_category': s.get_signal_category(),
                'region': s.region,
                'station_count': s.station_count,
                'description': (
                    f"Signal: {s.signal_strength} \u00b5C<br>"
                    f"Polarit\u00e9: {'+' if s.polarity > 0 else '-'}<br>"
                    f"\u00c2ge: {round(s.get_age_minutes(), 1)} min"
                ),
            },
        })

    # Merger avec le GeoJSON existant en Redis
    existing = redis_get('lightning:geojson')
    kept_features = []
    if existing and isinstance(existing, dict):
        for f in existing.get('features', []):
            props = f.get('properties', {})
            fid = props.get('id', '')
            ftime = props.get('time', '')
            # Garder si : pas expiré (< 3h) et pas dupliqué avec les nouvelles
            if ftime > cutoff_iso and fid not in new_ids:
                kept_features.append(f)

    merged = kept_features + new_features
    geojson = {
        'type': 'FeatureCollection',
        'features': merged,
        'strike_count': len(merged),
        'timestamp': now.isoformat(),
    }

    redis_set('lightning:geojson', geojson, TTL)
    redis_set('lightning:health', health, TTL)
    redis_set('lightning:last_snapshot_ts', now.isoformat(), TTL)

    return {'new_strikes': len(new_features), 'total_strikes': len(merged)}


def _lightning_release() -> None:
    global _lightning_connector, _lightning_heartbeat
    if _lightning_heartbeat is not None:
        _lightning_heartbeat[1].set()
        _lightning_heartbeat = None
    if _lightning_connector is not None:
        _lightning_connector.stop()
        _lightning_connector = None


@celery_app.task(name='Flask.tasks.scheduled_tasks.lightning_snapshot')
def lightning_snapshot():
    """
    Garde le WebSocket Blitzortung ouvert dans un seul processus du worker, toutes les 10 min. Comme pour l'AIS
    (addendum 61), le propriétaire renouvelle son verrou et publie toutes les minutes depuis son propre fil
    (stream_owner) ; un processus non propriétaire ferme le connecteur qu'il aurait encore (addendum 64).
    """
    global _lightning_connector, _lightning_heartbeat
    try:
        import os
        from Flask.lib import stream_owner

        worker_id = f'blitz-ws-{os.getpid()}'
        if not stream_owner.claim(redis_conn(), LIGHTNING_LOCK_KEY, worker_id, LIGHTNING_LOCK_TTL):
            if _lightning_connector is not None:
                logger.warning('[CELERY] Foudre : verrou détenu par un autre processus, connecteur local fermé (%s)',
                               worker_id)
                _lightning_release()
            return {'success': True, 'skipped': True}

        if _lightning_connector is None:
            from Flask.modules.geopolitical.connectors.blitzortung import BlitzortungConnector
            _lightning_connector = BlitzortungConnector()
            logger.info('[CELERY] BlitzortungConnector créé (owner=%s)', worker_id)
        if _lightning_connector._ws_thread is None or not _lightning_connector._ws_thread.is_alive():
            _lightning_connector.start()
            logger.info('[CELERY] Blitzortung thread (re)démarré (owner=%s)', worker_id)
        if _lightning_heartbeat is None or not _lightning_heartbeat[0].is_alive():
            connector = _lightning_connector
            _lightning_heartbeat = stream_owner.start_heartbeat(
                redis_conn, LIGHTNING_LOCK_KEY, worker_id, LIGHTNING_LOCK_TTL, LIGHTNING_PUBLISH_S,
                publish=lambda: lightning_publish(connector), on_lost=_lightning_release, name='lightning-heartbeat')
        return {'success': True, 'owner': worker_id}
    except Exception as e:
        logger.error(f'[CELERY] Erreur Lightning snapshot: {e}', exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# GDELT CONFLICTS — cache cross-process dans geopol.db (élimine 429 inter-workers)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.update_gdelt_conflicts',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def update_gdelt_conflicts():
    """
    Tâche GDELT conflits UNIFIÉE (*/30 min) — 1 seul appel API, 3 caches alimentés :
      1. DB gdelt_cache (cross-process pour gunicorn)
      2. Redis map:conflicts:geojson (couche carte 2D/3D)
      3. Redis sec:gdelt:recent_news:48_30 (widget sécurité)

    Remplace les anciennes tâches séparées fetch_conflicts_snapshot et
    refresh_gdelt_recent_news côté GDELT (la partie RSS/ACLED reste dans leurs tâches).
    """
    try:
        app = _get_app()
        with app.app_context():
            connector = app.config.get('gdelt_structured_connector')
            if not connector:
                logger.warning('[CELERY] GDELT: gdelt_structured_connector absent de app.config')
                return {'success': False, 'error': 'connector non disponible'}

            if not getattr(connector, '_db_path', None) and not getattr(connector, '_db_manager', None):
                logger.warning('[CELERY] GDELT: ni _db_path ni _db_manager injecté — vérifier init/services.py')
                return {'success': False, 'error': 'db non configurée'}

            # force=True → bypass caches in-memory, appel API réel + écriture DB
            result = connector.get_conflict_events(days=7, limit=200, force=True)
            events = result.get('events', [])
            n = result.get('events_count', 0)

            if result.get('success'):
                logger.info(f'[OK] [CELERY] GDELT conflicts: {n} events → geopol.db')
            else:
                logger.warning(f'[CELERY] GDELT conflicts: fetch partiel ({n} events) — {result.get("error", "")}')

            # ── Distribuer vers Redis+tier2 pour carte + sécurité (évite appels API redondants) ──
            try:
                import json as _j
                from Flask.modules.geopolitical.geo_coding import COUNTRY_COORDS
                from Flask.modules.geopolitical.signals_routes import CONFLICT_COLORS
                from datetime import datetime

                # ── Cache 1 : GeoJSON pour la carte (map:conflicts:geojson) ──
                # Déduplication par pays : 1 feature par pays (le plus récent/pertinent)
                # Évite 14 rings empilés sur les mêmes coords (ex: 14 Yemen identiques)
                _country_best = {}  # country → best event
                for ev in events:
                    country = ev.get('country', '')
                    if not country or country in ('?', 'Unknown'):
                        continue
                    lat = ev.get('latitude', 0)
                    lon = ev.get('longitude', 0)
                    if lat == 0 and lon == 0:
                        coords = COUNTRY_COORDS.get(country, [0, 0])
                        lat, lon = coords
                    # Filtrer null island [0,0]
                    if lat == 0 and lon == 0:
                        continue
                    # Garder le meilleur event par pays (plus de fatalities ou confiance)
                    existing = _country_best.get(country)
                    score = (ev.get('fatalities', 0) or 0) + (ev.get('confidence', 0) or 0) * 10
                    if existing is None or score > existing.get('_score', 0):
                        ev['_lat'] = lat
                        ev['_lon'] = lon
                        ev['_score'] = score
                        _country_best[country] = ev

                gdelt_feats = []
                for country, ev in _country_best.items():
                    event_type = ev.get('event_type', 'Other conflict')
                    gdelt_feats.append({
                        'type': 'Feature',
                        'geometry': {'type': 'Point', 'coordinates': [ev['_lon'], ev['_lat']]},
                        'properties': {
                            'id': ev.get('id', ''), 'source': 'GDELT',
                            'event_type': event_type,
                            'title': ev.get('title', ''), 'country': country,
                            'date': ev.get('date', ''), 'fatalities': ev.get('fatalities', 0),
                            'confidence': ev.get('confidence', 0.5),
                            'tone': ev.get('tone'),            # absent (None) tant que l'API n'en fournit pas ; jamais 0 « neutre »
                            'color': CONFLICT_COLORS.get(event_type, '#a855f7'),
                            'url': ev.get('url', ''), 'actors': ev.get('actors', ''),
                        }
                    })

                # Lire les features ACLED existantes et les conserver
                acled_feats = []
                try:
                    old = redis_get('map:conflicts:geojson')
                    if old:
                        acled_feats = [
                            f for f in old.get('features', [])
                            if f.get('properties', {}).get('source') == 'ACLED'
                        ]
                except Exception:
                    pass

                geojson = {
                    'type': 'FeatureCollection',
                    'features': (gdelt_feats + acled_feats)[:200],
                    'metadata': {
                        'total': len(gdelt_feats) + len(acled_feats),
                        'days': 7,
                        'sources': {
                            'gdelt': {'status': 'ok', 'count': len(gdelt_feats)},
                            'acled': {'status': 'preserved', 'count': len(acled_feats)},
                        },
                        'timestamp': datetime.utcnow().isoformat(),
                    }
                }
                redis_set('map:conflicts:geojson', geojson, 7200)

                # ── Cache 2 : Widget sécurité (sec:gdelt:recent_news:48_30) ──
                sec_events = []
                for ev in events[:15]:
                    sec_events.append({
                        'date': ev.get('date', '')[:10],
                        'country': ev.get('country', 'Unknown'),
                        'event_type': ev.get('event_type', 'Conflict'),
                        'description': ev.get('title', ''),
                        'source_name': 'GDELT',
                        'source_url': ev.get('source_url', ev.get('url', '')),
                        'data_source': 'GDELT',
                    })

                # Conserver les events RSS existants
                rss_events = []
                try:
                    old_sec = redis_get('sec:gdelt:recent_news:48_30')
                    if old_sec:
                        rss_events = [
                            e for e in old_sec.get('events', [])
                            if e.get('data_source') == 'RSS'
                        ][:15]
                except Exception:
                    pass

                combined = sorted(
                    sec_events + rss_events,
                    key=lambda x: x.get('date', ''), reverse=True
                )[:30]
                sec_result = {
                    'success': True,
                    'events': combined,
                    'total': len(combined),
                    'period_hours': 48,
                    'sources': {'GDELT': len(sec_events), 'RSS': len(rss_events)},
                    'timestamp': datetime.now().isoformat(),
                }
                redis_set('sec:gdelt:recent_news:48_30', sec_result, 5400)

                # ── Cache 3 : CB-11 gdelt:tone:strategic_access (Trade-Bot super-cycle) ──
                # Filtre les articles GDELT dont le titre contient des mots-cles strategiques
                # et agrege le tone moyen. Consomme par decision_framework._check_gdelt_narrative()
                _STRATEGIC_KEYWORDS = {
                    'rare earth', 'critical mineral', 'lithium', 'cobalt', 'nickel',
                    'semiconductor', 'chip', 'strategic access', 'supply chain',
                    'sanctions', 'embargo', 'trade war', 'decoupling', 'reshoring',
                    'nearshoring', 'friendshoring', 'export control', 'mineral',
                    'terres rares', 'mineraux critiques', 'chaine approvisionnement',
                }
                strategic_tones = []
                for ev in events:
                    title = (ev.get('title', '') or '').lower()
                    if any(kw in title for kw in _STRATEGIC_KEYWORDS):
                        t = ev.get('tone', 0)
                        if isinstance(t, (int, float)):
                            strategic_tones.append(t)

                if strategic_tones:
                    avg_t = sum(strategic_tones) / len(strategic_tones)
                    redis_set('gdelt:tone:strategic_access', {
                        'article_count': len(strategic_tones),
                        'avg_tone': round(avg_t, 3),
                        'keywords_matched': len(_STRATEGIC_KEYWORDS),
                        'timestamp': datetime.utcnow().isoformat(),
                    }, 2100)  # TTL 35min (Beat */30min)
                    logger.info("[OK] [CELERY] GDELT strategic tone: %d articles, avg=%.2f",
                                len(strategic_tones), avg_t)
                else:
                    # Aucun article stratégique AVEC ton mesuré : on écrit quand même (pas de lecture morte), mais le ton est
                    # absent (None), pas 0.0 — `article_count` 0 dit qu'il n'y a rien à moyenner.
                    redis_set('gdelt:tone:strategic_access', {
                        'article_count': 0,
                        'avg_tone': None,
                        'timestamp': datetime.utcnow().isoformat(),
                    }, 2100)

                logger.info(
                    "[OK] [CELERY] GDELT unified → DB:%d, carte:%d+%d ACLED, sécu:%d+%d RSS",
                    n, len(gdelt_feats), len(acled_feats), len(sec_events), len(rss_events)
                )
            except Exception as redis_err:
                logger.warning(f'[CELERY] GDELT Redis distribution: {redis_err}')

            return {'success': result.get('success', False), 'events_count': n}
    except Exception as e:
        logger.error(f'[CELERY] Erreur update_gdelt_conflicts: {e}', exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# OPENSKY AIR TRAFFIC — 1 appel world + filtrage zones server-side
# ============================================================================

# Zones dérivées du snapshot world (lamin, lamax, lomin, lomax)
_OPENSKY_ZONES = {
    'europe':        (35, 60, -10, 30),
    'north_america': (25, 55, -130, -60),
    'middle_east':   (15, 45, 30, 65),
    'asia':          (10, 50, 100, 145),
}


@celery_app.task(name='Flask.tasks.scheduled_tasks.opensky_snapshot')
def opensky_snapshot():
    """
    Snapshote le trafic aérien OpenSky dans Redis (toutes les 10 min).
    1 seul appel API mondial → quota anonyme 400 req/jour non dépassé (144/jour).
    Filtre les zones server-side → stocke opensky:world + opensky:{zone}.
    TTL 3h (cache de résilience si API temporairement indisponible).
    """
    try:
        import requests
        from datetime import datetime

        TTL = 10800  # 3h — cache de résilience

        # 1 seul appel API (mondial, sans bbox)
        resp = requests.get(
            'https://opensky-network.org/api/states/all',
            timeout=20,
        )
        if resp.status_code == 429:
            logger.warning('[CELERY] OpenSky rate limited (429) — cache stale conservé')
            return {'success': False, 'error': 'rate_limited'}
        resp.raise_for_status()
        data = resp.json()

        if not data or 'states' not in data:
            logger.warning('[CELERY] OpenSky: réponse vide ou sans states')
            return {'success': False, 'error': 'empty_response'}

        # Parser tous les avions
        all_features = []
        for s in (data['states'] or []):
            lon, lat = s[5], s[6]
            if lon is None or lat is None:
                continue
            velocity = s[9]
            altitude = s[7] if s[7] is not None else s[13]
            true_track = s[10]
            callsign = (s[1] or '').strip() or 'N/A'
            origin = (s[2] or '').strip() or 'Unknown'
            all_features.append({
                'type': 'Feature',
                'geometry': {'type': 'Point', 'coordinates': [lon, lat]},
                'properties': {
                    'icao24': s[0],
                    'callsign': callsign,
                    'origin_country': origin,
                    'velocity': f"{velocity:.0f} m/s" if velocity else 'N/A',
                    'altitude': f"{altitude:.0f} m" if altitude else 'N/A',
                    'true_track': f"{true_track:.1f}°" if true_track else 'N/A',
                    'description': (
                        f"Callsign: {callsign}<br>"
                        f"Country: {origin}<br>"
                        f"Altitude: {altitude or 'N/A'} m<br>"
                        f"Velocity: {velocity or 'N/A'} m/s"
                    ),
                },
            })

        ts = datetime.utcnow().isoformat()

        # Stocker world
        world_geojson = {
            'type': 'FeatureCollection',
            'features': all_features,
            'timestamp': ts,
        }
        if all_features:
            redis_set('opensky:world', world_geojson, TTL)

        # Stocker les zones dérivées (filtrage server-side, 0 appel API supplémentaire)
        for zone_key, (lamin, lamax, lomin, lomax) in _OPENSKY_ZONES.items():
            zone_features = [
                f for f in all_features
                if lamin <= f['geometry']['coordinates'][1] <= lamax
                and lomin <= f['geometry']['coordinates'][0] <= lomax
            ]
            if zone_features:
                zone_geojson = {
                    'type': 'FeatureCollection',
                    'features': zone_features,
                    'timestamp': ts,
                }
                redis_set(f'opensky:{zone_key}', zone_geojson, TTL)
            logger.debug(f'[CELERY] OpenSky {zone_key}: {len(zone_features)} avions')

        logger.info(f'[OK] [CELERY] OpenSky snapshot: {len(all_features)} avions monde → Redis')
        return {'success': True, 'total_aircraft': len(all_features)}
    except Exception as e:
        logger.error(f'[CELERY] Erreur OpenSky snapshot: {e}', exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.cleanup_old_cache')
def cleanup_old_cache():
    """Nettoyage cache hebdomadaire (dimanche 2h)"""
    try:
        from Flask.cache_manager import cache_manager
        expired = cache_manager.cleanup_expired()
        old = cache_manager.cleanup_old(days=7)
        logger.info(f"[OK] [CELERY] Cache: {expired} expirés + {old} anciens supprimés")
        return {'success': True, 'expired': expired, 'old': old}
    except Exception as e:
        logger.error(f"[CELERY] Erreur cache cleanup: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# RÉ-ANALYSE THÉMATIQUE — tâche auto-chaînée par batches
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.reanalyze_themes_batch', bind=True, max_retries=0)
def reanalyze_themes_batch(self, batch_size=500, offset=0, analyzed_total=0):
    """
    Ré-analyse thématique de tous les articles par batches auto-chaînés.
    Lancée manuellement après ajout de nouveaux thèmes.
    """
    try:
        app = _get_app()
        with app.app_context():
            theme_analyzer = app.config.get('theme_analyzer')
            if not theme_analyzer:
                logger.error("[CELERY] theme_analyzer non disponible dans app.config")
                return {'success': False, 'error': 'theme_analyzer not available'}

            theme_analyzer.clear_cache()
            db_manager = app.config.get('db_manager')
            conn = db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("SELECT id, title, content FROM articles ORDER BY id LIMIT ? OFFSET ?",
                           (batch_size, offset))
            rows = cursor.fetchall()
            conn.close()

            if not rows:
                logger.info(f"[THEMES] Ré-analyse TERMINÉE — {analyzed_total} articles tagués")
                return {'success': True, 'done': True, 'analyzed_total': analyzed_total}

            batch_analyzed = 0
            for row in rows:
                art_id = row[0] if isinstance(row, (list, tuple)) else row['id']
                title = row[1] if isinstance(row, (list, tuple)) else row['title']
                content = row[2] if isinstance(row, (list, tuple)) else row['content']
                scores = theme_analyzer.analyze_article(content or '', title or '')
                if scores:
                    theme_analyzer.save_theme_analysis(art_id, scores)
                    batch_analyzed += 1

            new_total = analyzed_total + batch_analyzed
            new_offset = offset + batch_size
            logger.info(f"[THEMES] Batch {offset}-{new_offset}: {batch_analyzed} tagués (cumul: {new_total})")

            reanalyze_themes_batch.apply_async(
                kwargs={'batch_size': batch_size, 'offset': new_offset, 'analyzed_total': new_total},
                countdown=2
            )
            return {'success': True, 'done': False, 'batch_analyzed': batch_analyzed, 'offset': new_offset}

    except Exception as e:
        logger.error(f"[CELERY] Erreur reanalyze_themes_batch: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ---------------------------------------------------------------------------
# Patterns narratifs transnationaux (Option C — co-occurrence entités SpaCy)
# ---------------------------------------------------------------------------
@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_narrative_patterns',
                 soft_time_limit=1680, time_limit=1800)
@_task_dedup(lock_ttl=1800)
def precompute_narrative_patterns():
    """Pré-calcul des patterns narratifs transnationaux.

    Pipeline NER SpaCy → graphe co-occurrence → clusters → Redis.
    Redis: geo_narrative:patterns:{days}:{min_countries}  TTL 4h.
    """
    try:
        app = _get_app()
        with app.app_context():
            analyzer = app.config.get('geo_narrative_analyzer')
            if not analyzer:
                logger.warning("[CELERY] geo_narrative_analyzer non disponible")
                return {'success': False, 'error': 'analyzer not available'}

            results = {}
            for days, min_c in [(7, 2), (3, 2)]:
                patterns = analyzer.detect_transnational_patterns(
                    days=days, min_countries=min_c, force_compute=True
                )
                results[f'{days}d_{min_c}c'] = len(patterns)
                logger.info(
                    f"[CELERY] narrative_patterns {days}d/{min_c}c: "
                    f"{len(patterns)} patterns"
                )

            # Liberer la memoire des structures NER intermediaires
            import gc
            gc.collect()
            return {'success': True, 'precomputed': results}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_narrative_patterns: {e}",
                     exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# ARCHIVISTE — Enrichissement NBER continu
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.nber_enrich_and_ingest',
                 bind=True, max_retries=0, time_limit=1800, soft_time_limit=1700)
@_task_dedup(lock_ttl=1800)
def nber_enrich_and_ingest(self):
    """Enrichissement continu NBER : recherche → download PDF → ingestion.

    Tourne 1x/jour via Beat (queue data). Cherche des papers NBER par
    seed queries geopolitiques/economiques, telecharge les PDFs des papers
    non encore ingeres, et les injecte dans document_content via document_ingester.
    """
    import asyncio
    import os

    try:
        app = _get_app()
        with app.app_context():
            from Flask.archiviste_v4.clients.nber_client import NBERClient, NBER_CLI_AVAILABLE

            if not NBER_CLI_AVAILABLE:
                logger.info("[NBER:enrich] nber-cli non installe, skip")
                return {'success': True, 'skipped': True, 'reason': 'nber-cli not installed'}

            # Repertoire de stockage PDFs
            base_dir = os.environ.get('GEOPOL_BASE_DIR', '/var/www/geopol')
            sources_dir = os.path.join(base_dir, 'SOURCES', 'nber')
            os.makedirs(sources_dir, exist_ok=True)

            # Lister les PDFs deja presents pour ne pas re-telecharger
            existing_pdfs = set()
            if os.path.isdir(sources_dir):
                for f in os.listdir(sources_dir):
                    if f.endswith('.pdf'):
                        existing_pdfs.add(f.replace('.pdf', ''))

            logger.info(f"[NBER:enrich] {len(existing_pdfs)} PDFs deja presents")

            # Phase 1 : Recherche + download
            client = NBERClient()
            loop = asyncio.new_event_loop()
            try:
                stats = loop.run_until_complete(
                    client.enrich_and_ingest(
                        max_papers_per_query=10,
                        download_dir=sources_dir,
                        already_ingested=existing_pdfs,
                    )
                )
            finally:
                loop.close()

            # Phase 2 : Ingestion des nouveaux PDFs dans document_content
            ingestion_report = {'ingested': 0, 'sections': 0}
            if stats.get('pdfs_downloaded', 0) > 0:
                try:
                    from Flask.archiviste_v4.core.document_ingester import ingest_sources_directory
                    from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4

                    db = ArchivisteDatabaseV4()
                    report = ingest_sources_directory(db, sources_dir)
                    ingestion_report['ingested'] = report.get('ingested', 0)
                    ingestion_report['sections'] = report.get('total_sections', 0)
                    logger.info(
                        "[NBER:enrich] Ingestion: %d fichiers, %d sections",
                        report.get('ingested', 0), report.get('total_sections', 0)
                    )
                except Exception as e:
                    logger.error(f"[NBER:enrich] Erreur ingestion: {e}")

            result = {
                'success': True,
                'search': stats,
                'ingestion': ingestion_report,
            }
            logger.info(
                "[NBER:enrich] Termine — %d queries, %d nouveaux, %d PDFs, %d sections",
                stats.get('queries_run', 0), stats.get('papers_new', 0),
                stats.get('pdfs_downloaded', 0), ingestion_report.get('sections', 0)
            )
            return result

    except Exception as e:
        logger.error(f"[NBER:enrich] Erreur globale: {e}")
        return {'success': False, 'error': str(e)}


# ============================================================================
# ARCHIVISTE — Enrichissement IMF eLibrary (catalogue Excel + PDFs)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.imf_elibrary_enrich',
                 bind=True, max_retries=0, time_limit=1800, soft_time_limit=1700)
@_task_dedup(lock_ttl=1800)
def imf_elibrary_enrich(self):
    """Enrichissement IMF eLibrary : MAJ catalogue Excel → score → download PDFs → ingestion.

    Tourne 1x/semaine via Beat (queue data). Telecharge le dernier catalogue
    Excel IMF, filtre les publications pertinentes (Working Papers, Policy Papers),
    telecharge les PDFs des plus pertinents, et les ingere via document_ingester.
    """
    import asyncio
    import os

    try:
        app = _get_app()
        with app.app_context():
            from Flask.archiviste_v4.clients.imf_elibrary_client import IMFeLibraryClient

            base_dir = os.environ.get('GEOPOL_BASE_DIR', '/var/www/geopol')
            sources_dir = os.path.join(base_dir, 'SOURCES', 'imf')
            catalog_path = os.path.join(sources_dir, 'IMF_Main_MetaData.xlsx')
            os.makedirs(sources_dir, exist_ok=True)

            client = IMFeLibraryClient(catalog_path=catalog_path)
            loop = asyncio.new_event_loop()

            try:
                # Phase 1 : MAJ catalogue Excel
                refresh_result = loop.run_until_complete(
                    client.refresh_catalog(dest_dir=sources_dir)
                )
                logger.info(
                    "[IMF:enrich] Catalogue: %s (%s publications)",
                    refresh_result.get('status'),
                    refresh_result.get('publications', '?')
                )

                # Phase 2 : Recherche + download PDFs
                existing_pdfs = set()
                for f in os.listdir(sources_dir):
                    if f.endswith('.pdf'):
                        existing_pdfs.add(f.replace('.pdf', '').replace('imf_', ''))

                stats = loop.run_until_complete(
                    client.enrich_and_ingest(
                        max_papers=30,
                        download_dir=sources_dir,
                        already_ingested=existing_pdfs,
                    )
                )
            finally:
                loop.close()

            # Phase 3 : Ingestion des PDFs dans document_content
            ingestion_report = {'ingested': 0, 'sections': 0}
            if stats.get('pdfs_downloaded', 0) > 0:
                try:
                    from Flask.archiviste_v4.core.document_ingester import ingest_sources_directory
                    from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4

                    db = ArchivisteDatabaseV4()
                    report = ingest_sources_directory(db, sources_dir)
                    ingestion_report['ingested'] = report.get('ingested', 0)
                    ingestion_report['sections'] = report.get('total_sections', 0)
                    logger.info(
                        "[IMF:enrich] Ingestion: %d fichiers, %d sections",
                        report.get('ingested', 0), report.get('total_sections', 0)
                    )
                except Exception as e:
                    logger.error(f"[IMF:enrich] Erreur ingestion: {e}")

            result = {
                'success': True,
                'catalog': refresh_result,
                'search': stats,
                'ingestion': ingestion_report,
            }
            logger.info(
                "[IMF:enrich] Termine — %d scores, %d nouveaux, %d PDFs, %d sections",
                stats.get('papers_scored', 0), stats.get('papers_new', 0),
                stats.get('pdfs_downloaded', 0), ingestion_report.get('sections', 0)
            )
            return result

    except Exception as e:
        logger.error(f"[IMF:enrich] Erreur globale: {e}")
        return {'success': False, 'error': str(e)}


# ============================================================================
# ARCHIVISTE — Enrichissement Herodote.net (scraping HTML cliodynamique)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.herodote_enrich_and_ingest',
                 bind=True, max_retries=0, time_limit=3600, soft_time_limit=3500)
@_task_dedup(lock_ttl=3600)
def herodote_enrich_and_ingest(self):
    """Enrichissement Herodote.net : scrape dossiers → articles → ingestion.

    Tourne 1x/semaine via Beat (queue data). Scrape 20 dossiers par run,
    ingere le texte HTML dans document_content via document_ingester.
    Rate-limited a 1.5s entre requetes (politesse petit site editorial).
    """
    import asyncio

    try:
        app = _get_app()
        with app.app_context():
            from Flask.archiviste_v4.clients.herodote_client import HerodoteClient
            from Flask.archiviste_v4.core.document_ingester import ingest_text_article
            from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4

            db = ArchivisteDatabaseV4()
            client = HerodoteClient()

            # Recuperer les document_id deja ingeres
            try:
                conn = db._get_connection()
                cur = conn.cursor()
                cur.execute("SELECT DISTINCT source_file FROM document_content WHERE source_file LIKE 'herodote:%'")
                already_ingested = {row[0].split('/')[-1] for row in cur.fetchall()}
            except Exception:
                already_ingested = set()

            logger.info(f"[HERODOTE:enrich] {len(already_ingested)} articles deja ingeres")

            # Fichier de progression pour savoir ou on en est
            import json, os
            from datetime import datetime
            progress_file = os.path.join(
                os.environ.get('GEOPOL_BASE_DIR', '/var/www/geopol'),
                'instance', 'herodote_progress.json'
            )
            progress = {}
            if os.path.exists(progress_file):
                try:
                    with open(progress_file) as f:
                        progress = json.load(f)
                except Exception:
                    pass
            last_offset = progress.get('last_offset', 0)

            loop = asyncio.new_event_loop()
            try:
                # Phase 1 : Liste des dossiers
                dossiers = loop.run_until_complete(client.fetch_all_dossier_ids())
                if not dossiers:
                    return {'success': True, 'skipped': True, 'reason': 'no dossiers found'}

                # Rotation : 20 dossiers a partir de l'offset
                batch_size = 20
                start = last_offset % len(dossiers)
                batch = dossiers[start:start + batch_size]
                if len(batch) < batch_size:
                    batch += dossiers[:batch_size - len(batch)]

                logger.info(
                    "[HERODOTE:enrich] Batch dossiers %d-%d / %d",
                    start, start + len(batch), len(dossiers)
                )

                total_ingested = 0
                total_sections = 0

                for dossier in batch:
                    try:
                        articles = loop.run_until_complete(
                            client.fetch_dossier_articles(dossier['id'], dossier.get('url'))
                        )

                        for article in articles[:30]:
                            art_id = client._article_id(article['url'])
                            source_key = f"herodote:dossier-{dossier['id']}/{art_id}"

                            if art_id in already_ingested:
                                continue

                            text_data = loop.run_until_complete(
                                client.fetch_article_text(article['url'])
                            )
                            if not text_data or not text_data.get('text'):
                                continue

                            # Ingerer dans document_content
                            n_sections = ingest_text_article(
                                db,
                                document_id=art_id,
                                source_file=source_key,
                                text=text_data['text'],
                                title=text_data.get('title', article.get('title', '')),
                            )
                            if n_sections > 0:
                                total_ingested += 1
                                total_sections += n_sections
                                already_ingested.add(art_id)

                    except Exception as e:
                        logger.warning(f"[HERODOTE:enrich] Skip dossier {dossier['id']}: {e}")

                # Sauver progression
                progress['last_offset'] = start + batch_size
                progress['last_run'] = datetime.now().isoformat()
                progress['total_dossiers'] = len(dossiers)
                try:
                    with open(progress_file, 'w') as f:
                        json.dump(progress, f)
                except Exception:
                    pass

            finally:
                loop.close()

            result = {
                'success': True,
                'dossiers_batch': f"{start}-{start + len(batch)}",
                'total_dossiers': len(dossiers),
                'articles_ingested': total_ingested,
                'sections_added': total_sections,
                'already_known': len(already_ingested),
            }
            logger.info(
                "[HERODOTE:enrich] Termine — batch %d-%d, %d articles, %d sections",
                start, start + len(batch), total_ingested, total_sections
            )
            return result

    except Exception as e:
        logger.error(f"[HERODOTE:enrich] Erreur globale: {e}")
        return {'success': False, 'error': str(e)}


# ============================================================================
# ARCHIVISTE — Enrichissement Persee.fr (OAI-PMH + scrape HTML academique)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.persee_enrich_and_ingest',
                 bind=True, max_retries=0, time_limit=3600, soft_time_limit=3500)
@_task_dedup(lock_ttl=3600)
def persee_enrich_and_ingest(self):
    """Enrichissement Persee.fr : OAI-PMH -> scrape texte -> ingestion.

    Tourne 1x/semaine via Beat (vendredi 1h, queue data).
    Rotation sur 4 disciplines (economie, histoire, sci.politique, demographie).
    30 articles par run, rate-limited 2s entre requetes.
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.archiviste_v4.clients.persee_client import PerseeClient
            from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
            import json, os
            from datetime import datetime   # absent : la tâche échouait avant d'enregistrer sa progression

            db = ArchivisteDatabaseV4()
            client = PerseeClient()

            # Recuperer les articles deja ingeres
            try:
                conn = db._get_connection()
                cur = conn.cursor()
                cur.execute("SELECT DISTINCT source_file FROM document_content WHERE source_file LIKE 'persee:%'")
                already_ingested = {row[0].replace('persee:', '') for row in cur.fetchall()}
            except Exception:
                already_ingested = set()

            logger.info("[PERSEE:enrich] %d articles deja ingeres", len(already_ingested))

            # Fichier de progression (rotation discipline + resumptionToken)
            progress_file = os.path.join(
                os.environ.get('GEOPOL_BASE_DIR', '/var/www/geopol'),
                'instance', 'persee_progress.json'
            )
            progress = {}
            if os.path.exists(progress_file):
                try:
                    with open(progress_file) as f:
                        progress = json.load(f)
                except Exception:
                    pass

            # Rotation des disciplines : une par run
            disciplines = ['economie', 'histoire', 'science_politique', 'demographie']
            disc_index = progress.get('discipline_index', 0) % len(disciplines)
            discipline = disciplines[disc_index]

            # Reprendre le resumptionToken si meme discipline
            resumption_token = None
            if progress.get('current_discipline') == discipline:
                resumption_token = progress.get('resumption_token')

            logger.info(
                "[PERSEE:enrich] Discipline: %s (index %d), token: %s",
                discipline, disc_index,
                'oui' if resumption_token else 'non'
            )

            # Lancer l'enrichissement
            import asyncio
            loop = asyncio.new_event_loop()
            try:
                result = loop.run_until_complete(
                    client.enrich_and_ingest(
                        db=db,
                        discipline=discipline,
                        resumption_token=resumption_token,
                        batch_size=30,
                        already_ingested=already_ingested,
                    )
                )
            finally:
                loop.close()

            # Sauver progression
            next_token = result.get('next_token')
            if next_token:
                # Continuer la meme discipline au prochain run
                progress['current_discipline'] = discipline
                progress['resumption_token'] = next_token
                progress['discipline_index'] = disc_index
            else:
                # Discipline epuisee -> passer a la suivante
                progress['current_discipline'] = None
                progress['resumption_token'] = None
                progress['discipline_index'] = disc_index + 1

            progress['last_run'] = datetime.now().isoformat()
            progress['last_result'] = {
                'discipline': discipline,
                'articles_ingested': result.get('articles_ingested', 0),
                'sections_added': result.get('sections_added', 0),
            }

            try:
                with open(progress_file, 'w') as f:
                    json.dump(progress, f)
            except Exception:
                pass

            final = {
                'success': True,
                'discipline': discipline,
                'articles_ingested': result.get('articles_ingested', 0),
                'sections_added': result.get('sections_added', 0),
                'has_more': bool(next_token),
                'already_known': len(already_ingested),
            }
            logger.info(
                "[PERSEE:enrich] Termine — %s, %d articles, %d sections, more=%s",
                discipline, final['articles_ingested'],
                final['sections_added'], final['has_more']
            )
            return final

    except Exception as e:
        logger.error("[PERSEE:enrich] Erreur globale: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# ARCHIVISTE — Auto-ingestion SOURCES/ + seeding chaines causales
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.archiviste_ensure_seeded',
                 bind=True, max_retries=0, time_limit=300, soft_time_limit=240)
@_task_dedup(lock_ttl=300)
def archiviste_ensure_seeded(self):
    """Verifie et seed les chaines causales Boyer si la table est vide.

    Idempotent : ne re-seed pas si des chaines existent deja.
    Tourne au demarrage du beat + 1x/semaine (dimanche 5h).
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4

            db = ArchivisteDatabaseV4()
            conn = db._get_connection()
            cur = conn.cursor()

            # Verifier si des chaines existent
            try:
                cur.execute("SELECT COUNT(*) FROM causal_chains")
                count = cur.fetchone()[0]
            except Exception:
                count = 0

            if count > 0:
                logger.info("[ARCHIVISTE:seed] %d chaines causales deja presentes — skip", count)
                return {'success': True, 'action': 'skip', 'existing_chains': count}

            # Seeder les mecanismes Boyer + crises historiques
            from Flask.archiviste_v4.core.causal_chains_seeder import seed_all_chains
            result = seed_all_chains(db)
            logger.info("[ARCHIVISTE:seed] Seeding termine — %s", result)
            return {'success': True, 'action': 'seeded', 'result': result}

    except Exception as e:
        logger.error("[ARCHIVISTE:seed] Erreur: %s", e)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.archiviste_ingest_local_sources',
                 bind=True, max_retries=0, time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=600)
def archiviste_ingest_local_sources(self):
    """Ingere les PDFs du dossier SOURCES/ dans la base documentaire Archiviste.

    Idempotent : n'ingere que les fichiers non encore presents.
    Tourne 1x/mois (1er du mois a 4h30).
    """
    try:
        app = _get_app()
        with app.app_context():
            from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
            from Flask.archiviste_v4.core.document_ingester import ingest_sources_directory
            import os

            sources_dir = os.path.join(
                os.environ.get('GEOPOL_BASE_DIR', '/var/www/geopol'),
                'SOURCES'
            )
            if not os.path.isdir(sources_dir):
                logger.info("[ARCHIVISTE:ingest] Dossier SOURCES/ introuvable: %s", sources_dir)
                return {'success': True, 'action': 'skip', 'reason': 'no_sources_dir'}

            # La fonction attend la base en premier argument (l'appel sans base
            # levait TypeError a chaque passage mensuel : rien n'etait ingere)
            result = ingest_sources_directory(ArchivisteDatabaseV4(), sources_dir)
            logger.info(
                "[ARCHIVISTE:ingest] Ingestion SOURCES/ — %d fichiers, %d sections",
                result.get('ingested', 0), result.get('total_sections', 0)
            )
            return {
                'success': True,
                'action': 'ingested',
                'files_processed': result.get('ingested', 0),
                'sections_added': result.get('total_sections', 0),
            }

    except Exception as e:
        logger.error("[ARCHIVISTE:ingest] Erreur: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# ARCHIVISTE V5 — Pré-calcul contextes temporels
# ============================================================================

# Budgets du pré-calcul (lot 6 de l'audit fonctionnel, 20/12/2026), sous sa limite souple de 540 s : le reclassement des
# sections avance par lots validés pendant au plus ARCHIVISTE_RECLASSIFY_BUDGET_S, puis aucune requête ne commence après
# ARCHIVISTE_PRECOMPUTE_DEADLINE_S. Les requêtes des consommateurs (Investo-mètre, Oracle) passent en premier.
ARCHIVISTE_RECLASSIFY_BUDGET_S = 180
ARCHIVISTE_PRECOMPUTE_DEADLINE_S = 480


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_archiviste_contexts',
                 bind=True, max_retries=1, time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=600)
def precompute_archiviste_contexts(self):
    """Pré-calcule les contextes temporels lus par l'Investo-mètre, l'Oracle et les rapports.

    Sources des requêtes : requêtes des consommateurs, personnalités du Politico-mètre (par score composite),
    matériaux critiques, zones de conflit. Stockage : redis_set (Redis + Tier-2 SQLite), TTL 6 h.

    Lot 6 de l'audit fonctionnel (20/12/2026), relevé A24 du serveur :
      - le calcul passait par `test_client` vers une route enregistrée dans le seul site : 404 dans ce worker, rien
        n'était calculé et la tâche répondait `success: True` (« 0 computed »). Il appelle désormais directement
        `run_temporal_query` ;
      - la requête des personnalités importait un nom absent de `Flask.database_pg` : la base vient de `app.config` ;
      - le reclassement des sections, tout ou rien, prenait toute la limite souple : il avance par lots, sous budget.
    """
    import hashlib
    import time
    from types import SimpleNamespace

    try:
        from celery.exceptions import SoftTimeLimitExceeded
    except ImportError:                       # pragma: no cover - Celery est installé avec les tâches
        SoftTimeLimitExceeded = None

    started = time.monotonic()
    try:
        app = _get_app()
        with app.app_context():
            from Flask.utils.redis_cache import redis_set as _tq_set, redis_get as _tq_get
            from Flask.archiviste_v4.routes.api_routes import run_temporal_query

            TTL = 21600  # 6h — glissant, cohérent pour données géopolitiques
            db_manager = app.config.get('db_manager')
            if db_manager is None:
                return {'success': False, 'error': 'db_manager absent de la configuration'}

            # ── 0. Sections deja ingerees : reclassement avec les detecteurs actuels, par lots, sous budget
            reclassified = None
            try:
                from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
                from Flask.archiviste_v4.core.document_ingester import reclassify_sections
                reclassified = reclassify_sections(ArchivisteDatabaseV4(), budget_s=ARCHIVISTE_RECLASSIFY_BUDGET_S)
                if reclassified:
                    logger.info("[ARCHIVISTE] %d sections reclassees", reclassified)
            except Exception as e:
                if SoftTimeLimitExceeded and isinstance(e, SoftTimeLimitExceeded):
                    raise
                logger.warning("[ARCHIVISTE] Reclassement des sections: %s", e)

            queries = []

            # ── 1. Requêtes des consommateurs (Investo-mètre, Oracle, rapports), en premier ──
            _consumer_queries = [
                'geopolitique mondiale',
                'Europe economie investissement',
                'Chine economie technologie',
                'Etats-Unis politique economique',
                'energie petrole gaz',
                'semiconducteurs technologie',
                'economic tension mondiale',
                'political tension mondiale',
                'emotional tension mondiale',
            ]
            for cq in _consumer_queries:
                queries.append({'query': cq, 'days': 30, 'tag': f'consumer:{cq.split()[0]}'})

            # ── 2. Top personnalités PM ──────────────────────────
            pm_error = None
            try:
                conn = db_manager.get_connection()
                cur = conn.cursor()
                # Dernier agrégat de chaque personnalité ; sans score mesuré, en fin de liste (jamais un score de 0
                # par défaut). L'ancienne requête (DISTINCT, tri sur une expression hors de la liste) était refusée par
                # PostgreSQL, ce que masquait l'import en échec.
                cur.execute("""
                    SELECT p.name, p.country_code
                    FROM pm_personalities p
                    LEFT JOIN LATERAL (
                        SELECT composite_score FROM pm_daily_aggregates
                        WHERE personality_id = p.id ORDER BY day DESC LIMIT 1
                    ) a ON true
                    WHERE p.enabled = true
                    ORDER BY a.composite_score DESC NULLS LAST, p.name
                    LIMIT 10
                """)
                for row in cur.fetchall():
                    name, country = row[0], row[1]
                    queries.append({'query': f"{name} {country}", 'days': 30, 'tag': f'pm:{name}'})
                conn.close()
            except Exception as e:
                if SoftTimeLimitExceeded and isinstance(e, SoftTimeLimitExceeded):
                    raise
                pm_error = str(e)[:200]
                logger.warning(f"[ARCHIVISTE:PRE] PM queries failed: {e}")

            # ── 3. Matériaux critiques stratégiques ──────────────
            _critical_materials = [
                'cobalt Congo', 'lithium batteries', 'neodymium aimants',
                'gallium semiconducteurs', 'germanium optique',
                'tungsten defense', 'graphite batteries', 'nickel batteries'
            ]
            for mat_q in _critical_materials:
                queries.append({'query': mat_q, 'days': 90, 'tag': f'strat:{mat_q.split()[0]}'})

            # ── 4. Zones de conflit ──────────────────────────────
            _conflict_zones = [
                'Ukraine Russie conflit', 'Gaza Palestine conflit',
                'Soudan guerre', 'Kivu Congo conflit', 'Mer Rouge Houthis'
            ]
            for zone_q in _conflict_zones:
                queries.append({'query': zone_q, 'days': 30, 'tag': f'sec:{zone_q.split()[0]}'})

            # ── Exécution : appel direct, sans le RAG ni RoBERTa absents de ce worker (déclarés dans source_errors)
            service = SimpleNamespace(db_manager=db_manager, rag_indexer=app.config.get('RAG_INDEXER'), roberta=None)
            computed, skipped, failed, deferred, empty = 0, 0, [], 0, 0
            for q in queries:
                if time.monotonic() - started >= ARCHIVISTE_PRECOMPUTE_DEADLINE_S:
                    deferred = len(queries) - computed - skipped - len(failed) - empty
                    break
                cache_key = 'archiviste:tq:' + hashlib.md5(
                    f"{q['query']}:{q['days']}".encode()
                ).hexdigest()

                # Skip si cache encore frais (>50% du TTL restant)
                existing = _tq_get(cache_key)
                if existing and isinstance(existing, dict):
                    cached_at = existing.get('_cached_at', 0)
                    if time.time() - cached_at < TTL * 0.5:
                        skipped += 1
                        continue
                try:
                    data = run_temporal_query(service, q['query'], days=q['days'], limit=10,
                                              with_sentiment=False, use_cache=False, remember=False)
                except Exception as e:
                    if SoftTimeLimitExceeded and isinstance(e, SoftTimeLimitExceeded):
                        raise
                    failed.append(q['tag'])
                    logger.warning("[ARCHIVISTE:PRE] Query '%s' failed: %s", q['query'], e)
                    continue
                if not data.get('success'):
                    failed.append(q['tag'])
                    logger.warning("[ARCHIVISTE:PRE] Query '%s' en échec : %s", q['query'], data.get('error'))
                    continue
                if not data.get('total_results'):
                    empty += 1              # rien trouvé : pas de cache, l'absence reste une absence
                    continue
                data['_cached_at'] = time.time()
                data['_tag'] = q['tag']
                _tq_set(cache_key, data, TTL)
                computed += 1

            logger.info("[ARCHIVISTE:PRE] Terminé : %d calculées, %d fraîches, %d sans résultat, %d en échec, "
                        "%d reportées ; %.0f s", computed, skipped, empty, len(failed), deferred,
                        time.monotonic() - started)
            ok = computed + skipped + empty > 0
            out = {'success': ok, 'computed': computed, 'skipped': skipped, 'empty': empty,
                   'failed': failed, 'deferred': deferred, 'total_queries': len(queries),
                   'reclassified': reclassified, 'pm_error': pm_error}
            if not ok:
                out['error'] = 'aucune requête temporelle calculée'
            return out
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_archiviste_contexts: {e}",
                     exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# OMEGA RESONANCE — Corrélations temporelles cross-domaine (4x/jour)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.resonance_compute',
                 time_limit=600, soft_time_limit=540, queue='slow', max_retries=0)
@_task_dedup(lock_ttl=120)
def resonance_compute():
    """Snapshot séries temporelles + calcul corrélations RESONATES_WITH."""
    try:
        app = _get_app()
        with app.app_context():
            from Flask.lib.omega_resonance import snapshot_all_series, compute_correlations

            # 1. Snapshots quotidiens (PG + Redis)
            snapshots = snapshot_all_series()
            logger.info('[CELERY] Resonance snapshots: %s',
                        {k: (v if isinstance(v, int) else f'{v:.2f}')
                         for k, v in (snapshots or {}).items()})

            # 2. Calcul corrélations Spearman
            correlations = compute_correlations()
            logger.info('[CELERY] Resonance: %d corrélations significatives', len(correlations))

            return {
                'success': True,
                'snapshots': len(snapshots or {}),
                'correlations': len(correlations),
                'top': correlations[0]['label'] if correlations else None,
            }
    except Exception as e:
        logger.error('[CELERY] resonance_compute: %s', e, exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# CRYPTO — CoinGecko → Redis (cache_only pattern)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_crypto_prices',
                 soft_time_limit=60, time_limit=90)
@_task_dedup(lock_ttl=120)
def precompute_crypto_prices():
    """Récupère prix crypto via CoinGecko et stocke dans Redis."""
    import os, requests
    from datetime import datetime

    TRACKED_COINS = [
        'bitcoin', 'ethereum', 'binancecoin', 'solana', 'ripple',
        'cardano', 'polkadot', 'dogecoin', 'avalanche-2', 'chainlink'
    ]
    COINGECKO_BASE = "https://api.coingecko.com/api/v3"

    try:
        headers = {'User-Agent': 'Geopol-Analytics/2.0', 'Accept': 'application/json'}
        api_key = os.environ.get('COINGECKO_API_KEY', '')
        if api_key:
            headers['x-cg-demo-api-key'] = api_key

        # 1. Prices
        ids = ','.join(TRACKED_COINS)
        resp = requests.get(f"{COINGECKO_BASE}/coins/markets", params={
            'vs_currency': 'usd', 'ids': ids,
            'order': 'market_cap_desc', 'per_page': len(TRACKED_COINS),
            'page': 1, 'sparkline': 'false',
            'price_change_percentage': '24h'
        }, headers=headers, timeout=15)
        resp.raise_for_status()
        coins = resp.json()

        prices_data = [{
            'id': c.get('id'), 'name': c.get('name'),
            'symbol': c.get('symbol', '').upper(),
            'price': c.get('current_price', 0),
            'change_24h': c.get('price_change_percentage_24h', 0),
            'market_cap': c.get('market_cap', 0),
            'volume_24h': c.get('total_volume', 0),
            'high_24h': c.get('high_24h', 0),
            'low_24h': c.get('low_24h', 0),
            'rank': c.get('market_cap_rank'),
            'image': c.get('image', ''),
            'current_price': c.get('current_price', 0),
            'change_percent': c.get('price_change_percentage_24h', 0),
        } for c in coins]

        redis_set('economic:crypto:prices', {
            'success': True, 'data': prices_data,
            'cryptos': prices_data,
            'count': len(prices_data), 'currency': 'usd',
            'timestamp': datetime.now().isoformat(), 'source': 'CoinGecko'
        }, 7200)

        # 2. Global market overview
        resp2 = requests.get(f"{COINGECKO_BASE}/global",
                             headers=headers, timeout=15)
        resp2.raise_for_status()
        d = resp2.json().get('data', {})
        dominance = d.get('market_cap_percentage', {})

        redis_set('economic:crypto:global', {
            'success': True,
            'total_market_cap': d.get('total_market_cap', {}).get('usd', 0),
            'total_volume_24h': d.get('total_volume', {}).get('usd', 0),
            'btc_dominance': dominance.get('btc', 0),
            'eth_dominance': dominance.get('eth', 0),
            'active_cryptocurrencies': d.get('active_cryptocurrencies', 0),
            'active_cryptos': d.get('active_cryptocurrencies', 0),
            'markets': d.get('markets', 0),
            'timestamp': datetime.now().isoformat(), 'source': 'CoinGecko'
        }, 7200)

        logger.info(f"[OK] [CELERY] Crypto: {len(prices_data)} coins en cache Redis")
        return {'success': True, 'count': len(prices_data)}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_crypto_prices: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# OBLIGATIONS D'ÉTAT — Rendements + Signaux d'interprétation
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_bond_signals',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def precompute_bond_signals():
    """Taux souverains en points datés (FRED, Banque de France, Bundesbank ; repli Yahoo daté) et signaux."""
    from datetime import datetime, timedelta
    try:
        app = _get_app()
        with app.app_context():
            # Taux en points datés (lot 8 de l'audit fonctionnel, 20/12/2026 ; règles dans sovereign_yields.py).
            # Avant : un dictionnaire de nombres sans date, où un OAT quotidien était rapproché d'un Bund mensuel,
            # un « 2 ans US » pouvait être le bon à 13 semaines (^IRX) et le momentum mêlait FRED et Yahoo.
            from Flask.modules.economic import sovereign_yields as sy
            today = datetime.now().date()
            points = {}

            # 1. US — FRED DGS2/5/10/30 (cache de la courbe du Trésor, 12 observations datées par série)
            us_points, us_prev = sy.fred_daily_points(redis_get('flux:macro:fred:treasury_curve'))
            points.update(us_points)
            if us_points:
                logger.info("[BONDS] FRED treasury_curve: %d rendements US (%s)", len(us_points),
                            ', '.join(f"{k}@{p['date']}" for k, p in us_points.items()))
            # Repli Yahoo (^FVX, ^TNX, ^TYX) pour un taux US absent ou périmé : clôtures datées ; pas de 2 ans
            us_fresh, _ = sy.split_fresh(us_points, today)
            wanted = [k for k in sy.YAHOO_DAILY.values() if k not in us_fresh]
            if wanted:
                closes = {}
                try:
                    import yfinance as yf_lib
                    for ticker, key in sy.YAHOO_DAILY.items():
                        if key not in wanted:
                            continue
                        try:
                            hist = yf_lib.Ticker(ticker).history(period='15d')
                            closes[ticker] = [(idx.date().isoformat(), float(c))
                                              for idx, c in hist['Close'].dropna().items()]
                        except Exception as e_y:
                            logger.warning(f"[BONDS] {ticker}: {e_y}")
                except Exception as e_yf:
                    logger.warning(f"[BONDS] yfinance: {e_yf}")
                y_points, y_prev = sy.yahoo_daily_points(closes, wanted)
                points.update(y_points)
                if 'us_10y' in y_points:
                    us_prev = y_prev      # le momentum suit la série du niveau
                if y_points:
                    logger.info("[BONDS] Repli Yahoo: %s", ', '.join(f"{k}@{p['date']}" for k, p in y_points.items()))

            # 2. FR — Banque de France, courbe TEC quotidienne
            try:
                from Flask.modules.economic.connectors.bdf_webstat import get_tec_curve
                points.update(sy.tec_points(get_tec_curve()))
                if 'fr_10y' in points:
                    logger.info("[BONDS] BdF TEC fr_10y=%.3f @ %s", points['fr_10y']['value'], points['fr_10y']['date'])
            except Exception as e_bdf:
                logger.warning(f"[BONDS] BdF Webstat: {e_bdf}")

            # 3. DE — Bundesbank, 10 ans quotidien dérivé de la courbe des titres fédéraux
            from Flask.modules.economic.connectors.bundesbank import get_bund_10y
            bund = get_bund_10y()
            if sy.bund_point(bund):
                points['de_10y'] = sy.bund_point(bund)
                logger.info("[BONDS] Bundesbank de_10y=%.3f @ %s", bund['value'], bund['date'])
            else:
                logger.warning("[BONDS] Bundesbank: %s", bund.get('error'))

            # 4. Moyennes mensuelles OCDE (FRED) : publiées à part, jamais dans un écart quotidien ni dans le stress
            monthly = sy.monthly_points(redis_get('flux:macro:fred:sovereign_bonds'), redis_get('flux:macro:fred:risk'))

            fresh, stale = sy.split_fresh(points, today)
            for st in stale:
                logger.warning("[BONDS] %s écarté : observation du %s (%s jours, source %s)",
                               st['key'], st['date'], st['age_days'], st['source'])
            bond_data = sy.flat_values(fresh)
            bond_dates = {k: p['date'] for k, p in fresh.items()}
            if us_prev and 'us_10y' in fresh and us_prev['series'] == fresh['us_10y']['series']:
                bond_data['us_10y_5d_ago'] = us_prev['value']
            oat_bund = sy.spread_bps(fresh.get('fr_10y'), fresh.get('de_10y'))
            ceilings = sy.ceiling_levels(fresh, monthly, today)

            # 5. Successeur du TED : DCPF3M − DTB3, deux observations du même jour (credit_spread.py)
            from Flask.modules.economic.credit_spread import cp_tbill_point
            cp_tbill = cp_tbill_point(redis_get('flux:macro:fred:risk'), today)

            # 4. VIX — yFinance first (intraday), FRED fallback (J-1)
            vix_val = None
            _yf_idx = redis_get('flux:prices:yf:all_indices')
            if _yf_idx and isinstance(_yf_idx, dict):
                _id = _yf_idx.get('data', {})
                if isinstance(_id, dict):
                    _id = _id.get('indices', _id)
                _ve = _id.get('^VIX') if isinstance(_id, dict) else None
                if isinstance(_ve, dict):
                    vix_val = _ve.get('current_price') or _ve.get('price')
                    if vix_val:
                        vix_val = float(vix_val)
            if vix_val is None:
                vix_raw = redis_get('flux:macro:fred:risk')
                if vix_raw and isinstance(vix_raw, dict):
                    vd = vix_raw.get('data', vix_raw)
                    if 'VIXCLS' in vd:
                        vix_val = vd['VIXCLS'].get('latest_value')
                        if vix_val:
                            vix_val = float(vix_val)

            # 5. S&P 500 : rendements sur 5 et 21 séances (historique). Avant le 16/10/2026, « sp500_change_5d »
            #    recevait la variation d'UN jour (get_index_data compare à la clôture précédente) — audit Q6.
            equity_data = {}
            sp_returns = {}
            try:
                import yfinance as yf_lib
                sp_hist = yf_lib.Ticker('^GSPC').history(period='35d')
                closes = sp_hist['Close'].dropna() if len(sp_hist) else []
                if len(closes) >= 6:
                    cur = float(closes.iloc[-1])
                    sp_returns['sp500_return_5d'] = round((cur / float(closes.iloc[-6]) - 1) * 100, 2)
                    if len(closes) >= 22:
                        sp_returns['sp500_return_30d'] = round((cur / float(closes.iloc[-22]) - 1) * 100, 2)
                    equity_data['sp500_change_5d'] = sp_returns['sp500_return_5d']
            except Exception as e_sp:
                logger.warning(f"[BONDS] S&P 500 history: {e_sp}")

            # 6. Interpréter les signaux
            from Flask.modules.economic.bond_interpreter import BondSignalInterpreter
            interpreter = BondSignalInterpreter()
            signals = interpreter.interpret(bond_data, equity_data, vix_val, dates=bond_dates)
            summary = interpreter.format_bond_summary(bond_data, points=fresh)
            stress_score = interpreter.compute_bond_stress_score(bond_data, equity_data, vix_val, dates=bond_dates)

            result = {
                'success': True,
                'bonds': bond_data,                     # points quotidiens frais seulement (valeurs)
                'bond_points': fresh,                   # mêmes points avec date, fréquence, source, série
                'momentum_reference': us_prev if 'us_10y_5d_ago' in bond_data else None,
                'stale_points': stale,                  # écartés car trop anciens
                'monthly_reference': monthly,           # moyennes mensuelles OCDE, à part
                'ceiling_levels': sy.flat_values(ceilings),   # plafonds souverains (OMEGA)
                'ceiling_points': ceilings,
                'oat_bund_spread_bps': oat_bund,
                'cp_tbill_spread': cp_tbill,            # successeur du TED (mesure ; seuils : credit_spread.py)
                'summary': summary,
                'signals': signals,
                'signal_count': len(signals),
                'stress_score': stress_score,
                'vix': vix_val,
                'timestamp': datetime.now().isoformat(),
            }

            redis_set('economic:bonds:signals', result, 259200)  # 72h — survie weekend
            logger.info(f"[OK] [CELERY] Bond signals: {len(signals)} signaux, "
                        f"{len(bond_data)} rendements")

            # ── Bond-Equity Divergence Detector ──────────────────────
            try:
                from Flask.modules.economic.bond_equity_divergence import BondEquityDivergenceInterpreter

                # Construire les donnees pour le detecteur
                # VIX et rendements S&P absents : None (avant : VIX 0)
                # Plafonds : points quotidiens frais, sinon moyenne mensuelle de moins de 2 mois ; spread OAT-Bund entre
                # deux points quotidiens rapprochables (lot 8 ; ce champ, prévu par le détecteur, ne lui était jamais passé)
                div_data = {'bonds': {**sy.flat_values(ceilings), **bond_data}, 'equities': dict(sp_returns),
                            'vix': vix_val, 'oat_bund_spread': oat_bund,
                            'bond_dates': {k: {'date': p['date'], 'freq': p['freq'], 'source': p['source']}
                                           for k, p in ceilings.items()}}

                # Correlation SPY-TLT (module Correlations) et score de concentration
                from Flask.modules.economic.bond_equity_divergence import cached_quant_inputs
                div_data.update(cached_quant_inputs(redis_get))

                # Stress de crédit : écart papier commercial financier 3 mois − bon du Trésor 3 mois, successeur du TED
                # (arrêté en 2022 ; lot 8). Il ne compte dans le score qu'une fois ses seuils calés (credit_spread.py).
                div_data['cp_tbill_spread'] = cp_tbill

                # Detecter
                bed = BondEquityDivergenceInterpreter()
                bed_result = bed.detect(div_data)
                redis_set('economic:bond_equity_divergence:signals', bed_result, 259200)  # 72h — survie weekend

                # Historique (90 jours)
                today = datetime.now().strftime('%Y-%m-%d')
                bed_history = redis_get('economic:bond_equity_divergence:history') or []
                bed_history = [h for h in bed_history if h.get('date') != today]
                bed_history.append({
                    'date': today,
                    'score': bed_result['score'],
                    'level': bed_result['level'],
                    'vix': bed_result.get('vix'),
                    'yield_10y': bond_data.get('us_10y'),
                })
                bed_history = bed_history[-90:]
                redis_set('economic:bond_equity_divergence:history', bed_history, 604800)

                logger.info("[OK] [BED] Bond-Equity Divergence: score=%s, level=%s, %d signaux",
                            bed_result['score'], bed_result['level'], len(bed_result.get('signals', [])))
            except Exception as e_bed:
                logger.warning("[BED] Bond-Equity Divergence: %s", e_bed)

            return {'success': True, 'signals': len(signals), 'bonds': len(bond_data)}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_bond_signals: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# INDICATEURS PRÉCURSEURS (Boyer, Lamfalussy) — mesure seule, aucun moteur ne les lit (lot 8, 20/12/2026)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_precursors',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=300)
def precompute_precursors():
    """Indicateurs précurseurs datés (FRED, BRI, successeur du TED, P/E, CAPE) → economic:precursors."""
    from datetime import datetime
    try:
        app = _get_app()
        with app.app_context():
            import requests
            from Flask.modules.economic import precursors as pc
            from Flask.modules.economic.credit_spread import cp_tbill_point
            from Flask.modules.economic.connectors.fred import FREDConnector
            from Flask.modules.tradebot.config import PRECURSOR_INDICATORS

            fred = FREDConnector()
            series = {}
            for sid in pc.FRED_SERIES:
                try:
                    series[sid] = fred.get_series(sid, limit=60 if sid == 'TOTBKCR' else 6)
                except Exception as e_f:
                    series[sid] = {'success': False, 'error': f'{type(e_f).__name__}: {e_f}'}
            risk = redis_get('flux:macro:fred:risk')
            vix_entry = (risk or {}).get('data', {}).get('VIXCLS') if isinstance(risk, dict) else None

            # P/E glissant de l'ETF SPY (Yahoo), daté du jour de la lecture : Yahoo ne publie pas d'indice P/E daté
            spy_pe = None
            try:
                import yfinance as yf_lib
                pe = (yf_lib.Ticker('SPY').info or {}).get('trailingPE')
                spy_pe = (pc.measured(round(float(pe), 2), datetime.now().date(), 'D', 'Yahoo Finance (SPY, P/E glissant)',
                                      'SPY trailingPE', note="date de la lecture, Yahoo ne date pas ce ratio")
                          if pe else pc.absent('Yahoo : P/E de SPY absent'))
            except Exception as e_pe:
                spy_pe = pc.absent(f'Yahoo : {type(e_pe).__name__}: {e_pe}')

            cape = pc.read_cape_from_shiller(lambda u: requests.get(u, timeout=60,
                                                                    headers={'User-Agent': 'GEOPOL-Analytics/1.0'}),
                                             datetime.now().date())
            result = pc.build(series, redis_get('economic:bis:credit_total'), redis_get('economic:bis:credit_gap'),
                              vix_entry, cp_tbill_point(risk, datetime.now().date()), spy_pe, cape,
                              PRECURSOR_INDICATORS)
            redis_set(pc.REDIS_KEY, result, pc.REDIS_TTL)
            logger.info("[OK] [CELERY] Précurseurs : %d/%d mesurés", result['measured'], result['total'])
            return {'success': True, 'measured': result['measured'], 'total': result['total']}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_precursors: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# PRIX HISTORIQUES — Historique 30j pour graphiques de progression
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_price_history',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def precompute_price_history():
    """Stocke 30 jours d'historique de prix pour les principaux tickers (graphiques)."""
    from datetime import datetime
    TICKERS = [
        # Indices boursiers
        '^DJI', '^GSPC', '^IXIC', '^FCHI', '^GDAXI', '^FTSE', '^N225',
        '000001.SS', '^HSI',
        # Metaux precieux
        'GC=F', 'SI=F', 'PL=F', 'PA=F',
        # Energie
        'CL=F', 'BZ=F', 'NG=F', 'URA',
        # Metaux industriels
        'HG=F',
        # Crypto
        'BTC-USD', 'ETH-USD',
        # Obligations
        '^TNX', '^TYX', '^FVX',
    ]
    # Alias: symbol palmares → ticker yFinance (pour que openChart trouve l'historique)
    _ALIAS = {
        'Cuivre': 'HG=F', 'copper': 'HG=F',
        'Or': 'GC=F', 'gold': 'GC=F',
        'Argent': 'SI=F', 'silver': 'SI=F',
        'Platine': 'PL=F', 'platinum': 'PL=F',
        'Palladium': 'PA=F', 'palladium': 'PA=F',
        'Petrole WTI': 'CL=F', 'Petrole Brent': 'BZ=F',
        'Gaz naturel': 'NG=F',
        'Uranium (ETF)': 'URA',
        'Shanghai Composite': '000001.SS',
    }
    try:
        import yfinance as yf_lib
        count = 0
        for ticker in TICKERS:
            try:
                hist = yf_lib.Ticker(ticker).history(period='1mo')
                if hist.empty:
                    continue
                data = []
                for idx, row in hist.iterrows():
                    data.append({
                        'date': idx.strftime('%Y-%m-%d'),
                        'close': round(float(row['Close']), 4),
                        'volume': int(row.get('Volume', 0)),
                    })
                payload = {
                    'success': True, 'ticker': ticker,
                    'data': data, 'records': len(data),
                    'timestamp': datetime.now().isoformat(),
                }
                redis_set(f'economic:history:{ticker}', payload, 86400)
                count += 1
            except Exception as e:
                logger.warning(f"[HISTORY] {ticker}: {e}")
        # Publier alias pour que les noms du palmares trouvent l'historique
        for alias, ticker in _ALIAS.items():
            src = redis_get(f'economic:history:{ticker}')
            if src:
                redis_set(f'economic:history:{alias}', src, 86400)
        logger.info(f"[OK] [CELERY] Price history: {count}/{len(TICKERS)} tickers + {len(_ALIAS)} alias")
        return {'success': True, 'count': count}
    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_price_history: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# QUANT LAB — Carry Trade Detector
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_carry_trade',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def precompute_carry_trade():
    """Collecte differentiels de taux, forex, indices et genere signaux carry trade."""
    from datetime import datetime, timedelta
    try:
        import yfinance as yf_lib
        from Flask.modules.economic.carry_trade_interpreter import CarryTradeInterpreter

        carry_data = {}
        rate_sources = {}

        def _first_value(entry):
            # Un taux à 0 % est une vraie valeur : pas de « or » entre les deux champs
            if not isinstance(entry, dict):
                return None
            val = entry.get('value')
            return entry.get('latest_value') if val is None else val

        # 1. Taux directeur US via FRED (FEDFUNDS)
        fred_snap = redis_get('flux:macro:fred:snapshot')
        if fred_snap and isinstance(fred_snap, dict):
            # Structure: {snapshot: {indicators: {FEDFUNDS: {value: ...}}}} ou {data: {FEDFUNDS: {latest_value: ...}}}
            fd = fred_snap.get('snapshot', {}).get('indicators') or fred_snap.get('data', fred_snap)
            if 'FEDFUNDS' in fd:
                val = _first_value(fd['FEDFUNDS'])
                if val is not None:
                    carry_data['fed_rate'] = float(val)
                    rate_sources['fed_rate'] = 'FRED'

        # FI-01 : BOJ rate depuis cache BOJ (source primaire), FRED fallback
        _boj_snap = redis_get('economic:boj:snapshot')
        if _boj_snap and isinstance(_boj_snap, dict):
            _boj_ind = _boj_snap.get('indicators', {})
            _boj_pr = _boj_ind.get('boj_policy_rate', {})
            if isinstance(_boj_pr, dict) and _boj_pr.get('value') is not None:
                carry_data['boj_rate'] = float(_boj_pr['value'])
                rate_sources['boj_rate'] = 'BOJ'
                logger.info(f"[CARRY] FI-01 BOJ policy rate = {carry_data['boj_rate']} (source: BOJ API)")

        # ECB/SNB/BoE depuis FRED (pas de connecteur natif)
        _CB_FRED_SERIES = {
            'ecb_rate': 'ECBDFR',             # ECB deposit facility rate
            'snb_rate': 'IRSTCI01CHM156N',    # Switzerland immediate rate (monthly)
            'boe_rate': 'IRSTCI01GBM156N',    # UK short-term rate (BoE proxy)
        }
        # BOJ fallback FRED si cache BOJ vide
        if 'boj_rate' not in carry_data:
            _CB_FRED_SERIES['boj_rate'] = 'IRSTCI01JPM156N'

        # Essayer d'abord le cache carry_rates (evite appels API)
        _carry_cache = redis_get('flux:macro:fred:carry_rates')
        if _carry_cache and isinstance(_carry_cache, dict) and _carry_cache.get('success'):
            _cd = _carry_cache.get('data', {})
            _cache_map = {'ECBDFR': 'ecb_rate', 'IRSTCI01CHM156N': 'snb_rate',
                          'IRSTCI01GBM156N': 'boe_rate', 'FEDFUNDS': 'fed_rate'}
            for _fseries, _ckey in _cache_map.items():
                if _ckey not in carry_data and _fseries in _cd:
                    _v = _cd[_fseries].get('latest_value')
                    if _v is not None:
                        carry_data[_ckey] = float(_v)
                        rate_sources[_ckey] = 'FRED'
            # Retirer du dict les series deja chargees depuis le cache
            _CB_FRED_SERIES = {k: v for k, v in _CB_FRED_SERIES.items() if k not in carry_data}
        try:
            from Flask.modules.economic.connectors.fred import FREDConnector
            _fred_cb = FREDConnector()
            for carry_key, fred_series in _CB_FRED_SERIES.items():
                try:
                    result = _fred_cb.get_series(fred_series)
                    if result and isinstance(result, dict):
                        val = result.get('latest_value')
                        if val is None:
                            val = result.get('value')
                        if val is not None:
                            carry_data[carry_key] = float(val)
                            rate_sources[carry_key] = 'FRED'
                            logger.info(f"[CARRY] FI-01 {fred_series} = {val}")
                        else:
                            logger.warning(f"[CARRY] FI-01 {fred_series}: result OK but no value — keys={list(result.keys())}")
                    else:
                        logger.warning(f"[CARRY] FI-01 {fred_series}: result={type(result).__name__} — {str(result)[:200]}")
                except Exception as e:
                    logger.warning(f"[CARRY] FI-01 {fred_series}: {e}")
        except Exception as e:
            logger.warning(f"[CARRY] FI-01 FREDConnector init: {e}")

        # Dernière valeur connue : si une source est en panne, on reprend le dernier
        # taux reçu (daté) plutôt qu'une constante codée en dur.
        _last_rates = redis_get('economic:carry_trade:last_rates') or {}
        _today = datetime.now().strftime('%Y-%m-%d')
        for _rkey in ('fed_rate', 'boj_rate', 'snb_rate', 'ecb_rate', 'boe_rate'):
            if carry_data.get(_rkey) is not None:
                _last_rates[_rkey] = {'value': carry_data[_rkey], 'date': _today}
            elif isinstance(_last_rates.get(_rkey), dict) and _last_rates[_rkey].get('value') is not None:
                carry_data[_rkey] = float(_last_rates[_rkey]['value'])
                rate_sources[_rkey] = f"dernière valeur connue ({_last_rates[_rkey].get('date', '?')})"
                logger.warning(f"[CARRY] {_rkey} indisponible — dernière valeur connue utilisée")
        redis_set('economic:carry_trade:last_rates', _last_rates, 86400 * 120)

        # 2. Rendements US (depuis bond signals cache)
        bonds = redis_get('economic:bonds:signals')
        if bonds and isinstance(bonds, dict):
            bd = bonds.get('bonds', {})
            if 'us_10y' in bd:
                carry_data['us_10y'] = bd['us_10y']
            if 'us_2y' in bd:
                carry_data['us_2y'] = bd['us_2y']
            if bonds.get('vix'):
                carry_data['vix'] = bonds['vix']
                rate_sources['vix'] = 'yFinance'

        # 3. VIX — yFinance first, FRED fallback
        if 'vix' not in carry_data:
            _yf_idx = redis_get('flux:prices:yf:all_indices')
            if _yf_idx and isinstance(_yf_idx, dict):
                _id = _yf_idx.get('data', {})
                if isinstance(_id, dict):
                    _id = _id.get('indices', _id)
                _ve = _id.get('^VIX') if isinstance(_id, dict) else None
                if isinstance(_ve, dict):
                    _vv = _ve.get('current_price') or _ve.get('price')
                    if _vv:
                        carry_data['vix'] = float(_vv)
                        rate_sources['vix'] = 'yFinance'
        if 'vix' not in carry_data:
            fred_risk = redis_get('flux:macro:fred:risk')
            if fred_risk and isinstance(fred_risk, dict):
                vd = fred_risk.get('data', fred_risk)
                if 'VIXCLS' in vd:
                    val = vd['VIXCLS'].get('latest_value')
                    if val:
                        carry_data['vix'] = float(val)
                        rate_sources['vix'] = 'FRED'

        # 4. Forex — cours actuel + historique 5j (carry pairs)
        FOREX_TICKERS = {
            'JPY=X': ('usdjpy', 'usdjpy_5d'),
            'CHF=X': ('usdchf', 'usdchf_5d'),
            'EURJPY=X': ('eurjpy', 'eurjpy_5d'),
            'GBPJPY=X': ('gbpjpy', 'gbpjpy_5d'),
            'EURUSD=X': ('eurusd', 'eurusd_5d'),
        }
        for ticker, (key_now, key_5d) in FOREX_TICKERS.items():
            try:
                t = yf_lib.Ticker(ticker)
                hist = t.history(period='15d')
                if not hist.empty:
                    carry_data[key_now] = float(hist['Close'].iloc[-1])
                    if len(hist) >= 6:
                        carry_data[key_5d] = float(hist['Close'].iloc[-6])
            except Exception as e:
                logger.warning(f"[CARRY] Forex {ticker}: {e}")

        # 5. Spread 10Y-3M aujourd'hui et 5 séances plus tôt, même source (^TNX, ^IRX).
        # (Comparer le 10Y-2Y actuel à un 10Y-3M passé créait un écart permanent.)
        try:
            tnx = yf_lib.Ticker('^TNX').history(period='15d')['Close'].dropna()
            irx = yf_lib.Ticker('^IRX').history(period='15d')['Close'].dropna()
            curve = (tnx - irx).dropna()
            if len(curve) >= 6:
                carry_data['curve_10y_3m'] = round(float(curve.iloc[-1]), 4)
                carry_data['curve_10y_3m_5d_ago'] = round(float(curve.iloc[-6]), 4)
        except Exception as e:
            logger.warning(f"[CARRY] Spread historique: {e}")

        # 6. Indices — variation close/open pour detection inter-sessions
        INDEX_TICKERS = {
            '^GSPC': 'sp500_close_pct',
            '^N225': 'nikkei_open_pct',
            '^HSI': 'hsi_open_pct',
        }
        for ticker, key in INDEX_TICKERS.items():
            try:
                hist = yf_lib.Ticker(ticker).history(period='5d')
                if len(hist) >= 2:
                    if 'close' in key:
                        # S&P : variation du dernier close vs avant-dernier close
                        carry_data[key] = round(
                            (float(hist['Close'].iloc[-1]) - float(hist['Close'].iloc[-2]))
                            / float(hist['Close'].iloc[-2]) * 100, 2
                        )
                    else:
                        # Asie : variation open dernier vs close precedent
                        carry_data[key] = round(
                            (float(hist['Open'].iloc[-1]) - float(hist['Close'].iloc[-2]))
                            / float(hist['Close'].iloc[-2]) * 100, 2
                        )
            except Exception as e:
                logger.warning(f"[CARRY] Index {ticker}: {e}")

        # 7. Forex historique 30j pour sparklines
        forex_history = {}
        for ticker in ['JPY=X', 'CHF=X', 'EURJPY=X', 'GBPJPY=X', 'EURUSD=X']:
            try:
                hist = yf_lib.Ticker(ticker).history(period='1mo')
                if not hist.empty:
                    forex_history[ticker] = [
                        {'date': idx.strftime('%Y-%m-%d'), 'close': round(float(row['Close']), 4)}
                        for idx, row in hist.iterrows()
                    ]
            except Exception:
                pass

        carry_data['rate_sources'] = rate_sources

        # 8. Interpreter les signaux
        interpreter = CarryTradeInterpreter()
        signals = interpreter.interpret(carry_data)
        cpi = interpreter.compute_carry_pressure_index(carry_data)
        summary = interpreter.format_carry_summary(carry_data)

        now = datetime.now()
        is_weekend = now.weekday() >= 5
        is_after_close = now.weekday() == 4 and now.hour >= 22

        result = {
            'success': True,
            'carry_data': carry_data,
            'signals': signals,
            'signal_count': len(signals),
            'cpi': cpi,
            'summary': summary,
            'forex_history': forex_history,
            'timestamp': now.isoformat(),
            'market_closed': is_weekend or is_after_close,
        }

        redis_set('economic:carry_trade:signals', result, 259200)  # 72h — survie weekend
        # Tier-3
        try:
            from Flask.utils.redis_cache import persist_indicator
            persist_indicator('carry_trade', {
                'cpi': cpi.get('score'), 'level': cpi.get('level'),
            }, redis_key='ts:carry_trade', ttl=86400)
        except Exception:
            pass

        # 9. Historique CPI (append quotidien, garder 90 jours)
        history = redis_get('economic:carry_trade:history') or []
        today = datetime.now().strftime('%Y-%m-%d')
        # Eviter doublons intra-journaliers : remplacer si meme date
        history = [h for h in history if h.get('date') != today]
        history.append({
            'date': today,
            'score': cpi['score'],
            'level': cpi['level'],
            'signal_count': len(signals),
        })
        # Garder 90 jours max
        history = history[-90:]
        redis_set('economic:carry_trade:history', history, 86400 * 7)

        _rates = CarryTradeInterpreter()
        logger.info(f"[OK] [CELERY] Carry Trade: CPI={cpi['score']}, "
                    f"{len(signals)} signaux, spread US-JP="
                    f"{_rates._rate(carry_data, 'FED') - _rates._rate(carry_data, 'BOJ'):.2f}%")
        return {'success': True, 'cpi': cpi['score'], 'signals': len(signals)}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_carry_trade: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# QUANT LAB — Crisis Cascade Index
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_cascade_index',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def precompute_cascade_index():
    """Collecte ETF, spreads, correlations et genere le Crisis Cascade Index."""
    from datetime import datetime, timedelta
    try:
        import yfinance as yf_lib
        import numpy as np
        from Flask.modules.economic.cascade_interpreter import CascadeInterpreter, cascade_context_inputs

        cascade_data = {}

        def _ret_5_sessions(closes):
            """Rendement sur 5 séances (%), None si l'historique est trop court."""
            closes = closes.dropna()
            if len(closes) < 6:
                return None
            first, last = float(closes.iloc[-6]), float(closes.iloc[-1])
            return round((last - first) / first * 100, 2) if first > 0 else None

        # ── 1. VIX (depuis cache ou yFinance) ───────────────────────
        bonds = redis_get('economic:bonds:signals')
        if bonds and isinstance(bonds, dict):
            if bonds.get('vix'):
                cascade_data['vix'] = bonds['vix']

        if 'vix' not in cascade_data:
            fred_risk = redis_get('flux:macro:fred:risk')
            if fred_risk and isinstance(fred_risk, dict):
                vd = fred_risk.get('data', fred_risk)
                if 'VIXCLS' in vd:
                    val = vd['VIXCLS'].get('latest_value')
                    if val:
                        cascade_data['vix'] = float(val)

        # VIX historique pour prev + VIX3M pour structure terme
        try:
            vix_hist = yf_lib.Ticker('^VIX').history(period='5d')
            if len(vix_hist) >= 2:
                cascade_data['vix'] = float(vix_hist['Close'].iloc[-1])
                cascade_data['vix_prev'] = float(vix_hist['Close'].iloc[-2])
        except Exception as e:
            logger.warning(f"[CASCADE] VIX historique: {e}")

        try:
            vix3m_hist = yf_lib.Ticker('^VIX3M').history(period='5d')
            if not vix3m_hist.empty:
                cascade_data['vix_3m'] = float(vix3m_hist['Close'].iloc[-1])
        except Exception as e:
            logger.warning(f"[CASCADE] VIX3M: {e}")

        # ── 2. ETF sectoriels — rendements 5j ──────────────────────
        SECTOR_ETFS = ['XLE', 'XLF', 'XLK', 'XLV', 'XLI', 'XLP',
                       'XLY', 'XLB', 'XLU', 'XLRE', 'XLC']
        sector_returns = {}
        sectors_down_count = 0

        try:
            sector_data = yf_lib.download(SECTOR_ETFS, period='15d',
                                          group_by='ticker', progress=False,
                                          threads=True)
            for etf in SECTOR_ETFS:
                try:
                    ret = _ret_5_sessions(sector_data[etf]['Close'])
                    if ret is not None:
                        sector_returns[etf] = ret
                        if ret < -1.0:
                            sectors_down_count += 1
                except Exception:
                    continue
        except Exception as e:
            logger.warning(f"[CASCADE] Secteurs ETF batch: {e}")

        cascade_data['sector_returns_5d'] = sector_returns
        # Aucun secteur mesuré : nombre inconnu, pas « 0 secteur en baisse » (audit du 16/10/2026, Q3)
        cascade_data['sectors_down_count'] = sectors_down_count if sector_returns else None

        # ── 3. ETF leveraged vs sous-jacent ─────────────────────────
        LEVERAGED_PAIRS = {
            'TQQQ': {'underlying': 'QQQ', 'factor': 3.0},
            'SQQQ': {'underlying': 'QQQ', 'factor': -3.0},
            'SPXL': {'underlying': 'SPY', 'factor': 3.0},
            'SPXS': {'underlying': 'SPY', 'factor': -3.0},
        }
        leveraged_ratios = {}

        all_lev_tickers = set()
        for name, cfg in LEVERAGED_PAIRS.items():
            all_lev_tickers.add(name)
            all_lev_tickers.add(cfg['underlying'])

        try:
            lev_data = yf_lib.download(list(all_lev_tickers), period='1mo',
                                       group_by='ticker', progress=False,
                                       threads=True)
            for name, cfg in LEVERAGED_PAIRS.items():
                try:
                    # Levier effectif = bêta des rendements QUOTIDIENS (ces ETF se
                    # rééquilibrent chaque jour). Le ratio des rendements cumulés
                    # explose dès que le sous-jacent varie peu : fausses alertes.
                    daily = lev_data[name]['Close'].to_frame('lev').join(
                        lev_data[cfg['underlying']]['Close'].to_frame('und')).dropna().pct_change().dropna().tail(10)
                    if len(daily) >= 5 and float(daily['und'].var()) > 0:
                        beta = float(daily['lev'].cov(daily['und']) / daily['und'].var())
                        leveraged_ratios[name] = {
                            'actual': round(beta, 2),
                            'theoretical': cfg['factor'],
                            'sessions': len(daily),
                        }
                except Exception:
                    continue
        except Exception as e:
            logger.warning(f"[CASCADE] Leveraged ETF: {e}")

        cascade_data['leveraged_ratios'] = leveraged_ratios

        # ── 4. Flight-to-Safety : GLD, TLT, SPY rendements 5j ──────
        SAFETY_ETFS = {'GLD': 'etf_gld_5d', 'TLT': 'etf_tlt_5d', 'SPY': 'etf_spy_5d'}
        try:
            safety_data = yf_lib.download(list(SAFETY_ETFS.keys()), period='15d',
                                          group_by='ticker', progress=False,
                                          threads=True)
            for etf, key in SAFETY_ETFS.items():
                try:
                    ret = _ret_5_sessions(safety_data[etf]['Close'])
                    if ret is not None:
                        cascade_data[key] = ret
                except Exception:
                    continue
        except Exception as e:
            logger.warning(f"[CASCADE] Safety ETF: {e}")

        # ── 5. Spreads souverains ───────────────────────────────────
        if bonds and isinstance(bonds, dict):
            bd = bonds.get('bonds', {})
            us_10y = bd.get('us_10y')
            us_2y = bd.get('us_2y')
            if us_10y is not None and us_2y is not None:
                cascade_data['spread_10y_2y'] = us_10y - us_2y

            de_10y = bd.get('de_10y')
            if us_10y is not None and de_10y is not None:
                cascade_data['spread_us_de'] = us_10y - de_10y

        # Mouvement 10Y 5j
        try:
            tnx = yf_lib.Ticker('^TNX').history(period='15d')
            if len(tnx) >= 6:
                move = (float(tnx['Close'].iloc[-1]) - float(tnx['Close'].iloc[-6])) * 100
                cascade_data['yield_10y_move_5d'] = round(move, 1)
        except Exception as e:
            logger.warning(f"[CASCADE] TNX historique: {e}")

        # ── 6-7. Facteur Z et carry (absents : None ; avant : CPI 0, tendance « stable ») ──
        cascade_data.update(cascade_context_inputs(
            carry=redis_get('economic:carry_trade:signals'),
            facteur_z=redis_get('investo:facteur_z'),
            facteur_z_history=redis_get('investo:facteur_z:history'),
        ))

        # ── 8. Correlations cross-marches ───────────────────────────
        CROSS_TICKERS = ['^GSPC', '^N225', '^STOXX50E']
        try:
            cross_data = yf_lib.download(CROSS_TICKERS, period='1mo',
                                         group_by='ticker', progress=False,
                                         threads=True)
            import pandas as pd

            def _get_returns(ticker):
                try:
                    closes = cross_data[ticker]['Close'].dropna()
                    returns = closes.pct_change().dropna()
                    # Dates de séance locales (Tokyo, Francfort...), sans fuseau
                    returns.index = pd.DatetimeIndex([d.date() for d in returns.index])
                    return returns
                except Exception:
                    return None

            def _lagged_corr(lead, follow, n=10):
                """Corrélation entre la séance J de New York et la première séance
                suivante du marché `follow` : Tokyo et Francfort ouvrent après la
                clôture américaine, c'est là que la contagion se lit."""
                left = lead.rename('lead').to_frame().reset_index().rename(columns={'index': 'date'})
                right = follow.rename('follow').to_frame().reset_index().rename(columns={'index': 'date'})
                pairs = pd.merge_asof(left.sort_values('date'), right.sort_values('date'), on='date',
                                      direction='forward', allow_exact_matches=False).dropna().tail(n)
                if len(pairs) < 5:
                    return None
                rho = float(np.corrcoef(pairs['lead'], pairs['follow'])[0, 1])
                return round(rho, 3) if not np.isnan(rho) else None

            sp_ret = _get_returns('^GSPC')
            nk_ret = _get_returns('^N225')
            stoxx_ret = _get_returns('^STOXX50E')

            if sp_ret is not None and nk_ret is not None:
                cascade_data['corr_sp_nk_5d'] = _lagged_corr(sp_ret, nk_ret)
            if sp_ret is not None and stoxx_ret is not None:
                cascade_data['corr_sp_stoxx_5d'] = _lagged_corr(sp_ret, stoxx_ret)
        except Exception as e:
            logger.warning(f"[CASCADE] Correlations: {e}")

        # Bonds + equities both down ? (None si l'une des deux séries manque)
        spy_5d = cascade_data.get('etf_spy_5d')
        tlt_5d = cascade_data.get('etf_tlt_5d')
        cascade_data['bonds_equities_both_down'] = (
            None if spy_5d is None or tlt_5d is None else (spy_5d < -0.5 and tlt_5d < -0.5))

        # DXY
        try:
            dxy_move = _ret_5_sessions(yf_lib.Ticker('DX-Y.NYB').history(period='15d')['Close'])
            if dxy_move is not None:
                cascade_data['dxy_move_5d'] = dxy_move
        except Exception as e:
            logger.warning(f"[CASCADE] DXY: {e}")

        # ── 9. Historique ETF sectoriels pour sparklines ────────────
        etf_history = {}
        try:
            # Reutiliser sector_data deja telecharge
            for etf in SECTOR_ETFS[:6]:  # top 6 pour limiter la taille
                try:
                    closes = sector_data[etf]['Close'].dropna()
                    etf_history[etf] = [
                        {'date': idx.strftime('%Y-%m-%d'), 'close': round(float(row), 2)}
                        for idx, row in closes.items()
                    ]
                except Exception:
                    continue
        except Exception:
            pass

        # ── 10. Interpreter les signaux ─────────────────────────────
        interpreter = CascadeInterpreter()
        signals = interpreter.interpret(cascade_data)
        cci = interpreter.compute_cascade_index(cascade_data)
        summary = interpreter.format_cascade_summary(cascade_data)

        now = datetime.now()
        is_weekend = now.weekday() >= 5
        is_after_close = now.weekday() == 4 and now.hour >= 22

        result = {
            'success': True,
            'cascade_data': cascade_data,
            'signals': signals,
            'signal_count': len(signals),
            'cci': cci,
            'summary': summary,
            'sector_returns': sector_returns,
            'leveraged_ratios': leveraged_ratios,
            'etf_history': etf_history,
            'timestamp': now.isoformat(),
            'market_closed': is_weekend or is_after_close,
        }

        redis_set('economic:cascade_index:signals', result, 259200)  # 72h — survie weekend
        # Tier-3
        try:
            from Flask.utils.redis_cache import persist_indicator
            persist_indicator('cascade_index', {
                'cci': cci.get('score'), 'level': cci.get('level'),
                'components': {k: v.get('score') for k, v in cci.get('components', {}).items()},
            }, redis_key='ts:cascade_index', ttl=86400)
        except Exception:
            pass

        # Historique CCI (append quotidien, garder 90 jours)
        history = redis_get('economic:cascade_index:history') or []
        today = datetime.now().strftime('%Y-%m-%d')
        history = [h for h in history if h.get('date') != today]
        history.append({
            'date': today,
            'score': cci['score'],
            'level': cci['level'],
            'active_vectors': cci['active_vectors'],
            'signal_count': len(signals),
        })
        history = history[-90:]
        redis_set('economic:cascade_index:history', history, 86400 * 7)

        logger.info(f"[OK] [CELERY] Cascade Index: CCI={cci['score']}, "
                    f"{len(signals)} signaux, {cci['active_vectors']} vecteurs actifs")
        return {'success': True, 'cci': cci['score'], 'signals': len(signals)}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_cascade_index: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# QUANT LAB — Correlations Dynamiques
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_correlations',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def precompute_correlations():
    """Calcule matrice de correlations rolling 21j, regime, anomalies, agro."""
    from datetime import datetime
    try:
        import yfinance as yf_lib
        import numpy as np
        from Flask.modules.economic.correlation_interpreter import (
            CorrelationInterpreter, CORE_TICKERS, AGRO_TICKERS,
            AGRO_LABELS, TICKER_LABELS, TICKER_CLASSES,
        )

        # ── 1. Telecharger les 12 tickers core + 2 agro supplementaires ──
        # Ordre fixe (l'ordre d'un set varie d'un processus à l'autre)
        all_tickers = list(dict.fromkeys(CORE_TICKERS + AGRO_TICKERS))
        logger.info(f"[CORR] Telechargement {len(all_tickers)} tickers...")

        try:
            raw = yf_lib.download(all_tickers, period='3mo',
                                  group_by='ticker', progress=False,
                                  threads=True)
        except Exception as e:
            logger.error(f"[CORR] yFinance download: {e}")
            return {'success': False, 'error': str(e)}

        # Extraire les closes pour chaque ticker
        closes = {}
        for ticker in all_tickers:
            try:
                if len(all_tickers) > 1:
                    c = raw[ticker]['Close'].dropna()
                else:
                    c = raw['Close'].dropna()
                if len(c) >= 21:
                    closes[ticker] = c
            except Exception:
                continue

        if len(closes) < 6:
            return {'success': False, 'error': f'Seulement {len(closes)} tickers disponibles'}

        # ── 2. Matrice de correlations rolling 21j ───────────────────
        # Calendriers différents (Bitcoin 7j/7, futures, fériés US) : chaque paire
        # est calculée sur ses seules séances communes, cours par cours, sans
        # rendement « 0 % » inventé pour un marché fermé.
        import pandas as pd
        tickers_available = [t for t in all_tickers if t in closes]

        def _pair_corr(ta, tb, window):
            pair = pd.concat([closes[ta].rename('a'), closes[tb].rename('b')], axis=1).dropna()
            rets = pair.pct_change().dropna().tail(window)
            if len(rets) < max(10, window // 2):
                return None
            rho = float(np.corrcoef(rets['a'].values, rets['b'].values)[0, 1])
            return None if np.isnan(rho) else round(rho, 3)

        corr_21d = {}
        corr_90d = {}  # ~3 mois de séances communes (pour comparaison anomalies)
        for i, ta in enumerate(tickers_available):
            for tb in tickers_available[i+1:]:
                try:
                    rho = _pair_corr(ta, tb, 21)
                    if rho is not None:
                        corr_21d[(ta, tb)] = rho
                    rho = _pair_corr(ta, tb, 63)
                    if rho is not None:
                        corr_90d[(ta, tb)] = rho
                except Exception:
                    continue

        # ── 3. Rendements 5j ─────────────────────────────────────────
        returns_5d = {}
        for ticker in tickers_available:
            try:
                c = closes[ticker]
                if len(c) >= 6:
                    first = float(c.iloc[-6])
                    last = float(c.iloc[-1])
                    if first > 0:
                        returns_5d[ticker] = round(((last - first) / first) * 100, 2)
            except Exception:
                continue

        # Rendements 30j
        returns_30d = {}
        for ticker in tickers_available:
            try:
                c = closes[ticker]
                if len(c) >= 22:
                    first = float(c.iloc[-22])
                    last = float(c.iloc[-1])
                    if first > 0:
                        returns_30d[ticker] = round(((last - first) / first) * 100, 2)
            except Exception:
                continue

        # ── 4. Agro separement ───────────────────────────────────────
        agro_returns_5d = {t: returns_5d.get(t) for t in AGRO_TICKERS}
        agro_returns_30d = {t: returns_30d.get(t) for t in AGRO_TICKERS}

        # Sparklines agro (30j)
        agro_sparklines = {}
        for ticker in AGRO_TICKERS:
            if ticker in closes:
                c = closes[ticker].tail(30)
                agro_sparklines[ticker] = [
                    {'date': idx.strftime('%Y-%m-%d'), 'close': round(float(v), 2)}
                    for idx, v in c.items()
                ]

        # ── 5. Interpretation ────────────────────────────────────────
        interpreter = CorrelationInterpreter()

        corr_data = {
            'corr_matrix_21d': corr_21d,
            'returns_5d': returns_5d,
            'agro_returns_5d': agro_returns_5d,
        }

        regime = interpreter.detect_regime(corr_21d, returns_5d)
        anomalies = interpreter.detect_anomalies(corr_21d, corr_90d)
        corr_data['anomalies'] = anomalies
        signals = interpreter.interpret(corr_data)
        regime_score = interpreter.compute_regime_score(regime, anomalies, signals)

        # ── 6. Matrice serialisable (tuples → strings) ───────────────
        matrix_serial = {}
        for (ta, tb), rho in corr_21d.items():
            matrix_serial[f"{ta}|{tb}"] = rho

        matrix_90d_serial = {}
        for (ta, tb), rho in corr_90d.items():
            matrix_90d_serial[f"{ta}|{tb}"] = rho

        # Cours affichés : absents → None (« — » à l'écran), pas 0 (audit du 16/10/2026, Q5)
        def _first(d, *keys):
            for k in keys:
                if d.get(k) is not None:
                    return d[k]
            return None

        # ── 7. Lire AKShare depuis Redis (cache-only, pas d'appel API)
        asian_indices = {}
        try:
            ak_data = redis_get('flux:prices:ak:main_indices')
            if ak_data and isinstance(ak_data, dict) and ak_data.get('success'):
                raw_indices = ak_data.get('data', ak_data).get('indices', {})
                for symbol, idx in raw_indices.items():
                    if isinstance(idx, dict) and idx.get('success'):
                        asian_indices[symbol] = {
                            'name': idx.get('name', symbol),
                            'price': _first(idx, 'current_price', 'close'),
                            'change_pct': idx.get('change_percent'),
                            'exchange': idx.get('exchange', ''),
                        }
        except Exception as e:
            logger.warning(f"[CORR] AKShare Redis: {e}")

        # Futures CN
        cn_futures = {}
        try:
            ak_futures = redis_get('flux:prices:ak:futures:all')
            if ak_futures and isinstance(ak_futures, dict) and ak_futures.get('success'):
                raw_fut = ak_futures.get('data', ak_futures)
                if isinstance(raw_fut, dict):
                    for cat, items in raw_fut.items():
                        if isinstance(items, list):
                            for f in items[:5]:
                                if isinstance(f, dict):
                                    name = f.get('name_en', f.get('name_fr', f.get('name', '')))
                                    cn_futures[name] = {
                                        'price': _first(f, 'price', 'close'),
                                        'change_pct': f.get('change_percent'),
                                        'exchange': f.get('exchange', ''),
                                        'category': cat,
                                    }
                        elif isinstance(items, dict):
                            for key, f in items.items():
                                if isinstance(f, dict):
                                    cn_futures[key] = {
                                        'price': _first(f, 'price', 'close'),
                                        'change_pct': f.get('change_percent'),
                                        'exchange': f.get('exchange', ''),
                                    }
        except Exception as e:
            logger.warning(f"[CORR] AKShare futures Redis: {e}")

        # ── 8. Lire Alpha Vantage commodites depuis Redis ────────────
        av_commodities = {}
        AV_KEYS = ['COPPER', 'ALUMINUM', 'WTI', 'BRENT',
                    'NATURAL_GAS', 'WHEAT', 'CORN', 'SUGAR', 'COFFEE', 'COTTON']
        for commodity in AV_KEYS:
            try:
                av_data = redis_get(f'flux:prices:av:{commodity}')
                if av_data and isinstance(av_data, dict) and av_data.get('success'):
                    d = av_data.get('data', av_data)
                    if isinstance(d, dict):
                        av_commodities[commodity] = {
                            'price': _first(d, 'price', 'value'),
                            'unit': d.get('unit', ''),
                            'date': d.get('date', ''),
                        }
            except Exception:
                continue

        # ── 8b. Metaux precieux (yFinance) + industriels (AkShare) ──
        metals_extra = {}
        # Precious metals via yFinance cache
        _YF_METALS = {'GOLD': 'GC=F', 'SILVER': 'SI=F', 'PLATINUM': 'PL=F'}
        for name, sym in _YF_METALS.items():
            try:
                yf_data = redis_get(f'flux:prices:yf:commodity:{sym}')
                if yf_data and isinstance(yf_data, dict):
                    metals_extra[name] = {
                        'price': _first(yf_data, 'price', 'close'),
                        'change_pct': _first(yf_data, 'change_percent', 'change_pct'),
                        'unit': 'USD/oz',
                        'source': 'yfinance',
                    }
            except Exception:
                continue
        # Industrial metals via AkShare individual caches
        _AK_METALS = {'NICKEL': 'nickel', 'ZINC': 'zinc', 'LEAD': 'lead'}
        for name, ak_key in _AK_METALS.items():
            try:
                ak_data = redis_get(f'flux:prices:ak:futures:{ak_key}')
                if ak_data and isinstance(ak_data, dict):
                    metals_extra[name] = {
                        'price': _first(ak_data, 'price', 'close'),
                        'change_pct': ak_data.get('change_percent'),
                        'unit': ak_data.get('unit', 'CNY/t'),
                        'source': 'akshare',
                    }
            except Exception:
                continue

        # ── 9. Resultat complet ──────────────────────────────────────
        result = {
            'success': True,
            'regime': regime,
            'regime_score': regime_score,
            'corr_matrix_21d': matrix_serial,
            'corr_matrix_90d': matrix_90d_serial,
            'tickers_available': tickers_available,
            'returns_5d': returns_5d,
            'returns_30d': returns_30d,
            'anomalies': anomalies,
            'signals': signals,
            'signal_count': len(signals),
            'agro': {
                'returns_5d': agro_returns_5d,
                'returns_30d': agro_returns_30d,
                'sparklines': agro_sparklines,
            },
            'asian_indices': asian_indices,
            'cn_futures': cn_futures,
            'av_commodities': av_commodities,
            'metals': metals_extra,
            'timestamp': datetime.now().isoformat(),
        }

        redis_set('economic:correlations:signals', result, 259200)  # 72h — survie weekend
        # Tier-3
        try:
            from Flask.utils.redis_cache import persist_indicator
            from Flask.modules.economic.correlation_interpreter import pair_rho
            persist_indicator('correlations', {
                'gold_spy': pair_rho(corr_21d, 'GLD', 'SPY'),
                'dxy_em': pair_rho(corr_21d, 'DX-Y.NYB', 'EEM'),
                'spy_tlt': pair_rho(corr_21d, 'SPY', 'TLT'),
            }, redis_key='ts:correlations', ttl=86400)
        except Exception:
            pass

        # Historique
        history = redis_get('economic:correlations:history') or []
        today = datetime.now().strftime('%Y-%m-%d')
        history = [h for h in history if h.get('date') != today]
        history.append({
            'date': today,
            'score': regime_score['score'],
            'level': regime_score['level'],
            'regime': regime['regime'],
            'anomaly_count': len(anomalies),
            'signal_count': len(signals),
        })
        history = history[-90:]
        redis_set('economic:correlations:history', history, 86400 * 7)

        logger.info(f"[OK] [CELERY] Correlations: regime={regime['regime']}, "
                    f"score={regime_score['score']}, {len(anomalies)} anomalies, "
                    f"{len(signals)} signaux, {len(asian_indices)} indices asiatiques")
        return {'success': True, 'regime': regime['regime'],
                'score': regime_score['score'], 'signals': len(signals)}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_correlations: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# QUANT LAB — Market Regime Detector
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_market_regime',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=360)
def precompute_market_regime():
    """Synthetise CPI/CCI/Correlations/VIX/F&G en un regime de marche unifie.
    100% cache Redis — aucun appel API externe."""
    from datetime import datetime
    try:
        from Flask.modules.economic.regime_detector import MarketRegimeDetector, regime_inputs

        # Valeurs absentes laissées à None (audit du 16/10/2026, Q2 ; avant : 0 et « TRANSITION »)
        regime_data = regime_inputs(
            carry=redis_get('economic:carry_trade:signals'),
            cascade=redis_get('economic:cascade_index:signals'),
            corr=redis_get('economic:correlations:signals'),
            fear_greed=redis_get('economic:market_fear_greed:latest'),
            bonds=redis_get('economic:bonds:signals'),
            facteur_z=redis_get('investo:facteur_z'),   # liste de secteurs [{id, z, interp}, ...]
        )

        # ── Detection ──────────────────────────────────────────────────
        detector = MarketRegimeDetector()
        result = detector.detect(regime_data)
        result['success'] = True

        now = datetime.now()
        is_weekend = now.weekday() >= 5
        is_after_close = now.weekday() == 4 and now.hour >= 22
        result['market_closed'] = is_weekend or is_after_close

        redis_set('economic:market_regime:signals', result, 259200)  # 72h — survie weekend
        # Tier-3
        try:
            from Flask.utils.redis_cache import persist_indicator
            persist_indicator('market_regime', {
                'regime': result.get('regime'), 'confidence': result.get('confidence'),
            }, redis_key='ts:market_regime', ttl=86400)
        except Exception:
            pass

        # ── Historique (90 jours) ──────────────────────────────────────
        history = redis_get('economic:market_regime:history') or []
        today = datetime.now().strftime('%Y-%m-%d')
        history = [h for h in history if h.get('date') != today]
        history.append({
            'date': today,
            'regime': result['regime'],
            'regime_code': result['regime_code'],
            'composite_score': result['composite_score'],
            'confidence': result['confidence'],
            'signal_count': len(result.get('signals', [])),
            'transition_count': len(result.get('transitions', [])),
        })
        history = history[-90:]
        redis_set('economic:market_regime:history', history, 86400 * 7)

        logger.info(f"[OK] [CELERY] Market Regime: {result['regime']} "
                    f"(score={result['composite_score']}, conf={result['confidence']:.0%}), "
                    f"{len(result.get('signals', []))} signaux, "
                    f"{len(result.get('transitions', []))} transitions")
        return {'success': True, 'regime': result['regime'],
                'score': result['composite_score']}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_market_regime: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# AIS CHOKEPOINT TRANSIT VOLUMES (feeds LSI Phase 2+4)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.aggregate_chokepoint_transit',
                 soft_time_limit=90, time_limit=120)
@_task_dedup(lock_ttl=120)
def aggregate_chokepoint_transit():
    """Volumes de transit (navires en route, MMSI uniques) par passage stratégique.
    Phase 4 : ventilation par direction (cap) pour détecter l'asymétrie des flux.
    Stocke dans lsi:transit:volumes avec historique glissant 7 jours pour le delta.

    Source : ais:passage_stats (tous les navires). ais:geojson, plafonné à 500
    navires pour la carte, faussait les comptages (Bosphore à -100 %)."""
    from datetime import datetime
    from Flask.modules.economic import ais_transit
    try:
        stats = redis_get('ais:passage_stats')
        if not stats or not isinstance(stats, dict):
            logger.debug("[LSI-AIS] Pas de données ais:passage_stats")
            return {'success': False, 'reason': 'no_ais_data'}

        now = datetime.utcnow()
        snapshot = ais_transit.summarize(stats, now)

        history = ais_transit.prune_history(redis_get('lsi:transit:history') or [], now)
        history.append({k: snapshot[k] for k in ('schema', 'timestamp', 'passages', 'total_vessels',
                                                 'directional', 'cargo_mix', 'military', 'typed_share')})
        redis_set('lsi:transit:history', history, 86400 * 8)

        deltas, gaps = ais_transit.compute_deltas(snapshot, history, now)

        result = {
            'schema': snapshot['schema'],          # définition du comptage (marchands seuls depuis le schéma 3)
            'timestamp': now.isoformat(),
            'passages': snapshot['passages'],
            'deltas': deltas,
            'gaps': gaps,
            'no_coverage': snapshot['no_coverage'],
            'stopped': snapshot['stopped'],
            'directional': snapshot['directional'],
            'destinations': snapshot['destinations'],
            'cargo_mix': snapshot['cargo_mix'],
            'excluded': snapshot['excluded'],      # navires écartés du volume, par catégorie
            'typed_share': snapshot['typed_share'],  # part des navires de la zone dont le type est connu
            'military': snapshot['military'],      # veille militaire, hors de tout indice
            'total_vessels': snapshot['total_vessels'],
        }
        redis_set('lsi:transit:volumes', result, 3600)  # TTL 1h

        dir_summary = ', '.join(
            f"{p}: {d['a']['pct']}% {d['a']['label']}"
            for p, d in snapshot['directional'].items()
            if d.get('total_classified', 0) >= 5
        )
        logger.info(f"[OK] [CELERY] AIS transit: {snapshot['total_vessels']} navires en route, "
                    f"{len(snapshot['passages'])} passages, {len(deltas)} deltas"
                    + (f", sans données: {', '.join(gaps)}" if gaps else "")
                    + (f" [{dir_summary}]" if dir_summary else ""))
        return {'success': True, **result}

    except Exception as e:
        logger.error(f"[CELERY] Erreur aggregate_chokepoint_transit: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# PORT OCCUPANCY TRACKER (feeds LSI Phase 5)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.scan_port_occupancy',
                 soft_time_limit=900, time_limit=960)
@_task_dedup(lock_ttl=600)
def scan_port_occupancy():
    """Scan quotidien des ports stratégiques via Sentinel-2 CDSE.
    Analyse le taux d'occupation par seuillage géométrique (pas de ML)."""
    from datetime import datetime
    import time as _time
    try:
        from Flask.modules.satellite.port_occupancy import (
            STRATEGIC_PORTS, compute_port_activity_index, apply_recent_estimates, ais_by_port, ais_summary,
            history_passes
        )
        from Flask.modules.satellite import port_engine
        _ENGINE_LABELS = {'sar': 'Radar Sentinel-1', 'optique': 'Optique Sentinel-2',
                          'fusion': 'Radar + optique'}

        # Récupérer le token CDSE depuis Redis (refresh_cdse_token le maintient)
        token_data = redis_get('sat:cdse:token')
        if not token_data or not isinstance(token_data, dict):
            logger.warning("[PORT] Pas de token CDSE en cache")
            return {'success': False, 'reason': 'no_cdse_token'}
        token = token_data.get('token', '')
        if not token:
            return {'success': False, 'reason': 'empty_token'}

        occupancies = {}
        scanned = 0
        errors = 0
        skipped = []
        # Budget : au-delà, on arrête d'interroger de nouveaux ports et on enregistre
        # ce qui a été mesuré (avant, un dépassement faisait perdre tout le scan)
        deadline = _time.monotonic() + 720
        # coût du balayage en requêtes Copernicus : la réserve du moteur dans le quota partagé avec les tuiles (Q13)
        from Flask.modules.satellite.services.copernicus_tiles import engine_requests_this_month, record_scan_cost
        _requests_before = engine_requests_this_month()

        for port in STRATEGIC_PORTS:
            if _time.monotonic() > deadline:
                skipped.append(port['code'])
                continue
            try:
                # Moteur API Process (postes réels sous masque contrôlé, audit satellite 37.13) : radar publié,
                # optique en validation, ancienne bande jointe pour la comparaison. Sans masque d'eau, ou avec un
                # masque que le contrôle contre WorldCover ne valide pas, le port n'a pas de valeur : l'ancien repli
                # par la couleur des images WMS (rapport de pixels, autre grandeur) n'entre plus dans l'indice.
                result = None
                try:
                    engine = port_engine.measure_port(port, token, redis_get, redis_set)
                    if engine:
                        result = dict(engine, layer=_ENGINE_LABELS.get(engine.get('method'), 'Copernicus'),
                                      degraded=False)
                        s2_src = (engine.get('sources') or {}).get('s2') or {}
                        result['cloud_pct'] = s2_src.get('cloud_pct')
                except Exception as e:
                    logger.warning("[PORT] %s moteur API Process: %s", port['code'], e)
                if result is None:
                    result = {'occupancy': None, 'method': None, 'error': 'engine_unavailable'}

                if result is not None:
                    result['port'] = port['name']
                    result['code'] = port['code']
                    result['region'] = port['region']
                    result['capacity_teu'] = port['capacity_teu']
                    result['bbox_review'] = bool(port.get('bbox_review'))
                    result['scanned_at'] = datetime.utcnow().isoformat()
                    occupancies[port['code']] = result

                    # Cache individuel par port (TTL 24h)
                    redis_set(f"port:occupancy:{port['code']}", result, 86400)
                    scanned += 1
                    if result.get('occupancy') is None:
                        errors += 1
            except Exception as e:
                logger.debug(f"[PORT] {port['code']}: {e}")
                errors += 1

            # Pause entre ports (limite de débit Copernicus)
            _time.sleep(2)

        _requests_after = engine_requests_this_month()
        if _requests_before is not None and _requests_after is not None and _requests_after >= _requests_before:
            record_scan_cost(_requests_after - _requests_before)   # au changement de mois, le coût n'est pas noté
        else:
            logger.warning('[PORT] coût du balayage non noté (compteur illisible ou changement de mois)')

        # Ports sans mesure : estimation par leurs propres passages connus ; ports mesurés : écart à leurs passages
        # précédents. À part de la valeur publiée, que lisent l'indice, la tension du fret et l'Oracle (PR S6)
        now = datetime.utcnow()
        history = redis_get('port:occupancy:history')
        history = history if isinstance(history, list) else []
        apply_recent_estimates(occupancies, history, now)

        # ── AIS : navires déclarés dans la zone de chaque port, à part du radar ──────
        # Mesure d'une autre nature, jamais convertie en occupation ni fusionnée ; un port sans position reçue n'a pas de
        # compte (absent, avec sa raison), et le total dit sur quels ports il repose (audit satellite § 7.4, PR S6)
        ais = ais_by_port(redis_get('ais:port_counts'), now, [p['code'] for p in STRATEGIC_PORTS])
        for code, data in occupancies.items():
            data['ais'] = ais.get(code)
            redis_set(f"port:occupancy:{code}", data, 86400)
        ais_info = ais_summary(ais)

        # Indice global d'activité portuaire
        activity = compute_port_activity_index(occupancies)
        activity['timestamp'] = datetime.utcnow().isoformat()
        activity['scanned'] = scanned
        activity['errors'] = errors
        activity['skipped'] = skipped

        # Agrégé dans Redis
        redis_set('port:occupancy:all', {
            'timestamp': datetime.utcnow().isoformat(),
            'ports': occupancies,
            'activity_index': activity,
            'ais_summary': ais_info,
        }, 21600)  # TTL 6h

        # Historique (90 jours, 1 entry/jour)
        today = datetime.utcnow().strftime('%Y-%m-%d')
        history = [h for h in history if isinstance(h, dict) and h.get('date') != today]
        history.append({
            'date': today,
            # Méthode du relevé : les normales (tension du fret, Oracle, signaux faibles) ne mélangent pas deux
            # méthodes ; les relevés antérieurs, sans méthode, restent dans l'historique (addendum 67)
            'method': activity['method'],
            'global_index': activity['global_index'],
            'regional': activity['regional'],
            'ports_measured': activity['ports_measured'],
            # S3b-bis : occupation de chaque port mesuré au radar, pour les normales de l'indice de tension du fret
            'ports': {code: d.get('occupancy') for code, d in occupancies.items()
                      if isinstance(d, dict) and d.get('method') == 'sar' and d.get('occupancy') is not None},
            # S6 : passages radar datés (mesure de la fenêtre, ou dernier passage du cycle), pour les estimations et les
            # écarts de chaque port ; lus par rien d'autre
            'passes': history_passes(occupancies),
            'legacy_global_index': activity.get('legacy_global_index'),
        })
        history = history[-90:]
        redis_set('port:occupancy:history', history, 86400 * 7)

        logger.info(f"[OK] [CELERY] Port Occupancy: {scanned}/{len(STRATEGIC_PORTS)} ports, "
                    f"index={activity['global_index']}, "
                    f"{activity.get('ports_clouded', 0)} clouded, {errors} errors")
        if activity['global_index'] is None:
            return {'success': False, 'reason': 'aucun port mesuré au radar', **activity}
        return {'success': True, **activity}

    except Exception as e:
        logger.error(f"[CELERY] Erreur scan_port_occupancy: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# LOGISTICS STRESS INDEX (LSI)
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_logistics_stress',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=180)
def precompute_logistics_stress():
    """Calcule le Logistics Stress Index — primes maritime proxy, FX corridors,
    HHI, dépendances, AIS chokepoints, volatilité commodités.
    Collecte BDI/tanker/FX depuis yFinance, le reste depuis Redis."""
    from datetime import datetime
    try:
        from Flask.modules.economic.logistics_stress_index import LogisticsStressIndex

        lsi_data = {
            'shipping': {},
            'fx': {},
            'flux_risk': [],
            'ais_density': {},
            'commodities_vol': {},
        }

        # ── 1. Shipping : BDI proxy + tankers (yFinance) ──────────────
        try:
            import yfinance as yf
            from Flask.modules.economic.logistics_stress_index import (
                SHIPPING_TICKERS, FX_TICKERS,
            )

            # BDI proxy (BDRY ETF)
            for key, ticker in SHIPPING_TICKERS.items():
                try:
                    t = yf.Ticker(ticker)
                    hist_1y = t.history(period='1y')
                    if hist_1y is not None and len(hist_1y) > 5:
                        closes = hist_1y['Close'].dropna()
                        if len(closes) > 0:
                            price = float(closes.iloc[-1])
                            avg_30d = float(closes.tail(22).mean()) if len(closes) >= 22 else price
                            avg_1y = float(closes.mean())
                            lsi_data['shipping'][key] = {
                                'price': price, 'avg_30d': avg_30d, 'avg_1y': avg_1y,
                                'ticker': ticker,
                            }
                except Exception as e:
                    logger.debug(f"[LSI] yFinance {ticker}: {e}")

            # FX corridors
            for fx_name, ticker in FX_TICKERS.items():
                try:
                    t = yf.Ticker(ticker)
                    hist_1y = t.history(period='1y')
                    if hist_1y is not None and len(hist_1y) > 5:
                        closes = hist_1y['Close'].dropna()
                        if len(closes) > 0:
                            current = float(closes.iloc[-1])
                            avg_30d = float(closes.tail(22).mean()) if len(closes) >= 22 else current
                            avg_1y = float(closes.mean())
                            # Volatilité annualisée sur 30j
                            if len(closes) >= 22:
                                returns = closes.pct_change().dropna().tail(22)
                                vol_30d = float(returns.std() * (252 ** 0.5) * 100)
                            else:
                                vol_30d = 0
                            lsi_data['fx'][fx_name] = {
                                'current': current, 'avg_30d': avg_30d,
                                'avg_1y': avg_1y, 'volatility_30d': vol_30d,
                            }
                except Exception as e:
                    logger.debug(f"[LSI] yFinance FX {ticker}: {e}")

        except ImportError:
            logger.warning("[LSI] yfinance non disponible")

        # ── 2. Flux risk : HHI + dépendance (indicators.*, région EU27, tous les matériaux) ──
        # Avant le 16/10/2026 : lus au premier niveau, où ils ne sont pas → composantes toujours absentes (audit Q1).
        try:
            r = redis_conn()
            if r:
                payloads = {}
                for key in r.scan_iter(f'flux:risk:*:{LogisticsStressIndex.FLUX_REGION}', count=200):
                    key = key.decode() if isinstance(key, bytes) else key
                    payloads[key] = redis_get(key)
                lsi_data['flux_risk'] = LogisticsStressIndex.flux_items(payloads)
        except Exception as e:
            logger.debug(f"[LSI] flux_risk: {e}")

        # ── 3. AIS chokepoint density (Phase 2 : transit volumes) ────
        try:
            transit = redis_get('lsi:transit:volumes')
            if transit and isinstance(transit, dict):
                # Format attendu par _score_ais_density: {passage: delta_pct}
                deltas = transit.get('deltas', {})
                if deltas:
                    lsi_data['ais_density'] = deltas
                else:
                    # Pas encore assez d'historique pour les deltas,
                    # passer les comptages bruts (score neutre)
                    lsi_data['ais_density'] = {}
            else:
                # Fallback ancien format
                maritime = redis_get('map:maritime:passages') or redis_get('ais:passages:density')
                if maritime and isinstance(maritime, dict):
                    lsi_data['ais_density'] = maritime
        except Exception as e:
            logger.debug(f"[LSI] AIS: {e}")

        # ── 4. Commodity volatility ───────────────────────────────────
        try:
            commodities = redis_get('flux:prices:yf:all_materials')
            if commodities and isinstance(commodities, dict):
                inner = commodities.get('data', commodities)
                if isinstance(inner, dict):
                    lsi_data['commodities_vol'] = LogisticsStressIndex.commodity_volatility(inner)
        except Exception as e:
            logger.debug(f"[LSI] commodities vol: {e}")

        # ── 5. Energy ESI (pays fournisseurs) ─────────────────────────
        try:
            esi_all = redis_get('energy:esi:all')
            if esi_all and isinstance(esi_all, dict):
                lsi_data['energy_esi'] = esi_all
        except Exception as e:
            logger.debug(f"[LSI] energy_esi: {e}")

        # ── 6. RSS maritime/logistique (signal prédictif) ─────────────
        try:
            rss_signals = redis_get('lsi:rss:signals')
            if rss_signals and isinstance(rss_signals, dict):
                lsi_data['rss_logistics'] = rss_signals
        except Exception as e:
            logger.debug(f"[LSI] rss_logistics: {e}")

        # ── 7. Occupation des ports (Q26, protocols/lsi_ports.md) ─────────
        # Lu comme le Quant-Lab le lit (Redis, puis le miroir) : écart de chaque port à ses passages précédents
        try:
            ports_all = redis_get('port:occupancy:all')
            if ports_all and isinstance(ports_all, dict):
                lsi_data['ports'] = ports_all
        except Exception as e:
            logger.debug(f"[LSI] ports: {e}")

        # ── Calcul LSI ────────────────────────────────────────────────
        lsi = LogisticsStressIndex()
        result = lsi.detect(lsi_data)
        result['success'] = True

        redis_set('economic:logistics_stress:signals', result, 259200)  # 72h — survie weekend

        # ── Projections d'inertie temporelle (Phase 3+4) ──────────────
        try:
            from Flask.modules.economic.lsi_inertia import LSIInertiaModel
            transit_data = redis_get('lsi:transit:volumes')
            deltas = transit_data.get('deltas', {}) if transit_data and isinstance(transit_data, dict) else {}
            directional = transit_data.get('directional', {}) if transit_data and isinstance(transit_data, dict) else {}
            cargo_mix = transit_data.get('cargo_mix', {}) if transit_data and isinstance(transit_data, dict) else {}
            if deltas:
                inertia = LSIInertiaModel()
                projections = inertia.compute_all_corridors(deltas, 'europe', directional, cargo_mix)
                if projections:
                    redis_set('lsi:inertia:projections', {
                        'timestamp': datetime.now().isoformat(),
                        'target_market': 'europe',
                        'corridors': projections,
                    }, 7200)
        except Exception as e:
            logger.debug(f"[LSI] inertia: {e}")

        # ── Historique (90 jours) ─────────────────────────────────────
        history = redis_get('economic:logistics_stress:history') or []
        today = datetime.now().strftime('%Y-%m-%d')
        history = [h for h in history if h.get('date') != today]
        history.append({
            'date': today,
            'score': result['score'],
            'level': result['level'],
            'confidence': result['confidence'],
            'components': result.get('components', {}),
        })
        history = history[-90:]
        redis_set('economic:logistics_stress:history', history, 86400 * 7)

        logger.info(f"[OK] [CELERY] Logistics Stress: {result['level']} "
                    f"(score={result['score']}, conf={result['confidence']}%), "
                    f"{len(result.get('signals', []))} signaux, "
                    f"{len(result.get('corridors', []))} corridors")
        return {'success': True, 'level': result['level'],
                'score': result['score']}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_logistics_stress: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ═══════════════════════════════════════════════════════════════════════════════
# RSS LOGISTICS BRIDGE — Signal prédictif maritime/logistique
# ═══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_rss_logistics',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=120)
def precompute_rss_logistics():
    """Scanne les articles RSS récents pour détecter les signaux de perturbation
    maritime/logistique. Résultat dans Redis lsi:rss:signals (TTL 2h).
    Signal avancé : détecte les disruptions AVANT les données AIS."""
    try:
        from Flask.modules.economic.rss_logistics_bridge import RSSLogisticsBridge

        # Obtenir le db_manager depuis l'app config
        app = _get_app()
        db_manager = app.config.get('db_manager') if app else None

        if not db_manager:
            logger.warning("[RSS-LSI] Pas de db_manager disponible")
            return {'success': False, 'error': 'no_db_manager'}

        bridge = RSSLogisticsBridge(db_manager=db_manager)
        result = bridge.compute_signal(days=7)

        redis_set('lsi:rss:signals', result, 21600)  # 6h — Beat 3-4x/jour

        logger.info(f"[OK] [CELERY] RSS-LSI: score={result.get('score', 0):.0f}, "
                    f"{result.get('matched_count', 0)} articles matchés sur "
                    f"{result.get('article_count', 0)} analysés, "
                    f"{len(result.get('passage_scores', {}))} passages détectés")
        return {'success': True, 'score': result.get('score', 0)}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_rss_logistics: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ═══════════════════════════════════════════════════════════════════════════════
# INDICE DE TENSION DU FRET CONTENEURS (S3b-bis) — reroutage AIS, armateurs, congestion portuaire
# ═══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.compute_freight_tension',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=120)
def compute_freight_tension():
    """Indice maison de tension du fret conteneurs, ses canaux d'observation (assureurs, distributeurs de carburant)
    et les indices de perturbation par zone maritime -> logistics:freight_tension:latest (+ historique quotidien)."""
    from datetime import datetime, timedelta
    try:
        from Flask.lib import sea_zones
        from Flask.modules.economic import freight_tension as ft
        from Flask.modules.tradebot import inertia as _inertia

        now = datetime.utcnow()
        closes = {}
        try:
            from Flask.modules.archive.store import PgArchiveStore
            store = PgArchiveStore()
            since = now - timedelta(days=550)
            for sym in [ft.BENCHMARK] + [s for s, _ in ft.basket_symbols()]:
                try:
                    closes[sym] = _inertia.closes_from_rows(store.rows('prices:yfinance', sym, since=since, limit=1000))
                except Exception as e:
                    logger.debug("[FRET] %s : %s", sym, e)
        except Exception as e:
            logger.warning("[FRET] archive des cours indisponible : %s", e)

        result = ft.build(redis_get('lsi:transit:volumes'), redis_get('lsi:transit:history'),
                          redis_get('port:occupancy:all'), redis_get('port:occupancy:history'), closes,
                          redis_get('logistics:freight_tension:history'), redis_get(sea_zones.KEY_ACTIVITY), now)
        redis_set('logistics:freight_tension:latest', result, ft.TTL_LATEST)       # = ft.KEY_LATEST
        history = ft.append_history(redis_get('logistics:freight_tension:history'),
                                    ft.history_entry(result, now.date()), now.date())
        redis_set('logistics:freight_tension:history', history, ft.TTL_HISTORY)     # = ft.KEY_HISTORY
        logger.info("[OK] [CELERY] Tension du fret : z=%s (%s), couverture %.0f %%", result['z'], result['level'],
                    result['coverage'] * 100)
        return {'success': True, 'z': result['z'], 'coverage': result['coverage']}
    except Exception as e:
        logger.error(f"[CELERY] Erreur compute_freight_tension: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ═══════════════════════════════════════════════════════════════════════════════
# QUANT LAB V2 — Breadth + Refuge Flow
# ═══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_breadth',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def precompute_breadth():
    """Collecte indices cap-weighted vs equal-weight et genere signaux breadth."""
    from datetime import datetime
    try:
        import yfinance as yf_lib
        from Flask.modules.economic.breadth_interpreter import BreadthInterpreter

        breadth_data = {}

        # ── 1. Indices journaliers ──────────────────────────────────
        TICKERS = {
            '^GSPC':  ('sp500_return', 'sp500_5d'),    # S&P 500
            'RSP':    ('rsp_return', 'rsp_5d'),         # S&P 500 Equal Weight
            '^NDX':   ('ndx_return', 'ndx_5d'),         # Nasdaq 100
            '^IXIC':  ('ixic_return', 'ixic_5d'),       # Nasdaq Composite
            '^RUT':   ('russell_return', 'russell_5d'),  # Russell 2000
        }

        import math

        for ticker, (key_1d, key_5d) in TICKERS.items():
            try:
                t = yf_lib.Ticker(ticker)
                hist = t.history(period='15d')
                if len(hist) >= 2:
                    close_today = float(hist['Close'].iloc[-1])
                    close_prev = float(hist['Close'].iloc[-2])
                    if math.isnan(close_today) or math.isnan(close_prev) or close_prev == 0:
                        logger.warning(f"[BREADTH] {ticker}: NaN/zero in close prices, skipped")
                        continue
                    ret_1d = ((close_today / close_prev) - 1) * 100
                    breadth_data[key_1d] = round(ret_1d, 3)

                    if len(hist) >= 6:
                        close_5d = float(hist['Close'].iloc[-6])
                        if not math.isnan(close_5d) and close_5d != 0:
                            ret_5d = ((close_today / close_5d) - 1) * 100
                            breadth_data[key_5d] = round(ret_5d, 3)
            except Exception as e:
                logger.warning(f"[BREADTH] {ticker}: {e}")

        if breadth_data.get('sp500_return') is None:      # un rendement nul mesuré n'est pas une absence
            logger.warning("[BREADTH] Pas de données S&P 500, skip")
            return {'success': False, 'error': 'No SP500 data'}

        # ── 2. Interpréter ──────────────────────────────────────────
        interpreter = BreadthInterpreter()
        signals = interpreter.interpret(breadth_data)
        bsi = interpreter.compute_breadth_score(breadth_data, signals)
        summary = interpreter.format_summary(breadth_data)

        # Détection marché ouvert/fermé (weekend ou hors heures)
        now = datetime.now()
        is_weekend = now.weekday() >= 5  # samedi=5, dimanche=6
        # Vendredi soir après clôture US (22h UTC) → données stale jusqu'à lundi
        is_after_close = now.weekday() == 4 and now.hour >= 22

        result = {
            'success': True,
            'breadth_data': breadth_data,
            'signals': signals,
            'bsi': bsi,
            'summary': summary,
            'signal_count': len(signals),
            'timestamp': now.isoformat(),
            'market_closed': is_weekend or is_after_close,
        }

        # TTL 72h pour survivre au weekend (Beat écrasera avec données fraîches lundi)
        redis_set('economic:breadth:signals', result, 259200)

        # ── 3. Historique (90 jours) ────────────────────────────────
        def _gap(a, b):
            return round(a - b, 2) if a is not None and b is not None else None

        history = redis_get('economic:breadth:history') or []
        today = datetime.now().strftime('%Y-%m-%d')
        history = [h for h in history if h.get('date') != today]
        history.append({
            'date': today,
            'score': bsi['score'],
            'level': bsi['level'],
            'sp_div': _gap(breadth_data.get('sp500_return'), breadth_data.get('rsp_return')),   # None si un absent
            'ndx_div': _gap(breadth_data.get('ndx_return'), breadth_data.get('ixic_return')),
            'signal_count': len(signals),
        })
        history = history[-90:]
        redis_set('economic:breadth:history', history, 86400 * 7)

        logger.info(f"[OK] [CELERY] Breadth: BSI={bsi['score']} ({bsi['level']}), "
                    f"{len(signals)} signaux, {bsi.get('data_available')}/3 écarts mesurés")
        return {'success': True, 'bsi': bsi['score'], 'signals': len(signals)}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_breadth: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_refuge_flow',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def precompute_refuge_flow():
    """Collecte refuges (USD, Or, CHF) vs equity et genere signaux flight-to-safety."""
    from datetime import datetime
    try:
        import yfinance as yf_lib
        from Flask.modules.economic.refuge_flow_interpreter import RefugeFlowInterpreter

        refuge_data = {}

        # ── 1. Refuges + Equity ─────────────────────────────────────
        TICKERS = {
            'DX-Y.NYB': ('usd_return', 'usd_5d'),     # USD Index
            'GC=F':     ('gold_return', 'gold_5d'),     # Or Futures
            # Franc suisse mesuré contre l'EURO (EUR/CHF inversé) : contre le dollar,
            # il ne pouvait pas monter en même temps que l'USD, autre refuge suivi.
            'EURCHF=X': ('chf_return', 'chf_5d'),
            'BTC-USD':  ('btc_return', 'btc_5d'),       # Bitcoin
            '^GSPC':    ('sp500_return', 'sp500_5d'),   # S&P 500
            '^NDX':     ('ndx_return', 'ndx_5d'),       # Nasdaq 100
        }

        import math

        for ticker, (key_1d, key_5d) in TICKERS.items():
            try:
                t = yf_lib.Ticker(ticker)
                hist = t.history(period='15d')
                if len(hist) >= 2:
                    close_today = float(hist['Close'].iloc[-1])
                    close_prev = float(hist['Close'].iloc[-2])
                    if math.isnan(close_today) or math.isnan(close_prev) or close_prev == 0:
                        logger.warning(f"[REFUGE] {ticker}: NaN/zero in close prices, skipped")
                        continue
                    ret_1d = ((close_today / close_prev) - 1) * 100

                    # EURCHF=X monte quand le franc faiblit — inverser pour mesurer sa force
                    if ticker == 'EURCHF=X':
                        ret_1d = -ret_1d

                    refuge_data[key_1d] = round(ret_1d, 3)

                    if len(hist) >= 6:
                        close_5d = float(hist['Close'].iloc[-6])
                        if not math.isnan(close_5d) and close_5d != 0:
                            ret_5d = ((close_today / close_5d) - 1) * 100
                            if ticker == 'EURCHF=X':
                                ret_5d = -ret_5d
                            refuge_data[key_5d] = round(ret_5d, 3)
            except Exception as e:
                logger.warning(f"[REFUGE] {ticker}: {e}")

        # ── 2. VIX — yFinance first (intraday), bonds/FRED fallback ──
        try:
            vix_hist = yf_lib.Ticker('^VIX').history(period='5d')
            if len(vix_hist) >= 2:
                vix_today = float(vix_hist['Close'].iloc[-1])
                vix_prev = float(vix_hist['Close'].iloc[-2])
                refuge_data['vix_value'] = vix_today
                refuge_data['vix_change'] = round(((vix_today / vix_prev) - 1) * 100, 1)
        except Exception as e:
            logger.warning(f"[REFUGE] VIX yFinance: {e}")

        # Fallback bonds cache ou FRED si yFinance a echoue
        if 'vix_value' not in refuge_data:
            bonds = redis_get('economic:bonds:signals')
            if bonds and isinstance(bonds, dict) and bonds.get('vix'):
                refuge_data['vix_value'] = float(bonds['vix'])
            else:
                fred_risk = redis_get('flux:macro:fred:risk')
                if fred_risk and isinstance(fred_risk, dict):
                    vd = fred_risk.get('data', fred_risk)
                    if 'VIXCLS' in vd:
                        val = vd['VIXCLS'].get('latest_value')
                        if val:
                            refuge_data['vix_value'] = float(val)

        # ── 3. Interpréter ──────────────────────────────────────────
        interpreter = RefugeFlowInterpreter()
        signals = interpreter.interpret(refuge_data)
        rfi = interpreter.compute_refuge_score(refuge_data, signals)
        summary = interpreter.format_summary(refuge_data)

        now = datetime.now()
        is_weekend = now.weekday() >= 5
        is_after_close = now.weekday() == 4 and now.hour >= 22

        result = {
            'success': True,
            'refuge_data': refuge_data,
            'signals': signals,
            'rfi': rfi,
            'summary': summary,
            'signal_count': len(signals),
            'timestamp': now.isoformat(),
            'market_closed': is_weekend or is_after_close,
        }

        redis_set('economic:refuge_flow:signals', result, 259200)  # 72h — survie weekend

        # ── 4. Historique (90 jours) ────────────────────────────────
        history = redis_get('economic:refuge_flow:history') or []
        today = datetime.now().strftime('%Y-%m-%d')
        history = [h for h in history if h.get('date') != today]
        history.append({
            'date': today,
            'score': rfi['score'],
            'level': rfi['level'],
            'usd': refuge_data.get('usd_return'),       # None si non mesuré (avant : 0)
            'gold': refuge_data.get('gold_return'),
            'sp500': refuge_data.get('sp500_return'),
            'signal_count': len(signals),
        })
        history = history[-90:]
        redis_set('economic:refuge_flow:history', history, 86400 * 7)

        logger.info(f"[OK] [CELERY] Refuge Flow: RFI={rfi['score']} ({rfi['level']}), "
                    f"{len(signals)} signaux, {rfi.get('data_available')}/4 entrées mesurées")
        return {'success': True, 'rfi': rfi['score'], 'signals': len(signals)}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_refuge_flow: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ═══════════════════════════════════════════════════════════════════════════
# QUANT LAB — INDEX CONCENTRATION RISK (Slickcharts scraping)
# ═══════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_concentration',
             soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def precompute_concentration():
    """Slickcharts scrape (S&P 500/Nasdaq 100), calcule HHI/dominance, stocke Redis."""
    try:
        from datetime import datetime
        from Flask.modules.economic.concentration_interpreter import (
            scrape_index_weights, compute_concentration_metrics, ConcentrationInterpreter,
        )

        indices_data = {}

        # ── 1. Scrape chaque indice (fallback cache Redis intégré dans scrape_index_weights) ──
        for idx_code in ('sp500', 'nasdaq100'):
            try:
                components = scrape_index_weights(idx_code)
                if not components:
                    logger.warning(f"[CELERY] Concentration: 0 composantes pour {idx_code}")
                    continue
                metrics = compute_concentration_metrics(components)
                indices_data[idx_code] = {
                    'metrics': metrics,
                    'top_components': components[:20],
                }
                logger.info(f"[CELERY] Concentration {idx_code}: {len(components)} composantes, "
                            f"HHI={metrics['hhi_total']:.4f}, Top5={metrics['weight_top5']:.1f}%")
            except Exception as e:
                logger.warning(f"[CELERY] Concentration {idx_code}: {e}")

        if not indices_data:
            return {'success': False, 'error': 'Aucun indice scrapé'}

        # ── 2. Analyse + signaux ───────────────────────────────────────
        previous = redis_get('economic:concentration:signals')
        interpreter = ConcentrationInterpreter()
        analysis = interpreter.analyze(indices_data, previous)
        cri = interpreter.compute_concentration_score(
            {k: v['metrics'] for k, v in indices_data.items()},
            analysis['signals'],
        )

        result = {
            'success': True,
            'concentration_score': cri,
            'indices': {k: v['metrics'] for k, v in indices_data.items()},
            'top_components': {k: v['top_components'] for k, v in indices_data.items()},
            'signals': analysis['signals'],
            'summary': analysis['summary'],
            'signal_count': len(analysis['signals']),
            'timestamp': datetime.now().isoformat(),
        }

        # TTL 24h — les poids changent rarement intra-jour
        redis_set('economic:concentration:signals', result, 86400)

        # ── 3. Historique (90 jours) ───────────────────────────────────
        history = redis_get('economic:concentration:history') or []
        today = datetime.now().strftime('%Y-%m-%d')
        history = [h for h in history if h.get('date') != today]

        sp_metrics = indices_data.get('sp500', {}).get('metrics', {})
        ndx_metrics = indices_data.get('nasdaq100', {}).get('metrics', {})
        history.append({
            'date': today,
            'score': cri['score'],
            'level': cri['level'],
            'sp_hhi': sp_metrics.get('hhi_total', 0),
            'ndx_hhi': ndx_metrics.get('hhi_total', 0),
            'sp_top5': sp_metrics.get('weight_top5', 0),
            'signal_count': len(analysis['signals']),
        })
        history = history[-90:]
        redis_set('economic:concentration:history', history, 86400 * 7)

        logger.info(f"[OK] [CELERY] Concentration: CRI={cri['score']:.0f} ({cri['level']}), "
                    f"{len(analysis['signals'])} signaux")
        return {'success': True, 'cri': cri['score'], 'signals': len(analysis['signals'])}

    except Exception as e:
        logger.error(f"[CELERY] Erreur precompute_concentration: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# GAME THEORY — Von Neumann + Dempster-Shafer (toutes les 6h)
# ══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.refresh_fund_holdings',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def refresh_fund_holdings():
    """Positions réelles des fonds de matériaux (addendum 95) et des ETF qui répliquent cinq indices (addendum 97) :
    fichier quotidien de l'émetteur, lu par OMEGA comme un panier pondéré. Un échec est dit, la dernière composition
    publiée expire avec sa clé (jamais remplacée par une composition supposée)."""
    import requests
    from Flask.lib import fund_holdings
    out = {}
    for fund, spec in fund_holdings.FUNDS.items():
        try:
            payload = fund_holdings.fetch(fund, requests.Session())
            if spec.get('sectors'):
                # SPY et DIA n'ont pas de secteur : ceux de la référence GICS millésimée ; sans elle, aucun
                fund_holdings.fill_sectors(payload, fund_holdings.gics_reference(spec['sectors']))
            bk = fund_holdings.basket(payload)
            payload['coverage'] = bk['coverage'] if bk else None
            payload['uncovered'] = bk['uncovered'] if bk else None
            key = fund_holdings.REDIS_KEY.format(fund=fund)
            if spec.get('observation'):
                # Observation (addendum 101) : largeur publiée, écart avec la fiche précédente mesuré et gardé
                payload['sector_width'] = bk['sector_width'] if bk else None
                previous = redis_get(key)
                drift = fund_holdings.turnover(previous, payload)
                payload['turnover_history'] = list((previous or {}).get('turnover_history') or [])
                if drift is not None:
                    payload['turnover_history'].append({'from': previous['as_of'], 'to': payload['as_of'],
                                                        'turnover': drift})
            redis_set(key, payload, spec.get('ttl', fund_holdings.REDIS_TTL))
            out[fund] = {'as_of': payload['as_of'], 'holdings': len(payload['holdings']),
                         'coverage': payload['coverage']}
            logger.info('[FUNDS] %s au %s : %d positions, %.1f %% couverts par la table des acteurs', fund,
                        payload['as_of'], len(payload['holdings']), 100 * (payload['coverage'] or 0))
        except Exception as e:
            out[fund] = {'error': f'{type(e).__name__}: {e}'[:200]}
            logger.warning('[FUNDS] %s : positions indisponibles (%s)', fund, out[fund]['error'])
    return out


@celery_app.task(name='Flask.tasks.scheduled_tasks.refresh_social_fragility',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def refresh_social_fragility():
    """Fragilité sociale (addenda 93 et 94) : état du jour de la France, de l'Allemagne et des États-Unis (séries
    mensuelles d'Eurostat et de FRED, règles de l'étude), précurseurs mondiaux (FAO, Banque mondiale). OMEGA la lit
    dans sa couche de fragilité ; une source en échec est dite dans `errors`, le pays reste absent."""
    import requests
    from Flask.lib import social_fragility
    payload = social_fragility.compute(requests.get)
    redis_set(social_fragility.REDIS_KEY, payload, social_fragility.REDIS_TTL)
    summary = {cc: (c['stress'], c['fragility']) for cc, c in payload['countries'].items()}
    logger.info('[SOCIAL] fragilité sociale %s : %s', payload['countries']['US']['state_month'], summary)
    return {'countries': summary}


@celery_app.task(name='Flask.tasks.scheduled_tasks.refresh_game_theory_conflicts',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=600)
def refresh_game_theory_conflicts():
    """Conflits UCDP de la théorie des jeux (addendum 89) : belligérants (ACD annuel, événements « candidate » de l'année),
    guerres extérieures, engagements d'alliance (Flask/lib/blocs.py), au plus 15 onglets. Une fois par jour : l'ACD est
    annuel, les événements « candidate » mensuels. Une source en échec le dit, sans conflit inventé."""
    import os
    from datetime import datetime
    import requests
    from Flask.lib import blocs
    from Flask.modules.game_theory import conflicts as C
    from Flask.modules.investo_meter.conflict_index import fetch_ucdp_acd
    now = datetime.utcnow()
    session = requests.Session()
    session.headers['User-Agent'] = 'GEOPOL-Analytics/1.0'
    acd_rows, acd_version, acd_error = [], None, None
    try:
        acd_rows, acd_version = fetch_ucdp_acd(session, now)
    except Exception as e:
        acd_error = f'{type(e).__name__}: {e}'[:200]
        logger.warning('[GAME_THEORY] ACD indisponible : %s', acd_error)
    events, candidate_version, candidate_error, missing = [], None, None, []
    try:
        events, candidate_version, missing = C.fetch_candidate(session, now)
    except Exception as e:
        candidate_error = f'{type(e).__name__}: {e}'[:200]
        logger.warning('[GAME_THEORY] événements « candidate » indisponibles : %s', candidate_error)
    # Appartenances : la base (configurable), sinon la référence versée, et le résultat le dit
    members, origin = None, 'référence'
    try:
        import psycopg2
        conn = psycopg2.connect(os.environ['DATABASE_URL'])
        try:
            blocs.ensure(conn)                       # verse les appartenances nouvelles, sans réécrire une ligne
            ref = blocs.load(conn)
            members, origin = ref['members'], ref.get('origin', 'base')
        finally:
            conn.close()
    except Exception as e:
        logger.warning('[GAME_THEORY] blocs illisibles en base (%s) : référence versée', e)
    if members is None:
        members = blocs.seed()['members']
    payload = C.build(acd_rows, acd_version, events, candidate_version, members, now=now,
                      acd_error=acd_error, candidate_error=candidate_error, candidate_missing=missing)
    payload['alliances_origin'] = origin
    redis_set(C.REDIS_KEY, payload, C.REDIS_TTL)
    logger.info('[GAME_THEORY] conflits : %d onglets sur %d éligibles ; %d guerres extérieures',
                len(payload['conflicts']), payload['eligible'], len(payload['external_wars']))
    return {'tabs': len(payload['conflicts']), 'eligible': payload['eligible'], 'sources': payload['sources']}


@celery_app.task(name='Flask.tasks.scheduled_tasks.compute_game_theory',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=180)
def compute_game_theory():
    """
    Calcule l'analyse game theory pour tous les scenarios.
    Stocke dans Redis game_theory:{scenario}:latest (TTL 7h).
    Scenarios: ormuz, red_sea, taiwan, kashmir, china_triple_leverage (et les scenarios personnalises).
    """
    try:
        from Flask.modules.game_theory.projector import StrategicProjector, SCENARIO_REGISTRY
        from Flask.modules.game_theory.custom_scenarios import CustomScenarioManager

        # Scénarios personnalisés créés ou supprimés depuis le démarrage du worker
        CustomScenarioManager.sync_registry()
        projector = StrategicProjector()
        results = {}

        for scenario_id in list(SCENARIO_REGISTRY):
            try:
                projector.analyze(scenario_id)
                summary = projector.get_summary(scenario_id)

                # Stockage Redis (TTL 7h, rafraichi toutes les 6h)
                redis_set(f'game_theory:{scenario_id}:latest', summary, 25200)

                # Contexte LLM pour Oracle/rapports
                llm_ctx = projector.get_llm_context(scenario_id)
                redis_set(f'game_theory:{scenario_id}:llm_context', llm_ctx, 25200)

                results[scenario_id] = {
                    'risk': summary['overall_risk'],
                    'value': summary['game_value'],
                }
                value = summary['game_value']
                logger.info(
                    f"[OK] [CELERY] Game Theory {scenario_id}: risk={summary['overall_risk']}, "
                    f"value={'none' if value is None else f'{value:.1f}'}"
                )
            except Exception as e:
                logger.warning(f"[CELERY] Game Theory {scenario_id} failed: {e}")
                results[scenario_id] = {'error': str(e)}

        # Combined LLM context for all scenarios
        combined_llm = projector.get_llm_context()  # None = all
        redis_set('game_theory:all:llm_context', combined_llm, 25200)

        # ── Agregation metriques GT pour Oracle (Sprint 2) ────────────────
        # Aucune valeur inventée (vérification du 12/12/2026) : sans scénario lu, l'ignorance, la déviation et le pire
        # risque sont None, jamais 0,0 ni « low » ; un risque « undetermined » n'entre pas dans le pire risque.
        all_ignorances = []
        all_deviations = []
        worst_risk = None
        worst_risk_val = 0.0
        _risk_map = {'low': 0.1, 'moderate': 0.3, 'elevated': 0.5, 'high': 0.7, 'critical': 0.9}
        for sid, r in results.items():
            if 'error' in r:
                continue
            try:
                from Flask.utils.redis_cache import redis_get
                summary = redis_get(f'game_theory:{sid}:latest')
                if not summary:
                    continue
                ign = summary.get('ds_ignorance')
                if isinstance(ign, (int, float)):
                    all_ignorances.append(float(ign))
                deltas = summary.get('delta_signals', {})
                if isinstance(deltas, dict):
                    for d in deltas.values():
                        if isinstance(d, (int, float)):
                            all_deviations.append(float(d))
                rv = _risk_map.get(r.get('risk'))
                if rv is not None and rv > worst_risk_val:
                    worst_risk_val = rv
                    worst_risk = r.get('risk')
            except Exception:
                continue

        agg_ign = round(sum(all_ignorances) / len(all_ignorances), 4) if all_ignorances else None
        max_dev = round(max(all_deviations), 4) if all_deviations else None
        redis_set('game_theory:aggregate:ignorance', agg_ign, 25200)
        redis_set('game_theory:aggregate:metrics', {
            'mean_ignorance': agg_ign,
            'max_deviation': max_dev,
            'worst_risk': worst_risk,
            'n_scenarios': len([r for r in results.values() if 'error' not in r]),
        }, 25200)
        logger.info("[CELERY] GT aggregate: ign=%s dev=%s risk=%s", agg_ign, max_dev, worst_risk)

        return {'success': True, 'scenarios': results}

    except Exception as e:
        logger.error(f"[CELERY] Erreur compute_game_theory: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# ██  GAME THEORY — UN VOTES CONCORDANCE (weekly)
# ══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.refresh_un_votes',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def refresh_un_votes():
    """
    Rafraîchit les scores de concordance UNGA et met à jour le graphe d'alliances.
    Beat: 1x/semaine (dimanche 5h). Données annuelles, pas besoin de plus.
    """
    try:
        from Flask.modules.game_theory.un_votes_connector import UNVotesConnector
        from Flask.modules.game_theory.actors import AllianceGraph

        connector = UNVotesConnector()
        result = connector.refresh()

        # Apply concordance to alliance graph
        concordance = connector.get_concordance_map()
        if concordance:
            graph = AllianceGraph()
            updated = graph.update_from_un_votes(concordance)
            result['edges_updated'] = updated

        logger.info(
            f"[OK] [CELERY] UN Votes: {result.get('pairs_count', 0)} paires, "
            f"{result.get('edges_updated', 0)} edges mises à jour, "
            f"source={result.get('source', 'unknown')}"
        )
        return {'success': True, **result}

    except Exception as e:
        logger.error(f"[CELERY] Erreur refresh_un_votes: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# ██  GAME THEORY — TRAVEL ADVISORIES (daily)
# ══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.refresh_travel_advisories',
                 soft_time_limit=840, time_limit=900)
@_task_dedup(lock_ttl=900)
def refresh_travel_advisories():
    """
    Relevé quotidien des avis aux voyageurs officiels (US, CA, GB, DE, NL, puis JP, NZ, CN, FR au lot 6b-3) : agrégat par
    pays avec niveau de consensus, état par émetteur, instantané daté pour l'historique et changements sur 7 et 30 jours.
    Les neuf émetteurs sont lus en parallèle ; la France (une page par fiche) est le plus lent.
    Beat : 1x/jour (6h15). Voir Flask/modules/game_theory/travel_advisory_connector.py.
    """
    try:
        from Flask.modules.game_theory.travel_advisory_connector import refresh

        result = refresh()
        if result.get('success'):
            logger.info(
                f"[OK] [CELERY] Avis aux voyageurs: {result['countries']} pays, consensus 3+ : {result['danger_3plus']}, "
                f"émetteurs ok {result['issuers_ok']}, périmés {result['issuers_stale']}, en panne {result['issuers_down']}, "
                f"{result['changes_7d']} changements sur 7 j"
            )
            # Les changements d'avis deviennent des événements de relation (table relation_events) : jamais bloquant
            try:
                from Flask.modules.relations.advisory_events import record
                recorded = record()
                if recorded.get('success'):
                    logger.info(f"[RELATIONS] Avis aux voyageurs: {recorded['new']} événement(s) nouveau(x) "
                                f"({recorded['events']} relus sur {recorded['snapshots']} instantanés)")
            except Exception as rel_exc:
                logger.warning(f"[RELATIONS] Avis aux voyageurs non enregistrés comme événements: {rel_exc}")
        else:
            logger.error(f"[CELERY] Avis aux voyageurs: {result.get('error')}")
        return result

    except Exception as e:
        logger.error(f"[CELERY] Erreur refresh_travel_advisories: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# INDICE DU COÛT RÉEL (ICR) — Real Cost Index
# ============================================================================

@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_real_cost_index',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def precompute_real_cost_index():
    """Calcule l'Indice du Coût Réel — inflation réelle vs officielle.
    Collecte données Open Prices, Carburants gouv, FAO, Eurostat HICP."""
    from datetime import datetime
    try:
        from Flask.modules.economic.real_cost_index import RealCostIndex, COUNTRY_PROFILES

        icr = RealCostIndex()
        all_results = {}

        # FAO Food Price Index — mondial, une seule requete
        fao_data = {}
        try:
            from Flask.modules.economic.connectors.fao import FAOFoodIndexConnector
            fao = FAOFoodIndexConnector(config={})
            fao_idx = fao.get_food_price_index()
            if fao_idx and fao_idx.get('success'):
                fao_data = fao_idx
                logger.info("[ICR] FAO Food Index: composite=%s",
                            fao_idx.get('indices', {}).get('composite', '?'))
        except Exception as e:
            logger.debug("[ICR] FAO: %s", e)

        from datetime import date as _date
        from Flask.modules.economic.real_cost_index import (
            jsonstat_values, record_price, yoy_index,
        )
        _today = _date.today()

        for country in COUNTRY_PROFILES.keys():
            try:
                icr_data = {
                    'open_prices': {},
                    'fuel_prices': {},
                    'fao_index': fao_data,
                    'eurostat_hicp': {},
                    'official_cpi': None,
                    'sources': {},
                }
                profile = COUNTRY_PROFILES[country]
                # Relevés de prix conservés ~400 jours pour calculer des glissements annuels
                _hist_key = f'economic:icr:{country}:price_history'
                price_hist = redis_get(_hist_key) or {}
                if not isinstance(price_hist, dict):
                    price_hist = {}

                # ── Open Prices (panier alimentaire) ─────────────────
                try:
                    from Flask.modules.economic.connectors.open_prices import OpenPricesConnector
                    op = OpenPricesConnector(config={})
                    basket = op.get_basket_prices(country=country, days=90)
                    if basket and basket.get('success'):
                        icr_data['open_prices'] = basket
                        logger.info("[ICR] Open Prices %s: %d cat, total %.2f",
                                    country, basket.get('categories_found', 0),
                                    basket.get('basket_total', 0))
                        # Glissement annuel catégorie par catégorie (mêmes produits)
                        # Prix collaboratifs (échantillon variable) : médiane des catégories,
                        # variations hors de -30 % / +50 % écartées comme aberrantes
                        cat_hist = price_hist.setdefault('basket', {})
                        cat_yoy = []
                        for cat, info in (basket.get('basket') or {}).items():
                            price = info.get('avg_price') if isinstance(info, dict) else None
                            yoy = yoy_index(cat_hist.get(cat, []), price, _today)
                            if yoy is not None and 70 <= yoy <= 150:
                                cat_yoy.append(yoy)
                            cat_hist[cat] = record_price(cat_hist.get(cat, []), price, _today)
                        if len(cat_yoy) >= 3:
                            cat_yoy.sort()
                            mid = len(cat_yoy) // 2
                            median = cat_yoy[mid] if len(cat_yoy) % 2 else (cat_yoy[mid - 1] + cat_yoy[mid]) / 2
                            icr_data['basket_yoy'] = round(median, 1)
                            icr_data['sources']['basket'] = f'Open Prices ({len(cat_yoy)} catégories, 12 mois)'
                except Exception as e:
                    logger.debug("[ICR] Open Prices %s: %s", country, e)

                # ── Carburants gouv (France uniquement) ──────────────
                fuel_price = None
                if country == 'FR':
                    try:
                        from Flask.modules.economic.connectors.carburants_gouv import CarburantsGouvConnector
                        cg = CarburantsGouvConnector(config={})
                        fuel = cg.get_fuel_prices(sample_size=200)
                        if fuel and fuel.get('success'):
                            icr_data['fuel_prices'] = fuel
                            fuel_price = fuel.get('weighted_avg_price')
                            logger.info("[ICR] Carburants FR: moy %.3f/L",
                                        fuel.get('weighted_avg_price', 0))
                    except Exception as e:
                        logger.debug("[ICR] Carburants: %s", e)

                # ── Carburants FRED (US) ─────────────────────────────
                elif country == 'US':
                    try:
                        fred_energy = redis_get('flux:macro:fred:energy')
                        if fred_energy and isinstance(fred_energy, dict) and fred_energy.get('success'):
                            gas_data = fred_energy.get('data', {}).get('GASREGCOVW', {})
                            gas_val = gas_data.get('latest_value')
                            if gas_val is not None:
                                # GASREGCOVW = $/gallon → conversion $/litre (1 gallon = 3.78541 litres)
                                price_per_litre = round(float(gas_val) / 3.78541, 3)
                                fuel_price = price_per_litre
                                icr_data['fuel_prices'] = {
                                    'success': True,
                                    'weighted_avg_price': price_per_litre,
                                    'source': 'FRED_GASREGCOVW',
                                    'unit': '$/litre',
                                    'raw_gallon_price': float(gas_val),
                                }
                                logger.info("[ICR] Fuel US: $%.3f/gallon → $%.3f/L", float(gas_val), price_per_litre)
                    except Exception as e:
                        logger.debug("[ICR] Fuel US FRED: %s", e)

                if fuel_price is not None:
                    fuel_yoy = yoy_index(price_hist.get('fuel', []), fuel_price, _today)
                    if fuel_yoy is not None:
                        icr_data['fuel_yoy'] = fuel_yoy
                        icr_data['sources']['fuel'] = 'prix moyen relevé, 12 mois'
                    price_hist['fuel'] = record_price(price_hist.get('fuel', []), fuel_price, _today)
                redis_set(_hist_key, price_hist, 86400 * 450)

                # ── CPI officiel par source pays ─────────────────────
                cpi_source = profile.get('cpi_source', 'eurostat')

                if cpi_source == 'eurostat':
                    # Eurostat IHPC ECOICOP v2 (prc_hicp_minr) : taux annuel par catégorie, dernier mois publié.
                    # L'ancienne requête (prc_hicp_midx, gelé à déc. 2025, catégories jointes par « + ») ne
                    # renvoyait aucune catégorie : FR et DE n'avaient aucune composante (constat du 17/10/2026).
                    cc = country.lower()
                    try:
                        cached = redis_get(f'eurostat:hicp:{cc}:annual:v4')
                        if isinstance(cached, dict) and cached.get('categories'):
                            hicp_data, hicp_month = cached['categories'], cached.get('month')
                        else:
                            import requests
                            from Flask.modules.economic.real_cost_index import eurostat_hicp_url, parse_hicp_annual
                            hicp_data, hicp_month = {}, None
                            resp = requests.get(eurostat_hicp_url(country), timeout=20)
                            if resp.status_code == 200:
                                hicp_data, hicp_month = parse_hicp_annual(resp.json(), country)
                                if hicp_data:
                                    redis_set(f'eurostat:hicp:{cc}:annual:v4',
                                              {'categories': hicp_data, 'month': hicp_month}, 43200)
                                    logger.info("[ICR] Eurostat IHPC %s (%s) : %d catégories — %s",
                                                country, hicp_month, len(hicp_data), hicp_data)
                                else:
                                    logger.warning("[ICR] Eurostat IHPC %s : réponse sans catégorie", country)
                            else:
                                logger.warning("[ICR] Eurostat API %s: HTTP %d", country, resp.status_code)

                        if hicp_data:
                            icr_data['eurostat_hicp'] = hicp_data
                            icr_data['sources']['hicp'] = (f'Eurostat IHPC ECOICOP v2 ({hicp_month}, '
                                                           f'variation sur 12 mois)')
                            if hicp_data.get('CP00') is not None:
                                icr_data['official_cpi'] = float(hicp_data['CP00'])

                        # Secours : inflation d'ensemble du tableau de bord Eurostat, seulement si elle est récente
                        # (le tableau lit prc_hicp_manr, gelé lui aussi à décembre 2025). Aucune catégorie inventée.
                        if not icr_data.get('eurostat_hicp'):
                            from Flask.modules.economic.real_cost_index import recent_period
                            eu_dash = redis_get('eurostat:eu_dashboard')
                            if eu_dash and isinstance(eu_dash, dict):
                                countries_data = eu_dash.get('countries', {})
                                c_data = countries_data.get(country, countries_data.get(cc, {}))
                                inf_obj = (c_data.get('indicators') or {}).get('inflation') or {}
                                hicp_val = inf_obj.get('value') if isinstance(inf_obj, dict) else None
                                period = inf_obj.get('period') if isinstance(inf_obj, dict) else None
                                if hicp_val is not None and recent_period(period, _today):
                                    icr_data['official_cpi'] = round(100 + float(hicp_val), 1)
                                    icr_data['sources']['cpi'] = f'Eurostat tableau de bord ({period})'
                                    logger.info("[ICR] Eurostat dashboard fallback %s: inflation=%.1f%% (%s)",
                                                country, float(hicp_val), period)
                                elif hicp_val is not None:
                                    logger.warning("[ICR] %s : inflation du tableau de bord trop ancienne (%s), "
                                                   "écartée", country, period)
                    except Exception as e:
                        logger.warning("[ICR] Eurostat IHPC %s: %s", country, e)

                elif cpi_source == 'fred':
                    # FRED CPI US — sous-indices via precompute_fred_us_macro (13 observations)
                    try:
                        cpi_comp = redis_get('flux:macro:fred:cpi_components')
                        if cpi_comp and isinstance(cpi_comp, dict) and cpi_comp.get('success'):
                            cpi_data = cpi_comp.get('data', {})
                            # Identifiants FRED → composantes de l'ICR (un seul endroit, partagé avec le téléchargement)
                            from Flask.modules.economic.connectors.fred import US_CPI_COMPONENTS as _cpi_map
                            hicp_us = {}
                            for series_id, cat_name in _cpi_map.items():
                                s_obs = cpi_data.get(series_id, {}).get('observations', [])
                                by_date = {o.get('date'): o.get('value') for o in s_obs
                                           if isinstance(o, dict) and o.get('value') is not None}
                                if not by_date:
                                    continue
                                latest_date = max(by_date)
                                # Même mois, un an plus tôt (pas l'observation n°11 : 11 mois)
                                prev_date = f'{int(latest_date[:4]) - 1}{latest_date[4:]}'
                                latest, yoy_ref = by_date.get(latest_date), by_date.get(prev_date)
                                if latest is not None and yoy_ref and float(yoy_ref) > 0:
                                    yoy = ((float(latest) / float(yoy_ref)) - 1) * 100
                                    hicp_us[cat_name] = round(100 + yoy, 1)

                            if len(hicp_us) >= 4:
                                # CP00 = moyenne pondérée des sous-indices (shelter 40%, food 13%, energy 7%, transport 9%, health 7%, etc.)
                                _weights = {'housing': 0.40, 'food': 0.13, 'energy': 0.07, 'transport': 0.09,
                                            'health': 0.07, 'digital': 0.06, 'misc': 0.18}
                                _w = sum(w for k, w in _weights.items() if k in hicp_us)
                                cp00 = sum(hicp_us[k] * w for k, w in _weights.items() if k in hicp_us) / _w
                                hicp_us['CP00'] = round(cp00, 1)
                                icr_data['eurostat_hicp'] = hicp_us
                                icr_data['official_cpi'] = hicp_us['CP00']
                                icr_data['sources']['hicp'] = 'FRED CPI (12 mois)'
                                logger.info("[ICR] FRED CPI US (réel): %d sous-indices, CP00=%.1f",
                                            len(hicp_us) - 1, hicp_us['CP00'])
                    except Exception as e:
                        logger.debug("[ICR] FRED CPI components US: %s", e)

                # ── Calcul ICR ───────────────────────────────────────
                result = icr.detect(icr_data, country=country)

                # Stocker en Redis
                redis_set(f'economic:icr:{country}:signals', result, 50400)
                all_results[country] = result

                logger.info("[ICR] %s: ICR=%s, IPC=%s, divergence=%s, level=%s, %d/7 composantes",
                            country, result['icr_index'], result['official_cpi'],
                            result['divergence'], result['level'], result['components_available'])

                # ── P8 : profils de ménage et taux d'effort par quintile de revenu ──────
                # Profils : poids de l'enquête HBS par type de ménage (FR, DE) ; taux d'effort : enquête revalorisée par
                # l'IPCH et rapportée aux revenus EU-SILC, en intervalle (décisions du 17/10/2026). Les tranches
                # « SMIC / médian / supérieur » et leurs coefficients de prix, sans source, sont supprimés.
                try:
                    from Flask.modules.economic.real_cost_index import HOUSEHOLD_PROFILES
                    from Flask.modules.economic import household_budget
                    raw_components = {k: v['index'] for k, v in result['components'].items()}
                    official_cpi = result.get('official_cpi')

                    for prof_key in HOUSEHOLD_PROFILES:
                        prof_result = icr.detect_profile(raw_components, prof_key,
                                                         country=country, official_cpi=official_cpi)
                        redis_set(f'economic:icr:{country}:profiles:{prof_key}', prof_result, 50400)

                    if country in household_budget.READINGS:
                        levels = redis_get(f'eurostat:hicp:{country.lower()}:levels:v1')
                        if not isinstance(levels, dict) or not levels:
                            import requests
                            resp = requests.get(household_budget.index_levels_url(country), timeout=30)
                            levels = household_budget.parse_index_levels(resp.json(), country) \
                                if resp.status_code == 200 else {}
                            if levels:
                                redis_set(f'eurostat:hicp:{country.lower()}:levels:v1', levels, 43200)
                            else:
                                logger.warning("[ICR] %s : niveaux IPCH des postes contraints indisponibles (HTTP %s)",
                                               country, resp.status_code)
                        effort = household_budget.effort_by_quintile(country, levels or {})
                    elif country == 'US':
                        # Enquête du BLS (référence figée) revalorisée par l'IPC-U et les salaires (API du BLS)
                        levels, levels_error = redis_get('bls:cpi:us:levels:v1'), None
                        window = household_budget.us_levels_window()
                        if (not isinstance(levels, dict) or not levels) and window:
                            from Flask.modules.economic.connectors import bls
                            got = bls.fetch_api(household_budget.US_LEVEL_SERIES, *window)
                            if got['success']:
                                levels = bls.monthly_levels(got['series'])
                                redis_set('bls:cpi:us:levels:v1', levels, 43200)
                            else:
                                levels, levels_error = None, got['error']
                                logger.warning("[ICR] US : niveaux de prix du BLS indisponibles (%s)", got['error'])
                        effort = household_budget.effort_us(levels=levels, levels_error=levels_error)
                    else:
                        effort = household_budget.effort_by_quintile(country, {})
                    effort['computed_at'] = datetime.utcnow().isoformat()
                    redis_set(f'economic:icr:{country}:effort:quintiles', effort, 50400)
                    logger.info("[ICR] %s P8 : %d profils, taux d'effort %s", country, len(HOUSEHOLD_PROFILES),
                                effort.get('status'))
                except Exception as e8:
                    logger.warning("[ICR] %s P8 profils/effort: %s", country, e8)

            except Exception as e:
                logger.warning("[ICR] Erreur pays %s: %s", country, e)

        # ── Historique (90 jours) ────────────────────────────────────
        for country, result in all_results.items():
            today = datetime.utcnow().strftime('%Y-%m-%d')
            history = redis_get(f'economic:icr:{country}:history') or []
            history = [h for h in history if h.get('date') != today]
            history.append({
                'date': today,
                'icr_index': result['icr_index'],
                'official_cpi': result['official_cpi'],
                'divergence': result['divergence'],
                'engel': result['engel_coefficient'],
                'level': result['level'],
                'confidence': result['confidence'],
            })
            history = history[-90:]
            redis_set(f'economic:icr:{country}:history', history, 604800)

        # ── Indice OCDE (moyenne pondérée des pays dispo) ────────────
        if all_results:
            # Pays mesurés seulement (avant : les 100,0 sans composante entraient dans la moyenne ; depuis qu'ils
            # valent None, la moyenne levait une erreur)
            measured = {c: r for c, r in all_results.items() if r.get('icr_index') is not None}
            icr_values = [r['icr_index'] for r in measured.values()]
            cpi_values = [r['official_cpi'] for r in measured.values() if r.get('official_cpi') is not None]
            oecd_icr = round(sum(icr_values) / len(icr_values), 1) if icr_values else None
            oecd_cpi = round(sum(cpi_values) / len(cpi_values), 1) if cpi_values else None
            oecd = {
                'icr_index': oecd_icr,
                'official_cpi': oecd_cpi,
                'divergence': round(oecd_icr - oecd_cpi, 1) if None not in (oecd_icr, oecd_cpi) else None,
                'countries': list(measured.keys()),
                'computed_at': datetime.utcnow().isoformat(),
            }
            redis_set('economic:icr:OECD:signals', oecd, 50400)

        ret = {
            'success': True,
            'countries': list(all_results.keys()),
        }
        for c, r in all_results.items():
            ret[f'{c.lower()}_icr'] = r.get('icr_index')
            ret[f'{c.lower()}_level'] = r.get('level')
        return ret

    except Exception as e:
        logger.error("[CELERY] Erreur precompute_real_cost_index: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


# ============================================================================
# ANALYSE TECHNIQUE — pré-calcul pour RAG / Oracle / Investo
# ============================================================================

# Base historique de l'analyse technique : analysée en plus des actifs du registre du Trade-Bot, sans priorité sur eux
# (une base résiliente parmi les autres tickers, pas une liste de trading)
_TA_SYMBOLS = [
    ('^GSPC', 'S&P 500'),
    ('^DJI', 'Dow Jones'),
    ('^IXIC', 'NASDAQ'),
    ('^FCHI', 'CAC 40'),
    ('^GDAXI', 'DAX'),
    ('^FTSE', 'FTSE 100'),
    ('^N225', 'Nikkei 225'),
    ('^HSI', 'Hang Seng'),
    ('GC=F', 'Or'),
    ('SI=F', 'Argent'),
    ('CL=F', 'WTI'),
    ('BZ=F', 'Brent'),
    ('NG=F', 'Gaz naturel'),
    ('HG=F', 'Cuivre'),
    ('ZW=F', 'Ble'),
    ('ZC=F', 'Mais'),
    ('ZS=F', 'Soja'),
    ('CC=F', 'Cacao'),
    ('KC=F', 'Cafe'),
    ('BTC-USD', 'Bitcoin'),
    ('ETH-USD', 'Ethereum'),
    ('SOL-USD', 'Solana'),
    ('EURUSD=X', 'EUR/USD'),
    ('EURJPY=X', 'EUR/JPY'),
    ('DX-Y.NYB', 'Dollar Index'),
    ('SOXX', 'Semiconducteurs ETF'),
    ('NVDA', 'Nvidia'),
    ('TSM', 'TSMC'),
    ('URA', 'Uranium ETF'),
    ('LIT', 'Lithium ETF'),
    ('REMX', 'Terres Rares ETF'),
]
# Indices asiatiques via AKShare (données chinoises fiables)
_TA_AKSHARE_SYMBOLS = [
    ('sh000001', 'Shanghai Composite'),
    ('sh000300', 'CSI 300'),
    ('sz399001', 'Shenzhen Component'),
    ('sz399006', 'ChiNext'),
]


@celery_app.task(name='Flask.tasks.scheduled_tasks.precompute_technical_analysis',
                 soft_time_limit=300, time_limit=600)
@_task_dedup(lock_ttl=600)
def precompute_technical_analysis():
    """Analyse technique de tous les actifs du registre du Trade-Bot, calculée sur l'archive des prix → Redis ta:summary.

    Lue par les deux moteurs du Trade-Bot (couche tactique), les rapports et l'Oracle (RemoteContextBuilder). Aucun
    appel au fournisseur : l'archive (`prices:yfinance`) suit déjà le registre. Voir Flask/modules/archive/technical.py
    (constat et principes du 31/10/2026)."""
    try:
        from Flask.modules.archive import technical as T
        from Flask.modules.archive.store import PgArchiveStore
        from Flask.modules.economic.technical_analysis import TechnicalAnalyzer
        from Flask.modules.tradebot.config import get_tracked_assets
        try:
            tracked = get_tracked_assets()
        except Exception as e:
            logger.warning("[TA] registre du Trade-Bot illisible : %s", e)
            tracked = {}
        symbols = T.universe(tracked, list(_TA_SYMBOLS) + list(_TA_AKSHARE_SYMBOLS))
        summary = T.build_summary(PgArchiveStore(), symbols, TechnicalAnalyzer())
        if not summary['assets']:
            # Rien d'analysé : l'ancienne clé s'éteint d'elle-même plutôt que d'être remplacée par un résumé vide
            logger.warning("[TA] aucune analyse (%d symboles) : %s", len(symbols),
                           list(summary['missing'].items())[:5])
            return {'success': False, 'error': 'aucune analyse', 'missing': len(summary['missing'])}
        redis_set(T.REDIS_KEY, summary, T.REDIS_TTL)
        logger.info("[OK] [CELERY] Analyse technique (archive) : %d/%d symboles → Redis ta:summary (%d sans analyse,"
                    " %d au-delà du plafond)", summary['count'], len(symbols), len(summary['missing']), summary['capped'])
        return {'success': True, 'analyzed': summary['count'], 'missing': len(summary['missing']),
                'capped': summary['capped']}
    except Exception as e:
        logger.error("[CELERY] Erreur precompute_technical_analysis: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# Phase V — Promotion correlations OMEGA stables → regles apprises Archiviste
# ══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.promote_omega_correlations',
                 time_limit=600, soft_time_limit=540)
def promote_omega_correlations():
    """Promeut les correlations OMEGA stables en chaines causales Archiviste.

    Correlations vues >= 3 fois avec |rho| >= 0.70 deviennent des regles apprises
    (source_type='discovered') dans la base documentaire Archiviste.
    """
    try:
        from Flask.lib.omega_resonance import promote_stable_correlations
        result = promote_stable_correlations()
        logger.info("[OK] [CELERY] promote_omega_correlations: %s", result)
        return result
    except Exception as e:
        logger.error("[CELERY] Erreur promote_omega_correlations: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# BOJ — Bank of Japan snapshot (taux directeur, TANKAN, forex, PPI, BoP, M2)
# ══════════════════════════════════════════════════════════════════════════════

@celery_app.task(name='Flask.tasks.scheduled_tasks.boj_snapshot',
                 soft_time_limit=180, time_limit=240)
@_task_dedup(lock_ttl=600)
def boj_snapshot():
    """Collecte le snapshot BOJ complet et stocke dans Redis.

    Indicateurs : policy rate, call rate, USD/JPY, NEER/REER, PPI, TANKAN,
    balance des paiements, masse monetaire M2/M3.
    Utilise par : carry_trade (boj_rate), OMEGA (TANKAN), Maslow (JP future),
    widgets International.
    """
    try:
        from Flask.modules.economic.connectors.boj import BOJConnector
        boj = BOJConnector()

        # 1. Snapshot rapide (policy rate, USD/JPY, call rate, NEER/REER, PPI, TANKAN)
        snapshot = boj.get_japan_snapshot()
        if snapshot and snapshot.get('indicators'):
            redis_set('economic:boj:snapshot', snapshot, 86400)
            logger.info("[OK] [BOJ] Snapshot: %d indicateurs", len(snapshot['indicators']))
        else:
            logger.warning("[BOJ] Snapshot vide")

        # 2. TANKAN detaille (pour OMEGA signal emotionnel)
        tankan = boj.get_tankan(quarters_back=8)
        if tankan and tankan.get('success'):
            redis_set('economic:boj:tankan', tankan, 86400)

        # 3. Balance des paiements (pour Maslow/Trade-Bot)
        bop = boj.get_balance_of_payments(months_back=12)
        if bop and bop.get('success'):
            redis_set('economic:boj:bop', bop, 86400)

        # 4. Masse monetaire (pour correlations macro)
        ms = boj.get_money_stock(months_back=12)
        if ms and ms.get('success'):
            redis_set('economic:boj:money_stock', ms, 86400)

        # 5. PPI detaille (pour inflation/trade flows)
        ppi = boj.get_ppi(months_back=12)
        if ppi and ppi.get('success'):
            redis_set('economic:boj:ppi', ppi, 86400)

        return {
            'success': True,
            'indicators': len(snapshot.get('indicators', {})) if snapshot else 0,
            'tankan': bool(tankan and tankan.get('success')),
            'bop': bool(bop and bop.get('success')),
        }

    except Exception as e:
        logger.error("[CELERY] Erreur boj_snapshot: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}
