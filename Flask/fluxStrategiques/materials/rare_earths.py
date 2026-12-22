"""
Terres Rares - Catalogue et propriétés stratégiques

Différenciation GEOPOL Analytics:
- Focus sur criticité pour technologies vertes
- Intégration avec module boursier (tracking prix)
- Surveillance géopolitique spécifique
"""

RARE_EARTHS_CATALOG = {
    # Terres rares légères (LREE)
    "NEODYMIUM": {
        "symbol": "Nd",
        "atomic_number": 60,
        "category": "light_ree",
        "criticality": "CRITICAL",
        "applications": [
            "Aimants permanents",
            "Moteurs électriques (VE)",
            "Éoliennes offshore",
            "Disques durs"
        ],
        "main_producers": ["CN", "US", "MM"],  # Chine, USA, Myanmar
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.92,  # Très concentré
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["MP", "LYC.AX"],  # MP Materials, Lynas Corp (occidentaux)
        "akshare_etfs": ["sh000941"],  # CSI New Energy - proxy aimants/VE/éolien
        "eurostat_cn_code": "280530",  # Code douanier EU
        "green_tech_importance": "CRITICAL"
    },

    "DYSPROSIUM": {
        "symbol": "Dy",
        "atomic_number": 66,
        "category": "heavy_ree",
        "criticality": "CRITICAL",
        "applications": [
            "Aimants haute température",
            "Turbines éoliennes",
            "Véhicules électriques",
            "Réacteurs nucléaires"
        ],
        "main_producers": ["CN", "MM"],
        "geopolitical_tension": "VERY_HIGH",
        "supply_concentration_hhi": 0.95,
        "price_volatility_index": "VERY_HIGH",
        "yfinance_proxies": ["MP", "REMX"],  # ETF terres rares
        "eurostat_cn_code": "280530",
        "green_tech_importance": "CRITICAL"
    },

    "TERBIUM": {
        "symbol": "Tb",
        "atomic_number": 65,
        "category": "heavy_ree",
        "criticality": "CRITICAL",
        "applications": [
            "Aimants permanents",
            "LED vertes",
            "Capteurs magnétiques",
            "Stockage de données"
        ],
        "main_producers": ["CN"],
        "geopolitical_tension": "VERY_HIGH",
        "supply_concentration_hhi": 0.98,  # Quasi-monopole
        "price_volatility_index": "EXTREME",
        "yfinance_proxies": ["REMX"],
        "akshare_etfs": ["sh000941"],  # CSI New Energy - proxy aimants verts
        "eurostat_cn_code": "280530",
        "green_tech_importance": "HIGH"
    },

    "EUROPIUM": {
        "symbol": "Eu",
        "atomic_number": 63,
        "category": "light_ree",
        "criticality": "HIGH",
        "applications": [
            "Phosphores (écrans)",
            "LED blanches",
            "Billets de banque (anti-contrefaçon)",
            "Contrôle nucléaire"
        ],
        "main_producers": ["CN", "US"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.89,
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["REMX", "MP"],
        "akshare_etfs": ["sh000905"],  # CSI 500 - proxy éco/industrie chinoise
        "eurostat_cn_code": "280530",
        "green_tech_importance": "MEDIUM"
    },

    "LANTHANUM": {
        "symbol": "La",
        "atomic_number": 57,
        "category": "light_ree",
        "criticality": "MEDIUM",
        "applications": [
            "Batteries Ni-MH",
            "Catalyseurs raffinage",
            "Optique haute performance",
            "Alliages métalliques"
        ],
        "main_producers": ["CN", "US", "AU"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.82,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": ["LYC.AX"],
        "akshare_etfs": ["sh000905"],
        "eurostat_cn_code": "280530",
        "green_tech_importance": "MEDIUM"
    },

    "CERIUM": {
        "symbol": "Ce",
        "atomic_number": 58,
        "category": "light_ree",
        "criticality": "MEDIUM",
        "applications": [
            "Catalyseurs automobiles",
            "Polissage verre",
            "Alliages",
            "Piles à combustible"
        ],
        "main_producers": ["CN", "US", "BR"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.79,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": ["LYC.AX", "MP"],
        "akshare_etfs": ["sh000905"],
        "eurostat_cn_code": "280530",
        "green_tech_importance": "MEDIUM"
    },

    "PRASEODYMIUM": {
        "symbol": "Pr",
        "atomic_number": 59,
        "category": "light_ree",
        "criticality": "HIGH",
        "applications": [
            "Aimants permanents",
            "Alliages métalliques",
            "Colorants verre",
            "Moteurs électriques"
        ],
        "main_producers": ["CN", "US"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.88,
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["MP"],
        "akshare_etfs": ["sh000941"],  # CSI New Energy - proxy aimants haute performance
        "eurostat_cn_code": "280530",
        "green_tech_importance": "HIGH"
    }
}

# Métadonnées du catalogue
RARE_EARTHS_METADATA = {
    "total_elements": len(RARE_EARTHS_CATALOG),
    "critical_elements": len([m for m in RARE_EARTHS_CATALOG.values() if m["criticality"] == "CRITICAL"]),
    "high_tension_elements": len([m for m in RARE_EARTHS_CATALOG.values() if m["geopolitical_tension"] in ["HIGH", "VERY_HIGH"]]),
    "data_sources": {
        "production": "World Bank Mining Data",
        "prices": "yFinance + module boursier GEOPOL",
        "trade": "Eurostat Comext",
        "governance": "World Bank WGI"
    },
    "update_frequency": "Mensuelle",
    "version": "1.0"
}


# Helper function
def get_rare_earth(material_code):
    """Get rare earth material data by code"""
    return RARE_EARTHS_CATALOG.get(material_code.upper())

