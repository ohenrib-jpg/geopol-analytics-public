"""
Routes API pour les marchés financiers du module Économique.
Cache serveur intégré pour éviter les appels API externes répétés.
"""
from flask import Blueprint, jsonify, request
from Flask.context import AppContext
from Flask.modules.economic.sparklines import DEFAULT_SESSIONS, MAX_SESSIONS
from Flask.modules.economic.technical_analysis import TechnicalAnalyzer
import logging
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

_technical_analyzer = TechnicalAnalyzer()

logger = logging.getLogger(__name__)


def _safe(v, default=0):
    """Convertit en nombre JSON-safe : remplace None/NaN/Inf par default."""
    if v is None or v == '':
        return default
    try:
        n = float(v)
        if math.isnan(n) or math.isinf(n):
            return default
        return n
    except (TypeError, ValueError):
        return default


# Cache serveur simple { key: (data, timestamp) }
_server_cache = {}

def _cached(key, ttl_seconds, fetch_fn):
    """Cache serveur avec TTL. Retourne les données en cache si fraîches."""
    entry = _server_cache.get(key)
    now = time.time()
    if entry and (now - entry[1]) < ttl_seconds:
        return entry[0]
    try:
        data = fetch_fn()
        _server_cache[key] = (data, now)
        return data
    except Exception as e:
        # En cas d'erreur, retourner le cache périmé si disponible
        if entry:
            logger.warning(f"[CACHE] {key} erreur ({e}), retour cache périmé")
            return entry[0]
        raise

