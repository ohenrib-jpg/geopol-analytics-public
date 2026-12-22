"""
Service spécialisé pour les données OECD
"""
import logging
from typing import Dict, List, Optional
import json

logger = logging.getLogger(__name__)

class OECDService:
    """Service pour la récupération et le traitement des données OECD"""

    def __init__(self, db_manager):
        self.db = db_manager
        # Initialiser le connecteur OECD si disponible
        try:
            from ..oecd_connector import OECDConnector
            self.oecd_connector = OECDConnector()
            logger.info("[OK] OECD Connector initialisé dans OECDService")
        except ImportError:
            logger.warning("[WARN] OECD Connector non disponible")
            self.oecd_connector = None

    def fetch_oecd_data(self, country: str = 'FR') -> List[Dict]:
        """
        Récupère des données OECD pour indicateurs socio-démographiques
        Ex: Population, Santé, Éducation, Inégalités, Bien-être
        """
        if not self.oecd_connector:
            logger.warning("[WARN] OECD Connector non disponible")
            return []

        try:
            logger.info(f"[DATA] OECD: Récupération données pour {country}")

            oecd_data = self.oecd_connector.get_demographic_indicators(country)

            if not oecd_data.get('success'):
                logger.warning(f"[WARN] OECD: Pas de données pour {country}")
                return []

            results = []

            # Convertir les données OECD au format standard
            for dataset_key, indicator in oecd_data.get('indicators', {}).items():
                if indicator.get('value') is None:
                    continue

                # Parser l'année depuis la période (format: "2023", "2023-Q1", etc.)
                period = indicator.get('period', '2023')
                try:
                    year = int(period.split('-')[0]) if '-' in period else int(period)
                except (ValueError, IndexError):
                    year = 2024  # Année par défaut

                results.append({
                    'indicator_id': f'oecd_{dataset_key}',
                    'country_code': country.upper(),
                    'country_name': self._get_country_name(country),
                    'value': float(indicator['value']),
                    'year': year,
                    'source': 'oecd',
                    'category': indicator.get('category', 'unknown'),
                    'unit': indicator.get('unit', '')
                })

            logger.info(f"[OK] OECD: {len(results)} indicateurs récupérés")
            return results

        except Exception as e:
            logger.error(f"Erreur récupération OECD: {e}")
            return []

    def _get_country_name(self, country_code: str) -> str:
        """Retourne le nom d'un pays depuis son code"""
        country_names = {
            'FR': 'France',
            'DE': 'Allemagne',
            'IT': 'Italie',
            'ES': 'Espagne',
            'UK': 'Royaume-Uni',
            'US': 'États-Unis',
            'JP': 'Japon',
            'CA': 'Canada',
            'AU': 'Australie'
        }
        return country_names.get(country_code.upper(), country_code)

    def store_indicators(self, indicators: List[Dict]) -> int:
        """Stocke les indicateurs OECD en base de données"""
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
                logger.error(f"Erreur stockage indicateur OECD {ind.get('indicator_id')}: {e}")

        return stored

    def get_available_countries(self) -> List[Dict]:
        """Liste des pays OECD disponibles dans la base"""
        results = self.db.execute_query("""
            SELECT DISTINCT country_code, country_name,
                   COUNT(*) as records,
                   MAX(year) as latest_year
            FROM demographic_data
            WHERE source = 'oecd'
            GROUP BY country_code, country_name
            ORDER BY country_name
        """)

        return [
            {
                'code': row[0],
                'name': row[1],
                'records': row[2],
                'latest_year': row[3]
            }
            for row in results
        ]

    def get_indicator_name(self, indicator_id: str) -> str:
        """Retourne un nom lisible pour un indicateur OECD"""
        if indicator_id.startswith('oecd_'):
            dataset_key = indicator_id[5:]
            indicator_names = {
                'population': 'Population totale',
                'health': 'Indicateurs de santé',
                'education': 'Niveau d\'éducation',
                'labour': 'Marché du travail',
                'inequality': 'Inégalités sociales',
                'wellbeing': 'Bien-être social',
                'migration': 'Flux migratoires',
                'family': 'Structures familiales',
            }
            return indicator_names.get(dataset_key, f"Indicateur OECD {dataset_key}")
        return indicator_id