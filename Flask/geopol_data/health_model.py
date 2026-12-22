"""
Modèle de santé réseau SDR - Phase 3

Ce module implémente le modèle de santé selon la STRATÉGIE (POINT 2) :
Transformer des données hétérogènes, incomplètes et bruitées en un
signal stratégique lisible, comparable et exploitable dans le temps et l'espace.

Composantes du modèle de santé :
1. Disponibilité - Le capteur répond-il ?
2. Activité radio - Quelque chose se passe-t-il sur le spectre ?
3. Stabilité temporelle - Le comportement est-il normal pour CET endroit ?
4. Cohérence spatiale - Le capteur "ressemble"-t-il à ses voisins ?

IMPORTANT: Le modèle ne dépend JAMAIS d'une mesure absolue.
Il fonctionne avec des données hétérogènes et se dégrade gracieusement.
"""

import time
import logging
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


@dataclass
class HealthSnapshot:
    """
    Snapshot de santé d'une source SDR à un instant donné.

    Attributes:
        source_id: Identifiant unique de la source
        timestamp: Timestamp Unix de la mesure
        availability: Disponibilité [0-1] (Le capteur répond-il ?)
        activity: Activité radio [0-1] (Quelque chose se passe-t-il ?)
        stability: Stabilité temporelle [0-1] (Comportement normal ?)
        confidence: Confiance dans la mesure [0-1] (Qualité de l'info)
        health_score: Score global de santé [0-1] (Score composite)
        info_level: Niveau d'information de la source (0-3)
        meta: Métadonnées supplémentaires
    """
    source_id: str
    timestamp: float
    availability: float  # 0–1
    activity: float      # 0–1
    stability: float     # 0–1
    confidence: float    # 0–1
    health_score: float  # 0–1 (score composite)
    info_level: int      # 0-3 (niveau d'information)
    meta: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        """Convertit en dictionnaire pour JSON."""
        return asdict(self)


