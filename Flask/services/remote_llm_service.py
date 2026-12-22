"""
Service pour les IA distantes (API)
Utilise requests directement pour une compatibilité maximale (OpenAI v0/v1, OpenRouter)
"""

import logging
import os
import time
import requests
from typing import Dict, Optional, List
from datetime import datetime

try:
    from Flask.services import llm_usage, llm_routes, ollama_cloud
except ImportError:                                  # exécution depuis le dossier Flask/
    from services import llm_usage, llm_routes, ollama_cloud

logger = logging.getLogger(__name__)

TIMEOUT = 160  # secondes — doit rester sous le gunicorn --timeout 180

# ── Circuit breaker global ────────────────────────────────────────────────────
# Si tous les providers retournent 429, cooldown global pour éviter d'épuiser
# les quotas en cascade (bug 150 appels/jour).
_GLOBAL_COOLDOWN_UNTIL = 0.0       # monotonic timestamp
_GLOBAL_COOLDOWN_SECS = 900        # 15 min de pause
_CONSECUTIVE_429_COUNT = 0
_CONSECUTIVE_429_THRESHOLD = 3     # 3 providers 429 consécutifs → cooldown

# ── Limiteur Gemini ──────────────────────────────────────────────────────────
# Par modèle depuis le lot 1 du chantier LLM (10 octobre 2026) : chaque modèle a son propre quota par minute. Fenêtre glissante
# de 60 s (requêtes et jetons) dans Redis, à 80 % des limites publiées — voir Flask/services/llm_routes.py. Remplace le compteur
# unique de 10 appels/min pour tous les modèles Gemini.


