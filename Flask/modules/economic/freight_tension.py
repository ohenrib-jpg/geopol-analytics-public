"""
Indice maison de tension du fret conteneurs (S3b-bis, 15 octobre 2026).

Le système n'a aucune source du fret conteneurs : la clé « harpex » contient l'ETF BDRY (vrac sec), qui ne réagit pas aux
attaques en mer Rouge comme les conteneurs, et les indices publiés (Drewry WCI, Freightos FBX, SCFI) ne s'obtiennent
qu'en lisant des pages web, ce qui est fragile et souvent contraire à leurs conditions. L'indice est donc estimé avec les
seules données du logiciel, composante par composante, chacune publiée avec sa provenance :

1. Reroutage (AIS, poids 0,40) : part des cargos qui contournent l'Afrique par le Cap de Bonne-Espérance plutôt que de
   passer Bab-el-Mandeb. C'est le mécanisme même de la hausse du fret : en 2024, le détour par le Cap a fait tripler les
   taux conteneurs.
2. Marché (poids 0,35) : rendement sur 5 séances d'un panier d'armateurs conteneurs (ZIM, Maersk, Hapag-Lloyd, COSCO
   Shipping, Evergreen) contre le marché mondial (ACWI). Les armateurs anticipent les taux spot.
3. Congestion (poids 0,25) : occupation des ports de la route du Cap (Durban, Tanger Med) contre ceux de la route de
   Suez (Djibouti, Le Pirée). Poids réduit tant que l'audit du suivi des ports n'est pas fait.

Chaque composante est un écart à sa propre normale (écart-type robuste : médiane et écart absolu médian), et l'indice
est leur moyenne pondérée sur les composantes disponibles, avec la couverture correspondante.

Deux canaux sont publiés en observation, hors de l'indice, jusqu'à ce que la boucle de validation dise le sens et
l'avance de leur signal : les assureurs maritimes et réassureurs (une prime de risque de guerre qui monte peut les
servir ou leur coûter) et les distributeurs de carburant (impact sur les chaînes d'approvisionnement).

Par zone maritime (Golfe, mer Rouge, Pacifique occidental), un indice de perturbation possible croise la persistance
radio du SDR et l'écart d'occupation des ports de la zone : signal faible, jamais une preuve.
"""

import math
import statistics
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

VERSION = 'f1'
KEY_LATEST = 'logistics:freight_tension:latest'
KEY_HISTORY = 'logistics:freight_tension:history'
TTL_LATEST = 32400                # 9 h : la tâche tourne de 6 h à 22 h, la nuit ne doit pas la périmer
TTL_HISTORY = 200 * 86400
HISTORY_DAYS = 180
MIN_HISTORY = 10                  # jours d'historique propre avant de mesurer un écart à la normale
MIN_SNAPSHOTS = 24                # relevés AIS (30 min) pour la normale de secours sur 7 jours
MIN_CARGO = 5                     # cargos comptés dans les deux passages pour une part significative
RETURN_SESSIONS = 5
RETURN_LOOKBACK = 260             # séances pour la normale des rendements relatifs

CAPE, BAB = 'Cap de Bonne-Espérance', 'Bab-el-Mandeb'
CAPE_ROUTE_PORTS = ('ZADUR', 'MAPTM')            # Durban, Tanger Med
SUEZ_ROUTE_PORTS = ('DJJIB', 'GRPIR')            # Djibouti, Le Pirée
BENCHMARK = 'ACWI'
WEIGHTS = {'reroute': 0.40, 'market': 0.35, 'congestion': 0.25}

BASKETS = {
    'container_lines': {'label': 'Armateurs conteneurs', 'in_index': True,
                        'symbols': (('ZIM', 'ZIM Integrated Shipping'), ('MAERSK-B.CO', 'A.P. Moller-Maersk'),
                                    ('HLAG.DE', 'Hapag-Lloyd'), ('1919.HK', 'COSCO Shipping Holdings'),
                                    ('2603.TW', 'Evergreen Marine'))},
    'marine_insurers': {'label': 'Assureurs maritimes et réassureurs', 'in_index': False,
                        'symbols': (('BEZ.L', 'Beazley'), ('HSX.L', 'Hiscox'), ('LRE.L', 'Lancashire Holdings'),
                                    ('MUV2.DE', 'Munich Re'), ('SREN.SW', 'Swiss Re'), ('HNR1.DE', 'Hannover Re'))},
    'fuel_distributors': {'label': 'Distributeurs de carburant', 'in_index': False,
                          'symbols': (('WKC', 'World Kinect (carburants marine et aviation)'), ('RUI.PA', 'Rubis'),
                                      ('SUN', 'Sunoco'), ('VPK.AS', 'Vopak (stockage)'))},
}

