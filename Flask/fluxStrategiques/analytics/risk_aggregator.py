"""
Supply Risk Aggregator - Agrégation multi-dimensionnelle du risque d'approvisionnement

Architecture GEOPOL Analytics:
- Combinaison de 4 indicateurs principaux
- Pondération configurable par profil utilisateur
- Architecture RAG-ready pour intégration future IA GGUF

Différenciation vs autres approches:
- Utilise APIs GEOPOL existantes (World Bank, Eurostat, yFinance)
- Focus terres rares + semi-conducteurs (pas dans méthodes existantes)
- Intégration temps réel avec module boursier
"""

from typing import Dict, Optional, List
import copy
import logging
import time
from datetime import datetime

from ..indicators.hhi import SupplyConcentrationIndicator
from ..indicators.geopolitical_risk import GeopoliticalRiskIndicator
from ..indicators.price_volatility import PriceVolatilityIndicator
from ..indicators.trade_dependency import TradeDependencyIndicator
from ..materials import STRATEGIC_MATERIALS
from .. import data_collector as _collector
from ..data_collector import FluxStrategiquesDataCollector, bounded_stage, is_country_code
from Flask.utils.redis_cache import redis_get as _rc_get
from ..gdelt_severity import measured_score

logger = logging.getLogger(__name__)


# Classes de provenance des indicateurs (audit du 16/10/2026)
_MEASURED = ("REAL_DATA", "WGI_REAL_DATA", "PRICE_HISTORY", "YFINANCE_REAL", "TRADE_DATA", "COMTRADE", "EUROSTAT",
             "GDELT", "RSS")


def summarize_provenance(provenance: Dict[str, str]) -> str:
    """« mesuré a/n, catalogue b/n, absent c/n » à partir des data_source de chaque indicateur."""
    n = len(provenance)
    absent = sum(1 for v in provenance.values() if v == "ABSENT")
    catalog = sum(1 for v in provenance.values() if v != "ABSENT" and "CATALOG" in v)
    measured = n - absent - catalog
    return f"mesuré {measured}/{n}, catalogue {catalog}/{n}, absent {absent}/{n}"


class AcademicFormulaEngine:
    """
    Moteur de formules académiques pour calculs de risque

    Prêt pour orchestration future avec IA GGUF:
    - compute(): utilise formules mathématiques
    - Future: compute_hybrid(): combine formules + inférence IA
    """

    # Pondérations par défaut (profil standard) — 5 dimensions
    DEFAULT_WEIGHTS = {
        "concentration": 0.25,        # HHI production
        "geopolitical": 0.25,         # Stabilité pays producteurs
        "price_volatility": 0.20,     # Volatilité prix
        "trade_dependency": 0.15,     # Dépendance imports
        "media_intelligence": 0.15    # Fusion GDELT + RSS
    }

    # Profils alternatifs
    ANALYST_WEIGHTS = {
        "concentration": 0.20,
        "geopolitical": 0.30,  # Focus géopolitique
        "price_volatility": 0.15,
        "trade_dependency": 0.15,
        "media_intelligence": 0.20  # Plus d'importance aux signaux médias
    }

    FINANCIAL_WEIGHTS = {
        "concentration": 0.15,
        "geopolitical": 0.15,
        "price_volatility": 0.35,  # Focus financier
        "trade_dependency": 0.20,
        "media_intelligence": 0.15
    }

    def __init__(self, weight_profile: str = "default"):
        """
        Args:
            weight_profile: "default", "analyst", ou "financial"
        """
        self.weights = self._get_weights(weight_profile)
        self.logger = logging.getLogger(__name__)

    def _get_weights(self, profile: str) -> Dict[str, float]:
        """Récupère les pondérations selon le profil"""
        profiles = {
            "default": self.DEFAULT_WEIGHTS,
            "analyst": self.ANALYST_WEIGHTS,
            "financial": self.FINANCIAL_WEIGHTS
        }
        return profiles.get(profile, self.DEFAULT_WEIGHTS)

    def compute_composite_score(
        self,
        indicator_scores: Dict[str, float]
    ) -> float:
        """
        Calcule le score composite pondéré

        Args:
            indicator_scores: {
                "concentration": 75.0,
                "geopolitical": 65.0,
                "price_volatility": 80.0,
                "trade_dependency": 70.0
            }

        Returns:
            float: Score composite 0-100
        """
        composite = 0.0
        weights_used = 0.0

        for indicator, weight in self.weights.items():
            if indicator in indicator_scores and indicator_scores[indicator] is not None:
                composite += indicator_scores[indicator] * weight
                weights_used += weight

        # Aucun indicateur : score inconnu (il valait 0,0, soit « très faible » ; audit du 16/10/2026)
        if weights_used <= 0:
            return None
        # Normaliser si tous les indicateurs ne sont pas disponibles (la couverture est publiée dans le rapport)
        if weights_used < 1.0:
            composite = composite / weights_used

        return round(composite, 2)

    def get_risk_category(self, composite_score: Optional[float]) -> str:
        """Catégorise le niveau de risque global"""
        if composite_score is None:
            return "INCONNU"
        if composite_score < 20:
            return "TRÈS FAIBLE"
        elif composite_score < 40:
            return "FAIBLE"
        elif composite_score < 60:
            return "MODÉRÉ"
        elif composite_score < 80:
            return "ÉLEVÉ"
        else:
            return "CRITIQUE"

    def identify_main_risk_drivers(
        self,
        indicator_scores: Dict[str, float]
    ) -> List[Dict]:
        """
        Identifie les principaux facteurs de risque

        Returns:
            List[Dict]: Facteurs triés par importance
        """
        drivers = []
        for indicator, score in indicator_scores.items():
            if score is not None:
                contribution = score * self.weights.get(indicator, 0)
                drivers.append({
                    "indicator": indicator,
                    "score": score,
                    "weight": self.weights.get(indicator, 0),
                    "contribution": round(contribution, 2)
                })

        # Trier par contribution
        drivers.sort(key=lambda x: x["contribution"], reverse=True)
        return drivers


