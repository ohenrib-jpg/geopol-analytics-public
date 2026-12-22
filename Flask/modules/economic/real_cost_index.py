"""
Indice du Coût Réel (ICR) — Real Cost Index

Mesure l'inflation réelle subie par les ménages vs l'IPC/CPI officiel.
7 composantes pondérées par budget réel des ménages.
Multi-pays dès la conception (France pilote, OCDE extensible).

Formule : ICR = Σ (component_index × weight)
Divergence = ICR - CPI officiel (en points d'indice base 100)
Coefficient d'Engel = part alimentation dans le panier (indicateur de stress)

Toutes les composantes sont des glissements annuels exprimés en base 100
(103,2 = +3,2 % sur un an), comme l'IPC/IHPC officiel auquel l'ICR est comparé :
  - sous-indices IHPC / CPI : 100 + glissement sur 12 mois ;
  - FAO : 100 + glissement annuel de l'indice composite (pas son niveau base 2014-2016) ;
  - carburant et panier Open Prices : 100 + glissement calculé sur l'historique des
    relevés conservé par la tâche (rien tant qu'un relevé d'il y a un an manque).
Une composante sans donnée vaut None et son poids est redistribué : aucune valeur
n'est inventée.
"""

import logging
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

# Historique des prix observés (carburant, panier) : fenêtre acceptée autour de J-365
YOY_MIN_DAYS = 335
YOY_MAX_DAYS = 395
PRICE_HISTORY_DAYS = 400
# En dessous, l'écart à l'IPC n'est pas interprété (trop peu de composantes)
MIN_COMPONENTS_FOR_DIVERGENCE = 4


def _as_date(value) -> Optional[date]:
    try:
        return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def record_price(history: List[Dict], value: Optional[float], today: date) -> List[Dict]:
    """Ajoute (ou remplace) le relevé du jour et purge au-delà de PRICE_HISTORY_DAYS."""
    kept = [h for h in history or [] if isinstance(h, dict)
            and _as_date(h.get('date')) is not None
            and _as_date(h.get('date')) != today
            and (today - _as_date(h.get('date'))).days <= PRICE_HISTORY_DAYS]
    if value is not None and value > 0:
        kept.append({'date': today.isoformat(), 'value': round(float(value), 4)})
    return sorted(kept, key=lambda h: h['date'])


def yoy_index(history: List[Dict], current: Optional[float], today: date) -> Optional[float]:
    """100 + glissement annuel (%) entre `current` et le relevé le plus proche de
    J-365 (entre J-395 et J-335). None si aucun relevé ne convient."""
    if current is None or current <= 0:
        return None
    best = None
    for h in history or []:
        d = _as_date(h.get('date')) if isinstance(h, dict) else None
        if d is None or not h.get('value'):
            continue
        age = (today - d).days
        if YOY_MIN_DAYS <= age <= YOY_MAX_DAYS:
            if best is None or abs(age - 365) < abs(best[0] - 365):
                best = (age, float(h['value']))
    if best is None or best[1] <= 0:
        return None
    return round(100 + (current / best[1] - 1) * 100, 1)


# ── Eurostat IHPC (FR, DE) ─────────────────────────────────────────────────────────────────────────────────────────
# Depuis février 2026, prc_hicp_midx (COICOP 1999) est gelé à décembre 2025 ; le jeu courant est prc_hicp_minr
# (ECOICOP version 2) : dimension `coicop18`, ensemble `TOTAL`. Il publie directement le taux de variation annuel
# (RCH_A). Plusieurs catégories se demandent en répétant le paramètre : `coicop=A+B` ne renvoyait aucune catégorie
# (vérifié sur l'API le 17/10/2026). Les composantes de l'ICR sont des moyennes des sous-indices pondérées par les poids
# officiels de l'IPCH (household_budget.COMPONENT_SUBINDICES, décisions du 17/10/2026) : logement sans l'énergie,
# santé avec la complémentaire santé, numérique = services de communication.
EUROSTAT_API = 'https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data'
HICP_DATASET = 'prc_hicp_minr'


def hicp_codes() -> Tuple[str, ...]:
    from .household_budget import COMPONENT_SUBINDICES
    return ('TOTAL',) + tuple(sorted({c for codes in COMPONENT_SUBINDICES.values() for c in codes}))


