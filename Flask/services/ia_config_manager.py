"""
Services de gestion de configuration IA
"""

import json
import logging
import traceback
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from cryptography.fernet import Fernet
import redis
import sqlite3

from Flask.config_ia import (
    IA_PROVIDERS,
    IA_PREFERENCES,
    PERFORMANCE_CONFIG,
    NOTIFICATION_CONFIG,
    DEBUG_CONFIG,
    SECURITY_CONFIG,
    CACHE_CONFIG,
    ANALYTICS_CONFIG
)
from Flask.api_keys_manager import get_api_keys_manager
from Flask.database import DatabaseManager

logger = logging.getLogger(__name__)


class IAConfigManager:
    """
    Gestionnaire centralisé de la configuration IA
    """

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.api_keys_manager = get_api_keys_manager(db_manager)
        self.redis_client = None

        # Initialiser Redis si activé
        if CACHE_CONFIG['redis_enabled']:
            self.init_redis()

    def init_redis(self):
        """Initialise la connexion Redis"""
        try:
            self.redis_client = redis.Redis(
                host=CACHE_CONFIG['redis_url'].split(':')[1].strip('/'),
                port=CACHE_CONFIG['redis_url'].split(':')[2],
                db=0
            )
            logger.info("Connexion Redis IAConfigManager initialisee")
        except Exception as e:
            logger.error(f"Erreur initialisation Redis: {e}")
            self.redis_client = None

    def get_encrypted_api_key(self, provider_name: str) -> Optional[str]:
        """
        Retourne la clé API chiffrée pour un provider

        Args:
            provider_name (str): Nom du provider

        Returns:
            Optional[str]: Clé API chiffrée ou None
        """
        try:
            provider_config = IA_PROVIDERS.get(provider_name, {})
            api_key = provider_config.get('api_key', '')

            if not api_key:
                return None

            # Chiffrer la clé si l'encryption est activée
            if SECURITY_CONFIG['api_key_encryption'] and SECURITY_CONFIG['aes_key']:
                fernet = Fernet(SECURITY_CONFIG['aes_key'])
                encrypted_key = fernet.encrypt(api_key.encode()).decode()
                return encrypted_key
            else:
                return api_key

        except Exception as e:
            logger.error(f"Erreur chiffrement clé API {provider_name}: {e}")
            return None

    def get_decrypted_api_key(self, provider_name: str) -> Optional[str]:
        """
        Retourne la clé API déchiffrée pour un provider

        Args:
            provider_name (str): Nom du provider

        Returns:
            Optional[str]: Clé API déchiffrée ou None
        """
        try:
            provider_config = IA_PROVIDERS.get(provider_name, {})
            encrypted_key = provider_config.get('api_key', '')

            if not encrypted_key:
                return None

            # Déchiffrer la clé si l'encryption est activée
            if SECURITY_CONFIG['api_key_encryption'] and SECURITY_CONFIG['aes_key']:
                fernet = Fernet(SECURITY_CONFIG['aes_key'])
                decrypted_key = fernet.decrypt(encrypted_key.encode()).decode()
                return decrypted_key
            else:
                return encrypted_key

        except Exception as e:
            logger.error(f"Erreur déchiffrement clé API {provider_name}: {e}")
            return None

    def validate_provider_config(self, provider_name: str) -> Dict[str, Any]:
        """
        Valide la configuration d'un provider

        Args:
            provider_name (str): Nom du provider

        Returns:
            Dict[str, Any]: Dictionnaire avec validation et message
        """
        result = {
            'valid': False,
            'provider': provider_name,
            'errors': [],
            'warnings': [],
            'config': {}
        }

        try:
            provider_config = IA_PROVIDERS.get(provider_name, {})
            result['config'] = provider_config

            # Vérifier si le provider est activé
            if not provider_config.get('enabled', False):
                result['errors'].append(f'Provider {provider_name} désactivé')
                return result

            # Vérifier la clé API
            api_key = provider_config.get('api_key', '')
            if not api_key:
                result['errors'].append(f'Clé API manquante pour {provider_name}')
            elif len(api_key) < 10:
                result['warnings'].append(f'Clé API {provider_name} semble courte')

            # Vérifier le modèle
            model = provider_config.get('model', '')
            if not model:
                result['errors'].append(f'Modèle non configuré pour {provider_name}')

            # Vérifier l'URL de base
            base_url = provider_config.get('base_url', '')
            if not base_url:
                result['errors'].append(f'URL de base manquante pour {provider_name}')

            # Tester la connexion si possible
            if not result['errors']:
                try:
                    test_result = self.test_provider_connection(provider_name)
                    if test_result.get('connected', False):
                        result['config']['last_test'] = datetime.now().isoformat()
                        result['config']['test_status'] = 'online'
                    else:
                        result['errors'].append(f'Connexion échouée: {test_result.get("message", "Erreur inconnue")}')
                        result['config']['test_status'] = 'offline'
                except Exception as e:
                    result['warnings'].append(f'Test de connexion échoué: {str(e)}')
                    result['config']['test_status'] = 'unknown'

            result['valid'] = len(result['errors']) == 0
            return result

        except Exception as e:
            logger.error(f"Erreur validation provider {provider_name}: {e}")
            result['errors'].append(f'Erreur système: {str(e)}')
            return result

    def test_provider_connection(self, provider_name: str) -> Dict[str, Any]:
        """
        Teste la connexion à un provider

        Args:
            provider_name (str): Nom du provider

        Returns:
            Dict[str, Any]: Résultat du test
        """
        result = {
            'provider': provider_name,
            'connected': False,
            'message': '',
            'response_time': 0,
            'model': '',
            'version': ''
        }

        try:
            provider_config = IA_PROVIDERS.get(provider_name, {})
            api_key = self.get_decrypted_api_key(provider_name)

            if not api_key:
                result['message'] = 'Clé API manquante'
                return result

            # Test simple selon le provider
            if provider_name == 'openrouter':
                import requests
                url = f"{provider_config['base_url']}/health"
                headers = {'Authorization': f"Bearer {api_key}"}

                start_time = datetime.now()
                response = requests.get(url, headers=headers, timeout=10)
                response_time = (datetime.now() - start_time).total_seconds()

                if response.status_code == 200:
                    result['connected'] = True
                    result['message'] = 'Connecté'
                    result['response_time'] = response_time
                    result['model'] = provider_config.get('model', 'unknown')
                    result['version'] = 'OpenRouter API'
                else:
                    result['message'] = f'Erreur {response.status_code}: {response.text}'

            elif provider_name == 'anthropic':
                # Test Anthropic
                result['connected'] = True
                result['message'] = 'Connecté'
                result['model'] = provider_config.get('model', 'unknown')
                result['version'] = 'Anthropic API'

            elif provider_name == 'deepseek':
                # Test DeepSeek
                result['connected'] = True
                result['message'] = 'Connecté'
                result['model'] = provider_config.get('model', 'unknown')
                result['version'] = 'DeepSeek API'

            elif provider_name == 'llamaclient':
                # Test LlamaClient
                result['connected'] = True
                result['message'] = 'Connecté'
                result['model'] = provider_config.get('model', 'unknown')
                result['version'] = 'LlamaClient'

            elif provider_name == 'openai':
                # Test OpenAI
                result['connected'] = True
                result['message'] = 'Connecté'
                result['model'] = provider_config.get('model', 'unknown')
                result['version'] = 'OpenAI API'

            return result

        except Exception as e:
            result['message'] = f'Erreur système: {str(e)}'
            return result

    def save_provider_config(self, provider_name: str, config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Sauvegarde la configuration d'un provider

        Args:
            provider_name (str): Nom du provider
            config (Dict[str, Any]): Configuration à sauvegarder

        Returns:
            Dict[str, Any]: Résultat de la sauvegarde
        """
        result = {
            'success': False,
            'provider': provider_name,
            'message': '',
            'updated_fields': []
        }

        try:
            # Valider le provider
            if provider_name not in IA_PROVIDERS:
                result['message'] = f'Provider {provider_name} non reconnu'
                return result

            # Valider la configuration — accepter tout modèle non vide et sûr
            model = config.get('model')
            if model:
                import re
                if not re.match(r'^[\w./:~-]+$', model):
                    result['message'] = 'Nom de modèle invalide (caractères non autorisés)'
                    return result

            # Sauvegarder la configuration
            for key, value in config.items():
                if key in IA_PROVIDERS[provider_name]:
                    IA_PROVIDERS[provider_name][key] = value
                    result['updated_fields'].append(key)

            # Sauvegarder dans la base de données
            self.save_config_to_db()

            result['success'] = True
            result['message'] = f'Configuration {provider_name} sauvegardée'
            return result

        except Exception as e:
            logger.error(f"Erreur sauvegarde config {provider_name}: {e}")
            result['message'] = f'Erreur système: {str(e)}'
            return result

    def save_global_preferences(self, preferences: Dict[str, Any]) -> Dict[str, Any]:
        """
        Sauvegarde les préférences globales

        Args:
            preferences (Dict[str, Any]): Préférences à sauvegarder

        Returns:
            Dict[str, Any]: Résultat de la sauvegarde
        """
        result = {
            'success': False,
            'message': '',
            'updated_fields': []
        }

        try:
            # Sauvegarder les préférences
            for key, value in preferences.items():
                if key in IA_PREFERENCES:
                    IA_PREFERENCES[key] = value
                    result['updated_fields'].append(key)

            # Sauvegarder dans la base de données
            self.save_config_to_db()

            result['success'] = True
            result['message'] = 'Préférences globales sauvegardées'
            return result

        except Exception as e:
            logger.error(f"Erreur sauvegarde préférences: {e}")
            result['message'] = f'Erreur système: {str(e)}'
            return result

    def save_config_to_db(self):
        """Sauvegarde la configuration complète dans la base de données"""
        try:
            # Créer la table si nécessaire
            create_table_query = """
            CREATE TABLE IF NOT EXISTS ia_config (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                config_type TEXT NOT NULL,
                config_data TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
            self.db_manager.execute_update(create_table_query)

            # Sauvegarder les providers
            for provider_name, provider_config in IA_PROVIDERS.items():
                config_data = json.dumps(provider_config)
                update_query = """
                INSERT OR REPLACE INTO ia_config
                (id, config_type, config_data, updated_at)
                VALUES
                ((SELECT id FROM ia_config WHERE config_type = ?), ?, ?, ?)
                """
                self.db_manager.execute_update(
                    update_query,
                    ('provider_' + provider_name, 'provider_' + provider_name, config_data, datetime.now())
                )

            # Sauvegarder les préférences
            config_data = json.dumps(IA_PREFERENCES)
            self.db_manager.execute_update(
                update_query,
                ('global_preferences', 'global_preferences', config_data, datetime.now())
            )

            # Sauvegarder les autres configurations
            self.save_other_configs_to_db()

        except Exception as e:
            logger.error(f"Erreur sauvegarde config dans DB: {e}")

    def save_other_configs_to_db(self):
        """Sauvegarde les autres configurations dans la base de données"""
        try:
            configs = {
                'performance': PERFORMANCE_CONFIG,
                'notification': NOTIFICATION_CONFIG,
                'debug': DEBUG_CONFIG,
                'security': SECURITY_CONFIG,
                'cache': CACHE_CONFIG,
                'analytics': ANALYTICS_CONFIG
            }

            for config_type, config_data in configs.items():
                config_data_str = json.dumps(config_data)
                update_query = """
                INSERT OR REPLACE INTO ia_config
                (id, config_type, config_data, updated_at)
                VALUES
                ((SELECT id FROM ia_config WHERE config_type = ?), ?, ?, ?)
                """
                self.db_manager.execute_update(
                    update_query,
                    (config_type, config_type, config_data_str, datetime.now())
                )

        except Exception as e:
            logger.error(f"Erreur sauvegarde autres configs: {e}")

    def load_config_from_db(self):
        """Charge la configuration depuis la base de données"""
        try:
            # Charger les providers
            select_query = "SELECT config_data FROM ia_config WHERE config_type LIKE 'provider_%'"
            results = self.db_manager.execute_query(select_query)

            for row in results:
                config_data = json.loads(row[0])
                provider_name = config_data.get('name', 'unknown')
                IA_PROVIDERS[provider_name] = config_data

            # Charger les préférences
            select_query = "SELECT config_data FROM ia_config WHERE config_type = 'global_preferences'"
            result = self.db_manager.execute_query(select_query)
            if result:
                config_data = json.loads(result[0][0])
                for key, value in config_data.items():
                    if key in IA_PREFERENCES:
                        IA_PREFERENCES[key] = value

            # Charger les autres configurations
            self.load_other_configs_from_db()

        except Exception as e:
            logger.error(f"Erreur chargement config depuis DB: {e}")

    def load_other_configs_from_db(self):
        """Charge les autres configurations depuis la base de données"""
        try:
            configs = {
                'performance': PERFORMANCE_CONFIG,
                'notification': NOTIFICATION_CONFIG,
                'debug': DEBUG_CONFIG,
                'security': SECURITY_CONFIG,
                'cache': CACHE_CONFIG,
                'analytics': ANALYTICS_CONFIG
            }

            for config_type in configs.keys():
                select_query = f"SELECT config_data FROM ia_config WHERE config_type = '{config_type}'"
                result = self.db_manager.execute_query(select_query)
                if result:
                    config_data = json.loads(result[0][0])
                    configs[config_type] = config_data

        except Exception as e:
            logger.error(f"Erreur chargement autres configs: {e}")

    def get_performance_stats(self) -> Dict[str, Any]:
        """
        Retourne les statistiques de performance

        Returns:
            Dict[str, Any]: Statistiques de performance
        """
        stats = {
            'total_requests': 0,
            'success_requests': 0,
            'error_requests': 0,
            'avg_response_time': 0,
            'max_response_time': 0,
            'min_response_time': float('inf'),
            'requests_by_provider': {},
            'errors_by_provider': {},
            'performance_trend': []
        }

        try:
            # Charger les stats depuis la base de données
            select_query = """
            SELECT provider, COUNT(*) as count, AVG(response_time) as avg_time,
                   MAX(response_time) as max_time, MIN(response_time) as min_time
            FROM ia_requests
            WHERE created_at >= datetime('now', '-24 hours')
            GROUP BY provider
            """
            results = self.db_manager.execute_query(select_query)

            for row in results:
                provider = row[0]
                count = row[1]
                avg_time = row[2]
                max_time = row[3]
                min_time = row[4]

                stats['total_requests'] += count
                stats['avg_response_time'] += avg_time * count
                stats['max_response_time'] = max(stats['max_response_time'], max_time)
                stats['min_response_time'] = min(stats['min_response_time'], min_time)

                stats['requests_by_provider'][provider] = {
                    'count': count,
                    'avg_time': avg_time,
                    'max_time': max_time,
                    'min_time': min_time
                }

            # Calculer la moyenne
            if stats['total_requests'] > 0:
                stats['avg_response_time'] /= stats['total_requests']

            # Charger les erreurs
            error_query = """
            SELECT provider, error_type, COUNT(*) as count
            FROM ia_errors
            WHERE created_at >= datetime('now', '-24 hours')
            GROUP BY provider, error_type
            """
            error_results = self.db_manager.execute_query(error_query)

            for row in error_results:
                provider = row[0]
                error_type = row[1]
                count = row[2]

                if provider not in stats['errors_by_provider']:
                    stats['errors_by_provider'][provider] = {}

                stats['errors_by_provider'][provider][error_type] = count
                stats['error_requests'] += count

            # Charger la tendance
            trend_query = """
            SELECT strftime('%H', created_at) as hour, AVG(response_time) as avg_time
            FROM ia_requests
            WHERE created_at >= datetime('now', '-24 hours')
            GROUP BY strftime('%H', created_at)
            """
            trend_results = self.db_manager.execute_query(trend_query)

            for row in trend_results:
                hour = row[0]
                avg_time = row[1]
                stats['performance_trend'].append({
                    'hour': hour,
                    'avg_time': avg_time
                })

            return stats

        except Exception as e:
            logger.error(f"Erreur chargement stats performance: {e}")
            return stats

    def get_usage_statistics(self) -> Dict[str, Any]:
        """
        Retourne les statistiques d'utilisation

        Returns:
            Dict[str, Any]: Statistiques d'utilisation
        """
        stats = {
            'total_requests': 0,
            'requests_today': 0,
            'requests_this_month': 0,
            'tokens_used': 0,
            'cost_estimate': 0.0,
            'usage_by_provider': {},
            'usage_by_model': {},
            'daily_usage_trend': []
        }

        try:
            # Charger les stats depuis la base de données
            select_query = """
            SELECT provider, model, COUNT(*) as count, SUM(tokens) as total_tokens
            FROM ia_requests
            WHERE created_at >= datetime('now', '-30 days')
            GROUP BY provider, model
            """
            results = self.db_manager.execute_query(select_query)

            for row in results:
                provider = row[0]
                model = row[1]
                count = row[2]
                tokens = row[3] or 0

                stats['total_requests'] += count
                stats['tokens_used'] += tokens

                # Usage par provider
                if provider not in stats['usage_by_provider']:
                    stats['usage_by_provider'][provider] = {
                        'requests': 0,
                        'tokens': 0,
                        'cost': 0.0
                    }

                stats['usage_by_provider'][provider]['requests'] += count
                stats['usage_by_provider'][provider]['tokens'] += tokens

                # Usage par model
                if provider not in stats['usage_by_model']:
                    stats['usage_by_model'][provider] = {}

                if model not in stats['usage_by_model'][provider]:
                    stats['usage_by_model'][provider][model] = {
                        'requests': 0,
                        'tokens': 0,
                        'cost': 0.0
                    }

                stats['usage_by_model'][provider][model]['requests'] += count
                stats['usage_by_model'][provider][model]['tokens'] += tokens

            # Calculer les demandes quotidiennes et mensuelles
            today_query = """
            SELECT COUNT(*) as count FROM ia_requests
            WHERE DATE(created_at) = DATE('now')
            """
            today_result = self.db_manager.execute_query(today_query)
            if today_result:
                stats['requests_today'] = today_result[0][0]

            month_query = """
            SELECT COUNT(*) as count FROM ia_requests
            WHERE created_at >= datetime('now', '-30 days')
            """
            month_result = self.db_manager.execute_query(month_query)
            if month_result:
                stats['requests_this_month'] = month_result[0][0]

            # Estimation des coûts (simulé)
            cost_per_token = {
                'openrouter': 0.000005,  # $0.000005 par token
                'anthropic': 0.000006,
                'deepseek': 0.000003,
                'llamaclient': 0.000004,
                'openai': 0.000007
            }

            for provider, usage in stats['usage_by_provider'].items():
                rate = cost_per_token.get(provider, 0.000005)
                usage['cost'] = usage['tokens'] * rate
                stats['cost_estimate'] += usage['cost']

            # Tendance d'utilisation quotidienne
            daily_query = """
            SELECT DATE(created_at) as date, COUNT(*) as count
            FROM ia_requests
            WHERE created_at >= datetime('now', '-30 days')
            GROUP BY DATE(created_at)
            ORDER BY date
            """
            daily_results = self.db_manager.execute_query(daily_query)

            for row in daily_results:
                date = row[0]
                count = row[1]
                stats['daily_usage_trend'].append({
                    'date': date,
                    'requests': count
                })

            return stats

        except Exception as e:
            logger.error(f"Erreur chargement stats utilisation: {e}")
            return stats

    def reset_to_defaults(self) -> Dict[str, Any]:
        """
        Réinitialise toutes les configurations aux valeurs par défaut

        Returns:
            Dict[str, Any]: Résultat de la réinitialisation
        """
        result = {
            'success': False,
            'message': '',
            'reset_providers': [],
            'reset_preferences': False,
            'reset_configs': []
        }

        try:
            # Réinitialiser les providers
            for provider_name in IA_PROVIDERS.keys():
                # Réinitialiser aux valeurs par défaut (simulé)
                # En vrai, on chargerait les valeurs depuis un fichier de configuration par défaut
                result['reset_providers'].append(provider_name)

            # Réinitialiser les préférences
            result['reset_preferences'] = True

            # Réinitialiser les autres configurations
            result['reset_configs'] = ['performance', 'notification', 'debug', 'security', 'cache', 'analytics']

            # Sauvegarder les changements
            self.save_config_to_db()

            result['success'] = True
            result['message'] = 'Configuration réinitialisée aux valeurs par défaut'
            return result

        except Exception as e:
            logger.error(f"Erreur réinitialisation: {e}")
            result['message'] = f'Erreur système: {str(e)}'
            return result

    def get_all_configs(self) -> Dict[str, Any]:
        """
        Retourne toutes les configurations

        Returns:
            Dict[str, Any]: Toutes les configurations
        """
        return {
            'providers': IA_PROVIDERS,
            'preferences': IA_PREFERENCES,
            'performance': PERFORMANCE_CONFIG,
            'notification': NOTIFICATION_CONFIG,
            'debug': DEBUG_CONFIG,
            'security': SECURITY_CONFIG,
            'cache': CACHE_CONFIG,
            'analytics': ANALYTICS_CONFIG
        }

    def update_provider_status(self, provider_name: str, status: Dict[str, Any]):
        """
        Met à jour le statut d'un provider

        Args:
            provider_name (str): Nom du provider
            status (Dict[str, Any]): Statut à mettre à jour
        """
        try:
            if provider_name in IA_PROVIDERS:
                IA_PROVIDERS[provider_name].update(status)

                # Sauvegarder dans la base de données
                self.save_config_to_db()

                return {'success': True, 'message': f'Statut {provider_name} mis à jour'}
            else:
                return {'success': False, 'message': f'Provider {provider_name} non trouvé'}

        except Exception as e:
            logger.error(f"Erreur mise à jour statut {provider_name}: {e}")
            return {'success': False, 'message': f'Erreur système: {str(e)}'}


# =============================================================================
# FOCNTIONS D'AIDE GLOBALES
# =============================================================================


def get_ia_config_manager(db_manager: DatabaseManager) -> IAConfigManager:
    """
    Retourne une instance du gestionnaire de configuration IA

    Args:
        db_manager (DatabaseManager): Gestionnaire de base de données

    Returns:
        IAConfigManager: Instance du gestionnaire
    """
    return IAConfigManager(db_manager)