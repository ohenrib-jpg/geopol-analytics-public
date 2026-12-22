"""
Indices spectraux du panneau satellite (NDVI, NDWI, NDMI, statistiques de zone) : non disponibles.

Audit satellite de décembre 2026, 0.8 (défaut B8). L'ancien service lisait des tuiles rendues en couleurs (GIBS, XYZ) et
en tirait des valeurs présentées comme des mesures :
- le NDVI venait de la part du vert dans la couleur d'un pixel, ou d'un index de palette supposé linéaire, sans
  vérification ; une tuile verte quelconque donnait un NDVI de 0,92 (test du 08/12/2026) ;
- les « statistiques » étaient des moyennes de couleurs, qualifiées de « données de haute qualité » au-dessus de 0,8 ;
- NDWI et NDMI demandaient une bande proche infrarouge qu'aucune tuile rendue ne contient ;
- le rapport et la comparaison appelaient des méthodes absentes.

Une tuile rendue est une image : elle ne porte aucune valeur physique, et la couleur d'un pixel ne donne une valeur
qu'à travers la table de couleurs officielle du produit, sous la forme d'un intervalle. Cette lecture est prévue au
point 3.8 de l'audit. D'ici là, chaque calcul échoue avec sa raison (règle 6 : une façade non branchée le dit).
"""

from typing import Any, Dict, Optional, Tuple

NOT_AVAILABLE = ("non disponible : le serveur ne lit que des tuiles rendues en couleurs, sans bande proche infrarouge "
                 "ni valeur physique ; aucune valeur n'est tirée d'une couleur. La lecture des couches GIBS par leurs "
                 "tables de couleurs officielles, en intervalles, est prévue (audit satellite 3.8)")


class IndicesUnavailable(RuntimeError):
    """Calcul d'indice impossible sur les données que le serveur lit : la raison est le message."""


class IndicesService:
    """Façade des indices : chaque calcul dit qu'il n'est pas disponible, et pourquoi."""

    def __init__(self, layer_catalog=None, cache_manager=None):
        self.layer_catalog = layer_catalog
        self.cache_manager = cache_manager

    @staticmethod
    def _unavailable(*_args, **_kwargs):
        raise IndicesUnavailable(NOT_AVAILABLE)

    def calculate_statistics(self, layer_id: str, bbox: Tuple[float, float, float, float], zoom: int,
                             date: Optional[str] = None) -> Dict[str, Any]:
        self._unavailable()

    def calculate_ndvi(self, layer_id: str, bbox: Tuple[float, float, float, float], zoom: int,
                       date: Optional[str] = None) -> Dict[str, Any]:
        self._unavailable()

    def calculate_ndwi(self, layer_id: str, bbox: Tuple[float, float, float, float], zoom: int,
                       date: Optional[str] = None) -> Dict[str, Any]:
        self._unavailable()

    def calculate_ndmi(self, layer_id: str, bbox: Tuple[float, float, float, float], zoom: int,
                       date: Optional[str] = None) -> Dict[str, Any]:
        self._unavailable()

    def compare_indices(self, layer_id: str, bbox: Tuple[float, float, float, float], zoom: int,
                        date1: str, date2: str) -> Dict[str, Any]:
        self._unavailable()

    def generate_report(self, statistics: Dict[str, Any], format: str = 'json') -> Dict[str, Any]:
        self._unavailable()


def create_indices_service(layer_catalog=None, cache_manager=None):
    return IndicesService(layer_catalog=layer_catalog, cache_manager=cache_manager)
