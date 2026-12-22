"""
Gestionnaire de cache intelligent avec TTL adaptatif pour Archiviste v4.0
"""

import time
import hashlib
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple
from threading import Lock

class AdaptiveCache:
    """
    Cache LRU avec TTL adaptatif basé sur la fréquence d'accès
    """

    def __init__(self, max_size: int = 1000, default_ttl: int = 3600):
        """
        Initialise le cache

        Args:
            max_size: Taille maximale du cache
            default_ttl: TTL par défaut en secondes
        """
        self.max_size = max_size
        self.default_ttl = default_ttl
        self.cache = OrderedDict()
        self.access_counts = {}
        self.lock = Lock()
        # Compteurs pour les statistiques O(1)
        self.hits = 0
        self.misses = 0
        self.total_ttl_used = 0
        self.entries_created = 0

        # Configuration du nettoyage automatique
        self.cache_check_interval = 60  # secondes
        self._start_cache_monitor()

    def _generate_key(self, theme_id: int, period_key: str, keywords: List[str]) -> str:
        """
        Génère une clé unique pour la requête

        Args:
            theme_id: ID du thème
            period_key: Clé de période
            keywords: Mots-clés de recherche

        Returns:
            Clé unique hashée
        """
        # Normalisation avancée des mots-clés
        normalized_keywords = []
        for k in keywords:
            k = k.lower().strip()
            # Normalisation basique (accents)
            k = k.replace('é', 'e').replace('è', 'e').replace('ê', 'e')\
                   .replace('à', 'a').replace('â', 'a')\
                   .replace('ô', 'o').replace('ö', 'o')\
                   .replace('î', 'i').replace('ï', 'i')\
                   .replace('ù', 'u').replace('û', 'u')
            normalized_keywords.append(k)

        # Mapping des synonymes géopolitiques
        synonym_map = {
            'conflit': 'guerre',
            'marché': 'économie',
            'tension': 'crise',
            'alliance': 'organisation',
            'pouvoir': 'influence',
            'crise': 'conflit',
            'réforme': 'changement',
            'élections': 'politique'
        }
        normalized_keywords = [
            synonym_map.get(k, k) for k in normalized_keywords
        ]

        keyword_str = '_'.join(sorted(set(normalized_keywords)))
        signature = f"{theme_id}_{period_key}_{keyword_str}"
        return hashlib.md5(signature.encode()).hexdigest()

    def get(self, theme_id: int, period_key: str, keywords: List[str]) -> Optional[Dict[str, Any]]:
        """
        Récupère une entrée du cache

        Args:
            theme_id: ID du thème
            period_key: Clé de période
            keywords: Mots-clés de recherche

        Returns:
            Entrée du cache si valide, None sinon
        """
        with self.lock:
            key = self._generate_key(theme_id, period_key, keywords)

            if key in self.cache:
                entry = self.cache[key]

                # Vérifier si l'entrée est expirée
                if time.time() > entry['expires_at']:
                    del self.cache[key]
                    self.misses += 1
                    return None

                # Mettre à jour le compteur d'accès
                self.access_counts[key] = self.access_counts.get(key, 0) + 1

                # Mettre à jour TTL adaptatif
                self._update_ttl_adaptive(key)

                # Déplacer au début pour LRU
                self.cache.move_to_end(key)
                self.hits += 1
                return entry['data']

            self.misses += 1
            return None

    def set(self, theme_id: int, period_key: str, keywords: List[str], data: Dict[str, Any]):
        """
        Ajoute une entrée au cache

        Args:
            theme_id: ID du thème
            period_key: Clé de période
            keywords: Mots-clés de recherche
            data: Données à mettre en cache
        """
        with self.lock:
            key = self._generate_key(theme_id, period_key, keywords)

            # Calculer TTL adaptatif
            ttl = self._calculate_adaptive_ttl(key)

            # Calculer et stocker le TTL réel utilisé
            entry_ttl = ttl

            # Créer l'entrée
            entry = {
                'data': data,
                'expires_at': time.time() + entry_ttl,
                'created_at': time.time(),
                'ttl': entry_ttl
            }

            # Mettre à jour les statistiques (déjà sous self.lock externe)
            self.total_ttl_used += entry_ttl
            self.entries_created += 1

            # Ajouter au cache
            self.cache[key] = entry
            self.access_counts[key] = self.access_counts.get(key, 0) + 1

            # Nettoyer si nécessaire
            if len(self.cache) > self.max_size:
                self._cleanup()

    def _calculate_adaptive_ttl(self, key: str) -> int:
        """
        Calcule le TTL adaptatif basé sur la fréquence d'accès

        Args:
            key: Clé du cache

        Returns:
            TTL en secondes
        """
        access_count = self.access_counts.get(key, 0)

        # TTL de base
        ttl = self.default_ttl

        # Augmenter TTL pour les entrées fréquemment accédées (ordre décroissant)
        if access_count > 20:
            ttl = int(self.default_ttl * 5)
        elif access_count > 10:
            ttl = int(self.default_ttl * 3)
        elif access_count > 5:
            ttl = int(self.default_ttl * 2)

        return ttl

    def _update_ttl_adaptive(self, key: str):
        """
        Met à jour le TTL adaptatif d'une entrée

        Args:
            key: Clé du cache
        """
        access_count = self.access_counts.get(key, 0)

        if access_count > 5:
            # Prolonger l'expiration
            entry = self.cache[key]
            entry['expires_at'] = time.time() + self.default_ttl * 2

    def _cleanup(self):
        """
        Nettoie le cache (LRU)
        """
        # Obtenir et supprimer l'entrée la moins récemment utilisée
        _, entry = self.cache.popitem(last=False)

        # Mettre à jour les statistiques (déjà sous self.lock via set())
        self.total_ttl_used -= entry.get('ttl', self.default_ttl)
        self.entries_created -= 1

    def get_stats(self) -> Dict[str, Any]:
        """
        Retourne les statistiques du cache

        Returns:
            Dictionnaire avec les statistiques
        """
        with self.lock:
            total_accesses = self.hits + self.misses
            hit_rate = self.hits / total_accesses if total_accesses > 0 else 0.0
            avg_ttl = self.total_ttl_used / self.entries_created if self.entries_created > 0 else 0.0

            return {
                'size': len(self.cache),
                'max_size': self.max_size,
                'hit_rate': hit_rate,
                'avg_ttl': avg_ttl,
                'total_accesses': total_accesses,
                'hit_count': self.hits,
                'miss_count': self.misses
            }

    def _calculate_hit_rate(self) -> float:
        """
        Calcule le taux de hit du cache

        Returns:
            Taux de hit (0.0-1.0)
        """
        if not self.cache:
            return 0.0

        hits = sum(1 for entry in self.cache.values() if entry['expires_at'] > time.time())
        return hits / len(self.cache)

    def _calculate_avg_ttl(self) -> float:
        """
        Calcule le TTL moyen des entrées

        Returns:
            TTL moyen en secondes
        """
        if not self.cache:
            return 0.0

        ttls = [entry['expires_at'] - entry['created_at'] for entry in self.cache.values()]
        return sum(ttls) / len(ttls)

    def clear(self):
        """
        Vide complètement le cache
        """
        with self.lock:
            self.cache.clear()
            self.access_counts.clear()
            self.hits = 0
            self.misses = 0
            self.total_ttl_used = 0
            self.entries_created = 0

    def cleanup_expired(self):
        """
        Nettoie les entrées expirées
        """
        with self.lock:
            current_time = time.time()
            expired_keys = [
                key for key, entry in self.cache.items()
                if current_time > entry['expires_at']
            ]
            for key in expired_keys:
                # Récupérer l'entrée avant suppression
                entry = self.cache[key]
                ttl = entry.get('ttl', self.default_ttl)

                # Mettre à jour les statistiques
                self.total_ttl_used -= ttl
                self.entries_created -= 1

                del self.cache[key]
                del self.access_counts[key]

    def _start_cache_monitor(self):
        """
        Démarrer un thread de surveillance pour nettoyer périodiquement le cache
        """
        def monitor():
            while True:
                time.sleep(self.cache_check_interval)
                # cleanup_expired() prend déjà self.lock, pas de double acquisition
                self.cleanup_expired()

        import threading
        threading.Thread(
            target=monitor,
            daemon=True,
            name="CacheCleaner"
        ).start()