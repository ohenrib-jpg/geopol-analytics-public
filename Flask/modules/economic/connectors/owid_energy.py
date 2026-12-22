"""
OWID Energy Connector — Our World in Data
Telecharge le CSV mondial (~200 pays, 129 colonnes, donnees annuelles depuis ~1900).
Source gratuite, pas de cle API.
https://github.com/owid/energy-data
"""

import os
import csv
import io
import logging
import requests
from datetime import datetime
from typing import Dict, List, Optional, Any

logger = logging.getLogger(__name__)

CSV_URL = 'https://owid-public.owid.io/data/energy/owid-energy-data.csv'

# Pays G7 + Russie
G7RU_CODES = ['FRA', 'USA', 'JPN', 'DEU', 'GBR', 'ITA', 'CAN', 'RUS']

# Mapping ISO3 → ISO2 (pour compatibilite avec le reste de GEOPOL)
ISO3_TO_ISO2 = {
    'FRA': 'FR', 'USA': 'US', 'JPN': 'JP', 'DEU': 'DE',
    'GBR': 'GB', 'ITA': 'IT', 'CAN': 'CA', 'RUS': 'RU',
    'CHN': 'CN', 'IND': 'IN', 'BRA': 'BR', 'AUS': 'AU',
    'SAU': 'SA', 'ZAF': 'ZA', 'MEX': 'MX', 'KOR': 'KR',
    'IDN': 'ID', 'TUR': 'TR', 'ARG': 'AR', 'NOR': 'NO',
    'SWE': 'SE', 'POL': 'PL', 'ESP': 'ES', 'NLD': 'NL',
    'BEL': 'BE', 'CHE': 'CH', 'AUT': 'AT', 'PRT': 'PT',
    'IRN': 'IR', 'IRQ': 'IQ', 'ARE': 'AE', 'NGA': 'NG',
    'EGY': 'EG', 'ISR': 'IL', 'UKR': 'UA', 'KAZ': 'KZ',
    'QAT': 'QA', 'KWT': 'KW', 'VEN': 'VE', 'COL': 'CO',
    'THA': 'TH', 'MYS': 'MY', 'VNM': 'VN', 'PHL': 'PH',
    'TWN': 'TW', 'SGP': 'SG', 'CHL': 'CL',
}

# Champs essentiels pour le profil energetique
PROFILE_FIELDS = [
    'electricity_generation',
    'fossil_electricity', 'nuclear_electricity', 'renewables_electricity',
    'coal_electricity', 'gas_electricity', 'oil_electricity',
    'hydro_electricity', 'solar_electricity', 'wind_electricity',
    'biofuel_electricity', 'other_renewable_electricity',
    'fossil_share_elec', 'nuclear_share_elec', 'renewables_share_elec',
    'coal_share_elec', 'gas_share_elec', 'oil_share_elec',
    'hydro_share_elec', 'solar_share_elec', 'wind_share_elec',
    'fossil_share_energy', 'renewables_share_energy',
    'low_carbon_share_energy', 'low_carbon_share_elec',
    'primary_energy_consumption', 'energy_per_capita', 'energy_per_gdp',
    'carbon_intensity_elec',
    'net_elec_imports', 'net_elec_imports_share_demand',
    'electricity_demand', 'electricity_demand_per_capita',
    'coal_consumption', 'gas_consumption', 'oil_consumption',
    'nuclear_consumption', 'hydro_consumption',
    'solar_consumption', 'wind_consumption',
    'renewables_consumption', 'fossil_fuel_consumption',
    'population', 'gdp',
]


