"""
Trade-Bot — rejeu de développement du livre « secteurs » sur l'export du serveur (protocole
`protocols/sector_rotation_omega.md`, S8).

Contrôle de la mécanique (positions, rotations, déclencheurs, coûts), sans valeur de preuve : il porte sur la période de
l'addendum 135 (22/10 au 01/12/2026), déjà lue, et ne sert à choisir aucun paramètre, tous fixés avant lui.

Approximation : l'export n'a que des clôtures quotidiennes. Un ordre décidé à un scan s'exécute à la clôture de la
première séance de chaque valeur qui suit le jour du scan (la règle du bulletin d'OMEGA) ; en production, il s'exécute
au cours du moment, ou à l'ouverture suivante si le marché est fermé. Plusieurs ordres d'une même valeur pour une même
clôture : le dernier remplace les autres (comme les ordres en attente).

Comptabilité en valeur, à capital constant : chaque position vaut poids × capital au moment de son exécution, suit
ensuite ses clôtures ; coûts du modèle c1 (frais et glissement sur la valeur échangée, emprunt des ventes par jour
calendaire).

    python -m Flask.modules.tradebot.sector_book_replay <dossier de l'export> [--sans-declencheur]
"""

import argparse
import sys
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date, datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from . import sector_book as SB
from .relative_ranking_study import COMPLETE, INTELLIGENCE, _dt, spearman

BPS = 10_000.0


def _utc_day(at: datetime) -> date:
    return at.astimezone(timezone.utc).date()


def scans_of(rows, status_of) -> List[Tuple[datetime, dict]]:
    """Scans frais qui portent la direction « intelligence » séparée (`assets_full`), dans l'ordre du temps."""
    import json
    out = []
    for row in rows:
        at = _dt(row.get('observed_at'))
        readings = row.get('readings')
        readings = json.loads(readings) if isinstance(readings, str) else (readings or {})
        directions = readings.get('omega_directions')
        if at is None or not isinstance(directions, dict) or COMPLETE not in directions:
            continue
        if (readings.get('omega_status') or status_of(directions, at)) != 'ok':
            continue
        out.append((at, directions.get(INTELLIGENCE) or {}))
    return sorted(out, key=lambda x: x[0])


def _next_close_date(days: Sequence[date], day: date) -> Optional[date]:
    i = bisect_right(days, day)
    return days[i] if i < len(days) else None


def decide(scans: Sequence[Tuple[datetime, dict]], groups: Dict[str, List[str]], calendar: Sequence[date],
           use_triggers: bool = True) -> List[dict]:
    """Événements du livre : [{'at', 'day', 'kind', 'sectors', 'notes', 'weights'}]. calendar : séances de référence
    (ACWI) pour compter les 5 séances entre deux rotations."""
    events, state, last_rotation = [], None, None
    for at, entries in scans:
        day = _utc_day(at)
        notes = SB.sector_notes(entries, groups)
        since = None if last_rotation is None else bisect_left(calendar, day) - bisect_right(calendar, last_rotation)
        due = state is None or SB.rotation_due(since)
        if not use_triggers and not due:
            continue
        out = SB.step(state, notes, since)
        state = out['state']
        if out['kind'] is None:
            continue
        if out['kind'] == 'rotation':
            last_rotation = day
        # cause : rotation hebdomadaire due, ou déclencheur (dont les rotations complètes qu'il provoque, sans échelle
        # ou au-delà du capital)
        events.append({'at': at, 'day': day, 'kind': out['kind'], 'cause': 'weekly' if due else 'trigger',
                       'sectors': out['sectors'], 'notes': notes, 'weights': SB.weights(state)})
    return events


