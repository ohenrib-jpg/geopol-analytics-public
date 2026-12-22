"""
Flask/modules/pattern_engine/market_space.py
Espace de marché du moteur de motifs (P1, phase 2, décisions du 17/10/2026) : la situation de chaque séance depuis
décembre 1998, reconstituée depuis l'archive des prix (`series_archive`, source prices:yfinance), et ce qui a suivi.

Pourquoi un espace séparé de la photographie à 25 dimensions : seules les dimensions qui ne dépendent que des cours se
recalculent pour le passé avec la même formule. Les indices composites (BED, carry, cascade, LSI, concentration, peur
et cupidité, ESI, OMEGA, ICR, PER) reposent sur des sources jamais archivées (instantanés FRED, BOJ, Facteur Z, AIS,
presse) : les recalculer sans elles produirait une autre mesure sous le même nom. Ils restent hors de cet espace, et
une situation historique n'est jamais comparée aux modèles v2 de la photographie.

Deux familles de dimensions :
- rapides, l'état du jour : volatilité, rendements sur 5 séances, corrélations, flux refuges, rotation sectorielle ;
- lentes, la pression qui s'accumule : tendances sur 200 séances, niveau et variation sur un an du taux à 10 ans, pente
  de la courbe, crédit. Sans elles, deux journées calmes se ressembleraient toujours, que le marché soit à l'équilibre
  ou en attente d'une correction (remarque de l'auteur du projet, 17/10/2026).

Règles :
- la situation d'un jour ne lit aucune clôture postérieure à ce jour ;
- la situation du jour se calcule avec le même code que l'historique ;
- une dimension sans donnée vaut None, avec sa raison : absent (série absente ou trop courte), périmé (dernière clôture
  de plus de 7 jours), invraisemblable (taux hors de l'échelle en pourcentage) ;
- les suites se mesurent comme dans outcome_tracker : dernière clôture du jour, première clôture à l'horizon.
"""

import math
from bisect import bisect_left, bisect_right
from datetime import date, datetime, time, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from .models import normalize_feature

SPACE_VERSION = 1
ARCHIVE_SOURCE = 'prices:yfinance'
CALENDAR_SYMBOL = 'SPY'                 # une situation par séance de la Bourse de New York
LIBRARY_START = date(1998, 12, 1)       # lancement des ETF sectoriels SPDR (XLK, XLP, XLV)
MAX_STALE_DAYS = 7
TREND_WINDOW, SHORT, YEAR_SESSIONS = 200, 5, 250
CORR_WINDOW = 21                        # comme precompute_correlations (rendements sur séances communes)
GOLD_RATE = {'window': 30, 'min_common': 20, 'min_points': 15, 'span_days': 92}   # comme compute_gold_rate_correlation
YIELD_PLAUSIBLE = (-1.0, 20.0)          # % : hors de cette échelle, le cours n'est pas lu comme un taux
MIN_SPACE_COVERAGE = 0.5
HORIZONS = (7, 14, 30, 90)              # 90 jours : les effets lents (taux, crédit, consommation)
OUTCOME_SYMBOLS = {'spy': 'SPY', 'vix': '^VIX', 'tnx': '^TNX', 'gold': 'GC=F', 'btc': 'BTC-USD'}
OUTCOME_LOOKBACK_DAYS, OUTCOME_GRACE_DAYS = 10, 10

FAST, SLOW = 'rapide', 'lente'

