"""
Trade-Bot Phase C -- Decouverte intelligente de tickers.
Convertit l'intelligence Redis (ACLED, sanctions, HHI, OMEGA, Facteur Z)
en candidats de surveillance. Zero nouvelle API, zero nouveau Celery task.

Entree unique : discover_candidates(rc, scan_result) -> List[Dict]
"""

import json
import logging
from typing import Dict, List, Set

from .config import (
    GEO_EXPOSURE_ZONES, STRATEGIC_PRODUCERS,
    COUNTRY_PRODUCERS, MATERIAL_TO_SECTOR,
    get_tracked_assets,
)

logger = logging.getLogger('tradebot.discovery')

# Mapping inverse : pays -> set de tickers exposes
_COUNTRY_TO_ASSETS: Dict[str, Set[str]] = {}
for _asset, _countries in GEO_EXPOSURE_ZONES.items():
    for _cc in _countries:
        _COUNTRY_TO_ASSETS.setdefault(_cc, set()).add(_asset)


def discover_candidates(rc, scan_result: Dict) -> List[Dict]:
    """
    Point d'entree : 5 strategies lisant des cles Redis existantes.
    Retourne une liste triee par priority_score (desc), dedupliquee.
    """
    tracked = set(get_tracked_assets().keys())
    assets = scan_result.get('assets', {})
    candidates: List[Dict] = []
    seen: Set[str] = set()

    strategies = [
        _strategy_conflict_mapper,
        _strategy_sanctions_propagation,
        _strategy_material_stress,
        _strategy_omega_critical,
        _strategy_narrative_emergence,
    ]

    for strat in strategies:
        try:
            results = strat(rc, tracked, assets)
            for c in results:
                ticker = c['ticker']
                if ticker not in seen and ticker not in tracked:
                    candidates.append(c)
                    seen.add(ticker)
        except Exception as exc:
            logger.debug("[DISCOVERY] %s skip: %s", strat.__name__, exc)

    candidates.sort(key=lambda x: x.get('priority_score', 0), reverse=True)
    return candidates[:6]


def _safe_json(rc, key: str) -> dict:
    """Lecture Redis JSON safe."""
    try:
        raw = rc.get(key)
        if raw:
            return json.loads(raw)
    except Exception:
        pass
    return {}


def _strategy_conflict_mapper(rc, tracked: Set[str], assets: Dict) -> List[Dict]:
    """
    S1 : ACLED/OCHA pays en conflit -> tickers exposes -> producteurs du pays.
    Cle Redis : sec:acled:summary
    Format reel : top_countries = [{country: "Ukraine", count: 816, fatalities: 3940}, ...]
    """
    candidates = []
    acled = _safe_json(rc, 'sec:acled:summary')
    if not acled:
        return candidates

    top_countries = acled.get('top_countries', [])
    if isinstance(top_countries, dict):
        top_countries = [{'country': k, 'count': v}
                         for k, v in top_countries.items()]

    for entry in top_countries[:10]:
        # Resoudre le code ISO2 : essayer country_code, iso3, puis nom complet
        cc = entry.get('country_code', '')
        if not cc or len(cc) > 3:
            cc = entry.get('iso3', '')
        if not cc:
            country_name = entry.get('country', '')
            cc = _country_name_to_iso2(country_name)
        if len(cc) == 3:
            cc = _iso3_to_iso2(cc)
        if not cc or len(cc) != 2:
            continue

        events = entry.get('count', entry.get('events', entry.get('event_count', 0)))
        fatalities = entry.get('fatalities', 0)
        priority = events + fatalities / 10

        # Verifier si un actif deja suivi est expose a ce pays
        exposed_assets = _COUNTRY_TO_ASSETS.get(cc, set())
        high_tension = any(
            assets.get(a, {}).get('tension', 0) > 40
            for a in exposed_assets if a in tracked
        )

        if not high_tension and priority < 50:
            continue

        # Deux approches :
        # A) Producteurs locaux du pays (s'il y en a d'investissables)
        producers = COUNTRY_PRODUCERS.get(cc, [])
        for ticker in producers:
            if ticker not in tracked:
                candidates.append({
                    'ticker': ticker,
                    'name': ticker,
                    'layer': 'medium',
                    'reason': f'ACLED conflit {cc} ({events} events, '
                              f'{fatalities} fatalites)',
                    'source': 'intelligence',
                    'priority_score': priority,
                })

        # B) Alternatives supply-chain : si le pays en conflit est source
        # de matieres premieres, suggerer des producteurs alternatifs
        if not producers:
            from .config import get_tracked_assets as _gta2
            reg = _gta2()
            for asset_id in exposed_assets:
                cfg = reg.get(asset_id, {})
                sector = cfg.get('sector')
                if sector and sector != 'other':
                    alt_producers = STRATEGIC_PRODUCERS.get(sector, [])
                    for ticker in alt_producers:
                        if ticker not in tracked:
                            candidates.append({
                                'ticker': ticker,
                                'name': ticker,
                                'layer': 'medium',
                                'reason': f'supply {sector} menacee ({cc} conflit, '
                                          f'{events} events)',
                                'source': 'intelligence',
                                'priority_score': priority * 0.8,
                            })

    return candidates


