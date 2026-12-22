"""
Flask/modules/archive/multibloc_study.py
Étude d'événements multi-blocs : crises politiques intérieures, défiance, crises interétatiques (audit, addendum 103).

Protocole fixé AVANT tout calcul, validé par l'auteur le 11/11/2026 (`archive/protocols/multibloc_political_crises.md`,
P1 à P13). Ce module en est la lecture exacte ; une ligne qui s'en écarte est un défaut. Résumé :
- événements : `multibloc_events.EVENTS` ; CONFUSION mesurés et publiés, hors de l'estimation (variante : avec) ;
- séance 0 (P4) : choc à l'heure connue, base = dernière clôture du marché strictement avant le choc ; heure inconnue,
  base = dernière clôture avant le jour du choc (heure locale du pays) ; « après clôture » : après la clôture du marché
  du pays ce jour-là ; fenêtres de 1, 5 et 20 séances, décision à 5 ;
- placebo (P5) : fenêtres de 5 séances du marché dont la base est à plus de 20 séances de tout événement du pays ;
- matrice (P6) : relation datée entre le pays et le marché (même pays, même État, même bloc économique, même bloc
  militaire, autre bloc), la logique militaire primant en tension ; le marché de la zone euro n'a pas de pays : colonne
  publiée, relation « non classée » ;
- règle (P7) : au moins 5 événements, baisse dans la majorité, médiane sous le 25e centile du placebo ; intervalle
  bootstrap (2 000 tirages, graine 20261111), probabilité de permutation et nombre de cases attendu sans aucun effet ;
- usage (P8) : par pays, case « même pays » du groupe des crises ; moins de 5 événements : par classe de régime ;
- précurseur (P10) : part des défiances suivies d'une crise du pays dans N = 63 séances (variante 126), contre des dates
  tirées au hasard (2 000 tirages), seuil au 95e centile.
Une série absente ou trop courte donne une mesure absente, avec sa raison ; jamais un zéro.
"""

import json
import random
import statistics
from bisect import bisect_left
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo

from Flask.modules.archive.multibloc_events import AC, EVENTS, Event

ARCHIVE_SOURCE = 'prices:yfinance'
WINDOWS = (1, 5, 20)
DECISION_WINDOW = 5
PLACEBO_GAP = 20
MIN_EVENTS = 5
PLACEBO_PERCENTILE = 25                  # miroir du 75e centile de l'addendum 85 (une baisse)
DRAWS = 2000
SEED = 20261111
PRECURSOR_N = (63, 126)
PRECURSOR_PERCENTILE = 95
TENSION_SESSIONS = 252

# Marchés (P3) : symbole → (pays, fuseau, horaires de clôture [(depuis, 'HH:MM')]) ; relus le 11/11/2026 (P4)
MARKETS: Dict[str, Tuple[Optional[str], str, Tuple[Tuple[str, str], ...]]] = {
    '^FCHI': ('FR', 'Europe/Paris', (('1900-01-01', '17:30'),)),
    '^GDAXI': ('DE', 'Europe/Berlin', (('1900-01-01', '17:30'),)),
    '^FTSE': ('GB', 'Europe/London', (('1900-01-01', '16:30'),)),
    '^N225': ('JP', 'Asia/Tokyo', (('1900-01-01', '15:00'), ('2024-11-05', '15:30'))),
    '^KS11': ('KR', 'Asia/Seoul', (('1900-01-01', '15:00'), ('2016-08-01', '15:30'))),
    '^BSESN': ('IN', 'Asia/Kolkata', (('1900-01-01', '15:30'),)),
    '000001.SS': ('CN', 'Asia/Shanghai', (('1900-01-01', '15:00'),)),
    '^HSI': ('HK', 'Asia/Hong_Kong', (('1900-01-01', '16:00'), ('2016-07-25', '16:10'))),
    'XU100.IS': ('TR', 'Europe/Istanbul', (('1900-01-01', '17:30'), ('2016-11-14', '18:00'))),
    '^TWII': ('TW', 'Asia/Taipei', (('1900-01-01', '13:30'),)),
    'HSBK.IL': ('KZ', 'Europe/London', (('1900-01-01', '16:30'),)),
    'KAP.IL': ('KZ', 'Europe/London', (('1900-01-01', '16:30'),)),
    '^GSPC': ('US', 'America/New_York', (('1900-01-01', '16:00'),)),
    '^STOXX50E': (None, 'Europe/Berlin', (('1900-01-01', '17:30'),)),
}
CONTROL = {'000300.SS': ('CN', 'Asia/Shanghai', (('1900-01-01', '15:00'),))}      # contrôle de la Chine, hors règle
COUNTRY_TZ = {
    'FR': 'Europe/Paris', 'DE': 'Europe/Berlin', 'GB': 'Europe/London', 'JP': 'Asia/Tokyo', 'KR': 'Asia/Seoul',
    'IN': 'Asia/Kolkata', 'CN': 'Asia/Shanghai', 'HK': 'Asia/Hong_Kong', 'TR': 'Europe/Istanbul', 'TW': 'Asia/Taipei',
    'KZ': 'Asia/Almaty', 'US': 'America/New_York', 'PK': 'Asia/Karachi', 'PH': 'Asia/Manila', 'RU': 'Europe/Moscow',
    'SY': 'Asia/Damascus',
}
SAME_STATE = {frozenset(('CN', 'HK'))}