# (nom, famille, min, max, symboles, description) ; poids égaux, fixés a priori
FEATURES = (
    ('vix_level', FAST, 10, 80, ('^VIX',), 'VIX, clôture'),
    ('vix_term', FAST, 0.7, 1.3, ('^VIX', '^VIX3M'), 'VIX / VIX à 3 mois (> 1 : tension immédiate)'),
    ('spx_5d', FAST, -10, 10, ('SPY',), 'S&P 500 (SPY), rendement sur 5 séances, %'),
    ('spy_tlt_corr', FAST, -1, 1, ('SPY', 'TLT'), 'corrélation SPY / TLT sur 21 séances communes'),
    ('gold_rate_corr', FAST, -1, 1, ('GC=F', '^TNX'), 'corrélation or / taux à 10 ans sur 30 jours'),
    ('sector_rotation', FAST, 0, 100, ('XLK', 'XLP', 'XLV'), 'rotation technologie → défensives sur 5 séances'),
    ('breadth_5d', FAST, -5, 5, ('RSP', 'SPY'), 'S&P équipondéré moins S&P, 5 séances, points'),
    ('small_large_5d', FAST, -5, 5, ('^RUT', '^GSPC'), 'Russell 2000 moins S&P 500, 5 séances, points'),
    ('chf_5d', FAST, -5, 5, ('EURCHF=X',), 'franc suisse contre euro, 5 séances, % (hausse = refuge)'),
    ('gold_5d', FAST, -10, 10, ('GC=F',), 'or, 5 séances, %'),
    ('usd_5d', FAST, -5, 5, ('DX-Y.NYB',), 'indice dollar, 5 séances, %'),
    ('bdry_5d', FAST, -20, 20, ('BDRY',), 'fret vrac sec (BDRY), 5 séances, % (pas le fret conteneurs)'),
    ('spx_trend_gap', SLOW, -30, 30, ('SPY',), 'S&P 500 contre sa moyenne 200 séances, %'),
    ('gold_trend_gap', SLOW, -15, 15, ('GC=F',), 'or contre sa moyenne 200 séances, %'),
    ('sox_trend_gap', SLOW, -30, 30, ('SOXX',), 'semi-conducteurs contre leur moyenne 200 séances, %'),
    ('btc_trend_gap', SLOW, -50, 50, ('BTC-USD',), 'bitcoin contre sa moyenne 200 séances, %'),
    ('oil_trend_gap', SLOW, -50, 50, ('CL=F',), 'pétrole WTI contre sa moyenne 200 séances, %'),
    ('usd_trend_gap', SLOW, -15, 15, ('DX-Y.NYB',), 'indice dollar contre sa moyenne 200 séances, %'),
    ('credit_trend_gap', SLOW, -10, 10, ('HYG', 'LQD'), 'haut rendement / qualité contre sa moyenne 200 séances, %'),
    ('y10_level', SLOW, 0, 8, ('^TNX',), 'taux à 10 ans, %'),
    ('y10_change_1y', SLOW, -3, 3, ('^TNX',), 'taux à 10 ans, variation sur 250 séances, points'),
    ('curve_10y_3m', SLOW, -2, 4, ('^TNX', '^IRX'), 'taux à 10 ans moins taux à 13 semaines, points'),
)
FEATURE_NAMES = tuple(f[0] for f in FEATURES)
WEIGHTS = tuple(1.0 for _ in FEATURES)


def space_symbols() -> Tuple[str, ...]:
    symbols = {s for f in FEATURES for s in f[4]} | set(OUTCOME_SYMBOLS.values()) | {CALENDAR_SYMBOL}
    return tuple(sorted(symbols))


class Series:
    """Clôtures d'un actif, dans l'ordre chronologique, avec sommes cumulées (moyennes mobiles en temps constant)."""

    def __init__(self, points, numeric: bool = True):
        self.days = [d for d, _ in points]
        self.prices = [float(p) for _, p in points] if numeric else [p for _, p in points]
        self._cum = [0.0]
        for p in self.prices if numeric else ():
            self._cum.append(self._cum[-1] + p)

    def __len__(self):
        return len(self.days)

    def index(self, day: date) -> int:
        """Indice de la dernière clôture du jour ou d'avant ; -1 s'il n'y en a pas."""
        return bisect_right(self.days, day) - 1

    def mean(self, i: int, window: int) -> float:
        return (self._cum[i + 1] - self._cum[i + 1 - window]) / window


def _merged(a: Series, b: Series, combine, numeric: bool) -> Series:
    """Série des seules séances communes à deux actifs (calendriers différents : rien n'est inventé pour un marché
    fermé)."""
    other = dict(zip(b.days, b.prices))
    return Series([(d, combine(p, other[d])) for d, p in zip(a.days, a.prices) if d in other], numeric=numeric)


def _pearson(xs: List[float], ys: List[float]) -> Optional[float]:
    n = len(xs)
    if n < 2:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None
    return round(sxy / math.sqrt(sxx * syy), 3)


def _absent(reason, as_of=None):
    return None, {'status': reason, 'as_of': as_of.isoformat() if as_of else None}


