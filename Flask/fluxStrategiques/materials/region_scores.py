# -*- coding: utf-8 -*-
"""
Scores régionaux différenciés pour les matériaux stratégiques.

Sources : USGS Mineral Commodity Summaries 2024, EU Critical Raw Materials Act 2023,
IEA Critical Minerals 2024, restrictions export CN (Ga/Ge août 2023, graphite oct 2023).

Scores sur 100 — signification :
  hhi       : Indice de concentration HHI normalisé (0-100) — 100 = monopole absolu
  geo       : Score de risque géopolitique (0-100) — tensions, embargos, restrictions
  trade_dep : Dépendance aux importations (0-100) — 100 = import exclusif depuis une seule source
  vol       : Volatilité des prix (0-100) — 95 = extrême
"""

# ============================================================================
# DESCRIPTIONS RÉGIONALES
# ============================================================================

REGION_DESCRIPTIONS = {
    "EU27":   "Perspective UE-27 — importateur net de matières critiques",
    "CN":     "Perspective Chine — 1er producteur et exportateur mondial",
    "US":     "Perspective USA — production domestique partielle (REE, Cu)",
    "JP":     "Perspective Japon — accords diversifiés (Lynas, Australie)",
    "GLOBAL": "Perspective mondiale — moyennes pondérées par la production",
}

# ============================================================================
# TABLE DE SCORES RÉGIONAUX : 14 matériaux × 5 régions
# ============================================================================

