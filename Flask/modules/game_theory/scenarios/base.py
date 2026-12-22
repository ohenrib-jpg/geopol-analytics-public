"""
Base class for geopolitical game scenarios.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from itertools import product
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple
import numpy as np

from Flask.lib import data_catalog as catalog

ESC, SQ, DE = frozenset(['escalation']), frozenset(['status_quo']), frozenset(['de_escalation'])
FRAME = frozenset(['escalation', 'status_quo', 'de_escalation'])


# ── Moindre engagement (vérification du 12/12/2026, décision de l'auteur) ─────────────────────────────────────────────
# Une entrée absente n'est pas une valeur : c'est l'ensemble de ses valeurs possibles (son domaine). Toute grandeur
# calculée devient son enveloppe sur ce domaine (principe de moindre engagement, Smets) :
#   - une condition de modificateur vaut vrai, faux ou INCONNU (logique de Kleene) ; inconnue, elle ne touche pas le jeu
#     ponctuel (postulat de départ : gains nominaux et modificateurs mesurés) mais élargit le jeu à intervalles du
#     minimax robuste de [min(0, MOD) ; max(0, MOD)] par case ;
#   - une masse de preuve est l'enveloppe inférieure des masses possibles (le minimum, ensemble focal par ensemble
#     focal), le reste allant à l'inconnu Θ : la croyance garde ce qui est vrai pour toute valeur de l'inconnue, la
#     plausibilité s'ouvre jusqu'à ce qu'elle permet, et l'écart Pl − Bel porte le poids de l'inconnu. Une absence n'est
#     jamais comptée comme un calme.

def any3(*states: Optional[bool]) -> Optional[bool]:
    """OU de Kleene : vrai si l'un est vrai, faux si tous sont faux, inconnu sinon."""
    if any(s is True for s in states):
        return True
    if all(s is False for s in states):
        return False
    return None


class PayoffModel:
    """Jeu ponctuel (A, B) et jeu à intervalles ([A_lo, A_hi], [B_lo, B_hi]) construits ensemble.

    Un modificateur dont la condition est vraie s'ajoute aux deux ; inconnue, il n'élargit que les intervalles."""

    def __init__(self, A: np.ndarray, B: np.ndarray):
        self.A = np.array(A, dtype=float)
        self.B = np.array(B, dtype=float)
        self.A_lo, self.A_hi = self.A.copy(), self.A.copy()
        self.B_lo, self.B_hi = self.B.copy(), self.B.copy()
        self.active: List[str] = []
        self.unknown: List[str] = []

    def apply(self, name: str, state: Optional[bool], mod_a, mod_b) -> None:
        mod_a, mod_b = np.asarray(mod_a, dtype=float), np.asarray(mod_b, dtype=float)
        if state is True:
            for m in (self.A, self.A_lo, self.A_hi):
                m += mod_a
            for m in (self.B, self.B_lo, self.B_hi):
                m += mod_b
            self.active.append(name)
        elif state is None:
            self.widen(name, np.minimum(mod_a, 0), np.maximum(mod_a, 0), np.minimum(mod_b, 0), np.maximum(mod_b, 0))

    def add_point(self, mod_a, mod_b) -> None:
        """Modificateur mesuré sans condition (couplage économique mesuré)."""
        for m in (self.A, self.A_lo, self.A_hi):
            m += np.asarray(mod_a, dtype=float)
        for m in (self.B, self.B_lo, self.B_hi):
            m += np.asarray(mod_b, dtype=float)

    def widen(self, name: str, lo_a, hi_a, lo_b, hi_b) -> None:
        """Part inconnue d'un modificateur : bornes basse et haute de son effet, case par case."""
        self.A_lo += np.asarray(lo_a, dtype=float)
        self.A_hi += np.asarray(hi_a, dtype=float)
        self.B_lo += np.asarray(lo_b, dtype=float)
        self.B_hi += np.asarray(hi_b, dtype=float)
        if name not in self.unknown:
            self.unknown.append(name)

    def zero_sum_bounds(self) -> Tuple[np.ndarray, np.ndarray]:
        """Bornes de la composante à somme nulle (A − B) / 2 sur le jeu à intervalles."""
        return (self.A_lo - self.B_hi) / 2, (self.A_hi - self.B_lo) / 2


@dataclass
class Actor:
    """A geopolitical actor in the game."""
    id: str
    name: str
    strategies: List[str]
    type: str = 'state'  # state, non-state, coalition
    capabilities: Dict[str, float] = field(default_factory=dict)


@dataclass
class ScenarioResult:
    """Full result of a scenario analysis."""
    scenario_id: str
    actors: List[Actor]
    game_value: float
    equilibrium_strategies: Dict[str, Dict[str, float]]  # actor_id → {strategy: prob}
    delta_signals: Dict[str, Optional[float]]  # actor_id → √JSD(Nash, observed), None when not observed
    ds_metrics: Dict[str, float]          # Dempster-Shafer confidence metrics
    projections: List[Dict]               # timeline projections
    metadata: Dict = field(default_factory=dict)