def _strategy_sanctions_propagation(rc, tracked: Set[str], assets: Dict) -> List[Dict]:
    """
    S2 : Pays sanctionnes -> producteurs alternatifs NON sanctionnes.
    Cle Redis : sec:sanctions:summary
    Format reel : data = [{pays_cible: "Russia", source: "UE", ...}, ...]
    """
    candidates = []
    sanctions = _safe_json(rc, 'sec:sanctions:summary')
    if not sanctions:
        return candidates

    # Extraire les pays cibles uniques
    sanctioned_countries = set()
    data = sanctions.get('data', sanctions.get('programs', sanctions.get('by_country', [])))

    if isinstance(data, list):
        for item in data:
            country_name = item.get('pays_cible', item.get('country', ''))
            if country_name:
                cc = _country_name_to_iso2(country_name)
                if cc:
                    sanctioned_countries.add(cc)
    elif isinstance(data, dict):
        for key in data:
            cc = _country_name_to_iso2(key) if len(key) > 2 else key.upper()
            if cc and len(cc) == 2:
                sanctioned_countries.add(cc)

    if not sanctioned_countries:
        return candidates

    # Pour chaque pays sanctionne, identifier les secteurs exposes
    # via GEO_EXPOSURE_ZONES et suggerer des producteurs alternatifs
    for sanctioned_cc in sanctioned_countries:
        # Quels actifs sont exposes a ce pays sanctionne ?
        exposed = _COUNTRY_TO_ASSETS.get(sanctioned_cc, set())
        if not exposed:
            continue

        # Deduire les secteurs impactes depuis le registre
        from .config import get_tracked_assets as _gta
        reg = _gta()
        impacted_sectors = set()
        for asset_id in exposed:
            cfg = reg.get(asset_id, {})
            s = cfg.get('sector')
            if s and s != 'other':
                impacted_sectors.add(s)

        # Suggerer des producteurs NON sanctionnes dans ces secteurs
        for sector in impacted_sectors:
            producers = STRATEGIC_PRODUCERS.get(sector, [])
            # Exclure les producteurs du pays sanctionne
            sanctioned_tickers = set(COUNTRY_PRODUCERS.get(sanctioned_cc, []))
            for alt_ticker in producers:
                if (alt_ticker not in tracked
                        and alt_ticker not in sanctioned_tickers):
                    candidates.append({
                        'ticker': alt_ticker,
                        'name': alt_ticker,
                        'layer': 'medium',
                        'reason': f'alternative {sector} (sanctions {sanctioned_cc})',
                        'source': 'intelligence',
                        'priority_score': len(sanctioned_countries) * 20,
                    })

    return candidates


