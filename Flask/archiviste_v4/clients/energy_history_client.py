# Flask/archiviste_v4/clients/energy_history_client.py
"""
Client Archiviste pour l'historique énergétique OWID.
Lit les clés Redis energy:owid:{ISO3} (données depuis ~1990)
et les transforme en articles exploitables par le moteur temporal-query.

Permet des requêtes comme :
  - "crise pétrolière 1973" → profils énergie pays pétroliers
  - "transition nucléaire France" → historique nucléaire FRA
  - "dépendance gaz Europe 2022" → profils gaz pays UE
"""

from typing import List, Dict, Any, Optional
import logging

from .base_client import BaseArchiveClient

logger = logging.getLogger(__name__)

# Mapping mots-clés → codes ISO3
KEYWORD_TO_COUNTRIES = {
    'france': ['FRA'], 'allemagne': ['DEU'], 'germany': ['DEU'],
    'états-unis': ['USA'], 'usa': ['USA'], 'united states': ['USA'],
    'russie': ['RUS'], 'russia': ['RUS'],
    'japon': ['JPN'], 'japan': ['JPN'],
    'royaume-uni': ['GBR'], 'uk': ['GBR'], 'united kingdom': ['GBR'],
    'italie': ['ITA'], 'italy': ['ITA'],
    'canada': ['CAN'],
    'chine': ['CHN'], 'china': ['CHN'],
    'inde': ['IND'], 'india': ['IND'],
    'brésil': ['BRA'], 'brazil': ['BRA'],
    'europe': ['FRA', 'DEU', 'GBR', 'ITA', 'ESP', 'POL', 'NLD', 'BEL', 'SWE', 'AUT'],
    'g7': ['FRA', 'USA', 'JPN', 'DEU', 'GBR', 'ITA', 'CAN'],
    'opep': ['SAU', 'IRQ', 'IRN', 'ARE', 'KWT', 'VEN', 'NGA', 'DZA', 'LBY'],
    'opec': ['SAU', 'IRQ', 'IRN', 'ARE', 'KWT', 'VEN', 'NGA', 'DZA', 'LBY'],
    'moyen-orient': ['SAU', 'IRQ', 'IRN', 'ARE', 'KWT', 'QAT'],
    'middle east': ['SAU', 'IRQ', 'IRN', 'ARE', 'KWT', 'QAT'],
}

# Mots-clés énergie → champs OWID à mettre en avant
ENERGY_KEYWORDS = {
    'nucléaire': 'nuclear_share_elec',
    'nuclear': 'nuclear_share_elec',
    'pétrole': 'oil_share_elec',
    'oil': 'oil_share_elec',
    'gaz': 'gas_share_elec',
    'gas': 'gas_share_elec',
    'charbon': 'coal_share_elec',
    'coal': 'coal_share_elec',
    'renouvelable': 'renewables_share_elec',
    'renewable': 'renewables_share_elec',
    'solaire': 'solar_share_elec',
    'solar': 'solar_share_elec',
    'éolien': 'wind_share_elec',
    'wind': 'wind_share_elec',
    'hydro': 'hydro_share_elec',
    'hydraulique': 'hydro_share_elec',
    'fossile': 'fossil_share_elec',
    'fossil': 'fossil_share_elec',
    'carbone': 'carbon_intensity_elec',
    'carbon': 'carbon_intensity_elec',
    'import': 'net_elec_imports_share_demand',
    'export': 'net_elec_imports_share_demand',
    'énergie': None,  # générique
    'energy': None,
    'électricité': None,
    'electricity': None,
    'transition': None,
    'crise': None,
    'crisis': None,
    'dépendance': None,
    'dependency': None,
}


