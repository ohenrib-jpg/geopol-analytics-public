# Flask/llama_client.py - VERSION QWEN3.5-9B
"""
Client Python pour Qwen3.5-9B-UD-Q2_K_XL.gguf
Serveur Pv8 24GB RAM — llama-server ctx-size 8192
Format de prompt : ChatML standard (<|im_start|>system/user/assistant)
"""

import logging
import os
import requests
import json
import re
from typing import Dict, List, Optional, Tuple
from datetime import datetime
import time
import hashlib

logger = logging.getLogger(__name__)

# Import du RAG Context Builder
try:
    from .rag_context_builder import ArticleContextBuilder
    RAG_AVAILABLE = True
    logger.info("[OK] RAG Context Builder disponible")
except ImportError as e:
    RAG_AVAILABLE = False
    logger.warning(f"[WARN] RAG Context Builder non disponible: {e}")


class LlamaClient:
    """Client pour Qwen3.5-9B-UD-Q2_K_XL.gguf — serveur llama-server"""
    
    def __init__(self, endpoint: str = "http://localhost:8081", timeout: int = 600, db_path: str = None):
        self.endpoint = endpoint.rstrip('/')
        self.timeout = timeout
        self.max_retries = 2
        self.retry_delay = 3

        # Initialiser le RAG Context Builder avec Wikipedia (Phase 2)
        self.rag_context_builder = None
        if RAG_AVAILABLE:
            try:
                # Déterminer le db_path si non fourni — essayer instance/ d'abord
                if not db_path:
                    project_root = os.path.dirname(os.path.dirname(__file__))
                    candidate = os.path.join(project_root, 'instance', 'rss_analyzer.db')
                    if os.path.isfile(candidate):
                        db_path = candidate
                    else:
                        db_path = os.path.join(project_root, 'rss_analyzer.db')

                self.rag_context_builder = ArticleContextBuilder(db_path=db_path, enable_wikipedia=True)
                logger.info("[RAG] Context Builder initialise avec Wikipedia (Phase 2)")
            except Exception as e:
                logger.warning(f"[WARN] Impossible d'initialiser le RAG: {e}")

        # Configuration adaptative CPU — détecte automatiquement les cores disponibles
        _cpu = os.cpu_count() or 8
        _worker_threads = max(_cpu - 2, 4)       # réserver 2 cores pour OS/Flask
        _chat_threads   = max(_cpu - 2, 4)       # chat aussi rapide que possible

        self.model_configs = {
            'default': {
                'temperature': 0.2,
                'top_p': 0.85,
                'top_k': 40,
                'max_tokens': 4096,
                'repeat_penalty': 1.1,
                'stop': ["<|im_end|>", "<|im_start|>", "<|endoftext|>"],
                'threads': _worker_threads
            },
            'chat': {
                'temperature': 0.3,
                'top_p': 0.85,
                'max_tokens': 1200,
                'threads': _chat_threads,
                'repeat_penalty': 1.1,
                'top_k': 40,
                'stop': ["<|im_end|>", "<|im_start|>", "<|endoftext|>"]
            },
            'economique_mode': {
                'temperature': 0.15,
                'top_p': 0.9,
                'top_k': 30,
                'max_tokens': 3072,
                'repeat_penalty': 1.1,
                'stop': ["<|im_end|>", "<|im_start|>", "<|endoftext|>"],
                'threads': _worker_threads
            }
        }
        logger.info(f"[LLAMA] Qwen3.5-9B — {_cpu} cores, {_worker_threads} threads")
    
    def test_connection(self) -> Tuple[bool, str]:
        """Teste la connexion au serveur Llama"""
        try:
            start_time = time.time()
            response = requests.get(
                f"{self.endpoint}/health",
                timeout=15
            )
            response_time = time.time() - start_time
            
            if response.status_code == 200:
                logger.info(f"[OK] Connexion Qwen3.5-9B établie ({response_time:.2f}s)")
                return True, f"Connecté ({response_time:.2f}s)"
            else:
                logger.warning(f"[WARN] Serveur Qwen3.5-9B répond avec statut {response.status_code}")
                return False, f"Statut {response.status_code}"
                
        except requests.exceptions.ConnectionError:
            logger.error("[ERROR] Impossible de se connecter au serveur Qwen3.5-9B")
            return False, "Erreur de connexion"
        except requests.exceptions.Timeout:
            logger.error("⏱ Timeout de connexion au serveur Qwen3.5-9B")
            return False, "Timeout de connexion"
        except Exception as e:
            logger.error(f"[ERROR] Erreur inattendue lors du test de connexion: {e}")
            return False, f"Erreur: {str(e)}"
    
    def _build_chat_prompt(self, system_prompt: str, user_prompt: str) -> str:
        """Construit le prompt au format Qwen3 ChatML — /no_think désactive le CoT"""
        # Format Qwen3 ChatML : <|im_start|>system/user/assistant + <|im_end|>
        # /no_think empêche Qwen3.5 de générer des tokens <think> avant la réponse
        # On prefill l'assistant pour bloquer tout <think> residuel
        return (
            f"<|im_start|>system\n{system_prompt}\n/no_think<|im_end|>\n"
            f"<|im_start|>user\n{user_prompt}<|im_end|>\n"
            f"<|im_start|>assistant\n"
        )
    
    def _build_geopolitique_prompt(self, articles: List[Dict], context: Dict) -> Tuple[str, str]:
        """Construit le prompt pour analyse géopolitique - FORMAT PHI-3 avec RAG"""

        # Construire le contexte enrichi si RAG disponible
        rag_context = None
        if self.rag_context_builder:
            try:
                logger.info("[RAG] Construction du contexte enrichi...")
                query = context.get('theme_name', '') or context.get('period', '')
                rag_context = self.rag_context_builder.build_enriched_context(articles, query)
                logger.info(f"[RAG] Contexte enrichi: {len(rag_context['main_articles'])} articles principaux, {len(rag_context['entities'].get('countries', []))} pays identifies")
            except Exception as e:
                logger.warning(f"[WARN] Erreur construction contexte RAG: {e}")
                rag_context = None

        sentiment_summary = self._build_sentiment_summary(context)
        articles_summary = self._build_articles_summary(articles)
        themes_text = self._build_themes_text(context)
        
        system_prompt = """Tu es un analyste géopolitique senior avec 20 ans d'expérience.
Ta mission : produire des rapports d'analyse de niveau académique et stratégique.

DIRECTIVES ANALYTIQUES OBLIGATOIRES :
1. CAUSALITÉ : Pour chaque événement, explique les causes profondes (historiques, économiques, identitaires).
2. PROBABILITÉS : Chiffre tes estimations (ex: "probabilité élevée ~70%", "risque modéré ~40%").
3. SCÉNARIOS : Propose systématiquement 2-3 scénarios d'évolution (optimiste, réaliste, pessimiste).
4. ACTEURS : Identifie les acteurs étatiques ET non-étatiques avec leurs intérêts divergents.
5. INTERDÉPENDANCES : Montre comment les crises s'influencent mutuellement.
6. SOURCES : Cite les articles pertinents en appui de tes analyses.

FORMAT : Markdown structuré, titres ## et ###, listes à puces, **gras** pour les points clés.
LANGUE : Français académique et précis. Longueur : 800-1200 mots."""

        # Construire section RAG enrichie
        rag_section = ""
        if rag_context:
            rag_section = self._build_rag_section(rag_context)

        user_prompt = f"""Analyse les {len(articles)} articles ci-dessous et produis un rapport géopolitique structuré de 800-1200 mots.

CONTEXTE DE L'ANALYSE :
• Période : {context.get('period', 'Non spécifiée')}
• Thèmes : {themes_text}
• Tonalité médiatique : {sentiment_summary}
{rag_section}
CORPUS D'ARTICLES ({len(articles)} sources) :
{articles_summary}

═══════════════════════════════
RAPPORT GÉOPOLITIQUE DEMANDÉ :
═══════════════════════════════

## 1. SYNTHÈSE EXÉCUTIVE
Résume en 2-3 paragraphes les dynamiques géopolitiques majeures identifiées.
Indique le niveau de tension global (faible / modéré / élevé / critique).

## 2. ANALYSE DES TENDANCES STRUCTURELLES
Pour chacune des 3-4 tendances majeures :
### [Nom de la tendance]
- **Causes profondes** : (historiques, économiques, identitaires)
- **Acteurs clés** : (États, organisations, personnalités)
- **Probabilité d'aggravation** : ~XX% — justification
- **Interdépendances** : liens avec d'autres crises

## 3. ZONES DE TENSION ET CONFLITS ACTIFS
- Cartographie des foyers de crise
- Évolution récente et trajectoire
- **Risque d'escalade** : (faible ~20% / modéré ~45% / élevé ~75%)

## 4. RAPPORTS DE FORCE STRATÉGIQUES
- Stratégies des grandes puissances (USA, Chine, Russie, UE)
- Acteurs non-étatiques influents
- Dynamiques d'alliances et fractures

## 5. SCÉNARIOS D'ÉVOLUTION (3 MOIS)
### Scénario optimiste (~XX% de probabilité)
[Description]
### Scénario réaliste (~XX% de probabilité)
[Description]
### Scénario pessimiste (~XX% de probabilité)
[Description]

## 6. RECOMMANDATIONS DE VEILLE
- 3-5 indicateurs à surveiller en priorité
- Événements déclencheurs potentiels

Commence directement par "## 1. SYNTHÈSE EXÉCUTIVE" sans introduction."""

        return system_prompt, user_prompt

    def _build_rag_section(self, rag_context: Dict) -> str:
        """Construit la section enrichie RAG pour le prompt"""

        section = "\n═══════════════════════════════════════════════════════════════\n"
        section += "CONTEXTE ENRICHI (ANALYSE INTELLIGENTE DES ARTICLES)\n"
        section += "═══════════════════════════════════════════════════════════════\n\n"

        # Résumé contextuel
        if rag_context.get('context_summary'):
            section += rag_context['context_summary'] + "\n\n"

        # Acteurs principaux
        entities = rag_context.get('entities', {})
        if any(entities.values()):
            section += "ACTEURS CLÉS IDENTIFIÉS:\n"

            if entities.get('countries'):
                section += f"• Pays: {', '.join(entities['countries'][:8])}\n"

            if entities.get('organizations'):
                section += f"• Organisations: {', '.join(entities['organizations'][:5])}\n"

            if entities.get('persons'):
                section += f"• Personnalités: {', '.join(entities['persons'][:5])}\n"

            section += "\n"

        timeline = rag_context.get('timeline', [])
        if timeline:
            section += "CHRONOLOGIE DES ÉVÉNEMENTS:\n"
            for event in timeline[:8]:
                # Raccourcir les titres d'événements
                title = event['title'][:80] + "..." if len(event['title']) > 80 else event['title']
                section += f"• {event['date_display']}: {title}\n"
            section += "\n"

        keywords = rag_context.get('keywords', [])
        if keywords:
            section += f"THÈMES ÉMERGENTS: {', '.join(keywords[:12])}\n\n"

        wikipedia = rag_context.get('wikipedia_enrichments', {})
        if wikipedia:
            section += "CONTEXTE WIKIPEDIA:\n"
            total_enrichments = 0
            for entity_type, enrichments in wikipedia.items():
                if enrichments and total_enrichments < 5:
                    for enrichment in enrichments[:2]:
                        entity_name = enrichment.get('entity', 'N/A')
                        summary = enrichment.get('summary', '')[:250]
                        if summary:
                            section += f"• {entity_name}: {summary}...\n"
                            total_enrichments += 1
                            if total_enrichments >= 5:
                                break
            section += "\n"

        # Distribution des sources
        sources = rag_context.get('sources_distribution', {})
        if sources:
            section += "SOURCES: "
            source_list = [f"{source} ({count})" for source, count in list(sources.items())[:5]]
            section += ", ".join(source_list) + "\n\n"

        section += "═══════════════════════════════════════════════════════════════\n\n"

        return section

    def _build_economique_prompt(self, articles: List[Dict], context: Dict) -> Tuple[str, str]:
        """Construit le prompt pour analyse économique - FORMAT PHI-3"""
        
        articles_summary = self._build_articles_summary(articles)
        
        system_prompt = """Tu es un analyste économique spécialisé dans l'analyse des marchés et politiques économiques.
Produis des analyses factuelles basées sur les données fournies, sans spéculation."""

        user_prompt = f"""Analyse économique des articles suivants:

CONTEXTE:
• Période: {context.get('period', 'Non spécifiée')}
• Articles analysés: {len(articles)}

ARTICLES:
{articles_summary}

PRODUIS UN RAPPORT ÉCONOMIQUE STRUCTURÉ:

## 1. INDICATEURS MACROÉCONOMIQUES
- Tendances de croissance, inflation, commerce
- Dynamiques des marchés financiers

## 2. POLITIQUES ÉCONOMIQUES
- Décisions politiques majeures
- Impacts sur l'économie réelle

## 3. RISQUES SYSTÉMIQUES
- Dettes souveraines, déséquilibres
- Dépendances stratégiques

## 4. RECOMMANDATIONS OPÉRATIONNELLES
- Stratégies d'adaptation
- Opportunités d'investissement

Base ton analyse sur les données fournies.
Longueur: 600-900 mots."""
        
        return system_prompt, user_prompt
    
    def _build_securite_prompt(self, articles: List[Dict], context: Dict) -> Tuple[str, str]:
        """Construit le prompt pour analyse sécurité - FORMAT PHI-3"""

        articles_summary = self._build_articles_summary(articles[:8])
        
        system_prompt = """Tu es un analyste en sécurité géopolitique. 
Produis des briefings factuels et opérationnels basés sur les informations disponibles."""

        user_prompt = f"""Briefing sécuritaire basé sur les articles:

CONTEXTE:
Période: {context.get('period', 'Non spécifiée')}
Articles: {len(articles)}

INFORMATIONS:
{articles_summary}

STRUCTURE DU BRIEFING:

## 1. ÉVALUATION DES MENACES IMMÉDIATES
- Menaces terroristes, cyberattaques, conflits
- Niveau d'alerte par région

## 2. DYNAMIQUES DES ACTEURS NON-ÉTATIQUES
- Groupes armés, organisations criminelles
- Capacités et intentions

## 3. CAPACITÉS DÉFENSIVES
- Mesures de sécurité déployées
- Gaps capacitaires identifiés

## 4. RECOMMANDATIONS OPÉRATIONNELLES
- Mesures de protection immédiates
- Zones à sécuriser en priorité

Ton professionnel et factuel. 600-800 mots."""
        
        return system_prompt, user_prompt
    
    def _build_synthese_prompt(self, articles: List[Dict], context: Dict) -> Tuple[str, str]:
        """Construit le prompt pour synthèse hebdomadaire - FORMAT PHI-3"""

        articles_summary = self._build_articles_summary(articles[:10])
        
        system_prompt = """Tu es un analyste de veille médiatique. 
Produis des synthèses concises et informatives des actualités de la semaine."""

        user_prompt = f"""Synthèse hebdomadaire des actualités:

PÉRIODE: {context.get('period', 'Dernière semaine')}
{len(articles)} articles analysés

FAITS SAILLANTS:
{articles_summary}

PRODUIS UNE SYNTHÈSE STRUCTURÉE:

## 1. ÉVÉNEMENTS MAJEURS DE LA SEMAINE
[3-5 événements maximum]

## 2. TENDANCES SIGNIFICATIVES
- Évolutions politiques, économiques, sociales

## 3. ANALYSE GÉOPOLITIQUE
- Équilibres de pouvoir et relations internationales

## 4. PERSPECTIVES ET AGENDA
- Événements à surveiller la semaine prochaine

Style concis et informatif. 300-500 mots."""
        
        return system_prompt, user_prompt
    
    def _build_sentiment_summary(self, context: Dict) -> str:
        """Construit le résumé des sentiments"""
        positive = context.get('sentiment_positive', 0)
        negative = context.get('sentiment_negative', 0)
        neutral = context.get('sentiment_neutral', 0)
        neutral_positive = context.get('sentiment_neutral_positive', 0)
        neutral_negative = context.get('sentiment_neutral_negative', 0)
        total = context.get('total_articles', 1)
        
        return f"""
• Positifs: {positive} ({positive/total*100:.1f}%)
• Légèrement positifs: {neutral_positive} ({neutral_positive/total*100:.1f}%)
• Neutres: {neutral} ({neutral/total*100:.1f}%)
• Légèrement négatifs: {neutral_negative} ({neutral_negative/total*100:.1f}%)
• Négatifs: {negative} ({negative/total*100:.1f}%)"""
    
    def _build_articles_summary(self, articles: List[Dict], max_articles: int = 8) -> str:
        """Construit le résumé des articles avec extraits de contenu pour analyse enrichie"""
        if not articles:
            return "Aucun article significatif à analyser."

        summary = []
        for i, article in enumerate(articles[:max_articles]):
            source = article.get('source', 'Source inconnue')
            sentiment = article.get('detailed_sentiment') or article.get('sentiment_type') or article.get('sentiment', 'neutral')
            title = article['title'][:100] + "..." if len(article['title']) > 100 else article['title']

            # Inclure un extrait de contenu si disponible (200 chars max)
            content_excerpt = ""
            for field in ('content', 'description', 'summary', 'text'):
                raw = article.get(field, '')
                if raw and len(raw) > 30:
                    content_excerpt = f"\n   → {raw[:200].strip()}..."
                    break

            summary.append(f"{i+1}. [{sentiment.upper()}] {title} [{source}]{content_excerpt}")

        return "\n".join(summary)
    
    def _build_themes_text(self, context: Dict) -> str:
        """Construit le texte des thèmes"""
        themes = context.get('themes', [])
        if not themes:
            return "Tous thèmes confondus"
        return ", ".join(themes[:3]) if isinstance(themes, list) else str(themes)  # Limité à 3 thèmes
    
    def _debug_response(self, raw_response: str, cleaned_response: str):
        """Affiche des informations de débogage sur la réponse"""
        logger.info("🐛 DÉBOGAGE RÉPONSE PHI-3:")
        logger.info(f"📏 Brut: {len(raw_response)} caractères")
        logger.info(f"📏 Nettoyé: {len(cleaned_response)} caractères")
        logger.info(f"📄 Début brut: {raw_response[:200]}...")
        logger.info(f"📄 Début nettoyé: {cleaned_response[:200]}...")

        # Sauvegarder pour analyse
        try:
            with open("debug_phi_response.txt", "w", encoding="utf-8") as f:
                f.write("=== RÉPONSE BRUTE ===\n")
                f.write(raw_response)
                f.write("\n\n=== RÉPONSE NETTOYÉE ===\n")
                f.write(cleaned_response)
            logger.info("💾 Réponse sauvegardée dans debug_phi_response.txt")
        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde debug: {e}")
    
    def _clean_response(self, text: str) -> str:
        """Nettoie la réponse Qwen3.5 - VERSION AMÉLIORÉE"""
        if not text:
            return ""

        # Supprimer toutes les balises ChatML possibles (format Qwen3 et anciens formats)
        for tok in ['<|im_start|>system', '<|im_start|>user', '<|im_start|>assistant',
                    '<|im_start|>', '<|im_end|>', '<|system|>', '<|user|>', '<|assistant|>',
                    '</|assistant|>', '<|end|>', '<|endoftext|>']:
            text = text.replace(tok, '')

        # Nettoyer ligne par ligne
        lines = text.split('\n')
        clean_lines = []
        seen_content = set()  # Pour éviter les répétitions

        for line in lines:
            clean_line = line.strip()

            # Ignorer les lignes vides
            if not clean_line:
                continue

            # Ignorer les répétitions de prompt système
            if any(marker in clean_line for marker in [
                "Tu es un analyste", "DIRECTIVES CRITIQUES",
                "Base ton analyse", "STRUCTURE DEMANDÉE",
                "SYSTÈME:", "USER:", "ASSISTANT:"
            ]):
                continue

            # Détecter les lignes de réflexion/pensée (commençant par <think> ou <thinking>)
            if clean_line.startswith('<think>') or clean_line.startswith('<thinking>'):
                continue

            # Éviter les répétitions exactes de lignes
            line_hash = hash(clean_line)
            if line_hash in seen_content:
                continue
            seen_content.add(line_hash)

            # Garder la ligne
            clean_lines.append(clean_line)

        result = '\n'.join(clean_lines).strip()

        # Si le résultat est bizarre (trop court ou contient encore des balises), méthode de secours
        if len(result) < 50 or ('<' in result and '>' in result):
            # Prendre tout après le dernier token assistant (Qwen3 ou anciens formats)
            for marker in ['<|im_start|>assistant', '<|assistant|>', '</|assistant|>', '<|user|>']:
                if marker in text:
                    parts = text.split(marker)
                    if len(parts) > 1:
                        result = parts[-1].strip()
                        for tok in ['<|im_start|>system', '<|im_start|>user', '<|im_start|>assistant',
                                    '<|im_start|>', '<|im_end|>', '<|system|>', '<|user|>', '<|assistant|>',
                                    '</|assistant|>', '<|end|>', '<|endoftext|>']:
                            result = result.replace(tok, '')
                        break

        logger.info(f"[TOOL] Nettoyage: {len(text)} → {len(result)} caractères")
        return result
    
    def _validate_response(self, text: str, min_length: int = 100) -> bool:
        """Valide que la réponse est utilisable - VERSION ASSOUPLIE"""
        if not text or len(text) < min_length:
            logger.warning(f"[ERROR] Réponse trop courte: {len(text)} caractères")
            return False
        
        # Vérifier que ce n'est pas une répétition du prompt système
        prompt_indicators = [
            "Tu es un analyste géopolitique professionnel",
            "DIRECTIVES CRITIQUES:",
            "Base ton analyse UNIQUEMENT", 
            "STRUCTURE DEMANDÉE:",
            "[INST]", "[/INST]"
        ]
        
        for indicator in prompt_indicators:
            if indicator in text[:500]:  # Vérifier seulement le début
                logger.warning(f"[ERROR] Réponse contient du prompt système: {indicator}")
                return False
        
        # Vérifier qu'il y a du contenu substantiel
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        if len(lines) < 3:
            logger.warning("[ERROR] Pas assez de lignes de contenu")
            return False
            
        logger.info(f"[OK] Réponse validée: {len(text)} caractères, {len(lines)} lignes")
        return True
    
    def _make_llama_request(self, system_prompt: str, user_prompt: str, config: Dict) -> Dict:
        """Effectue la requête vers le serveur Llama - VERSION AVEC DÉBOGAGE"""
        
        # Construction du prompt au format Qwen3.5 ChatML
        full_prompt = self._build_chat_prompt(system_prompt, user_prompt)
        
        request_data = {
            "prompt": full_prompt,
            "temperature": config.get('temperature', 0.1),
            "top_p": config.get('top_p', 0.8),
            "top_k": config.get('top_k', 40),
            "max_tokens": config.get('max_tokens', 3072),
            "repeat_penalty": config.get('repeat_penalty', 1.1),
            "stop": config.get('stop', ["<|end|>", "<|endoftext|>", "<|user|>"]),
            "stream": False,
            "threads": config.get('threads', 10)
        }
        
        for attempt in range(self.max_retries):
            try:
                logger.info(f"🦙 Tentative {attempt + 1}/{self.max_retries} vers {self.endpoint}")
                logger.info(f"[DATA] Configuration: {config.get('max_tokens')} tokens, temp {config.get('temperature')}")
                
                response = requests.post(
                    f"{self.endpoint}/completion",
                    json=request_data,
                    headers={"Content-Type": "application/json"},
                    timeout=self.timeout
                )
                
                if response.status_code == 200:
                    data = response.json()
                    raw_response = data.get('content', '').strip()
                    
                    # NETTOYAGE
                    analysis_text = self._clean_response(raw_response)
                    
                    # DÉBOGAGE
                    self._debug_response(raw_response, analysis_text)
                    
                    if self._validate_response(analysis_text):
                        logger.info(f"[OK] Réponse Qwen3.5-9B valide ({len(analysis_text)} caractères)")
                        return {
                            'success': True,
                            'analysis': analysis_text,
                            'model_used': data.get('model', 'Qwen3.5-9B-UD-Q2_K_XL'),
                            'prompt_tokens': len(full_prompt.split()),
                            'completion_tokens': len(analysis_text.split()),
                            'config_used': config
                        }
                    else:
                        logger.warning("[WARN] Réponse Qwen3.5-9B invalide selon les critères")
                        # SAUVEGARDER MÊME EN CAS D'ÉCHEC POUR ANALYSE
                        try:
                            with open("failed_response.txt", "w", encoding="utf-8") as f:
                                f.write(f"Prompt: {user_prompt}\n\n")
                                f.write(f"Réponse brute: {raw_response}\n\n")
                                f.write(f"Réponse nettoyée: {analysis_text}")
                            logger.info("💾 Échec sauvegardé dans failed_response.txt")
                        except Exception as e:
                            logger.error(f"[ERROR] Erreur sauvegarde échec: {e}")
                            
                        if attempt < self.max_retries - 1:
                            time.sleep(self.retry_delay * (attempt + 1))
                            continue
                        else:
                            raise Exception("Réponse invalide après tous les essais")
                
                else:
                    logger.error(f"[ERROR] Erreur HTTP {response.status_code}")
                    if attempt < self.max_retries - 1:
                        time.sleep(self.retry_delay * (attempt + 1))
                        continue
                    else:
                        raise Exception(f"Erreur HTTP {response.status_code}")
                        
            except requests.Timeout:
                logger.error(f"⏱ Timeout lors de la tentative {attempt + 1}")
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay * (attempt + 1))
                    continue
                else:
                    raise Exception("Timeout après tous les essais")
                    
            except Exception as e:
                logger.error(f"[ERROR] Erreur lors de la tentative {attempt + 1}: {e}")
                if attempt < self.max_retries - 1:
                    time.sleep(self.retry_delay * (attempt + 1))
                    continue
                else:
                    raise
        
        raise Exception("Échec après tous les essais de reconnexion")
    
    def _select_relevant_articles(self, articles: List[Dict], report_type: str, max_articles: int = 8) -> List[Dict]:
        """Sélectionne les articles les plus pertinents pour l'analyse (max 8)"""
        if len(articles) <= max_articles:
            return articles

        # Prioriser les articles récents et avec sentiment marqué
        scored_articles = []
        for article in articles:
            score = 0
            # Bonus pour les articles récents
            if 'pub_date' in article:
                score += 10

            # Bonus pour les sentiments marqués (positif ou négatif)
            sentiment = article.get('detailed_sentiment') or article.get('sentiment_type') or article.get('sentiment', 'neutral')
            if sentiment in ['positive', 'negative']:
                score += 5
            elif sentiment in ['neutral_positive', 'neutral_negative']:
                score += 2

            # Bonus selon le type de rapport
            if report_type in article.get('title', '').lower():
                score += 3

            scored_articles.append((score, article))

        # Trier par score et prendre les meilleurs
        scored_articles.sort(key=lambda x: x[0], reverse=True)
        return [article for score, article in scored_articles[:max_articles]]
    
    def generate_analysis(self, report_type: str, articles: List[Dict],
                         context: Dict) -> Dict:
        """
        Génère une analyse avec Qwen3.5-9B avec gestion robuste des erreurs
        """
        
        # Vérifier la connexion
        connection_ok, connection_msg = self.test_connection()
        if not connection_ok:
            logger.warning(f"[WARN] Serveur Qwen3.5-9B inaccessible - {connection_msg}")
            return {
                'success': False,
                'error': f'Serveur Qwen3.5-9B inaccessible: {connection_msg}',
                'analysis': self._generate_fallback_analysis(report_type, articles, context),
                'connection_status': connection_msg,
                'model_used': 'fallback'
            }
        
        try:
            # Sélectionner les articles les plus pertinents (optimisation CPU)
            relevant_articles = self._select_relevant_articles(articles, report_type)
            
            # Construire le prompt selon le type
            if report_type == 'geopolitique':
                system_prompt, user_prompt = self._build_geopolitique_prompt(relevant_articles, context)
            elif report_type == 'economique':
                system_prompt, user_prompt = self._build_economique_prompt(relevant_articles, context)
            elif report_type == 'securite':
                system_prompt, user_prompt = self._build_securite_prompt(relevant_articles, context)
            elif report_type == 'synthese':
                system_prompt, user_prompt = self._build_synthese_prompt(relevant_articles, context)
            else:
                system_prompt, user_prompt = self._build_geopolitique_prompt(relevant_articles, context)
            
            # Configuration du modèle
            model_config = self.model_configs.get(report_type, self.model_configs['default'])
            
            logger.info(f"🦙 Génération d'analyse {report_type} avec {len(relevant_articles)} articles")
            
            # Appel au serveur
            result = self._make_llama_request(system_prompt, user_prompt, model_config)
            
            logger.info(f"[OK] Analyse {report_type} générée avec succès")
            return result
            
        except Exception as e:
            logger.error(f"[ERROR] Erreur critique lors de la génération: {e}")
            return {
                'success': False,
                'error': f'Erreur de génération: {str(e)}',
                'analysis': self._generate_fallback_analysis(report_type, articles, context),
                'connection_status': 'Erreur pendant la génération',
                'model_used': 'fallback'
            }
    
    def _generate_fallback_analysis(self, report_type: str, 
                                    articles: List[Dict],
                                    context: Dict) -> str:
        """
        Génère une analyse de secours détaillée (mode dégradé)
        """
        
        sentiment_counts = {
            'positive': 0, 'negative': 0, 'neutral': 0, 
            'neutral_positive': 0, 'neutral_negative': 0
        }
        
        sources = {}
        themes = context.get('themes', [])
        
        for article in articles:
            sentiment = article.get('detailed_sentiment') or article.get('sentiment_type') or article.get('sentiment', 'neutral')
            sentiment_counts[sentiment] = sentiment_counts.get(sentiment, 0) + 1
            
            source = article.get('source', 'Source inconnue')
            sources[source] = sources.get(source, 0) + 1
        
        total_articles = len(articles)
        
        top_sources = sorted(sources.items(), key=lambda x: x[1], reverse=True)[:5]
        recent_articles = sorted(articles, key=lambda x: x.get('pub_date', ''), reverse=True)[:5]
        
        analysis = f"""
## RAPPORT {report_type.upper()} - MODE DÉGRADÉ

**[WARN] NOTE:** Ce rapport a été généré en mode dégradé. Le serveur d'analyse IA Qwen3.5-9B est temporairement indisponible.

### [DATA] MÉTRIQUES GLOBALES

**Période analysée:** {context.get('period', 'Non spécifiée')}  
**Articles traités:** {total_articles}  
**Thèmes couverts:** {', '.join(themes) if themes else 'Tous thèmes'}

### [CHART] ANALYSE DES SENTIMENTS

| Catégorie | Nombre | Pourcentage |
|-----------|--------|-------------|
| 🔴 Négatif | {sentiment_counts['negative']} | {sentiment_counts['negative']/total_articles*100:.1f}% |
| 🟡 Légèrement négatif | {sentiment_counts['neutral_negative']} | {sentiment_counts['neutral_negative']/total_articles*100:.1f}% |
| ⚪ Neutre | {sentiment_counts['neutral']} | {sentiment_counts['neutral']/total_articles*100:.1f}% |
| 🟢 Légèrement positif | {sentiment_counts['neutral_positive']} | {sentiment_counts['neutral_positive']/total_articles*100:.1f}% |
| 🟢 Positif | {sentiment_counts['positive']} | {sentiment_counts['positive']/total_articles*100:.1f}% |

### 📰 SOURCES PRINCIPALES

{chr(10).join([f'{i+1}. **{source}** - {count} article(s)' for i, (source, count) in enumerate(top_sources)])}

### [TARGET] ARTICLES RÉCENTS

{chr(10).join([f'{i+1}. **{article["title"]}** ({article.get("source", "Source inconnue")}) - {article.get("pub_date", "Date inconnue")}' for i, article in enumerate(recent_articles)])}

### [TOOL] DIAGNOSTIC

Pour rétablir l'analyse IA :
1. Vérifiez le serveur Qwen3.5-9B : `./llama-server -m models/Qwen3.5-9B-UD-Q2_K_XL.gguf`
2. Testez la connexion : `http://localhost:8080/health`
3. Relancez l'analyse une fois le serveur rétabli

---
*Rapport généré automatiquement par GEOPOL Analytics - {datetime.now().strftime('%d/%m/%Y à %H:%M')} - Mode dégradé*
"""
        
        return analysis


    def stream_completion(self, full_prompt: str, config_name: str = 'default'):
        """
        Génère une complétion en mode streaming à partir d'un prompt complet.

        Args:
            full_prompt (str): Le prompt complet, déjà formaté.
            config_name (str): Le nom de la configuration du modèle à utiliser.

        Yields:
            str: Chunks de texte de la réponse.
        """
        model_config = self.model_configs.get(config_name, self.model_configs['default'])

        request_data = {
            "prompt": full_prompt,
            "temperature": model_config.get('temperature', 0.2),
            "top_p": model_config.get('top_p', 0.8),
            "top_k": model_config.get('top_k', 40),
            "max_tokens": model_config.get('max_tokens', 3072),
            "repeat_penalty": model_config.get('repeat_penalty', 1.1),
            "stop": model_config.get('stop', ["<|im_end|>", "<|im_start|>", "<|endoftext|>"]),
            "stream": True,
            "threads": model_config.get('threads', 4)
        }

        try:
            logger.info(f"🦙 Lancement du stream vers {self.endpoint} avec config '{config_name}'")
            response = requests.post(
                f"{self.endpoint}/completion",
                json=request_data,
                headers={"Content-Type": "application/json"},
                stream=True,
                timeout=self.timeout
            )
            response.raise_for_status()

            # Itérer sur la réponse en streaming
            for line in response.iter_lines():
                if line:
                    decoded_line = line.decode('utf-8')
                    if decoded_line.startswith('data: '):
                        try:
                            json_data = json.loads(decoded_line[6:])
                            content = json_data.get('content', '')
                            if content:
                                yield content
                        except json.JSONDecodeError:
                            logger.warning(f"Impossible de décoder la ligne JSON du stream: {decoded_line}")
                            continue
        
        except requests.exceptions.RequestException as e:
            logger.error(f"Erreur de streaming depuis Llama: {e}")
            yield f"ERREUR: Impossible de se connecter au serveur Llama. ({e})"
        except Exception as e:
            logger.error(f"Erreur inattendue pendant le streaming: {e}", exc_info=True)
            yield f"ERREUR: Une erreur inattendue est survenue. ({e})"


    # Nouvelle methode pour le chat (miaou-miaou a l'ecran) simple

