"""
Minéraux critiques - Catalogue pour métaux de transition énergétique
"""

CRITICAL_MINERALS_CATALOG = {
    "LITHIUM": {
        "symbol": "Li",
        "atomic_number": 3,
        "category": "battery_metal",
        "criticality": "CRITICAL",
        "applications": [
            "Batteries Li-ion (VE, stockage)",
            "Céramiques",
            "Alliages légers",
            "Médicaments"
        ],
        "main_producers": ["AUS", "CHL", "CHN", "ARG", "CAN"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.85,
        "price_volatility_index": "EXTREME",
        "yfinance_proxies": ["LIT", "PICK"],  # ETFs batteries
        "akshare_etfs": ["515290"],  # New Energy Vehicle ETF (CSI)
        "akshare_futures": ["lithium_carbonate"],  # Futures GFEX
        "eurostat_cn_code": "283691",
        "strategic_importance": "CRITICAL",
        "energy_transition_critical": True
    },

    "COBALT": {
        "symbol": "Co",
        "atomic_number": 27,
        "category": "battery_metal",
        "criticality": "CRITICAL",
        "applications": [
            "Cathodes batteries Li-ion",
            "Superalliages (aéro)",
            "Catalyseurs pétrochimie",
            "Colorants pigments"
        ],
        "main_producers": ["COD", "RUS", "AUS", "CAN", "PHL"],
        "geopolitical_tension": "VERY_HIGH",
        "supply_concentration_hhi": 0.82,  # RDC ~70%
        "price_volatility_index": "EXTREME",
        "yfinance_proxies": ["LIT", "PICK"],
        "akshare_etfs": ["sh000941"],  # New Energy proxy
        "akshare_futures": [] ,  # Pas de futures cobalt sur GFEX
        "eurostat_cn_code": "283920",
        "strategic_importance": "CRITICAL",
        "conflict_mineral": True,  # RDC
        "energy_transition_critical": True
    },

    "GRAPHITE": {
        "symbol": "C",
        "atomic_number": 6,
        "category": "battery_metal",
        "criticality": "HIGH",
        "applications": [
            "Anodes batteries Li-ion",
            "Fours à arc",
            "Lubrifiants",
            "Matériaux réfractaires"
        ],
        "main_producers": ["CHN", "IND", "BRA", "MEX", "CAN"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.78,
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["PICK"],
        "akshare_etfs": ["sh000905"],  # CSI 500 - proxy industrie
        "akshare_futures": ["coke"],  # Coke comme proxy carbone
        "eurostat_cn_code": "380110",
        "strategic_importance": "HIGH",
        "energy_transition_critical": True
    },

    "NICKEL": {
        "symbol": "Ni",
        "atomic_number": 28,
        "category": "battery_metal",
        "criticality": "HIGH",
        "applications": [
            "Cathodes batteries (NCA,NCM)",
            "Acier inoxydable",
            "Alliages superalliages",
            "Catalyseurs"
        ],
        "main_producers": ["IDN", "PHL", "RUS", "AUS", "CAN"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.75,
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["VALE", "PICK"],  # Vale (nickel producer) + Global Mining ETF
        "akshare_etfs": ["sh000905"],  # CSI 500
        "akshare_futures": ["nickel"],  # Futures SHFE
        "eurostat_cn_code": "283540",
        "strategic_importance": "HIGH",
        "energy_transition_critical": True
    },

    "COPPER": {
        "symbol": "Cu",
        "atomic_number": 29,
        "category": "base_metal",
        "criticality": "HIGH",
        "applications": [
            "Câbles électriques",
            "Générateurs/moteurs VE",
            "Équipements électricité",
            "Tuyaux plomberie"
        ],
        "main_producers": ["CHL", "PER", "CHN", "USA", "COD"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.65,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": ["COPX", "FCX"],  # ETFs miniers cuivre
        "akshare_etfs": ["sh000905"],
        "akshare_futures": ["copper"],  # Futures SHFE
        "eurostat_cn_code": "283540",
        "strategic_importance": "HIGH",
        "energy_transition_critical": True  # Grid & EV
    },

    "MANGANESE": {
        "symbol": "Mn",
        "atomic_number": 25,
        "category": "battery_metal",
        "criticality": "MEDIUM",
        "applications": [
            "Aciers haute résistance",
            "Batteries Li-ion (LMO)",
            "Catalyseurs",
            "Composés chimiques"
        ],
        "main_producers": ["GAB", "ZAF", "AUS", "CHN", "BRA"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.70,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": [],
        "akshare_etfs": ["sh000905"],
        "akshare_futures": [],
        "eurostat_cn_code": "282090",
        "strategic_importance": "MEDIUM"
    },

    # ==================== STRATEGIC METALS (added 2026-08-08) ====================

    "TUNGSTEN": {
        "symbol": "W",
        "atomic_number": 74,
        "category": "refractory_metal",
        "criticality": "CRITICAL",
        "applications": [
            "Outils de coupe (carbure)",
            "Munitions perforantes",
            "Superalliages haute temp.",
            "Contacts electriques"
        ],
        "main_producers": ["CHN", "VNM", "RUS", "RWA"],
        "geopolitical_tension": "VERY_HIGH",
        "supply_concentration_hhi": 0.68,
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["AII.TO"],
        "akshare_etfs": [],
        "akshare_futures": ["tungsten"],
        "eurostat_cn_code": "810110",
        "strategic_importance": "CRITICAL",
        "defense_critical": True
    },

    "VANADIUM": {
        "symbol": "V",
        "atomic_number": 23,
        "category": "alloying_metal",
        "criticality": "HIGH",
        "applications": [
            "Aciers haute resistance (HSLA)",
            "Batteries redox flow (VRFB)",
            "Catalyseurs chimiques",
            "Alliages titane"
        ],
        "main_producers": ["CHN", "RUS", "ZAF", "BRA"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.38,
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["LGO.TO"],
        "akshare_etfs": [],
        "akshare_futures": [],
        "eurostat_cn_code": "811100",
        "strategic_importance": "HIGH",
        "energy_transition_critical": True
    },

    "TITANIUM": {
        "symbol": "Ti",
        "atomic_number": 22,
        "category": "aerospace_metal",
        "criticality": "HIGH",
        "applications": [
            "Structures aeronautiques",
            "Moteurs avion (turbines)",
            "Implants medicaux",
            "Pigment TiO2"
        ],
        "main_producers": ["CHN", "AUS", "ZAF", "MOZ", "CAN"],
        "geopolitical_tension": "HIGH",
        "supply_concentration_hhi": 0.24,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": ["ATI", "TROX"],
        "akshare_etfs": [],
        "akshare_futures": ["titanium_dioxide"],
        "eurostat_cn_code": "810190",
        "strategic_importance": "HIGH",
        "defense_critical": True
    },

    "BISMUTH": {
        "symbol": "Bi",
        "atomic_number": 83,
        "category": "specialty_metal",
        "criticality": "MEDIUM",
        "applications": [
            "Pharmaceutique",
            "Alliages fusibles",
            "Substitut non-toxique du plomb",
            "Cosmetiques"
        ],
        "main_producers": ["CHN", "VNM", "MEX", "JPN"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.65,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": ["VNP.TO"],
        "akshare_etfs": [],
        "akshare_futures": [],
        "eurostat_cn_code": "810600",
        "strategic_importance": "MEDIUM"
    },

    "FLUORSPAR": {
        "symbol": "CaF2",
        "atomic_number": None,
        "category": "industrial_mineral",
        "criticality": "HIGH",
        "applications": [
            "Fondant metallurgie",
            "Acide fluorhydrique (HF)",
            "Refrigerants (HFC/HFO)",
            "Optique UV/IR"
        ],
        "main_producers": ["CHN", "MEX", "MNG", "ZAF", "VNM"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.39,
        "price_volatility_index": "MEDIUM",
        "yfinance_proxies": [],
        "akshare_etfs": [],
        "akshare_futures": [],
        "eurostat_cn_code": "252921",
        "strategic_importance": "HIGH",
        "semiconductor_critical": True
    },

    "HAFNIUM": {
        "symbol": "Hf",
        "atomic_number": 72,
        "category": "refractory_metal",
        "criticality": "CRITICAL",
        "applications": [
            "Barres controle nucleaire",
            "Superalliages turbines",
            "Dielectriques semiconducteurs",
            "Optique plasma"
        ],
        "main_producers": ["FRA", "USA", "CHN", "RUS"],
        "geopolitical_tension": "MEDIUM",
        "supply_concentration_hhi": 0.27,
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["CCJ"],
        "akshare_etfs": [],
        "akshare_futures": [],
        "eurostat_cn_code": "811292",
        "strategic_importance": "CRITICAL",
        "nuclear_critical": True,
        "semiconductor_critical": True
    },

    "SCANDIUM": {
        "symbol": "Sc",
        "atomic_number": 21,
        "category": "specialty_metal",
        "criticality": "HIGH",
        "applications": [
            "Alliages aluminium aeronautiques",
            "Piles SOFC (hydrogene)",
            "Eclairage haute intensite",
            "Impression 3D metaux"
        ],
        "main_producers": ["CHN", "RUS", "UKR", "PHL"],
        "geopolitical_tension": "VERY_HIGH",
        "supply_concentration_hhi": 0.42,
        "price_volatility_index": "HIGH",
        "yfinance_proxies": ["RIO"],
        "akshare_etfs": [],
        "akshare_futures": [],
        "eurostat_cn_code": "280530",
        "strategic_importance": "HIGH",
        "energy_transition_critical": True
    },
}