def _strategy_material_stress(rc, tracked: Set[str], assets: Dict) -> List[Dict]:
    """
    S3 : HHI concentration elevee -> supply fragile -> producteurs du secteur.
    Cle Redis : flux:hhi:latest
    Format reel : peut etre dict plat {hhi, sector, ...} ou dict de materiaux
    """
    candidates = []
    hhi = _safe_json(rc, 'flux:hhi:latest')
    if not hhi:
        return candidates

    # Normaliser : si dict plat avec un seul 'sector', le traiter comme une entree unique
    if 'sector' in hhi and 'hhi' in hhi:
        materials = {hhi['sector']: hhi}
    else:
        materials = hhi.get('materials', hhi.get('data', {}))
        if isinstance(materials, list):
            materials = {m.get('material', m.get('name', '')): m for m in materials}

    for material, data in materials.items():
        if not isinstance(data, dict):
            continue
        score = data.get('hhi', data.get('hhi_score', data.get('score', 0)))
        if isinstance(score, str):
            try:
                score = float(score)
            except ValueError:
                continue

        if score < 0.25:
            continue

        # Mapper la matiere vers un secteur
        mat_upper = material.upper().replace(' ', '_')
        sector = MATERIAL_TO_SECTOR.get(mat_upper)
        if not sector:
            continue

        producers = STRATEGIC_PRODUCERS.get(sector, [])
        for ticker in producers:
            if ticker not in tracked:
                candidates.append({
                    'ticker': ticker,
                    'name': ticker,
                    'layer': 'slow',
                    'reason': f'HHI {material} {score:.2f} (supply concentree)',
                    'source': 'intelligence',
                    'priority_score': score * 100,
                })

    return candidates