Series = List[Tuple[date, float]]


# --- prix et instants ------------------------------------------------------------------------------------------------------

class Prices:
    def __init__(self, closes: Dict[str, Series], errors: Optional[Dict[str, str]] = None):
        self.closes = {s: sorted(v) for s, v in closes.items()}
        self.days = {s: [d for d, _ in v] for s, v in self.closes.items()}
        self.errors = dict(errors or {})
        self._instants: Dict[str, List[datetime]] = {}

    def reason(self, symbol: str) -> str:
        return self.errors.get(symbol) or ("série absente de l'archive" if not self.closes.get(symbol) else '')

    def instants(self, symbol: str) -> List[datetime]:
        if symbol not in self._instants:
            self._instants[symbol] = [close_instant(symbol, d) for d in self.days.get(symbol) or []]
        return self._instants[symbol]

    def base(self, symbol: str, shock: datetime) -> Optional[int]:
        """Indice de la dernière clôture strictement avant le choc ; None s'il n'y en a pas."""
        i = bisect_left(self.instants(symbol), shock) - 1
        return i if i >= 0 else None

    def window(self, symbol: str, base: Optional[int], k: int) -> Tuple[Optional[float], Optional[str]]:
        series = self.closes.get(symbol) or []
        if not series:
            return None, self.reason(symbol)
        if base is None:
            return None, 'aucune clôture avant le choc'
        if base + k >= len(series):
            return None, 'fenêtre au-delà de la dernière séance archivée'
        return round((series[base + k][1] / series[base][1] - 1) * 100, 4), None


def _spec(symbol: str):
    return MARKETS.get(symbol) or CONTROL[symbol]


def close_instant(symbol: str, day: date) -> datetime:
    _country, tz, hours = _spec(symbol)
    hhmm = [h for since, h in hours if date.fromisoformat(since) <= day][-1]
    hh, mm = (int(x) for x in hhmm.split(':'))
    return datetime.combine(day, time(hh, mm), ZoneInfo(tz)).astimezone(timezone.utc)


def own_markets(country: str) -> List[str]:
    return [s for s, (cc, _tz, _h) in MARKETS.items() if cc == country]


def reference_country(event: Event) -> str:
    """Pays dont le fuseau date le choc : le pays de l'événement, ou la première partie qui a un marché."""
    if event.country:
        return event.country
    return next((p for p in event.parties if own_markets(p)), event.parties[0])


def shock_instant(event: Event) -> datetime:
    cc = reference_country(event)
    day = date.fromisoformat(event.day)
    if event.moment == AC:
        market = own_markets(cc)[0]
        return close_instant(market, day) + timedelta(minutes=1)
    if event.moment:
        hh, mm = (int(x) for x in event.moment.split(':'))
        return datetime.combine(day, time(hh, mm), ZoneInfo(COUNTRY_TZ[cc])).astimezone(timezone.utc)
    return datetime.combine(day, time(0, 0), ZoneInfo(COUNTRY_TZ[cc])).astimezone(timezone.utc)


def rows_of(event: Event) -> List[str]:
    """Pays « ligne » d'un événement : le pays ; pour une crise interétatique, chaque partie qui a un marché."""
    if event.country:
        return [event.country]
    return [p for p in event.parties if own_markets(p)]


# --- relations datées (P6) -------------------------------------------------------------------------------------------------

