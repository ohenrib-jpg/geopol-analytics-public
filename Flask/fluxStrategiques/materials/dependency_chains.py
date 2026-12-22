"""
Dependency chains model for strategic materials.
Maps: Material -> Applications -> Final Sectors
Includes bottleneck classification, recycling rates, and byproduct flags.

Sources:
- USGS Mineral Commodity Summaries 2025
- CNRS ESCo Terres Rares (nov 2025)
- Atlantic Council "Mapping China's strategy for rare earths dominance"
- IEA Global Critical Minerals Outlook 2024
"""

# Référence statique : les scores qui en dérivent ne bougent qu'à sa révision (audit du 16/10/2026, M3).
REFERENCE = "USGS MCS 2025, CNRS ESCo Terres Rares 2025, Atlantic Council, AIE GCMO 2024"

# Bottleneck types
BOTTLENECK_A = "refining_monopoly"     # CN refining monopoly — rapid global disruption
BOTTLENECK_B = "mining_dependency"     # Concentrated mining — extraction risk
BOTTLENECK_C = "byproduct"            # Byproduct of another metal — inelastic supply
BOTTLENECK_D = "deep_market"          # Resilient, diversified market


DEPENDENCY_CHAINS = {

    # ==================== CRITICAL MINERALS ====================

    "LITHIUM": {
        "symbol": "Li",
        "bottleneck_type": BOTTLENECK_B,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.05,
        "supply_elasticity": "medium",
        "criticality_score": 84,
        "mining": {
            "top_producers": {"AU": 47, "CL": 25, "CN": 15, "AR": 10},
            "hhi": 0.32,
        },
        "refining": {
            "top_refiners": {"CN": 65, "CL": 15, "AR": 8, "AU": 5},
            "hhi": 0.46,
            "bottleneck_detail": "Carbonate/hydroxide conversion concentrated in China",
        },
        "chains": [
            {
                "application": "Batteries Li-ion (cathodes)",
                "pct_usage": 80,
                "sectors": ["Vehicules electriques", "Stockage energie", "Electronique grand public"],
                "criticality": 95,
            },
            {
                "application": "Ceramiques & verres",
                "pct_usage": 8,
                "sectors": ["Industrie", "Optique"],
                "criticality": 30,
            },
            {
                "application": "Graisses lubrifiantes",
                "pct_usage": 5,
                "sectors": ["Industrie", "Aeronautique"],
                "criticality": 20,
            },
        ],
        "tensions": [
            {"date": "2023", "event": "Chile nationalization debate", "severity": "medium"},
            {"date": "2025", "event": "CN export controls escalation", "severity": "high"},
        ],
    },

    "COBALT": {
        "symbol": "Co",
        "bottleneck_type": BOTTLENECK_B,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.25,
        "supply_elasticity": "low",
        "criticality_score": 88,
        "mining": {
            "top_producers": {"CD": 70, "AU": 4, "PH": 4, "RU": 4},
            "hhi": 0.50,
        },
        "refining": {
            "top_refiners": {"CN": 65, "FI": 10, "BE": 8, "CA": 5},
            "hhi": 0.45,
            "bottleneck_detail": "Double dependency: DRC extraction + China refining",
        },
        "chains": [
            {
                "application": "Batteries (NMC, NCA cathodes)",
                "pct_usage": 60,
                "sectors": ["Vehicules electriques", "Electronique"],
                "criticality": 95,
            },
            {
                "application": "Superalliages",
                "pct_usage": 20,
                "sectors": ["Aeronautique", "Defense", "Turbines"],
                "criticality": 85,
            },
            {
                "application": "Catalyseurs",
                "pct_usage": 10,
                "sectors": ["Petrochimie", "Chimie"],
                "criticality": 40,
            },
        ],
        "tensions": [
            {"date": "2023", "event": "DRC political instability, artisanal mining concerns", "severity": "high"},
        ],
    },

    "COPPER": {
        "symbol": "Cu",
        "bottleneck_type": BOTTLENECK_D,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.32,
        "supply_elasticity": "high",
        "criticality_score": 68,
        "mining": {
            "top_producers": {"CL": 27, "PE": 10, "CD": 10, "CN": 8, "US": 6},
            "hhi": 0.12,
        },
        "refining": {
            "top_refiners": {"CN": 40, "CL": 12, "JP": 8, "CD": 5},
            "hhi": 0.20,
            "bottleneck_detail": "Deep market but China growing refining share",
        },
        "chains": [
            {
                "application": "Cables & conducteurs electriques",
                "pct_usage": 45,
                "sectors": ["Infrastructure electrique", "Telecom", "Construction"],
                "criticality": 80,
            },
            {
                "application": "Circuits imprimes & electronique",
                "pct_usage": 20,
                "sectors": ["Semi-conducteurs", "Electronique", "Defense"],
                "criticality": 85,
            },
            {
                "application": "Alliages industriels",
                "pct_usage": 15,
                "sectors": ["Industrie", "Automobile"],
                "criticality": 40,
            },
            {
                "application": "Plomberie & construction",
                "pct_usage": 15,
                "sectors": ["Construction"],
                "criticality": 20,
            },
        ],
        "tensions": [],
    },

    "NICKEL": {
        "symbol": "Ni",
        "bottleneck_type": BOTTLENECK_B,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.54,
        "supply_elasticity": "medium",
        "criticality_score": 80,
        "mining": {
            "top_producers": {"ID": 50, "PH": 11, "RU": 7, "NC": 6, "AU": 5},
            "hhi": 0.28,
        },
        "refining": {
            "top_refiners": {"ID": 35, "CN": 25, "JP": 8, "RU": 7},
            "hhi": 0.22,
            "bottleneck_detail": "Indonesia becoming global battery-grade nickel hub",
        },
        "chains": [
            {
                "application": "Acier inoxydable",
                "pct_usage": 65,
                "sectors": ["Siderurgie", "Construction", "Industrie"],
                "criticality": 50,
            },
            {
                "application": "Batteries (NMC cathodes)",
                "pct_usage": 15,
                "sectors": ["Vehicules electriques"],
                "criticality": 90,
            },
            {
                "application": "Superalliages",
                "pct_usage": 10,
                "sectors": ["Aeronautique", "Defense", "Spatial"],
                "criticality": 85,
            },
        ],
        "tensions": [
            {"date": "2022", "event": "Russia/Nornickel sanctions impact", "severity": "high"},
        ],
    },

    "GRAPHITE": {
        "symbol": "C",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 95,
        "mining": {
            "top_producers": {"CN": 65, "MZ": 10, "MG": 7, "BR": 5},
            "hhi": 0.45,
        },
        "refining": {
            "top_refiners": {"CN": 93},
            "hhi": 0.87,
            "bottleneck_detail": "China controls >90% spherical graphite purification for batteries",
        },
        "chains": [
            {
                "application": "Anodes batteries Li-ion",
                "pct_usage": 55,
                "sectors": ["Vehicules electriques", "Stockage energie"],
                "criticality": 95,
            },
            {
                "application": "Refractaires",
                "pct_usage": 25,
                "sectors": ["Siderurgie", "Metallurgie"],
                "criticality": 40,
            },
            {
                "application": "Moderation neutronique",
                "pct_usage": 5,
                "sectors": ["Nucleaire"],
                "criticality": 70,
            },
        ],
        "tensions": [
            {"date": "2023", "event": "CN graphite export permits requirement", "severity": "high"},
        ],
    },

    "MANGANESE": {
        "symbol": "Mn",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.0,
        "supply_elasticity": "medium",
        "criticality_score": 78,
        "mining": {
            "top_producers": {"ZA": 36, "GA": 18, "AU": 15, "CN": 7},
            "hhi": 0.20,
        },
        "refining": {
            "top_refiners": {"CN": 60, "ZA": 12, "IN": 8},
            "hhi": 0.40,
            "bottleneck_detail": "Transformation to electrolytic manganese concentrated in China",
        },
        "chains": [
            {
                "application": "Ferroalliages (acier)",
                "pct_usage": 90,
                "sectors": ["Siderurgie"],
                "criticality": 50,
            },
            {
                "application": "Cathodes batteries",
                "pct_usage": 5,
                "sectors": ["Vehicules electriques"],
                "criticality": 75,
            },
        ],
        "tensions": [],
    },

    # ==================== SEMICONDUCTORS ====================

    "SILICON": {
        "symbol": "Si",
        "bottleneck_type": BOTTLENECK_D,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "medium",
        "criticality_score": 70,
        "mining": {
            "top_producers": {"CN": 67, "BR": 8, "NO": 6, "US": 4},
            "hhi": 0.46,
        },
        "refining": {
            "top_refiners": {"CN": 70, "DE": 8, "US": 5, "KR": 5},
            "hhi": 0.50,
            "bottleneck_detail": "Polysilicon diversified (NO, DE, US) but metal-grade concentrated",
        },
        "chains": [
            {
                "application": "Wafers semi-conducteurs",
                "pct_usage": 15,
                "sectors": ["Semi-conducteurs", "IA", "Electronique"],
                "criticality": 95,
            },
            {
                "application": "Panneaux photovoltaiques",
                "pct_usage": 40,
                "sectors": ["Energie solaire"],
                "criticality": 80,
            },
            {
                "application": "Alliages aluminium-silicium",
                "pct_usage": 35,
                "sectors": ["Automobile", "Aeronautique"],
                "criticality": 40,
            },
        ],
        "tensions": [],
    },

    "GALLIUM": {
        "symbol": "Ga",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": True,
        "parent_metal": "aluminum",
        "recycling_rate": 0.0,
        "supply_elasticity": "low",
        "criticality_score": 95,
        "mining": {
            "top_producers": {"CN": 94, "JP": 3, "KR": 2},
            "hhi": 0.89,
        },
        "refining": {
            "top_refiners": {"CN": 94},
            "hhi": 0.89,
            "bottleneck_detail": "Quasi-monopole CN. Byproduct of bauxite — inelastic supply",
        },
        "chains": [
            {
                "application": "GaN composants (5G, RF)",
                "pct_usage": 45,
                "sectors": ["Telecom 5G", "Defense", "Spatial"],
                "criticality": 98,
            },
            {
                "application": "GaAs semi-conducteurs",
                "pct_usage": 35,
                "sectors": ["Electronique", "Photovoltaique", "LED"],
                "criticality": 95,
            },
            {
                "application": "Circuits integres",
                "pct_usage": 15,
                "sectors": ["IA", "Datacenters"],
                "criticality": 90,
            },
        ],
        "tensions": [
            {"date": "2023-08", "event": "CN export restrictions on Ga + Ge", "severity": "critical"},
            {"date": "2025-04", "event": "CN tightens export controls in response to US tariffs", "severity": "critical"},
        ],
    },

    "GERMANIUM": {
        "symbol": "Ge",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": True,
        "parent_metal": "zinc",
        "recycling_rate": 0.18,
        "supply_elasticity": "low",
        "criticality_score": 92,
        "mining": {
            "top_producers": {"CN": 68, "CA": 8, "RU": 5},
            "hhi": 0.48,
        },
        "refining": {
            "top_refiners": {"CN": 83, "CA": 6, "BE": 4},
            "hhi": 0.70,
            "bottleneck_detail": "Byproduct of zinc. CN controls refining despite partial mining diversification",
        },
        "chains": [
            {
                "application": "Optique infrarouge",
                "pct_usage": 35,
                "sectors": ["Defense (vision nocturne)", "Securite", "Spatial"],
                "criticality": 98,
            },
            {
                "application": "Fibres optiques",
                "pct_usage": 30,
                "sectors": ["Telecom", "Internet"],
                "criticality": 85,
            },
            {
                "application": "Cellules photovoltaiques",
                "pct_usage": 20,
                "sectors": ["Spatial", "Energie solaire concentree"],
                "criticality": 75,
            },
        ],
        "tensions": [
            {"date": "2023-08", "event": "CN export restrictions on Ga + Ge", "severity": "critical"},
        ],
    },

    "INDIUM": {
        "symbol": "In",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": True,
        "parent_metal": "zinc",
        "recycling_rate": 0.12,
        "supply_elasticity": "low",
        "criticality_score": 83,
        "mining": {
            "top_producers": {"CN": 56, "KR": 15, "JP": 10},
            "hhi": 0.36,
        },
        "refining": {
            "top_refiners": {"CN": 60, "KR": 15, "JP": 12},
            "hhi": 0.40,
            "bottleneck_detail": "Byproduct of zinc. ITO recycling emerging in JP/KR",
        },
        "chains": [
            {
                "application": "ITO (ecrans tactiles, LCD)",
                "pct_usage": 60,
                "sectors": ["Electronique", "Ecrans"],
                "criticality": 85,
            },
            {
                "application": "Soudures sans plomb",
                "pct_usage": 15,
                "sectors": ["Electronique"],
                "criticality": 60,
            },
            {
                "application": "Photovoltaique (CIGS)",
                "pct_usage": 15,
                "sectors": ["Energie solaire"],
                "criticality": 70,
            },
        ],
        "tensions": [],
    },

    "ARSENIC": {
        "symbol": "As",
        "bottleneck_type": BOTTLENECK_C,
        "is_byproduct": True,
        "parent_metal": "copper",
        "recycling_rate": 0.0,
        "supply_elasticity": "low",
        "criticality_score": 60,
        "mining": {
            "top_producers": {"CN": 55, "MA": 15, "other": 30},
            "hhi": 0.35,
        },
        "refining": {
            "top_refiners": {"CN": 60},
            "hhi": 0.40,
            "bottleneck_detail": "Niche market, byproduct of copper/lead smelting",
        },
        "chains": [
            {
                "application": "GaAs semi-conducteurs",
                "pct_usage": 60,
                "sectors": ["Electronique", "Defense", "Spatial"],
                "criticality": 85,
            },
            {
                "application": "Alliages plomb (batteries)",
                "pct_usage": 20,
                "sectors": ["Automobile"],
                "criticality": 30,
            },
        ],
        "tensions": [],
    },

    "SELENIUM": {
        "symbol": "Se",
        "bottleneck_type": BOTTLENECK_C,
        "is_byproduct": True,
        "parent_metal": "copper",
        "recycling_rate": 0.03,
        "supply_elasticity": "low",
        "criticality_score": 72,
        "mining": {
            "top_producers": {"DE": 20, "JP": 15, "BE": 12, "CN": 10},
            "hhi": 0.12,
        },
        "refining": {
            "top_refiners": {"DE": 20, "JP": 15, "BE": 12, "PL": 10, "CN": 10},
            "hhi": 0.11,
            "bottleneck_detail": "Production tied to copper refining. More diversified than other byproducts",
        },
        "chains": [
            {
                "application": "Photovoltaique (CIGS)",
                "pct_usage": 30,
                "sectors": ["Energie solaire"],
                "criticality": 70,
            },
            {
                "application": "Metallurgie (aciers speciaux)",
                "pct_usage": 25,
                "sectors": ["Siderurgie"],
                "criticality": 40,
            },
            {
                "application": "Electronique",
                "pct_usage": 20,
                "sectors": ["Semi-conducteurs"],
                "criticality": 65,
            },
        ],
        "tensions": [],
    },

    "TELLURIUM": {
        "symbol": "Te",
        "bottleneck_type": BOTTLENECK_C,
        "is_byproduct": True,
        "parent_metal": "copper",
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 85,
        "mining": {
            "top_producers": {"CN": 35, "JP": 15, "SE": 10, "RU": 10},
            "hhi": 0.18,
        },
        "refining": {
            "top_refiners": {"CN": 40, "JP": 15, "SE": 10, "DE": 8},
            "hhi": 0.22,
            "bottleneck_detail": "Byproduct of copper. Supply hard to scale — highly dispersive in applications",
        },
        "chains": [
            {
                "application": "Panneaux solaires CdTe",
                "pct_usage": 60,
                "sectors": ["Energie solaire"],
                "criticality": 90,
            },
            {
                "application": "Thermoelectriques",
                "pct_usage": 20,
                "sectors": ["Spatial", "Industrie"],
                "criticality": 60,
            },
        ],
        "tensions": [],
    },

    # ==================== ANTIMONY ====================

    "ANTIMONY": {
        "symbol": "Sb",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.12,
        "supply_elasticity": "low",
        "criticality_score": 90,
        "mining": {
            "top_producers": {"CN": 55, "RU": 15, "TJ": 12},
            "hhi": 0.36,
        },
        "refining": {
            "top_refiners": {"CN": 80, "BE": 5, "other": 15},
            "hhi": 0.65,
            "bottleneck_detail": "China dominates refining. Military-critical material",
        },
        "chains": [
            {
                "application": "Retardateurs de flamme",
                "pct_usage": 55,
                "sectors": ["Electronique", "Construction", "Textile"],
                "criticality": 70,
            },
            {
                "application": "Batteries plomb-acide (durcisseur)",
                "pct_usage": 25,
                "sectors": ["Automobile", "Stockage energie"],
                "criticality": 60,
            },
            {
                "application": "Munitions & blindages",
                "pct_usage": 10,
                "sectors": ["Defense"],
                "criticality": 95,
            },
        ],
        "tensions": [
            {"date": "2024", "event": "CN antimony export controls", "severity": "high"},
        ],
    },

    # ==================== RARE EARTHS ====================
    # Detailed chains from CNRS ESCo + Atlantic Council

    "NEODYMIUM": {
        "symbol": "Nd",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 95,
        "mining": {
            "top_producers": {"CN": 68, "US": 12, "AU": 6, "MM": 5},
            "hhi": 0.49,
        },
        "refining": {
            "top_refiners": {"CN": 90},
            "hhi": 0.81,
            "bottleneck_detail": "58% mine → 89% separation → 90% refining → 92% magnets (Atlantic Council)",
        },
        "chains": [
            {
                "application": "Aimants permanents NdFeB",
                "pct_usage": 85,
                "sectors": ["Vehicules electriques", "Eoliennes offshore", "Defense", "Robotique"],
                "criticality": 98,
            },
            {
                "application": "Lasers Nd:YAG",
                "pct_usage": 5,
                "sectors": ["Medical", "Defense", "Industrie"],
                "criticality": 70,
            },
        ],
        "tensions": [
            {"date": "2010", "event": "Embargo CN→JP (Senkaku) — prix x10", "severity": "critical"},
            {"date": "2025-04", "event": "Restrictions export ETR (tarifs US)", "severity": "critical"},
        ],
    },

    "DYSPROSIUM": {
        "symbol": "Dy",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 95,
        "mining": {
            "top_producers": {"CN": 90, "MM": 5, "AU": 3},
            "hhi": 0.82,
        },
        "refining": {
            "top_refiners": {"CN": 95},
            "hhi": 0.90,
            "bottleneck_detail": "Heavy REE quasi-monopoly. Critical for high-temp magnets",
        },
        "chains": [
            {
                "application": "Aimants haute temperature (VE, eoliennes)",
                "pct_usage": 90,
                "sectors": ["Vehicules electriques", "Eoliennes offshore", "Defense"],
                "criticality": 98,
            },
        ],
        "tensions": [
            {"date": "2010", "event": "Prix oxyde Dy +1100% en 12 mois", "severity": "critical"},
        ],
    },

    "TERBIUM": {
        "symbol": "Tb",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 95,
        "mining": {
            "top_producers": {"CN": 92},
            "hhi": 0.85,
        },
        "refining": {
            "top_refiners": {"CN": 98},
            "hhi": 0.96,
            "bottleneck_detail": "HHI 0.98 — quasi-monopole absolu",
        },
        "chains": [
            {
                "application": "Aimants permanents (stabilisation)",
                "pct_usage": 50,
                "sectors": ["Defense", "Eoliennes"],
                "criticality": 95,
            },
            {
                "application": "Phosphores verts",
                "pct_usage": 30,
                "sectors": ["Eclairage", "Ecrans"],
                "criticality": 50,
            },
            {
                "application": "Capteurs magnetiques",
                "pct_usage": 15,
                "sectors": ["Defense", "Spatial"],
                "criticality": 90,
            },
        ],
        "tensions": [],
    },

    "EUROPIUM": {
        "symbol": "Eu",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 88,
        "mining": {
            "top_producers": {"CN": 85},
            "hhi": 0.73,
        },
        "refining": {
            "top_refiners": {"CN": 90},
            "hhi": 0.81,
            "bottleneck_detail": "Demand declining (phosphors replaced by LED) but still critical",
        },
        "chains": [
            {
                "application": "Phosphores rouges (ecrans)",
                "pct_usage": 55,
                "sectors": ["Electronique", "Eclairage"],
                "criticality": 50,
            },
            {
                "application": "Imagerie medicale (biomarqueurs)",
                "pct_usage": 20,
                "sectors": ["Sante"],
                "criticality": 75,
            },
            {
                "application": "Anti-contrefacon (marqueurs luminescents)",
                "pct_usage": 10,
                "sectors": ["Securite", "Finance"],
                "criticality": 60,
            },
        ],
        "tensions": [],
    },

    "LANTHANUM": {
        "symbol": "La",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "medium",
        "criticality_score": 82,
        "mining": {
            "top_producers": {"CN": 68, "US": 12, "AU": 6},
            "hhi": 0.49,
        },
        "refining": {
            "top_refiners": {"CN": 88},
            "hhi": 0.78,
            "bottleneck_detail": "Light REE — more abundant but refining still China-dominated",
        },
        "chains": [
            {
                "application": "Catalyseurs FCC (craquage petrolier)",
                "pct_usage": 40,
                "sectors": ["Petrochimie"],
                "criticality": 60,
            },
            {
                "application": "Batteries NiMH (anodes)",
                "pct_usage": 30,
                "sectors": ["Vehicules hybrides", "Stockage"],
                "criticality": 55,
            },
            {
                "application": "Verres optiques",
                "pct_usage": 15,
                "sectors": ["Optique", "Photographie"],
                "criticality": 40,
            },
        ],
        "tensions": [],
    },

    "CERIUM": {
        "symbol": "Ce",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "medium",
        "criticality_score": 80,
        "mining": {
            "top_producers": {"CN": 68, "US": 12, "AU": 6},
            "hhi": 0.49,
        },
        "refining": {
            "top_refiners": {"CN": 85},
            "hhi": 0.73,
            "bottleneck_detail": "Most abundant REE but balance problem — co-produced with others",
        },
        "chains": [
            {
                "application": "Poudres polissage CeO2",
                "pct_usage": 35,
                "sectors": ["Semi-conducteurs", "Optique", "Ecrans"],
                "criticality": 80,
            },
            {
                "application": "Catalyseurs automobiles (pots)",
                "pct_usage": 35,
                "sectors": ["Automobile"],
                "criticality": 60,
            },
            {
                "application": "Additifs verres & ceramiques",
                "pct_usage": 20,
                "sectors": ["Industrie", "Construction"],
                "criticality": 30,
            },
        ],
        "tensions": [],
    },

    "PRASEODYMIUM": {
        "symbol": "Pr",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 90,
        "mining": {
            "top_producers": {"CN": 70, "US": 10, "AU": 5},
            "hhi": 0.52,
        },
        "refining": {
            "top_refiners": {"CN": 90},
            "hhi": 0.81,
            "bottleneck_detail": "Co-constituent of NdFeB magnets with Nd",
        },
        "chains": [
            {
                "application": "Aimants permanents (avec Nd)",
                "pct_usage": 70,
                "sectors": ["Vehicules electriques", "Eoliennes", "Defense"],
                "criticality": 95,
            },
            {
                "application": "Alliages aeronautiques",
                "pct_usage": 15,
                "sectors": ["Aeronautique", "Defense"],
                "criticality": 80,
            },
            {
                "application": "Colorants ceramiques (jaune)",
                "pct_usage": 10,
                "sectors": ["Industrie"],
                "criticality": 15,
            },
        ],
        "tensions": [],
    },

    # ==================== STRATEGIC METALS (added 2026-08-08) ====================
    # Metaux strategiques manquants pour le scenario China Triple Leverage
    # et la detection super-cycle sur matieres premieres critiques

    "TUNGSTEN": {
        "symbol": "W",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.30,
        "supply_elasticity": "low",
        "criticality_score": 91,
        "mining": {
            "top_producers": {"CN": 82, "VN": 5, "RU": 3, "RW": 2},
            "hhi": 0.68,
        },
        "refining": {
            "top_refiners": {"CN": 85, "AT": 4, "US": 3},
            "hhi": 0.73,
            "bottleneck_detail": "China dominates mining AND refining. APT (ammonium paratungstate) quasi-monopole CN",
        },
        "chains": [
            {
                "application": "Outils de coupe (carbure de tungstene)",
                "pct_usage": 55,
                "sectors": ["Industrie", "Construction", "Mines"],
                "criticality": 85,
            },
            {
                "application": "Munitions perforantes & blindages",
                "pct_usage": 15,
                "sectors": ["Defense"],
                "criticality": 98,
            },
            {
                "application": "Alliages haute temperature",
                "pct_usage": 15,
                "sectors": ["Aeronautique", "Spatial", "Nucleaire"],
                "criticality": 90,
            },
            {
                "application": "Contacts electriques & electrodes",
                "pct_usage": 10,
                "sectors": ["Electronique", "Soudage"],
                "criticality": 50,
            },
        ],
        "tensions": [
            {"date": "2024", "event": "CN tungsten export controls tightening", "severity": "high"},
            {"date": "2015", "event": "WTO ruling against CN rare earth/tungsten/molybdenum export quotas", "severity": "medium"},
        ],
    },

    "VANADIUM": {
        "symbol": "V",
        "bottleneck_type": BOTTLENECK_B,
        "is_byproduct": True,
        "parent_metal": "iron_ore",
        "recycling_rate": 0.44,
        "supply_elasticity": "medium",
        "criticality_score": 78,
        "mining": {
            "top_producers": {"CN": 55, "RU": 20, "ZA": 12, "BR": 8},
            "hhi": 0.38,
        },
        "refining": {
            "top_refiners": {"CN": 60, "RU": 18, "ZA": 10},
            "hhi": 0.42,
            "bottleneck_detail": "Byproduct of titaniferous magnetite. CN+RU = 75% refining",
        },
        "chains": [
            {
                "application": "Aciers haute resistance (HSLA)",
                "pct_usage": 85,
                "sectors": ["Construction", "Automobile", "Pipeline", "Defense"],
                "criticality": 75,
            },
            {
                "application": "Batteries redox flow (VRFB)",
                "pct_usage": 8,
                "sectors": ["Stockage energie", "Smart grid"],
                "criticality": 85,
            },
            {
                "application": "Catalyseurs (acide sulfurique)",
                "pct_usage": 5,
                "sectors": ["Chimie", "Petrochimie"],
                "criticality": 40,
            },
        ],
        "tensions": [
            {"date": "2018", "event": "CN new rebar standards → vanadium demand spike → price x3", "severity": "high"},
        ],
    },

    "TITANIUM": {
        "symbol": "Ti",
        "bottleneck_type": BOTTLENECK_B,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.35,
        "supply_elasticity": "medium",
        "criticality_score": 82,
        "mining": {
            "top_producers": {"CN": 45, "AU": 12, "ZA": 10, "MZ": 8, "CA": 6},
            "hhi": 0.24,
        },
        "refining": {
            "top_refiners": {"CN": 50, "JP": 15, "RU": 12, "KZ": 8, "US": 5},
            "hhi": 0.30,
            "bottleneck_detail": "VSMPO-AVISMA (RU) = 1er producteur mondial titane avia, sanctions compliquent supply",
        },
        "chains": [
            {
                "application": "Aeronautique (structures, moteurs)",
                "pct_usage": 45,
                "sectors": ["Aeronautique", "Spatial", "Defense"],
                "criticality": 95,
            },
            {
                "application": "Implants & protheses medicales",
                "pct_usage": 15,
                "sectors": ["Sante", "Medical"],
                "criticality": 80,
            },
            {
                "application": "Pigment TiO2 (peintures, plastiques)",
                "pct_usage": 25,
                "sectors": ["Chimie", "Construction", "Automobile"],
                "criticality": 40,
            },
            {
                "application": "Industrie chimique (reacteurs, echangeurs)",
                "pct_usage": 10,
                "sectors": ["Chimie", "Petrochimie", "Dessalement"],
                "criticality": 60,
            },
        ],
        "tensions": [
            {"date": "2022", "event": "Sanctions RU → VSMPO-AVISMA supply disruption fears", "severity": "high"},
            {"date": "2023", "event": "Boeing/Airbus reduisent dependance titane russe", "severity": "medium"},
        ],
    },

    "BISMUTH": {
        "symbol": "Bi",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": True,
        "parent_metal": "lead",
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 80,
        "mining": {
            "top_producers": {"CN": 80, "VN": 5, "MX": 5, "JP": 3},
            "hhi": 0.65,
        },
        "refining": {
            "top_refiners": {"CN": 82, "JP": 5, "MX": 5},
            "hhi": 0.68,
            "bottleneck_detail": "Byproduct of lead/copper/tungsten. China overwhelmingly dominant",
        },
        "chains": [
            {
                "application": "Pharmaceutique (Pepto-Bismol, anti-ulcereux)",
                "pct_usage": 35,
                "sectors": ["Sante", "Pharma"],
                "criticality": 70,
            },
            {
                "application": "Alliages fusibles basse temperature",
                "pct_usage": 25,
                "sectors": ["Securite incendie", "Electronique", "Industrie"],
                "criticality": 55,
            },
            {
                "application": "Substitut non-toxique du plomb",
                "pct_usage": 20,
                "sectors": ["Munitions non-toxiques", "Plomberie", "Peche"],
                "criticality": 60,
            },
            {
                "application": "Cosmetiques (pigments nacrés)",
                "pct_usage": 15,
                "sectors": ["Cosmetique"],
                "criticality": 20,
            },
        ],
        "tensions": [],
    },

    "FLUORSPAR": {
        "symbol": "CaF2",
        "bottleneck_type": BOTTLENECK_B,
        "is_byproduct": False,
        "parent_metal": None,
        "recycling_rate": 0.0,
        "supply_elasticity": "medium",
        "criticality_score": 76,
        "mining": {
            "top_producers": {"CN": 60, "MX": 12, "MN": 5, "ZA": 5, "VN": 4},
            "hhi": 0.39,
        },
        "refining": {
            "top_refiners": {"CN": 55, "MX": 12, "IN": 8, "KE": 5},
            "hhi": 0.34,
            "bottleneck_detail": "Input critique pour acide fluorhydrique et chimie du fluor",
        },
        "chains": [
            {
                "application": "Metallurgie (fondant siderurgie)",
                "pct_usage": 35,
                "sectors": ["Siderurgie", "Aluminium"],
                "criticality": 50,
            },
            {
                "application": "Acide fluorhydrique (HF) & derives fluores",
                "pct_usage": 35,
                "sectors": ["Chimie", "Semi-conducteurs", "Nucleaire"],
                "criticality": 90,
            },
            {
                "application": "Refrigerants (HFC/HFO)",
                "pct_usage": 15,
                "sectors": ["Climatisation", "Automobile"],
                "criticality": 60,
            },
            {
                "application": "Optique (lentilles UV/IR)",
                "pct_usage": 10,
                "sectors": ["Defense", "Spatial", "Photolithographie"],
                "criticality": 85,
            },
        ],
        "tensions": [
            {"date": "2016", "event": "CN environmental crackdown → fluorspar mine closures → price spike", "severity": "medium"},
        ],
    },

    "HAFNIUM": {
        "symbol": "Hf",
        "bottleneck_type": BOTTLENECK_C,
        "is_byproduct": True,
        "parent_metal": "zirconium",
        "recycling_rate": 0.01,
        "supply_elasticity": "low",
        "criticality_score": 88,
        "mining": {
            "top_producers": {"FR": 40, "US": 25, "CN": 15, "RU": 10},
            "hhi": 0.27,
        },
        "refining": {
            "top_refiners": {"FR": 45, "US": 30, "CN": 15},
            "hhi": 0.32,
            "bottleneck_detail": "Byproduct of nuclear-grade zirconium (Framatome/Westinghouse). Marche minuscule ~70t/an",
        },
        "chains": [
            {
                "application": "Barres de controle reacteurs nucleaires",
                "pct_usage": 40,
                "sectors": ["Nucleaire"],
                "criticality": 98,
            },
            {
                "application": "Superalliages haute temperature (turbines)",
                "pct_usage": 35,
                "sectors": ["Aeronautique", "Spatial", "Energie"],
                "criticality": 90,
            },
            {
                "application": "Dielectriques haute performance (semi-conducteurs)",
                "pct_usage": 20,
                "sectors": ["Semi-conducteurs", "IA"],
                "criticality": 92,
            },
        ],
        "tensions": [
            {"date": "2025", "event": "Demand spike from nuclear renaissance + advanced node chips", "severity": "medium"},
        ],
    },

    "SCANDIUM": {
        "symbol": "Sc",
        "bottleneck_type": BOTTLENECK_A,
        "is_byproduct": True,
        "parent_metal": "titanium",
        "recycling_rate": 0.0,
        "supply_elasticity": "low",
        "criticality_score": 85,
        "mining": {
            "top_producers": {"CN": 60, "RU": 20, "UA": 10, "PH": 5},
            "hhi": 0.42,
        },
        "refining": {
            "top_refiners": {"CN": 65, "RU": 20, "JP": 5},
            "hhi": 0.48,
            "bottleneck_detail": "Marche ultra-niche ~25t/an. CN+RU = 85%. Byproduct variable",
        },
        "chains": [
            {
                "application": "Alliages aluminium-scandium (Al-Sc)",
                "pct_usage": 60,
                "sectors": ["Aeronautique", "Defense", "Spatial", "Sport"],
                "criticality": 85,
            },
            {
                "application": "Piles a combustible SOFC",
                "pct_usage": 25,
                "sectors": ["Energie", "Hydrogene"],
                "criticality": 80,
            },
            {
                "application": "Eclairage haute intensite (MH)",
                "pct_usage": 10,
                "sectors": ["Eclairage", "Stades"],
                "criticality": 20,
            },
        ],
        "tensions": [
            {"date": "2022", "event": "Ukraine war disrupts UA scandium supply", "severity": "high"},
        ],
    },
}


