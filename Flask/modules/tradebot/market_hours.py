"""
Trade-Bot — séances des marchés et exécution des ordres décidés marché fermé (décision de l'auteur du 27 octobre 2026).

Constat : un ordre décidé marché fermé (week-end, nuit, après la clôture) s'exécutait au dernier cours connu, celui de la
clôture précédente. Les deux moteurs ont ouvert ainsi des positions le samedi 24 octobre (v2 : GOOGL, CRARF, AIQUF ; v1 :
AI.PA) et le vendredi 23 après la clôture de Francfort (v1 : DAX). Un vrai ordre aurait été exécuté à l'ouverture de la
séance suivante : l'écart d'ouverture, précisément ce qu'une séance de stress met à l'épreuve, était effacé.

Règle (les deux moteurs, de la même façon) :
- le marché d'un actif est ouvert si l'heure de la décision tombe dans sa séance (place, fuseau, heures, jours) ET si le
  cours lu est celui de la séance du jour (un jour férié ou l'avant-ouverture gardent le cours de la veille) ;
- marché fermé, l'ordre attend (pending_orders.py) et s'exécute au cours d'ouverture de la première séance qui suit ;
- un actif dont la place n'est pas connue garde l'exécution immédiate, et l'ordre le dit (session inconnue) ;
- les cryptos cotent en continu : exécution immédiate.

Les jours fériés ne sont pas tabulés : l'ordre attend simplement la première séance réellement cotée (barre quotidienne).
Module pur : ni base ni réseau.
"""

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:                       # Python < 3.9
    ZoneInfo = None

EXECUTION_RULE = 'next_open_v1'
WEEKDAYS = (0, 1, 2, 3, 4)

# Place → (fuseau, ouverture, clôture, jours de séance)
EXCHANGES = {
    'us': ('America/New_York', time(9, 30), time(16, 0), WEEKDAYS),
    'euronext': ('Europe/Paris', time(9, 0), time(17, 30), WEEKDAYS),        # Paris, Amsterdam, Bruxelles, Lisbonne
    'xetra': ('Europe/Berlin', time(9, 0), time(17, 30), WEEKDAYS),
    'europe_cet': ('Europe/Paris', time(9, 0), time(17, 30), WEEKDAYS),      # Milan, Madrid, Zurich, nordiques
    'oslo': ('Europe/Oslo', time(9, 0), time(16, 20), WEEKDAYS),
    'london': ('Europe/London', time(8, 0), time(16, 30), WEEKDAYS),
    'tokyo': ('Asia/Tokyo', time(9, 0), time(15, 30), WEEKDAYS),
    'hongkong': ('Asia/Hong_Kong', time(9, 30), time(16, 0), WEEKDAYS),
    'shanghai': ('Asia/Shanghai', time(9, 30), time(15, 0), WEEKDAYS),
    'seoul': ('Asia/Seoul', time(9, 0), time(15, 30), WEEKDAYS),
    'india': ('Asia/Kolkata', time(9, 15), time(15, 30), WEEKDAYS),
    'sydney': ('Australia/Sydney', time(10, 0), time(16, 0), WEEKDAYS),
    'taipei': ('Asia/Taipei', time(9, 0), time(13, 30), WEEKDAYS),
    'riyadh': ('Asia/Riyadh', time(10, 0), time(15, 0), (6, 0, 1, 2, 3)),   # dimanche à jeudi
}
# Marchés presque continus, heure de New York : contrats à terme du CME (pause quotidienne 17 h – 18 h, du dimanche
# 18 h au vendredi 17 h) et change (du dimanche 17 h au vendredi 17 h)
CME, FX, CONTINUOUS = 'cme', 'fx', 'continuous'
NEW_YORK = 'America/New_York'

