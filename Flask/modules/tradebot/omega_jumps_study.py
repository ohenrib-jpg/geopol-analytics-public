"""
Trade-Bot — étude des sauts des notes d'OMEGA (protocole du moteur unique, U3, étape 1).

Protocole : `protocols/unified_engine.md`, U3 ; définitions fixées le 06/12/2026 avant tout calcul (commit `08dcaee`).
Étude descriptive, sur les données de développement (export du 01/12/2026). Aucun cours n'est lu : elle dit d'où viennent
les sauts des notes, pas ce qu'ils auraient rapporté.

- Publication : un `computed_at` distinct de la direction d'OMEGA, lu au premier scan de l'archive qui la porte.
- Note d'un actif : celle du livre « secteurs » (S2 : direction « intelligence », sens × force plafonnée à 1, 0 sans sens
  net). Saut : écart de JUMP ou plus entre deux publications consécutives.
- Composante dominante : celle dont la contribution change le plus entre les deux publications (absente : 0).
- Classes d'un saut d'actif, dans l'ordre : seuil de cohérence, composante intermittente (y compris le retour à l'état
  des 24 heures précédentes), changement de chemin durable, variation d'intensité, non classé. Les deux premières sont
  des candidats artefacts.
- Note d'un secteur : moyenne des notes de ses valeurs (paniers de S1) ; aller-retour : un saut de JUMP ou plus suivi dans
  WINDOW d'un écart de JUMP ou plus en sens contraire par rapport à la note atteinte.

Module pur, sauf la lecture de l'export (main).
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import sector_book as SB
from .relative_ranking_study import INTELLIGENCE, _dt, load_export, note

JUMP = 0.25                      # déclencheur du livre « secteurs » (S4)
FLAT_SCORE = 0.10                # force inchangée : le sens bascule par le seul seuil de cohérence
WINDOW = timedelta(hours=24)
COHERENCE, INTERMITTENT, DURABLE, INTENSITY, UNCLASSIFIED = (
    'seuil de cohérence', 'composante intermittente', 'changement de chemin durable', 'variation d\'intensité',
    'non classé')
CLASSES = (COHERENCE, INTERMITTENT, DURABLE, INTENSITY, UNCLASSIFIED)
ARTEFACT_CANDIDATES = (COHERENCE, INTERMITTENT)


# ── Publications ──────────────────────────────────────────────────────────────────────────────────────────────────────

def publications(rows: Iterable[dict]) -> List[dict]:
    """[{'at', 'assets', 'explanations'}] dans l'ordre du temps : chaque publication d'OMEGA une fois, au premier scan qui
    la porte. 'explanations' : None quand l'archive ne les porte pas (avant le 15/11/2026)."""
    seen, out = set(), []
    for row in rows:
        readings = row.get('readings')
        readings = json.loads(readings) if isinstance(readings, str) else (readings or {})
        od = readings.get('omega_directions')
        if not isinstance(od, dict) or not isinstance(od.get(INTELLIGENCE), dict):
            continue
        at = _dt(od.get('computed_at'))
        if at is None or at in seen:
            continue
        seen.add(at)
        expl = od.get('explanations')
        out.append({'at': at, 'assets': od[INTELLIGENCE], 'explanations': expl if isinstance(expl, dict) else None})
    return sorted(out, key=lambda p: p['at'])


def components(pub: dict, asset: str) -> Optional[Dict[str, float]]:
    """{clé : contribution} d'un actif dans une publication, contributions d'une même clé additionnées ; None : la
    publication ne porte pas d'explications. Un actif absent des explications n'a aucune composante."""
    if pub.get('explanations') is None:
        return None
    out: Dict[str, float] = defaultdict(float)
    for item in (pub['explanations'].get(asset) or {}).get('components') or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2 and isinstance(item[1], (int, float)) and item[1]:
            out[str(item[0])] += float(item[1])
    return dict(out)


def _score(entry) -> Optional[float]:
    try:
        return float(entry[1])
    except (TypeError, ValueError, IndexError):
        return None


def dominant(before: Dict[str, float], after: Dict[str, float]) -> Optional[str]:
    """Composante dont la contribution change le plus (absente : 0) ; None si rien ne change."""
    changes = {k: abs(after.get(k, 0.0) - before.get(k, 0.0)) for k in set(before) | set(after)}
    changes = {k: v for k, v in changes.items() if v > 1e-9}
    return max(sorted(changes), key=lambda k: changes[k]) if changes else None


# ── Classement d'un écart d'actif ─────────────────────────────────────────────────────────────────────────────────────

