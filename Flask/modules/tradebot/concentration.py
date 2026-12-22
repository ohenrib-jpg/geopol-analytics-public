"""
Concentration des paris des deux moteurs (O3, décisions de l'auteur du 11/11/2026).

Constat (export du 11/11/2026) : les deux carnets vendaient ensemble les semi-conducteurs et les métaux (NVDA, AMD,
SOXX, ASML, AMAT, INTC, GFS, AA, VALE, MP) sur une même source d'OMEGA ; le 09/11, entre 14:43 et 16:30 UTC, quatre de
ces ventes ont fermé à perte. Le plafond par scénario du v2 (MAX_PER_SCENARIO) ne couvre que cinq scénarios de la
théorie des jeux, et le v1 n'en avait aucun.

Règle, la même pour les deux carnets :
- au plus MAX_POSITIONS positions ouvertes (12, au lieu de 8) : le plafond du profil « équilibre » ; le profil en
  vigueur le règle (profiles.py, addendum 105) ;
- au plus MAX_PER_DRIVER positions (2) qui partagent le moteur dominant de leur appréciation OMEGA (`driver` :
  théâtre, source ou mécanisme, Flask/lib/omega_directions.py). Chaque moteur lit le moteur dominant de la direction
  qu'il lit : la direction complète pour le v1, la direction « intelligence » pour le v2 (décision A1 du 21/10/2026).

Un actif sans moteur dominant établi (pas de direction OMEGA, publication absente) n'est rattaché à aucun groupe : il
n'est pas plafonné à ce titre (règle 8 : aucune appartenance supposée). Une publication illisible le dit (journal).
"""

import logging
from typing import Dict, Iterable, Optional

from .utils import safe_json

logger = logging.getLogger(__name__)

MAX_POSITIONS = 12          # profil « équilibre » (profiles.PROFILES) ; les autres profils l'ajustent
MAX_PER_DRIVER = 2


def drivers(data: Optional[dict], intelligence: bool) -> Optional[Dict[str, str]]:
    """{actif: moteur dominant} d'une publication d'omega:directions, ou None si elle est absente ou illisible.
    intelligence : la direction « intelligence » (v2) au lieu de la direction complète (v1)."""
    if not isinstance(data, dict) or not isinstance(data.get('assets'), dict):
        return None
    out = {}
    for asset_id, entry in data['assets'].items():
        if not isinstance(entry, dict):
            continue
        if intelligence and isinstance(entry.get('intelligence'), dict):
            entry = entry['intelligence']
        driver = entry.get('driver') if entry.get('direction') in ('up', 'down') else None
        if driver:
            out[asset_id] = driver
    return out


def load_drivers(intelligence: bool, rc=None) -> Optional[Dict[str, str]]:
    """Moteurs dominants publiés par OMEGA (Redis omega:directions), ou None si la lecture échoue."""
    try:
        if rc is None:
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
        return drivers(safe_json(rc.get('omega:directions')), intelligence)
    except Exception as e:
        logger.warning("[TRADEBOT] Moteurs dominants d'OMEGA illisibles, plafond par moteur non appliqué : %s", e)
        return None


def driver_limit(asset_id: str, positions: Iterable[dict], driver_map: Optional[Dict[str, str]]) -> Optional[str]:
    """Raison du refus si l'actif rejoindrait un groupe déjà plein (MAX_PER_DRIVER), sinon None."""
    if not driver_map:
        return None
    driver = driver_map.get(asset_id)
    if not driver:
        return None
    held = sum(1 for p in positions if driver_map.get(p.get('asset_id')) == driver)
    if held >= MAX_PER_DRIVER:
        return f'driver_limit_{driver}'
    return None
