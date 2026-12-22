"""
Trade-Bot P0 — Contrats de cache Redis.

Chaque cle Redis declare son schema attendu, sa tolerance de fraicheur
et sa criticite. Le lecteur renvoie une enveloppe {value, present, stale,
schema_ok} au lieu d'une valeur nue.

Regle de surete : une cle absente ou perimee retourne present=False/stale=True,
JAMAIS une valeur neutre 50.0 inventee.
"""

import logging
from dataclasses import dataclass
from typing import Dict

from Flask.lib import data_catalog as _catalog

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Contract:
    """Contrat de cache pour une cle Redis."""
    max_age_s: int        # au-dela : consideree perimee
    critical: bool        # perimee → dossier marque "degraded"
    fields: dict = None   # nom -> type attendu (validation optionnelle)
    version: int = 1


# ── Contrats du Trade-Bot : derives du catalogue commun des sources (S3b) ───────────────────────────────────────────
# Le catalogue (Flask/lib/data_catalog.py) declare pour chaque cle son ecrivain, sa fraicheur et ses lecteurs ; le
# contrat du Trade-Bot en est la partie marquee `contract=True` (meme fraicheur, meme criticite, meme schema qu'avant).
# Les cles parametrees ({country}, {series}) sont declarees sous leur forme concrete lue par le Trade-Bot.

_CONCRETE = {
    'economic:icr:{country}:signals': ('economic:icr:FR:signals',),
    'omega:resonance:series:{series}': ('omega:resonance:series:flux_risk_global',),
    'maslow:{country}:pyramid': ('maslow:fr:pyramid', 'maslow:us:pyramid'),
}

CACHE_CONTRACTS: Dict[str, Contract] = {
    concrete: Contract(max_age_s=s.max_age_s, critical=s.critical, fields=s.fields, version=s.version)
    for name, s in _catalog.SOURCES.items() if s.contract
    for concrete in _CONCRETE.get(name, (name,))
}


CacheEnvelope = _catalog.CacheEnvelope


def read_contracted(rc, key: str, now: float = None) -> CacheEnvelope:
    """Lit une cle Redis avec son contrat de fraicheur et de schema (catalogue commun).

    Returns:
        CacheEnvelope avec metadata de fraicheur
    """
    env = _catalog.read(rc, key, now)
    if env.present and not env.schema_ok:
        try:
            rc.incr('tradebot:cache:schema_violations')
        except Exception:
            pass
        logger.warning('[CACHE] Violation schema sur %s', key)
    return env


def batch_read_contracted(rc, keys: Dict[str, str],
                          now: float = None) -> Dict[str, CacheEnvelope]:
    """Lecture batch avec pipeline MGET + TTL pour toutes les cles.

    Difference avec read_contracted (unitaire) :
    - Un seul aller-retour Redis (pipeline non transactionnel).
    - Lit le TTL de chaque cle : detecte l'expiration et estime l'age
      meme quand le contenu n'a pas de champ horodate (computed_at).

    Args:
        keys: dict {nom_logique: cle_redis}
        now: timestamp courant

    Returns:
        dict {nom_logique: CacheEnvelope}
    """
    result = _catalog.read_many(rc, keys, now)

    # Compteur observabilite
    stale_count = sum(1 for e in result.values() if e.stale and e.critical)
    if stale_count > 0:
        logger.warning(
            '[CACHE] %d cles critiques perimees sur %d',
            stale_count, len(result)
        )

    return result


def get_cache_health(rc) -> dict:
    """Stats de sante du cache pour le dashboard."""
    from .config import REDIS_KEYS
    envelopes = batch_read_contracted(rc, REDIS_KEYS)

    total = len(envelopes)
    present = sum(1 for e in envelopes.values() if e.present)
    stale = sum(1 for e in envelopes.values() if e.stale)
    critical_stale = sum(1 for e in envelopes.values() if e.stale and e.critical)
    schema_bad = sum(1 for e in envelopes.values() if not e.schema_ok)

    violations = 0
    try:
        v = rc.get('tradebot:cache:schema_violations')
        violations = int(v) if v else 0
    except Exception:
        pass

    return {
        'total_keys': total,
        'present': present,
        'missing': total - present,
        'stale': stale,
        'critical_stale': critical_stale,
        'schema_violations': schema_bad,
        'total_schema_violations': violations,
        'health_pct': round(present / total * 100, 1) if total > 0 else 0,
    }


# ── Helpers internes ─────────────────────────────────────────────────────────────────────────────────────────────────

_extract_age = _catalog.extract_age


def _validate_schema(contract: Contract, value: dict) -> bool:
    """Valide les champs declares du contrat."""
    return _catalog.validate_schema(contract, value)
