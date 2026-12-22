"""
Volumes de transit AIS aux passages stratégiques (alimente le LSI, l'inertie
supply chain, la théorie des jeux et le Trade-Bot).

Entrée : `ais:passage_stats`, produit par AISStreamConnector.get_passage_stats()
sur TOUS les navires actifs. (`ais:geojson` est plafonné à 500 navires pour la
carte, triés par vitesse : il écartait les passages lents comme le Bosphore et
faisait apparaître des baisses de -100 % fictives.)

Règles :
  - transit = navires en route (ni amarrés, ni au mouillage, SOG >= 1 noeud),
    dans la zone de comptage resserrée sur le détroit ;
  - variation = volume courant vs moyenne des relevés de 1 à 7 jours ;
  - passage sans aucune position reçue (navires en route ou à l'arrêt) depuis
    COVERAGE_MAX_AGE_S : donnée manquante (None), jamais -100 %. Un passage couvert
    (on reçoit les navires au mouillage) mais sans navire en route compte bien 0 :
    c'est une fermeture réelle (brouillard, incident), pas une panne de flux.
  - seuls les navires marchands comptent (cargos 70-79, pétroliers 80-89 ; décision de
    l'auteur du 02/11/2026, addendum 68) : ni pêche, ni plaisance, ni passagers (les bacs
    qui traversent le détroit), ni navires de service, ni navires sans type connu (le type
    n'arrive qu'avec les données statiques : petits plaisanciers ou militaires côtiers).
    Les navires écartés sont publiés à part (`excluded`).
  - un passage dont moins de MIN_TYPED_SHARE des navires ont un type connu n'a pas de
    variation : le registre des types se remplit avec le temps, et son remplissage ferait
    croire à une hausse du trafic marchand (addendum 70). La part est publiée (`typed_share`).
  - les navires militaires (type 35) sont comptés à part, dans la zone de souscription
    du passage (plus large que la zone de comptage) : veille des déplacements de grandes
    flottes, qui naviguent transpondeur allumé ; jamais un volume, jamais dans un indice.
"""

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

# Version de la définition du comptage : l'historique d'une autre version n'est
# pas comparable (zones et règle « en route » différentes) et est écarté.
TRANSIT_SCHEMA = 4                # 3 : navires marchands seulement (addendum 68) ; 4 : part des types connus (70)
MIN_TYPED_SHARE = 0.8             # en dessous, le volume marchand d'un passage n'a pas de variation (addendum 70)
MERCHANT_CATEGORIES = ('cargo', 'tanker')

HISTORY_DAYS = 7
BASELINE_MIN_AGE_H = 24
BASELINE_MIN_SAMPLES = 6
COVERAGE_MAX_AGE_S = 1800

# Axe directionnel par passage stratégique.
#   - axis_cog : angle COG (0-360) qui sépare les deux flux
#     Les navires avec COG dans [axis_cog-90, axis_cog+90] vont dans la direction "a"
#     Les autres vont dans la direction "b"
#   - a_label / b_label : noms géopolitiques des deux directions
#   - a_zones / b_zones : régions cibles pour le modèle d'inertie
PASSAGE_DIRECTIONS = {
    'Gibraltar':   {'axis_cog': 90,  'a_label': 'Méditerranée', 'b_label': 'Atlantique',
                    'a_zones': ['europe_sud', 'mena'], 'b_zones': ['europe_nord', 'ameriques']},
    'Pas-de-Calais': {'axis_cog': 45, 'a_label': 'Mer du Nord', 'b_label': 'Manche/Atlantique',
                      'a_zones': ['europe_nord'], 'b_zones': ['europe_ouest', 'ameriques']},
    'Øresund':     {'axis_cog': 0,   'a_label': 'Kattegat/Mer du Nord', 'b_label': 'Baltique',
                    'a_zones': ['europe_nord', 'europe_ouest'], 'b_zones': ['europe_est', 'russie']},
    'Bosphore':    {'axis_cog': 20,  'a_label': 'Mer Noire', 'b_label': 'Méditerranée',
                    'a_zones': ['russie', 'ukraine', 'turquie'], 'b_zones': ['europe_sud', 'mena']},
    'Bab-el-Mandeb': {'axis_cog': 335, 'a_label': 'Mer Rouge/Suez', 'b_label': 'Océan Indien',
                      'a_zones': ['europe', 'mena'], 'b_zones': ['asie', 'afrique_est']},
    'Ormuz':       {'axis_cog': 135, 'a_label': 'Golfe Persique', 'b_label': 'Océan Indien/Asie',
                    'a_zones': ['mena'], 'b_zones': ['asie', 'europe', 'ameriques']},
    'Malacca':     {'axis_cog': 315, 'a_label': 'Océan Indien/Europe', 'b_label': 'Pacifique/Asie Est',
                    'a_zones': ['europe', 'mena', 'asie_sud'], 'b_zones': ['chine', 'japon', 'coree']},
    'Taiwan':      {'axis_cog': 0,   'a_label': 'Japon/Corée', 'b_label': 'Mer de Chine Sud',
                    'a_zones': ['japon', 'coree'], 'b_zones': ['chine', 'asean']},
    'Cap de Bonne-Espérance': {'axis_cog': 90, 'a_label': 'Océan Indien/Asie', 'b_label': 'Atlantique/Europe/Amériques',
                               'a_zones': ['asie', 'mena'], 'b_zones': ['europe', 'ameriques', 'afrique_ouest']},
    'Suez':        {'axis_cog': 0,   'a_label': 'Méditerranée/Europe', 'b_label': 'Mer Rouge/Asie',
                    'a_zones': ['europe'], 'b_zones': ['asie', 'mena']},
    'Panama':      {'axis_cog': 270, 'a_label': 'Pacifique/Asie', 'b_label': 'Atlantique/Europe',
                    'a_zones': ['asie', 'ameriques_ouest'], 'b_zones': ['europe', 'ameriques_est']},
    'Magellan':    {'axis_cog': 270, 'a_label': 'Pacifique', 'b_label': 'Atlantique',
                    'a_zones': ['asie', 'ameriques_ouest'], 'b_zones': ['europe', 'ameriques_est']},
}


