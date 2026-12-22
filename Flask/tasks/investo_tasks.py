"""
Taches Celery — Investo-meter
Pre-calcul periodique des caches Redis (countries, assets, alerts, heatmap, signals, sectors).
"""

import logging
import time

from celery.exceptions import SoftTimeLimitExceeded

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# investo:history:* : les runs Beat (07:17, 11:17, 15:17, 19:17) laissent un trou
# de 12 h la nuit ; 16 h de TTL evitent des sparklines vides jusqu'au matin.
HISTORY_TTL = 16 * 3600


def _get_app():
    """Cree/recupere l'app Flask — utilise le cache partage."""
    from Flask.tasks.task_utils import _get_app as _shared_get_app
    return _shared_get_app()


def _get_service():
    """Recupere le InvestoMeterService depuis le contexte Flask."""
    app = _get_app()
    svc = app.config.get('investo_meter_service')
    if not svc:
        raise RuntimeError("investo_meter_service non disponible dans app.config")
    return svc


@celery_app.task(name='geopol.investo.precompute_board',
                 bind=True, max_retries=1, time_limit=1200,
                 soft_time_limit=1140)
def precompute_board(self):
    """Pre-calcule toutes les donnees du Board et les met en cache Redis.
    Appele toutes les heures par Beat — remplace le chargement paresseux."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()

            # Recalcul force puis ecrasement : les anciennes valeurs restent servies
            # pendant le calcul (et si celui-ci echoue) au lieu d'un site vide.

            # 1. Countries (appels security_analytics)
            countries = svc.get_countries(force=True)
            logger.info("[INVESTO] Precompute countries: %d pays", len(countries))

            # 2. Heatmap (depend des countries)
            svc.get_heatmap(force=True)

            # 3. Assets (appels yFinance + crypto)
            assets = svc.get_assets(force=True)
            logger.info("[INVESTO] Precompute assets: %d actifs", len(assets))

            # 4. Alerts (GDELT/RSS)
            alerts = svc._fetch_alerts()
            svc._redis_write('investo:alerts', alerts, ttl=10800)
            # Date du calcul : sans elle, une source périmée paraît fraîche et un cache vide n'est pas « en calcul » (audit alertes)
            from datetime import datetime
            svc._redis_write('investo:alerts:meta', {'computed_at': datetime.utcnow().isoformat() + 'Z', 'count': len(alerts)}, ttl=10800)
            logger.info("[INVESTO] Precompute alerts: %d alertes", len(alerts))

            # 5. Weak signals (DB articles)
            signals = svc.get_weak_signals(force=True)
            logger.info("[INVESTO] Precompute signals: %d signaux", len(signals))

            # 6. Risk history
            svc.get_risk_history(force=True)

            # 6b. Taux de change vers l'EUR (valorisation du portefeuille)
            try:
                fx = svc.get_fx_rates(force=True)
                logger.info("[INVESTO] Precompute FX: %d devises (%d fraiches)",
                            len(fx.get('rates', {})), fx.get('fresh', 0))
            except SoftTimeLimitExceeded:
                raise
            except Exception as e:
                logger.warning("[INVESTO] Precompute FX: %s", e)

            # 7. Fiches secteur, enchainees sur un cache chaud (auparavant a :25 fixe,
            #    parfois avant la fin du board et donc sur les donnees de l'heure precedente)
            precompute_sectors.apply_async(countdown=5)

            return {
                'countries': len(countries),
                'assets': len(assets),
                'alerts': len(alerts),
                'signals': len(signals),
            }
    except Exception as e:
        logger.error("[INVESTO] precompute_board erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.investo.precompute_facteur_z',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def precompute_facteur_z(self):
    """Pre-calcule le Facteur Z (dissonance RSS/Social par secteur).
    Appele toutes les 2h par Beat."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            # force=True : sans lui, un run sur deux relisait le cache (TTL 3 h,
            # Beat 2 h) et l'historique recevait deux fois la meme valeur
            data = svc.get_facteur_z(force=True)
            divergences = sum(1 for d in data if d.get('diverge'))

            # Alimenter investo:facteur_z:history (ring buffer 48 entrées ~4 jours)
            # pour le trend dans Cascade Index — uniquement avec des mesures reelles :
            # un repli (z=None partout) ajoutait un faux avg_z = 0
            z_vals = [abs(float(s['z'])) for s in data
                      if isinstance(s, dict) and isinstance(s.get('z'), (int, float))]
            avg_z = sum(z_vals) / len(z_vals) if z_vals else None
            if svc._redis and avg_z is not None:
                import json
                hist_raw = svc._redis.get('investo:facteur_z:history')
                hist = json.loads(hist_raw) if hist_raw else []
                from datetime import datetime
                # z de chaque secteur mesuré : la variation sur 24 h par secteur est une cause d'accélération de
                # l'inertie du Trade-Bot (v2.2) et un déclencheur des scénarios de théorie des jeux
                sectors = {s['id']: round(float(s['z']), 3) for s in data
                           if isinstance(s, dict) and s.get('id') and isinstance(s.get('z'), (int, float))}
                hist.append({'avg_z': round(avg_z, 3), 'sectors': sectors, 'ts': datetime.utcnow().isoformat()})
                hist = hist[-48:]  # garder 48 entrées max (~4j à 2h d'intervalle)
                svc._redis.setex('investo:facteur_z:history', 86400 * 5, json.dumps(hist))

            # Tier-3 : archiver pour OMEGA (cle distincte pour ne pas ecraser le cache)
            try:
                from Flask.utils.redis_cache import persist_indicator
                if avg_z is not None:
                    persist_indicator('investo_facteur_z', {
                        'sectors': len(data), 'divergences': divergences,
                        'avg_z': round(avg_z, 3),
                    }, redis_key='ts:investo_facteur_z', ttl=86400)
            except Exception:
                pass

            logger.info("[INVESTO] Precompute facteur_z: %d secteurs, %d divergences",
                        len(data), divergences)
            return {'sectors': len(data), 'divergences': divergences}
    except Exception as e:
        logger.error("[INVESTO] precompute_facteur_z erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.investo.precompute_macro_pulse',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def precompute_macro_pulse(self):
    """Pre-calcule les indicateurs Macro Pulse (FRED + yFinance + Fear&Greed).
    Appele toutes les 2h par Beat."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            # Recalcul force puis ecrasement : l'ancienne valeur reste servie
            # pendant le calcul et en cas d'echec (plus de « warming » a chaque run)
            data = svc.get_macro_pulse(force=True)
            logger.info("[INVESTO] Precompute macro_pulse: %d indicateurs", len(data))
            return {'indicators': len(data)}
    except Exception as e:
        logger.error("[INVESTO] precompute_macro_pulse erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.investo.precompute_sectors',
                 bind=True, max_retries=1, time_limit=900,
                 soft_time_limit=840)
def precompute_sectors(self):
    """Pre-calcule les fiches secteur (tous les secteurs de SECTORS).
    Enchainee par precompute_board pour profiter du cache chaud."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            from Flask.modules.investo_meter.service import SECTORS
            results = {}
            for sid in [s['id'] for s in SECTORS]:
                try:
                    data = svc.get_sector_detail(sid, force=True)
                    results[sid] = len(data.get('assets', [])) if data else 0
                except SoftTimeLimitExceeded:
                    raise
                except Exception as e:
                    logger.warning("[INVESTO] Precompute sector %s: %s", sid, e)
                    results[sid] = -1

            logger.info("[INVESTO] Precompute sectors: %s", results)
            return results
    except Exception as e:
        logger.error("[INVESTO] precompute_sectors erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.investo.precompute_sector_intel',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def precompute_sector_intel(self):
    """Pre-calcule le sentiment sectoriel + signaux emergents.
    Appele toutes les 2h par Beat."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            # Recalcul force puis ecrasement (plus de suppression prealable)
            sentiment = svc.get_sector_sentiment(force=True)
            signals = svc.get_emerging_signals(force=True)

            logger.info("[INVESTO] Precompute sector_intel: %d secteurs, %d signaux",
                        len(sentiment), len(signals))
            return {'sectors': len(sentiment), 'signals': len(signals)}
    except Exception as e:
        logger.error("[INVESTO] precompute_sector_intel erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=120)


@celery_app.task(name='geopol.investo.precompute_history',
                 bind=True, max_retries=1, time_limit=900,
                 soft_time_limit=840)
def precompute_history(self):
    """Pre-calcule l'historique de prix 3 mois pour chaque actif.
    Stocke dans Redis investo:history:<ticker> (TTL 16h, couvre la nuit).
    Enrichit ensuite le cache assets avec spark et chg7d."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            deadline = time.monotonic() + 780  # marge avant soft_time_limit (840 s)

            # Charger les tickers depuis le registre dynamique (y compris non classes :
            # ils n'avaient jamais de sparkline)
            tickers_list = []
            try:
                from Flask.modules.economic.services.ticker_registry import get_active_tickers
                registry = get_active_tickers(max_age_days=90)
                tickers_list = [e['ticker'] for e in registry]
            except Exception as e:
                logger.warning("[INVESTO] precompute_history: registre indisponible: %s", e)
            # Fallback si registre vide
            if not tickers_list:
                tickers_list = [
                    'BZ=F', 'NG=F', 'URA', 'HG=F', 'AA', 'REMX',
                    'SOXX', 'ITA', 'ZW=F', 'ZC=F', 'GC=F', 'SI=F', 'LMT',
                    'XLV', 'PFE', 'JNJ',
                ]
            ok_count = 0
            done = 0
            for ticker in tickers_list:
                # Budget temps : garder de quoi enrichir le cache assets a la fin
                if time.monotonic() > deadline:
                    logger.warning("[INVESTO] precompute_history: budget atteint (%d/%d)",
                                   done, len(tickers_list))
                    break
                done += 1
                try:
                    history = svc._fetch_price_history(ticker)
                    if history and len(history) > 5:
                        svc._redis_write(f'investo:history:{ticker}', history, ttl=HISTORY_TTL)
                        ok_count += 1
                        logger.debug("[INVESTO] History %s: %d points", ticker, len(history))
                    else:
                        logger.debug("[INVESTO] History %s: vide", ticker)
                    time.sleep(2)  # rate limit yFinance
                except SoftTimeLimitExceeded:
                    raise
                except Exception as e:
                    logger.warning("[INVESTO] History %s erreur: %s", ticker, e)

            # Enrichir le cache assets:all avec spark + chg7d
            svc._enrich_assets_with_history()

            logger.info("[INVESTO] Precompute history: %d/%d actifs OK",
                        ok_count, len(tickers_list))
            return {'ok': ok_count, 'total': len(tickers_list)}
    except Exception as e:
        logger.error("[INVESTO] precompute_history erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=180)


@celery_app.task(name='geopol.investo.precompute_insight',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def precompute_insight(self):
    """Pre-genere l'insight IA quotidien via LLM (cache Redis 6h).
    Decouple du precompute_board pour ne jamais bloquer les visiteurs."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            # force=True : sans lui, get_daily_insight relisait le cache et la tache
            # le reecrivait avec un TTL neuf — l'insight pouvait rester fige des jours.
            # Le service n'ecrase le cache qu'en cas de generation reussie : si le LLM
            # echoue, l'ancien insight reste visible.
            insight = svc.get_daily_insight(force=True)
            text_len = len(insight.get('text', '')) if insight else 0
            if insight and insight.get('model') != 'fallback':
                logger.info("[INVESTO] Insight pre-genere: %d chars, model=%s",
                            text_len, insight.get('model', '?'))
            else:
                logger.warning("[INVESTO] Insight fallback, cache non ecrase")
            return {'success': True, 'chars': text_len}
    except Exception as e:
        logger.error("[INVESTO] precompute_insight erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=300)


# Limites : un appel LLM peut durer 160 s (remote_llm_service.TIMEOUT), et une
# relance est faite si la langue est incorrecte. 100 s tuaient le rapport en silence.
@celery_app.task(name='geopol.investo.generate_daily_report',
                 bind=True, max_retries=1, time_limit=460,
                 soft_time_limit=400, queue='llm')
def generate_daily_report(self):
    """Pre-genere un briefing global quotidien (FR) pour l'historique.
    Appele 1x/jour par Beat a 07h30."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            result = svc.generate_investment_report(topic='general', lang='fr')
            if result.get('success'):
                logger.info("[INVESTO] Daily report generated: %s", result['report'].get('id'))
                return {'success': True, 'id': result['report'].get('id')}
            else:
                logger.warning("[INVESTO] Daily report failed: %s", result.get('error'))
                return {'success': False, 'error': result.get('error')}
    except Exception as e:
        logger.error("[INVESTO] generate_daily_report erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=300)


@celery_app.task(name='geopol.investo.precompute_macro_sources',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def precompute_macro_sources(self):
    """Pre-cache FMI WEO + BIS pour Investo-Meter.

    Utilise le meme redis_client que precompute_imf_bis (scheduled_tasks),
    donc les deux taches partagent le meme cache connecteur (cles imf:*/bis:*).
    Si precompute_imf_bis a deja tourne, les donnees sont en cache Redis
    et aucun appel API n'est fait (economie de quota).
    """
    try:
        app = _get_app()
        with app.app_context():
            import time
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
            countries = ['FR', 'DE', 'US', 'CN', 'RU', 'JP', 'GB', 'BR', 'AU', 'IN']
            imf_ok = 0
            bis_ok = 0

            # FMI WEO — redis_client partage le cache avec scheduled_tasks
            try:
                from Flask.modules.economic.connectors.imf_connector import IMFConnector
                imf = IMFConnector(redis_client=rc)
                for c in countries:
                    try:
                        weo = imf.get_weo_forecasts(c)
                        if weo and weo.get('gdp_growth'):
                            imf_ok += 1
                        time.sleep(0.5)
                    except Exception as e:
                        logger.debug("[INVESTO] IMF WEO %s: %s", c, e)
            except Exception as e:
                logger.warning("[INVESTO] IMF connector init: %s", e)

            # BIS — redis_client partage le cache avec scheduled_tasks
            try:
                from Flask.modules.economic.connectors.bis_connector import BISConnector
                bis = BISConnector(redis_client=rc)
                for c in countries:
                    try:
                        macro = bis.get_country_macro_bis(c)
                        if macro:
                            bis_ok += 1
                        time.sleep(0.5)
                    except Exception as e:
                        logger.debug("[INVESTO] BIS %s: %s", c, e)
            except Exception as e:
                logger.warning("[INVESTO] BIS connector init: %s", e)

            logger.info("[INVESTO] Precompute macro sources: IMF %d/%d, BIS %d/%d pays",
                        imf_ok, len(countries), bis_ok, len(countries))
            return {'imf_ok': imf_ok, 'bis_ok': bis_ok, 'countries': len(countries)}
    except Exception as e:
        logger.error("[INVESTO] precompute_macro_sources erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=300)


@celery_app.task(name='geopol.investo.prehydrate_caches',
                 bind=True, max_retries=1, time_limit=900,
                 soft_time_limit=840)
def prehydrate_caches(self):
    """Pre-hydrate les caches lents pour ameliorer la reactivite UI.

    1. Prix yFinance pour tickers sans cache (evite isLoading sur la watchlist)
    2. Relations Wikidata pour tickers sans cache (evite 8-10s au premier clic supply-chain)

    Tourne 2x/jour via Beat — ne bloque pas les visiteurs."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            deadline = time.monotonic() + 780  # marge avant soft_time_limit (840 s)

            # Charger les tickers du registre
            tickers = []
            try:
                from Flask.modules.economic.services.ticker_registry import get_active_tickers
                registry = get_active_tickers(max_age_days=90)
                tickers = [e['ticker'] for e in registry]
            except Exception as e:
                logger.warning("[INVESTO] prehydrate: registre indisponible: %s", e)
                return {'error': str(e)}

            if not tickers:
                return {'skipped': 'registre vide'}

            # ── 1. Prix yFinance : hydrater les tickers sans cache ──
            price_ok, price_skip = 0, 0
            yf = svc._get_yfinance()
            if yf:
                from Flask.modules.economic.services.ticker_registry import yf_price_cache_key
                for tk in tickers:
                    # Cle reellement ecrite par le connecteur (hachee par cache_manager) :
                    # 'yfinance_any_<tk>' n'existait jamais, chaque run refetchait tout
                    ttl = svc._redis.ttl(yf_price_cache_key(tk)) if svc._redis else -2
                    if ttl and ttl > 600:
                        price_skip += 1
                        continue
                    if time.monotonic() > deadline:
                        break
                    try:
                        data = yf.get_any_symbol_price(tk)
                        if data.get('success') and data.get('current_price'):
                            price_ok += 1
                        time.sleep(1.5)  # rate limit yFinance
                    except SoftTimeLimitExceeded:
                        raise
                    except Exception as e:
                        logger.debug("[INVESTO] prehydrate price %s: %s", tk, e)

            # ── 2. Wikidata : hydrater les tickers sans cache ──
            wiki_ok, wiki_skip = 0, 0
            for tk in tickers:
                wiki_cache = svc._redis_read(f'investo:wikidata:{tk}')
                if wiki_cache is not None:
                    wiki_skip += 1
                    continue
                if time.monotonic() > deadline:
                    break
                try:
                    relations = svc._fetch_wikidata_relations(tk)
                    if relations:
                        wiki_ok += 1
                    time.sleep(2)  # rate limit Wikidata API
                except SoftTimeLimitExceeded:
                    raise
                except Exception as e:
                    logger.debug("[INVESTO] prehydrate wiki %s: %s", tk, e)

            logger.info("[INVESTO] Prehydrate: prix %d new/%d cached, wiki %d new/%d cached (total %d tickers)",
                        price_ok, price_skip, wiki_ok, wiki_skip, len(tickers))
            return {
                'tickers': len(tickers),
                'price_new': price_ok, 'price_cached': price_skip,
                'wiki_new': wiki_ok, 'wiki_cached': wiki_skip,
            }
    except Exception as e:
        logger.error("[INVESTO] prehydrate_caches erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=300)


@celery_app.task(name='geopol.investo.snapshot_risk_daily',
                 bind=True, max_retries=1, time_limit=600,
                 soft_time_limit=540)
def snapshot_risk_daily(self):
    """Stocke un snapshot quotidien du risk index moyen.
    Appele 1x/jour par Beat a 06h00 — accumule dans Redis (max 180 jours)."""
    try:
        app = _get_app()
        with app.app_context():
            svc = _get_service()
            snapshots = svc.snapshot_risk_daily()
            logger.info("[INVESTO] Risk snapshot: %d jours accumules", len(snapshots))
            return {'days': len(snapshots)}
    except Exception as e:
        logger.error("[INVESTO] snapshot_risk_daily erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=300)


@celery_app.task(name='geopol.investo.precompute_conflict_index',
                 bind=True, max_retries=1, time_limit=1800,
                 soft_time_limit=1740)
def precompute_conflict_index(self):
    """Indice de conflit par pays (ACLED, UCDP/PRIO, Banque mondiale WGI), 1x/jour avant
    le board : composante « conflits » du risque pays et de sa decomposition.
    ACLED publie chaque semaine, l'UCDP et la Banque mondiale chaque annee ; une source
    en panne reprend la valeur de la veille."""
    try:
        app = _get_app()
        with app.app_context():
            import requests
            from Flask.modules.investo_meter import conflict_index as ci
            from Flask.modules.investo_meter.service import COUNTRIES
            from Flask.modules.geopolitical.signals_routes import _get_acled_hdx

            svc = _get_service()
            session = requests.Session()
            session.headers['User-Agent'] = 'GEOPOL-Analytics/1.0'
            codes = [c['code'] for c in COUNTRIES]
            codes += [c for c in ci.HOTSPOT_CODES if c not in codes]     # points chauds d'OMEGA
            # Séries ACLED par HDX HAPI, fichiers HDX en repli (addendum 79)
            from Flask.security_governance.acled_hapi_connector import monthly_source
            index = ci.build_index(codes, monthly_source(_get_acled_hdx()), session,
                                   previous=svc._redis_read(ci.REDIS_KEY))
            svc._redis_write(ci.REDIS_KEY, index, ttl=ci.REDIS_TTL)       # écrit investo:conflict_index
            logger.info("[INVESTO] Indice de conflit : %d pays, mois de reference %s, sources %s",
                        len(index['countries']), index['reference_month'],
                        {k: v.get('status') for k, v in index['sources'].items()})
            return {'countries': len(index['countries']), 'reference_month': index['reference_month']}
    except SoftTimeLimitExceeded:
        logger.warning("[INVESTO] precompute_conflict_index : limite de temps atteinte")
        return {'error': 'soft_time_limit'}
    except Exception as e:
        logger.error("[INVESTO] precompute_conflict_index erreur: %s", e, exc_info=True)
        raise self.retry(exc=e, countdown=600)