def simulate(events: Sequence[dict], groups: Dict[str, List[str]], closes: Dict[str, list], costs: dict,
             capital: float) -> dict:
    """Résultat du livre : positions en valeur, exécution à la clôture suivante, coûts c1. Rend les totaux, le détail
    par secteur et la couverture, et les transactions."""
    days_of = {a: [d for d, _ in s] for a, s in closes.items() if s}
    # Cibles par valeur et par date d'exécution (le dernier ordre de la même clôture remplace les autres)
    targets: Dict[str, Dict[date, float]] = defaultdict(dict)
    for ev in events:
        aw = SB.asset_weights(ev['weights'], groups, available=lambda a: a in days_of)
        # Une rotation fixe toutes les valeurs (celles qui sortent passent à 0) ; un déclencheur, ses seuls secteurs et
        # ACWI : les autres positions gardent leur valeur et suivent leurs cours
        if ev['kind'] == 'rotation':
            touched = {a for g in groups.values() for a in g} | {SB.HEDGE}
        else:
            touched = {a for s in ev['sectors'] for a in groups.get(s, [])} | {SB.HEDGE}
        for a in touched:
            if a not in days_of:
                continue
            when = _next_close_date(days_of[a], ev['day'])
            if when is not None:
                targets[a][when] = aw.get(a, 0.0)
    sector_of = {a: s for s, g in groups.items() for a in g}
    fee = (float(costs.get('fees_bps', 0)) + float(costs.get('slippage_bps', 0))) / BPS
    borrow = float(costs.get('borrow_bps_day', 0)) / BPS
    by = defaultdict(lambda: {'gross': 0.0, 'fees': 0.0, 'borrow': 0.0})
    trades, turnover = [], 0.0
    for a, plan in targets.items():
        series = closes[a]
        value, prev_close, prev_day = 0.0, None, None
        key = sector_of.get(a, SB.HEDGE if a == SB.HEDGE else 'autre')
        for d, c in series:
            if prev_close is not None and value:
                by[key]['gross'] += value * (c / prev_close - 1.0)
                if value < 0:
                    by[key]['borrow'] += -value * borrow * (d - prev_day).days
                value *= c / prev_close
            if d in plan:
                want = plan[d] * capital
                delta = want - value
                if abs(delta) > 1e-9:
                    by[key]['fees'] += abs(delta) * fee
                    turnover += abs(delta)
                    trades.append({'asset': a, 'day': d, 'value': round(delta, 2)})
                value = want
            prev_close, prev_day = c, d
    total = {k: sum(v[k] for v in by.values()) for k in ('gross', 'fees', 'borrow')}
    total['net'] = total['gross'] - total['fees'] - total['borrow']
    return {'capital': capital, 'total': total, 'by': {k: dict(v, net=v['gross'] - v['fees'] - v['borrow'])
                                                       for k, v in sorted(by.items())},
            'trades': len(trades), 'turnover': turnover / capital}


def weekly_ic(events: Sequence[dict], groups: Dict[str, List[str]], closes: Dict[str, list],
              calendar: Sequence[date], sessions: int = SB.REBALANCE_SESSIONS) -> List[dict]:
    """IC de chaque rotation hebdomadaire (descriptif ; l'unité du protocole, S6) : notes des secteurs contre le
    rendement de leur panier à poids égal, de la clôture qui suit le jour de la rotation à `sessions` séances de
    référence plus tard. Les rotations provoquées par un déclencheur n'en sont pas."""
    out = []
    for ev in events:
        if ev['kind'] != 'rotation' or ev.get('cause', 'weekly') != 'weekly':
            continue
        i = bisect_right(calendar, ev['day'])
        if i + sessions >= len(calendar):
            continue
        d0, d1 = calendar[i], calendar[i + sessions]
        pairs = []
        for s, n in ev['notes'].items():
            rets = []
            for a in groups.get(s, []):
                series = dict(closes.get(a) or [])
                days = sorted(series)
                j0, j1 = bisect_right(days, d0) - 1, bisect_right(days, d1) - 1
                if j0 >= 0 and j1 > j0:
                    rets.append(series[days[j1]] / series[days[j0]] - 1.0)
            if n is not None and rets:
                pairs.append((n, sum(rets) / len(rets)))
        if len(pairs) >= 3 and len({n for n, _ in pairs}) >= 2:
            out.append({'day': ev['day'], 'ic': spearman([n for n, _ in pairs], [r for _, r in pairs]),
                        'sectors': len(pairs)})
    return out


