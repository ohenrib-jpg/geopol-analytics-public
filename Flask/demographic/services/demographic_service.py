"""
Service principal de données démographiques
"""
import logging
from typing import Dict, List, Optional, Any
import json
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)

@dataclass
class DemographicIndicator:
    """Structure pour un indicateur démographique"""
    indicator_id: str
    country_code: str
    country_name: str
    value: float
    year: int
    source: str  # 'eurostat', 'ecb', 'worldbank', 'oecd', 'insee'
    category: str  # 'population', 'economy', 'social', 'health', 'education'
    unit: str
    last_update: str

class DemographicDataService:
    """Service principal de collecte de données démographiques multi-sources"""

    # Mapping des indicateurs vers leurs catégories
    INDICATOR_CATEGORIES = {
        # Population
        'demo_pjan': 'population',
        'demo_gind': 'population',
        'SP.POP.TOTL': 'population',
        'SP.POP.GROW': 'population',
        'SP.URB.TOTL': 'population',

        # Économie
        'nama_10_gdp': 'economy',
        'NY.GDP.MKTP.CD': 'economy',
        'NY.GDP.PCAP.CD': 'economy',
        'NY.GDP.MKTP.KD.ZG': 'economy',
        'ICP': 'economy',
        'EXR': 'economy',

        # Social
        'une_rt_a': 'social',
        'SL.UEM.TOTL.ZS': 'social',
        'SI.POV.GINI': 'social',

        # Santé
        'hlth_rs_prshp': 'health',
        'SH.MED.PHYS.ZS': 'health',
        'SP.DYN.LE00.IN': 'health',

        # Éducation
        'educ_uoe_enra': 'education',
        'SE.XPD.TOTL.GD.ZS': 'education',
        'SE.PRM.NENR': 'education',
    }

    # Mapping des indicateurs vers des noms lisibles
    INDICATOR_NAMES = {
        # Eurostat
        'demo_pjan': 'Population par âge et sexe',
        'demo_gind': 'Indicateurs démographiques',
        'demo_r_d2jan': 'Densité de population',
        'demo_find': 'Taux de fécondité',
        'demo_magec': 'Âge moyen de la maternité',

        # World Bank
        'SP.POP.TOTL': 'Population totale',
        'SP.POP.GROW': 'Croissance démographique',
        'SP.DYN.LE00.IN': 'Espérance de vie à la naissance',
        'SP.DYN.TFRT.IN': 'Taux de fécondité',
        'SP.URB.TOTL.IN.ZS': 'Population urbaine (%)',
        'NY.GDP.PCAP.CD': 'PIB par habitant',

        # INSEE
        'insee_population': 'Population INSEE',
        'insee_natalite': 'Taux de natalité',
        'insee_mortalite': 'Taux de mortalité',

        # Autres indicateurs existants
        'nama_10_gdp': 'PIB (Eurostat)',
        'une_rt_a': 'Taux de chômage',
        'hlth_rs_prshp': 'Personnel de santé',
        'educ_uoe_enra': 'Inscriptions éducation',
        'SL.UEM.TOTL.ZS': 'Taux de chômage (%)',
        'SI.POV.GINI': 'Indice de Gini',
        'SH.MED.PHYS.ZS': 'Médecins pour 1000 habitants',
        'SE.XPD.TOTL.GD.ZS': 'Dépenses éducation (% PIB)',
        'SE.PRM.NENR': 'Taux de scolarisation primaire',
        'ICP': 'Parité de pouvoir d\'achat',
        'EXR': 'Taux de change',

        # World Bank supplémentaires
        'NY.GDP.MKTP.CD': 'PIB (valeur nominale, USD)',
        'NY.GDP.MKTP.KD.ZG': 'Croissance du PIB (%)',
        'SL.UEM.TOTL.ZS': 'Taux de chômage (% de la main-d\'œuvre)',
        'SI.POV.GINI': 'Coefficient de Gini (inégalité)',
        'SP.DYN.LE00.IN': 'Espérance de vie à la naissance (années)',
        'SP.DYN.TFRT.IN': 'Taux de fécondité (naissances par femme)',
        'SP.URB.TOTL.IN.ZS': 'Population urbaine (% du total)',

        # Eurostat supplémentaires
        'nama_10_gdp': 'PIB et composantes (Eurostat)',
        'une_rt_a': 'Taux de chômage (Eurostat)',
        'hlth_rs_prshp': 'Personnel de santé (Eurostat)',
        'educ_uoe_enra': 'Inscriptions dans l\'éducation (Eurostat)',
    }

    def __init__(self, db_manager):
        self.db = db_manager
        self._init_database()

    def _get_category(self, indicator_id: str) -> str:
        """Détermine la catégorie d'un indicateur"""
        return self.INDICATOR_CATEGORIES.get(indicator_id, 'unknown')

    def _get_indicator_name(self, indicator_id: str) -> str:
        """Retourne un nom lisible pour un indicateur"""
        # D'abord chercher dans le mapping explicite
        if indicator_id in self.INDICATOR_NAMES:
            return self.INDICATOR_NAMES[indicator_id]

        # Règles de fallback pour les indicateurs non mappés
        if indicator_id.startswith('oecd_'):
            return f"Indicateur OECD {indicator_id[5:].replace('_', ' ').title()}"

        if '.' in indicator_id:
            if indicator_id.startswith('SP.'):
                return f"Indicateur Banque Mondiale {indicator_id[3:].replace('.', ' ').replace('_', ' ').title()}"
            elif indicator_id.startswith('NY.'):
                return f"Indicateur économique {indicator_id[3:].replace('.', ' ').replace('_', ' ').title()}"
            else:
                return f"Indicateur {indicator_id.replace('.', ' ').replace('_', ' ').title()}"

        if '_' in indicator_id:
            return f"Indicateur Eurostat {indicator_id.replace('_', ' ').title()}"

        return indicator_id.replace('_', ' ').replace('.', ' ').title()

    def _init_database(self):
        """Initialise les tables pour stocker les données démographiques"""
        try:
            self.db.execute_update("""
                CREATE TABLE IF NOT EXISTS demographic_data (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    indicator_id TEXT NOT NULL,
                    country_code TEXT NOT NULL,
                    country_name TEXT,
                    value REAL,
                    year INTEGER,
                    source TEXT,
                    category TEXT,
                    unit TEXT,
                    metadata TEXT,
                    last_update TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(indicator_id, country_code, year, source)
                )
            """)

            self.db.execute_update("""
                CREATE INDEX IF NOT EXISTS idx_demographic_country
                ON demographic_data(country_code, year)
            """)

            self.db.execute_update("""
                CREATE INDEX IF NOT EXISTS idx_demographic_indicator
                ON demographic_data(indicator_id, year)
            """)

            logger.info("[OK] Tables démographiques initialisées")
        except Exception as e:
            logger.error(f"Erreur init DB démographique: {e}")

    def _validate_indicator(self, ind: Dict) -> bool:
        """Valide un indicateur avant stockage"""
        required_fields = ['indicator_id', 'country_code', 'value', 'year', 'source']

        # Vérifier les champs requis
        for field in required_fields:
            if field not in ind or ind[field] is None:
                logger.warning(f"Indicateur invalide - champ manquant: {field}")
                return False

        # Vérifier les types
        try:
            float(ind['value'])
            int(ind['year'])
        except (ValueError, TypeError):
            logger.warning(f"Indicateur invalide - types incorrects: {ind}")
            return False

        # Vérifier l'année
        current_year = datetime.now().year
        if ind['year'] < 1900 or ind['year'] > current_year + 1:
            logger.warning(f"Indicateur invalide - année hors limites: {ind['year']}")
            return False

        return True

    def store_indicators(self, indicators: List[Dict]) -> int:
        """Stocke les indicateurs en base de données"""
        stored = 0

        for ind in indicators:
            # Valider l'indicateur
            if not self._validate_indicator(ind):
                continue

            try:
                success = self.db.execute_update("""
                    INSERT OR REPLACE INTO demographic_data
                    (indicator_id, country_code, country_name, value, year,
                     source, category, unit, metadata, last_update)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, (
                    ind.get('indicator_id'),
                    ind.get('country_code'),
                    ind.get('country_name'),
                    ind.get('value'),
                    ind.get('year'),
                    ind.get('source'),
                    ind.get('category', 'unknown'),
                    ind.get('unit'),
                    json.dumps(ind.get('metadata', {}))
                ))
                if success:
                    stored += 1
                    logger.debug(f"Stored: {ind.get('country_code')} - {ind.get('indicator_id')} - {ind.get('year')}")
            except Exception as e:
                logger.error(f"Erreur stockage indicateur {ind.get('indicator_id')}: {e}")

        return stored

    def get_country_data(self, country_code: str, year: int = None) -> Dict[str, Any]:
        """Récupère toutes les données d'un pays"""
        query = """
            SELECT indicator_id, value, year, source, category, unit
            FROM demographic_data
            WHERE country_code = ?
        """
        params = [country_code]

        if year:
            query += " AND year = ?"
            params.append(year)
        else:
            query += " ORDER BY year DESC"

        results = self.db.execute_query(query, params)

        # Organiser par catégorie
        data_by_category = {}
        for row in results:
            category = row[4]
            if category not in data_by_category:
                data_by_category[category] = []

            data_by_category[category].append({
                'indicator_id': row[0],
                'indicator': row[0],  # Compatibilité avec frontend existant
                'indicator_name': self._get_indicator_name(row[0]),
                'value': row[1],
                'year': row[2],
                'source': row[3],
                'unit': row[5]
            })

        return data_by_category

    def get_indicator_comparison(self, indicator_id: str, countries: List[str],
                                  start_year: int = None) -> Dict:
        """Compare un indicateur entre plusieurs pays"""
        query = """
            SELECT country_code, country_name, year, value, unit
            FROM demographic_data
            WHERE indicator_id = ?
            AND country_code IN ({})
        """.format(','.join('?' * len(countries)))

        params = [indicator_id] + countries

        if start_year:
            query += " AND year >= ?"
            params.append(start_year)

        query += " ORDER BY year DESC, country_code"

        results = self.db.execute_query(query, params)

        # Organiser par pays
        comparison = {}
        for row in results:
            country = row[0]
            if country not in comparison:
                comparison[country] = {
                    'name': row[1],
                    'data': []
                }

            comparison[country]['data'].append({
                'year': row[2],
                'value': row[3],
                'unit': row[4]
            })

        return {
            'indicator_id': indicator_id,
            'indicator_name': self._get_indicator_name(indicator_id),
            'comparison': comparison
        }

    def get_indicator_trends(self, country_code: str, indicator_id: str, years: int = 10) -> List[Dict]:
        """Analyse des tendances d'un indicateur pour un pays"""
        current_year = datetime.now().year
        start_year = current_year - years

        query = """
            SELECT year, value, unit
            FROM demographic_data
            WHERE country_code = ? AND indicator_id = ? AND year >= ?
            ORDER BY year ASC
        """

        results = self.db.execute_query(query, [country_code, indicator_id, start_year])

        trends = []
        for row in results:
            trends.append({
                'year': row[0],
                'value': row[1],
                'unit': row[2]
            })

        return trends

    def get_analysis_statistics(self) -> Dict:
        """Statistiques globales d'analyse"""
        # Nombre total d'indicateurs
        total_query = "SELECT COUNT(*) FROM demographic_data"
        total_result = self.db.execute_query(total_query)
        total_indicators = total_result[0][0] if total_result else 0

        # Nombre de pays
        countries_query = "SELECT COUNT(DISTINCT country_code) FROM demographic_data"
        countries_result = self.db.execute_query(countries_query)
        total_countries = countries_result[0][0] if countries_result else 0

        # Nombre de sources
        sources_query = "SELECT COUNT(DISTINCT source) FROM demographic_data"
        sources_result = self.db.execute_query(sources_query)
        total_sources = sources_result[0][0] if sources_result else 0

        # Années couvertes
        years_query = "SELECT MIN(year), MAX(year) FROM demographic_data"
        years_result = self.db.execute_query(years_query)
        min_year = years_result[0][0] if years_result and years_result[0][0] else None
        max_year = years_result[0][1] if years_result and years_result[0][1] else None

        return {
            'total_indicators': total_indicators,
            'total_countries': total_countries,
            'total_sources': total_sources,
            'years_coverage': {
                'min': min_year,
                'max': max_year,
                'range': f"{min_year}-{max_year}" if min_year and max_year else "N/A"
            },
            'indicators_by_category': self._get_indicators_by_category()
        }

    def _get_indicators_by_category(self) -> Dict:
        """Nombre d'indicateurs par catégorie"""
        query = """
            SELECT category, COUNT(*) as count
            FROM demographic_data
            GROUP BY category
        """

        results = self.db.execute_query(query)

        categories = {}
        for row in results:
            categories[row[0]] = row[1]

        return categories

    def get_indicator_correlations(self, country_code: str, indicators: List[str]) -> Dict:
        """Calcule les corrélations entre indicateurs pour un pays"""
        # Cette méthode est simplifiée - une implémentation complète nécessiterait
        # une analyse statistique plus poussée
        correlations = {}

        for i, indicator1 in enumerate(indicators):
            for indicator2 in indicators[i+1:]:
                # Récupérer les données pour les deux indicateurs
                data1 = self._get_indicator_data(country_code, indicator1)
                data2 = self._get_indicator_data(country_code, indicator2)

                # Calculer une corrélation simple (à améliorer)
                correlation = self._calculate_simple_correlation(data1, data2)

                key = f"{indicator1}_{indicator2}"
                correlations[key] = {
                    'indicator1': indicator1,
                    'indicator2': indicator2,
                    'correlation': correlation,
                    'indicator1_name': self._get_indicator_name(indicator1),
                    'indicator2_name': self._get_indicator_name(indicator2)
                }

        return correlations

    def _get_indicator_data(self, country_code: str, indicator_id: str) -> List[Dict]:
        """Récupère les données brutes pour un indicateur"""
        query = """
            SELECT year, value
            FROM demographic_data
            WHERE country_code = ? AND indicator_id = ?
            ORDER BY year ASC
        """

        results = self.db.execute_query(query, [country_code, indicator_id])

        return [{'year': row[0], 'value': row[1]} for row in results]

    def _calculate_simple_correlation(self, data1: List[Dict], data2: List[Dict]) -> float:
        """Calcule une corrélation simple entre deux séries"""
        if not data1 or not data2:
            return 0.0

        # Créer un mapping année -> valeur pour chaque série
        series1 = {item['year']: item['value'] for item in data1}
        series2 = {item['year']: item['value'] for item in data2}

        # Trouver les années communes
        common_years = set(series1.keys()) & set(series2.keys())

        if len(common_years) < 2:
            return 0.0

        # Calculer la corrélation sur les années communes
        x_values = [series1[year] for year in common_years]
        y_values = [series2[year] for year in common_years]

        # Calcul simplifié de corrélation
        n = len(x_values)
        sum_x = sum(x_values)
        sum_y = sum(y_values)
        sum_xy = sum(x * y for x, y in zip(x_values, y_values))
        sum_x2 = sum(x ** 2 for x in x_values)
        sum_y2 = sum(y ** 2 for y in y_values)

        numerator = sum_xy - (sum_x * sum_y) / n
        denominator_x = (sum_x2 - (sum_x ** 2) / n) ** 0.5
        denominator_y = (sum_y2 - (sum_y ** 2) / n) ** 0.5

        if denominator_x == 0 or denominator_y == 0:
            return 0.0

        correlation = numerator / (denominator_x * denominator_y)
        return round(correlation, 3)

    def get_available_countries(self) -> List[Dict]:
        """Liste des pays disponibles dans la base"""
        results = self.db.execute_query("""
            SELECT DISTINCT country_code, country_name,
                   COUNT(*) as indicator_count,
                   MAX(year) as latest_year
            FROM demographic_data
            WHERE country_code IS NOT NULL
            GROUP BY country_code, country_name
            ORDER BY country_name
        """)

        return [
            {
                'code': row[0],
                'name': row[1],
                'indicators': row[2],
                'latest_year': row[3]
            }
            for row in results
        ]

    def get_available_indicators(self) -> List[Dict]:
        """Liste des indicateurs disponibles"""
        results = self.db.execute_query("""
            SELECT DISTINCT indicator_id, source, category,
                   COUNT(DISTINCT country_code) as country_count,
                   MAX(year) as latest_year
            FROM demographic_data
            GROUP BY indicator_id, source, category
            ORDER BY category, indicator_id
        """)

        return [
            {
                'id': row[0],
                'name': self._get_indicator_name(row[0]),
                'source': row[1],
                'category': row[2],
                'countries': row[3],
                'latest_year': row[4]
            }
            for row in results
        ]