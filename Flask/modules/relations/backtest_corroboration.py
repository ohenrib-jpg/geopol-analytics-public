"""
Flask/modules/relations/backtest_corroboration.py
Rétro-essai de la corroboration des bascules bilatérales par les décisions de l'ONU (6b-5b-1, décision 3 de 26.6).

Le détecteur (`bilateral_shift`) ne publie un écart GDELT que s'il est corroboré par une famille indépendante. L'ONU pourrait en
être une troisième. Deux règles sont à départager, par les chiffres et non à l'intuition :

- R1 (large) : une décision de l'ONU dont la CIBLE est l'un des deux pays, dans les 21 jours ;
- R2 (stricte) : la même chose ET l'autre pays y joue un rôle actif (parrain, veto, vote contre, abstention d'un membre
  permanent, invité), ou est lui aussi visé par la même décision.

Deux lectures du « même sens » sont essayées pour chacune : A = la règle déjà en vigueur pour les autres familles (`_relevant` :
même sens, ou sévérité ≥ 3 pour un écart neutre) ; B = A, plus : un vote de sévérité ≥ 3 (voix contre, abstention d'un membre
permanent, rejet, veto) corrobore un écart qui durcit ou un écart neutre. Les votes sont de sens « neutre » dans la base : sous A
ils ne corroborent que le volume.

Le script rejoue le détecteur sur chaque jour complet de l'historique (mêmes réglages que la production), compte les ÉVÉNEMENTS
DISTINCTS (couple, mesure, sens, début) obtenus avec les familles actuelles seules, puis avec chaque variante, et liste ce que
chaque variante AJOUTE. Critère retenu : R1 est écartée si plus d'un tiers de ce qu'elle ajoute n'est pas retenu par R2 (c'est-à-dire
si l'autre pays n'a aucun rôle dans la décision). Lecture seule : aucune écriture en base.

Limites : le rétro-essai ne juge que ce que les familles actuelles et l'ONU auraient fait ; il ne dit pas si un événement ajouté est
« vrai ». Les comptes rendus de vote sont publiés 2 à 3 semaines après la séance : par défaut un vote n'est utilisable que 14 jours
après sa date (`--lag`), comme en production.

Usage (sur le serveur) :
    cd /var/www/geopol && set -a && . ./.env && set +a
    .venv/bin/python -m Flask.modules.relations.backtest_corroboration --days 90 --json /tmp/backtest_onu.json
"""

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Set, Tuple

from Flask.modules.relations import bilateral_shift as bs
from Flask.modules.relations.shift_runner import HISTORY_DAYS, valid_days_of
from Flask.modules.relations.store import MemoryStore
from Flask.modules.relations.un_events import ACTOR as UN_ACTOR, SOURCE_RESOLUTIONS, SOURCE_VOTES

LAG_DAYS = 14                 # un compte rendu de vote est publié 2 à 3 semaines après la séance : 14 jours au minimum
INCIDENTAL_MAX = 1 / 3        # part de ce que R1 ajoute et que R2 ne retient pas, au-delà de laquelle R1 est écartée
MIN_ADDED = 5                 # en dessous, le verdict n'est pas concluant
MAX_LISTED = 50
# jours d'historique complet nécessaires avant le premier jour évaluable : 30 fenêtres de 7 jours (MIN_BASELINE_POINTS) qui
# précèdent la fenêtre courante, la première commençant 42 jours avant le jour évalué
EVALUABLE_AFTER_DAYS = bs.METRICS['volume']['window'] + bs.MIN_BASELINE_POINTS + bs.METRICS['volume']['window'] - 2

# règle -> (portée, lecture du sens)
RULES: Dict[str, Tuple[str, str]] = {
    'R1-A': ('target', 'A'), 'R1-B': ('target', 'B'),
    'R2-A': ('active', 'A'), 'R2-B': ('active', 'B'),
}


# ---------------------------------------------------------------------------------------------------------------
# Règles
# ---------------------------------------------------------------------------------------------------------------

