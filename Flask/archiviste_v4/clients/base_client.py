# Flask/archiviste_v4/clients/base_client.py
"""
Classe abstraite pour tous les clients d'archives
Définit l'interface commune que tous les clients doivent implémenter
"""

from abc import ABC, abstractmethod
from typing import List, Dict, Any
import logging
import asyncio
import re
import html as html_module

logger = logging.getLogger(__name__)


def strip_html(text: str) -> str:
    """Supprime les balises HTML et décode les entités HTML.
    Utilisé pour nettoyer les descriptions provenant de sources externes
    (Internet Archive, Europeana dcDescription, Google snippets...).
    """
    if not text:
        return ''
    # Supprimer les balises HTML
    clean = re.sub(r'<[^>]+>', ' ', str(text))
    # Décoder les entités HTML (&amp; → &, &lt; → <, &#123; → {, etc.)
    clean = html_module.unescape(clean)
    # Normaliser les espaces multiples
    return re.sub(r'\s+', ' ', clean).strip()


class BaseArchiveClient(ABC):
    """Classe abstraite pour les clients d'archives historiques"""

    def __init__(self):
        self.source_name = self.get_source_name()
        self.reliability_score = self.get_reliability_score()
        self.is_enabled = True
        self.request_count = 0
        self.error_count = 0
        logger.info(f"[OK] {self.source_name} initialisé (fiabilité: {self.reliability_score*100}%)")

    @abstractmethod
    def get_source_name(self) -> str:
        """Retourne le nom de la source d'archives"""
        pass

    @abstractmethod
    def get_reliability_score(self) -> float:
        """Retourne le score de fiabilité de la source (0.0-1.0)"""
        pass

    @abstractmethod
    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """
        Recherche des articles dans la période donnée avec les mots-clés spécifiés

        Args:
            start_year: Année de début
            end_year: Année de fin
            keywords: Liste de mots-clés à rechercher
            max_results: Nombre maximum de résultats à retourner

        Returns:
            Liste de dictionnaires avec les articles trouvés
            Format attendu pour chaque article:
            {
                'id': str (identifiant unique),
                'title': str,
                'url': str,
                'date': str,
                'year': int,
                'newspaper': str,
                'description': str,
                'source': str,
                'relevance_score': float (0.0-1.0),
                'keywords_found': List[str],
                'metadata': dict (optionnel)
            }
        """
        pass

    def get_status(self) -> Dict[str, Any]:
        """Retourne le statut actuel du client"""
        return {
            'source_name': self.source_name,
            'enabled': self.is_enabled,
            'reliability_score': self.reliability_score,
            'request_count': self.request_count,
            'error_count': self.error_count,
            'error_rate': self.error_count / max(self.request_count, 1) if self.request_count > 0 else 0
        }

    def _increment_request_count(self):
        """Incrémente le compteur de requêtes"""
        self.request_count += 1

    def _increment_error_count(self):
        """Incrémente le compteur d'erreurs"""
        self.error_count += 1

    def _validate_years(self, start_year: int, end_year: int) -> bool:
        """Valide les années"""
        try:
            if not (1800 <= start_year <= 2030) or not (1800 <= end_year <= 2030):
                return False
            if start_year > end_year:
                return False
            return True
        except (TypeError, ValueError):
            return False

    async def _retry_request(self, coro_factory, max_retries=2, retry_codes=(429, 503)):
        """
        P8 — Retry avec backoff exponentiel sur 429/503.
        coro_factory: callable qui retourne une coroutine à chaque appel
        """
        last_exception = None
        for attempt in range(max_retries + 1):
            try:
                return await coro_factory()
            except Exception as e:
                # Vérifier si c'est un HTTP error retryable
                status_code = getattr(e, 'status_code', None)
                if hasattr(e, 'response'):
                    status_code = getattr(e.response, 'status_code', None)

                if status_code in retry_codes and attempt < max_retries:
                    delay = (2 ** attempt)  # 1s, 2s
                    logger.warning(
                        f"[RETRY] {self.source_name}: HTTP {status_code}, "
                        f"tentative {attempt + 1}/{max_retries} dans {delay}s"
                    )
                    await asyncio.sleep(delay)
                    last_exception = e
                    continue
                else:
                    raise
        raise last_exception

    def health_check(self) -> bool:
        """
        Vérifie si le client est opérationnel
        À surcharger pour implémenter des vérifications spécifiques
        """
        return self.is_enabled and (self.error_count / max(self.request_count, 1)) < 0.5 if self.request_count > 0 else True
