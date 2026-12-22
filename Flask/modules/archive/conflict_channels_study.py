"""
Flask/modules/archive/conflict_channels_study.py
Le poids conflit → marchés d'OMEGA (0,75), mesuré par canaux (audit, addendum 111).

Protocole fixé AVANT tout calcul, validé par l'auteur le 14-15/11/2026 (`archive/protocols/conflict_channels.md`, C1 à
C6). Ce module en est la lecture exacte ; une ligne qui s'en écarte est un défaut. Il reprend les briques de l'étude
multi-blocs (séance 0, placebo, règle, tirages) :
- événements (C2) : les 32 crises interétatiques de l'étude multi-blocs (CONFUSION mesurées, hors de l'estimation ;
  variante qui les inclut) et les 15 grandes guerres de C2b (`WARS`) ; groupes lus à part, puis ensemble ;
- heures (C2c) : tout en UTC ; chaque série a sa clôture propre, convertie par son fuseau ; un choc à l'heure inconnue a
  pour base la dernière clôture avant son jour, à l'heure locale du lieu du choc ;
- canaux (C3) : sens attendu fixé d'avance ; le dollar se lit des deux côtés, publié, hors usage ; le yen est une valeur
  refuge (baisse de USD/JPY) sauf pour une crise où le Japon est partie, où il est le change du pays (hausse) ; le change
  de chaque pays partie qui en a un (hausse : la monnaie se déprécie) ;
- règle (C4, miroir de P7) : au moins 5 événements, majorité dans le sens attendu, médiane au-delà du 75e centile du
  placebo (hausse attendue) ou en deçà du 25e (baisse attendue) ; placebo : fenêtres de 5 séances dont la base est à
  plus de 20 séances de tout événement de l'étude ; intervalle bootstrap, probabilité de permutation et nombre de
  canaux soutenus attendu sans aucun effet ;
- extinction (C4) : pour un canal soutenu, rapport des médianes à 20 et à 5 séances et demi-vie implicite.
Une série absente ou trop courte donne une mesure absente, avec sa raison ; jamais un zéro.
"""

import json
import math
import random
import statistics
from datetime import date, datetime, time, timezone
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from Flask.modules.archive import multibloc_study as mb
from Flask.modules.archive.multibloc_events import EVENTS as MULTIBLOC_EVENTS

ARCHIVE_SOURCE = mb.ARCHIVE_SOURCE
WINDOWS = mb.WINDOWS
DECISION_WINDOW = mb.DECISION_WINDOW
MIN_EVENTS = mb.MIN_EVENTS
DRAWS = mb.DRAWS
SEED = mb.SEED
PLACEBO_GAP = mb.PLACEBO_GAP

# Clôtures (C2c, métadonnées de Yahoo relevées le 14/11/2026) : fin de la journée d'une barre, pour que la base précède
# toujours le choc
LONDON_DAY = ('Europe/London', '23:59')
NEW_YORK_DAY = ('America/New_York', '23:59')
CLOSES: Dict[str, Tuple[str, str]] = {
    'BZ=F': NEW_YORK_DAY, 'GC=F': NEW_YORK_DAY, 'DX-Y.NYB': NEW_YORK_DAY,
    '^VIX': ('America/Chicago', '15:15'),
    'ITA': ('America/New_York', '16:00'), 'ACWI': ('America/New_York', '16:00'),
    'USDJPY=X': LONDON_DAY, 'EURCHF=X': LONDON_DAY, 'USDTRY=X': LONDON_DAY, 'USDINR=X': LONDON_DAY,
    'USDTWD=X': LONDON_DAY, 'USDKRW=X': LONDON_DAY, 'USDPKR=X': LONDON_DAY, 'USDKZT=X': LONDON_DAY,
    'USDPHP=X': LONDON_DAY, 'USDCNY=X': LONDON_DAY,
}

# Canaux mondiaux (C3) : (clé, symbole, libellé, sens attendu : +1 hausse, -1 baisse, 0 les deux côtés, hors usage)
GLOBAL_CHANNELS = (
    ('petrole', 'BZ=F', 'Pétrole Brent', 1),
    ('or', 'GC=F', 'Or', 1),
    ('volatilite', '^VIX', 'VIX', 1),
    ('defense', 'ITA', 'ETF aéronautique et défense', 1),
    ('refuge_yen', 'USDJPY=X', 'Yen, valeur refuge (USD/JPY)', -1),
    ('refuge_franc', 'EURCHF=X', 'Franc suisse, valeur refuge (EUR/CHF)', -1),
    ('dollar', 'DX-Y.NYB', 'Indice dollar', 0),
    ('actions_mondiales', 'ACWI', 'MSCI ACWI', -1),
)
# Change de chaque pays partie (C3) : hausse attendue (la monnaie du pays se déprécie face au dollar)
COUNTRY_FX = {'TR': 'USDTRY=X', 'IN': 'USDINR=X', 'TW': 'USDTWD=X', 'KR': 'USDKRW=X', 'PK': 'USDPKR=X',
              'KZ': 'USDKZT=X', 'PH': 'USDPHP=X', 'CN': 'USDCNY=X', 'JP': 'USDJPY=X'}


