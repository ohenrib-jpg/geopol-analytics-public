"""
Module Materials - Importation des catalogues
"""

from .rare_earths import RARE_EARTHS_CATALOG, get_rare_earth
from .semiconductors import SEMICONDUCTORS_CATALOG, get_semiconductor
from .critical_minerals import CRITICAL_MINERALS_CATALOG
from .dependency_chains import (
    DEPENDENCY_CHAINS,
    BOTTLENECK_A, BOTTLENECK_B, BOTTLENECK_C, BOTTLENECK_D,
    get_all_materials, get_material, get_by_bottleneck_type,
    get_byproducts, get_all_sectors, get_materials_by_sector,
    compute_vulnerability_score,
)
from .actors_criticality import (
    ACTORS_CRITICALITY,
    get_actors, get_actors_by_role, get_all_tickers,
    get_actors_for_application, get_cn_actors, get_unique_companies,
    actor_stats,
)

# Catalogue unifié (prix/ETFs)
STRATEGIC_MATERIALS = {
    **RARE_EARTHS_CATALOG,
    **SEMICONDUCTORS_CATALOG,
    **CRITICAL_MINERALS_CATALOG
}

__all__ = [
    'RARE_EARTHS_CATALOG',
    'SEMICONDUCTORS_CATALOG',
    'CRITICAL_MINERALS_CATALOG',
    'STRATEGIC_MATERIALS',
    'get_rare_earth',
    'get_semiconductor',
    'DEPENDENCY_CHAINS',
    'BOTTLENECK_A', 'BOTTLENECK_B', 'BOTTLENECK_C', 'BOTTLENECK_D',
    'get_all_materials', 'get_material', 'get_by_bottleneck_type',
    'get_byproducts', 'get_all_sectors', 'get_materials_by_sector',
    'compute_vulnerability_score',
    'ACTORS_CRITICALITY',
    'get_actors', 'get_actors_by_role', 'get_all_tickers',
    'get_actors_for_application', 'get_cn_actors', 'get_unique_companies',
    'actor_stats',
]