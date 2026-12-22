# -*- coding: utf-8 -*-
"""
FluxStrategiques — Intelligence croisee (Phase 3)

Connecte les outils existants du logiciel au module Flux Strategiques :
  3.1 GeoNarrativeAnalyzer : patterns transnationaux → boost risque materiaux
  3.2 RAG/FAISS : contexte documentaire pour enrichir les alertes

Principes :
  - Mapping pays producteurs ↔ materiaux (bidirectionnel)
  - Quand un pattern transnational implique des pays producteurs,
    le risque des materiaux concernes est booste
  - Le RAG produit un resume contextuel sur demande (pas systematique)
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ======================================================================
# Mapping pays → materiaux dont ils sont producteurs majeurs
# Source : catalogues STRATEGIC_MATERIALS (main_producers)
# ======================================================================

COUNTRY_TO_MATERIALS = {
    # Chine — quasi-monopole sur terres rares, gallium, germanium, graphite
    "CN": [
        "NEODYMIUM", "DYSPROSIUM", "TERBIUM", "EUROPIUM", "LANTHANUM",
        "CERIUM", "PRASEODYMIUM", "GALLIUM", "GERMANIUM", "SILICON",
        "GRAPHITE", "MANGANESE", "INDIUM", "TELLURIUM",
    ],
    # Australie — lithium, terres rares (Lynas)
    "AU": ["LITHIUM", "NEODYMIUM", "COBALT", "MANGANESE", "COPPER"],
    # RDC — cobalt (70% mondial)
    "CD": ["COBALT", "COPPER", "MANGANESE"],
    # Chili / Argentine — lithium (triangle)
    "CL": ["LITHIUM", "COPPER"],
    "AR": ["LITHIUM"],
    # Russie — nickel, palladium, gallium
    "RU": ["NICKEL", "GALLIUM", "COPPER", "COBALT", "SILICON"],
    # Afrique du Sud — manganese, chrome
    "ZA": ["MANGANESE", "NICKEL", "COBALT"],
    # Indonesie — nickel
    "ID": ["NICKEL", "COPPER"],
    # Philippines — nickel
    "PH": ["NICKEL", "COPPER"],
    # Bresil — niobium, graphite
    "BR": ["GRAPHITE", "MANGANESE", "NICKEL"],
    # Perou — cuivre
    "PE": ["COPPER"],
    # Myanmar — terres rares
    "MM": ["NEODYMIUM", "DYSPROSIUM", "TERBIUM"],
    # USA — semi-conducteurs (si tension)
    "US": ["SILICON", "LITHIUM", "COPPER"],
    # Inde
    "IN": ["MANGANESE", "GRAPHITE", "SILICON"],
    # Mexique
    "MX": ["COPPER", "MANGANESE"],
    # Gabon
    "GA": ["MANGANESE"],
    # Guinee
    "GN": ["COBALT"],
    # Nouvelle-Caledonie
    "NC": ["NICKEL", "COBALT"],
    # Mozambique
    "MZ": ["GRAPHITE"],
    # Madagascar
    "MG": ["GRAPHITE", "NICKEL", "COBALT"],
    # Canada
    "CA": ["NICKEL", "COPPER", "COBALT"],
    # Japon / Taiwan — semi-conducteurs downstream
    "JP": ["SILICON", "GERMANIUM"],
    "TW": ["SILICON", "GALLIUM"],
}


class IntelligenceCrossover:
    """
    Pont entre GeoNarrativeAnalyzer, RAG Pipeline et Flux Strategiques.

    Usage :
      crossover = IntelligenceCrossover(geo_narrative_analyzer, rag_pipeline)
      boosts = crossover.get_material_risk_boosts(days=7)
      # → {"NEODYMIUM": {"boost": 12, "patterns": [...], "countries": ["CN","MM"]}, ...}

      context = crossover.get_alert_context("LITHIUM shortage Chile")
      # → "Resume contextuel de 3 documents pertinents..."
    """

    # Poids du boost par pattern (cap a 25 points)
    BOOST_PER_PATTERN = 3       # points par pattern impliquant le pays
    BOOST_PER_COUNTRY = 5       # points par pays producteur implique
    MAX_BOOST = 25              # cap du boost total par materiau

    def __init__(
        self,
        geo_narrative_analyzer=None,
        rag_pipeline=None,
    ):
        self.geo_analyzer = geo_narrative_analyzer
        self.rag_pipeline = rag_pipeline

    def get_material_risk_boosts(
        self,
        days: int = 7,
        min_countries: int = 2,
        min_strength: int = 3,
    ) -> Dict[str, Dict[str, Any]]:
        """
        Analyse les patterns transnationaux et calcule un boost de risque
        pour chaque materiau dont les pays producteurs sont impliques.

        Args:
            days: Fenetre d'analyse en jours
            min_countries: Nombre minimum de pays pour un pattern
            min_strength: Force minimale du pattern (0-10) pour le considerer

        Returns:
            {material_code: {"boost": float, "patterns": [...], "countries": [...]}}
        """
        if not self.geo_analyzer:
            logger.debug("[CROSSOVER] GeoNarrativeAnalyzer non disponible")
            return {}

        try:
            patterns = self.geo_analyzer.detect_transnational_patterns(
                days=days, min_countries=min_countries
            )
        except Exception as e:
            logger.error(f"[CROSSOVER] Erreur detect_transnational_patterns: {e}")
            return {}

        if not patterns:
            logger.debug("[CROSSOVER] Aucun pattern transnational detecte")
            return {}

        # Accumuler les boosts par materiau
        material_boosts: Dict[str, Dict[str, Any]] = {}

        for pattern in patterns:
            strength = pattern.get("strength", 0)
            if strength < min_strength:
                continue

            countries = pattern.get("countries", [])
            pattern_text = pattern.get("pattern", "")

            # Trouver les materiaux affectes via les pays du pattern
            affected_materials = set()
            for country_code in countries:
                materials = COUNTRY_TO_MATERIALS.get(country_code, [])
                for mat in materials:
                    affected_materials.add(mat)

            if not affected_materials:
                continue

            for mat in affected_materials:
                if mat not in material_boosts:
                    material_boosts[mat] = {
                        "boost": 0,
                        "patterns": [],
                        "countries": set(),
                        "pattern_count": 0,
                    }

                entry = material_boosts[mat]
                entry["boost"] += self.BOOST_PER_PATTERN
                entry["patterns"].append({
                    "text": pattern_text[:120],
                    "strength": strength,
                    "countries": countries,
                    "occurrences": pattern.get("total_occurrences", 0),
                })
                entry["countries"].update(
                    c for c in countries if c in COUNTRY_TO_MATERIALS
                    and mat in COUNTRY_TO_MATERIALS[c]
                )
                entry["pattern_count"] += 1

        # Ajouter le boost par pays distinct et capper
        for mat, entry in material_boosts.items():
            entry["boost"] += len(entry["countries"]) * self.BOOST_PER_COUNTRY
            entry["boost"] = min(entry["boost"], self.MAX_BOOST)
            entry["boost"] = round(entry["boost"], 1)
            entry["countries"] = sorted(entry["countries"])
            # Limiter le nombre de patterns retournes
            entry["patterns"] = entry["patterns"][:5]

        logger.info(
            f"[CROSSOVER] {len(material_boosts)} materiaux avec boost narratif "
            f"(patterns analyses: {len(patterns)})"
        )

        return material_boosts

    def get_alert_context(
        self,
        query: str,
        top_k: int = 3,
        sources: Optional[List[str]] = None,
    ) -> Optional[str]:
        """
        Utilise le RAG/FAISS pour produire un resume contextuel
        a partir des documents indexes.

        Args:
            query: Requete de recherche (ex: "lithium shortage Chile")
            top_k: Nombre de documents a utiliser
            sources: Domaines FAISS a interroger (None = tous)

        Returns:
            Contexte formate (texte) ou None si RAG indisponible
        """
        if not self.rag_pipeline:
            logger.debug("[CROSSOVER] RAG pipeline non disponible")
            return None

        try:
            docs, context = self.rag_pipeline.search(
                query=query, top_k=top_k, sources=sources
            )
            if context and len(context) > 50:
                logger.info(
                    f"[CROSSOVER] RAG contexte genere: {len(docs)} docs, "
                    f"{len(context)} chars"
                )
                return context
            return None
        except Exception as e:
            logger.error(f"[CROSSOVER] Erreur RAG search: {e}")
            return None

    def enrich_material_analysis(
        self,
        material_code: str,
        current_score: float,
        days: int = 7,
    ) -> Dict[str, Any]:
        """
        Methode de commodite : enrichit l'analyse d'un materiau unique.

        Args:
            material_code: Code du materiau
            current_score: Score composite actuel (0-100)
            days: Fenetre d'analyse

        Returns:
            Dict avec score ajuste, boost, patterns, contexte RAG
        """
        result = {
            "material_code": material_code,
            "original_score": current_score,
            "narrative_boost": 0,
            "adjusted_score": current_score,
            "patterns": [],
            "countries_in_patterns": [],
            "rag_context": None,
        }

        # 1. Boost narratif
        boosts = self.get_material_risk_boosts(days=days)
        if material_code in boosts:
            boost_data = boosts[material_code]
            result["narrative_boost"] = boost_data["boost"]
            result["adjusted_score"] = min(100, current_score + boost_data["boost"])
            result["patterns"] = boost_data["patterns"]
            result["countries_in_patterns"] = boost_data["countries"]

        # 2. Contexte RAG (seulement si boost > 0 pour economiser les ressources)
        if result["narrative_boost"] > 0 and self.rag_pipeline:
            query = f"{material_code} supply chain risk"
            result["rag_context"] = self.get_alert_context(
                query, top_k=3, sources=["rss", "economic", "conflict"]
            )

        return result


# ======================================================================
# Integration dans le SupplyRiskAggregator
# ======================================================================

def apply_narrative_boost(
    aggregator_result: Dict,
    crossover: IntelligenceCrossover,
    days: int = 7,
) -> Dict:
    """
    Post-traitement : applique le boost narratif au resultat du SupplyRiskAggregator.

    Args:
        aggregator_result: Resultat de analyze_material_risk()
        crossover: Instance IntelligenceCrossover
        days: Fenetre d'analyse

    Returns:
        aggregator_result enrichi avec narrative_boost et adjusted_score
    """
    if not crossover:
        return aggregator_result

    material_code = aggregator_result.get("material_code")
    composite_score = aggregator_result.get("composite_score")

    if not material_code or composite_score is None:
        return aggregator_result

    enrichment = crossover.enrich_material_analysis(
        material_code, composite_score, days=days
    )

    aggregator_result["narrative_enrichment"] = {
        "boost": enrichment["narrative_boost"],
        "adjusted_score": enrichment["adjusted_score"],
        "patterns": enrichment["patterns"],
        "countries_in_patterns": enrichment["countries_in_patterns"],
        "rag_context": enrichment["rag_context"],
    }

    # Mettre a jour le score composite si boost significatif
    if enrichment["narrative_boost"] > 0:
        aggregator_result["composite_score_pre_narrative"] = composite_score
        aggregator_result["composite_score"] = enrichment["adjusted_score"]
        # Recalculer la categorie de risque
        from .analytics.risk_aggregator import AcademicFormulaEngine
        engine = AcademicFormulaEngine()
        aggregator_result["risk_category"] = engine.get_risk_category(
            enrichment["adjusted_score"]
        )

    return aggregator_result