def relevant(shift: bs.Shift, event: dict, reading: str) -> bool:
    """Lecture A : règle des autres familles. Lecture B : A, plus un vote de dissidence (sévérité ≥ 3) pour un écart qui durcit
    ou un écart neutre."""
    if bs._relevant(shift, event):
        return True
    return (reading == 'B' and event.get('kind') == 'un_vote' and int(event.get('severity') or 1) >= 3
            and shift.direction in ('tighten', 'neutral'))


def active_participants(event: dict) -> Set[str]:
    """États qui ont joué un rôle actif dans un vote : parrains, veto, voix contre, abstention d'un membre permanent
    (`p5_dissent` couvre aussi les voix contre des membres permanents), invités."""
    payload = event.get('payload') or {}
    out: Set[str] = set()
    for key in ('sponsors', 'vetoes', 'against', 'p5_dissent', 'invited'):
        out.update(str(x) for x in (payload.get(key) or []) if x)
    return out


def un_candidates(shift: bs.Shift, events_store, lag_days: int = LAG_DAYS, days: int = bs.CORROBORATION_DAYS) -> List[dict]:
    """Décisions de l'ONU dont la cible est l'un des deux pays, dans les `days` jours qui précèdent l'écart. Un vote n'est
    utilisable que `lag_days` jours après sa date (publication du compte rendu)."""
    since = shift.as_of - timedelta(days=days)
    found: List[dict] = []
    for country in shift.pair:
        for row in events_store.query(actor=UN_ACTOR, target=country, since=since, until=shift.as_of, limit=500):
            if row['source'] not in (SOURCE_VOTES, SOURCE_RESOLUTIONS):
                continue
            if row['source'] == SOURCE_VOTES and date.fromisoformat(str(row['event_date'])[:10]) > shift.as_of - timedelta(days=lag_days):
                continue
            found.append(row)
    return found


def un_matches(shift: bs.Shift, candidates: List[dict], rule: str) -> List[dict]:
    """Décisions retenues par la règle `rule` pour cet écart."""
    scope, reading = RULES[rule]
    targets_of: Dict[Tuple[str, str], Set[str]] = {}
    for row in candidates:
        targets_of.setdefault((row['source'], row['source_id']), set()).add(row['target'])
    out = []
    for row in candidates:
        if not relevant(shift, row, reading):
            continue
        if scope == 'active':
            other = shift.pair[1] if row['target'] == shift.pair[0] else shift.pair[0]
            joint = other in targets_of[(row['source'], row['source_id'])]
            if not (joint or other in active_participants(row)):
                continue
        out.append(row)
    return out


# ---------------------------------------------------------------------------------------------------------------
# Rejeu
# ---------------------------------------------------------------------------------------------------------------

@dataclass
class Entry:
    pair: Tuple[str, str]
    metric: str
    direction: str
    onset: date
    first_day: date
    last_day: date
    z: float
    base: Set[str] = field(default_factory=set)                       # familles actuelles qui corroborent
    un: Dict[str, Dict[str, dict]] = field(default_factory=dict)      # règle -> {id de l'événement ONU: résumé}

    @property
    def key(self) -> str:
        return f'{self.pair[0]}-{self.pair[1]}:{self.metric}:{self.direction}:{self.onset.isoformat()}'


def replay(rows: Iterable[dict], valid: Set[date], events_store, as_of_days: Iterable[date], lag_days: int = LAG_DAYS,
           progress=None) -> Dict[str, Entry]:
    """Rejoue le détecteur sur chaque jour de `as_of_days` ; un écart qui dure est UN événement (couple, mesure, sens, début)."""
    series = bs.build_series(rows)
    ledger: Dict[str, Entry] = {}
    days = sorted(as_of_days)
    for index, as_of in enumerate(days):
        if progress and index % 10 == 0:
            progress(f'{index}/{len(days)} jours rejoués')
        for shift in bs.detect_series(series, valid, as_of):
            entry = Entry(shift.pair, shift.metric, shift.direction, shift.onset, as_of, as_of, shift.z)
            entry = ledger.setdefault(entry.key, entry)
            entry.last_day = as_of
            entry.z = max(entry.z, shift.z, key=abs)
            entry.base |= set(bs.corroborate(shift, events_store))
            candidates = un_candidates(shift, events_store, lag_days)
            for rule in RULES:
                for event in un_matches(shift, candidates, rule):
                    entry.un.setdefault(rule, {})[str(event['source_id']) + '>' + str(event['target'])] = {
                        'source_id': event['source_id'], 'target': event['target'], 'date': str(event['event_date'])[:10],
                        'kind': event['kind'], 'severity': int(event['severity']), 'title': event['title']}
    return ledger


