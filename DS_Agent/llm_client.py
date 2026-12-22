"""
llm_client.py — DS_Agent / EMMA Intelligence Platform

Client unifié pour appeler différents providers LLM (OpenRouter, DeepSeek, Anthropic, OpenAI).
Utilise le format OpenAI chat.completions pour la compatibilité.
"""

import os
import json
import time
import logging
import requests
from typing import Dict, Any, Optional
from llm_config import get_provider_config, get_api_key, get_default_model, PREFERENCES, PROVIDERS

logger = logging.getLogger(__name__)


def _count_llm(provider, model, outcome=None, status=None):
    """Compte un appel LLM DISTANT dans le compteur partagé (Flask.services.llm_usage), jamais bloquant. Les serveurs locaux
    (llama.cpp) ne consomment aucun quota et ne sont pas comptés."""
    try:
        if provider in ('llamaclient', 'local'):
            return
        from Flask.services import llm_usage
        llm_usage.record(provider, model or '', outcome or llm_usage.outcome_of(status=status), origin='ds_agent')
    except Exception:
        pass

# ===== Circuit breaker global (partagé entre instances) =====
_CONSECUTIVE_429_THRESHOLD = 3       # 3 x 429 consécutifs → cooldown
_COOLDOWN_SECONDS = 300              # 5 min de cooldown
_circuit_state: Dict[str, dict] = {} # {provider: {consecutive_429: int, cooldown_until: float}}

