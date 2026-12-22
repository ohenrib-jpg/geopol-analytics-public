"""
Gestionnaire de Cache Avancé pour GEOPOL Analytics
Inspiré de pythonstock/stock
- Compression gzip pour économiser l'espace disque
- Fenêtre glissante (7 jours par défaut)
- Méthodes de nettoyage automatique
- Support multi-sources (INSEE, Eurostat, yFinance, etc.)
"""

import os

import json

import gzip

import logging

from datetime import datetime, timedelta, timezone

from pathlib import Path

from typing import Any, Dict, Optional

import hashlib

from collections import OrderedDict

import redis # Import redis library
import threading



logger = logging.getLogger(__name__)



# Répertoire de cache

CACHE_DIR = Path(__file__).parent.parent / 'cache'

CACHE_DIR.mkdir(exist_ok=True)



class RedisCache:

    """

    Cache L3 basé sur Redis.

    """

    def __init__(self, host='localhost', port=6379, db=0, password=None, default_ttl_seconds: int = 3600):

        try:
            self.redis_client = redis.StrictRedis(
                host=host, port=port, db=db, password=password,
                decode_responses=True,
                socket_connect_timeout=10
            )

            self.redis_client.ping()

            self.default_ttl = default_ttl_seconds

            logger.info(f"⚡ RedisCache connecté à {host}:{port}/{db}")

        except redis.exceptions.ConnectionError as e:

            self.redis_client = None

            logger.error(f"❌ Impossible de se connecter à Redis: {e}. Le cache Redis est désactivé.")



    def _serialize(self, data: Dict[str, Any]) -> str:

        """Sérialise les données en JSON."""

        return json.dumps(data, ensure_ascii=False)



    def _deserialize(self, data: str) -> Optional[Dict[str, Any]]:

        """Désérialise les données JSON."""

        if data:

            return json.loads(data)

        return None



    def get(self, key: str) -> Optional[Dict[str, Any]]:

        if not self.redis_client:

            return None

        try:

            data = self.redis_client.get(key)

            if data:

                logger.debug(f"📦 L3 Cache hit (Redis): {key}")

                return self._deserialize(data)

            logger.debug(f"📭 L3 Cache miss (Redis): {key}")

            return None

        except Exception as e:

            logger.error(f"[ERROR] Erreur RedisCache.get({key}): {e}")

            return None



    def set(self, key: str, value: Dict[str, Any], ttl_seconds: Optional[int] = None):

        if not self.redis_client:

            return

        try:

            serialized_value = self._serialize(value)

            ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl

            self.redis_client.setex(key, ttl, serialized_value)

            logger.debug(f"💾 L3 Cache set (Redis): {key} avec TTL {ttl}s")

        except Exception as e:

            logger.error(f"[ERROR] Erreur RedisCache.set({key}): {e}")



    def delete(self, key: str):

        if not self.redis_client:

            return

        try:

            self.redis_client.delete(key)

            logger.debug(f"🗑 L3 Cache supprimé (Redis): {key}")

        except Exception as e:

            logger.error(f"[ERROR] Erreur RedisCache.delete({key}): {e}")



    def clear(self):

        if not self.redis_client:

            return

        try:

            self.redis_client.flushdb() # Potentiellement dangereux, à utiliser avec prudence

            logger.info("🗑 RedisCache vidé (flushdb).")

        except Exception as e:

            logger.error(f"[ERROR] Erreur RedisCache.clear(): {e}")



    def keys(self, pattern: str = '*') -> list[str]:

        if not self.redis_client:

            return []

        try:

            return self.redis_client.keys(pattern)

        except Exception as e:

            logger.error(f"[ERROR] Erreur RedisCache.keys({pattern}): {e}")

            return []



    @property

    def is_connected(self) -> bool:

        return self.redis_client is not None



