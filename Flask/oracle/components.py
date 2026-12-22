"""
Flask/oracle/components.py
Composantes de l'Oracle : sources du système, échelle propre, poids (décisions de l'auteur du 01/11/2026).

Constat du 31/10/2026 (audit, addendum 58) : sur neuf composantes, trois lisaient des tables que plus rien ne
remplit (`market_indices`, `commodity_cache`), GDELT une colonne inexistante, les comptages RSS échouaient, ACLED
saturait, et chacune valait 0,5 « par défaut » en cas d'échec. La fusion de Dempster-Shafer recevait ce 0,5 comme une
preuve « stable ».

Principes
- Chaque composante lit une source du système par le catalogue commun (`Flask/lib/data_catalog.py`) : mesurée, reportée
  (avec son âge) ou absente. Une source absente ne produit aucune valeur.
- Échelle propre : l'écart de la valeur à sa propre histoire (moyenne exponentielle, demi-vie de 7 jours, soit 84
  passages de l'Oracle), en écarts-types, ramené sur 0-1 : 0,5 est le niveau habituel de la source, 1 et 0 à ±3 σ. Une
  source déjà publiée en écarts-types à sa propre histoire (fret, intrants agricoles, Facteur Z) est lue telle quelle.
  Échauffement : 24 passages (2 jours) sans valeur.
- Sens : `sign` dit quel sens de la source est une tension (+1 : la hausse ; −1 : la baisse) ; `two_sided` lit l'écart
  dans les deux sens (une activité portuaire qui s'effondre ou qui sature perturbe les flux).
- Une valeur reportée (au-delà de la fraîcheur attendue de sa source) est lue, avec son âge, mais n'apprend rien à
  l'histoire propre : répétée à chaque passage, elle écraserait la dispersion de la source. La fraîcheur attendue est
  celle du catalogue, alignée sur la cadence d'écriture de chaque source (addendum 60).
- Domaine : moyenne pondérée des seules composantes mesurées ; `coverage` est la part des poids mesurée. Aucune
  composante mesurée : le domaine est absent (None) et entre dans la fusion comme ignorance totale.
- Cinq domaines : l'approvisionnement (flux, fret, ports, passages, GDELT) est un domaine propre.
"""

import json
import logging
import math
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

# Méthode de calcul des composites, inscrite sur chaque ligne de `signals_history` : les lignes antérieures (méthode
# 'legacy', valeurs par défaut à 0,5) restent telles quelles mais ne se mélangent ni à la validation, ni aux poids, ni à
# la calibration des lignes actuelles (décision de l'auteur du 01/11/2026 : on date la bascule)
METHOD = 'composantes'
LEGACY_METHOD = 'legacy'
DOMAINS = ('economic', 'supply', 'political', 'emotional', 'game_theory')
COMPONENT_DOMAINS = ('economic', 'supply', 'political', 'emotional')      # la théorie des jeux a son pont propre
Z_FULL = 3.0                     # ±3 σ → 1 ou 0
HALF_LIFE_RUNS = 84              # 7 jours à un passage toutes les 2 heures
WARMUP_RUNS = 24                 # 2 jours
STATS_KEY = 'oracle:component_stats'
STATS_TTL = 60 * 86400


@dataclass(frozen=True)
class Component:
    domain: str
    name: str
    key: Optional[str]                        # clé du catalogue (None : lue hors Redis, voir `readers`)
    weight: float
    extract: Callable[[object], Optional[float]]
    sign: int = 1                             # +1 : la hausse est une tension ; −1 : la baisse
    native_z: bool = False                    # la source publie déjà un écart à sa propre histoire
    two_sided: bool = False                   # l'écart compte dans les deux sens
    floor: float = 1e-6                       # plancher de l'écart-type, dans l'unité de la source
    label: str = ''
    basis: Optional[Callable[[object], Optional[str]]] = None   # définition de la source (méthode) : son changement
    #                                                             remet l'histoire propre à zéro


def _num(v) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _mean(values: Iterable) -> Optional[float]:
    vals = [v for v in (_num(x) for x in values) if v is not None]
    return sum(vals) / len(vals) if vals else None


