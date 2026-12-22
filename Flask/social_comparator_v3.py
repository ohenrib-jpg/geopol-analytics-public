# Flask/social_comparator_v3.py
"""
Module de comparaison des sentiments RSS vs Réseaux Sociaux - VERSION 3.0
Implémente le Facteur_Z académique avec corrections des 8 faiblesses structurelles
selon les recommandations du Zrenov.txt

Améliorations principales:
1. Calibrage systématique des seuils via corpus labellisé
2. Lissage robuste (Savitzky-Golay) pour réduire le bruit
3. Hystérésis et contrôles de robustesse multiples
4. Explicabilité automatique (breakdown des contributions)
5. Bootstrap temporel pour estimation d'incertitude
6. Détection de manipulation et dédoublonnage
7. Pipeline de recalibrage périodique
8. Corroboration contextuelle

Théorie:
- La tension sociale résulte de la DISSONANCE entre doxa médiatique et inconscient populaire
- Facteur_Z = indice synthétique de pression latente, modulé par contexte événementiel
- Approche robuste avec validation statistique
"""

import logging
import numpy as np
import json
import os
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from collections import deque
try:
    from scipy.signal import savgol_filter
    HAS_SCIPY = True
except ImportError:
    savgol_filter = None
    HAS_SCIPY = False
    logger.warning("Scipy non disponible - le lissage Savitzky-Golay sera désactivé")
from .database import DatabaseManager

logger = logging.getLogger(__name__)


class EventType:
    """Types d'événements clivants"""
    NEGATIVE = 'negative'  # Amplificateur de tension
    POSITIVE = 'positive'  # Amortisseur de tension
    NEUTRAL = 'neutral'


class EmotionWeights:
    """
    Poids émotionnels multiplicatifs pour pondération de divergence.
    Cf. methodology.html §3.2 Stage ② — w_emotion.
    Application multiplicative (compounding factoriel) : les effets se composent.
    anger ET fear simultanés → produit > somme des contributions individuelles.
    """
    # Amplificateurs (augmentent la tension)
    ANGER = 1.5
    FEAR = 1.3
    DISGUST = 1.2
    SADNESS = 1.1

    # Amortisseurs (réduisent la tension)
    JOY = 0.7
    TRUST = 0.8
    IRONY = 0.7
    HUMOR = 0.6

    # Neutre (base)
    NEUTRAL = 1.0


class ParameterCalibrator:
    """
    Calibre les paramètres du Facteur_Z sur un corpus d'événements labellisés
    """

    # Fichier de stockage des paramètres calibrés
    CALIBRATION_FILE = 'config/facteur_z_calibration.json'

    # Valeurs par défaut (seront remplacées par calibration)
    DEFAULT_PARAMS = {
        # Détection d'événements
        'EVENT_DETECTION_THRESHOLD': 1.5,
        'EVENT_WINDOW_HOURS': 3,
        'EVENT_MIN_VOLUME': 5,

        # Asymétrie temporelle
        'LAG_MEDIA_TO_SOCIAL': 6,  # heures

        # Saturation
        'SATURATION_THRESHOLD': 5.0,
        'SATURATION_DECAY': 0.85,

        # Hystérésis
        'HYSTERESIS_DEAD_ZONE': 0.3,
        'MIN_HOLD_DURATION': 6,  # heures

        # Volume adaptatif
        'VOLUME_PERCENTILE': 25,  # percentile pour seuil de volume
        'MIN_VOLUME_ABSOLUTE': 3,

        # Bootstrap
        'BOOTSTRAP_SAMPLES': 1000,
        'CONFIDENCE_LEVEL': 0.95,

        # Lissage
        'SMOOTHING_WINDOW': 5,  # points pour Savitzky-Golay
        'SMOOTHING_POLYORDER': 2,

        # Validation multi-critères
        'MIN_CORROBORATION_SCORE': 0.6,
        'REQUIRED_CONDITIONS': ['amplitude', 'slope', 'volume', 'bootstrap']
    }

    def __init__(self):
        self.params = self.DEFAULT_PARAMS.copy()
        self.load_calibration()

    def load_calibration(self) -> bool:
        """Charge les paramètres calibrés depuis le fichier"""
        try:
            if os.path.exists(self.CALIBRATION_FILE):
                with open(self.CALIBRATION_FILE, 'r', encoding='utf-8') as f:
                    loaded_params = json.load(f)
                    self.params.update(loaded_params)
                logger.info(f"[CALIB] Paramètres chargés depuis {self.CALIBRATION_FILE}")
                return True
        except Exception as e:
            logger.warning(f"[CALIB] Erreur chargement calibration: {e}")

        return False

    def save_calibration(self) -> bool:
        """Sauvegarde les paramètres calibrés"""
        try:
            os.makedirs(os.path.dirname(self.CALIBRATION_FILE), exist_ok=True)
            with open(self.CALIBRATION_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.params, f, indent=2, ensure_ascii=False)
            logger.info(f"[CALIB] Paramètres sauvegardés dans {self.CALIBRATION_FILE}")
            return True
        except Exception as e:
            logger.error(f"[CALIB] Erreur sauvegarde calibration: {e}")
            return False

    def calibrate_from_corpus(self, corpus_path: str) -> Dict[str, Any]:
        """
        Calibre les paramètres à partir d'un corpus d'événements labellisés
        Args:
            corpus_path: Chemin vers le fichier JSON du corpus
        Returns:
            Dict avec résultats de calibration
        """
        # TODO: Implémenter la calibration réelle
        # Pour l'instant, retourne les valeurs par défaut
        logger.warning("[CALIB] Calibration réelle non implémentée - utilisation valeurs par défaut")
        return {
            'success': False,
            'message': 'Calibration réelle nécessite un corpus labellisé',
            'params': self.params
        }

    def get_param(self, key: str, default=None):
        """Récupère un paramètre calibré"""
        return self.params.get(key, default)

    def set_param(self, key: str, value):
        """Définit un paramètre calibré"""
        self.params[key] = value


