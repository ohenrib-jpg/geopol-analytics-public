# Flask/config_ia.py
"""
Configuration pour les services IA et les providers LLM
"""

import os
from dotenv import load_dotenv

load_dotenv()

# =============================================================================
# MODÈLES IA GRÁTUITS (via OpenRouter)
# =============================================================================

FREE_MODELS = {
    'openrouter': [
        # Fallback statique — les modèles réels sont découverts dynamiquement
        # au démarrage via RemoteLLMService.fetch_free_models()
        # Liste mise à jour : mars 2026
        {
            'id': 'google/gemma-3-27b-it:free',
            'name': 'Gemma 3 27B (recommandé)',
            'description': 'Google Gemma 3 27B — excellent qualité, contexte 131k',
            'context_length': 131072,
            'supports_function_calling': False
        },
        {
            'id': 'google/gemma-3-12b-it:free',
            'name': 'Gemma 3 12B',
            'description': 'Google Gemma 3 12B — bon équilibre qualité/vitesse',
            'context_length': 131072,
            'supports_function_calling': False
        },
        {
            'id': 'meta-llama/llama-3.3-70b-instruct:free',
            'name': 'Llama 3.3 70B',
            'description': 'Meta Llama 3.3 70B — très performant, analyse approfondie',
            'context_length': 131072,
            'supports_function_calling': False
        },
        {
            'id': 'meta-llama/llama-3.2-3b-instruct:free',
            'name': 'Llama 3.2 3B (rapide)',
            'description': 'Meta Llama 3.2 3B — ultra rapide, contexte 131k',
            'context_length': 131072,
            'supports_function_calling': False
        },
        {
            'id': 'google/gemma-3-4b-it:free',
            'name': 'Gemma 3 4B',
            'description': 'Google Gemma 3 4B — léger et rapide',
            'context_length': 131072,
            'supports_function_calling': False
        },
        {
            'id': 'stepfun/step-3.5-flash:free',
            'name': 'StepFun Step 3.5 Flash',
            'description': 'StepFun — rapide, bon pour les synthèses courtes',
            'context_length': 32768,
            'supports_function_calling': False
        },
        {
            'id': 'qwen/qwen-2.5-72b-instruct:free',
            'name': 'Qwen 2.5 72B',
            'description': 'Alibaba Qwen 2.5 72B — très performant, contexte 131k',
            'context_length': 131072,
            'supports_function_calling': False
        },
        {
            'id': 'deepseek/deepseek-chat-v3-0324:free',
            'name': 'DeepSeek V3',
            'description': 'DeepSeek V3 — excellent pour l\'analyse, contexte 131k',
            'context_length': 131072,
            'supports_function_calling': False
        },
    ]
}

# =============================================================================
# CONFIGURATION IA - PROVIDERS LLM
# =============================================================================

