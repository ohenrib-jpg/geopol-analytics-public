"""
indicator_feedback.py — DS_Agent Phase 5 / EMMA Intelligence Platform

Compare les alertes générées par DS_Agent (Phase 4) avec les signaux officiels
d'Omega Engine. Calcule les métriques de performance (TP/FP/FN) et génère
un rapport pour l'ajustement automatique des seuils (Omega Tuner).

Usage:
    from indicator_feedback import IndicatorFeedback
    feedback = IndicatorFeedback()
    report = feedback.analyze_last_24h()
    print(f"Precision: {report['precision']:.2%}, Recall: {report['recall']:.2%}")
"""

import sqlite3
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
import re

logger = logging.getLogger(__name__)


class IndicatorFeedback:
    """
    Système de feedback comparant alertes DS_Agent vs signaux Omega.

    Méthodologie:
    1. Récupère les alertes DS_Agent des dernières 24h (table flux_strategiques_alerts)
    2. Récupère les sweeps Omega correspondants (table omega_runs)
    3. Extrait les signaux significatifs de chaque sweep Omega
    4. Compare temporellement (fenêtre ±15min) et thématiquement
    5. Calcule TP/FP/FN, precision, recall, F1-score
    6. Génère un rapport structuré pour OmegaTuner
    """

    def __init__(
        self,
        geopol_db_path: str = '../instance/geopol.db',
        omega_db_path: str = '../instance/omega.db',
        time_window_minutes: int = 30
    ):
        """
        Initialise le système de feedback.

        Args:
            geopol_db_path: Chemin vers geopol.db (alertes DS_Agent)
            omega_db_path: Chemin vers omega.db (sweeps Omega)
            time_window_minutes: Fenêtre temporelle pour matching (défaut: 30min)
        """
        self.geopol_db_path = Path(geopol_db_path).resolve()
        self.omega_db_path = Path(omega_db_path).resolve()
        self.time_window = timedelta(minutes=time_window_minutes)

        logger.info("[IndicatorFeedback] Initialisé — fenêtre temporelle: ±%d minutes", time_window_minutes)

    # ============== RÉCUPÉRATION DES DONNÉES ==============

    def get_ds_agent_alerts_last_24h(self) -> List[Dict[str, Any]]:
        """
        Récupère les alertes DS_Agent des dernières 24 heures.

        Returns:
            Liste de dicts avec clés: id, title, description, severity, category,
            created_at, metadata (JSON parsé), region, material_code
        """
        conn = sqlite3.connect(self.geopol_db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()

        cursor.execute('''
            SELECT id, title, description, severity, category, source, region,
                   material_code, score, metadata, created_at
            FROM flux_strategiques_alerts
            WHERE source = 'DS_Agent'
              AND created_at >= ?
            ORDER BY created_at DESC
        ''', (cutoff,))

        alerts = []
        for row in cursor.fetchall():
            alert = dict(row)
            # Parser metadata JSON
            if alert['metadata']:
                try:
                    alert['metadata'] = json.loads(alert['metadata'])
                except json.JSONDecodeError:
                    alert['metadata'] = {}
            else:
                alert['metadata'] = {}
            alerts.append(alert)

        conn.close()
        logger.info("[IndicatorFeedback] %d alertes DS_Agent (24h)", len(alerts))
        return alerts

    def get_omega_sweeps_last_24h(self) -> List[Dict[str, Any]]:
        """
        Récupère les sweeps Omega des dernières 24 heures.

        Returns:
            Liste de dicts avec clés: id, timestamp, snapshot (JSON parsé),
            delta (JSON parsé), run_type
        """
        conn = sqlite3.connect(self.omega_db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()

        cursor.execute('''
            SELECT id, timestamp, snapshot, delta, run_type
            FROM omega_runs
            WHERE timestamp >= ?
            ORDER BY timestamp DESC
        ''', (cutoff,))

        sweeps = []
        for row in cursor.fetchall():
            sweep = dict(row)
            # Parser snapshot et delta JSON
            for field in ['snapshot', 'delta']:
                if sweep[field]:
                    try:
                        sweep[field] = json.loads(sweep[field])
                    except json.JSONDecodeError:
                        sweep[field] = {}
                else:
                    sweep[field] = {}
            sweeps.append(sweep)

        conn.close()
        logger.info("[IndicatorFeedback] %d sweeps Omega (24h)", len(sweeps))
        return sweeps

    # ============== EXTRACTION DES SIGNAUX OMEGA ==============

    def extract_significant_signals(self, omega_sweep: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extrait les signaux significatifs d'un sweep Omega.

        Un signal significatif est un changement qui dépasse le seuil
        (présent dans delta['changes'] avec niveau 'high' ou 'critical').

        Args:
            omega_sweep: Dict avec snapshot et delta parsés

        Returns:
            Liste de signaux avec: metric_key, metric_label, change_pct, level,
            threshold, timestamp, raw_value
        """
        signals = []
        delta = omega_sweep.get('delta', {})
        snapshot = omega_sweep.get('snapshot', {})
        timestamp = omega_sweep.get('timestamp')

        if not delta or 'changes' not in delta:
            return signals

        for change in delta.get('changes', []):
            metric_key = change.get('key')
            level = change.get('level')  # 'high' ou 'critical'
            change_pct = change.get('change_pct')
            threshold = change.get('threshold')

            if level in ('high', 'critical') and metric_key:
                # Récupérer la valeur brute du snapshot
                raw_value = snapshot.get(metric_key)

                # Déterminer le label métrique
                metric_label = self._get_metric_label(metric_key)

                signals.append({
                    'metric_key': metric_key,
                    'metric_label': metric_label,
                    'change_pct': change_pct,
                    'level': level,
                    'threshold': threshold,
                    'raw_value': raw_value,
                    'timestamp': timestamp,
                    'sweep_id': omega_sweep.get('id')
                })

        return signals

    def _get_metric_label(self, metric_key: str) -> str:
        """
        Retourne le label lisible d'une métrique Omega.

        Args:
            metric_key: Clé de la métrique (ex: 'vix', 'conflict_events')

        Returns:
            Label lisible (ex: 'VIX', 'Conflict Events')
        """
        # Mapping simplifié - à compléter depuis omega_engine.py
        label_map = {
            'vix': 'VIX',
            'wti': 'WTI Crude',
            'brent': 'Brent Crude',
            'natural_gas': 'Natural Gas',
            'usd_index': 'USD Index',
            'treasury_10y': '10Y Treasury Yield',
            'gold': 'Gold',
            'bitcoin': 'Bitcoin',
            'conflict_events': 'Conflict Events',
            'victims': 'Conflict Victims',
            'thermal_detections': 'Thermal Detections',
            'tracked_aircraft': 'Tracked Aircraft',
            'sdr_receivers': 'SDR Receivers Online',
            'rss_articles': 'RSS Articles',
            'weak_signals': 'Weak Signals',
            'connected_sources': 'Connected Sources',
            'social_posts': 'Social Posts',
            'sanctions_entries': 'Sanctions Entries',
            'osome_propagations': 'OSoME Propagations',
            'rag_queries': 'RAG Queries'
        }
        return label_map.get(metric_key, metric_key.replace('_', ' ').title())

    # ============== MATCHING ALERTES/SIGNAUX ==============

    def match_alerts_to_signals(
        self,
        ds_alerts: List[Dict[str, Any]],
        omega_signals: List[Dict[str, Any]]
    ) -> Tuple[List[Dict], List[Dict], List[Dict]]:
        """
        Match les alertes DS_Agent avec les signaux Omega.

        Args:
            ds_alerts: Alertes DS_Agent
            omega_signals: Signaux significatifs Omega (tous sweeps confondus)

        Returns:
            Tuple (true_positives, false_positives, false_negatives)
        """
        true_positives = []  # DS_Agent alerte ET Omega détecte
        false_positives = [] # DS_Agent alerte MAIS Omega ne détecte pas
        false_negatives = [] # DS_Agent ne détecte pas MAIS Omega détecte

        # Convertir timestamps en datetime pour comparaison
        for alert in ds_alerts:
            alert['created_at_dt'] = datetime.fromisoformat(alert['created_at'].replace('Z', ''))

        for signal in omega_signals:
            signal['timestamp_dt'] = datetime.fromisoformat(signal['timestamp'].replace('Z', ''))

        # 1. Chercher des matches pour chaque alerte DS_Agent
        for alert in ds_alerts:
            matched = False

            # Filtrer signaux dans la fenêtre temporelle
            time_lower = alert['created_at_dt'] - self.time_window
            time_upper = alert['created_at_dt'] + self.time_window

            candidate_signals = [
                s for s in omega_signals
                if time_lower <= s['timestamp_dt'] <= time_upper
            ]

            # Vérifier correspondance thématique
            for signal in candidate_signals:
                if self._thematic_match(alert, signal):
                    true_positives.append({
                        'alert': alert,
                        'signal': signal,
                        'time_diff': (alert['created_at_dt'] - signal['timestamp_dt']).total_seconds() / 60
                    })
                    matched = True
                    # Retirer le signal pour éviter double comptage
                    omega_signals.remove(signal)
                    break

            if not matched:
                false_positives.append({
                    'alert': alert,
                    'reason': 'No matching Omega signal in time window',
                    'candidate_count': len(candidate_signals)
                })

        # 2. Les signaux restants sont des false negatives
        for signal in omega_signals:
            false_negatives.append({
                'signal': signal,
                'reason': 'No DS_Agent alert in time window'
            })

        return true_positives, false_positives, false_negatives

    def _thematic_match(self, alert: Dict[str, Any], signal: Dict[str, Any]) -> bool:
        """
        Détermine si une alerte DS_Agent et un signal Omega correspondent thématiquement.

        Args:
            alert: Alerte DS_Agent
            signal: Signal Omega

        Returns:
            True si correspondance thématique probable
        """
        alert_text = (alert.get('title', '') + ' ' + alert.get('description', '')).lower()
        signal_metric = signal.get('metric_label', '').lower()

        # Mapping métriques Omega → catégories DS_Agent
        metric_to_category = {
            'vix': ['financial', 'volatility', 'market'],
            'wti': ['commodities', 'energy', 'oil'],
            'brent': ['commodities', 'energy', 'oil'],
            'natural_gas': ['commodities', 'energy', 'gas'],
            'gold': ['commodities', 'precious metals'],
            'bitcoin': ['crypto', 'digital assets'],
            'conflict_events': ['conflict', 'war', 'violence'],
            'victims': ['conflict', 'casualties', 'deaths'],
            'thermal_detections': ['thermal', 'satellite', 'anomaly'],
            'tracked_aircraft': ['aviation', 'traffic', 'airspace'],
            'sdr_receivers': ['sdr', 'radio', 'signals'],
            'rss_articles': ['media', 'news', 'coverage'],
            'weak_signals': ['weak signals', 'anomaly'],
            'social_posts': ['social', 'propagation', 'viral']
        }

        # Vérifier si la métrique Omega correspond à la catégorie de l'alerte
        alert_category = alert.get('category', '').lower()
        if signal_metric in metric_to_category:
            for keyword in metric_to_category[signal_metric]:
                if keyword in alert_category or keyword in alert_text:
                    return True

        # Fallback: recherche de mots-clés dans le texte
        common_keywords = ['sdr', 'thermal', 'conflict', 'price', 'market', 'war', 'attack']
        for keyword in common_keywords:
            if keyword in alert_text and keyword in signal_metric:
                return True

        return False

    # ============== CALCUL DES MÉTRIQUES ==============

    def calculate_metrics(
        self,
        true_positives: List[Dict],
        false_positives: List[Dict],
        false_negatives: List[Dict]
    ) -> Dict[str, float]:
        """
        Calcule les métriques de performance.

        Args:
            true_positives: Liste des TP
            false_positives: Liste des FP
            false_negatives: Liste des FN

        Returns:
            Dict avec precision, recall, f1, et comptes
        """
        tp = len(true_positives)
        fp = len(false_positives)
        fn = len(false_negatives)

        # Éviter division par zéro
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

        return {
            'true_positives': tp,
            'false_positives': fp,
            'false_negatives': fn,
            'precision': precision,
            'recall': recall,
            'f1_score': f1,
            'total_alerts': tp + fp,
            'total_signals': tp + fn
        }

    def calculate_metrics_by_category(
        self,
        true_positives: List[Dict],
        false_positives: List[Dict],
        false_negatives: List[Dict]
    ) -> Dict[str, Dict[str, float]]:
        """
        Calcule les métriques par catégorie d'alerte DS_Agent.

        Returns:
            Dict {category: {precision, recall, f1, tp, fp, fn}}
        """
        # Grouper par catégorie
        categories = {}

        for tp in true_positives:
            category = tp['alert'].get('category', 'unknown')
            if category not in categories:
                categories[category] = {'tp': 0, 'fp': 0, 'fn': 0}
            categories[category]['tp'] += 1

        for fp in false_positives:
            category = fp['alert'].get('category', 'unknown')
            if category not in categories:
                categories[category] = {'tp': 0, 'fp': 0, 'fn': 0}
            categories[category]['fp'] += 1

        for fn in false_negatives:
            # Pour les FN, on n'a pas de catégorie d'alerte
            # On utilise la métrique Omega comme pseudo-catégorie
            category = fn['signal'].get('metric_key', 'unknown')
            if category not in categories:
                categories[category] = {'tp': 0, 'fp': 0, 'fn': 0}
            categories[category]['fn'] += 1

        # Calculer métriques par catégorie
        result = {}
        for category, counts in categories.items():
            tp = counts['tp']
            fp = counts['fp']
            fn = counts['fn']

            precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

            result[category] = {
                'precision': precision,
                'recall': recall,
                'f1_score': f1,
                'true_positives': tp,
                'false_positives': fp,
                'false_negatives': fn
            }

        return result

    # ============== ENTRÉE PRINCIPALE ==============

    def analyze_last_24h(self) -> Dict[str, Any]:
        """
        Analyse comparative des 24 dernières heures.

        Returns:
            Rapport complet avec métriques et détails
        """
        logger.info("[IndicatorFeedback] Début analyse 24h...")

        # 1. Récupérer les données
        ds_alerts = self.get_ds_agent_alerts_last_24h()
        omega_sweeps = self.get_omega_sweeps_last_24h()

        # 2. Extraire les signaux significatifs Omega
        all_signals = []
        for sweep in omega_sweeps:
            signals = self.extract_significant_signals(sweep)
            all_signals.extend(signals)

        logger.info("[IndicatorFeedback] %d signaux significatifs Omega", len(all_signals))

        # 3. Matcher alertes vs signaux
        tp, fp, fn = self.match_alerts_to_signals(ds_alerts, all_signals)

        # 4. Calculer métriques globales
        metrics = self.calculate_metrics(tp, fp, fn)

        # 5. Calculer métriques par catégorie
        metrics_by_category = self.calculate_metrics_by_category(tp, fp, fn)

        # 6. Préparer rapport
        report = {
            'analysis_period': {
                'start': (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat().replace('+00:00', 'Z'),
                'end': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                'duration_hours': 24
            },
            'data_summary': {
                'ds_agent_alerts': len(ds_alerts),
                'omega_sweeps': len(omega_sweeps),
                'omega_signals': len(all_signals)
            },
            'performance_metrics': metrics,
            'metrics_by_category': metrics_by_category,
            'details': {
                'true_positives': tp,
                'false_positives': fp,
                'false_negatives': fn
            },
            'timestamp': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'feedback_id': f"feedback_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        }

        logger.info("[IndicatorFeedback] Analyse terminée — TP:%d FP:%d FN:%d Prec:%.1f%% Rec:%.1f%%",
                   metrics['true_positives'], metrics['false_positives'],
                   metrics['false_negatives'], metrics['precision'] * 100,
                   metrics['recall'] * 100)

        return report

    def save_feedback_report(self, report: Dict[str, Any], output_path: Optional[str] = None):
        """
        Sauvegarde le rapport de feedback dans un fichier JSON.

        Args:
            report: Rapport généré par analyze_last_24h()
            output_path: Chemin optionnel (défaut: instance/feedback_YYYYMMDD_HHMMSS.json)
        """
        if output_path is None:
            timestamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
            output_path = f"../instance/feedback_{timestamp}.json"

        output_path = Path(output_path).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False, default=str)

        logger.info("[IndicatorFeedback] Rapport sauvegardé: %s", output_path)


# ============== UTILITAIRE DE LIGNE DE COMMANDE ==============

def main():
    """Point d'entrée pour exécution en ligne de commande."""
    import argparse

    parser = argparse.ArgumentParser(description='Analyse feedback DS_Agent vs Omega Engine')
    parser.add_argument('--hours', type=int, default=24,
                       help='Période d\'analyse en heures (défaut: 24)')
    parser.add_argument('--output', type=str,
                       help='Fichier de sortie JSON (défaut: auto-généré)')
    parser.add_argument('--verbose', action='store_true',
                       help='Log détaillé')

    args = parser.parse_args()

    # Configurer logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=log_level, format='[%(levelname)s] %(message)s')

    # Exécuter analyse
    feedback = IndicatorFeedback()

    # Note: analyse_last_24h() est codée en dur pour 24h
    # Pour généraliser, il faudrait modifier la méthode
    report = feedback.analyze_last_24h()

    # Sauvegarder
    feedback.save_feedback_report(report, args.output)

    # Afficher résumé
    print("\n" + "="*60)
    print("FEEDBACK REPORT - DS_Agent vs Omega Engine")
    print("="*60)
    print(f"Période: {report['analysis_period']['start']} -> {report['analysis_period']['end']}")
    print(f"Alertes DS_Agent: {report['data_summary']['ds_agent_alerts']}")
    print(f"Sweeps Omega: {report['data_summary']['omega_sweeps']}")
    print(f"Signaux Omega: {report['data_summary']['omega_signals']}")
    print()
    print("MÉTRIQUES DE PERFORMANCE:")
    m = report['performance_metrics']
    print(f"  True Positives:  {m['true_positives']}")
    print(f"  False Positives: {m['false_positives']}")
    print(f"  False Negatives: {m['false_negatives']}")
    print(f"  Precision:       {m['precision']:.1%}")
    print(f"  Recall:          {m['recall']:.1%}")
    print(f"  F1-Score:        {m['f1_score']:.1%}")
    print("="*60)


if __name__ == '__main__':
    main()