"""
Flask/modules/archive/war_review.py
Revue mensuelle du test prospectif des grandes guerres (`protocols/war_channels_prospective.md`, W2e) : les histoires de
conflit et d'énergie de l'Oracle actives pendant le mois, avec leurs titres, et un TRI PRÉALABLE des titres.

Le tri ne décide de rien : il signale les titres qui contiennent un mot d'infrastructure d'approvisionnement (W2b), un
détroit des routes du LSI, ou un mot d'ouverture d'hostilités (W2a), et les pays du critère (dotés de l'arme nucléaire,
grands producteurs) que le titre nomme. Il guide la lecture ; l'inscription au registre reste la décision de l'auteur,
qui lit aussi les histoires non signalées et le bulletin CrisisWatch du mois. Un mot absent de ces listes passe inaperçu :
c'est une aide, pas un filtre.

Sur le serveur : python -m Flask.modules.archive.war_review 2026-11   (fichier /tmp/revue_tri_2026-11.txt)
"""

import collections
import os
import re
import sqlite3
import sys
from datetime import date
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from Flask.modules.archive.war_channels_prospective import NUCLEAR, PRODUCERS

REVIEW_TYPES = ('conflict_escalation', 'energy_crisis')

# W2b : infrastructure d'approvisionnement énergétique et flux logistique (français et anglais)
INFRASTRUCTURE = [
    'raffinerie', 'raffineries', 'refinery', 'refineries', 'oleoduc', 'oleoducs', 'gazoduc', 'gazoducs',
    'pipeline', 'pipelines', 'terminal petrolier', 'terminal gazier', 'terminal gnl', 'lng terminal', 'gnl', 'lng',
    'champ petrolier', 'champs petroliers', 'oil field', 'oilfield', 'oil fields', 'gas field', 'champ gazier',
    'installation petroliere', 'installations petrolieres', 'oil facility', 'oil facilities', 'gas facility',
    'depot petrolier', 'depot de carburant', 'oil depot', 'fuel depot', 'aramco', 'plateforme petroliere',
    'oil platform', 'offshore platform', 'centrale electrique', 'power plant', 'power station', 'reseau electrique',
    'power grid', 'energy grid', 'infrastructure energetique', 'infrastructures energetiques', 'energy infrastructure',
    'energy facilities', 'port', 'ports', 'tanker', 'tankers', 'navire', 'navires', 'navire marchand',
    'cargo ship', 'merchant ship', 'merchant vessel', 'vessel', 'vessels', 'ship', 'ships', 'shipping',
    'porte conteneurs', 'container ship', 'petrolier attaque', 'petrolier saisi', 'methanier', 'lng carrier',
]
# Détroits des routes du LSI (omega_zones.CHOKEPOINT_ZONES) : nom cherché → détroit du registre
STRAITS = {
    'ormuz': 'Hormuz', 'hormuz': 'Hormuz', 'detroit d ormuz': 'Hormuz', 'strait of hormuz': 'Hormuz',
    'mer rouge': 'Suez', 'red sea': 'Suez', 'bab el mandeb': 'Suez', 'bab al mandab': 'Suez', 'golfe d aden': 'Suez',
    'gulf of aden': 'Suez', 'suez': 'Suez', 'malacca': 'Malacca', 'bosphore': 'Bosphore', 'bosphorus': 'Bosphore',
    'canal de panama': 'Panama', 'panama canal': 'Panama',
}
# W2a : ouverture d'hostilités (invasion, frappes sur un territoire, élimination d'un dirigeant, déclaration)
OPENING = [
    'invasion', 'invade', 'invades', 'invaded', 'envahit', 'envahir', 'envahissent', 'offensive terrestre',
    'ground offensive', 'ground invasion', 'declares war', 'declare la guerre', 'declaration de guerre',
    'frappes sur', 'frappes contre', 'frappe sur', 'strikes on', 'strikes against', 'strike on', 'launches strikes',
    'lance des frappes', 'missile attack', 'attaque de missiles', 'missiles sur', 'ballistic missiles',
    'missiles balistiques', 'drone attack', 'attaque de drones', 'assassinat', 'assassine', 'assassinated',
    'killed commander', 'kills commander', 'top commander killed',
]


