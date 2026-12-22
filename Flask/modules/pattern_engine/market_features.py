"""
Flask/modules/pattern_engine/market_features.py
Lectures de marché du moteur de motifs v2 dans l'archive des prix (`series_archive`, source prices:yfinance).

Deux usages, une seule règle :
- les dimensions « écart à la tendance » de la photographie (or, BTC, semi-conducteurs, fret vrac sec) ;
- les suites mesurées à leur horizon (S&P, VIX, taux à 10 ans, or, BTC).
Les séances provisoires (`partial`) sont écartées ; une série absente ou trop courte donne None, jamais une valeur.
"""

from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional, Tuple

from Flask.modules.tradebot.inertia import closes_from_rows

ARCHIVE_SOURCE = 'prices:yfinance'
TREND_WINDOW = 200                      # séances
TREND_SYMBOLS = {'gold_trend_gap': 'GC=F', 'btc_trend_gap': 'BTC-USD', 'sox_trend_gap': 'SOXX'}
FREIGHT_SYMBOL, FREIGHT_SESSIONS = 'BDRY', 5
OUTCOME_SYMBOLS = {'spy': 'SPY', 'vix': '^VIX', 'tnx': '^TNX', 'btc': 'BTC-USD', 'gold': 'GC=F'}
OUTCOME_GRACE_DAYS = 10                 # au-delà, une clôture introuvable après l'horizon est absente


def _utc(day: date, end: bool = False) -> datetime:
    return datetime.combine(day, time.max if end else time.min, tzinfo=timezone.utc)


def closes(store, symbol: str, since: date, until: date) -> List[Tuple[date, float]]:
    """Clôtures des séances closes entre deux jours inclus ; [] si l'archive est inaccessible."""
    if store is None:
        return []
    try:
        return closes_from_rows(store.rows(ARCHIVE_SOURCE, symbol, since=_utc(since), until=_utc(until, end=True),
                                           limit=2000))
    except Exception:
        return []


def trend_gap(series: List[Tuple[date, float]], window: int = TREND_WINDOW) -> Optional[float]:
    """Écart en % de la dernière clôture à la moyenne des `window` dernières ; None si la série est trop courte."""
    if len(series) < window:
        return None
    prices = [p for _, p in series[-window:]]
    mean = sum(prices) / window
    return round((prices[-1] / mean - 1) * 100, 3) if mean > 0 else None


def change_over(series: List[Tuple[date, float]], sessions: int) -> Optional[float]:
    if len(series) <= sessions:
        return None
    old, new = series[-1 - sessions][1], series[-1][1]
    return round((new / old - 1) * 100, 3) if old > 0 else None


def trend_features(store, asof: datetime) -> Tuple[dict, dict]:
    """Dimensions « tendance » à la date `asof`, et leur provenance (dernière séance utilisée)."""
    day = asof.astimezone(timezone.utc).date() if asof.tzinfo else asof.date()
    since = day - timedelta(days=420)          # 200 séances boursières ≈ 290 jours calendaires ; marge
    values, provenance = {}, {}
    for name, symbol in TREND_SYMBOLS.items():
        series = closes(store, symbol, since, day)
        values[name] = trend_gap(series)
        provenance[name] = _provenance(symbol, series, values[name], f'écart à la moyenne {TREND_WINDOW} séances')
    series = closes(store, FREIGHT_SYMBOL, day - timedelta(days=30), day)
    values['bdi_change_5d'] = change_over(series, FREIGHT_SESSIONS)
    provenance['bdi_change_5d'] = _provenance(FREIGHT_SYMBOL, series, values['bdi_change_5d'],
                                              f'variation sur {FREIGHT_SESSIONS} séances (vrac sec, pas conteneurs)')
    return values, provenance


def _provenance(symbol, series, value, method):
    return {'source': f'{ARCHIVE_SOURCE}:{symbol}', 'status': 'measured' if value is not None else 'absent',
            'as_of': series[-1][0].isoformat() if series and value is not None else None, 'method': method}


def close_on_or_before(store, symbol: str, day: date, lookback_days: int = 10) -> Optional[Tuple[date, float]]:
    series = closes(store, symbol, day - timedelta(days=lookback_days), day)
    return series[-1] if series else None


def close_on_or_after(store, symbol: str, day: date, grace_days: int = OUTCOME_GRACE_DAYS) -> Optional[Tuple[date, float]]:
    series = closes(store, symbol, day, day + timedelta(days=grace_days))
    return series[0] if series else None