# Ports de chaque zone maritime (codes du suivi des ports)
ZONE_PORTS = {
    'gulf': ('AEJEA', 'AEKHL'),
    'red_sea': ('DJJIB',),
    'west_pacific': ('TWKHH', 'CNSHA', 'CNNGB', 'KRPUS'),
}
ZONE_PORT_Z = 1.5                 # écart d'occupation des ports de la zone (hausse ou chute) pour l'indice de perturbation


def basket_symbols() -> List[Tuple[str, str]]:
    """(symbole, nom) de tous les paniers, pour l'univers de l'archive des cours."""
    return [s for b in BASKETS.values() for s in b['symbols']]


# Échelle minimale de chaque composante : une normale presque constante ne doit pas transformer un faible écart en
# dizaines d'écarts-types (ni rendre l'écart incalculable)
SCALE_FLOOR = {'reroute': 0.02, 'congestion': 2.0, 'market': 0.005, 'ports': 2.0}


def robust_z(value: Optional[float], baseline: Sequence[float], floor: float = 1e-9) -> Optional[float]:
    """Écart à la normale en écarts-types robustes (médiane, écart absolu médian × 1,4826), échelle bornée par `floor`."""
    vals = [float(v) for v in baseline if v is not None and math.isfinite(float(v))]
    if value is None or len(vals) < 3:
        return None
    med = statistics.median(vals)
    scale = max(statistics.median(abs(v - med) for v in vals) * 1.4826, floor)
    return round((float(value) - med) / scale, 3)


def level(z: Optional[float]) -> Optional[str]:
    if z is None:
        return None
    return 'crise' if z >= 2 else 'tension' if z >= 1 else 'détente' if z <= -1 else 'normal'


# ── 1. Reroutage (AIS) ────────────────────────────────────────────────────────────────────────────────────────────────

def _cargo(snapshot: dict, passage: str) -> Optional[int]:
    """Cargos en route dans le passage ; 0 si le passage est couvert sans cargo ; None s'il n'est pas couvert (absent
    des comptages ou signalé sans couverture)."""
    if passage in (snapshot.get('no_coverage') or []) or passage not in (snapshot.get('passages') or {}):
        return None
    entry = ((snapshot.get('cargo_mix') or {}).get(passage) or {}).get('cargo')
    return int(entry.get('count') or 0) if isinstance(entry, dict) else 0


def cape_share(snapshot: Optional[dict]) -> Optional[float]:
    """Part des cargos au Cap parmi Cap + Bab-el-Mandeb dans un relevé AIS ; None si un passage n'est pas couvert ou si
    trop peu de cargos sont comptés."""
    if not isinstance(snapshot, dict):
        return None
    cape, bab = _cargo(snapshot, CAPE), _cargo(snapshot, BAB)
    if cape is None or bab is None or cape + bab < MIN_CARGO:
        return None
    return round(cape / (cape + bab), 4)


def reroute_component(current: Optional[dict], ais_history: Optional[list], own_history: Optional[list]) -> dict:
    share = cape_share(current)
    if share is None:
        return {'z': None, 'status': 'absent', 'share': None,
                'note': "Cap de Bonne-Espérance ou Bab-el-Mandeb sans couverture AIS, ou trop peu de cargos"}
    daily = [h.get('reroute_share') for h in own_history or [] if isinstance(h, dict)]
    daily = [v for v in daily if v is not None]
    if len(daily) >= MIN_HISTORY:
        return {'z': robust_z(share, daily, SCALE_FLOOR['reroute']), 'status': 'measured', 'share': share,
                'baseline': 'daily', 'n': len(daily)}
    snaps = [cape_share(h) for h in ais_history or []]
    snaps = [v for v in snaps if v is not None]
    if len(snaps) >= MIN_SNAPSHOTS:
        return {'z': robust_z(share, snaps, SCALE_FLOOR['reroute']), 'status': 'measured', 'share': share,
                'baseline': 'ais_7d', 'n': len(snaps)}
    return {'z': None, 'status': 'warming', 'share': share, 'n': len(snaps)}


