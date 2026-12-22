"""
Trade-Bot — étude du seuil d'action du moteur v2, en rejeu de l'archive des observations.

Demandée par l'auteur le 27 octobre 2026 : pendant la séance de stress du lundi 26, aucun actif n'a atteint le seuil
d'action (0,30) ; le moteur v2 n'a rien décidé du samedi 24 au mardi 27 alors que ses dix plus fortes convictions
penchaient toutes à la baisse (de −0,19 à −0,29). Prudence ou aveuglement : l'étude le mesure, sans rien changer en
production.

Protocole, fixé le 27 octobre 2026 avant de voir le moindre résultat (les constantes ci-dessous le portent ; les changer,
c'est écrire un nouveau protocole, daté) :
- Rejeu : replay_v2, moteur tel qu'en production (OMEGA compris), conviction lissée de chaque actif à chaque scan archivé.
- Seuils comparés : THRESHOLDS. Pour chacun, la décision du moteur (engine_v2.decide) recalculée à ce seuil, sans
  position ouverte : réfutation et cohérence de l'organisation comprises. Un conflit au-delà du seuil, que le LLM
  arbitrerait, est compté à part et jamais noté : le LLM n'a pas été consulté.
- Pari noté : le premier pari algorithmique (achat ou vente) de chaque actif et de chaque jour, sur des fenêtres sans
  recouvrement ; entrée à la clôture de la première séance qui suit le jour du pari (jamais un cours déjà connu), sortie
  h séances plus tard (h* de l'actif s'il est mesuré, sinon la durée de sa couche) : la notation du bulletin d'OMEGA
  (omega_bulletin.grade). Réussite : le cours a bougé dans le sens du pari.
- Résultat net : rendement dans le sens du pari moins le coût aller-retour du modèle de coûts (frais et glissement aux
  deux jambes) et, pour une vente, l'emprunt des titres sur les jours calendaires détenus.
- Bandes : les paris du seuil le plus bas sont classés par |conviction| au moment du pari. Les bandes sous 0,30 sont ce
  qu'un seuil plus bas ajouterait ; elles se jugent seules, la bande au-delà de 0,30 sert de témoin.
- Critère pour proposer un seuil plus bas : sur sa bande marginale, au moins MIN_CALLS paris notés, une réussite
  significativement supérieure à 50 % (test binomial unilatéral, p < ALPHA) et un résultat net moyen positif. Sinon le
  seuil reste à 0,30. Toute bascule passe par l'auteur, datée dans l'archive des observations.

Commande, en lecture seule (rien n'est écrit) :

    python -m Flask.modules.tradebot.threshold_study [--recent 2026-10-23] [--json]
"""

import argparse
import json
import sys
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Sequence

from . import engine_v2
from . import omega_bulletin as B
from .replay_v2 import WITH_OMEGA, parse_dt, replay

PROTOCOL_DATE = '2026-10-27'
THRESHOLDS = (0.20, 0.25, 0.30)
MIN_CALLS = 60
ALPHA = 0.05

VERDICTS = {
    'insufficient': f'moins de {MIN_CALLS} paris notés : on attend',
    'not_significant': 'réussite non significativement supérieure au hasard',
    'not_profitable': 'réussite significative mais résultat net moyen négatif ou nul',
    'passed': 'critère atteint : un seuil plus bas peut être proposé à l\'auteur',
}


def band_of(conviction: float, thresholds: Sequence[float] = THRESHOLDS) -> str:
    """Bande de |conviction| : '0.20-0.25', '0.25-0.30' ou '>=0.30' (avec les seuils par défaut)."""
    a = abs(conviction)
    ordered = sorted(thresholds)
    for low, high in zip(ordered, ordered[1:]):
        if low <= a < high:
            return f'{low:.2f}-{high:.2f}'
    return f'>={ordered[-1]:.2f}'