def create_markets_blueprint(ctx: AppContext) -> Blueprint:
    """Crée le blueprint pour les routes des marchés financiers."""
    api_bp = Blueprint('api_markets', __name__, url_prefix='/economic/api/markets')

    @api_bp.route('/indices')
    def get_all_indices():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.market_service:
                return jsonify({'success': False, 'error': 'Service Market non initialisé'}), 503

            ttl = 30 if force_refresh else 120  # 2 min de cache normal, 30s si force
            indices = _cached('indices_all', ttl,
                lambda: ctx.market_service.get_all_indices_with_asia(force_refresh=force_refresh, cache_only=not force_refresh))

            # Enrichir avec statut des connecteurs utilisés
            from Flask.economic.services.connector_health import get_health_monitor
            health = get_health_monitor().get_all_status()
            connector_summary = {
                name: {'available': s['available'], 'circuit_state': s['circuit_state']}
                for name, s in health.items()
            }

            return jsonify({
                'success': True,
                'data': indices,
                'count': len(indices),
                'connector_health': connector_summary
            })

        except Exception as e:
            logger.error(f"[API] Erreur indices: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/indices/<region>')
    def get_indices_by_region(region):
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.market_service:
                return jsonify({'success': False, 'error': 'Service Market non initialisé'}), 503

            indices = ctx.market_service.get_indices_by_region(region, force_refresh=force_refresh, cache_only=not force_refresh)

            return jsonify({
                'success': True,
                'region': region,
                'data': indices,
                'count': len(indices)
            })

        except Exception as e:
            logger.error(f"[API] Erreur indices région {region}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/summary')
    def get_market_summary():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.market_service:
                return jsonify({'success': False, 'error': 'Service Market non initialisé'}), 503

            summary = ctx.market_service.get_market_summary(force_refresh=force_refresh, cache_only=not force_refresh)

            return jsonify({
                'success': True,
                'data': summary
            })

        except Exception as e:
            logger.error(f"[API] Erreur summary: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/asian')
    def get_asian_indices():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.market_service:
                return jsonify({'success': False, 'error': 'Service Market non initialisé'}), 503

            indices = ctx.market_service.get_asian_indices(force_refresh=force_refresh, cache_only=not force_refresh)

            return jsonify({
                'success': True,
                'source': 'akshare',
                'data': indices,
                'count': len(indices)
            })

        except Exception as e:
            logger.error(f"[API] Erreur indices asiatiques: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/china')
    def get_china_market():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.market_service:
                return jsonify({'success': False, 'error': 'Service Market non initialisé'}), 503

            summary = ctx.market_service.get_china_market_summary(force_refresh=force_refresh)

            return jsonify({
                'success': True,
                'data': summary
            })

        except Exception as e:
            logger.error(f"[API] Erreur marché chinois: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/all-with-asia')
    def get_all_indices_with_asia():
        try:
            force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

            if not ctx.market_service:
                return jsonify({'success': False, 'error': 'Service Market non initialisé'}), 503

            indices = ctx.market_service.get_all_indices_with_asia(force_refresh=force_refresh, cache_only=not force_refresh)

            # Grouper par région
            by_region = {}
            for index in indices:
                region = index.get('region', 'Other')
                if region not in by_region:
                    by_region[region] = []
                by_region[region].append(index)

            return jsonify({
                'success': True,
                'data': indices,
                'by_region': by_region,
                'count': len(indices)
            })

        except Exception as e:
            logger.error(f"[API] Erreur indices complets: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/health')
    def get_connector_health():
        """Statut détaillé de tous les connecteurs économiques (circuit breaker, latences)."""
        try:
            from Flask.economic.services.connector_health import get_health_monitor
            health_monitor = get_health_monitor()

            return jsonify({
                'success': True,
                'connectors': health_monitor.get_all_status()
            })

        except Exception as e:
            logger.error(f"[API] Erreur health connecteurs: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/dashboard')
    def get_market_dashboard():
        """Dashboard agrégé : indices + commodités + devises + état connecteurs.
        Retourne les métadonnées (nom, drapeau, région) avec les données numériques.
        Inclut l'âge du cache pour badge staleness côté frontend.
        """
        from datetime import datetime, timezone
        import time

        force_refresh = request.args.get('force_refresh', 'false').lower() == 'true'

        # --- État des connecteurs ---
        connector_status = {}
        try:
            from Flask.economic.services.connector_health import get_health_monitor
            health = get_health_monitor().get_all_status()
            for name, s in health.items():
                connector_status[name] = {
                    'available': s.get('available', False),
                    'circuit_state': s.get('circuit_state', 'unknown'),
                    'status': 'ok' if s.get('available') else ('degraded' if s.get('circuit_state') == 'half_open' else 'down')
                }
        except Exception as e:
            logger.warning(f"[DASHBOARD] Impossible de lire l'état des connecteurs: {e}")
            connector_status = {
                'yfinance': {'available': True, 'circuit_state': 'closed', 'status': 'ok'},
                'fred': {'available': False, 'circuit_state': 'unknown', 'status': 'unknown'}
            }

        # --- Drapeaux par région/pays ---
        FLAG_MAP = {
            'USA': 'us', 'UK': 'gb', 'Allemagne': 'de', 'France': 'fr',
            'Japon': 'jp', 'Chine': 'cn', 'Hong Kong': 'hk', 'Corée': 'kr',
            'Inde': 'in', 'Brésil': 'br', 'Canada': 'ca', 'Australie': 'au',
            'Italie': 'it', 'Espagne': 'es', 'Pays-Bas': 'nl', 'Suisse': 'ch',
        }
        REGION_MAP = {
            'USA': 'americas', 'Canada': 'americas', 'Brésil': 'americas',
            'UK': 'europe', 'Allemagne': 'europe', 'France': 'europe',
            'Italie': 'europe', 'Espagne': 'europe', 'Pays-Bas': 'europe', 'Suisse': 'europe',
            'Japon': 'asia', 'Chine': 'asia', 'Hong Kong': 'asia', 'Corée': 'asia',
            'Inde': 'asia', 'Australie': 'asia',
        }

        # --- Indices ---
        # Si pas force_refresh, lecture cache DB uniquement (pas d'appel API externe)
        # Les données sont rafraîchies par Celery (update_markets_data)
        indices_result = []
        if ctx.market_service:
            try:
                raw_indices = ctx.market_service.get_all_indices_with_asia(force_refresh=force_refresh, cache_only=not force_refresh)
                # Cache-only strict : le fallback live est supprimé (il causait 5+ s de latence)
                # Les données sont rafraîchies par Celery Beat (update_markets_data)
                if not force_refresh and not raw_indices:
                    logger.warning("[DASHBOARD] Indices absents du cache — Celery Beat en charge du rafraîchissement")
                now = datetime.now(timezone.utc)
                for idx in raw_indices:
                    country = idx.get('country') or idx.get('region', '')
                    # Calcul âge du cache
                    cache_age_minutes = None
                    updated_at = idx.get('updated_at') or idx.get('fetched_at')
                    if updated_at:
                        try:
                            if isinstance(updated_at, str):
                                from dateutil import parser as dtparser
                                dt = dtparser.parse(updated_at)
                                if dt.tzinfo is None:
                                    dt = dt.replace(tzinfo=timezone.utc)
                            else:
                                dt = updated_at
                            cache_age_minutes = int((now - dt).total_seconds() / 60)
                        except Exception:
                            cache_age_minutes = None

                    indices_result.append({
                        'symbol': idx.get('symbol', ''),
                        'name': idx.get('name', idx.get('symbol', '')),
                        'country': country,
                        'region': REGION_MAP.get(country, idx.get('region', 'other')),
                        'flag': FLAG_MAP.get(country, ''),
                        'current_price': _safe(idx.get('value') or idx.get('current_price'), None),
                        'change': _safe(idx.get('change') or idx.get('change_abs'), None),
                        'change_pct': _safe(idx.get('change_percent') or idx.get('change_pct'), 0),
                        'high': _safe(idx.get('high'), None),
                        'low': _safe(idx.get('low'), None),
                        'volume': _safe(idx.get('volume'), None),
                        'currency': idx.get('currency', 'USD'),
                        'unit': idx.get('unit', 'points'),
                        'cache_age_minutes': cache_age_minutes,
                        'is_stale': (cache_age_minutes is not None and cache_age_minutes > 120),
                        'trend': idx.get('trend', 'neutral'),
                    })
            except Exception as e:
                logger.error(f"[DASHBOARD] Erreur indices: {e}")

        # --- Commodités ---
        commodities_result = []
        if ctx.commodity_service:
            try:
                raw_commodities = ctx.commodity_service.get_all_commodities(force_refresh=force_refresh, cache_only=not force_refresh)
                for c in raw_commodities:
                    commodities_result.append({
                        'symbol': c.get('symbol', ''),
                        'name': c.get('name', ''),
                        'current_price': _safe(c.get('value') or c.get('current_price'), None),
                        'change_pct': _safe(c.get('change_percent') or c.get('change_pct'), 0),
                        'currency': c.get('currency', 'USD'),
                        'unit': c.get('unit', ''),
                        'trend': c.get('trend', 'neutral'),
                    })
            except Exception as e:
                logger.error(f"[DASHBOARD] Erreur commodités: {e}")

        return jsonify({
            'success': True,
            'indices': indices_result,
            'commodities': commodities_result,
            'currencies': [],
            'connector_status': connector_status,
            'last_update': datetime.now(timezone.utc).isoformat(),
            'meta': {
                'indices_count': len(indices_result),
                'commodities_count': len(commodities_result),
                'stale_count': sum(1 for i in indices_result if i.get('is_stale')),
            }
        })

    @api_bp.route('/available')
    def get_available_indices():
        """Liste des indices disponibles (prédéfinis) pour la watchlist."""
        from Flask.economic.config import EconomicConfig

        FLAG_MAP = {
            'USA': 'us', 'UK': 'gb', 'Allemagne': 'de', 'France': 'fr',
            'Japon': 'jp', 'Chine': 'cn', 'Hong Kong': 'hk',
        }
        REGION_MAP = {
            'USA': 'americas',
            'UK': 'europe', 'Allemagne': 'europe', 'France': 'europe',
            'Japon': 'asia', 'Chine': 'asia', 'Hong Kong': 'asia',
        }

        available = []
        for idx in EconomicConfig.DEFAULT_INTERNATIONAL_INDICES:
            region = idx.get('region', '')
            available.append({
                'symbol': idx['symbol'],
                'name': idx['name'],
                'region': REGION_MAP.get(region, 'other'),
                'flag': FLAG_MAP.get(region, ''),
                'country': region,
            })

        return jsonify({
            'success': True,
            'indices': available,
            'count': len(available)
        })

    @api_bp.route('/search')
    def search_tickers():
        """Recherche d'actions, ETF et indices via yFinance Search."""
        q = request.args.get('q', '').strip()
        if not q or len(q) < 2:
            return jsonify({'success': False, 'error': 'Min 2 caractères requis', 'results': []}), 400

        try:
            import yfinance as yf
            from concurrent.futures import ThreadPoolExecutor, as_completed as cfa
            results = []

            # 1) Recherche via yf.Search (yfinance >= 0.2.37)
            try:
                search_obj = yf.Search(q, max_results=8, enable_fuzzy_query=False)
                for quote in (search_obj.quotes or []):
                    qtype = quote.get('quoteType', 'EQUITY')
                    if qtype in ('OPTION', 'FUTURE', 'CURRENCY', 'CRYPTOCURRENCY', 'WARRANT'):
                        continue
                    sym = quote.get('symbol', '').strip()
                    if not sym:
                        continue
                    results.append({
                        'symbol': sym,
                        'name': quote.get('longname') or quote.get('shortname') or sym,
                        'type': qtype,
                        'exchange': quote.get('exchange', ''),
                    })
            except (AttributeError, TypeError):
                # yfinance < 0.2.37 — lookup direct du ticker
                sym = q.upper()
                try:
                    fi = yf.Ticker(sym).fast_info
                    price = getattr(fi, 'last_price', None)
                    if price:
                        results.append({
                            'symbol': sym,
                            'name': sym,
                            'type': 'EQUITY',
                            'exchange': getattr(fi, 'exchange', ''),
                        })
                except Exception:
                    pass

            # 2) Enrichir avec cours en temps réel (parallèle, timeout 4s)
            if results:
                def _get_price(sym):
                    try:
                        fi = yf.Ticker(sym).fast_info
                        price = getattr(fi, 'last_price', None)
                        prev = getattr(fi, 'previous_close', None)
                        if price and prev and float(prev) != 0:
                            return sym, {
                                'price': round(float(price), 4),
                                'change_pct': round(
                                    (float(price) - float(prev)) / float(prev) * 100, 2
                                ),
                                'currency': getattr(fi, 'currency', 'USD'),
                            }
                    except Exception:
                        pass
                    return sym, {}

                quotes_map = {}
                with ThreadPoolExecutor(max_workers=min(4, len(results))) as ex:
                    futs = {ex.submit(_get_price, r['symbol']): r['symbol'] for r in results}
                    try:
                        for f in cfa(futs, timeout=4.0):
                            sym, data = f.result()
                            quotes_map[sym] = data
                    except Exception:
                        pass

                for r in results:
                    r.update(quotes_map.get(r['symbol'], {}))

            return jsonify({'success': True, 'results': results, 'count': len(results)})

        except Exception as e:
            logger.error(f"[API] Erreur recherche tickers '{q}': {e}")
            return jsonify({'success': False, 'error': str(e), 'results': []}), 500

    def _is_ashare_stock(symbol):
        """Détecte une action A-share chinoise (code nu 6 chiffres ou préfixe sh/sz)."""
        s = (symbol or '').strip().lower()
        if s.startswith(('sh', 'sz')) and len(s) == 8 and s[2:].isdigit():
            return True
        if s.isdigit() and len(s) == 6 and s[0] in ('6', '0', '3'):
            return True
        return False

    def _ashare_bare_code(symbol):
        """Retourne le code nu 6 chiffres d'une A-share (sans préfixe sh/sz)."""
        s = (symbol or '').strip().lower()
        return s[2:] if s.startswith(('sh', 'sz')) else s

    QUOTE_TTL = 60            # s : un cours réussi est partagé par tous les visiteurs pendant ce délai
    QUOTES_MAX = 20           # symboles par appel groupé
    SYMBOL_OK = re.compile(r'^[A-Za-z0-9^.=\-]{1,20}$')

    def _fetch_quote(symbol):
        """Un cours, relevé maintenant. Retourne (corps JSON, statut HTTP). `fetched_at` : UTC explicite, c'est l'âge réel du relevé."""
        fetched_at = datetime.now(timezone.utc).isoformat()
        try:
            # A-share chinoise : router vers AKShare (yFinance ne résout pas
            # sh600519/600519/sz000001). get_stock_data attend le code nu 6 chiffres.
            if _is_ashare_stock(symbol):
                akshare = getattr(ctx, 'akshare_connector', None)
                if not akshare:
                    return {'success': False, 'error': f'A-share {symbol}: connecteur AKShare non initialise'}, 200
                bare = _ashare_bare_code(symbol)
                try:
                    data = akshare.get_stock_data(bare)
                    if data.get('success'):
                        exchange = 'SSE' if bare.startswith('6') else 'SZSE'
                        return {
                            'success': True,
                            'symbol': symbol.upper(),
                            'name': data.get('name', symbol),
                            'price': _safe(data.get('current_price'), None),
                            'change': _safe(data.get('change'), None),            # absente : null, jamais 0
                            'change_pct': _safe(data.get('change_percent'), None),
                            'currency': 'CNY',
                            'exchange': exchange,
                            'source': 'akshare',
                            'fetched_at': fetched_at,
                        }, 200
                    err = data.get('error') or data.get('error_type') or 'donnees indisponibles'
                    logger.warning(f"[API] AKShare stock {bare}: {err}")
                    return {'success': False, 'error': f'A-share {symbol}: AKShare {err}'}, 200
                except Exception as e:
                    logger.warning(f"[API] AKShare stock {bare}: {e}")
                    return {'success': False, 'error': f'A-share {symbol}: {e}'}, 200

            import yfinance as yf
            fi = yf.Ticker(symbol).fast_info
            price = getattr(fi, 'last_price', None)
            prev = getattr(fi, 'previous_close', None)
            change_pct = None   # sans clôture précédente, la variation est inconnue : null, jamais 0
            change = None
            if price and prev and float(prev) != 0:
                change = float(price) - float(prev)
                change_pct = change / float(prev) * 100
            return {
                'success': bool(price),
                'symbol': symbol.upper(),
                'price': round(float(price), 4) if price else None,
                'change': round(change, 4) if change is not None else None,
                'change_pct': round(change_pct, 2) if change_pct is not None else None,
                'currency': getattr(fi, 'currency', 'USD'),
                'exchange': getattr(fi, 'exchange', ''),
                'fetched_at': fetched_at,
            }, 200
        except Exception as e:
            logger.error(f"[API] Erreur quote '{symbol}': {e}")
            return {'success': False, 'error': str(e)}, 500

    def _quote(symbol):
        """Cours avec cache serveur de QUOTE_TTL secondes. Un échec n'est jamais gardé : le visiteur suivant réessaie."""
        key = 'quote:' + symbol.upper()
        entry = _server_cache.get(key)
        if entry and (time.time() - entry[1]) < QUOTE_TTL:
            return entry[0], 200
        body, status = _fetch_quote(symbol)
        if status == 200 and body.get('success'):
            _server_cache[key] = (body, time.time())
        return body, status

    @api_bp.route('/quote/<path:symbol>')
    def get_ticker_quote(symbol):
        """Cours pour un ticker donné (action, ETF, indice), relevé il y a 60 s au plus, avec `fetched_at` (UTC)."""
        body, status = _quote(symbol)
        return jsonify(body), status

    SPARK_TTL = 300           # s : l'archive est écrite une fois par jour, inutile de relire à chaque visiteur

    def _archive_store():
        """Archive de prix (PostgreSQL) ; injectable (`ctx.archive_store`) pour les tests."""
        store = getattr(ctx, 'archive_store', None)
        if store is None:
            from Flask.modules.archive.store import PgArchiveStore
            store = PgArchiveStore()
        return store

    @api_bp.route('/sparklines')
    def get_sparklines():
        """Mini-courbes lues dans l'archive de prix quotidiens : /sparklines?symbols=A,B,C&sessions=20. Jamais d'appel yFinance en
        direct. Un symbole absent de l'archive vaut null ; archive en panne : 503 (success: false), rien n'est inventé ni gardé."""
        raw = [x.strip() for x in (request.args.get('symbols') or '').split(',') if x.strip()]
        symbols = list(dict.fromkeys(raw))
        if not symbols:
            return jsonify({'success': False, 'error': 'symbols manquant'}), 400
        if len(symbols) > QUOTES_MAX:
            return jsonify({'success': False, 'error': f'{QUOTES_MAX} symboles au plus'}), 400
        if not all(SYMBOL_OK.match(x) for x in symbols):
            return jsonify({'success': False, 'error': 'symbole invalide'}), 400
        try:
            sessions = max(2, min(MAX_SESSIONS, int(request.args.get('sessions', DEFAULT_SESSIONS))))
        except ValueError:
            sessions = DEFAULT_SESSIONS
        from Flask.modules.archive.prices import SOURCE
        from Flask.modules.economic.sparklines import sparkline_from_rows
        key = 'spark:%d:%s' % (sessions, ','.join(symbols))
        entry = _server_cache.get(key)
        if entry and (time.time() - entry[1]) < SPARK_TTL:
            return jsonify(entry[0])
        since = datetime.now(timezone.utc) - timedelta(days=int(sessions * 1.6) + 12)    # séances ≈ 5/7 des jours, plus les fériés
        try:
            store = _archive_store()
            series = {x: sparkline_from_rows(store.rows(SOURCE, x, since=since, limit=sessions * 3), sessions) for x in symbols}
        except Exception as e:
            logger.error(f"[API] Erreur mini-courbes: {e}")
            return jsonify({'success': False, 'error': 'archive de prix indisponible'}), 503
        body = {'success': True, 'source': 'series_archive:' + SOURCE, 'sessions': sessions, 'series': series}
        _server_cache[key] = (body, time.time())
        return jsonify(body)

    @api_bp.route('/quotes')
    def get_quotes_batch():
        """Jusqu'à 20 cours d'un appel : /quotes?symbols=A,B,C. Même cache que /quote ; un symbole en échec reste présent
        (success: false) au lieu d'être omis."""
        raw = [x.strip() for x in (request.args.get('symbols') or '').split(',') if x.strip()]
        symbols = list(dict.fromkeys(raw))                       # doublons ignorés, ordre gardé
        if not symbols:
            return jsonify({'success': False, 'error': 'symbols manquant'}), 400
        if len(symbols) > QUOTES_MAX:
            return jsonify({'success': False, 'error': f'{QUOTES_MAX} symboles au plus'}), 400
        if not all(SYMBOL_OK.match(x) for x in symbols):
            return jsonify({'success': False, 'error': 'symbole invalide'}), 400
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda x: _quote(x)[0], symbols))
        return jsonify({'success': True, 'count': len(symbols), 'quotes': dict(zip((x.upper() for x in symbols), results))})

    # ── Route API historique OHLCV ────────────────────────────────────
    @api_bp.route('/history/<path:symbol>')
    def market_history(symbol):
        """Données OHLCV historiques pour un symbole, avec support intervalle."""
        try:
            period = request.args.get('period', '6mo')
            interval = request.args.get('interval', '1d')

            # Validation
            if period not in ('5d', '1mo', '3mo', '6mo', '1y', '2y', '5y'):
                period = '6mo'
            if interval not in ('1d', '1wk', '1mo'):
                interval = '1d'

            use_akshare = _is_akshare_symbol(symbol)

            if use_akshare:
                cache_key = f"market_history_ak_{symbol}_{period}"
                ttl = 3600
                ohlcv = _cached(cache_key, ttl, lambda: _fetch_akshare_ohlcv(symbol, period))
                if not ohlcv:
                    return jsonify({'success': False, 'error': f'Pas de données AKShare pour {symbol}'}), 404

                from Flask.modules.economic.connectors.akshare import AKShareConnector
                resolved = AKShareConnector._LEGACY_SYMBOL_MAP.get(symbol, symbol)
                idx_name = AKShareConnector.ASIAN_INDICES.get(resolved, {}).get('name', symbol)

                result = {
                    'success': True,
                    'symbol': symbol,
                    'name': idx_name,
                    'data': ohlcv,
                    'source': 'akshare',
                }
            else:
                if not ctx.yfinance_connector:
                    return jsonify({'success': False, 'error': 'Connecteur yFinance non disponible'}), 503

                cache_key = f"market_history_{symbol}_{period}_{interval}"
                ttl = 120 if period == '5d' else (300 if interval == '1d' else 900)

                result = _cached(cache_key, ttl,
                    lambda: ctx.yfinance_connector.get_historical_data(
                        symbol, period=period, interval=interval, timeout=15))

                if not result or not result.get('success'):
                    return jsonify({'success': False, 'error': f'Pas de données pour {symbol}'}), 404

            # Analyse technique embarquée si demandée
            include_ta = request.args.get('include_technical', 'false').lower() == 'true'
            if include_ta and result.get('data'):
                try:
                    ohlcv_ta = result['data']
                    last_close = ohlcv_ta[-1]['close'] if ohlcv_ta else None
                    ta_key = f"technical_{symbol}_{period}_{interval}"
                    ta = _cached(ta_key, 300,
                        lambda: _technical_analyzer.analyze(ohlcv_ta, last_close))
                    result['technical'] = ta
                except Exception as e:
                    logger.warning(f"[API] Technical analysis error {symbol}: {e}")
                    result['technical'] = None

            return jsonify(result)
        except Exception as e:
            logger.error(f"[API] Erreur history '{symbol}': {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ── Route API analyse technique standalone ───────────────────────

    # Mapping période yFinance → jours pour AKShare
    _PERIOD_TO_DAYS = {
        '5d': 5, '1mo': 30, '3mo': 90, '6mo': 180,
        '1y': 365, '2y': 730, '5y': 1825,
    }

    def _is_akshare_symbol(symbol):
        """Détecte si un symbole est un indice asiatique géré par AKShare."""
        akshare = getattr(ctx, 'akshare_connector', None)
        if not akshare:
            return False
        from Flask.modules.economic.connectors.akshare import AKShareConnector
        resolved = AKShareConnector._LEGACY_SYMBOL_MAP.get(symbol, symbol)
        return resolved in AKShareConnector.ASIAN_INDICES

    def _fetch_akshare_ohlcv(symbol, period):
        """Récupère l'OHLCV via AKShare et convertit DataFrame → list[dict]."""
        akshare = getattr(ctx, 'akshare_connector', None)
        days = _PERIOD_TO_DAYS.get(period, 180)
        df = akshare.get_historical_data(symbol, days=days)
        if df is None or df.empty:
            return None

        # Colonnes attendues par TechnicalAnalyzer: date, open, high, low, close, volume
        records = []
        for _, row in df.iterrows():
            date_val = row.get('date', row.get('日期', ''))
            if hasattr(date_val, 'strftime'):
                date_val = date_val.strftime('%Y-%m-%d')
            else:
                date_val = str(date_val)[:10]
            records.append({
                'date': date_val,
                'open': float(row.get('open', row.get('开盘', 0)) or 0),
                'high': float(row.get('high', row.get('最高', 0)) or 0),
                'low': float(row.get('low', row.get('最低', 0)) or 0),
                'close': float(row.get('close', row.get('收盘', 0)) or 0),
                'volume': float(row.get('volume', row.get('成交量', 0)) or 0),
            })
        return records

    @api_bp.route('/technical/<path:symbol>')
    def market_technical(symbol):
        """Analyse technique S/R + triangle pour un symbole donné."""
        try:
            period = request.args.get('period', '6mo')
            interval = request.args.get('interval', '1d')

            if period not in ('5d', '1mo', '3mo', '6mo', '1y', '2y', '5y'):
                period = '6mo'
            if interval not in ('1d', '1wk', '1mo'):
                interval = '1d'

            # Routing conditionnel : AKShare pour les indices asiatiques, yFinance sinon
            use_akshare = _is_akshare_symbol(symbol)

            if use_akshare:
                hist_key = f"market_history_ak_{symbol}_{period}"
                ttl = 3600  # AKShare est lent (~30s), cache 1h
                ohlcv = _cached(hist_key, ttl, lambda: _fetch_akshare_ohlcv(symbol, period))
                if not ohlcv:
                    return jsonify({'success': False, 'error': f'Pas de données AKShare pour {symbol}'}), 404
                # Nom depuis le mapping
                from Flask.modules.economic.connectors.akshare import AKShareConnector
                resolved = AKShareConnector._LEGACY_SYMBOL_MAP.get(symbol, symbol)
                name = AKShareConnector.ASIAN_INDICES.get(resolved, {}).get('name', symbol)
            else:
                if not ctx.yfinance_connector:
                    return jsonify({'success': False, 'error': 'Connecteur yFinance non disponible'}), 503

                hist_key = f"market_history_{symbol}_{period}_{interval}"
                ttl = 300 if interval == '1d' else 900
                hist = _cached(hist_key, ttl,
                    lambda: ctx.yfinance_connector.get_historical_data(
                        symbol, period=period, interval=interval, timeout=15))

                if not hist or not hist.get('success') or not hist.get('data'):
                    return jsonify({'success': False, 'error': f'Pas de données pour {symbol}'}), 404

                ohlcv = hist['data']
                name = hist.get('name', symbol)

            last_close = ohlcv[-1]['close'] if ohlcv else None

            ta_key = f"technical_{symbol}_{period}_{interval}"
            ta = _cached(ta_key, 300,
                lambda: _technical_analyzer.analyze(ohlcv, last_close))

            return jsonify({
                'success': True,
                'symbol': symbol,
                'name': name,
                'period': period,
                'interval': interval,
                'technical': ta,
                'source': 'akshare' if use_akshare else 'yfinance',
            })
        except Exception as e:
            logger.error(f"[API] Erreur technical '{symbol}': {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ------------------------------------------------------------------
    # StockData.org endpoints (quotes, EOD, news sentiment, entity search)
    # ------------------------------------------------------------------

    @api_bp.route('/stockdata/quotes')
    def stockdata_quotes():
        """Quotes live pour 1-3 symbols via StockData.org."""
        try:
            symbols_str = request.args.get('symbols', 'AAPL,MSFT,GOOGL')
            symbols = [s.strip() for s in symbols_str.split(',') if s.strip()][:3]
            svc = getattr(ctx, 'economic_service', None)
            sd = getattr(svc, 'stockdata_connector', None) if svc else None
            if not sd:
                from Flask.modules.economic.connectors import StockDataConnector
                sd = StockDataConnector()
            result = sd.get_stock_quotes(symbols)
            return jsonify(result), 200 if result.get('success') else 500
        except Exception as e:
            logger.error(f"[STOCKDATA] /stockdata/quotes: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/stockdata/eod')
    def stockdata_eod():
        """Historique EOD pour 1-3 symbols (max 30 jours plan gratuit)."""
        try:
            symbols_str = request.args.get('symbols', 'AAPL')
            symbols = [s.strip() for s in symbols_str.split(',') if s.strip()][:3]
            days = min(int(request.args.get('days', 30)), 30)
            svc = getattr(ctx, 'economic_service', None)
            sd = getattr(svc, 'stockdata_connector', None) if svc else None
            if not sd:
                from Flask.modules.economic.connectors import StockDataConnector
                sd = StockDataConnector()
            result = sd.get_eod_prices(symbols, days=days)
            return jsonify(result), 200 if result.get('success') else 500
        except Exception as e:
            logger.error(f"[STOCKDATA] /stockdata/eod: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/stockdata/news')
    def stockdata_news():
        """News financieres avec sentiment par ticker."""
        try:
            symbols_str = request.args.get('symbols', '')
            symbols = [s.strip() for s in symbols_str.split(',') if s.strip()][:3] if symbols_str else None
            limit = min(int(request.args.get('limit', 10)), 10)
            svc = getattr(ctx, 'economic_service', None)
            sd = getattr(svc, 'stockdata_connector', None) if svc else None
            if not sd:
                from Flask.modules.economic.connectors import StockDataConnector
                sd = StockDataConnector()
            result = sd.get_news_sentiment(symbols=symbols, limit=limit)
            return jsonify(result), 200 if result.get('success') else 500
        except Exception as e:
            logger.error(f"[STOCKDATA] /stockdata/news: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @api_bp.route('/stockdata/search')
    def stockdata_search():
        """Recherche d'entite/ticker par nom (utile pour Trade-Bot)."""
        try:
            query = request.args.get('q', '')
            if not query or len(query) < 2:
                return jsonify({'success': False, 'error': 'Query trop courte (min 2 chars)'}), 400
            svc = getattr(ctx, 'economic_service', None)
            sd = getattr(svc, 'stockdata_connector', None) if svc else None
            if not sd:
                from Flask.modules.economic.connectors import StockDataConnector
                sd = StockDataConnector()
            result = sd.search_entity(query)
            return jsonify(result), 200 if result.get('success') else 500
        except Exception as e:
            logger.error(f"[STOCKDATA] /stockdata/search: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    return api_bp