def _measured(value, as_of):
    return value, {'status': 'measured', 'as_of': as_of.isoformat()}


class MarketData:
    """Toutes les séries de l'espace, chargées une fois. `situation(jour)` et `outcomes(jour)` ne lisent que ce
    qu'elles ont le droit de lire."""

    def __init__(self, closes_by_symbol: Dict[str, list], errors: Optional[Dict[str, str]] = None):
        self.series = {s: Series(points or []) for s, points in closes_by_symbol.items()}
        self.errors = dict(errors or {})
        self._pairs = {}

    def get(self, symbol: str) -> Series:
        return self.series.get(symbol) or Series([])

    def pair(self, a: str, b: str, kind: str) -> Series:
        key = (a, b, kind)
        if key not in self._pairs:
            combine = (lambda x, y: (x, y)) if kind == 'both' else (lambda x, y: x / y)
            self._pairs[key] = _merged(self.get(a), self.get(b), combine, numeric=kind != 'both')
        return self._pairs[key]

    # ── accès élémentaires : (valeur ou None, provenance) ──
    def _fresh(self, s: Series, day: date):
        i = s.index(day)
        if i < 0:
            return None, _absent('absent')[1]
        if (day - s.days[i]).days > MAX_STALE_DAYS:
            return None, _absent('stale', s.days[i])[1]
        return i, None

    def last(self, symbol: str, day: date):
        s = self.get(symbol)
        i, why = self._fresh(s, day)
        return (None, why) if i is None else _measured(s.prices[i], s.days[i])

    def change(self, symbol: str, day: date, sessions: int = SHORT):
        s = self.get(symbol)
        i, why = self._fresh(s, day)
        if i is None:
            return None, why
        if i < sessions:
            return _absent('absent', s.days[i])
        return _measured(round((s.prices[i] / s.prices[i - sessions] - 1) * 100, 3), s.days[i])

    def trend_gap(self, s: Series, day: date, window: int = TREND_WINDOW):
        i, why = self._fresh(s, day)
        if i is None:
            return None, why
        if i + 1 < window:
            return _absent('absent', s.days[i])
        mean = s.mean(i, window)
        return _measured(round((s.prices[i] / mean - 1) * 100, 3), s.days[i]) if mean > 0 else _absent('absent')

    def rate(self, symbol: str, day: date, back: int = 0):
        """Taux en % (clôture d'un indice de rendement), et sa valeur `back` séances plus tôt."""
        s = self.get(symbol)
        i, why = self._fresh(s, day)
        if i is None:
            return None, why
        if i < back:
            return _absent('absent', s.days[i])
        values = (s.prices[i], s.prices[i - back])
        if not all(YIELD_PLAUSIBLE[0] <= v <= YIELD_PLAUSIBLE[1] for v in values):
            return _absent('implausible', s.days[i])
        return _measured(values, s.days[i])

    def correlation(self, a: str, b: str, day: date, window: int = CORR_WINDOW):
        """Comme precompute_correlations : rendements entre séances communes, les `window` derniers, au moins
        max(10, window // 2)."""
        s = self.pair(a, b, 'both')
        i, why = self._fresh(s, day)
        if i is None:
            return None, why
        rows = s.prices[max(0, i - window):i + 1]
        if len(rows) - 1 < max(10, window // 2):
            return _absent('absent', s.days[i])
        ra = [rows[k][0] / rows[k - 1][0] - 1 for k in range(1, len(rows))]
        rb = [rows[k][1] / rows[k - 1][1] - 1 for k in range(1, len(rows))]
        rho = _pearson(ra, rb)
        return _measured(rho, s.days[i]) if rho is not None else _absent('absent', s.days[i])

    def gold_rate_correlation(self, day: date):
        """Comme compute_gold_rate_correlation : rendements de chaque série sur ~3 mois, dates communes, les 30
        dernières."""
        g, t = self.get('GC=F'), self.get('^TNX')
        ig, why_g = self._fresh(g, day)
        it, why_t = self._fresh(t, day)
        if ig is None or it is None:
            return None, why_g or why_t
        start = day - timedelta(days=GOLD_RATE['span_days'])

        def returns(s: Series, i: int):
            j = bisect_right(s.days, start)
            return {s.days[k]: s.prices[k] / s.prices[k - 1] - 1 for k in range(max(j + 1, 1), i + 1)}

        rg, rt = returns(g, ig), returns(t, it)
        common = sorted(set(rg) & set(rt))
        as_of = min(g.days[ig], t.days[it])
        if len(common) < GOLD_RATE['min_common']:
            return _absent('absent', as_of)
        common = common[-GOLD_RATE['window']:]
        if len(common) < GOLD_RATE['min_points']:
            return _absent('absent', as_of)
        rho = _pearson([rg[d] for d in common], [rt[d] for d in common])
        return _measured(rho, as_of) if rho is not None else _absent('absent', as_of)

    # ── dimensions ──
    def feature(self, name: str, day: date):
        if name == 'vix_level':
            return self.last('^VIX', day)
        if name == 'vix_term':
            (v, pv), (v3, p3) = self.last('^VIX', day), self.last('^VIX3M', day)
            if v is None or v3 is None:
                return None, pv if v is None else p3
            return _measured(round(v / v3, 4), _older(pv, p3))
        if name == 'spx_5d':
            return self.change('SPY', day)
        if name == 'spy_tlt_corr':
            return self.correlation('SPY', 'TLT', day)
        if name == 'gold_rate_corr':
            return self.gold_rate_correlation(day)
        if name == 'sector_rotation':
            return self._sector_rotation(day)
        if name in ('breadth_5d', 'small_large_5d'):
            a, b = ('RSP', 'SPY') if name == 'breadth_5d' else ('^RUT', '^GSPC')
            (ca, pa), (cb, pb) = self.change(a, day), self.change(b, day)
            if ca is None or cb is None:
                return None, pa if ca is None else pb
            return _measured(round(ca - cb, 3), _older(pa, pb))
        if name == 'chf_5d':
            value, prov = self.change('EURCHF=X', day)
            return (None, prov) if value is None else (round(-value, 3), prov)    # EUR/CHF baisse = franc qui monte
        if name in ('gold_5d', 'usd_5d', 'bdry_5d'):
            return self.change({'gold_5d': 'GC=F', 'usd_5d': 'DX-Y.NYB', 'bdry_5d': 'BDRY'}[name], day)
        if name in _TREND_SYMBOL:
            return self.trend_gap(self.get(_TREND_SYMBOL[name]), day)
        if name == 'credit_trend_gap':
            return self.trend_gap(self.pair('HYG', 'LQD', 'ratio'), day)
        if name == 'y10_level':
            values, prov = self.rate('^TNX', day)
            return (None, prov) if values is None else (round(values[0], 3), prov)
        if name == 'y10_change_1y':
            values, prov = self.rate('^TNX', day, back=YEAR_SESSIONS)
            return (None, prov) if values is None else (round(values[0] - values[1], 3), prov)
        if name == 'curve_10y_3m':
            (ten, p10), (three, p3) = self.rate('^TNX', day), self.rate('^IRX', day)
            if ten is None or three is None:
                return None, p10 if ten is None else p3
            return _measured(round(ten[0] - three[0], 3), _older(p10, p3))
        raise KeyError(name)

    def _sector_rotation(self, day: date):
        """Comme compute_sector_rotation : 50 + 1000 × (moyenne XLP/XLV − XLK) sur 5 séances, borné à 0-100 ; pas de
        score si l'un des trois manque."""
        rets, provs = {}, []
        for sym in ('XLK', 'XLP', 'XLV'):
            value, prov = self.change(sym, day)
            if value is None:
                return None, prov
            rets[sym], provs = value / 100, provs + [prov]
        spread = (rets['XLP'] + rets['XLV']) / 2 - rets['XLK']
        return _measured(round(max(0.0, min(100.0, 50 + spread * 1000)), 1), _older(*provs))

    def situation(self, day: date) -> dict:
        """Valeurs brutes, vecteur normalisé (None = non mesuré), couverture et provenance d'une séance."""
        values, provenance = {}, {}
        for name, _family, _lo, _hi, _symbols, _label in FEATURES:
            values[name], provenance[name] = self.feature(name, day)
        vector = [normalize_feature(values[f[0]], f[2], f[3]) for f in FEATURES]
        return {'day': day, 'values': values, 'vector': vector, 'coverage': space_coverage(vector),
                'provenance': provenance, 'space_version': SPACE_VERSION}

    # ── suites ──
    def _base(self, s: Series, day: date):
        i = s.index(day)
        if i < 0 or (day - s.days[i]).days > OUTCOME_LOOKBACK_DAYS:
            return None
        return s.days[i], s.prices[i]

    def _after(self, s: Series, target: date):
        j = bisect_left(s.days, target)
        if j >= len(s) or (s.days[j] - target).days > OUTCOME_GRACE_DAYS:
            return None
        return s.days[j], s.prices[j]

    def outcomes(self, day: date) -> Dict[int, dict]:
        """Pour chaque horizon : variations du S&P (%), du VIX (points), du 10 ans (points), de l'or et du BTC (%),
        dates de base et d'arrivée du S&P. Statut `pending` tant que la clôture de l'horizon peut encore arriver,
        `absent` si l'archive a un trou."""
        cal = self.get(CALENDAR_SYMBOL)
        last_day = cal.days[-1] if len(cal) else None
        out = {}
        for horizon in HORIZONS:
            target = day + timedelta(days=horizon)
            entry = {'status': None, 'base_date': None, 'outcome_date': None}
            for name, symbol in OUTCOME_SYMBOLS.items():
                s = self.get(symbol)
                base, after = self._base(s, day), self._after(s, target)
                change = None
                if base and after:
                    if name in ('vix', 'tnx'):
                        change = round(after[1] - base[1], 3)
                        if name == 'tnx' and not all(YIELD_PLAUSIBLE[0] <= v <= YIELD_PLAUSIBLE[1]
                                                     for v in (base[1], after[1])):
                            change = None
                    else:
                        change = round((after[1] / base[1] - 1) * 100, 3)
                entry[name] = change
                if name == 'spy' and base and after:
                    entry['base_date'], entry['outcome_date'] = base[0].isoformat(), after[0].isoformat()
            if entry['spy'] is not None:
                entry['status'] = 'measured'
            elif last_day is None or last_day < target + timedelta(days=OUTCOME_GRACE_DAYS):
                entry['status'] = 'pending'
            else:
                entry['status'] = 'absent'
            out[horizon] = entry
        return out

    def calendar(self, start: date = LIBRARY_START, end: Optional[date] = None) -> List[date]:
        cal = self.get(CALENDAR_SYMBOL)
        lo = bisect_left(cal.days, start)
        hi = bisect_right(cal.days, end) if end else len(cal)
        return cal.days[lo:hi]


_TREND_SYMBOL = {'spx_trend_gap': 'SPY', 'gold_trend_gap': 'GC=F', 'sox_trend_gap': 'SOXX', 'btc_trend_gap': 'BTC-USD',
                 'oil_trend_gap': 'CL=F', 'usd_trend_gap': 'DX-Y.NYB'}


def _older(*provs) -> date:
    days = [date.fromisoformat(p['as_of']) for p in provs if p and p.get('as_of')]
    return min(days)


def space_coverage(vector) -> float:
    total = sum(WEIGHTS)
    return round(sum(w for v, w in zip(vector, WEIGHTS) if v is not None) / total, 4) if total else 0.0


def load(store, until: Optional[date] = None) -> MarketData:
    """Clôtures de tous les symboles de l'espace. Une série illisible est vide et son erreur est gardée (une panne
    de l'archive ne se lit pas comme une absence de marché)."""
    limit = datetime.combine(until, time.max, tzinfo=timezone.utc) if until else None
    closes, errors = {}, {}
    for symbol in space_symbols():
        try:
            closes[symbol] = store.closes(ARCHIVE_SOURCE, symbol, until=limit)
        except Exception as exc:
            closes[symbol], errors[symbol] = [], f'{type(exc).__name__}: {exc}'[:200]
    return MarketData(closes, errors)


def build_library(data: MarketData, start: date = LIBRARY_START, end: Optional[date] = None) -> List[dict]:
    """Une situation par séance, avec ses suites."""
    library = []
    for day in data.calendar(start, end):
        situation = data.situation(day)
        situation['outcomes'] = data.outcomes(day)
        library.append(situation)
    return library
