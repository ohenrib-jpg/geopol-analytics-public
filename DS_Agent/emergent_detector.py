"""
emergent_detector.py — DS_Agent / EMMA Intelligence Platform

Détecte des patterns émergents complexes au‑delà des insights croisés simples.
Combine multiples sources (Omega, Indicators, RAG, Cross) pour identifier:
- Combinaisons inattendues (ex: SDR↑ + thermal↑ + zone obscure)
- Accélérations soudaines (dérivée seconde des métriques)
- Corrélations inverses anormales (prix↗ mais articles↘)

Usage:
    from emergent_detector import EmergentDetector
    detector = EmergentDetector(config=...)
    alerts = detector.detect(omega_data, indicators_snapshot, rag_articles, cross_insights)
"""

import time
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from collections import deque
import numpy as np
from scipy.signal import savgol_filter  # pour lissage série temporelle

logger = logging.getLogger(__name__)

# ============== DATA CLASSES ==============

@dataclass
class EmergentAlert:
    """Représente une alerte de phénomène émergent."""
    level: str  # "INFO", "WARNING", "CRITICAL"
    category: str  # "combination", "acceleration", "inverse_corr"
    title: str  # Résumé court
    description: str  # Explication détaillée
    sources: List[str]  # ["omega", "indicators", "rag", "cross"]
    evidence: Dict[str, Any]  # Données brutes supportant l'alerte
    timestamp: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)  # risk_score, topics, confidence

    def to_dict(self) -> Dict[str, Any]:
        """Sérialise pour injection DB ou notification."""
        return {
            'level': self.level,
            'category': self.category,
            'title': self.title,
            'description': self.description,
            'sources': self.sources,
            'evidence': self.evidence,
            'timestamp': self.timestamp,
            'metadata': self.metadata
        }


# ============== DETECTOR CLASS ==============

