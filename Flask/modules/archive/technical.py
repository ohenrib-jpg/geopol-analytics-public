"""
Flask/modules/archive/technical.py
Analyse technique calculée sur l'archive des prix (décision de l'auteur du 31/10/2026).

Constat du 31/10/2026 : aucun des 107 actifs du Trade-Bot n'avait d'analyse technique. La tâche téléchargeait 35 symboles
fixes chez yFinance, de 8 h à 20 h UTC, dans une clé de 4 heures : la nuit (séances asiatiques, cryptos), la clé était
expirée ; le jour, le registre cherchait l'actif sous son identifiant (GOLD, SP500) et non sous son ticker (GC=F, ^GSPC).
La couche tactique des deux moteurs se réduisait au momentum et au sentiment de presse.

Principes
- Univers : les actifs du registre du Trade-Bot (quarantaine et watchlist comprises : la liste suit leurs entrées et
  sorties), puis les symboles historiques de la tâche (une base comme les autres, sans priorité). Un plafond borne le
  nombre de tickers traités à la fois ; il ne fixe pas la liste.
- Source : l'archive des prix (`series_archive`, source `prices:yfinance`), qui suit déjà le registre. Aucun appel au
  fournisseur : les quotas gratuits restent aux collectes.
- Séances closes seulement (une séance `partial` est écartée) : l'analyse ne se réécrit pas en cours de séance. Chaque
  entrée porte sa dernière séance (`as_of`) ; les moteurs écartent une analyse trop ancienne (`is_fresh`).
- Tendance : trois cas distincts. Moins de MIN_TREND_SESSIONS séances : non mesurable, la tendance est absente. Assez de
  séances, aucune ligne de tendance valide : silence, publié comme tel (`trend_status: 'silent'`), sans valeur. Lignes
  valides : mesure (`up`, `down`, ou `sideways` quand le cours est pris entre deux lignes contraires). Auparavant, les
  trois cas donnaient 'sideways', lu comme une tendance nulle mesurée.
"""

import logging
import math
from datetime import date, datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

SOURCE = 'prices:yfinance'
LOOKBACK_DAYS = 270          # environ 6 mois de séances (l'ancienne tâche lisait period='6mo')
MAX_SESSIONS = 130
MIN_SESSIONS = 10            # en dessous, l'analyseur ne rend rien (TechnicalAnalyzer.analyze)
MIN_TREND_SESSIONS = 15      # en dessous, il ne cherche pas de ligne de tendance
MAX_ASSETS = 500             # plafond de tickers traités à la fois
MAX_AGE_DAYS = 5             # au-delà, une analyse est périmée (week-end et jour férié compris)
REDIS_KEY = 'ta:summary'
REDIS_TTL = 8 * 3600         # quatre passages par jour : la clé ne s'éteint que si la tâche s'arrête