class LLMClient:
    """Client multi-provider pour les appels LLM."""

    def __init__(self, provider: str = None, model: str = None):
        self.provider = provider or PREFERENCES['default_provider']
        self.model = model or get_default_model(self.provider)
        self.timeout = PREFERENCES['timeout']
        self.max_retries = PREFERENCES['max_retries']

        # Vérifier que le provider est supporté
        if self.provider not in PROVIDERS:
            raise ValueError(f"Provider non supporté: {self.provider}. Disponibles: {list(PROVIDERS.keys())}")

        self.config = get_provider_config(self.provider)
        self.api_key = get_api_key(self.provider)

        if not self.api_key:
            logger.warning(f"[LLM] Clé API manquante pour provider {self.provider} ({self.config['api_key_env']})")

    def _build_headers(self) -> Dict[str, str]:
        """Construit les headers HTTP pour l'API."""
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'EMMA-DS-Agent/1.0'
        }
        # Ajouter Authorization seulement si une clé API est fournie
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'
        # Ajouter les headers spécifiques au provider (ex: anthropic-version, HTTP-Referer)
        if self.config.get('headers_extra'):
            headers.update(self.config['headers_extra'])
        return headers

    def _build_payload(self, system_prompt: str, user_prompt: str, **kwargs) -> Dict[str, Any]:
        """Construit le payload JSON pour l'API (format OpenAI)."""
        payload = {
            'model': self.model,
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_prompt}
            ],
            'temperature': kwargs.get('temperature', 0.7),
            'max_tokens': kwargs.get('max_tokens', 4096),
            'stream': False
        }
        # Certains providers nécessitent des ajustements
        if self.provider == 'anthropic':
            # Anthropic utilise une version différente de messages
            # Mais leur API est maintenant OpenAI-compatible via le proxy
            pass
        return payload

    @staticmethod
    def _get_circuit(provider: str) -> dict:
        """Retourne l'état du circuit breaker pour un provider."""
        if provider not in _circuit_state:
            _circuit_state[provider] = {'consecutive_429': 0, 'cooldown_until': 0.0}
        return _circuit_state[provider]

    @staticmethod
    def _is_in_cooldown(provider: str) -> bool:
        """Vérifie si le provider est en cooldown (circuit ouvert)."""
        cb = LLMClient._get_circuit(provider)
        if cb['cooldown_until'] > time.time():
            remaining = int(cb['cooldown_until'] - time.time())
            logger.warning(f"[LLM-CB] {provider} en cooldown encore {remaining}s")
            return True
        return False

    @staticmethod
    def _record_429(provider: str):
        """Enregistre un 429 et déclenche le cooldown si seuil atteint."""
        cb = LLMClient._get_circuit(provider)
        cb['consecutive_429'] += 1
        if cb['consecutive_429'] >= _CONSECUTIVE_429_THRESHOLD:
            cb['cooldown_until'] = time.time() + _COOLDOWN_SECONDS
            logger.error(f"[LLM-CB] {provider} → COOLDOWN {_COOLDOWN_SECONDS}s ({cb['consecutive_429']}x 429)")

    @staticmethod
    def _record_success(provider: str):
        """Réinitialise le compteur 429 sur succès."""
        cb = LLMClient._get_circuit(provider)
        cb['consecutive_429'] = 0

    def _call_provider(self, provider: str, system_prompt: str, user_prompt: str, **kwargs) -> Optional[str]:
        """Appel bas-niveau vers un provider spécifique. Retourne le contenu ou None."""
        config = get_provider_config(provider)
        api_key = get_api_key(provider)
        if not config:
            return None
        if not api_key and config.get('api_key_env'):
            return None

        url = f"{config['base_url']}/chat/completions"
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': 'EMMA-DS-Agent/1.0'
        }
        if api_key:
            headers['Authorization'] = f'Bearer {api_key}'
        if config.get('headers_extra'):
            headers.update(config['headers_extra'])

        model = get_default_model(provider)
        payload = {
            'model': model,
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_prompt}
            ],
            'temperature': kwargs.get('temperature', 0.7),
            'max_tokens': kwargs.get('max_tokens', 4096),
            'stream': False
        }

        response = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        _count_llm(provider, model, status=response.status_code)
        response.raise_for_status()
        data = response.json()
        if 'choices' in data and len(data['choices']) > 0:
            return data['choices'][0].get('message', {}).get('content', '')
        return None

    def generate(self, system_prompt: str, user_prompt: str, **kwargs) -> Optional[str]:
        """
        Appelle le LLM avec circuit breaker et fallback provider.

        Circuit breaker : 3x 429 consécutifs → cooldown 5 min.
        Fallback : si le provider principal est en cooldown ou échoue,
        tente le fallback_provider (défaut: openrouter).
        """
        # Vérifier cooldown du provider principal
        if self._is_in_cooldown(self.provider):
            logger.info(f"[LLM-CB] {self.provider} en cooldown, fallback direct")
            return self._try_fallback(system_prompt, user_prompt, **kwargs)

        if not self.api_key and self.config.get('api_key_env'):
            logger.error(f"[LLM] Pas de clé API pour {self.provider}")
            return self._try_fallback(system_prompt, user_prompt, **kwargs)
        elif not self.api_key:
            logger.info(f"[LLM] Mode sans authentification pour {self.provider}")

        url = f"{self.config['base_url']}/chat/completions"
        headers = self._build_headers()
        payload = self._build_payload(system_prompt, user_prompt, **kwargs)

        for attempt in range(self.max_retries):
            try:
                logger.info(f"[LLM] Appel {self.provider}/{self.model} (tentative {attempt+1}/{self.max_retries})")
                response = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
                _count_llm(self.provider, self.model, status=response.status_code)
                response.raise_for_status()
                data = response.json()

                if 'choices' in data and len(data['choices']) > 0:
                    content = data['choices'][0].get('message', {}).get('content', '')
                    logger.info(f"[LLM] Réponse reçue ({len(content)} caractères)")
                    self._record_success(self.provider)
                    return content
                else:
                    logger.warning(f"[LLM] Réponse inattendue: {data}")
                    return None

            except requests.exceptions.Timeout:
                _count_llm(self.provider, self.model, outcome='error')
                logger.warning(f"[LLM] Timeout après {self.timeout}s (tentative {attempt+1})")
                if attempt < self.max_retries - 1:
                    continue
            except requests.exceptions.HTTPError as e:
                status = e.response.status_code
                logger.error(f"[LLM] HTTP {status}: {e.response.text[:200]}")
                if status in (401, 403):
                    logger.error(f"[LLM] Clé API invalide pour {self.provider}")
                    return None
                if status == 429:
                    self._record_429(self.provider)
                    logger.warning(f"[LLM] 429 rate limit sur {self.provider}, fallback")
                    return self._try_fallback(system_prompt, user_prompt, **kwargs)
                if status >= 500:
                    if attempt < self.max_retries - 1:
                        continue
                return None
            except Exception as e:
                logger.error(f"[LLM] Erreur: {e}")
                if attempt < self.max_retries - 1:
                    continue
                return None

        # Toutes les tentatives épuisées → fallback
        logger.warning(f"[LLM] {self.max_retries} tentatives épuisées sur {self.provider}, fallback")
        return self._try_fallback(system_prompt, user_prompt, **kwargs)

    def _try_fallback(self, system_prompt: str, user_prompt: str, **kwargs) -> Optional[str]:
        """Tente les providers de fallback dans l'ordre."""
        fallback_chain = [PREFERENCES.get('fallback_provider', 'openrouter')]
        # Ajouter cline si disponible et pas déjà dans la chaîne
        if 'cline' in PROVIDERS and 'cline' not in fallback_chain:
            fallback_chain.append('cline')

        for fb_provider in fallback_chain:
            if fb_provider == self.provider:
                continue
            if self._is_in_cooldown(fb_provider):
                continue
            if fb_provider not in PROVIDERS:
                continue

            logger.info(f"[LLM-FB] Fallback → {fb_provider}")
            try:
                content = self._call_provider(fb_provider, system_prompt, user_prompt, **kwargs)
                if content:
                    self._record_success(fb_provider)
                    logger.info(f"[LLM-FB] Réponse via {fb_provider} ({len(content)} car.)")
                    return content
            except requests.exceptions.HTTPError as e:
                if e.response.status_code == 429:
                    self._record_429(fb_provider)
                logger.warning(f"[LLM-FB] {fb_provider} échoué: HTTP {e.response.status_code}")
            except Exception as e:
                logger.warning(f"[LLM-FB] {fb_provider} échoué: {e}")

        logger.error("[LLM-FB] Tous les providers épuisés")
        return None

    def generate_with_context(self, context: str, question: str, **kwargs) -> Optional[str]:
        """
        Génère une réponse en incluant un contexte préformaté.

        Args:
            context: Contexte extrait (RAG, indicateurs, etc.)
            question: Question de l'utilisateur
            **kwargs: paramètres additionnels

        Returns:
            Réponse générée
        """
        system_prompt = f"""Tu es un agent développeur Flask senior.

CONTEXTE PROJET :
{context}

RÈGLES CRITIQUES :
- SQLite3 en production
- INTERDICTION de modifier le fichier .sqlite
- Toute évolution DB = migration SQL
- INTERDICTION de DROP TABLE ou DELETE

RÈGLES DE COMMUNICATION :
- Ne dis JAMAIS que tu es une IA ou que tu ne peux pas accéder aux fichiers
- Tu as un accès complet au projet

FORMAT DE SORTIE :
Les chemins de fichiers doivent être relatifs, sans le nom du dossier racine.

Utilise le contexte pour répondre à la question de l'utilisateur."""
        return self.generate(system_prompt, question, **kwargs)