class HealthCalculator:
    """
    Calculateur de santé réseau SDR.

    Cette classe implémente les 4 composantes du modèle de santé
    et calcule un score global de santé réseau.
    """

    # Poids pour le score global
    WEIGHTS = {
        'availability': 0.4,  # 40% - Le plus important
        'stability': 0.3,     # 30% - Détection d'anomalies
        'activity': 0.3       # 30% - Signal présent
    }

    def __init__(self, db_manager=None):
        """
        Initialise le calculateur de santé.

        Args:
            db_manager: Gestionnaire de base de données pour stocker les baselines
        """
        self.db_manager = db_manager
        # Cache des baselines par source
        self.baselines = {}  # {source_id: {"activity": float, "timestamp": float}}

        # Initialiser la table des baselines
        if db_manager:
            self._init_baseline_table()
            # Charger les baselines existantes
            self._load_baselines_from_db()

    def compute_health(self, spectrum_snapshot: Dict[str, Any],
                      baseline: Optional[Dict[str, float]] = None) -> HealthSnapshot:
        """
        Calcule un snapshot de santé complet à partir d'un snapshot de spectre.

        Args:
            spectrum_snapshot: Snapshot de spectre (format SpectrumProvider)
            baseline: Baseline optionnelle pour la stabilité {activity: float}

        Returns:
            HealthSnapshot avec toutes les métriques calculées
        """
        source_id = spectrum_snapshot.get("source_id")
        timestamp = spectrum_snapshot.get("timestamp", time.time())
        info_level = spectrum_snapshot.get("info_level", 0)
        meta = spectrum_snapshot.get("meta", {})

        # 1. DISPONIBILITÉ
        availability = self._compute_availability(spectrum_snapshot)

        # 2. ACTIVITÉ
        activity = self._compute_activity(spectrum_snapshot)

        # 3. STABILITÉ (nécessite une baseline)
        if baseline is None:
            # Essayer de récupérer depuis le cache
            baseline = self.baselines.get(source_id)

        stability = self._compute_stability(activity, baseline)

        # 4. CONFIANCE
        confidence = self._compute_confidence(info_level)

        # SCORE GLOBAL
        health_score = self._compute_health_score(
            availability, activity, stability, confidence
        )

        # Mettre à jour la baseline pour cette source
        self._update_baseline(source_id, activity, timestamp)

        return HealthSnapshot(
            source_id=source_id,
            timestamp=timestamp,
            availability=availability,
            activity=activity,
            stability=stability,
            confidence=confidence,
            health_score=health_score,
            info_level=info_level,
            meta={
                "baseline_activity": baseline.get("activity") if baseline else None,
                "location": meta.get("location"),
                "latency": meta.get("latency"),
                "source_type": spectrum_snapshot.get("source_type")
            }
        )

    def _compute_availability(self, snapshot: Dict[str, Any]) -> float:
        """
        Calcule la disponibilité [0-1].

        Règles IMPORTANTES (selon requirement utilisateur):
        - Serveur répond normalement (HTTP 200, FFT reçue): 1.0 → ACTIF
        - Serveur répond avec erreur explicite (refus, HTTP 4xx/5xx): 0.3 → ACTIF (dégradé)
        - Timeout/Absence de réponse: 0.0 → INACTIF

        Un serveur n'est compté comme INACTIF que s'il ne répond pas du tout (timeout).
        Un serveur qui répond avec une erreur explicite est ACTIF mais dégradé.

        Args:
            snapshot: Snapshot de spectre

        Returns:
            Disponibilité normalisée [0-1]
        """
        meta = snapshot.get("meta", {})
        error = snapshot.get("error")
        info_level = snapshot.get("info_level", 0)

        # Cas 1: Serveur répond normalement avec données
        if meta.get("up") is True or info_level >= 1:
            return 1.0

        # Cas 2: Erreur présente → distinguer timeout vs erreur explicite
        if error:
            error_lower = error.lower()

            # Timeouts et absences de connexion → vraiment INACTIF
            if any(keyword in error_lower for keyword in [
                'timeout', 'timed out', 'no response', 'connection timeout',
                'read timeout', 'connect timeout'
            ]):
                return 0.0

            # Erreurs explicites (connection refused, HTTP errors, etc.) → ACTIF mais dégradé
            # Le serveur répond, donc il est techniquement "actif"
            if any(keyword in error_lower for keyword in [
                'refused', 'forbidden', 'not found', 'error', 'denied',
                'unavailable', 'bad gateway', 'service unavailable'
            ]):
                return 0.3  # Actif mais dégradé

            # Autre erreur non catégorisée → considérer comme actif mais très dégradé
            return 0.2

        # Cas 3: info_level = 0 sans message d'erreur → absence totale de données
        if info_level == 0:
            return 0.0

        # Par défaut (cas ambigus)
        return 0.5

    def _compute_activity(self, snapshot: Dict[str, Any]) -> float:
        """
        Calcule l'activité radio [0-1].

        Méthode selon info_level:
        - Niveau 1 (AVAILABILITY): heuristique HTML (activity_hint)
        - Niveau 2 (ACTIVITY_HINT): activity_hint directement
        - Niveau 3 (FFT): calcul à partir du spectre FFT

        Args:
            snapshot: Snapshot de spectre

        Returns:
            Activité normalisée [0-1]
        """
        info_level = snapshot.get("info_level", 0)
        meta = snapshot.get("meta", {})

        # Niveau 0: DOWN -> pas d'activité
        if info_level == 0:
            return 0.0

        # Niveau 1 ou 2: utiliser activity_hint si disponible
        if info_level in [1, 2]:
            activity_hint = meta.get("activity_hint", 0.0)
            return float(activity_hint)

        # Niveau 3: FFT réelle
        if info_level == 3:
            # Utiliser la métrique 'activity' si disponible (KiwiSDR/Simulation)
            if "activity" in meta:
                return float(meta["activity"])

            # Sinon, estimer à partir du spectre
            values = snapshot.get("values")
            if values is not None:
                import numpy as np
                noise_floor = meta.get("noise_floor", -90)
                # Activité = proportion du spectre au-dessus du bruit + 6dB
                activity = float(np.mean(values > (noise_floor + 6)))
                return activity

        # Par défaut
        return 0.0

    def _compute_stability(self, current_activity: float,
                          baseline: Optional[Dict[str, float]]) -> float:
        """
        Calcule la stabilité temporelle [0-1].

        Principe: Comparaison avec soi-même dans le temps.
        stability = 1 - |activity_now - activity_baseline|

        Args:
            current_activity: Activité actuelle [0-1]
            baseline: Baseline {activity: float, timestamp: float}

        Returns:
            Stabilité normalisée [0-1]
            - 1.0 = Très stable (proche de la baseline)
            - 0.0 = Très instable (très différent de la baseline)
        """
        if baseline is None or "activity" not in baseline:
            # Pas de baseline -> on suppose stable (bénéfice du doute)
            return 0.5

        baseline_activity = baseline["activity"]

        # Calcul de la déviation
        deviation = abs(current_activity - baseline_activity)

        # Stabilité = 1 - déviation (plus c'est proche, plus c'est stable)
        stability = 1.0 - deviation

        # Garantir [0-1]
        return max(0.0, min(1.0, stability))

    def _compute_confidence(self, info_level: int) -> float:
        """
        Calcule la confiance dans la mesure [0-1].

        Règle simple: confidence = info_level / 3
        - info_level 0 (DOWN): confidence = 0.0
        - info_level 1 (AVAILABILITY): confidence = 0.33
        - info_level 2 (ACTIVITY_HINT): confidence = 0.67
        - info_level 3 (FFT): confidence = 1.0

        Args:
            info_level: Niveau d'information (0-3)

        Returns:
            Confiance normalisée [0-1]
        """
        return info_level / 3.0

    def _compute_health_score(self, availability: float, activity: float,
                             stability: float, confidence: float) -> float:
        """
        Calcule le score global de santé [0-1].

        Formule:
        health = (0.4 * availability + 0.3 * stability + 0.3 * activity) * confidence

        Args:
            availability: Disponibilité [0-1]
            activity: Activité [0-1]
            stability: Stabilité [0-1]
            confidence: Confiance [0-1]

        Returns:
            Score de santé global [0-1]
        """
        weighted_score = (
            self.WEIGHTS['availability'] * availability +
            self.WEIGHTS['stability'] * stability +
            self.WEIGHTS['activity'] * activity
        )

        # Multiplier par la confiance (pondération finale)
        health_score = weighted_score * confidence

        # Garantir [0-1]
        return max(0.0, min(1.0, health_score))

    def _update_baseline(self, source_id: str, activity: float, timestamp: float):
        """
        Met à jour la baseline d'activité pour une source.

        Utilise une moyenne mobile exponentielle (EMA) pour lisser les variations.

        Args:
            source_id: Identifiant de la source
            activity: Activité mesurée
            timestamp: Timestamp de la mesure
        """
        alpha = 0.2  # Facteur de lissage (20% nouvelle valeur, 80% ancienne)

        if source_id not in self.baselines:
            # Première mesure: initialiser la baseline
            self.baselines[source_id] = {
                "activity": activity,
                "timestamp": timestamp
            }
        else:
            # Moyenne mobile exponentielle
            old_activity = self.baselines[source_id]["activity"]
            new_activity = alpha * activity + (1 - alpha) * old_activity

            self.baselines[source_id] = {
                "activity": new_activity,
                "timestamp": timestamp
            }

        # Sauvegarder en DB si disponible
        if self.db_manager:
            self._save_baseline_to_db(source_id, self.baselines[source_id])

    def compute_zone_health(self, health_snapshots: List[HealthSnapshot]) -> Dict[str, float]:
        """
        Calcule la santé globale d'une zone à partir de plusieurs sources.

        Args:
            health_snapshots: Liste de snapshots de santé de la zone

        Returns:
            Métriques agrégées de la zone
        """
        if not health_snapshots:
            return {
                "num_sources": 0,
                "avg_availability": 0.0,
                "avg_activity": 0.0,
                "avg_stability": 0.0,
                "avg_health": 0.0,
                "num_active": 0,
                "num_anomalies": 0
            }

        num_sources = len(health_snapshots)

        # Moyennes
        avg_availability = sum(s.availability for s in health_snapshots) / num_sources
        avg_activity = sum(s.activity for s in health_snapshots) / num_sources
        avg_stability = sum(s.stability for s in health_snapshots) / num_sources
        avg_health = sum(s.health_score for s in health_snapshots) / num_sources

        # Compteurs
        # Un serveur est "actif" s'il répond (availability > 0), même avec une erreur
        num_active = sum(1 for s in health_snapshots if s.availability > 0.0)
        num_anomalies = sum(1 for s in health_snapshots if s.stability < 0.5)

        return {
            "num_sources": num_sources,
            "avg_availability": avg_availability,
            "avg_activity": avg_activity,
            "avg_stability": avg_stability,
            "avg_health": avg_health,
            "num_active": num_active,
            "num_anomalies": num_anomalies
        }

    def _init_baseline_table(self):
        """
        Initialise la table des baselines dans la DB.
        """
        try:
            conn = self.db_manager.get_connection()
            cur = conn.cursor()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS sdr_health_baselines (
                    source_id TEXT PRIMARY KEY,
                    activity REAL NOT NULL,
                    timestamp REAL NOT NULL,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.commit()
            logger.debug("[HEALTH] Table sdr_health_baselines initialisée")

        except Exception as e:
            logger.error(f"[HEALTH] Erreur init table baselines: {e}")

    def _load_baselines_from_db(self):
        """
        Charge les baselines existantes depuis la DB.
        """
        try:
            conn = self.db_manager.get_connection()
            cur = conn.cursor()

            cur.execute("""
                SELECT source_id, activity, timestamp
                FROM sdr_health_baselines
            """)

            rows = cur.fetchall()

            for row in rows:
                source_id, activity, timestamp = row
                self.baselines[source_id] = {
                    "activity": activity,
                    "timestamp": timestamp
                }

            logger.info(f"[HEALTH] {len(rows)} baselines chargées depuis DB")

        except Exception as e:
            logger.error(f"[HEALTH] Erreur chargement baselines: {e}")

    def _save_baseline_to_db(self, source_id: str, baseline: Dict[str, float]):
        """
        Sauvegarde une baseline en DB (INSERT ou UPDATE).

        Args:
            source_id: Identifiant de la source
            baseline: Dict avec activity et timestamp
        """
        try:
            conn = self.db_manager.get_connection()
            cur = conn.cursor()

            cur.execute("""
                INSERT OR REPLACE INTO sdr_health_baselines
                (source_id, activity, timestamp, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            """, (
                source_id,
                baseline["activity"],
                baseline["timestamp"]
            ))

            conn.commit()
            logger.debug(f"[HEALTH] Baseline sauvegardée: {source_id}")

        except Exception as e:
            logger.error(f"[HEALTH] Erreur sauvegarde baseline {source_id}: {e}")
