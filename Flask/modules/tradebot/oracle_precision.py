"""
Flask/modules/tradebot/oracle_precision.py
Facteur de précision de l'Oracle, commun aux deux moteurs (décision de l'auteur du 01/11/2026 : « il faut harmoniser les
deux moteurs, sinon la comparaison devient caduque »).

Un Oracle dont les prévisions se vérifient rend le moteur plus décidé ; un Oracle imprécis le rend plus prudent.
facteur = 0,85 + 0,278 × précision moyenne des domaines (0 → 0,85 ; 0,9 → 1,10), la correspondance du v1 (phase V-3).
- v1 : la confiance de la décision est multipliée par le facteur (bornée à 0,05-0,99), comme auparavant.
- v2 : la conviction lissée est multipliée par le facteur avant la décision (bornée à ±1) ; l'état lissé n'est pas
  touché, et le facteur est archivé avec l'observation pour le rejeu.

Absence : la précision n'est lue que si elle vient des validations de la méthode en cours de l'Oracle
(`oracle:domain_precision` porte `method`). Les précisions de l'ancienne méthode mesuraient des composites fabriqués
(audit, addendum 58) : sans précision de la méthode en cours, le facteur est absent et ne modifie rien (ni 0,5, ni 1
présenté comme mesure). Moyenne sur les domaines publiés (le v1 n'en lisait que trois).
"""

from typing import Optional

KEY = 'oracle:domain_precision'
FLOOR = 0.85
SLOPE = 0.278


def factor(precision) -> Optional[float]:
    """Facteur de précision, ou None si aucune précision de la méthode en cours n'est publiée."""
    from Flask.oracle.components import DOMAINS, METHOD
    if not isinstance(precision, dict) or precision.get('method') != METHOD:
        return None
    vals = [float(v) for d, v in precision.items()
            if d in DOMAINS and isinstance(v, (int, float)) and not isinstance(v, bool)]
    if not vals:
        return None
    return round(FLOOR + SLOPE * (sum(vals) / len(vals)), 4)


def read_factor(rc) -> Optional[float]:
    """Facteur lu dans Redis (connexion `rc`), None si absent ou illisible."""
    try:
        from .utils import safe_json
        return factor(safe_json(rc.get(KEY)))
    except Exception:
        return None