def _strategy_omega_critical(rc, tracked: Set[str], assets: Dict) -> List[Dict]:
    """
    S4 : Parcourt le graphe OMEGA (151 noeuds, 500 aretes) pour detecter
    dynamiquement les noeuds en mouvement et les chaines causales actives.
    Cle Redis : omega:network_graph (184KB)

    Deux axes :
    A) Noeuds strategiques (flux_MATERIAL_REGION) avec delta eleve -> secteur
    B) Noeuds geopolitiques (evt_*) avec zone geographique -> COUNTRY_PRODUCERS
    C) Propagation causale : suit les aretes causal_trigger depuis les noeuds actifs
    """
    candidates = []
    graph = _safe_json(rc, 'omega:network_graph')
    if not graph:
        return candidates

    nodes = graph.get('nodes', [])
    edges = graph.get('edges', graph.get('links', []))

    # Index des noeuds par ID pour traversee des aretes
    node_map = {n.get('id', ''): n for n in nodes}

    # Seuil de mouvement significatif
    DELTA_THRESHOLD = 0.3
    seen_sectors = set()

    # ── A) Noeuds strategiques (flux_MATERIAL_REGION) ────────────────
    for n in nodes:
        delta = n.get('delta', 0)
        if not isinstance(delta, (int, float)) or abs(delta) < DELTA_THRESHOLD:
            continue

        nid = n.get('id', '')
        domain = n.get('domain', '')
        label = n.get('label', '')
        priority = abs(delta) * 100

        if domain == 'strategic' and nid.startswith('flux_'):
            # Extraire le materiau : flux_GALLIUM_AMERICAS -> GALLIUM
            parts = nid.replace('flux_', '').rsplit('_', 1)
            material = parts[0] if parts else ''
            sector = MATERIAL_TO_SECTOR.get(material)
            if not sector or sector in seen_sectors:
                continue
            seen_sectors.add(sector)

            producers = STRATEGIC_PRODUCERS.get(sector, [])
            for ticker in producers:
                if ticker not in tracked:
                    candidates.append({
                        'ticker': ticker,
                        'name': ticker,
                        'layer': 'fast',
                        'reason': f'OMEGA {label} (delta={delta:+.0%})',
                        'source': 'intelligence',
                        'priority_score': priority,
                    })

        elif domain == 'geopolitique':
            # ── B) Evenements geopolitiques avec zone ────────────────
            zone = _extract_zone_from_label(label)
            if not zone:
                continue

            cc_list = _zone_to_countries(zone)
            for cc in cc_list:
                producers = COUNTRY_PRODUCERS.get(cc, [])
                for ticker in producers:
                    if ticker not in tracked:
                        candidates.append({
                            'ticker': ticker,
                            'name': ticker,
                            'layer': 'fast',
                            'reason': f'OMEGA geopo {label[:60]}',
                            'source': 'intelligence',
                            'priority_score': priority * 0.8,
                        })

    # ── C) Phase D : Traversée multi-hop du graphe causal ──────────────
    # BFS depuis les noeuds actifs, max 3 hops, scoring = produit des poids
    # Types d'aretes causales (ordre de propagation naturel)
    CAUSAL_EDGE_TYPES = {
        'causal_trigger', 'causal_effect', 'causal_report',
        'feeds', 'produces', 'depends_on',
        'event_market', 'event_logistics',
        'carry_pressure', 'cascade_pressure',
        'precursor', 'resonates_with',
        'cross_domain', 'media_logistics',
        'logistics_stress', 'energy_dependency',
        'sentiment_impact',
    }
    MAX_HOPS = 3
    MIN_CHAIN_WEIGHT = 0.15  # produit des poids minimum

    # Index des aretes par source pour traversee rapide
    edges_by_source: Dict[str, list] = {}
    for edge in edges:
        src = edge.get('source', '')
        edges_by_source.setdefault(src, []).append(edge)

    # Noeuds actifs = points de depart du BFS
    active_nodes = {n['id']: n for n in nodes
                    if isinstance(n.get('delta', 0), (int, float))
                    and abs(n.get('delta', 0)) >= DELTA_THRESHOLD}

    # BFS multi-hop
    # Queue: (node_id, chain_weight, hop_count, chain_path)
    from collections import deque
    queue = deque()
    for nid, n in active_nodes.items():
        src_delta = abs(n.get('delta', 0))
        src_label = n.get('label', nid)[:50]
        queue.append((nid, src_delta, 0, [src_label]))

    visited_chains = set()  # eviter les boucles

    for _ in range(MAX_HOPS * len(active_nodes) * 5):  # safety cap
        if not queue:
            break

        current_id, chain_weight, hops, chain_path = queue.popleft()
        if hops >= MAX_HOPS:
            continue

        for edge in edges_by_source.get(current_id, []):
            etype = edge.get('type', '')
            if etype not in CAUSAL_EDGE_TYPES:
                continue

            tgt = edge.get('target', '')
            if tgt in {p.split(' (')[0] for p in chain_path}:  # cycle
                continue

            eweight = edge.get('weight', 0)
            if eweight < 0.3:
                continue

            new_weight = chain_weight * eweight
            if new_weight < MIN_CHAIN_WEIGHT:
                continue

            target_node = node_map.get(tgt, {})
            t_label = target_node.get('label', tgt)[:50]
            new_path = chain_path + [f'{t_label} ({etype})']

            # Continuer la traversee
            if hops + 1 < MAX_HOPS:
                queue.append((tgt, new_weight, hops + 1, new_path))

            # Essayer de mapper vers un secteur/ticker a chaque hop
            sector = _metric_to_sector(tgt) or _metric_to_sector(t_label)
            if not sector:
                # Essayer via le domaine du noeud
                t_domain = target_node.get('domain', '')
                if t_domain == 'financial':
                    sector = _metric_to_sector(t_label)

            if sector and sector not in seen_sectors:
                chain_key = (sector, tuple(chain_path[:2]))
                if chain_key in visited_chains:
                    continue
                visited_chains.add(chain_key)

                # Construire la chaine causale lisible
                causal_chain = ' -> '.join(chain_path[:3])
                if len(chain_path) > 3:
                    causal_chain += f' -> ... ({len(chain_path)} noeuds)'

                # Layer selon la profondeur du hop
                layer = 'fast' if hops == 0 else 'medium' if hops == 1 else 'slow'

                producers = STRATEGIC_PRODUCERS.get(sector, [])
                for ticker in producers:
                    if ticker not in tracked:
                        candidates.append({
                            'ticker': ticker,
                            'name': ticker,
                            'layer': layer,
                            'reason': f'OMEGA chain: {causal_chain}',
                            'source': 'intelligence',
                            'priority_score': new_weight * 100,
                            'causal_chain': new_path,
                        })

    return candidates