SUFFIXES = {
    '.PA': 'euronext', '.AS': 'euronext', '.BR': 'euronext', '.LS': 'euronext',
    '.DE': 'xetra', '.F': 'xetra',
    '.MI': 'europe_cet', '.MC': 'europe_cet', '.SW': 'europe_cet', '.ST': 'europe_cet', '.CO': 'europe_cet',
    '.HE': 'europe_cet',
    '.OL': 'oslo', '.L': 'london', '.T': 'tokyo', '.HK': 'hongkong', '.SS': 'shanghai', '.SZ': 'shanghai',
    '.KS': 'seoul', '.KQ': 'seoul', '.NS': 'india', '.BO': 'india', '.AX': 'sydney', '.TW': 'taipei', '.SR': 'riyadh',
}
INDICES = {
    '^GSPC': 'us', '^DJI': 'us', '^IXIC': 'us', '^NDX': 'us', '^RUT': 'us', '^VIX': 'us', '^VIX3M': 'us',
    '^FCHI': 'euronext', '^GDAXI': 'xetra', '^STOXX50E': 'xetra', '^FTSE': 'london', '^N225': 'tokyo',
    '^HSI': 'hongkong', '^KS11': 'seoul', '^NSEI': 'india', '^AXJO': 'sydney',
}


_AKSHARE = re.compile(r'(SH|SZ)(\d{6})')


def yf_symbol(symbol: Optional[str]) -> str:
    """Symbole yFinance d'un ticker déclaré : les codes AKShare des indices chinois (sh000001, sz399001) deviennent
    000001.SS et 399001.SZ, comme dans la correspondance des cours (config.YFINANCE_REDIS_KEYS)."""
    s = str(symbol or '').strip().upper()
    m = _AKSHARE.fullmatch(s)
    return f"{m.group(2)}.{'SS' if m.group(1) == 'SH' else 'SZ'}" if m else s


def is_akshare_code(symbol: Optional[str]) -> bool:
    """Code AkShare d'un indice chinois (sh000300, sz399001)."""
    return bool(_AKSHARE.fullmatch(str(symbol or '').strip().upper()))


def last_session_date(market: str, at_utc: datetime) -> date:
    """Date de la séance en cours à cet instant, ou de la dernière séance close : avant l'ouverture, ou un jour sans
    séance, celle du dernier jour de séance précédent. Les jours fériés ne sont pas tabulés (voir l'en-tête)."""
    tz, start, _end, days = EXCHANGES[market]
    local = _utc(at_utc).astimezone(_tz(tz))
    d = local.date() if local.time() >= start else local.date() - timedelta(days=1)
    for _ in range(7):
        if d.weekday() in days:
            return d
        d -= timedelta(days=1)
    return d


def market_of(symbol: Optional[str], asset_class: Optional[str] = None) -> Optional[str]:
    """Place de cotation d'un symbole yFinance (None : inconnue)."""
    s = yf_symbol(symbol)
    if asset_class == 'crypto' or s.endswith('-USD'):
        return CONTINUOUS
    if not s:
        return {'forex': FX, 'forex_index': CME, 'commodity_future': CME}.get(asset_class or '')
    if s.endswith('=F') or s == 'DX-Y.NYB':
        return CME
    if s.endswith('=X'):
        return FX
    if s in INDICES:
        return INDICES[s]
    dot = s.rfind('.')
    if dot > 0 and s[dot:] in SUFFIXES:
        return SUFFIXES[s[dot:]]
    if s.startswith('^') or '.' in s:
        return None                       # indice ou place non tabulés
    return 'us'                           # action ou ETF américain, y compris hors cote (OTC)


def _tz(name: str):
    if ZoneInfo is None:
        raise RuntimeError('zoneinfo indisponible')
    return ZoneInfo(name)


def _utc(now: datetime) -> datetime:
    return now if now.tzinfo else now.replace(tzinfo=timezone.utc)


def is_open(market: str, now: datetime) -> bool:
    """La séance de la place est-elle en cours à cet instant (jours fériés non tabulés) ?"""
    now = _utc(now)
    if market == CONTINUOUS:
        return True
    if market in (CME, FX):
        local = now.astimezone(_tz(NEW_YORK))
        wd, t = local.weekday(), local.time()
        if wd == 5:
            return False
        if wd == 6:
            return t >= (time(18, 0) if market == CME else time(17, 0))
        if wd == 4 and t >= time(17, 0):
            return False
        return not (market == CME and time(17, 0) <= t < time(18, 0))
    tz, start, end, days = EXCHANGES[market]
    local = now.astimezone(_tz(tz))
    return local.weekday() in days and start <= local.time() < end


