"""
Configuration du module IA Configuration
"""

from dataclasses import dataclass
from typing import Dict, Any, Optional


@dataclass
class IAProviderConfig:
    """Configuration d'un provider IA"""
    name: str
    enabled: bool = False
    model: str = ""
    api_key: Optional[str] = None
    base_url: str = ""
    temperature: float = 0.7
    max_tokens: int = 4096
    timeout: int = 30
    retry_attempts: int = 3
    retry_delay: float = 1.0
    rate_limit: int = 60
    rate_window: int = 60
    cache_enabled: bool = True
    cache_ttl: int = 3600
    features: Dict[str, Any] = None
    last_test: Optional[str] = None
    test_status: str = "unknown"
    test_message: Optional[str] = None
    test_response_time: Optional[float] = None
    test_model: Optional[str] = None
    test_version: Optional[str] = None


@dataclass
class IAPreferences:
    """Préférences globales IA"""
    default_provider: str = "openrouter"
    ai_preference: str = "remote"  # local | remote
    rag_enabled: bool = False
    auto_switch_provider: bool = False
    batch_processing: bool = False
    performance_monitoring: bool = True
    max_concurrent_requests: int = 5
    request_timeout: int = 30
    response_format: str = "json"  # json | text | markdown


@dataclass
class IAPerformanceStats:
    """Statistiques de performance"""
    total_requests: int = 0
    success_requests: int = 0
    failed_requests: int = 0
    avg_response_time: float = 0.0
    min_response_time: float = float('inf')
    max_response_time: float = 0.0
    requests_by_provider: Dict[str, Dict[str, Any]] = None
    performance_trend: list = None
    success_rate: float = 0.0


@dataclass
class IAUsageStats:
    """Statistiques d'utilisation"""
    total_requests: int = 0
    tokens_used: int = 0
    cost_estimate: float = 0.0
    requests_today: int = 0
    daily_usage_trend: list = None
    usage_by_provider: Dict[str, Dict[str, Any]] = None
    top_models: list = None


@dataclass
class IASecurityConfig:
    """Configuration de sécurité"""
    encryption_enabled: bool = True
    api_key_encryption: bool = True
    rate_limit_enabled: bool = True
    max_requests_per_minute: int = 60
    ip_whitelist: list = None
    api_key_rotation_enabled: bool = False
    api_key_rotation_interval: int = 86400  # 24 hours
    audit_logging_enabled: bool = True


@dataclass
class IACacheConfig:
    """Configuration du cache"""
    enabled: bool = True
    redis_enabled: bool = False
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: Optional[str] = None
    cache_ttl: int = 3600
    max_cache_size: int = 1000
    memory_limit: int = 100  # MB


@dataclass
class IANotificationConfig:
    """Configuration des notifications"""
    enabled: bool = True
    email_notifications: bool = False
    webhook_notifications: bool = False
    slack_notifications: bool = False
    notification_thresholds: Dict[str, Any] = None
    error_notification_enabled: bool = True
    performance_alerts_enabled: bool = False


@dataclass
class IAConfig:
    """Configuration complète du module IA"""
    providers: Dict[str, IAProviderConfig] = None
    preferences: IAPreferences = None
    performance: IAPerformanceStats = None
    usage: IAUsageStats = None
    security: IASecurityConfig = None
    cache: IACacheConfig = None
    notification: IANotificationConfig = None
    debug: Dict[str, Any] = None
    analytics: Dict[str, Any] = None

    def __post_init__(self):
        if self.providers is None:
            self.providers = {}
        if self.preferences is None:
            self.preferences = IAPreferences()
        if self.performance is None:
            self.performance = IAPerformanceStats()
        if self.usage is None:
            self.usage = IAUsageStats()
        if self.security is None:
            self.security = IASecurityConfig()
        if self.cache is None:
            self.cache = IACacheConfig()
        if self.notification is None:
            self.notification = IANotificationConfig()
        if self.debug is None:
            self.debug = {}
        if self.analytics is None:
            self.analytics = {}


# Configuration par défaut pour OpenRouter
DEFAULT_OPENROUTER_CONFIG = IAProviderConfig(
    name="openrouter",
    enabled=True,
    model="claude-3-5-sonnet-20241022",
    base_url="https://openrouter.ai/api/v1",
    temperature=0.7,
    max_tokens=4096,
    timeout=30,
    retry_attempts=3,
    retry_delay=1.0,
    rate_limit=60,
    rate_window=60,
    cache_enabled=True,
    cache_ttl=3600,
    features={
        "supports_streaming": True,
        "supports_function_calling": True,
        "supports_tools": True,
        "supports_multimodal": False
    },
    test_status="unknown"
)


# Configuration par défaut pour Anthropic
DEFAULT_ANTHROPIC_CONFIG = IAProviderConfig(
    name="anthropic",
    enabled=False,
    model="claude-3-5-sonnet-20241022",
    base_url="https://api.anthropic.com",
    temperature=0.7,
    max_tokens=4096,
    timeout=30,
    retry_attempts=3,
    retry_delay=1.0,
    rate_limit=60,
    rate_window=60,
    cache_enabled=True,
    cache_ttl=3600,
    features={
        "supports_streaming": True,
        "supports_function_calling": True,
        "supports_tools": True,
        "supports_multimodal": False
    },
    test_status="unknown"
)


