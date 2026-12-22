"""
Dempster-Shafer Engine for Game Theory Regulation
=================================================
Phase 2 — Uncertainty quantification and evidence combination.

DS theory provides:
- Mass functions (m) on subsets of a frame of discernment
- Belief (Bel) = guaranteed support for a proposition
- Plausibility (Pl) = maximum possible support
- Ignorance = Pl - Bel = epistemic uncertainty

Used here to:
1. Regulate payoff matrices (crisp → interval-valued)
2. Combine evidence from multiple intelligence sources
3. Quantify confidence in strategic predictions
"""

import numpy as np
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Set, List, Tuple, Optional


@dataclass
class MassFunction:
    """A Dempster-Shafer mass function over a frame of discernment."""
    frame: frozenset                    # Θ (frame of discernment)
    masses: Dict[frozenset, float]      # m: 2^Θ → [0,1]

    def __post_init__(self):
        # Normalize if needed
        total = sum(self.masses.values())
        if abs(total - 1.0) > 1e-8 and total > 0:
            self.masses = {k: v / total for k, v in self.masses.items()}

    @property
    def is_valid(self) -> bool:
        total = sum(self.masses.values())
        all_subsets = all(k <= self.frame for k in self.masses.keys())
        no_empty = frozenset() not in self.masses or self.masses[frozenset()] < 1e-10
        return abs(total - 1.0) < 1e-8 and all_subsets and no_empty

    def belief(self, hypothesis: frozenset) -> float:
        """Bel(A) = sum of m(B) for all B ⊆ A."""
        return sum(m for subset, m in self.masses.items()
                   if subset <= hypothesis and len(subset) > 0)

    def plausibility(self, hypothesis: frozenset) -> float:
        """Pl(A) = sum of m(B) for all B ∩ A ≠ ∅."""
        return sum(m for subset, m in self.masses.items()
                   if subset & hypothesis and len(subset) > 0)

    def ignorance(self, hypothesis: frozenset) -> float:
        """Ignorance = Pl(A) - Bel(A). Measures epistemic gap."""
        return self.plausibility(hypothesis) - self.belief(hypothesis)

    def pignistic_probability(self) -> Dict[str, float]:
        """
        BetP: transform mass function to probability distribution.
        BetP(x) = sum over A containing x of m(A) / |A|
        """
        probs = {}
        for element in self.frame:
            p = 0.0
            for subset, mass in self.masses.items():
                if element in subset and len(subset) > 0:
                    p += mass / len(subset)
            probs[element] = p
        return probs


