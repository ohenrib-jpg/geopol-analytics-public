"""
Taches Celery pour l'ingestion de donnees energetiques.
- fetch_owid_energy : telecharge le CSV OWID (~15MB), stocke par pays dans Redis
- compute_energy_security_index : calcule l'ESI pour G7+Russie
- fetch_odre_national : donnees temps reel reseau electrique France (ODRE eco2mix)
"""

import json
import logging
import time
from datetime import datetime
from functools import wraps
from Flask.celery_app import celery_app
from Flask.utils.redis_cache import redis_set, redis_get, redis_conn

logger = logging.getLogger(__name__)

_OWID_WEEKLY_TTL = 8 * 86400     # téléchargement hebdomadaire (lundi) + un jour de marge si un lundi échoue


# ============================================================================
# HELPER — verrou dedup Redis
# ============================================================================

def _task_dedup(lock_ttl=300):
    """Skip la tache si une instance identique est deja en cours."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            lock_key = f"celery:lock:{fn.__name__}"
            _redis = None
            acquired = True
            try:
                _redis = redis_conn()
                if _redis:
                    acquired = _redis.set(lock_key, '1', nx=True, ex=lock_ttl)
                    if not acquired:
                        logger.debug("[DEDUP] Skip %s — deja en cours", fn.__name__)
                        return {'success': True, 'skipped': True, 'reason': 'dedup'}
            except Exception:
                _redis = None
                acquired = True

            try:
                return fn(*args, **kwargs)
            finally:
                if _redis and acquired:
                    try:
                        _redis.delete(lock_key)
                    except Exception:
                        pass
        return wrapper
    return decorator


# ============================================================================
# TACHE 1 — Fetch OWID Energy CSV
# ============================================================================

@celery_app.task(name='geopol.energy.fetch_owid',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def fetch_owid_energy():
    """Telecharge le CSV OWID Energy, parse et stocke dans Redis.

    Redis keys:
    - energy:owid:{ISO3} → historique complet (TTL 7j)
    - energy:owid:g7ru   → profils latest G7+RU (TTL 8 j : la tâche est hebdomadaire)
    - energy:owid:_index  → liste ISO codes + timestamp (TTL 7j)
    """
    try:
        from Flask.modules.economic.connectors.owid_energy import (
            OWIDEnergyConnector, G7RU_CODES, ISO3_TO_ISO2
        )

        connector = OWIDEnergyConnector(timeout=120)

        # 1. Telecharger et parser le CSV complet
        all_data = connector.fetch_all()
        if not all_data:
            logger.error("[ENERGY] OWID CSV vide ou echec")
            return {'success': False, 'error': 'CSV vide'}

        country_count = len(all_data)
        logger.info("[ENERGY] CSV parse: %d pays", country_count)

        _redis = redis_conn()
        if not _redis:
            logger.error("[ENERGY] Redis indisponible")
            return {'success': False, 'error': 'Redis down'}

        # 2. Stocker par pays (G7+RU en priorite, puis les 40 principaux)
        stored = 0
        ttl_full = 604800  # 7 jours

        # G7+RU toujours stockes
        priority_codes = set(G7RU_CODES)

        # Ajouter les 40 pays les plus gros (par primary_energy_consumption)
        top_countries = []
        for iso3, rows in all_data.items():
            if rows:
                latest = max(rows, key=lambda r: r.get('year', 0))
                pec = latest.get('primary_energy_consumption', 0) or 0
                top_countries.append((iso3, pec))
        top_countries.sort(key=lambda x: x[1], reverse=True)
        for iso3, _ in top_countries[:40]:
            priority_codes.add(iso3)

        for iso3 in priority_codes:
            if iso3 not in all_data:
                continue
            rows = all_data[iso3]
            # Stocker les 30 dernieres annees pour economiser la memoire Redis
            rows_sorted = sorted(rows, key=lambda r: r.get('year', 0))
            recent = [r for r in rows_sorted if r.get('year', 0) >= 1990]
            if not recent:
                recent = rows_sorted[-10:]  # au moins les 10 dernieres

            key = f"energy:owid:{iso3}"
            redis_set(key, recent, ttl_full)
            stored += 1

        # 3. Calculer et stocker les profils G7+RU
        # TTL 8 j : fetch_owid ne tourne que le lundi ; avec 25 h, compute_esi (quotidien) ne trouvait plus les
        # profils du mardi au dimanche et l'ESI n'existait qu'un jour sur sept (constat du serveur, 17/10/2026).
        # Les profils sont annuels et portent leur millésime ('year').
        g7ru_profiles = connector.extract_g7ru_profiles(all_data)
        redis_set('energy:owid:g7ru', g7ru_profiles, _OWID_WEEKLY_TTL)

        # 4. Index
        index_data = {
            'iso_codes': list(priority_codes),
            'country_count': country_count,
            'stored_count': stored,
            'updated_at': datetime.utcnow().isoformat(),
        }
        redis_set('energy:owid:_index', index_data, ttl_full)

        # 5. Stocker all_data temporairement pour le calcul ESI YoY
        # (seulement G7+RU pour le YoY, pas tout le CSV)
        g7ru_full = {}
        for iso3 in G7RU_CODES:
            if iso3 in all_data:
                rows = all_data[iso3]
                recent = sorted(rows, key=lambda r: r.get('year', 0))
                g7ru_full[iso3] = recent[-5:]  # 5 dernieres annees suffisent pour YoY
        redis_set('energy:owid:g7ru_full', g7ru_full, _OWID_WEEKLY_TTL)

        logger.info("[ENERGY] OWID stocke: %d pays, G7+RU=%d profils",
                    stored, len(g7ru_profiles))

        return {
            'success': True,
            'countries_stored': stored,
            'g7ru_profiles': len(g7ru_profiles),
            'total_countries_csv': country_count,
        }

    except Exception as e:
        logger.exception("[ENERGY] fetch_owid echec: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# TACHE 2 — Calcul ESI (Energy Security Index)
# ============================================================================

@celery_app.task(name='geopol.energy.compute_esi',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=120)
def compute_energy_security_index():
    """Calcule l'ESI pour les pays G7+Russie depuis les donnees OWID en cache.

    Redis keys:
    - energy:esi:all     → scores ESI par pays (TTL 25h)
    - energy:esi:history → historique journalier (TTL 30j)
    """
    try:
        from Flask.modules.economic.energy_security_index import compute_esi_all

        # 1. Lire les profils G7+RU
        g7ru_profiles = redis_get('energy:owid:g7ru')
        if not g7ru_profiles or not isinstance(g7ru_profiles, dict):
            logger.warning("[ESI] Pas de profils G7+RU en cache — fetch_owid requis")
            return {'success': False, 'error': 'energy:owid:g7ru absent'}

        # 2. Lire les donnees completes pour YoY
        g7ru_full = redis_get('energy:owid:g7ru_full')
        all_data = {}
        if g7ru_full and isinstance(g7ru_full, dict):
            all_data = g7ru_full

        # 2b. Injecter prix énergie FRED temps réel dans les profils
        fred_energy = redis_get('flux:macro:fred:energy')
        if fred_energy and isinstance(fred_energy, dict) and fred_energy.get('success'):
            fe_data = fred_energy.get('data', {})
            fred_prices = {}
            wti = fe_data.get('DCOILWTICO', {}).get('latest_value')
            if wti is not None:
                fred_prices['wti'] = float(wti)
            brent = fe_data.get('DCOILBRENTEU', {}).get('latest_value')
            if brent is not None:
                fred_prices['brent'] = float(brent)
            gas = fe_data.get('DHHNGSP', {}).get('latest_value')
            if gas is not None:
                fred_prices['henry_hub'] = float(gas)
            if fred_prices:
                for iso in g7ru_profiles:
                    g7ru_profiles[iso]['_fred_energy_prices'] = fred_prices
                logger.info("[ESI] FRED energy prices injected: %s", fred_prices)

        # 3. Calculer ESI
        esi_results = compute_esi_all(g7ru_profiles, all_data=all_data)

        if not esi_results:
            logger.error("[ESI] Aucun resultat calcule")
            return {'success': False, 'error': 'Aucun ESI calcule'}

        # 3b. Enrichir FR avec signal carbone ODRE temps reel
        if 'FR' in esi_results:
            odre_carbon = redis_get('energy:odre:carbon_trend')
            if odre_carbon and isinstance(odre_carbon, list) and len(odre_carbon) >= 2:
                latest_co2 = odre_carbon[-1].get('avg_co2', 0)
                prev_co2 = odre_carbon[-2].get('avg_co2', 0)
                if prev_co2 > 0:
                    delta_pct = ((latest_co2 - prev_co2) / prev_co2) * 100
                    if abs(delta_pct) > 10:
                        signal = {
                            'type': 'carbon_realtime',
                            'severity': 'high' if delta_pct > 20 else 'medium',
                            'label': f"CO2 {'hausse' if delta_pct > 0 else 'baisse'} {abs(delta_pct):.0f}%",
                            'detail': f"Intensite carbone France: {latest_co2:.0f} gCO2/kWh (ODRE temps reel)",
                            'source': 'ODRE',
                        }
                        esi_results['FR'].setdefault('signals', []).append(signal)

        # 4. Stocker les scores
        redis_set('energy:esi:all', esi_results, 90000)  # TTL 25h

        # 5. Mettre a jour l'historique
        _update_esi_history(esi_results)

        scores_summary = {iso: r['score'] for iso, r in esi_results.items()}
        logger.info("[ESI] Scores: %s", scores_summary)

        return {
            'success': True,
            'countries': len(esi_results),
            'scores': scores_summary,
        }

    except Exception as e:
        logger.exception("[ESI] compute_esi echec: %s", e)
        return {'success': False, 'error': str(e)}


def _update_esi_history(esi_results: dict):
    """Ajoute une entree a l'historique ESI (cap 90 jours)."""
    try:
        history = redis_get('energy:esi:history') or []
        if not isinstance(history, list):
            history = []

        today = datetime.utcnow().strftime('%Y-%m-%d')

        # Eviter doublons pour la meme date
        history = [h for h in history if h.get('date') != today]

        entry = {
            'date': today,
            'scores': {iso: r['score'] for iso, r in esi_results.items()},
            'levels': {iso: r['level'] for iso, r in esi_results.items()},
        }
        history.append(entry)

        # Garder les 90 derniers jours
        history = history[-90:]

        redis_set('energy:esi:history', history, 2592000)  # TTL 30j
    except Exception as e:
        logger.warning("[ESI] Echec mise a jour historique: %s", e)