def collect(rows: Iterable[dict], tracked: Dict[str, dict], thresholds: Sequence[float] = THRESHOLDS) -> dict:
    """Une passe sur l'archive : pour chaque seuil, le premier pari algorithmique de chaque actif et de chaque jour, et
    les conflits qu'il enverrait au LLM."""
    bets: Dict[float, Dict[tuple, dict]] = {t: {} for t in thresholds}
    conflicts: Dict[float, set] = {t: set() for t in thresholds}
    scans, first, last = set(), None, None
    for observed_at, asset_id, a, out, _om in replay(rows, tracked):
        at = parse_dt(observed_at)
        if at is None:
            continue
        scans.add(observed_at)
        first, last = min(first or at, at), max(last or at, at)
        evaluation, _decision = out[WITH_OMEGA]
        conv = evaluation['conviction']
        inertia = (a or {}).get('inertia') if isinstance((a or {}).get('inertia'), dict) else None
        coherence = (inertia or {}).get('coherence')
        day = (asset_id, at.date())
        for t in thresholds:
            d = engine_v2.decide(conv, evaluation['contributions'], 0, coherence, act=t)
            if d['action'] in ('BUY', 'SELL') and d['path'] == 'algo' and day not in bets[t]:
                bets[t][day] = {'asset': asset_id, 'at': at, 'side': 1 if d['action'] == 'BUY' else -1,
                                'conviction': round(conv['conviction'], 4),
                                'domain': B.domain_of(tracked.get(asset_id, {}))}
            elif d['path'] == 'needs_llm':
                conflicts[t].add(day)
    return {'bets': {t: list(v.values()) for t, v in bets.items()},
            'conflicts': {t: len(v) for t, v in conflicts.items()},
            'scans': len(scans), 'first': first, 'last': last}


def net_return(g: dict, cost_model: dict) -> Optional[float]:
    """Rendement dans le sens du pari, moins l'aller-retour et, pour une vente, l'emprunt des titres."""
    if g.get('status') != 'graded':
        return None
    signed = g['ret'] * (1 if g['side'] > 0 else -1)
    cost = 2 * (cost_model['fees_bps'] + cost_model['slippage_bps']) / 10_000.0
    if g['side'] < 0:
        days = (date.fromisoformat(g['exit_date']) - date.fromisoformat(g['entry_date'])).days
        cost += cost_model['borrow_bps_day'] / 10_000.0 * max(0, days)
    return signed - cost


def summary(graded: Iterable[dict], cost_model: dict) -> dict:
    items = list(graded)
    s = B.stats(items)
    nets = [n for n in (net_return(g, cost_model) for g in items) if n is not None]
    s['mean_net'] = round(sum(nets) / len(nets), 6) if nets else None
    s['net_positive'] = sum(1 for n in nets if n > 0)
    return s


def verdict(s: dict) -> str:
    if s['n'] < MIN_CALLS:
        return 'insufficient'
    if s['p_value'] is None or s['p_value'] >= ALPHA:
        return 'not_significant'
    if s['mean_net'] is None or s['mean_net'] <= 0:
        return 'not_profitable'
    return 'passed'


def study(data: dict, closes: Dict[str, list], horizons: Dict[str, int], cost_model: dict,
          recent_since: Optional[date] = None) -> dict:
    thresholds = sorted(data['bets'])
    per_threshold = {}
    graded_by_t = {}
    for t in thresholds:
        graded = B.grade(data['bets'][t], closes, horizons)
        graded_by_t[t] = graded
        per_threshold[f'{t:.2f}'] = dict(summary(graded, cost_model), conflicts_for_llm=data['conflicts'][t],
                                         domains=_by_domain(graded, cost_model))
    lowest = graded_by_t[thresholds[0]]
    bands = {}
    for g in lowest:
        bands.setdefault(band_of(g['conviction'], thresholds), []).append(g)
    band_stats = {}
    for name, items in sorted(bands.items()):
        s = summary(items, cost_model)
        marginal = not name.startswith('>=')
        band_stats[name] = dict(s, marginal=marginal,
                                **({'verdict': verdict(s), 'verdict_label': VERDICTS[verdict(s)]} if marginal else {}))
    recent = []
    if recent_since:
        for t in thresholds:
            for g in graded_by_t[t]:
                if g['at'].date() >= recent_since:
                    recent.append({'threshold': f'{t:.2f}', 'asset': g['asset'], 'at': g['at'].isoformat(),
                                   'side': 'achat' if g['side'] > 0 else 'vente', 'conviction': g['conviction'],
                                   'status': g['status'],
                                   'signed': None if g.get('ret') is None else round(g['ret'] * g['side'], 6),
                                   'net': (None if net_return(g, cost_model) is None
                                           else round(net_return(g, cost_model), 6))})
    return {
        'protocol': {'date': PROTOCOL_DATE, 'thresholds': list(thresholds), 'min_calls': MIN_CALLS, 'alpha': ALPHA,
                     'cost_model': cost_model.get('version'),
                     'sampling': 'premier pari algorithmique du jour, fenêtres sans recouvrement',
                     'entry': "clôture de la première séance après le jour du pari"},
        'observations': {'scans': data['scans'], 'from': B._iso(data['first']), 'to': B._iso(data['last'])},
        'thresholds': per_threshold,
        'bands': band_stats,
        'recent': sorted(recent, key=lambda r: (r['threshold'], r['at'])),
    }