class Relations:
    def __init__(self, member_rows: Sequence[tuple], acd_dyads: Optional[Dict[int, Set[frozenset]]],
                 events: Sequence[Event] = EVENTS, sessions: Optional[Dict[str, List[date]]] = None):
        from Flask.lib import blocs
        self.blocs, self.rows = blocs, member_rows
        self.acd = acd_dyads                         # None : l'ACD n'a pas pu être lu (la tension (ii) est absente)
        self.interstate = [(frozenset(e.parties), date.fromisoformat(e.day)) for e in events
                           if e.group == 'interetatique']
        self.sessions = sessions or {}

    def _shared(self, a: str, b: str, day: date, level: Iterable[str]) -> List[str]:
        mine, theirs = set(self.blocs.blocs_of(self.rows, a, day)), set(self.blocs.blocs_of(self.rows, b, day))
        return sorted((mine & theirs) & set(level))

    def tension(self, a: str, b: str, day: date) -> bool:
        pair = frozenset((a, b))
        days = self.sessions.get(a)
        for parties, when in self.interstate:
            if not pair <= parties or when > day:
                continue
            if days:                                 # 252 séances du marché du pays
                gap = bisect_left(days, day) - bisect_left(days, when)
                if gap <= TENSION_SESSIONS:
                    return True
            elif (day - when).days <= 365:
                return True
        return bool(self.acd and pair in self.acd.get(day.year, set()))

    def relation(self, a: str, b: Optional[str], day: date) -> str:
        if b is None:
            return 'non classée'
        if a == b:
            return 'même pays'
        if frozenset((a, b)) in SAME_STATE:
            return 'même État'
        economic = self._shared(a, b, day, self.blocs.ECONOMIC_LEVEL)
        military = self._shared(a, b, day, self.blocs.MILITARY_LEVEL)
        if self.tension(a, b, day):
            return 'même bloc militaire' if military else 'autre bloc'
        if economic:
            return 'même bloc économique'
        return 'même bloc militaire' if military else 'autre bloc'


def acd_dyads(acd_rows: Iterable[Dict]) -> Dict[int, Set[frozenset]]:
    """{année: {paires d'États}} des conflits interétatiques (type 2) de l'ACD ; gouvernements lus par `conflicts.parties`."""
    from Flask.modules.game_theory.conflicts import parties
    out: Dict[int, Set[frozenset]] = {}
    for r in acd_rows or []:
        if str(r.get('type_of_conflict') or '').strip() != '2' or not str(r.get('year') or '').strip().isdigit():
            continue
        side_a = {p['country'] for p in parties(r.get('side_a'), 'a') + parties(r.get('side_a_2nd'), 'a') if p['country']}
        side_b = {p['country'] for p in parties(r.get('side_b'), 'b') + parties(r.get('side_b_2nd'), 'b') if p['country']}
        out.setdefault(int(r['year']), set()).update(frozenset((x, y)) for x in side_a for y in side_b if x != y)
    return out


# --- mesure -----------------------------------------------------------------------------------------------------------------

def measure(prices: Prices, relations: Relations, events: Sequence[Event] = EVENTS, symbols: Iterable[str] = MARKETS):
    """Une mesure par (événement, pays ligne, marché) : rendements à 1, 5, 20 séances, base, relation, raison."""
    out = []
    for e in events:
        shock, day = shock_instant(e), date.fromisoformat(e.day)
        for row in rows_of(e):
            for symbol in symbols:
                base = prices.base(symbol, shock)
                windows = {}
                for k in WINDOWS:
                    value, why = prices.window(symbol, base, k)
                    windows[k] = {'return': value, 'absent': why}
                out.append({'event': e, 'row': row, 'symbol': symbol, 'base': base,
                            'relation': relations.relation(row, _spec(symbol)[0], day), 'windows': windows})
    return out


def event_bases(prices: Prices, symbol: str, country: str, events: Sequence[Event] = EVENTS) -> List[int]:
    return sorted(b for e in events if country in rows_of(e) or e.country == country
                  for b in [prices.base(symbol, shock_instant(e))] if b is not None)


def placebo(prices: Prices, symbol: str, bases: Sequence[int], k: int = DECISION_WINDOW) -> List[float]:
    """Fenêtres de k séances dont la base est à plus de PLACEBO_GAP séances de toute base d'événement du pays (P5)."""
    series = prices.closes.get(symbol) or []
    ordered = sorted(bases)
    out = []
    for i in range(len(series) - k):
        j = bisect_left(ordered, i - PLACEBO_GAP)          # première base ≥ i - 20 : la seule qui peut être trop proche
        if j < len(ordered) and ordered[j] <= i + PLACEBO_GAP:
            continue
        out.append((series[i + k][1] / series[i][1] - 1) * 100)
    return out