class MemoryCache:

    """

    Cache L1 en mémoire avec politique d'éviction LRU (Least Recently Used).

    Stocke les entrées de cache complètes, y compris les métadonnées.

    """

    def __init__(self, max_size: int = 1000): # Max 1000 éléments en mémoire par défaut

        self.max_size = max_size

        self.cache = OrderedDict() # Pour l'ordre LRU

        logger.info(f"💾 MemoryCache initialisé avec taille max: {self.max_size}")

    def get(self, key: str) -> Optional[Dict[str, Any]]:
        """
        Récupère un élément du cache. Le marque comme récemment utilisé.
        """
        if key not in self.cache:
            return None
        # Déplacer la clé à la fin pour marquer comme récemment utilisé
        self.cache.move_to_end(key)
        return self.cache[key]

    def set(self, key: str, value: Dict[str, Any]):
        """
        Ajoute ou met à jour un élément dans le cache.
        Évince l'élément le moins récemment utilisé si la taille maximale est atteinte.
        """
        self.cache[key] = value
        self.cache.move_to_end(key)
        if len(self.cache) > self.max_size:
            oldest_key = next(iter(self.cache))
            del self.cache[oldest_key]
            logger.debug(f"🗑 MemoryCache: Éviction LRU de {oldest_key}")

    def delete(self, key: str):
        """
        Supprime un élément du cache.
        """
        if key in self.cache:
            del self.cache[key]

    def clear(self):
        """
        Vide le cache.
        """
        self.cache.clear()
        logger.info("🗑 MemoryCache vidé.")

    @property
    def size(self) -> int:
        """
        Retourne le nombre d'éléments dans le cache.
        """
        return len(self.cache)