# Configuration par défaut pour DeepSeek
DEFAULT_DEEPSEEK_CONFIG = IAProviderConfig(
    name="deepseek",
    enabled=False,
    model="deepseek-chat",
    base_url="https://api.deepseek.com",
    temperature=0.7,
    max_tokens=4096,
    timeout=30,
    retry_attempts=3,
    retry_delay=1.0,
    rate_limit=60,
    rate_window=60,
    cache_enabled=True,
    cache_ttl=3600,
    features={
        "supports_streaming": True,
        "supports_function_calling": True,
        "supports_tools": True,
        "supports_multimodal": False
    },
    test_status="unknown"
)


# Configuration par défaut pour OpenAI
DEFAULT_OPENAI_CONFIG = IAProviderConfig(
    name="openai",
    enabled=False,
    model="gpt-4o",
    base_url="https://api.openai.com",
    temperature=0.7,
    max_tokens=4096,
    timeout=30,
    retry_attempts=3,
    retry_delay=1.0,
    rate_limit=60,
    rate_window=60,
    cache_enabled=True,
    cache_ttl=3600,
    features={
        "supports_streaming": True,
        "supports_function_calling": True,
        "supports_tools": True,
        "supports_multimodal": False
    },
    test_status="unknown"
)


# Configuration par défaut pour LlamaClient
DEFAULT_LLAMACLIENT_CONFIG = IAProviderConfig(
    name="llamaclient",
    enabled=False,
    model="llama-3.1-70b-instruct",
    base_url="http://localhost:8080",
    temperature=0.7,
    max_tokens=4096,
    timeout=30,
    retry_attempts=3,
    retry_delay=1.0,
    rate_limit=60,
    rate_window=60,
    cache_enabled=True,
    cache_ttl=3600,
    features={
        "supports_streaming": True,
        "supports_function_calling": True,
        "supports_tools": True,
        "supports_multimodal": False
    },
    test_status="unknown"
)


# Configuration par défaut du module
DEFAULT_IA_CONFIG = IAConfig(
    providers={
        "openrouter": DEFAULT_OPENROUTER_CONFIG,
        "anthropic": DEFAULT_ANTHROPIC_CONFIG,
        "deepseek": DEFAULT_DEEPSEEK_CONFIG,
        "openai": DEFAULT_OPENAI_CONFIG,
        "llamaclient": DEFAULT_LLAMACLIENT_CONFIG
    },
    preferences=IAPreferences(
        default_provider="openrouter",
        ai_preference="remote",
        rag_enabled=False,
        auto_switch_provider=False,
        batch_processing=False,
        performance_monitoring=True,
        max_concurrent_requests=5,
        request_timeout=30,
        response_format="json"
    ),
    performance=IAPerformanceStats(
        total_requests=0,
        success_requests=0,
        failed_requests=0,
        avg_response_time=0.0,
        min_response_time=float('inf'),
        max_response_time=0.0,
        requests_by_provider={
            "openrouter": {"requests": 0, "success_rate": 0.0, "avg_time": 0.0},
            "anthropic": {"requests": 0, "success_rate": 0.0, "avg_time": 0.0},
            "deepseek": {"requests": 0, "success_rate": 0.0, "avg_time": 0.0},
            "openai": {"requests": 0, "success_rate": 0.0, "avg_time": 0.0},
            "llamaclient": {"requests": 0, "success_rate": 0.0, "avg_time": 0.0}
        },
        performance_trend=[],
        success_rate=0.0
    ),
    usage=IAUsageStats(
        total_requests=0,
        tokens_used=0,
        cost_estimate=0.0,
        requests_today=0,
        daily_usage_trend=[],
        usage_by_provider={
            "openrouter": {"requests": 0, "tokens": 0, "cost": 0.0},
            "anthropic": {"requests": 0, "tokens": 0, "cost": 0.0},
            "deepseek": {"requests": 0, "tokens": 0, "cost": 0.0},
            "openai": {"requests": 0, "tokens": 0, "cost": 0.0},
            "llamaclient": {"requests": 0, "tokens": 0, "cost": 0.0}
        },
        top_models=[]
    ),
    security=IASecurityConfig(
        encryption_enabled=True,
        api_key_encryption=True,
        rate_limit_enabled=True,
        max_requests_per_minute=60,
        ip_whitelist=["127.0.0.1"],
        api_key_rotation_enabled=False,
        api_key_rotation_interval=86400,
        audit_logging_enabled=True
    ),
    cache=IACacheConfig(
        enabled=True,
        redis_enabled=False,
        redis_host="localhost",
        redis_port=6379,
        redis_db=0,
        cache_ttl=3600,
        max_cache_size=1000,
        memory_limit=100
    ),
    notification=IANotificationConfig(
        enabled=True,
        email_notifications=False,
        webhook_notifications=False,
        slack_notifications=False,
        notification_thresholds={
            "high_latency": 2.0,
            "error_rate": 0.1,
            "token_threshold": 100000
        },
        error_notification_enabled=True,
        performance_alerts_enabled=False
    ),
    debug={
        "debug_mode": False,
        "verbose_logging": False,
        "show_performance_metrics": False,
        "log_api_responses": False
    },
    analytics={
        "data_retention_days": 30,
        "anonymize_data": True,
        "enable_analytics": True
    }
)