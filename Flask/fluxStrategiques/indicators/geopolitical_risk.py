"""
Geopolitical Risk Indicator - Risque géopolitique pays producteurs

Architecture GEOPOL:
- Source: World Bank Worldwide Governance Indicators (WGI) - DÉJÀ INTÉGRÉ
- Indicateurs WGI utilisés:
  * Political Stability (PS): -2.5 (faible) à +2.5 (forte)
  * Government Effectiveness (GE)
  * Regulatory Quality (RQ)
  * Rule of Law (RL)
  * Control of Corruption (CC)

Enrichissement sanctions:
- OFAC, UE, ONU, DG Trésor via module security_governance
- Si un pays producteur est sous sanctions, son score de risque est boosté

Formule composite:
Risk_Score = f(PS, GE, RL) pondéré par parts de production + sanctions_boost
"""

from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

# Mapping codes ISO2 -> noms pays pour requetes sanctions
_ISO2_TO_COUNTRY_NAME = {
    "CN": "China", "RU": "Russia", "CD": "Congo", "MM": "Myanmar",
    "IR": "Iran", "KP": "North Korea", "SY": "Syria", "CU": "Cuba",
    "VE": "Venezuela", "ZW": "Zimbabwe", "BY": "Belarus", "SD": "Sudan",
    "LY": "Libya", "SO": "Somalia", "YE": "Yemen", "AF": "Afghanistan",
    "LB": "Lebanon", "NI": "Nicaragua", "ET": "Ethiopia", "ML": "Mali",
    "CF": "Central African Republic", "IQ": "Iraq", "HT": "Haiti",
    "AU": "Australia", "US": "United States", "CA": "Canada",
    "BR": "Brazil", "CL": "Chile", "PE": "Peru", "ZA": "South Africa",
    "IN": "India", "ID": "Indonesia", "PH": "Philippines", "MX": "Mexico",
    "AR": "Argentina", "MZ": "Mozambique", "GA": "Gabon", "GN": "Guinea",
    "NC": "New Caledonia", "PG": "Papua New Guinea", "MN": "Mongolia",
    "KZ": "Kazakhstan", "UZ": "Uzbekistan", "TJ": "Tajikistan",
}

# Cache sanctions (TTL 1h, evite de re-interroger les connecteurs a chaque materiau)
_sanctions_cache = {}
_sanctions_cache_ts = None