REGION_SCORES = {

    # -----------------------------------------------------------------------
    # TERRES RARES
    # -----------------------------------------------------------------------

    "NEODYMIUM": {
        "EU27": {
            "hhi": 92, "geo": 72, "trade_dep": 95, "vol": 60,
            "description": "Import quasi-exclusif depuis CN (~85% mondial)"
        },
        "CN": {
            "hhi": 28, "geo": 12, "trade_dep": 3, "vol": 40,
            "description": "1er producteur mondial — exportateur net dominant"
        },
        "US": {
            "hhi": 72, "geo": 52, "trade_dep": 75, "vol": 55,
            "description": "MP Materials (Mountain Pass) + imports Australie/CN"
        },
        "JP": {
            "hhi": 82, "geo": 65, "trade_dep": 85, "vol": 55,
            "description": "Accords diversifiés Lynas (AU), recyclage NdFeB"
        },
        "GLOBAL": {
            "hhi": 85, "geo": 58, "trade_dep": 55, "vol": 58,
            "description": "Concentration mondiale CN ~85% production raffinée"
        },
    },

    "DYSPROSIUM": {
        "EU27": {
            "hhi": 96, "geo": 85, "trade_dep": 98, "vol": 78,
            "description": "Dépendance critique CN — aucune source alternative UE"
        },
        "CN": {
            "hhi": 25, "geo": 10, "trade_dep": 2, "vol": 55,
            "description": "Quasi-monopole mondial — levier géopolitique majeur"
        },
        "US": {
            "hhi": 88, "geo": 75, "trade_dep": 90, "vol": 72,
            "description": "Aucune production domestique HREE — dépendance CN/MM"
        },
        "JP": {
            "hhi": 90, "geo": 78, "trade_dep": 92, "vol": 70,
            "description": "Stocks stratégiques JOGMEC + accords Myanmar (risqués)"
        },
        "GLOBAL": {
            "hhi": 90, "geo": 70, "trade_dep": 60, "vol": 72,
            "description": "CN >90% HREE — Myanmar source secondaire instable"
        },
    },

    "TERBIUM": {
        "EU27": {
            "hhi": 98, "geo": 85, "trade_dep": 99, "vol": 90,
            "description": "Dépendance extrême CN — usage phosphores LED/lasers"
        },
        "CN": {
            "hhi": 22, "geo": 8, "trade_dep": 1, "vol": 55,
            "description": "Monopole producteur et raffineur — contrôle total"
        },
        "US": {
            "hhi": 92, "geo": 82, "trade_dep": 96, "vol": 85,
            "description": "Absence de production HREE aux États-Unis"
        },
        "JP": {
            "hhi": 93, "geo": 80, "trade_dep": 96, "vol": 82,
            "description": "Recyclage lampes fluocompactes (décroissant)"
        },
        "GLOBAL": {
            "hhi": 93, "geo": 72, "trade_dep": 65, "vol": 82,
            "description": "CN >95% production raffinée mondiale"
        },
    },

    "EUROPIUM": {
        "EU27": {
            "hhi": 95, "geo": 72, "trade_dep": 97, "vol": 75,
            "description": "Usage TV/LED en forte décroissance — dépendance CN reste"
        },
        "CN": {
            "hhi": 25, "geo": 10, "trade_dep": 2, "vol": 45,
            "description": "Producteur dominant — marché en consolidation"
        },
        "US": {
            "hhi": 88, "geo": 70, "trade_dep": 93, "vol": 68,
            "description": "Import CN — demande phosphores en baisse"
        },
        "JP": {
            "hhi": 88, "geo": 68, "trade_dep": 92, "vol": 65,
            "description": "Recyclage phosphores + accords bilatéraux"
        },
        "GLOBAL": {
            "hhi": 88, "geo": 60, "trade_dep": 58, "vol": 68,
            "description": "Marché de niche — demande LED en croissance"
        },
    },

    "LANTHANUM": {
        "EU27": {
            "hhi": 80, "geo": 62, "trade_dep": 88, "vol": 45,
            "description": "Utilisé catalyseurs pétroliers + batteries NiMH"
        },
        "CN": {
            "hhi": 22, "geo": 8, "trade_dep": 2, "vol": 28,
            "description": "Terre rare la plus abondante — exportateur majeur"
        },
        "US": {
            "hhi": 68, "geo": 48, "trade_dep": 72, "vol": 38,
            "description": "Raffinage MP Materials — dépendance raffinerie CN"
        },
        "JP": {
            "hhi": 72, "geo": 55, "trade_dep": 78, "vol": 40,
            "description": "Batteries NiMH Toyota — accords fournisseurs diversifiés"
        },
        "GLOBAL": {
            "hhi": 75, "geo": 50, "trade_dep": 45, "vol": 40,
            "description": "Moins critique — production plus diversifiée"
        },
    },

    "CERIUM": {
        "EU27": {
            "hhi": 78, "geo": 58, "trade_dep": 85, "vol": 40,
            "description": "Verre spécial, catalyseurs — dépendance CN"
        },
        "CN": {
            "hhi": 20, "geo": 8, "trade_dep": 2, "vol": 25,
            "description": "Terre rare la + abondante — dominant mondial"
        },
        "US": {
            "hhi": 65, "geo": 45, "trade_dep": 68, "vol": 35,
            "description": "MP Materials produit Ce mais dépendant raffinage CN"
        },
        "JP": {
            "hhi": 70, "geo": 52, "trade_dep": 75, "vol": 38,
            "description": "Usage polissage optique — stock stratégique JOGMEC"
        },
        "GLOBAL": {
            "hhi": 72, "geo": 48, "trade_dep": 42, "vol": 36,
            "description": "Marché plus liquide que HREE — risque modéré"
        },
    },

    "PRASEODYMIUM": {
        "EU27": {
            "hhi": 87, "geo": 68, "trade_dep": 92, "vol": 62,
            "description": "Aimants NdPr — substitut Nd dans aimants VE"
        },
        "CN": {
            "hhi": 26, "geo": 10, "trade_dep": 2, "vol": 42,
            "description": "Produit avec Nd — dominant dans aimants NdFeB"
        },
        "US": {
            "hhi": 76, "geo": 56, "trade_dep": 80, "vol": 56,
            "description": "MP Materials — production croissante mais raffinage CN"
        },
        "JP": {
            "hhi": 82, "geo": 64, "trade_dep": 86, "vol": 58,
            "description": "Lynas AU + recyclage — légèrement meilleur qu'UE"
        },
        "GLOBAL": {
            "hhi": 82, "geo": 56, "trade_dep": 52, "vol": 56,
            "description": "Concentré CN mais marché plus large que HREE"
        },
    },

    # -----------------------------------------------------------------------
    # SEMI-CONDUCTEURS ET MATÉRIAUX TECH
    # -----------------------------------------------------------------------

    "SILICON": {
        "EU27": {
            "hhi": 55, "geo": 35, "trade_dep": 65, "vol": 35,
            "description": "Silicium métal : dépendance CN (~65%) mais aussi NO/IS"
        },
        "CN": {
            "hhi": 35, "geo": 15, "trade_dep": 10, "vol": 28,
            "description": "1er producteur mondial silicium métal (70% mondial)"
        },
        "US": {
            "hhi": 45, "geo": 28, "trade_dep": 55, "vol": 30,
            "description": "Production REC Silicon + imports — semi-auto-suffisant"
        },
        "JP": {
            "hhi": 50, "geo": 30, "trade_dep": 60, "vol": 32,
            "description": "Wafers SiC domestiques (Shin-Etsu) + import métal CN"
        },
        "GLOBAL": {
            "hhi": 50, "geo": 28, "trade_dep": 38, "vol": 30,
            "description": "Risque modéré — matière première relativement diversifiée"
        },
    },

    "GALLIUM": {
        "EU27": {
            "hhi": 94, "geo": 85, "trade_dep": 97, "vol": 90,
            "description": "Restrictions export CN (août 2023) — impact immédiat EU"
        },
        "CN": {
            "hhi": 25, "geo": 10, "trade_dep": 3, "vol": 60,
            "description": "98% production mondiale — levier export utilisé en 2023"
        },
        "US": {
            "hhi": 88, "geo": 78, "trade_dep": 92, "vol": 82,
            "description": "Quasi-aucune production primaire — exposé aux restrictions CN"
        },
        "JP": {
            "hhi": 90, "geo": 80, "trade_dep": 93, "vol": 80,
            "description": "Recyclage GaAs + stocks DoD — exposition aux restrictions CN"
        },
        "GLOBAL": {
            "hhi": 92, "geo": 75, "trade_dep": 68, "vol": 78,
            "description": "Concentration extrême CN — restrictions 2023 confirmées"
        },
    },

    "GERMANIUM": {
        "EU27": {
            "hhi": 90, "geo": 82, "trade_dep": 95, "vol": 85,
            "description": "Restrictions export CN (août 2023) — fibre optique/IR"
        },
        "CN": {
            "hhi": 28, "geo": 12, "trade_dep": 5, "vol": 62,
            "description": "60-80% production mondiale — contrôle affinage stratégique"
        },
        "US": {
            "hhi": 82, "geo": 72, "trade_dep": 88, "vol": 78,
            "description": "Umicore/5N Plus récupération — mais dépendance affineurs CN"
        },
        "JP": {
            "hhi": 84, "geo": 74, "trade_dep": 90, "vol": 76,
            "description": "Recyclage fibre optique + accords bilatéraux Japon-CN"
        },
        "GLOBAL": {
            "hhi": 86, "geo": 68, "trade_dep": 62, "vol": 78,
            "description": "CN dominant — sous-produit zinc (Zn) = dépendance cascade"
        },
    },

    "INDIUM": {
        "EU27": {
            "hhi": 72, "geo": 55, "trade_dep": 80, "vol": 65,
            "description": "ITO écrans tactiles — dépendance CN/KR mais recyclage possible"
        },
        "CN": {
            "hhi": 32, "geo": 18, "trade_dep": 8, "vol": 48,
            "description": "Producteur majeur — sous-produit zinc/plomb"
        },
        "US": {
            "hhi": 62, "geo": 45, "trade_dep": 70, "vol": 58,
            "description": "Récupération secondaire + import — marché plus liquide"
        },
        "JP": {
            "hhi": 55, "geo": 38, "trade_dep": 62, "vol": 55,
            "description": "Recyclage ITO (Indium Recovery) — meilleure autonomie relative"
        },
        "GLOBAL": {
            "hhi": 65, "geo": 45, "trade_dep": 48, "vol": 58,
            "description": "Moins concentré que Ga/Ge — sous-produit industriel"
        },
    },

    "ARSENIC": {
        "EU27": {
            "hhi": 65, "geo": 45, "trade_dep": 72, "vol": 42,
            "description": "AsGa semi-conducteurs — dépendance CN mais marché plus large"
        },
        "CN": {
            "hhi": 30, "geo": 15, "trade_dep": 5, "vol": 32,
            "description": "1er producteur — mais marché mondial moins concentré"
        },
        "US": {
            "hhi": 55, "geo": 35, "trade_dep": 60, "vol": 38,
            "description": "Traitement domestique + import CN — exposition modérée"
        },
        "JP": {
            "hhi": 58, "geo": 38, "trade_dep": 62, "vol": 38,
            "description": "AsGa pour semiconducteurs — fournisseurs diversifiés"
        },
        "GLOBAL": {
            "hhi": 58, "geo": 38, "trade_dep": 40, "vol": 38,
            "description": "Risque modéré — production plus dispersée"
        },
    },

    "SELENIUM": {
        "EU27": {
            "hhi": 60, "geo": 42, "trade_dep": 68, "vol": 50,
            "description": "Cellules CIGS + verre — sous-produit cuivre (Boliden NO)"
        },
        "CN": {
            "hhi": 32, "geo": 18, "trade_dep": 8, "vol": 40,
            "description": "Producteur important — mais marché mondial diversifié"
        },
        "US": {
            "hhi": 52, "geo": 32, "trade_dep": 58, "vol": 44,
            "description": "Récupération fonderies cuivre — production secondaire"
        },
        "JP": {
            "hhi": 54, "geo": 34, "trade_dep": 60, "vol": 44,
            "description": "Sous-produit raffinage cuivre + import"
        },
        "GLOBAL": {
            "hhi": 55, "geo": 35, "trade_dep": 40, "vol": 44,
            "description": "Sous-produit Cu — dépend de la santé du marché cuivre"
        },
    },

    "TELLURIUM": {
        "EU27": {
            "hhi": 75, "geo": 58, "trade_dep": 82, "vol": 70,
            "description": "CdTe panneaux solaires (First Solar) — sous-produit Cu CN"
        },
        "CN": {
            "hhi": 35, "geo": 20, "trade_dep": 6, "vol": 52,
            "description": "Producteur majeur (~60% mondial) — contrôle Cu/Au affineurs"
        },
        "US": {
            "hhi": 62, "geo": 42, "trade_dep": 65, "vol": 62,
            "description": "First Solar recyclage CdTe — but import CN pour production"
        },
        "JP": {
            "hhi": 65, "geo": 45, "trade_dep": 70, "vol": 62,
            "description": "Sous-produit Cu domestique + import — risque modéré"
        },
        "GLOBAL": {
            "hhi": 68, "geo": 48, "trade_dep": 48, "vol": 62,
            "description": "Sous-produit Cu — boom CdTe tire la demande (énergie solaire)"
        },
    },
}