def _strategy_narrative_emergence(rc, tracked: Set[str], assets: Dict) -> List[Dict]:
    """
    S5 : recit emergent. Un secteur ou la presse et les reseaux sociaux divergent (Facteur Z sectoriel de l'Investo-Meter,
    |z| >= 1,2, lu frais par le lecteur unique Flask/lib/facteur_z) : ses producteurs strategiques non suivis sont candidats.

    Jusqu'au 15/10/2026, la strategie lisait le Facteur Z social global (une autre mesure) et un simple compte des
    divergences (ts:investo_facteur_z), puis proposait les producteurs des secteurs les plus tendus du scan : le secteur
    en dissonance n'etait pas forcement celui qui etait propose.
    """
    from Flask.lib import facteur_z
    readings = facteur_z.fresh_sectors(rc, with_history=False)
    diverging = sorted(((sid, info) for sid, info in readings.items() if info.get('diverge')),
                       key=lambda kv: -abs(kv[1]['z']))
    if not diverging:
        return []

    # Tension moyenne du secteur dans le scan : departage les candidats comme les autres strategies
    from .config import get_tracked_assets as _gta3
    reg = _gta3()
    sector_tension = {}
    for asset_id, data in assets.items():
        sector = reg.get(asset_id, {}).get('sector')
        if sector:
            sector_tension.setdefault(sector, []).append(data.get('tension', 0) or 0)

    candidates = []
    for sector, info in diverging[:3]:
        z = info['z']
        tensions = sector_tension.get(sector) or [0]
        avg_t = sum(tensions) / len(tensions)
        side = 'moins' if z < 0 else 'plus'
        for ticker in STRATEGIC_PRODUCERS.get(sector, []):
            if ticker not in tracked:
                candidates.append({
                    'ticker': ticker,
                    'name': ticker,
                    'layer': 'medium',
                    'reason': f'Facteur Z {sector} z={z:+.2f} : reseaux {side} positifs que la presse '
                              f'({info.get("rss_n", 0)} articles, {info.get("social_n", 0)} publications)',
                    'source': 'narrative',
                    'priority_score': abs(z) * 20 + avg_t,
                })

    return candidates


# ── Helpers ──────────────────────────────────────────────────────────────────

# Mapping zones geographiques OMEGA vers codes pays
_ZONE_TO_COUNTRIES = {
    'golfe persique': ['SA', 'IR', 'AE', 'QA', 'KW'],
    'mer d\'arabie': ['SA', 'IR', 'AE', 'IN'],
    'detroit d\'hormuz': ['IR', 'SA', 'AE'],
    'hormuz': ['IR', 'SA', 'AE'],
    'mer rouge': ['SA', 'EG', 'YE', 'DJ'],
    'mer de chine': ['CN', 'TW', 'PH', 'VN'],
    'pacifique sud': ['AU', 'JP', 'TW'],
    'atlantique nord': ['US', 'GB', 'NO'],
    'europe': ['DE', 'FR', 'GB'],
    'mediterranee': ['FR', 'IT', 'ES', 'TR'],
    'arctique': ['NO', 'RU', 'CA'],
    'baltique': ['DE', 'PL', 'SE'],
    'mer noire': ['UA', 'RU', 'TR'],
}


