"""
omega_tuner.py — DS_Agent Phase 5 / EMMA Intelligence Platform

Ajuste automatiquement les seuils d'Omega Engine basé sur les feedbacks
de performance (TP/FP/FN) fournis par indicator_feedback.py.

Usage:
    from omega_tuner import OmegaTuner
    tuner = OmegaTuner()
    tuner.load_current_thresholds()
    tuner.adjust_thresholds(feedback_report)
    tuner.save_thresholds()
    tuner.apply_to_omega()  # via API Flask
"""

import json
import logging
from pathlib import Path
from typing import Dict, List, Any, Optional
from datetime import datetime, timezone
import requests

logger = logging.getLogger(__name__)


class OmegaTuner:
    """
    Système d'ajustement automatique des seuils Omega.

    Logique d'ajustement:
    - Pour chaque métrique Omega, analyser les FP/FN associés
    - Si FP élevés → augmenter le seuil (rendre plus strict)
    - Si FN élevés → diminuer le seuil (rendre plus sensible)
    - Ajustements progressifs: max ±20% par cycle
    - Persistance dans instance/omega_thresholds.json
    - Application via API Flask POST /api/omega/thresholds
    """

    # Mapping des clés de métriques Omega (omega_engine.py) vers nos labels
    OMEGA_METRICS = {
        # Numérique (% change)
        'vix': {'label': 'VIX Fear Index', 'default': 5.0, 'min': 1.0, 'max': 10.0, 'type': 'numeric'},
        'wti': {'label': 'WTI Crude', 'default': 3.0, 'min': 1.0, 'max': 8.0, 'type': 'numeric'},
        'brent': {'label': 'Brent Crude', 'default': 3.0, 'min': 1.0, 'max': 8.0, 'type': 'numeric'},
        'natgas': {'label': 'Natural Gas', 'default': 5.0, 'min': 2.0, 'max': 15.0, 'type': 'numeric'},
        'usd_index': {'label': 'USD Index', 'default': 1.0, 'min': 0.5, 'max': 3.0, 'type': 'numeric'},
        '10y_yield': {'label': '10Y Treasury Yield', 'default': 3.0, 'min': 1.0, 'max': 8.0, 'type': 'numeric'},
        'gold': {'label': 'Gold', 'default': 2.0, 'min': 0.5, 'max': 5.0, 'type': 'numeric'},
        'btc': {'label': 'Bitcoin', 'default': 5.0, 'min': 2.0, 'max': 15.0, 'type': 'numeric'},
        # Comptage (absolu)
        'conflict_events': {'label': 'Conflict Events', 'default': 5, 'min': 1, 'max': 20, 'type': 'count'},
        'conflict_fatalities': {'label': 'Conflict Fatalities', 'default': 10, 'min': 1, 'max': 50, 'type': 'count'},
        'thermal_total': {'label': 'Thermal Detections', 'default': 500, 'min': 100, 'max': 2000, 'type': 'count'},
        'air_total': {'label': 'Tracked Aircraft', 'default': 50, 'min': 10, 'max': 200, 'type': 'count'},
        'sdr_online': {'label': 'SDR Receivers Online', 'default': 3, 'min': 1, 'max': 10, 'type': 'count'},
        'news_count': {'label': 'RSS Articles', 'default': 5, 'min': 1, 'max': 20, 'type': 'count'},
        'weak_signals': {'label': 'Weak Signals', 'default': 2, 'min': 1, 'max': 10, 'type': 'count'},
        'sources_ok': {'label': 'Connected Sources', 'default': 1, 'min': 1, 'max': 5, 'type': 'count'},
        'social_posts': {'label': 'Social Posts', 'default': 20, 'min': 5, 'max': 100, 'type': 'count'},
        'sanctions_entries': {'label': 'Sanctions Entries', 'default': 100, 'min': 10, 'max': 500, 'type': 'count'},
        'osome_propagations': {'label': 'OSoME Propagations', 'default': 3, 'min': 1, 'max': 15, 'type': 'count'},
        'rag_queries': {'label': 'RAG Queries', 'default': 5, 'min': 1, 'max': 20, 'type': 'count'},
    }

    # Mapping catégories d'alertes DS_Agent -> métriques Omega
    CATEGORY_TO_METRICS = {
        'financial': ['vix', 'usd_index', '10y_yield'],
        'volatility': ['vix'],
        'commodities': ['wti', 'brent', 'natgas', 'gold'],
        'energy': ['wti', 'brent', 'natgas'],
        'oil': ['wti', 'brent'],
        'crypto': ['btc'],
        'conflict': ['conflict_events', 'conflict_fatalities'],
        'war': ['conflict_events', 'conflict_fatalities'],
        'violence': ['conflict_events'],
        'casualties': ['conflict_fatalities'],
        'thermal': ['thermal_total'],
        'satellite': ['thermal_total'],
        'aviation': ['air_total'],
        'airspace': ['air_total'],
        'sdr': ['sdr_online'],
        'radio': ['sdr_online'],
        'media': ['news_count'],
        'news': ['news_count'],
        'rss': ['news_count'],
        'weak_signals': ['weak_signals'],
        'anomaly': ['weak_signals'],
        'connected': ['sources_ok'],
        'social': ['social_posts'],
        'propagation': ['social_posts', 'osome_propagations'],
        'sanctions': ['sanctions_entries'],
        'osome': ['osome_propagations'],
        'rag': ['rag_queries'],
    }

    def __init__(
        self,
        thresholds_path: str = '../instance/omega_thresholds.json',
        flask_base_url: str = 'http://localhost:5000'
    ):
        """
        Initialise le tuner.

        Args:
            thresholds_path: Chemin vers le fichier JSON des seuils
            flask_base_url: URL de base de l'API Flask
        """
        self.thresholds_path = Path(thresholds_path).resolve()
        self.flask_base_url = flask_base_url
        self.current_thresholds: Dict[str, float] = {}
        self.adjustment_history: List[Dict[str, Any]] = []

        logger.info("[OmegaTuner] Initialisé — fichier seuils: %s", self.thresholds_path)

    # ============== CHARGEMENT / SAUVEGARDE ==============

    def load_current_thresholds(self, auto_save: bool = True) -> Dict[str, float]:
        """
        Charge les seuils actuels depuis le fichier JSON.
        Si le fichier n'existe pas, utilise les valeurs par défaut.

        Args:
            auto_save: Si True, sauvegarde automatiquement les seuils par défaut
                       lorsque le fichier n'existe pas.

        Returns:
            Dict {metric_key: threshold_value}
        """
        file_existed = self.thresholds_path.exists()

        if file_existed:
            try:
                with open(self.thresholds_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self.current_thresholds = data.get('thresholds', {})
                self.adjustment_history = data.get('adjustment_history', [])
                logger.info("[OmegaTuner] %d seuils chargés depuis %s",
                           len(self.current_thresholds), self.thresholds_path)
            except Exception as e:
                logger.warning("[OmegaTuner] Erreur lecture seuils: %s — utilisation des defaults", e)
                self._load_defaults()
        else:
            self._load_defaults()

        # Vérifier que toutes les métriques ont une valeur
        for metric_key, info in self.OMEGA_METRICS.items():
            if metric_key not in self.current_thresholds:
                self.current_thresholds[metric_key] = info['default']
                logger.debug("[OmegaTuner] Valeur par défaut pour %s: %s", metric_key, info['default'])

        # Sauvegarder les seuils par défaut si le fichier n'existait pas
        if not file_existed and auto_save:
            self.save_thresholds()
            logger.info("[OmegaTuner] Fichier de seuils initialisé avec valeurs par défaut")

        return self.current_thresholds.copy()

    def _load_defaults(self):
        """Initialise avec les valeurs par défaut."""
        self.current_thresholds = {}
        for metric_key, info in self.OMEGA_METRICS.items():
            self.current_thresholds[metric_key] = info['default']
        self.adjustment_history = []
        logger.info("[OmegaTuner] %d seuils par défaut chargés", len(self.current_thresholds))

    def save_thresholds(self, new_thresholds: Optional[Dict[str, float]] = None):
        """
        Sauvegarde les seuils dans le fichier JSON.

        Args:
            new_thresholds: Nouveaux seuils (si None, utilise current_thresholds)
        """
        if new_thresholds is not None:
            self.current_thresholds = new_thresholds

        data = {
            'version': '1.0',
            'last_updated': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'thresholds': self.current_thresholds,
            'adjustment_history': self.adjustment_history[-50:]  # garder les 50 derniers
        }

        self.thresholds_path.parent.mkdir(parents=True, exist_ok=True)

        with open(self.thresholds_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False, default=str)

        logger.info("[OmegaTuner] %d seuils sauvegardés dans %s",
                   len(self.current_thresholds), self.thresholds_path)

    # ============== AJUSTEMENT DES SEUILS ==============

    def adjust_thresholds(self, feedback_report: Dict[str, Any]) -> Dict[str, float]:
        """
        Calcule les nouveaux seuils basés sur le rapport de feedback.

        Args:
            feedback_report: Rapport généré par indicator_feedback.analyze_last_24h()

        Returns:
            Nouveaux seuils ajustés
        """
        logger.info("[OmegaTuner] Début ajustement seuils basé sur feedback...")

        # 1. Analyser les FP/FN par catégorie
        category_metrics = feedback_report.get('metrics_by_category', {})
        details = feedback_report.get('details', {})
        tp_list = details.get('true_positives', [])
        fp_list = details.get('false_positives', [])
        fn_list = details.get('false_negatives', [])

        # 2. Calculer l'impact par métrique
        metric_impact = self._calculate_metric_impact(tp_list, fp_list, fn_list)

        # 3. Appliquer ajustements progressifs
        new_thresholds = self._apply_adjustments(metric_impact)

        # 4. Enregistrer l'ajustement dans l'historique
        self._record_adjustment(new_thresholds, metric_impact, feedback_report)

        logger.info("[OmegaTuner] Ajustement terminé — %d métriques modifiées",
                   sum(1 for k in new_thresholds if new_thresholds[k] != self.current_thresholds.get(k)))

        return new_thresholds

    def _calculate_metric_impact(
        self,
        tp_list: List[Dict],
        fp_list: List[Dict],
        fn_list: List[Dict]
    ) -> Dict[str, float]:
        """
        Calcule l'impact d'ajustement pour chaque métrique (-1 à +1).

        - Impact positif → besoin d'augmenter le seuil (trop de FP)
        - Impact négatif → besoin de diminuer le seuil (trop de FN)

        Returns:
            Dict {metric_key: impact_score}
        """
        metric_impact = {key: 0.0 for key in self.OMEGA_METRICS}

        # Analyser les FP (alertes DS_Agent sans signal Omega)
        for fp in fp_list:
            alert = fp.get('alert', {})
            category = alert.get('category', '').lower()
            # Trouver les métriques Omega associées à cette catégorie
            metrics = self._category_to_metrics(category)
            for metric in metrics:
                metric_impact[metric] += 0.1  # FP → augmenter seuil

        # Analyser les FN (signaux Omega sans alerte DS_Agent)
        for fn in fn_list:
            signal = fn.get('signal', {})
            metric_key = signal.get('metric_key', '')
            if metric_key in metric_impact:
                metric_impact[metric_key] -= 0.15  # FN → diminuer seuil

        # Normaliser l'impact entre -1 et +1
        for key in metric_impact:
            # Limiter amplitude
            metric_impact[key] = max(-1.0, min(1.0, metric_impact[key]))

        logger.debug("[OmegaTuner] Impact calculé: %s",
                    {k: f"{v:.2f}" for k, v in metric_impact.items() if v != 0})

        return metric_impact

    def _category_to_metrics(self, category: str) -> List[str]:
        """Convertit une catégorie d'alerte en liste de métriques Omega."""
        metrics = []
        for cat_pattern, metric_list in self.CATEGORY_TO_METRICS.items():
            if cat_pattern in category.lower():
                metrics.extend(metric_list)
        # Dédupliquer
        return list(set(metrics)) if metrics else []

    def _apply_adjustments(self, metric_impact: Dict[str, float]) -> Dict[str, float]:
        """
        Applique les ajustements progressifs aux seuils actuels.

        Règles:
        - Impact +1 → augmentation de +20%
        - Impact -1 → diminution de -20%
        - Ajustement linéaire entre -20% et +20%
        - Respect des bornes min/max par métrique
        """
        new_thresholds = self.current_thresholds.copy()

        for metric_key, impact in metric_impact.items():
            if impact == 0:
                continue

            current = self.current_thresholds.get(metric_key)
            if current is None:
                continue

            # Calculer le facteur d'ajustement (max ±20%)
            adjustment_factor = 1.0 + (impact * 0.20)
            new_value = current * adjustment_factor

            # Appliquer les bornes min/max
            info = self.OMEGA_METRICS.get(metric_key)
            if info:
                min_val = info['min']
                max_val = info['max']
                new_value = max(min_val, min(max_val, new_value))

            # Arrondir selon le type
            if info and info['type'] == 'count':
                new_value = round(new_value)
            else:
                new_value = round(new_value, 2)

            new_thresholds[metric_key] = new_value

            if new_value != current:
                logger.debug("[OmegaTuner] %s: %.2f → %.2f (impact: %.2f)",
                            metric_key, current, new_value, impact)

        return new_thresholds

    def _record_adjustment(
        self,
        new_thresholds: Dict[str, float],
        metric_impact: Dict[str, float],
        feedback_report: Dict[str, Any]
    ):
        """Enregistre l'ajustement dans l'historique."""
        changes = {}
        for key, new_val in new_thresholds.items():
            old_val = self.current_thresholds.get(key)
            if old_val is not None and new_val != old_val:
                changes[key] = {
                    'old': old_val,
                    'new': new_val,
                    'impact': metric_impact.get(key, 0.0)
                }

        if not changes:
            return

        entry = {
            'timestamp': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'changes': changes,
            'feedback_id': feedback_report.get('feedback_id', 'unknown'),
            'reason': 'Automatic adjustment based on FP/FN analysis'
        }

        self.adjustment_history.append(entry)
        logger.info("[OmegaTuner] %d changements enregistrés dans l'historique", len(changes))

    # ============== INTÉGRATION API FLASK ==============

    def apply_to_omega(self, thresholds: Optional[Dict[str, float]] = None):
        """
        Applique les nouveaux seuils à Omega Engine via l'API Flask.

        Args:
            thresholds: Seuils à appliquer (si None, utilise current_thresholds)
        """
        if thresholds is None:
            thresholds = self.current_thresholds

        url = f"{self.flask_base_url}/api/omega/thresholds"

        try:
            from internal_auth import internal_headers
            response = requests.post(
                url,
                json={'thresholds': thresholds},
                headers=internal_headers(),
                timeout=10
            )
            response.raise_for_status()
            logger.info("[OmegaTuner] Seuils appliqués avec succès via API Omega")
            return True
        except requests.exceptions.ConnectionError:
            logger.warning("[OmegaTuner] Impossible de se connecter à l'API Flask (%s)", url)
            return False
        except Exception as e:
            logger.error("[OmegaTuner] Erreur application seuils via API: %s", e)
            return False

    def get_current_thresholds_from_api(self) -> Optional[Dict[str, float]]:
        """Récupère les seuils actuels depuis l'API Omega."""
        url = f"{self.flask_base_url}/api/omega/thresholds"

        try:
            response = requests.get(url, timeout=5)
            response.raise_for_status()
            data = response.json()
            return data.get('thresholds')
        except Exception as e:
            logger.warning("[OmegaTuner] Impossible de récupérer les seuils via API: %s", e)
            return None

    # ============== UTILITAIRE ==============

    def print_summary(self):
        """Affiche un résumé des seuils actuels."""
        print("\n" + "="*60)
        print("OMEGA TUNER - SEUILS ACTUELS")
        print("="*60)

        for metric_key, info in self.OMEGA_METRICS.items():
            current = self.current_thresholds.get(metric_key, info['default'])
            print(f"{info['label']:25} {current:>8} ({info['type']})")

        print("="*60)
        print(f"Fichier: {self.thresholds_path}")
        print(f"Dernier ajustement: {self.adjustment_history[-1]['timestamp'] if self.adjustment_history else 'Aucun'}")
        print("="*60)


# ============== UTILITAIRE DE LIGNE DE COMMANDE ==============

def main():
    """Point d'entrée pour exécution en ligne de commande."""
    import argparse

    parser = argparse.ArgumentParser(description='Ajuste les seuils Omega basé sur les feedbacks')
    parser.add_argument('--feedback', type=str, required=True,
                       help='Chemin vers le rapport de feedback JSON')
    parser.add_argument('--apply', action='store_true',
                       help='Appliquer les nouveaux seuils via API Flask')
    parser.add_argument('--save', action='store_true', default=True,
                       help='Sauvegarder les seuils ajustés dans le fichier JSON')
    parser.add_argument('--verbose', action='store_true',
                       help='Log détaillé')

    args = parser.parse_args()

    # Configurer logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format='[%(levelname)s] %(message)s')

    # 1. Charger le rapport de feedback
    feedback_path = Path(args.feedback).resolve()
    if not feedback_path.exists():
        logger.error("[OmegaTuner] Fichier feedback non trouvé: %s", feedback_path)
        return

    with open(feedback_path, 'r', encoding='utf-8') as f:
        feedback_report = json.load(f)

    # 2. Initialiser le tuner et charger les seuils actuels
    tuner = OmegaTuner()
    tuner.load_current_thresholds()

    # 3. Ajuster les seuils
    new_thresholds = tuner.adjust_thresholds(feedback_report)

    # 4. Sauvegarder si demandé
    if args.save:
        tuner.save_thresholds(new_thresholds)

    # 5. Appliquer via API si demandé
    if args.apply:
        success = tuner.apply_to_omega(new_thresholds)
        if not success:
            logger.warning("[OmegaTuner] Les seuils n'ont pas pu être appliqués via API")

    # 6. Afficher résumé
    tuner.print_summary()


if __name__ == '__main__':
    main()