# ============================================================================
# TACHE 3 — Fetch ODRE eco2mix national (France temps reel)
# ============================================================================

@celery_app.task(name='geopol.energy.fetch_odre_national',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=120)
def fetch_odre_national():
    """Telecharge les 48 dernieres heures d'eco2mix national.

    Redis keys:
    - energy:odre:latest       → 48h de records bruts (TTL 3h)
    - energy:odre:mix          → mix electrique courant (TTL 24h)
    - energy:odre:carbon_trend → tendance CO2 quotidienne (TTL 24h)
    - energy:odre:forecast     → precision previsions (TTL 24h)
    - energy:odre:balance      → balance import/export (TTL 24h)
    - energy:odre:_meta        → metadata (TTL 3h)
    """
    try:
        from Flask.modules.economic.connectors.odre_energy import ODREEnergyConnector

        connector = ODREEnergyConnector(timeout=30)
        records = connector.fetch_latest_national(hours=48)

        if not records:
            logger.warning("[ODRE] Aucun record recupere")
            return {'success': False, 'error': 'ODRE vide ou indisponible'}

        # Stocker les records bruts (timeline)
        timeline = connector.compute_consumption_timeline(records)
        redis_set('energy:odre:latest', timeline, 10800)  # TTL 3h

        # Mix electrique courant
        mix = connector.compute_current_mix(records)
        if mix:
            redis_set('energy:odre:mix', mix, 86400)  # TTL 24h

        # Tendance carbone
        carbon = connector.compute_carbon_trend(records)
        if carbon:
            redis_set('energy:odre:carbon_trend', carbon, 86400)

        # Precision previsions
        forecast = connector.compute_forecast_accuracy(records)
        if forecast:
            redis_set('energy:odre:forecast', forecast, 86400)

        # Balance import/export
        balance = connector.compute_import_export_balance(records)
        if balance:
            redis_set('energy:odre:balance', balance, 86400)

        # Metadata
        meta = {
            'updated_at': datetime.utcnow().isoformat(),
            'record_count': len(records),
            'latest_timestamp': records[-1].get('date_heure', '') if records else '',
        }
        redis_set('energy:odre:_meta', meta, 10800)

        # Signal OMEGA — intensite carbone France
        if carbon and len(carbon) >= 2:
            latest_co2 = carbon[-1].get('avg_co2', 0)
            prev_co2 = carbon[-2].get('avg_co2', 0)
            delta = ((latest_co2 - prev_co2) / prev_co2 * 100) if prev_co2 else 0
            omega_signal = {
                'domain': 'energy',
                'type': 'carbon_intensity_france',
                'value': latest_co2,
                'delta_pct': round(delta, 1),
                'severity': 'high' if abs(delta) > 15 else 'low',
                'timestamp': datetime.utcnow().isoformat(),
            }
            redis_set('omega:signal:energy_france_co2', omega_signal, 10800)

        logger.info("[ODRE] Stocke: %d records, mix=%s, carbon=%d jours",
                    len(records),
                    f"{mix['total_production_mw']}MW" if mix else 'N/A',
                    len(carbon))

        return {
            'success': True,
            'records': len(records),
            'mix': bool(mix),
            'carbon_days': len(carbon),
        }

    except Exception as e:
        logger.exception("[ODRE] fetch_odre_national echec: %s", e)
        return {'success': False, 'error': str(e)}