class RemoteLLMService:
    """
    Service multi-provider pour les appels aux APIs d'IA distantes.
    Utilise requests directement (format OpenAI-compatible) pour éviter
    les incompatibilités entre openai v0 et v1.
    """

    SUPPORTED_PROVIDERS = {
        'openrouter': {
            'name': 'OpenRouter',
            'base_url': 'https://openrouter.ai/api/v1',
            'default_model': 'google/gemma-4-26b-a4b-it:free',
            'models': [
                # Fallback statique — découverts dynamiquement au démarrage
                # Mis à jour 2026-05-09
                'inclusionai/ling-3.0-flash-fin:free',  # Finance-specialise
                'google/gemma-4-31b-it:free',
                'google/gemma-4-26b-a4b-it:free',
                'inclusionai/ring-2.6-1t:free',
                'nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free',
                'baidu/cobuddy:free',
                'poolside/laguna-m.1:free',
                'poolside/laguna-xs.2:free',
                # Modèles payants (nécessitent des crédits)
                'anthropic/claude-3-5-sonnet-20241022',
                'anthropic/claude-3-haiku-20240307',
                'openai/gpt-4o',
            ],
            'headers_extra': {
                'HTTP-Referer': 'https://geopolanalytics.fr',
                'X-Title': 'GEOPOL Analytics'
            }
        },
        'openai': {
            'name': 'OpenAI',
            'base_url': 'https://api.openai.com/v1',
            'default_model': 'gpt-4o',
            'models': ['gpt-4o', 'gpt-4o-mini', 'gpt-4-turbo', 'gpt-3.5-turbo'],
            'headers_extra': {}
        },
        'anthropic': {
            'name': 'Anthropic',
            'base_url': 'https://api.anthropic.com',
            'default_model': 'claude-3-5-sonnet-20241022',
            'models': ['claude-3-5-sonnet-20241022', 'claude-3-haiku-20240307', 'claude-3-opus-20240229'],
            'headers_extra': {'anthropic-version': '2023-06-01'}
        },
        'deepseek': {
            'name': 'DeepSeek',
            'base_url': 'https://api.deepseek.com/v1',
            'default_model': 'deepseek-chat',
            'models': ['deepseek-chat', 'deepseek-coder'],
            'headers_extra': {}
        },
        'gemini': {
            'name': 'Google AI Studio (Gemini)',
            'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai',
            'default_model': 'gemini-3.5-flash-lite',
            'models': [
                'gemini-3.5-flash-lite',
                'gemini-3.1-flash-lite',
                'gemini-3.8-flash',
                'gemma-4-26b-a4b-it',       # petits appels fréquents (llm_routes) : 14 400 requêtes/jour
                'gemma-4-31b-it',
            ],
            'headers_extra': {}
        },
        'ollama_cloud': {
            'name': 'Ollama Cloud',
            'base_url': 'https://ollama.com/v1',
            # qwen3.5 a été retiré du catalogue (410 Gone, 15 octobre 2026) ; liste = modèles ouverts sur le compte ce jour-là
            # (`python -m Flask.services.ollama_cloud --probe` dit lesquels répondent) ; OLLAMA_CLOUD_MODEL remplace le défaut
            'default_model': ollama_cloud.DEFAULT_MODEL,
            'models': [
                'gpt-oss:120b',
                'gpt-oss:20b',
                'nemotron-3-super',
                'gemma4:31b',
                'glm-5.3-flash',
                'minimax-m2.7',
                'deepseek-v4.1-flash',
            ],
            'headers_extra': {}
        },
        'cline': {
            'name': 'Cline.bot',
            'base_url': 'https://api.cline.bot/api/v1',
            'default_model': 'minimax/minimax-m2.5',
            'models': [
                'minimax/minimax-m2.5',
                'deepseek/deepseek-chat',
            ],
            'headers_extra': {}
        },
    }

    # Cache partagé des modèles gratuits (niveau classe)
    _models_cache: List[Dict] = []
    _models_cache_time: float = 0.0
    MODELS_CACHE_TTL = 3600  # 1 heure

    # Context lengths connus pour les modèles (fallback hors cache OpenRouter)
    _KNOWN_CONTEXT_LENGTHS = {
        # OpenAI
        'gpt-4o': 128000, 'gpt-4o-mini': 128000, 'gpt-4-turbo': 128000, 'gpt-3.5-turbo': 16385,
        # Anthropic
        'claude-3-5-sonnet-20241022': 200000, 'claude-3-haiku-20240307': 200000,
        'claude-3-opus-20240229': 200000,
        # DeepSeek
        'deepseek-chat': 128000, 'deepseek-coder': 128000,
        'deepseek-chat-v3-0324': 131072,
        # Google Gemma (via OpenRouter)
        'gemma-4-31b-it': 262144, 'gemma-4-26b-a4b-it': 262144,
        'gemma-3-27b-it': 131072, 'gemma-3-12b-it': 131072, 'gemma-3-4b-it': 131072,
        # Google Gemini (Google AI Studio)
        'gemini-3.5-flash-lite': 1048576,
        'gemini-3.1-flash-lite': 1048576,
        'gemini-3.8-flash': 1048576,
        # Meta Llama
        'llama-3.3-70b-instruct': 131072, 'llama-3.2-3b-instruct': 131072,
        'llama-3.1-8b-instruct': 131072, 'llama-3.1-70b-instruct': 131072,
        # Qwen
        'qwen-2.5-72b-instruct': 131072, 'qwen2.5-7b-instruct': 131072,
        # StepFun
        'step-3.5-flash': 32768,
        # Ollama Cloud
        'gpt-oss:120b': 131072, 'gpt-oss:20b': 131072,
        'gemma4:31b': 262144,
        'minimax-m2.7': 131072,
        'nemotron-3-super': 131072,
        'glm-5.3-flash': 131072,
        # Cline.bot
        'minimax/minimax-m2.5': 131072,
        'deepseek/deepseek-chat': 128000,
    }

    def __init__(self, api_keys_manager=None):
        self.api_keys_manager = api_keys_manager
        self.providers = {}       # {provider_id: {api_key, model, config}}
        self.active_provider = None
        self.fallback_chain = []
        self._init_all_providers()
        # Découvrir les modèles gratuits au démarrage (non-bloquant)
        self._discover_free_models_at_startup()
        logger.info("[REMOTE] Service IA multi-provider initialisé")

    # ──────────────────────────────────────────────────────────────────────────
    # Initialisation
    # ──────────────────────────────────────────────────────────────────────────

    # Correspondance provider → variable d'environnement
    _ENV_KEY_MAP = {
        'openrouter':   'OPENROUTER_API_KEY',
        'openai':       'OPENAI_API_KEY',
        'anthropic':    'ANTHROPIC_API_KEY',
        'deepseek':     'DEEPSEEK_API_KEY',
        'gemini':       'GEMINI_API_KEY',
        'ollama_cloud': 'OLLAMA_CLOUD_API_KEY',
        'cline':        'CLINE_API_KEY',
    }

    def _get_provider_api_key(self, provider_id: str) -> Optional[str]:
        # 1. Essayer depuis l'APIKeysManager (base de données)
        if self.api_keys_manager:
            try:
                cfg = self.api_keys_manager.get_api_key(provider_id)
                if cfg and cfg.get('api_key'):
                    return cfg['api_key']
            except Exception:
                pass
        # 2. Fallback : lire directement depuis l'environnement (.env)
        env_var = self._ENV_KEY_MAP.get(provider_id)
        if env_var:
            key = os.environ.get(env_var, '').strip()
            if key:
                return key
        return None

    def _init_provider(self, provider_id: str) -> bool:
        if provider_id not in self.SUPPORTED_PROVIDERS:
            return False
        spec = self.SUPPORTED_PROVIDERS[provider_id]
        api_key = self._get_provider_api_key(provider_id)
        if not api_key:
            logger.debug(f"[REMOTE] Clé API manquante pour {spec['name']}")
            return False

        # Modèle : env override → default_model (la découverte auto-sélectionnera ensuite)
        env_model = None
        if provider_id == 'openrouter':
            env_model = os.environ.get('OPENROUTER_MODEL', '').strip()
            if env_model == 'auto':
                env_model = None  # sera résolu par _do_discovery()
        elif provider_id == 'ollama_cloud':
            env_model = os.environ.get('OLLAMA_CLOUD_MODEL', '').strip()
        model = env_model or spec['default_model']

        self.providers[provider_id] = {
            'api_key': api_key,
            'model': model,
            'base_url': spec['base_url'],
            'temperature': 0.7,
            'max_tokens': 16000,
        }
        logger.info(f"[OK] Provider {spec['name']} initialisé (model={model})")
        return True

    def _init_all_providers(self):
        for pid in self.SUPPORTED_PROVIDERS:
            self._init_provider(pid)

    # ──────────────────────────────────────────────────────────────────────────
    # Découverte dynamique des modèles gratuits
    # ──────────────────────────────────────────────────────────────────────────

    def _discover_free_models_at_startup(self):
        """
        Découvre les modèles gratuits OpenRouter au démarrage du service.
        Appelé depuis __init__, ne bloque pas si l'API est inaccessible.
        Met à jour le cache partagé _models_cache pour toutes les instances.
        """
        try:
            import threading
            # Lancer la découverte en arrière-plan pour ne pas bloquer le démarrage
            thread = threading.Thread(target=self._do_discovery, daemon=True)
            thread.start()
        except Exception:
            # Fallback synchrone si threading indisponible
            self._do_discovery()

    def _do_discovery(self):
        """Implémentation synchrone de la découverte + auto-sélection du meilleur modèle."""
        try:
            models = self.fetch_free_models()
            if models:
                logger.info(f"[REMOTE] ✓ {len(models)} modèles gratuits découverts au démarrage")
                # Mettre à jour la liste statique dans SUPPORTED_PROVIDERS
                free_ids = [m['id'] for m in models]
                paid_models = [m for m in self.SUPPORTED_PROVIDERS['openrouter']['models']
                               if ':free' not in m]
                self.SUPPORTED_PROVIDERS['openrouter']['models'] = free_ids + paid_models
                logger.info(f"[REMOTE] ✓ Liste des modèles OpenRouter mise à jour ({len(free_ids)} gratuits + {len(paid_models)} payants)")
                # Log les 5 premiers pour diagnostic
                for m in models[:5]:
                    logger.info(f"[REMOTE]   → {m['id']} (ctx={m.get('context_length')}, max_comp={m.get('max_completion_tokens')})")

                # Auto-sélection : si le modèle actif est 'auto' ou a un max_completion < 4096,
                # basculer sur le meilleur modèle découvert
                if 'openrouter' in self.providers:
                    current = self.providers['openrouter'].get('model', '')
                    best = models[0]  # Déjà trié par max_completion_tokens desc
                    need_switch = (
                        current == 'auto'
                        or not current
                        or best['max_completion_tokens'] > self.get_model_max_completion('openrouter', current)
                    )
                    if need_switch:
                        old = current
                        self.providers['openrouter']['model'] = best['id']
                        logger.info(
                            f"[REMOTE] ✓ Auto-sélection : {old} → {best['id']} "
                            f"(max_comp={best['max_completion_tokens']}, ctx={best['context_length']})"
                        )
            else:
                logger.warning("[REMOTE] ⚠ Découverte retourne 0 modèles — fallback statique conservé")
        except Exception as e:
            logger.warning(f"[REMOTE] ⚠ Découverte startup échouée (non bloquant): {e}")

    def fetch_free_models(self) -> List[Dict]:
        """
        Interroge l'API OpenRouter pour obtenir la liste à jour des modèles gratuits
        (pricing.prompt=0 AND pricing.completion=0 AND :free dans l'ID).
        Cache le résultat 1 heure.
        """
        now = time.time()
        if RemoteLLMService._models_cache and (now - RemoteLLMService._models_cache_time) < self.MODELS_CACHE_TTL:
            return RemoteLLMService._models_cache

        api_key = self._get_provider_api_key('openrouter')
        if not api_key:
            logger.warning("[REMOTE] Clé OpenRouter manquante — impossible de découvrir les modèles")
            return RemoteLLMService._models_cache

        try:
            resp = requests.get(
                'https://openrouter.ai/api/v1/models',
                headers={'Authorization': f'Bearer {api_key}'},
                timeout=15
            )
            resp.raise_for_status()
            data = resp.json()
            # Filtrer : gratuit + text-only + completion suffisante
            _excluded_patterns = {'vl:', '-vl', 'vision', 'image', 'video', 'diffusion', 'flux'}
            free = []
            for m in data.get('data', []):
                mid = m.get('id', '')
                pricing = m.get('pricing', {})
                if str(pricing.get('prompt', '1')) != '0' or str(pricing.get('completion', '1')) != '0':
                    continue
                if ':free' not in mid:
                    continue
                # Exclure modèles visuels/media par ID
                mid_lower = mid.lower()
                if any(p in mid_lower for p in _excluded_patterns):
                    continue
                # Exclure par modalité API si disponible
                modality = (m.get('architecture', {}) or {}).get('modality', 'text→text')
                if 'image' in modality.lower() or 'video' in modality.lower():
                    continue
                max_comp = (m.get('top_provider', {}) or {}).get('max_completion_tokens') or 0
                ctx = m.get('context_length') or 0
                # Exclure modèles avec completion < 4096 tokens (trop petits pour rapports)
                if max_comp > 0 and max_comp < 4096:
                    continue
                free.append({
                    'id': mid,
                    'name': m.get('name', mid),
                    'context_length': ctx,
                    'max_completion_tokens': max_comp,
                })
            # Trier par max_completion_tokens décroissant (meilleurs pour rapports en premier)
            free.sort(key=lambda m: (m['max_completion_tokens'], m['context_length']), reverse=True)
            RemoteLLMService._models_cache = free
            RemoteLLMService._models_cache_time = now
            logger.info(f"[REMOTE] {len(free)} modèles gratuits découverts via API OpenRouter")
            return free
        except Exception as e:
            logger.warning(f"[REMOTE] Erreur découverte modèles OpenRouter: {e}")
            return RemoteLLMService._models_cache  # cache expiré si dispo

    # ──────────────────────────────────────────────────────────────────────────
    # Configuration
    # ──────────────────────────────────────────────────────────────────────────

    def set_active_provider(self, provider_id: str) -> bool:
        if provider_id not in self.providers:
            logger.warning(f"[REMOTE] Provider {provider_id} non disponible")
            return False
        self.active_provider = provider_id
        logger.info(f"[REMOTE] Provider actif : {provider_id}")
        return True

    def configure_provider(self, provider_id: str, model: str = None,
                           temperature: float = None, max_tokens: int = None) -> bool:
        if provider_id not in self.providers:
            return False
        cfg = self.providers[provider_id]
        if model:
            cfg['model'] = model
        if temperature is not None:
            cfg['temperature'] = max(0.0, min(1.0, temperature))
        if max_tokens is not None:
            ctx_len = self.get_model_context_length(provider_id, cfg.get('model', ''))
            max_cap = min(ctx_len // 2, 32000) if ctx_len > 16000 else 16000
            cfg['max_tokens'] = max(1, min(max_cap, max_tokens))
        return True

    def get_model_context_length(self, provider_id: str = None, model: str = None) -> int:
        """
        Retourne le context_length du modèle sélectionné.
        Cherche dans le cache OpenRouter, puis dans _KNOWN_CONTEXT_LENGTHS, sinon 8192.
        """
        model = model or ''
        # 1. Cache OpenRouter (modèles gratuits)
        if RemoteLLMService._models_cache:
            for m in RemoteLLMService._models_cache:
                if m['id'] == model:
                    ctx = m.get('context_length', 0)
                    if ctx > 0:
                        return ctx
        # 2. Table de référence statique
        model_short = model.split('/')[-1] if '/' in model else model
        model_short = model_short.replace(':free', '')
        if model_short in self._KNOWN_CONTEXT_LENGTHS:
            return self._KNOWN_CONTEXT_LENGTHS[model_short]
        # 3. Estimation par pattern
        if 'llama-3.3' in model or 'llama-3.1' in model:
            return 131072
        if 'llama-3.2' in model:
            return 131072
        if 'gemma-4' in model:
            return 262144
        if 'gemma-3' in model:
            return 131072
        if 'qwen' in model:
            return 131072
        if 'mistral' in model:
            return 32768
        # Familles dont la fenêtre est connue même pour une version absente de la table (audit rapports, octobre 2026 :
        # un Gemini inconnu retombait sur 8 192 jetons, donc 20 articles au lieu de plusieurs centaines)
        if 'gemini' in model:
            return 1048576
        if 'claude' in model:
            return 200000
        if 'gpt-4' in model or 'gpt-5' in model or 'deepseek' in model:
            return 128000
        # Défaut conservateur
        return 8192

    # ── Repli entre modèles Gemini : chaque modèle a SON quota gratuit ───────────────────────────────────────────
    # Relevé AI Studio du 9 octobre 2026 : gemini-3.5-flash-lite et gemini-3.1-flash-lite ont chacun 500 requêtes/jour (15/min,
    # 250 000 jetons/min) ; les gemini-3.x-flash complets 20/jour (5/min). Quand le modèle demandé échoue (quota, modèle retiré,
    # surcharge), on essaie d'abord un modèle frère — même fournisseur, autre quota — avant OpenRouter (25 appels/jour) puis
    # Ollama Cloud (réserve mensuelle). Surcharge : variable GEMINI_FALLBACK_MODELS (identifiants séparés par des virgules).
    DEFAULT_GEMINI_FALLBACK_MODELS = ('gemini-3.1-flash-lite',)
    MAX_GEMINI_SIBLINGS = 2

    def gemini_fallback_models(self) -> list:
        raw = os.environ.get('GEMINI_FALLBACK_MODELS', '').strip()
        models = [m.strip() for m in raw.split(',') if m.strip()] if raw else list(self.DEFAULT_GEMINI_FALLBACK_MODELS)
        return models

    # ── Repli : un modèle de secours doit pouvoir LIRE le prompt ─────────────────────────────────────────────────
    # Le prompt d'un rapport est construit pour le modèle principal (1 million de jetons : ~55 000 jetons d'articles). Les modèles
    # gratuits de secours ont souvent 32 000 à 131 000 jetons : sans ce contrôle, chaque essai échoue en « 400 » et épuise les
    # tentatives avant d'atteindre un modèle utilisable (audit rapports, 9 octobre 2026).
    COMPLETION_MARGIN = 9000        # jetons réservés à la réponse + aux consignes

    @staticmethod
    def estimate_prompt_tokens(messages: list) -> int:
        chars = sum(len((m or {}).get('content') or '') for m in messages)
        return int(chars / 3.2) + 200

    def _fits_context(self, provider_id: str, model: str, prompt_tokens: int, ctx_hint: int = 0) -> bool:
        ctx = ctx_hint or self.get_model_context_length(provider_id, model)
        if not ctx_hint and ctx == 8192:
            return True            # 8 192 = valeur par défaut d'un modèle INCONNU, pas une limite connue : on tente, comme avant
        return ctx >= prompt_tokens + self.COMPLETION_MARGIN

    def _filter_by_context(self, models: list, prompt_tokens: int, provider_id: str = 'openrouter') -> tuple:
        """(modèles dont la fenêtre contient le prompt, nombre d'écartés). `models` = [{'id', 'context_length', …}] ou [id]."""
        kept, skipped = [], 0
        for m in models or []:
            mid = m['id'] if isinstance(m, dict) else m
            hint = (m.get('context_length') or 0) if isinstance(m, dict) else 0
            if self._fits_context(provider_id, mid, prompt_tokens, hint):
                kept.append(m)
            else:
                skipped += 1
        return kept, skipped

    def get_model_max_completion(self, provider_id: str = None, model: str = None) -> int:
        """
        Retourne le max_completion_tokens réel du modèle (limite provider).
        Cherche dans le cache OpenRouter. Retourne 0 si inconnu.
        """
        model = model or ''
        if RemoteLLMService._models_cache:
            for m in RemoteLLMService._models_cache:
                if m['id'] == model:
                    return m.get('max_completion_tokens', 0)
        return 0

    def get_adaptive_params(self, provider_id: str = None, model: str = None) -> Dict:
        """
        Retourne les paramètres adaptatifs pour la construction du prompt en fonction
        du context_length du modèle : max_articles, max_content_extract, max_rag_context, max_output_tokens.
        Tient compte du max_completion_tokens réel du provider pour éviter la troncation.
        """
        # Résoudre le modèle vide vers le modèle configuré du provider
        if not model and provider_id and provider_id in self.providers:
            model = self.providers[provider_id].get('model', '')
            if model:
                logger.debug(f"[REMOTE] Adaptive params: modèle résolu depuis provider '{provider_id}' → '{model}'")
        ctx = self.get_model_context_length(provider_id, model)
        # Plafond réel de tokens de sortie imposé par le provider
        provider_max = self.get_model_max_completion(provider_id, model)

        if ctx >= 500000:
            # Fenêtre d'un million de jetons (Gemini) : la limite n'est plus le contexte mais la lisibilité du rapport.
            # Les rapports IA lisent tous les articles pertinents (budget en caractères : report_corpus.budget_for)
            params = {
                'context_length': ctx,
                'max_articles': 400,
                'max_content_extract': 1200,
                'max_rag_context': 30000,
                'max_output_tokens': min(ctx // 2, 48000),
            }
        elif ctx >= 131072:
            ideal_output = min(ctx // 2, 48000)
            params = {
                'context_length': ctx,
                'max_articles': 60,
                'max_content_extract': 1200,
                'max_rag_context': 20000,
                'max_output_tokens': ideal_output,
            }
        elif ctx >= 32768:
            ideal_output = min(ctx // 2, 16000)
            params = {
                'context_length': ctx,
                'max_articles': 40,
                'max_content_extract': 800,
                'max_rag_context': 10000,
                'max_output_tokens': ideal_output,
            }
        elif ctx >= 8192:
            ideal_output = min(ctx // 2, 5000)
            params = {
                'context_length': ctx,
                'max_articles': 20,
                'max_content_extract': 400,
                'max_rag_context': 3000,
                'max_output_tokens': ideal_output,
            }
        else:
            ideal_output = min(ctx // 2, 2000)
            params = {
                'context_length': ctx,
                'max_articles': 8,
                'max_content_extract': 200,
                'max_rag_context': 1500,
                'max_output_tokens': ideal_output,
            }

        # Plafonner par la limite réelle du provider si connue
        if provider_max > 0 and provider_max < params['max_output_tokens']:
            logger.info(f"[ADAPTIVE] max_output_tokens plafonné: {params['max_output_tokens']} → {provider_max} (limite provider)")
            params['max_output_tokens'] = provider_max

        return params

    def _set_default_provider(self) -> bool:
        # Gemini en priorité (1500 RPD), OpenRouter 2e (50 RPD), Ollama Cloud 3e (50 RPD)
        for pid in ['gemini', 'openrouter', 'ollama_cloud', 'cline', 'anthropic', 'openai', 'deepseek']:
            if pid in self.providers:
                return self.set_active_provider(pid)
        return False

    # ──────────────────────────────────────────────────────────────────────────
    # Génération HTTP directe
    # ──────────────────────────────────────────────────────────────────────────

    # Modèles qui ne supportent pas le rôle 'system' (Google AI Studio via OpenRouter)
    _NO_SYSTEM_ROLE_PATTERNS = ('gemma',)

    def _call_openai_compat(self, provider_id: str, messages: list) -> str:
        """Appel format OpenAI-compatible (OpenRouter, OpenAI, DeepSeek, Gemini), compté dans llm_usage (jour, modèle, origine,
        issue) : le quota gratuit est partagé par plusieurs consommateurs et aucun total n'existait."""
        model = (self.providers.get(provider_id) or {}).get('model', '')
        try:
            content = self._call_openai_compat_raw(provider_id, messages)
        except Exception as e:
            if 'throttle (local)' not in str(e):                      # refus local : aucun appel n'est parti vers l'API
                llm_usage.record(provider_id, model, llm_usage.outcome_of(error=e))
            raise
        llm_usage.record(provider_id, model, 'ok')
        return content

    def _call_openai_compat_raw(self, provider_id: str, messages: list) -> str:
        """Appel format OpenAI-compatible, sans comptage."""
        cfg  = self.providers[provider_id]
        spec = self.SUPPORTED_PROVIDERS[provider_id]

        # ── Gemini : plafond journalier de l'usage et limiteur du modèle (llm_routes), puis Gemma par l'API native ──
        if provider_id == 'gemini':
            refused = llm_routes.gate(cfg['model'], self.estimate_prompt_tokens(messages))
            if refused:
                logger.warning("[THROTTLE] Gemini %s : %s — modèle suivant", cfg['model'], refused)
                raise requests.exceptions.HTTPError(f"429 Gemini throttle (local) {cfg['model']} : {refused}")
            if llm_routes.is_gemma(cfg['model']):
                system = '\n\n'.join(m['content'] for m in messages if m['role'] == 'system' and m.get('content'))
                user = '\n\n'.join(m['content'] for m in messages if m['role'] != 'system' and m.get('content'))
                logger.info(f"[REMOTE] Appel {cfg['model']} (API native) max_tokens={cfg['max_tokens']}")
                return llm_routes.generate_content(cfg['model'], user, system=system or None, max_tokens=cfg['max_tokens'],
                                                   temperature=cfg['temperature'], timeout=TIMEOUT, api_key=cfg['api_key'])

        headers = {
            'Authorization': f"Bearer {cfg['api_key']}",
            'Content-Type': 'application/json',
            **spec.get('headers_extra', {})
        }

        # Certains modèles (Gemma via Google AI Studio) refusent le rôle 'system'
        # → on fusionne le contenu système dans le premier message utilisateur
        model_id = cfg['model'].lower()
        if any(tag in model_id for tag in self._NO_SYSTEM_ROLE_PATTERNS):
            merged = []
            sys_content = ''
            for m in messages:
                if m['role'] == 'system':
                    sys_content = m['content']
                else:
                    merged.append(dict(m))
            if sys_content and merged and merged[0]['role'] == 'user':
                merged[0]['content'] = f"{sys_content}\n\n{merged[0]['content']}"
            messages = merged

        payload = {
            'model': cfg['model'],
            'messages': messages,
            'temperature': cfg['temperature'],
            'max_tokens': cfg['max_tokens'],
        }
        logger.info(f"[REMOTE] Appel {cfg['model']} max_tokens={cfg['max_tokens']}")
        resp = requests.post(
            f"{cfg['base_url']}/chat/completions",
            json=payload,
            headers=headers,
            timeout=TIMEOUT
        )
        resp.raise_for_status()
        data = resp.json()
        content = data['choices'][0]['message']['content']
        finish = data.get('choices', [{}])[0].get('finish_reason', '')

        # Continuation automatique si tronqué (max 2 relances)
        continuations = 0
        while finish == 'length' and continuations < 2:
            continuations += 1
            logger.warning(f"[TRONCATION] Réponse tronquée (finish_reason=length, {len(content)} chars). Continuation {continuations}/2...")
            cont_messages = list(messages) + [
                {'role': 'assistant', 'content': content},
                {'role': 'user', 'content': 'Continue exactement où tu t\'es arrêté. Ne répète rien de ce qui précède. Termine toutes les sections restantes du rapport.'}
            ]
            cont_payload = {
                'model': cfg['model'],
                'messages': cont_messages,
                'temperature': cfg['temperature'],
                'max_tokens': cfg['max_tokens'],
            }
            try:
                cont_resp = requests.post(
                    f"{cfg['base_url']}/chat/completions",
                    json=cont_payload,
                    headers=headers,
                    timeout=TIMEOUT
                )
                cont_resp.raise_for_status()
                cont_data = cont_resp.json()
                continuation = cont_data['choices'][0]['message']['content']
                content += '\n' + continuation
                finish = cont_data.get('choices', [{}])[0].get('finish_reason', '')
                logger.info(f"[CONTINUATION] +{len(continuation)} chars ajoutés (total: {len(content)} chars)")
            except Exception as cont_err:
                logger.warning(f"[CONTINUATION] Échec relance {continuations}: {cont_err}")
                break

        if finish == 'length':
            logger.warning(f"[TRONCATION] Rapport toujours tronqué après {continuations} continuations ({len(content)} chars)")

        return content

    def _call_anthropic(self, provider_id: str, messages: list) -> str:
        """Appel natif Anthropic Messages API."""
        cfg = self.providers[provider_id]
        spec = self.SUPPORTED_PROVIDERS[provider_id]
        # Séparer system du reste
        system_content = ''
        user_messages = []
        for m in messages:
            if m['role'] == 'system':
                system_content = m['content']
            else:
                user_messages.append(m)
        headers = {
            'x-api-key': cfg['api_key'],
            'Content-Type': 'application/json',
            **spec.get('headers_extra', {})
        }
        payload = {
            'model': cfg['model'],
            'messages': user_messages,
            'max_tokens': cfg['max_tokens'],
            'temperature': cfg['temperature'],
        }
        if system_content:
            payload['system'] = system_content
        resp = requests.post(
            f"{cfg['base_url']}/v1/messages",
            json=payload,
            headers=headers,
            timeout=TIMEOUT
        )
        resp.raise_for_status()
        data = resp.json()
        return data['content'][0]['text']

    def _generate_with_provider(self, provider_id: str, prompt: str, report_type: str) -> Dict:
        start = time.time()
        if provider_id not in self.providers:
            return {'success': False, 'error': f'Provider {provider_id} non disponible',
                    'content': self._generate_fallback_response(report_type), 'provider': provider_id}

        system_msg = ("Tu es un expert en géopolitique et en analyse stratégique. "
                      "Génère des rapports analytiques de haute qualité en français, "
                      "structurés avec des titres Markdown (##, ###).")
        messages = [
            {'role': 'system', 'content': system_msg},
            {'role': 'user',   'content': prompt}
        ]

        try:
            if provider_id == 'anthropic':
                content = self._call_anthropic(provider_id, messages)
            else:
                content = self._call_openai_compat(provider_id, messages)

            elapsed = time.time() - start
            logger.info(f"[OK] {self.SUPPORTED_PROVIDERS[provider_id]['name']} terminé en {elapsed:.1f}s")
            return {
                'success': True,
                'content': content,
                'model': self.providers[provider_id]['model'],
                'provider': provider_id,
                'provider_name': self.SUPPORTED_PROVIDERS[provider_id]['name'],
                'generation_time_ms': int(elapsed * 1000),
            }

        except requests.Timeout:
            logger.error(f"[TIMEOUT] {provider_id}")
            return {'success': False, 'error': 'Timeout dépassé',
                    'content': self._generate_fallback_response(report_type), 'provider': provider_id}
        except requests.HTTPError as e:
            status = e.response.status_code if e.response is not None else '?'
            body = ''
            try:
                body = e.response.json().get('error', {}).get('message', '')
            except Exception:
                pass
            err = f"HTTP {status} : {body or str(e)}"
            logger.error(f"[ERROR] {provider_id} : {err}")
            return {'success': False, 'error': err,
                    'content': self._generate_fallback_response(report_type), 'provider': provider_id}
        except Exception as e:
            logger.error(f"[ERROR] {provider_id} : {e}")
            return {'success': False, 'error': str(e),
                    'content': self._generate_fallback_response(report_type), 'provider': provider_id}

    def generate_structured(self, system_prompt: str, user_prompt: str,
                            report_type: str = 'general',
                            provider_id: str = None, model: str = None,
                            temperature: float = None, max_tokens: int = None) -> Dict:
        """
        Génère une réponse avec system/user prompts distincts.
        Permet de surcharger temperature et max_tokens pour ce seul appel.
        Inclut un retry automatique sur 429/400 (modèles alternatifs OpenRouter).
        """
        # ── Circuit breaker global : cooldown si tous les providers 429 ──
        global _GLOBAL_COOLDOWN_UNTIL, _CONSECUTIVE_429_COUNT
        if time.monotonic() < _GLOBAL_COOLDOWN_UNTIL:
            remaining = int(_GLOBAL_COOLDOWN_UNTIL - time.monotonic())
            logger.warning("[CIRCUIT-BREAKER] Cooldown global actif (%ds restants) — appel LLM bloqué", remaining)
            return {'success': False, 'error': f'Circuit breaker actif ({remaining}s restants)',
                    'content': self._generate_fallback_response(report_type), 'circuit_breaker': True}

        target_provider = provider_id or self.active_provider
        if not target_provider and not self._set_default_provider():
            return {'success': False, 'error': 'Aucun provider disponible',
                    'content': self._generate_fallback_response(report_type)}
        target_provider = target_provider or self.active_provider
        # Si le provider demandé n'est pas initialisé, tenter le fallback
        if target_provider not in self.providers:
            logger.warning(f"[REMOTE] Provider '{target_provider}' non disponible, tentative fallback")
            if not self._set_default_provider():
                return {'success': False, 'error': f"Provider '{target_provider}' non configuré (clé API manquante ?)",
                        'content': self._generate_fallback_response(report_type)}
            target_provider = self.active_provider
        # Sauvegarder config actuelle, appliquer overrides temporaires. Le modèle d'origine est mémorisé AVANT l'override de cet appel :
        # le `finally` final le rétablit (auparavant il rétablissait le modèle déjà remplacé, et un essai avec un autre modèle
        # restait actif pour tous les appels suivants du worker jusqu'à son redémarrage).
        cfg = self.providers[target_provider]
        orig_temp   = cfg['temperature']
        orig_tokens = cfg['max_tokens']
        orig_model  = cfg['model']
        # Aiguillage par usage (llm_routes) : un petit appel fréquent (Oracle, notes, digest…) part sur la chaîne de son usage
        # (Gemma 4 d'abord) au lieu du modèle configuré, réservé aux rapports et au Trade-Bot. Un modèle demandé explicitement prime.
        usage = llm_routes.usage_of(report_type)
        route_siblings = None
        if target_provider == 'gemini' and not model and usage != llm_routes.RESERVED:
            route = llm_routes.chain(usage)
            model, route_siblings = route[0], list(route[1:])
        if model:
            cfg['model'] = model
        if temperature is not None:
            cfg['temperature'] = max(0.0, min(1.5, temperature))   # Oracle peut dépasser 1.0
        if max_tokens is not None:
            ctx_len = self.get_model_context_length(target_provider, cfg.get('model', ''))
            max_cap = min(ctx_len // 2, 48000) if ctx_len > 16000 else 16000
            cfg['max_tokens'] = max(1000, min(max_cap, max_tokens))

        messages = [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user',   'content': user_prompt},
        ]

        _kind_token = llm_usage._kind.set(str(report_type or 'unknown')[:40])
        try:
            start = time.time()
            if target_provider == 'anthropic':
                content = self._call_anthropic(target_provider, messages)
            else:
                content = self._call_openai_compat(target_provider, messages)
            elapsed = time.time() - start
            # Reset circuit breaker sur succès
            _CONSECUTIVE_429_COUNT = 0
            return {
                'success': True,
                'content': content,
                'model': cfg['model'],
                'provider': target_provider,
                'generation_time_ms': int(elapsed * 1000),
            }
        except requests.Timeout:
            return {'success': False, 'error': 'Timeout dépassé (180s)',
                    'content': self._generate_fallback_response(report_type)}
        except Exception as e:
            error_str = str(e)
            logger.error(f"[ERROR] generate_structured {target_provider}: {error_str}")

            # Retry automatique sur erreurs récupérables avec modèles alternatifs (OpenRouter)
            is_rate_limit = '429' in error_str
            is_payment_req = '402' in error_str
            is_bad_request = '400' in error_str
            is_model_gone = '404' in error_str
            if (is_rate_limit or is_payment_req or is_bad_request or is_model_gone) and target_provider == 'openrouter':
                tried = {model or orig_model, cfg['model']}
                free_models = self.fetch_free_models()
                reason = '429 rate-limit' if is_rate_limit else ('404 model-gone' if is_model_gone else ('402 payment-required' if is_payment_req else '400 bad-request'))
                logger.info(f"[RETRY-STRUCT] {reason} — essai modèles alternatifs ({len(free_models)} disponibles)")
                # 429 = rate limit au niveau du compte OpenRouter → tous les modèles gratuits sont bloqués
                # Passer directement au fallback Gemini au lieu de cycler inutilement
                if is_rate_limit and 'gemini' in self.providers:
                    logger.info("[RETRY-STRUCT] 429 rate-limit compte → skip cycle modèles, fallback Gemini direct")
                    free_models = []  # force skip de la boucle → tombe dans le fallback Gemini ci-dessous
                prompt_tokens = self.estimate_prompt_tokens(messages)
                free_models, skipped_ctx = self._filter_by_context(free_models, prompt_tokens)
                if skipped_ctx:
                    logger.info("[RETRY-STRUCT] %d modèle(s) gratuit(s) écarté(s) : fenêtre de contexte < prompt ≈ %d jetons",
                                skipped_ctx, prompt_tokens)
                _retry_count = 0
                for fm in free_models:
                    if fm['id'] in tried:
                        continue
                    if _retry_count >= 5:  # max 5 modèles alternatifs — évite timeout 300s
                        logger.info("[RETRY-STRUCT] Limite 5 essais atteinte — abandon")
                        break
                    tried.add(fm['id'])
                    _retry_count += 1
                    cfg['model'] = fm['id']
                    # Recalculer max_tokens pour le nouveau modèle
                    if max_tokens is not None:
                        new_ctx = self.get_model_context_length(target_provider, fm['id'])
                        new_cap = min(new_ctx // 2, 32000) if new_ctx > 16000 else 16000
                        cfg['max_tokens'] = max(1000, min(new_cap, max_tokens))
                    logger.info(f"[RETRY-STRUCT] Tentative avec {fm['id']}")
                    try:
                        start2 = time.time()
                        if target_provider == 'anthropic':
                            content = self._call_anthropic(target_provider, messages)
                        else:
                            content = self._call_openai_compat(target_provider, messages)
                        elapsed2 = time.time() - start2
                        logger.info(f"[OK] Succès avec modèle alternatif: {fm['id']}")
                        return {
                            'success': True,
                            'content': content,
                            'model': fm['id'],
                            'provider': target_provider,
                            'generation_time_ms': int(elapsed2 * 1000),
                            'fallback_model': fm['id'],
                        }
                    except Exception as retry_err:
                        retry_err_str = str(retry_err)
                        # Continuer sur erreurs récupérables (400, 404, 429)
                        if '429' not in retry_err_str and '400' not in retry_err_str and '404' not in retry_err_str:
                            logger.warning(f"[RETRY-STRUCT] Erreur non-récupérable sur {fm['id']}: {retry_err}")
                            break

            # Fallback Gemini si OpenRouter épuise tous ses modèles gratuits
            if target_provider == 'openrouter' and 'gemini' in self.providers:
                logger.info("[RETRY-STRUCT] OpenRouter exhausted — fallback Gemini")
                try:
                    gm_cfg = self.providers['gemini']
                    orig_gm_temp   = gm_cfg['temperature']
                    orig_gm_tokens = gm_cfg['max_tokens']
                    if temperature is not None:
                        gm_cfg['temperature'] = max(0.0, min(1.5, temperature))
                    if max_tokens is not None:
                        gm_cfg['max_tokens'] = max(1000, min(8192, max_tokens))
                    gm_content = self._call_openai_compat('gemini', messages)
                    return {
                        'success': True,
                        'content': gm_content,
                        'model': gm_cfg['model'],
                        'provider': 'gemini',
                        'fallback_from': 'openrouter',
                        'generation_time_ms': 0,
                    }
                except Exception as gm_err:
                    logger.warning(f"[RETRY-STRUCT] Fallback Gemini échoué: {gm_err}")
                finally:
                    gm_cfg['temperature'] = orig_gm_temp
                    gm_cfg['max_tokens']  = orig_gm_tokens

            # Modèles frères Gemini (autre quota, même fournisseur) avant de quitter Google. Un 400 de Gemma peut tenir à la famille
            # de modèles (le modèle suivant a sa chance) ; un 400 d'un Flash Lite tient au prompt et se reproduirait sur son frère.
            retryable = (is_rate_limit or is_model_gone or any(c in error_str for c in ('500', '502', '503', '504'))
                         or (is_bad_request and llm_routes.is_gemma(cfg.get('model', ''))))
            if target_provider == 'gemini' and retryable:
                need = self.estimate_prompt_tokens(messages)
                tried_models = {model or '', cfg.get('model', '')} | ({orig_model} if route_siblings is None else set())
                tried_here = 0
                for sibling in (route_siblings if route_siblings is not None else self.gemini_fallback_models()):
                    if sibling in tried_models or tried_here >= self.MAX_GEMINI_SIBLINGS:
                        continue
                    if not self._fits_context('gemini', sibling, need):
                        logger.info("[RETRY-STRUCT] Modèle Gemini %s écarté : fenêtre de contexte < prompt ≈ %d jetons", sibling, need)
                        continue
                    tried_models.add(sibling)
                    tried_here += 1
                    cfg['model'] = sibling
                    logger.info("[RETRY-STRUCT] Gemini %s indisponible (%s) — essai du modèle frère %s", orig_model, error_str[:60], sibling)
                    try:
                        start3 = time.time()
                        content = self._call_openai_compat('gemini', messages)
                        return {'success': True, 'content': content, 'model': sibling, 'provider': 'gemini',
                                'fallback_from': 'gemini', 'fallback_model': sibling,
                                'generation_time_ms': int((time.time() - start3) * 1000)}
                    except Exception as sib_err:
                        logger.warning("[RETRY-STRUCT] Modèle frère %s : %s", sibling, sib_err)
                        error_str = str(sib_err)

            # Fallback OpenRouter si Gemini échoue (symétrique)
            if target_provider == 'gemini' and 'openrouter' in self.providers:
                logger.info("[RETRY-STRUCT] Gemini failed — fallback OpenRouter")
                try:
                    or_cfg = self.providers['openrouter']
                    orig_or_temp   = or_cfg['temperature']
                    orig_or_tokens = or_cfg['max_tokens']
                    orig_or_model  = or_cfg['model']
                    if temperature is not None:
                        or_cfg['temperature'] = max(0.0, min(1.5, temperature))
                    if max_tokens is not None:
                        new_ctx = self.get_model_context_length('openrouter', or_cfg.get('model', ''))
                        new_cap = min(new_ctx // 2, 32000) if new_ctx > 16000 else 16000
                        or_cfg['max_tokens'] = max(1000, min(new_cap, max_tokens))
                    # Essayer les modèles gratuits OpenRouter en séquence
                    free_models = self.fetch_free_models() or [{'id': orig_or_model}]       # découverte vide : le modèle configuré
                    prompt_tokens = self.estimate_prompt_tokens(messages)
                    free_models, skipped_ctx = self._filter_by_context(free_models, prompt_tokens)
                    if skipped_ctx:
                        logger.info("[RETRY-STRUCT] %d modèle(s) OpenRouter écarté(s) : fenêtre de contexte < prompt ≈ %d jetons%s",
                                    skipped_ctx, prompt_tokens, '' if free_models else ' — aucun modèle de secours OpenRouter utilisable')
                    tried_or = set()
                    for fm in free_models:
                        fm_id = fm['id'] if isinstance(fm, dict) else fm
                        if fm_id in tried_or:
                            continue
                        if len(tried_or) >= 3:
                            break
                        tried_or.add(fm_id)
                        or_cfg['model'] = fm_id
                        try:
                            or_content = self._call_openai_compat('openrouter', messages)
                            logger.info(f"[RETRY-STRUCT] Fallback OpenRouter OK: {fm_id}")
                            return {
                                'success': True,
                                'content': or_content,
                                'model': fm_id,
                                'provider': 'openrouter',
                                'fallback_from': 'gemini',
                                'generation_time_ms': 0,
                            }
                        except Exception as or_err:
                            logger.warning(f"[RETRY-STRUCT] OpenRouter {fm_id}: {or_err}")
                            continue
                except Exception as or_fallback_err:
                    logger.warning(f"[RETRY-STRUCT] Fallback OpenRouter échoué: {or_fallback_err}")
                finally:
                    try:
                        or_cfg['temperature'] = orig_or_temp
                        or_cfg['max_tokens']  = orig_or_tokens
                        or_cfg['model']       = orig_or_model
                    except Exception:
                        pass

            # Dernier fallback : Ollama Cloud puis Cline (quotas indépendants)
            for _fb_pid in ['ollama_cloud', 'cline']:
                if target_provider != _fb_pid and _fb_pid in self.providers:
                    _fb_name = self.SUPPORTED_PROVIDERS[_fb_pid]['name']
                    _need = self.estimate_prompt_tokens(messages)
                    if not self._fits_context(_fb_pid, self.providers[_fb_pid].get('model', ''), _need):
                        logger.info("[RETRY-STRUCT] %s écarté : fenêtre de contexte < prompt ≈ %d jetons", _fb_name, _need)
                        continue
                    logger.info(f"[RETRY-STRUCT] Dernier fallback → {_fb_name}")
                    try:
                        _fb_cfg = self.providers[_fb_pid]
                        _orig_t = _fb_cfg['temperature']
                        _orig_m = _fb_cfg['max_tokens']
                        if temperature is not None:
                            _fb_cfg['temperature'] = max(0.0, min(1.5, temperature))
                        if max_tokens is not None:
                            _fb_cfg['max_tokens'] = max(1000, min(16000, max_tokens))
                        _fb_content = self._call_openai_compat(_fb_pid, messages)
                        return {
                            'success': True,
                            'content': _fb_content,
                            'model': _fb_cfg['model'],
                            'provider': _fb_pid,
                            'fallback_from': target_provider,
                            'generation_time_ms': 0,
                        }
                    except Exception as _fb_err:
                        logger.warning(f"[RETRY-STRUCT] Fallback {_fb_name} échoué: {_fb_err}")
                    finally:
                        _fb_cfg['temperature'] = _orig_t
                        _fb_cfg['max_tokens']  = _orig_m

            # ── Circuit breaker : tous les providers ont échoué. Un refus LOCAL (plafond d'un petit usage, limiteur) n'a rien
            # envoyé à l'API : il n'ouvre pas le disjoncteur, qui bloquerait aussi les rapports et le Trade-Bot pendant 15 min ──
            if '429' in error_str and '(local)' not in error_str:
                _CONSECUTIVE_429_COUNT += 1
                if _CONSECUTIVE_429_COUNT >= _CONSECUTIVE_429_THRESHOLD:
                    _GLOBAL_COOLDOWN_UNTIL = time.monotonic() + _GLOBAL_COOLDOWN_SECS
                    logger.error(
                        "[CIRCUIT-BREAKER] %d échecs 429 consécutifs → cooldown global %ds",
                        _CONSECUTIVE_429_COUNT, _GLOBAL_COOLDOWN_SECS
                    )
                    _CONSECUTIVE_429_COUNT = 0
            return {'success': False, 'error': error_str,
                    'content': self._generate_fallback_response(report_type)}
        finally:
            llm_usage._kind.reset(_kind_token)
            cfg['temperature'] = orig_temp
            cfg['max_tokens']  = orig_tokens
            cfg['model'] = orig_model

    def generate(self, prompt: str, report_type: str = 'general', provider_id: str = None, model: str = None) -> Dict:
        """Voir `_generate_impl`. Enveloppe : origine des appels comptée, et modèle demandé pour CET appel non conservé ensuite."""
        prov = provider_id or self.active_provider
        orig_model = (self.providers.get(prov) or {}).get('model') if prov else None
        token = llm_usage._kind.set(str(report_type or 'unknown')[:40])
        try:
            return self._generate_impl(prompt, report_type, provider_id, model)
        finally:
            llm_usage._kind.reset(token)
            if model and orig_model and prov in self.providers:
                self.providers[prov]['model'] = orig_model

    def _generate_impl(self, prompt: str, report_type: str = 'general', provider_id: str = None, model: str = None) -> Dict:
        """
        Génère une réponse via le provider actif, avec fallback automatique.

        Args:
            prompt: Le prompt à envoyer au LLM
            report_type: Type de rapport (pour le fallback)
            provider_id: Provider spécifique à utiliser (optionnel)
            model: Modèle spécifique à utiliser (optionnel)
        """
        # ── Circuit breaker global ──
        global _GLOBAL_COOLDOWN_UNTIL, _CONSECUTIVE_429_COUNT
        if time.monotonic() < _GLOBAL_COOLDOWN_UNTIL:
            remaining = int(_GLOBAL_COOLDOWN_UNTIL - time.monotonic())
            logger.warning("[CIRCUIT-BREAKER] Cooldown global actif (%ds restants) — appel LLM bloqué", remaining)
            return {'success': False, 'error': f'Circuit breaker actif ({remaining}s restants)',
                    'content': self._generate_fallback_response(report_type), 'circuit_breaker': True}

        # Si un provider spécifique est demandé, l'utiliser
        target_provider = provider_id or self.active_provider
        
        if not target_provider and not self._set_default_provider():
            return {
                'success': False,
                'error': "Aucun provider disponible — configurez une clé API dans Paramètres.",
                'content': self._generate_fallback_response(report_type),
                'provider': None
            }
        
        target_provider = target_provider or self.active_provider
        
        # Configurer le modèle si spécifié
        if model and target_provider in self.providers:
            self.providers[target_provider]['model'] = model

        result = self._generate_with_provider(target_provider, prompt, report_type)
        if result['success']:
            _CONSECUTIVE_429_COUNT = 0
            return result

        # Retry automatique sur erreurs récupérables (modèle retiré, rate limit, quota, bad request)
        error_str = str(result.get('error', ''))
        is_rate_limit    = '429' in error_str
        is_daily_quota   = 'per-day' in error_str or 'per_day' in error_str or 'daily' in error_str.lower()
        is_payment_req   = '402' in error_str
        is_bad_request   = '400' in error_str  # format invalide ou modèle incompatible
        is_model_gone    = '404' in error_str  # modèle retiré/renommé d'OpenRouter

        # Quota journalier épuisé → inutile de retry, sauter directement aux fallbacks
        if is_rate_limit and is_daily_quota:
            logger.warning(f"[QUOTA] Quota journalier épuisé pour {target_provider} — skip retries, fallback direct")
            # Sauter directement au fallback cross-provider (Gemini/Ollama Cloud)
            cross_fallback = []
            for pid in ['gemini', 'ollama_cloud', 'openrouter', 'anthropic', 'openai', 'deepseek']:
                if pid != target_provider and pid in self.providers:
                    cross_fallback.append(pid)
            for fallback_pid in cross_fallback:
                logger.info(f"[QUOTA-FALLBACK] Essai {fallback_pid} après quota {target_provider}")
                r = self._generate_with_provider(fallback_pid, prompt, report_type)
                if r['success']:
                    r['fallback_used'] = True
                    r['fallback_from'] = target_provider
                    return r
                fb_err = str(r.get('error', ''))
                # Si ce fallback aussi est en quota journalier, passer au suivant sans retry
                if 'per-day' in fb_err or 'per_day' in fb_err or 'daily' in fb_err.lower():
                    logger.warning(f"[QUOTA] {fallback_pid} aussi en quota journalier — suivant")
                    continue
                if '429' in fb_err:
                    # Rate-limit par minute = retryable une seule fois
                    import time as _time
                    _time.sleep(30)
                    r2 = self._generate_with_provider(fallback_pid, prompt, report_type)
                    if r2['success']:
                        r2['fallback_used'] = True
                        r2['fallback_from'] = target_provider
                        return r2
            return result  # Tous les providers épuisés

        if (is_rate_limit or is_payment_req or is_bad_request or is_model_gone) and target_provider == 'openrouter':
            tried_model = self.providers.get('openrouter', {}).get('model', '')

            # 429 = rate limit par minute → attendre puis retenter (max 1 retry, pas 3)
            if is_rate_limit:
                wait_secs = 30
                logger.info(f"[RETRY] 429 rate-limit minute — attente {wait_secs}s")
                import time as _time
                _time.sleep(wait_secs)
                r = self._generate_with_provider('openrouter', prompt, report_type)
                if r['success']:
                    r['fallback_model'] = tried_model
                    logger.info(f"[OK] Succès après attente {wait_secs}s")
                    return r

            # 404/402/400 = modèle invalide → rotation de modèles alternatifs
            tried = {model or tried_model, tried_model}
            free_models = self.fetch_free_models()
            reason = '429 rate-limit' if is_rate_limit else ('404 model-gone' if is_model_gone else ('402 payment-required' if is_payment_req else '400 bad-request'))
            logger.info(f"[RETRY] {reason} — essai modèles alternatifs ({len(free_models)} disponibles)")
            _retry_count = 0
            for fm in free_models:
                if fm['id'] in tried:
                    continue
                if _retry_count >= 5:
                    logger.info("[RETRY] Limite 5 essais atteinte — abandon")
                    break
                tried.add(fm['id'])
                _retry_count += 1
                self.providers['openrouter']['model'] = fm['id']
                logger.info(f"[RETRY] Tentative avec {fm['id']}")
                r = self._generate_with_provider('openrouter', prompt, report_type)
                if r['success']:
                    r['fallback_model'] = fm['id']
                    logger.info(f"[OK] Succès avec modèle alternatif: {fm['id']}")
                    return r
                # Continuer si l'erreur est encore récupérable (429, 404, 400)
                new_err = str(r.get('error', ''))
                if '429' not in new_err and '404' not in new_err and '400' not in new_err:
                    logger.warning(f"[RETRY] Erreur non-récupérable sur {fm['id']}: {r.get('error')}")
                    break
            # Restaurer le modèle d'origine
            if tried_model:
                self.providers['openrouter']['model'] = tried_model

        # Fallback cross-provider : Gemini ↔ OpenRouter
        cross_fallback = []
        if target_provider == 'openrouter' and 'gemini' in self.providers:
            cross_fallback = ['gemini']
        elif target_provider == 'gemini' and 'openrouter' in self.providers:
            cross_fallback = ['openrouter']
        # Ajouter les autres providers disponibles (ollama_cloud = quotas indépendants)
        for pid in ['gemini', 'openrouter', 'ollama_cloud', 'cline', 'anthropic', 'openai', 'deepseek']:
            if pid not in cross_fallback and pid != target_provider and pid in self.providers:
                cross_fallback.append(pid)

        for fallback_pid in cross_fallback:
            logger.info(f"[FALLBACK] generate() — essai {fallback_pid} après échec {target_provider}")
            r = self._generate_with_provider(fallback_pid, prompt, report_type)
            if r['success']:
                r['fallback_used'] = True
                r['fallback_from'] = target_provider
                logger.info(f"[FALLBACK] Succès avec {fallback_pid}")
                return r
            fb_err = str(r.get('error', ''))
            # Gemini 429 → 1 seul retry (30s) — pas de boucle
            if fallback_pid == 'gemini' and '429' in fb_err:
                # Si quota journalier, pas de retry
                if 'per-day' not in fb_err and 'daily' not in fb_err.lower():
                    logger.info("[FALLBACK] Gemini 429 RPM — attente 30s")
                    time.sleep(30)
                    r2 = self._generate_with_provider('gemini', prompt, report_type)
                    if r2['success']:
                        r2['fallback_used'] = True
                        r2['fallback_from'] = target_provider
                        return r2
                else:
                    logger.warning("[FALLBACK] Gemini quota journalier — skip")
            # Si OpenRouter échoue
            if fallback_pid == 'openrouter':
                saved_model = self.providers.get('openrouter', {}).get('model', '')

                # 429 quota journalier → skip retries
                if '429' in fb_err and ('per-day' in fb_err or 'daily' in fb_err.lower()):
                    logger.warning("[FALLBACK] OpenRouter quota journalier — skip retries")
                # 429 rate-limit minute → 1 seul retry
                elif '429' in fb_err:
                    logger.info("[FALLBACK] OpenRouter 429 RPM — attente 30s")
                    time.sleep(30)
                    r2 = self._generate_with_provider('openrouter', prompt, report_type)
                    if r2['success']:
                        r2['fallback_used'] = True
                        r2['fallback_from'] = target_provider
                        return r2

                # Autres erreurs (404, 402, 400) → rotation de modèles gratuits
                fb_tried = {saved_model}
                free_models = self.fetch_free_models()
                logger.info(f"[FALLBACK] OpenRouter erreur ({fb_err[:80]}) — rotation modèles gratuits ({len(free_models)})")
                for fm in free_models:
                    if fm['id'] in fb_tried:
                        continue
                    if len(fb_tried) > 5:
                        break
                    fb_tried.add(fm['id'])
                    self.providers['openrouter']['model'] = fm['id']
                    r2 = self._generate_with_provider('openrouter', prompt, report_type)
                    if r2['success']:
                        r2['fallback_used'] = True
                        r2['fallback_from'] = target_provider
                        r2['fallback_model'] = fm['id']
                        logger.info(f"[FALLBACK] Succès avec OpenRouter/{fm['id']}")
                        return r2
                if saved_model:
                    self.providers['openrouter']['model'] = saved_model

        # ── Circuit breaker : tous les providers ont échoué dans generate() ──
        final_err = str(result.get('error', ''))
        if '429' in final_err and '(local)' not in final_err:        # refus local : rien n'est parti vers l'API
            _CONSECUTIVE_429_COUNT += 1
            if _CONSECUTIVE_429_COUNT >= _CONSECUTIVE_429_THRESHOLD:
                _GLOBAL_COOLDOWN_UNTIL = time.monotonic() + _GLOBAL_COOLDOWN_SECS
                logger.error(
                    "[CIRCUIT-BREAKER] %d échecs 429 consécutifs (generate) → cooldown global %ds",
                    _CONSECUTIVE_429_COUNT, _GLOBAL_COOLDOWN_SECS
                )
                _CONSECUTIVE_429_COUNT = 0

        return result

    # ──────────────────────────────────────────────────────────────────────────
    # Test de connexion
    # ──────────────────────────────────────────────────────────────────────────

    def test_connection(self, provider_id: str = None) -> Dict:
        pid = provider_id or self.active_provider
        if not pid:
            return {'success': False, 'error': 'Aucun provider spécifié'}
        if pid not in self.providers:
            # Essayer de l'initialiser à la volée
            if not self._init_provider(pid):
                return {'success': False, 'error': f'{pid} non configuré (clé API manquante)'}

        messages = [
            {'role': 'system', 'content': 'Réponds brièvement.'},
            {'role': 'user',   'content': 'Confirme que tu es opérationnel en une phrase.'}
        ]
        # Sauvegarder et réduire max_tokens pour le test
        orig_tokens = self.providers[pid]['max_tokens']
        self.providers[pid]['max_tokens'] = 60
        start = time.time()
        try:
            if pid == 'anthropic':
                content = self._call_anthropic(pid, messages)
            else:
                content = self._call_openai_compat(pid, messages)
            elapsed = time.time() - start
            return {
                'success': True,
                'provider': pid,
                'provider_name': self.SUPPORTED_PROVIDERS[pid]['name'],
                'model': self.providers[pid]['model'],
                'response_time': round(elapsed, 2),
                'message': f"Connecté à {self.SUPPORTED_PROVIDERS[pid]['name']} ({elapsed:.1f}s)",
                'connected': True
            }
        except Exception as e:
            return {'success': False, 'error': str(e), 'connected': False, 'provider': pid}
        finally:
            self.providers[pid]['max_tokens'] = orig_tokens

    def test_all_connections(self) -> List[Dict]:
        return [self.test_connection(pid) for pid in self.providers]

    # ──────────────────────────────────────────────────────────────────────────
    # Utilitaires
    # ──────────────────────────────────────────────────────────────────────────

    def get_available_providers(self) -> List[Dict]:
        result = []
        for pid, spec in self.SUPPORTED_PROVIDERS.items():
            result.append({
                'id': pid,
                'name': spec['name'],
                'base_url': spec['base_url'],
                'models': spec['models'],
                'available': pid in self.providers,
                'configured': pid in self.providers,
                'active': pid == self.active_provider,
            })
        return result

    def get_provider_models(self, provider_id: str) -> List[str]:
        return self.SUPPORTED_PROVIDERS.get(provider_id, {}).get('models', [])

    def _generate_fallback_response(self, report_type: str) -> str:
        return f"""## RAPPORT {report_type.upper()} — MODE DÉGRADÉ

**Aucun service IA distant disponible.**

Pour activer la génération par IA distante :
1. Allez dans **Paramètres → Gestion des Clés API**
2. Configurez **OpenRouter** (ou Anthropic, DeepSeek)
3. Sélectionnez le provider dans l'interface de génération

---
*Rapport de secours généré par GEOPOL Analytics*"""


# ── Factory function ─────────────────────────────────────────────────────────

def create_remote_llm_service(api_keys_manager=None) -> RemoteLLMService:
    """Crée et retourne une instance de RemoteLLMService."""
    return RemoteLLMService(api_keys_manager=api_keys_manager)