IA_PROVIDERS = {
    'openrouter': {
        'enabled': os.getenv('OPENROUTER_ENABLED', 'true').lower() == 'true',
        'api_key': os.getenv('OPENROUTER_API_KEY', ''),
        'model': os.getenv('OPENROUTER_MODEL', 'claude-3-5-sonnet-20241022'),
        'base_url': os.getenv('OPENROUTER_BASE_URL', 'https://openrouter.ai/api/v1'),
        'max_tokens': int(os.getenv('OPENROUTER_MAX_TOKENS', '4096')),
        'temperature': float(os.getenv('OPENROUTER_TEMPERATURE', '0.7')),
        'timeout': int(os.getenv('OPENROUTER_TIMEOUT', '60')),
        'cache_enabled': os.getenv('OPENROUTER_CACHE_ENABLED', 'true').lower() == 'true',
        'cache_ttl': int(os.getenv('OPENROUTER_CACHE_TTL', '3600'))
    },

    'anthropic': {
        'enabled': os.getenv('ANTHROPIC_ENABLED', 'true').lower() == 'true',
        'api_key': os.getenv('ANTHROPIC_API_KEY', ''),
        'model': os.getenv('ANTHROPIC_MODEL', 'claude-3-5-sonnet-20241022'),
        'base_url': os.getenv('ANTHROPIC_BASE_URL', 'https://api.anthropic.com'),
        'max_tokens': int(os.getenv('ANTHROPIC_MAX_TOKENS', '4096')),
        'temperature': float(os.getenv('ANTHROPIC_TEMPERATURE', '0.7')),
        'timeout': int(os.getenv('ANTHROPIC_TIMEOUT', '60')),
        'cache_enabled': os.getenv('ANTHROPIC_CACHE_ENABLED', 'true').lower() == 'true',
        'cache_ttl': int(os.getenv('ANTHROPIC_CACHE_TTL', '3600'))
    },

    'deepseek': {
        'enabled': os.getenv('DEEPSEEK_ENABLED', 'true').lower() == 'true',
        'api_key': os.getenv('DEEPSEEK_API_KEY', ''),
        'model': os.getenv('DEEPSEEK_MODEL', 'deepseek-coder-6.7b-instruct'),
        'base_url': os.getenv('DEEPSEEK_BASE_URL', 'https://api.deepseek.com'),
        'max_tokens': int(os.getenv('DEEPSEEK_MAX_TOKENS', '4096')),
        'temperature': float(os.getenv('DEEPSEEK_TEMPERATURE', '0.7')),
        'timeout': int(os.getenv('DEEPSEEK_TIMEOUT', '60')),
        'cache_enabled': os.getenv('DEEPSEEK_CACHE_ENABLED', 'true').lower() == 'true',
        'cache_ttl': int(os.getenv('DEEPSEEK_CACHE_TTL', '3600'))
    },

    'llamaclient': {
        'enabled': os.getenv('LLAMACLIENT_ENABLED', 'true').lower() == 'true',
        'model': os.getenv('LLAMACLIENT_MODEL', 'llama-3.1-8b-instruct'),
        'base_url': os.getenv('LLAMACLIENT_BASE_URL', 'http://localhost:8080'),
        'max_tokens': int(os.getenv('LLAMACLIENT_MAX_TOKENS', '4096')),
        'temperature': float(os.getenv('LLAMACLIENT_TEMPERATURE', '0.7')),
        'timeout': int(os.getenv('LLAMACLIENT_TIMEOUT', '60')),
        'cache_enabled': os.getenv('LLAMACLIENT_CACHE_ENABLED', 'true').lower() == 'true',
        'cache_ttl': int(os.getenv('LLAMACLIENT_CACHE_TTL', '3600'))
    },

    'openai': {
        'enabled': os.getenv('OPENAI_ENABLED', 'true').lower() == 'true',
        'api_key': os.getenv('OPENAI_API_KEY', ''),
        'model': os.getenv('OPENAI_MODEL', 'gpt-4o'),
        'base_url': os.getenv('OPENAI_BASE_URL', 'https://api.openai.com'),
        'max_tokens': int(os.getenv('OPENAI_MAX_TOKENS', '4096')),
        'temperature': float(os.getenv('OPENAI_TEMPERATURE', '0.7')),
        'timeout': int(os.getenv('OPENAI_TIMEOUT', '60')),
        'cache_enabled': os.getenv('OPENAI_CACHE_ENABLED', 'true').lower() == 'true',
        'cache_ttl': int(os.getenv('OPENAI_CACHE_TTL', '3600'))
    }
}

# =============================================================================
# PREFERENCES GLOBALES
# =============================================================================

IA_PREFERENCES = {
    'default_provider': os.getenv('IA_DEFAULT_PROVIDER', 'openrouter'),
    'default_model': os.getenv('IA_DEFAULT_MODEL', ''),
    'fallback_provider': os.getenv('IA_FALLBACK_PROVIDER', 'anthropic'),
    'ai_preference': os.getenv('IA_AI_PREFERENCE', 'remote'),  # 'local' ou 'remote'
    'rag_enabled': os.getenv('IA_RAG_ENABLED', 'true').lower() == 'true',
    'batch_processing': os.getenv('IA_BATCH_PROCESSING', 'true').lower() == 'true',
    'auto_switch_provider': os.getenv('IA_AUTO_SWITCH_PROVIDER', 'false').lower() == 'true',
    'performance_monitoring': os.getenv('IA_PERFORMANCE_MONITORING', 'true').lower() == 'true',
    'usage_statistics': os.getenv('IA_USAGE_STATISTICS', 'true').lower() == 'true'
}

# =============================================================================
# PARAMETRES DE PERFORMANCE
# =============================================================================

PERFORMANCE_CONFIG = {
    'timeout_threshold': int(os.getenv('IA_TIMEOUT_THRESHOLD', '30')),  # secondes
    'max_retries': int(os.getenv('IA_MAX_RETRIES', '3')),
    'retry_delay': int(os.getenv('IA_RETRY_DELAY', '5')),  # secondes
    'concurrent_requests': int(os.getenv('IA_CONCURRENT_REQUESTS', '5')),
    'rate_limit': int(os.getenv('IA_RATE_LIMIT', '10')),  # req/min
    'response_cache_ttl': int(os.getenv('IA_RESPONSE_CACHE_TTL', '1800'))  # 30 minutes
}

# =============================================================================
# SYSTEME DE NOTIFICATION
# =============================================================================

NOTIFICATION_CONFIG = {
    'errors_enabled': os.getenv('IA_ERRORS_NOTIFICATION_ENABLED', 'true').lower() == 'true',
    'warnings_enabled': os.getenv('IA_WARNINGS_NOTIFICATION_ENABLED', 'true').lower() == 'true',
    'performance_alerts': os.getenv('IA_PERFORMANCE_ALERTS_ENABLED', 'true').lower() == 'true',
    'notification_channels': os.getenv('IA_NOTIFICATION_CHANNELS', 'console,email').split(','),
    'email_notifications': os.getenv('IA_EMAIL_NOTIFICATIONS_ENABLED', 'false').lower() == 'true',
    'slack_notifications': os.getenv('IA_SLACK_NOTIFICATIONS_ENABLED', 'false').lower() == 'true'
}