class DSEngine:
    """
    Dempster-Shafer combination and regulation engine.

    Usage:
        engine = DSEngine()

        # Define frame
        frame = frozenset(['escalation', 'status_quo', 'de-escalation'])

        # Evidence from AIS data
        m1 = engine.create_mass(frame, {
            frozenset(['escalation']): 0.4,
            frozenset(['escalation', 'status_quo']): 0.3,
            frame: 0.3  # ignorance
        })

        # Evidence from RSS intelligence
        m2 = engine.create_mass(frame, {
            frozenset(['escalation']): 0.6,
            frozenset(['status_quo']): 0.1,
            frame: 0.3
        })

        # Combine
        combined = engine.combine(m1, m2)
        print(combined.belief(frozenset(['escalation'])))
        print(combined.ignorance(frozenset(['escalation'])))
    """

    def create_mass(self, frame: frozenset,
                    masses: Dict[frozenset, float]) -> MassFunction:
        """Create and validate a mass function."""
        # Filter out zero masses and empty set
        clean = {k: v for k, v in masses.items() if v > 1e-10 and len(k) > 0}
        if not clean:
            clean = {frame: 1.0}  # total ignorance
        return MassFunction(frame=frame, masses=clean)

    def combine(self, m1: MassFunction, m2: MassFunction) -> MassFunction:
        """
        Dempster's rule of combination (conjunctive, normalized).

        m12(C) = [sum of m1(A)*m2(B) for A∩B=C] / (1 - K)
        where K = sum of m1(A)*m2(B) for A∩B=∅ (conflict)
        """
        assert m1.frame == m2.frame, "Frames must match"

        combined = {}
        conflict = 0.0

        for a, ma in m1.masses.items():
            for b, mb in m2.masses.items():
                intersection = a & b
                product = ma * mb
                if not intersection:  # conflict
                    conflict += product
                else:
                    combined[intersection] = combined.get(intersection, 0.0) + product

        if conflict >= 1.0 - 1e-10:
            # Total conflict — return vacuous (total ignorance)
            return MassFunction(frame=m1.frame, masses={m1.frame: 1.0})

        # Normalize
        norm = 1.0 - conflict
        normalized = {k: v / norm for k, v in combined.items() if v > 1e-10}

        return MassFunction(frame=m1.frame, masses=normalized)

    def combine_multiple(self, mass_functions: List[MassFunction]) -> MassFunction:
        """Combine multiple mass functions sequentially."""
        if not mass_functions:
            raise ValueError("Need at least one mass function")
        result = mass_functions[0]
        for mf in mass_functions[1:]:
            result = self.combine(result, mf)
        return result

    def discount(self, mf: MassFunction, reliability: float) -> MassFunction:
        """
        Discount a mass function by source reliability (Shafer's discounting).

        m_discounted(A) = reliability * m(A) for A ≠ Θ
        m_discounted(Θ) = reliability * m(Θ) + (1 - reliability)

        Args:
            mf: original mass function
            reliability: in [0, 1], 1 = fully reliable, 0 = ignore source
        """
        assert 0 <= reliability <= 1
        discounted = {}
        for subset, mass in mf.masses.items():
            if subset == mf.frame:
                discounted[subset] = reliability * mass + (1 - reliability)
            else:
                discounted[subset] = reliability * mass
        return MassFunction(frame=mf.frame, masses=discounted)

    def conflict_degree(self, m1: MassFunction, m2: MassFunction) -> float:
        """
        Compute conflict (K) between two mass functions.
        High K (>0.7) means sources strongly disagree.
        """
        k = 0.0
        for a, ma in m1.masses.items():
            for b, mb in m2.masses.items():
                if not (a & b):
                    k += ma * mb
        return k

    # ─────────────────────────────────────────────────────────────────────
    # GAME THEORY INTEGRATION
    # ─────────────────────────────────────────────────────────────────────

    def payoff_to_intervals(self, A_nominal: np.ndarray,
                            confidence: float) -> Tuple[np.ndarray, np.ndarray]:
        """
        Convert a nominal payoff matrix to interval [Bel, Pl] based on confidence.

        High confidence → narrow intervals (low ignorance)
        Low confidence → wide intervals (high ignorance)

        Half-width = (1 - confidence) × 0.5 × max|A|: a modelling choice (the 0.5 factor is a convention, not an
        estimate), which makes the robust interval widen with the ignorance and the conflict of the evidence.

        Args:
            A_nominal: nominal payoff matrix
            confidence: in [0, 1], derived from DS belief aggregation

        Returns:
            (A_low, A_high) = (Bel-adjusted, Pl-adjusted) payoff bounds
        """
        A = np.array(A_nominal, dtype=float)
        ignorance = 1.0 - confidence

        # Scale uncertainty by payoff magnitude
        magnitude = np.abs(A).max() if np.abs(A).max() > 0 else 1.0
        spread = ignorance * magnitude * 0.5

        A_low = A - spread
        A_high = A + spread

        return A_low, A_high

    def evidence_to_confidence(self, mass_functions: List[MassFunction],
                               hypothesis: frozenset) -> Dict[str, float]:
        """
        Combine multiple evidence sources and return confidence metrics.

        Returns:
            {
                'belief': float,       # guaranteed support
                'plausibility': float, # maximum possible support
                'ignorance': float,    # epistemic gap
                'conflict': float,     # inter-source disagreement
                'confidence': float,   # summary metric for game regulation
            }
        """
        if not mass_functions:
            return {'belief': 0, 'plausibility': 1, 'ignorance': 1,
                    'conflict': 0, 'confidence': 0}

        combined = self.combine_multiple(mass_functions)

        bel = combined.belief(hypothesis)
        pl = combined.plausibility(hypothesis)
        ign = pl - bel

        # Pairwise conflict
        conflicts = []
        for i in range(len(mass_functions)):
            for j in range(i + 1, len(mass_functions)):
                conflicts.append(self.conflict_degree(
                    mass_functions[i], mass_functions[j]))
        avg_conflict = sum(conflicts) / len(conflicts) if conflicts else 0

        # Confidence = how firmly the evidence settles the escalation question, in either direction: low ignorance
        # (Pl - Bel) and low inter-source conflict. Before 12/12/2026 it was bel * (...), so evidence of calm (Bel of
        # escalation near 0) read as zero confidence and gave the payoff intervals their maximum width.
        confidence = (1 - ign) * (1 - avg_conflict * 0.3)

        return {
            'belief': round(bel, 4),
            'plausibility': round(pl, 4),
            'ignorance': round(ign, 4),
            'conflict': round(avg_conflict, 4),
            'confidence': round(max(0, min(1, confidence)), 4),
        }

    def regulate_game(self, A_nominal: np.ndarray,
                      evidence_sources: List[MassFunction],
                      target_hypothesis: frozenset) -> Tuple[np.ndarray, np.ndarray, dict]:
        """
        Full DS regulation pipeline:
        1. Combine evidence → confidence
        2. Convert nominal payoffs → intervals [Bel, Pl]
        3. Return regulated matrices ready for robust_minimax

        Args:
            A_nominal: nominal payoff matrix (expert-estimated)
            evidence_sources: list of mass functions from different intel sources
            target_hypothesis: the hypothesis being evaluated

        Returns:
            (A_low, A_high, metrics) ready for solver.robust_minimax(A_low, A_high)
        """
        return self.regulate_interval_game(A_nominal, A_nominal, evidence_sources, target_hypothesis)

    def regulate_interval_game(self, A_lo: np.ndarray, A_hi: np.ndarray,
                               evidence_sources: List[MassFunction],
                               target_hypothesis: frozenset) -> Tuple[np.ndarray, np.ndarray, dict]:
        """
        Même régulation sur un jeu déjà en intervalles [A_lo, A_hi] (modificateurs de gains dont la condition est
        inconnue, moindre engagement) : la largeur due aux preuves s'ajoute à celle due aux entrées inconnues.
        Avec A_lo = A_hi, identique à regulate_game.
        """
        A_lo = np.array(A_lo, dtype=float)
        A_hi = np.array(A_hi, dtype=float)
        metrics = self.evidence_to_confidence(evidence_sources, target_hypothesis)
        confidence = metrics['confidence']
        magnitude = max(float(np.abs(A_lo).max()), float(np.abs(A_hi).max()))
        spread = (1.0 - confidence) * (magnitude if magnitude > 0 else 1.0) * 0.5
        A_low, A_high = A_lo - spread, A_hi + spread

        metrics['interval_width'] = round(float((A_high - A_low).mean()), 4)
        metrics['unknown_inputs_width'] = round(float((A_hi - A_lo).mean()), 4)

        return A_low, A_high, metrics
