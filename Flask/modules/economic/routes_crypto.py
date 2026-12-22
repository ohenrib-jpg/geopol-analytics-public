"""
Routes API Cryptomonnaies - Module Économique
Pattern cache_only : lit Redis (peuplé par Celery precompute_crypto_prices).
Fallback CoinGecko direct si cache vide (premier démarrage).
"""
import os
from flask import Blueprint, jsonify, request
import logging
import requests
from datetime import datetime

logger = logging.getLogger(__name__)

TRACKED_COINS = [
    'bitcoin', 'ethereum', 'binancecoin', 'solana', 'ripple',
    'cardano', 'polkadot', 'dogecoin', 'avalanche-2', 'chainlink'
]

COINGECKO_BASE = "https://api.coingecko.com/api/v3"
TIMEOUT = 10


def _build_cg_headers() -> dict:
    headers = {'User-Agent': 'Geopol-Analytics/2.0', 'Accept': 'application/json'}
    api_key = os.environ.get('COINGECKO_API_KEY', '')
    if api_key:
        headers['x-cg-demo-api-key'] = api_key
    return headers


def _redis_get(key):
    """Lecture Redis tier-2 safe."""
    try:
        from Flask.utils.redis_cache import redis_get
        return redis_get(key)
    except Exception:
        return None