# ── 2. Marché : paniers d'actions contre le marché mondial ────────────────────────────────────────────────────────────

def _log_returns(closes: Sequence[Tuple[date, float]], k: int) -> Dict[date, float]:
    """{date de fin: rendement logarithmique sur k séances}."""
    out = {}
    for i in range(k, len(closes)):
        d, p = closes[i]
        p0 = closes[i - k][1]
        if p > 0 and p0 > 0:
            out[d] = math.log(p / p0)
    return out


def basket_component(closes_by_symbol: Dict[str, Sequence[Tuple[date, float]]], symbols: Iterable[str],
                     benchmark: Sequence[Tuple[date, float]], k: int = RETURN_SESSIONS) -> dict:
    """Rendement relatif sur k séances du panier équipondéré contre le marché, et son écart à sa normale sur un an."""
    bench = _log_returns(list(benchmark or []), k)
    per_symbol, used = [], []
    for sym in symbols:
        series = _log_returns(list(closes_by_symbol.get(sym) or []), k)
        if series:
            per_symbol.append(series)
            used.append(sym)
    if not per_symbol or not bench:
        return {'z': None, 'status': 'absent', 'symbols': used}
    # Rendement du panier à chaque date où le marché et au moins la moitié du panier sont cotés (places décalées)
    rel = {}
    for d, b in bench.items():
        vals = [s[d] for s in per_symbol if d in s]
        if len(vals) * 2 >= len(per_symbol):
            rel[d] = sum(vals) / len(vals) - b
    days = sorted(rel)[-RETURN_LOOKBACK:]
    if len(days) < 20:
        return {'z': None, 'status': 'warming', 'symbols': used, 'n': len(days)}
    last = rel[days[-1]]
    return {'z': robust_z(last, [rel[d] for d in days[:-1]], SCALE_FLOOR['market']), 'status': 'measured', 'symbols': used,
            'relative_return_pct': round((math.exp(last) - 1) * 100, 2), 'as_of': days[-1].isoformat(), 'n': len(days)}


# ── 3. Congestion portuaire ───────────────────────────────────────────────────────────────────────────────────────────

def _mean_occupancy(ports: dict, codes: Iterable[str]) -> Optional[float]:
    vals = []
    for c in codes:
        p = (ports or {}).get(c)
        occ = p.get('occupancy') if isinstance(p, dict) else p
        if isinstance(occ, (int, float)) and math.isfinite(occ):
            vals.append(float(occ))
    return sum(vals) / len(vals) if vals else None


def congestion_gap(ports: dict) -> Optional[float]:
    """Occupation moyenne des ports de la route du Cap moins celle des ports de la route de Suez (points)."""
    cape, suez = _mean_occupancy(ports, CAPE_ROUTE_PORTS), _mean_occupancy(ports, SUEZ_ROUTE_PORTS)
    return None if cape is None or suez is None else round(cape - suez, 2)


def congestion_component(ports: Optional[dict], port_history: Optional[list]) -> dict:
    gap = congestion_gap(ports or {})
    if gap is None:
        return {'z': None, 'status': 'absent', 'gap': None}
    past = [congestion_gap(h.get('ports') or {}) for h in port_history or [] if isinstance(h, dict)]
    past = [g for g in past if g is not None]
    if len(past) < MIN_HISTORY:
        return {'z': None, 'status': 'warming', 'gap': gap, 'n': len(past)}
    return {'z': robust_z(gap, past, SCALE_FLOOR['congestion']), 'status': 'measured', 'gap': gap, 'n': len(past)}


def port_z(ports: Optional[dict], port_history: Optional[list], codes: Iterable[str]) -> Optional[float]:
    """Écart de l'occupation moyenne des ports donnés à leur normale."""
    codes = tuple(codes)
    now = _mean_occupancy(ports or {}, codes)
    past = [_mean_occupancy(h.get('ports') or {}, codes) for h in port_history or [] if isinstance(h, dict)]
    past = [v for v in past if v is not None]
    return robust_z(now, past, SCALE_FLOOR['ports']) if now is not None and len(past) >= MIN_HISTORY else None