class CacheManager:
    """
    Gestionnaire de cache avancé avec compression et expiration
    """

    def __init__(self, cache_dir: Optional[Path] = None, default_ttl_hours: int = 24,
                 memory_cache_max_size: int = 200,
                 use_redis: bool = False, redis_host: str = 'localhost',
                 redis_port: int = 6379, redis_db: int = 0, redis_password: Optional[str] = None):
        """
        Initialise le gestionnaire de cache

        Args:
            cache_dir: Répertoire de cache (par défaut: ./cache)
            default_ttl_hours: Durée de vie par défaut du cache en heures
            memory_cache_max_size: Taille maximale du cache L1 en mémoire
            use_redis: Si True, active le cache L3 Redis
            redis_host: Hôte Redis
            redis_port: Port Redis
            redis_db: Base de données Redis
            redis_password: Mot de passe Redis
        """
        self.cache_dir = cache_dir or CACHE_DIR
        self.cache_dir.mkdir(exist_ok=True)
        self.default_ttl = timedelta(hours=default_ttl_hours)
        self.memory_cache = MemoryCache(max_size=memory_cache_max_size) # Initialise le cache L1

        self.redis_cache: Optional[RedisCache] = None
        if use_redis:
            self.redis_cache = RedisCache(host=redis_host, port=redis_port, db=redis_db,
                                           password=redis_password, default_ttl_seconds=int(self.default_ttl.total_seconds()))

        # Charger les TTL spécifiques par source depuis les variables d'environnement
        self.source_ttl_map = self._load_source_ttl_map()

        # Statistiques de performance
        self._stats_lock = threading.Lock()
        self._stats_hits = {'L1': 0, 'L2': 0, 'L3': 0}
        self._stats_misses = {'L1': 0, 'L2': 0, 'L3': 0}
        self._stats_access_times = []  # pour calculer le temps moyen d'accès (optionnel)
        self._total_accesses = 0
        self._log_interval = 1000  # Logger toutes les 1000 requêtes

        logger.info(f"💾 CacheManager initialisé: L1 (mémoire), L2 (disque){', L3 (Redis)' if self.redis_cache and self.redis_cache.is_connected else ''}")
        logger.info(f"📊 TTL par source: {len(self.source_ttl_map)} sources configurées")

    def _record_hit(self, level: str):
        """Enregistre un hit pour un niveau de cache."""
        with self._stats_lock:
            self._stats_hits[level] = self._stats_hits.get(level, 0) + 1

    def _record_miss(self, level: str):
        """Enregistre un miss pour un niveau de cache."""
        with self._stats_lock:
            self._stats_misses[level] = self._stats_misses.get(level, 0) + 1

    def _maybe_log_stats(self):
        """Log les statistiques de performance périodiquement."""
        with self._stats_lock:
            self._total_accesses += 1
            if self._total_accesses % self._log_interval == 0:
                hits = sum(self._stats_hits.values())
                misses = sum(self._stats_misses.values())
                total = hits + misses
                hit_rate = hits / max(total, 1)
                logger.info(
                    f"📊 Cache performance (last {self._log_interval} accesses): "
                    f"Hits: {hits}, Misses: {misses}, Hit rate: {hit_rate:.2%} "
                    f"(L1: {self._stats_hits['L1']}/{self._stats_misses['L1']}, "
                    f"L2: {self._stats_hits['L2']}/{self._stats_misses['L2']}, "
                    f"L3: {self._stats_hits['L3']}/{self._stats_misses['L3']})"
                )

    def _load_source_ttl_map(self) -> Dict[str, int]:
        """
        Charge les TTL spécifiques par source depuis les variables d'environnement.

        Les variables doivent être au format CACHE_TTL_<SOURCE> où SOURCE est en majuscules.
        Exemple: CACHE_TTL_YOLO → source 'yolo_detection'

        Retourne un dictionnaire {source: ttl_seconds}
        """
        import os
        ttl_map = {}
        prefix = "CACHE_TTL_"

        for key, value in os.environ.items():
            if key.startswith(prefix):
                # Extraire le nom de la source (ex: "YOLO" depuis "CACHE_TTL_YOLO")
                source_key = key[len(prefix):].lower()
                # Mapping des noms de source connus
                source_mapping = {
                    'yolo': 'yolo_detection',
                    'firms': 'firms',
                    'gibs': 'gibs',
                    'rate_limit': 'rate_limit',
                    'sentiment': 'sentiment',
                    'economic': 'economic',
                    'rss': 'rss',
                    'geopolitical': 'geopolitical',
                    'default': 'default'
                }
                # Convertir le nom de la source
                source = source_mapping.get(source_key, source_key)
                try:
                    # Strip inline comments from .env values (e.g. "3600  # en secondes")
                    clean_value = value.split('#')[0].strip() if value else value
                    ttl_seconds = int(clean_value)
                    ttl_map[source] = ttl_seconds
                    logger.debug(f"🔧 TTL configuré pour '{source}': {ttl_seconds} secondes")
                except ValueError:
                    logger.warning(f"⚠️ TTL invalide pour {key}: {value}")

        logger.info(f"📊 Chargé {len(ttl_map)} TTL spécifiques par source")
        return ttl_map

    def _get_ttl_for_source(self, source: str, ttl_hours: Optional[int] = None) -> timedelta:
        """
        Retourne le timedelta TTL approprié pour une source donnée.

        Priorité:
        1. ttl_hours explicitement fourni (paramètre)
        2. TTL spécifique à la source depuis source_ttl_map
        3. default_ttl global

        Args:
            source: Nom de la source (ex: 'yolo_detection')
            ttl_hours: TTL explicitement fourni en heures (optionnel)

        Returns:
            timedelta TTL
        """
        # 1. TTL explicitement fourni
        if ttl_hours is not None:
            logger.debug(f"🔧 TTL pour '{source}': {ttl_hours} heures (explicite)")
            return timedelta(hours=ttl_hours)

        # 2. TTL spécifique à la source (convertir secondes en heures)
        ttl_seconds = self.source_ttl_map.get(source)
        if ttl_seconds is not None:
            hours = ttl_seconds / 3600
            logger.debug(f"🔧 TTL pour '{source}': {ttl_seconds} secondes ({hours:.2f} heures) depuis configuration")
            return timedelta(seconds=ttl_seconds)

        # 3. default_ttl global
        default_hours = self.default_ttl.total_seconds() / 3600
        logger.debug(f"🔧 TTL pour '{source}': {default_hours:.2f} heures (valeur par défaut)")
        return self.default_ttl

    def _get_from_redis(self, cache_key: str):
        """Tente de récupérer une entrée depuis Redis."""
        if not self.redis_cache or not self.redis_cache.is_connected:
            return None
        entry = self.redis_cache.get(cache_key)
        if entry:
            self._record_hit('L3')
        else:
            self._record_miss('L3')
        return entry

    def _get_cache_key(self, source: str, identifier: str) -> str:
        """
        Génère une clé de cache unique

        Args:
            source: Source des données (insee, eurostat, yfinance, etc.)
            identifier: Identifiant unique (symbol, indicateur, etc.)

        Returns:
            Clé de cache hashée
        """
        raw_key = f"{source}:{identifier}"
        hash_key = hashlib.md5(raw_key.encode()).hexdigest()
        return f"{source}_{hash_key}"

    def _get_cache_path(self, cache_key: str, compressed: bool = True) -> Path:
        """
        Retourne le chemin du fichier de cache

        Args:
            cache_key: Clé du cache
            compressed: Si True, utilise extension .json.gz, sinon .json

        Returns:
            Path du fichier cache
        """
        ext = '.json.gz' if compressed else '.json'
        return self.cache_dir / f"{cache_key}{ext}"

    def set(self, source: str, identifier: str, data: Any,
            ttl_hours: Optional[int] = None, compress: bool = True) -> bool:
        """
        Stocke des données dans le cache (L1 et L2)

        Args:
            source: Source des données
            identifier: Identifiant unique
            data: Données à cacher (dict, list, etc.)
            ttl_hours: Durée de vie en heures (None = default_ttl)
            compress: Si True, compresse avec gzip
        Returns:
            True si succès, False sinon
        """
        try:
            cache_key = self._get_cache_key(source, identifier)
            cache_path = self._get_cache_path(cache_key, compressed=compress)

            ttl = self._get_ttl_for_source(source, ttl_hours)
            expires_at = datetime.now() + ttl

            # Préparer l'entrée de cache complète pour L1 et L2
            cache_entry = {
                'data': data,
                'cached_at': datetime.now().isoformat(),
                # cached_at (heure locale, sans fuseau) reste lu par les expirations de ce module ; les lecteurs qui
                # mesurent un age (Trade-Bot, catalogue des sources) lisent cette date UTC explicite (A04, 15/10/2026)
                'cached_at_utc': datetime.now(timezone.utc).isoformat(),
                'expires_at': expires_at.isoformat(),
                'source': source,
                'identifier': identifier,
                'compressed': compress
            }

            # Écrire en L1 (MemoryCache)
            self.memory_cache.set(cache_key, cache_entry)
            logger.debug(f"💾 L1 Cache (mémoire) set: {cache_key}")

            # Sérialiser en JSON
            json_data = json.dumps(cache_entry, ensure_ascii=False, indent=2)
            original_size = len(json_data.encode('utf-8'))

            # Vérifier la compression pour L2 (disque)
            # Compression gzip si compress est True ET si la taille des données est > 10KB
            should_compress_disk = compress and original_size > 10 * 1024

            # Écrire en L2 (fichier)
            if should_compress_disk:
                cache_path = self._get_cache_path(cache_key, compressed=True)
                with gzip.open(cache_path, 'wt', encoding='utf-8') as f:
                    f.write(json_data)
                logger.debug(f"💾 L2 Cache (disque) compressé (>10KB): {cache_key}")
            else:
                cache_path = self._get_cache_path(cache_key, compressed=False)
                with open(cache_path, 'w', encoding='utf-8') as f:
                    f.write(json_data)
                logger.debug(f"💾 L2 Cache (disque) non-compressé (<=10KB): {cache_key}")

            # Écrire en L3 (Redis) si activé et connecté
            if self.redis_cache and self.redis_cache.is_connected:
                self.redis_cache.set(cache_key, cache_entry, ttl_seconds=int(ttl.total_seconds()))

            return True

        except Exception as e:
            logger.error(f"[ERROR] Erreur cache.set({source}, {identifier}): {e}")
            return False

    def get(self, source: str, identifier: str,
            ignore_expiration: bool = False) -> Optional[Dict[str, Any]]:
        """
        Récupère des données du cache (L1 puis L2)

        Args:
            source: Source des données
            identifier: Identifiant unique
            ignore_expiration: Si True, retourne même si expiré

        Returns:
            Données cachées ou None si non trouvé/expiré
        """
        cache_key = self._get_cache_key(source, identifier)
        now = datetime.now()

        # 1. Essayer le cache L1 (mémoire)
        memory_entry = self.memory_cache.get(cache_key)
        if memory_entry:
            expires_at = datetime.fromisoformat(memory_entry['expires_at'])
            if now < expires_at or ignore_expiration:
                logger.debug(f"📦 L1 Cache hit (mémoire): {cache_key}")
                self._record_hit('L1')
                self._maybe_log_stats()
                return memory_entry
            else:
                logger.debug(f"[CLOCK] L1 Cache expiré (mémoire): {cache_key}")
                self._record_miss('L1')
                self.memory_cache.delete(cache_key) # Supprimer de L1 s'il est expiré

        # 2. Essayer le cache L2 (disque)
        try:
            cache_path_gz = self._get_cache_path(cache_key, compressed=True)
            cache_path_json = self._get_cache_path(cache_key, compressed=False)

            cache_path = None
            is_compressed = False

            if cache_path_gz.exists():
                cache_path = cache_path_gz
                is_compressed = True
            elif cache_path_json.exists():
                cache_path = cache_path_json
                is_compressed = False

            if not cache_path:
                logger.debug(f"📭 L2 Cache miss (disque): {cache_key}")
                self._record_miss('L2')
                # Essayer Redis
                entry = self._get_from_redis(cache_key)
                if entry:
                    # Promouvoir en L1
                    self.memory_cache.set(cache_key, entry)
                    self._maybe_log_stats()
                    return entry
                self._maybe_log_stats()
                return None

            # Lire le fichier
            if is_compressed:
                with gzip.open(cache_path, 'rt', encoding='utf-8') as f:
                    cache_entry = json.load(f)
            else:
                with open(cache_path, 'r', encoding='utf-8') as f:
                    cache_entry = json.load(f)

            # Vérifier expiration
            expires_at = datetime.fromisoformat(cache_entry['expires_at'])
            if now > expires_at and not ignore_expiration:
                logger.debug(f"[CLOCK] L2 Cache expiré (disque): {cache_key}")
                self._record_miss('L2')
                # Optionnel: Supprimer de L2
                self.delete(source, identifier) # Appel à delete qui gérera L1 et L2
                # Essayer Redis
                entry = self._get_from_redis(cache_key)
                if entry:
                    # Promouvoir en L1
                    self.memory_cache.set(cache_key, entry)
                    self._maybe_log_stats()
                    return entry
                self._maybe_log_stats()
                return None

            logger.debug(f"📦 L2 Cache hit (disque): {cache_key}")
            self._record_hit('L2')
            # Si hit en L2, le promouvoir en L1
            self.memory_cache.set(cache_key, cache_entry)
            self._maybe_log_stats()
            return cache_entry

        except Exception as e:
            logger.error(f"[ERROR] Erreur cache.get({source}, {identifier}) L2: {e}")
            return None

    def delete(self, source: str, identifier: str) -> bool:
        """
        Supprime une entrée du cache (L1 et L2)

        Args:
            source: Source des données
            identifier: Identifiant unique

        Returns:
            True si supprimé, False sinon
        """
        try:
            cache_key = self._get_cache_key(source, identifier)
            self.memory_cache.delete(cache_key) # Supprimer de L1
            logger.debug(f"🗑 L1 Cache (mémoire) supprimé: {cache_key}")

            # Supprimer les deux versions possibles de L2
            deleted_from_disk = False
            for compressed in [True, False]:
                cache_path = self._get_cache_path(cache_key, compressed=compressed)
                if cache_path.exists():
                    cache_path.unlink()
                    deleted_from_disk = True
                    logger.debug(f"🗑 L2 Cache (disque) supprimé: {cache_key}")
            
            # Supprimer de L3 (Redis)
            if self.redis_cache and self.redis_cache.is_connected:
                self.redis_cache.delete(cache_key)

            return deleted_from_disk

        except Exception as e:
            logger.error(f"[ERROR] Erreur cache.delete({source}, {identifier}): {e}")
            return False

    def clear_source(self, source: str) -> int:
        """
        Supprime tous les caches d'une source donnée (L1 et L2)

        Args:
            source: Source à nettoyer (insee, eurostat, etc.)

        Returns:
            Nombre de fichiers supprimés
        """
        try:
            deleted_count = 0
            # Nettoyer L1 - parcourir et supprimer ceux qui correspondent à la source
            keys_to_delete = [k for k in self.memory_cache.cache.keys() if k.startswith(f"{source}_")]
            for key in keys_to_delete:
                self.memory_cache.delete(key)
                logger.debug(f"🗑 L1 Cache (mémoire) source '{source}' nettoyé: {key}")

            # Nettoyer L2
            pattern = f"{source}_*.json*"
            for cache_file in self.cache_dir.glob(pattern):
                cache_file.unlink()
                deleted_count += 1
            logger.info(f"🗑 Cache source '{source}' nettoyé: {deleted_count} fichiers sur disque")

            # Nettoyer L3 (Redis)
            if self.redis_cache and self.redis_cache.is_connected:
                redis_keys_pattern = f"{source}_*" # Redis pattern for keys
                keys_in_redis = self.redis_cache.keys(redis_keys_pattern)
                for key in keys_in_redis:
                    self.redis_cache.delete(key)
                if keys_in_redis:
                    logger.debug(f"🗑 L3 Cache (Redis) source '{source}' nettoyé: {len(keys_in_redis)} entrées")
            return deleted_count

        except Exception as e:
            logger.error(f"[ERROR] Erreur cache.clear_source({source}): {e}")
            return 0

    def cleanup_expired(self) -> int:
        """
        Supprime tous les fichiers de cache expirés (L1 et L2)

        Returns:
            Nombre de fichiers supprimés
        """
        try:
            deleted_count = 0
            now = datetime.now()

            # Nettoyer L1
            keys_to_delete = []
            for key, entry in self.memory_cache.cache.items():
                expires_at = datetime.fromisoformat(entry['expires_at'])
                if now > expires_at:
                    keys_to_delete.append(key)
            for key in keys_to_delete:
                self.memory_cache.delete(key)
                deleted_count += 1
            if keys_to_delete:
                logger.info(f"🧹 Nettoyage L1 (mémoire): {len(keys_to_delete)} entrées expirées supprimées")


            # Nettoyer L2
            disk_deleted_count = 0
            for cache_file in self.cache_dir.glob("*.json*"):
                try:
                    is_compressed = cache_file.suffix == '.gz'
                    cache_entry = None

                    if is_compressed:
                        with gzip.open(cache_file, 'rt', encoding='utf-8') as f:
                            cache_entry = json.load(f)
                    else:
                        with open(cache_file, 'r', encoding='utf-8') as f:
                            cache_entry = json.load(f)

                    # If parsing succeeded, check expiration
                    if cache_entry:
                        expires_at = datetime.fromisoformat(cache_entry['expires_at'])
                        if now > expires_at:
                            cache_file.unlink()
                            disk_deleted_count += 1
                            # Also delete from Redis if it was expired in L2
                            cache_key_from_disk = cache_file.stem.rsplit('_', 1)[0] # Extract source part
                            if self.redis_cache and self.redis_cache.is_connected:
                                # Need full cache key to delete from Redis
                                full_cache_key = self._get_cache_key(cache_entry['source'], cache_entry['identifier'])
                                self.redis_cache.delete(full_cache_key)
                except (json.JSONDecodeError, KeyError, ValueError) as e:
                    logger.warning(f"[WARN] L2 Fichier cache corrompu ou illisible: {cache_file.name} - {e}")
                    cache_file.unlink() # Delete corrupt files
                    disk_deleted_count += 1
                except Exception as e:
                    logger.error(f"[ERROR] Erreur inattendue lors du nettoyage L2: {cache_file.name} - {e}")
                    # For any other unexpected error, it might be safer to delete
                    cache_file.unlink()
                    disk_deleted_count += 1
            deleted_count += disk_deleted_count
            if disk_deleted_count:
                logger.info(f"🧹 Nettoyage L2 (disque): {disk_deleted_count} fichiers expirés/invalides supprimés")

            logger.info(f"🧹 Nettoyage cache total: {deleted_count} éléments expirés supprimés")
            return deleted_count

        except Exception as e:
            logger.error(f"[ERROR] Erreur cache.cleanup_expired(): {e}")
            return 0

    def cleanup_old(self, days: int = 7) -> int:
        """
        Supprime les fichiers de cache plus anciens que N jours (fenêtre glissante) de L2.
        Le cache L1 est géré par LRU et expiration.

        Args:
            days: Nombre de jours à conserver (défaut 7)

        Returns:
            Nombre de fichiers supprimés
        """
        try:
            deleted_count = 0
            cutoff_date = datetime.now() - timedelta(days=days)

            for cache_file in self.cache_dir.glob("*.json*"):
                try:
                    file_mtime = datetime.fromtimestamp(cache_file.stat().st_mtime)

                    if file_mtime < cutoff_date:
                        # Extract the full cache key to delete from L1 and L3
                        cache_key_from_file = cache_file.stem # e.g., source_hash or source_hash.json
                        if cache_key_from_file.endswith('.json'):
                            cache_key_from_file = cache_key_from_file[:-5] # remove .json suffix if present

                        self.memory_cache.delete(cache_key_from_file)
                        if self.redis_cache and self.redis_cache.is_connected:
                            self.redis_cache.delete(cache_key_from_file)

                        cache_file.unlink()
                        deleted_count += 1

                except Exception as e:
                    logger.warning(f"[WARN] Erreur fichier cache L2: {cache_file.name} - {e}")

            logger.info(f"🧹 Nettoyage fenêtre glissante L2: {deleted_count} fichiers >{days}j supprimés")
            return deleted_count

        except Exception as e:
            logger.error(f"[ERROR] Erreur cache.cleanup_old({days}): {e}")
            return 0

    def get_stats(self) -> Dict[str, Any]:
        """
        Retourne les statistiques du cache (L1 et L2)

        Returns:
            Dictionnaire avec les stats
        """
        try:
            # Stats L2 (disque)
            total_files_l2 = 0
            total_size_l2 = 0
            compressed_count_l2 = 0
            by_source_l2 = {}

            for cache_file in self.cache_dir.glob("*.json*"):
                total_files_l2 += 1
                total_size_l2 += cache_file.stat().st_size

                if cache_file.suffix == '.gz':
                    compressed_count_l2 += 1

                source = cache_file.stem.rsplit('_', 1)[0]
                by_source_l2[source] = by_source_l2.get(source, 0) + 1

            # Stats L1 (mémoire)
            total_files_l1 = self.memory_cache.size
            by_source_l1 = {}
            for entry in self.memory_cache.cache.values():
                source = entry['source']
                by_source_l1[source] = by_source_l1.get(source, 0) + 1
            
            # Stats L3 (Redis)
            redis_stats = {}
            if self.redis_cache and self.redis_cache.is_connected:
                redis_stats['connected'] = True
                redis_stats['total_keys'] = len(self.redis_cache.keys())
                redis_stats['info'] = self.redis_cache.redis_client.info('memory') # Get some basic info
            else:
                redis_stats['connected'] = False
                redis_stats['total_keys'] = 0

            # Statistiques de performance
            with self._stats_lock:
                hits = self._stats_hits.copy()
                misses = self._stats_misses.copy()
            total_hits = sum(hits.values())
            total_misses = sum(misses.values())
            total_accesses = total_hits + total_misses
            hit_rate = total_hits / max(total_accesses, 1)
            miss_rate = total_misses / max(total_accesses, 1)

            return {
                'L1_memory_cache': {
                    'total_entries': total_files_l1,
                    'by_source': by_source_l1,
                    'max_size': self.memory_cache.max_size
                },
                'L2_disk_cache': {
                    'total_files': total_files_l2,
                    'total_size_bytes': total_size_l2,
                    'total_size_mb': round(total_size_l2 / (1024 * 1024), 2),
                    'compressed_files': compressed_count_l2,
                    'uncompressed_files': total_files_l2 - compressed_count_l2,
                    'by_source': by_source_l2,
                    'cache_dir': str(self.cache_dir)
                },
                'L3_redis_cache': redis_stats,
                'performance': {
                    'hits_by_level': hits,
                    'misses_by_level': misses,
                    'total_hits': total_hits,
                    'total_misses': total_misses,
                    'hit_rate': round(hit_rate, 4),
                    'miss_rate': round(miss_rate, 4)
                }
            }

        except Exception as e:
            logger.error(f"[ERROR] Erreur cache.get_stats(): {e}")
            return {}


# Instance globale du CacheManager pour l'import simplifié
cache_manager = CacheManager()