# ============================================================================
# TACHE 4 — Fetch Eurostat Energy Balance (UE)
# ============================================================================

# Pays UE + EU27 agrege
EU_ENERGY_COUNTRIES = [
    'FR', 'DE', 'IT', 'ES', 'PL', 'NL', 'BE', 'SE', 'AT',
    'CZ', 'RO', 'FI', 'PT', 'DK', 'BG', 'EU27_2020',
]

# Composantes de la balance energetique
ENERGY_BALANCE_ITEMS = {
    'PPRD':  'production',
    'IMP':   'imports',
    'EXP':   'exports',
    'FC_E':  'consumption',
    'GEP':   'gross_elec_production',
}

# Produits energetiques (codes Eurostat reels)
ENERGY_PRODUCTS = {
    'TOTAL': 'total',
    'N900H': 'nuclear',
    'RA000': 'renewables',
    'G3000': 'natural_gas',
    'C0000X0350-0370': 'coal',
    'O4000XBIO': 'oil',
}

EUROSTAT_BASE_URL = 'https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data'


@celery_app.task(name='geopol.energy.fetch_eurostat_energy',
                 soft_time_limit=540, time_limit=600)
@_task_dedup(lock_ttl=300)
def fetch_eurostat_energy():
    """Recupere la balance energetique UE depuis Eurostat nrg_bal_c.

    Redis keys:
    - energy:eurostat:balance     → balance par pays et produit (TTL 48h)
    - energy:eurostat:eu_mix      → mix UE agrege (TTL 48h)
    - energy:eurostat:_meta       → metadata (TTL 48h)
    """
    import requests

    try:
        session = requests.Session()
        session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (energy-research)',
            'Accept': 'application/json',
        })

        # Construire les params — geo multi-valeur
        params = {
            'format': 'JSON',
            'lang': 'EN',
            'lastTimePeriod': 3,
            'unit': 'GWH',
        }
        # Ajouter les geo en parametres multiples
        geo_str = '&'.join(f'geo={g}' for g in EU_ENERGY_COUNTRIES)
        nrg_str = '&'.join(f'nrg_bal={b}' for b in ENERGY_BALANCE_ITEMS)
        siec_str = '&'.join(f'siec={s}' for s in ENERGY_PRODUCTS)

        url = f"{EUROSTAT_BASE_URL}/nrg_bal_c?{geo_str}&{nrg_str}&{siec_str}"

        resp = session.get(url, params=params, timeout=60)
        if resp.status_code == 429:
            logger.warning("[EUROSTAT:NRG] Rate limit 429")
            return {'success': False, 'error': 'rate_limit'}
        resp.raise_for_status()
        raw = resp.json()

        # Parser le JSON-stat 2.0
        balance = _parse_eurostat_energy(raw)
        if not balance:
            logger.warning("[EUROSTAT:NRG] Parsing vide")
            return {'success': False, 'error': 'parsing_vide'}

        # Stocker la balance complete
        redis_set('energy:eurostat:balance', balance, 172800)  # TTL 48h

        # Calculer le mix UE agrege (production par source)
        eu_mix = _compute_eu_mix(balance)
        if eu_mix:
            redis_set('energy:eurostat:eu_mix', eu_mix, 172800)

        meta = {
            'updated_at': datetime.utcnow().isoformat(),
            'countries': len([c for c in balance if c != 'EU27_2020']),
            'years': list(set(
                y for cdata in balance.values()
                for y in cdata.get('years', [])
            )),
            'source': 'Eurostat nrg_bal_c',
        }
        redis_set('energy:eurostat:_meta', meta, 172800)

        logger.info("[EUROSTAT:NRG] Balance stockee: %d pays, mix UE=%s",
                    len(balance), 'OK' if eu_mix else 'N/A')

        return {
            'success': True,
            'countries': len(balance),
            'has_eu_mix': bool(eu_mix),
        }

    except Exception as e:
        logger.exception("[EUROSTAT:NRG] fetch_eurostat_energy echec: %s", e)
        return {'success': False, 'error': str(e)}