class EmergentDetector:
    """
    Détecteur de patterns émergents complexes.
    Combine multiples sources de données pour identifier des phénomènes
    non visibles par une analyse isolée.
    """

    def __init__(
        self,
        combination_threshold: float = 0.7,
        acceleration_threshold: float = 50.0,  # pourcent changement accéléré
        inverse_corr_threshold: float = 0.6,
        min_confidence: float = 0.6,
        history_window: int = 24,  # nombre de points pour analyse série temporelle
        config: Optional[Dict[str, Any]] = None
    ):
        """
        Initialise le détecteur avec seuils configurables.

        Args:
            combination_threshold: score minimal pour combinaison (0-1)
            acceleration_threshold: % de changement accéléré pour déclencher
            inverse_corr_threshold: seuil corrélation inverse (-1 à 0)
            min_confidence: confiance minimale pour toutes alertes
            history_window: fenêtre historique pour calculs temporels
            config: Dictionnaire optionnel pour surcharger les seuils, ex:
                {"thresholds": {"combination": 0.8, "acceleration": 60}}
        """
        # Appliquer overrides depuis config si fourni
        if config:
            thresholds_override = config.get('thresholds', {})
            combination_threshold = thresholds_override.get('combination', combination_threshold)
            acceleration_threshold = thresholds_override.get('acceleration', acceleration_threshold)
            inverse_corr_threshold = thresholds_override.get('inverse_corr', inverse_corr_threshold)
            min_confidence = config.get('min_confidence', min_confidence)
            history_window = config.get('history_window', history_window)

        self.thresholds = {
            'combination': combination_threshold,
            'acceleration': acceleration_threshold,
            'inverse_corr': inverse_corr_threshold
        }
        self.min_confidence = min_confidence
        self.history_window = history_window

        # Historique léger pour métriques temporelles (circular buffer)
        self._metric_history: Dict[str, deque] = {}

        logger.info(
            "[EmergentDetector] Initialisé: comb=%.2f, accel=%.1f%%, inv_corr=%.2f",
            combination_threshold, acceleration_threshold, inverse_corr_threshold
        )

    # ============== PUBLIC API ==============

    def detect(
        self,
        omega_data: Dict[str, Any],
        indicators_snapshot: Dict[str, Any],
        rag_articles: List[Dict[str, Any]],
        cross_insights: List[Any]  # List[Insight] from cross_analyzer
    ) -> List[EmergentAlert]:
        """
        Analyse combinée et détecte des patterns émergents.

        Args:
            omega_data: Données Omega sweep (hot_topics, metrics)
            indicators_snapshot: Snapshot indicateurs (economic, geopolitical, social, flux)
            rag_articles: Liste d'articles récents (chunks RAG)
            cross_insights: Insights déjà détectés par CrossAnalyzer

        Returns:
            Liste d'EmergentAlert triés par risk_score décroissant.
        """
        start_time = time.time()
        alerts = []

        # 1. Détection combinaisons
        combo_alerts = self._detect_combination_patterns(
            omega_data, indicators_snapshot, rag_articles, cross_insights
        )
        alerts.extend(combo_alerts)

        # 2. Détection accélérations soudaines (séries temporelles)
        accel_alerts = self._detect_sudden_acceleration(indicators_snapshot)
        alerts.extend(accel_alerts)

        # 3. Détection corrélations inverses
        inv_alerts = self._detect_inverse_correlation(indicators_snapshot, rag_articles)
        alerts.extend(inv_alerts)

        # Filtrer par confiance minimale
        alerts = [a for a in alerts if self._calculate_confidence(a) >= self.min_confidence]

        # Trier par risk_score (dans metadata) décroissant
        alerts.sort(key=lambda a: a.metadata.get('risk_score', 0), reverse=True)

        elapsed = time.time() - start_time
        logger.info("[EmergentDetector] Détection terminée en %.2fs — %d alertes générées", elapsed, len(alerts))

        return alerts

    # ============== DETECTION PATTERNS ==============

    def _detect_combination_patterns(
        self,
        omega: Dict[str, Any],
        indicators: Dict[str, Any],
        rag: List[Dict[str, Any]],
        cross: List[Any]
    ) -> List[EmergentAlert]:
        """
        Détecte des combinaisons inattendues de signaux.

        Exemple: SDR online ↑ + thermal_total ↑ + zone obscure (peu couverture RSS)
        """
        alerts = []
        evidence = {}

        # 1. Vérifier SDR + thermal + couverture
        # Une valeur absente reste absente : la valeur SDR précédente n'est plus fabriquée (90 % de la valeur courante
        # donnait +11 % à chaque cycle), et un critère sans mesure rend la combinaison inconnue, donc pas d'alerte
        # (REGLES_DU_PROJET.md, Vérité des données 1 et 3 ; décision Q11 du 08/12/2026).
        def measured(values, key):
            v = values.get(key) if isinstance(values, dict) else None
            return None if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v else float(v)

        sdr_online = measured(omega, 'sdr_online')
        sdr_prev = measured(omega, 'sdr_prev')
        sdr_change_pct = ((sdr_online - sdr_prev) / sdr_prev * 100
                          if sdr_online is not None and sdr_prev is not None and sdr_prev > 0 else None)

        geo = indicators.get('geopolitical') if isinstance(indicators.get('geopolitical'), dict) else {}
        thermal = geo.get('thermal_anomalies') if isinstance(geo.get('thermal_anomalies'), dict) else {}
        thermal_total = measured(thermal, 'total')
        thermal_change = measured(thermal, 'change_24h')

        # Couverture RAG sur zones thermiques (simplifié: regarder si des articles mentionnent zones chaudes)
        thermal_zones = thermal.get('zones', [])
        rag_zones = self._extract_zones_from_rag(rag)
        uncovered_zones = [z for z in thermal_zones if z not in rag_zones]

        # Condition combinaison dangereuse
        if (sdr_change_pct is not None and thermal_change is not None
                and sdr_change_pct > 10 and thermal_change > 30 and len(uncovered_zones) > 0):
            score = min(0.5 + (sdr_change_pct / 100) + (thermal_change / 100) + (len(uncovered_zones) / 10), 0.98)
            level = self._score_to_level(score)
            evidence = {
                'sdr_online': sdr_online,
                'sdr_change_pct': sdr_change_pct,
                'thermal_total': thermal_total,
                'thermal_change_pct': thermal_change,
                'uncovered_zones': uncovered_zones,
                'rag_zones': rag_zones
            }
            alert = EmergentAlert(
                level=level,
                category='combination',
                title=f"Combinaison inattendue: SDR + thermal + zone obscure",
                description=(
                    f"SDR online +{sdr_change_pct:.1f}% + anomalies thermiques +{thermal_change:.1f}% "
                    f"dans zones non couvertes par RSS: {', '.join(uncovered_zones[:3])}. "
                    f"Possible événement non reporté."
                ),
                sources=['omega', 'indicators', 'rag'],
                evidence=evidence,
                metadata={'risk_score': round(score, 3), 'topics': ['SDR', 'thermal', 'conflict']}
            )
            alerts.append(alert)

        # Autres combinaisons possibles à ajouter plus tard...

        return alerts

    def _detect_sudden_acceleration(self, indicators: Dict[str, Any]) -> List[EmergentAlert]:
        """
        Détecte des accélérations soudaines dans les séries temporelles de métriques.
        Utilise une dérivée seconde pour identifier les périodes de croissance accélérée.
        """
        alerts = []
        geo = indicators.get('geopolitical', {})

        # Exemple: série de anomalies thermiques sur 24h (par tranches de 3h)
        # Données fictives en attendant un vrai historique
        thermal_series = geo.get('thermal_24h_series', [])
        if len(thermal_series) < 4:
            return []  # Pas assez de données

        # Convertir en array numpy
        values = np.array(thermal_series, dtype=float)

        # Calculer dérivée première (diff) et seconde (diff des diff)
        first_diff = np.diff(values)
        second_diff = np.diff(first_diff)

        # Chercher des pics d'accélération positive
        # Dernière accélération (point le plus récent)
        if len(second_diff) >= 1:
            last_accel = second_diff[-1]
            if last_accel >= self.thresholds['acceleration']:
                # Calculer un score basé sur l'accélération relative
                mean_accel = np.mean(second_diff) if len(second_diff) > 1 else last_accel
                score = min(0.6 + (last_accel / mean_accel) * 0.3, 0.95) if mean_accel > 0 else 0.6

                evidence = {
                    'thermal_series': thermal_series[-6:],  # derniers points
                    'last_acceleration': float(last_accel),
                    'mean_acceleration': float(mean_accel),
                    'change_pct': float((values[-1] - values[0]) / values[0] * 100) if values[0] > 0 else 0
                }

                alert = EmergentAlert(
                    level=self._score_to_level(score),
                    category='acceleration',
                    title="Accélération soudaine des anomalies thermiques",
                    description=(
                        f"Dérivée seconde des anomalies thermiques = {last_accel:.1f} (moyenne: {mean_accel:.1f}). "
                        f"La croissance s'accélère rapidement."
                    ),
                    sources=['indicators'],
                    evidence=evidence,
                    metadata={'risk_score': round(score, 3), 'topics': ['thermal', 'conflict']}
                )
                alerts.append(alert)

        return alerts

    def _detect_inverse_correlation(
        self,
        indicators: Dict[str, Any],
        rag_articles: List[Dict[str, Any]]
    ) -> List[EmergentAlert]:
        """
        Détecte des corrélations inverses anormales entre indicateurs économiques
        et couverture médiatique.

        Exemple: Prix matière première ↑ mais articles ↓ (contre‑intuitif).
        """
        alerts = []

        # 1. Extraire prix des matières depuis indicators
        commodities = indicators.get('economic', {}).get('commodities', [])
        if not commodities:
            return []

        # 2. Compter articles RAG par matière (simple keyword matching)
        commodity_mentions = {}
        for comm in commodities:
            name = comm.get('name', '').lower()
            if not name:
                continue
            # Compter articles mentionnant cette matière
            count = sum(1 for art in rag_articles if name in art.get('text', '').lower())
            commodity_mentions[name] = {
                'price_change': comm.get('change_percent', 0),
                'articles_count': count
            }

        # 3. Chercher corrélations inverses
        for name, data in commodity_mentions.items():
            price_change = data['price_change']
            articles_count = data['articles_count']

            # Seuil: prix change > 20% ET articles count < 50% de la moyenne attendue
            # (Moyenne attendue: environ 5-10 articles par matière sur 24h)
            expected_min = 3
            if price_change > 20 and articles_count < expected_min:
                score = 0.65 + min((price_change - 20) / 50, 0.2) + min((expected_min - articles_count) / expected_min, 0.15)
                evidence = {
                    'commodity': name,
                    'price_change_pct': price_change,
                    'articles_count': articles_count,
                    'expected_min': expected_min
                }
                alert = EmergentAlert(
                    level=self._score_to_level(score),
                    category='inverse_corr',
                    title=f"Corrélation inverse: {name} prix montent mais articles baissent",
                    description=(
                        f"Prix de {name} +{price_change:.1f}% mais seulement {articles_count} articles "
                        f"médiatiques (attendu > {expected_min}). Possible dissimulation ou délai."
                    ),
                    sources=['indicators', 'rag'],
                    evidence=evidence,
                    metadata={'risk_score': round(score, 3), 'topics': [name, 'price', 'media']}
                )
                alerts.append(alert)

        return alerts

    # ============== HELPERS ==============

    def _extract_zones_from_rag(self, rag_articles: List[Dict[str, Any]]) -> List[str]:
        """Extrait les zones géographiques mentionnées dans les articles RAG."""
        zones = set()
        zone_keywords = ['ukraine', 'russia', 'syria', 'iran', 'israel', 'gaza', 'lebanon',
                         'rca', 'central african', 'mali', 'niger', 'burkina']
        for art in rag_articles:
            text = art.get('text', '').lower()
            for z in zone_keywords:
                if z in text:
                    zones.add(z)
        return list(zones)

    def _score_to_level(self, score: float) -> str:
        """Convertit un score de risque (0-1) en niveau d'alerte."""
        if score >= 0.9:
            return 'CRITICAL'
        elif score >= 0.7:
            return 'WARNING'
        else:
            return 'INFO'

    def _calculate_confidence(self, alert: EmergentAlert) -> float:
        """Calcule la confiance finale d'une alerte (peut être overridden)."""
        # Pour l'instant, utiliser risk_score comme confiance
        return alert.metadata.get('risk_score', 0.5)

    def update_history(self, metric_name: str, value: float):
        """
        Met à jour l'historique d'une métrique pour analyses temporelles.
        À appeler par le daemon après chaque cycle.
        """
        if metric_name not in self._metric_history:
            self._metric_history[metric_name] = deque(maxlen=self.history_window)
        self._metric_history[metric_name].append(value)

    def get_history(self, metric_name: str) -> List[float]:
        """Retourne l'historique d'une métrique."""
        return list(self._metric_history.get(metric_name, []))

    def reset_history(self):
        """Réinitialise tous les historiques."""
        self._metric_history.clear()


