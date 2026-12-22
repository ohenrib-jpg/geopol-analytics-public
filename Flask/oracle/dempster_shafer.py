# Flask/oracle/dempster_shafer.py
"""
P2 — Implémentation pure Python de la Théorie de Dempster-Shafer (TBF).
Aucune dépendance externe.

Cadre de discernement : Θ = {TENSION_HAUSSE, STABLE, TENSION_BAISSE}
Hypothèses composites : {HAUSSE+STABLE}, {STABLE+BAISSE}, Θ (ignorance totale)
"""

from typing import Dict, Tuple

# ──────────────────────────────────────────────────────────────────────────────
# Cadre de discernement
# ──────────────────────────────────────────────────────────────────────────────

# Éléments focaux (sous-ensembles de Θ)
HAUSSE  = frozenset({'HAUSSE'})
STABLE  = frozenset({'STABLE'})
BAISSE  = frozenset({'BAISSE'})
THETA   = frozenset({'HAUSSE', 'STABLE', 'BAISSE'})  # ignorance totale

# Masse de croyance : dict[frozenset → float], somme = 1.0
MassFunction = Dict[frozenset, float]


# ──────────────────────────────────────────────────────────────────────────────
# Conversion signal → masse
# ──────────────────────────────────────────────────────────────────────────────

def signal_to_mass(signal: float, uncertainty: float = 0.15) -> MassFunction:
    """
    Convertit un signal normalisé (0.0–1.0) en fonction de masse.

    - signal = 1.0 → masse entière sur HAUSSE
    - signal = 0.5 → masse entière sur STABLE (neutre)
    - signal = 0.0 → masse entière sur BAISSE
    - intermédiaire → interpolation linéaire HAUSSE↔STABLE ou STABLE↔BAISSE

    uncertainty : fraction réservée à l'ignorance totale (THETA).

    Note : la masse se répartit uniquement entre HAUSSE et STABLE (signal > 0.5)
    ou entre STABLE et BAISSE (signal < 0.5) — jamais de masse parasitaire sur
    le pôle opposé à la direction du signal.
    """
    signal = max(0.0, min(1.0, signal))
    u = max(0.0, min(0.5, uncertainty))

    committed = 1.0 - u  # masse engagée (hors ignorance)

    if signal > 0.5:
        # Tendance tension HAUTE — interpolation STABLE→HAUSSE
        t = (signal - 0.5) * 2.0   # 0.0 à 1.0
        m_hausse = committed * t
        m_stable = committed * (1.0 - t)
        m_baisse = 0.0
    elif signal < 0.5:
        # Tendance tension BASSE — interpolation STABLE→BAISSE
        t = (0.5 - signal) * 2.0   # 0.0 à 1.0
        m_baisse = committed * t
        m_stable = committed * (1.0 - t)
        m_hausse = 0.0
    else:
        # Exactement neutre
        m_hausse = 0.0
        m_baisse = 0.0
        m_stable = committed

    mass: MassFunction = {}
    if m_hausse > 1e-10: mass[HAUSSE] = m_hausse
    if m_stable > 1e-10: mass[STABLE] = m_stable
    if m_baisse > 1e-10: mass[BAISSE] = m_baisse
    if u > 1e-10:        mass[THETA]  = u

    # Normaliser pour s'assurer que la somme = 1.0
    total = sum(mass.values())
    if total > 0:
        mass = {k: v / total for k, v in mass.items()}

    return mass


# ──────────────────────────────────────────────────────────────────────────────
# Règle de combinaison de Dempster
# ──────────────────────────────────────────────────────────────────────────────

def dempster_combine(m1: MassFunction, m2: MassFunction) -> tuple:
    """
    Combine deux fonctions de masse via la regle de Dempster.
    Retourne (masse_combinee, conflit_K).
    K = fraction de masse tombant sur l'ensemble vide (desaccord inter-sources).
    """
    combined: Dict[frozenset, float] = {}
    conflict = 0.0

    for A, mA in m1.items():
        for B, mB in m2.items():
            intersection = A & B
            product = mA * mB
            if not intersection:          # conflit
                conflict += product
            else:
                combined[intersection] = combined.get(intersection, 0.0) + product

    # Normalisation (1 - K)
    norm = 1.0 - conflict
    if norm < 1e-10:
        # Conflit total → renvoyer ignorance totale
        return {THETA: 1.0}, conflict

    return {k: v / norm for k, v in combined.items()}, conflict


def discount(mass: MassFunction, reliability: float) -> MassFunction:
    """
    Affaiblissement (discounting) d'une fonction de masse par un facteur de fiabilite.

    Methode standard Shafer (1976) :
      m_disc(A) = reliability * m(A)  pour A != THETA
      m_disc(THETA) = 1 - reliability * (1 - m(THETA))

    reliability = 1.0 → source totalement fiable (masse inchangee)
    reliability = 0.0 → source non fiable (toute la masse va sur THETA)

    Ceci preserve l'ignorance proportionnellement au poids du domaine,
    contrairement a la replication qui ecrase l'ignorance via combinaison iterative.
    """
    reliability = max(0.0, min(1.0, reliability))
    theta_mass = mass.get(THETA, 0.0)
    discounted: MassFunction = {}

    for focal, m_val in mass.items():
        if focal == THETA:
            continue
        discounted[focal] = reliability * m_val

    discounted[THETA] = 1.0 - reliability * (1.0 - theta_mass)

    return discounted