def classify_direction(passage, cog):
    """Classifie un navire en direction 'a' ou 'b' selon son COG et le passage."""
    cfg = PASSAGE_DIRECTIONS.get(passage)
    if not cfg or cog is None:
        return None
    try:
        cog = float(cog) % 360
    except (ValueError, TypeError):
        return None
    axis = cfg['axis_cog']
    # Le navire va dans la direction "a" si son COG est dans le demi-cercle centré sur axis
    diff = (cog - axis + 360) % 360
    return 'a' if diff <= 90 or diff >= 270 else 'b'


def _parse(ts: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def summarize(stats: Dict, now: datetime) -> Dict:
    """Snapshot de transit à partir de ais:passage_stats."""
    passage_mmsi: Dict[str, set] = {}
    passage_dir: Dict[str, Dict[str, set]] = {}
    passage_dest: Dict[str, Dict[str, int]] = {}
    passage_types: Dict[str, Dict[str, set]] = {}
    excluded: Dict[str, Dict[str, set]] = {}
    stopped: Dict[str, int] = {}
    seen_in: Dict[str, int] = {}
    typed_in: Dict[str, int] = {}

    for v in stats.get('vessels', []):
        passage, mmsi = v.get('passage'), v.get('mmsi')
        if not passage or not mmsi:
            continue
        category = v.get('category') or 'unknown'
        seen_in[passage] = seen_in.get(passage, 0) + 1
        if category != 'unknown':
            typed_in[passage] = typed_in.get(passage, 0) + 1
        if category not in MERCHANT_CATEGORIES:
            excluded.setdefault(passage, {}).setdefault(category, set()).add(str(mmsi))
            continue
        if not v.get('underway'):
            stopped[passage] = stopped.get(passage, 0) + 1
            continue
        mmsi = str(mmsi)
        passage_mmsi.setdefault(passage, set()).add(mmsi)
        passage_types.setdefault(passage, {}).setdefault(category, set()).add(mmsi)
        direction = classify_direction(passage, v.get('cog'))
        if direction:
            passage_dir.setdefault(passage, {'a': set(), 'b': set()})[direction].add(mmsi)
        dest = (v.get('destination') or '').strip()
        if len(dest) >= 2:
            passage_dest.setdefault(passage, {})
            passage_dest[passage][dest] = passage_dest[passage].get(dest, 0) + 1

    # Couverture : passage dont aucune position n'a été reçue récemment
    last_seen = stats.get('last_seen', {})
    no_coverage = []
    for p in stats.get('passages', PASSAGE_DIRECTIONS.keys()):
        seen = _parse(last_seen.get(p, ''))
        if seen is None or (now - seen).total_seconds() > COVERAGE_MAX_AGE_S:
            no_coverage.append(p)

    directional = {}
    for p, dirs in passage_dir.items():
        cfg = PASSAGE_DIRECTIONS.get(p, {})
        a_count, b_count = len(dirs['a']), len(dirs['b'])
        total = a_count + b_count
        directional[p] = {
            'a': {'label': cfg.get('a_label', '?'), 'count': a_count,
                  'pct': round(a_count / total * 100) if total else 0,
                  'zones': cfg.get('a_zones', [])},
            'b': {'label': cfg.get('b_label', '?'), 'count': b_count,
                  'pct': round(b_count / total * 100) if total else 0,
                  'zones': cfg.get('b_zones', [])},
            'total_classified': total,
        }

    destinations = {
        p: [{'code': d, 'count': c} for d, c in sorted(dests.items(), key=lambda x: x[1], reverse=True)[:5]]
        for p, dests in passage_dest.items()
    }

    cargo_mix = {}
    for p, cats in passage_types.items():
        total_p = sum(len(s) for s in cats.values())
        if total_p:
            mix = {cat: {'count': len(s), 'pct': round(len(s) / total_p * 100, 1)} for cat, s in cats.items()}
            cargo_mix[p] = dict(sorted(mix.items(), key=lambda x: x[1]['count'], reverse=True))

    passages = {p: len(m) for p, m in passage_mmsi.items()}
    # Un passage couvert mais sans navire en route compte 0 (trafic réellement nul)
    for p in stats.get('passages', []):
        if p not in passages and p not in no_coverage:
            passages[p] = 0

    return {
        'schema': TRANSIT_SCHEMA,
        'timestamp': now.isoformat(),
        'passages': passages,
        'stopped': stopped,
        'no_coverage': sorted(no_coverage),
        'total_vessels': sum(passages.values()),
        'directional': directional,
        'destinations': destinations,
        'cargo_mix': cargo_mix,
        'excluded': {p: {c: len(m) for c, m in cats.items()} for p, cats in excluded.items()},
        'typed_share': {p: round(typed_in.get(p, 0) / n, 3) for p, n in seen_in.items() if n},
        'military': military_watch(stats, now),
    }


def military_watch(stats: Dict, now: datetime) -> Dict[str, Optional[Dict]]:
    """Navires militaires (type AIS 35) par passage, dans sa zone de souscription, et par zone de veille militaire
    (Baltique, addendum 69) : {présents, en route, noms}.
    None pour un passage dont la zone n'a reçu aucune position récente (aucune couverture : ni 0, ni absence de
    flotte). Les navires transpondeur éteint n'y sont jamais : la veille vise les grandes flottes, qui naviguent
    transpondeur allumé."""
    zone_seen = stats.get('zone_last_seen') or {}
    by_passage: Dict[str, Dict[str, dict]] = {}
    for v in stats.get('military') or []:
        if v.get('passage') and v.get('mmsi'):
            by_passage.setdefault(v['passage'], {})[str(v['mmsi'])] = v
    out: Dict[str, Optional[Dict]] = {}
    for p in list(stats.get('passages', PASSAGE_DIRECTIONS.keys())) + list(stats.get('watch_zones') or []):
        seen = _parse(zone_seen.get(p, ''))
        if seen is None or (now - seen).total_seconds() > COVERAGE_MAX_AGE_S:
            out[p] = None
            continue
        ships = by_passage.get(p, {})
        out[p] = {'present': len(ships), 'underway': sum(1 for v in ships.values() if v.get('underway')),
                  'vessels': sorted((v.get('name') or str(m)) for m, v in ships.items())[:20]}
    return out


def prune_history(history: List[Dict], now: datetime) -> List[Dict]:
    """Garde les relevés de la définition courante sur HISTORY_DAYS jours."""
    cutoff = (now - timedelta(days=HISTORY_DAYS)).isoformat()
    return [h for h in history or []
            if h.get('schema') == TRANSIT_SCHEMA and h.get('timestamp', '') >= cutoff]


def compute_deltas(snapshot: Dict, history: List[Dict], now: datetime) -> Tuple[Dict, List[str]]:
    """Variation en % du volume courant vs la moyenne des relevés de 1 à 7 jours.

    Retourne (deltas, gaps). Un passage en panne de données reçoit None et figure
    dans gaps : il ne doit jamais être lu comme une chute de trafic."""
    older_than = (now - timedelta(hours=BASELINE_MIN_AGE_H)).isoformat()
    samples: Dict[str, List[int]] = {}
    for h in history:
        if h.get('timestamp', '') >= older_than:
            continue
        typed = h.get('typed_share') or {}
        for p, cnt in (h.get('passages') or {}).items():
            if (typed.get(p) or 0) >= MIN_TYPED_SHARE:      # relevé dont les types étaient assez connus
                samples.setdefault(p, []).append(cnt)

    deltas: Dict[str, Optional[float]] = {}
    gaps: List[str] = []
    no_coverage = set(snapshot.get('no_coverage', []))
    for p, vals in samples.items():
        if len(vals) < BASELINE_MIN_SAMPLES:
            continue
        avg = sum(vals) / len(vals)
        current = snapshot['passages'].get(p)
        if (snapshot.get('typed_share') or {}).get(p, 0) < MIN_TYPED_SHARE:
            deltas[p] = None                                 # types trop peu connus : volume marchand incertain
            gaps.append(p)
            continue
        if p in no_coverage or current is None:
            deltas[p] = None
            gaps.append(p)
            continue
        deltas[p] = round((current - avg) / avg * 100, 1) if avg > 0 else 0.0
    return deltas, sorted(gaps)