class War(NamedTuple):
    """Grande guerre de C2b : jour du choc, heure UTC ('HH:MM') ou None (heure inconnue : jour local du lieu `tz`)."""
    day: str
    utc: Optional[str]
    tz: str
    label: str
    parties: Tuple[str, ...]
    variant: bool = False          # variante publiée hors règle (Crimée au 01/03/2014)


# Liste C2b, validée par l'auteur le 15/11/2026 (sources dans le protocole)
WARS: Tuple[War, ...] = (
    War('2003-03-20', '03:16', 'Asia/Baghdad', "Début de l'invasion de l'Irak", ('US', 'GB', 'IQ')),
    War('2008-08-08', None, 'Asia/Tbilisi', 'Guerre russo-géorgienne', ('RU', 'GE')),
    War('2014-02-27', None, 'Europe/Simferopol', 'Prise du parlement et du gouvernement de Crimée', ('RU', 'UA')),
    War('2014-03-01', None, 'Europe/Moscow', 'Le Conseil de la Fédération autorise le recours à la force (variante)',
        ('RU', 'UA'), variant=True),
    War('2019-09-14', '01:00', 'Asia/Riyadh', "Attaque d'Abqaiq et Khurais", ('SA', 'IR', 'YE')),
    War('2020-01-03', None, 'Asia/Baghdad', 'Mort de Qassem Soleimani', ('US', 'IR')),
    War('2022-02-24', '02:55', 'Europe/Moscow', "Invasion de l'Ukraine par la Russie", ('RU', 'UA')),
    War('2023-10-07', '03:30', 'Asia/Jerusalem', 'Attaque du Hamas contre Israël', ('IL', 'PS')),
    War('2023-11-19', None, 'Asia/Aden', 'Saisie du Galaxy Leader, attaques houthies en mer Rouge', ('YE', 'IL')),
    War('2024-01-11', '23:30', 'Asia/Aden', 'Premières frappes américano-britanniques au Yémen', ('US', 'GB', 'YE')),
    War('2024-04-13', '19:30', 'Asia/Tehran', 'Attaque iranienne de drones et de missiles contre Israël', ('IR', 'IL')),
    War('2024-10-01', '16:30', 'Asia/Jerusalem', 'Seconde attaque iranienne contre Israël', ('IR', 'IL')),
    War('2024-10-26', None, 'Asia/Tehran', 'Frappes israéliennes en Iran', ('IL', 'IR')),
    War('2025-06-13', None, 'Asia/Tehran', 'Frappes israéliennes en Iran (guerre de douze jours)', ('IL', 'IR')),
    War('2025-06-22', None, 'Asia/Tehran', 'Frappes américaines sur Fordo, Natanz et Ispahan', ('US', 'IR')),
    War('2026-02-28', '06:10', 'Asia/Tehran', "Guerre des États-Unis et d'Israël contre l'Iran", ('US', 'IL', 'IR')),
)


class Shock(NamedTuple):
    group: str                     # 'interetatique' | 'guerre'
    label: str
    day: str
    instant: datetime              # instant UTC du choc (minuit local du lieu pour une heure inconnue)
    parties: Tuple[str, ...]
    confusion: bool
    variant: bool


def _war_instant(w: War) -> datetime:
    day = date.fromisoformat(w.day)
    if w.utc:
        hh, mm = (int(x) for x in w.utc.split(':'))
        return datetime.combine(day, time(hh, mm), timezone.utc)
    return datetime.combine(day, time(0, 0), ZoneInfo(w.tz)).astimezone(timezone.utc)


def shocks(events=MULTIBLOC_EVENTS, wars: Sequence[War] = WARS) -> List[Shock]:
    """Les chocs de l'étude (C2) : crises interétatiques de l'étude multi-blocs (instant de son P4), puis guerres."""
    out = [Shock('interetatique', e.label, e.day, mb.shock_instant(e), tuple(e.parties), e.confusion, False)
           for e in events if e.group == 'interetatique']
    out += [Shock('guerre', w.label, w.day, _war_instant(w), tuple(w.parties), False, w.variant) for w in wars]
    return out


