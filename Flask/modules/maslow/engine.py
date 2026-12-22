"""
Flask/modules/maslow/engine.py
Moteur de calcul Maslow Souverain — niveaux, effet ciseau, velocite, classification.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Dict, Optional

from .config import MASLOW_LEVELS, MASLOW_LEVELS_US, MASLOW_LEVELS_JP, MASLOW_LEVELS_DE, MASLOW_LEVELS_CN, SCISSOR_THRESHOLDS, SOVEREIGN_RATINGS, HISTORY_MAX_WEEKS
from .interpreters import normalize_source, EXTRACTORS

logger = logging.getLogger(__name__)


class MaslowEngine:
    """Calcule la pyramide Maslow souveraine pour un pays."""

    def __init__(self, country: str = 'FR'):
        self.country = country

    def compute_level(self, level: int, redis_data_by_key: Dict) -> Dict:
        """
        Calcule un niveau unique (0-100).

        Args:
            level: numero 1-5
            redis_data_by_key: {redis_key: parsed_json_data}

        Returns:
            {score, components, n_available, n_total, status}
        """
        _LEVELS_BY_COUNTRY = {'US': MASLOW_LEVELS_US, 'JP': MASLOW_LEVELS_JP, 'DE': MASLOW_LEVELS_DE, 'CN': MASLOW_LEVELS_CN}
        levels_cfg = _LEVELS_BY_COUNTRY.get(self.country, MASLOW_LEVELS)
        level_config = levels_cfg.get(level)
        if not level_config:
            return {'score': None, 'error': f'Level {level} not configured'}

        sources = level_config['sources']
        components = {}
        weighted_sum = 0.0
        weight_sum = 0.0

        for source_key, source_cfg in sources.items():
            # Skip Phase 2+ sources si pas encore implementees
            if source_cfg.get('phase', 1) > 1:
                continue

            weight = source_cfg['weight']
            redis_key = source_cfg.get('redis_key')

            # Extraire la valeur brute
            raw_value = None
            if source_key == 'sovereign_rating':
                # Pas de Redis, valeur statique
                raw_value = None
            elif redis_key and redis_key in redis_data_by_key:
                data = redis_data_by_key[redis_key]
                extractor = EXTRACTORS.get(source_key)
                if extractor:
                    try:
                        if 'c' in extractor.__code__.co_varnames[:2]:
                            raw_value = extractor(data, self.country)
                        else:
                            raw_value = extractor(data)
                    except Exception as e:
                        logger.debug("[MASLOW] Extractor %s error: %s", source_key, e)
                        raw_value = None

            # Normaliser
            score = normalize_source(source_key, raw_value, self.country)

            components[source_key] = {
                'raw': raw_value,
                'score': score,
                'weight': weight,
            }

            if score is not None:
                weighted_sum += score * weight
                weight_sum += weight

        # Score final (redistribution des poids si sources manquantes)
        if weight_sum > 0:
            final_score = round(weighted_sum / weight_sum, 1)
        else:
            final_score = None

        n_available = sum(1 for c in components.values() if c['score'] is not None)
        n_total = len(sources)

        # Status
        if final_score is None:
            status = 'unavailable'
        elif final_score >= 70:
            status = 'good'
        elif final_score >= 40:
            status = 'warning'
        else:
            status = 'critical'

        return {
            'score': final_score,
            'components': components,
            'n_available': n_available,
            'n_total': n_total,
            'status': status,
            'name': level_config['name'],
            'label_fr': level_config['label_fr'],
        }

    def compute_all_levels(self, redis_data_by_key: Dict) -> Dict:
        """
        Calcule les 5 niveaux + effet ciseau.

        Returns:
            {
                levels: {1: {...}, ..., 5: {...}},
                gap: float,
                gap_velocity: float,
                tension: str,
                timestamp: str,
                country: str,
            }
        """
        levels = {}
        for n in range(1, 6):
            levels[n] = self.compute_level(n, redis_data_by_key)

        # Effet ciseau
        gap = self.compute_scissor_gap(levels)
        # Velocity sera calculee avec l'historique (dans la tache Celery)
        gap_velocity = None

        tension = self.classify_tension(gap, gap_velocity)

        return {
            'levels': levels,
            'gap': gap,
            'gap_velocity': gap_velocity,
            'tension': tension,
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'country': self.country,
        }

    def compute_scissor_gap(self, levels: Dict) -> Optional[float]:
        """
        Effet ciseau = score niveau 5 - score niveau 1.
        Positif = le sommet gagne pendant que la base souffre.
        """
        l5 = levels.get(5, {}).get('score')
        l1 = levels.get(1, {}).get('score')
        if l5 is not None and l1 is not None:
            return round(l5 - l1, 1)
        return None

    def compute_gap_velocity(self, current_gap: float, history: list) -> Optional[float]:
        """
        Derivee hebdomadaire du gap.
        history = liste des snapshots [{date, gap}, ...] ordonnee par date desc.
        On prend les 4 dernieres semaines.
        """
        if current_gap is None:
            return None
        if not history or len(history) < 2:
            return 0.0

        # Prendre le gap d'il y a 4 semaines (ou le plus ancien disponible)
        lookback = min(4, len(history))
        old_gap = history[lookback - 1].get('gap')
        if old_gap is None:
            return 0.0

        velocity = (current_gap - old_gap) / lookback
        return round(velocity, 2)

    def classify_tension(self, gap: Optional[float], velocity: Optional[float]) -> str:
        """
        Classifie l'etat de tension basé sur le gap et sa velocite.
        Retourne: STABLE, TENSION, STRESS, CRITIQUE
        """
        if gap is None:
            return 'UNKNOWN'

        abs_gap = abs(gap)
        abs_vel = abs(velocity) if velocity is not None else 0.0

        for level_name in ['STABLE', 'TENSION', 'STRESS']:
            thresholds = SCISSOR_THRESHOLDS[level_name]
            if abs_gap <= thresholds['gap_max'] and abs_vel <= thresholds['velocity_max']:
                return level_name

        return 'CRITIQUE'

    def compute_cascade_risk(self, history: list, sentiment_history: list = None) -> Dict:
        """
        Detecte la phase dans le cycle cascade :
        T=0 (subsistance degrade) → T+2 (sentiment baisse) → T+6 (tension pol) → T+12 (correction)

        Returns: {phase, months_since_trigger, predicted_next, confidence}
        """
        if not history or len(history) < 8:
            return {'phase': 'insufficient_data', 'confidence': 0.0}

        # Detecter degradation niveau 1 (lookback 12 semaines)
        recent = history[:12]
        l1_scores = [h.get('level_1') for h in recent if h.get('level_1') is not None]

        if len(l1_scores) < 4:
            return {'phase': 'insufficient_data', 'confidence': 0.0}

        # Tendance niveau 1
        l1_trend = l1_scores[0] - l1_scores[-1]  # negatif = degradation

        if l1_trend < -5:
            # Degradation detectee — depuis quand ?
            weeks_declining = 0
            for i in range(len(l1_scores) - 1):
                if l1_scores[i] < l1_scores[i + 1]:
                    weeks_declining += 1
                else:
                    break

            months_since = weeks_declining / 4.3

            if months_since < 2:
                phase = 'subsistence_decline'
                predicted = 'sentiment_decline'
                eta = 2 - months_since
            elif months_since < 6:
                phase = 'sentiment_decline'
                predicted = 'political_tension'
                eta = 6 - months_since
            elif months_since < 12:
                phase = 'political_tension'
                predicted = 'corrective_measure'
                eta = 12 - months_since
            else:
                phase = 'awaiting_correction'
                predicted = 'stabilization'
                eta = 6  # moyenne historique

            confidence = min(0.8, 0.3 + abs(l1_trend) / 20.0)

            return {
                'phase': phase,
                'months_since_trigger': round(months_since, 1),
                'predicted_next': predicted,
                'eta_months': round(eta, 1),
                'l1_decline_points': round(l1_trend, 1),
                'confidence': round(confidence, 2),
            }

        return {'phase': 'stable', 'confidence': 0.9, 'l1_trend': round(l1_trend, 1)}