def report(result: dict, events: Sequence[dict], ics: Sequence[dict], scans: int, use_triggers: bool) -> str:
    t, cap = result['total'], result['capital']
    kinds = defaultdict(int)
    for ev in events:
        kinds[ev['kind'] if ev['kind'] == 'trigger' else f"rotation:{ev.get('cause', 'weekly')}"] += 1
    pct = lambda x: f"{x / cap * 100:+.2f} %"                                  # noqa: E731
    L = [f"Livre « secteurs » — rejeu de développement (sans valeur de preuve) ; protocole {SB.PROTOCOL}",
         f"Scans lus : {scans} ; du {events[0]['day'] if events else '—'} au {events[-1]['day'] if events else '—'} ; "
         f"déclencheur : {'oui' if use_triggers else 'non (rotation hebdomadaire seule)'}",
         f"Rotations hebdomadaires : {kinds['rotation:weekly']} ; déclencheurs : {kinds['trigger']}, dont "
         f"{kinds['rotation:trigger']} devenus rotations complètes (sans échelle ou au-delà du capital) ; "
         f"transactions : {result['trades']} ; rotation du capital : {result['turnover']:.1f} fois",
         f"Résultat brut {pct(t['gross'])} ; frais et glissement {pct(-t['fees'])} ; emprunt {pct(-t['borrow'])} ; "
         f"net {pct(t['net'])} du capital (positions ouvertes en fin de rejeu évaluées à la dernière clôture, "
         "sans coût de sortie)", '', 'Par secteur (net, en % du capital) :']
    L += [f"  {k:12s} brut {pct(v['gross'])}  net {pct(v['net'])}" for k, v in result['by'].items()]
    vals = [x['ic'] for x in ics if x['ic'] is not None]
    L += ['', f"IC des rotations (descriptif, 5 séances) : {len(vals)} rotations notées, moyenne "
              f"{(sum(vals) / len(vals)) if vals else float('nan'):+.3f}"]
    L += [f"  {x['day']} : IC {x['ic']:+.3f} ({x['sectors']} secteurs)" for x in ics if x['ic'] is not None]
    return '\n'.join(L)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='python -m Flask.modules.tradebot.sector_book_replay', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', help="dossier de l'export du serveur (export_20261201)")
    parser.add_argument('--sans-declencheur', action='store_true', help='rotation hebdomadaire seule (descriptif)')
    args = parser.parse_args(argv)
    from .config import COST_MODEL, INITIAL_CAPITAL
    from .relative_ranking_study import load_export
    from .v2_inputs import omega_status
    data = load_export(args.folder, extra=(SB.HEDGE,))
    closes = data['closes']
    groups = SB.members(data['tracked'], has_prices=lambda a: bool(closes.get(a)))
    calendar = [d for d, _ in closes.get(SB.HEDGE) or []]
    if not calendar:
        print('ACWI absent de l\'export : pas de calendrier de référence ni de couverture', file=sys.stderr)
        return 2
    scans = scans_of(data['observations'], omega_status)
    use = not args.sans_declencheur
    events = decide(scans, groups, calendar, use_triggers=use)
    result = simulate(events, groups, closes, COST_MODEL, INITIAL_CAPITAL)
    print(f"Paniers : {', '.join(f'{s} ({len(g)})' for s, g in sorted(groups.items()))}")
    print(report(result, events, weekly_ic(events, groups, closes, calendar), len(scans), use))
    return 0


if __name__ == '__main__':
    sys.exit(main())