def create_crypto_blueprint(ctx) -> Blueprint:
    bp = Blueprint('economic_crypto', __name__, url_prefix='/economic/api/crypto')

    @bp.route('/prices')
    def get_prices():
        """Prix crypto depuis Redis (cache_only). Fallback CoinGecko si vide."""
        cached = _redis_get('economic:crypto:prices')
        if cached and cached.get('success') and cached.get('data'):
            limit = min(int(request.args.get('limit', 10)), 50)
            data = cached['data'][:limit]
            return jsonify({
                'success': True, 'data': data, 'count': len(data),
                'currency': cached.get('currency', 'usd'),
                'timestamp': cached.get('timestamp'), 'source': 'Redis/CoinGecko'
            })
        # Fallback direct si cache vide
        try:
            currency = request.args.get('currency', 'usd').lower()
            limit = min(int(request.args.get('limit', 10)), 50)
            ids = ','.join(TRACKED_COINS[:limit])
            resp = requests.get(f"{COINGECKO_BASE}/coins/markets", params={
                'vs_currency': currency, 'ids': ids,
                'order': 'market_cap_desc', 'per_page': limit,
                'page': 1, 'sparkline': 'false',
                'price_change_percentage': '24h'
            }, headers=_build_cg_headers(), timeout=TIMEOUT)
            resp.raise_for_status()
            coins = resp.json()
            data = [{
                'id': c.get('id'), 'name': c.get('name'),
                'symbol': c.get('symbol', '').upper(),
                'price': c.get('current_price', 0),
                'change_24h': c.get('price_change_percentage_24h', 0),
                'market_cap': c.get('market_cap', 0),
                'volume_24h': c.get('total_volume', 0),
                'high_24h': c.get('high_24h', 0),
                'low_24h': c.get('low_24h', 0),
                'rank': c.get('market_cap_rank'),
                'image': c.get('image', ''), 'currency': currency,
            } for c in coins]
            return jsonify({
                'success': True, 'data': data, 'count': len(data),
                'currency': currency, 'timestamp': datetime.now().isoformat(),
                'source': 'CoinGecko (live)'
            })
        except Exception as e:
            logger.error(f"[CRYPTO] Erreur /prices fallback: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/market-overview')
    def get_market_overview():
        """Vue d'ensemble crypto depuis Redis (cache_only)."""
        cached = _redis_get('economic:crypto:global')
        if cached and cached.get('success'):
            return jsonify(cached)
        # Fallback direct
        try:
            resp = requests.get(f"{COINGECKO_BASE}/global",
                                headers=_build_cg_headers(), timeout=TIMEOUT)
            resp.raise_for_status()
            d = resp.json().get('data', {})
            dominance = d.get('market_cap_percentage', {})
            return jsonify({
                'success': True,
                'total_market_cap': d.get('total_market_cap', {}).get('usd', 0),
                'total_volume_24h': d.get('total_volume', {}).get('usd', 0),
                'btc_dominance': dominance.get('btc', 0),
                'eth_dominance': dominance.get('eth', 0),
                'active_cryptocurrencies': d.get('active_cryptocurrencies', 0),
                'active_cryptos': d.get('active_cryptocurrencies', 0),
                'markets': d.get('markets', 0),
                'timestamp': datetime.now().isoformat(), 'source': 'CoinGecko (live)'
            })
        except Exception as e:
            logger.error(f"[CRYPTO] Erreur /market-overview fallback: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/chart/<crypto_id>')
    def get_chart(crypto_id):
        """Données historiques — appel direct CoinGecko (pas de cache pour l'historique)."""
        try:
            days = int(request.args.get('days', 30))
            currency = request.args.get('currency', 'usd').lower()
            resp = requests.get(f"{COINGECKO_BASE}/coins/{crypto_id}/market_chart",
                                params={'vs_currency': currency, 'days': days, 'interval': 'daily'},
                                headers=_build_cg_headers(), timeout=TIMEOUT)
            resp.raise_for_status()
            raw = resp.json()
            prices = raw.get('prices', [])
            volumes = raw.get('total_volumes', [])
            data = []
            for i, (ts, price) in enumerate(prices):
                vol = volumes[i][1] if i < len(volumes) else 0
                data.append({
                    'date': datetime.fromtimestamp(ts / 1000).strftime('%Y-%m-%d'),
                    'price': price, 'volume': vol
                })
            return jsonify({
                'success': True, 'id': crypto_id, 'days': days,
                'currency': currency, 'data': data, 'records': len(data),
                'timestamp': datetime.now().isoformat()
            })
        except requests.Timeout:
            return jsonify({'success': False, 'error': 'Timeout CoinGecko'}), 504
        except Exception as e:
            logger.error(f"[CRYPTO] Erreur /chart/{crypto_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/')
    def get_list():
        """Liste crypto (format legacy). Lit Redis cache_only."""
        cached = _redis_get('economic:crypto:prices')
        if cached and cached.get('success') and cached.get('cryptos'):
            limit = min(int(request.args.get('limit', 10)), 50)
            cryptos = cached['cryptos'][:limit]
            return jsonify({
                'success': True, 'cryptos': cryptos, 'count': len(cryptos),
                'currency': cached.get('currency', 'usd'),
                'timestamp': cached.get('timestamp'), 'source': 'Redis/CoinGecko'
            })
        # Fallback identique à /prices
        return get_prices()

    @bp.route('/historical/<crypto_id>')
    def get_historical(crypto_id):
        """Alias de /chart pour compat legacy."""
        period = request.args.get('period', '1m')
        period_map = {'1d': 1, '7d': 7, '1m': 30, '3m': 90, '6m': 180, '1y': 365}
        days = period_map.get(period, 30)
        try:
            currency = request.args.get('currency', 'usd').lower()
            resp = requests.get(f"{COINGECKO_BASE}/coins/{crypto_id}/market_chart",
                                params={'vs_currency': currency, 'days': days, 'interval': 'daily'},
                                headers=_build_cg_headers(), timeout=TIMEOUT)
            resp.raise_for_status()
            raw = resp.json()
            data = [{'date': datetime.fromtimestamp(ts / 1000).strftime('%Y-%m-%d'),
                      'close': price, 'price': price}
                    for ts, price in raw.get('prices', [])]
            return jsonify({
                'success': True, 'id': crypto_id, 'period': period,
                'data': data, 'records': len(data),
                'timestamp': datetime.now().isoformat()
            })
        except requests.Timeout:
            return jsonify({'success': False, 'error': 'Timeout CoinGecko'}), 504
        except Exception as e:
            logger.error(f"[CRYPTO] Erreur /historical/{crypto_id}: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/available')
    def get_available():
        return jsonify({
            'success': True, 'coins': TRACKED_COINS,
            'count': len(TRACKED_COINS),
            'timestamp': datetime.now().isoformat()
        })

    # ------------------------------------------------------------------
    # CoinMarketCap endpoints (global metrics, top listings, sentiment)
    # ------------------------------------------------------------------

    @bp.route('/cmc/global')
    def cmc_global_metrics():
        """Global crypto metrics via CoinMarketCap (dominance, DeFi, stablecoins)."""
        try:
            svc = getattr(ctx, 'economic_service', None)
            cmc = getattr(svc, 'cmc_connector', None) if svc else None
            if not cmc:
                from Flask.modules.economic.connectors import CoinMarketCapConnector
                cmc = CoinMarketCapConnector()
            result = cmc.get_global_metrics()
            return jsonify(result), 200 if result.get('success') else 500
        except Exception as e:
            logger.error(f"[CMC] /cmc/global: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/cmc/top')
    def cmc_top_listings():
        """Top N crypto par market cap via CoinMarketCap."""
        try:
            limit = min(int(request.args.get('limit', 20)), 100)
            svc = getattr(ctx, 'economic_service', None)
            cmc = getattr(svc, 'cmc_connector', None) if svc else None
            if not cmc:
                from Flask.modules.economic.connectors import CoinMarketCapConnector
                cmc = CoinMarketCapConnector()
            result = cmc.get_top_listings(limit=limit)
            return jsonify(result), 200 if result.get('success') else 500
        except Exception as e:
            logger.error(f"[CMC] /cmc/top: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/cmc/quotes')
    def cmc_quotes():
        """Quotes live pour symbols specifiques (ex: ?symbols=BTC,ETH,SOL)."""
        try:
            symbols_str = request.args.get('symbols', 'BTC,ETH')
            symbols = [s.strip() for s in symbols_str.split(',') if s.strip()][:5]
            svc = getattr(ctx, 'economic_service', None)
            cmc = getattr(svc, 'cmc_connector', None) if svc else None
            if not cmc:
                from Flask.modules.economic.connectors import CoinMarketCapConnector
                cmc = CoinMarketCapConnector()
            result = cmc.get_quotes(symbols)
            return jsonify(result), 200 if result.get('success') else 500
        except Exception as e:
            logger.error(f"[CMC] /cmc/quotes: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/cmc/sentiment')
    def cmc_sentiment():
        """Proxy sentiment marche crypto (dominance + volume heuristique)."""
        try:
            svc = getattr(ctx, 'economic_service', None)
            cmc = getattr(svc, 'cmc_connector', None) if svc else None
            if not cmc:
                from Flask.modules.economic.connectors import CoinMarketCapConnector
                cmc = CoinMarketCapConnector()
            result = cmc.get_market_sentiment_proxy()
            return jsonify(result), 200 if result.get('success') else 500
        except Exception as e:
            logger.error(f"[CMC] /cmc/sentiment: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    logger.info("[OK] Blueprint crypto enregistre (/economic/api/crypto) — cache_only + fallback + CMC")
    return bp