class GeopoliticalRiskIndicator:
    """Calcule le risque géopolitique basé sur la stabilité des pays producteurs"""

    # Pondérations des indicateurs WGI
    WGI_WEIGHTS = {
        "political_stability": 0.40,  # Poids fort: risque conflit/instabilité
        "government_effectiveness": 0.20,
        "rule_of_law": 0.25,
        "control_corruption": 0.15
    }

    # Boost sanctions applique au score de risque pays
    SANCTIONS_BOOST = 20  # points ajoutes si pays sous sanctions (cap a 100)

    def __init__(self, world_bank_client=None):
        """
        Args:
            world_bank_client: Client World Bank API (utilise WGI)
        """
        self.wb_client = world_bank_client
        self.logger = logging.getLogger(__name__)
        self._sanctions_loaded = False

    def normalize_wgi_score(self, wgi_value: float) -> float:
        """
        Normalise un score WGI (-2.5 à +2.5) en score 0-100

        Args:
            wgi_value: Score WGI brut

        Returns:
            float: Score normalisé (0=risque max, 100=risque min)
        """
        # WGI: -2.5 (pire) à +2.5 (meilleur)
        # Transformation: -2.5 -> 0, +2.5 -> 100
        normalized = ((wgi_value + 2.5) / 5.0) * 100
        return max(0, min(100, normalized))

    def calculate_country_risk(
        self,
        wgi_scores: Dict[str, float]
    ) -> float:
        """
        Calcule le risque pays composite à partir des scores WGI

        Args:
            wgi_scores: {
                "political_stability": -0.5,
                "government_effectiveness": 1.2,
                "rule_of_law": 0.8,
                "control_corruption": 0.3
            }

        Returns:
            float: Score de risque 0-100 (0=très sûr, 100=très risqué)
        """
        if not wgi_scores:
            self.logger.warning("Aucun score WGI fourni")
            return 50.0  # Risque neutre par défaut

        # Vérifier que wgi_scores est un dictionnaire
        if not isinstance(wgi_scores, dict):
            self.logger.warning(f"[WARN] wgi_scores invalide (type: {type(wgi_scores).__name__}), retour valeur par défaut")
            return 50.0

        # Normaliser chaque score WGI
        normalized_scores = {}
        for indicator, value in wgi_scores.items():
            if indicator in self.WGI_WEIGHTS:
                # Score normalisé (0=bon, 100=mauvais)
                stability_score = self.normalize_wgi_score(value)
                # Inverser: on veut un score de RISQUE
                risk_score = 100 - stability_score
                normalized_scores[indicator] = risk_score

        # Calculer score pondéré
        weighted_risk = sum(
            normalized_scores.get(indicator, 50.0) * weight
            for indicator, weight in self.WGI_WEIGHTS.items()
        )

        return round(weighted_risk, 2)

    def calculate_weighted_supply_risk(
        self,
        production_shares: Dict[str, float],
        country_risks: Dict[str, float]
    ) -> Optional[float]:
        """
        Calcule le risque géopolitique pondéré par production

        Args:
            production_shares: {country_code: market_share} (décimal)
            country_risks: {country_code: risk_score} (0-100)

        Returns:
            float: Risque pondéré 0-100
        """
        # Audit du 16/10/2026 (F6) : sans parts ni risques, 50 « neutre » ; un pays sans gouvernance mesurée comptait
        # 50. Désormais seuls les pays mesurés pèsent (parts renormalisées sur eux) ; aucun : risque inconnu (None).
        covered = {c: s for c, s in (production_shares or {}).items() if s and c in (country_risks or {})}
        total_share = sum(covered.values())
        if not total_share:
            return None

        weighted_risk = 0.0
        for country, share in covered.items():
            weighted_risk += country_risks[country] * share / total_share

        return round(weighted_risk, 2)

    def get_risk_level(self, risk_score: float) -> str:
        """Interprète le niveau de risque"""
        if risk_score < 20:
            return "VERY_LOW"
        elif risk_score < 40:
            return "LOW"
        elif risk_score < 60:
            return "MODERATE"
        elif risk_score < 80:
            return "HIGH"
        else:
            return "CRITICAL"

    def analyze_material(
        self,
        material_code: str,
        production_shares: Dict[str, float],
        wgi_data: Optional[Dict[str, Dict[str, float]]] = None,
        fallback_tension: Optional[str] = None
    ) -> Dict:
        """
        Analyse complète du risque géopolitique

        Args:
            material_code: Code matériau
            production_shares: {country: share}
            wgi_data: {country: {indicator: score}}
            fallback_tension: Niveau de tension du catalogue (MEDIUM, HIGH, etc.)

        Returns:
            Dict: Résultats analyse
        """
        result = {
            "material": material_code,
            "weighted_risk_score": None,
            "risk_score": None,
            "risk_level": None,
            "top_risk_countries": [],
            "sanctioned_producers": [],
            "sanctions_boost_applied": False,
            "data_source": None,
            "error": None
        }

        try:
            # Verifier les sanctions sur les pays producteurs
            sanctioned = self._check_producers_sanctions(production_shares)
            if sanctioned:
                result["sanctioned_producers"] = sanctioned
                result["sanctions_boost_applied"] = True

            # 1. Avec données WGI réelles
            if wgi_data:
                # Calculer risque par pays
                country_risks = {}
                for country, wgi_scores in wgi_data.items():
                    base_risk = self.calculate_country_risk(wgi_scores)
                    # Boost si pays sous sanctions
                    if country in [s["country_code"] for s in sanctioned]:
                        base_risk = min(100, base_risk + self.SANCTIONS_BOOST)
                    country_risks[country] = base_risk

                # Risque pondéré par production
                weighted_risk = self.calculate_weighted_supply_risk(
                    production_shares,
                    country_risks
                )

                result["weighted_risk_score"] = weighted_risk
                result["risk_score"] = weighted_risk
                result["risk_level"] = None if weighted_risk is None else self.get_risk_level(weighted_risk)
                result["data_source"] = (("WGI_REAL_DATA" + ("+SANCTIONS" if sanctioned else ""))
                                         if weighted_risk is not None else "ABSENT")
                _total = sum((production_shares or {}).values())
                result["wgi_coverage"] = round(sum(s for c, s in (production_shares or {}).items()
                                                   if c in country_risks) / _total, 3) if _total else None

                # Top pays à risque
                risk_contributions = []
                total_share = sum((production_shares or {}).values())
                for country, share in (production_shares or {}).items():
                    if total_share and country in country_risks:
                        contribution = (share / total_share) * country_risks[country]
                        is_sanctioned = country in [s["country_code"] for s in sanctioned]
                        risk_contributions.append({
                            "country": country,
                            "risk_score": country_risks[country],
                            "share": round(share / total_share * 100, 2),
                            "contribution": round(contribution, 2),
                            "sanctioned": is_sanctioned,
                        })

                result["top_risk_countries"] = sorted(
                    risk_contributions,
                    key=lambda x: x["contribution"],
                    reverse=True
                )[:5]

            # 2. Fallback: utiliser niveau de tension du catalogue
            elif fallback_tension:
                tension_scores = {
                    "LOW": 20,
                    "MEDIUM": 40,
                    "HIGH": 65,
                    "VERY_HIGH": 85,
                    "CRITICAL": 95
                }
                risk_score = tension_scores.get(fallback_tension.upper())
                # Boost sanctions meme en fallback
                if sanctioned and risk_score is not None:
                    max_share = max((s.get("production_share", 0) for s in sanctioned), default=0)
                    boost = self.SANCTIONS_BOOST * max_share
                    risk_score = min(100, risk_score + boost)
                result["weighted_risk_score"] = risk_score
                result["risk_score"] = risk_score
                result["risk_level"] = None if risk_score is None else self.get_risk_level(risk_score)
                result["data_source"] = ("CATALOG_ESTIMATE" + ("+SANCTIONS" if sanctioned else "")
                                         if risk_score is not None else "ABSENT")
                self.logger.info(f"[FALLBACK] Tension catalogue pour {material_code}: {fallback_tension} -> score {risk_score}")

            else:
                # Ni gouvernance mesurée ni tension du catalogue : risque inconnu. L'ancien repli (50, « DEFAULT_ESTIMATE »)
                # était une valeur inventée (audit du 16/10/2026, F6).
                self.logger.info(f"[GEO] Ni WGI ni tension catalogue pour {material_code} : risque inconnu")
                result["data_source"] = "ABSENT"

        except Exception as e:
            self.logger.error(f"Erreur analyse risque géopolitique pour {material_code}: {e}")
            result["error"] = str(e)

        return result

    def _check_producers_sanctions(
        self, production_shares: Dict[str, float]
    ) -> List[Dict]:
        """
        Verifie si les pays producteurs sont sous sanctions internationales.
        Utilise les connecteurs OFAC/UE/ONU du module security_governance.

        Args:
            production_shares: {country_code: share}

        Returns:
            Liste des pays producteurs sous sanctions avec details
        """
        import time as _time
        global _sanctions_cache, _sanctions_cache_ts

        if not production_shares:
            return []

        # Cache 1h pour eviter de surcharger les APIs sanctions
        now = _time.time()
        if _sanctions_cache_ts and (now - _sanctions_cache_ts) < 3600:
            cached_countries = _sanctions_cache
        else:
            cached_countries = self._load_sanctioned_countries()
            _sanctions_cache = cached_countries
            _sanctions_cache_ts = now

        if not cached_countries:
            return []

        sanctioned = []
        total_share = sum(production_shares.values()) or 1
        for country_code, share in production_shares.items():
            if country_code in cached_countries:
                sanctioned.append({
                    "country_code": country_code,
                    "country_name": _ISO2_TO_COUNTRY_NAME.get(country_code, country_code),
                    "production_share": round(share / total_share, 3),
                    "sanctions_sources": cached_countries[country_code],
                })

        if sanctioned:
            codes = [s["country_code"] for s in sanctioned]
            self.logger.info(f"[SANCTIONS] Pays producteurs sous sanctions: {codes}")

        return sanctioned

    def _load_sanctioned_countries(self) -> Dict[str, List[str]]:
        """
        Charge la liste des pays sous sanctions depuis les connecteurs.
        Retourne {country_code: [sources]}.
        """
        result = {}
        connectors = []

        try:
            from Flask.security_governance.ofac_sdn_connector import get_ofac_sdn_connector
            connectors.append(("OFAC", get_ofac_sdn_connector()))
        except Exception:
            pass
        try:
            from Flask.security_governance.eu_sanctions_connector import eu_sanctions_connector
            connectors.append(("UE", eu_sanctions_connector))
        except Exception:
            pass
        try:
            from Flask.security_governance.un_sanctions_connector import get_un_sanctions_connector
            connectors.append(("ONU", get_un_sanctions_connector()))
        except Exception:
            pass

        if not connectors:
            self.logger.debug("[SANCTIONS] Aucun connecteur sanctions disponible")
            return result

        # Mapping inverse nom -> code ISO2
        name_to_iso2 = {v.lower(): k for k, v in _ISO2_TO_COUNTRY_NAME.items()}

        for source_name, connector in connectors:
            try:
                data = connector.get_sanctions_list(limit=500)
                if not data or not data.get("success"):
                    continue
                for entry in data.get("sanctions", []):
                    country_name = (entry.get("pays") or entry.get("country") or "").strip()
                    if not country_name:
                        continue
                    iso2 = name_to_iso2.get(country_name.lower())
                    if iso2:
                        if iso2 not in result:
                            result[iso2] = []
                        if source_name not in result[iso2]:
                            result[iso2].append(source_name)
            except Exception as e:
                self.logger.debug(f"[SANCTIONS] Erreur {source_name}: {e}")

        if result:
            self.logger.info(f"[SANCTIONS] {len(result)} pays sous sanctions charges")

        return result

    def get_wgi_data_from_world_bank(
        self,
        country_codes: List[str],
        year: int = 2023
    ) -> Optional[Dict[str, Dict[str, float]]]:
        """
        Récupère données WGI depuis World Bank API

        Args:
            country_codes: Liste codes ISO3
            year: Année

        Returns:
            Dict: {country: {indicator: score}}
        """
        if not self.wb_client:
            self.logger.warning("World Bank client non disponible")
            return None

        try:
            # Délégation au data_collector qui sait déjà faire les appels WB
            from ..data_collector import FluxStrategiquesDataCollector
            collector = FluxStrategiquesDataCollector(world_bank_client=self.wb_client)
            governance_scores = collector.get_wgi_governance_scores(country_codes, year)

            if governance_scores:
                self.logger.info(
                    f"[OK] WGI récupéré pour {len(governance_scores)} pays "
                    f"(année cible: {year})"
                )
                return governance_scores
            else:
                self.logger.warning(f"Aucune donnée WGI retournée pour {country_codes}")
                return None

        except Exception as e:
            self.logger.error(f"Erreur World Bank WGI API: {e}")
            return None


# Mapping tensions géopolitiques -> scores numériques
GEOPOLITICAL_TENSION_MAP = {
    "LOW": 20,
    "MEDIUM": 40,
    "HIGH": 65,
    "VERY_HIGH": 85,
    "CRITICAL": 95,
    "EXTREME": 98
}