def _extract_zone_from_label(label: str) -> str:
    """Extrait la zone geographique d'un label d'evenement OMEGA."""
    # Format : "... zone: Mer d'Arabie / Golfe Persique)"
    lower = label.lower()
    idx = lower.find('zone:')
    if idx == -1:
        return ''
    zone_part = label[idx + 5:].strip().rstrip(')')
    return zone_part.strip()


def _zone_to_countries(zone: str) -> list:
    """Convertit une zone geographique en liste de codes pays."""
    z = zone.lower().strip()
    # Chercher correspondance directe ou partielle
    for key, countries in _ZONE_TO_COUNTRIES.items():
        if key in z or z in key:
            return countries
    # Essayer chaque sous-partie (ex: "Mer d'Arabie / Golfe Persique")
    for part in z.split('/'):
        part = part.strip()
        for key, countries in _ZONE_TO_COUNTRIES.items():
            if key in part or part in key:
                return countries
    return []


_METRIC_SECTOR_MAP = {
    'oil': 'energy', 'crude': 'energy', 'brent': 'energy', 'wti': 'energy',
    'gas': 'energy', 'lng': 'energy', 'energy': 'energy', 'uranium': 'energy',
    'gold': 'metals', 'copper': 'metals', 'nickel': 'metals', 'zinc': 'metals',
    'silver': 'metals', 'platinum': 'metals', 'iron': 'metals',
    'rare': 'rare', 'lithium': 'rare', 'cobalt': 'rare', 'neodymium': 'rare',
    'semi': 'semi', 'chip': 'semi', 'semiconductor': 'semi', 'tsmc': 'semi',
    'wheat': 'agri', 'corn': 'agri', 'soy': 'agri', 'food': 'agri',
    'cocoa': 'agri', 'coffee': 'agri', 'grain': 'agri',
    'defense': 'defense', 'military': 'defense', 'arms': 'defense',
}


def _metric_to_sector(metric: str) -> str:
    """Mappe un nom de metric OMEGA vers un secteur STRATEGIC_PRODUCERS."""
    m = metric.lower()
    for keyword, sector in _METRIC_SECTOR_MAP.items():
        if keyword in m:
            return sector
    return ''