class EnergyHistoryClient(BaseArchiveClient):
    """Client pour l'historique énergétique OWID via Redis."""

    def get_source_name(self) -> str:
        return "energy_history_owid"

    def get_reliability_score(self) -> float:
        return 0.95

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        self._increment_request_count()

        try:
            if not self._validate_years(start_year, end_year):
                return []

            # Vérifier si la requête est liée à l'énergie
            energy_relevance = self._check_energy_relevance(keywords)
            if energy_relevance < 0.2:
                return []

            logger.info("[ENERGY-HIST] Recherche %s (%d-%d)", keywords, start_year, end_year)

            try:
                from Flask.utils.redis_cache import redis_get
            except ImportError:
                logger.warning("[ENERGY-HIST] redis_cache indisponible")
                return []

            # Déterminer les pays cibles
            target_countries = self._resolve_countries(keywords)

            # Si aucun pays spécifique, utiliser l'index complet
            if not target_countries:
                index = redis_get('energy:owid:_index')
                if index and isinstance(index, dict):
                    target_countries = index.get('iso_codes', [])[:20]
                else:
                    target_countries = ['FRA', 'USA', 'DEU', 'GBR', 'CHN', 'RUS', 'JPN', 'ITA']

            # Collecter les articles
            articles = []
            focus_field = self._get_focus_field(keywords)

            for iso3 in target_countries:
                data = redis_get(f'energy:owid:{iso3}')
                if not data or not isinstance(data, list):
                    continue

                for row in data:
                    year = row.get('year')
                    if not year or not (start_year <= year <= end_year):
                        continue

                    relevance = self._score_row(row, keywords, focus_field)
                    if relevance < 0.3:
                        continue

                    country_name = row.get('country', iso3)
                    article = {
                        'id': f"owid_energy_{iso3}_{year}",
                        'title': self._build_title(country_name, year, row, focus_field),
                        'url': 'https://ourworldindata.org/energy',
                        'date': f"{year}-12-31",
                        'year': year,
                        'newspaper': 'OWID Energy Data',
                        'description': self._build_description(row, focus_field),
                        'source': 'energy_history_owid',
                        'relevance_score': relevance,
                        'keywords_found': [kw for kw in keywords
                                           if kw.lower() in ENERGY_KEYWORDS
                                           or kw.lower() in KEYWORD_TO_COUNTRIES
                                           or kw.lower() in country_name.lower()],
                        'metadata': {
                            'iso3': iso3,
                            'country': country_name,
                            'source_type': 'energy_data',
                            'fossil_share': row.get('fossil_share_elec'),
                            'nuclear_share': row.get('nuclear_share_elec'),
                            'renewables_share': row.get('renewables_share_elec'),
                            'carbon_intensity': row.get('carbon_intensity_elec'),
                            'electricity_generation': row.get('electricity_generation'),
                        }
                    }
                    articles.append(article)

            # Trier par pertinence décroissante
            articles.sort(key=lambda a: a['relevance_score'], reverse=True)
            result = articles[:max_results]

            logger.info("[ENERGY-HIST] %d résultats pour %s (%d-%d)",
                        len(result), keywords, start_year, end_year)
            return result

        except Exception as e:
            logger.error("[ENERGY-HIST] Erreur: %s", e)
            self._increment_error_count()
            return []

    def health_check(self) -> bool:
        try:
            from Flask.utils.redis_cache import redis_get
            data = redis_get('energy:owid:_index')
            return data is not None and isinstance(data, dict)
        except Exception:
            return False

    # ── Helpers ──────────────────────────────────────────────

    def _check_energy_relevance(self, keywords: List[str]) -> float:
        """Score de pertinence énergie des mots-clés (0-1)."""
        if not keywords:
            return 0.0
        matches = sum(1 for kw in keywords if kw.lower() in ENERGY_KEYWORDS)
        return min(1.0, matches / max(len(keywords), 1) + 0.1)

    def _resolve_countries(self, keywords: List[str]) -> List[str]:
        """Extrait les codes ISO3 depuis les mots-clés."""
        countries = set()
        for kw in keywords:
            kw_lower = kw.lower()
            if kw_lower in KEYWORD_TO_COUNTRIES:
                countries.update(KEYWORD_TO_COUNTRIES[kw_lower])
            # Essayer comme ISO3 direct (ex: "FRA", "USA")
            if len(kw) == 3 and kw.upper() == kw:
                countries.add(kw)
        return list(countries)

    def _get_focus_field(self, keywords: List[str]) -> Optional[str]:
        """Identifie le champ OWID principal demandé."""
        for kw in keywords:
            field = ENERGY_KEYWORDS.get(kw.lower())
            if field:
                return field
        return None

    def _score_row(self, row: Dict, keywords: List[str], focus_field: Optional[str]) -> float:
        """Score de pertinence d'une ligne de données (0-1)."""
        score = 0.4  # base

        # Bonus pour données complètes
        key_fields = ['electricity_generation', 'fossil_share_elec',
                      'renewables_share_elec', 'nuclear_share_elec']
        filled = sum(1 for f in key_fields if row.get(f) is not None)
        score += (filled / len(key_fields)) * 0.2

        # Bonus si le champ focus est disponible et non-nul
        if focus_field and row.get(focus_field):
            val = row[focus_field]
            if isinstance(val, (int, float)) and val > 0:
                score += 0.25

        # Bonus pour correspondance pays dans les mots-clés
        country = (row.get('country') or '').lower()
        for kw in keywords:
            if kw.lower() in country:
                score += 0.15
                break

        return min(1.0, score)

    def _build_title(self, country: str, year: int, row: Dict,
                     focus_field: Optional[str]) -> str:
        """Construit un titre descriptif."""
        if focus_field:
            field_labels = {
                'nuclear_share_elec': 'Nucléaire',
                'fossil_share_elec': 'Fossile',
                'renewables_share_elec': 'Renouvelables',
                'coal_share_elec': 'Charbon',
                'gas_share_elec': 'Gaz naturel',
                'oil_share_elec': 'Pétrole',
                'solar_share_elec': 'Solaire',
                'wind_share_elec': 'Éolien',
                'hydro_share_elec': 'Hydraulique',
                'carbon_intensity_elec': 'Intensité carbone',
                'net_elec_imports_share_demand': 'Imports/Exports élec.',
            }
            label = field_labels.get(focus_field, focus_field)
            val = row.get(focus_field)
            if val is not None:
                if 'share' in focus_field:
                    return f"{country} — {label} {val:.1f}% ({year})"
                return f"{country} — {label}: {val:.1f} ({year})"
        return f"{country} — Profil énergétique ({year})"

    def _build_description(self, row: Dict, focus_field: Optional[str]) -> str:
        """Construit une description synthétique."""
        parts = []
        country = row.get('country', '?')
        year = row.get('year', '?')
        parts.append(f"Profil énergétique {country} {year}.")

        gen = row.get('electricity_generation')
        if gen:
            parts.append(f"Production élec.: {gen:,.0f} TWh.")

        fossil = row.get('fossil_share_elec')
        nuclear = row.get('nuclear_share_elec')
        renew = row.get('renewables_share_elec')
        mix_parts = []
        if fossil is not None:
            mix_parts.append(f"fossile {fossil:.1f}%")
        if nuclear is not None:
            mix_parts.append(f"nucléaire {nuclear:.1f}%")
        if renew is not None:
            mix_parts.append(f"renouvelable {renew:.1f}%")
        if mix_parts:
            parts.append("Mix élec.: " + ", ".join(mix_parts) + ".")

        carbon = row.get('carbon_intensity_elec')
        if carbon is not None:
            parts.append(f"Intensité carbone: {carbon:.0f} gCO₂/kWh.")

        imports = row.get('net_elec_imports_share_demand')
        if imports is not None:
            direction = "importateur" if imports > 0 else "exportateur"
            parts.append(f"Balance élec.: {direction} net ({abs(imports):.1f}% demande).")

        return " ".join(parts)
