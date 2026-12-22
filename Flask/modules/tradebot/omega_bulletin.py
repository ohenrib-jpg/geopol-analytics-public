"""
Bulletin d'OMEGA : les appréciations directionnelles du moteur d'intelligence notées par les marchés (S2, 14 octobre 2026).

Le Trade-Bot est le rôle financier d'OMEGA. Depuis la v2.2, l'appréciation d'OMEGA entre dans la conviction du moteur v2 avec
un poids de départ de 0,25. Ce poids doit se gagner par la mesure : les marchés servent d'épreuve de réalité aux affirmations
causales d'OMEGA, comme les séries historiques pour les cycles de Turchin.

Protocole, fixé le 14 octobre 2026 avant de voir le moindre résultat (les constantes ci-dessous le portent ; les changer, c'est
écrire un nouveau protocole, daté) :
- Appréciation notée : une appréciation OMEGA dotée d'un sens net (hausse ou baisse), telle qu'archivée au scan
  (tradebot_v2_observations), quand la publication d'OMEGA était fraîche.
- Indépendance : pour un actif, la première appréciation dotée d'un sens de la journée ; elle n'est retenue que si la
  précédente retenue est arrivée à son terme (fenêtres sans recouvrement). Les scans voisins décrivent la même situation.
- Horizon : celui de l'actif, h* séances s'il est mesuré (inertia.py), sinon la durée nominale de sa couche.
- Résultat : entrée à la clôture de la première séance qui suit le jour de l'appréciation (jamais un cours déjà connu),
  sortie h séances plus tard. Réussite : le cours a bougé dans le sens annoncé ; un cours inchangé n'est pas noté.
- Strates : couche OMEGA (distance dans le graphe : rapide jusqu'à 1 saut, moyenne 2, lente 3), domaine (classe d'actif),
  nature de la source principale (cours, pays, approvisionnement, orientation du marché...).
- Critère, par couche : au moins MIN_CALLS appréciations notées ; un taux de réussite significativement supérieur à 50 %
  (test binomial unilatéral, p < ALPHA, soit environ 62 % sur 60) ; et supérieur à celui des tables du moteur v2 sur les
  mêmes appréciations (le sens de leur conviction quand |conviction| ≥ TABLES_MIN).
- Conséquence : critère atteint, le poids d'OMEGA pourra suivre sa précision mesurée (moteur v2.3) ; non atteint dans un
  domaine, ce n'est pas un aveu d'échec mais la boucle de réfutation : le bulletin désigne les distances, les domaines et
  les natures de source qui se trompent, pour corriger le graphe.

Contrefactuel : l'archive rejouée avec et sans OMEGA dans la conviction (replay_v2) ; les paris de chaque moteur sont notés
de la même façon, et leurs désaccords comptés.

Module pur : ni Redis ni PostgreSQL (lecture et publication : omega_bulletin_runner.py).
"""

from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime
from math import comb
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .config import observed_only_family
from .inertia import LAYER_SESSIONS

PROTOCOL_DATE = '2026-10-14'
MIN_CALLS = 60
ALPHA = 0.05
TABLES_MIN = 0.05

LAYER_LABELS = {'fast': 'rapide (1 saut)', 'medium': 'moyenne (2 sauts)', 'slow': 'lente (3 sauts)'}
DOMAINS = {'equity_index': 'actions', 'stock': 'actions', 'strategic_stock': 'actions', 'etf_sector': 'actions',
           'commodity': 'matières premières', 'commodity_future': 'matières premières',
           'etf_strategic': 'matières premières', 'forex': 'devises', 'forex_index': 'devises', 'crypto': 'cryptos'}
VERDICTS = {
    'insufficient': f'moins de {MIN_CALLS} appréciations notées : on attend',
    'not_significant': f'taux de réussite non significativement supérieur à 50 % (p ≥ {ALPHA})',
    'below_tables': 'pas meilleur que les tables du moteur v2 sur les mêmes appréciations',
    'passed': 'critère atteint : le poids d\'OMEGA peut suivre sa précision mesurée',
}


def binomial_p_greater(hits: int, n: int) -> Optional[float]:
    """P(X ≥ hits) pour X ~ B(n, 1/2) : la probabilité d'une telle réussite par le seul hasard (calcul exact)."""
    if n <= 0:
        return None
    return sum(comb(n, k) for k in range(max(0, hits), n + 1)) / (1 << n)


def horizon_of(base_asset: Optional[dict], declared_layer: Optional[str] = None) -> int:
    """Horizon de notation d'un actif, en séances : h* s'il est mesuré, sinon la durée nominale de sa couche."""
    b = base_asset or {}
    if b.get('h_star'):
        return int(b['h_star'])
    layer = b.get('layer_base') or declared_layer or 'medium'
    return LAYER_SESSIONS.get(layer, LAYER_SESSIONS['medium'])


# Rendements et indices de volatilité : classés « equity_index » par le classificateur, ils ne sont pas des actions
# (décision de l'auteur du 05/12/2026, addendum 142 : ^TNX comptait parmi les actions de l'étude de classement)
OBSERVED_DOMAINS = {'rates': 'taux', 'volatility': 'volatilité'}


def domain_of(cfg: Optional[dict]) -> str:
    family = observed_only_family(cfg=cfg)
    if family:
        return OBSERVED_DOMAINS[family]
    return DOMAINS.get((cfg or {}).get('class', ''), 'autre')