def _percentile(values: Sequence[float], q: float) -> Optional[float]:
    if not values:
        return None
    s = sorted(values)
    pos = (len(s) - 1) * q / 100
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def rule(returns: Sequence[float], placebo_values: Sequence[float], rng: random.Random) -> Dict:
    """P7 sur une case : soutenue, non soutenue ou insuffisante, avec médiane, intervalle et permutation."""
    n = len(returns)
    p25 = _percentile(placebo_values, PLACEBO_PERCENTILE)
    out = {'n': n, 'placebo_n': len(placebo_values), 'placebo_p25': None if p25 is None else round(p25, 4)}
    if n < MIN_EVENTS or p25 is None:
        out.update(status='insuffisante', reason=f'{n} événement(s) mesuré(s), {MIN_EVENTS} requis' if n < MIN_EVENTS
                   else 'placebo vide')
        return out
    median = statistics.median(returns)
    falls = sum(1 for r in returns if r < 0)
    boots = sorted(statistics.median(rng.choice(returns) for _ in range(n)) for _ in range(DRAWS))
    perm = [statistics.median(rng.choice(placebo_values) for _ in range(n)) for _ in range(DRAWS)]
    interval = [round(boots[int(0.05 * DRAWS)], 4), round(boots[int(0.95 * DRAWS) - 1], 4)]
    out.update(median=round(median, 4), falls=falls, interval=interval,
               permutation=round(sum(1 for m in perm if m <= median) / DRAWS, 4),
               status='soutenue' if falls * 2 > n and median < p25 else 'non soutenue')
    return out


def null_support(n: int, placebo_values: Sequence[float], rng: random.Random) -> Optional[float]:
    """Probabilité qu'une case de n fenêtres du placebo passe la règle par hasard (nombre de cases attendu)."""
    p25 = _percentile(placebo_values, PLACEBO_PERCENTILE)
    if n < MIN_EVENTS or p25 is None:
        return None
    hits = 0
    for _ in range(DRAWS):
        draw = [rng.choice(placebo_values) for _ in range(n)]
        hits += sum(1 for r in draw if r < 0) * 2 > n and statistics.median(draw) < p25
    return hits / DRAWS


def _neighbours(prices: Prices, symbol: str, m: Dict, bases: Sequence[int]) -> bool:
    """Un autre choc du même pays à 20 séances ou moins (même base comprise : deux chocs d'un même week-end) ; un
    événement sans base (avant la série) n'a pas de voisin mesurable."""
    if m['base'] is None:
        return False
    return sum(1 for b in bases if abs(b - m['base']) <= PLACEBO_GAP) > 1


def cells(prices: Prices, measures: List[Dict], group: str, rng: random.Random, variant: str = 'principal') -> List[Dict]:
    """Cases (pays ligne, marché) d'un groupe ; variantes : 'avec_confusion', 'sans_voisins'."""
    out = []
    keys = sorted({(m['row'], m['symbol']) for m in measures if m['event'].group == group})
    for row, symbol in keys:
        bases = event_bases(prices, symbol, row)
        chosen = [m for m in measures if m['event'].group == group and m['row'] == row and m['symbol'] == symbol
                  and (variant == 'avec_confusion' or not m['event'].confusion)
                  and (variant != 'sans_voisins' or not _neighbours(prices, symbol, m, bases))]
        returns = [m['windows'][DECISION_WINDOW]['return'] for m in chosen
                   if m['windows'][DECISION_WINDOW]['return'] is not None]
        pl = placebo(prices, symbol, bases)
        relations = sorted({m['relation'] for m in chosen})
        cell = {'row': row, 'symbol': symbol, 'relation': relations[0] if len(relations) == 1 else relations,
                'absent': sorted({m['windows'][DECISION_WINDOW]['absent'] for m in chosen
                                  if m['windows'][DECISION_WINDOW]['absent']})}
        cell.update(rule(returns, pl, rng))
        cell['null_support'] = null_support(len(returns), pl, rng)
        out.append(cell)
    return out


# --- usage (P8) et régimes (P9) --------------------------------------------------------------------------------------------

def regime_of(classes: Optional[Dict], country: str, day: str) -> Tuple[Optional[str], Optional[str]]:
    from Flask.lib import regimes
    if not classes:
        return None, 'classes V-Dem non lues'
    return regimes.class_of(classes, country, int(day[:4]))


def one_per_event(measures: List[Dict]) -> List[Dict]:
    """Une mesure par (événement, pays ligne) : celle du premier marché du pays, dans l'ordre de P3, qui la mesure.
    Un pays à deux marchés de substitution (Kazakhstan : HSBK.IL, puis KAP.IL) les publie chacun à part (P3), mais un
    choc n'est qu'un événement : compté deux fois, il pèserait double dans une médiane regroupée (défaut corrigé le
    14/11/2026, addendum 103). Même choix que le précurseur (P10), qui lit le premier marché du pays."""
    order = {s: i for i, s in enumerate(MARKETS)}
    chosen: Dict[Tuple[Event, str], Dict] = {}
    for m in sorted(measures, key=lambda m: order.get(m['symbol'], len(order))):
        chosen.setdefault((m['event'], m['row']), m)
    return [m for m in measures if chosen.get((m['event'], m['row'])) is m]


