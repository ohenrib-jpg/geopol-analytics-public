"""
Configuration des providers LLM pour DS_Agent
Lit .env et expose les mêmes configurations que Flask/config_ia.py
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Charger .env depuis la racine du projet (DS_Agent/.. = GEO/)
env_path = Path(__file__).parent.parent / '.env'
if env_path.exists():
    load_dotenv(dotenv_path=str(env_path))
else:
    # Fallback: charger depuis le répertoire courant
    load_dotenv()

# Providers supportés
PROVIDERS = {
    'gemini': {
        'name': 'Google AI Studio (Gemini)',
        'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai',
        'default_model': os.getenv('GEMINI_MODEL', 'gemini-3.5-flash-lite'),
        'api_key_env': 'GEMINI_API_KEY',
        'headers_extra': {}
    },
    'openrouter': {
        'name': 'OpenRouter',
        'base_url': os.getenv('OPENROUTER_BASE_URL', 'https://openrouter.ai/api/v1'),
        'default_model': os.getenv('OPENROUTER_MODEL', 'google/gemma-3-27b-it:free'),
        'api_key_env': 'OPENROUTER_API_KEY',
        'headers_extra': {
            'HTTP-Referer': os.getenv('OPENROUTER_HTTP_REFERER', 'https://geopol-analytics.local'),
            'X-Title': os.getenv('OPENROUTER_X_TITLE', 'GEOPOL Analytics')
        }
    },
    'deepseek': {
        'name': 'DeepSeek',
        'base_url': os.getenv('DEEPSEEK_BASE_URL', 'https://api.deepseek.com/v1'),
        'default_model': os.getenv('DEEPSEEK_MODEL', 'deepseek-coder'),
        'api_key_env': 'DEEPSEEK_API_KEY',
        'headers_extra': {}
    },
    'anthropic': {
        'name': 'Anthropic',
        'base_url': os.getenv('ANTHROPIC_BASE_URL', 'https://api.anthropic.com/v1'),
        'default_model': os.getenv('ANTHROPIC_MODEL', 'claude-3-5-sonnet-20241022'),
        'api_key_env': 'ANTHROPIC_API_KEY',
        'headers_extra': {
            'anthropic-version': '2023-06-01'
        }
    },
    'openai': {
        'name': 'OpenAI',
        'base_url': os.getenv('OPENAI_BASE_URL', 'https://api.openai.com/v1'),
        'default_model': os.getenv('OPENAI_MODEL', 'gpt-4o'),
        'api_key_env': 'OPENAI_API_KEY',
        'headers_extra': {}
    },
    'llamaclient': {
        'name': 'Llama.cpp Local',
        'base_url': os.getenv('LLAMACLIENT_BASE_URL', 'http://localhost:8080'),
        'default_model': os.getenv('LLAMACLIENT_MODEL', 'Qwen3.5-2B.Q2_K.gguf'),
        'api_key_env': None,  # Pas de clé API pour le serveur local
        'headers_extra': {}
    },
    'cline': {
        'name': 'Cline.bot',
        'base_url': 'https://api.cline.bot/api/v1',
        'default_model': 'minimax/minimax-m2.5',
        'api_key_env': 'CLINE_API_KEY',
        'headers_extra': {}
    }
}

# Préférences globales — Gemini prioritaire pour les briefs OMEGA (free tier ~20 RPD)
# Fallback OpenRouter (50 RPD free) puis Ollama Cloud (50 RPD free, quotas indépendants)
PREFERENCES = {
    'default_provider': os.getenv('DS_AGENT_PROVIDER', os.getenv('IA_DEFAULT_PROVIDER', 'gemini')),
    'default_model': os.getenv('DS_AGENT_MODEL', ''),  # vide = utiliser le default du provider
    'fallback_provider': os.getenv('IA_FALLBACK_PROVIDER', 'openrouter'),
    'timeout': int(os.getenv('IA_TIMEOUT_THRESHOLD', '60')),
    'max_retries': int(os.getenv('IA_MAX_RETRIES', '3')),
}

def get_provider_config(provider_name: str):
    """Retourne la config d'un provider, ou None si inconnu."""
    return PROVIDERS.get(provider_name)

def get_api_key(provider_name: str) -> str:
    """Récupère la clé API pour un provider depuis l'environnement."""
    config = get_provider_config(provider_name)
    if not config:
        return ''
    api_key_env = config.get('api_key_env')
    if not api_key_env:
        return ''  # Provider sans clé API (ex: llamaclient local)
    return os.getenv(api_key_env, '')

def _load_ia_config() -> dict:
    """Lit instance/ia_config.json (sélection UI) — silencieux si absent."""
    try:
        config_path = Path(__file__).parent.parent / 'instance' / 'ia_config.json'
        if config_path.exists():
            import json
            with open(str(config_path), 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception:
        pass
    return {}

def get_default_model(provider_name: str) -> str:
    """
    Retourne le modèle par défaut pour un provider.
    Priorité : 1. ia_config.json (sélection UI)  2. env vars  3. défaut hardcodé
    """
    # 1. Config sauvegardée via le panneau de configuration
    ia_cfg = _load_ia_config()
    saved_model = ia_cfg.get('providers', {}).get(provider_name, {}).get('model', '')
    if saved_model:
        return saved_model

    # 2. env vars + défaut provider
    config = get_provider_config(provider_name)
    if not config:
        return ''
    model = PREFERENCES.get('default_model') or config['default_model']
    return model