def eurostat_hicp_url(country: str) -> str:
    """Requête du taux annuel IHPC des trois derniers mois publiés, une catégorie par paramètre. Le dernier mois est
    souvent l'estimation rapide (total seul, sous-indices publiés vers le milieu du mois suivant) : il faut le mois
    complet d'avant (constat du 07/11/2026)."""
    params = [('format', 'JSON'), ('lang', 'EN'), ('unit', 'RCH_A'), ('geo', country), ('lastTimePeriod', '3')]
    params += [('coicop18', code) for code in hicp_codes()]
    return f'{EUROSTAT_API}/{HICP_DATASET}?{urlencode(params)}'


def parse_hicp_rates(js: Dict, country: str) -> Tuple[Dict[str, float], Optional[str]]:
    """{sous-indice: taux annuel} du dernier mois complet, et ce mois ; ({}, None) sans donnée. Un taux de 0,0 % est
    une mesure, gardée comme telle. Mois complet : celui qui porte des sous-indices ; l'estimation rapide d'un mois
    (total seul) ne remplace jamais le mois complet d'avant, sauf s'il n'y en a aucun dans la réponse."""
    ids = js.get('id') or []
    if 'coicop18' not in ids or 'time' not in ids:
        return {}, None
    i_cat, i_time = ids.index('coicop18'), ids.index('time')
    cells = jsonstat_values(js, {'geo': country, 'unit': 'RCH_A'})
    complete = {key[i_time] for key in cells if key[i_cat] != 'TOTAL'}
    month = max(complete or {key[i_time] for key in cells}, default=None)
    rates = {key[i_cat]: rate for key, rate in cells.items() if key[i_time] == month}
    return rates, (month if rates else None)


def parse_hicp_annual(js: Dict, country: str) -> Tuple[Dict[str, float], Optional[str]]:
    """{composante ICR : 100 + taux annuel pondéré, 'CP00' : ensemble} et le mois ; ({}, None) sans donnée."""
    from .household_budget import aggregate_components
    rates, month = parse_hicp_rates(js, country)
    out, _detail = aggregate_components(rates, country)
    if rates.get('TOTAL') is not None:
        out['CP00'] = round(100 + rates['TOTAL'], 1)
    return out, (month if out else None)


def recent_period(period, today: date, max_days: int = 100) -> bool:
    """Une période « AAAA-MM » ou « AAAA-MM-JJ » date-t-elle de moins de `max_days` jours ? Non si illisible."""
    text = str(period or '').strip()
    for fmt, size in (('%Y-%m-%d', 10), ('%Y-%m', 7)):
        try:
            start = datetime.strptime(text[:size], fmt).date()
        except ValueError:
            continue
        return 0 <= (today - start).days <= max_days
    return False


def jsonstat_values(js: Dict, wanted: Dict[str, str]) -> Dict[Tuple, float]:
    """Décode un jeu JSON-stat (API Eurostat) : {(valeur dim1, ...): valeur}, pour
    toutes les dimensions, avec un filtre optionnel {dimension: catégorie}.
    L'index « plat » se calcule à partir de `id` et `size` : supposer que seules
    deux dimensions varient mélangeait les unités (indices de bases différentes)."""
    ids, sizes = js.get('id') or [], js.get('size') or []
    dims = js.get('dimension') or {}
    if len(ids) != len(sizes):
        return {}
    labels = []
    for dim_id in ids:
        index = (dims.get(dim_id) or {}).get('category', {}).get('index', {})
        if isinstance(index, list):
            index = {code: pos for pos, code in enumerate(index)}
        labels.append({pos: code for code, pos in index.items()})
    out = {}
    for flat, value in (js.get('value') or {}).items():
        try:
            rest = int(flat)
        except (TypeError, ValueError):
            continue
        coords = []
        for size in reversed(sizes):
            coords.append(rest % size)
            rest //= size
        coords.reverse()
        key = tuple(labels[i].get(pos) for i, pos in enumerate(coords))
        if any(wanted.get(dim_id) not in (None, key[i]) for i, dim_id in enumerate(ids)):
            continue
        if value is not None:
            out[key] = float(value)
    return out

# ═══════════════════════════════════════════════════════════════════════════
# NIVEAUX ICR
# ═══════════════════════════════════════════════════════════════════════════