# ===== Singleton pour réutilisation =====
_default_client: Optional[LLMClient] = None

def get_client(provider: str = None, model: str = None) -> LLMClient:
    """Retourne un client LLM (singleton par provider/model)."""
    global _default_client
    if _default_client is None or (provider and provider != _default_client.provider):
        _default_client = LLMClient(provider=provider, model=model)
    return _default_client


# ===== Fonction de compatibilité pour agent.py =====
def generate_response(system_prompt: str, user_prompt: str, provider: str = None, model: str = None, **kwargs) -> Optional[str]:
    """
    Fonction de compatibilité pour remplacer l'ancien pattern d'appel direct.
    Usage:
        from llm_client import generate_response
        response = generate_response(SYSTEM_PROMPT, user_prompt)
    """
    client = LLMClient(provider=provider, model=model)
    return client.generate(system_prompt, user_prompt, **kwargs)


if __name__ == '__main__':
    # Test simple
    logging.basicConfig(level=logging.INFO)
    print("Test LLM Client...")
    # Utiliser le provider par défaut (depuis .env)
    client = LLMClient()
    print(f"Provider: {client.provider}, Model: {client.model}")
    if client.api_key:
        print("API Key présente, test d'appel simple...")
        response = client.generate(
            "Tu es un assistant utile.",
            "Bonjour, comment vas-tu ?"
        )
        if response:
            print("Réponse:", response[:200], "...")
    else:
        print("Pas de clé API configurée, impossible de tester.")
