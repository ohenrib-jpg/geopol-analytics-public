"""
HHI (Herfindahl-Hirschman Index) - Indicateur de concentration de production

Formule académique standard:
HHI = Σ(market_share_i)²

Interprétation:
- HHI < 0.15: Marché non concentré
- 0.15 ≤ HHI < 0.25: Concentration modérée
- HHI ≥ 0.25: Marché hautement concentré
- HHI > 0.5: Concentration critique (risque monopole)

Architecture GEOPOL:
- Source: World Bank Mining Data
- Fallback: Données matériaux (supply_concentration_hhi)
"""

from typing import Dict, List, Optional, Any
from datetime import datetime as _dt
import logging

logger = logging.getLogger(__name__)


class SupplyConcentrationIndicator:
    """Calcule l'indice de concentration de production (HHI)"""

    def __init__(self, world_bank_client=None, gdelt_client=None):
        """
        Args:
            world_bank_client: Client World Bank API
            gdelt_client: Client GDELT pour données complémentaires
        """
        self.wb_client = world_bank_client
        self.gdelt = gdelt_client
        self.logger = logging.getLogger(__name__)

    def calculate_hhi(self, production_shares: Dict[str, float]) -> float:
        """
        Calcule l'indice HHI à partir des parts de marché

        Args:
            production_shares: Dict {country_code: market_share}
                              market_share en décimal (ex: 0.45 pour 45%)

        Returns:
            float: Valeur HHI entre 0 et 1
        """
        if not production_shares:
            self.logger.warning("Aucune donnée de production fournie")
            return 0.0

        # Normaliser les parts
        total = sum(production_shares.values())
        if total == 0:
            return 0.0

        normalized_shares = {
            country: share / total
            for country, share in production_shares.items()
        }

        # Calculer HHI = Σ(share²)
        hhi = sum(share ** 2 for share in normalized_shares.values())

        self.logger.debug(f"HHI calculé: {hhi:.4f} pour {len(production_shares)} producteurs")
        return round(hhi, 4)

    def get_concentration_level(self, hhi: float) -> str:
        """Interprète le niveau de concentration"""
        if hhi < 0.15:
            return "LOW"
        elif hhi < 0.25:
            return "MODERATE"
        elif hhi < 0.50:
            return "HIGH"
        else:
            return "CRITICAL"

    def get_risk_score(self, hhi: float) -> float:
        """
        Convertit HHI en score de risque normalisé 0-100
        """
        # Transformation non-linéaire pour amplifier les hautes concentrations
        if hhi >= 0.9:
            return 100.0
        elif hhi >= 0.7:
            return 80.0 + (hhi - 0.7) * 100
        elif hhi >= 0.5:
            return 60.0 + (hhi - 0.5) * 100
        elif hhi >= 0.25:
            return 30.0 + (hhi - 0.25) * 120
        else:
            return hhi * 120

    def analyze_material(
        self,
        material_code: str,
        production_data: Optional[Dict[str, float]] = None,
        fallback_hhi: Optional[float] = None,
        main_producers: Optional[List[str]] = None,
        reference_shares: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """
        Analyse complète de concentration pour un matériau

        Args:
            material_code: Code matériau (ex: "NEODYMIUM")
            production_data: Données production {country: volume}
            fallback_hhi: HHI par défaut si pas de données
            main_producers: Liste ordonnée de codes pays (catalogue) — utilisée
                            pour reconstruire top_producers quand production_data absent.

        Returns:
            Dict: Résultats analyse
        """
        result = {
            "material": material_code,
            "hhi": None,
            "concentration_level": None,
            "risk_score": None,
            "top_producers": [],
            "data_source": None,
            "error": None
        }

        try:
            # 1. Calculer avec données réelles
            if production_data:
                hhi = self.calculate_hhi(production_data)
                result["data_source"] = "REAL_DATA"

                # Top 5 producteurs
                sorted_producers = sorted(
                    production_data.items(),
                    key=lambda x: x[1],
                    reverse=True
                )[:5]

                total = sum(production_data.values())
                result["top_producers"] = [
                    {
                        "country": country,
                        "share": round(volume / total * 100, 2),
                        "absolute": volume
                    }
                    for country, volume in sorted_producers
                ]

            # 2. Fallback: utiliser HHI pré-calculé du catalogue
            elif fallback_hhi is not None:
                hhi = fallback_hhi
                result["data_source"] = "CATALOG_ESTIMATE"

                # Producteurs : parts de référence sourcées (chaînes de dépendance). Les parts étaient reconstruites
                # à partir du HHI (85 %, 60/25 % ou uniformes) : inventées (audit du 16/10/2026, F6).
                result["top_producers"] = [
                    {"country": country, "share": round(share * 100, 2)}
                    for country, share in sorted((reference_shares or {}).items(), key=lambda kv: -kv[1])
                ]
                result["shares_source"] = "reference" if reference_shares else None

            else:
                result["error"] = "No production data or fallback HHI available"
                return result

            # 3. Calculer les métriques
            result["hhi"] = hhi
            result["concentration_level"] = self.get_concentration_level(hhi)
            result["risk_score"] = round(self.get_risk_score(hhi), 1)

        except Exception as e:
            self.logger.error(f"Erreur analyse HHI pour {material_code}: {e}")
            result["error"] = str(e)

        return result


    def analyze_material_with_gdelt(self, 
                                   material_code: str,
                                   fallback_hhi: Optional[float] = None) -> Dict[str, Any]:
        """
        Analyse HHI avec données GDELT en complément
        
        Args:
            material_code: Code du matériau
            fallback_hhi: HHI statique du catalogue
            
        Returns:
            Dict avec analyse complète
        """
        result = {
            'material': material_code,
            'hhi': None,
            'concentration_level': None,
            'risk_score': None,
            'data_sources': [],
            'gdelt_insights': None,
            'error': None
        }
        
        try:
            # 1. Essayer données dynamiques si disponibles
            dynamic_data = self._get_dynamic_production_data(material_code)
            
            if dynamic_data and 'production_shares' in dynamic_data:
                shares = dynamic_data['production_shares']
                hhi = self.calculate_hhi(shares)
                result['data_sources'].append('DYNAMIC_WORLDBANK')
                result['production_data'] = dynamic_data
                
            # 2. Sinon utiliser fallback
            elif fallback_hhi is not None:
                hhi = fallback_hhi
                result['data_sources'].append('CATALOG_STATIC')
                
            else:
                result['error'] = "No production data available"
                return result
            
            # 3. Calculer métriques
            result['hhi'] = hhi
            result['concentration_level'] = self.get_concentration_level(hhi)
            result['risk_score'] = round(self.get_risk_score(hhi), 1)
            
            # 4. Ajouter insights GDELT si disponible
            if self.gdelt:
                gdelt_news = self.gdelt.search_material_news(material_code, days=180)
                if gdelt_news:
                    # Analyser la couverture médiatique sur la concentration
                    concentration_keywords = [
                        'monopoly', 'dominance', 'control', 'concentration',
                        'dominant', 'majority', 'oligopoly', 'cartel'
                    ]
                    
                    articles = gdelt_news.get('articles', [])
                    concentration_mentions = 0
                    
                    for article in articles:
                        title = article.get('title', '').lower()
                        for keyword in concentration_keywords:
                            if keyword in title:
                                concentration_mentions += 1
                                break
                    
                    result['gdelt_insights'] = {
                        'total_articles': len(articles),
                        'concentration_mentions': concentration_mentions,
                        'concentration_ratio': round(concentration_mentions / max(len(articles), 1) * 100, 1),
                        'media_attention_level': 'HIGH' if len(articles) > 20 else 'MEDIUM' if len(articles) > 5 else 'LOW'
                    }
                    
                    # Ajuster le score si forte couverture médiatique
                    if concentration_mentions > 5:
                        result['risk_score'] = min(result['risk_score'] * 1.1, 100)
                        result['data_sources'].append('GDELT_MEDIA_INSIGHTS')
            
            return result
            
        except Exception as e:
            self.logger.error(f"Erreur analyse HHI {material_code}: {e}")
            result['error'] = str(e)
            return result
    
    def _get_dynamic_production_data(self, material_code: str) -> Optional[Dict[str, Any]]:
        """Récupère données de production dynamiques"""
        if not self.wb_client:
            self.logger.warning(f"[HHI] World Bank client non disponible pour {material_code}")
            return None

        try:
            # Mapping matériaux -> indicateurs World Bank
            wb_mapping = {
                # Terres Rares
                "NEODYMIUM": "TX.VAL.METL.ZS.UN",
                "DYSPROSIUM": "TX.VAL.METL.ZS.UN",
                "TERBIUM": "TX.VAL.METL.ZS.UN",
                "EUROPIUM": "TX.VAL.METL.ZS.UN",
                "LANTHANUM": "TX.VAL.METL.ZS.UN",
                "CERIUM": "TX.VAL.METL.ZS.UN",
                "PRASEODYMIUM": "TX.VAL.METL.ZS.UN",
                # Semi-conducteurs
                "SILICON": "TX.VAL.METL.ZS.UN",
                "GALLIUM": "TX.VAL.METL.ZS.UN",
                "GERMANIUM": "TX.VAL.METL.ZS.UN",
                "INDIUM": "TX.VAL.METL.ZS.UN",
                "ARSENIC": "TX.VAL.METL.ZS.UN",
                "SELENIUM": "TX.VAL.METL.ZS.UN",
                "TELLURIUM": "TX.VAL.METL.ZS.UN",
                # Métaux critiques
                "LITHIUM": "TX.VAL.MRCH.CD.WT",
                "COBALT": "TX.VAL.MRCH.CD.WT",
                "NICKEL": "TX.VAL.MRCH.CD.WT",
                "COPPER": "TX.VAL.MRCH.CD.WT",
                "GRAPHITE": "TX.VAL.MRCH.CD.WT",
                "MANGANESE": "TX.VAL.MRCH.CD.WT"
            }

            indicator = wb_mapping.get(material_code.upper())
            if not indicator:
                self.logger.warning(f"[HHI] Pas d'indicateur WB défini pour {material_code}")
                return None

            # Pays producteurs principaux par matériau (basé sur.catalogue et connaissance domaine)
            producer_countries = {
                # Terres Rares
                "NEODYMIUM": ["CHN", "USA", "MMR", "AUS", "IND"],
                "DYSPROSIUM": ["CHN", "MMR", "USA"],
                "TERBIUM": ["CHN", "JPN", "USA"],
                "EUROPIUM": ["CHN", "USA", "JPN"],
                "LANTHANUM": ["CHN", "AUS", "RUS"],
                "CERIUM": ["CHN", "BRA", "IND"],
                "PRASEODYMIUM": ["CHN", "AUS", "USA"],
                # Semi-conducteurs
                "SILICON": ["CHN", "USA", "RUS", "BRA", "NOR"],
                "GALLIUM": ["CHN", "JPN", "KOR", "RUS", "UKR"],
                "GERMANIUM": ["CHN", "USA", "RUS"],
                "INDIUM": ["CHN", "KOR", "JPN", "RUS", "CAN"],
                "ARSENIC": ["CHN", "RUS", "PER", "MAR"],
                "SELENIUM": ["CHN", "JPN", "GER", "RUS", "BEL"],
                "TELLURIUM": ["CHN", "USA", "JPN", "CAN", "SWE"],
                # Métaux critiques
                "LITHIUM": ["AUS", "CHL", "CHN", "ARG", "ZWE"],
                "COBALT": ["COD", "RUS", "AUS", "CAN", "PHL"],
                "COPPER": ["CHL", "PER", "CHN", "USA", "COD"],
                "GRAPHITE": ["CHN", "IND", "BRA", "MEX", "CAN"],
                "NICKEL": ["IDN", "PHL", "RUS", "AUS", "CAN"],
                "MANGANESE": ["GAB", "RSA", "AUS", "CHN", "BRA"]
            }

            countries = producer_countries.get(material_code.upper(), ["CHN", "USA", "AUS"])

            # Récupérer les données de production depuis World Bank (VRAIES DONNÉES)
            production_data = {}
            successful_countries = []

            for country_code in countries:
                try:
                    # Utiliser fetch_indicators du World Bank client
                    data = self.wb_client.fetch_indicators(
                        country_code=country_code,
                        indicators=[indicator]
                    )

                    if data and len(data) > 0:
                        # fetch_indicators retourne une liste de dictionnaires
                        # On prend la valeur la plus récente (déjà triée dans le client)
                        latest = data[0]  # Premier élément = plus récent
                        value = latest.get('value')

                        if value is not None and float(value) > 0:
                            production_data[country_code] = float(value)
                            successful_countries.append(country_code)
                            self.logger.debug(
                                f"{country_code}: {value} (indicator: {indicator})"
                            )

                except Exception as e:
                    self.logger.debug(f"[HHI] Données WB indisponibles pour {country_code}: {e}")
                    continue

            if production_data:
                total_production = sum(production_data.values())
                self.logger.info(
                    f"[OK] World Bank: données réelles pour {material_code} "
                    f"({len(production_data)}/{len(countries)} pays: {', '.join(successful_countries)})"
                )
                return {
                    'production_shares': production_data,
                    'total_production': total_production,
                    'year': int(latest.get('date', str(_dt.now().year - 1))[:4]) if latest else _dt.now().year - 1,
                    'data_source': 'WORLD_BANK_REAL'
                }
            else:
                self.logger.warning(
                    f"[HHI] Aucune donnée World Bank disponible pour {material_code}"
                )
                return None

        except Exception as e:
            self.logger.error(f"[HHI] Erreur données production {material_code}: {e}")
            return None

    def calculate_hhi_from_production_data(
        self,
        material_code: str,
        year: int = None
    ) -> Optional[Dict[str, Any]]:
        """Calcule le HHI dynamiquement via World Bank.

        Signature publique appelee par HHICalculator et data_unifier.
        Delegue a _get_dynamic_production_data qui contient la logique reelle
        (codes ISO-3, indicateurs WB par materiau).
        """
        return self._get_dynamic_production_data(material_code)


# Fonction helper pour calcul rapide
def calculate_hhi_simple(production_shares: Dict[str, float]) -> float:
    """Fonction helper pour calcul HHI rapide"""
    indicator = SupplyConcentrationIndicator()
    return indicator.calculate_hhi(production_shares)


class HHITemporalAnalyzer:
    """
    Analyse l'évolution temporelle du HHI d'un matériau via les données
    d'import COMTRADE (concentration des sources d'approvisionnement).

    Produit:
    - Série HHI annuelle (ex: 2018→2023)
    - Tendance (concentration / diversification / stable)
    - Signal de substitution (variation brutale des sources)
    """

    # Seuils de variation annuelle pour signal de substitution
    SUBSTITUTION_THRESHOLD = 0.05   # delta HHI > 5% d'une année sur l'autre
    TREND_THRESHOLD = 0.03          # pente cumulée pour qualifier une tendance

    def __init__(self, comtrade_connector=None):
        self.comtrade = comtrade_connector
        self.hhi_calc = SupplyConcentrationIndicator()
        self.logger = logging.getLogger(__name__)

    def compute_hhi_from_import_sources(self, import_sources: Dict[str, float]) -> float:
        """Calcule le HHI à partir des import_sources COMTRADE (valeurs en M USD)."""
        if not import_sources:
            return 0.0
        return self.hhi_calc.calculate_hhi(import_sources)

    def get_temporal_hhi(self, hs_code: str, reporter: str = 'EU27',
                         start_year: int = 2018, end_year: int = 2023) -> Dict[str, Any]:
        """
        Récupère et calcule le HHI pour chaque année dans la plage donnée.

        Args:
            hs_code: Code HS 6 chiffres (ex: '280530' pour terres rares)
            reporter: Code pays importateur (ex: 'EU27', 'FR')
            start_year: Première année
            end_year: Dernière année

        Returns:
            Dict avec série temporelle HHI, tendance, signaux
        """
        if not self.comtrade:
            return {'success': False, 'error': 'COMTRADE connector not available'}

        series = []
        yearly_sources = {}

        for year in range(start_year, end_year + 1):
            try:
                data = self.comtrade.get_trade_by_cn(
                    cn_code=hs_code, region=reporter, year=year
                )
                if data and data.get('success'):
                    sources = data.get('import_sources', {})
                    if sources:
                        hhi = self.compute_hhi_from_import_sources(sources)
                        level = self.hhi_calc.get_concentration_level(hhi)
                        risk = round(self.hhi_calc.get_risk_score(hhi), 1)

                        # Top 3 sources pour cette année
                        sorted_src = sorted(sources.items(), key=lambda x: x[1], reverse=True)[:3]
                        total = sum(sources.values())
                        top3 = [
                            {'country': c, 'share': round(v / total * 100, 1) if total > 0 else 0}
                            for c, v in sorted_src
                        ]

                        point = {
                            'year': year,
                            'hhi': round(hhi, 4),
                            'level': level,
                            'risk_score': risk,
                            'n_sources': len(sources),
                            'top_sources': top3,
                            'imports_total': round(sum(sources.values()), 2),
                        }
                        series.append(point)
                        yearly_sources[year] = sources
                    else:
                        self.logger.debug(f"[HHI-T] {hs_code}/{year}: pas d'import_sources")
                else:
                    self.logger.debug(f"[HHI-T] {hs_code}/{year}: COMTRADE sans données")
            except Exception as e:
                self.logger.warning(f"[HHI-T] {hs_code}/{year} erreur: {e}")

        if len(series) < 2:
            return {
                'success': len(series) > 0,
                'hs_code': hs_code,
                'reporter': reporter,
                'series': series,
                'trend': None,
                'substitution_signals': [],
                'note': f'Données insuffisantes ({len(series)} année(s))'
            }

        # Analyse de tendance
        trend = self._analyze_trend(series)

        # Détection de substitution
        signals = self._detect_substitution(series, yearly_sources)

        return {
            'success': True,
            'hs_code': hs_code,
            'reporter': reporter,
            'start_year': series[0]['year'],
            'end_year': series[-1]['year'],
            'series': series,
            'trend': trend,
            'substitution_signals': signals,
            'current_hhi': series[-1]['hhi'],
            'current_level': series[-1]['level'],
        }

    def _analyze_trend(self, series: List[Dict]) -> Dict[str, Any]:
        """Analyse la tendance de la série HHI."""
        if len(series) < 2:
            return {'direction': 'INSUFFICIENT_DATA', 'slope': 0}

        first_hhi = series[0]['hhi']
        last_hhi = series[-1]['hhi']
        delta = last_hhi - first_hhi
        n_years = series[-1]['year'] - series[0]['year']
        slope = delta / n_years if n_years > 0 else 0

        if delta > self.TREND_THRESHOLD:
            direction = 'CONCENTRATING'
            interpretation = 'Concentration croissante — risque en hausse'
        elif delta < -self.TREND_THRESHOLD:
            direction = 'DIVERSIFYING'
            interpretation = 'Diversification en cours — risque en baisse'
        else:
            direction = 'STABLE'
            interpretation = 'Concentration stable sur la période'

        return {
            'direction': direction,
            'slope_per_year': round(slope, 4),
            'total_delta': round(delta, 4),
            'interpretation': interpretation,
            'hhi_start': first_hhi,
            'hhi_end': last_hhi,
        }

    def _detect_substitution(self, series: List[Dict],
                             yearly_sources: Dict[int, Dict]) -> List[Dict]:
        """
        Détecte les signaux de substitution : changement brutal dans
        la répartition des sources d'import d'une année sur l'autre.
        """
        signals = []

        for i in range(1, len(series)):
            prev = series[i - 1]
            curr = series[i]
            delta_hhi = curr['hhi'] - prev['hhi']

            if abs(delta_hhi) >= self.SUBSTITUTION_THRESHOLD:
                # Identifier quel pays a gagné/perdu le plus
                prev_src = yearly_sources.get(prev['year'], {})
                curr_src = yearly_sources.get(curr['year'], {})
                changes = self._compute_source_changes(prev_src, curr_src)

                signal = {
                    'year': curr['year'],
                    'delta_hhi': round(delta_hhi, 4),
                    'type': 'CONCENTRATION_SPIKE' if delta_hhi > 0 else 'DIVERSIFICATION_EVENT',
                    'magnitude': 'STRONG' if abs(delta_hhi) > 0.10 else 'MODERATE',
                    'top_changes': changes[:3],
                }
                signals.append(signal)

        return signals

    def _compute_source_changes(self, prev: Dict[str, float],
                                curr: Dict[str, float]) -> List[Dict]:
        """Calcule les changements de parts entre deux années."""
        all_countries = set(list(prev.keys()) + list(curr.keys()))
        prev_total = sum(prev.values()) or 1
        curr_total = sum(curr.values()) or 1

        changes = []
        for c in all_countries:
            prev_share = prev.get(c, 0) / prev_total * 100
            curr_share = curr.get(c, 0) / curr_total * 100
            delta = curr_share - prev_share
            if abs(delta) > 1.0:  # > 1 point de %
                changes.append({
                    'country': c,
                    'prev_share': round(prev_share, 1),
                    'curr_share': round(curr_share, 1),
                    'delta_pp': round(delta, 1),
                })

        changes.sort(key=lambda x: abs(x['delta_pp']), reverse=True)
        return changes