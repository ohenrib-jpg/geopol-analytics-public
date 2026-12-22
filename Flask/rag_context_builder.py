"""
RAG Context Builder - Système intelligent de contextualisation des articles RSS

Construit un contexte enrichi pour Qwen à partir des articles RSS existants.
Pas de scraping, juste de l'analyse intelligente des données disponibles.

Version: 1.0.0
Author: GEOPOL Analytics
"""

import logging
from typing import Dict, List, Optional, Set, Tuple
from datetime import datetime
from collections import Counter, defaultdict
import re
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class ArticleContextBuilder:
    """
    Construit un contexte multi-niveaux intelligent pour Qwen
    à partir des articles RSS sans dépendances externes.
    """

    def __init__(self, db_path: str = None, enable_wikipedia: bool = True):
        """
        Args:
            db_path: Chemin vers la base de données pour Wikipedia cache
            enable_wikipedia: Activer l'enrichissement Wikipedia (Phase 2)
        """
        self.spacy_nlp = None
        # SpaCy charge en lazy au premier appel _ensure_spacy()
        # NE PAS appeler _load_spacy() ici — 600MB par process inutile

        # Wikipedia enricher (Phase 2)
        self.wikipedia_enricher = None
        if enable_wikipedia and db_path:
            try:
                from Flask.wikipedia_enricher import WikipediaEnricher
                self.wikipedia_enricher = WikipediaEnricher(db_path)
                logger.info("[RAG] Wikipedia enricher active")
            except Exception as e:
                logger.warning(f"[RAG] Wikipedia enricher non disponible: {e}")
                self.wikipedia_enricher = None

        # FluxStrategiques data cache (pour integration RAG)
        self._flux_strategiques_cache = {}
        self._flux_cache_timestamp = None

    def _ensure_spacy(self):
        """Charge SpaCy en lazy au premier appel - economise 600MB par worker"""
        if self.spacy_nlp is not None:
            return
        try:
            import spacy
            self.spacy_nlp = spacy.load('fr_core_news_lg')
            logger.info("[OK] SpaCy charge pour extraction d'entites (lazy)")
        except Exception as e:
            logger.warning(f"[WARN] SpaCy non disponible: {e}")
            self.spacy_nlp = None

    def _clean_html(self, text: str) -> str:
        """
        Nettoie le HTML et les balises XML des flux RSS mal formatés

        Args:
            text: Texte potentiellement avec HTML/XML

        Returns:
            Texte nettoyé sans balises
        """
        if not text:
            return ""

        # Détecter si le texte contient du HTML
        if '<' not in text and '>' not in text:
            return text

        try:
            # Parser avec BeautifulSoup
            soup = BeautifulSoup(text, 'html.parser')

            # Supprimer les scripts et styles
            for script in soup(["script", "style"]):
                script.decompose()

            # Extraire le texte
            clean_text = soup.get_text(separator=' ', strip=True)

            # Nettoyer les espaces multiples
            clean_text = re.sub(r'\s+', ' ', clean_text)

            # Décoder les entités HTML restantes
            clean_text = clean_text.replace('&nbsp;', ' ')
            clean_text = clean_text.replace('&amp;', '&')
            clean_text = clean_text.replace('&lt;', '<')
            clean_text = clean_text.replace('&gt;', '>')
            clean_text = clean_text.replace('&quot;', '"')
            clean_text = clean_text.replace('&#39;', "'")

            return clean_text.strip()

        except Exception as e:
            logger.warning(f"[WARN] Erreur nettoyage HTML: {e}")
            # Fallback: suppression brutale des balises
            return re.sub(r'<[^>]+>', ' ', text).strip()

    def build_enriched_context(self, articles: List[Dict], query: str = "") -> Dict:
        """
        Créé un contexte enrichi multi-niveaux pour Qwen

        Args:
            articles: Liste d'articles RSS (dicts avec title, content, date, source)
            query: Requête/thème de l'analyse (optionnel)

        Returns:
            {
                'main_articles': [...],      # Articles principaux sélectionnés
                'related_articles': [...],   # Articles connexes
                'timeline': [...],           # Chronologie des événements
                'entities': {...},           # Acteurs clés extraits
                'keywords': [...],           # Mots-clés principaux
                'sources_distribution': {...}, # Répartition par source
                'context_summary': str       # Résumé du contexte
            }
        """

        if not articles:
            return self._empty_context()

        logger.info(f"[RAG] Construction contexte enrichi pour {len(articles)} articles...")

        # 1. Sélection des articles principaux
        main_articles = self._select_main_articles(articles, query)
        logger.info(f"[RAG] {len(main_articles)} articles principaux selectionnes")

        # 2. Extraction des entités géopolitiques
        entities = self._extract_entities(main_articles)
        logger.info(f"[RAG] Entites extraites: {sum(len(v) for v in entities.values())} total")

        # 3. Recherche d'articles connexes par entités
        related_articles = self._find_related_by_entities(articles, entities, main_articles)
        logger.info(f"[RAG] {len(related_articles)} articles connexes identifies")

        # 4. Construction de la timeline
        timeline = self._build_timeline(main_articles + related_articles)
        logger.info(f"[RAG] Timeline: {len(timeline)} evenements")

        # 5. Extraction des mots-clés principaux
        keywords = self._extract_keywords(main_articles)

        # 6. Distribution par source
        sources_distribution = self._analyze_sources(main_articles)

        # 7. Enrichissement Wikipedia (Phase 2)
        wikipedia_enrichments = None
        if self.wikipedia_enricher:
            try:
                logger.info("[RAG] Enrichissement Wikipedia en cours...")
                wiki_result = self.wikipedia_enricher.enrich_entities(entities, max_per_type=3)
                wikipedia_enrichments = wiki_result['enrichments']
                logger.info(f"[RAG] Wikipedia: {wiki_result['stats']['total_enriched']} entites enrichies "
                           f"({wiki_result['stats']['cache_hits']} cache, {wiki_result['stats']['wikipedia_fetches']} fetches)")
            except Exception as e:
                logger.warning(f"[RAG] Erreur enrichissement Wikipedia: {e}")
                wikipedia_enrichments = None

        # 8. Résumé contextuel
        context_summary = self._generate_context_summary(
            main_articles, related_articles, timeline, entities, keywords, wikipedia_enrichments
        )

        result = {
            'main_articles': main_articles,
            'related_articles': related_articles,
            'timeline': timeline,
            'entities': entities,
            'keywords': keywords,
            'sources_distribution': sources_distribution,
            'wikipedia_enrichments': wikipedia_enrichments,
            'context_summary': context_summary,
            'total_articles_analyzed': len(articles),
            'query': query
        }

        logger.info("[RAG] Contexte enrichi construit avec succes")
        return result

    def _select_main_articles(self, articles: List[Dict], query: str, max_articles: int = 10) -> List[Dict]:
        """
        Sélectionne les articles les plus pertinents

        Critères de scoring:
        - Pertinence par rapport à la requête (mots-clés)
        - Fraîcheur (date récente)
        - Longueur (plus long = plus d'informations)
        - Qualité de la source (sources réputées)
        """

        query_words = set(query.lower().split()) if query else set()

        scored_articles = []
        for article in articles:
            score = 0

            # Nettoyer le HTML du contenu
            title_clean = self._clean_html(article.get('title', ''))
            content_clean = self._clean_html(article.get('content', ''))

            # Pertinence mots-clés (poids: 3)
            if query_words:
                title_lower = title_clean.lower()
                content_lower = content_clean.lower()
                text = f"{title_lower} {content_lower}"

                matches = sum(3 for word in query_words if word in text)
                score += matches

            # Fraîcheur (poids: variable selon âge)
            if 'date' in article:
                try:
                    article_date = article['date']
                    if isinstance(article_date, str):
                        article_date = datetime.fromisoformat(article_date.replace('Z', '+00:00'))

                    days_old = (datetime.now() - article_date).days
                    # Plus récent = meilleur score
                    freshness_score = max(0, 30 - days_old)
                    score += freshness_score
                except:
                    pass

            # Longueur du contenu (poids: modéré)
            content_length = len(article.get('content', ''))
            length_score = min(content_length // 100, 20)  # Max 20 points
            score += length_score

            # Titre informatif (longueur raisonnable)
            title_length = len(article.get('title', ''))
            if 30 < title_length < 150:
                score += 5

            scored_articles.append((score, article))

        # Trier par score décroissant
        sorted_articles = sorted(scored_articles, key=lambda x: x[0], reverse=True)

        # Retourner les meilleurs
        return [article for score, article in sorted_articles[:max_articles]]

    def _extract_entities(self, articles: List[Dict]) -> Dict[str, List[str]]:
        """
        Extrait les entités géopolitiques clés avec SpaCy

        Returns:
            {
                'countries': [...],      # Pays
                'organizations': [...],  # Organisations
                'persons': [...],        # Personnalités
                'locations': [...]       # Lieux
            }
        """

        entities = {
            'countries': Counter(),
            'organizations': Counter(),
            'persons': Counter(),
            'locations': Counter()
        }

        self._ensure_spacy()
        if not self.spacy_nlp:
            logger.warning("[WARN] SpaCy non disponible, extraction basique")
            return self._extract_entities_basic(articles)

        for article in articles:
            # Nettoyer le HTML avant extraction
            title_clean = self._clean_html(article.get('title', ''))
            content_clean = self._clean_html(article.get('content', ''))
            text = f"{title_clean} {content_clean}"

            # Limiter la taille du texte pour performance
            if len(text) > 5000:
                text = text[:5000]

            try:
                doc = self.spacy_nlp(text)

                for ent in doc.ents:
                    entity_text = ent.text.strip()

                    if ent.label_ in ['GPE', 'LOC']:  # Geo-Political Entity / Location
                        # Différencier pays et lieux
                        if self._is_country(entity_text):
                            entities['countries'][entity_text] += 1
                        else:
                            entities['locations'][entity_text] += 1

                    elif ent.label_ == 'ORG':  # Organization
                        entities['organizations'][entity_text] += 1

                    elif ent.label_ == 'PER':  # Person
                        entities['persons'][entity_text] += 1

            except Exception as e:
                logger.warning(f"[WARN] Erreur extraction entites: {e}")

        # Convertir en listes triées par fréquence
        result = {}
        for entity_type, counter in entities.items():
            # Top 10 de chaque type
            result[entity_type] = [entity for entity, count in counter.most_common(10)]

        return result

    def _extract_entities_basic(self, articles: List[Dict]) -> Dict[str, List[str]]:
        """Extraction basique sans SpaCy (fallback)"""

        # Liste simple de pays pour détection basique
        common_countries = [
            'France', 'États-Unis', 'Russie', 'Chine', 'Allemagne',
            'Royaume-Uni', 'Italie', 'Espagne', 'Ukraine', 'Israël',
            'Iran', 'Irak', 'Syrie', 'Turquie', 'Égypte'
        ]

        entities = {'countries': Counter(), 'organizations': Counter(),
                   'persons': Counter(), 'locations': Counter()}

        for article in articles:
            # Nettoyer le HTML
            title_clean = self._clean_html(article.get('title', ''))
            content_clean = self._clean_html(article.get('content', ''))
            text = f"{title_clean} {content_clean}"

            for country in common_countries:
                if country in text:
                    entities['countries'][country] += text.count(country)

        return {k: [entity for entity, count in v.most_common(10)]
                for k, v in entities.items()}

    def _is_country(self, entity_text: str) -> bool:
        """Heuristique simple pour identifier un pays"""
        countries_keywords = [
            'France', 'États-Unis', 'Russie', 'Chine', 'Allemagne',
            'Royaume-Uni', 'Italie', 'Espagne', 'Brésil', 'Inde',
            'Ukraine', 'Iran', 'Irak', 'Syrie', 'Israël', 'Égypte'
        ]
        return entity_text in countries_keywords

    def _find_related_by_entities(self, all_articles: List[Dict],
                                  entities: Dict, main_articles: List[Dict],
                                  max_related: int = 5) -> List[Dict]:
        """
        Trouve les articles connexes partageant les mêmes entités
        mais qui ne sont pas déjà dans les articles principaux
        """

        main_ids = {id(art) for art in main_articles}
        all_entities_set = set()

        for entity_list in entities.values():
            all_entities_set.update(entity_list)

        related = []
        for article in all_articles:
            # Ne pas inclure les articles principaux
            if id(article) in main_ids:
                continue

            # Nettoyer le HTML avant recherche
            title_clean = self._clean_html(article.get('title', ''))
            content_clean = self._clean_html(article.get('content', ''))
            text = f"{title_clean} {content_clean}".lower()

            # Compter les entités correspondantes
            matches = sum(1 for entity in all_entities_set if entity.lower() in text)

            if matches >= 2:  # Au moins 2 entités en commun
                related.append({
                    **article,
                    'entity_matches': matches
                })

        # Trier par nombre de correspondances
        related_sorted = sorted(related, key=lambda x: x['entity_matches'], reverse=True)

        return related_sorted[:max_related]

    def _build_timeline(self, articles: List[Dict]) -> List[Dict]:
        """Construit une chronologie des événements"""

        timeline_events = []

        for article in articles:
            if 'date' not in article:
                continue

            try:
                article_date = article['date']
                if isinstance(article_date, str):
                    article_date = datetime.fromisoformat(article_date.replace('Z', '+00:00'))

                # Nettoyer le HTML pour le résumé
                title_clean = self._clean_html(article.get('title', 'Sans titre'))
                content_clean = self._clean_html(article.get('content', ''))

                timeline_events.append({
                    'date': article_date.isoformat(),
                    'date_display': article_date.strftime('%Y-%m-%d'),
                    'title': title_clean,
                    'source': article.get('source', 'Inconnue'),
                    'summary': content_clean[:200] + '...' if content_clean else ''
                })
            except Exception as e:
                logger.warning(f"[WARN] Erreur parsing date: {e}")

        # Trier chronologiquement
        timeline_sorted = sorted(timeline_events, key=lambda x: x['date'])

        return timeline_sorted

    def _extract_keywords(self, articles: List[Dict], top_n: int = 15) -> List[str]:
        """Extrait les mots-clés principaux des articles"""

        # Mots vides français
        stopwords = {
            'le', 'la', 'les', 'de', 'des', 'du', 'un', 'une', 'et', 'ou',
            'mais', 'pour', 'dans', 'sur', 'avec', 'sans', 'plus', 'moins',
            'très', 'bien', 'aussi', 'encore', 'après', 'avant', 'chez',
            'entre', 'vers', 'tout', 'tous', 'cette', 'ces', 'son', 'sa'
        }

        word_counter = Counter()

        for article in articles:
            # Nettoyer le HTML avant extraction de mots-clés
            title_clean = self._clean_html(article.get('title', ''))
            content_clean = self._clean_html(article.get('content', ''))
            text = f"{title_clean} {content_clean}"

            # Nettoyer et tokenizer
            words = re.findall(r'\b[a-zàâäéèêëïîôùûüÿæœç]{4,}\b', text.lower())

            for word in words:
                if word not in stopwords:
                    word_counter[word] += 1

        # Retourner les top mots-clés
        return [word for word, count in word_counter.most_common(top_n)]

    def _analyze_sources(self, articles: List[Dict]) -> Dict[str, int]:
        """Analyse la distribution des articles par source"""

        sources = Counter()

        for article in articles:
            source = article.get('source', 'Inconnue')
            sources[source] += 1

        return dict(sources.most_common())

    def _generate_context_summary(self, main_articles: List[Dict],
                                  related_articles: List[Dict],
                                  timeline: List[Dict],
                                  entities: Dict,
                                  keywords: List[str],
                                  wikipedia_enrichments: Dict = None) -> str:
        """Génère un résumé textuel du contexte pour Qwen"""

        # Dates de couverture
        if timeline:
            start_date = timeline[0]['date_display']
            end_date = timeline[-1]['date_display']
            period_text = f"Période: {start_date} à {end_date}"
        else:
            period_text = "Période: Non spécifiée"

        # Acteurs principaux
        actors_text = ""
        if entities['countries']:
            actors_text += f"\nPays clés: {', '.join(entities['countries'][:5])}"
        if entities['organizations']:
            actors_text += f"\nOrganisations: {', '.join(entities['organizations'][:5])}"
        if entities['persons']:
            actors_text += f"\nPersonnalités: {', '.join(entities['persons'][:5])}"

        # Mots-clés
        keywords_text = f"\nMots-clés: {', '.join(keywords[:10])}" if keywords else ""

        # Enrichissements Wikipedia (Phase 2)
        wikipedia_text = ""
        if wikipedia_enrichments:
            wikipedia_text = "\n\nENRICHISSEMENTS WIKIPEDIA:"
            for entity_type, enrichments in wikipedia_enrichments.items():
                if enrichments:
                    wikipedia_text += f"\n{entity_type.capitalize()}:"
                    for enrichment in enrichments[:2]:  # Top 2 par type
                        wikipedia_text += f"\n  • {enrichment['entity']}: {enrichment['summary'][:150]}..."

        summary = f"""
CONTEXTE GÉNÉRAL:
• {len(main_articles)} articles principaux analysés
• {len(related_articles)} articles connexes identifiés
• {period_text}

ACTEURS PRINCIPAUX:{actors_text}
{keywords_text}{wikipedia_text}

ÉVÉNEMENTS CLÉS:
{self._format_timeline_summary(timeline[:5])}
"""

        return summary.strip()

    def _format_timeline_summary(self, timeline_events: List[Dict]) -> str:
        """Formate un résumé de la timeline"""

        if not timeline_events:
            return "• Aucun événement daté"

        formatted = []
        for event in timeline_events:
            formatted.append(f"• {event['date_display']}: {event['title']}")

        return '\n'.join(formatted)

    def _empty_context(self) -> Dict:
        """Retourne un contexte vide si aucun article"""
        return {
            'main_articles': [],
            'related_articles': [],
            'timeline': [],
            'entities': {'countries': [], 'organizations': [], 'persons': [], 'locations': []},
            'keywords': [],
            'sources_distribution': {},
            'context_summary': 'Aucun article disponible pour analyse.',
            'total_articles_analyzed': 0,
            'query': ''
        }

    def get_fluxstrategiques_context(self, material_codes=None, region='EU27'):
        """Recupere le contexte FluxStrategiques pour enrichir le RAG"""
        try:
            import requests

            logger.info(f'[RAG] Recuperation donnees FluxStrategiques (region: {region})')

            context = {
                'materials_analysis': [],
                'economic_snapshot': {},
                'risk_summary': '',
                'data_sources': ['GDELT', 'Alpha Vantage', 'FRED', 'World Bank']
            }

            # Recuperer snapshot economique FRED
            try:
                fred_response = requests.get('http://localhost:5000/flux-strategiques/api/fred/snapshot', timeout=5)
                if fred_response.status_code == 200:
                    fred_data = fred_response.json()
                    if fred_data.get('success'):
                        context['economic_snapshot'] = fred_data.get('snapshot', {})
            except Exception:
                pass

            # Analyser materiaux
            if not material_codes:
                material_codes = ['NEODYMIUM', 'LITHIUM', 'COBALT']

            for material_code in material_codes[:5]:
                try:
                    analysis_response = requests.get(
                        f'http://localhost:5000/flux-strategiques/api/analyze/{material_code}?region={region}',
                        timeout=10
                    )
                    if analysis_response.status_code == 200:
                        analysis = analysis_response.json()
                        if analysis.get('success'):
                            context['materials_analysis'].append({
                                'code': material_code,
                                'name': analysis.get('material_name', material_code),
                                'composite_score': analysis.get('composite_score', 0),
                                'risk_category': analysis.get('risk_category', 'UNKNOWN')
                            })
                except Exception:
                    pass

            return context
        except Exception as e:
            logger.error(f'[RAG] Erreur contexte FluxStrategiques: {e}')
            return {'materials_analysis': [], 'economic_snapshot': {}, 'risk_summary': ''}


# Fonction utilitaire pour tests
def test_context_builder():
    """Fonction de test du context builder"""

    # Articles de test
    test_articles = [
        {
            'title': 'Tensions entre la France et la Russie sur l\'Ukraine',
            'content': 'Le président Emmanuel Macron a rencontré Vladimir Poutine pour discuter de la crise ukrainienne. L\'OTAN surveille la situation de près.',
            'date': '2024-01-15T10:00:00',
            'source': 'Le Monde'
        },
        {
            'title': 'L\'ONU appelle à la paix en Ukraine',
            'content': 'Le secrétaire général de l\'ONU António Guterres a lancé un appel à la cessation des hostilités en Ukraine. La Russie et l\'Ukraine sont invités à négocier.',
            'date': '2024-01-16T14:30:00',
            'source': 'Reuters'
        },
        {
            'title': 'Emmanuel Macron visite Berlin',
            'content': 'Le président français s\'est rendu en Allemagne pour rencontrer le chancelier Olaf Scholz. Les deux dirigeants ont discuté de la politique européenne.',
            'date': '2024-01-14T09:00:00',
            'source': 'AFP'
        }
    ]

    builder = ArticleContextBuilder()
    context = builder.build_enriched_context(test_articles, query="Ukraine crise")

    print("=" * 70)
    print("TEST ARTICLE CONTEXT BUILDER")
    print("=" * 70)
    print(f"\nArticles principaux: {len(context['main_articles'])}")
    print(f"Articles connexes: {len(context['related_articles'])}")
    print(f"Timeline: {len(context['timeline'])} événements")
    print(f"\nEntités extraites:")
    for entity_type, entities in context['entities'].items():
        print(f"  {entity_type}: {entities}")
    print(f"\nMots-clés: {context['keywords']}")
    print(f"\n{context['context_summary']}")
    print("=" * 70)


if __name__ == '__main__':
    test_context_builder()