def _get(d, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def _ok(d) -> bool:
    """Une source qui publie `success` doit le dire vrai ; les autres sont lues telles quelles."""
    return isinstance(d, dict) and d.get('success', True) is not False


# ── Extractions (une valeur par source, ou None) ──────────────────────────────────────────────────────────────────────

def _real_rates(d):
    data = _get(d, 'data') if _ok(d) else None
    return _mean((_get(data, sid, 'latest_value') if _get(data, sid, 'latest_value') is not None
                  else _get(data, sid, 'value')) for sid in ('DFII5', 'DFII10', 'DFII20', 'DFII30'))


def _esi(d):
    """Moyenne des scores ESI des pays (`{ISO2: {score, level, ...}}`, energy_security_index.compute_esi_all)."""
    return _mean(v.get('score') for v in d.values() if isinstance(v, dict)) if isinstance(d, dict) else None


def _agri(d):
    return _mean(p.get('z_3m') for p in (_get(d, 'prices') or {}).values() if isinstance(p, dict))


def _transit(d):
    deltas = _get(d, 'deltas')
    return _mean(deltas.values()) if isinstance(deltas, dict) else None


def _transit_basis(d):
    """Définition du comptage AIS (schéma 3 : navires marchands seuls, addendum 68)."""
    return _get(d, 'schema')


def _port(d):
    """Indice global d'activité portuaire (`activity_index.global_index`, tâche de scan des ports)."""
    return _num(_get(d, 'activity_index', 'global_index'))


def _port_basis(d):
    """Méthode de l'indice portuaire (`METHOD` du moteur des ports) : un changement de méthode remet
    l'histoire propre de la composante à zéro (échauffement), sans mélanger deux grandeurs."""
    return _get(d, 'activity_index', 'method')


def _acled(field):
    return lambda d: _num(_get(d, field)) if _ok(d) else None


def _conflict_index(d):
    return _mean(c.get('score') for c in (_get(d, 'countries') or {}).values() if isinstance(c, dict))


def _sanctions(d):
    if not _ok(d):
        return None
    if _num(d.get('count')) is not None:
        return _num(d['count'])
    data = d.get('data')
    return float(len(data)) if isinstance(data, list) else None


def _length(field):
    def read(d):
        v = _get(d, field)
        return float(len(v)) if isinstance(v, list) else None
    return read


def _deaths(d):
    return _num(_get(d, 'total_deaths_mentioned')) if _ok(d) else None


def _facteur_z(d):
    items = d if isinstance(d, list) else _get(d, 'data')
    if not isinstance(items, list):
        return None
    return _mean(abs(_num(i.get('z'))) for i in items if isinstance(i, dict) and _num(i.get('z')) is not None)


def _osome_volume(d):
    v = _get(d, 'propagations_7d')
    return float(len(v)) if isinstance(v, list) else _num(v)


def _osome_speed(d):
    v = _num(_get(d, 'avg_speed_hours'))
    return v if v else None          # 0 : valeur posée quand aucune propagation n'est mesurée, pas une vitesse


COMPONENTS: List[Component] = [
    # Économique et financier
    Component('economic', 'regime', 'economic:market_regime:signals', 0.30,
              lambda d: _num(_get(d, 'composite_score')), label='Régime de marché'),
    Component('economic', 'real_rates', 'flux:macro:fred:real_rates', 0.20, _real_rates, sign=-1, floor=0.01,
              label='Taux réels (TIPS)'),
    Component('economic', 'energy', 'energy:esi:all', 0.20, _esi, label='Stress énergétique (ESI)'),
    Component('economic', 'fear_greed', 'economic:fear_greed:latest', 0.15,
              lambda d: _num(_get(d, 'value')), sign=-1, label='Peur et avidité'),
    Component('economic', 'agri_inputs', 'economic:agri_inputs:signals', 0.15, _agri, native_z=True,
              label='Intrants agricoles (écart sur 3 mois)'),
    # Flux et approvisionnement
    Component('supply', 'freight', 'logistics:freight_tension:latest', 0.25,
              lambda d: _num(_get(d, 'z')), native_z=True, label='Tension du fret'),
    Component('supply', 'lsi', 'economic:logistics_stress:signals', 0.20,
              lambda d: _num(_get(d, 'score')), label='Stress logistique (LSI)'),
    Component('supply', 'transit', 'lsi:transit:volumes', 0.20, _transit, sign=-1, label='Passages maritimes (AIS)',
              basis=_transit_basis),
    Component('supply', 'ports', 'port:occupancy:all', 0.20, _port, two_sided=True, label='Activité portuaire',
              basis=_port_basis),
    Component('supply', 'gdelt', 'gdelt:tone:strategic_access', 0.15,
              lambda d: _num(_get(d, 'avg_tone')), sign=-1, floor=0.01,
              label="Ton GDELT de l'accès stratégique"),
    # Politique
    Component('political', 'acled_events', 'sec:acled:summary', 0.125, _acled('total_events'),
              label='Événements ACLED'),
    Component('political', 'acled_fatalities', 'sec:acled:summary', 0.125, _acled('total_fatalities'),
              label='Victimes ACLED'),
    Component('political', 'conflict_index', 'investo:conflict_index', 0.20, _conflict_index,
              label='Indice de conflit (moyenne des pays)'),
    Component('political', 'sanctions', 'sec:sanctions:summary', 0.15, _sanctions, label='Sanctions'),
    Component('political', 'eu_measures', 'economic:eu_measures:active', 0.10, _length('measures'),
              label="Mesures de l'UE en vigueur"),
    Component('political', 'relations', 'relations:summary:latest', 0.10, _length('hot_pairs'),
              label='Relations diplomatiques tendues'),
    Component('political', 'deaths', 'sec:death:days7', 0.10, _deaths, label='Morts sur 7 jours'),
    Component('political', 'events', None, 0.10, lambda d: _num(d), label="Événements de l'Oracle"),
    # Émotionnel
    Component('emotional', 'social_sentiment', None, 0.35, lambda d: _num(d), sign=-1, floor=0.01,
              label='Sentiment social'),
    Component('emotional', 'facteur_z', 'investo:facteur_z', 0.35, _facteur_z, native_z=True, two_sided=True,
              label='Facteur Z (écart moyen)'),
    Component('emotional', 'propagation_volume', 'osome:dashboard:latest', 0.20, _osome_volume,
              label='Propagations (7 jours)'),
    Component('emotional', 'propagation_speed', 'osome:dashboard:latest', 0.10, _osome_speed, sign=-1, floor=0.1,
              label='Vitesse de propagation'),
]


# ── Échelle propre ────────────────────────────────────────────────────────────────────────────────────────────────────

def _alpha() -> float:
    return 1.0 - 0.5 ** (1.0 / HALF_LIFE_RUNS)


def ewma_update(st: Optional[dict], x: float) -> dict:
    """Moyenne et variance exponentielles. Pas α_n = max(α, 1/n) : moyenne et variance exactes des n premières
    valeurs tant que n < 1/α, puis oubli exponentiel (sans cela, la moyenne resterait collée à la première valeur
    pendant des semaines)."""
    if not st or not st.get('n'):
        return {'mean': x, 'var': 0.0, 'n': 1}
    n = st['n'] + 1
    a = max(_alpha(), 1.0 / n)
    diff = x - st['mean']
    incr = a * diff
    return {'mean': st['mean'] + incr, 'var': (1.0 - a) * (st['var'] + diff * incr), 'n': n}


def ewma_sigma(st: dict, floor: float) -> float:
    """Écart-type, avec plancher dans l'unité de la source."""
    return max(math.sqrt(max(st.get('var', 0.0), 0.0)), floor)


def to_unit(z: float, sign: int = 1, two_sided: bool = False) -> float:
    """Écart en σ → 0-1 (0,5 = niveau habituel)."""
    signed = abs(z) if two_sided else sign * z
    return max(0.0, min(1.0, 0.5 + signed / (2.0 * Z_FULL)))


def score(comp: Component, raw: Optional[float], book: Dict[str, dict], learn: bool = True,
          basis: Optional[str] = None) -> dict:
    """{raw, z, value, status} ; met à jour `book` (histoire propre) si la valeur existe et que `learn`.
    basis : définition de la source ; une histoire apprise sous une autre définition n'est pas lue (échauffement)."""
    if raw is None:
        return {'raw': None, 'z': None, 'value': None, 'status': 'absent'}
    if comp.native_z:
        return {'raw': raw, 'z': round(raw, 3), 'value': round(to_unit(raw, comp.sign, comp.two_sided), 4),
                'status': 'measured'}
    st = book.get(comp.name)
    if st is not None and st.get('basis') != basis:
        st = None
    z = None
    if st and st.get('n', 0) >= WARMUP_RUNS:
        z = (raw - st['mean']) / ewma_sigma(st, comp.floor)
    if learn:
        book[comp.name] = ewma_update(st, raw)
        if basis is not None:
            book[comp.name]['basis'] = basis
    if z is None:
        return {'raw': raw, 'z': None, 'value': None, 'status': 'warming', 'n': (st or {}).get('n', 0)}
    return {'raw': raw, 'z': round(z, 3), 'value': round(to_unit(z, comp.sign, comp.two_sided), 4),
            'status': 'measured'}


def domain_composite(scored: Dict[str, dict], domain: str) -> dict:
    """{composite, coverage} sur les seules composantes mesurées du domaine (None : aucune)."""
    comps = [c for c in COMPONENTS if c.domain == domain]
    total = sum(c.weight for c in comps)
    done = [(c.weight, scored[c.name]['value']) for c in comps
            if scored.get(c.name, {}).get('value') is not None]
    w = sum(wt for wt, _ in done)
    if not w:
        return {'composite': None, 'coverage': 0.0}
    return {'composite': round(sum(wt * v for wt, v in done) / w, 4), 'coverage': round(w / total, 3)}


# ── Lecture ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def load_book(rc) -> Dict[str, dict]:
    try:
        raw = rc.hgetall(STATS_KEY) or {}
    except Exception:
        return {}
    out = {}
    for k, v in raw.items():
        try:
            parsed = json.loads(v)
        except (TypeError, ValueError):
            continue
        if isinstance(parsed, dict):
            out[k.decode() if isinstance(k, bytes) else k] = parsed
    return out


def save_book(rc, book: Dict[str, dict]) -> None:
    try:
        pipe = rc.pipeline()
        for name, st in book.items():
            pipe.hset(STATS_KEY, name, json.dumps(st))
        pipe.expire(STATS_KEY, STATS_TTL)
        pipe.execute()
    except Exception as e:
        logger.warning('[ORACLE:P1] histoire des composantes non enregistrée : %s', e)


LSI_KEY = 'economic:logistics_stress:signals'


def lsi_counts_ports(lsi) -> bool:
    """Le LSI compte les ports (composante `ports_congestion` mesurée ; Q26, `economic/protocols/lsi_ports.md`)."""
    return _num(_get(lsi, 'components', 'ports_congestion')) is not None


def collect(rc, extra: Optional[Dict[str, Optional[float]]] = None, persist: bool = False,
            read=None) -> Dict[str, dict]:
    """{domaine: {composite, coverage, components: {nom: {...}}, sources}} pour les quatre domaines à composantes.

    extra : valeurs lues hors Redis (événements de l'Oracle, sentiment social), None si absentes.
    persist : seul le passage du pipeline apprend l'histoire propre (la validation P4 lit sans apprendre).
    read : lecture du catalogue (par défaut `data_catalog.read`), remplaçable dans les tests."""
    from Flask.lib import data_catalog as catalog
    read = read or (lambda key: catalog.read(rc, key))
    book = load_book(rc) if rc is not None else {}
    envelopes: Dict[str, object] = {}
    scored: Dict[str, dict] = {}
    for comp in COMPONENTS:
        if comp.key is None:
            raw, status, age = (extra or {}).get(comp.name), None, None
        else:
            if comp.key not in envelopes:
                try:
                    envelopes[comp.key] = read(comp.key)
                except Exception as e:
                    logger.debug('[ORACLE:P1] %s illisible : %s', comp.key, e)
                    envelopes[comp.key] = None
            env = envelopes[comp.key]
            value = getattr(env, 'value', None) if env is not None else None
            status = getattr(env, 'status', 'absent') if env is not None else 'absent'
            age = getattr(env, 'age_s', None) if env is not None else None
            try:
                raw = comp.extract(value) if value is not None and status != 'absent' else None
            except Exception as e:
                logger.debug('[ORACLE:P1] %s : extraction impossible : %s', comp.name, e)
                raw = None
        basis = None
        if comp.basis is not None and comp.key is not None and value is not None:
            try:
                basis = comp.basis(value)
            except Exception:
                basis = None
        s = score(comp, raw, book, learn=status != 'carried', basis=basis)
        s.update(domain=comp.domain, weight=comp.weight, source=comp.key or 'base',
                 source_status=status, age_s=round(age) if age is not None else None, label=comp.label)
        scored[comp.name] = s
    # Ports comptés dans le LSI (Q26, 11/12/2026) : la composante « ports » sort du composite de son domaine, pour ne
    # pas compter deux fois les mêmes ports ; son histoire propre continue de s'apprendre. La congestion de la tension
    # du fret (écart entre les routes du Cap et de Suez) reste : grandeur relative, recouvrement partiel (protocole, § 7)
    lsi_env = envelopes.get(LSI_KEY)
    if 'ports' in scored and lsi_counts_ports(getattr(lsi_env, 'value', None) if lsi_env is not None else None):
        scored['ports'].update(value=None, z=None, status='in_lsi')
    if persist and rc is not None:
        save_book(rc, {c.name: book[c.name] for c in COMPONENTS if c.name in book and not c.native_z})
    out = {}
    for domain in COMPONENT_DOMAINS:
        comps = {c.name: scored[c.name] for c in COMPONENTS if c.domain == domain}
        agg = domain_composite(scored, domain)
        out[domain] = {**agg, 'components': comps,
                       'sources': sorted({c['source'] for c in comps.values() if c['status'] == 'measured'})}
    return out