def _finite(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def ohlcv_from_rows(rows: Iterable[dict]) -> List[dict]:
    """Séances closes et complètes (ouverture, plus haut, plus bas, clôture), dans l'ordre, au plus MAX_SESSIONS."""
    out = []
    for row in rows or ():
        value = row.get('value') if isinstance(row, dict) else None
        if not isinstance(value, dict) or value.get('partial'):
            continue
        bar = {f: _finite(value.get(f)) for f in ('open', 'high', 'low', 'close')}
        if any(v is None for v in bar.values()) or bar['close'] <= 0:
            continue
        ts = row.get('ts')
        day = ts.date() if isinstance(ts, datetime) else ts
        if not isinstance(day, date):
            continue
        volume = _finite(value.get('volume'))
        # Un indice ou une devise n'a pas de volume chez le fournisseur : 0 est sa valeur publiée, pas un repli
        bar.update(date=day.isoformat(), volume=volume if volume is not None else 0.0)
        out.append(bar)
    return out[-MAX_SESSIONS:]


def trend_of(trendlines: Optional[dict], sessions: int) -> Tuple[Optional[str], str]:
    """(sens ou None, statut) : 'not_measurable', 'silent' ou 'measured'."""
    if sessions < MIN_TREND_SESSIONS or not isinstance(trendlines, dict):
        return None, 'not_measurable'
    up = (trendlines.get('uptrend') or {}).get('valid')
    down = (trendlines.get('downtrend') or {}).get('valid')
    if not up and not down:
        return None, 'silent'
    direction = trendlines.get('direction')
    return (direction if direction in ('up', 'down', 'sideways') else None), 'measured'


def summarize(name: str, ohlcv: List[dict], ta: dict) -> dict:
    """Entrée de ta:summary (même forme que la tâche historique, lue par les rapports), datée de sa dernière séance."""
    sr = ta.get('support_resistance') or {}
    fib = ta.get('fibonacci') or {}
    tri = ta.get('triangle') or {}
    candle = ta.get('candlestick') or {}
    trendlines = ta.get('trendlines') or {}
    direction, status = trend_of(trendlines, len(ohlcv))
    return {
        'name': name,
        'price': ohlcv[-1]['close'],
        # Moyenne des 20 dernières clôtures closes (profils du Trade-Bot, addendum 105) ; moins de 20 séances : absente
        'sma20': round(sum(b['close'] for b in ohlcv[-20:]) / 20, 6) if len(ohlcv) >= 20 else None,
        'as_of': ohlcv[-1]['date'],
        'sessions': len(ohlcv),
        'source': SOURCE,
        'score': ta.get('score'),
        'severity': ta.get('severity'),
        'trend_direction': direction,
        'trend_status': status,
        'trend_label': trendlines.get('direction_label') if status == 'measured' else None,
        'fibonacci': {
            'valid': True, 'direction': fib.get('direction'), 'current_level': fib.get('current_level'),
            'nearest_fib': fib.get('nearest_fib'), 'levels': fib.get('levels', []),
        } if fib.get('valid') else {'valid': False},
        'triangle': {
            'detected': True, 'type': tri.get('type'), 'type_label': tri.get('type_label'),
            'confidence': tri.get('confidence'), 'bars_to_apex': tri.get('bars_to_apex'),
            'breakout_bias': tri.get('breakout_bias'), 'breakout_probability': tri.get('breakout_probability'),
        } if tri.get('detected') else {'detected': False},
        'support_resistance': {
            'levels': (sr.get('levels') or [])[:8],
            'nearest_support': sr.get('nearest_support'),
            'nearest_resistance': sr.get('nearest_resistance'),
        },
        'candlestick': {
            'patterns': candle.get('patterns', []),
            'trend_context': candle.get('trend_context'),
            'bullish_count': candle.get('bullish_count', 0),
            'bearish_count': candle.get('bearish_count', 0),
            'summary': candle.get('summary', ''),
        },
        'volume_avg_5': (ta.get('volume_profile') or {}).get('avg_5'),
        'volume_avg_20': (ta.get('volume_profile') or {}).get('avg_20'),
        'volume_ratio': (ta.get('volume_profile') or {}).get('ratio_5_vs_20'),
        'volume_trend': (ta.get('volume_profile') or {}).get('trend_label'),
        'narrative': ta.get('narrative', ''),
        'signals': [s.get('text', s) if isinstance(s, dict) else s for s in (ta.get('signals') or [])[:10]],
    }


def universe(tracked: Optional[dict], legacy: Sequence[Tuple[str, str]] = ()) -> List[Tuple[str, str]]:
    """[(symbole yFinance, nom)] : actifs du registre d'abord, puis la base historique, sans doublon."""
    from Flask.modules.tradebot.market_hours import yf_symbol
    out: Dict[str, str] = {}
    for asset_id, cfg in (tracked or {}).items():
        tickers = (cfg or {}).get('tickers') or []
        symbol = yf_symbol(tickers[0]) if tickers else ''
        if symbol:
            out.setdefault(symbol, str((cfg or {}).get('label') or asset_id))
    for symbol, name in legacy or ():
        out.setdefault(yf_symbol(symbol), name)
    return list(out.items())


def build_summary(store, symbols: Sequence[Tuple[str, str]], analyzer, now: Optional[datetime] = None,
                  max_assets: int = MAX_ASSETS) -> dict:
    """ta:summary calculé sur l'archive. `missing` dit, pour chaque symbole sans analyse, pourquoi."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=LOOKBACK_DAYS)
    assets, missing = {}, {}
    for symbol, name in list(symbols)[:max_assets]:
        try:
            ohlcv = ohlcv_from_rows(store.rows(SOURCE, symbol, since=since, limit=1000))
        except Exception as exc:
            missing[symbol] = f'archive illisible : {exc}'
            continue
        if len(ohlcv) < MIN_SESSIONS:
            missing[symbol] = f'{len(ohlcv)} séance(s) close(s) dans l\'archive'
            continue
        try:
            assets[symbol] = summarize(name, ohlcv, analyzer.analyze(ohlcv, ohlcv[-1]['close']))
        except Exception as exc:
            missing[symbol] = f'analyse impossible : {exc}'
    return {
        'computed_at': now.isoformat(),
        'source': SOURCE,
        'count': len(assets),
        'assets': assets,
        'missing': missing,
        'capped': max(0, len(symbols) - max_assets),
    }


def is_fresh(entry: Optional[dict], now: Optional[datetime] = None, max_age_days: int = MAX_AGE_DAYS) -> bool:
    """Une analyse sans date de séance, ou plus vieille que max_age_days, n'est pas lue par les moteurs."""
    if not isinstance(entry, dict) or not entry.get('as_of'):
        return False
    try:
        day = date.fromisoformat(str(entry['as_of'])[:10])
    except ValueError:
        return False
    today = (now or datetime.now(timezone.utc)).date()
    return (today - day).days <= max_age_days
