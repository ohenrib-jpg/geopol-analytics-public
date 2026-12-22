"""
cross_analyzer.py — DS_Agent / EMMA Intelligence Platform

Analyse croisée des articles RAG et des indicateurs quantitatifs pour détecter:
- Suraccentuation médiatique (media_overweight)
- Sous‑couverture (undercovered)
- Divergence tendancielle (divergence)
- Corroboration (corroboration)

Usage:
    from cross_analyzer import CrossAnalyzer
    analyzer = CrossAnalyzer()
    insights = analyzer.analyze(rag_chunks, indicators_snapshot)
    for insight in insights:
        print(f"{insight.type} ({insight.confidence:.2f}): {insight.description}")
"""

import time
import logging
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from datetime import datetime
from collections import Counter
import re

logger = logging.getLogger(__name__)

INSIGHT_TYPES = ('media_overweight', 'undercovered', 'divergence', 'corroboration')
MATERIALS = ('lithium', 'cobalt', 'nickel', 'cuivre', 'terres')


def _measure(values: Any, key: str) -> Optional[float]:
    """Nombre mesuré sous `key`, ou None : une clé absente, None, un booléen, un texte ou NaN n'est pas une mesure.
    Aucun repli chiffré n'entre dans un critère (REGLES_DU_PROJET.md, Vérité des données 1 et 3 ; décision Q11 du 08/12/2026)."""
    if not isinstance(values, dict):
        return None
    v = values.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return None
    return float(v)


def _all_of(criteria: Dict[str, Optional[bool]]) -> Optional[bool]:
    """ET à trois valeurs : faux dès qu'un critère mesuré est faux, inconnu (None) si un critère manque, vrai sinon."""
    values = list(criteria.values())
    if any(v is False for v in values):
        return False
    if any(v is None for v in values):
        return None
    return True


def _any_of(criteria: Dict[str, Optional[bool]]) -> Optional[bool]:
    """OU à trois valeurs : vrai dès qu'un critère mesuré est vrai, inconnu (None) si un critère manque, faux sinon."""
    values = list(criteria.values())
    if any(v is True for v in values):
        return True
    if any(v is None for v in values):
        return None
    return False

# ============== DATA CLASSES ==============

@dataclass
class Insight:
    """Représente un insight détecté par l'analyse croisée."""
    type: str  # "media_overweight", "undercovered", "divergence", "corroboration"
    topic: str  # Sujetprincipal (ex: "Ukraine", "Lithium", "République Centrafricaine")
    confidence: float  # Score de confiance entre 0.0 et 1.0
    description: str  # Explication en une phrase
    rag_excerpts: List[str] = field(default_factory=list)  # Extraits d'articles RAG (snippets)
    indicator_values: Dict[str, Any] = field(default_factory=dict)  # Indicateurs utilisés
    timestamp: float = field(default_factory=time.time)  # Timestamp de détection

    def to_dict(self) -> Dict[str, Any]:
        """Sérialise l'insight en dictionnaire pour stockage/affichage."""
        return {
            'type': self.type,
            'topic': self.topic,
            'confidence': round(self.confidence, 3),
            'description': self.description,
            'rag_excerpts': self.rag_excerpts[:3],  # Limite à 3 extraits pour la DB
            'indicator_values': self.indicator_values,
            'timestamp': self.timestamp,
            'created_at': datetime.fromtimestamp(self.timestamp).isoformat()
        }


# ============== ANALYZER CLASS ==============