# ---------------------------------------------------------------------------------------------------------------
# Compte rendu
# ---------------------------------------------------------------------------------------------------------------

def _added(ledger: Dict[str, Entry], rule: str) -> List[Entry]:
    return [e for e in ledger.values() if not e.base and e.un.get(rule)]


def verdict(rule: str, added: int, incidental: Optional[int]) -> str:
    if added == 0:
        return 'sans effet'
    if added < MIN_ADDED:
        return f'non concluant (moins de {MIN_ADDED} ajouts)'
    if rule.startswith('R1') and incidental is not None and incidental / added > INCIDENTAL_MAX:
        return 'écartée : plus d\'un tiers des ajouts sont sans rôle de l\'autre pays'
    return 'admissible'


def report(ledger: Dict[str, Entry], events_store, as_of_days: List[date], lag_days: int, extra: Optional[dict] = None) -> dict:
    base = [e for e in ledger.values() if e.base]
    out: dict = {
        'generated_at': datetime.now(timezone.utc).isoformat(), 'lag_days': lag_days,
        'period': {'first': as_of_days[0].isoformat() if as_of_days else None,
                   'last': as_of_days[-1].isoformat() if as_of_days else None, 'days': len(as_of_days)},
        'events_distinct': len(ledger), 'events_current_families': len(base),
        'current_families': dict(Counter(f for e in base for f in e.base)),
        'rules': {}, 'added': {}, 'notes': [],
    }
    for rule in RULES:
        added = _added(ledger, rule)
        incidental = None
        if rule.startswith('R1'):
            twin = 'R2' + rule[2:]
            incidental = sum(1 for e in added if not e.un.get(twin))
        out['rules'][rule] = {
            'events': len(base) + len(added), 'added': len(added), 'added_incidental': incidental,
            'incidental_share': (round(incidental / len(added), 2) if incidental is not None and added else None),
            'inflation': (round(len(added) / len(base), 2) if base else None), 'verdict': verdict(rule, len(added), incidental)}
        out['added'][rule] = [{'event': e.key, 'first_day': e.first_day.isoformat(), 'z': round(e.z, 1),
                               'un': sorted(e.un[rule].values(), key=lambda u: (u['date'], u['source_id']))[:5]}
                              for e in sorted(added, key=lambda e: (e.first_day, e.key))[:MAX_LISTED]]
    rows = events_store.query(actor=UN_ACTOR, limit=100000)
    un_rows = [r for r in rows if r['source'] in (SOURCE_VOTES, SOURCE_RESOLUTIONS)]
    out['un_events'] = {'total': len(un_rows), 'votes': sum(1 for r in un_rows if r['source'] == SOURCE_VOTES),
                        'by_target': dict(Counter(r['target'] for r in un_rows).most_common(10))}
    if not un_rows:
        out['notes'].append("Aucun événement de l'ONU en base : rejouer les votes (partie 21) avant de conclure.")
    evaluable = (extra or {}).get('coverage', {}).get('evaluable_days')
    if evaluable is not None and evaluable < 10:
        out['notes'].append(f'Seulement {evaluable} jour(s) évaluable(s) : le détecteur exige {EVALUABLE_AFTER_DAYS} jours complets '
                            "d'historique avant le premier jour évalué. Le résultat est trop mince pour trancher.")
    if not base and not any(r['added'] for r in out['rules'].values()):
        out['notes'].append("Aucun écart corroboré, par les familles actuelles comme par l'ONU : rien à comparer.")
    if extra:
        out.update(extra)
    return out


