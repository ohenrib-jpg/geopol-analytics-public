"""
Recherche de Yahoo Finance (`yf.Search`), seconde source de la recherche de tickers après le catalogue de la SEC
(décision de l'auteur du 28/11/2026, addendum 121) : places étrangères, et introductions en bourse que le fichier de la
SEC ne porte pas encore. Le serveur fait tourner yfinance 1.2.0, où `yf.Search` existe (relevé du 28/11/2026), comme la
recherche de la page Marchés ; une version qui ne l'a pas le dit (échec explicite).

Un résultat de Yahoo n'est candidat pour le Trade-Bot que si sa place de cotation est au calendrier du bot
(`market_hours.market_of`) : sur une place inconnue, une décision s'exécuterait tout de suite, marché ouvert ou non, au
dernier cours lu (`decision_window` : « session_inconnue ») ; une indication absente vaut mieux qu'une fausse.

Chaque réponse est gardée en Redis (requête : QUERY_TTL ; ticker vu : TICKER_TTL, pour vérifier une inscription sans
nouvel appel), et les appels passent par le gouverneur de quotas (budget `yahoo_search`, distinct de celui de yFinance).
"""
import json
import logging
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Même exclusion que la recherche de la page Marchés (routes_markets.search_tickers) : ni dérivés, ni devises, ni
# cryptomonnaies. Un résultat sans type est écarté (type inconnu, jamais supposé « EQUITY »).
EXCLUDED_TYPES = frozenset({'OPTION', 'FUTURE', 'CURRENCY', 'CRYPTOCURRENCY', 'WARRANT'})
QUERY_PREFIX = 'economic:yahoo_search:q:'
TICKER_PREFIX = 'economic:yahoo_search:ticker:'
QUERY_TTL = 6 * 3600
TICKER_TTL = 30 * 86400
PROVIDER = 'yahoo_search'
MAX_RESULTS = 8


def _redis():
    from Flask.utils.redis_cache import redis_conn
    return redis_conn()


def may_call(provider: str) -> bool:
    from Flask.modules.tradebot.quota_governor import may_call as governed
    return governed(provider)


def _yf_search(query: str, max_results: int) -> List[Dict]:
    import yfinance as yf
    if not hasattr(yf, 'Search'):
        raise RuntimeError(f"yf.Search absent de yfinance {getattr(yf, '__version__', '?')}")
    return yf.Search(query, max_results=max_results, enable_fuzzy_query=False).quotes or []


def _result(quote) -> Optional[Dict]:
    """Résultat publié d'une cotation de Yahoo, ou None (type exclu ou absent, symbole absent, hors Yahoo Finance)."""
    from Flask.modules.tradebot import market_hours
    if not isinstance(quote, dict) or quote.get('isYahooFinance') is False:
        return None
    symbol = str(quote.get('symbol') or '').strip().upper()
    qtype = str(quote.get('quoteType') or '').strip().upper()
    if not symbol or not qtype or qtype in EXCLUDED_TYPES:
        return None
    market = market_hours.market_of(symbol)
    return {
        'ticker': symbol,
        'name': quote.get('longname') or quote.get('shortname') or '',
        'source': 'Yahoo',
        'type': qtype,
        'exchange': quote.get('exchange') or '',
        'exchange_name': quote.get('exchDisp') or '',
        'market': market,                 # place au calendrier du Trade-Bot, ou None
        'candidate': market is not None,
    }


def search(query: str, limit: int = MAX_RESULTS, searcher: Optional[Callable] = None,
           now: Optional[datetime] = None) -> Dict:
    """{'success', 'results', 'as_of', 'cached'} ; échec : {'success': False, 'reason', 'results': []}."""
    q = (query or '').strip()
    if len(q) < 1:
        return {'success': False, 'reason': 'requête vide', 'results': []}
    now = now or datetime.now(timezone.utc)
    rc = _redis()
    key = QUERY_PREFIX + q.lower()
    if rc:
        try:
            cached = rc.get(key)
            if cached:
                payload = json.loads(cached)
                return {'success': True, 'results': payload['results'][:limit], 'as_of': payload['as_of'],
                        'cached': True}
        except Exception as e:
            logger.warning(f"[YAHOO_SEARCH] Cache illisible pour '{q}' : {e}")
    if not may_call(PROVIDER):
        return {'success': False, 'reason': 'quota du jour atteint', 'results': []}
    try:
        quotes = (searcher or _yf_search)(q, MAX_RESULTS)
    except Exception as e:
        logger.warning(f"[YAHOO_SEARCH] '{q}' : {type(e).__name__}: {e}")
        return {'success': False, 'reason': f'{type(e).__name__}: {e}'[:200], 'results': []}
    results, seen = [], set()
    for quote in quotes or []:
        item = _result(quote)
        if item and item['ticker'] not in seen:
            seen.add(item['ticker'])
            results.append(item)
    if rc:
        try:
            rc.setex(key, QUERY_TTL, json.dumps({'as_of': now.isoformat(), 'results': results}))
            for item in results:
                rc.setex(TICKER_PREFIX + item['ticker'], TICKER_TTL, json.dumps({**item, 'seen_at': now.isoformat()}))
        except Exception as e:
            logger.warning(f"[YAHOO_SEARCH] Cache non écrit pour '{q}' : {e}")
    return {'success': True, 'results': results[:limit], 'as_of': now.isoformat(), 'cached': False}


def ticker_info(ticker: str, searcher: Optional[Callable] = None,
                now: Optional[datetime] = None) -> Tuple[Optional[Dict], Optional[str]]:
    """(résultat de Yahoo pour ce ticker exact, None) ; (None, None) si Yahoo ne le connaît pas ; (None, raison) si la
    vérification a échoué (quota, réseau, yf.Search absent) : l'appelant ne doit pas en conclure que le ticker n'existe
    pas."""
    t = (ticker or '').strip().upper()
    if not t:
        return None, None
    rc = _redis()
    if rc:
        try:
            cached = rc.get(TICKER_PREFIX + t)
            if cached:
                return json.loads(cached), None
        except Exception as e:
            logger.warning(f"[YAHOO_SEARCH] Cache illisible pour {t} : {e}")
    found = search(t, searcher=searcher, now=now)
    if not found['success']:
        return None, found['reason']
    return next((r for r in found['results'] if r['ticker'] == t), None), None