class CrossAnalyzer:
    """
    Moteur d'analyse croisée RAG + indicateurs.

    Détecte des patterns de dissonance ou de convergence entre la couverture médiatique
    (articles RAG) et les données quantitatives (indicateurs EMMA).
    """

    def __init__(
        self,
        media_overweight_threshold: float = 0.65,
        undercovered_threshold: float = 0.75,
        divergence_threshold: float = 0.60,
        corroboration_threshold: float = 0.80,
        min_rag_articles: int = 5,
        max_rag_articles: int = 100
    ):
        """
        Initialise l'analyseur avec des seuils configurables.

        Args:
            media_overweight_threshold: Confiance minimale pour suraccentuation (défaut: 0.65)
            undercovered_threshold: Confiance minimale pour sous‑couverture (défaut: 0.75)
            divergence_threshold: Confiance minimale pour divergence (défaut: 0.60)
            corroboration_threshold: Confiance minimale pour corroboration (défaut: 0.80)
            min_rag_articles: Nombre min d'articles RAG pour considérer un sujet (défaut: 5)
            max_rag_articles: Nombre max d'articles RAG (évite suraccentuation farfelue)
        """
        self.thresholds = {
            'media_overweight': media_overweight_threshold,
            'undercovered': undercovered_threshold,
            'divergence': divergence_threshold,
            'corroboration': corroboration_threshold
        }
        self.min_rag_articles = min_rag_articles
        self.max_rag_articles = max_rag_articles

        # Statistiques de détection (pour monitoring)
        self.stats = {
            'total_runs': 0,
            'insights_found': 0,
            'by_type': Counter()
        }
        self._reset_coverage()

        logger.info(
            "[CrossAnalyzer] Initialisé avec seuils: media_over=%.2f, under=%.2f, div=%.2f, corr=%.2f",
            media_overweight_threshold, undercovered_threshold, divergence_threshold, corroboration_threshold
        )

    # ============== PUBLIC API ==============

    def analyze(
        self,
        rag_chunks: List[Dict[str, Any]],
        indicators_snapshot: Dict[str, Any]
    ) -> List[Insight]:
        """
        Analyse croisée complète.

        Args:
            rag_chunks: Liste de chunks RAG (format DocArray ou dict standard)
                Chaque chunk doit contenir au moins 'text' et éventuellement 'domain', 'score'.
            indicators_snapshot: Snapshot complet d'indicateurs (retourné par IndicatorsClient.get_all())
                Doit contenir les clés: 'economic', 'geopolitical', 'social', 'flux', 'thematic'.

        Returns:
            Liste d'Insights triés par confiance décroissante.
        """
        start_time = time.time()
        self.stats['total_runs'] += 1
        self._reset_coverage()

        insights = []

        # 1. Extraire les sujets principaux depuis RAG
        topics = self._extract_topics_from_rag(rag_chunks)

        if not topics:
            logger.info("[CrossAnalyzer] Aucun sujet détecté dans les chunks RAG")
            return []

        logger.debug("[CrossAnalyzer] Sujets détectés: %s", list(topics.keys())[:5])

        # 2. Pour chaque sujet, évaluer les 4 patterns
        for topic, topic_data in topics.items():
            if topic_data['count'] < self.min_rag_articles:
                continue  # Trop peu d'articles, ignore
            self.last_coverage['topics'] += 1

            # Récupérer les indicateurs liés à ce sujet
            related_indicators = self._extract_indicators_for_topic(topic, indicators_snapshot)

            # Détecter chaque pattern
            detections = [
                self._detect_media_overweight(topic, topic_data, related_indicators),
                self._detect_undercovered(topic, topic_data, related_indicators),
                self._detect_divergence(topic, topic_data, related_indicators),
                self._detect_corroboration(topic, topic_data, related_indicators)
            ]

            # Filtrer par seuil de confiance
            for insight in detections:
                if insight and insight.confidence >= self._get_threshold(insight.type):
                    insights.append(insight)
                    self.stats['insights_found'] += 1
                    self.stats['by_type'][insight.type] += 1

        # Trier par confiance décroissante
        insights.sort(key=lambda x: x.confidence, reverse=True)

        elapsed = time.time() - start_time
        logger.info(
            "[CrossAnalyzer] Analyse terminée en %.2fs — %d insights détectés (%d topics analysés)",
            elapsed, len(insights), len(topics)
        )

        return insights

    # ============== DETECTION PATTERNS ==============
    #
    # Un critère sans mesure est inconnu : il ne vaut ni « stable » ni « faible », et un insight n'est émis que si ses
    # critères mesurés suffisent à l'établir (décision Q11 de l'auteur, 08/12/2026). Chaque détecteur consigne son
    # issue pour le sujet dans `last_coverage` : évalué (vrai ou faux) ou non évaluable, avec les indicateurs manquants.
    # Les chiffres géopolitiques du snapshot sont mondiaux (voir _extract_indicators_for_topic) : ils peuvent établir
    # qu'une valeur est faible pour un sujet, jamais qu'elle y est élevée ni qu'elle y varie (règle 8).

    def _reset_coverage(self):
        """Bilan de la dernière analyse : sujets examinés, et pour chaque détecteur ce qu'il a pu évaluer."""
        self.last_coverage = {
            'topics': 0,
            'min_articles': self.min_rag_articles,
            'detectors': {t: {'evaluated': 0, 'not_evaluable': 0, 'missing': []} for t in INSIGHT_TYPES},
        }

    def _note(self, insight_type: str, outcome: Optional[bool], missing=()) -> Optional[bool]:
        """Consigne l'issue d'un détecteur pour un sujet et la rend : None = non évaluable (indicateurs `missing`)."""
        entry = self.last_coverage['detectors'][insight_type]
        if outcome is None:
            entry['not_evaluable'] += 1
            for name in missing:
                if name not in entry['missing']:
                    entry['missing'].append(name)
        else:
            entry['evaluated'] += 1
        return outcome

    def _detect_media_overweight(
        self,
        topic: str,
        topic_data: Dict[str, Any],
        indicators: Dict[str, Any]
    ) -> Optional[Insight]:
        """
        Détecte une suraccentuation médiatique:
        - Beaucoup d'articles RAG sur le sujet
        - Événements conflictuels stables pour ce sujet (variation < 10 %)
        - Activité thermique et décès faibles

        La stabilité des événements doit être mesurée pour le sujet ; l'activité thermique et les décès peuvent se lire
        sur un total mondial, qui borne par au-dessus la part du sujet. Un critère sans mesure : pas d'insight.
        """
        rag_count = topic_data['count']

        # Pas assez d'articles : le sujet n'est pas suraccentué (critère mesuré, faux)
        if rag_count < 15:
            self._note('media_overweight', False)
            return None

        conflict_change = _measure(indicators, 'conflict_events_change')   # variation en %, propre au sujet
        thermal_total = _measure(indicators, 'thermal_total_global')
        deaths_day = _measure(indicators, 'deaths_day_global')
        values = {'conflict_events_change': conflict_change, 'thermal_total_global': thermal_total,
                  'deaths_day_global': deaths_day}
        criteria = {
            'conflict_events_change': None if conflict_change is None else abs(conflict_change) < 10,
            'thermal_total_global': None if thermal_total is None else thermal_total < 5000,
            'deaths_day_global': None if deaths_day is None else deaths_day < 10,
        }
        missing = [k for k, v in values.items() if v is None]
        if not self._note('media_overweight', _all_of(criteria), missing):
            return None

        # Plus rag_count est élevé, plus la confiance augmente (plafond 0.95)
        confidence = min(0.5 + (rag_count / 100), 0.95)
        description = (
            f"{rag_count} articles médiatiques mais indicateurs géopolitiques stables "
            f"(événements {conflict_change:+.1f} %, détections thermiques {thermal_total:.0f} dans le monde, "
            f"décès sur 24 h {deaths_day:.0f} dans le monde). Risque de biais médiatique / suraccentuation."
        )
        return Insight(
            type='media_overweight',
            topic=topic,
            confidence=confidence,
            description=description,
            rag_excerpts=topic_data['samples'][:3],
            indicator_values={'rag_count': rag_count, 'conflict_change_pct': conflict_change,
                              'thermal_total_global': thermal_total, 'deaths_day_global': deaths_day}
        )

    def _detect_undercovered(
        self,
        topic: str,
        topic_data: Dict[str, Any],
        indicators: Dict[str, Any]
    ) -> Optional[Insight]:
        """
        Détecte une sous‑couverture médiatique:
        - Tension propre au sujet : détections thermiques nombreuses et en hausse, ou événements conflictuels nombreux
        - Peu d'articles RAG sur le sujet

        Un total mondial ne dit pas qu'un sujet est sous tension : seuls des chiffres propres au sujet comptent.
        """
        rag_count = topic_data['count']

        # Trop d'articles : pas une sous‑couverture (critère mesuré, faux)
        if rag_count > 10:
            self._note('undercovered', False)
            return None

        thermal_total = _measure(indicators, 'thermal_total')      # propre au sujet
        thermal_change = _measure(indicators, 'thermal_change')    # propre au sujet, en %
        conflict_events = _measure(indicators, 'conflict_events')  # propre au sujet
        values = {'thermal_total': thermal_total, 'thermal_change': thermal_change,
                  'conflict_events': conflict_events}
        hot_thermal = _all_of({
            'thermal_total': None if thermal_total is None else thermal_total > 1000,
            'thermal_change': None if thermal_change is None else thermal_change > 20,
        })
        spike_events = None if conflict_events is None else conflict_events > 20
        missing = [k for k, v in values.items() if v is None]
        if not self._note('undercovered', _any_of({'thermal': hot_thermal, 'conflict_events': spike_events}), missing):
            return None

        # Plus l'écart entre indicateurs et couverture est grand, plus la confiance augmente
        confidence = 0.7 + min((20 - rag_count) / 20 * 0.25, 0.25)
        signs = []
        if hot_thermal:
            signs.append(f"détections thermiques {thermal_total:.0f} ({thermal_change:+.1f} %)")
        if spike_events:
            signs.append(f"événements {conflict_events:.0f}")
        description = (
            f"Indicateurs indiquent une tension ({', '.join(signs)}) mais seulement {rag_count} articles médiatiques. "
            f"Sous‑couverture préoccupante."
        )
        return Insight(
            type='undercovered',
            topic=topic,
            confidence=confidence,
            description=description,
            rag_excerpts=topic_data['samples'][:min(3, rag_count)],
            indicator_values={'rag_count': rag_count, **values}
        )

    def _detect_divergence(
        self,
        topic: str,
        topic_data: Dict[str, Any],
        indicators: Dict[str, Any]
    ) -> Optional[Insight]:
        """
        Détecte une divergence tendancielle:
        - Sentiment des articles RAG vs indicateurs économiques/géopolitiques
        - Ex: Articles pessimistes mais VIX en baisse (ou inverse)

        Note: Cette détection nécessite l'analyse de sentiment des articles RAG,
        qui n'est pas toujours disponible. On utilise un proxy via les counts.
        Lit la liste `indices` ; _extract_indicators_for_topic ne la transmet pas : le détecteur est alors non évaluable,
        et le dit dans `last_coverage`.
        """
        rag_count = topic_data['count']

        # Récupérer indicateurs économiques pertinents
        vix_change = None
        for idx in indicators.get('indices') or []:
            if isinstance(idx, dict) and (idx.get('id') == 'vix' or 'VIX' in str(idx.get('name', ''))):
                vix_change = _measure(idx, 'change_percent')
                break

        if vix_change is None:
            self._note('divergence', None, ['indices (VIX)'])
            return None  # Pas de variation du VIX mesurée : pas de divergence établie

        # Heuristique: si beaucoup d'articles mais VIX stable/contraire
        # On estime le "sentiment médiatique" par le nombre d'articles
        # (Plus d'articles = plus d'attention, souvent lié à l'anxiété)
        high_media_attention = rag_count > 20
        vix_stable_or_down = abs(vix_change) < 2 or vix_change < 0

        if not self._note('divergence', high_media_attention and vix_stable_or_down):
            return None

        confidence = 0.6 + min(rag_count / 200, 0.3)
        description = (
            f"Forte couverture médiatique ({rag_count} articles) mais VIX stable/recent "
            f"({vix_change:+.1f}%). Dissonance possible entre perception et réalité."
        )
        return Insight(
            type='divergence',
            topic=topic,
            confidence=confidence,
            description=description,
            rag_excerpts=topic_data['samples'][:2],
            indicator_values={
                'rag_count': rag_count,
                'vix_change_pct': vix_change,
                'vix_level': indicators.get('vix_level')
            }
        )

    def _detect_corroboration(
        self,
        topic: str,
        topic_data: Dict[str, Any],
        indicators: Dict[str, Any]
    ) -> Optional[Insight]:
        """
        Détecte une corroboration (signal fort), trois signaux propres au sujet, tous mesurés :
        - le prix de la matière du sujet en hausse de plus de 5 % (sujets « matière » seulement) ;
        - une alerte de concentration (HHI > 2000) qui nomme le sujet ;
        - au moins deux alertes de flux stratégiques qui nomment le sujet.
        Le prix d'une autre matière, ou une alerte HHI d'un autre sujet, ne corrobore rien (règle 8).
        """
        rag_count = topic_data['count']
        name = topic.lower()
        indicator_details = {}

        # 1. Prix de la matière du sujet
        commodities = indicators.get('commodities')
        if not any(mat in name for mat in MATERIALS):
            commodity_up = False
        elif not isinstance(commodities, list):
            commodity_up = None
        else:
            changes = [_measure(c, 'change_percent') for c in commodities
                       if isinstance(c, dict) and name in f"{c.get('id', '')} {c.get('name', '')}".lower()]
            measured = [c for c in changes if c is not None]
            if any(c > 5 for c in measured):
                commodity_up = True
                indicator_details['commodity_change'] = max(measured)
            else:
                commodity_up = False if measured else None

        # 2 et 3. Alertes de flux qui nomment le sujet
        alerts = indicators.get('flux_alerts')
        if not isinstance(alerts, list):
            hhi_high = flux_many = None
        else:
            own = [a for a in alerts if name in str(a).lower()]
            hhi_values = [_measure(a, 'value') for a in own
                          if isinstance(a, dict) and 'hhi' in str(a.get('type', '')).lower()]
            hhi_high = any(v is not None and v > 2000 for v in hhi_values)
            if hhi_high:
                indicator_details['hhi'] = max(v for v in hhi_values if v is not None)
            flux_many = len(own) >= 2
            if flux_many:
                indicator_details['flux_alerts_count'] = len(own)

        criteria = {'commodities': commodity_up, 'flux_alerts (HHI)': hhi_high, 'flux_alerts': flux_many}
        missing = [k for k, v in criteria.items() if v is None]
        if not self._note('corroboration', _all_of(criteria), missing):
            return None

        positive_count = len(criteria)
        confidence = 0.85 + min(positive_count / 10, 0.1)
        description = (
            f"Multiple signaux convergent sur {topic}: "
            f"{rag_count} articles médiatiques + "
            f"{', '.join([f'{k}={v}' for k, v in indicator_details.items()])}. "
            f"Signal fort à surveiller de près."
        )
        return Insight(
            type='corroboration',
            topic=topic,
            confidence=confidence,
            description=description,
            rag_excerpts=topic_data['samples'][:2],
            indicator_values={
                'rag_count': rag_count,
                'positive_signals': positive_count,
                **indicator_details
            }
        )

    # ============== HELPERS ==============

    def _extract_topics_from_rag(self, rag_chunks: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """
        Extrait les sujets (topics) dominants depuis les chunks RAG.

        Retourne un dict:
        {
            'Ukraine': {
                'count': 42,
                'samples': [...],
                'domains': ['conflict', 'rss']
            },
            ...
        }
        """
        topics = {}

        for chunk in rag_chunks:
            text = chunk.get('text', chunk.get('content', ''))
            if not text:
                continue

            # Extraire entités nommées / mots-clés géopolitiques
            extracted_topics = self._extract_entities(text)

            for topic in extracted_topics:
                if topic not in topics:
                    topics[topic] = {
                        'count': 0,
                        'samples': [],
                        'domains': set()
                    }
                topics[topic]['count'] += 1
                if len(topics[topic]['samples']) < 3:
                    topics[topic]['samples'].append(text[:150])
                if 'domain' in chunk or 'source' in chunk:
                    topics[topic]['domains'].add(chunk.get('domain', chunk.get('source', '?')))

        return topics

    def _extract_entities(self, text: str) -> List[str]:
        """
        Extrait des sujets géopolitiques / économiques depuis un texte.
        Utilise une approche par mots‑clés et regex pour l'instant.
        (Peut être amélioré avec NLP plus tard)
        """
        # Liste de mots‑clés géopolitiques/économiques (à compléter)
        keywords = [
            'Ukraine', 'Russie', 'Iran', 'Chine', 'USA', 'Israël', 'Syrie', 'Yémen',
            'République Centrafricaine', 'RCA', 'Mali', 'Burkina', 'Niger',
            'Liban', 'Israël', 'Palestine', 'Gaza',
            'Taïwan', 'Mer de Chine', 'Corée du Nord', 'Corée du Sud',
            'Lithium', 'Cobalt', 'Nickel', 'Terres rares', 'Pétrole', 'Gaz',
            'VIX', 'S&P', 'Nasdaq', 'Dow Jones',
            'BITCOIN', 'Ethereum', 'crypto',
            'inflation', 'récession', 'taux', 'Fed', 'BCE'
        ]

        found = []
        text_lower = text.lower()
        for kw in keywords:
            if kw.lower() in text_lower:
                found.append(kw)

        # Si aucun mot-clé trouvé, utiliser les 2 premiers n-grams significatifs
        if not found:
            # Simple: prendre le début du texte comme "topic" générique
            words = re.findall(r'\b[A-Za-zÀ-ÿ]{4,}\b', text)
            if words:
                candidate = ' '.join(words[:2])
                if len(candidate) > 3:
                    found.append(candidate.title())

        return found if found else ['Autre']

    def _extract_indicators_for_topic(
        self,
        topic: str,
        snapshot: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Extrait les indicateurs pertinents pour un sujet donné.

        Une valeur absente du snapshot reste absente (pas de 0 ni de liste vide à sa place). Les chiffres géopolitiques
        du snapshot sont mondiaux, tous sujets confondus : ils entrent sous un nom en `_global`, que seuls les critères
        « faible » lisent (un total mondial borne la part d'un sujet, il ne la désigne pas). Le snapshot ne porte aucun
        décompte de conflits par sujet : les critères qui en ont besoin restent inconnus (règle 8).

        Returns:
            Dict clairsemé avec seulement les indicateurs utiles.
        """
        indicators = {}

        # 1. Indices économiques
        economic = snapshot.get('economic', {})
        indices = economic.get('indices', []) if isinstance(economic, dict) else []
        if isinstance(indices, list) and indices:
            # Chercher VIX si pertinent
            if any(kw in topic.lower() for kw in ['vix', 'marché', 'bourse', 'finance']):
                for idx in indices:
                    if not isinstance(idx, dict):
                        continue
                    if 'vix' in str(idx.get('id', '')).lower() or 'volatility' in str(idx.get('name', '')).lower():
                        vix_change = _measure(idx, 'change_percent')
                        if vix_change is not None:
                            indicators['vix_change'] = vix_change
                        indicators['vix_level'] = idx.get('value')
                        break

        # 2. Indicateurs géopolitiques : totaux mondiaux
        geopolitical = snapshot.get('geopolitical', {})
        if isinstance(geopolitical, dict):
            deaths_day = _measure(geopolitical.get('death_stats'), 'day')
            if deaths_day is not None:
                indicators['deaths_day_global'] = deaths_day
            thermal_total = _measure(geopolitical.get('thermal_anomalies'), 'total')
            if thermal_total is not None:
                indicators['thermal_total_global'] = thermal_total

        # 3. Social (OSOME)
        social = snapshot.get('social', {})
        propagations = _measure(social, 'propagation_count')
        if propagations is not None:
            indicators['social_propagations'] = propagations

        # 4. Flux stratégiques
        flux = snapshot.get('flux', {})
        if isinstance(flux, dict) and isinstance(flux.get('alerts'), list):
            alerts = flux['alerts']
            indicators['flux_alerts'] = alerts
            # Chercher HHI pour matières
            if any('hhi' in str(alert).lower() for alert in alerts):
                indicators['hhi_alerts'] = True

        # 5. Thématique (articles thématiques)
        thematic_count = _measure(snapshot.get('thematic', {}), 'article_count')
        if thematic_count is not None:
            indicators['thematic_articles'] = thematic_count

        return indicators

    def _get_threshold(self, insight_type: str) -> float:
        """Retourne le seuil de confiance pour un type d'insight."""
        return self.thresholds.get(insight_type, 0.7)

    # ============== STATS ==============

    def get_stats(self) -> Dict[str, Any]:
        """Retourne les statistiques d'exécution pour monitoring."""
        return dict(self.stats)

    def reset_stats(self):
        """Réinitialise les statistiques."""
        self.stats = {
            'total_runs': 0,
            'insights_found': 0,
            'by_type': Counter()
        }


# ============== FACTORY FUNCTION ==============

def create_cross_analyzer(config: Optional[Dict[str, Any]] = None) -> CrossAnalyzer:
    """
    Factory pour créer un CrossAnalyzer avec configuration.

    Args:
        config: Dictionnaire optionnel avec clés:
            - media_overweight_threshold
            - undercovered_threshold
            - divergence_threshold
            - corroboration_threshold
            - min_rag_articles
            - max_rag_articles

    Returns:
        Instance CrossAnalyzer configurée.
    """
    if config:
        return CrossAnalyzer(**config)
    return CrossAnalyzer()


# ============== TESTS ==============

if __name__ == '__main__':
    # Test rapide avec données mock
    import json

    # Mock RAG chunks (simulés)
    mock_rag = [
        {'text': 'La guerre en Ukraine continue avec des combats intenses dans le Donbass.', 'domain': 'conflict', 'score': 0.95},
        {'text': 'Ukraine: nouvelles frappes russes sur les infrastructures civiles.', 'domain': 'conflict', 'score': 0.92},
        {'text': 'L\'armée ukrainienne repousse une offensive dans la région de Kharkiv.', 'domain': 'conflict', 'score': 0.88},
    ] * 15  # 45 articles Ukraine

    # Mock indicators snapshot
    mock_indicators = {
        'economic': {
            'indices': [
                {'id': 'vix', 'name': 'VIX', 'value': 14.2, 'change_percent': -1.5}
            ]
        },
        'geopolitical': {
            'local_conflicts': [
                {'country': 'Ukraine', 'region': 'Donbass'}
            ],
            'death_stats': {'day': 5, 'week': 30, 'month': 120},
            'thermal_anomalies': {'total': 2500, 'change_24h': 2}
        },
        'social': {
            'propagation_count': 12
        },
        'flux': {
            'alerts': []
        },
        'thematic': {
            'article_count': 150
        }
    }

    # Test
    analyzer = CrossAnalyzer()
    insights = analyzer.analyze(mock_rag, mock_indicators)

    print(f"\n=== TEST CROSS_ANALYZER ===")
    print(f"Insights détectés: {len(insights)}")
    for i, insight in enumerate(insights, 1):
        print(f"\n{i}. [{insight.type.upper()}] {insight.topic} (conf: {insight.confidence:.2f})")
        print(f"   {insight.description}")

    stats = analyzer.get_stats()
    print(f"\nStats: {stats}")
    print(f"Bilan d'évaluation: {analyzer.last_coverage}")
