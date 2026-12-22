# Flask/services/hybrid_llm_service.py
"""
Service LLM hybride local-first.

Architecture :
  1. Essaie le LLM local (llama-server sur localhost:8080) en premier
  2. Si le local echoue (down, timeout, reponse vide) -> escalade vers RemoteLLMService
  3. Pour le Trade-Bot : si le modele local ne tranche pas -> escalade vers distant

Le local est un modele GGUF leger (Qwen3.5 Q0.6 ou similaire) via llama.cpp.
Le distant est multi-provider (Gemini, OpenRouter, Ollama Cloud, etc.).

Usage :
    hybrid = HybridLLMService(api_keys_manager=ctx.api_keys_manager)
    result = hybrid.generate(prompt=..., report_type='general')
    result = hybrid.generate_structured(system_prompt=..., user_prompt=..., report_type='tradebot_analysis')
"""

import logging
import os
import re
import time
from typing import Dict, Optional

logger = logging.getLogger(__name__)

# Import QuotaGovernor pour budget LLM distant
try:
    from Flask.modules.tradebot.quota_governor import QuotaGovernor
    from Flask.utils.redis_cache import redis_conn
    _QUOTA_AVAILABLE = True
except Exception as e:
    logger.warning(f"[HYBRID] QuotaGovernor non disponible: {e}")
    _QUOTA_AVAILABLE = False

# Seuil minimum de longueur pour considerer une reponse locale comme valide
_MIN_LOCAL_RESPONSE_LEN = 2
# Report types pour lesquels le local est suffisant (le chat OMEGA en était un : retiré le 10 octobre 2026)
_LOCAL_SUFFICIENT_TYPES = {'chat', 'test'}
# Report types qui requierent escalade si reponse locale incertaine
_ESCALADE_IF_UNCERTAIN = {'tradebot_analysis', 'tradebot_rebuttal'}


