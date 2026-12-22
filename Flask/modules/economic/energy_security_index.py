"""
Energy Security Index (ESI) — Indice composite de securite energetique.
Score 0-100 par pays (plus haut = plus vulnerable).
6 composantes ponderees, 5 niveaux, detection de signaux.
Modele identique au LSI (logistics_stress_index.py).
"""

import logging
from typing import Dict, List, Optional, Any
from datetime import datetime

logger = logging.getLogger(__name__)

# Ponderations des 6 composantes
W_IMPORT_DEP = 0.25       # Dependance aux imports electriques
W_FOSSIL_CONC = 0.20      # Concentration fossile dans le mix
W_DIVERSIFICATION = 0.15  # Diversification des sources (HHI inverse)
W_CARBON_INTENSITY = 0.15 # Intensite carbone de l'electricite
W_ENERGY_INTENSITY = 0.15 # Intensite energetique par unite de PIB
W_RENEW_TRAJECTORY = 0.10 # Trajectoire renouvelable (YoY)

# Niveaux ESI
ESI_LEVELS = [
    (20, 'SECURE',     'Securise',  '#22c55e'),
    (40, 'STABLE',     'Stable',    '#4aa3ff'),
    (60, 'EXPOSED',    'Expose',    '#eab308'),
    (80, 'VULNERABLE', 'Vulnerable', '#f97316'),
    (100, 'CRITICAL',  'Critique',  '#ef4444'),
]

# Moyenne OCDE approximative pour normalisation (kWh/$)
OECD_AVG_ENERGY_PER_GDP = 1.2


def classify_level(score: float) -> Dict[str, str]:
    """Retourne le niveau ESI pour un score donne."""
    for threshold, code, label, color in ESI_LEVELS:
        if score <= threshold:
            return {'code': code, 'label': label, 'color': color}
    return {'code': 'CRITICAL', 'label': 'Critique', 'color': '#ef4444'}