# =============================================================================
# MODE TEST ET DEBUG
# =============================================================================

DEBUG_CONFIG = {
    'test_mode': os.getenv('IA_TEST_MODE', 'false').lower() == 'true',
    'debug_mode': os.getenv('IA_DEBUG_MODE', 'false').lower() == 'true',
    'mock_responses': os.getenv('IA_MOCK_RESPONSES', 'false').lower() == 'true',
    'verbose_logging': os.getenv('IA_VERBOSE_LOGGING', 'false').lower() == 'true',
    'performance_logging': os.getenv('IA_PERFORMANCE_LOGGING', 'true').lower() == 'true'
}

# =============================================================================
# PARAMETRES DE SECURITE
# =============================================================================

SECURITY_CONFIG = {
    'encryption_enabled': os.getenv('IA_ENCRYPTION_ENABLED', 'true').lower() == 'true',
    'aes_key': os.getenv('IA_AES_KEY', ''),  # Clé AES pour chiffrer les API keys
    'api_key_encryption': os.getenv('IA_API_KEY_ENCRYPTION', 'true').lower() == 'true',
    'rate_limit_enabled': os.getenv('IA_RATE_LIMIT_ENABLED', 'true').lower() == 'true',
    'ip_whitelist': os.getenv('IA_IP_WHITELIST', '').split(','),
    'max_requests_per_minute': int(os.getenv('IA_MAX_REQUESTS_PER_MINUTE', '60')),
    'max_tokens_per_request': int(os.getenv('IA_MAX_TOKENS_PER_REQUEST', '8192'))
}

# =============================================================================
# PARAMETRES DE CACHE
# =============================================================================

CACHE_CONFIG = {
    'enabled': os.getenv('IA_CACHE_ENABLED', 'true').lower() == 'true',
    'redis_enabled': os.getenv('IA_REDIS_ENABLED', 'false').lower() == 'true',
    'redis_url': os.getenv('IA_REDIS_URL', 'redis://localhost:6379'),
    'memory_cache_ttl': int(os.getenv('IA_MEMORY_CACHE_TTL', '300')),  # 5 minutes
    'disk_cache_ttl': int(os.getenv('IA_DISK_CACHE_TTL', '3600')),  # 1 heure
    'cache_size_limit': int(os.getenv('IA_CACHE_SIZE_LIMIT', '1000'))  # nombre d'items
}

# =============================================================================
# PARAMETRES D'ANALYSE
# =============================================================================

ANALYTICS_CONFIG = {
    'usage_tracking': os.getenv('IA_USAGE_TRACKING', 'true').lower() == 'true',
    'performance_tracking': os.getenv('IA_PERFORMANCE_TRACKING', 'true').lower() == 'true',
    'cost_tracking': os.getenv('IA_COST_TRACKING', 'true').lower() == 'true',
    'provider_selection_tracking': os.getenv('IA_PROVIDER_SELECTION_TRACKING', 'true').lower() == 'true',
    'error_tracking': os.getenv('IA_ERROR_TRACKING', 'true').lower() == 'true',
    'export_enabled': os.getenv('IA_EXPORT_ENABLED', 'true').lower() == 'true',
    'export_format': os.getenv('IA_EXPORT_FORMAT', 'json,csv').split(',')
}

# =============================================================================
# FONCTIONS D'AIDE
# =============================================================================


def get_provider_config(provider_name):
    """
    Retourne la configuration d'un provider spécifique

    Args:
        provider_name (str): Nom du provider

    Returns:
        dict: Configuration du provider ou None si non trouvé
    """
    return IA_PROVIDERS.get(provider_name, None)


def get_default_provider():
    """
    Retourne le provider par défaut configuré

    Returns:
        dict: Configuration du provider par défaut
    """
    default_provider = IA_PREFERENCES['default_provider']
    return get_provider_config(default_provider)


def get_active_providers():
    """
    Retourne la liste des providers activés

    Returns:
        list: Liste des noms des providers activés
    """
    return [name for name, config in IA_PROVIDERS.items() if config.get('enabled', False)]


def validate_provider_config(provider_name):
    """
    Valide la configuration d'un provider

    Args:
        provider_name (str): Nom du provider

    Returns:
        bool: True si la configuration est valide
        str: Message d'erreur si invalide
    """
    provider = get_provider_config(provider_name)
    if not provider:
        return False, f'Provider {provider_name} non trouvé'

    if not provider.get('api_key'):
        return False, f'API key manquante pour {provider_name}'

    if not provider.get('model'):
        return False, f'Modèle non configuré pour {provider_name}'

    return True, 'Configuration valide'