# ============== FACTORY ==============

def create_emergent_detector(config: Optional[Dict[str, Any]] = None) -> EmergentDetector:
    """
    Factory pour créer un EmergentDetector avec configuration.

    Args:
        config: Dictionnaire optionnel avec clés:
            - combination_threshold
            - acceleration_threshold
            - inverse_corr_threshold
            - min_confidence
            - history_window

    Returns:
        Instance EmergentDetector configurée.
    """
    if config:
        return EmergentDetector(**config)
    return EmergentDetector()


# ============== TESTS ==============

if __name__ == '__main__':
    # Test rapide avec données mock
    import json

    # Mock Omega data
    mock_omega = {
        'sdr_online': 28,
        'sdr_prev': 24,
        'hot_topics': ['Ukraine', 'Lithium']
    }

    # Mock Indicators
    mock_indicators = {
        'geopolitical': {
            'thermal_anomalies': {
                'total': 8420,
                'change_24h': 35,
                'zones': ['Zone C', 'Zone D']
            },
            'thermal_24h_series': [100, 105, 108, 115, 130, 160, 210]  # accélération
        },
        'economic': {
            'commodities': [
                {'name': 'Lithium', 'change_percent': 25},
                {'name': 'Cobalt', 'change_percent': 5}
            ]
        }
    }

    # Mock RAG articles
    mock_rag = [
        {'text': 'Fighting continues in Ukraine...'},
        {'text': 'Lithium prices surge...'},
        {'text': 'Syria conflict update...'}
    ]

    # Mock cross insights (empty)
    mock_cross = []

    # Test
    detector = EmergentDetector()
    alerts = detector.detect(mock_omega, mock_indicators, mock_rag, mock_cross)

    print(f"\n=== TEST EMERGENT_DETECTOR ===")
    print(f"Alertes générées: {len(alerts)}")
    for i, alert in enumerate(alerts, 1):
        print(f"\n{i}. [{alert.category}] {alert.title} ({alert.level})")
        print(f"   {alert.description}")
        print(f"   Risk score: {alert.metadata.get('risk_score')}")
        print(f"   Evidence: {json.dumps(alert.evidence, indent=6)}")

    stats = {
        'total_runs': 1,
        'alerts_by_category': {a.category: 0 for a in alerts},
        'history_size': len(detector._metric_history)
    }
    print(f"\nStats: {stats}")