def classify(pubs: Sequence[dict], i: int, asset: str) -> Tuple[str, Optional[str]]:
    """Classe de l'écart de la note de `asset` entre pubs[i-1] et pubs[i], et sa composante dominante."""
    p, q = pubs[i - 1], pubs[i]
    ep, eq = p['assets'].get(asset), q['assets'].get(asset)
    sp, sq = _score(ep), _score(eq)
    dp, dq = (ep[0] if ep else None), (eq[0] if eq else None)
    if dp != dq and sp is not None and sq is not None and abs(sq - sp) < FLAT_SCORE:
        return COHERENCE, None
    cp, cq = components(p, asset), components(q, asset)
    if cp is None or cq is None:
        return UNCLASSIFIED, None
    key = dominant(cp, cq)
    if key is None:
        return UNCLASSIFIED, None
    was, now = key in cp, key in cq
    if was and now:
        return INTENSITY, key
    # Retour à l'état des 24 heures précédentes : la fin d'une intermittence (correction du 06/12/2026, avant tout calcul)
    for j in range(i - 2, -1, -1):
        if pubs[j]['at'] < q['at'] - WINDOW:
            break
        cj = components(pubs[j], asset)
        if cj is not None and (key in cj) == now:
            return INTERMITTENT, key
    end = q['at'] + WINDOW
    later = [pubs[j] for j in range(i + 1, len(pubs)) if pubs[j]['at'] <= end]
    for r in later:
        cr = components(r, asset)
        if cr is not None and (key in cr) != now:
            return INTERMITTENT, key                   # revenue (ou repartie) dans les 24 heures
    if pubs[-1]['at'] < end:
        return UNCLASSIFIED, key                       # moins de 24 heures de données après l'écart
    return DURABLE, key


def asset_jumps(pubs: Sequence[dict], classified_only: bool = False) -> List[dict]:
    """Sauts des notes d'actifs entre publications consécutives. classified_only : seulement entre deux publications
    qui portent leurs explications."""
    out = []
    for i in range(1, len(pubs)):
        p, q = pubs[i - 1], pubs[i]
        if classified_only and (p['explanations'] is None or q['explanations'] is None):
            continue
        for asset in sorted(set(p['assets']) & set(q['assets'])):
            a, b = note(p['assets'][asset]), note(q['assets'][asset])
            if a is None or b is None or abs(b - a) < JUMP:
                continue
            cls, key = classify(pubs, i, asset)
            out.append({'asset': asset, 'at': q['at'], 'before': a, 'after': b, 'class': cls, 'key': key})
    return out


# ── Secteurs ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def sector_series(pubs: Sequence[dict], groups: Dict[str, List[str]]) -> List[Dict[str, Optional[float]]]:
    out = []
    for pub in pubs:
        row = {}
        for sector, members in groups.items():
            notes = [n for n in (note(pub['assets'].get(a)) for a in members) if n is not None]
            row[sector] = sum(notes) / len(notes) if notes else None
        out.append(row)
    return out


def sector_jumps(pubs: Sequence[dict], groups: Dict[str, List[str]], classified_only: bool = False) -> List[dict]:
    """Sauts des notes de secteur, avec l'aller-retour et la classe du saut d'actif qui y contribue le plus."""
    series = sector_series(pubs, groups)
    out = []
    for i in range(1, len(pubs)):
        if classified_only and (pubs[i - 1]['explanations'] is None or pubs[i]['explanations'] is None):
            continue
        for sector, members in sorted(groups.items()):
            a, b = series[i - 1].get(sector), series[i].get(sector)
            if a is None or b is None or abs(b - a) < JUMP:
                continue
            sign = 1.0 if b > a else -1.0
            end = pubs[i]['at'] + WINDOW
            back = any((series[j].get(sector) is not None and (series[j][sector] - b) * sign <= -JUMP)
                       for j in range(i + 1, len(pubs)) if pubs[j]['at'] <= end)
            moves = []
            for asset in members:
                x, y = note(pubs[i - 1]['assets'].get(asset)), note(pubs[i]['assets'].get(asset))
                if x is not None and y is not None and y != x:
                    moves.append((abs(y - x), asset))
            top = max(moves)[1] if moves else None
            cls, key = classify(pubs, i, top) if top else (UNCLASSIFIED, None)
            out.append({'sector': sector, 'at': pubs[i]['at'], 'before': a, 'after': b, 'round_trip': back,
                        'asset': top, 'class': cls, 'key': key})
    return out


