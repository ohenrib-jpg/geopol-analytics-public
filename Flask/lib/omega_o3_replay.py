"""
Rejeu d'O3 sur le serveur (addendum 104) : les directions d'OMEGA publiées par l'ancienne méthode, comparées à celles
que la nouvelle calcule sur le même graphe.

Avant le déploiement, sauvegarder le graphe et les directions publiés au même passage :
    redis-cli --raw GET omega:network_graph > /tmp/o3_graphe.json
    redis-cli --raw GET omega:directions > /tmp/o3_avant.json
Après le déploiement :
    .venv/bin/python3 -m Flask.lib.omega_o3_replay /tmp/o3_graphe.json /tmp/o3_avant.json

Limite : les entrées de marché (régime, refuges, taux...) sont lues au moment du rejeu, pas à celui de la sauvegarde ;
un écart de quelques minutes peut changer l'orientation de marché (direction complète) sans rien devoir à O3. La
direction « intelligence » n'en dépend pas. Rien n'est publié.
"""

import json
import sys
from collections import Counter
from typing import Dict, Optional


def _part(entry: Optional[dict], intelligence: bool) -> dict:
    entry = entry if isinstance(entry, dict) else {}
    if intelligence and isinstance(entry.get('intelligence'), dict):
        return entry['intelligence']
    return entry


def compare(before: Dict, after: Dict, intelligence: bool) -> Dict:
    """Résumé des changements entre deux publications d'omega:directions."""
    b_assets, a_assets = before.get('assets') or {}, after.get('assets') or {}
    changes, kinds = [], Counter()
    for asset in sorted(set(b_assets) | set(a_assets)):
        old, new = _part(b_assets.get(asset), intelligence), _part(a_assets.get(asset), intelligence)
        od, nd = old.get('direction'), new.get('direction')
        if od != nd:
            kinds[f'{od or "aucune"} -> {nd or "aucune"}'] += 1
            changes.append({'asset': asset, 'before': [od, old.get('score')], 'after': [nd, new.get('score')],
                            'driver': new.get('driver'), 'components': (new.get('components') or [])[:4]})
    drivers = Counter(_part(e, intelligence).get('driver') for e in a_assets.values()
                      if _part(e, intelligence).get('direction'))
    return {
        'oriented_before': sum(1 for e in b_assets.values() if _part(e, intelligence).get('direction')),
        'oriented_after': sum(1 for e in a_assets.values() if _part(e, intelligence).get('direction')),
        'changes': kinds, 'changed': changes,
        'drivers': drivers.most_common(),
    }


def main(graph_path: str, before_path: str) -> None:
    from Flask.lib.omega_directions import directions_from_redis
    with open(graph_path, encoding='utf-8') as f:
        graph = json.load(f)
    with open(before_path, encoding='utf-8') as f:
        before = json.load(f)
    after = directions_from_redis(graph)
    if after is None:
        print('Échec : actifs du Trade-Bot indisponibles, aucun calcul')
        return
    print(f"Graphe : {len(graph.get('nodes') or [])} nœuds ; directions avant calculées le {before.get('computed_at')}")
    for intelligence, label in ((True, 'intelligence (v2)'), (False, 'complète (v1)')):
        r = compare(before, after, intelligence)
        print(f"\n== Direction {label} : {r['oriented_before']} actifs orientés avant, {r['oriented_after']} après")
        for kind, n in r['changes'].most_common():
            print(f'  {kind} : {n}')
        for c in r['changed']:
            print(f"  {c['asset']}: {c['before']} -> {c['after']} moteur {c['driver']} {c['components']}")
        print('  Moteurs dominants (actifs par moteur) : ' + ', '.join(f'{d} {n}' for d, n in r['drivers']))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('usage : python -m Flask.lib.omega_o3_replay <graphe.json> <directions_avant.json>')
    main(sys.argv[1], sys.argv[2])