def render(rep: dict) -> str:
    lines = [f"Rétro-essai de la corroboration par l'ONU, du {rep['period']['first']} au {rep['period']['last']} "
             f"({rep['period']['days']} jours rejoués, délai de publication des votes : {rep['lag_days']} jours)",
             f"Jours complets : {rep.get('coverage', {}).get('valid_days', '?')} depuis le {rep.get('coverage', {}).get('first_valid', '?')} ; "
             f"évaluables à partir du {rep.get('coverage', {}).get('evaluable_from', '?')} "
             f"({rep.get('coverage', {}).get('evaluable_days', '?')} jours évaluables)",
             f"Événements distincts (couple, mesure, sens, début) : {rep['events_distinct']} ; "
             f"retenus avec les familles actuelles : {rep['events_current_families']} {rep['current_families']}",
             f"Décisions de l'ONU en base : {rep['un_events']['total']} (dont {rep['un_events']['votes']} votes) ; "
             f"cibles les plus fréquentes : {rep['un_events']['by_target']}", '']
    for rule, r in rep['rules'].items():
        share = '—' if r['incidental_share'] is None else f"{int(round(r['incidental_share'] * 100))} %"
        lines.append(f"{rule} : {r['events']} événements (+{r['added']}), ajouts sans rôle de l'autre pays : "
                     f"{r['added_incidental'] if r['added_incidental'] is not None else '—'} ({share}) -> {r['verdict']}")
    for rule in RULES:
        if rep['added'][rule]:
            lines += ['', f'Ajouts de {rule} (jusqu\'à {MAX_LISTED}) :']
            for a in rep['added'][rule]:
                un = a['un'][0]
                lines.append(f"  {a['first_day']}  {a['event']}  z={a['z']}  <- ONU {un['date']} {un['kind']} "
                             f"sév.{un['severity']} cible {un['target']} : {un['title'][:90]}")
    lines += [''] + [f'Note : {n}' for n in rep['notes']]
    return '\n'.join(lines)


# ---------------------------------------------------------------------------------------------------------------
# Lancement sur la base
# ---------------------------------------------------------------------------------------------------------------

def preload_events(events_store, since: date, until: date) -> MemoryStore:
    """Tous les événements de la période en mémoire : le rejeu fait des milliers de lectures, une seule requête suffit."""
    memory = MemoryStore()
    memory.rows = [dict(r) for r in events_store.query(since=since, until=until, limit=1000000)]
    return memory


def run(daily_store, events_store, days: int = 90, lag_days: int = LAG_DAYS, today: Optional[date] = None,
        progress=None) -> dict:
    today = today or datetime.now(timezone.utc).date()
    coverage = daily_store.coverage(today - timedelta(days=days + HISTORY_DAYS + 15))
    valid = valid_days_of(coverage)
    as_of_days = sorted(d for d in valid if today - timedelta(days=days) <= d < today)
    if not as_of_days:
        return report({}, MemoryStore(), [], lag_days, {'notes': ['Aucun jour complet dans la période.']})
    rows = daily_store.window(as_of_days[0] - timedelta(days=HISTORY_DAYS), as_of_days[-1])
    events = preload_events(events_store, as_of_days[0] - timedelta(days=bs.CORROBORATION_DAYS), as_of_days[-1])
    first_valid = min(valid)
    evaluable_from = first_valid + timedelta(days=EVALUABLE_AFTER_DAYS)
    coverage_info = {'valid_days': len(valid), 'first_valid': first_valid.isoformat(), 'evaluable_from': evaluable_from.isoformat(),
                     'evaluable_days': sum(1 for d in as_of_days if d >= evaluable_from)}
    ledger = replay(rows, valid, events, as_of_days, lag_days, progress)
    return report(ledger, events, as_of_days, lag_days, {'coverage': coverage_info})


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--days', type=int, default=90, help='nombre de jours à rejouer (défaut 90)')
    parser.add_argument('--lag', type=int, default=LAG_DAYS, help='délai de publication des votes, en jours (défaut 14)')
    parser.add_argument('--json', help='écrit aussi le compte rendu complet dans ce fichier')
    args = parser.parse_args(argv)
    from Flask.modules.relations.daily_store import PgDailyStore
    from Flask.modules.relations.store import PgStore

    rep = run(PgDailyStore(), PgStore(), days=args.days, lag_days=args.lag,
              progress=lambda m: print(m, file=sys.stderr, flush=True))
    print(render(rep))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=2, default=str)
        print(f'\nCompte rendu complet : {args.json}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