def _parse_eurostat_energy(raw: dict) -> dict:
    """Parse le JSON-stat 2.0 Eurostat en structure exploitable.

    Returns:
        {ISO: {years: [...], balance: {year: {product: {component: GWh}}}}}
    """
    values = raw.get('value', {})
    dims = raw.get('dimension', {})
    sizes = raw.get('size', [])
    dim_ids = raw.get('id', [])

    if not values or not dims or not dim_ids:
        return {}

    # Construire les mappings index → label pour chaque dimension
    dim_categories = {}
    dim_sizes = {}
    for i, dim_id in enumerate(dim_ids):
        cats = dims.get(dim_id, {}).get('category', {}).get('index', {})
        dim_categories[dim_id] = {v: k for k, v in cats.items()}  # idx → code
        dim_sizes[dim_id] = sizes[i] if i < len(sizes) else 1

    # Calculer les strides pour mapper l'index plat aux indices dimensionnels
    strides = []
    stride = 1
    for i in range(len(dim_ids) - 1, -1, -1):
        strides.insert(0, stride)
        stride *= dim_sizes.get(dim_ids[i], 1)

    result = {}
    for flat_idx_str, value in values.items():
        flat_idx = int(flat_idx_str)

        # Decomposer l'index plat en indices par dimension
        indices = {}
        remaining = flat_idx
        for i, dim_id in enumerate(dim_ids):
            idx = remaining // strides[i]
            remaining %= strides[i]
            indices[dim_id] = dim_categories.get(dim_id, {}).get(idx, str(idx))

        geo = indices.get('geo', '')
        time_period = indices.get('time', '')
        nrg_bal = indices.get('nrg_bal', '')
        siec = indices.get('siec', '')

        if not geo or not time_period:
            continue

        # Convertir les codes en labels lisibles
        bal_label = ENERGY_BALANCE_ITEMS.get(nrg_bal, nrg_bal)
        prod_label = ENERGY_PRODUCTS.get(siec, siec)

        if geo not in result:
            result[geo] = {'years': [], 'balance': {}}

        if time_period not in result[geo]['years']:
            result[geo]['years'].append(time_period)

        result[geo]['balance'].setdefault(time_period, {})
        result[geo]['balance'][time_period].setdefault(prod_label, {})
        result[geo]['balance'][time_period][prod_label][bal_label] = round(value, 1)

    # Trier les annees
    for geo in result:
        result[geo]['years'] = sorted(result[geo]['years'])

    return result


