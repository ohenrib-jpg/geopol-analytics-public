"""
Trade Dependency Indicator - Dépendance commerciale et risque d'importation

Architecture GEOPOL:
- Source: Eurostat Comext (déjà intégré)
- Calcul: Import Dependency Ratio = Imports / (Production + Imports - Exports)
- Focus UE: Dépendance aux pays tiers

Métriques:
- Taux de dépendance import (%)
- Concentration des fournisseurs (HHI imports)
- Diversification sources d'approvisionnement
"""

from typing import Dict, List, Optional
from datetime import datetime as _dt
import logging

logger = logging.getLogger(__name__)


class TradeDependencyIndicator:
    """Calcule la dépendance commerciale et le risque d'importation"""

    def __init__(self, eurostat_client=None, comtrade_client=None):
        """
        Args:
            eurostat_client: Client Eurostat API (déjà dans GEOPOL)
            comtrade_client: Client COMTRADE API (données commerce mondial)
        """
        self.eurostat_client = eurostat_client
        self.comtrade_client = comtrade_client
        self.logger = logging.getLogger(__name__)

    def calculate_import_dependency(
        self,
        imports: Optional[float],
        production: Optional[float],
        exports: Optional[float]
    ) -> Optional[float]:
        """
        Taux de dépendance aux importations : IDR = Imports / (Production + Imports - Exports) * 100

        Audit du 16/10/2026 (F5) : la production, inconnue de COMTRADE et d'Eurostat, valait 0 ; une consommation
        apparente nulle ou négative (exportateur net, réexportations, stocks) rendait « 100 %, dépendance totale ».
        Désormais : une grandeur inconnue (None) laisse le taux inconnu, une consommation apparente non positive aussi.
        Une production nulle MESURÉE (0.0 transmis explicitement) reste une vraie mesure.

        Returns:
            Taux (%) plafonné à 100, ou None s'il n'est pas mesurable.
        """
        if imports is None or production is None or exports is None:
            return None
        apparent_consumption = production + imports - exports
        if apparent_consumption <= 0:
            self.logger.info("Consommation apparente non positive : taux de dépendance non mesurable")
            return None
        dependency_ratio = (imports / apparent_consumption) * 100
        return round(min(dependency_ratio, 100.0), 2)

    def calculate_supplier_concentration(
        self,
        import_shares: Dict[str, float]
    ) -> float:
        """
        Calcule HHI des fournisseurs (concentration imports)

        Args:
            import_shares: {country: import_share}

        Returns:
            float: HHI (0-1)
        """
        if not import_shares:
            return None                         # pas de détail par fournisseur : inconnue, pas 0 (audit F4)

        total = sum(v for v in import_shares.values() if v)
        if not total:
            return None

        hhi = sum((share / total) ** 2 for share in import_shares.values() if share)
        return round(hhi, 4)

    def calculate_diversification_score(
        self,
        import_shares: Dict[str, float]
    ) -> float:
        """
        Score de diversification des sources (inverse HHI)

        Args:
            import_shares: {country: share}

        Returns:
            float: Score 0-100 (100=très diversifié, 0=monopole)
        """
        hhi = self.calculate_supplier_concentration(import_shares)
        if hhi is None:
            return None
        diversification = (1 - hhi) * 100
        return round(diversification, 1)

    def get_dependency_level(self, dependency_ratio: Optional[float]) -> Optional[str]:
        """Interprète le niveau de dépendance (None si le taux est inconnu)"""
        if dependency_ratio is None:
            return None
        if dependency_ratio < 25:
            return "LOW"
        elif dependency_ratio < 50:
            return "MODERATE"
        elif dependency_ratio < 75:
            return "HIGH"
        elif dependency_ratio < 90:
            return "VERY_HIGH"
        else:
            return "CRITICAL"

    def get_risk_score(
        self,
        dependency_ratio: Optional[float],
        supplier_hhi: Optional[float]
    ) -> Optional[float]:
        """
        Score de risque composite

        Args:
            dependency_ratio: Taux dépendance (%)
            supplier_hhi: HHI fournisseurs

        Returns:
            float: Score 0-100
        """
        # Pondération 50/50 entre taux de dépendance et concentration des fournisseurs, sur les composantes connues
        # seulement (une composante inconnue n'est plus remplacée par 0) ; aucune connue : score inconnu.
        parts = [v for v in (dependency_ratio, None if supplier_hhi is None else supplier_hhi * 100) if v is not None]
        if not parts:
            return None
        return round(sum(parts) / len(parts), 1)

    def analyze_material(
        self,
        material_code: str,
        region_code: str = "EU27",
        trade_data: Optional[Dict] = None,
        cn_code: Optional[str] = None
    ) -> Dict:
        """
        Analyse complète de la dépendance commerciale

        Args:
            material_code: Code matériau
            region_code: Zone géographique (EU27, FR, etc.)
            trade_data: {
                "imports": 1000,
                "production": 200,
                "exports": 50,
                "import_sources": {"CN": 800, "US": 150, "AU": 50}
            }
            cn_code: Code douanier Eurostat

        Returns:
            Dict: Résultats analyse
        """
        result = {
            "material": material_code,
            "region": region_code,
            "dependency_ratio": None,
            "dependency_level": None,
            "supplier_hhi": None,
            "diversification_score": None,
            "top_suppliers": [],
            "risk_score": None,
            "data_source": None,
            "error": None
        }

        try:
            # 1. Avec données commerciales réelles
            if trade_data:
                imports = trade_data.get("imports")
                production = trade_data.get("production")      # inconnue si absente (audit F5)
                exports = trade_data.get("exports")
                import_sources = trade_data.get("import_sources", {})

                # Calculer dépendance
                dependency_ratio = self.calculate_import_dependency(
                    imports, production, exports
                )

                # Calculer concentration fournisseurs
                supplier_hhi = self.calculate_supplier_concentration(import_sources)
                diversification = self.calculate_diversification_score(import_sources)

                result["dependency_ratio"] = dependency_ratio
                result["dependency_level"] = self.get_dependency_level(dependency_ratio)
                result["supplier_hhi"] = supplier_hhi
                result["diversification_score"] = diversification
                result["risk_score"] = self.get_risk_score(dependency_ratio, supplier_hhi)
                result["data_source"] = "TRADE_DATA"

                # Top 5 fournisseurs
                if import_sources:
                    total_imports = sum(import_sources.values())
                    sorted_suppliers = sorted(
                        import_sources.items(),
                        key=lambda x: x[1],
                        reverse=True
                    )[:5]

                    result["top_suppliers"] = [
                        {
                            "country": country,
                            "share": round((volume / total_imports) * 100, 2),
                            "absolute": volume
                        }
                        for country, volume in sorted_suppliers
                    ]

            # 2. Récupérer depuis COMTRADE (prioritaire) si CN code fourni
            elif cn_code and self.comtrade_client:
                self.logger.info(f"[TRADE] Essai COMTRADE pour {material_code} (CN {cn_code})")

                comtrade_data = self._get_comtrade_trade_data(cn_code, region_code)

                if comtrade_data:
                    imports = comtrade_data.get("imports")
                    production = comtrade_data.get("production")
                    exports = comtrade_data.get("exports")
                    import_sources = comtrade_data.get("import_sources", {})

                    # Calculer dépendance
                    dependency_ratio = self.calculate_import_dependency(
                        imports, production, exports
                    )

                    # Calculer concentration fournisseurs
                    supplier_hhi = self.calculate_supplier_concentration(import_sources)
                    diversification = self.calculate_diversification_score(import_sources)

                    result["dependency_ratio"] = dependency_ratio
                    result["dependency_level"] = self.get_dependency_level(dependency_ratio)
                    result["supplier_hhi"] = supplier_hhi
                    result["diversification_score"] = diversification
                    result["risk_score"] = self.get_risk_score(dependency_ratio, supplier_hhi)
                    result["data_source"] = "COMTRADE"

                    # Top 5 fournisseurs
                    if import_sources:
                        total_imports = sum(import_sources.values())
                        sorted_suppliers = sorted(
                            import_sources.items(),
                            key=lambda x: x[1],
                            reverse=True
                        )[:5]

                        result["top_suppliers"] = [
                            {
                                "country": country,
                                "share": round((volume / total_imports) * 100, 2) if total_imports > 0 else 0,
                                "absolute": volume
                            }
                            for country, volume in sorted_suppliers
                        ]

                    self.logger.info(
                        f"[OK] COMTRADE: dépendance {dependency_ratio}% pour {material_code} "
                        f"({len(import_sources)} fournisseurs)"
                    )
                else:
                    self.logger.warning(f"[TRADE] COMTRADE indisponible pour {material_code}, fallback vers Eurostat")
                    # Fallback: continuer vers Eurostat (ne pas return, laisser la logique continuer)

            # 3. Récupérer depuis Eurostat si CN code fourni (fallback après COMTRADE)
            if not result["data_source"] and cn_code and self.eurostat_client:
                self.logger.info(f"[TRADE] Fallback Eurostat pour {material_code} (CN {cn_code})")

                # Appeler Eurostat
                eurostat_data = self.get_eurostat_trade_data(cn_code, region_code)

                if eurostat_data:
                    imports = eurostat_data.get("imports")
                    production = eurostat_data.get("production")
                    exports = eurostat_data.get("exports")
                    import_sources = eurostat_data.get("import_sources", {})

                    # Calculer dépendance
                    dependency_ratio = self.calculate_import_dependency(
                        imports, production, exports
                    )

                    # Calculer concentration fournisseurs
                    supplier_hhi = self.calculate_supplier_concentration(import_sources)
                    diversification = self.calculate_diversification_score(import_sources)

                    result["dependency_ratio"] = dependency_ratio
                    result["dependency_level"] = self.get_dependency_level(dependency_ratio)
                    result["supplier_hhi"] = supplier_hhi
                    result["diversification_score"] = diversification
                    result["risk_score"] = self.get_risk_score(dependency_ratio, supplier_hhi)
                    result["data_source"] = "EUROSTAT"

                    # Top 5 fournisseurs
                    if import_sources:
                        total_imports = sum(import_sources.values())
                        sorted_suppliers = sorted(
                            import_sources.items(),
                            key=lambda x: x[1],
                            reverse=True
                        )[:5]

                        result["top_suppliers"] = [
                            {
                                "country": country,
                                "share": round((volume / total_imports) * 100, 2) if total_imports > 0 else 0,
                                "absolute": volume
                            }
                            for country, volume in sorted_suppliers
                        ]
                else:
                    # Aucune estimation ne remplace la donnée : le résultat reste « ABSENT » (ci-dessous). L'ancien
                    # message annonçait des « estimations par défaut » qui n'existent plus depuis l'audit des données
                    # (journal du serveur, A18, 17/12/2026 : 9 218 fois en 30 jours).
                    self.logger.warning(f"[TRADE] Eurostat sans donnée pour {material_code} (CN {cn_code}) : "
                                        f"dépendance non mesurée")

            # 4. Aucune source : absente. L'ancienne « estimation » (dépendance = 50 + 45 × HHI du catalogue, risque
            #    = 40 + 55 × HHI) était une formule inventée présentée comme une mesure (audit du 16/10/2026, F5).
            if not result["data_source"]:
                result["data_source"] = "ABSENT"
                result["note"] = "Aucune donnée commerciale (COMTRADE, Eurostat) : dépendance non mesurée"

        except Exception as e:
            self.logger.error(f"Erreur analyse dépendance commerciale pour {material_code}: {e}")
            result["error"] = str(e)

        return result

    def get_eurostat_trade_data(
        self,
        cn_code: str,
        region: str = "EU27_2020",
        year: int = 2023
    ) -> Optional[Dict]:
        """
        Récupère données commerciales depuis Eurostat

        Args:
            cn_code: Code CN8 Eurostat (ex: "280530" pour terres rares)
            region: Zone (EU27_2020, FR, DE, etc.)
            year: Année

        Returns:
            Dict: {imports, production, exports, import_sources}
        """
        if not self.eurostat_client:
            self.logger.warning("Eurostat client non disponible")
            return None

        try:
            # Appeler la méthode get_trade_by_cn du client Eurostat
            trade_data = self.eurostat_client.get_trade_by_cn(
                cn_code=cn_code,
                region=region,
                year=year
            )

            if not trade_data or not trade_data.get('success'):
                self.logger.warning(f"Pas de données Eurostat pour CN {cn_code}")
                return None

            # Formater les données pour l'analyse de dépendance
            # Lot 7 (20/12/2026) : Comext répond enfin ; un flux non publié reste absent (jamais 0 par défaut)
            result = {
                'imports': trade_data.get('imports'),
                'exports': trade_data.get('exports'),
                'production': None,  # inconnue d'Eurostat : jamais 0 par défaut (audit F5)
                'import_sources': trade_data.get('import_sources') or {}
            }

            self.logger.info(f"[OK] Données Eurostat récupérées pour CN {cn_code}: "
                           f"Imports={result['imports']}, Sources={len(result['import_sources'])}")

            return result

        except Exception as e:
            self.logger.error(f"Erreur Eurostat API pour CN {cn_code}: {e}")
            return None

    def _get_comtrade_trade_data(
        self,
        cn_code: str,
        region_code: str = "EU27"
    ) -> Optional[Dict]:
        """
        Récupère données commerciales depuis COMTRADE

        Args:
            cn_code: Code HS (Harmonized System) - 6 chiffres (ex: "280530" pour terres rares)
            region_code: Code pays reporter (ISO3 ou EU27)

        Returns:
            Dict: {imports, exports, production, import_sources}
        """
        if not self.comtrade_client:
            self.logger.warning("COMTRADE client non disponible")
            return None

        try:
            # COMTRADE utilise des codes pays numériques, convertir ISO3 vers numérique
            # Note: ComtradeConnector gère la conversion interne
            # get_trade_by_cn gère EU27 (agrégation interne) et pays unique
            region = region_code if region_code else "EU27"

            comtrade_result = self.comtrade_client.get_trade_by_cn(
                cn_code=cn_code,
                region=region,
                year=_dt.now().year - 1
            )

            if not comtrade_result or not comtrade_result.get('success'):
                self.logger.warning(f"[COMTRADE] Pas de données pour CN {cn_code}")
                return None

            # Extraire données — structure retournée par get_trade_by_cn / _get_eu27_aggregate
            imports = comtrade_result.get('imports', 0)
            exports = comtrade_result.get('exports', 0)
            production = None  # COMTRADE ne fournit pas la production domestique : inconnue, pas 0 (audit F5)

            # Extraire top partenaires (fournisseurs imports)
            import_sources = comtrade_result.get('import_sources', {})

            result = {
                'imports': imports,
                'exports': exports,
                'production': production,
                'import_sources': import_sources,
                'comtrade_year': comtrade_result.get('year'),
                'comtrade_reporter': region_code
            }

            self.logger.info(
                f"[OK] COMTRADE récupéré pour {cn_code}: "
                f"Imports={imports}, Export={exports}, "
                f"Sources={len(import_sources)} pays"
            )

            return result

        except Exception as e:
            self.logger.error(f"[COMTRADE] Erreur pour CN {cn_code}: {e}")
            return None


# Seuils de criticité dépendance
DEPENDENCY_THRESHOLDS = {
    "STRATEGIC": 75,  # >75% = criticité stratégique
    "HIGH": 50,
    "MODERATE": 25,
    "LOW": 10
}