class OWIDEnergyConnector:
    """Connecteur OWID Energy — telecharge et parse le CSV mondial."""

    def __init__(self, timeout: int = 60):
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0 (energy-research)'
        })

    def fetch_all(self) -> Dict[str, List[Dict]]:
        """Telecharge le CSV complet et retourne {iso3: [rows par annee]}.

        Filtre les agregats (OWID_*, iso_code vide).
        Chaque row est un dict avec toutes les colonnes.
        """
        logger.info("[OWID] Telechargement CSV depuis %s", CSV_URL)
        try:
            resp = self._session.get(CSV_URL, timeout=self.timeout)
            resp.raise_for_status()
        except requests.RequestException as e:
            logger.error("[OWID] Echec telechargement: %s", e)
            raise

        content = resp.text
        reader = csv.DictReader(io.StringIO(content))
        data = {}
        row_count = 0

        for row in reader:
            iso = row.get('iso_code', '').strip()
            if not iso or iso.startswith('OWID_'):
                continue

            year_str = row.get('year', '')
            if not year_str:
                continue

            cleaned = self._clean_row(row)
            data.setdefault(iso, []).append(cleaned)
            row_count += 1

        logger.info("[OWID] Parse termine: %d pays, %d lignes",
                    len(data), row_count)
        return data

    def get_country_latest(self, all_data: Dict[str, List[Dict]],
                           iso3: str) -> Optional[Dict]:
        """Retourne la ligne la plus recente pour un pays."""
        rows = all_data.get(iso3, [])
        if not rows:
            return None
        return max(rows, key=lambda r: r.get('year', 0))

    def get_country_history(self, all_data: Dict[str, List[Dict]],
                            iso3: str,
                            start_year: int = None,
                            end_year: int = None) -> List[Dict]:
        """Retourne l'historique filtre par annees."""
        rows = all_data.get(iso3, [])
        if start_year:
            rows = [r for r in rows if r.get('year', 0) >= start_year]
        if end_year:
            rows = [r for r in rows if r.get('year', 9999) <= end_year]
        return sorted(rows, key=lambda r: r.get('year', 0))

    def extract_g7ru_profiles(self, all_data: Dict[str, List[Dict]]) -> Dict[str, Dict]:
        """Extrait les profils les plus recents pour G7+Russie.

        Retourne {ISO2: profile} (ex: {'FR': {...}, 'US': {...}}).
        """
        profiles = {}
        for iso3 in G7RU_CODES:
            latest = self.get_country_latest(all_data, iso3)
            if latest:
                iso2 = ISO3_TO_ISO2.get(iso3, iso3[:2])
                profile = self.compute_energy_profile(latest)
                profile['iso3'] = iso3
                profile['iso2'] = iso2
                profile['country'] = latest.get('country', iso3)
                profile['year'] = latest.get('year')
                profiles[iso2] = profile

        logger.info("[OWID] Profils G7+RU: %d pays extraits", len(profiles))
        return profiles

    def compute_energy_profile(self, row: Dict) -> Dict:
        """Extrait les champs essentiels d'une ligne OWID pour l'ESI."""
        profile = {}
        for field in PROFILE_FIELDS:
            val = row.get(field)
            if val is not None:
                profile[field] = val
        return profile

    def compute_elec_mix(self, row: Dict) -> Dict[str, float]:
        """Calcule le mix electrique en % pour pie chart."""
        sources = {
            'nuclear': row.get('nuclear_share_elec', 0),
            'coal': row.get('coal_share_elec', 0),
            'gas': row.get('gas_share_elec', 0),
            'oil': row.get('oil_share_elec', 0),
            'hydro': row.get('hydro_share_elec', 0),
            'solar': row.get('solar_share_elec', 0),
            'wind': row.get('wind_share_elec', 0),
            'biofuel': row.get('biofuel_share_elec', 0),
            'other_renewable': row.get('other_renewables_share_elec', 0),
        }
        return {k: round(v, 2) for k, v in sources.items() if v > 0}

    def get_yoy_delta(self, all_data: Dict[str, List[Dict]],
                      iso3: str, field: str) -> Optional[float]:
        """Calcule le delta year-over-year pour un champ donne."""
        rows = sorted(all_data.get(iso3, []),
                      key=lambda r: r.get('year', 0))
        if len(rows) < 2:
            return None
        latest = rows[-1]
        previous = rows[-2]
        val_now = latest.get(field)
        val_prev = previous.get(field)
        if val_now is not None and val_prev is not None:
            return round(val_now - val_prev, 3)
        return None

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _clean_row(row: Dict) -> Dict:
        """Convertit les valeurs numeriques, garde les cles utiles."""
        cleaned = {
            'country': row.get('country', ''),
            'iso_code': row.get('iso_code', ''),
        }
        year_str = row.get('year', '')
        try:
            cleaned['year'] = int(year_str)
        except (ValueError, TypeError):
            cleaned['year'] = 0

        for key, val in row.items():
            if key in ('country', 'iso_code', 'year'):
                continue
            if val is None or val == '':
                continue
            try:
                cleaned[key] = float(val)
            except (ValueError, TypeError):
                cleaned[key] = val

        return cleaned