class ScenarioGame(ABC):
    """
    Abstract base for geopolitical game scenarios.

    Subclasses implement:
    - define_actors(): who plays
    - build_payoff_matrix(): what are the incentives
    - observe_behavior(): what are actors actually doing (from data)
    - compute_delta(): gap between Nash prediction and observed behavior

    Observed behaviour (vérification du 12/12/2026): `observe_behavior` maps measured inputs to an estimated mixed
    strategy per actor through a fixed table (an estimate, not a measurement). A missing input takes its domain (least
    commitment, decision of the author of 13/12/2026): the observation becomes a set of possible strategies and the
    delta an interval [Δmin ; Δmax]; the published delta is Δmin, the deviation that holds whatever the missing values.
    With no input of an actor observed, observation and delta are None: before this check, a hard-coded « default »
    distribution and `or 0` substitutes produced deltas of 0.25 to 0.69 with no data at all, read by the Trade-Bot as
    deviating actors.
    """

    # {actor_id: {'required': entrées à deux valeurs lues, 'positive_only': entrées qui ne voient que le positif}}
    OBSERVATION_INPUTS: Dict[str, Dict[str, tuple]] = {}

    # Lecture du risque (vérification du 12/12/2026) : la largeur Pl − Bel est de l'ignorance ; au-delà de ce seuil,
    # aucun niveau de risque n'est publié (avant, une ignorance totale, Pl = 1, valait « escalade probable »).
    # Seuil de 0,5 confirmé par l'auteur le 13/12/2026.
    UNDETERMINED_WIDTH = 0.5

    @abstractmethod
    def define_actors(self) -> List[Actor]:
        """Define the players and their available strategies."""
        pass

    @abstractmethod
    def build_payoff_matrix(self, data: Dict) -> tuple:
        """
        Build payoff matrices from current intelligence data.

        Returns:
            (A, B) for 2-player games, or payoff tensor for N-player
        """
        pass

    @abstractmethod
    def observe_behavior(self, data: Dict) -> Dict[str, np.ndarray]:
        """
        Infer observed mixed strategy from real-world data.

        Returns:
            {actor_id: observed_mixed_strategy}
        """
        pass

    @abstractmethod
    def build_evidence(self, data: Dict) -> list:
        """
        Build Dempster-Shafer mass functions from intelligence sources.

        Returns:
            List of MassFunction objects
        """
        pass

    def payoff_model(self, data: Dict) -> PayoffModel:
        """Jeu ponctuel et jeu à intervalles. Par défaut (scénario sans entrée inconnue) : le jeu ponctuel seul."""
        A, B = self.build_payoff_matrix(data)
        return PayoffModel(A, B)

    # ── Provenance des entrées (S3b, 15 octobre 2026) ──────────────────────────────────────────────────────────────
    # Chaque source de preuve déclare ses entrées. Une entrée est mesurée, reportée (plus vieille que sa fraîcheur),
    # absente ou inconnue (aucune source dans le système). Une source dont aucune entrée n'est observée ne produit
    # AUCUNE preuve : l'ignorance monte, jamais une valeur par défaut déguisée en calme (avant cet audit, un transit AIS
    # absent valait 0 % et donnait une masse 0,5 au statu quo).
    EVIDENCE_INPUTS: Dict[str, tuple] = {}
    # Entrées sans aucune source dans le système : soumises à l'administrateur plutôt qu'inventées
    UNMEASURED_INPUTS: Dict[str, str] = {}
    # Sources qui ne voient que le positif (incidents ACLED : liste plafonnée, un compte nul n'est pas un calme mesuré).
    # Leur preuve compte quand elle existe ; elles restent hors de la couverture, qu'elles ne pourraient que pénaliser
    # en temps calme.
    POSITIVE_ONLY_SOURCES: tuple = ()

    @staticmethod
    def input_status(data: Optional[Dict], name: str) -> str:
        data = data or {}
        prov = data.get('_inputs') or {}
        if name in prov:
            return prov[name].get('status', catalog.ABSENT)
        # Données fournies à la main (API, tests) : une valeur présente est une mesure
        return catalog.MEASURED if data.get(name) is not None else catalog.ABSENT

    def observed(self, data: Optional[Dict], *names: str) -> bool:
        """Vrai si au moins une des entrées est mesurée ou reportée."""
        return any(self.input_status(data, n) in (catalog.MEASURED, catalog.CARRIED) for n in names)

    def evidence_status(self, data: Optional[Dict]) -> Dict[str, str]:
        """{source de preuve: meilleur statut de ses entrées}."""
        out = {}
        for src, names in self.EVIDENCE_INPUTS.items():
            statuses = [self.input_status(data, n) for n in names]
            out[src] = next((s for s in (catalog.MEASURED, catalog.CARRIED) if s in statuses), catalog.ABSENT)
        return out

    def data_quality(self, data: Optional[Dict]) -> Dict:
        """Couverture publiée avec le résumé : part des sources de preuve observées (mesurée 1, reportée 0,5)."""
        ev = self.evidence_status(data)
        counted = {k: v for k, v in ev.items() if k not in self.POSITIVE_ONLY_SOURCES}
        return {
            'data_coverage': catalog.coverage(counted.values()),
            'missing_sources': sorted(k for k, v in counted.items() if v == catalog.ABSENT),
            'evidence_status': ev,
            'unmeasured_inputs': dict(self.UNMEASURED_INPUTS),
            'inputs': (data or {}).get('_inputs') or {},
        }

    # ── Moindre engagement : conditions à trois états et enveloppes de masses ──────────────────────────────────────

    COUPLING_CACHE_S = 600

    def apply_coupling(self, model: PayoffModel, actor_a: str, actor_b: str) -> None:
        """Couplage économique : modificateur mesuré dans le jeu ponctuel, part inconnue dans le jeu à intervalles."""
        # Couplage gardé COUPLING_CACHE_S secondes par instance : sa source (COMTRADE annuel) change une fois par semaine,
        # et chaque construction du jeu (calibration, analyse, intervalle du Delta) le relisait dans Redis
        cache = self.__dict__.setdefault('_coupling_cache', {})
        key = (actor_a, actor_b, model.A.shape)
        hit = cache.get(key)
        if hit is not None and time.monotonic() - hit[0] < self.COUPLING_CACHE_S:
            b = hit[1]
        else:
            b = self.coupling_engine.payoff_modifier_bounds(actor_a, actor_b, model.A.shape[0], model.A.shape[1])
            cache[key] = (time.monotonic(), b)
        model.add_point(b['point_a'], b['point_b'])
        if b['unknown']:
            model.widen('economic_coupling', b['lo_a'], b['hi_a'], b['lo_b'], b['hi_b'])

    def tri(self, data: Optional[Dict], name: str, test: Callable = bool) -> Optional[bool]:
        """Condition sur une entrée : vraie ou fausse si elle est observée (mesurée ou reportée), inconnue sinon."""
        if not self.observed(data, name):
            return None
        return bool(test((data or {})[name]))

    def candidates(self, data: Optional[Dict], name: str, domain: Iterable) -> list:
        """Valeur observée, ou valeurs représentatives de son domaine (bornes et points de rupture des seuils)."""
        if self.observed(data, name):
            return [(data or {})[name]]
        return list(domain)

    def envelope_mass(self, fn: Callable[..., Optional[Dict]], reliability: float, grids: Dict[str, list]):
        """Enveloppe inférieure des masses possibles, affaiblie par la fiabilité ; None si aucune preuve n'est sûre.

        `fn(**valeurs)` rend les masses des ensembles focaux autres que Θ, None si la source ne prouve rien pour ces
        valeurs, ou False pour une combinaison impossible (écartée). Les grilles doivent contenir un point de chaque
        palier atteignable des seuils de `fn` : les masses étant constantes ou monotones par palier, le minimum sur la
        grille est le minimum sur le domaine. La fonction obtenue est moins engagée que chacune des fonctions possibles
        (sa croyance est plus basse, sa plausibilité plus haute)."""
        names = list(grids)
        results = []
        for combo in product(*(grids[n] for n in names)):
            m = fn(**dict(zip(names, combo)))
            if m is False:
                continue
            results.append(m or {})
        if not results:
            return None
        focal = set().union(*results)
        low = {k: min(r.get(k, 0.0) for r in results) for k in focal}
        low = {k: v for k, v in low.items() if v > 1e-12}
        return self.mass(low, reliability) if low else None

    # Domaines représentatifs des entrées communes (bornes et points de rupture des seuils de leurs fonctions de masse)
    TENSION_GRID = (0.0, 30.0, 30.0001, 50.0, 100.0)          # tension de conflit 0-100 : seuils 30 (preuve), 50 (gains)
    GDELT_GRID = (0, 3, 4, 25, 1000)                            # comptes GDELT : seuil 3, plafond de masse atteint à 25
    COUNT_GRID = (0, 2, 5, 10, 11)                              # mesures d'État : seuils 2, 5 (7 j), 10 (30 j)

    def conflict_intel_mass(self, data: Optional[Dict], reliability: float = 0.7):
        """Renseignement de conflit (ConflictDetector + GDELT), même formule qu'avant ; une entrée absente prend son
        domaine au lieu de 0, qui gonflait la masse du statu quo (une absence comptée comme un calme)."""
        def fn(gdelt, tension):
            conflict_t = tension / 100
            if gdelt > 3 or conflict_t > 0.3:
                esc = min(0.25, conflict_t * 0.3 + gdelt * 0.01)
                return {ESC: esc, SQ: max(0.05, 0.3 - esc)}
            return None
        return self.envelope_mass(fn, reliability, {
            'gdelt': self.candidates(data, 'gdelt_event_count', self.GDELT_GRID),
            'tension': self.candidates(data, 'conflict_tension', self.TENSION_GRID),
        })

    @staticmethod
    def state_measures_masses(against_7d: int, against_30d: int, eased_30d: int) -> Dict:
        """Masses (avant affaiblissement) des mesures d'État visant l'acteur."""
        if against_7d >= 5:
            return {ESC: 0.5, SQ: 0.1}
        if against_7d >= 2 or against_30d >= 10:
            return {ESC: 0.3, SQ: 0.25}
        if eased_30d > against_30d:
            return {DE: 0.3, SQ: 0.3}
        return {SQ: 0.4}

    def state_measures_envelope(self, data: Optional[Dict], countries: List[Tuple[str, str, str]],
                                reliability: float = 0.80):
        """Mesures d'État visant un ou plusieurs pays (le plus visé compte) : (7 j, 30 j, assouplies 30 j) par pays.
        Une entrée absente prend son domaine (7 j ≤ 30 j) au lieu de 0."""
        grids = {}
        for k, (n7, n30, ne) in enumerate(countries):
            grids[f'a7_{k}'] = self.candidates(data, n7, self.COUNT_GRID)
            grids[f'a30_{k}'] = self.candidates(data, n30, self.COUNT_GRID)
            grids[f'e_{k}'] = self.candidates(data, ne, self.COUNT_GRID)

        def fn(**v):
            n = len(countries)
            if any(v[f'a7_{k}'] > v[f'a30_{k}'] for k in range(n)):
                return False                                     # 7 jours inclus dans 30 jours : impossible
            return self.state_measures_masses(max(v[f'a7_{k}'] for k in range(n)),
                                              max(v[f'a30_{k}'] for k in range(n)),
                                              max(v[f'e_{k}'] for k in range(n)))
        return self.envelope_mass(fn, reliability, grids)

    def mass(self, masses: Dict, reliability: float):
        """Fonction de masse sur {escalade, statu quo, désescalade}, le reste sur Θ, affaiblie par la fiabilité."""
        masses = dict(masses)
        masses[FRAME] = max(0.0, 1.0 - sum(v for k, v in masses.items() if k != FRAME))
        return self.ds_engine.discount(self.ds_engine.create_mass(FRAME, masses), reliability)

    def ignorance_if_empty(self, evidence: list) -> list:
        """Rien d'observé : ignorance totale, jamais un statu quo inventé."""
        if not evidence:
            evidence.append(self.ds_engine.create_mass(FRAME, {FRAME: 1.0}))
        return evidence

    # Preuves communes à tous les scénarios (mêmes règles que le triple levier chinois)

    def state_measures_mass(self, against_7d: int, against_30d: int, eased_30d: int, reliability: float = 0.80):
        """Mesures d'État visant l'acteur (OFAC, Federal Register, UE, Royaume-Uni, Canada : module des relations)."""
        return self.mass(self.state_measures_masses(against_7d, against_30d, eased_30d), reliability)

    def media_dissonance_mass(self, max_abs_z: float, reliability: float = 0.55):
        """Facteur Z sectoriel de l'Investo-Meter (dissonance presse / réseaux : écart de sentiments mis à l'échelle (÷ 20), pas un écart-type)."""
        if max_abs_z >= 2:
            m = {ESC: 0.3}
        elif max_abs_z >= 1:
            m = {ESC: 0.15, SQ: 0.15}
        else:
            m = {SQ: 0.2}
        return self.mass(m, reliability)

    def incidents_mass(self, count: int, reliability: float = 0.60):
        """Incidents armés recensés (ACLED/UCDP). La liste source est plafonnée : seul un compte positif est une preuve."""
        return self.mass({ESC: 0.4} if count >= 3 else {ESC: 0.2, SQ: 0.2}, reliability)

    def naval_posture_mass(self, buildup: bool, corroborated: bool):
        """Posture navale de la zone (S3b-bis) : renforcement attesté par la presse ; la persistance radio du SDR dans
        la zone (corroboration) relève la fiabilité, sans jamais suffire seule."""
        m = {ESC: 0.3} if buildup else {SQ: 0.15}
        return self.mass(m, 0.6 if (buildup and corroborated) else 0.45)

    def disruption_hint_mass(self):
        """Persistance radio et ports de la zone hors de leur normale : perturbation possible (signal faible)."""
        return self.mass({ESC: 0.15}, 0.35)

    # ── Comportement observé et signal Delta ──────────────────────────────────────────────────────────────────────

    # Domaines des entrées du comportement observé (bornes et points de rupture de tous les seuils des tables
    # d'observation). La tension de conflit agit de façon continue (glissement vers l'escalade, de 0,09 à 0,2 au-delà de
    # 30) : son domaine est parcouru point par point de tension.
    _TRANSIT = (-100.0, -50.01, -50.0, -40.01, -40.0, -20.01, -20.0, -15.01, -15.0, -5.01, -5.0, 0.0, 100.0)
    OBSERVATION_DOMAINS: Dict[str, tuple] = {
        'strait_transit_delta_pct': _TRANSIT, 'transit_delta_pct': _TRANSIT, 'suez_transit_delta_pct': _TRANSIT,
        'rss_taiwan_severity': (0.0, 50.0, 50.01, 60.0, 60.01, 100.0),
        'rss_hormuz_severity': (0.0, 50.0, 50.01, 60.0, 60.01, 100.0),
        'rss_red_sea_severity': (0.0, 50.0, 50.01, 60.0, 60.01, 100.0),
        'rss_kashmir_severity': (0.0, 50.0, 50.01, 60.0, 60.01, 100.0),
        'conflict_tension': tuple(sorted(set(float(x) for x in range(0, 101)) | {30.01})),
        'pla_exercises_active': (False, True), 'us_carrier_pacific': (False, True), 'carrier_present': (False, True),
        'terror_attack_recent': (False, True), 'us_strikes_reported': (False, True),
        'incident_count': (0, 3, 4, 5, 6, 8, 9, 10, 11, 100),          # positif seulement : absent = 0 ou plus
        'kashmir_incidents_7d': (0, 2, 3, 4, 5, 6, 7, 8, 100),
        'measures_by_cn_30d': (0, 1, 3, 100),
        'minerals_vs_semis_pct': (-20.0, 2.99, 3.0, 20.0),
        'measures_against_cn_7d': (0, 2, 3, 100), 'measures_against_cn_30d': (0, 9, 10, 100),
    }

    def behavior_observation(self, data: Optional[Dict]) -> Tuple[Dict[str, Optional[List[np.ndarray]]], Dict[str, Dict]]:
        """{acteur: stratégies mixtes possibles, ou None} et, pour chaque acteur, statut et entrées manquantes.

        Moindre engagement (décision de l'auteur du 13/12/2026) : une entrée manquante prend son domaine, d'où un
        ensemble de comportements possibles (statut « partial ») ; toutes mesurées ou reportées, un seul comportement
        (« estimated »). Un acteur dont aucune entrée n'est observée n'a pas de comportement observé (« absent »)."""
        data = data or {}
        observed, info = {}, {}
        for actor in self.actors:
            spec = self.OBSERVATION_INPUTS.get(actor.id)
            if spec is None:
                observed[actor.id] = None
                info[actor.id] = {'status': catalog.UNKNOWN, 'strategy': None, 'strategy_bounds': None,
                                  'required': [], 'missing': [], 'positive_only_present': []}
                continue
            required = list(spec.get('required', ()))
            positive_only = list(spec.get('positive_only', ()))
            missing = [n for n in required if not self.observed(data, n)]
            positives = [n for n in positive_only if data.get(n)]
            seen = (len(missing) < len(required)) or bool(positives)
            base_info = {'required': required, 'missing': missing, 'positive_only_present': positives}
            if not seen:
                observed[actor.id] = None
                info[actor.id] = {'status': catalog.ABSENT, 'strategy': None, 'strategy_bounds': None, **base_info}
                continue
            grids = {n: list(self.OBSERVATION_DOMAINS[n]) for n in missing}
            grids.update({n: list(self.OBSERVATION_DOMAINS[n]) for n in positive_only if n not in positives})
            names = list(grids)
            vectors, keys, pairs = [], set(), []
            for combo in product(*(grids[n] for n in names)):
                overrides = dict(zip(names, combo))
                vec = self.observe_behavior({**data, **overrides}).get(actor.id)
                if vec is None:
                    continue
                vec = np.asarray(vec, dtype=float)
                vec = vec / vec.sum()
                pairs.append((vec, overrides))      # la même valeur manquante peut aussi changer le jeu (gains)
                key = tuple(np.round(vec, 9))
                if key not in keys:
                    keys.add(key)
                    vectors.append(vec)
            if not vectors:
                observed[actor.id] = None
                info[actor.id] = {'status': catalog.ABSENT, 'strategy': None, 'strategy_bounds': None, **base_info}
                continue
            stack = np.vstack(vectors)
            exact = len(vectors) == 1
            observed[actor.id] = pairs
            info[actor.id] = {
                'status': 'estimated' if exact else 'partial',
                'strategy': ({st: round(float(p), 4) for st, p in zip(actor.strategies, vectors[0])} if exact else None),
                'strategy_bounds': {st: [round(float(stack[:, i].min()), 4), round(float(stack[:, i].max()), 4)]
                                    for i, st in enumerate(actor.strategies)},
                'candidates': len(vectors),
                **base_info,
            }
        return observed, info

    def equilibrium_strategies(self, nash_result) -> Dict[str, Optional[Dict[str, float]]]:
        """{acteur: {stratégie: probabilité}} à l'équilibre principal ; None si le solveur n'a trouvé aucun équilibre."""
        out = {}
        for actor, strat in ((self.actors[0], nash_result.strategy_row), (self.actors[1], nash_result.strategy_col)):
            out[actor.id] = None if strat is None else {s: float(p) for s, p in zip(actor.strategies, strat)}
        return out

    # ── Prédiction du Delta : équilibre à réponse quantale (QRE), décision de l'auteur du 13/12/2026 ────────────────
    # Le Nash pur (100 % d'une stratégie) comparé aux tables d'observation, toujours étalées, donnait un Delta plancher
    # de 0,46 à 0,73 avec toutes les entrées calmes et mesurées : « DEVIATION » permanente. La prédiction est désormais
    # le QRE logit du jeu courant, au λ estimé par maximum de vraisemblance sur le comportement de référence (calme) du
    # scénario. λ mesure la rationalité : 0 = hasard pur, → ∞ = Nash. Le Delta n'est actif que si l'ajustement est
    # acceptable (conventions publiées) ; sinon il est « non calibré » : gains nominaux et comportement de référence se
    # contredisent (ou le comportement de référence est réellement erratique : une seule référence ne permet pas de
    # trancher), et aucune déviation n'est publiée.
    CALM_REFERENCE: Dict = {}
    QRE_MIN_LAMBDA = 1.0
    QRE_MAX_CALM_RESIDUAL = 0.2

    def qre_calibration(self) -> Dict:
        """λ estimé sur le jeu et le comportement de référence (calmes), écart résiduel et verdict de calibration."""
        cached = getattr(self, '_qre_calibration', None)
        if cached is not None:
            return cached
        calm = dict(self.CALM_REFERENCE)
        if not calm:
            cal = {'calibrated': False, 'lambda': None, 'reason': 'aucun comportement de référence défini',
                   'calm_residual': {}, 'log_likelihood': None, 'log_likelihood_uniform': None}
            self._qre_calibration = cal
            return cal
        model = self.payoff_model(calm)
        obs = self.observe_behavior(calm)

        def vec(v):
            return None if v is None else np.asarray(v, dtype=float) / float(np.sum(v))
        o_row, o_col = vec(obs.get(self.actors[0].id)), vec(obs.get(self.actors[1].id))
        fit = self.solver.qre_fit(model.A, model.B, o_row, o_col)
        residual = {}
        for actor, pred, o in ((self.actors[0], fit['row'], o_row), (self.actors[1], fit['col'], o_col)):
            residual[actor.id] = self.compute_delta(pred, o) if o is not None else None
        worst = max([r for r in residual.values() if r is not None], default=None)
        if fit['lambda'] < self.QRE_MIN_LAMBDA:
            reason = (f"λ estimé {fit['lambda']:g} < {self.QRE_MIN_LAMBDA:g} : le comportement de référence n'est pas "
                      f"expliqué par les gains nominaux (gains à revoir, ou comportement réellement erratique)")
        elif worst is not None and worst >= self.QRE_MAX_CALM_RESIDUAL:
            reason = f"écart résiduel au calme {worst:.2f} ≥ {self.QRE_MAX_CALM_RESIDUAL:g}"
        else:
            reason = None
        cal = {
            'calibrated': reason is None,
            'lambda': fit['lambda'],
            'reason': reason,
            'calm_residual': residual,
            'log_likelihood': fit['log_likelihood'],
            'log_likelihood_uniform': fit['log_likelihood_uniform'],
            'at_grid_edge': fit['at_grid_edge'],
        }
        self._qre_calibration = cal
        return cal

    def delta_signals(self, nash_result, data: Optional[Dict], model: Optional[PayoffModel] = None):
        """Delta de chaque acteur (ligne puis colonne), le détail de l'observation qui le fonde, et la prédiction QRE.

        La prédiction est le QRE du jeu courant au λ calibré. Le Delta publié est l'écart **certain** : la borne basse
        Δmin de l'intervalle [Δmin ; Δmax] des écarts sur tous les comportements possibles (moindre engagement) ; une
        déviation n'est signalée que si elle vaut pour toute valeur des entrées manquantes. Scénario non calibré :
        Delta publié None (l'intervalle reste dans `observed_behavior`, à titre d'information)."""
        observed, info = self.behavior_observation(data)
        cal = self.qre_calibration()
        qre = {'calibration': cal, 'prediction': None}
        if model is None or cal['lambda'] is None:
            for actor in self.actors:
                info[actor.id]['delta_interval'] = None
                info[actor.id]['delta_status'] = 'uncalibrated'
            return {a.id: None for a in self.actors}, info, qre
        p, q = self.solver.qre(model.A, model.B, cal['lambda'])
        qre['prediction'] = {
            self.actors[0].id: {st: round(float(x), 4) for st, x in zip(self.actors[0].strategies, p)},
            self.actors[1].id: {st: round(float(x), 4) for st, x in zip(self.actors[1].strategies, q)},
        }
        # Une valeur manquante peut changer à la fois le comportement observé et le jeu (condition d'un modificateur
        # de gains) : la prédiction est recalculée pour le jeu de chaque combinaison. Seules les entrées qui changent
        # le jeu sur leur domaine comptent (sondées une par une : chaque condition de gains porte sur une entrée) ;
        # jeux et prédictions sont mémoïsés.
        base_data = dict(data or {})
        names = sorted({n for a in self.actors for _, o in (observed[a.id] or []) for n in o})
        relevant = []
        for n in names:
            values = sorted({o[n] for a in self.actors for _, o in (observed[a.id] or []) if n in o}, key=repr)
            games = set()
            for v in values:
                m = self.payoff_model({**base_data, n: v})
                games.add((m.A.tobytes(), m.B.tobytes()))
            if len(games) > 1:
                relevant.append(n)
        models, predictions = {}, {}
        try:
            def predicted_for(overrides):
                key = tuple((n, overrides[n]) for n in relevant if n in overrides)
                if not key:
                    return p, q
                if key not in models:
                    m = self.payoff_model({**base_data, **dict(key)})
                    gkey = (m.A.tobytes(), m.B.tobytes())
                    if gkey not in predictions:
                        predictions[gkey] = (p, q) if (np.array_equal(m.A, model.A) and np.array_equal(m.B, model.B)) \
                            else self.solver.qre(m.A, m.B, cal['lambda'])
                    models[key] = predictions[gkey]
                return models[key]

            deltas = {}
            for k, actor in enumerate(self.actors):
                values = []
                for vec, overrides in (observed[actor.id] or []):
                    d = self.compute_delta(predicted_for(overrides)[k], vec)
                    if d is not None:
                        values.append(d)
                interval = [min(values), max(values)] if values else None
                info[actor.id]['delta_interval'] = interval
                info[actor.id]['delta_status'] = 'calibrated' if cal['calibrated'] else 'uncalibrated'
                deltas[actor.id] = interval[0] if (interval and cal['calibrated']) else None
        finally:
            models.clear()
        return deltas, info, qre

    def compute_delta(self, predicted: Optional[np.ndarray],
                      observed: Optional[np.ndarray]) -> Optional[float]:
        """
        Delta signal = divergence between predicted (Nash) and observed behavior.

        High delta = actor deviating from rational equilibrium = intelligence signal
        Could mean: bluffing, preparing surprise move, internal constraints, irrationality.

        Uses the Jensen-Shannon distance √JSD (natural log): symmetric, bounded by √ln 2 ≈ 0.83. None when either side
        is missing: no equilibrium (solver failure) or no observation.
        """
        if predicted is None or observed is None:
            return None
        p = np.array(predicted, dtype=float)
        o = np.array(observed, dtype=float)

        # Ensure valid distributions
        p = np.maximum(p, 1e-10)
        o = np.maximum(o, 1e-10)
        p /= p.sum()
        o /= o.sum()

        # Jensen-Shannon divergence
        m = 0.5 * (p + o)
        kl_pm = np.sum(p * np.log(p / m))
        kl_om = np.sum(o * np.log(o / m))
        jsd = 0.5 * (kl_pm + kl_om)

        return round(float(np.sqrt(max(jsd, 0.0))), 4)  # JS distance, at most √ln 2

    # ── Publication du jeu (lot 2 de l'audit, 12/12/2026) ─────────────────────────────────────────────────────────

    ALPHA_GRID = tuple(round(0.1 * k, 1) for k in range(11))

    def game_publication(self, A: np.ndarray, B: np.ndarray, A_low: np.ndarray, A_high: np.ndarray,
                         nash_result, model: Optional[PayoffModel] = None) -> Dict:
        """
        Le jeu tel qu'il est calculé : matrices de gains courantes (après les modificateurs tirés des données), toutes
        les stratégies d'équilibre trouvées, intervalles de la composante à somme nulle et sensibilité du minimax
        robuste au paramètre de Hurwicz alpha (0 pessimiste, 1 optimiste), pour que l'analyse de sensibilité se fasse
        sans nouveau calcul.
        """
        def r(m):
            return np.round(np.asarray(m, dtype=float), 4).tolist()

        sensitivity = []
        for alpha in self.ALPHA_GRID:
            res = self.solver.robust_minimax(A_low, A_high, alpha=alpha)
            sensitivity.append({
                'alpha': alpha,
                'value': res.value,
                'strategy_row': None if res.strategy_row is None else np.round(res.strategy_row, 4).tolist(),
                'strategy_col': None if res.strategy_col is None else np.round(res.strategy_col, 4).tolist(),
            })
        return {
            'row_actor': self.actors[0].id,
            'col_actor': self.actors[1].id,
            'row_strategies': list(self.actors[0].strategies),
            'col_strategies': list(self.actors[1].strategies),
            'payoff_row': r(A),
            'payoff_col': r(B),
            'equilibria': [{'row': p, 'col': q} for p, q in (nash_result.equilibria or [])],
            'selection': nash_result.metadata.get('selection'),
            'zero_sum_low': r(A_low),
            'zero_sum_high': r(A_high),
            'robust_by_alpha': sensitivity,
            # Moindre engagement : modificateurs appliqués (condition mesurée et vraie) et inconnus (entrée absente :
            # jeu ponctuel inchangé, jeu à intervalles élargi), avec les bornes des gains de chaque acteur
            'modifiers_active': list(model.active) if model else [],
            'modifiers_unknown': list(model.unknown) if model else [],
            'payoff_row_bounds': [r(model.A_lo), r(model.A_hi)] if model else None,
            'payoff_col_bounds': [r(model.B_lo), r(model.B_hi)] if model else None,
        }

    # ── Lecture du risque ──────────────────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def escalation_midpoint(ds_metrics: Dict) -> float:
        """Milieu de [Bel, Pl] (même lecture que le moteur v2 du Trade-Bot)."""
        return (float(ds_metrics['belief']) + float(ds_metrics['plausibility'])) / 2.0

    def is_undetermined(self, ds_metrics: Dict) -> bool:
        return float(ds_metrics['plausibility']) - float(ds_metrics['belief']) >= self.UNDETERMINED_WIDTH

    def short_term_projection(self, ds_metrics: Dict, delta: Optional[float],
                              deviation_text: Callable[[float], str], escalation_text: str, stable_text: str,
                              escalation_threshold: float = 0.5, horizon: str = '1-2 weeks') -> Dict:
        """
        Projection à 1-2 semaines : déviation (Delta observé > 0,3), sinon lecture de [Bel, Pl].

        Une ignorance dominante (Pl − Bel ≥ 0,5) ne publie aucun niveau de risque (« undetermined ») ; l'escalade se lit
        sur le milieu de l'intervalle, jamais sur la plausibilité seule ; « low » exige Pl < 0,3.
        """
        bel, pl = float(ds_metrics['belief']), float(ds_metrics['plausibility'])
        if delta is not None and delta > 0.3:
            return {'horizon': horizon, 'signal': 'DEVIATION', 'interpretation': deviation_text(delta),
                    'risk_level': 'high' if delta > 0.5 else 'elevated'}
        if self.is_undetermined(ds_metrics):
            return {'horizon': horizon, 'signal': 'INDETERMINATE',
                    'interpretation': (f"Evidence too thin to read the escalation risk: Bel={bel:.2f}, Pl={pl:.2f} "
                                       f"(ignorance {pl - bel:.2f}). No risk level is published."),
                    'risk_level': 'undetermined'}
        if self.escalation_midpoint(ds_metrics) > escalation_threshold:
            return {'horizon': horizon, 'signal': 'ESCALATION_PROBABLE',
                    'interpretation': f"{escalation_text} (Bel={bel:.2f}, Pl={pl:.2f}).", 'risk_level': 'high'}
        return {'horizon': horizon, 'signal': 'STABLE',
                'interpretation': f"{stable_text} (Bel={bel:.2f}, Pl={pl:.2f}).",
                'risk_level': 'low' if pl < 0.3 else 'moderate'}

    def monitoring_projection(self, data: Optional[Dict], horizon: str, inputs: tuple, calm_text: str,
                              absent_text: str) -> Dict:
        """Projection de surveillance : « low » seulement si les entrées qui la fondent sont observées ; sinon aucun
        niveau de risque (avant le 12/12/2026, une entrée absente publiait un calme, « transit normal »)."""
        if inputs and all(self.observed(data, n) for n in inputs):
            return {'horizon': horizon, 'signal': 'MONITORING', 'interpretation': calm_text, 'risk_level': 'low'}
        return {'horizon': horizon, 'signal': 'NOT_MEASURED', 'interpretation': absent_text,
                'risk_level': 'undetermined'}

    @staticmethod
    def confidence_projection(ds_metrics: Dict, extra: str = '') -> Dict:
        confidence = float(ds_metrics['confidence'])
        return {
            'horizon': 'confidence',
            'signal': 'HIGH' if confidence > 0.6 else 'MODERATE' if confidence > 0.3 else 'LOW',
            'interpretation': (f"Evidence confidence: {confidence:.2f}. "
                               f"Ignorance: {ds_metrics['ignorance']:.2f}, conflict: {ds_metrics['conflict']:.2f}."
                               + (f" {extra}" if extra else '')),
            'risk_level': 'info',
        }