ICR_LEVELS = {
    'STABLE':   {'code': 1, 'max': 103, 'label': 'Stable',   'color': '#22c55e'},
    'TENSION':  {'code': 2, 'max': 107, 'label': 'Tension',   'color': '#eab308'},
    'STRESS':   {'code': 3, 'max': 112, 'label': 'Stress',    'color': '#f97316'},
    'CRITIQUE': {'code': 4, 'max': 999, 'label': 'Critique',  'color': '#ef4444'},
}
ICR_UNAVAILABLE = {'code': 0, 'max': None, 'label': 'Non disponible', 'color': '#94a3b8'}

# ═══════════════════════════════════════════════════════════════════════════
# PROFILS PAR PAYS
# ═══════════════════════════════════════════════════════════════════════════

COUNTRY_PROFILES = {
    'FR': {'label': 'France', 'currency': 'EUR', 'cpi_source': 'eurostat'},
    'DE': {'label': 'Allemagne', 'currency': 'EUR', 'cpi_source': 'eurostat'},
    'US': {'label': 'États-Unis', 'currency': 'USD', 'cpi_source': 'fred'},
}


# ═══════════════════════════════════════════════════════════════════════════
# PROFILS DE MÉNAGES — Phase 8
# ═══════════════════════════════════════════════════════════════════════════
# Pondérations calibrées sur INSEE enquête Budget de Famille 2022
# et Eurostat Household Budget Survey (HBS)

HOUSEHOLD_PROFILES = {
    'global': {
        'label': 'Ménage moyen',
        'label_en': 'Average household',
        'weights': {
            'housing': 0.30, 'food': 0.20, 'energy': 0.12,
            'transport': 0.12, 'health': 0.08, 'digital': 0.08, 'misc': 0.10,
        },
    },
    'solo': {
        'label': 'Personne seule',
        'label_en': 'Single person',
        'weights': {
            'housing': 0.35, 'food': 0.15, 'energy': 0.10,
            'transport': 0.10, 'health': 0.06, 'digital': 0.12, 'misc': 0.12,
        },
    },
    'solo_kids': {
        'label': 'Monoparental',
        'label_en': 'Single parent',
        'weights': {
            'housing': 0.28, 'food': 0.22, 'energy': 0.10,
            'transport': 0.10, 'health': 0.12, 'digital': 0.06, 'misc': 0.12,
        },
    },
    'couple': {
        'label': 'Couple sans enfant',
        'label_en': 'Couple, no children',
        'weights': {
            'housing': 0.25, 'food': 0.15, 'energy': 0.10,
            'transport': 0.20, 'health': 0.06, 'digital': 0.10, 'misc': 0.14,
        },
    },
    'couple_kids': {
        'label': 'Couple avec enfants',
        'label_en': 'Couple with children',
        'weights': {
            'housing': 0.28, 'food': 0.25, 'energy': 0.10,
            'transport': 0.12, 'health': 0.10, 'digital': 0.05, 'misc': 0.10,
        },
    },
}

# Validation des poids
for _pk, _pcfg in HOUSEHOLD_PROFILES.items():
    assert abs(sum(_pcfg['weights'].values()) - 1.0) < 0.001, \
        f"HOUSEHOLD_PROFILES['{_pk}'] weights sum={sum(_pcfg['weights'].values())}, expected 1.0"


def profile_weights(country: str, profile: str = 'global') -> Tuple[Dict[str, float], str]:
    """(poids des composantes, source) d'un profil de ménage pour un pays."""
    from .household_budget import profile_weights as survey_weights
    found = survey_weights(country, profile)
    if found:
        weights, provenance = found
        return weights, f"{provenance['source']}, ménage {provenance['household_type']}"
    cfg = HOUSEHOLD_PROFILES.get(profile) or HOUSEHOLD_PROFILES['global']
    return dict(cfg['weights']), "choix de l'auteur du projet (pas d'enquête de budget branchée pour ce pays)"

COMPONENT_LABELS = {
    'housing': 'Logement', 'food': 'Alimentation',
    'energy': 'Énergie', 'transport': 'Transport',
    'health': 'Santé', 'digital': 'Numérique',
    'misc': 'Divers',
}