class SupplyRiskAggregator:
    """
    Agrégateur principal - Orchestration des indicateurs

    Architecture modulaire prête pour RAG:
    - academic_engine: Formules mathématiques
    - ai_engine: Futur moteur IA GGUF (Phase ultérieure)
    """

    def __init__(
        self,
        db_manager=None,
        world_bank_client=None,
        eurostat_client=None,
        yfinance_client=None,
        gdelt_client=None,
        alpha_vantage_client=None,
        fred_client=None,
        comtrade_client=None,
        akshare_client=None,  # NOUVEAU: marchés asiatiques
        rss_enricher=None,
        weight_profile: str = "default",
        api_caller=None,  # NOUVEAU: PrioritizedAPICaller pour optimisation
        geo_narrative_analyzer=None,  # Phase 3: patterns transnationaux
        rag_pipeline=None,  # Phase 3: contexte RAG
    ):
        """
        Args:
            db_manager: Database manager GEOPOL
            world_bank_client: Client World Bank API
            eurostat_client: Client Eurostat API
            yfinance_client: Client yFinance / module boursier
            gdelt_client: Client GDELT pour données géopolitiques temps réel
            alpha_vantage_client: Client Alpha Vantage pour commodités et ETFs
            fred_client: Client FRED pour indicateurs macro US
            comtrade_client: Client UN COMTRADE pour données commerce international
            akshare_client: Client AKShare pour marchés chinois (optionnel)
            rss_enricher: RSSMaterialEnricher pour signaux RSS
            weight_profile: Profil de pondération
            api_caller: PrioritizedAPICaller pour optimisation des appels (optionnel)
        """
        self.db_manager = db_manager
        self.alpha_vantage_client = alpha_vantage_client
        self.fred_client = fred_client
        self.comtrade_client = comtrade_client
        self.gdelt_client = gdelt_client
        self.rss_enricher = rss_enricher

        # Initialiser le collecteur de données
        self.data_collector = FluxStrategiquesDataCollector(
            world_bank_client=world_bank_client,
            eurostat_client=eurostat_client,
            yfinance_client=yfinance_client,
            comtrade_client=comtrade_client,
            akshare_client=akshare_client,  # NOUVEAU
            api_caller=api_caller,  # NOUVEAU: injection pour optimisation
        )

        # Initialiser les indicateurs
        self.hhi_indicator = SupplyConcentrationIndicator(world_bank_client=world_bank_client, gdelt_client=gdelt_client)
        self.geopolitical_indicator = GeopoliticalRiskIndicator(world_bank_client)
        self.volatility_indicator = PriceVolatilityIndicator(yfinance_client)
        self.dependency_indicator = TradeDependencyIndicator(
            eurostat_client=eurostat_client,
            comtrade_client=comtrade_client
        )

        # Moteur de formules académiques
        self.academic_engine = AcademicFormulaEngine(weight_profile)

        # Futur: Moteur IA GGUF (Phase ultérieure)
        self.ai_engine = None  # TODO: RAG orchestrator

        self.logger = logging.getLogger(__name__)

        # Phase 3: Intelligence croisée (patterns transnationaux + RAG)
        self.intelligence_crossover = None
        if geo_narrative_analyzer or rag_pipeline:
            try:
                from ..intelligence_crossover import IntelligenceCrossover
                self.intelligence_crossover = IntelligenceCrossover(
                    geo_narrative_analyzer=geo_narrative_analyzer,
                    rag_pipeline=rag_pipeline,
                )
                self.logger.info("[OK] IntelligenceCrossover activé (narratif + RAG)")
            except Exception as e:
                self.logger.warning(f"[WARN] IntelligenceCrossover indisponible: {e}")

    def analyze_material_risk(
        self,
        material_code: str,
        region: str = "EU27",
        method: str = "academic"
    ) -> Dict:
        """
        Analyse complète du risque pour un matériau

        Args:
            material_code: Code matériau (ex: "NEODYMIUM")
            region: Zone géographique
            method: "academic" (formules) ou "ai" (futur) ou "hybrid" (futur)

        Returns:
            Dict: Rapport d'analyse complet
        """
        self.logger.info(f"Analyse risque pour {material_code} ({region})")

        # Récupérer les métadonnées du matériau
        material_info = STRATEGIC_MATERIALS.get(material_code)
        if not material_info:
            return {
                "error": f"Matériau {material_code} non trouvé dans le catalogue",
                "available_materials": list(STRATEGIC_MATERIALS.keys())
            }

        report = {
            "material_code": material_code,
            "material_name": material_code,  # TODO: Ajouter nom complet dans catalogue
            "region": region,
            "analysis_timestamp": datetime.now().isoformat(),
            "method": method,
            "category": material_info.get("category"),
            "criticality": material_info.get("criticality"),
            "indicators": {},
            "composite_score": None,
            "risk_category": None,
            "risk_drivers": [],
            "recommendations": []
        }

        try:
            # [OK] PHASE 2: Collecte de données réelles depuis APIs
            self.logger.info(f"[SEARCH] Collecte données réelles pour {material_code}...")
            reference_shares = self._get_production_shares(material_code, material_info)
            # Gouvernance (WGI) aussi pour les pays des parts de référence, pas seulement la liste du catalogue. Une part
            # résiduelle (« other ») n'est pas un pays : demandée à la Banque mondiale, elle rendait « The provided
            # parameter value is not valid » (1 245 fois en 3 jours, commande T8 du 20/12/2026 ; lot 8)
            collect_info = dict(material_info, main_producers=list(dict.fromkeys(
                list(material_info.get("main_producers") or [])
                + [c for c in reference_shares if is_country_code(c)])))
            real_data = self.data_collector.get_comprehensive_data(
                material_code, collect_info, region
            )

            report["data_sources_used"] = real_data.get("data_sources", [])
            report["real_data_available"] = len(real_data.get("data_sources", [])) > 0

            # 1. Analyser HHI (Concentration production)
            production_data = real_data.get("production_data")
            hhi_result = self.hhi_indicator.analyze_material(
                material_code,
                production_data=production_data,  # [OK] Données réelles
                fallback_hhi=material_info.get("supply_concentration_hhi"),
                main_producers=material_info.get("main_producers"),
                reference_shares=reference_shares,
            )
            report["indicators"]["concentration"] = hhi_result

            # 2. Analyser risque géopolitique
            wgi_data = real_data.get("governance_data")
            geo_result = self.geopolitical_indicator.analyze_material(
                material_code,
                production_shares=reference_shares,
                wgi_data=wgi_data,  # [OK] Données réelles
                fallback_tension=material_info.get("geopolitical_tension")
            )
            report["indicators"]["geopolitical"] = geo_result

            # 3. Analyser volatilité prix
            price_history = real_data.get("price_data")
            vol_result = self.volatility_indicator.analyze_material(
                material_code,
                ticker_symbols=material_info.get("yfinance_proxies"),
                price_history=price_history,  # [OK] Données réelles
                fallback_volatility=material_info.get("price_volatility_index")
            )
            report["indicators"]["price_volatility"] = vol_result

            # Le plancher du catalogue qui relevait la volatilité mesurée (« catalog_floor ») est retiré : une mesure
            # remplacée par une constante est une valeur fabriquée (audit du 16/10/2026, F7). La mesure vient d'un
            # indicateur boursier approché : c'est publié, et les prix réels des matières sont le lot V3.
            if vol_result.get("data_source") in ("PRICE_HISTORY", "YFINANCE_REAL"):
                vol_result["proxy"] = [src for src in real_data.get("data_sources", []) if src.startswith("yfinance:")]

            # 4. Analyser dépendance commerciale
            trade_data = real_data.get("trade_data")
            dep_result = self.dependency_indicator.analyze_material(
                material_code,
                region_code=region,
                trade_data=trade_data,  # [OK] Données réelles
                cn_code=material_info.get("eurostat_cn_code")
            )

            # L'ancien repli remplaçait le HHI des fournisseurs de l'UE (absent) par le HHI de production du catalogue
            # et présentait les producteurs mondiaux comme fournisseurs : deux grandeurs différentes. Le HHI des
            # fournisseurs reste absent tant que COMTRADE n'est pas interrogé par partenaire (lot V3).

            report["indicators"]["trade_dependency"] = dep_result

            # Durées et délais dépassés des étapes (addendum 144, § 8), publiés avec le rapport
            timings = dict(real_data.get("timings") or {})
            timeouts = list(real_data.get("timeouts") or [])
            report["timings"], report["timeouts"] = timings, timeouts

            # 5. Calculer signal media_intelligence (GDELT + RSS), dans le délai d'une étape. Il ne dépend pas de la
            #    région : calculé une fois par matériau et réutilisé une heure pour ses trois régions, délai dépassé
            #    compris (relevé A9 du 07/12/2026 : l'étape la plus lente, 15 à 43 s, refaite pour chaque région)
            store = self.__dict__.setdefault("_media_memo", {})     # aussi pour une instance créée sans __init__
            memo = store.get(material_code)
            if memo and time.monotonic() - memo["at"] < _collector.MATERIAL_MEMO_S:
                media_score = copy.deepcopy(memo["score"])
                if memo["cut"]:
                    timeouts.append("medias")
                report["media_memo"] = True
            else:
                cut_before = len(timeouts)
                media_score = bounded_stage("medias", lambda: self._compute_media_intelligence(material_code),
                                            timings, timeouts)
                store[material_code] = {"at": time.monotonic(), "score": copy.deepcopy(media_score),
                                        "cut": len(timeouts) > cut_before}
                report["media_memo"] = False
            report["indicators"]["media_intelligence"] = media_score    # None si aucune source (plus de 50 neutre)

            # 6. Calculer score composite (5 dimensions)
            indicator_scores = {
                "concentration": hhi_result.get("risk_score"),
                "geopolitical": geo_result.get("weighted_risk_score"),
                "price_volatility": vol_result.get("risk_score"),
                "trade_dependency": dep_result.get("risk_score"),
                "media_intelligence": media_score.get("risk_score") if media_score else None,
            }

            composite_score = self.academic_engine.compute_composite_score(indicator_scores)
            report["composite_score"] = composite_score
            report["risk_category"] = self.academic_engine.get_risk_category(composite_score)

            # Provenance réelle de chaque indicateur (l'étiquette « live_apis » couvrait tout, audit F9)
            report["provenance"] = {
                name: ((report["indicators"].get(name) or {}).get("data_source") or "ABSENT")
                if indicator_scores.get(name) is not None else "ABSENT"
                for name in indicator_scores
            }
            report["coverage"] = round(sum(self.academic_engine.weights.get(n, 0)
                                           for n, v in indicator_scores.items() if v is not None), 3)
            report["data_source"] = summarize_provenance(report["provenance"])

            # 7. Identifier facteurs principaux
            report["risk_drivers"] = self.academic_engine.identify_main_risk_drivers(indicator_scores)

            # 8. Phase 3: Enrichissement narratif (patterns transnationaux + RAG)
            if self.intelligence_crossover:
                try:
                    from ..intelligence_crossover import apply_narrative_boost
                    # Sur une copie : un enrichissement hors délai finit en arrière-plan sans toucher au rapport
                    draft = copy.deepcopy(report)
                    boosted = bounded_stage("narratif", lambda: apply_narrative_boost(
                        draft, self.intelligence_crossover, days=7), timings, timeouts)
                    if boosted is not None:
                        report = boosted
                        report["timings"], report["timeouts"] = timings, timeouts
                    if report.get("narrative_enrichment", {}).get("boost", 0) > 0:
                        # Recalculer les drivers avec le score ajusté
                        composite_score = report["composite_score"]
                except Exception as e:
                    self.logger.debug(f"[CROSSOVER] Enrichissement narratif ignoré: {e}")

            # 9. Générer recommandations
            report["recommendations"] = self._generate_recommendations(
                material_code,
                material_info,
                composite_score,
                report["risk_drivers"]
            )

        except Exception as e:
            self.logger.error(f"Erreur analyse {material_code}: {e}")
            report["error"] = str(e)

        return report

    def _compute_media_intelligence(self, material_code: str) -> Optional[Dict]:
        """
        Fusionne les signaux GDELT et RSS pour produire un score media_intelligence.

        Fusion pondérée : GDELT * 0.5 + RSS * 0.5 quand les deux sont disponibles,
        sinon l'un ou l'autre seul.
        """
        gdelt_score = None
        rss_score = None
        sources = []

        # Signal GDELT — Redis cache en priorité (pre-warmé par precompute_flux_gdelt_signals)
        if self.gdelt_client:
            try:
                # 1. Cache Redis+tier2 flux:gdelt:risk:{code} (TTL 8h). Une entrée présente dont le score est absent (ton non
                #    mesuré) est une réponse : on n'appelle pas l'API en direct pour la remplacer à chaque lecture.
                cached = None
                try:
                    cached = _rc_get(f"flux:gdelt:risk:{material_code}")
                except Exception:
                    pass  # Redis indisponible — fallback direct
                if cached:
                    gdelt_score = measured_score(cached)
                    if gdelt_score is not None:
                        sources.append('GDELT')
                        self.logger.debug(
                            "[MEDIA] GDELT %s depuis Redis cache (score=%s)",
                            material_code, gdelt_score
                        )
                else:
                    # 2. Fallback appel direct si cache absent
                    gdelt_score = measured_score(self.gdelt_client.get_geopolitical_risk(material_code, days=30))
                    if gdelt_score is not None:
                        sources.append('GDELT')
            except Exception as e:
                self.logger.debug(f"[MEDIA] GDELT indisponible pour {material_code}: {e}")

        # Signal RSS
        if self.rss_enricher:
            try:
                rss_data = self.rss_enricher.get_material_rss_signal(material_code, days=30)
                if rss_data and rss_data.get('metrics', {}).get('risk_indicator') is not None:
                    rss_score = rss_data['metrics']['risk_indicator']
                    sources.append('RSS')
            except Exception as e:
                self.logger.debug(f"[MEDIA] RSS indisponible pour {material_code}: {e}")

        # GDELT tone=0.0 → signal absent, pas risque nul
        if gdelt_score is not None and gdelt_score == 0 and 'GDELT' in sources:
            gdelt_score = None
            sources.remove('GDELT')

        # Fusion
        if gdelt_score is not None and rss_score is not None:
            final_score = gdelt_score * 0.5 + rss_score * 0.5
        elif gdelt_score is not None:
            final_score = gdelt_score
        elif rss_score is not None:
            final_score = rss_score
        else:
            # Aucune source : signal absent. Le 50 « BASELINE » entrait dans le composite comme une mesure (audit F8).
            return None

        return {
            "risk_score": round(final_score, 1),
            "data_source": "+".join(sources),
            "gdelt_score": round(gdelt_score, 1) if gdelt_score is not None else None,
            "rss_score": round(rss_score, 1) if rss_score is not None else None,
        }

    def _get_production_shares(self, material_code: str, material_info: Dict) -> Dict[str, float]:
        """
        Parts de production mondiale de référence (chaînes de dépendance : USGS MCS 2025, CNRS, AIE), en fraction.

        Audit du 16/10/2026 (F6) : les parts étaient fabriquées à partir du HHI du catalogue (√HHI pour le premier
        producteur, reste uniforme) alors que les parts sourcées existent. Sans chaîne pour ce matériau : {} (aucune
        part inventée).
        """
        try:
            from ..materials.dependency_chains import get_material
            chain = get_material(material_code) or {}
        except Exception:
            chain = {}
        producers = ((chain.get("mining") or {}).get("top_producers")) or {}
        return {country: round(pct / 100.0, 4) for country, pct in producers.items() if pct}

    def _generate_recommendations(
        self,
        material_code: str,
        material_info: Dict,
        composite_score: float,
        risk_drivers: List[Dict]
    ) -> List[str]:
        """Génère des recommandations basées sur l'analyse"""
        recommendations = []

        # Recommandations selon score global
        if composite_score > 75:
            recommendations.append("URGENCE: Risque d'approvisionnement critique - Diversifier immédiatement les sources")

        # Recommandations selon facteurs principaux
        if risk_drivers:
            top_driver = risk_drivers[0]

            if top_driver["indicator"] == "concentration" and top_driver["score"] > 70:
                recommendations.append("Forte concentration de production - Explorer des producteurs alternatifs")

            if top_driver["indicator"] == "geopolitical" and top_driver["score"] > 70:
                recommendations.append("Instabilité géopolitique majeure - Constituer un stock stratégique")

            if top_driver["indicator"] == "price_volatility" and top_driver["score"] > 70:
                recommendations.append("Volatilité prix élevée - Envisager des contrats long terme à prix fixe")

            if top_driver["indicator"] == "trade_dependency" and top_driver["score"] > 70:
                recommendations.append("Forte dépendance import - Investiguer production locale ou recyclage")

        # Recommandations spécifiques selon matériau
        if material_info.get("green_tech_importance") == "CRITICAL":
            recommendations.append("Matériau critique pour transition énergétique - Priorité stratégique nationale")

        if "export_restrictions" in material_info:
            recommendations.append(f"[WARN] Restrictions export actives - Sécuriser approvisionnements avant {material_info['export_restrictions'].get('CN', 'date inconnue')}")

        if not recommendations:
            recommendations.append("Situation sous contrôle - Maintenir surveillance régulière")

        return recommendations

    def get_dashboard_summary(self, region: str = "EU27") -> Dict:
        """
        Génère un résumé pour dashboard (top matériaux à risque)

        Returns:
            Dict: Résumé exécutif
        """
        summary = {
            "region": region,
            "timestamp": datetime.now().isoformat(),
            "total_materials": len(STRATEGIC_MATERIALS),
            "critical_materials": [],
            "high_risk_materials": [],
            "moderate_risk_materials": [],
            "statistics": {
                "avg_risk_score": 0,
                "materials_by_category": {}
            }
        }

        # Analyser rapidement tous les matériaux (avec fallback uniquement)
        all_scores = []
        for material_code in STRATEGIC_MATERIALS.keys():
            try:
                result = self.analyze_material_risk(material_code, region, method="academic")
                score = result.get("composite_score", 0)
                all_scores.append(score)

                material_summary = {
                    "code": material_code,
                    "score": score,
                    "category": result.get("risk_category"),
                    "criticality": result.get("criticality")
                }

                if score >= 80:
                    summary["critical_materials"].append(material_summary)
                elif score >= 60:
                    summary["high_risk_materials"].append(material_summary)
                elif score >= 40:
                    summary["moderate_risk_materials"].append(material_summary)

            except Exception as e:
                self.logger.error(f"Erreur analyse dashboard {material_code}: {e}")

        # Statistiques
        if all_scores:
            summary["statistics"]["avg_risk_score"] = round(sum(all_scores) / len(all_scores), 1)

        # Trier par score décroissant
        summary["critical_materials"].sort(key=lambda x: x["score"], reverse=True)
        summary["high_risk_materials"].sort(key=lambda x: x["score"], reverse=True)

        return summary
