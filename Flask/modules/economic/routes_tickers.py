"""
API Explorateur de Tickers.
Blueprint api_tickers, prefix /economic/api/tickers
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
from Flask.utils.access import is_superadmin, superadmin_required
import logging
import re

logger = logging.getLogger(__name__)

# Symboles yFinance : AAPL, BRK-B, MC.PA, BZ=F, EURUSD=X, ^GSPC, 600111.SS
TICKER_RE = re.compile(r'^[A-Z0-9^][A-Z0-9.=\-^]{0,14}$')
REGISTER_LIMIT_PER_HOUR = 20
YAHOO_SEARCH_PER_HOUR = 120     # recherches d'un visiteur qui peuvent interroger Yahoo (frappes comprises)


def _yahoo_search(q, limit):
    """Recherche Yahoo d'un visiteur, sous plafond horaire par adresse (le budget du jour, lui, est global)."""
    from Flask.utils.rate_limit import client_ip, hit
    from Flask.modules.economic.services import yahoo_search
    if not is_superadmin() and not hit('ticker_search_yahoo', client_ip(), YAHOO_SEARCH_PER_HOUR, 3600):
        return {'success': False, 'reason': 'trop de recherches, réessayez plus tard', 'results': []}
    return yahoo_search.search(q, limit=limit)


def _clean_ticker(value):
    """Ticker normalise ou None (type ou format invalide)."""
    if not isinstance(value, str):
        return None
    ticker = value.strip().upper()
    return ticker if TICKER_RE.match(ticker) else None


