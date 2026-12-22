"""
Service spécialisé pour les données World Bank
"""
import logging
import requests
from typing import Dict, List, Optional
import json

logger = logging.getLogger(__name__)

class WorldBankService:
    """Service pour la récupération et le traitement des données World Bank"""

    def __init__(self, db_manager):
        self.db = db_manager
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/1.0',
            'Accept': 'application/json'
        })

    def fetch_worldbank_data(self, indicator: str, countries: List[str] = None) -> List[Dict]:
        """
        Récupère des données Banque Mondiale
        Ex: SP.POP.TOTL (population), NY.GDP.MKTP.CD (PIB)
        """
        try:
            if countries is None:
                countries = ['all']

            country_str = ';'.join(countries)
            url = f"https://api.worldbank.org/v2/country/{country_str}/indicator/{indicator}"

            params = {
                'format': 'json',
                'per_page': 1000,
                'date': '2010:2024'
            }

            logger.info(f"[GLOBAL] World Bank: {indicator}")
            response = self.session.get(url, params=params, timeout=15)
            response.raise_for_status()

            data = response.json()
            return self._parse_worldbank_response(data, indicator)

        except requests.exceptions.RequestException as e:
            logger.error(f"Erreur World Bank {indicator}: {e}")
            return []
        except Exception as e:
            logger.error(f"Erreur parsing World Bank: {e}")
            return []

    def _parse_worldbank_response(self, data: List, indicator: str) -> List[Dict]:
        """Parse la réponse Banque Mondiale"""
        results = []

        try:
            if len(data) < 2:
                return results

            records = data[1]  # Les données sont dans le 2e élément

            for record in records:
                if record.get('value') is None:
                    continue

                country_info = record.get('country', {})

                results.append({
                    'indicator_id': indicator,
                    'country_code': record.get('countryiso3code', ''),
                    'country_name': country_info.get('value', ''),
                    'value': float(record['value']),
                    'year': int(record.get('date', 0)),
                    'source': 'worldbank',
                    'category': self._get_category(indicator),
                    'unit': record.get('unit', '')
                })

            logger.info(f"[OK] World Bank: {len(results)} entrées parsées")
            return results

        except Exception as e:
            logger.error(f"Erreur parse World Bank: {e}")
            return results

    def _get_category(self, indicator: str) -> str:
        """Détermine la catégorie d'un indicateur World Bank"""
        # Population
        if indicator.startswith('SP.POP'):
            return 'population'
        # Économie
        elif indicator.startswith('NY.GDP') or indicator.startswith('NY.GNP'):
            return 'economy'
        # Social
        elif indicator.startswith('SL.UEM') or indicator.startswith('SI.POV'):
            return 'social'
        # Santé
        elif indicator.startswith('SP.DYN.LE') or indicator.startswith('SH.'):
            return 'health'
        # Éducation
        elif indicator.startswith('SE.'):
            return 'education'
        else:
            return 'unknown'

    def store_indicators(self, indicators: List[Dict]) -> int:
        """Stocke les indicateurs World Bank en base de données"""
        if not indicators:
            return 0

        stored = 0
        for ind in indicators:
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
            except Exception as e:
                logger.error(f"Erreur stockage indicateur World Bank {ind.get('indicator_id')}: {e}")

        return stored

    def get_available_indicators(self) -> List[Dict]:
        """Liste des indicateurs World Bank disponibles dans la base"""
        results = self.db.execute_query("""
            SELECT DISTINCT indicator_id, COUNT(*) as records,
                   MAX(year) as latest_year
            FROM demographic_data
            WHERE source = 'worldbank'
            GROUP BY indicator_id
            ORDER BY indicator_id
        """)

        return [
            {
                'id': row[0],
                'records': row[1],
                'latest_year': row[2],
                'category': self._get_category(row[0])
            }
            for row in results
        ]

    def get_indicator_name(self, indicator_id: str) -> str:
        """Retourne un nom lisible pour un indicateur World Bank"""
        indicator_names = {
            'SP.POP.TOTL': 'Population totale',
            'SP.POP.GROW': 'Croissance démographique',
            'SP.DYN.LE00.IN': 'Espérance de vie à la naissance',
            'SP.DYN.TFRT.IN': 'Taux de fécondité',
            'SP.URB.TOTL.IN.ZS': 'Population urbaine (%)',
            'NY.GDP.MKTP.CD': 'PIB (valeur nominale, USD)',
            'NY.GDP.PCAP.CD': 'PIB par habitant',
            'NY.GDP.MKTP.KD.ZG': 'Croissance du PIB (%)',
            'SL.UEM.TOTL.ZS': 'Taux de chômage (% de la main-d\'œuvre)',
            'SI.POV.GINI': 'Coefficient de Gini (inégalité)',
            'SH.MED.PHYS.ZS': 'Médecins pour 1000 habitants',
            'SE.XPD.TOTL.GD.ZS': 'Dépenses éducation (% PIB)',
            'SE.PRM.NENR': 'Taux de scolarisation primaire',
        }

        return indicator_names.get(indicator_id, indicator_id.replace('.', ' ').title())