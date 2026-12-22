"""
Flask/modules/archive/event_study.py
Étude d'événements : la défense américaine face aux crises politiques américaines (audit, addendum 85).

Question (décision de l'auteur du 06/11/2026) : une crise politique pèse-t-elle sur les valeurs de défense comme sur le
reste du marché ? Les contrats signés restent valides ; c'est leur durée qui devient incertaine. Si la défense est
nettement moins frappée, une part de la masse de la crise passe de la preuve négative à l'ignorance, pour la défense.

Protocole fixé AVANT tout résultat (liste validée par l'auteur le 06/11/2026, dates confirmées par lui) :
- événements : `EVENTS`, groupe « crise » pour l'estimation ; « mi_mandat » (gouvernement divisé) mesuré à part, comme
  témoin ; « cas_present » (04/11/2026) mesuré, jamais estimé ; « courte » (fermetures closes dès la première séance) et
  « partielle_hors_defense » (Sécurité intérieure, 2026) comptées seulement (comptabilité simple), sans rendement ;
- séance 0 : première séance au jour du choc ou après ; base : dernière clôture avant la séance 0 ; fenêtre k : de la
  base à la clôture de la séance k (k = 1, 5, 20) ;
- marché : S&P 500 (^GSPC) ; défense : ITA (iShares U.S. Aerospace & Defense) quand l'archive en a une clôture à la
  base, sinon la moyenne de LMT et NOC ; contrôle : LMT et NOC sur toute la période ;
- placebo : le même écart défense moins marché sur 5 séances, pour toutes les séances à plus de 20 séances de tout
  événement ;
- règle : si le marché baisse sur 5 séances dans la majorité des crises, et si l'écart médian défense moins marché sur
  5 séances dépasse le 75e centile du placebo, f = 1 - médiane(défense) / médiane(marché), bornée à [0, 1], avec son
  intervalle (bootstrap des crises, 5e et 95e centiles) ; sinon, aucun changement (f absent).

Une série absente ou trop courte donne une mesure absente, avec sa raison ; jamais un zéro.
"""

import json
import random
import statistics
from bisect import bisect_left
from datetime import date
from typing import Dict, List, Optional, Tuple

ARCHIVE_SOURCE = 'prices:yfinance'
MARKET = '^GSPC'
DEFENCE_ETF = 'ITA'
DEFENCE_PAIR = ('LMT', 'NOC')
WINDOWS = (1, 5, 20)
DECISION_WINDOW = 5
PLACEBO_GAP = 20                 # séances écartées autour de chaque événement
PLACEBO_PERCENTILE = 75
BOOTSTRAP_DRAWS = 2000
BOOTSTRAP_SEED = 20261106        # fixé avec le protocole : le tirage se rejoue à l'identique

# (séance 0, choc, groupe, intitulé, source de la date)
EVENTS = (
    ('1995-11-14', '1995-11-14', 'crise', "Fermeture de l'État fédéral (14 au 19/11/1995)", 'CRS ; auteur'),
    ('1995-12-18', '1995-12-16', 'crise', "Fermeture de l'État fédéral (16/12/1995 au 06/01/1996)", 'CRS ; auteur'),
    ('1998-12-21', '1998-12-19', 'crise', 'Impeachment de Bill Clinton (vote de la Chambre)', 'auteur'),
    ('2000-11-08', '2000-11-07', 'crise', 'Élection présidentielle contestée (Bush-Gore)', 'auteur'),
    ('2011-08-08', '2011-08-05', 'crise', 'Dégradation de la note des États-Unis par S&P', 'auteur'),
    ('2013-10-01', '2013-10-01', 'crise', "Fermeture de l'État fédéral (01 au 16/10/2013)", 'Wikipédia ; auteur'),
    ('2018-12-24', '2018-12-22', 'crise', "Fermeture de l'État fédéral (22/12/2018 au 25/01/2019)",
     'Wikipédia ; auteur'),
    ('2019-12-19', '2019-12-18', 'crise', 'Premier impeachment de Donald Trump (vote de la Chambre)', 'auteur'),
    ('2020-11-04', '2020-11-03', 'crise', 'Élection présidentielle contestée (2020)', 'auteur'),
    ('2021-01-06', '2021-01-06', 'crise', 'Assaut du Capitole', 'auteur'),
    ('2021-01-13', '2021-01-13', 'crise', 'Second impeachment de Donald Trump (vote de la Chambre)', 'auteur'),
    ('2023-08-02', '2023-08-01', 'crise', 'Dégradation de la note des États-Unis par Fitch', 'auteur'),
    ('2023-10-04', '2023-10-03', 'crise', 'Destitution du président de la Chambre (McCarthy)', 'auteur'),
    ('2025-10-01', '2025-10-01', 'crise', "Fermeture de l'État fédéral (01/10 au 12/11/2025)", 'Wikipédia ; auteur'),
    ('2026-02-02', '2026-01-31', 'crise', "Fermeture partielle de l'État fédéral (31/01 au 03/02/2026)",
     'Wikipédia ; auteur'),
    ('2006-11-08', '2006-11-07', 'mi_mandat', 'Mi-mandat : gouvernement divisé (2006)', 'auteur'),
    ('2010-11-03', '2010-11-02', 'mi_mandat', 'Mi-mandat : gouvernement divisé (2010)', 'auteur'),
    ('2018-11-07', '2018-11-06', 'mi_mandat', 'Mi-mandat : gouvernement divisé (2018)', 'auteur'),
    ('2026-11-04', '2026-11-03', 'cas_present', 'Mi-mandat 2026 et contestation des résultats', 'presse ; auteur'),
    ('2018-01-22', '2018-01-20', 'courte', "Fermeture de l'État fédéral (20 au 22/01/2018)", 'Wikipédia'),
    ('2018-02-09', '2018-02-09', 'courte', "Fermeture de l'État fédéral (09/02/2018, quelques heures)", 'Wikipédia'),
    ('2026-02-17', '2026-02-14', 'partielle_hors_defense',
     'Fermeture de la Sécurité intérieure (14/02 au 30/04/2026)', 'Wikipédia'),
)
MEASURED_GROUPS = ('crise', 'mi_mandat', 'cas_present')