# ==================== HELPER FUNCTIONS ====================

def get_all_materials():
    """Return all material codes."""
    return list(DEPENDENCY_CHAINS.keys())


def get_material(code):
    """Return dependency chain data for a material."""
    return DEPENDENCY_CHAINS.get(code.upper())


def get_by_bottleneck_type(btype):
    """Return materials filtered by bottleneck type."""
    return {k: v for k, v in DEPENDENCY_CHAINS.items() if v["bottleneck_type"] == btype}


def get_byproducts():
    """Return all byproduct materials."""
    return {k: v for k, v in DEPENDENCY_CHAINS.items() if v["is_byproduct"]}


def get_all_sectors():
    """Return unique set of all final sectors across all chains."""
    sectors = set()
    for mat in DEPENDENCY_CHAINS.values():
        for chain in mat["chains"]:
            sectors.update(chain["sectors"])
    return sorted(sectors)


def get_materials_by_sector(sector):
    """Return materials that feed into a given sector."""
    results = []
    for code, mat in DEPENDENCY_CHAINS.items():
        for chain in mat["chains"]:
            if sector in chain["sectors"]:
                results.append({
                    "code": code,
                    "symbol": mat["symbol"],
                    "application": chain["application"],
                    "pct_usage": chain["pct_usage"],
                    "criticality": chain["criticality"],
                    "criticality_score": mat["criticality_score"],
                })
                break
    return sorted(results, key=lambda x: x["criticality"], reverse=True)


def compute_vulnerability_score(material_data):
    """
    Compute vulnerability score using the validated formula:
    R = 0.35 * refining_concentration + 0.25 * mining_concentration
      + 0.20 * geopolitical_risk + 0.20 * (1 - recycling_rate)

    Returns 0-100.
    """
    refining_hhi = material_data["refining"]["hhi"]
    mining_hhi = material_data["mining"]["hhi"]
    recycling = material_data["recycling_rate"]

    # Geopolitical risk approximated from bottleneck type
    geo_risk_map = {
        BOTTLENECK_A: 0.85,
        BOTTLENECK_B: 0.70,
        BOTTLENECK_C: 0.50,
        BOTTLENECK_D: 0.30,
    }
    geo_risk = geo_risk_map.get(material_data["bottleneck_type"], 0.5)

    score = (
        0.35 * refining_hhi * 100
        + 0.25 * mining_hhi * 100
        + 0.20 * geo_risk * 100
        + 0.20 * (1 - recycling) * 100
    )
    return min(100, round(score))