_ISO3_TO_ISO2 = {
    'AFG': 'AF', 'ALB': 'AL', 'DZA': 'DZ', 'AGO': 'AO', 'ARG': 'AR',
    'ARM': 'AM', 'AUS': 'AU', 'AUT': 'AT', 'AZE': 'AZ', 'BHR': 'BH',
    'BGD': 'BD', 'BLR': 'BY', 'BEL': 'BE', 'BEN': 'BJ', 'BOL': 'BO',
    'BIH': 'BA', 'BRA': 'BR', 'BGR': 'BG', 'BFA': 'BF', 'BDI': 'BI',
    'KHM': 'KH', 'CMR': 'CM', 'CAN': 'CA', 'CAF': 'CF', 'TCD': 'TD',
    'CHL': 'CL', 'CHN': 'CN', 'COL': 'CO', 'COD': 'CD', 'COG': 'CG',
    'CRI': 'CR', 'CIV': 'CI', 'HRV': 'HR', 'CUB': 'CU', 'CYP': 'CY',
    'CZE': 'CZ', 'DNK': 'DK', 'DJI': 'DJ', 'DOM': 'DO', 'ECU': 'EC',
    'EGY': 'EG', 'SLV': 'SV', 'ERI': 'ER', 'EST': 'EE', 'ETH': 'ET',
    'FIN': 'FI', 'FRA': 'FR', 'GAB': 'GA', 'GMB': 'GM', 'GEO': 'GE',
    'DEU': 'DE', 'GHA': 'GH', 'GRC': 'GR', 'GTM': 'GT', 'GIN': 'GN',
    'HTI': 'HT', 'HND': 'HN', 'HKG': 'HK', 'HUN': 'HU', 'ISL': 'IS',
    'IND': 'IN', 'IDN': 'ID', 'IRN': 'IR', 'IRQ': 'IQ', 'IRL': 'IE',
    'ISR': 'IL', 'ITA': 'IT', 'JAM': 'JM', 'JPN': 'JP', 'JOR': 'JO',
    'KAZ': 'KZ', 'KEN': 'KE', 'KWT': 'KW', 'KGZ': 'KG', 'LBN': 'LB',
    'LBY': 'LY', 'LTU': 'LT', 'LUX': 'LU', 'MDG': 'MG', 'MWI': 'MW',
    'MYS': 'MY', 'MLI': 'ML', 'MEX': 'MX', 'MDA': 'MD', 'MNG': 'MN',
    'MAR': 'MA', 'MOZ': 'MZ', 'MMR': 'MM', 'NAM': 'NA', 'NPL': 'NP',
    'NLD': 'NL', 'NZL': 'NZ', 'NIC': 'NI', 'NER': 'NE', 'NGA': 'NG',
    'NOR': 'NO', 'OMN': 'OM', 'PAK': 'PK', 'PAN': 'PA', 'PRY': 'PY',
    'PER': 'PE', 'PHL': 'PH', 'POL': 'PL', 'PRT': 'PT', 'QAT': 'QA',
    'ROU': 'RO', 'RUS': 'RU', 'RWA': 'RW', 'SAU': 'SA', 'SEN': 'SN',
    'SRB': 'RS', 'SGP': 'SG', 'SVK': 'SK', 'SVN': 'SI', 'SOM': 'SO',
    'ZAF': 'ZA', 'KOR': 'KR', 'SSD': 'SS', 'ESP': 'ES', 'LKA': 'LK',
    'SDN': 'SD', 'SWE': 'SE', 'CHE': 'CH', 'SYR': 'SY', 'TWN': 'TW',
    'TJK': 'TJ', 'TZA': 'TZ', 'THA': 'TH', 'TLS': 'TL', 'TGO': 'TG',
    'TUN': 'TN', 'TUR': 'TR', 'TKM': 'TM', 'UGA': 'UG', 'UKR': 'UA',
    'ARE': 'AE', 'GBR': 'GB', 'USA': 'US', 'URY': 'UY', 'UZB': 'UZ',
    'VEN': 'VE', 'VNM': 'VN', 'YEM': 'YE', 'ZMB': 'ZM', 'ZWE': 'ZW',
}


def _iso3_to_iso2(iso3: str) -> str:
    """Convertit ISO 3166-1 alpha-3 en alpha-2."""
    return _ISO3_TO_ISO2.get(iso3.upper(), iso3[:2].upper())