def _compute_eu_mix(balance: dict) -> dict:
    """Calcule le mix electrique UE agrege (derniere annee).

    Utilise GEP (gross electricity production) pour le mix electrique,
    plus pertinent que PPRD (production primaire d'energie).

    Returns:
        {source: pct, ..., total_gwh, year}
    """
    # Utiliser EU27 si disponible
    eu_data = balance.get('EU27_2020', {})
    if not eu_data or not eu_data.get('years'):
        return {}

    latest_year = eu_data['years'][-1]
    year_data = eu_data['balance'].get(latest_year, {})

    # Production electrique brute par source
    total_data = year_data.get('total', {})
    total_gep = total_data.get('gross_elec_production', 0)

    if not total_gep or total_gep <= 0:
        return {}

    mix = {}
    for siec_code, prod_label in ENERGY_PRODUCTS.items():
        if prod_label == 'total':
            continue
        source_data = year_data.get(prod_label, {})
        gep = source_data.get('gross_elec_production', 0)
        if gep and gep > 0:
            mix[prod_label] = round(gep / total_gep * 100, 1)
        else:
            mix[prod_label] = 0

    mix['total_gwh'] = round(total_gep)
    mix['year'] = latest_year

    return mix


# ============================================================================
# TACHE 5 — Fetch ODRE Stockage Gaz + Regional + Biomethane
# ============================================================================