class RealCostIndex:
    """Indice du Coût Réel — 7 composantes pondérées par le budget des ménages du pays (profile_weights)."""

    def detect(self, data: Dict, country: str = 'FR') -> Dict:
        """Calcule l'ICR pour un pays.

        Args:
            data: dict avec les clés suivantes :
                - open_prices: résultat de OpenPricesConnector.get_basket_prices()
                - fuel_prices: résultat de CarburantsGouvConnector.get_fuel_prices()
                - fao_index: résultat de FAOFoodIndexConnector.get_food_price_index()
                - eurostat_hicp: dict {category: index_value} depuis Eurostat
                - official_cpi: float — IPC officiel du pays (base 100)
            country: code ISO 2 lettres

        Returns:
            dict avec ICR complet (score, composantes, divergence, signaux)
        """
        profile = COUNTRY_PROFILES.get(country, COUNTRY_PROFILES['FR'])
        components = {}
        signals = []

        # ── Calcul de chaque composante ──────────────────────────────
        housing_idx, housing_sig = self._score_housing(data, country)
        components['housing'] = housing_idx
        signals.extend(housing_sig)

        food_idx, food_sig = self._score_food(data, country)
        components['food'] = food_idx
        signals.extend(food_sig)

        energy_idx, energy_sig = self._score_energy(data, country, profile)
        components['energy'] = energy_idx
        signals.extend(energy_sig)

        transport_idx, transport_sig = self._score_transport(data, country, profile)
        components['transport'] = transport_idx
        signals.extend(transport_sig)

        health_idx, health_sig = self._score_health(data)
        components['health'] = health_idx
        signals.extend(health_sig)

        digital_idx, digital_sig = self._score_digital(data)
        components['digital'] = digital_idx
        signals.extend(digital_sig)

        misc_idx, misc_sig = self._score_misc(data)
        components['misc'] = misc_idx
        signals.extend(misc_sig)

        # ── ICR composite pondéré (FN-07 : ignore composantes None) ──
        weights, weights_source = profile_weights(country, 'global')
        _icr_parts = [(components[key], weights[key]) for key in COMPONENT_LABELS]
        _icr_sum = sum(s * w for s, w in _icr_parts if s is not None)
        _icr_w = sum(w for s, w in _icr_parts if s is not None)
        _icr_active = sum(1 for s, _ in _icr_parts if s is not None)
        # Aucune composante mesurée : indice absent (avant : 100,0 « Stable », lu comme une mesure par le Trade-Bot)
        icr_index = round(_icr_sum / _icr_w, 1) if _icr_w > 0 else None

        # ── Divergence vs CPI officiel ───────────────────────────────
        official_cpi = data.get('official_cpi')
        divergence, divergence_pct = self._divergence(icr_index, official_cpi, _icr_active)

        if divergence is None:
            pass
        elif divergence > 5:
            signals.append({
                'type': 'ICR_DIVERGENCE_HIGH',
                'severity': 'high',
                'detail': f'Divergence ICR/IPC: {divergence:+.1f} pts ({divergence_pct:+.1f}%)',
            })
        elif divergence > 3:
            signals.append({
                'type': 'ICR_DIVERGENCE_MODERATE',
                'severity': 'medium',
                'detail': f'Divergence ICR/IPC: {divergence:+.1f} pts',
            })

        # ── Coefficient d'Engel ──────────────────────────────────────
        # Part de l'alimentation dans le budget réel
        if components['food'] is not None and icr_index > 0:
            engel = round(weights['food'] * components['food'] / icr_index, 3)
        else:
            engel = None

        if engel is None:
            pass
        elif engel > 0.25:
            signals.append({
                'type': 'ENGEL_CRITICAL',
                'severity': 'high',
                'detail': f'Coefficient Engel {engel:.2f} — stress alimentaire élevé',
            })
        elif engel > 0.20:
            signals.append({
                'type': 'ENGEL_WARNING',
                'severity': 'medium',
                'detail': f'Coefficient Engel {engel:.2f} — tension alimentaire',
            })

        # ── Classification ───────────────────────────────────────────
        level, level_info = self._classify(icr_index)

        # ── Confidence : part des composantes alimentées par des données ──
        confidence = round(_icr_active / len(components) * 100)

        # ── Composantes détaillées pour l'affichage ──────────────────
        labels = {
            'housing': 'Logement', 'food': 'Alimentation',
            'energy': 'Énergie', 'transport': 'Transport',
            'health': 'Santé', 'digital': 'Numérique',
            'misc': 'Divers',
        }
        components_detail = {}
        for key, idx_val in components.items():
            if idx_val is None:
                components_detail[key] = {'index': None, 'weight': weights[key], 'label': labels[key],
                                          'trend': None, 'contrib': None}
                continue
            trend = 'up' if idx_val > 102 else ('down' if idx_val < 98 else 'stable')
            contrib = round(weights[key] * (idx_val - 100), 2)
            components_detail[key] = {
                'index': idx_val,
                'weight': weights[key],
                'label': labels[key],
                'trend': trend,
                'contrib': contrib,
            }

        return {
            'success': True,
            'country': country,
            'country_label': profile['label'],
            'icr_index': icr_index,
            'official_cpi': official_cpi,
            'divergence': divergence,
            'divergence_pct': divergence_pct,
            'engel_coefficient': engel,
            'level': level,
            'level_label': level_info['label'],
            'level_color': level_info['color'],
            'confidence': confidence,
            'components_available': _icr_active,
            'components': components_detail,
            'weights': weights,
            'weights_source': weights_source,
            'sources': data.get('sources', {}),
            'signals': signals[:12],
            'computed_at': datetime.utcnow().isoformat(),
        }

    @staticmethod
    def _divergence(icr_index: float, official_cpi: Optional[float], n_components: int):
        """(divergence en points, divergence en %) ou (None, None) si l'IPC officiel
        manque ou si trop peu de composantes sont mesurées pour comparer."""
        if official_cpi is None or official_cpi <= 0 or n_components < MIN_COMPONENTS_FOR_DIVERGENCE:
            return None, None
        divergence = round(icr_index - official_cpi, 1)
        return divergence, round(divergence / official_cpi * 100, 1)

    # ═══════════════════════════════════════════════════════════════════
    # SCORING PAR COMPOSANTE
    # ═══════════════════════════════════════════════════════════════════

    def _score_housing(self, data: Dict, country: str) -> Tuple[float, List]:
        """Logement : IPCH loyers, entretien, eau et services (sans l'énergie, composante à part)."""
        signals = []
        hicp = data.get('eurostat_hicp', {})

        housing_hicp = hicp.get('housing')
        if housing_hicp and isinstance(housing_hicp, (int, float)):
            idx = round(float(housing_hicp), 1)
            if idx > 110:
                signals.append({
                    'type': 'HOUSING_SURGE',
                    'severity': 'high',
                    'detail': f'Logement HICP: {idx} (+{idx - 100:.1f}%)',
                })
            return idx, signals

        return None, signals  # FN-07 : pas de fallback 100.0

    def _score_food(self, data: Dict, country: str) -> Tuple[float, List]:
        """Alimentation : Open Prices panier + FAO sub-indices."""
        signals = []
        idx_values = []

        # Open Prices — glissement annuel du panier observé (calculé par la tâche
        # sur l'historique des relevés, catégorie par catégorie)
        basket_yoy = data.get('basket_yoy')
        if isinstance(basket_yoy, (int, float)):
            idx_values.append(round(float(basket_yoy), 1))

        # FAO Food Price Index — glissement annuel (le niveau, base 2014-2016 = 100,
        # n'est pas comparable à un glissement annuel)
        fao = data.get('fao_index', {})
        if fao.get('success'):
            yoy = (fao.get('yoy_changes') or {}).get('composite')
            if isinstance(yoy, (int, float)):
                idx_values.append(round(100 + float(yoy), 1))
                if yoy > 10:
                    signals.append({
                        'type': 'FAO_FOOD_SURGE',
                        'severity': 'high',
                        'detail': f'FAO Food Index +{yoy:.1f}% sur 1 an',
                    })

        # Eurostat HICP alimentation (fallback)
        hicp = data.get('eurostat_hicp', {})
        food_hicp = hicp.get('CP01') or hicp.get('food')
        if food_hicp and isinstance(food_hicp, (int, float)):
            idx_values.append(round(float(food_hicp), 1))

        if idx_values:
            avg_idx = round(sum(idx_values) / len(idx_values), 1)
            return avg_idx, signals

        return None, signals  # FN-07 : pas de fallback 100.0

    def _score_energy(self, data: Dict, country: str,
                       profile: Dict) -> Tuple[float, List]:
        """Énergie : carburants + ODRE/Eurostat."""
        signals = []
        idx_values = []

        # Carburant : glissement annuel du prix moyen observé
        fuel_idx = data.get('fuel_yoy')
        if isinstance(fuel_idx, (int, float)):
            idx_values.append(round(float(fuel_idx), 1))
            if fuel_idx > 120:
                signals.append({
                    'type': 'FUEL_SURGE',
                    'severity': 'high',
                    'detail': f'Carburant +{fuel_idx - 100:.0f}% sur un an',
                })

        # Eurostat HICP énergie (CP045)
        hicp = data.get('eurostat_hicp', {})
        energy_hicp = hicp.get('energy')
        if energy_hicp and isinstance(energy_hicp, (int, float)):
            idx_values.append(round(float(energy_hicp), 1))

        if idx_values:
            return round(sum(idx_values) / len(idx_values), 1), signals

        return None, signals  # FN-07 : pas de fallback 100.0

    def _score_transport(self, data: Dict, country: str,
                          profile: Dict) -> Tuple[float, List]:
        """Transport : carburants + Eurostat HICP CP07."""
        signals = []
        idx_values = []

        # Réutiliser le glissement du carburant (composante transport = ~60% carburant)
        fuel_idx = data.get('fuel_yoy')
        if isinstance(fuel_idx, (int, float)):
            idx_values.append(round(float(fuel_idx), 1))

        # Eurostat HICP transport
        hicp = data.get('eurostat_hicp', {})
        transport_hicp = hicp.get('CP07') or hicp.get('transport')
        if transport_hicp and isinstance(transport_hicp, (int, float)):
            idx_values.append(round(float(transport_hicp), 1))

        if idx_values:
            return round(sum(idx_values) / len(idx_values), 1), signals

        return None, signals  # FN-07 : pas de fallback 100.0

    def _score_health(self, data: Dict) -> Tuple[float, List]:
        """Santé : IPCH soins (CP06) et complémentaire santé (CP1212), pondérés par l'IPCH."""
        hicp = data.get('eurostat_hicp', {})
        health = hicp.get('health')
        if health and isinstance(health, (int, float)):
            return round(float(health), 1), []
        return None, []  # FN-07 : pas de fallback 100.0

    def _score_digital(self, data: Dict) -> Tuple[float, List]:
        """Numérique / abonnements : IPCH services de communication (CP083) ; États-Unis : série FRED du pont."""
        hicp = data.get('eurostat_hicp', {})
        comm = hicp.get('digital') or hicp.get('communication')
        if comm and isinstance(comm, (int, float)):
            return round(float(comm), 1), []
        return None, []  # FN-07 : pas de fallback 100.0

    def _score_misc(self, data: Dict) -> Tuple[float, List]:
        """Divers : IPCH loisirs, autres assurances, services financiers, soins personnels et protection sociale."""
        hicp = data.get('eurostat_hicp', {})
        misc = hicp.get('misc')
        if misc and isinstance(misc, (int, float)):
            return round(float(misc), 1), []
        return None, []  # FN-07 : pas de fallback 100.0

    # ═══════════════════════════════════════════════════════════════════
    # CLASSIFICATION
    # ═══════════════════════════════════════════════════════════════════

    def _classify(self, icr_index: Optional[float]) -> Tuple[str, Dict]:
        if icr_index is None:
            return 'INDISPONIBLE', ICR_UNAVAILABLE
        for level, info in ICR_LEVELS.items():
            if icr_index <= info['max']:
                return level, info
        return 'CRITIQUE', ICR_LEVELS['CRITIQUE']

    # ═══════════════════════════════════════════════════════════════════
    # PHASE 8 — PROFILS & EFFORT
    # ═══════════════════════════════════════════════════════════════════

    def _aggregate(self, components: Dict[str, float], weights: Dict[str, float],
                   official_cpi: float, country: str) -> Dict:
        """Agrège les indices des composantes avec les poids d'un profil (composantes sans donnée : exclues).
        Les coefficients de prix par tranche de revenu (« price_tier », constantes sans source) sont supprimés
        (17/10/2026)."""
        profile = COUNTRY_PROFILES.get(country, COUNTRY_PROFILES['FR'])
        adjusted = {key: round(idx, 1) for key, idx in components.items() if idx is not None}

        # ICR composite : moyenne pondérée des composantes disponibles
        avail_w = sum(w for k, w in weights.items() if k in adjusted)
        icr_index = round(sum(w * adjusted[k] for k, w in weights.items() if k in adjusted) / avail_w, 1) \
            if avail_w > 0 else None

        # Divergence
        divergence, divergence_pct = self._divergence(
            icr_index, official_cpi, sum(1 for k in weights if k in adjusted))

        # Signaux
        signals = []
        if divergence is None:
            pass
        elif divergence > 5:
            signals.append({
                'type': 'ICR_DIVERGENCE_HIGH', 'severity': 'high',
                'detail': f'Divergence ICR/IPC: {divergence:+.1f} pts ({divergence_pct:+.1f}%)',
            })
        elif divergence > 3:
            signals.append({
                'type': 'ICR_DIVERGENCE_MODERATE', 'severity': 'medium',
                'detail': f'Divergence ICR/IPC: {divergence:+.1f} pts',
            })

        # Engel
        if 'food' in adjusted and icr_index > 0:
            engel = round(weights.get('food', 0) * adjusted['food'] / icr_index, 3)
        else:
            engel = None

        if engel is None:
            pass
        elif engel > 0.25:
            signals.append({
                'type': 'ENGEL_CRITICAL', 'severity': 'high',
                'detail': f'Coefficient Engel {engel:.2f} — stress alimentaire',
            })
        elif engel > 0.20:
            signals.append({
                'type': 'ENGEL_WARNING', 'severity': 'medium',
                'detail': f'Coefficient Engel {engel:.2f} — tension alimentaire',
            })

        # Signaux composantes
        for key, idx in adjusted.items():
            if key == 'housing' and idx > 110:
                signals.append({'type': 'HOUSING_SURGE', 'severity': 'high',
                                'detail': f'Logement: {idx} (+{idx - 100:.1f}%)'})
            elif key == 'food' and idx > 115:
                signals.append({'type': 'FOOD_SURGE', 'severity': 'high',
                                'detail': f'Alimentation: {idx} (+{idx - 100:.1f}%)'})
            elif key == 'energy' and idx > 120:
                signals.append({'type': 'ENERGY_SURGE', 'severity': 'high',
                                'detail': f'Énergie: {idx} (+{idx - 100:.1f}%)'})

        level, level_info = self._classify(icr_index)
        available = sum(1 for k in weights if k in adjusted)
        confidence = round(available / len(weights) * 100) if weights else 0

        components_detail = {}
        for key in weights:
            idx_val = adjusted.get(key)
            if idx_val is None:
                components_detail[key] = {'index': None, 'weight': weights[key],
                                          'label': COMPONENT_LABELS.get(key, key),
                                          'trend': None, 'contrib': None}
                continue
            trend = 'up' if idx_val > 102 else ('down' if idx_val < 98 else 'stable')
            contrib = round(weights[key] * (idx_val - 100), 2)
            components_detail[key] = {
                'index': idx_val,
                'weight': weights[key],
                'label': COMPONENT_LABELS.get(key, key),
                'trend': trend,
                'contrib': contrib,
            }

        return {
            'success': True,
            'country': country,
            'country_label': profile['label'],
            'icr_index': icr_index,
            'official_cpi': official_cpi,
            'divergence': divergence,
            'divergence_pct': divergence_pct,
            'engel_coefficient': engel,
            'level': level,
            'level_label': level_info['label'],
            'level_color': level_info['color'],
            'confidence': confidence,
            'components_available': available,
            'components': components_detail,
            'weights': weights,
            'signals': signals[:12],
            'computed_at': datetime.utcnow().isoformat(),
        }

    def detect_profile(self, components: Dict[str, float], profile_key: str,
                       country: str = 'FR', official_cpi: Optional[float] = None) -> Dict:
        """ICR d'un profil de ménage : mêmes composantes que detect(), poids du profil dans le pays."""
        if profile_key not in HOUSEHOLD_PROFILES:
            logger.warning("[ICR] Profil inconnu : %s, profil « global »", profile_key)
            profile_key = 'global'
        weights, source = profile_weights(country, profile_key)
        result = self._aggregate(components, weights, official_cpi, country)
        result['profile'] = profile_key
        result['profile_label'] = HOUSEHOLD_PROFILES[profile_key]['label']
        result['weights_source'] = source
        return result