def decisions(prices: Prices, measures: List[Dict], classes: Optional[Dict], rng: random.Random) -> Dict:
    """P8 : par pays, case « même pays » des crises ; moins de 5 événements : par classe de régime (année de chaque choc).
    Une classe absente laisse l'événement hors du regroupement. Un événement compte une fois (one_per_event)."""
    own = one_per_event([m for m in measures if m['event'].group == 'crise' and m['relation'] == 'même pays'
                         and not m['event'].confusion and m['windows'][DECISION_WINDOW]['return'] is not None])
    countries = sorted({m['row'] for m in own} | {e.country for e in EVENTS if e.group == 'crise'})
    by_class: Dict[str, List[Dict]] = {}
    for m in own:
        cls, _why = regime_of(classes, m['row'], m['event'].day)
        if cls:
            by_class.setdefault(cls, []).append(m)

    def pooled_rule(ms: List[Dict]) -> Dict:
        pl = []
        for row, symbol in sorted({(m['row'], m['symbol']) for m in ms}):
            pl += placebo(prices, symbol, event_bases(prices, symbol, row))
        return rule([m['windows'][DECISION_WINDOW]['return'] for m in ms], pl, rng)

    class_rules = {cls: dict(pooled_rule(ms), countries=sorted({m['row'] for m in ms})) for cls, ms in by_class.items()}
    out = {}
    for cc in countries:
        mine = [m for m in own if m['row'] == cc]
        symbols = sorted({m['symbol'] for m in mine})
        n_events = len({m['event'] for m in mine})
        if n_events >= MIN_EVENTS:
            r = pooled_rule(mine)
            out[cc] = {'basis': 'pays', 'symbols': symbols, **r, 'omega': _omega_use(r['status'])}
            continue
        last = max(mine, key=lambda m: m['event'].day, default=None)
        cls, why = regime_of(classes, cc, last['event'].day) if last else (None, 'aucun événement mesuré')
        if not cls or cls not in class_rules:
            out[cc] = {'basis': 'classe de régime', 'n': n_events, 'status': 'insuffisante',
                       'reason': why or f'classe {cls} sans événement mesuré', 'omega': _omega_use('insuffisante')}
            continue
        r = class_rules[cls]
        out[cc] = {'basis': 'classe de régime', 'class': cls, 'class_year': last['event'].day[:4], 'n_country': n_events,
                   **r, 'omega': _omega_use(r['status'])}
    return {'countries': out, 'classes': class_rules}


def _omega_use(status: str) -> str:
    return {'soutenue': 'la règle reste (-1, classe C)',
            'non soutenue': "sa masse passe à l'ignorance pour ce pays",
            'insuffisante': 'la règle reste, marquée « non mesurée »'}[status]


def regime_medians(measures: List[Dict], classes: Optional[Dict]) -> Dict[str, Dict]:
    """P9 : lecture descriptive des crises, case « même pays », par classe (sans règle)."""
    groups: Dict[str, List[float]] = {}
    absent = 0
    for m in one_per_event([m for m in measures if m['event'].group == 'crise' and m['relation'] == 'même pays'
                            and not m['event'].confusion and m['windows'][DECISION_WINDOW]['return'] is not None]):
        value = m['windows'][DECISION_WINDOW]['return']
        cls, _ = regime_of(classes, m['row'], m['event'].day)
        if cls is None:
            absent += 1
            continue
        groups.setdefault(cls, []).append(value)
    out = {cls: {'n': len(v), 'median': round(statistics.median(v), 4)} for cls, v in sorted(groups.items())}
    out['sans classe'] = {'n': absent}
    return out


# --- précurseur (P10) ------------------------------------------------------------------------------------------------------

def precursor(prices: Prices, rng: random.Random, events: Sequence[Event] = EVENTS) -> Dict:
    out = {}
    for n_sessions in PRECURSOR_N:
        followed, total, per_country = 0, 0, {}
        for cc in sorted({e.country for e in events if e.group == 'defiance'}):
            symbol = next((s for s in own_markets(cc) if prices.closes.get(s)), None)
            if not symbol:
                continue
            crises = sorted(b + 1 for e in events if e.group == 'crise' and e.country == cc
                            for b in [prices.base(symbol, shock_instant(e))] if b is not None)
            defiances = [b + 1 for e in events if e.group == 'defiance' and e.country == cc
                         for b in [prices.base(symbol, shock_instant(e))] if b is not None]
            hits = sum(1 for d in defiances if any(d < c <= d + n_sessions for c in crises))
            followed, total = followed + hits, total + len(defiances)
            per_country[cc] = {'symbol': symbol, 'defiances': len(defiances), 'followed': hits,
                               'crises': crises, 'sessions': len(prices.closes[symbol])}
        if not total:
            out[n_sessions] = {'status': 'insuffisante', 'reason': 'aucune défiance mesurée'}
            continue
        shares = []
        for _ in range(DRAWS):
            h = 0
            for cc, info in per_country.items():
                for _d in range(info['defiances']):
                    d = rng.randrange(1, info['sessions'])
                    h += any(d < c <= d + n_sessions for c in info['crises'])
            shares.append(h / total)
        p95 = _percentile(shares, PRECURSOR_PERCENTILE)
        share = followed / total
        out[n_sessions] = {'defiances': total, 'followed': followed, 'share': round(share, 4),
                           'placebo_p95': round(p95, 4), 'status': 'soutenue' if share > p95 else 'non soutenue',
                           'by_country': {cc: {k: v for k, v in i.items() if k not in ('crises', 'sessions')}
                                          for cc, i in per_country.items()}}
    return out


