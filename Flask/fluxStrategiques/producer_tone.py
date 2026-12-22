# -*- coding: utf-8 -*-
"""
Ton d'un matériau = ton des pays producteurs, pondéré par leur part de production.

Définition de l'auteur (26/10/2026) : « un pays en guerre diminue ses exportations, ou modifie ses flux d'exportations ». Le ton d'un
pays est celui des fichiers d'événements ouverts de GDELT collectés par le module Relations (`relations.tone.open_files_tone`) ;
les parts de production sont les parts sourcées de `materials/dependency_chains.py` (USGS MCS, AIE, CNRS : `mining.top_producers`).

    ton(matériau) = Σ part_i × ton_i / Σ part_i     sur les producteurs DONT le ton est mesuré

Un producteur sans ton mesuré (pays hors du périmètre de 66 pays-clés, ou sans événement face à un autre pays-clé) ne pèse pas : la
somme est renormalisée sur ceux qui en ont un, et la couverture (part de production couverte / part de production listée) est
publiée. Sous `MIN_COVERAGE`, le ton est ABSENT : le ton d'un seul petit producteur ne dit rien du matériau. Ce seuil est un
paramètre de cette méthode, pas une donnée : à ajuster par l'auteur.
"""
import threading
import time
from typing import Dict, Optional

MIN_COVERAGE = 0.5
CACHE_SECONDS = 600
FAILURE_CACHE_SECONDS = 60

_lock = threading.Lock()
_cache: Dict[str, object] = {'at': 0.0, 'ttl': 0, 'data': None}


def producer_tone(material_code: str, country_tone: dict, shares: Optional[dict] = None) -> dict:
    """Ton pondéré des pays producteurs d'un matériau (voir le module). `country_tone` : sortie de `open_files_tone`."""
    if shares is None:
        from .materials.dependency_chains import get_material
        chain = get_material(material_code) or {}
        shares = ((chain.get('mining') or {}).get('top_producers')) or {}
    out = {'material': material_code, 'avg_tone': None, 'coverage': None, 'producers': {}, 'missing': [],
           'source': country_tone.get('source') if isinstance(country_tone, dict) else None}
    listed = sum(float(p) for p in shares.values() if isinstance(p, (int, float)) and p > 0)
    if listed <= 0:
        out['reason'] = 'aucune part de production sourcée pour ce matériau'
        return out
    if not isinstance(country_tone, dict) or not country_tone.get('success') or country_tone.get('avg_tone') is None:
        out['reason'] = (country_tone or {}).get('error') or (country_tone or {}).get('reason') or 'ton des pays absent'
        return out
    by_country = country_tone.get('by_country') or {}
    covered, weighted = 0.0, 0.0
    for iso, pct in shares.items():
        if not isinstance(pct, (int, float)) or pct <= 0:
            continue
        entry = by_country.get(iso)
        tone = entry.get('avg_tone') if isinstance(entry, dict) else None
        if tone is None:
            out['missing'].append(iso)
            continue
        out['producers'][iso] = {'share': pct, 'avg_tone': tone, 'n_events': entry.get('n_events')}
        covered += pct
        weighted += pct * tone
    out['coverage'] = round(covered / listed, 3)
    if covered <= 0 or covered / listed < MIN_COVERAGE:
        out['reason'] = f"producteurs avec un ton mesuré : {round(100 * covered / listed)} % de la production listée (minimum {round(100 * MIN_COVERAGE)} %)"
        return out
    out['avg_tone'] = round(weighted / covered, 4)
    return out


def material_producer_tone(material_code: str, now: Optional[float] = None) -> dict:
    """`producer_tone` sur le ton des fichiers ouverts lu dans la base du module Relations (mis en cache 10 minutes dans le
    processus, 1 minute en cas d'échec : un lot de matériaux ne relit pas la base à chaque matériau)."""
    now = time.time() if now is None else now
    with _lock:
        if _cache['data'] is None or now - _cache['at'] > _cache['ttl']:
            try:
                from Flask.modules.relations.daily_store import PgDailyStore
                from Flask.modules.relations.tone import open_files_tone
                data = open_files_tone(PgDailyStore())
            except Exception as exc:
                data = {'success': False, 'error': f'{type(exc).__name__}: {exc}'[:200], 'avg_tone': None}
            _cache.update(at=now, data=data,
                          ttl=CACHE_SECONDS if data.get('success') and data.get('avg_tone') is not None else FAILURE_CACHE_SECONDS)
        country_tone = _cache['data']
    return producer_tone(material_code, country_tone)
