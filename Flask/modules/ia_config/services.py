"""
Services pour le module IA Configuration
"""

import json
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from Flask.database import DatabaseManager

logger = logging.getLogger(__name__)


class PerformanceService:
    """
    Service pour le suivi des performances IA
    """

    def __init__(self, config_manager, db_manager=None):
        self.config_manager = config_manager
        self.db_manager = db_manager

    def track_request(self, provider: str, model: str, response_time: float, tokens: int = 0, success: bool = True, error: Optional[str] = None):
        """
        Enregistre une requete pour le suivi des performances

        Args:
            provider (str): Nom du provider
            model (str): Modèle utilise
            response_time (float): Temps de reponse en secondes
            tokens (int): Nombre de tokens traites
            success (bool): Si la requete a reussi
            error (Optional[str]): Message d'erreur si echec
        """
        try:
            # Enregistrer dans la base de donnees
            insert_query = """
            INSERT INTO ia_requests
            (provider, model, response_time, tokens, success, error, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """
            self.db_manager.execute_update(
                insert_query,
                (provider, model, response_time, tokens, success, error, datetime.now())
            )

            # Mettre a jour les statistiques en temps reel
            self.update_realtime_stats(provider, response_time, success)

        except Exception as e:
            logger.error(f"Erreur tracking performance: {e}")

    def update_realtime_stats(self, provider: str, response_time: float, success: bool):
        """
        Met a jour les statistiques en temps reel

        Args:
            provider (str): Nom du provider
            response_time (float): Temps de reponse
            success (bool): Si la requete a reussi
        """
        try:
            # Mettre a jour le cache des stats en temps reel
            cache_key = f"ia_perf_{provider}"
            stats = self.get_cached_stats(cache_key)

            if not stats:
                stats = {
                    'total_requests': 0,
                    'success_requests': 0,
                    'error_requests': 0,
                    'total_response_time': 0.0,
                    'last_update': datetime.now()
                }

            stats['total_requests'] += 1
            if success:
                stats['success_requests'] += 1
                stats['total_response_time'] += response_time
            else:
                stats['error_requests'] += 1

            stats['last_update'] = datetime.now()
            self.set_cached_stats(cache_key, stats)

        except Exception as e:
            logger.error(f"Erreur update realtime stats: {e}")

    def get_provider_performance(self, provider: str, hours: int = 24) -> Dict[str, Any]:
        """
        Retourne les performances d'un provider sur une periode

        Args:
            provider (str): Nom du provider
            hours (int): Periode en heures

        Returns:
            Dict[str, Any]: Performances du provider
        """
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(hours=hours)

            # Requete SQL pour les stats
            query = """
            SELECT
                COUNT(*) as total,
                SUM(success) as success,
                AVG(response_time) as avg_time,
                MAX(response_time) as max_time,
                MIN(response_time) as min_time
            FROM ia_requests
            WHERE provider = ? AND created_at BETWEEN ? AND ?
            """
            result = self.db_manager.execute_query(query, (provider, start_time, end_time))

            if result:
                total, success, avg_time, max_time, min_time = result[0]
                return {
                    'provider': provider,
                    'total_requests': total,
                    'success_rate': success / total if total > 0 else 0,
                    'avg_response_time': avg_time,
                    'max_response_time': max_time,
                    'min_response_time': min_time,
                    'period': f'Last {hours} hours'
                }

            return {
                'provider': provider,
                'total_requests': 0,
                'success_rate': 0,
                'avg_response_time': 0,
                'max_response_time': 0,
                'min_response_time': 0,
                'period': f'Last {hours} hours'
            }

        except Exception as e:
            logger.error(f"Erreur get provider performance: {e}")
            return {}

    def get_overall_performance(self, hours: int = 24) -> Dict[str, Any]:
        """
        Retourne les performances globales

        Args:
            hours (int): Periode en heures

        Returns:
            Dict[str, Any]: Performances globales
        """
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(hours=hours)

            # Requete SQL pour les stats globales
            query = """
            SELECT
                provider,
                COUNT(*) as total,
                SUM(success) as success,
                AVG(response_time) as avg_time,
                MAX(response_time) as max_time
            FROM ia_requests
            WHERE created_at BETWEEN ? AND ?
            GROUP BY provider
            """
            results = self.db_manager.execute_query(query, (start_time, end_time))

            performance = []
            for row in results:
                provider, total, success, avg_time, max_time = row
                performance.append({
                    'provider': provider,
                    'total_requests': total,
                    'success_rate': success / total if total > 0 else 0,
                    'avg_response_time': avg_time,
                    'max_response_time': max_time
                })

            return {
                'period': f'Last {hours} hours',
                'performance': performance
            }

        except Exception as e:
            logger.error(f"Erreur get overall performance: {e}")
            return {}

    def get_performance_trends(self, hours: int = 24) -> Dict[str, Any]:
        """
        Retourne les tendances de performance

        Args:
            hours (int): Periode en heures

        Returns:
            Dict[str, Any]: Tendances de performance
        """
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(hours=hours)

            # Requete SQL pour les tendances
            query = """
            SELECT
                strftime('%H', created_at) as hour,
                provider,
                AVG(response_time) as avg_time,
                COUNT(*) as request_count
            FROM ia_requests
            WHERE created_at BETWEEN ? AND ?
            GROUP BY strftime('%H', created_at), provider
            ORDER BY hour
            """
            results = self.db_manager.execute_query(query, (start_time, end_time))

            trends = {}
            for row in results:
                hour, provider, avg_time, request_count = row
                if hour not in trends:
                    trends[hour] = {}
                trends[hour][provider] = {
                    'avg_time': avg_time,
                    'request_count': request_count
                }

            return {
                'period': f'Last {hours} hours',
                'trends': trends
            }

        except Exception as e:
            logger.error(f"Erreur get performance trends: {e}")
            return {}

    def get_cached_stats(self, cache_key: str) -> Optional[Dict]:
        """
        Retourne les stats depuis le cache

        Args:
            cache_key (str): Cle du cache

        Returns:
            Optional[Dict]: Stats depuis le cache ou None
        """
        try:
            from Flask.modules.ia_config.services import CacheService
            cache_service = CacheService(self.config_manager)
            return cache_service.get_from_cache(cache_key)
        except:
            return None

    def set_cached_stats(self, cache_key: str, stats: Dict):
        """
        Sauvegarde les stats dans le cache

        Args:
            cache_key (str): Cle du cache
            stats (Dict): Stats a sauvegarder
        """
        try:
            from Flask.modules.ia_config.services import CacheService
            cache_service = CacheService(self.config_manager)
            cache_service.set_in_cache(cache_key, stats, ttl=300)  # 5 minutes
        except Exception as e:
            logger.error(f"Erreur set cached stats: {e}")