class ChannelPrices(mb.Prices):
    """Les prix de l'étude multi-blocs, chaque série datée par sa clôture propre (C2c)."""

    def instants(self, symbol: str) -> List[datetime]:
        if symbol not in self._instants:
            tz, hhmm = CLOSES[symbol]
            hh, mm = (int(x) for x in hhmm.split(':'))
            self._instants[symbol] = [datetime.combine(d, time(hh, mm), ZoneInfo(tz)).astimezone(timezone.utc)
                                      for d in self.days.get(symbol) or []]
        return self._instants[symbol]


def channels_of(shock: Shock) -> List[Tuple[str, str, int]]:
    """[(canal, symbole, sens attendu)] d'un choc : les canaux mondiaux, puis le change de chaque partie qui en a un.
    Le yen n'est valeur refuge que si le Japon n'est pas partie ; partie, il est son change (C3)."""
    out = [(key, sym, sign) for key, sym, _label, sign in GLOBAL_CHANNELS
           if not (key == 'refuge_yen' and 'JP' in shock.parties)]
    out += [(f'change_{p}', COUNTRY_FX[p], 1) for p in shock.parties if p in COUNTRY_FX]
    return out


def measure(prices: ChannelPrices, all_shocks: Sequence[Shock]) -> List[Dict]:
    """Une mesure par (choc, canal) : rendements à 1, 5, 20 séances, base, raison d'absence."""
    out = []
    for s in all_shocks:
        for key, symbol, sign in channels_of(s):
            base = prices.base(symbol, s.instant)
            windows = {}
            for k in WINDOWS:
                value, why = prices.window(symbol, base, k)
                windows[k] = {'return': value, 'absent': why}
            out.append({'shock': s, 'channel': 'change_pays' if key.startswith('change_') else key, 'party':
                        key[len('change_'):] if key.startswith('change_') else None, 'symbol': symbol, 'sign': sign,
                        'base': base, 'windows': windows})
    return out


def _bases(prices: ChannelPrices, symbol: str, all_shocks: Sequence[Shock]) -> List[int]:
    return sorted(b for s in all_shocks for b in [prices.base(symbol, s.instant)] if b is not None)


def _rule_signed(returns: Sequence[float], placebo_values: Sequence[float], sign: int, rng: random.Random) -> Dict:
    """P7 dans le sens attendu : une hausse attendue se lit sur les rendements et le placebo de signe inversé (médiane
    au-delà du 75e centile, majorité de hausses) ; un sens à 0 publie la médiane et l'intervalle, sans statut."""
    if sign >= 0:
        flipped = mb.rule([-r for r in returns], [-p for p in placebo_values], rng)
        out = dict(flipped)
        for k in ('median', 'placebo_p25'):
            if out.get(k) is not None:
                out[k] = round(-out[k], 4)
        if 'placebo_p25' in out:
            out['placebo_p75'] = out.pop('placebo_p25')
        if out.get('interval'):
            out['interval'] = [round(-out['interval'][1], 4), round(-out['interval'][0], 4)]
        if 'falls' in out:
            out['in_sense'] = out.pop('falls')
        if sign == 0:
            out['status'] = 'publié, hors usage' if out.get('status') != 'insuffisante' else 'insuffisante'
        return out
    out = mb.rule(returns, placebo_values, rng)
    if 'falls' in out:
        out['in_sense'] = out.pop('falls')
    return out


def _null(n: int, placebo_values: Sequence[float], sign: int, rng: random.Random) -> Optional[float]:
    if sign == 0:
        return None
    return mb.null_support(n, [-p for p in placebo_values] if sign > 0 else list(placebo_values), rng)


def cells(prices: ChannelPrices, measures: List[Dict], all_shocks: Sequence[Shock], group: str, rng: random.Random,
          variant: str = 'principal') -> List[Dict]:
    """Un résultat par canal (et par change de pays) pour un groupe ('interetatique', 'guerre', 'ensemble') ; variantes
    publiées hors règle : 'avec_confusion' (les CONFUSION comprises), 'crimee_01_03' (la Crimée au 01/03/2014 au lieu du
    27/02)."""
    out = []
    keys = sorted({(m['channel'], m['symbol'], m['sign']) for m in measures})
    for channel, symbol, sign in keys:
        chosen = [m for m in measures if m['channel'] == channel and m['symbol'] == symbol and m['sign'] == sign
                  and (group == 'ensemble' or m['shock'].group == group)
                  and (variant == 'avec_confusion' or not m['shock'].confusion)
                  and (not _is_crimea(m['shock']) or m['shock'].variant == (variant == 'crimee_01_03'))]
        returns = [m['windows'][DECISION_WINDOW]['return'] for m in chosen
                   if m['windows'][DECISION_WINDOW]['return'] is not None]
        if not chosen:
            continue
        pl = mb.placebo(prices, symbol, _bases(prices, symbol, all_shocks))
        cell = {'channel': channel, 'symbol': symbol, 'sign': sign, 'group': group,
                'absent': sorted({m['windows'][DECISION_WINDOW]['absent'] for m in chosen
                                  if m['windows'][DECISION_WINDOW]['absent']})}
        cell.update(_rule_signed(returns, pl, sign, rng))
        cell['null_support'] = _null(len(returns), pl, sign, rng)
        cell['extinction'] = extinction(chosen, sign) if cell.get('status') == 'soutenue' else None
        out.append(cell)
    return out