# ── Étude ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

def study(rows: Iterable[dict], tracked: dict, closes: dict) -> dict:
    pubs = publications(rows)
    groups = SB.members(tracked, lambda a: bool(closes.get(a)))
    explained = [p for p in pubs if p['explanations'] is not None]
    all_assets, all_sectors = asset_jumps(pubs), sector_jumps(pubs, groups)
    assets, sectors = asset_jumps(pubs, True), sector_jumps(pubs, groups, True)

    def counts(items):
        c = Counter(x['class'] for x in items)
        return {k: c.get(k, 0) for k in CLASSES}

    artefacts = [x for x in assets if x['class'] in ARTEFACT_CANDIDATES]
    return {
        'publications': len(pubs), 'first': pubs[0]['at'] if pubs else None, 'last': pubs[-1]['at'] if pubs else None,
        'explained': {'publications': len(explained), 'first': explained[0]['at'] if explained else None},
        'groups': {s: len(m) for s, m in sorted(groups.items())},
        'whole_period': {'asset_jumps': len(all_assets), 'sector_jumps': len(all_sectors),
                         'round_trips': sum(1 for x in all_sectors if x['round_trip'])},
        'asset_classes': counts(assets),
        'sector_classes': counts(sectors),
        'sector_jumps': len(sectors),
        'round_trips': sum(1 for x in sectors if x['round_trip']),
        'round_trip_classes': counts([x for x in sectors if x['round_trip']]),
        'by_sector': {s: {'jumps': sum(1 for x in sectors if x['sector'] == s),
                          'round_trips': sum(1 for x in sectors if x['sector'] == s and x['round_trip'])}
                      for s in sorted(groups)},
        'artefact_keys': Counter(x['key'] or '(seuil)' for x in artefacts).most_common(15),
        'artefact_assets': Counter(x['asset'] for x in artefacts).most_common(15),
        'durable_keys': Counter(x['key'] for x in assets if x['class'] == DURABLE).most_common(10),
        'samples': {cls: [x for x in assets if x['class'] == cls][:6] for cls in CLASSES},
        'sector_samples': [x for x in sectors if x['round_trip']][:12],
    }


def report(r: dict) -> str:
    def day(d):
        return d.strftime('%d/%m %H:%M') if isinstance(d, datetime) else str(d)
    lines = [
        f"Publications d'OMEGA : {r['publications']} ({day(r['first'])} au {day(r['last'])}, UTC) ; avec composantes : "
        f"{r['explained']['publications']} (depuis le {day(r['explained']['first'])}).",
        f"Paniers (S1) : {r['groups']}",
        f"Toute la période, sans classement : {r['whole_period']['asset_jumps']} sauts d'actifs, "
        f"{r['whole_period']['sector_jumps']} sauts de secteurs, dont {r['whole_period']['round_trips']} allers-retours.",
        f"Période avec composantes : sauts d'actifs par classe {r['asset_classes']}",
        f"Sauts de secteurs : {r['sector_jumps']}, dont {r['round_trips']} allers-retours ; par classe "
        f"{r['sector_classes']} ; allers-retours par classe {r['round_trip_classes']}",
        f"Par secteur : {r['by_sector']}",
        f"Composantes des candidats artefacts : {r['artefact_keys']}",
        f"Actifs des candidats artefacts : {r['artefact_assets']}",
        f"Composantes des changements durables : {r['durable_keys']}",
        'Exemples :']
    for cls, items in r['samples'].items():
        for x in items:
            lines.append(f"  [{cls}] {day(x['at'])} {x['asset']} {x['before']:+.2f} → {x['after']:+.2f} ({x['key']})")
    lines.append('Allers-retours de secteurs (exemples) :')
    for x in r['sector_samples']:
        lines.append(f"  {day(x['at'])} {x['sector']} {x['before']:+.2f} → {x['after']:+.2f} ; actif {x['asset']} "
                     f"[{x['class']}] ({x['key']})")
    return '\n'.join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='python -m Flask.modules.tradebot.omega_jumps_study',
                                     description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folder', help="dossier de l'export du serveur (export_20261201)")
    parser.add_argument('--json', help='écrire aussi le résultat en JSON dans ce fichier')
    args = parser.parse_args(argv)
    data = load_export(args.folder)
    result = study(data['observations'], data['tracked'], data['closes'])
    print(report(result))
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as fh:
            json.dump(result, fh, ensure_ascii=False, indent=1, default=str)
    return 0


if __name__ == '__main__':
    sys.exit(main())