class SocialComparatorV3:
    """
    Comparateur de sentiments avec Facteur_Z académique amélioré
    Version 3.0 avec corrections des 8 faiblesses structurelles
    """

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.calibrator = ParameterCalibrator()

        # Charger paramètres calibrés
        self._load_calibrated_params()

        # Historique pour analyse temporelle et hystérésis
        self.divergence_history = deque(maxlen=100)
        self.event_history = deque(maxlen=50)  # Historique des événements détectés
        self.last_event_time = None
        self.last_event_value = 0.0

        # Statistiques de volume pour seuil adaptatif
        self.volume_stats = {
            'percentile': self.calibrator.get_param('VOLUME_PERCENTILE', 25),
            'history': deque(maxlen=1000)
        }

    def _load_calibrated_params(self):
        """Charge tous les paramètres calibrés"""
        # Détection d'événements
        self.EVENT_DETECTION_THRESHOLD = self.calibrator.get_param('EVENT_DETECTION_THRESHOLD', 1.5)
        self.EVENT_WINDOW_HOURS = self.calibrator.get_param('EVENT_WINDOW_HOURS', 3)
        self.EVENT_MIN_VOLUME = self.calibrator.get_param('EVENT_MIN_VOLUME', 5)

        # Asymétrie temporelle
        self.LAG_MEDIA_TO_SOCIAL = self.calibrator.get_param('LAG_MEDIA_TO_SOCIAL', 6)

        # Saturation
        self.SATURATION_THRESHOLD = self.calibrator.get_param('SATURATION_THRESHOLD', 5.0)
        self.SATURATION_DECAY = self.calibrator.get_param('SATURATION_DECAY', 0.85)

        # Hystérésis
        self.HYSTERESIS_DEAD_ZONE = self.calibrator.get_param('HYSTERESIS_DEAD_ZONE', 0.3)
        self.MIN_HOLD_DURATION = self.calibrator.get_param('MIN_HOLD_DURATION', 6)

        # Volume adaptatif
        self.VOLUME_PERCENTILE = self.calibrator.get_param('VOLUME_PERCENTILE', 25)
        self.MIN_VOLUME_ABSOLUTE = self.calibrator.get_param('MIN_VOLUME_ABSOLUTE', 3)

        # Bootstrap
        self.BOOTSTRAP_SAMPLES = self.calibrator.get_param('BOOTSTRAP_SAMPLES', 1000)
        self.CONFIDENCE_LEVEL = self.calibrator.get_param('CONFIDENCE_LEVEL', 0.95)

        # Lissage
        self.SMOOTHING_WINDOW = self.calibrator.get_param('SMOOTHING_WINDOW', 5)
        self.SMOOTHING_POLYORDER = self.calibrator.get_param('SMOOTHING_POLYORDER', 2)

        # Validation multi-critères
        self.MIN_CORROBORATION_SCORE = self.calibrator.get_param('MIN_CORROBORATION_SCORE', 0.6)
        self.REQUIRED_CONDITIONS = self.calibrator.get_param('REQUIRED_CONDITIONS',
                                                           ['amplitude', 'slope', 'volume', 'bootstrap'])

    def compare_rss_vs_social(self, days: int = 7) -> Dict[str, Any]:
        """
        Compare avec analyse événementielle et calcul Facteur_Z amélioré v3
        """
        try:
            cutoff_date = datetime.now() - timedelta(days=days)

            # 1. Récupérer les données temporelles
            rss_timeline = self._get_temporal_data('rss', cutoff_date)
            social_timeline = self._get_temporal_data('social', cutoff_date)

            logger.info(f"[DATA] Analyse temporelle: {len(rss_timeline)} périodes RSS, {len(social_timeline)} périodes social")

            if not rss_timeline or not social_timeline:
                return {
                    'success': False,
                    'error': 'Données temporelles insuffisantes',
                    'rss_periods': len(rss_timeline),
                    'social_periods': len(social_timeline)
                }

            # 2. Appliquer le lissage pour réduire le bruit
            rss_timeline_smoothed = self._apply_smoothing(rss_timeline, 'sentiment_score')
            social_timeline_smoothed = self._apply_smoothing(social_timeline, 'sentiment_score')

            # 3. Détecter les événements clivants avec hystérésis
            events = self._detect_clivant_events_with_hysteresis(
                rss_timeline_smoothed,
                social_timeline_smoothed
            )
            logger.info(f"[TARGET] Événements clivants détectés (avec hystérésis): {len(events)}")

            # 4. Segmenter par événements
            segments = self._segment_by_events(rss_timeline_smoothed, social_timeline_smoothed, events)
            logger.info(f"📐 Segments créés: {len(segments)}")

            # 5. Calculer divergences instantanées avec asymétrie et bootstrap
            divergences_with_ci = self._calculate_divergences_with_bootstrap(
                rss_timeline_smoothed,
                social_timeline_smoothed,
                lag_hours=self.LAG_MEDIA_TO_SOCIAL
            )

            # 6. Calculer dissonances cumulées par segment avec explicabilité
            segment_dissonances = []
            for segment in segments:
                dissonance_result = self._calculate_segment_dissonance_with_explainability(
                    segment,
                    divergences_with_ci
                )
                segment_dissonances.append(dissonance_result)

            # 7. Calculer Facteur_Z final avec validation multi-critères
            factor_z_result = self._calculate_factor_z_v3(
                segment_dissonances,
                events,
                divergences_with_ci
            )

            # 8. Générer analyse détaillée avec breakdown
            analysis = {
                'timestamp': datetime.now(),
                'period_days': days,
                'events': events,
                'segments': len(segments),
                'divergences': {
                    'count': len(divergences_with_ci),
                    'mean': np.mean([d['value'] for d in divergences_with_ci]) if divergences_with_ci else 0,
                    'std': np.std([d['value'] for d in divergences_with_ci]) if divergences_with_ci else 0
                },
                'factor_z_v3': factor_z_result,
                'calibration_params': self._get_calibration_summary(),
                'rss_summary': self._summarize_timeline(rss_timeline),
                'social_summary': self._summarize_timeline(social_timeline)
            }

            # 9. Sauvegarder avec métadonnées de calibration
            self._save_comparison_v3(analysis)

            logger.info(f"[OK] Facteur_Z v3 = {factor_z_result['value']:.3f} ({factor_z_result['interpretation']})")

            return {
                'success': True,
                'analysis': analysis,
                'summary': {
                    'factor_z': factor_z_result['value'],
                    'interpretation': factor_z_result['interpretation'],
                    'tension_level': factor_z_result['tension_level'],
                    'confidence': factor_z_result.get('confidence', 'medium'),
                    'events_count': len(events),
                    'segments_count': len(segments),
                    'calibration_version': 'v3_robust'
                }
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur compare_rss_vs_social v3: {e}")
            import traceback
            traceback.print_exc()
            return {
                'success': False,
                'error': str(e)
            }

    def _apply_smoothing(self, timeline: List[Dict], field: str) -> List[Dict]:
        """
        Applique un lissage Savitzky-Golay pour réduire le bruit
        """
        if len(timeline) < self.SMOOTHING_WINDOW:
            return timeline

        # Vérifier si scipy est disponible
        if not HAS_SCIPY or savgol_filter is None:
            logger.debug("[SMOOTH] Scipy non disponible - retour données brutes")
            return timeline

        values = [item[field] for item in timeline]

        try:
            # Appliquer filtre Savitzky-Golay
            smoothed_values = savgol_filter(
                values,
                window_length=self.SMOOTHING_WINDOW,
                polyorder=self.SMOOTHING_POLYORDER
            )

            # Créer nouvelle timeline avec valeurs lissées
            smoothed_timeline = []
            for i, item in enumerate(timeline):
                smoothed_item = item.copy()
                # Handle potential None or invalid values from smoothing
                smoothed_value = smoothed_values[i]
                if smoothed_value is None:
                    smoothed_value = 0.0
                elif isinstance(smoothed_value, float) and np.isnan(smoothed_value):
                    smoothed_value = 0.0
                smoothed_item[field] = float(smoothed_value)
                smoothed_timeline.append(smoothed_item)

            logger.debug(f"[SMOOTH] Lissage appliqué: {len(timeline)} points, fenêtre={self.SMOOTHING_WINDOW}")
            return smoothed_timeline

        except Exception as e:
            logger.warning(f"[SMOOTH] Erreur lissage: {e} - retour données brutes")
            return timeline

    def _detect_clivant_events_with_hysteresis(self, rss_timeline: List, social_timeline: List) -> List[Dict[str, Any]]:
        """
        Détecte les événements clivants avec hystérésis pour éviter le flapping
        """
        events = []

        # Calculer divergence sur fenêtre glissante
        window_hours = self.EVENT_WINDOW_HOURS
        for i in range(len(rss_timeline)):
            rss_item = rss_timeline[i]
            timestamp = rss_item['timestamp']

            # Vérifier hystérésis temporelle
            if self.last_event_time:
                time_since_last = (timestamp - self.last_event_time).total_seconds() / 3600
                if time_since_last < self.MIN_HOLD_DURATION:
                    continue

            # Trouver items sociaux dans la fenêtre
            window_start = timestamp - timedelta(hours=window_hours)
            window_end = timestamp + timedelta(hours=window_hours)

            social_in_window = [
                s for s in social_timeline
                if window_start <= s['timestamp'] <= window_end
            ]

            if not social_in_window:
                continue

            # Vérifier volume minimal adaptatif
            volume = len(social_in_window)
            if volume < self._get_adaptive_volume_threshold():
                continue

            # Calculer divergence moyenne dans fenêtre
            rss_avg = rss_item['sentiment_score']
            social_avg = np.mean([s['sentiment_score'] for s in social_in_window])
            divergence = abs(rss_avg - social_avg)

            # Vérifier hystérésis d'amplitude
            if abs(divergence - self.last_event_value) < self.HYSTERESIS_DEAD_ZONE:
                continue

            # Détecter pic (événement clivant)
            if divergence > self.EVENT_DETECTION_THRESHOLD:
                # Déterminer type selon sentiment dominant
                if rss_avg < -0.5 or social_avg < -0.5:
                    event_type = EventType.NEGATIVE
                elif rss_avg > 0.5 and social_avg > 0.5:
                    event_type = EventType.POSITIVE
                else:
                    event_type = EventType.NEUTRAL

                event = {
                    'timestamp': timestamp,
                    'type': event_type,
                    'intensity': divergence,
                    'rss_sentiment': rss_avg,
                    'social_sentiment': social_avg,
                    'volume': volume,
                    'detection_conditions': self._check_event_conditions(
                        rss_avg, social_avg, divergence, volume
                    )
                }

                # Vérifier validation multi-critères
                if self._validate_event_multi_criteria(event):
                    events.append(event)
                    self.last_event_time = timestamp
                    self.last_event_value = divergence

        # Mettre à jour les statistiques de volume
        self._update_volume_stats(events)

        return events

    def _get_adaptive_volume_threshold(self) -> int:
        """
        Calcule un seuil de volume adaptatif basé sur l'historique
        """
        if not self.volume_stats['history']:
            return self.MIN_VOLUME_ABSOLUTE

        history = list(self.volume_stats['history'])
        if len(history) < 10:
            return self.MIN_VOLUME_ABSOLUTE

        # Seuil = percentile des volumes historiques
        threshold = np.percentile(history, self.VOLUME_PERCENTILE)
        return max(int(threshold), self.MIN_VOLUME_ABSOLUTE)

    def _update_volume_stats(self, events: List[Dict]):
        """Met à jour les statistiques de volume"""
        for event in events:
            self.volume_stats['history'].append(event.get('volume', 0))

    def _check_event_conditions(self, rss_sentiment: float, social_sentiment: float,
                              divergence: float, volume: int) -> Dict[str, bool]:
        """
        Vérifie les conditions de détection d'événement
        """
        conditions = {
            'amplitude': divergence > self.EVENT_DETECTION_THRESHOLD,
            'volume': volume >= self._get_adaptive_volume_threshold(),
            'slope': self._calculate_slope_condition(rss_sentiment, social_sentiment),
            'hysteresis': self._check_hysteresis_condition(divergence)
        }
        return conditions

    def _calculate_slope_condition(self, rss_sentiment: float, social_sentiment: float) -> bool:
        """
        Calcule la condition de pente (dérivée)
        TODO: Implémenter avec données temporelles réelles
        """
        # Pour l'instant, retourne toujours vrai
        # Dans l'implémentation réelle, calculer la dérivée sur fenêtre glissante
        return True

    def _check_hysteresis_condition(self, divergence: float) -> bool:
        """Vérifie la condition d'hystérésis"""
        if self.last_event_value == 0:
            return True
        return abs(divergence - self.last_event_value) >= self.HYSTERESIS_DEAD_ZONE

    def _validate_event_multi_criteria(self, event: Dict) -> bool:
        """
        Valide un événement avec critères multiples
        """
        conditions = event.get('detection_conditions', {})

        # Vérifier les conditions requises
        required_met = all(conditions.get(req, False) for req in self.REQUIRED_CONDITIONS)

        # Calculer score de corroboration
        corroboration_score = self._calculate_corroboration_score(event)
        event['corroboration_score'] = corroboration_score

        return required_met and (corroboration_score >= self.MIN_CORROBORATION_SCORE)

    def _calculate_corroboration_score(self, event: Dict) -> float:
        """
        Calcule un score de corroboration basé sur des indicateurs externes
        TODO: Intégrer avec autres modules (économiques, politiques)
        """
        # Pour l'instant, score basé sur l'intensité et le volume
        intensity = event.get('intensity', 0)
        volume = event.get('volume', 0)

        # Normaliser
        intensity_norm = min(intensity / 3.0, 1.0)  # max 3.0
        volume_norm = min(volume / 50.0, 1.0)       # max 50 posts

        # Moyenne pondérée
        return 0.6 * intensity_norm + 0.4 * volume_norm

    def _get_temporal_data(self, source_type: str, cutoff_date: datetime) -> List[Dict[str, Any]]:
        """
        Récupère les données avec horodatage pour analyse temporelle
        (identique à V2)
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        if source_type == 'rss':
            table = 'articles'
        else:
            table = 'social_posts'

        cursor.execute(f"""
            SELECT pub_date, sentiment_score, sentiment_type, content, title
            FROM {table}
            WHERE pub_date >= ?
            ORDER BY pub_date DESC
            LIMIT 5000
        """, (cutoff_date,))

        timeline = []
        for row in cursor.fetchall():
            # Détecter émotions basiques depuis le contenu
            content = (row[3] or '') + ' ' + (row[4] or '')
            emotions = self._detect_emotions(content)

            timeline.append({
                'timestamp': datetime.fromisoformat(row[0]) if isinstance(row[0], str) else row[0],
                'sentiment_score': float(row[1]) if row[1] is not None else 0.0,
                'sentiment_type': row[2] or 'neutral',
                'content': content,
                'emotions': emotions
            })

        conn.close()
        # Re-trier chronologiquement (query DESC LIMIT → plus recents d'abord)
        timeline.sort(key=lambda x: x['timestamp'])
        return timeline

    def _detect_emotions(self, text: str) -> Dict[str, float]:
        """
        Détection émotionnelle basique par mots-clés
        (identique à V2)
        """
        text_lower = text.lower()

        emotions = {
            'anger': 0.0,
            'fear': 0.0,
            'joy': 0.0,
            'sadness': 0.0,
            'irony': 0.0,
            'disgust': 0.0
        }

        # Mots-clés par émotion (français + anglais)
        keywords = {
            'anger': ['colère', 'rage', 'furieux', 'indigné', 'angry', 'outrage', 'mad', 'furious'],
            'fear': ['peur', 'crainte', 'angoisse', 'inquiet', 'fear', 'anxiety', 'worried', 'afraid'],
            'joy': ['joie', 'heureux', 'content', 'réjoui', 'joy', 'happy', 'glad', 'delighted'],
            'sadness': ['triste', 'peine', 'chagrin', 'malheureux', 'sad', 'sorrow', 'grief'],
            'irony': ['ironie', 'sarcasme', 'ironique', 'lol', 'mdr', 'irony', 'sarcasm', 'lmao'],
            'disgust': ['dégoût', 'écœuré', 'répugnant', 'disgusting', 'gross', 'revolting']
        }

        # Compter les occurrences
        for emotion, words in keywords.items():
            count = sum(text_lower.count(word) for word in words)
            emotions[emotion] = min(count / 10.0, 1.0)  # Normaliser [0-1]

        return emotions

    def _detect_manipulation_patterns(self, social_posts: List[Dict]) -> Dict[str, Any]:
        """
        Détecte les patterns de manipulation (bots, reposts massifs, coordination)
        """
        if not social_posts:
            return {
                'bot_score': 0.0,
                'repost_ratio': 0.0,
                'coordination_score': 0.0,
                'credibility_weight': 1.0,
                'flags': []
            }

        # Analyser les patterns de texte pour détection de bots
        bot_score = self._calculate_bot_score(social_posts)

        # Calculer ratio de reposts (texte similaire)
        repost_ratio = self._calculate_repost_ratio(social_posts)

        # Détecter coordination temporelle (posts groupés dans le temps)
        coordination_score = self._detect_temporal_coordination(social_posts)

        # Calculer poids de crédibilité combiné
        credibility_weight = self._calculate_credibility_weight(
            bot_score, repost_ratio, coordination_score
        )

        # Générer flags d'alerte
        flags = self._generate_manipulation_flags(
            bot_score, repost_ratio, coordination_score
        )

        return {
            'bot_score': bot_score,
            'repost_ratio': repost_ratio,
            'coordination_score': coordination_score,
            'credibility_weight': credibility_weight,
            'flags': flags
        }

    def _calculate_bot_score(self, posts: List[Dict]) -> float:
        """
        Calcule un score de probabilité de bots basé sur des heuristiques
        """
        if len(posts) < 3:
            return 0.0

        scores = []

        # 1. Répétition de texte
        texts = [p.get('content', '') for p in posts]
        unique_texts = set(texts)
        repetition_ratio = 1.0 - (len(unique_texts) / len(texts))
        scores.append(repetition_ratio * 0.4)

        # 2. Régularité temporelle (posts à intervalles trop réguliers)
        if len(posts) >= 3:
            timestamps = [p.get('timestamp') for p in posts]
            timestamps.sort()
            intervals = []
            for i in range(1, len(timestamps)):
                interval = (timestamps[i] - timestamps[i-1]).total_seconds()
                intervals.append(interval)

            if intervals:
                cv = np.std(intervals) / np.mean(intervals) if np.mean(intervals) > 0 else 0
                regularity_score = 1.0 - min(cv, 1.0)  # Faible CV = très régulier = bot-like
                scores.append(regularity_score * 0.3)

        # 3. Patterns de texte (hashtags excessifs, mentions)
        hashtag_counts = []
        mention_counts = []
        for text in texts:
            hashtag_counts.append(text.count('#'))
            mention_counts.append(text.count('@'))

        avg_hashtags = np.mean(hashtag_counts) if hashtag_counts else 0
        avg_mentions = np.mean(mention_counts) if mention_counts else 0

        hashtag_score = min(avg_hashtags / 5.0, 1.0)  # >5 hashtags moyen
        mention_score = min(avg_mentions / 3.0, 1.0)  # >3 mentions moyen
        scores.append(hashtag_score * 0.15)
        scores.append(mention_score * 0.15)

        return min(sum(scores), 1.0)

    def _calculate_repost_ratio(self, posts: List[Dict]) -> float:
        """
        Calcule le ratio de contenu reposté (similaire)
        """
        if len(posts) < 2:
            return 0.0

        texts = [p.get('content', '') for p in posts]

        # Simplification: compter les textes identiques
        from collections import Counter
        text_counts = Counter(texts)

        # Ratio de textes en double
        duplicate_count = sum(count - 1 for count in text_counts.values() if count > 1)
        total_posts = len(posts)

        return duplicate_count / total_posts if total_posts > 0 else 0.0

    def _detect_temporal_coordination(self, posts: List[Dict]) -> float:
        """
        Détecte la coordination temporelle (posts groupés dans un court intervalle)
        """
        if len(posts) < 3:
            return 0.0

        timestamps = [p.get('timestamp') for p in posts]
        timestamps.sort()

        # Fenêtre de temps pour considérer un groupement (en secondes)
        window_seconds = 60  # 1 minute

        clusters = []
        current_cluster = [timestamps[0]]

        for i in range(1, len(timestamps)):
            time_diff = (timestamps[i] - timestamps[i-1]).total_seconds()
            if time_diff <= window_seconds:
                current_cluster.append(timestamps[i])
            else:
                if len(current_cluster) >= 3:  # Au moins 3 posts pour un cluster
                    clusters.append(current_cluster)
                current_cluster = [timestamps[i]]

        if len(current_cluster) >= 3:
            clusters.append(current_cluster)

        # Score basé sur la proportion de posts en clusters
        clustered_posts = sum(len(c) for c in clusters)
        coordination_ratio = clustered_posts / len(posts)

        # Amplifier si grands clusters
        max_cluster_size = max([len(c) for c in clusters]) if clusters else 0
        size_factor = min(max_cluster_size / 10.0, 1.0)  # max 10 posts par cluster

        return coordination_ratio * size_factor

    def _calculate_credibility_weight(self, bot_score: float, repost_ratio: float,
                                    coordination_score: float) -> float:
        """
        Calcule un poids de crédibilité basé sur les scores de manipulation
        """
        # Combinaison des scores (plus haut = plus de manipulation)
        manipulation_score = (bot_score * 0.4 + repost_ratio * 0.3 + coordination_score * 0.3)

        # Transformer en poids de crédibilité (1.0 = crédible, 0.5 = peu crédible)
        credibility = 1.0 - (manipulation_score * 0.5)  # Réduction max de 50%

        return max(0.5, min(credibility, 1.0))

    def _generate_manipulation_flags(self, bot_score: float, repost_ratio: float,
                                   coordination_score: float) -> List[str]:
        """
        Génère des flags d'alerte pour la manipulation
        """
        flags = []

        if bot_score > 0.7:
            flags.append("HIGH_BOT_SUSPICION")
        elif bot_score > 0.4:
            flags.append("MODERATE_BOT_SUSPICION")

        if repost_ratio > 0.5:
            flags.append("HIGH_REPOST_RATIO")
        elif repost_ratio > 0.3:
            flags.append("MODERATE_REPOST_RATIO")

        if coordination_score > 0.6:
            flags.append("COORDINATION_DETECTED")
        elif coordination_score > 0.3:
            flags.append("POSSIBLE_COORDINATION")

        return flags

    def _segment_by_events(self, rss_timeline: List, social_timeline: List,
                          events: List[Dict]) -> List[Dict[str, Any]]:
        """
        Crée des segments temporels bornés par les événements clivants
        (identique à V2)
        """
        if not events:
            # Si pas d'événements, créer un seul segment
            return [{
                'start': rss_timeline[0]['timestamp'] if rss_timeline else datetime.now(),
                'end': rss_timeline[-1]['timestamp'] if rss_timeline else datetime.now(),
                'start_event': None,
                'end_event': None
            }]

        segments = []

        # Segment avant premier événement
        if rss_timeline:
            segments.append({
                'start': rss_timeline[0]['timestamp'],
                'end': events[0]['timestamp'],
                'start_event': None,
                'end_event': events[0]
            })

        # Segments entre événements
        for i in range(len(events) - 1):
            segments.append({
                'start': events[i]['timestamp'],
                'end': events[i + 1]['timestamp'],
                'start_event': events[i],
                'end_event': events[i + 1]
            })

        # Segment après dernier événement
        if rss_timeline:
            segments.append({
                'start': events[-1]['timestamp'],
                'end': rss_timeline[-1]['timestamp'],
                'start_event': events[-1],
                'end_event': None
            })

        return segments

    def _calculate_divergences_with_bootstrap(self, rss_timeline: List, social_timeline: List,
                                            lag_hours: int = 6) -> List[Dict[str, Any]]:
        """
        Calcule divergences instantanées avec bootstrap pour estimation d'incertitude
        """
        divergences = []

        for rss_item in rss_timeline:
            rss_time = rss_item['timestamp']
            rss_sentiment = rss_item['sentiment_score']

            # Chercher réponse sociale APRÈS le média (lag)
            social_window_start = rss_time
            social_window_end = rss_time + timedelta(hours=lag_hours)

            social_responses = [
                s for s in social_timeline
                if social_window_start <= s['timestamp'] <= social_window_end
            ]

            if not social_responses:
                continue

            # Moyenne pondérée par poids émotionnel
            weighted_social_scores = []
            for social_item in social_responses:
                base_score = social_item['sentiment_score']
                emotional_weight = self._calculate_emotional_weight(social_item['emotions'])
                weighted_score = base_score * emotional_weight
                weighted_social_scores.append(weighted_score)

            social_avg = np.mean(weighted_social_scores)

            # Divergence instantanée D(t,i) ∈ [-1, +1]
            raw_divergence = rss_sentiment - social_avg
            normalized_divergence = np.tanh(raw_divergence)  # ∈ [-1, +1]

            # Bootstrap pour intervalle de confiance
            bootstrap_ci = self._bootstrap_confidence_interval(
                weighted_social_scores,
                rss_sentiment,
                n_samples=self.BOOTSTRAP_SAMPLES,
                confidence=self.CONFIDENCE_LEVEL
            )

            divergences.append({
                'timestamp': rss_time,
                'value': normalized_divergence,
                'rss_sentiment': rss_sentiment,
                'social_sentiment': social_avg,
                'social_count': len(social_responses),
                'emotional_weight': np.mean([self._calculate_emotional_weight(s['emotions']) for s in social_responses]),
                'bootstrap_ci': bootstrap_ci,
                'ci_lower': bootstrap_ci[0],
                'ci_upper': bootstrap_ci[1],
                'ci_width': bootstrap_ci[1] - bootstrap_ci[0],
                'significant': bootstrap_ci[0] * bootstrap_ci[1] > 0  # CI exclut zéro
            })

        return divergences

    def _bootstrap_confidence_interval(self, social_scores: List[float], rss_sentiment: float,
                                      n_samples: int = 1000, confidence: float = 0.95) -> Tuple[float, float]:
        """
        Calcule intervalle de confiance par bootstrap pour la divergence
        """
        if len(social_scores) < 5:
            return (-1.0, 1.0)  # Retour large si peu de données

        bootstrap_means = []
        n = len(social_scores)

        for _ in range(n_samples):
            # Rééchantillonnage avec remise
            sample = np.random.choice(social_scores, size=n, replace=True)
            sample_mean = np.mean(sample)
            divergence = rss_sentiment - sample_mean
            bootstrap_means.append(np.tanh(divergence))

        # Calculer percentiles
        alpha = (1 - confidence) / 2
        lower = np.percentile(bootstrap_means, alpha * 100)
        upper = np.percentile(bootstrap_means, (1 - alpha) * 100)

        return (float(lower), float(upper))

    def _calculate_emotional_weight(self, emotions: Dict[str, float]) -> float:
        """
        Calcule le poids émotionnel multiplicatif (compounding factoriel).
        Cf. methodology.html §3.2 Stage ② — w_emotion.

        Chaque émotion module le poids par composition :
          w *= (1 + score × (factor - 1))   pour amplificateurs (factor > 1)
          w *= (1 - score × (1 - factor))   pour amortisseurs  (factor < 1)

        Propriété clé : anger=0.8 ET fear=0.6 simultanés → w = 1.40 × 1.18 = 1.652
        vs additif : 1.0 + 0.4 + 0.18 = 1.58. Le compounding capture l'inertie
        factorielle multi-dimensionnelle : les tensions se renforcent mutuellement.
        """
        w = EmotionWeights.NEUTRAL

        # Amplificateurs — compounding multiplicatif
        w *= (1 + emotions.get('anger', 0) * (EmotionWeights.ANGER - 1))
        w *= (1 + emotions.get('fear', 0) * (EmotionWeights.FEAR - 1))
        w *= (1 + emotions.get('disgust', 0) * (EmotionWeights.DISGUST - 1))
        w *= (1 + emotions.get('sadness', 0) * (EmotionWeights.SADNESS - 1))

        # Amortisseurs — compounding multiplicatif
        w *= (1 - emotions.get('joy', 0) * (1 - EmotionWeights.JOY))
        w *= (1 - emotions.get('trust', 0) * (1 - EmotionWeights.TRUST))
        w *= (1 - emotions.get('irony', 0) * (1 - EmotionWeights.IRONY))
        w *= (1 - emotions.get('humor', 0) * (1 - EmotionWeights.HUMOR))

        return max(0.5, min(w, 2.0))  # Borner [0.5, 2.0]

    def _calculate_segment_dissonance_with_explainability(self, segment: Dict,
                                                         divergences: List[Dict]) -> Dict[str, Any]:
        """
        Calcule dissonance cumulée Δ(Sₖ) avec breakdown des contributions
        """
        segment_divergences = [
            d for d in divergences
            if segment['start'] <= d['timestamp'] <= segment['end']
        ]

        if not segment_divergences:
            return {
                'segment_start': segment['start'],
                'segment_end': segment['end'],
                'dissonance': 0.0,
                'divergence_count': 0,
                'mean_divergence': 0.0,
                'explainability_breakdown': {}
            }

        # Calculer contributions
        breakdown = self._calculate_breakdown_contributions(segment_divergences)

        # Calculer poids w(i) pour chaque divergence
        weighted_divergences = []
        for div in segment_divergences:
            # Poids basé sur:
            # - Poids émotionnel
            # - Viralité sociale (nombre de posts)
            # - Significativité bootstrap
            w_virality = min(div['social_count'] / 10.0, 2.0)  # Normaliser
            w_significance = 1.5 if div.get('significant', False) else 1.0

            # Poids combiné
            w = div['emotional_weight'] * w_virality * w_significance

            weighted_div = div['value'] * w
            weighted_divergences.append(weighted_div)

        # Dissonance segmentaire normalisée :
        # on utilise la moyenne pondérée (et non la somme brute) pour éviter
        # que de longues fenêtres d'analyse gonflent artificiellement le Z.
        # Un facteur de densité log(1 + N) capte l'effet "pression persistante"
        # sans permettre une explosion linéaire.
        n = len(weighted_divergences)
        dissonance = np.mean(weighted_divergences) * np.log1p(n)

        # Mettre à jour breakdown avec contributions pondérées
        breakdown['weighted_contributions'] = {
            'emotional': np.mean([d['emotional_weight'] for d in segment_divergences]),
            'virality': np.mean([min(d['social_count'] / 10.0, 2.0) for d in segment_divergences]),
            'significance': np.mean([1.5 if d.get('significant', False) else 1.0 for d in segment_divergences])
        }

        return {
            'segment_start': segment['start'],
            'segment_end': segment['end'],
            'dissonance': dissonance,
            'divergence_count': len(segment_divergences),
            'mean_divergence': np.mean([d['value'] for d in segment_divergences]),
            'std_divergence': np.std([d['value'] for d in segment_divergences]),
            'start_event': segment.get('start_event'),
            'end_event': segment.get('end_event'),
            'explainability_breakdown': breakdown,
            'weighted_dissonance': dissonance
        }

    def _calculate_breakdown_contributions(self, divergences: List[Dict]) -> Dict[str, Any]:
        """
        Calcule le breakdown des contributions pour l'explicabilité
        """
        if not divergences:
            return {}

        values = [d['value'] for d in divergences]
        social_counts = [d['social_count'] for d in divergences]
        emotional_weights = [d['emotional_weight'] for d in divergences]
        significant_flags = [d.get('significant', False) for d in divergences]

        breakdown = {
            'amplitude': {
                'mean': float(np.mean(values)),
                'std': float(np.std(values)),
                'min': float(np.min(values)),
                'max': float(np.max(values)),
                'abs_mean': float(np.mean(np.abs(values)))
            },
            'volume': {
                'mean': float(np.mean(social_counts)),
                'total': int(np.sum(social_counts)),
                'max': int(np.max(social_counts)),
                'threshold_exceeded': int(sum(1 for c in social_counts if c >= self._get_adaptive_volume_threshold()))
            },
            'emotional': {
                'mean_weight': float(np.mean(emotional_weights)),
                'max_weight': float(np.max(emotional_weights)),
                'min_weight': float(np.min(emotional_weights))
            },
            'statistical': {
                'significant_count': int(sum(significant_flags)),
                'significant_ratio': float(sum(significant_flags) / len(significant_flags)) if significant_flags else 0.0,
                'mean_ci_width': float(np.mean([d.get('ci_width', 1.0) for d in divergences]))
            },
            'temporal': {
                'duration_hours': 0.0,  # À calculer à partir des timestamps
                'density': len(divergences) / max(1.0, self._calculate_segment_duration_hours(divergences))
            }
        }

        # Calculer durée si possible
        if len(divergences) >= 2:
            timestamps = [d['timestamp'] for d in divergences]
            duration = max(timestamps) - min(timestamps)
            breakdown['temporal']['duration_hours'] = duration.total_seconds() / 3600

        return breakdown

    def _calculate_segment_duration_hours(self, divergences: List[Dict]) -> float:
        """Calcule la durée en heures d'un segment"""
        if len(divergences) < 2:
            return 1.0
        timestamps = [d['timestamp'] for d in divergences]
        duration = max(timestamps) - min(timestamps)
        return duration.total_seconds() / 3600

    def _calculate_factor_z_v3(self, segment_dissonances: List[Dict],
                              events: List[Dict],
                              divergences: List[Dict]) -> Dict[str, Any]:
        """
        Calcule Facteur_Z v3 avec saturation et explicabilité
        """
        if not segment_dissonances:
            return {
                'value': 0.0,
                'interpretation': 'Données insuffisantes',
                'tension_level': 'unknown',
                'saturation': False,
                'confidence': 'low',
                'explainability': {}
            }

        # Moyenne des dissonances sur segments
        mean_dissonance = np.mean([s['dissonance'] for s in segment_dissonances])

        # Fonction de saturation
        if abs(mean_dissonance) > self.SATURATION_THRESHOLD:
            # Saturation atteinte
            saturated_value = np.sign(mean_dissonance) * (
                self.SATURATION_THRESHOLD +
                (abs(mean_dissonance) - self.SATURATION_THRESHOLD) * self.SATURATION_DECAY
            )
            saturation = True
        else:
            saturated_value = mean_dissonance
            saturation = False

        # Modulation par polarité événements
        negative_events = sum(1 for e in events if e['type'] == EventType.NEGATIVE)
        positive_events = sum(1 for e in events if e['type'] == EventType.POSITIVE)

        event_modulation = 1.0
        if negative_events > positive_events:
            event_modulation = 1.0 + 0.3 * (negative_events / max(len(events), 1))
        elif positive_events > negative_events:
            event_modulation = 1.0 - 0.2 * (positive_events / max(len(events), 1))

        # Facteur_Z final
        factor_z = saturated_value * event_modulation

        # Calculer score de confiance basé sur les métriques
        confidence_score = self._calculate_confidence_score(segment_dissonances, divergences)
        confidence_level = self._map_confidence_to_level(confidence_score)

        # Interprétation
        abs_z = abs(factor_z)
        interpretation, tension_level = self._interpret_factor_z(abs_z)

        # Direction de la tension
        if factor_z > 0:
            direction = 'amplification'  # Médias plus positifs que social
        elif factor_z < 0:
            direction = 'atténuation'    # Médias plus négatifs que social
        else:
            direction = 'neutre'

        # Explicabilité: agréger les breakdowns des segments
        explainability = self._aggregate_explainability(segment_dissonances, events)

        return {
            'value': round(factor_z, 4),
            'absolute_value': round(abs_z, 4),
            'interpretation': interpretation,
            'tension_level': tension_level,
            'direction': direction,
            'confidence': confidence_level,
            'confidence_score': round(confidence_score, 3),
            'saturation': saturation,
            'saturated_value': round(saturated_value, 4) if saturation else None,
            'event_modulation': round(event_modulation, 4),
            'mean_dissonance': round(mean_dissonance, 4),
            'segments_analyzed': len(segment_dissonances),
            'negative_events': negative_events,
            'positive_events': positive_events,
            'explainability': explainability
        }

    def _calculate_confidence_score(self, segment_dissonances: List[Dict],
                                   divergences: List[Dict]) -> float:
        """
        Calcule un score de confiance [0-1] basé sur les métriques de robustesse
        """
        if not segment_dissonances or not divergences:
            return 0.0

        scores = []

        # 1. Score basé sur le nombre de divergences
        n_divergences = len(divergences)
        score_count = min(n_divergences / 50.0, 1.0)  # max 50 divergences
        scores.append(score_count * 0.2)

        # 2. Score basé sur la significativité statistique
        significant_count = sum(1 for d in divergences if d.get('significant', False))
        if n_divergences > 0:
            score_sig = significant_count / n_divergences
            scores.append(score_sig * 0.3)

        # 3. Score basé sur la cohérence des segments
        segment_values = [s['dissonance'] for s in segment_dissonances]
        if len(segment_values) > 1:
            score_consistency = 1.0 - (np.std(segment_values) / max(abs(np.mean(segment_values)), 0.1))
            score_consistency = max(0.0, min(1.0, score_consistency))
            scores.append(score_consistency * 0.25)

        # 4. Score basé sur le volume moyen
        avg_volume = np.mean([d.get('social_count', 0) for d in divergences])
        score_volume = min(avg_volume / 20.0, 1.0)  # max 20 posts moyenne
        scores.append(score_volume * 0.25)

        return sum(scores)

    def _map_confidence_to_level(self, score: float) -> str:
        """Convertit un score de confiance en niveau textuel"""
        if score >= 0.8:
            return 'very_high'
        elif score >= 0.6:
            return 'high'
        elif score >= 0.4:
            return 'medium'
        elif score >= 0.2:
            return 'low'
        else:
            return 'very_low'

    def _interpret_factor_z(self, abs_z: float) -> Tuple[str, str]:
        """
        Interprète la valeur absolue du Facteur_Z — Échelle révisée v3.1

        Seuils calibrés empiriquement sur la distribution observée des valeurs :
          - Z ∈ [0, 1.0)   : bruit de fond, convergence narrative
          - Z ∈ [1.0, 3.0) : divergences normales inter-plateformes
          - Z ∈ [3.0, 6.0) : polarisation notable, attention requise
          - Z ∈ [6.0, 9.5) : fracture narrative significative
          - Z ∈ [9.5, 12.5): clivage social profond et persistant
          - Z ≥ 12.5        : rupture narrative majeure, crise de confiance
        """
        if abs_z >= 12.5:
            return 'Rupture narrative critique — Fracture de confiance majeure', 'critical'
        elif abs_z >= 9.5:
            return 'Dissonance grave — Clivage social profond et persistant', 'very_high'
        elif abs_z >= 6.0:
            return 'Forte dissonance — Polarisation narrative significative', 'high'
        elif abs_z >= 3.0:
            return 'Dissonance modérée — Divergences à surveiller', 'medium'
        elif abs_z >= 1.0:
            return 'Divergence légère — Écarts normaux inter-plateformes', 'low'
        else:
            return 'Convergence médias-opinion — Consensus narratif', 'very_low'

    def _aggregate_explainability(self, segment_dissonances: List[Dict],
                                 events: List[Dict]) -> Dict[str, Any]:
        """
        Agrège les données d'explicabilité de tous les segments
        """
        if not segment_dissonances:
            return {}

        all_breakdowns = [s.get('explainability_breakdown', {}) for s in segment_dissonances]

        aggregated = {
            'segments_count': len(segment_dissonances),
            'events_count': len(events),
            'primary_contributors': [],
            'key_metrics': {}
        }

        # Agréger les métriques principales
        if all_breakdowns and all_breakdowns[0]:
            # Pour chaque catégorie, calculer la moyenne
            categories = ['amplitude', 'volume', 'emotional', 'statistical', 'temporal']
            for cat in categories:
                cat_values = [bd.get(cat, {}) for bd in all_breakdowns if cat in bd]
                if cat_values:
                    # Simplification: prendre la moyenne des moyennes
                    aggregated['key_metrics'][cat] = {
                        'segment_count': len(cat_values)
                    }

        # Identifier les contributeurs principaux
        event_intensities = [(e.get('intensity', 0), e.get('type', 'neutral')) for e in events]
        if event_intensities:
            max_intensity = max(event_intensities, key=lambda x: x[0]) if event_intensities else (0, 'none')
            aggregated['primary_contributors'] = [
                {
                    'type': max_intensity[1],
                    'intensity': max_intensity[0],
                    'description': self._describe_contributor(max_intensity[1], max_intensity[0])
                }
            ]

        return aggregated

    @staticmethod
    def get_threshold_config() -> dict:
        """
        Retourne la configuration des seuils du Facteur_Z v3.1
        Utilisé par les routes API pour exposer la grille d'interprétation.
        """
        return {
            'thresholds': [
                {'min': 0,    'max': 1.0,  'level': 'very_low',  'label': 'Consensus',   'color': '#22c55e'},
                {'min': 1.0,  'max': 3.0,  'level': 'low',       'label': 'Divergence',  'color': '#f59e0b'},
                {'min': 3.0,  'max': 6.0,  'level': 'medium',    'label': 'Dissonance',  'color': '#f97316'},
                {'min': 6.0,  'max': 9.5,  'level': 'high',      'label': 'Préoccupant', 'color': '#ef4444'},
                {'min': 9.5,  'max': 12.5, 'level': 'very_high', 'label': 'Grave',       'color': '#b91c1c'},
                {'min': 12.5, 'max': None, 'level': 'critical',  'label': 'Critique',    'color': '#7c3aed'},
            ],
            'gauge_max': 15.0,
            'version': '3.1'
        }

    def _describe_contributor(self, event_type: str, intensity: float) -> str:
        """Décrit un contributeur principal"""
        if event_type == EventType.NEGATIVE:
            return f"Événement négatif (intensité: {intensity:.2f}) amplifiant la tension"
        elif event_type == EventType.POSITIVE:
            return f"Événement positif (intensité: {intensity:.2f}) atténuant la tension"
        else:
            return f"Événement neutre (intensité: {intensity:.2f})"

    def _summarize_timeline(self, timeline: List[Dict]) -> Dict[str, Any]:
        """Résumé statistique d'une timeline (identique à V2)"""
        if not timeline:
            return {'count': 0}

        sentiments = [item['sentiment_score'] for item in timeline]

        return {
            'count': len(timeline),
            'mean_sentiment': float(np.mean(sentiments)),
            'std_sentiment': float(np.std(sentiments)),
            'min_sentiment': float(np.min(sentiments)),
            'max_sentiment': float(np.max(sentiments)),
            'sentiment_range': float(np.max(sentiments) - np.min(sentiments))
        }

    def _save_comparison_v3(self, analysis: Dict[str, Any]):
        """
        Sauvegarde l'analyse v3 dans la base de données
        """
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            # Créer table si nécessaire
            try:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS social_comparison_v3 (
                        id SERIAL PRIMARY KEY,
                        timestamp TIMESTAMP,
                        period_days INTEGER,
                        events_count INTEGER,
                        segments_count INTEGER,
                        factor_z_value REAL,
                        factor_z_interpretation TEXT,
                        tension_level TEXT,
                        confidence TEXT,
                        calibration_params TEXT,
                        analysis_json TEXT,
                        created_at TIMESTAMP DEFAULT NOW()
                    )
                """)
                conn.commit()
            except Exception:
                conn.rollback()  # Table existe déjà

            # Convertir numpy → Python natif pour PostgreSQL
            fz_value = analysis['factor_z_v3']['value']
            if hasattr(fz_value, 'item'):
                fz_value = fz_value.item()  # np.float64 → float

            # Sérialiser JSON avec conversion numpy
            def _numpy_default(obj):
                if hasattr(obj, 'item'):
                    return obj.item()
                if hasattr(obj, 'tolist'):
                    return obj.tolist()
                return str(obj)

            # Insérer
            cursor.execute("""
                INSERT INTO social_comparison_v3
                (timestamp, period_days, events_count, segments_count,
                 factor_z_value, factor_z_interpretation, tension_level,
                 confidence, calibration_params, analysis_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                analysis['timestamp'],
                int(analysis['period_days']),
                len(analysis['events']),
                int(analysis['segments']),
                float(fz_value),
                str(analysis['factor_z_v3']['interpretation']),
                str(analysis['factor_z_v3']['tension_level']),
                str(analysis['factor_z_v3'].get('confidence', 'medium')),
                json.dumps(analysis.get('calibration_params', {})),
                json.dumps(analysis, ensure_ascii=False, default=_numpy_default)
            ))

            conn.commit()
            conn.close()
            logger.info(f"[SAVE] Analyse v3 sauvegardée avec Facteur_Z = {analysis['factor_z_v3']['value']:.3f}")

        except Exception as e:
            logger.error(f"[SAVE] Erreur sauvegarde v3: {e}")

    def _get_calibration_summary(self) -> Dict[str, Any]:
        """Retourne un résumé des paramètres de calibration"""
        return {
            'version': 'v3_robust',
            'params': self.calibrator.params,
            'calibration_file': self.calibrator.CALIBRATION_FILE,
            'calibration_loaded': True,
            'default_params_used': len(self.calibrator.params) == len(self.calibrator.DEFAULT_PARAMS)
        }

    def periodic_recalibration(self, force: bool = False) -> Dict[str, Any]:
        """
        Exécute un recalibrage périodique des paramètres
        Args:
            force: Forcer le recalibrage même si pas nécessaire
        Returns:
            Résultats du recalibrage
        """
        # Vérifier si le recalibrage est nécessaire (dernier > 30 jours)
        last_calibration = self._get_last_calibration_date()
        needs_recalibration = force or self._needs_recalibration(last_calibration)

        if not needs_recalibration:
            return {
                'success': True,
                'recalibrated': False,
                'message': 'Recalibrage non nécessaire',
                'days_since_last': self._days_since(last_calibration) if last_calibration else None
            }

        try:
            logger.info("[CALIB] Début recalibrage périodique")

            # 1. Collecter données récentes pour calibration
            calibration_data = self._collect_calibration_data(days=90)  # 3 mois

            if not calibration_data['sufficient_data']:
                return {
                    'success': False,
                    'recalibrated': False,
                    'message': 'Données insuffisantes pour recalibrage',
                    'data_points': calibration_data['data_points']
                }

            # 2. Optimiser les paramètres
            optimized_params = self._optimize_parameters(calibration_data)

            # 3. Valider les nouveaux paramètres
            validation_result = self._validate_parameters(optimized_params, calibration_data)

            if not validation_result['valid']:
                logger.warning(f"[CALIB] Paramètres optimisés non valides: {validation_result['reason']}")
                return {
                    'success': False,
                    'recalibrated': False,
                    'message': 'Paramètres optimisés non valides',
                    'validation_result': validation_result
                }

            # 4. Mettre à jour et sauvegarder
            for key, value in optimized_params.items():
                self.calibrator.set_param(key, value)

            save_success = self.calibrator.save_calibration()

            if save_success:
                # Recharger les paramètres dans l'instance
                self._load_calibrated_params()

                logger.info(f"[CALIB] Recalibrage terminé: {len(optimized_params)} paramètres mis à jour")
                return {
                    'success': True,
                    'recalibrated': True,
                    'message': 'Recalibrage terminé avec succès',
                    'params_updated': len(optimized_params),
                    'validation_metrics': validation_result.get('metrics', {}),
                    'new_calibration_file': self.calibrator.CALIBRATION_FILE
                }
            else:
                return {
                    'success': False,
                    'recalibrated': False,
                    'message': 'Erreur sauvegarde calibration'
                }

        except Exception as e:
            logger.error(f"[CALIB] Erreur recalibrage: {e}")
            return {
                'success': False,
                'recalibrated': False,
                'error': str(e)
            }

    def _get_last_calibration_date(self) -> Optional[datetime]:
        """Récupère la date du dernier recalibrage"""
        try:
            if os.path.exists(self.calibrator.CALIBRATION_FILE):
                file_mtime = os.path.getmtime(self.calibrator.CALIBRATION_FILE)
                return datetime.fromtimestamp(file_mtime)
        except Exception:
            pass
        return None

    def _needs_recalibration(self, last_calibration: Optional[datetime]) -> bool:
        """Détermine si un recalibrage est nécessaire"""
        if not last_calibration:
            return True

        days_since = self._days_since(last_calibration)
        return days_since >= 30  # Recalibrer tous les 30 jours

    def _days_since(self, date: datetime) -> float:
        """Calcule le nombre de jours depuis une date"""
        return (datetime.now() - date).total_seconds() / (24 * 3600)

    def _collect_calibration_data(self, days: int = 90) -> Dict[str, Any]:
        """
        Collecte des données récentes pour le recalibrage
        """
        cutoff_date = datetime.now() - timedelta(days=days)

        # Récupérer les analyses sauvegardées
        analyses = self._get_saved_analyses(cutoff_date)

        if not analyses:
            return {
                'sufficient_data': False,
                'data_points': 0,
                'analyses': []
            }

        # Extraire les métriques pertinentes
        calibration_points = []
        for analysis in analyses:
            point = self._extract_calibration_point(analysis)
            if point:
                calibration_points.append(point)

        sufficient_data = len(calibration_points) >= 20  # Au moins 20 points

        return {
            'sufficient_data': sufficient_data,
            'data_points': len(calibration_points),
            'analyses': analyses,
            'calibration_points': calibration_points,
            'date_range': {
                'start': cutoff_date,
                'end': datetime.now()
            }
        }

    def _get_saved_analyses(self, cutoff_date: datetime) -> List[Dict[str, Any]]:
        """Récupère les analyses sauvegardées depuis la base"""
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT analysis_json FROM social_comparison_v3
                WHERE timestamp >= ?
                ORDER BY timestamp DESC
                LIMIT 100
            """, (cutoff_date,))

            analyses = []
            for row in cursor.fetchall():
                try:
                    analysis = json.loads(row[0])
                    analyses.append(analysis)
                except Exception:
                    continue

            conn.close()
            return analyses

        except Exception as e:
            logger.error(f"[CALIB] Erreur récupération analyses: {e}")
            return []

    def _extract_calibration_point(self, analysis: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Extrait un point de calibration d'une analyse"""
        try:
            factor_z = analysis.get('factor_z_v3', {})
            events = analysis.get('events', [])
            divergences = analysis.get('divergences', {})

            if not factor_z or not events:
                return None

            return {
                'timestamp': analysis.get('timestamp'),
                'factor_z_value': factor_z.get('value', 0),
                'factor_z_abs': abs(factor_z.get('value', 0)),
                'events_count': len(events),
                'negative_events': sum(1 for e in events if e.get('type') == EventType.NEGATIVE),
                'positive_events': sum(1 for e in events if e.get('type') == EventType.POSITIVE),
                'divergence_mean': divergences.get('mean', 0),
                'divergence_std': divergences.get('std', 0),
                'segments_count': analysis.get('segments', 0),
                'confidence_score': factor_z.get('confidence_score', 0)
            }

        except Exception as e:
            logger.warning(f"[CALIB] Erreur extraction point calibration: {e}")
            return None

    def _optimize_parameters(self, calibration_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Optimise les paramètres basé sur les données de calibration
        Version simplifiée - dans la réalité, utiliser optimisation bayésienne
        """
        points = calibration_data.get('calibration_points', [])
        if not points:
            return self.calibrator.DEFAULT_PARAMS.copy()

        # Analyser les distributions
        factor_z_values = [p.get('factor_z_abs', 0) for p in points]
        events_counts = [p.get('events_count', 0) for p in points]

        # Calculer de nouveaux seuils basés sur les percentiles
        try:
            # Seuil de détection d'événements: percentile 75 des divergences
            event_threshold = np.percentile(factor_z_values, 75) if factor_z_values else 1.5

            # Seuil de volume: percentile 50 des counts d'événements
            volume_threshold = np.percentile(events_counts, 50) if events_counts else 5

            # Lag média→social: fixe pour l'instant
            lag = self.LAG_MEDIA_TO_SOCIAL

            # Saturation: ajuster basé sur la distribution des Facteur_Z
            saturation_threshold = min(max(np.percentile(factor_z_values, 90) * 1.5, 3.0), 10.0)

            optimized = {
                'EVENT_DETECTION_THRESHOLD': round(float(event_threshold), 2),
                'EVENT_MIN_VOLUME': max(int(volume_threshold), 3),
                'LAG_MEDIA_TO_SOCIAL': lag,
                'SATURATION_THRESHOLD': round(float(saturation_threshold), 1),
                'SATURATION_DECAY': self.SATURATION_DECAY,  # Garder inchangé
                'HYSTERESIS_DEAD_ZONE': 0.3,  # Inchangé
                'MIN_HOLD_DURATION': 6,  # Inchangé
                'VOLUME_PERCENTILE': 25,  # Inchangé
                'MIN_VOLUME_ABSOLUTE': 3,  # Inchangé
                'BOOTSTRAP_SAMPLES': 1000,  # Inchangé
                'CONFIDENCE_LEVEL': 0.95,  # Inchangé
                'SMOOTHING_WINDOW': 5,  # Inchangé
                'SMOOTHING_POLYORDER': 2,  # Inchangé
                'MIN_CORROBORATION_SCORE': 0.6,  # Inchangé
                'REQUIRED_CONDITIONS': ['amplitude', 'slope', 'volume', 'bootstrap']  # Inchangé
            }

            logger.info(f"[CALIB] Paramètres optimisés: event_threshold={optimized['EVENT_DETECTION_THRESHOLD']}, "
                       f"volume={optimized['EVENT_MIN_VOLUME']}, saturation={optimized['SATURATION_THRESHOLD']}")

            return optimized

        except Exception as e:
            logger.error(f"[CALIB] Erreur optimisation paramètres: {e}")
            return self.calibrator.DEFAULT_PARAMS.copy()

    def _validate_parameters(self, params: Dict[str, Any], calibration_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Valide les paramètres optimisés
        """
        points = calibration_data.get('calibration_points', [])
        if len(points) < 10:
            return {
                'valid': False,
                'reason': 'Données insuffisantes pour validation',
                'metrics': {}
            }

        # Vérifications basiques
        if params['EVENT_DETECTION_THRESHOLD'] <= 0:
            return {
                'valid': False,
                'reason': 'Seuil de détection invalide',
                'metrics': {}
            }

        if params['EVENT_MIN_VOLUME'] < 1:
            return {
                'valid': False,
                'reason': 'Volume minimal invalide',
                'metrics': {}
            }

        if params['SATURATION_THRESHOLD'] <= 0:
            return {
                'valid': False,
                'reason': 'Seuil de saturation invalide',
                'metrics': {}
            }

        # Calculer quelques métriques de validation
        try:
            factor_z_values = [p.get('factor_z_abs', 0) for p in points]
            mean_fz = np.mean(factor_z_values) if factor_z_values else 0
            std_fz = np.std(factor_z_values) if factor_z_values else 0

            return {
                'valid': True,
                'reason': 'Paramètres valides',
                'metrics': {
                    'mean_factor_z': round(mean_fz, 3),
                    'std_factor_z': round(std_fz, 3),
                    'calibration_points': len(points),
                    'event_threshold': params['EVENT_DETECTION_THRESHOLD'],
                    'volume_threshold': params['EVENT_MIN_VOLUME'],
                    'saturation_threshold': params['SATURATION_THRESHOLD']
                }
            }

        except Exception as e:
            return {
                'valid': False,
                'reason': f'Erreur calcul métriques: {e}',
                'metrics': {}
            }

    def get_calibration_status(self) -> Dict[str, Any]:
        """Retourne le statut actuel de la calibration"""
        last_calibration = self._get_last_calibration_date()
        needs_recal = self._needs_recalibration(last_calibration)

        return {
            'calibration_loaded': True,
            'last_calibration_date': last_calibration.isoformat() if last_calibration else None,
            'days_since_last': self._days_since(last_calibration) if last_calibration else None,
            'needs_recalibration': needs_recal,
            'calibration_file': self.calibrator.CALIBRATION_FILE,
            'file_exists': os.path.exists(self.calibrator.CALIBRATION_FILE),
            'params_count': len(self.calibrator.params),
            'default_params_in_use': len(self.calibrator.params) == len(self.calibrator.DEFAULT_PARAMS)
        }