def create_tickers_blueprint(ctx: AppContext) -> Blueprint:
    """Factory pour le blueprint tickers."""
    bp = Blueprint('api_tickers', __name__, url_prefix='/economic/api/tickers')

    @bp.route('/search')
    def search_tickers():
        """GET /economic/api/tickers/search?q=NVDA&limit=20"""
        q = request.args.get('q', '').strip()[:64]
        try:
            limit = max(1, min(int(request.args.get('limit', 20)), 50))
        except (TypeError, ValueError):
            limit = 20

        if len(q) < 1:
            return jsonify({'results': [], 'query': q})

        try:
            from Flask.modules.economic.services.ticker_catalogue import search, catalogue_size, catalogue_info
            results = search(q, limit=limit)
            yahoo = None
            # Seconde source, quand le catalogue de la SEC n'a pas ce ticker exact (décision de l'auteur du 28/11/2026,
            # addendum 121) : Yahoo, pour les places étrangères et les introductions que la SEC ne porte pas encore.
            # Ordre de pertinence de Yahoo ; un ticker des deux sources garde sa fiche SEC
            if len(q) >= 2 and not any(r['ticker'] == q.upper() for r in results):
                yahoo = _yahoo_search(q, limit)
                if yahoo.get('success'):
                    sec = {r['ticker']: r for r in results}
                    merged = [sec.pop(r['ticker'], r) for r in yahoo['results']]
                    results = (merged + list(sec.values()))[:limit]
            # Date du catalogue avec la réponse : un ticker introduit en bourse après elle n'y est pas
            return jsonify({
                'results': results,
                'query': q,
                'total_catalogue': catalogue_size(),
                'catalogue': catalogue_info(),
                'yahoo': {k: v for k, v in yahoo.items() if k != 'results'} if yahoo else None,
            })
        except Exception as e:
            logger.error(f"[TICKERS] Erreur recherche '{q}': {e}")
            return jsonify({'error': 'Erreur interne'}), 500

    @bp.route('/register', methods=['POST'])
    def register_ticker():
        """POST /economic/api/tickers/register  body: {ticker, name?}

        Ouvert a tous (ajout d'un ticker du catalogue a la watchlist), mais :
        format valide, 20 inscriptions/heure/IP, et classification manuelle
        (sector, asset_class, inertia_layer, country_expo) reservee au
        super-admin — une classification 'manual' n'est jamais recalculee.
        """
        from Flask.utils.rate_limit import client_ip, hit
        data = request.get_json(silent=True) or {}
        ticker = _clean_ticker(data.get('ticker'))
        if not ticker:
            return jsonify({'success': False, 'error': 'Ticker invalide'}), 400
        if not is_superadmin() and not hit('ticker_register', client_ip(),
                                           REGISTER_LIMIT_PER_HOUR, 3600):
            return jsonify({'success': False, 'error': 'Trop de demandes, reessayez plus tard',
                            'code': 'RATE_LIMITED'}), 429

        try:
            from Flask.modules.economic.services.ticker_catalogue import get_ticker_info
            from Flask.modules.economic.services.ticker_registry import SEARCH_SOURCE, register_ticker as reg

            info = get_ticker_info(ticker)
            found, catalogue, not_candidate = info, ('SEC' if info else None), None
            if not info:
                # Seconde source : Yahoo (addendum 121). Candidat seulement sur une place du calendrier du Trade-Bot :
                # ailleurs, une décision s'exécuterait tout de suite au dernier cours lu, marché ouvert ou non
                from Flask.modules.economic.services import yahoo_search
                from Flask.modules.tradebot.market_hours import market_of
                found, failure = yahoo_search.ticker_info(ticker)
                if failure and not is_superadmin():
                    # Vérification impossible : rien n'est inscrit (une inscription 'visitor' serait définitive)
                    return jsonify({'success': False, 'code': 'CATALOGUE_UNAVAILABLE', 'reason': failure,
                                    'error': 'Vérification du ticker indisponible, réessayez plus tard'}), 503
                if found:
                    catalogue = 'Yahoo'
                    if market_of(ticker) is not None:
                        info = found
                    else:
                        not_candidate = ('place de cotation hors du calendrier du Trade-Bot ('
                                         f"{found.get('exchange_name') or found.get('exchange') or 'inconnue'})")
            raw_name = data.get('name') if isinstance(data.get('name'), str) else ''
            name = raw_name.strip()[:120] or (found['name'] if found and found.get('name') else ticker)
            # 'manual' fait entrer un ticker dans l'univers du Trade-Bot : réservé au super-administrateur. Un visiteur
            # (anonyme ou connecté) inscrit en 'visitor', source que le Trade-Bot n'évalue pas (arbitrage du 14/10/2026).
            # Une recherche du catalogue (SEC, ou Yahoo sur une place du calendrier) est une 'investo_search' : 7 jours
            # de quarantaine, puis candidate à valider par le super-administrateur (arbitrage du 15/10/2026)
            source = SEARCH_SOURCE if info else ('manual' if is_superadmin() else 'visitor')

            manual = {}
            if is_superadmin():
                from Flask.modules.investo_meter.service import SECTORS
                sector = data.get('sector')
                if sector is not None and sector not in {x['id'] for x in SECTORS}:
                    return jsonify({'success': False, 'error': 'Secteur inconnu'}), 400
                country_expo = data.get('country_expo')
                if country_expo is not None and not (
                        isinstance(country_expo, list)
                        and all(isinstance(c, str) and re.fullmatch(r'[A-Z]{2}', c) for c in country_expo)):
                    return jsonify({'success': False, 'error': 'country_expo : liste de codes ISO-2'}), 400
                manual = {
                    'sector': sector,
                    'asset_class': data.get('asset_class') if isinstance(data.get('asset_class'), str) else None,
                    'inertia_layer': data.get('inertia_layer') if isinstance(data.get('inertia_layer'), str) else None,
                    'country_expo': country_expo,
                }

            result = reg(ticker, name=name, source=source, catalogue=catalogue, **manual)
            if not result.get('success'):
                return jsonify(result), 400
            result['catalogue'] = catalogue          # SEC, Yahoo, ou None (ticker inconnu des deux)
            if not_candidate:
                result['not_candidate'] = not_candidate

            # Deja inscrit et operationnel : pas de nouveau bootstrap
            if result.get('already_registered') and result.get('status') in ('active', 'bootstrapping'):
                result['bootstrap'] = 'skipped'
                return jsonify(result)

            try:
                from Flask.celery_app import celery_app
                celery_app.send_task(
                    'Flask.tasks.ticker_tasks.bootstrap_ticker_history',
                    kwargs={'ticker': ticker, 'name': name},
                    queue='celery'
                )
                result['bootstrap'] = 'dispatched'
            except Exception as e:
                logger.warning(f"[TICKERS] Bootstrap dispatch failed: {e}")
                result['bootstrap'] = 'failed'

            # Pas d'invalidation de investo:assets:* : elle videait la watchlist de
            # tous les visiteurs jusqu'au Beat suivant. Le front hydrate le nouveau
            # ticker seul, et precompute_board l'integre au prochain passage.
            return jsonify(result)
        except Exception as e:
            logger.error(f"[TICKERS] Erreur register {ticker}: {e}")
            return jsonify({'success': False, 'error': 'Erreur interne'}), 500

    @bp.route('/unregister', methods=['DELETE'])
    @superadmin_required
    def unregister_ticker():
        """DELETE /economic/api/tickers/unregister  body: {ticker} — super-admin"""
        data = request.get_json(silent=True) or {}
        ticker = _clean_ticker(data.get('ticker'))

        if not ticker:
            return jsonify({'error': 'Ticker invalide'}), 400

        try:
            from Flask.modules.economic.services.ticker_registry import unregister_ticker as unreg
            result = unreg(ticker)
            return jsonify(result)
        except Exception as e:
            logger.error(f"[TICKERS] Erreur unregister {ticker}: {e}")
            return jsonify({'error': 'Erreur interne'}), 500

    @bp.route('/watched')
    def watched_tickers():
        """GET /economic/api/tickers/watched  — tickers actifs + prix courant"""
        try:
            from Flask.modules.economic.services.ticker_registry import (
                get_active_tickers, get_ticker_count
            )
            tickers = get_active_tickers()
            return jsonify({
                'tickers': tickers,
                'count': len(tickers),
                'total_registered': get_ticker_count(),
            })
        except Exception as e:
            logger.error(f"[TICKERS] Erreur watched: {e}")
            return jsonify({'error': 'Erreur interne'}), 500

    @bp.route('/price/<ticker>')
    def ticker_price(ticker):
        """GET /economic/api/tickers/price/AAPL  — prix depuis cache Redis"""
        ticker = ticker.upper().strip()
        try:
            from Flask.modules.economic.services.ticker_registry import _yf_price
            data = _yf_price(ticker)

            if data and isinstance(data, dict):
                return jsonify({
                    'ticker': ticker,
                    'price': data.get('current_price'),
                    'change_percent': data.get('change_percent'),
                    'trend': data.get('trend'),
                    'timestamp': data.get('timestamp'),
                    'source': 'cache',
                })

            return jsonify({
                'ticker': ticker,
                'price': None,
                'source': 'unavailable',
                'message': 'Pas de donnees en cache. Enregistrez le ticker pour declencher le bootstrap.',
            })
        except Exception as e:
            logger.error(f"[TICKERS] Erreur price {ticker}: {e}")
            return jsonify({'error': 'Erreur interne'}), 500

    @bp.route('/exposure-coverage')
    @superadmin_required
    def exposure_coverage_route():
        """GET /economic/api/tickers/exposure-coverage — part des actions, ETF et indices sans pays d'exposition connu
        (F-2 : alerte au-dela de 5 %), entrees encore marquees de l'ancien defaut ['US'], et listes a completer
        (POST /register avec country_expo)."""
        try:
            from Flask.modules.economic.services.ticker_registry import publish_exposure_coverage
            coverage = publish_exposure_coverage()
            if coverage is None:
                return jsonify({'error': 'Redis indisponible'}), 503
            return jsonify(coverage)
        except Exception as e:
            logger.error(f"[TICKERS] Couverture des expositions : {e}")
            return jsonify({'error': 'Erreur interne'}), 500

    @bp.route('/classify')
    @superadmin_required
    def classify_preview():
        """GET /economic/api/tickers/classify?ticker=AAPL — preview classification via yFinance
        (super-admin : appel yFinance .info non quote)."""
        ticker = _clean_ticker(request.args.get('ticker'))
        if not ticker:
            return jsonify({'error': 'Parametre ticker invalide'}), 400

        try:
            from Flask.modules.economic.services.ticker_classifier import classify_ticker
            # Appel yFinance .info pour classification precise (1-2s)
            yf_info = {}
            try:
                import yfinance as yf
                yf_info = yf.Ticker(ticker).info or {}
            except Exception:
                pass
            classification = classify_ticker(ticker, yf_info=yf_info)
            return jsonify({
                'ticker': ticker,
                'classification': classification,
            })
        except Exception as e:
            logger.error(f"[TICKERS] Erreur classify {ticker}: {e}")
            return jsonify({'error': 'Erreur interne'}), 500

    @bp.route('/reclassify', methods=['POST'])
    @superadmin_required
    def reclassify_ticker():
        """POST /economic/api/tickers/reclassify  body: {ticker} — super-admin
        Re-classifie un ticker deja enregistre via yFinance .info.

        Refuse un ticker non inscrit (creait des fiches orphelines), ne touche
        pas une classification manuelle, et n'ecrit rien si yFinance ne repond
        pas (une erreur ecrasait un bon secteur par 'other' / ['US'])."""
        data = request.get_json(silent=True) or {}
        ticker = _clean_ticker(data.get('ticker'))
        if not ticker:
            return jsonify({'error': 'Ticker invalide'}), 400

        try:
            import json as _json
            from Flask.modules.economic.services.ticker_classifier import classify_ticker
            from Flask.modules.economic.services.ticker_registry import ZSET_KEY, META_PREFIX
            from Flask.utils.redis_cache import redis_conn

            r = redis_conn()
            if not r:
                return jsonify({'error': 'Redis indisponible'}), 503
            if r.zscore(ZSET_KEY, ticker) is None:
                return jsonify({'error': 'Ticker non inscrit au registre'}), 404
            meta_key = f'{META_PREFIX}{ticker}'
            if r.hget(meta_key, 'classification_source') == 'manual' and not data.get('force'):
                return jsonify({'ticker': ticker, 'stored': False,
                                'error': 'Classification manuelle conservee (force=true pour remplacer)'}), 409

            yf_info = {}
            try:
                import yfinance as yf
                yf_info = yf.Ticker(ticker).info or {}
            except Exception as ye:
                logger.warning(f"[TICKERS] reclassify {ticker}: yFinance {ye}")
            if not yf_info.get('quoteType'):
                return jsonify({'ticker': ticker, 'stored': False,
                                'error': 'yFinance indisponible, classification inchangee'}), 502

            classification = classify_ticker(ticker, yf_info=yf_info)
            for field, value in classification.items():
                store_val = _json.dumps(value) if isinstance(value, list) else str(value)
                r.hset(meta_key, field, store_val)

            return jsonify({'ticker': ticker, 'classification': classification, 'stored': True})
        except Exception as e:
            logger.error(f"[TICKERS] Erreur reclassify {ticker}: {e}")
            return jsonify({'error': 'Erreur interne'}), 500

    @bp.route('/profile/<ticker>')
    def ticker_profile(ticker):
        """
        GET /economic/api/tickers/profile/AAPL
        Profil complet d'un ticker — agrege yFinance, Wikipedia, RSS, registre.
        Cache Redis 1h pour eviter les appels yFinance repetitifs.
        """
        ticker = _clean_ticker(ticker)
        if not ticker:
            return jsonify({'error': 'Ticker invalide'}), 400

        try:
            from Flask.utils.redis_cache import redis_get, redis_conn

            # ── Cache Redis (1h) ────────────────────────────────────────
            cache_key = f'ticker:profile:{ticker}'
            cached = redis_get(cache_key)
            if cached and isinstance(cached, dict):
                cached['from_cache'] = True
                return jsonify(cached)

            profile = {'ticker': ticker, 'from_cache': False}

            # ── 1. yFinance fondamentaux ─────────────────────────────────
            yf_info = {}
            try:
                import yfinance as yf
                t = yf.Ticker(ticker)
                yf_info = t.info or {}
            except Exception as ye:
                logger.warning(f"[PROFILE] yFinance error {ticker}: {ye}")

            profile['fundamentals'] = {
                'name': yf_info.get('longName') or yf_info.get('shortName', ticker),
                'sector': yf_info.get('sector', ''),
                'industry': yf_info.get('industry', ''),
                'country': yf_info.get('country', ''),
                'currency': yf_info.get('currency', ''),
                'exchange': yf_info.get('exchange', ''),
                'quote_type': yf_info.get('quoteType', ''),
                'market_cap': yf_info.get('marketCap'),
                'enterprise_value': yf_info.get('enterpriseValue'),
                'pe_ratio': yf_info.get('trailingPE'),
                'forward_pe': yf_info.get('forwardPE'),
                'peg_ratio': yf_info.get('pegRatio'),
                'price_to_book': yf_info.get('priceToBook'),
                'dividend_yield': yf_info.get('dividendYield'),
                'dividend_rate': yf_info.get('dividendRate'),
                'beta': yf_info.get('beta'),
                'fifty_two_week_high': yf_info.get('fiftyTwoWeekHigh'),
                'fifty_two_week_low': yf_info.get('fiftyTwoWeekLow'),
                'avg_volume': yf_info.get('averageVolume'),
                'description': yf_info.get('longBusinessSummary') or '',
                'website': yf_info.get('website', ''),
                'employees': yf_info.get('fullTimeEmployees'),
            }

            # ── 1b. Institutional holders (top 10) ─────────────────────────
            try:
                holders_df = t.institutional_holders
                if holders_df is not None and not holders_df.empty:
                    profile['holders'] = holders_df.head(10).to_dict('records')
                else:
                    profile['holders'] = []
            except Exception:
                profile['holders'] = []

            # ── 2. Prix courant (cache Redis — clé hashée MD5) ────────────
            from Flask.modules.economic.services.ticker_registry import _yf_price
            price_data = _yf_price(ticker)
            if price_data and isinstance(price_data, dict):
                profile['price'] = {
                    'current': price_data.get('current_price'),
                    'change_percent': price_data.get('change_percent'),
                    'trend': price_data.get('trend'),
                    'timestamp': price_data.get('timestamp'),
                }
            else:
                # Fallback : extraire le prix depuis yf_info deja fetche
                fallback_price = (
                    yf_info.get('currentPrice')
                    or yf_info.get('regularMarketPrice')
                    or yf_info.get('previousClose')
                )
                if fallback_price and isinstance(fallback_price, (int, float)):
                    prev_close = yf_info.get('previousClose') or fallback_price
                    chg_pct = round((fallback_price - prev_close) / prev_close * 100, 2) if prev_close else 0
                    profile['price'] = {
                        'current': fallback_price,
                        'change_percent': chg_pct,
                        'trend': 'up' if chg_pct > 0 else ('down' if chg_pct < 0 else 'flat'),
                        'timestamp': None,
                    }
                else:
                    profile['price'] = None

            # ── 3. Metadonnees registre ──────────────────────────────────
            from Flask.modules.economic.services.ticker_registry import META_PREFIX
            rc = redis_conn()
            if rc:
                meta = rc.hgetall(f'{META_PREFIX}{ticker}')
                if meta:
                    profile['registry'] = {
                        k.decode() if isinstance(k, bytes) else k:
                        v.decode() if isinstance(v, bytes) else v
                        for k, v in meta.items()
                    }
                else:
                    profile['registry'] = None
            else:
                profile['registry'] = None

            # ── 4. Wikipedia ─────────────────────────────────────────────
            company_name = profile['fundamentals']['name']
            if company_name and company_name != ticker:
                try:
                    from Flask.wikipedia_enricher import WikipediaEnricher
                    enricher = WikipediaEnricher()
                    wiki_result = enricher.enrich_entities(
                        {'company': [company_name]}, max_per_type=1
                    )
                    wiki_data = wiki_result.get('company', [])
                    if wiki_data:
                        w = wiki_data[0]
                        profile['wikipedia'] = {
                            'summary': w.get('summary', ''),
                            'url': w.get('wikipedia_url', ''),
                        }
                    else:
                        profile['wikipedia'] = None
                except Exception as we:
                    logger.warning(f"[PROFILE] Wikipedia error {ticker}: {we}")
                    profile['wikipedia'] = None
            else:
                profile['wikipedia'] = None

            # ── 5. Articles RSS : moteur presse Investo (mots entiers, score de
            #       pertinence, historique complet) — meme source que la fiche actif
            profile['news'] = []
            try:
                from flask import current_app
                investo = current_app.config.get('investo_meter_service')
                if investo:
                    press_data = investo.get_asset_press(ticker, company_name)
                    profile['news'] = press_data.get('articles', [])[:8]
                    profile['news_terms'] = press_data.get('terms', [])
            except Exception as re_err:
                logger.warning(f"[PROFILE] RSS/articles error {ticker}: {re_err}")

            # ── Cache le profil (1h) ─────────────────────────────────────
            if rc:
                import json as _json
                try:
                    rc.setex(cache_key, 3600, _json.dumps(profile, default=str))
                except Exception:
                    pass

            return jsonify(profile)

        except Exception as e:
            logger.error(f"[TICKERS] Erreur profile {ticker}: {e}")
            return jsonify({'error': 'Erreur interne'}), 500

    return bp