# --- répercussions intérieures des crises interétatiques (P11) ---------------------------------------------------------------

GED_URL = 'https://ucdp.uu.se/downloads/ged/ged261-csv.zip'      # GED 26.1 (1989-2025), public ; l'API exige un jeton
GED_TYPES = ('2', '3')                   # non étatique, unilatérale (contre des civils) : violences mortelles seulement
REPERCUSSION_DAYS = 14
HDX_KINDS = ('civilian_targeting', 'demonstration')
HDX_NAMES = {'IN': 'India', 'CN': 'China', 'TR': 'Turkey', 'TW': 'Taiwan', 'JP': 'Japan', 'US': 'United States',
             'KZ': 'Kazakhstan', 'HK': 'Hong Kong'}


def parse_ged(zip_bytes: bytes, countries: Iterable[str]) -> Tuple[Dict[str, List[date]], date]:
    """{pays ISO2: dates des événements non étatiques et unilatéraux}, dernier jour couvert ; pays lus par
    `conflicts.UCDP_STATES` (code Gleditsch-Ward → ISO2)."""
    import csv
    import io
    import zipfile
    from Flask.modules.game_theory.conflicts import UCDP_STATES
    wanted = set(countries)
    gw = {code: iso for code, (_name, iso) in UCDP_STATES.items() if iso in wanted}
    archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
    name = next(n for n in archive.namelist() if n.endswith('.csv'))
    out: Dict[str, List[date]] = {cc: [] for cc in wanted}
    last = date.min
    for row in csv.DictReader(io.TextIOWrapper(archive.open(name), encoding='utf-8')):
        day = date.fromisoformat(row['date_start'][:10])
        last = max(last, day)
        cc = gw.get(row.get('country_id', '').strip())
        if cc and row.get('type_of_violence') in GED_TYPES:
            out[cc].append(day)
    return {cc: sorted(v) for cc, v in out.items()}, last


def repercussions_ged(ged: Optional[Dict[str, List[date]]], coverage_end: Optional[date], why: Optional[str] = None,
                      events: Sequence[Event] = EVENTS) -> Dict:
    """Événements du GED dans les 14 jours après le choc, contre les fenêtres de 14 jours du pays dont le début est à
    plus de 20 jours de tout choc du pays (borne basse : violences mortelles seulement). Lecture publiée, sans règle."""
    if ged is None:
        return {'status': 'absent', 'reason': why or 'GED non lu'}
    first = date(1989, 1, 1)
    # Le GED couvre tous les pays : un compte nul dans sa couverture est une vraie mesure (aucun événement enregistré),
    # pas une absence ; hors de sa couverture, le compte est absent avec sa raison.
    out = {'source': f'UCDP GED 26.1, types {", ".join(GED_TYPES)} (borne basse : événements mortels ; un zéro dans la '
                     f'couverture est mesuré)',
           'coverage_end': coverage_end.isoformat(), 'events': [], 'placebo': {}}
    for cc in sorted({r for e in events if e.group == 'interetatique' for r in e.parties if r in ged}):
        days = ged[cc]
        shocks = [date.fromisoformat(e.day) for e in events if cc in e.parties or e.country == cc]
        counts, d = [], first
        while d + timedelta(days=REPERCUSSION_DAYS - 1) <= coverage_end:
            if all(abs((d - s).days) > PLACEBO_GAP for s in shocks):
                counts.append(bisect_left(days, d + timedelta(days=REPERCUSSION_DAYS)) - bisect_left(days, d))
            d += timedelta(days=1)
        out['placebo'][cc] = {'windows': len(counts), 'median': statistics.median(counts) if counts else None,
                              'p75': _percentile(counts, 75)}
        for e in events:
            if e.group != 'interetatique' or cc not in e.parties:
                continue
            start = date.fromisoformat(e.day)
            if start + timedelta(days=REPERCUSSION_DAYS - 1) > coverage_end:
                out['events'].append({'country': cc, 'day': e.day, 'label': e.label, 'count': None,
                                      'absent': f'après la couverture du GED ({coverage_end.isoformat()})'})
                continue
            n = bisect_left(days, start + timedelta(days=REPERCUSSION_DAYS)) - bisect_left(days, start)
            out['events'].append({'country': cc, 'day': e.day, 'label': e.label, 'count': n})
    return out