# Mapping noms de pays courants (ACLED/sanctions) vers ISO2
_COUNTRY_NAME_TO_ISO2 = {
    'afghanistan': 'AF', 'albania': 'AL', 'algeria': 'DZ', 'angola': 'AO',
    'argentina': 'AR', 'armenia': 'AM', 'australia': 'AU', 'austria': 'AT',
    'azerbaijan': 'AZ', 'bahrain': 'BH', 'bangladesh': 'BD', 'belarus': 'BY',
    'belgium': 'BE', 'benin': 'BJ', 'bolivia': 'BO', 'bosnia and herzegovina': 'BA',
    'brazil': 'BR', 'bulgaria': 'BG', 'burkina faso': 'BF', 'burundi': 'BI',
    'cambodia': 'KH', 'cameroon': 'CM', 'canada': 'CA',
    'central african republic': 'CF', 'chad': 'TD', 'chile': 'CL',
    'china': 'CN', 'colombia': 'CO', 'congo': 'CG', 'costa rica': 'CR',
    'croatia': 'HR', 'cuba': 'CU', 'cyprus': 'CY', 'czech republic': 'CZ',
    'democratic republic of congo': 'CD', 'drc': 'CD', 'denmark': 'DK',
    'djibouti': 'DJ', 'dominican republic': 'DO', 'ecuador': 'EC',
    'egypt': 'EG', 'el salvador': 'SV', 'eritrea': 'ER', 'estonia': 'EE',
    'ethiopia': 'ET', 'finland': 'FI', 'france': 'FR', 'gabon': 'GA',
    'gambia': 'GM', 'georgia': 'GE', 'germany': 'DE', 'ghana': 'GH',
    'greece': 'GR', 'guatemala': 'GT', 'guinea': 'GN', 'haiti': 'HT',
    'honduras': 'HN', 'hong kong': 'HK', 'hungary': 'HU', 'iceland': 'IS',
    'india': 'IN', 'indonesia': 'ID', 'iran': 'IR', 'iraq': 'IQ',
    'ireland': 'IE', 'israel': 'IL', 'italy': 'IT', 'ivory coast': 'CI',
    "cote d'ivoire": 'CI', 'jamaica': 'JM', 'japan': 'JP', 'jordan': 'JO',
    'kazakhstan': 'KZ', 'kenya': 'KE', 'kuwait': 'KW', 'kyrgyzstan': 'KG',
    'lebanon': 'LB', 'libya': 'LY', 'lithuania': 'LT', 'luxembourg': 'LU',
    'madagascar': 'MG', 'malawi': 'MW', 'malaysia': 'MY', 'mali': 'ML',
    'mexico': 'MX', 'moldova': 'MD', 'mongolia': 'MN', 'morocco': 'MA',
    'mozambique': 'MZ', 'myanmar': 'MM', 'namibia': 'NA', 'nepal': 'NP',
    'netherlands': 'NL', 'new zealand': 'NZ', 'nicaragua': 'NI',
    'niger': 'NE', 'nigeria': 'NG', 'north korea': 'KP', 'norway': 'NO',
    'oman': 'OM', 'pakistan': 'PK', 'palestine': 'PS', 'panama': 'PA',
    'paraguay': 'PY', 'peru': 'PE', 'philippines': 'PH', 'poland': 'PL',
    'portugal': 'PT', 'qatar': 'QA', 'romania': 'RO', 'russia': 'RU',
    'rwanda': 'RW', 'saudi arabia': 'SA', 'senegal': 'SN', 'serbia': 'RS',
    'singapore': 'SG', 'slovakia': 'SK', 'slovenia': 'SI', 'somalia': 'SO',
    'south africa': 'ZA', 'south korea': 'KR', 'south sudan': 'SS',
    'spain': 'ES', 'sri lanka': 'LK', 'sudan': 'SD', 'sweden': 'SE',
    'switzerland': 'CH', 'syria': 'SY', 'taiwan': 'TW', 'tajikistan': 'TJ',
    'tanzania': 'TZ', 'thailand': 'TH', 'togo': 'TG', 'tunisia': 'TN',
    'turkey': 'TR', 'turkmenistan': 'TM', 'uganda': 'UG', 'ukraine': 'UA',
    'united arab emirates': 'AE', 'uae': 'AE', 'united kingdom': 'GB',
    'uk': 'GB', 'united states': 'US', 'usa': 'US', 'uruguay': 'UY',
    'uzbekistan': 'UZ', 'venezuela': 'VE', 'vietnam': 'VN', 'yemen': 'YE',
    'zambia': 'ZM', 'zimbabwe': 'ZW',
}


def _country_name_to_iso2(name: str) -> str:
    """Convertit un nom de pays en ISO 3166-1 alpha-2."""
    if not name:
        return ''
    if len(name) == 2:
        return name.upper()
    if len(name) == 3:
        return _iso3_to_iso2(name)
    return _COUNTRY_NAME_TO_ISO2.get(name.lower().strip(), '')