def compute_esi(profile: Dict, yoy_renewables: Optional[float] = None) -> Dict[str, Any]:
    """Calcule l'ESI pour un profil pays OWID.

    Args:
        profile: dict avec les champs OWID (fossil_share_energy, etc.)
        yoy_renewables: delta year-over-year de renewables_share_energy

    Returns:
        {score, level, level_label, color, components: {name: {score, weight, raw}}, signals, confidence}
    """
    components = {}
    active_count = 0

    # 1. Dependance imports
    net_imports = profile.get('net_elec_imports')
    elec_gen = profile.get('electricity_generation')
    import_score = 50.0  # defaut neutre
    if net_imports is not None and elec_gen and elec_gen > 0:
        ratio = abs(net_imports) / elec_gen * 100
        import_score = min(100.0, ratio * 2.5)  # 40% imports → score 100
        active_count += 1
    components['import_dependency'] = {
        'score': round(import_score, 1),
        'weight': W_IMPORT_DEP,
        'raw': round(net_imports, 2) if net_imports is not None else None,
        'label': 'Dependance imports',
    }

    # 2. Concentration fossile
    fossil_share = profile.get('fossil_share_energy')
    fossil_score = 50.0
    if fossil_share is not None:
        fossil_score = min(100.0, fossil_share * 1.25)  # 80% fossile → score 100
        active_count += 1
    components['fossil_concentration'] = {
        'score': round(fossil_score, 1),
        'weight': W_FOSSIL_CONC,
        'raw': round(fossil_share, 2) if fossil_share is not None else None,
        'label': 'Concentration fossile',
    }

    # 3. Diversification (HHI inverse)
    shares = []
    for src in ['coal_share_elec', 'gas_share_elec', 'oil_share_elec',
                'nuclear_share_elec', 'hydro_share_elec',
                'solar_share_elec', 'wind_share_elec']:
        val = profile.get(src)
        if val is not None and val > 0:
            shares.append(val / 100.0)

    hhi_score = 50.0
    hhi_raw = None
    if shares:
        hhi = sum(s ** 2 for s in shares)
        hhi_raw = round(hhi, 4)
        # HHI va de 1/N (parfaitement diversifie) a 1.0 (monopole)
        # Normaliser : (HHI - 1/7) / (1 - 1/7) * 100
        hhi_min = 1.0 / 7.0  # ~0.143
        hhi_norm = (hhi - hhi_min) / (1.0 - hhi_min) if hhi > hhi_min else 0
        hhi_score = min(100.0, max(0.0, hhi_norm * 100))
        active_count += 1
    components['diversification'] = {
        'score': round(hhi_score, 1),
        'weight': W_DIVERSIFICATION,
        'raw': hhi_raw,
        'label': 'Concentration sources (HHI)',
    }

    # 4. Intensite carbone
    carbon = profile.get('carbon_intensity_elec')
    carbon_score = 50.0
    if carbon is not None:
        carbon_score = min(100.0, carbon / 8.0)  # 800 gCO2/kWh → score 100
        active_count += 1
    components['carbon_intensity'] = {
        'score': round(carbon_score, 1),
        'weight': W_CARBON_INTENSITY,
        'raw': round(carbon, 1) if carbon is not None else None,
        'label': 'Intensite carbone (gCO2/kWh)',
    }

    # 5. Intensite energetique / PIB
    energy_gdp = profile.get('energy_per_gdp')
    intensity_score = 50.0
    if energy_gdp is not None and energy_gdp > 0:
        # Ratio vs moyenne OCDE — au-dessus = inefficace = risque
        ratio = energy_gdp / OECD_AVG_ENERGY_PER_GDP
        intensity_score = min(100.0, max(0.0, (ratio - 0.5) * 66.7))
        # ratio 0.5 → 0, ratio 1.0 → 33, ratio 2.0 → 100
        active_count += 1
    components['energy_intensity'] = {
        'score': round(intensity_score, 1),
        'weight': W_ENERGY_INTENSITY,
        'raw': round(energy_gdp, 3) if energy_gdp is not None else None,
        'label': 'Intensite energie/PIB',
    }

    # 6. Trajectoire renouvelable
    renew_score = 50.0  # neutre par defaut
    if yoy_renewables is not None:
        if yoy_renewables > 0:
            # Croissance → bonus (score bas = bon)
            renew_score = max(0.0, 50.0 - yoy_renewables * 15)
        else:
            # Stagnation/recul → penalite
            renew_score = min(100.0, 50.0 + abs(yoy_renewables) * 20)
        active_count += 1
    components['renewable_trajectory'] = {
        'score': round(renew_score, 1),
        'weight': W_RENEW_TRAJECTORY,
        'raw': round(yoy_renewables, 3) if yoy_renewables is not None else None,
        'label': 'Trajectoire renouvelable (YoY)',
    }

    # Score composite (FN-06 : exclut composantes sans donnees au lieu de biaiser a 50)
    _esi_parts = [
        (import_score if net_imports is not None and elec_gen else None, W_IMPORT_DEP),
        (fossil_score if fossil_share is not None else None, W_FOSSIL_CONC),
        (hhi_score if shares else None, W_DIVERSIFICATION),
        (carbon_score if carbon is not None else None, W_CARBON_INTENSITY),
        (intensity_score if energy_gdp is not None and energy_gdp > 0 else None, W_ENERGY_INTENSITY),
        (renew_score if yoy_renewables is not None else None, W_RENEW_TRAJECTORY),
    ]
    _esi_sum = sum(s * w for s, w in _esi_parts if s is not None)
    _esi_w = sum(w for s, w in _esi_parts if s is not None)
    total_score = round(min(100.0, max(0.0, _esi_sum / _esi_w if _esi_w > 0 else 50.0)), 1)

    confidence = round(active_count / 6 * 100, 0)
    level_info = classify_level(total_score)

    # Detection de signaux
    signals = _detect_signals(profile, components, yoy_renewables)

    return {
        'score': total_score,
        'level': level_info['code'],
        'level_label': level_info['label'],
        'color': level_info['color'],
        'components': components,
        'signals': signals,
        'confidence': confidence,
        'data_year': profile.get('year'),
        'computed_at': datetime.utcnow().isoformat(),
    }