def combine_multiple(masses: list) -> tuple:
    """Combine une liste de fonctions de masse (ordre iteratif).

    Retourne (masse_combinee, conflit_K_cumulatif).
    K cumulatif = 1 - produit(1 - K_i) sur chaque etape de combinaison.
    C'est la mesure de coherence inter-sources (Basava principle #5).
    """
    if not masses:
        return {THETA: 1.0}, 0.0
    result = masses[0]
    cumul_agreement = 1.0  # produit (1 - K_i)
    for m in masses[1:]:
        result, k = dempster_combine(result, m)
        cumul_agreement *= (1.0 - k)
    return result, round(1.0 - cumul_agreement, 6)


# ──────────────────────────────────────────────────────────────────────────────
# Croyance (Bel) et Plausibilité (Pl)
# ──────────────────────────────────────────────────────────────────────────────

def belief(mass: MassFunction, hypothesis: frozenset) -> float:
    """Bel(A) = somme des masses de tous les sous-ensembles de A."""
    return sum(v for k, v in mass.items() if k and k.issubset(hypothesis))


def plausibility(mass: MassFunction, hypothesis: frozenset) -> float:
    """Pl(A) = somme des masses de tous les ensembles qui intersectent A."""
    return sum(v for k, v in mass.items() if k & hypothesis)


def uncertainty_interval(mass: MassFunction, hypothesis: frozenset) -> Tuple[float, float]:
    """Retourne (Bel(A), Pl(A)) — intervalle de croyance."""
    return belief(mass, hypothesis), plausibility(mass, hypothesis)


# ──────────────────────────────────────────────────────────────────────────────
# Score synthétique de tension
# ──────────────────────────────────────────────────────────────────────────────

def pignistic_probability(mass: MassFunction) -> Dict[str, float]:
    """
    Transforme une masse en probabilite pignistique (BetP).
    BetP(x) = somme sur A contenant x de m(A)/|A|

    Passage du cadre evidentiel au cadre probabiliste pour la prise de decision.
    """
    elements = [HAUSSE, STABLE, BAISSE]
    labels = {HAUSSE: 'hausse', STABLE: 'stable', BAISSE: 'baisse'}
    probs = {}
    for elem in elements:
        p = 0.0
        for subset, m_val in mass.items():
            if elem.issubset(subset) and len(subset) > 0:
                p += m_val / len(subset)
        probs[labels[elem]] = round(p, 4)
    return probs


def epistemic_envelope(mass: MassFunction) -> dict:
    """
    Calcule l'enveloppe epistemique complete pour l'hypothese HAUSSE (tension).

    Retourne :
    - bel_tension, pl_tension : bornes de l'intervalle de croyance
    - ignorance : largeur de l'intervalle (Pl - Bel) — ce qu'on NE SAIT PAS
    - betP : probabilites pignistiques (decision sous incertitude)
    - plage_de_lecture : formalisation de "ce que les acteurs ne peuvent PAS faire"
      lower = plancher garanti (Bel), upper = plafond possible (Pl),
      width = zone d'incertitude, interpretation = qualitative
    """
    bel_h = belief(mass, HAUSSE)
    pl_h = plausibility(mass, HAUSSE)
    ign = pl_h - bel_h
    betP = pignistic_probability(mass)

    # Classification qualitative de la plage
    if ign < 0.10:
        interp = 'narrow'      # forte certitude — confiance elevee
    elif ign < 0.20:
        interp = 'moderate'    # incertitude acceptable
    elif ign < 0.35:
        interp = 'wide'        # zone d'ombre significative
    else:
        interp = 'very_wide'   # ignorance dominante — prudence maximale

    return {
        'bel_tension': round(bel_h, 4),
        'pl_tension':  round(pl_h, 4),
        'ignorance':   round(ign, 4),
        'betP':        betP,
        'plage_de_lecture': {
            'lower':          round(bel_h, 4),
            'upper':          round(pl_h, 4),
            'width':          round(ign, 4),
            'interpretation': interp,
        },
    }


def tension_score_from_mass(mass: MassFunction) -> Dict:
    """
    Calcule un score scalaire de tension depuis la masse combinée.

    tension_score : 0.0 (calme) → 1.0 (tension max)
    confidence    : largeur de l'intervalle [Bel, Pl] inversée
    """
    bel_h, pl_h = uncertainty_interval(mass, HAUSSE)
    bel_s, pl_s = uncertainty_interval(mass, STABLE)
    bel_b, pl_b = uncertainty_interval(mass, BAISSE)

    # Score de tension = croyance HAUSSE + plausibilité HAUSSE / 2
    # (centré sur Bel, influencé par Pl)
    tension = (bel_h * 0.6 + pl_h * 0.4)
    tension = max(0.0, min(1.0, tension))

    # Confiance = 1 - largeur de l'intervalle incertain
    interval_width = pl_h - bel_h
    confidence = max(0.0, min(1.0, 1.0 - interval_width * 2))

    # Score de stabilité
    stability = (bel_s * 0.6 + pl_s * 0.4)

    return {
        'tension_score':      round(tension, 4),
        'stability_score':    round(stability, 4),
        'confidence':         round(confidence, 4),
        'bel_hausse':         round(bel_h, 4),
        'pl_hausse':          round(pl_h, 4),
        'bel_stable':         round(bel_s, 4),
        'pl_stable':          round(pl_s, 4),
        'bel_baisse':         round(bel_b, 4),
        'pl_baisse':          round(pl_b, 4),
        'mass_raw':           {str(list(k)): round(v, 4) for k, v in mass.items()},
    }
