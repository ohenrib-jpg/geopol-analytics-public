"""
Trade-Bot P0 — Cache de decision par empreinte de signaux.

Evite les appels LLM redondants : si les conditions de scan sont
identiques (meme empreinte normalisee), on reutilise la decision
precedente sur une fenetre courte.

L'empreinte est un hash SHA1 des signaux arrondis (tension, delta,
layer, composantes) — invariant aux fluctuations mineures.
"""

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Dict, Optional

from .config import ENGINE_VERSION

logger = logging.getLogger(__name__)


def fingerprint(asset_id: str, scan_data: dict, risk_profile: str = 'moderate') -> str:
    """Empreinte normalisee des signaux — evite les appels redondants.

    Les valeurs sont arrondies pour absorber les micro-variations :
    - tension arrondie a 1 decimal
    - delta arrondi a 1 decimal
    - composantes arrondies a l'unite

    Args:
        asset_id: identifiant de l'actif
        scan_data: donnees de scan (tension, delta, layer, components)
        risk_profile: profil donne au LLM (RISK_PROFILES) ; une decision prise sous un autre profil ne vaut pas
            (addendum 105 : avant, une analyse « offensive » pouvait recevoir la decision « equilibree » en cache)

    Returns:
        Hash SHA1 de 40 caracteres
    """
    sig = {
        'asset': asset_id,
        'tension': round(float(scan_data.get('tension') or 0), 1),
        'delta': round(float(scan_data.get('delta') or 0), 1),
        'layer': scan_data.get('layer', 'medium'),
        # Direction OMEGA (§5.7) : une decision prise sous une autre direction ne vaut plus
        'omega_direction': scan_data.get('omega_direction'),
        # Version du moteur : une decision d'une version anterieure ne se reutilise pas
        'engine_version': ENGINE_VERSION,
        'risk_profile': risk_profile,
    }

    # Composantes arrondies a l'unite
    components = scan_data.get('components', {})
    if components and isinstance(components, dict):
        sig['components'] = {
            k: round(float(v), 0)
            for k, v in sorted(components.items())
            if isinstance(v, (int, float))
        }

    payload = json.dumps(sig, sort_keys=True).encode('utf-8')
    return hashlib.sha1(payload, usedforsecurity=False).hexdigest()      # empreinte, pas de securite


def get_cached_decision(rc, fp: str) -> Optional[dict]:
    """Lit une decision en cache par empreinte.

    Args:
        rc: connexion Redis
        fp: fingerprint SHA1

    Returns:
        dict de decision ou None si absent/expire
    """
    if not rc:
        return None

    key = f'tradebot:decision_cache:{fp}'
    try:
        raw = rc.get(key)
        if raw:
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8', errors='replace')
            decision = json.loads(raw)
            logger.info(
                "[DECISION_CACHE] HIT fp=%s — action=%s confidence=%.2f",
                fp[:12], decision.get('action', '?'),
                decision.get('confidence', 0),
            )
            return decision
    except (json.JSONDecodeError, TypeError) as e:
        logger.debug("[DECISION_CACHE] Parse error fp=%s: %s", fp[:12], e)

    return None


def put_cached_decision(rc, fp: str, decision: dict,
                        layer: str = 'medium'):
    """Stocke une decision en cache par empreinte.

    TTL adapte a la couche d'inertie :
    - fast  : 15 min (le marche bouge vite)
    - medium: 30 min
    - slow  : 60 min (les signaux lents changent peu)

    Args:
        rc: connexion Redis
        fp: fingerprint SHA1
        decision: dict de decision a cacher
        layer: couche d'inertie de l'actif
    """
    if not rc:
        return

    ttl_by_layer = {
        'fast': 900,     # 15 min
        'medium': 1800,  # 30 min
        'slow': 3600,    # 60 min
    }
    ttl = ttl_by_layer.get(layer, 1800)

    key = f'tradebot:decision_cache:{fp}'
    try:
        rc.setex(
            key, ttl,
            json.dumps(decision, default=str, ensure_ascii=False)
        )
        logger.debug(
            "[DECISION_CACHE] PUT fp=%s ttl=%ds action=%s",
            fp[:12], ttl, decision.get('action', '?'),
        )
    except Exception as e:
        logger.debug("[DECISION_CACHE] PUT error: %s", e)