Series = List[Tuple[date, float]]


def _parse(day: str) -> date:
    return date.fromisoformat(day)


class Prices:
    """Clôtures par symbole ; `errors` garde la raison d'une série illisible."""

    def __init__(self, closes: Dict[str, Series], errors: Optional[Dict[str, str]] = None):
        self.closes = {s: sorted(v) for s, v in closes.items()}
        self.days = {s: [d for d, _ in v] for s, v in self.closes.items()}
        self.errors = dict(errors or {})

    def reason(self, symbol: str) -> str:
        return self.errors.get(symbol) or ('série absente de l\'archive' if not self.closes.get(symbol) else '')

    def window(self, symbol: str, start: date, sessions: int) -> Tuple[Optional[float], Optional[str]]:
        """Rendement (%) de la dernière clôture avant `start` à la clôture de la séance `sessions` (séance 0 = première
        séance au jour `start` ou après) ; (None, raison) si la série ne couvre pas la fenêtre."""
        days, series = self.days.get(symbol) or [], self.closes.get(symbol) or []
        if not days:
            return None, self.reason(symbol)
        i0 = bisect_left(days, start)
        if i0 == 0:
            return None, 'aucune clôture avant la séance 0'
        if i0 + sessions >= len(days):
            return None, 'fenêtre au-delà de la dernière séance archivée'
        base, end = series[i0 - 1][1], series[i0 + sessions][1]
        return round((end / base - 1) * 100, 4), None


def defence_return(prices: Prices, start: date, sessions: int) -> Tuple[Optional[float], str]:
    """Rendement de la défense : ITA s'il a une clôture à la base, sinon la moyenne de LMT et NOC (les deux requis)."""
    etf, _ = prices.window(DEFENCE_ETF, start, sessions)
    if etf is not None:
        return etf, DEFENCE_ETF
    pair = [prices.window(s, start, sessions)[0] for s in DEFENCE_PAIR]
    if any(v is None for v in pair):
        return None, 'absent'
    return round(sum(pair) / len(pair), 4), '+'.join(DEFENCE_PAIR)


def measure_event(prices: Prices, event) -> Dict:
    first, shock, group, label, source = event
    start = _parse(first)
    out = {'session0': first, 'shock': shock, 'group': group, 'label': label, 'date_source': source, 'windows': {}}
    for k in WINDOWS:
        mkt, why = prices.window(MARKET, start, k)
        dfc, basis = defence_return(prices, start, k)
        pair = [prices.window(s, start, k)[0] for s in DEFENCE_PAIR]
        control = round(sum(pair) / 2, 4) if all(v is not None for v in pair) else None
        out['windows'][k] = {
            'market': mkt, 'defence': dfc, 'defence_basis': basis if dfc is not None else None,
            'gap': round(dfc - mkt, 4) if mkt is not None and dfc is not None else None,
            'control_lmt_noc': control,
            'absent': None if (mkt is not None and dfc is not None) else (why or 'défense absente'),
        }
    return out


def placebo_gaps(prices: Prices, event_starts: List[date], sessions: int = DECISION_WINDOW) -> List[float]:
    """Écarts défense moins marché sur `sessions` séances, pour chaque séance du marché à plus de PLACEBO_GAP séances
    de tout événement."""
    days = prices.days.get(MARKET) or []
    blocked = set()
    for start in event_starts:
        i0 = bisect_left(days, start)
        blocked.update(range(i0 - PLACEBO_GAP, i0 + PLACEBO_GAP + 1))
    gaps = []
    for i in range(1, len(days) - sessions):
        if i in blocked:
            continue
        mkt, _ = prices.window(MARKET, days[i], sessions)
        dfc, _ = defence_return(prices, days[i], sessions)
        if mkt is not None and dfc is not None:
            gaps.append(dfc - mkt)
    return gaps