@celery_app.task(name='geopol.energy.fetch_odre_extended',
                 soft_time_limit=240, time_limit=300)
@_task_dedup(lock_ttl=300)
def fetch_odre_extended():
    """Recupere les datasets ODRE complementaires (gaz, regional, biomethane).

    Redis keys:
    - energy:odre:gas_storage  → stockage gaz Storengy+Terega (TTL 6h)
    - energy:odre:regional     → mix regional eco2mix (TTL 3h)
    - energy:odre:biomethane   → capacites biomethane (TTL 48h)
    """
    from Flask.modules.economic.connectors.odre_energy import ODREEnergyConnector

    try:
        connector = ODREEnergyConnector(timeout=30)
        results = {}

        # 1. Stockage gaz (90 jours)
        gas = connector.fetch_gas_storage(days=90)
        if gas:
            redis_set('energy:odre:gas_storage', gas, 21600)  # TTL 6h
            results['gas_days'] = len(gas.get('history', []))
            results['gas_fill'] = gas.get('fill_rate_pct')
        else:
            results['gas_days'] = 0

        time.sleep(0.5)  # rate limit ODRE

        # 2. Mix regional (dernieres 4h)
        regional = connector.fetch_regional_mix(hours=4)
        if regional:
            redis_set('energy:odre:regional', regional, 10800)  # TTL 3h
            results['regions'] = len(regional.get('regions', []))
        else:
            results['regions'] = 0

        time.sleep(0.5)

        # 3. Biomethane (trimestriel — refresh lent)
        bio = connector.fetch_biomethane_capacity()
        if bio:
            redis_set('energy:odre:biomethane', bio, 172800)  # TTL 48h
            results['bio_trimestres'] = len(bio.get('history', []))
        else:
            results['bio_trimestres'] = 0

        # Signal OMEGA : securite energetique gaz
        if gas and gas.get('fill_rate_pct') is not None:
            fill = gas['fill_rate_pct']
            trend = gas.get('trend', 'stable')
            severity = 'normal'
            if fill < 30:
                severity = 'critical'
            elif fill < 50:
                severity = 'warning'
            elif fill > 85:
                severity = 'comfortable'

            omega_signal = {
                'type': 'gas_storage_france',
                'fill_rate_pct': fill,
                'trend': trend,
                'severity': severity,
                'total_gwh': gas['current']['total_gwh'],
                'operators': gas.get('operators', []),
                'timestamp': datetime.utcnow().isoformat(),
            }
            redis_set('omega:signal:gas_storage_france', omega_signal, 21600)

        logger.info("[ODRE:EXT] gas=%d jours, regional=%d, bio=%d trim",
                    results.get('gas_days', 0),
                    results.get('regions', 0),
                    results.get('bio_trimestres', 0))

        results['success'] = True
        return results

    except Exception as e:
        logger.exception("[ODRE:EXT] fetch_odre_extended echec: %s", e)
        return {'success': False, 'error': str(e)}