def repercussions_hdx(monthly: Dict[Tuple[str, str], Dict], errors: Dict[Tuple[str, str], str],
                      events: Sequence[Event] = EVENTS) -> Dict:
    """ACLED par HDX, agrégé par mois : événements du mois du choc et du suivant, contre les paires de mois du pays sans
    choc de l'étude. monthly : {(pays, fichier): {(année, mois): {'events': n}}} ; un fichier illisible est absent."""
    out = {'source': 'ACLED par HDX, agrégats mensuels (civilian_targeting, demonstration)', 'events': [],
           'placebo': {}, 'absent': {f'{cc}/{kind}': why for (cc, kind), why in sorted(errors.items())}}

    def nxt(ym):
        return (ym[0] + (ym[1] == 12), ym[1] % 12 + 1)

    for (cc, kind), totals in sorted(monthly.items()):
        if not totals:
            continue
        shock_months = {(int(e.day[:4]), int(e.day[5:7])) for e in events if cc in e.parties or e.country == cc}
        months = sorted(totals)
        pairs = [totals[m]['events'] + totals.get(nxt(m), {}).get('events', 0) for m in months[:-1]
                 if m not in shock_months and nxt(m) not in shock_months]
        out['placebo'][f'{cc}/{kind}'] = {
            'pairs': len(pairs), 'median': statistics.median(pairs) if pairs else None,
            'p75': _percentile(pairs, 75), 'first': f'{months[0][0]}-{months[0][1]:02d}'}
        for e in events:
            if e.group != 'interetatique' or cc not in e.parties:
                continue
            m0 = (int(e.day[:4]), int(e.day[5:7]))
            if m0 not in totals or nxt(m0) not in totals:
                out['events'].append({'country': cc, 'kind': kind, 'day': e.day, 'label': e.label, 'count': None,
                                      'absent': 'mois hors du fichier'})
                continue
            out['events'].append({'country': cc, 'kind': kind, 'day': e.day, 'label': e.label,
                                  'count': totals[m0]['events'] + totals[nxt(m0)]['events']})
    return out


def load_repercussions() -> Tuple[Dict, Dict]:
    """Télécharge le GED et lit ACLED par HDX (connecteur existant) ; un échec est écrit, jamais remplacé."""
    import requests
    countries = sorted({p for e in EVENTS if e.group == 'interetatique' for p in e.parties})
    try:
        r = requests.get(GED_URL, timeout=300, headers={'User-Agent': 'GeopolAnalytics/1.0 (multibloc study)'})
        r.raise_for_status()
        ged, end = parse_ged(r.content, countries)
        ged_out = repercussions_ged(ged, end)
    except Exception as e:
        ged_out = repercussions_ged(None, None, f'échec : {e}'[:200])
    monthly, errors = {}, {}
    try:
        from Flask.security_governance.acled_hdx_connector import ACLEDHDXConnector
        connector = ACLEDHDXConnector()
    except Exception as e:
        connector, errors[('*', '*')] = None, f'connecteur indisponible : {e}'[:200]
    for cc in countries:
        name = HDX_NAMES.get(cc)
        for kind in HDX_KINDS:
            if connector is None or not name:
                errors[(cc, kind)] = errors.get(('*', '*')) or 'pays sans fichier HDX connu'
                continue
            try:
                monthly[(cc, kind)] = {ym: {'events': v['events']} for ym, v in
                                       connector.get_monthly_totals(name, kind).items()}
            except Exception as e:
                errors[(cc, kind)] = f'{type(e).__name__}: {e}'[:200]
    return ged_out, repercussions_hdx(monthly, errors)


# --- passage complet -----------------------------------------------------------------------------------------------------

def _plain(m: Dict) -> Dict:
    e = m['event']
    return {'country': e.country, 'parties': list(e.parties), 'group': e.group, 'kind': e.kind, 'day': e.day,
            'moment': e.moment, 'label': e.label, 'confusion': e.confusion, 'row': m['row'], 'symbol': m['symbol'],
            'relation': m['relation'], 'windows': m['windows']}