class AnalyticsService:
    """
    Service pour les analytics et suivi d'utilisation
    """

    def __init__(self, config_manager, db_manager=None):
        self.config_manager = config_manager
        self.db_manager = db_manager

    def track_usage(self, provider: str, model: str, tokens: int, usage_type: str = 'request'):
        """
        Enregistre une utilisation

        Args:
            provider (str): Nom du provider
            model (str): Modèle utilisé
            tokens (int): Nombre de tokens
            usage_type (str): Type d'utilisation (request, analysis, generation)
        """
        try:
            # Enregistrer dans la base de donnees
            insert_query = """
            INSERT INTO ia_usage
            (provider, model, tokens, usage_type, created_at)
            VALUES (?, ?, ?, ?, ?)
            """
            self.db_manager.execute_update(
                insert_query,
                (provider, model, tokens, usage_type, datetime.now())
            )

            # Mettre a jour les statistiques en temps reel
            self.update_realtime_usage(provider, tokens)

        except Exception as e:
            logger.error(f"Erreur tracking usage: {e}")

    def update_realtime_usage(self, provider: str, tokens: int):
        """
        Met a jour les statistiques d'utilisation en temps reel

        Args:
            provider (str): Nom du provider
            tokens (int): Nombre de tokens
        """
        try:
            # Mettre a jour le cache des stats en temps reel
            cache_key = f"ia_usage_{provider}"
            usage = self.get_cached_usage(cache_key)

            if not usage:
                usage = {
                    'total_requests': 0,
                    'total_tokens': 0,
                    'last_update': datetime.now()
                }

            usage['total_requests'] += 1
            usage['total_tokens'] += tokens
            usage['last_update'] = datetime.now()
            self.set_cached_usage(cache_key, usage)

        except Exception as e:
            logger.error(f"Erreur update realtime usage: {e}")

    def get_provider_usage(self, provider: str, days: int = 30) -> Dict[str, Any]:
        """
        Retourne l'utilisation d'un provider sur une periode

        Args:
            provider (str): Nom du provider
            days (int): Periode en jours

        Returns:
            Dict[str, Any]: Utilisation du provider
        """
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(days=days)

            # Requete SQL pour l'utilisation
            query = """
            SELECT
                COUNT(*) as total_requests,
                SUM(tokens) as total_tokens,
                usage_type,
                COUNT(DISTINCT model) as model_count
            FROM ia_usage
            WHERE provider = ? AND created_at BETWEEN ? AND ?
            GROUP BY usage_type
            """
            results = self.db_manager.execute_query(query, (provider, start_time, end_time))

            usage = {
                'provider': provider,
                'total_requests': 0,
                'total_tokens': 0,
                'model_count': 0,
                'usage_by_type': {},
                'period': f'Last {days} days'
            }

            for row in results:
                total_requests, total_tokens, usage_type, model_count = row
                usage['total_requests'] += total_requests
                usage['total_tokens'] += total_tokens
                usage['model_count'] = model_count
                usage['usage_by_type'][usage_type] = {
                    'requests': total_requests,
                    'tokens': total_tokens
                }

            return usage

        except Exception as e:
            logger.error(f"Erreur get provider usage: {e}")
            return {}

    def get_overall_usage(self, days: int = 30) -> Dict[str, Any]:
        """
        Retourne l'utilisation globale

        Args:
            days (int): Periode en jours

        Returns:
            Dict[str, Any]: Utilisation globale
        """
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(days=days)

            # Requete SQL pour l'utilisation globale
            query = """
            SELECT
                provider,
                COUNT(*) as total_requests,
                SUM(tokens) as total_tokens,
                COUNT(DISTINCT model) as model_count
            FROM ia_usage
            WHERE created_at BETWEEN ? AND ?
            GROUP BY provider
            """
            results = self.db_manager.execute_query(query, (start_time, end_time))

            usage = {
                'period': f'Last {days} days',
                'providers': []
            }

            for row in results:
                provider, total_requests, total_tokens, model_count = row
                usage['providers'].append({
                    'provider': provider,
                    'total_requests': total_requests,
                    'total_tokens': total_tokens,
                    'model_count': model_count,
                    'cost_estimate': self.calculate_cost(provider, total_tokens)
                })

            # Calculer le total global
            total_requests = sum(p['total_requests'] for p in usage['providers'])
            total_tokens = sum(p['total_tokens'] for p in usage['providers'])
            usage['total_requests'] = total_requests
            usage['total_tokens'] = total_tokens
            usage['cost_estimate'] = sum(p['cost_estimate'] for p in usage['providers'])

            return usage

        except Exception as e:
            logger.error(f"Erreur get overall usage: {e}")
            return {}

    def get_usage_trends(self, days: int = 30) -> Dict[str, Any]:
        """
        Retourne les tendances d'utilisation

        Args:
            days (int): Periode en jours

        Returns:
            Dict[str, Any]: Tendances d'utilisation
        """
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(days=days)

            # Requete SQL pour les tendances
            query = """
            SELECT
                DATE(created_at) as date,
                provider,
                COUNT(*) as request_count,
                SUM(tokens) as token_count
            FROM ia_usage
            WHERE created_at BETWEEN ? AND ?
            GROUP BY DATE(created_at), provider
            ORDER BY date
            """
            results = self.db_manager.execute_query(query, (start_time, end_time))

            trends = {}
            for row in results:
                date, provider, request_count, token_count = row
                if date not in trends:
                    trends[date] = {}
                trends[date][provider] = {
                    'request_count': request_count,
                    'token_count': token_count
                }

            return {
                'period': f'Last {days} days',
                'trends': trends
            }

        except Exception as e:
            logger.error(f"Erreur get usage trends: {e}")
            return {}

    def get_top_models(self, days: int = 30, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Retourne les modèles les plus utilisés

        Args:
            days (int): Periode en jours
            limit (int): Nombre de modèles à retourner

        Returns:
            List[Dict[str, Any]]: Top modèles
        """
        try:
            end_time = datetime.now()
            start_time = end_time - timedelta(days=days)

            # Requete SQL pour les top modèles
            query = """
            SELECT
                model,
                provider,
                COUNT(*) as request_count,
                SUM(tokens) as token_count
            FROM ia_usage
            WHERE created_at BETWEEN ? AND ?
            GROUP BY model, provider
            ORDER BY request_count DESC
            LIMIT ?
            """
            results = self.db_manager.execute_query(query, (start_time, end_time, limit))

            top_models = []
            for row in results:
                model, provider, request_count, token_count = row
                top_models.append({
                    'model': model,
                    'provider': provider,
                    'request_count': request_count,
                    'token_count': token_count,
                    'cost_estimate': self.calculate_cost(provider, token_count)
                })

            return top_models

        except Exception as e:
            logger.error(f"Erreur get top models: {e}")
            return []

    def calculate_cost(self, provider: str, tokens: int) -> float:
        """
        Calcule le coût estimé

        Args:
            provider (str): Nom du provider
            tokens (int): Nombre de tokens

        Returns:
            float: Coût estimé en dollars
        """
        cost_per_token = {
            'openrouter': 0.000005,  # $0.000005 par token
            'anthropic': 0.000006,
            'deepseek': 0.000003,
            'llamaclient': 0.000004,
            'openai': 0.000007
        }
        return tokens * cost_per_token.get(provider, 0.000005)

    def get_cached_usage(self, cache_key: str) -> Optional[Dict]:
        """
        Retourne l'utilisation depuis le cache

        Args:
            cache_key (str): Cle du cache

        Returns:
            Optional[Dict]: Utilisation depuis le cache ou None
        """
        try:
            from Flask.modules.ia_config.services import CacheService
            cache_service = CacheService(self.config_manager)
            return cache_service.get_from_cache(cache_key)
        except:
            return None

    def set_cached_usage(self, cache_key: str, usage: Dict):
        """
        Sauvegarde l'utilisation dans le cache

        Args:
            cache_key (str): Cle du cache
            usage (Dict): Utilisation a sauvegarder
        """
        try:
            from Flask.modules.ia_config.services import CacheService
            cache_service = CacheService(self.config_manager)
            cache_service.set_in_cache(cache_key, usage, ttl=300)  # 5 minutes
        except Exception as e:
            logger.error(f"Erreur set cached usage: {e}")


class NotificationService:
    """
    Service pour les notifications
    """

    def __init__(self, config_manager, db_manager=None):
        self.config_manager = config_manager
        self.db_manager = db_manager

    def send_error_notification(self, error_type: str, message: str, context: Dict = None):
        """
        Envoie une notification d'erreur

        Args:
            error_type (str): Type d'erreur
            message (str): Message d'erreur
            context (Dict): Contexte additionnel
        """
        try:
            # Enregistrer dans la base de donnees
            insert_query = """
            INSERT INTO ia_errors
            (error_type, message, context, created_at)
            VALUES (?, ?, ?, ?)
            """
            context_str = json.dumps(context) if context else None
            self.db_manager.execute_update(
                insert_query,
                (error_type, message, context_str, datetime.now())
            )

            # Envoyer les notifications selon la configuration
            self.send_notifications(
                'error',
                f"[{error_type}] {message}",
                context
            )

        except Exception as e:
            logger.error(f"Erreur sending error notification: {e}")

    def send_warning_notification(self, warning_type: str, message: str, context: Dict = None):
        """
        Envoie une notification d'avertissement

        Args:
            warning_type (str): Type d'avertissement
            message (str): Message d'avertissement
            context (Dict): Contexte additionnel
        """
        try:
            # Envoyer les notifications selon la configuration
            if self.config_manager.get_all_configs()['notification']['warnings_enabled']:
                self.send_notifications(
                    'warning',
                    f"[{warning_type}] {message}",
                    context
                )

        except Exception as e:
            logger.error(f"Erreur sending warning notification: {e}")

    def send_performance_alert(self, alert_type: str, message: str, metrics: Dict = None):
        """
        Envoie une alerte de performance

        Args:
            alert_type (str): Type d'alerte
            message (str): Message d'alerte
            metrics (Dict): Metriques
        """
        try:
            # Envoyer les notifications selon la configuration
            if self.config_manager.get_all_configs()['notification']['performance_alerts']:
                self.send_notifications(
                    'performance',
                    f"[{alert_type}] {message}",
                    metrics
                )

        except Exception as e:
            logger.error(f"Erreur sending performance alert: {e}")

    def send_notifications(self, notification_type: str, message: str, context: Dict = None):
        """
        Envoie les notifications selon les canaux configures

        Args:
            notification_type (str): Type de notification
            message (str): Message
            context (Dict): Contexte
        """
        try:
            notification_channels = self.config_manager.get_all_configs()['notification']['notification_channels']

            for channel in notification_channels:
                if channel == 'console':
                    logger.warning(f"[{notification_type.upper()}] {message}")
                    if context:
                        logger.warning(f"Contexte: {context}")

                elif channel == 'email' and self.config_manager.get_all_configs()['notification']['email_notifications']:
                    self.send_email_notification(notification_type, message, context)

                elif channel == 'slack' and self.config_manager.get_all_configs()['notification']['slack_notifications']:
                    self.send_slack_notification(notification_type, message, context)

        except Exception as e:
            logger.error(f"Erreur sending notifications: {e}")

    def send_email_notification(self, notification_type: str, message: str, context: Dict = None):
        """Envoie une notification par email"""
        try:
            # Implementation de l'envoi d'email
            logger.info(f"Envoi email notification {notification_type}: {message}")
        except Exception as e:
            logger.error(f"Erreur sending email notification: {e}")

    def send_slack_notification(self, notification_type: str, message: str, context: Dict = None):
        """Envoie une notification Slack"""
        try:
            # Implementation de l'envoi Slack
            logger.info(f"Envoi Slack notification {notification_type}: {message}")
        except Exception as e:
            logger.error(f"Erreur sending Slack notification: {e}")


class CacheService:
    """
    Service pour la gestion du cache
    """

    def __init__(self, config_manager):
        self.config_manager = config_manager
        self.redis_client = None

        # Initialiser Redis si active
        if config_manager.get_all_configs()['cache']['redis_enabled']:
            self.init_redis()

    def init_redis(self):
        """Initialise la connexion Redis"""
        try:
            import redis
            cache_config = self.config_manager.get_all_configs()['cache']
            self.redis_client = redis.Redis(
                host=cache_config['redis_url'].split(':')[1].strip('/'),
                port=cache_config['redis_url'].split(':')[2],
                db=0
            )
            logger.info("Connexion Redis CacheService initialisee")
        except Exception as e:
            logger.error(f"Erreur initialisation Redis: {e}")
            self.redis_client = None

    def get_from_cache(self, key: str) -> Optional[Any]:
        """
        Retourne une valeur depuis le cache

        Args:
            key (str): Cle du cache

        Returns:
            Optional[Any]: Valeur du cache ou None
        """
        try:
            if self.redis_client:
                # Essayer Redis d'abord
                value = self.redis_client.get(key)
                if value:
                    return json.loads(value)

            # Si Redis n'est pas disponible, essayer le cache en memoire
            from Flask.modules.ia_config.services import MemoryCache
            return MemoryCache.get(key)

        except Exception as e:
            logger.error(f"Erreur get from cache: {e}")
            return None

    def set_in_cache(self, key: str, value: Any, ttl: int = 300):
        """
        Sauvegarde une valeur dans le cache

        Args:
            key (str): Cle du cache
            value (Any): Valeur a sauvegarder
            ttl (int): Duree de vie en secondes
        """
        try:
            if self.redis_client:
                # Sauvegarder dans Redis
                self.redis_client.setex(key, ttl, json.dumps(value))

            # Sauvegarder aussi dans le cache en memoire
            from Flask.modules.ia_config.services import MemoryCache
            MemoryCache.set(key, value, ttl)

        except Exception as e:
            logger.error(f"Erreur set in cache: {e}")

    def clear_cache(self, pattern: str = '*'):
        """
        Efface le cache

        Args:
            pattern (str): Pattern pour les cles a effacer
        """
        try:
            if self.redis_client:
                # Effacer les cles dans Redis
                keys = self.redis_client.keys(pattern)
                if keys:
                    self.redis_client.delete(*keys)

            # Effacer aussi le cache en memoire
            from Flask.modules.ia_config.services import MemoryCache
            MemoryCache.clear(pattern)

        except Exception as e:
            logger.error(f"Erreur clear cache: {e}")


class SecurityService:
    """
    Service pour la securite
    """

    def __init__(self, config_manager, db_manager=None):
        self.config_manager = config_manager
        self.db_manager = db_manager

    def validate_api_key(self, provider: str, api_key: str) -> bool:
        """
        Valide une cle API

        Args:
            provider (str): Nom du provider
            api_key (str): Cle API a valider

        Returns:
            bool: True si la cle est valide
        """
        try:
            # Verifier la longueur minimale
            if len(api_key) < 10:
                return False

            # Verifier contre les patterns invalides
            invalid_patterns = ['test', 'demo', 'example', '123456', 'password']
            if any(pattern in api_key.lower() for pattern in invalid_patterns):
                return False

            # Verifier le format selon le provider
            if provider == 'openrouter' and not api_key.startswith('sk-'):
                return False
            elif provider == 'anthropic' and not api_key.startswith('skant-'):
                return False
            elif provider == 'openai' and not api_key.startswith('sk-') and not api_key.startswith('Bearer '):
                return False

            return True

        except Exception as e:
            logger.error(f"Erreur validate api key: {e}")
            return False

    def encrypt_api_key(self, api_key: str) -> str:
        """
        Chiffre une cle API

        Args:
            api_key (str): Cle API a chiffrer

        Returns:
            str: Cle API chiffree
        """
        try:
            from cryptography.fernet import Fernet
            security_config = self.config_manager.get_all_configs()['security']
            aes_key = security_config.get('aes_key', '')

            if not aes_key:
                raise ValueError('AES key non configuree')

            fernet = Fernet(aes_key)
            encrypted_key = fernet.encrypt(api_key.encode()).decode()
            return encrypted_key

        except Exception as e:
            logger.error(f"Erreur encrypt api key: {e}")
            return api_key

    def decrypt_api_key(self, encrypted_key: str) -> str:
        """
        Dechiffre une cle API

        Args:
            encrypted_key (str): Cle API chiffree

        Returns:
            str: Cle API dechiffree
        """
        try:
            from cryptography.fernet import Fernet
            security_config = self.config_manager.get_all_configs()['security']
            aes_key = security_config.get('aes_key', '')

            if not aes_key:
                raise ValueError('AES key non configuree')

            fernet = Fernet(aes_key)
            decrypted_key = fernet.decrypt(encrypted_key.encode()).decode()
            return decrypted_key

        except Exception as e:
            logger.error(f"Erreur decrypt api key: {e}")
            return encrypted_key

    def check_rate_limit(self, provider: str, ip_address: str) -> bool:
        """
        Verifie si la limite de taux est depassee

        Args:
            provider (str): Nom du provider
            ip_address (str): Adresse IP

        Returns:
            bool: True si dans les limites, False si limite depassee
        """
        try:
            security_config = self.config_manager.get_all_configs()['security']
            max_requests = security_config.get('max_requests_per_minute', 60)

            # Compter les requetes dans la derniere minute
            query = """
            SELECT COUNT(*) FROM ia_requests
            WHERE provider = ? AND ip_address = ?
            AND created_at >= datetime('now', '-1 minute')
            """
            result = self.db_manager.execute_query(query, (provider, ip_address))
            if result:
                request_count = result[0][0]
                return request_count < max_requests

            return True

        except Exception as e:
            logger.error(f"Erreur check rate limit: {e}")
            return True  # Default allow if error

    def is_ip_allowed(self, ip_address: str) -> bool:
        """
        Verifie si une IP est autorisee

        Args:
            ip_address (str): Adresse IP

        Returns:
            bool: True si autorisee
        """
        try:
            security_config = self.config_manager.get_all_configs()['security']
            ip_whitelist = security_config.get('ip_whitelist', [])

            if not ip_whitelist:
                return True  # Pas de whitelist signifie tout le monde est autorise

            # Verifier si l'IP est dans la whitelist
            return ip_address in ip_whitelist

        except Exception as e:
            logger.error(f"Erreur is ip allowed: {e}")
            return False


# =============================================================================
# CACHE EN MEMOIRE (fallback si Redis n'est pas disponible)
# =============================================================================

class MemoryCache:
    """Cache simple en memoire"""

    _cache = {}
    _ttl = {}

    @staticmethod
    def get(key: str) -> Optional[Any]:
        """Retourne une valeur depuis le cache memoire"""
        if key in MemoryCache._cache:
            if MemoryCache._ttl.get(key, 0) > time.time():
                return MemoryCache._cache[key]
            else:
                del MemoryCache._cache[key]
                del MemoryCache._ttl[key]
        return None

    @staticmethod
    def set(key: str, value: Any, ttl: int):
        """Sauvegarde une valeur dans le cache memoire"""
        MemoryCache._cache[key] = value
        MemoryCache._ttl[key] = time.time() + ttl

    @staticmethod
    def clear(pattern: str = '*'):
        """Efface le cache memoire"""
        import re
        pattern_re = re.compile(pattern.replace('*', '.*'))
        keys_to_delete = [k for k in MemoryCache._cache.keys() if pattern_re.match(k)]
        for key in keys_to_delete:
            if key in MemoryCache._cache:
                del MemoryCache._cache[key]
            if key in MemoryCache._ttl:
                del MemoryCache._ttl[key]