def _percentile(values: List[float], q: float) -> Optional[float]:
    if not values:
        return None
    s = sorted(values)
    pos = (len(s) - 1) * q / 100
    lo, hi = int(pos), min(int(pos) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _f(pairs: List[Tuple[float, float]]) -> Optional[float]:
    """f = 1 - médiane(défense) / médiane(marché), bornée à [0, 1] ; None si le marché médian ne baisse pas."""
    mkt = statistics.median(m for m, _ in pairs)
    if mkt >= 0:
        return None
    return min(1.0, max(0.0, 1 - statistics.median(d for _, d in pairs) / mkt))


def decide(crises: List[Dict], placebo: List[float]) -> Dict:
    """Règle de décision fixée avant les résultats (voir le docstring du module)."""
    pairs = [(e['windows'][DECISION_WINDOW]['market'], e['windows'][DECISION_WINDOW]['defence'])
             for e in crises if e['windows'][DECISION_WINDOW]['gap'] is not None]
    out = {'n_crises': len(crises), 'n_measured': len(pairs), 'window': DECISION_WINDOW,
           'placebo_n': len(placebo), 'placebo_p75': _percentile(placebo, PLACEBO_PERCENTILE)}
    if len(pairs) < 3 or out['placebo_p75'] is None:
        return dict(out, f=None, change=False, reason='mesures insuffisantes')
    down = sum(1 for m, _ in pairs if m < 0)
    gap = statistics.median(d - m for m, d in pairs)
    out.update(market_down=down, median_gap=round(gap, 4),
               median_market=round(statistics.median(m for m, _ in pairs), 4),
               median_defence=round(statistics.median(d for _, d in pairs), 4))
    if down * 2 <= len(pairs):
        return dict(out, f=None, change=False, reason='le marché ne baisse pas dans la majorité des crises')
    if gap <= out['placebo_p75']:
        return dict(out, f=None, change=False, reason="l'écart médian ne dépasse pas le 75e centile du placebo")
    f = _f(pairs)
    if f is None:
        return dict(out, f=None, change=False, reason='le marché médian ne baisse pas')
    rng = random.Random(BOOTSTRAP_SEED)
    draws = [_f([rng.choice(pairs) for _ in pairs]) for _ in range(BOOTSTRAP_DRAWS)]
    valid = [d for d in draws if d is not None]
    return dict(out, f=round(f, 3), change=True, reason='règle satisfaite',
                f_interval=[round(_percentile(valid, 5), 3), round(_percentile(valid, 95), 3)] if valid else None,
                bootstrap_valid=len(valid))


def lapse_count(events=EVENTS) -> Dict[int, int]:
    """Comptabilité simple des fermetures de l'État fédéral par année (courtes et partielles comprises)."""
    counts: Dict[int, int] = {}
    for first, _shock, _group, label, _src in events:
        if label.lower().startswith('fermeture'):
            counts[int(first[:4])] = counts.get(int(first[:4]), 0) + 1
    return dict(sorted(counts.items()))


def run(prices: Prices, events=EVENTS) -> Dict:
    measured = [measure_event(prices, e) for e in events if e[2] in MEASURED_GROUPS]
    crises = [m for m in measured if m['group'] == 'crise']
    placebo = placebo_gaps(prices, [_parse(e[0]) for e in events])
    return {'protocol': 'addendum 85', 'market': MARKET, 'defence': f'{DEFENCE_ETF}, sinon {"+".join(DEFENCE_PAIR)}',
            'decision': decide(crises, placebo), 'events': measured, 'lapses_per_year': lapse_count(events),
            'series_errors': {s: prices.reason(s) for s in (MARKET, DEFENCE_ETF) + DEFENCE_PAIR if prices.reason(s)}}


def load(store) -> Prices:
    closes, errors = {}, {}
    for symbol in (MARKET, DEFENCE_ETF) + DEFENCE_PAIR:
        try:
            closes[symbol] = store.closes(ARCHIVE_SOURCE, symbol)
        except Exception as exc:
            closes[symbol], errors[symbol] = [], f'{type(exc).__name__}: {exc}'[:200]
    return Prices(closes, errors)


# Sur le serveur : python -m Flask.modules.archive.event_study
if __name__ == '__main__':
    from Flask.modules.archive.store import PgArchiveStore
    print(json.dumps(run(load(PgArchiveStore())), ensure_ascii=False, indent=1, default=str))