def get_cache_stats(rc) -> dict:
    """Stats du cache de decision pour le dashboard."""
    if not rc:
        return {'active': 0}

    try:
        # Compter les cles actives
        cursor = 0
        count = v2 = 0
        while True:
            cursor, keys = rc.scan(
                cursor, match='tradebot:decision_cache:*', count=100
            )
            count += len(keys)
            v2 += sum(1 for k in keys if (k.decode() if isinstance(k, bytes) else k).startswith(V2_CACHE_PREFIX))
            if cursor == 0:
                break

        return {
            'active_entries': count,
            'v2_arbitrations': v2,
        }
    except Exception:
        return {'active_entries': 0}


# ── Cache des arbitrages LLM du moteur v2 (arbitrage du 15/10/2026) ───────────────────────────────────────────────────
# Le v2 n'appelle le LLM que sur un conflit entre couches, dans une enveloppe d'appels par jour. Un conflit identique
# (meme version du moteur, conviction et couches au dixieme, ignorance au dixieme, direction OMEGA, position tenue)
# reprend l'arbitrage deja rendu : memes entrees, meme decision, et le quota sert aux conflits nouveaux. La decision
# reprise est enregistree en 'llm_cached'. Prefixe propre (v2:) : le cache du v1 ne peut jamais servir le v2.
V2_CACHE_PREFIX = 'tradebot:decision_cache:v2:'
V2_TTL_MIN_S, V2_TTL_MAX_S, V2_TTL_DEFAULT_S = 3600, 12 * 3600, 2 * 3600


def _tenth(value) -> Optional[float]:
    try:
        return round(float(value), 1) + 0.0          # + 0.0 : -0.0 et 0.0 donnent la meme empreinte
    except (TypeError, ValueError):
        return None


def v2_fingerprint(asset_id: str, conv: dict, ignorance, side: int) -> str:
    """Empreinte d'un conflit v2 : version du moteur, conviction et couches au dixieme, ignorance au dixieme,
    direction et statut OMEGA, position tenue."""
    from .engine_v2 import ENGINE_V2_VERSION
    omega = conv.get('omega')
    sig = {
        'asset': asset_id,
        'engine_version': ENGINE_V2_VERSION,
        'conviction': _tenth(conv.get('conviction')),
        'layers': {k: _tenth(v) for k, v in sorted((conv.get('layers') or {}).items())},
        'ignorance': _tenth(ignorance),
        'omega_direction': None if omega is None else (1 if omega > 0 else -1 if omega < 0 else 0),
        'omega_status': conv.get('omega_status'),
        'side': side,
    }
    return hashlib.sha1(json.dumps(sig, sort_keys=True).encode('utf-8'), usedforsecurity=False).hexdigest()


def v2_ttl(conv: dict) -> int:
    """Duree de vie : la moitie de la demi-vie de lissage de la conviction (rythme de l'actif), bornee a 1-12 h."""
    try:
        ttl = int(float(conv.get('half_life_h')) * 3600 / 2)
    except (TypeError, ValueError):
        return V2_TTL_DEFAULT_S
    return max(V2_TTL_MIN_S, min(V2_TTL_MAX_S, ttl))


def get_v2_arbitration(rc, fp: str) -> Optional[dict]:
    """Arbitrage v2 deja rendu pour cette empreinte, ou None."""
    if not rc:
        return None
    try:
        raw = rc.get(V2_CACHE_PREFIX + fp)
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8', errors='replace')
        data = json.loads(raw) if raw else None
        return data if isinstance(data, dict) and data.get('recommendation') else None
    except (TypeError, ValueError):
        return None


def put_v2_arbitration(rc, fp: str, arbitration: dict, ttl: int):
    """Garde un arbitrage qui a abouti (recommandation validee) ; les precedents sont reduits a leur titre."""
    if not rc or not (arbitration or {}).get('recommendation'):
        return
    stored = {
        'recommendation': arbitration['recommendation'],
        'model_used': arbitration.get('model_used'),
        'provider': arbitration.get('provider'),
        'rejections': arbitration.get('rejections') or [],
        'precedents': [{'title': p.get('title')} for p in arbitration.get('precedents') or [] if isinstance(p, dict)],
        'cached_at': datetime.now(timezone.utc).isoformat(),
    }
    try:
        rc.setex(V2_CACHE_PREFIX + fp, int(ttl), json.dumps(stored, default=str, ensure_ascii=False))
    except Exception as e:
        logger.debug("[DECISION_CACHE] PUT v2 error: %s", e)
