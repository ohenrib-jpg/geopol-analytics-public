#!/usr/bin/env python3
"""
periodic_learning_job.py — DS_Agent Phase 5 / EMMA Intelligence Platform

Orchestrateur de la boucle d'apprentissage complète (J3.2):
1. Exécute indicator_feedback.py pour comparer alertes DS_Agent vs signaux Omega
2. Utilise omega_tuner.py pour ajuster les seuils basés sur les FP/FN
3. Applique les nouveaux seuils via API Omega
4. Enregistre les ajustements dans OmegaThresholdStore (insights_store.py)
5. Génère des métriques de monitoring (J3.3)

Usage:
    python periodic_learning_job.py --once      # Exécute une seule itération
    python periodic_learning_job.py --daemon    # Boucle continue toutes les 6h
"""

import json
import logging
import sys
import time
import argparse
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional

# Ajouter le dossier parent au PYTHONPATH pour les imports
sys.path.insert(0, str(Path(__file__).parent))

from indicator_feedback import IndicatorFeedback
from omega_tuner import OmegaTuner
from insights_store import get_omega_threshold_store

logger = logging.getLogger(__name__)


class PeriodicLearningJob:
    """
    Orchestrateur de la boucle d'apprentissage DS_Agent.

    Cycle d'apprentissage:
    1. Feedback: Analyse des 24 dernières heures
    2. Tuning: Ajustement des seuils Omega
    3. Application: Mise à jour via API Flask
    4. Persistance: Enregistrement dans DB + monitoring
    """

    def __init__(
        self,
        geopol_db_path: str = '../instance/geopol.db',
        omega_db_path: str = '../instance/omega.db',
        thresholds_path: str = '../instance/omega_thresholds.json',
        flask_base_url: str = 'http://localhost:5000'
    ):
        """
        Initialise l'orchestrateur.

        Args:
            geopol_db_path: Chemin vers geopol.db (alertes DS_Agent)
            omega_db_path: Chemin vers omega.db (sweeps Omega)
            thresholds_path: Chemin vers le fichier JSON des seuils
            flask_base_url: URL de base de l'API Flask
        """
        self.geopol_db_path = Path(geopol_db_path).resolve()
        self.omega_db_path = Path(omega_db_path).resolve()
        self.flask_base_url = flask_base_url

        # Initialiser les composants
        self.feedback = IndicatorFeedback(
            geopol_db_path=str(self.geopol_db_path),
            omega_db_path=str(self.omega_db_path),
            time_window_minutes=30
        )

        self.tuner = OmegaTuner(
            thresholds_path=thresholds_path,
            flask_base_url=flask_base_url
        )

        # Store pour persistance des ajustements
        self.threshold_store = get_omega_threshold_store()

        logger.info("[LearningJob] Initialisé — base URL: %s", flask_base_url)
        logger.info("[LearningJob] Bases de données: %s, %s",
                   self.geopol_db_path.name, self.omega_db_path.name)

    def run_one_cycle(self) -> Dict[str, Any]:
        """
        Exécute un cycle complet d'apprentissage.

        Returns:
            Rapport du cycle avec statut et métriques
        """
        cycle_id = f"cycle_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        logger.info("[LearningJob] Début cycle d'apprentissage: %s", cycle_id)

        cycle_report = {
            'cycle_id': cycle_id,
            'start_time': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'steps': {},
            'success': False
        }

        try:
            # ÉTAPE 1: Analyse feedback
            logger.info("[LearningJob] Étape 1/4: Analyse feedback DS_Agent vs Omega...")
            feedback_report = self.feedback.analyze_last_24h()

            # Sauvegarder le rapport de feedback pour audit
            feedback_file = f"../instance/feedback_{cycle_id}.json"
            self.feedback.save_feedback_report(feedback_report, feedback_file)

            cycle_report['steps']['feedback'] = {
                'status': 'completed',
                'ds_agent_alerts': feedback_report['data_summary']['ds_agent_alerts'],
                'omega_signals': feedback_report['data_summary']['omega_signals'],
                'true_positives': feedback_report['performance_metrics']['true_positives'],
                'false_positives': feedback_report['performance_metrics']['false_positives'],
                'false_negatives': feedback_report['performance_metrics']['false_negatives'],
                'precision': feedback_report['performance_metrics']['precision'],
                'recall': feedback_report['performance_metrics']['recall'],
                'file_path': str(Path(feedback_file).resolve())
            }

            # Si aucune donnée, arrêter le cycle
            if (feedback_report['data_summary']['ds_agent_alerts'] == 0 and
                feedback_report['data_summary']['omega_signals'] == 0):
                logger.info("[LearningJob] Aucune donnée pour analyse — cycle terminé")
                cycle_report['steps']['feedback']['warning'] = 'no_data'
                cycle_report['success'] = True
                return cycle_report

            # ÉTAPE 2: Ajustement des seuils
            logger.info("[LearningJob] Étape 2/4: Ajustement des seuils Omega...")
            self.tuner.load_current_thresholds()
            old_thresholds = self.tuner.current_thresholds.copy()

            new_thresholds = self.tuner.adjust_thresholds(feedback_report)

            # Identifier les changements
            changes = {}
            for key, new_val in new_thresholds.items():
                old_val = old_thresholds.get(key)
                if old_val is not None and new_val != old_val:
                    changes[key] = {
                        'old': old_val,
                        'new': new_val,
                        'change_pct': ((new_val - old_val) / old_val * 100) if old_val != 0 else 0
                    }

            cycle_report['steps']['tuning'] = {
                'status': 'completed',
                'metrics_changed': len(changes),
                'changes': changes,
                'old_thresholds_file': str(self.tuner.thresholds_path)
            }

            # Si aucun changement, arrêter le cycle
            if not changes:
                logger.info("[LearningJob] Aucun ajustement nécessaire — cycle terminé")
                cycle_report['steps']['tuning']['warning'] = 'no_changes'
                cycle_report['success'] = True
                return cycle_report

            # ÉTAPE 3: Application via API
            logger.info("[LearningJob] Étape 3/4: Application des seuils via API Omega...")
            apply_success = self.tuner.apply_to_omega(new_thresholds)

            if not apply_success:
                logger.warning("[LearningJob] Échec application via API — sauvegarde locale uniquement")
                cycle_report['steps']['api_application'] = {
                    'status': 'failed',
                    'warning': 'api_unavailable'
                }
                # On continue quand même pour sauvegarder localement
            else:
                cycle_report['steps']['api_application'] = {
                    'status': 'completed',
                    'api_url': f"{self.flask_base_url}/api/omega/thresholds"
                }

            # ÉTAPE 4: Persistance et monitoring
            logger.info("[LearningJob] Étape 4/4: Persistance et monitoring...")

            # Sauvegarder les seuils dans le fichier JSON
            self.tuner.save_thresholds(new_thresholds)

            # Enregistrer les ajustements dans la base de données
            self._persist_adjustments(changes, feedback_report, cycle_id)

            # Générer métriques de monitoring
            metrics = self._generate_monitoring_metrics(
                cycle_id, feedback_report, changes, apply_success
            )

            cycle_report['steps']['persistence'] = {
                'status': 'completed',
                'thresholds_saved': True,
                'adjustments_recorded': len(changes),
                'monitoring_metrics': metrics
            }

            cycle_report['success'] = True
            logger.info("[LearningJob] Cycle d'apprentissage terminé avec succès: %d ajustements", len(changes))

        except Exception as e:
            logger.error("[LearningJob] Erreur durant le cycle: %s", e, exc_info=True)
            cycle_report['error'] = str(e)
            cycle_report['success'] = False

        cycle_report['end_time'] = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        cycle_report['duration_seconds'] = (
            datetime.fromisoformat(cycle_report['end_time'].replace('Z', '')) -
            datetime.fromisoformat(cycle_report['start_time'].replace('Z', ''))
        ).total_seconds()

        return cycle_report

    def _persist_adjustments(
        self,
        changes: Dict[str, Dict],
        feedback_report: Dict[str, Any],
        cycle_id: str
    ):
        """
        Enregistre les ajustements dans OmegaThresholdStore.

        Args:
            changes: Dict des changements {metric_key: {old, new, change_pct}}
            feedback_report: Rapport de feedback complet
            cycle_id: Identifiant du cycle
        """
        try:
            # Créer un rapport d'ajustement pour le store
            adjustment_records = []
            for metric_key, change_info in changes.items():
                adjustment_records.append({
                    'metric_key': metric_key,
                    'previous_value': change_info['old'],
                    'new_value': change_info['new'],
                    'adjustment_pct': change_info['change_pct'],
                    'adjustment_type': 'auto_tuning',
                    'feedback_report_id': feedback_report.get('feedback_id', 'unknown'),
                    'cycle_id': cycle_id
                })

            # Enregistrer en batch
            if adjustment_records:
                self.threshold_store.record_batch_adjustments(adjustment_records)
                logger.info("[LearningJob] %d ajustements enregistrés dans OmegaThresholdStore",
                           len(adjustment_records))
            else:
                logger.debug("[LearningJob] Aucun ajustement à enregistrer")

        except Exception as e:
            logger.error("[LearningJob] Erreur lors de la persistance des ajustements: %s", e)
            # Ne pas bloquer le cycle pour cette erreur

    def _generate_monitoring_metrics(
        self,
        cycle_id: str,
        feedback_report: Dict[str, Any],
        changes: Dict[str, Dict],
        api_success: bool
    ) -> Dict[str, Any]:
        """
        Génère des métriques de monitoring pour le cycle.

        Args:
            cycle_id: Identifiant du cycle d'apprentissage
            feedback_report: Rapport de feedback
            changes: Changements de seuils
            api_success: Succès de l'application via API

        Returns:
            Dict de métriques
        """
        metrics = {
            'timestamp': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'cycle_metrics': {
                'ds_agent_alerts': feedback_report['data_summary']['ds_agent_alerts'],
                'omega_signals': feedback_report['data_summary']['omega_signals'],
                'true_positives': feedback_report['performance_metrics']['true_positives'],
                'false_positives': feedback_report['performance_metrics']['false_positives'],
                'false_negatives': feedback_report['performance_metrics']['false_negatives'],
                'precision': feedback_report['performance_metrics']['precision'],
                'recall': feedback_report['performance_metrics']['recall'],
                'f1_score': feedback_report['performance_metrics']['f1_score'],
                'threshold_adjustments': len(changes),
                'api_success': api_success
            },
            'threshold_metrics': {}
        }

        # Ajouter des détails sur les ajustements
        for metric_key, change_info in changes.items():
            metrics['threshold_metrics'][metric_key] = {
                'old_value': change_info['old'],
                'new_value': change_info['new'],
                'change_pct': change_info['change_pct']
            }

        # Enregistrer les métriques dans la base de données
        batch_metrics = []

        # Métriques de feedback
        cycle_metrics = metrics['cycle_metrics']
        for metric_name, metric_value in cycle_metrics.items():
            stored_metric_name = metric_name
            if metric_name in ['ds_agent_alerts', 'omega_signals', 'true_positives',
                               'false_positives', 'false_negatives']:
                metric_type = 'feedback'
            elif metric_name in ['precision', 'recall', 'f1_score']:
                metric_type = 'performance'
            elif metric_name == 'threshold_adjustments':
                metric_type = 'threshold_adjustment'
                stored_metric_name = 'adjustment_count'
            elif metric_name == 'api_success':
                metric_type = 'api_status'
                stored_metric_name = 'api_success'
            else:
                continue

            # Conversion de la valeur en float
            if isinstance(metric_value, (int, float)):
                numeric_value = float(metric_value)
            elif isinstance(metric_value, bool):
                numeric_value = 1.0 if metric_value else 0.0
            else:
                numeric_value = 0.0

            batch_metrics.append({
                'cycle_id': cycle_id,
                'metric_type': metric_type,
                'metric_name': stored_metric_name,
                'metric_value': numeric_value,
                'details': None
            })

        # Métriques d'ajustement de seuil
        for metric_key, change_info in metrics['threshold_metrics'].items():
            batch_metrics.append({
                'cycle_id': cycle_id,
                'metric_type': 'threshold_adjustment',
                'metric_name': metric_key,
                'metric_value': float(change_info['change_pct']),
                'details': json.dumps({
                    'old_value': change_info['old_value'],
                    'new_value': change_info['new_value'],
                    'change_pct': change_info['change_pct']
                })
            })

        if batch_metrics:
            try:
                inserted = self.threshold_store.record_learning_metrics_batch(batch_metrics)
                logger.info("[LearningJob] %d métriques d'apprentissage enregistrées dans la base de données", inserted)
            except Exception as e:
                logger.error("[LearningJob] Erreur lors de l'enregistrement des métriques: %s", e)
                # Ne pas bloquer le cycle pour cette erreur

        # Sauvegarder les métriques dans un fichier pour audit
        metrics_file = Path(f"../instance/learning_metrics_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.json")
        metrics_file.parent.mkdir(parents=True, exist_ok=True)

        with open(metrics_file, 'w', encoding='utf-8') as f:
            json.dump(metrics, f, indent=2, ensure_ascii=False, default=str)

        logger.debug("[LearningJob] Métriques de monitoring sauvegardées: %s", metrics_file)

        return metrics

    def run_daemon(self, interval_hours: int = 6):
        """
        Exécute le job périodiquement en mode daemon.

        Args:
            interval_hours: Intervalle entre les cycles (heures)
        """
        logger.info("[LearningJob] Démarrage en mode daemon — intervalle: %d heures", interval_hours)

        while True:
            try:
                # Exécuter un cycle
                report = self.run_one_cycle()

                # Log du résultat
                if report.get('success'):
                    logger.info("[LearningJob] Cycle %s terminé avec succès — prochain cycle dans %d heures",
                               report['cycle_id'], interval_hours)
                else:
                    logger.error("[LearningJob] Cycle %s échoué: %s",
                                report['cycle_id'], report.get('error', 'unknown'))

                # Sauvegarder le rapport du cycle
                self._save_cycle_report(report)

            except Exception as e:
                logger.error("[LearningJob] Erreur inattendue en mode daemon: %s", e, exc_info=True)

            # Attendre l'intervalle (convertir heures en secondes)
            logger.info("[LearningJob] En attente du prochain cycle (%d heures)...", interval_hours)
            time.sleep(interval_hours * 3600)

    def _save_cycle_report(self, report: Dict[str, Any]):
        """Sauvegarde le rapport du cycle pour audit."""
        try:
            report_file = Path(f"../instance/learning_cycle_{report['cycle_id']}.json")
            report_file.parent.mkdir(parents=True, exist_ok=True)

            with open(report_file, 'w', encoding='utf-8') as f:
                json.dump(report, f, indent=2, ensure_ascii=False, default=str)

            logger.debug("[LearningJob] Rapport de cycle sauvegardé: %s", report_file)
        except Exception as e:
            logger.warning("[LearningJob] Impossible de sauvegarder le rapport: %s", e)