def next_open(market: str, now: datetime) -> datetime:
    """Début de la prochaine séance (UTC), strictement après `now` si la séance est en cours."""
    now = _utc(now)
    if market == CONTINUOUS:
        return now
    if market in (CME, FX):
        step = now.astimezone(_tz(NEW_YORK)).replace(second=0, microsecond=0)
        for _ in range(60 * 24 * 4):
            step += timedelta(minutes=1)
            if is_open(market, step.astimezone(timezone.utc)) and not is_open(
                    market, (step - timedelta(minutes=1)).astimezone(timezone.utc)):
                return step.astimezone(timezone.utc)
        raise RuntimeError(f'aucune ouverture trouvée pour {market}')
    tz, start, _end, days = EXCHANGES[market]
    local = now.astimezone(_tz(tz))
    for k in range(0, 10):
        d = local.date() + timedelta(days=k)
        if d.weekday() not in days:
            continue
        opening = datetime.combine(d, start, tzinfo=_tz(tz))
        if opening > local:
            return opening.astimezone(timezone.utc)
    raise RuntimeError(f'aucune ouverture trouvée pour {market}')


def session_date(market: str, opening_utc: datetime) -> date:
    """Date de la barre quotidienne de la séance qui commence à `opening_utc` : la date locale de l'ouverture, sauf
    pour les marchés qui ouvrent la veille au soir (CME, change), dont la barre porte la date du lendemain."""
    if market in (CME, FX):
        local = _utc(opening_utc).astimezone(_tz(NEW_YORK))
        return local.date() + timedelta(days=1) if local.time() >= time(17, 0) else local.date()
    if market == CONTINUOUS:
        return _utc(opening_utc).date()
    return _utc(opening_utc).astimezone(_tz(EXCHANGES[market][0])).date()


def local_today(market: str, now: datetime) -> date:
    """Date de la séance en cours ou de la dernière séance de la place, à cet instant."""
    if market in (CME, FX):
        return session_date(market, now)
    if market == CONTINUOUS:
        return _utc(now).date()
    return _utc(now).astimezone(_tz(EXCHANGES[market][0])).date()


def decision_window(symbol: Optional[str], asset_class: Optional[str], now: datetime,
                    quote_as_of: Optional[str] = None) -> dict:
    """Où en est le marché d'un actif au moment d'une décision.

    {'market', 'open' (exécution immédiate), 'reason', 'next_open' (UTC, ISO), 'target_session' (date ISO de la barre
    dont l'ouverture servira de prix)}. Marché ouvert : le cours lu doit être celui de la séance du jour (as_of), sauf
    pour les marchés presque continus dont la barre change le soir."""
    market = market_of(symbol, asset_class)
    now = _utc(now)
    if market is None:
        return {'market': None, 'open': True, 'reason': 'session_inconnue', 'next_open': None, 'target_session': None}
    if market == CONTINUOUS:
        return {'market': market, 'open': True, 'reason': 'continu', 'next_open': None, 'target_session': None}
    if is_open(market, now):
        today = local_today(market, now)
        if market in (CME, FX) or not quote_as_of or str(quote_as_of)[:10] == today.isoformat():
            return {'market': market, 'open': True, 'reason': 'seance_en_cours', 'next_open': None,
                    'target_session': None}
        # Heures de séance, mais aucun cours du jour : jour férié, ou séance pas encore cotée par le flux
        return {'market': market, 'open': False, 'reason': 'seance_sans_cours_du_jour', 'next_open': now.isoformat(),
                'target_session': today.isoformat()}
    opening = next_open(market, now)
    return {'market': market, 'open': False, 'reason': 'marche_ferme', 'next_open': opening.isoformat(),
            'target_session': session_date(market, opening).isoformat()}