class HybridLLMService:
    """Service LLM hybride : local-first avec escalade vers distant."""

    def __init__(self, api_keys_manager=None, local_endpoint: str = None,
                 remote_service=None):
        """
        Args:
            api_keys_manager: gestionnaire de cles API (pour RemoteLLMService)
            local_endpoint: URL du serveur llama-server (default localhost:8080)
            remote_service: instance RemoteLLMService existante (optionnel)
        """
        self.local_endpoint = local_endpoint or os.environ.get(
            'LOCAL_LLM_ENDPOINT', 'http://localhost:8081'
        )
        self._local_client = None
        self._remote_service = remote_service
        self._api_keys_manager = api_keys_manager
        self._local_available = None  # None = pas encore teste
        self._last_local_check = 0
        self._local_check_interval = 60  # re-tester le local toutes les 60s

        # Quota Governor pour budget LLM distant (200/jour — gemini-3.5-flash-lite 500 RPD)
        self._quota_gov = None
        if _QUOTA_AVAILABLE:
            try:
                rc = redis_conn()
                if rc:
                    self._quota_gov = QuotaGovernor(rc)
            except Exception as e:
                logger.warning(f"[HYBRID] QuotaGovernor init failed: {e}")

        # Tenter l'init du client local
        self._init_local()

    # ── Init ────────────────────────────────────────────────────────────────

    def _init_local(self):
        """Initialise le client local si le serveur est actif."""
        disabled = os.environ.get('DISABLE_LOCAL_LLM', '').lower()
        if disabled in ('true', '1', 'yes'):
            logger.info("[HYBRID] LLM local desactive (DISABLE_LOCAL_LLM=true)")
            self._local_available = False
            return

        try:
            from Flask.llama_client import LlamaClient
            self._local_client = LlamaClient(endpoint=self.local_endpoint, timeout=120)
            ok, msg = self._local_client.test_connection()
            self._local_available = ok
            self._last_local_check = time.time()
            if ok:
                logger.info(f"[HYBRID] LLM local disponible sur {self.local_endpoint}")
            else:
                logger.info(f"[HYBRID] LLM local injoignable ({msg}) — distant sera utilise")
        except Exception as e:
            logger.warning(f"[HYBRID] Init local impossible: {e}")
            self._local_available = False

    def _get_remote(self):
        """Lazy-init du service distant."""
        if self._remote_service is None:
            try:
                from Flask.services.remote_llm_service import RemoteLLMService
                self._remote_service = RemoteLLMService(
                    api_keys_manager=self._api_keys_manager
                )
            except Exception as e:
                logger.error(f"[HYBRID] Impossible d'initialiser RemoteLLMService: {e}")
        return self._remote_service

    def _is_local_up(self) -> bool:
        """Verifie si le local est disponible (avec cache 60s)."""
        if self._local_client is None:
            return False
        now = time.time()
        if now - self._last_local_check > self._local_check_interval:
            ok, _ = self._local_client.test_connection()
            self._local_available = ok
            self._last_local_check = now
        return self._local_available or False

    # ── generate() — interface compatible RemoteLLMService ──────────────────

    def generate(self, prompt: str, report_type: str = 'general',
                 provider_id: str = None, model: str = None) -> Dict:
        """
        Genere une reponse. Essaie local d'abord, escalade si echec.

        Retourne dict compatible RemoteLLMService :
            {success: bool, content: str, provider: str, model: str, ...}
        """
        # ── Tentative locale ───────────────────────────────────────────
        if self._is_local_up():
            local_result = self._try_local_generate(prompt, report_type)
            if local_result and local_result.get('success'):
                # Verifier si escalade necessaire (reponse incertaine)
                if report_type in _ESCALADE_IF_UNCERTAIN:
                    if self._needs_escalation(local_result.get('content', '')):
                        logger.info(f"[HYBRID] Reponse locale incertaine pour {report_type} — escalade")
                    else:
                        return local_result
                else:
                    return local_result

        # ── Fallback distant ───────────────────────────────────────────
        # Consommer le quota UNIQUEMENT pour les appels distants
        if self._quota_gov:
            if not self._quota_gov.try_consume_llm('remote_fallback'):
                logger.warning(f"[HYBRID] Budget LLM distant épuisé — pas d'escalade possible")
                return {
                    'success': False,
                    'error': 'remote_budget_exhausted',
                    'content': '',
                    'provider': None,
                }

        remote = self._get_remote()
        if remote:
            logger.info(f"[HYBRID] Escalade vers distant ({report_type})")
            return remote.generate(prompt=prompt, report_type=report_type,
                                   provider_id=provider_id, model=model)

        return {
            'success': False,
            'error': 'Aucun LLM disponible (local down, distant non configure)',
            'content': '',
            'provider': None,
        }

    # ── generate_structured() — interface compatible RemoteLLMService ───────

    def generate_structured(self, system_prompt: str, user_prompt: str,
                            report_type: str = 'general',
                            provider_id: str = None, model: str = None,
                            temperature: float = None, max_tokens: int = None) -> Dict:
        """
        Genere avec system/user prompts distincts.
        Essaie local d'abord, escalade si echec ou reponse incertaine.
        """
        # ── Tentative locale ───────────────────────────────────────────
        if self._is_local_up():
            local_result = self._try_local_structured(
                system_prompt, user_prompt, report_type, temperature
            )
            if local_result and local_result.get('success'):
                if report_type in _ESCALADE_IF_UNCERTAIN:
                    if self._needs_escalation(local_result.get('content', '')):
                        logger.info(f"[HYBRID] Reponse locale incertaine — escalade vers distant")
                    else:
                        return local_result
                else:
                    return local_result

        # ── Fallback distant ───────────────────────────────────────────
        # Consommer le quota UNIQUEMENT pour les appels distants
        if self._quota_gov:
            if not self._quota_gov.try_consume_llm('remote_fallback'):
                logger.warning(f"[HYBRID] Budget LLM distant épuisé — pas d'escalade possible")
                return {
                    'success': False,
                    'error': 'remote_budget_exhausted',
                    'content': '',
                    'provider': None,
                }

        remote = self._get_remote()
        if remote:
            logger.info(f"[HYBRID] Escalade vers distant ({report_type})")
            return remote.generate_structured(
                system_prompt=system_prompt, user_prompt=user_prompt,
                report_type=report_type, provider_id=provider_id,
                model=model, temperature=temperature, max_tokens=max_tokens,
            )

        return {
            'success': False,
            'error': 'Aucun LLM disponible (local down, distant non configure)',
            'content': '',
            'provider': None,
        }

    # ── Appels locaux ──────────────────────────────────────────────────────

    def _try_local_generate(self, prompt: str, report_type: str) -> Optional[Dict]:
        """Appel au LLM local via llama-server /completion."""
        try:
            import requests
            # Extraire system prompt s'il est prefixe dans le prompt
            system_prompt = "Tu es OMEGA, un analyste intelligence factuel et concis."
            user_prompt = prompt

            full_prompt = self._local_client._build_chat_prompt(system_prompt, user_prompt)

            config = self._local_client.model_configs.get(
                'chat' if report_type == 'chat' else 'default'
            )

            request_data = {
                "prompt": full_prompt,
                "temperature": config.get('temperature', 0.2),
                "top_p": config.get('top_p', 0.85),
                "top_k": config.get('top_k', 40),
                "max_tokens": config.get('max_tokens', 2048),
                "repeat_penalty": config.get('repeat_penalty', 1.1),
                "stop": config.get('stop', ["<|im_end|>", "<|im_start|>", "<|endoftext|>"]),
                "stream": False,
                "threads": config.get('threads', 4),
            }

            t0 = time.time()
            resp = requests.post(
                f"{self.local_endpoint}/completion",
                json=request_data,
                headers={"Content-Type": "application/json"},
                timeout=120,
            )

            if resp.status_code != 200:
                logger.warning(f"[HYBRID-LOCAL] HTTP {resp.status_code}")
                return None

            data = resp.json()
            raw = data.get('content', '').strip()
            cleaned = self._local_client._clean_chat_response(raw)
            elapsed = time.time() - t0

            if not cleaned or len(cleaned) < _MIN_LOCAL_RESPONSE_LEN:
                logger.warning(f"[HYBRID-LOCAL] Reponse trop courte ({len(cleaned)} chars)")
                return None

            logger.info(f"[HYBRID-LOCAL] OK {len(cleaned)} chars en {elapsed:.1f}s")
            return {
                'success': True,
                'content': cleaned,
                'text': cleaned,
                'provider': 'local',
                'model': data.get('model', 'qwen-local'),
                'elapsed': elapsed,
                'local': True,
            }

        except Exception as e:
            logger.warning(f"[HYBRID-LOCAL] Erreur: {e}")
            self._local_available = False
            return None

    def generate_local_structured(self, system_prompt: str, user_prompt: str,
                                  report_type: str = 'general', temperature: float = None) -> Optional[Dict]:
        """Le modèle local seul, sans escalade : pour un appelant qui a déjà essayé le distant et garde le local en dernier
        recours (chantier LLM, lot 1). None si le serveur local est arrêté ou ne répond rien d'utilisable."""
        if not self._is_local_up():
            return None
        return self._try_local_structured(system_prompt, user_prompt, report_type, temperature)

    def _try_local_structured(self, system_prompt: str, user_prompt: str,
                              report_type: str, temperature: float = None) -> Optional[Dict]:
        """Appel au LLM local avec system/user prompts distincts."""
        try:
            import requests

            full_prompt = self._local_client._build_chat_prompt(system_prompt, user_prompt)

            config_name = 'chat' if report_type == 'chat' else 'default'
            config = self._local_client.model_configs.get(config_name, {})

            temp = temperature if temperature is not None else config.get('temperature', 0.2)

            request_data = {
                "prompt": full_prompt,
                "temperature": temp,
                "top_p": config.get('top_p', 0.85),
                "top_k": config.get('top_k', 40),
                "max_tokens": config.get('max_tokens', 4096),
                "repeat_penalty": config.get('repeat_penalty', 1.1),
                "stop": config.get('stop', ["<|im_end|>", "<|im_start|>", "<|endoftext|>"]),
                "stream": False,
                "threads": config.get('threads', 4),
            }

            t0 = time.time()
            resp = requests.post(
                f"{self.local_endpoint}/completion",
                json=request_data,
                headers={"Content-Type": "application/json"},
                timeout=180,  # Trade-Bot peut etre plus long
            )

            if resp.status_code != 200:
                logger.warning(f"[HYBRID-LOCAL] HTTP {resp.status_code}")
                return None

            data = resp.json()
            raw = data.get('content', '').strip()
            cleaned = self._local_client._clean_chat_response(raw)
            elapsed = time.time() - t0

            if not cleaned or len(cleaned) < _MIN_LOCAL_RESPONSE_LEN:
                logger.warning(f"[HYBRID-LOCAL] Reponse trop courte ({len(cleaned)} chars)")
                return None

            logger.info(f"[HYBRID-LOCAL] Structured OK {len(cleaned)} chars en {elapsed:.1f}s ({report_type})")
            return {
                'success': True,
                'content': cleaned,
                'text': cleaned,
                'provider': 'local',
                'model': data.get('model', 'qwen-local'),
                'elapsed': elapsed,
                'local': True,
            }

        except Exception as e:
            logger.warning(f"[HYBRID-LOCAL] Structured erreur: {e}")
            self._local_available = False
            return None

    # ── Detection d'incertitude ────────────────────────────────────────────

    def _needs_escalation(self, content: str) -> bool:
        """
        Detecte si la reponse locale est incertaine et necessite escalade.
        Utilise des marqueurs linguistiques d'hesitation.
        """
        if not content:
            return True

        content_lower = content.lower()

        # Marqueurs d'incertitude explicites
        uncertainty_markers = [
            "je ne suis pas certain",
            "je ne suis pas sur",
            "je ne peux pas determiner",
            "je ne dispose pas de suffisamment",
            "informations insuffisantes",
            "donnees manquantes",
            "impossible de trancher",
            "difficile de conclure",
            "incertain",
            "i cannot determine",
            "insufficient data",
            "unclear",
            "ESCALADE",  # marqueur explicite que le modele peut emettre
        ]

        for marker in uncertainty_markers:
            if marker.lower() in content_lower:
                logger.info(f"[HYBRID] Marqueur incertitude detecte: '{marker}'")
                return True

        # Marqueurs de decision claire — si presents, PAS d'escalade
        decision_markers = [
            "buy", "sell", "hold", "strong_buy", "strong_sell",
            "confiance", "confidence", "recommandation",
            "signal haussier", "signal baissier", "convergent",
            "decisive", "alignment",
        ]
        has_decision = any(m in content_lower for m in decision_markers)

        # Reponse trop courte ET sans decision claire → escalade
        if len(content) < 100 and not has_decision:
            return True

        return False

    # ── Proprietes utilitaires ─────────────────────────────────────────────

    @property
    def active_provider(self):
        """Provider actif (pour compatibilite avec le code existant)."""
        if self._is_local_up():
            return 'local'
        remote = self._get_remote()
        if remote:
            return getattr(remote, 'active_provider', None)
        return None

    @property
    def local_available(self):
        return self._is_local_up()

    def status(self) -> Dict:
        """Retourne l'etat des deux couches LLM."""
        local_ok = self._is_local_up()
        remote = self._get_remote()
        remote_provider = getattr(remote, 'active_provider', None) if remote else None
        return {
            'local': {
                'available': local_ok,
                'endpoint': self.local_endpoint,
                'model': 'qwen-local',
            },
            'remote': {
                'available': remote_provider is not None,
                'provider': remote_provider,
            },
            'mode': 'local-first' if local_ok else 'remote-only',
        }