# ============== UTILITAIRE DE LIGNE DE COMMANDE ==============

def main():
    """Point d'entrée pour exécution en ligne de commande."""
    parser = argparse.ArgumentParser(
        description='Orchestrateur de la boucle d\'apprentissage DS_Agent'
    )
    parser.add_argument('--once', action='store_true',
                       help='Exécute un seul cycle et termine')
    parser.add_argument('--daemon', action='store_true',
                       help='Exécute en mode daemon avec cycles périodiques')
    parser.add_argument('--interval', type=int, default=6,
                       help='Intervalle entre cycles en heures (défaut: 6)')
    parser.add_argument('--verbose', action='store_true',
                       help='Log détaillé')
    parser.add_argument('--output', type=str,
                       help='Fichier de sortie pour le rapport JSON')

    args = parser.parse_args()

    # Configurer logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format='[%(asctime)s %(levelname)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # Valider les arguments
    if not args.once and not args.daemon:
        parser.error("Spécifier --once ou --daemon")

    if args.daemon and args.interval < 1:
        parser.error("L'intervalle doit être d'au moins 1 heure")

    # Initialiser le job
    try:
        job = PeriodicLearningJob()
    except Exception as e:
        logger.error("Erreur initialisation PeriodicLearningJob: %s", e)
        sys.exit(1)

    # Exécuter
    if args.once:
        logger.info("Exécution d'un cycle unique d'apprentissage...")
        report = job.run_one_cycle()

        # Afficher résumé
        print("\n" + "="*60)
        print("RAPPORT CYCLE D'APPRENTISSAGE")
        print("="*60)
        print(f"Cycle ID: {report['cycle_id']}")
        print(f"Statut: {'SUCCÈS' if report['success'] else 'ÉCHEC'}")
        print(f"Durée: {report.get('duration_seconds', 0):.1f}s")

        if report['success']:
            steps = report.get('steps', {})
            if 'feedback' in steps:
                fb = steps['feedback']
                print(f"\nFeedback:")
                print(f"  Alertes DS_Agent: {fb['ds_agent_alerts']}")
                print(f"  Signaux Omega: {fb['omega_signals']}")
                print(f"  TP/FP/FN: {fb['true_positives']}/{fb['false_positives']}/{fb['false_negatives']}")
                print(f"  Précision: {fb['precision']:.1%}")
                print(f"  Rappel: {fb['recall']:.1%}")

            if 'tuning' in steps:
                tuning = steps['tuning']
                print(f"\nAjustement:")
                print(f"  Métriques modifiées: {tuning['metrics_changed']}")
                for metric, change in tuning.get('changes', {}).items():
                    print(f"  - {metric}: {change['old']} → {change['new']} ({change['change_pct']:+.1f}%)")

            if 'persistence' in steps:
                pers = steps['persistence']
                print(f"\nPersistance:")
                print(f"  Ajustements enregistrés: {pers['adjustments_recorded']}")

        else:
            print(f"\nErreur: {report.get('error', 'Unknown')}")

        print("="*60)

        # Sauvegarder le rapport si demandé
        if args.output:
            output_path = Path(args.output).resolve()
            output_path.parent.mkdir(parents=True, exist_ok=True)

            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(report, f, indent=2, ensure_ascii=False, default=str)

            print(f"\nRapport sauvegardé: {output_path}")

        # Code de sortie basé sur le succès
        sys.exit(0 if report['success'] else 1)

    elif args.daemon:
        logger.info("Démarrage en mode daemon (intervalle: %d heures)", args.interval)
        job.run_daemon(interval_hours=args.interval)


if __name__ == '__main__':
    main()