def _by_domain(graded: List[dict], cost_model: dict) -> Dict[str, dict]:
    groups: Dict[str, List[dict]] = {}
    for g in graded:
        groups.setdefault(g.get('domain') or 'autre', []).append(g)
    return {k: summary(v, cost_model) for k, v in sorted(groups.items())}


def compute(rows: Iterable[dict], tracked: Dict[str, dict], base_assets: Dict[str, dict], store, cost_model: dict,
            recent_since: Optional[date] = None) -> dict:
    from .inertia_runner import asset_symbol
    from .omega_bulletin_runner import load_closes
    data = collect(rows, tracked)
    assets = {c['asset'] for v in data['bets'].values() for c in v}
    symbols = {a: (base_assets.get(a) or {}).get('symbol') or asset_symbol(tracked.get(a, {})) for a in assets}
    horizons = {a: B.horizon_of(base_assets.get(a), tracked.get(a, {}).get('layer')) for a in assets}
    since = (data['first'].date() - timedelta(days=7)) if data['first'] else date.today()
    return study(data, load_closes(store, symbols, since), horizons, cost_model, recent_since)


def _pct(x) -> str:
    return '—' if x is None else f'{x * 100:+.2f} %'


def render(result: dict) -> str:
    """Lecture en français du résultat."""
    o = result['observations']
    lines = [f"Étude des seuils du moteur v2 (protocole du {result['protocol']['date']}) : {o['scans']} scans "
             f"archivés, du {o['from']} au {o['to']}.", '',
             'Par seuil (paris notés, réussite, p, rendement moyen dans le sens du pari, net de coûts) :']
    for t, s in result['thresholds'].items():
        rate = '—' if s['rate'] is None else f"{s['rate'] * 100:.0f} %"
        lines.append(f"  {t} : {s['n']} notés ({s['pending']} en cours), réussite {rate}, p = {s['p_value']}, "
                     f"brut {_pct(s['mean_ret_signed'])}, net {_pct(s['mean_net'])} ; "
                     f"{s['conflicts_for_llm']} conflits laissés au LLM")
    lines += ['', 'Par bande de conviction (paris du seuil le plus bas) :']
    for name, s in result['bands'].items():
        rate = '—' if s['rate'] is None else f"{s['rate'] * 100:.0f} %"
        tail = f" → {s['verdict_label']}" if s.get('marginal') else ' (témoin)'
        lines.append(f"  {name} : {s['n']} notés, réussite {rate}, p = {s['p_value']}, net {_pct(s['mean_net'])}{tail}")
    if result['recent']:
        lines += ['', 'Paris récents (par seuil) :']
        for r in result['recent']:
            res = (f"brut {_pct(r['signed'])}, net {_pct(r['net'])}" if r['status'] == 'graded'
                   else {'pending': 'horizon pas encore atteint', 'flat': 'cours inchangé',
                         'no_prices': 'aucune clôture archivée'}.get(r['status'], r['status']))
            lines.append(f"  {r['threshold']} {r['at'][:16]} {r['asset']} {r['side']} (conviction {r['conviction']:+.3f}) : "
                         f"{res}")
    return '\n'.join(lines)


def run(recent_since: Optional[date] = None) -> dict:
    from Flask.modules.archive.store import PgArchiveStore
    from .config import COST_MODEL, get_tracked_assets
    from .inertia_runner import KEY_BASE
    from .omega_bulletin_runner import _database_url, iter_observations
    from .utils import safe_json
    url = _database_url()
    if not url:
        raise RuntimeError('DATABASE_URL introuvable')
    try:
        from Flask.utils.redis_cache import redis_conn
        rc = redis_conn()
    except Exception:
        rc = None
    base = safe_json(rc.get(KEY_BASE)) if rc is not None else None
    return compute(iter_observations(url), get_tracked_assets(), (base or {}).get('assets') or {}, PgArchiveStore(),
                   COST_MODEL, recent_since)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m Flask.modules.tradebot.threshold_study', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--recent', help='lister les paris depuis cette date (AAAA-MM-JJ)')
    parser.add_argument('--json', action='store_true', help='sortie JSON complète')
    args = parser.parse_args(argv)
    try:
        result = run(date.fromisoformat(args.recent) if args.recent else None)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str) if args.json else render(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
