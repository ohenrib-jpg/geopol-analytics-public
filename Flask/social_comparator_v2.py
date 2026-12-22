# Flask/social_comparator_v2.py
"""
Module de comparaison des sentiments RSS vs Réseaux Sociaux - VERSION 2.0
Implémente le Facteur_Z académique avec segmentation événementielle

Théorie:
- La tension sociale résulte de la DISSONANCE entre doxa médiatique et inconscient populaire
- Facteur_Z = indice synthétique de pression latente, modulé par contexte événementiel
- Raffinements: asymétrie temporelle, poids émotionnel, saturation

Formule:
    D(t,i) = divergence instantanée ∈ [-1, +1]
    Δ(Sₖ) = dissonance cumulée sur segment événementiel
    Facteur_Z = g(Δ, polarité événements, émotions, saturation)
"""

import logging
import numpy as np
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from collections import deque
from database import DatabaseManager

logger = logging.getLogger(__name__)


class EventType:
    """Types d'événements clivants"""
    NEGATIVE = 'negative'  # Amplificateur de tension
    POSITIVE = 'positive'  # Amortisseur de tension
    NEUTRAL = 'neutral'


class EmotionWeights:
    """Poids émotionnels pour pondération de divergence"""
    # Amplificateurs (augmentent la tension)
    ANGER = 1.5
    FEAR = 1.4
    DISGUST = 1.3

    # Amortisseurs (réduisent la tension)
    IRONY = 0.7
    HUMOR = 0.6
    JOY = 0.8

    # Neutres
    NEUTRAL = 1.0
    SADNESS = 1.1