def _is_crimea(s: Shock) -> bool:
    return s.label.startswith('Prise du parlement') or s.variant


def extinction(chosen: List[Dict], sign: int) -> Optional[Dict]:
    """Lecture descriptive d'un canal soutenu : médianes à 5 et 20 séances, rapport, demi-vie implicite (séances) si
    l'effet décroît sans changer de sens (m20 = m5 × 2^(-15/demi-vie))."""
    def med(k):
        vals = [m['windows'][k]['return'] for m in chosen if m['windows'][k]['return'] is not None]
        return statistics.median(vals) if vals else None
    m5, m20 = med(5), med(20)
    out = {'median_5': None if m5 is None else round(m5, 4), 'median_20': None if m20 is None else round(m20, 4),
           'ratio': None, 'half_life_sessions': None}
    if m5 and m20 is not None:
        out['ratio'] = round(m20 / m5, 3)
        if 0 < m20 / m5 < 1:
            out['half_life_sessions'] = round(15 * math.log(2) / math.log(m5 / m20), 1)
    return out


def run(prices: ChannelPrices, events=MULTIBLOC_EVENTS, wars: Sequence[War] = WARS,
        omega_weight: Optional[Dict] = None) -> Dict:
    rng = random.Random(SEED)
    all_shocks = shocks(events, wars)
    measures = measure(prices, all_shocks)
    out = {'protocol': 'addendum 111 (conflict_channels.md)', 'shocks': len(all_shocks),
           'omega_conflict_weight': omega_weight}
    for group in ('interetatique', 'guerre', 'ensemble'):
        main = cells(prices, measures, all_shocks, group, rng)
        expected = sum(c['null_support'] for c in main if c.get('null_support') is not None)
        out[group] = {'cells': main, 'supported': sum(c.get('status') == 'soutenue' for c in main),
                      'expected_by_chance': round(expected, 2),
                      'variants': {v: cells(prices, measures, all_shocks, group, rng, v)
                                   for v in ('avec_confusion', 'crimee_01_03')}}
    out['measures'] = [_plain(m) for m in measures]
    out['series_errors'] = {s: prices.reason(s) for s in CLOSES if prices.reason(s)}
    return out


def _plain(m: Dict) -> Dict:
    s = m['shock']
    return {'group': s.group, 'label': s.label, 'day': s.day, 'instant': s.instant.isoformat(), 'parties': list(s.parties),
            'confusion': s.confusion, 'variant': s.variant, 'channel': m['channel'], 'party': m['party'],
            'symbol': m['symbol'], 'sign': m['sign'], 'windows': m['windows']}


def summary(result: Dict) -> Dict:
    out = {}
    for g in ('interetatique', 'guerre', 'ensemble'):
        out[g] = {'soutenus': result[g]['supported'], 'attendus_par_hasard': result[g]['expected_by_chance'],
                  'canaux': [(c['channel'], c['symbol'], c['sign'], c.get('status'), c.get('n'), c.get('median'),
                              c.get('in_sense'), c.get('permutation')) for c in result[g]['cells']]}
    out['extinction'] = {c['channel'] + ':' + c['symbol']: c['extinction'] for c in result['ensemble']['cells']
                         if c.get('extinction')}
    out['series_errors'] = result['series_errors']
    return out


def load(store) -> ChannelPrices:
    closes, errors = {}, {}
    for symbol in CLOSES:
        try:
            closes[symbol] = store.closes(ARCHIVE_SOURCE, symbol)
        except Exception as exc:
            closes[symbol], errors[symbol] = [], f'{type(exc).__name__}: {exc}'[:200]
    return ChannelPrices(closes, errors)


# Sur le serveur : python -m Flask.modules.archive.conflict_channels_study [fichier.json]
if __name__ == '__main__':
    import sys
    from Flask.modules.archive.store import PgArchiveStore
    prices = load(PgArchiveStore())
    try:
        from Flask.lib.omega_knowledge import PROPAGATION_MATRIX
        weight = PROPAGATION_MATRIX.get(('conflict', 'financial'))
    except Exception as e:
        weight = f'non lu : {e}'
    result = run(prices, omega_weight=weight)
    path = sys.argv[1] if len(sys.argv) > 1 else 'conflict_channels_study.json'
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1, default=str)
    print(json.dumps({'fichier': path, 'poids_omega': weight, **summary(result)}, ensure_ascii=False, indent=1,
                     default=str))