def _compile(phrases: Iterable[str]):
    """Mots entiers, accents, casse et ponctuation ignorés (« port » n'est pas dans « support » ni « airport »),
    l'expression la plus longue d'abord : la règle du détecteur d'événements (`event_detector_tasks._compile`)."""
    from Flask.lib.omega_zones import _norm
    keys = sorted({_norm(p) for p in phrases if _norm(p)}, key=len, reverse=True)
    return re.compile(r'\b(' + '|'.join(re.escape(k) for k in keys) + r')\b')


_INFRA, _STRAIT, _OPEN = _compile(INFRASTRUCTURE), _compile(STRAITS), _compile(OPENING)
# « Frappes israéliennes sur Téhéran » : en français, l'adjectif s'intercale (deux mots au plus, ou aucun)
_OPEN_FR = re.compile(r'\b(frappes? (?:[a-z]+ ){0,2}(?:sur|contre))\b')


def flags(title: str) -> Dict[str, List[str]]:
    """Signaux d'un titre : mots d'infrastructure, détroits, mots d'ouverture, pays du critère qu'il nomme. Vide : rien
    de signalé (le titre reste à lire)."""
    from Flask.lib.omega_zones import _norm, countries_in
    text = _norm(title)
    out = {
        'infrastructure': sorted(set(_INFRA.findall(text))),
        'detroit': sorted({STRAITS[k] for k in _STRAIT.findall(text)}),
        'ouverture': sorted(set(_OPEN.findall(text)) | set(_OPEN_FR.findall(text))),
    }
    out = {k: v for k, v in out.items() if v}
    if out:
        criterion = [c for c in countries_in(title) if c in NUCLEAR | PRODUCERS]
        if criterion:
            out['pays_du_critere'] = criterion
    return out


def month_bounds(month: str) -> Tuple[str, str]:
    y, m = int(month[:4]), int(month[5:7])
    return f'{y:04d}-{m:02d}-01', f'{y + (m == 12):04d}-{m % 12 + 1:02d}-01'


def server_stories(month: str, db_path: Optional[str] = None,
                   titles_of: Optional[Callable[[Sequence[int]], Dict[str, Tuple[str, str]]]] = None) -> List[Dict]:
    """Histoires de conflit et d'énergie de l'Oracle actives pendant le mois (créées avant sa fin, mises à jour depuis
    son début), avec les articles qui leur ont été liés pendant le mois. `titles_of(ids)` → {id: (date, titre)} :
    par défaut la table `articles` de PostgreSQL ; sans DATABASE_URL, aucun titre (dit dans l'en-tête)."""
    from Flask.lib.omega_zones import countries_named
    from Flask.oracle import oracle_db
    start, end = month_bounds(month)
    db_path = db_path or oracle_db.DB_PATH
    if not os.path.exists(db_path):
        raise FileNotFoundError(db_path)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        marks = ','.join('?' * len(REVIEW_TYPES))
        events = conn.execute(f"""SELECT id, type, location, label, created_at, updated_at FROM events
                                  WHERE type IN ({marks}) AND created_at < ? AND updated_at >= ?
                                  ORDER BY created_at""", (*REVIEW_TYPES, end, start)).fetchall()
        linked = collections.defaultdict(set)
        for r in conn.execute(f"""SELECT es.event_id, es.reference_id FROM event_signals es
                                  JOIN events e ON e.id = es.event_id
                                  WHERE e.type IN ({marks}) AND es.source_type = 'rss'
                                  AND es.created_at >= ? AND es.created_at < ?""", (*REVIEW_TYPES, start, end)):
            linked[r['event_id']].add(str(r['reference_id']))
    finally:
        conn.close()
    stories: Dict[tuple, Dict] = {}
    for e in events:
        s = stories.setdefault((e['type'], e['location']), {
            'type': e['type'], 'location': e['location'], 'countries': countries_named(e['location']),
            'label': e['label'], 'created': e['created_at'], 'updated': e['updated_at'], 'events': 0, 'articles': set()})
        s['events'] += 1
        s['updated'] = max(s['updated'], e['updated_at'])
        s['articles'] |= linked.get(e['id'], set())
    ids = sorted({int(a) for s in stories.values() for a in s['articles'] if a.isdigit()})
    titles = (titles_of or _pg_titles)(ids) if ids else {}
    for s in stories.values():
        s['titles'] = sorted(titles[a] for a in s['articles'] if a in titles)
        s['articles'] = len(s['articles'])
    return list(stories.values())