def first_daily(calls: Iterable[dict]) -> List[dict]:
    """La première appréciation dotée d'un sens de chaque actif et de chaque jour (UTC), dans l'ordre du temps."""
    seen, out = set(), []
    for c in sorted(calls, key=lambda c: (c['at'], c['asset'])):
        key = (c['asset'], c['at'].date())
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def grade(calls: Iterable[dict], closes: Dict[str, Sequence[Tuple[date, float]]],
          horizons: Dict[str, int]) -> List[dict]:
    """Note des appréciations {'asset', 'at' (datetime), 'side' (+1 / -1), ...} sur des fenêtres sans recouvrement.

    Chaque appréciation retenue reçoit 'status' : 'graded' (avec 'ret' et 'hit'), 'flat' (cours inchangé), 'pending'
    (horizon pas encore atteint) ou 'no_prices' (aucune clôture archivée)."""
    by_asset: Dict[str, List[dict]] = defaultdict(list)
    for c in calls:
        by_asset[c['asset']].append(c)
    out = []
    for asset, items in by_asset.items():
        series = list(closes.get(asset) or [])
        days = [d for d, _ in series]
        h = max(1, int(horizons.get(asset) or LAYER_SESSIONS['medium']))
        free_from = 0                                   # première séance d'entrée admise (fin de la fenêtre précédente)
        for c in sorted(items, key=lambda c: c['at']):
            if not series:
                out.append(dict(c, status='no_prices', horizon=h))
                break
            entry = bisect_right(days, c['at'].date())  # première clôture APRÈS le jour de l'appréciation
            if entry < free_from:
                continue                                # fenêtre précédente encore ouverte : même situation
            exit_ = entry + h
            free_from = exit_
            if exit_ >= len(series):
                out.append(dict(c, status='pending', horizon=h))
                continue
            p0, p1 = series[entry][1], series[exit_][1]
            if not p0 or not p1 or p0 <= 0:
                continue
            ret = p1 / p0 - 1.0
            graded = dict(c, horizon=h, entry_date=days[entry].isoformat(), exit_date=days[exit_].isoformat(),
                          ret=round(ret, 6))
            if ret == 0:
                graded['status'] = 'flat'
            else:
                graded.update(status='graded', hit=(ret > 0) == (c['side'] > 0))
                tables = c.get('tables')
                if tables is not None and abs(tables) >= TABLES_MIN:
                    graded['tables_hit'] = (ret > 0) == (tables > 0)
            out.append(graded)
    return out


def stats(graded: Iterable[dict]) -> dict:
    items = list(graded)
    done = [g for g in items if g.get('status') == 'graded']
    hits = sum(1 for g in done if g['hit'])
    t_done = [g for g in done if 'tables_hit' in g]
    t_hits = sum(1 for g in t_done if g['tables_hit'])
    n = len(done)
    return {'n': n, 'hits': hits, 'rate': round(hits / n, 4) if n else None,
            'p_value': round(binomial_p_greater(hits, n), 5) if n else None,
            'tables_n': len(t_done), 'tables_hits': t_hits,
            'tables_rate': round(t_hits / len(t_done), 4) if t_done else None,
            'pending': sum(1 for g in items if g.get('status') == 'pending'),
            'flat': sum(1 for g in items if g.get('status') == 'flat'),
            'mean_ret_signed': round(sum(g['ret'] * (1 if g['side'] > 0 else -1) for g in done) / n, 6) if n else None}


def verdict(s: dict) -> str:
    if s['n'] < MIN_CALLS:
        return 'insufficient'
    if s['p_value'] is None or s['p_value'] >= ALPHA:
        return 'not_significant'
    if s['tables_rate'] is not None and s['rate'] <= s['tables_rate']:
        return 'below_tables'
    return 'passed'


def by(graded: Sequence[dict], key: str) -> Dict[str, dict]:
    groups: Dict[str, List[dict]] = defaultdict(list)
    for g in graded:
        groups[str(g.get(key) or 'inconnu')].append(g)
    return {k: stats(v) for k, v in sorted(groups.items())}


def bulletin(graded: Sequence[dict], now: Optional[datetime] = None) -> dict:
    """Bulletin publié : par couche (avec le verdict du critère), par domaine, par nature de source, et l'ensemble."""
    layers = {}
    for layer in LAYER_LABELS:
        s = stats(g for g in graded if g.get('layer') == layer)
        layers[layer] = dict(s, label=LAYER_LABELS[layer], verdict=verdict(s), verdict_label=VERDICTS[verdict(s)])
    return {
        'computed_at': (now or datetime.utcnow()).isoformat(),
        'protocol': {'date': PROTOCOL_DATE, 'min_calls': MIN_CALLS, 'alpha': ALPHA, 'tables_min': TABLES_MIN,
                     'sampling': 'première appréciation du jour, fenêtres sans recouvrement',
                     'entry': 'clôture de la première séance après le jour de l\'appréciation'},
        'overall': stats(graded),
        'layers': layers,
        'domains': by(graded, 'domain'),
        'kinds': by(graded, 'kind'),
        'first_call': _iso(min((g['at'] for g in graded), default=None)),
        'last_call': _iso(max((g['at'] for g in graded), default=None)),
    }


def _iso(dt) -> Optional[str]:
    return dt.isoformat() if isinstance(dt, (date, datetime)) else dt


def counterfactual(pairs: Iterable[Tuple[str, Optional[str], Optional[str]]]) -> dict:
    """Désaccords entre le moteur avec et sans OMEGA : pairs = (actif, action avec, action sans), une par actif et scan."""
    counts = defaultdict(int)
    for _asset, with_o, without_o in pairs:
        a = with_o if with_o in ('BUY', 'SELL') else None
        b = without_o if without_o in ('BUY', 'SELL') else None
        counts['evaluations'] += 1
        if a and b:
            counts['same_bet' if a == b else 'opposite_bet'] += 1
        elif a:
            counts['bet_only_with_omega'] += 1
        elif b:
            counts['bet_only_without_omega'] += 1
    return dict(counts)