# Dans LlamaClient - Mettre à jour generate_chat_response
    def generate_chat_response(self, user_message: str, context: Dict = None) -> Dict:
        """Génère une réponse de chat simple pour l'assistant - VERSION CORRIGÉE + RAG"""
        try:
            # Test de connexion d'abord
            connected, message = self.test_connection()
            if not connected:
                logger.warning(f"[ERROR] Serveur Qwen3.5-9B inaccessible: {message}")
                return {
                    'success': False,
                    'error': f'Serveur Qwen3.5-9B inaccessible: {message}',
                    'response': self._get_fallback_chat_response(user_message),
                    'connection_status': message
                }

            # ── Injection RAG : chercher les articles pertinents ──────
            rag_section = ""
            if self.rag_context_builder:
                try:
                    articles = self._search_articles_for_chat(user_message)
                    if articles:
                        rag_context = self.rag_context_builder.build_enriched_context(articles, query=user_message)
                        rag_section = self._build_rag_section(rag_context)
                        logger.info(f"[CHAT-RAG] {len(articles)} articles injectés dans le contexte")
                except Exception as e:
                    logger.warning(f"[CHAT-RAG] Erreur enrichissement: {e}")

            # Prompt pour l'assistant — /no_think désactive le CoT interne de Qwen3
            system_prompt = (
                "Tu es GEOPOL Assistant, un expert en géopolitique et analyse économique.\n"
                "Tu as accès aux articles et données récentes via le système RAG ci-dessous.\n"
                "Base tes réponses sur ces données récentes quand elles sont pertinentes.\n"
                "Sois concis, utile et factuel. Réponds en français de manière structurée.\n"
                "/no_think"
            )
            if rag_section:
                system_prompt += "\n\n" + rag_section

            # Construction du prompt au format Qwen3 ChatML
            full_prompt = (
                f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
                f"<|im_start|>user\n{user_message}<|im_end|>\n"
                f"<|im_start|>assistant\n"
            )

            # Utiliser la configuration chat (régulation contexte)
            chat_config = self.model_configs.get('chat', {})

            request_data = {
                "prompt": full_prompt,
                "temperature": chat_config.get('temperature', 0.2),
                "top_p": chat_config.get('top_p', 0.8),
                "top_k": chat_config.get('top_k', 40),
                "max_tokens": chat_config.get('max_tokens', 800),  # Régulé à 800 pour éviter erreurs
                "repeat_penalty": chat_config.get('repeat_penalty', 1.1),
                "stop": ["<|im_end|>", "<|im_start|>", "<|endoftext|>"],
                "stream": False,
                "threads": chat_config.get('threads', 6)
            }
            
            logger.info(f"[CHAT] Chat Qwen3.5-9B - Message: {user_message[:100]}...")
            
            try:
                response = requests.post(
                    f"{self.endpoint}/completion",
                    json=request_data,
                    headers={"Content-Type": "application/json"},
                    timeout=120  # Augmenté à 120s pour CPU sans GPU
                )
                
                if response.status_code == 200:
                    data = response.json()
                    raw_response = data.get('content', '').strip()
                    
                    # Nettoyer la réponse
                    cleaned_response = self._clean_chat_response(raw_response)
                    
                    if cleaned_response and len(cleaned_response) > 10:
                        logger.info(f"[OK] Réponse chat générée ({len(cleaned_response)} caractères)")
                        return {
                            'success': True,
                            'response': cleaned_response,
                            'model_used': data.get('model', 'Qwen3.5-9B-UD-Q2_K_XL'),
                            'timestamp': datetime.now().isoformat()
                        }
                    else:
                        logger.warning("[WARN] Réponse chat vide ou trop courte")
                        raise Exception("Réponse vide")
                        
                else:
                    logger.error(f"[ERROR] Erreur HTTP {response.status_code}")
                    raise Exception(f"Erreur HTTP {response.status_code}")
                    
            except requests.Timeout:
                logger.error("⏱ Timeout lors du chat")
                raise Exception("Le serveur Qwen3.5-9B met trop de temps à répondre")
                
        except Exception as e:
            logger.error(f"[ERROR] Erreur génération chat: {e}")
            return {
                'success': False,
                'error': str(e),
                'response': self._get_fallback_chat_response(user_message),
                'connection_status': 'Erreur pendant la génération'
            }
    
    def _search_articles_for_chat(self, query: str, max_results: int = 15) -> list:
        """Recherche les articles récents pertinents pour le contexte chat."""
        import sqlite3
        import re

        db_path = getattr(self.rag_context_builder, 'db_path', None)
        if not db_path or not os.path.isfile(db_path):
            return []

        # Extraire les mots-clés significatifs (>3 chars, pas de stop words)
        stop = {'pour', 'dans', 'avec', 'plus', 'sont', 'cette', 'quel', 'quels',
                'quelle', 'quelles', 'comment', 'pourquoi', 'est-ce', 'faire',
                'peut', 'nous', 'vous', 'leur', 'entre', 'comme', 'aussi'}
        words = [w for w in re.findall(r'\w{3,}', query.lower()) if w not in stop]
        if not words:
            words = re.findall(r'\w{3,}', query.lower())[:3]
        if not words:
            return []

        try:
            conn = sqlite3.connect(db_path, timeout=5)
            conn.row_factory = sqlite3.Row

            # Recherche par LIKE sur titre + contenu, articles des 7 derniers jours
            where_clauses = [f"(title LIKE ? OR content LIKE ?)" for _ in words[:5]]
            params = []
            for w in words[:5]:
                params.extend([f'%{w}%', f'%{w}%'])

            sql = (
                f"SELECT title, content, pub_date, feed_url, link "
                f"FROM articles "
                f"WHERE pub_date >= datetime('now', '-7 days') "
                f"AND ({' OR '.join(where_clauses)}) "
                f"ORDER BY pub_date DESC LIMIT {max_results}"
            )
            rows = conn.execute(sql, params).fetchall()
            conn.close()

            articles = []
            for r in rows:
                content = (r['content'] or '')[:500]
                articles.append({
                    'title': r['title'] or '',
                    'content': content,
                    'pub_date': r['pub_date'] or '',
                    'source': r['feed_url'] or '',
                    'link': r['link'] or ''
                })

            logger.info(f"[CHAT-RAG] Recherche '{' '.join(words[:3])}' → {len(articles)} articles")
            return articles

        except Exception as e:
            logger.warning(f"[CHAT-RAG] Erreur recherche articles: {e}")
            return []

    def _get_fallback_chat_response(self, user_message: str) -> str:
        """Réponses de fallback pour le chat"""
        fallback_responses = [
            "Je suis désolé, mon service d'analyse est temporairement indisponible. Vous pouvez consulter les tableaux de bord économiques qui sont pleinement fonctionnels.",
            "Mon système de réponse intelligente est en maintenance. En attendant, vous pouvez consulter les rapports d'analyse générés précédemment.",
            "Je rencontre des difficultés techniques pour accéder à mon moteur d'analyse. Les données géopolitiques sont toutefois disponibles dans les sections dédiées.",
            "Le serveur Qwen3.5-9B n'est pas accessible actuellement. Vous pouvez essayer de rafraîchir la page ou réessayer dans quelques minutes.",
            "Pour le moment, je ne peux pas accéder à mon intelligence artificielle. Mais vous pouvez utiliser les outils d'analyse disponibles dans GEOPOL Analytics."
        ]
        
        # Choisir une réponse basée sur le hash du message pour varier
        hash_val = int(hashlib.md5(user_message.encode()).hexdigest(), 16)
        return fallback_responses[hash_val % len(fallback_responses)]
    
    def _clean_chat_response(self, text: str) -> str:
        """Nettoie la réponse Qwen3.5 pour le chat — nettoyage ChatML robuste"""
        import re
        if not text:
            return ""

        # 1. Regex : supprimer TOUTES les balises ChatML (même malformées/partielles)
        text = re.sub(r'<\|im_start\|>[a-z]*', '', text)
        text = re.sub(r'<\|im_end\|>', '', text)
        text = re.sub(r'<\|endoftext\|>', '', text)
        text = re.sub(r'<\|end\|>', '', text)
        text = re.sub(r'<\|[a-z_]+\|>', '', text)      # tout <|xxx|> restant
        text = re.sub(r'</\|[a-z_]+\|>', '', text)      # tout </|xxx|> restant
        # Balises <think>...</think> ou <thinking>...</thinking> (case-insensitive)
        text = re.sub(r'<think(?:ing)?>.*?</think(?:ing)?>', '', text, flags=re.DOTALL | re.IGNORECASE)
        # Balises orphelines <think>, </think>, <Thinking>, </Thinking> sans paire
        text = re.sub(r'</?think(?:ing)?>', '', text, flags=re.IGNORECASE)
        # Fragments orphelins de balises
        text = re.sub(r'<\|[^>]*$', '', text)            # balise tronquée en fin

        # 2. Nettoyer ligne par ligne (dédupliq + filtrage prompt système)
        lines = text.split('\n')
        clean_lines = []
        seen = set()

        for line in lines:
            clean_line = line.strip()
            if not clean_line:
                continue
            if clean_line in seen:
                continue
            # Filtrer les lignes qui sont des restes de prompt système ou thinking
            if any(marker in clean_line.lower() for marker in [
                "system:", "user:", "assistant:",
                "tu es geopol", "important : ne génère jamais",
                "directives critiques", "thinking process",
                "thought process", "let me think",
            ]):
                continue
            clean_lines.append(clean_line)
            seen.add(clean_line)

        result = '\n'.join(clean_lines).strip()

        # 3. Fallback : si le texte contient encore des balises, extraction brute
        if len(result) < 20 or '<|' in result or re.search(r'</?think', result, re.IGNORECASE):
            # Prendre tout après le dernier marqueur assistant
            for marker in ['<|im_start|>assistant', '<|assistant|>']:
                if marker in text:
                    parts = text.split(marker)
                    candidate = re.sub(r'<\|[^>]*\|?>', '', parts[-1]).strip()
                    if len(candidate) > len(result):
                        result = candidate

        return result


# Instance globale
_llama_client = None

def get_llama_client(endpoint: str = None) -> Optional[LlamaClient]:
    """Retourne l'instance singleton du client Llama.
    Retourne None si DISABLE_LOCAL_LLM=true (serveur Qwen3.5-9B arrêté)."""
    global _llama_client
    if os.getenv('DISABLE_LOCAL_LLM', '').lower() in ('true', '1', 'yes'):
        if _llama_client is None:
            logger.info("[LLAMA] Local LLM désactivé (DISABLE_LOCAL_LLM=true) — pas de tentative de connexion")
        return None
    if _llama_client is None:
        endpoint = endpoint or "http://localhost:8081"
        _llama_client = LlamaClient(endpoint=endpoint)

        connected, message = _llama_client.test_connection()
        if connected:
            logger.info("[LAUNCH] Client Qwen3.5-9B initialisé avec succès")
        else:
            logger.warning(f"[WARN] Client Qwen3.5-9B initialisé mais serveur inaccessible: {message}")

    return _llama_client