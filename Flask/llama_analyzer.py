# Flask/llama_analyzer.py
"""
Module d'analyse géopolitique avec Qwen 2.5 3B + RAG Phase 2
Génère des rapports structurés avec méthodologie professionnelle
Utilise LlamaClient avec RAG + Wikipedia pour analyses enrichies
"""

import requests
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime
import json
import os

logger = logging.getLogger(__name__)

# Import du client Qwen avec RAG
try:
    from .llama_client import LlamaClient
    CLIENT_AVAILABLE = True
except ImportError:
    CLIENT_AVAILABLE = False
    logger.warning("[WARN] LlamaClient non disponible")


class LlamaAnalyzer:
    """
    Analyseur géopolitique utilisant Qwen 2.5 3B avec RAG Phase 2
    """

    def __init__(self, llama_endpoint: str = "http://localhost:8080", db_path: str = None):
        self.llama_endpoint = llama_endpoint
        self.timeout = None  # Pas de timeout pour les rapports - laisser tout le temps nécessaire

        # Initialiser LlamaClient avec RAG Phase 2
        if CLIENT_AVAILABLE:
            # Déterminer db_path si non fourni
            if not db_path:
                db_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'rss_analyzer.db')

            self.client = LlamaClient(endpoint=llama_endpoint, timeout=0, db_path=db_path)  # timeout=0 = infini
            logger.info("[ANALYZER] LlamaClient initialise avec RAG Phase 2")
        else:
            self.client = None
            logger.warning("[ANALYZER] LlamaClient non disponible - mode fallback")  
        
        # Templates de prompts professionnels
        self.report_templates = {
            'geopolitique': self._build_geopolitical_prompt,
            'economique': self._build_economic_prompt,
            'securite': self._build_security_prompt,
            'synthese': self._build_synthesis_prompt
        }
    
    def test_connection(self) -> bool:
        """Teste la connexion au serveur Llama"""
        try:
            response = requests.get(
                f"{self.llama_endpoint}/health",
                timeout=5
            )
            return response.status_code == 200
        except Exception as e:
            logger.error(f"Connexion Llama impossible: {e}")
            return False
    
    def _build_geopolitical_prompt(self, data_summary: str, articles_context: str) -> str:
        return f"""
    Tu es GEOPOL, un moteur d'analyse géopolitique stratégique.

    DONNÉES AGRÉGÉES :
    {data_summary}

    CONTEXTE FACTUEL (sans texte brut) :
    {articles_context}

    OBJECTIF :
    Produire une analyse géopolitique transversale basée sur les faits et sur les tendances émotionnelles.

    CONTRAINTES STRICTES :
    - Interdit de reformuler ou résumer les articles
    - Interdit de paraphraser les titres
    - Interdit de lister les articles
    - Interdit de citer les sources
    - Analyse déductive et prédictives

    STRUCTURE ATTENDUE :
    1. Contexte général
    2. Dynamiques géopolitiques majeures (3 points)
    3. Analyse des acteurs et de leurs intérêts
    4. Risques et opportunités
    5. Perspectives à court terme

    FORMAT :
    HTML structuré avec <h2>, <h3>, <p>, <ul>.
    """

    def _build_economic_prompt(self, data_summary: str, articles_context: str) -> str:
        """Construit le prompt pour une analyse économique"""
        return f"""Tu es un analyste économique senior. Produis un rapport d'analyse macroéconomique structuré.

    DONNÉES ÉCONOMIQUES:
    {data_summary}

    {articles_context}

    STRUCTURE DU RAPPORT:

    1. INTRODUCTION
       - Contexte économique global
       - Questions clés

    2. MÉTHODOLOGIE
       - Sources et données
       - Approche analytique

    3. RÉSUMÉ EXÉCUTIF
       - Indicateurs clés
       - Tendances principales
       - Alertes économiques

    4. ANALYSE SECTORIELLE
       - Pour chaque secteur identifié:
         * Performance récente
         * Dynamiques de marché
         * Pressions réglementaires
         * Perspectives

    5. PRÉVISIONS ET SCÉNARIOS
       - Scénario central
       - Scénarios alternatifs
       - Risques identifiés
       - Opportunités

    6. CONCLUSION
       - Synthèse
       - Recommandations de politique économique

    7. RÉFÉRENCES

    Format HTML avec balises appropriées."""

    def _build_security_prompt(self, data_summary: str, articles_context: str) -> str:
        """Construit le prompt pour une analyse sécuritaire"""
        return f"""Tu es un expert en géopolitique internationale. Produis une analyse des enjeux de sécurité.

    DONNÉES:
    {data_summary}

    CONTEXTE:
    {articles_context}

    STRUCTURE:

    1. INTRODUCTION
       - Panorama sécuritaire
       - Menaces émergentes

    2. MÉTHODOLOGIE

    3. RÉSUMÉ DES MENACES
       - Niveau de menace global
       - Zones de tension
       - Acteurs malveillants

    4. ANALYSE PAR DOMAINE
       - Sécurité conventionnelle
       - Cybersécurité
       - Terrorisme
       - Criminalité organisée

    5. ÉVOLUTION ET PRÉVISIONS
       - Tendances à surveiller
       - Scénarios de crise
       - Capacités de réponse

    6. CONCLUSION ET RECOMMANDATIONS

    7. RÉFÉRENCES

    Format HTML."""

    def _build_synthesis_prompt(self, data_summary: str, articles_context: str) -> str:
        """Construit le prompt pour une synthèse hebdomadaire"""
        return f"""Tu es GEOPOL. Produis une synthèse hebdomadaire des événements géopolitiques.

    DONNÉES:
    {data_summary}

    ARTICLES:
    {articles_context}

    STRUCTURE:

    1. INTRODUCTION
        - Semaine du [dates]
        - Vue d'ensemble

    2. MÉTHODOLOGIE

    3. FAITS MARQUANTS
       - Top 5 des événements clés
       - Impact et signification

    4. ANALYSE THÉMATIQUE
       - Évolutions par région/thème
       - Interconnexions

    5. PERSPECTIVES
       - Événements à venir
      - Points de vigilance

    6. CONCLUSION

    7. RÉFÉRENCES

    Format HTML."""

    def prepare_data_summary(self, articles: List[Dict], stats: Dict) -> str:
        total = len(articles)
        sentiments = stats.get('sentiment_distribution', {})

        return f"""
    STATISTIQUES GLOBALES :
    - Articles analysés : {total}
    - Période : {stats.get('date_from')} → {stats.get('date_to')}

    SENTIMENT GLOBAL :
    - Positif : {sentiments.get('positive', 0)}
    - Négatif : {sentiments.get('negative', 0)}
    - Neutre : {sentiments.get('neutral', 0)}

    THÈMES DOMINANTS :
    {self._format_themes(stats.get('themes', []))}

    SOURCES :
    {stats.get('sources_count', 'N/A')} sources
    """
    
    def prepare_articles_context(self, articles: List[Dict], max_articles: int = 5) -> str:
        """OPTIMISÉ pour CPU Ryzen 5 5600: max 5 articles au lieu de 20"""
        sorted_articles = sorted(
            articles,
            key=lambda x: abs(x.get('sentiment_score', 0)),
            reverse=True
        )[:max_articles]

        context = "FAITS EXTRAITS DES ARTICLES:\n\n"

        for i, article in enumerate(sorted_articles, 1):
            context += (
                f"- Article #{i}\n"
                f"  Acteurs clés : {', '.join(article.get('actors', [])) or 'N/A'}\n"
                f"  Pays / zones : {', '.join(article.get('countries', [])) or 'N/A'}\n"
                f"  Thèmes : {', '.join(article.get('themes', [])) or 'N/A'}\n"
                f"  Sentiment global : {article.get('sentiment_type', 'neutral')}\n"
                f"  Période : {str(article.get('pub_date', 'N/A'))[:10]}\n\n"
            )

        return context
    
    def generate_report(self, report_type: str, articles: List[Dict],
                       stats: Dict) -> Dict[str, Any]:
        """
        Génère un rapport complet avec Qwen + RAG Phase 2

        Args:
            report_type: Type de rapport (geopolitique, economique, etc.)
            articles: Liste des articles
            stats: Statistiques globales

        Returns:
            Dict avec le rapport HTML et métadonnées
        """

        try:
            # Utiliser LlamaClient avec RAG si disponible
            if self.client:
                logger.info(f"[ANALYZER] Generation rapport {report_type} avec RAG Phase 2 ({len(articles)} articles)")

                # Préparer le contexte
                context = {
                    'theme_name': report_type.capitalize(),
                    'period': stats.get('period', 'Non specifie'),
                    'country_codes': []
                }

                # Utiliser la méthode appropriée selon le type
                if report_type == 'geopolitique':
                    result = self.client.generer_analyse_geopolitique(articles, context)
                elif report_type == 'economique':
                    result = self.client.generer_analyse_economique(articles, context)
                else:
                    # Fallback sur géopolitique
                    result = self.client.generer_analyse_geopolitique(articles, context)

                if result.get('success'):
                    logger.info(f"[ANALYZER] Rapport genere: {result.get('tokens_generated', 'N/A')} tokens")
                    return {
                        'success': True,
                        'report_html': result['analysis'],
                        'metadata': {
                            'type': report_type,
                            'generated_at': datetime.utcnow().isoformat(),
                            'articles_count': len(articles),
                            'generation_time_ms': result.get('generation_time_ms', 0),
                            'tokens_generated': result.get('tokens_generated', 0),
                            'rag_enabled': True,
                            'wikipedia_enabled': True
                        }
                    }
                else:
                    raise Exception(result.get('error', 'Erreur generation'))

            # Fallback: méthode legacy sans RAG
            logger.warning("[ANALYZER] Fallback mode legacy (sans RAG)")
            return self._generate_report_legacy(report_type, articles, stats)
            
            result = response.json()
            analysis_html = result['choices'][0]['message']['content']
            
            # Nettoyer le HTML si nécessaire
            analysis_html = self._clean_html_output(full_text)
            
            logger.info("[OK] Rapport généré avec succès")
            
            return {
                'success': True,
                'html_content': analysis_html,
                'model_used': 'qwen2.5-3b-instruct-q4_k_m.gguf',
                'timestamp': datetime.now().isoformat(),
                'articles_count': len(articles),
                'report_type': report_type
            }
            
        except requests.Timeout:
            logger.error("⏱ Timeout lors de l'appel à Llama")
            return {
                'success': False,
                'error': 'Le serveur Llama met trop de temps à répondre (>2 min)',
                'fallback': True
            }
        except Exception as e:
            logger.error(f"[ERROR] Erreur génération rapport: {e}")
            return {
                'success': False,
                'error': str(e),
                'fallback': True
            }
    
    def _clean_html_output(self, html: str) -> str:
        """Nettoie la sortie HTML de Llama"""
        # Retirer les éventuels backticks markdown
        html = html.replace('```html', '').replace('```', '')
        
        # S'assurer que c'est bien du HTML
        if not html.strip().startswith('<'):
            # Convertir du texte brut en HTML simple
            lines = html.split('\n')
            html_lines = []
            for line in lines:
                line = line.strip()
                if line:
                    if line.startswith('#'):
                        level = len(line) - len(line.lstrip('#'))
                        html_lines.append(f'<h{level}>{line.lstrip("# ")}</h{level}>')
                    else:
                        html_lines.append(f'<p>{line}</p>')
            html = '\n'.join(html_lines)
        
        return html.strip()
    
    # Méthodes utilitaires
    
    def _percentage(self, value: int, total: int) -> float:
        """Calcule un pourcentage"""
        return round((value / total * 100), 1) if total > 0 else 0
    
    def _format_themes(self, themes: List[str]) -> str:
        """Formate la liste des thèmes"""
        if not themes:
            return "- Aucun thème spécifique détecté"
        return '\n'.join(f"- {theme}" for theme in themes[:10])
    
    def _extract_domain(self, url: str) -> str:
        """Extrait le domaine d'une URL"""
        try:
            from urllib.parse import urlparse
            domain = urlparse(url).netloc
            return domain.replace('www.', '')
        except:
            return url
