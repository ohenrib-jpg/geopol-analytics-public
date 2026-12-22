"""
Gestionnaire de sources sociales
Utilise la table social_sources pour tracking et statistiques
"""

import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional
from .database import DatabaseManager

logger = logging.getLogger(__name__)


class SocialSourceManager:
    """
    Gestionnaire des sources de réseaux sociaux
    Interface avec la table social_sources pour tracking persistant
    """

    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager

    def get_enabled_sources(self) -> List[Dict[str, Any]]:
        """
        Récupère toutes les sources activées
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT source_id, source_type, name, url, description,
                       category, config, fetch_interval, quality_score
                FROM social_sources
                WHERE enabled = 1
                ORDER BY quality_score DESC, name ASC
            """)

            sources = []
            for row in cursor.fetchall():
                config_str = row[6]
                try:
                    config = json.loads(config_str) if config_str else {}
                except:
                    config = {}

                sources.append({
                    'id': row[0],
                    'type': row[1],
                    'name': row[2],
                    'url': row[3],
                    'description': row[4],
                    'category': row[5],
                    'config': config,
                    'fetch_interval': row[7],
                    'quality_score': row[8] or 0.5
                })

            logger.info(f"[DATA] Loaded {len(sources)} enabled sources")
            return sources

        except Exception as e:
            logger.error(f"Error loading sources: {e}")
            return []
        finally:
            conn.close()

    def update_source_stats(self, source_id: str, posts_count: int,
                          error: bool = False) -> bool:
        """
        Met à jour les statistiques d'une source après fetch
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            now = datetime.now()

            if error:
                # Incrémenter les erreurs
                cursor.execute("""
                    UPDATE social_sources
                    SET fetch_errors = fetch_errors + 1,
                        last_fetch_at = ?,
                        updated_at = ?
                    WHERE source_id = ?
                """, (now, now, source_id))
            else:
                # Mise à jour succès
                cursor.execute("""
                    UPDATE social_sources
                    SET total_posts = total_posts + ?,
                        last_fetch_at = ?,
                        last_post_at = ?,
                        fetch_errors = 0,
                        updated_at = ?
                    WHERE source_id = ?
                """, (posts_count, now, now if posts_count > 0 else None, now, source_id))

                # Ajuster le score de qualité
                # Score augmente avec succès, diminue avec erreurs
                cursor.execute("""
                    UPDATE social_sources
                    SET quality_score = CASE
                        WHEN ? > 0 THEN MIN(quality_score + 0.05, 1.0)
                        ELSE MAX(quality_score - 0.02, 0.1)
                    END
                    WHERE source_id = ?
                """, (posts_count, source_id))

            conn.commit()
            logger.debug(f"[OK] Stats updated for {source_id}: {posts_count} posts, error={error}")
            return True

        except Exception as e:
            logger.error(f"Error updating source stats: {e}")
            conn.rollback()
            return False
        finally:
            conn.close()

    def get_source_stats(self, source_id: str) -> Optional[Dict[str, Any]]:
        """
        Récupère les statistiques d'une source
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT source_id, source_type, name, total_posts,
                       last_fetch_at, last_post_at, fetch_errors,
                       quality_score, enabled
                FROM social_sources
                WHERE source_id = ?
            """, (source_id,))

            row = cursor.fetchone()
            if not row:
                return None

            return {
                'source_id': row[0],
                'source_type': row[1],
                'name': row[2],
                'total_posts': row[3] or 0,
                'last_fetch_at': row[4],
                'last_post_at': row[5],
                'fetch_errors': row[6] or 0,
                'quality_score': row[7] or 0.5,
                'enabled': bool(row[8])
            }

        except Exception as e:
            logger.error(f"Error getting source stats: {e}")
            return None
        finally:
            conn.close()

    def get_all_source_stats(self) -> List[Dict[str, Any]]:
        """
        Récupère les statistiques de toutes les sources
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                SELECT source_id, source_type, name, total_posts,
                       last_fetch_at, last_post_at, fetch_errors,
                       quality_score, enabled
                FROM social_sources
                ORDER BY quality_score DESC, total_posts DESC
            """)

            stats = []
            for row in cursor.fetchall():
                stats.append({
                    'source_id': row[0],
                    'source_type': row[1],
                    'name': row[2],
                    'total_posts': row[3] or 0,
                    'last_fetch_at': row[4],
                    'last_post_at': row[5],
                    'fetch_errors': row[6] or 0,
                    'quality_score': row[7] or 0.5,
                    'enabled': bool(row[8])
                })

            return stats

        except Exception as e:
            logger.error(f"Error getting all source stats: {e}")
            return []
        finally:
            conn.close()

    def add_source(self, source_id: str, source_type: str, name: str,
                  url: str = None, description: str = None,
                  category: str = None, config: Dict = None) -> bool:
        """
        Ajoute une nouvelle source
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            config_str = json.dumps(config, ensure_ascii=False) if config else None

            cursor.execute("""
                INSERT INTO social_sources
                (source_id, source_type, name, url, description, category, config)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (source_id, source_type, name, url, description, category, config_str))

            conn.commit()
            logger.info(f"[OK] Source added: {name}")
            return True

        except Exception as e:
            logger.error(f"Error adding source: {e}")
            conn.rollback()
            return False
        finally:
            conn.close()

    def enable_source(self, source_id: str, enabled: bool = True) -> bool:
        """
        Active/désactive une source
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                UPDATE social_sources
                SET enabled = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE source_id = ?
            """, (1 if enabled else 0, source_id))

            conn.commit()
            logger.info(f"[OK] Source {source_id} {'enabled' if enabled else 'disabled'}")
            return True

        except Exception as e:
            logger.error(f"Error updating source: {e}")
            conn.rollback()
            return False
        finally:
            conn.close()

    def update_source_config(self, source_id: str, config: Dict) -> bool:
        """
        Met à jour la configuration d'une source
        """
        conn = self.db_manager.get_connection()
        cursor = conn.cursor()

        try:
            config_str = json.dumps(config, ensure_ascii=False)

            cursor.execute("""
                UPDATE social_sources
                SET config = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE source_id = ?
            """, (config_str, source_id))

            conn.commit()
            logger.info(f"[OK] Config updated for {source_id}")
            return True

        except Exception as e:
            logger.error(f"Error updating config: {e}")
            conn.rollback()
            return False
        finally:
            conn.close()


def get_social_source_manager(db_manager: DatabaseManager) -> SocialSourceManager:
    """Factory pour obtenir l'instance du gestionnaire"""
    return SocialSourceManager(db_manager)


__all__ = ['SocialSourceManager', 'get_social_source_manager']