def summary(result: Dict) -> Dict:
    """Ce que l'auteur lit d'abord : cases soutenues contre le hasard, décisions par pays, précurseur."""
    out = {g: {'cases': len(result[g]['cells']), 'soutenues': result[g]['supported'],
               'attendues_par_hasard': result[g]['expected_by_chance'],
               'soutenues_detail': [(c['row'], c['symbol'], c['relation'], c.get('median'), c['n'])
                                    for c in result[g]['cells'] if c['status'] == 'soutenue']}
           for g in ('crise', 'defiance', 'interetatique')}
    out['decisions'] = {cc: (d['status'], d['basis'], d.get('class'), d.get('n'), d.get('median'), d['omega'])
                        for cc, d in result['decisions']['countries'].items()}
    out['precurseur'] = {n: {k: v for k, v in p.items() if k != 'by_country'} for n, p in result['precursor'].items()}
    out['series_errors'] = result['series_errors']
    return out


def run(prices: Prices, relations: Relations, classes: Optional[Dict] = None, omega_weight: Optional[Dict] = None,
        events: Sequence[Event] = EVENTS) -> Dict:
    rng = random.Random(SEED)
    measures = measure(prices, relations, events)
    out = {'protocol': 'addendum 103', 'events': len(events), 'measures': [_plain(m) for m in measures]}
    for group in ('crise', 'defiance', 'interetatique'):
        main = cells(prices, measures, group, rng)
        expected = sum(c['null_support'] for c in main if c['null_support'] is not None)
        out[group] = {'cells': main, 'supported': sum(c['status'] == 'soutenue' for c in main),
                      'expected_by_chance': round(expected, 2),
                      'variants': {v: cells(prices, measures, group, rng, v) for v in ('avec_confusion', 'sans_voisins')}}
    out['decisions'] = decisions(prices, measures, classes, rng)
    out['regimes'] = regime_medians(measures, classes)
    out['precursor'] = precursor(prices, rng, events)
    out['omega_conflict_weight'] = omega_weight
    control = measure(prices, relations, [e for e in events if e.country == 'CN' or 'CN' in e.parties], CONTROL)
    out['control_csi300'] = [_plain(m) for m in control]
    out['series_errors'] = {s: prices.reason(s) for s in list(MARKETS) + list(CONTROL) if prices.reason(s)}
    return out


def load(store) -> Prices:
    closes, errors = {}, {}
    for symbol in list(MARKETS) + list(CONTROL):
        try:
            closes[symbol] = store.closes(ARCHIVE_SOURCE, symbol)
        except Exception as exc:
            closes[symbol], errors[symbol] = [], f'{type(exc).__name__}: {exc}'[:200]
    return Prices(closes, errors)


def load_context(prices: Prices) -> Tuple[Relations, Optional[Dict], Dict]:
    """Blocs (référence), conflits interétatiques de l'ACD, classes V-Dem, poids conflit → marchés d'OMEGA ; une source
    en échec est notée, jamais remplacée."""
    import requests
    from Flask.lib import blocs, regimes
    notes: Dict[str, object] = {}
    try:
        from Flask.modules.investo_meter.conflict_index import fetch_ucdp_acd
        rows, version = fetch_ucdp_acd(requests.Session(), datetime.now(timezone.utc))
        dyads, notes['acd'] = acd_dyads(rows), version
    except Exception as e:
        dyads, notes['acd'] = None, f'échec : {e}'
    sessions = {cc: prices.days.get(own_markets(cc)[0]) or [] for cc in COUNTRY_TZ if own_markets(cc)}
    relations = Relations(blocs.seed()['members'], dyads, sessions=sessions)
    r = regimes.fetch()
    notes['regimes'] = {'success': r['success'], 'last_year': r.get('last_year'), 'error': r.get('error')}
    try:
        from Flask.lib.omega_knowledge import PROPAGATION_MATRIX
        notes['omega_conflict_weight'] = PROPAGATION_MATRIX.get(('conflict', 'financial'))
    except Exception as e:
        notes['omega_conflict_weight'] = f'non lu : {e}'
    return relations, (r.get('classes') if r['success'] else None), notes


# Sur le serveur : python -m Flask.modules.archive.multibloc_study [fichier.json]
# Le résultat complet (plus d'un mégaoctet) est écrit dans le fichier ; le résumé est imprimé.
if __name__ == '__main__':
    import sys
    from Flask.modules.archive.store import PgArchiveStore
    prices = load(PgArchiveStore())
    relations, classes, notes = load_context(prices)
    result = run(prices, relations, classes, notes.get('omega_conflict_weight'))
    result['repercussions_ged'], result['repercussions_hdx'] = load_repercussions()
    result['context'] = notes
    path = sys.argv[1] if len(sys.argv) > 1 else 'multibloc_study.json'
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1, default=str)
    print(json.dumps({'fichier': path, 'contexte': notes, **summary(result),
                      'ged': {k: v for k, v in result['repercussions_ged'].items() if k != 'events'},
                      'hdx_absent': result['repercussions_hdx'].get('absent')},
                     ensure_ascii=False, indent=1, default=str))