def _pg_titles(ids: Sequence[int]) -> Dict[str, Tuple[str, str]]:
    url = os.environ.get('DATABASE_URL', '')
    if not url:
        return {}
    import psycopg2
    conn = psycopg2.connect(url, connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, title, pub_date FROM articles WHERE id = ANY(%s)", (list(ids),))
            return {str(i): (str(p)[:16] if p else '?', t or '') for i, t, p in cur.fetchall()}
    finally:
        conn.close()


def report(month: str, stories: List[Dict], show: int = 12) -> List[str]:
    """Le texte de la revue : en-tête, puis les histoires dont un titre est signalé (les plus signalées d'abord), avec
    leurs titres signalés ; puis les autres, avec quelques titres pour la lecture."""
    flagged = []
    for s in stories:
        marked = [(d, t, f) for d, t in s['titles'] for f in [flags(t)] if f]
        flagged.append((s, marked))
    # Les attaques sur l'approvisionnement d'abord (les mots d'ouverture abondent dans une guerre en cours), puis le reste
    flagged.sort(key=lambda x: (-sum(1 for *_, f in x[1] if 'infrastructure' in f or 'detroit' in f), -len(x[1]),
                                -x[0]['articles']))
    n_titles = sum(len(s['titles']) for s in stories)
    n_marked = sum(len(m) for _, m in flagged)
    out = [f"Revue du mois {month} : histoires de conflit et d'énergie de l'Oracle actives pendant le mois (heures du "
           f"serveur, UTC). Le test compte à partir du 16/11/2026 00:00 UTC.",
           f"Histoires : {len(stories)} ; articles du mois : {sum(s['articles'] for s in stories)} ; titres lus : "
           f"{n_titles} ; titres signalés : {n_marked} (tri préalable : une aide à la lecture, pas une décision)", '']
    head = True
    for s, marked in flagged:
        if head and not marked:
            out += ['', '######## Histoires sans titre signalé (à lire aussi) ########', '']
            head = False
        out.append(f"== {s['type']} | {s['location']} | pays : {', '.join(s['countries']) or 'aucun'} | créée le "
                   f"{str(s['created'])[:16]} | dernière mise à jour {str(s['updated'])[:16]} | événements : "
                   f"{s['events']} | articles du mois : {s['articles']} | titres signalés : {len(marked)}")
        out.append(f"   libellé : {s['label']}")
        if marked:
            for d, t, f in marked[:show]:
                tags = ' ; '.join(f"{k} : {', '.join(v)}" for k, v in f.items())
                out.append(f"   {d}  {t}   [{tags}]")
            if len(marked) > show:
                out.append(f"   … et {len(marked) - show} autre(s) titre(s) signalé(s)")
        else:
            titles = s['titles']
            for item in (titles[:3] + [None] + titles[-3:] if len(titles) > 6 else titles):
                out.append('   …' if item is None else f"   {item[0]}  {item[1]}")
        out.append('')
    return out


if __name__ == '__main__':
    month = sys.argv[1] if len(sys.argv) > 1 else date.today().strftime('%Y-%m')
    lines = report(month, server_stories(month))
    path = f'/tmp/revue_tri_{month}.txt'
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines))
    print('\n'.join(lines[:2]))
    print('Fichier complet :', path)