class SocialComparatorV2:
    """
    Comparateur de sentiments avec Facteur_Z académique amélioré
    """

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager

        # Configuration temporelle
        self.LAG_MEDIA_TO_SOCIAL = 6  # heures (asymétrie temporelle)
        self.SEGMENT_MIN_DURATION = 24  # heures minimum par segment

        # Configuration saturation
        self.SATURATION_THRESHOLD = 5.0  # Seuil de saturation de divergence cumulée
        self.SATURATION_DECAY = 0.85  # Décroissance après saturation

        # Historique pour analyse temporelle
        self.divergence_history = deque(maxlen=100)  # 100 dernières divergences

    def compare_rss_vs_social(self, days: int = 7) -> Dict[str, Any]:
        """
        Compare avec analyse événementielle et calcul Facteur_Z amélioré

        Args:
            days: Fenêtre temporelle d'analyse

        Returns:
            Dict avec résultat complet incluant Facteur_Z v2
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

            # 2. Détecter les événements clivants
            events = self._detect_clivant_events(rss_timeline, social_timeline)
            logger.info(f"[TARGET] Événements clivants détectés: {len(events)}")

            # 3. Segmenter par événements
            segments = self._segment_by_events(rss_timeline, social_timeline, events)
            logger.info(f"📐 Segments créés: {len(segments)}")

            # 4. Calculer divergences instantanées avec asymétrie
            divergences = self._calculate_divergences_with_lag(
                rss_timeline,
                social_timeline,
                lag_hours=self.LAG_MEDIA_TO_SOCIAL
            )

            # 5. Calculer dissonances cumulées par segment
            segment_dissonances = []
            for segment in segments:
                dissonance = self._calculate_segment_dissonance(
                    segment,
                    divergences
                )
                segment_dissonances.append(dissonance)

            # 6. Calculer Facteur_Z final
            factor_z_result = self._calculate_factor_z_v2(
                segment_dissonances,
                events,
                divergences
            )

            # 7. Générer analyse détaillée
            analysis = {
                'timestamp': datetime.now(),
                'period_days': days,
                'events': events,
                'segments': len(segments),
                'divergences': {
                    'count': len(divergences),
                    'mean': np.mean([d['value'] for d in divergences]) if divergences else 0,
                    'std': np.std([d['value'] for d in divergences]) if divergences else 0
                },
                'factor_z_v2': factor_z_result,
                'rss_summary': self._summarize_timeline(rss_timeline),
                'social_summary': self._summarize_timeline(social_timeline)
            }

            # Sauvegarder
            self._save_comparison_v2(analysis)

            logger.info(f"[OK] Facteur_Z v2 = {factor_z_result['value']:.3f} ({factor_z_result['interpretation']})")

            return {
                'success': True,
                'analysis': analysis,
                'summary': {
                    'factor_z': factor_z_result['value'],
                    'interpretation': factor_z_result['interpretation'],
                    'tension_level': factor_z_result['tension_level'],
                    'events_count': len(events),
                    'segments_count': len(segments)
                }
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur compare_rss_vs_social v2: {e}")
            import traceback
            traceback.print_exc()
            return {
                'success': False,
                'error': str(e)
            }

    def _get_temporal_data(self, source_type: str, cutoff_date: datetime) -> List[Dict[str, Any]]:
        """
        Récupère les données avec horodatage pour analyse temporelle

        Returns:
            Liste de {timestamp, sentiment_score, content, emotions}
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
            ORDER BY pub_date ASC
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
        return timeline

    def _detect_emotions(self, text: str) -> Dict[str, float]:
        """
        Détection émotionnelle basique par mots-clés
        (Version simplifiée - à améliorer avec NLP si besoin)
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

    def _detect_clivant_events(self, rss_timeline: List, social_timeline: List) -> List[Dict[str, Any]]:
        """
        Détecte les événements clivants (pics de divergence ou changements brusques)

        Returns:
            Liste d'événements avec {timestamp, type, intensity}
        """
        events = []

        # Calculer divergence sur fenêtre glissante
        window_hours = 3
        for i in range(len(rss_timeline)):
            rss_item = rss_timeline[i]
            timestamp = rss_item['timestamp']

            # Trouver items sociaux dans la fenêtre
            window_start = timestamp - timedelta(hours=window_hours)
            window_end = timestamp + timedelta(hours=window_hours)

            social_in_window = [
                s for s in social_timeline
                if window_start <= s['timestamp'] <= window_end
            ]

            if not social_in_window:
                continue

            # Calculer divergence moyenne dans fenêtre
            rss_avg = rss_item['sentiment_score']
            social_avg = np.mean([s['sentiment_score'] for s in social_in_window])

            divergence = abs(rss_avg - social_avg)

            # Détecter pic (événement clivant)
            if divergence > 1.5:  # Seuil de détection
                # Déterminer type selon sentiment dominant
                if rss_avg < -0.5 or social_avg < -0.5:
                    event_type = EventType.NEGATIVE
                elif rss_avg > 0.5 and social_avg > 0.5:
                    event_type = EventType.POSITIVE
                else:
                    event_type = EventType.NEUTRAL

                events.append({
                    'timestamp': timestamp,
                    'type': event_type,
                    'intensity': divergence,
                    'rss_sentiment': rss_avg,
                    'social_sentiment': social_avg
                })

        # Fusionner événements proches (< 6h)
        merged_events = []
        for event in events:
            if not merged_events or \
               (event['timestamp'] - merged_events[-1]['timestamp']).total_seconds() > 6 * 3600:
                merged_events.append(event)
            else:
                # Fusionner avec le précédent (garder le plus intense)
                if event['intensity'] > merged_events[-1]['intensity']:
                    merged_events[-1] = event

        return merged_events

    def _segment_by_events(self, rss_timeline: List, social_timeline: List,
                          events: List[Dict]) -> List[Dict[str, Any]]:
        """
        Crée des segments temporels bornés par les événements clivants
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

    def _calculate_divergences_with_lag(self, rss_timeline: List, social_timeline: List,
                                       lag_hours: int = 6) -> List[Dict[str, Any]]:
        """
        Calcule divergences instantanées D(t,i) avec asymétrie temporelle

        Asymétrie: les réseaux sociaux RÉAGISSENT aux médias avec un lag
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

                # Calculer poids émotionnel
                emotional_weight = self._calculate_emotional_weight(social_item['emotions'])

                weighted_score = base_score * emotional_weight
                weighted_social_scores.append(weighted_score)

            social_avg = np.mean(weighted_social_scores)

            # Divergence instantanée D(t,i) ∈ [-1, +1]
            # Normalisée par tanh pour borner
            raw_divergence = rss_sentiment - social_avg
            normalized_divergence = np.tanh(raw_divergence)  # ∈ [-1, +1]

            divergences.append({
                'timestamp': rss_time,
                'value': normalized_divergence,
                'rss_sentiment': rss_sentiment,
                'social_sentiment': social_avg,
                'social_count': len(social_responses),
                'emotional_weight': np.mean([self._calculate_emotional_weight(s['emotions']) for s in social_responses])
            })

        return divergences

    def _calculate_emotional_weight(self, emotions: Dict[str, float]) -> float:
        """
        Calcule le poids émotionnel pour pondération de divergence

        Amplificateurs: colère, peur → poids > 1
        Amortisseurs: ironie, humour → poids < 1
        """
        weight = EmotionWeights.NEUTRAL

        # Amplificateurs
        weight += emotions.get('anger', 0) * (EmotionWeights.ANGER - 1)
        weight += emotions.get('fear', 0) * (EmotionWeights.FEAR - 1)
        weight += emotions.get('disgust', 0) * (EmotionWeights.DISGUST - 1)

        # Amortisseurs
        weight -= emotions.get('irony', 0) * (1 - EmotionWeights.IRONY)
        weight -= emotions.get('joy', 0) * (1 - EmotionWeights.JOY)

        # Légère amplification pour tristesse
        weight += emotions.get('sadness', 0) * (EmotionWeights.SADNESS - 1)

        return max(0.5, min(weight, 2.0))  # Borner [0.5, 2.0]

    def _calculate_segment_dissonance(self, segment: Dict, divergences: List[Dict]) -> Dict[str, Any]:
        """
        Calcule dissonance cumulée Δ(Sₖ) pour un segment

        Δ(Sₖ) = Σ D(t,i) × w(i)
        où w(i) intègre répétition médiatique, viralité sociale, persistance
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
                'mean_divergence': 0.0
            }

        # Calculer poids w(i) pour chaque divergence
        weighted_divergences = []
        for div in segment_divergences:
            # Poids basé sur:
            # - Poids émotionnel (déjà intégré dans divergence)
            # - Viralité sociale (nombre de posts)
            w_virality = min(div['social_count'] / 10.0, 2.0)  # Normaliser

            # Poids combiné
            w = div['emotional_weight'] * w_virality

            weighted_div = div['value'] * w
            weighted_divergences.append(weighted_div)

        # Dissonance cumulée
        dissonance = np.sum(weighted_divergences)

        return {
            'segment_start': segment['start'],
            'segment_end': segment['end'],
            'dissonance': dissonance,
            'divergence_count': len(segment_divergences),
            'mean_divergence': np.mean([d['value'] for d in segment_divergences]),
            'std_divergence': np.std([d['value'] for d in segment_divergences]),
            'start_event': segment.get('start_event'),
            'end_event': segment.get('end_event')
        }

    def _calculate_factor_z_v2(self, segment_dissonances: List[Dict],
                               events: List[Dict],
                               divergences: List[Dict]) -> Dict[str, Any]:
        """
        Calcule Facteur_Z v2 avec saturation

        Facteur_Z = g(Δ, polarité événements, saturation)
        """
        if not segment_dissonances:
            return {
                'value': 0.0,
                'interpretation': 'Données insuffisantes',
                'tension_level': 'unknown',
                'saturation': False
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

        # Interprétation
        abs_z = abs(factor_z)
        if abs_z > 3.0:
            interpretation = 'Dissonance critique - Risque de rupture sociale'
            tension_level = 'critical'
        elif abs_z > 2.0:
            interpretation = 'Dissonance majeure - Forte polarisation'
            tension_level = 'high'
        elif abs_z > 1.0:
            interpretation = 'Dissonance modérée - Divergence notable'
            tension_level = 'medium'
        elif abs_z > 0.3:
            interpretation = 'Légère dissonance - Écarts normaux'
            tension_level = 'low'
        else:
            interpretation = 'Convergence médias-public - Consensus'
            tension_level = 'very_low'

        # Direction de la tension
        if factor_z > 0:
            direction = 'amplification'  # Médias plus positifs que social
        elif factor_z < 0:
            direction = 'atténuation'    # Médias plus négatifs que social
        else:
            direction = 'neutre'

        return {
            'value': round(factor_z, 4),
            'absolute_value': round(abs_z, 4),
            'interpretation': interpretation,
            'tension_level': tension_level,
            'direction': direction,
            'saturation': saturation,
            'saturated_value': round(saturated_value, 4) if saturation else None,
            'event_modulation': round(event_modulation, 4),
            'mean_dissonance': round(mean_dissonance, 4),
            'segments_analyzed': len(segment_dissonances),
            'negative_events': negative_events,
            'positive_events': positive_events
        }

    def _summarize_timeline(self, timeline: List[Dict]) -> Dict[str, Any]:
        """Résumé statistique d'une timeline"""
        if not timeline:
            return {'count': 0}

        sentiments = [item['sentiment_score'] for item in timeline]

        return {
            'count': len(timeline),
            'mean_sentiment': round(np.mean(sentiments), 4),
            'std_sentiment': round(np.std(sentiments), 4),
            'min_sentiment': round(np.min(sentiments), 4),
            'max_sentiment': round(np.max(sentiments), 4),
            'start': timeline[0]['timestamp'],
            'end': timeline[-1]['timestamp']
        }

    def _save_comparison_v2(self, analysis: Dict[str, Any]):
        """Sauvegarde analyse complète"""
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sentiment_comparisons_v2 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp DATETIME,
                    period_days INTEGER,
                    events_count INTEGER,
                    segments_count INTEGER,
                    factor_z_value REAL,
                    factor_z_interpretation TEXT,
                    tension_level TEXT,
                    direction TEXT,
                    saturation BOOLEAN,
                    mean_dissonance REAL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            fz = analysis['factor_z_v2']

            cursor.execute("""
                INSERT INTO sentiment_comparisons_v2
                (timestamp, period_days, events_count, segments_count, factor_z_value,
                 factor_z_interpretation, tension_level, direction, saturation, mean_dissonance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                analysis['timestamp'],
                analysis['period_days'],
                len(analysis['events']),
                analysis['segments'],
                fz['value'],
                fz['interpretation'],
                fz['tension_level'],
                fz['direction'],
                fz['saturation'],
                fz['mean_dissonance']
            ))

            conn.commit()
            logger.debug("💾 Comparison v2 saved")

        except Exception as e:
            logger.error(f"Error saving comparison v2: {e}")
            conn.rollback()
        finally:
            conn.close()


# Export
__all__ = ['SocialComparatorV2', 'EventType', 'EmotionWeights']