# ── Indice composite ──────────────────────────────────────────────────────────────────────────────────────────────────

def composite(components: Dict[str, dict]) -> Tuple[Optional[float], float]:
    """(indice, couverture) : moyenne pondérée des composantes mesurées ; couverture = somme de leurs poids."""
    num = den = 0.0
    for name, w in WEIGHTS.items():
        z = (components.get(name) or {}).get('z')
        if z is not None:
            num += w * max(-5.0, min(5.0, z))
            den += w
    return (round(num / den, 3) if den else None), round(den, 2)


def zone_hints(sdr_memory: Optional[dict], ports: Optional[dict], port_history: Optional[list], today: date) -> dict:
    """Par zone maritime : jours d'activité radio (SDR) sur 7, écart d'occupation des ports de la zone, et indice de
    perturbation possible quand les deux concordent (signal faible, jamais une preuve)."""
    from Flask.lib import sea_zones
    out = {}
    for zone, codes in ZONE_PORTS.items():
        days = sea_zones.activity_days(sdr_memory, zone, today) if sdr_memory is not None else None
        pz = port_z(ports, port_history, codes)
        out[zone] = {'sdr_days': days, 'port_z': pz,
                     'disruption_hint': bool(days is not None and days >= sea_zones.SDR_PERSISTENCE_DAYS
                                             and pz is not None and abs(pz) >= ZONE_PORT_Z)}
    return out


def build(transit: Optional[dict], ais_history: Optional[list], ports_all: Optional[dict], port_history: Optional[list],
          closes_by_symbol: Dict[str, Sequence[Tuple[date, float]]], own_history: Optional[list],
          sdr_memory: Optional[dict], now: datetime) -> dict:
    """Indice complet, publiable : composantes, indice, couverture, canaux d'observation et indices par zone."""
    from Flask.modules.satellite.port_engine import METHOD as PORT_METHOD
    ports = (ports_all or {}).get('ports') if isinstance(ports_all, dict) else None
    # Ports mesurés au radar seulement, normales de la seule méthode en cours (`METHOD` du moteur : postes réels sous
    # masque contrôlé, audit satellite 37.13) : les relevés antérieurs mesuraient une autre grandeur (bande entière,
    # fusion avec l'optique, puis postes réels sous des masques d'eau non contrôlés)
    if isinstance(ports, dict):
        ports = {c: p for c, p in ports.items() if isinstance(p, dict) and p.get('method') == 'sar'}
    bench = closes_by_symbol.get(BENCHMARK) or []
    today = now.date().isoformat()
    own_history = [h for h in own_history or [] if isinstance(h, dict) and str(h.get('date')) < today]
    port_history = [h for h in port_history or [] if isinstance(h, dict) and str(h.get('date')) < today
                    and h.get('method') == PORT_METHOD]
    components = {
        'reroute': reroute_component(transit, ais_history, own_history),
        'market': basket_component(closes_by_symbol, [s for s, _ in BASKETS['container_lines']['symbols']], bench),
        'congestion': congestion_component(ports, port_history),
    }
    z, coverage = composite(components)
    observation = {name: dict(basket_component(closes_by_symbol, [s for s, _ in b['symbols']], bench), label=b['label'])
                   for name, b in BASKETS.items() if not b['in_index']}
    return {
        'version': VERSION,
        'computed_at': now.isoformat(),
        'z': z,
        'level': level(z),
        'coverage': coverage,
        'components': components,
        'weights': dict(WEIGHTS),
        'observation': observation,
        'zones': zone_hints(sdr_memory, ports, port_history, now.date()),
    }


def history_entry(result: dict, today: date) -> dict:
    """Relevé quotidien gardé pour les normales propres de l'indice."""
    comps = result.get('components') or {}
    return {'date': today.isoformat(), 'z': result.get('z'),
            'reroute_share': (comps.get('reroute') or {}).get('share'),
            'congestion_gap': (comps.get('congestion') or {}).get('gap')}


def append_history(history: Optional[list], entry: dict, today: date) -> list:
    keep = [h for h in history or [] if isinstance(h, dict) and h.get('date') != entry['date']]
    keep.append(entry)
    cutoff = (today - timedelta(days=HISTORY_DAYS)).isoformat()
    return [h for h in keep if h['date'] >= cutoff][-HISTORY_DAYS:]