def _detect_signals(profile: Dict, components: Dict,
                    yoy_renewables: Optional[float]) -> List[Dict]:
    """Detecte les signaux d'alerte energetique."""
    signals = []

    fossil = profile.get('fossil_share_energy')
    if fossil is not None and fossil > 70:
        signals.append({
            'type': 'FOSSIL_DOMINANT',
            'label': 'Dominance fossile',
            'detail': f'Part fossile: {fossil:.1f}%',
            'severity': 'high' if fossil > 85 else 'medium',
        })

    net_imp = profile.get('net_elec_imports')
    elec_gen = profile.get('electricity_generation')
    if net_imp is not None and elec_gen and elec_gen > 0:
        imp_ratio = abs(net_imp) / elec_gen * 100
        if imp_ratio > 30 and net_imp > 0:
            signals.append({
                'type': 'IMPORT_DEPENDENT',
                'label': 'Dependance imports',
                'detail': f'Imports nets: {imp_ratio:.1f}% de la production',
                'severity': 'high' if imp_ratio > 50 else 'medium',
            })

    carbon = profile.get('carbon_intensity_elec')
    if carbon is not None and carbon > 500:
        signals.append({
            'type': 'CARBON_INTENSIVE',
            'label': 'Intensite carbone elevee',
            'detail': f'{carbon:.0f} gCO2/kWh',
            'severity': 'high' if carbon > 700 else 'medium',
        })

    hhi_data = components.get('diversification', {})
    hhi_raw = hhi_data.get('raw')
    if hhi_raw is not None and hhi_raw > 0.40:
        signals.append({
            'type': 'LOW_DIVERSIFICATION',
            'label': 'Faible diversification',
            'detail': f'HHI: {hhi_raw:.3f}',
            'severity': 'high' if hhi_raw > 0.55 else 'medium',
        })

    if yoy_renewables is not None and yoy_renewables < 0:
        signals.append({
            'type': 'RENEWABLE_STALL',
            'label': 'Recul renouvelable',
            'detail': f'Delta: {yoy_renewables:+.2f}pp',
            'severity': 'medium',
        })

    energy_gdp = profile.get('energy_per_gdp')
    if energy_gdp is not None and energy_gdp > 2.5:
        signals.append({
            'type': 'HIGH_ENERGY_INTENSITY',
            'label': 'Forte intensite energetique',
            'detail': f'{energy_gdp:.2f} kWh/$',
            'severity': 'high' if energy_gdp > 4.0 else 'medium',
        })

    nuclear = profile.get('nuclear_share_elec')
    if nuclear is not None and nuclear > 60:
        signals.append({
            'type': 'NUCLEAR_CONCENTRATION',
            'label': 'Concentration nucleaire',
            'detail': f'Part nucleaire: {nuclear:.1f}%',
            'severity': 'low',
        })

    # Signaux prix temps réel (FRED energy prices injectés par Celery)
    fred_prices = profile.get('_fred_energy_prices', {})
    wti = fred_prices.get('wti')
    if wti is not None:
        if wti > 100:
            signals.append({
                'type': 'OIL_PRICE_STRESS',
                'label': 'Prix pétrole élevé',
                'detail': f'WTI: ${wti:.2f}/bbl (>$100)',
                'severity': 'high',
            })
        elif wti > 85:
            signals.append({
                'type': 'OIL_PRICE_ELEVATED',
                'label': 'Prix pétrole en hausse',
                'detail': f'WTI: ${wti:.2f}/bbl (>$85)',
                'severity': 'medium',
            })
        elif wti < 50:
            signals.append({
                'type': 'OIL_PRICE_RECESSION',
                'label': 'Prix pétrole récessif',
                'detail': f'WTI: ${wti:.2f}/bbl (<$50)',
                'severity': 'medium',
            })

    gas = fred_prices.get('henry_hub')
    if gas is not None and gas > 6.0:
        signals.append({
            'type': 'GAS_PRICE_STRESS',
            'label': 'Prix gaz élevé',
            'detail': f'Henry Hub: ${gas:.2f}/MMBtu (>$6)',
            'severity': 'high' if gas > 9.0 else 'medium',
        })

    return signals


def compute_esi_all(g7ru_profiles: Dict[str, Dict],
                    all_data: Dict = None) -> Dict[str, Dict]:
    """Calcule l'ESI pour tous les pays G7+RU.

    Args:
        g7ru_profiles: {ISO2: profile} tel que retourne par extract_g7ru_profiles()
        all_data: donnees completes OWID pour calculer le YoY

    Returns:
        {ISO2: {score, level, components, signals, ...}}
    """
    from .connectors.owid_energy import G7RU_CODES, ISO3_TO_ISO2

    results = {}
    for iso2, profile in g7ru_profiles.items():
        # Calculer YoY renewables si all_data disponible
        yoy_renew = None
        if all_data:
            iso3 = profile.get('iso3')
            if iso3:
                from .connectors.owid_energy import OWIDEnergyConnector
                connector = OWIDEnergyConnector()
                yoy_renew = connector.get_yoy_delta(
                    all_data, iso3, 'renewables_share_energy'
                )

        esi = compute_esi(profile, yoy_renewables=yoy_renew)
        esi['country'] = profile.get('country', iso2)
        esi['iso2'] = iso2

        # Injecter les shares individuelles pour le graphe mix energetique JS
        for share_key in ('nuclear_share_elec', 'coal_share_elec', 'gas_share_elec',
                          'oil_share_elec', 'hydro_share_elec', 'solar_share_elec',
                          'wind_share_elec', 'fossil_share_energy',
                          'renewables_share_energy'):
            val = profile.get(share_key)
            if val is not None:
                esi[share_key] = round(val, 2)

        results[iso2] = esi

    # Trier par score decroissant
    sorted_codes = sorted(results, key=lambda c: results[c]['score'], reverse=True)
    logger.info("[ESI] Scores G7+RU: %s",
                ', '.join(f"{c}={results[c]['score']}" for c in sorted_codes))

    return results
