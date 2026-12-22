"""
Semi-conducteurs - Catalogue et propriétés stratégiques

Différenciation GEOPOL Analytics:
- Focus sur chaîne d'approvisionnement puces électroniques
- Surveillance tensions Taiwan/Chine
- Intégration avec indices boursiers semiconducteurs (SOX, etc.)
"""

SEMICONDUCTORS_CATALOG = {
    "SILICON": {
        "symbol": "Si",
        "atomic_number": 14,
        "category": "base_semiconductor",
        "criticality": "CRITICAL",
        "applications": [
            "Wafers puces électroniques",
            "Panneaux solaires",
            "Alliages aluminium",
            "Composants électroniques"
        ],
        "purity_requirements": {
            "electronic_grade": "99.9999999%",  # 9N
            "solar_grade": "99.9999%"  # 6N
        },
        "main_producers": ["CN", "NO", "BR", "US"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.45,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": ["SOXX", "SMH", "NVDA", "TSM"],  # ETFs + fabricants (marchés occidentaux)
        "akshare_etfs": ["515100"],  # CSI New Energy ETF (marché chinois) - proxy solar/semi
        "eurostat_cn_code": "280461",
        "strategic_importance": "CRITICAL",
        "taiwan_dependency": "HIGH"  # Production wafers
    },

    "GALLIUM": {
        "symbol": "Ga",
        "atomic_number": 31,
        "category": "specialty_semiconductor",
        "criticality": "CRITICAL",
        "applications": [
            "GaN (Nitrure de Gallium) - RF",
            "LED haute puissance",
            "Cellules solaires spatiales",
            "Circuits intégrés RF 5G"
        ],
        "main_producers": ["CN", "DE", "KZ", "UA"],
        "geopolitical_tension": "VERY_HIGH",
        "supply_concentration_hhi": 0.94,  # Chine ~94%
        "price_volatility_index": "EXTREME",
        "export_restrictions": {
            "CN": "2023-08-01",  # Date restrictions export chinoises
            "impact": "SEVERE"
        },
        "yfinance_proxies": ["WOLF"],  # Fabricants GaN (occidentaux) — CREE renommé WOLF
        "akshare_etfs": ["515210"],  # Semiconductor ETF SSE (marché chinois)
        "eurostat_cn_code": "811292",
        "strategic_importance": "CRITICAL",
        "taiwan_dependency": "MEDIUM",
        "military_applications": True
    },

    "GERMANIUM": {
        "symbol": "Ge",
        "atomic_number": 32,
        "category": "specialty_semiconductor",
        "criticality": "CRITICAL",
        "applications": [
            "Optique infrarouge",
            "Fibres optiques",
            "Cellules solaires spatiales",
            "Détecteurs gamma"
        ],
        "main_producers": ["CN", "BE", "RU"],
        "geopolitical_tension": "VERY_HIGH",
        "supply_concentration_hhi": 0.91,  # Chine ~60%, recyclage ~30%
        "price_volatility_index": "EXTREME",
        "export_restrictions": {
            "CN": "2023-08-01",
            "impact": "SEVERE"
        },
        "yfinance_proxies": [],  # Pas de proxy direct
        "akshare_etfs": ["sh000905"],  # CSI 500 - proxy industrie/tech
        "eurostat_cn_code": "811292",
        "strategic_importance": "CRITICAL",
        "military_applications": True
    },

    "INDIUM": {
        "symbol": "In",
        "atomic_number": 49,
        "category": "specialty_semiconductor",
        "criticality": "HIGH",
        "applications": [
            "ITO (écrans tactiles)",
            "LED",
            "Cellules solaires CIGS",
            "Soudures basse température"
        ],
        "main_producers": ["CN", "KR", "JP", "CA"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.78,
        "price_volatility_index": "HIGH",
        "recycling_rate": "10%",  # Faible recyclage
        "yfinance_proxies": ["SMH", "PICK"],  # VanEck Semi ETF + Global Mining ETF
        "akshare_etfs": ["sh000905"],  # CSI 500 - proxy semi/électronique
        "eurostat_cn_code": "811292",
        "strategic_importance": "HIGH",
        "taiwan_dependency": "MEDIUM"
    },

    "ARSENIC": {
        "symbol": "As",
        "atomic_number": 33,
        "category": "compound_semiconductor",
        "criticality": "HIGH",
        "applications": [
            "GaAs (Arséniure de Gallium)",
            "Composants RF haute fréquence",
            "LED infrarouges",
            "Cellules solaires spatiales"
        ],
        "main_producers": ["CN", "MA", "RU"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.87,
        "price_volatility_index": "HIGH",
        "health_hazard": "VERY_HIGH",  # Toxique
        "yfinance_proxies": ["QRVO", "SWKS"],  # Fabricants GaAs
        "eurostat_cn_code": "280480",
        "strategic_importance": "HIGH",
        "military_applications": True
    },

    "SELENIUM": {
        "symbol": "Se",
        "atomic_number": 34,
        "category": "compound_semiconductor",
        "criticality": "MEDIUM",
        "applications": [
            "Photovoltaïque CIGS",
            "Redresseurs de courant",
            "Photocopieurs",
            "Verre décolorant"
        ],
        "main_producers": ["JP", "DE", "BE", "CN"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.62,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": [],
        "eurostat_cn_code": "280490",
        "strategic_importance": "MEDIUM"
    },

    "TELLURIUM": {
        "symbol": "Te",
        "atomic_number": 52,
        "category": "compound_semiconductor",
        "criticality": "MEDIUM",
        "applications": [
            "CdTe (cellules solaires)",
            "Thermoélectrique",
            "Alliages",
            "Stockage optique"
        ],
        "main_producers": ["CN", "JP", "US", "BE"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.68,
        "price_volatility_index": "MEDIUM",
        "byproduct_of": "Raffinage cuivre",
        "yfinance_proxies": ["FSLR"],  # First Solar (CdTe)
        "eurostat_cn_code": "811292",
        "strategic_importance": "MEDIUM"
    }
}

# Métadonnées du catalogue
SEMICONDUCTORS_METADATA = {
    "total_elements": len(SEMICONDUCTORS_CATALOG),
    "critical_elements": len([m for m in SEMICONDUCTORS_CATALOG.values() if m["criticality"] == "CRITICAL"]),
    "export_restricted": len([m for m in SEMICONDUCTORS_CATALOG.values() if "export_restrictions" in m]),
    "taiwan_strategic": len([m for m in SEMICONDUCTORS_CATALOG.values() if m.get("taiwan_dependency") in ["HIGH", "CRITICAL"]]),
    "data_sources": {
        "production": "World Bank + USGS Mineral Commodities",
        "prices": "yFinance (indices SOX, SMH)",
        "trade": "Eurostat Comext",
        "export_restrictions": "Monitoring géopolitique GEOPOL"
    },
    "geopolitical_focus": [
        "Restrictions export Chine (Ga, Ge)",
        "Risque Taiwan (production wafers)",
        "Dépendance chaîne approvisionnement asiatique"
    ],
    "update_frequency": "Hebdomadaire (haute volatilité)",
    "version": "1.0"
}


# Helper function
def get_semiconductor(material_code):
    """Get semiconductor material data by code"""
    return SEMICONDUCTORS_CATALOG.get(material_code.upper())

