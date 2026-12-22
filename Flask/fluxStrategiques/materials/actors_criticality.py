"""
ACTORS_CRITICALITY — Industrial actors per strategic material.
Each actor has dual tickers (yfinance + AKShare) for cross-market coverage.

Roles:
  producer   — Mining/extraction companies (Sankey column 1)
  refiner    — Refining/processing companies (Sankey column 1-2 bridge)
  transformer — Transforms raw material into components (Sankey column 2)
  end_user   — Major listed companies in final sectors (Sankey column 3)

Sources:
- USGS Mineral Commodity Summaries 2025
- S&P Global Market Intelligence
- Company annual reports / investor relations
- AKShare material mapping (Flask/fluxStrategiques/akshare_material_mapping.py)
"""


ACTORS_CRITICALITY = {

    # ==================== CRITICAL MINERALS ====================

    "LITHIUM": [
        # Producers
        {"name": "Albemarle", "country": "US", "role": "producer",
         "ticker_yf": "ALB", "ticker_ak": None, "market_cap": "large"},
        {"name": "SQM", "country": "CL", "role": "producer",
         "ticker_yf": "SQM", "ticker_ak": None, "market_cap": "large"},
        {"name": "Pilbara Minerals", "country": "AU", "role": "producer",
         "ticker_yf": "PLS.AX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Tianqi Lithium", "country": "CN", "role": "producer",
         "ticker_yf": "002466.SZ", "ticker_ak": "002466", "market_cap": "large"},
        {"name": "Ganfeng Lithium", "country": "CN", "role": "refiner",
         "ticker_yf": "002460.SZ", "ticker_ak": "002460", "market_cap": "large"},
        # Positions de REMX (liste validée par l'auteur le 07/11/2026, addendum 96) ; taille de marché non relevée
        # Liontown : Kathleen Valley, 392 kdmt de concentré sur l'exercice 2026 (rapport annuel)
        {"name": "Liontown Resources", "country": "AU", "role": "producer",
         "ticker_yf": "LTR.AX", "ticker_ak": None, "market_cap": None},
        # Core Lithium : Finniss redémarré, premier concentré le 08/09/2026 (annonce ASX)
        {"name": "Core Lithium", "country": "AU", "role": "producer",
         "ticker_yf": "CXO.AX", "ticker_ak": None, "market_cap": None},
        # Elevra : North American Lithium (Québec), 198 kdmt sur l'exercice 2026 (20-F, SEC)
        {"name": "Elevra Lithium", "country": "CA", "role": "producer",
         "ticker_yf": "ELVR", "ticker_ak": None, "market_cap": None},
        # Lithium Argentina : 44,8 % de Cauchari-Olaroz, 34,1 kt de carbonate en 2025 (site investisseurs)
        {"name": "Lithium Argentina", "country": "AR", "role": "producer",
         "ticker_yf": "LAR", "ticker_ak": None, "market_cap": None},
        # Sigma : Grota do Cirilo, concentré 44,0 / 3,0 / 23,6 / 35,4 kt (3T25 à 2T26, MD&A du 2T26) ; mine et usine en
        # suspension partielle depuis la semaine du 17/07/2026, dans l'attente d'un accord (TAC) avec le Minas Gerais
        {"name": "Sigma Lithium", "country": "BR", "role": "producer",
         "ticker_yf": "SGML", "ticker_ak": None, "market_cap": None},
        # AMG : concentré du Brésil (23 672 t sèches vendues au 3T26, résultats du 05/11/2026). La raffinerie
        # d'hydroxyde de Bitterfeld (DE) n'a publié aucun volume (produit non qualifié) : absente (règle 8)
        {"name": "AMG Critical Materials (lithium, Brésil)", "country": "BR", "role": "producer",
         "ticker_yf": "AMG.AS", "ticker_ak": None, "market_cap": None},
        # Transformers
        {"name": "CATL", "country": "CN", "role": "transformer",
         "ticker_yf": "300750.SZ", "ticker_ak": "300750", "market_cap": "large"},
        {"name": "LG Energy Solution", "country": "KR", "role": "transformer",
         "ticker_yf": "373220.KS", "ticker_ak": None, "market_cap": "large"},
        {"name": "Samsung SDI", "country": "KR", "role": "transformer",
         "ticker_yf": "006400.KS", "ticker_ak": None, "market_cap": "large"},
        # End users
        {"name": "Tesla", "country": "US", "role": "end_user",
         "ticker_yf": "TSLA", "ticker_ak": None, "market_cap": "large"},
        {"name": "BYD", "country": "CN", "role": "end_user",
         "ticker_yf": "1211.HK", "ticker_ak": "002594", "market_cap": "large"},
    ],

    "COBALT": [
        {"name": "Glencore", "country": "CH", "role": "producer",
         "ticker_yf": "GLEN.L", "ticker_ak": None, "market_cap": "large"},
        {"name": "CMOC Group", "country": "CN", "role": "producer",
         "ticker_yf": "603993.SS", "ticker_ak": "603993", "market_cap": "large"},
        {"name": "Huayou Cobalt", "country": "CN", "role": "refiner",
         "ticker_yf": "603799.SS", "ticker_ak": "603799", "market_cap": "mid"},
        {"name": "Umicore", "country": "BE", "role": "refiner",
         "ticker_yf": "UMI.BR", "ticker_ak": None, "market_cap": "mid"},
        # Lianyou Metals (REMX, addendum 96) : carbonate de cobalt, Pingtung (fiche de la société)
        {"name": "Lianyou Metals", "country": "TW", "role": "refiner",
         "ticker_yf": "7610.TW", "ticker_ak": None, "market_cap": None},
        {"name": "CATL", "country": "CN", "role": "transformer",
         "ticker_yf": "300750.SZ", "ticker_ak": "300750", "market_cap": "large"},
        {"name": "Apple", "country": "US", "role": "end_user",
         "ticker_yf": "AAPL", "ticker_ak": None, "market_cap": "large"},
    ],

    "COPPER": [
        {"name": "Freeport-McMoRan", "country": "US", "role": "producer",
         "ticker_yf": "FCX", "ticker_ak": None, "market_cap": "large"},
        {"name": "BHP", "country": "AU", "role": "producer",
         "ticker_yf": "BHP", "ticker_ak": None, "market_cap": "large"},
        {"name": "Southern Copper", "country": "MX", "role": "producer",
         "ticker_yf": "SCCO", "ticker_ak": None, "market_cap": "large"},
        {"name": "Jiangxi Copper", "country": "CN", "role": "refiner",
         "ticker_yf": "600362.SS", "ticker_ak": "600362", "market_cap": "mid"},
        {"name": "Tongling Nonferrous", "country": "CN", "role": "refiner",
         "ticker_yf": "000630.SZ", "ticker_ak": "000630", "market_cap": "mid"},
        {"name": "Nexans", "country": "FR", "role": "transformer",
         "ticker_yf": "NEX.PA", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Prysmian", "country": "IT", "role": "transformer",
         "ticker_yf": "PRY.MI", "ticker_ak": None, "market_cap": "large"},
    ],

    "NICKEL": [
        {"name": "Norilsk Nickel", "country": "RU", "role": "producer",
         "ticker_yf": "GMKN.ME", "ticker_ak": None, "market_cap": "large"},
        {"name": "Vale", "country": "BR", "role": "producer",
         "ticker_yf": "VALE", "ticker_ak": None, "market_cap": "large"},
        {"name": "PT Aneka Tambang", "country": "ID", "role": "producer",
         "ticker_yf": "ANTM.JK", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Jilin Jien Nickel", "country": "CN", "role": "refiner",
         "ticker_yf": "600432.SS", "ticker_ak": "600432", "market_cap": "mid"},
        {"name": "Sumitomo Metal Mining", "country": "JP", "role": "refiner",
         "ticker_yf": "5713.T", "ticker_ak": None, "market_cap": "large"},
    ],

    "GRAPHITE": [
        {"name": "Syrah Resources", "country": "AU", "role": "producer",
         "ticker_yf": "SYR.AX", "ticker_ak": None, "market_cap": "small"},
        {"name": "BTR New Material", "country": "CN", "role": "refiner",
         "ticker_yf": None, "ticker_ak": "835185", "market_cap": "mid"},
        {"name": "Showa Denko (Resonac)", "country": "JP", "role": "transformer",
         "ticker_yf": "4004.T", "ticker_ak": None, "market_cap": "large"},
        {"name": "CATL", "country": "CN", "role": "end_user",
         "ticker_yf": "300750.SZ", "ticker_ak": "300750", "market_cap": "large"},
    ],

    "MANGANESE": [
        {"name": "South32", "country": "AU", "role": "producer",
         "ticker_yf": "S32.AX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Eramet", "country": "FR", "role": "producer",
         "ticker_yf": "ERA.PA", "ticker_ak": None, "market_cap": "mid"},
        {"name": "MOIL", "country": "IN", "role": "producer",
         "ticker_yf": "MOIL.NS", "ticker_ak": None, "market_cap": "small"},
        {"name": "Ningxia Tianyuan Manganese", "country": "CN", "role": "refiner",
         "ticker_yf": None, "ticker_ak": "600549", "market_cap": "mid"},
    ],

    # ==================== SEMICONDUCTORS ====================

    "SILICON": [
        {"name": "Elkem", "country": "NO", "role": "producer",
         "ticker_yf": "ELK.OL", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Ferroglobe", "country": "US", "role": "producer",
         "ticker_yf": "GSM", "ticker_ak": None, "market_cap": "small"},
        {"name": "LONGi Green Energy", "country": "CN", "role": "transformer",
         "ticker_yf": "601012.SS", "ticker_ak": "601012", "market_cap": "large"},
        {"name": "Tongwei", "country": "CN", "role": "transformer",
         "ticker_yf": "600438.SS", "ticker_ak": "600438", "market_cap": "large"},
        {"name": "Shin-Etsu Chemical", "country": "JP", "role": "refiner",
         "ticker_yf": "4063.T", "ticker_ak": None, "market_cap": "large"},
        # TSMC et GlobalFoundries : fonderies, elles gravent les plaquettes de silicium, elles le transforment (étiquette
        # « end_user » corrigée le 08/11/2026, addendum 98 ; les deux rôles lisent le matériau comme un coût)
        {"name": "TSMC", "country": "TW", "role": "transformer",
         "ticker_yf": "TSM", "ticker_ak": None, "market_cap": "large"},
        {"name": "GlobalFoundries", "country": "US", "role": "transformer",
         "ticker_yf": "GFS", "ticker_ak": None, "market_cap": "large"},
        # Nvidia (addendum 98) : puces gravées par des fonderies (TSMC, Samsung) sur des plaquettes de silicium
        # (10-K de l'exercice clos le 25/01/2026, « Manufacturing »)
        {"name": "NVIDIA", "country": "US", "role": "end_user",
         "ticker_yf": "NVDA", "ticker_ak": None, "market_cap": "large"},
    ],

    "GALLIUM": [
        {"name": "China Northern Rare Earth", "country": "CN", "role": "producer",
         "ticker_yf": "600111.SS", "ticker_ak": "600111", "market_cap": "large"},
        {"name": "Jiangsu Changjiang Electronics", "country": "CN", "role": "producer",
         "ticker_yf": "600584.SS", "ticker_ak": "600584", "market_cap": "mid"},
        {"name": "AXT Inc", "country": "US", "role": "refiner",
         "ticker_yf": "AXTI", "ticker_ak": None, "market_cap": "small"},
        {"name": "Coherent (ex II-VI)", "country": "US", "role": "transformer",
         "ticker_yf": "COHR", "ticker_ak": None, "market_cap": "large"},
        {"name": "Qualcomm", "country": "US", "role": "end_user",
         "ticker_yf": "QCOM", "ticker_ak": None, "market_cap": "large"},
        {"name": "Skyworks Solutions", "country": "US", "role": "end_user",
         "ticker_yf": "SWKS", "ticker_ak": None, "market_cap": "large"},
    ],

    "GERMANIUM": [
        {"name": "Yunnan Chihong Zinc & Germanium", "country": "CN", "role": "producer",
         "ticker_yf": "600497.SS", "ticker_ak": "600497", "market_cap": "mid"},
        {"name": "Yunnan Germanium", "country": "CN", "role": "producer",
         "ticker_yf": "002428.SZ", "ticker_ak": "002428", "market_cap": "small"},
        {"name": "Umicore", "country": "BE", "role": "refiner",
         "ticker_yf": "UMI.BR", "ticker_ak": None, "market_cap": "mid"},
        {"name": "L3Harris Technologies", "country": "US", "role": "end_user",
         "ticker_yf": "LHX", "ticker_ak": None, "market_cap": "large"},
        {"name": "Thales", "country": "FR", "role": "end_user",
         "ticker_yf": "HO.PA", "ticker_ak": None, "market_cap": "large"},
    ],

    "INDIUM": [
        {"name": "Korea Zinc", "country": "KR", "role": "producer",
         "ticker_yf": "010130.KS", "ticker_ak": None, "market_cap": "large"},
        {"name": "Chenzhou City Jingui Silver", "country": "CN", "role": "producer",
         "ticker_yf": "600711.SS", "ticker_ak": "600711", "market_cap": "small"},
        {"name": "Nyrstar", "country": "BE", "role": "refiner",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "mid"},
        {"name": "Corning", "country": "US", "role": "end_user",
         "ticker_yf": "GLW", "ticker_ak": None, "market_cap": "large"},
    ],

    "ARSENIC": [
        {"name": "Yunnan Chihong Zinc & Germanium", "country": "CN", "role": "producer",
         "ticker_yf": "600497.SS", "ticker_ak": "600497", "market_cap": "mid"},
        {"name": "Coherent (ex II-VI)", "country": "US", "role": "end_user",
         "ticker_yf": "COHR", "ticker_ak": None, "market_cap": "large"},
    ],

    "SELENIUM": [
        {"name": "Aurubis", "country": "DE", "role": "producer",
         "ticker_yf": "NDA.DE", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Mitsubishi Materials", "country": "JP", "role": "refiner",
         "ticker_yf": "5711.T", "ticker_ak": None, "market_cap": "mid"},
        {"name": "First Solar", "country": "US", "role": "end_user",
         "ticker_yf": "FSLR", "ticker_ak": None, "market_cap": "large"},
    ],

    "TELLURIUM": [
        {"name": "Aurubis", "country": "DE", "role": "producer",
         "ticker_yf": "NDA.DE", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Boliden", "country": "SE", "role": "producer",
         "ticker_yf": "BOL.ST", "ticker_ak": None, "market_cap": "mid"},
        {"name": "First Solar", "country": "US", "role": "end_user",
         "ticker_yf": "FSLR", "ticker_ak": None, "market_cap": "large"},
    ],

    # ==================== ANTIMONY ====================

    "ANTIMONY": [
        {"name": "Perpetua Resources", "country": "US", "role": "producer",
         "ticker_yf": "PPTA", "ticker_ak": None, "market_cap": "small"},
        {"name": "Hunan Gold", "country": "CN", "role": "producer",
         "ticker_yf": "002155.SZ", "ticker_ak": "002155", "market_cap": "mid"},
        {"name": "Mandalay Resources", "country": "CA", "role": "producer",
         "ticker_yf": "MND.TO", "ticker_ak": None, "market_cap": "small"},
        {"name": "Lockheed Martin", "country": "US", "role": "end_user",
         "ticker_yf": "LMT", "ticker_ak": None, "market_cap": "large"},
        {"name": "BAE Systems", "country": "GB", "role": "end_user",
         "ticker_yf": "BA.L", "ticker_ak": None, "market_cap": "large"},
    ],

    # ==================== RARE EARTHS ====================
    # Shared producers across all REE — differentiated by end_user/transformer

    "NEODYMIUM": [
        {"name": "China Northern Rare Earth", "country": "CN", "role": "producer",
         "ticker_yf": "600111.SS", "ticker_ak": "600111", "market_cap": "large"},
        {"name": "Lynas Rare Earths", "country": "AU", "role": "producer",
         "ticker_yf": "LYC.AX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "MP Materials", "country": "US", "role": "producer",
         "ticker_yf": "MP", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Shenghe Resources", "country": "CN", "role": "refiner",
         "ticker_yf": "600392.SS", "ticker_ak": "600392", "market_cap": "mid"},
        {"name": "Shin-Etsu Chemical", "country": "JP", "role": "transformer",
         "ticker_yf": "4063.T", "ticker_ak": None, "market_cap": "large"},
        {"name": "TDK Corporation", "country": "JP", "role": "transformer",
         "ticker_yf": "6762.T", "ticker_ak": None, "market_cap": "large"},
        {"name": "Vestas Wind Systems", "country": "DK", "role": "end_user",
         "ticker_yf": "VWS.CO", "ticker_ak": None, "market_cap": "large"},
        {"name": "Tesla", "country": "US", "role": "end_user",
         "ticker_yf": "TSLA", "ticker_ak": None, "market_cap": "large"},
    ],

    "DYSPROSIUM": [
        {"name": "China Northern Rare Earth", "country": "CN", "role": "producer",
         "ticker_yf": "600111.SS", "ticker_ak": "600111", "market_cap": "large"},
        {"name": "Lynas Rare Earths", "country": "AU", "role": "producer",
         "ticker_yf": "LYC.AX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Shenghe Resources", "country": "CN", "role": "refiner",
         "ticker_yf": "600392.SS", "ticker_ak": "600392", "market_cap": "mid"},
        {"name": "Nidec Corporation", "country": "JP", "role": "transformer",
         "ticker_yf": "6594.T", "ticker_ak": None, "market_cap": "large"},
    ],

    "TERBIUM": [
        {"name": "China Northern Rare Earth", "country": "CN", "role": "producer",
         "ticker_yf": "600111.SS", "ticker_ak": "600111", "market_cap": "large"},
        {"name": "MP Materials", "country": "US", "role": "producer",
         "ticker_yf": "MP", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Shenghe Resources", "country": "CN", "role": "refiner",
         "ticker_yf": "600392.SS", "ticker_ak": "600392", "market_cap": "mid"},
    ],

    "EUROPIUM": [
        {"name": "China Northern Rare Earth", "country": "CN", "role": "producer",
         "ticker_yf": "600111.SS", "ticker_ak": "600111", "market_cap": "large"},
        {"name": "GuangDong Rising Assets", "country": "CN", "role": "producer",
         "ticker_yf": "600259.SS", "ticker_ak": "600259", "market_cap": "mid"},
        {"name": "Lynas Rare Earths", "country": "AU", "role": "producer",
         "ticker_yf": "LYC.AX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Philips", "country": "NL", "role": "end_user",
         "ticker_yf": "PHG", "ticker_ak": None, "market_cap": "large"},
    ],

    "LANTHANUM": [
        {"name": "China Northern Rare Earth", "country": "CN", "role": "producer",
         "ticker_yf": "600111.SS", "ticker_ak": "600111", "market_cap": "large"},
        {"name": "Lynas Rare Earths", "country": "AU", "role": "producer",
         "ticker_yf": "LYC.AX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "BASF", "country": "DE", "role": "transformer",
         "ticker_yf": "BAS.DE", "ticker_ak": None, "market_cap": "large"},
        {"name": "Toyota", "country": "JP", "role": "end_user",
         "ticker_yf": "7203.T", "ticker_ak": None, "market_cap": "large"},
    ],

    "CERIUM": [
        {"name": "China Northern Rare Earth", "country": "CN", "role": "producer",
         "ticker_yf": "600111.SS", "ticker_ak": "600111", "market_cap": "large"},
        {"name": "Lynas Rare Earths", "country": "AU", "role": "producer",
         "ticker_yf": "LYC.AX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "MP Materials", "country": "US", "role": "producer",
         "ticker_yf": "MP", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Shin-Etsu Chemical", "country": "JP", "role": "transformer",
         "ticker_yf": "4063.T", "ticker_ak": None, "market_cap": "large"},
    ],

    "PRASEODYMIUM": [
        {"name": "China Northern Rare Earth", "country": "CN", "role": "producer",
         "ticker_yf": "600111.SS", "ticker_ak": "600111", "market_cap": "large"},
        {"name": "Lynas Rare Earths", "country": "AU", "role": "producer",
         "ticker_yf": "LYC.AX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Shenghe Resources", "country": "CN", "role": "refiner",
         "ticker_yf": "600392.SS", "ticker_ak": "600392", "market_cap": "mid"},
        {"name": "Airbus", "country": "FR", "role": "end_user",
         "ticker_yf": "AIR.PA", "ticker_ak": None, "market_cap": "large"},
    ],

    # ==================== STRATEGIC METALS (added 2026-08-08) ====================

    "TUNGSTEN": [
        # Producers
        {"name": "China Tungsten & Hightech Materials", "country": "CN", "role": "producer",
         "ticker_yf": "000657.SZ", "ticker_ak": "000657", "market_cap": "mid"},
        {"name": "Xiamen Tungsten", "country": "CN", "role": "producer",
         "ticker_yf": "600549.SS", "ticker_ak": "600549", "market_cap": "mid"},
        {"name": "Almonty Industries", "country": "CA", "role": "producer",
         "ticker_yf": "AII.TO", "ticker_ak": None, "market_cap": "small"},
        # Positions de REMX (addendum 96). EQ Resources : deux mines ; le poids de la position se répartit selon le WO3
        # produit par site (décision de l'auteur du 07/11/2026 : la production, pas le chiffre d'affaires), trimestre
        # clos le 30/09/2026, rapport trimestriel du 28/10/2026 (eqresources.com.au, annonce DGE78p)
        {"name": "EQ Resources", "country": "ES", "role": "producer",
         "ticker_yf": "EQR.AX", "ticker_ak": None, "market_cap": None,
         "sites": [{"name": "Barruecopardo", "country": "ES", "output": 34088},
                   {"name": "Mt Carbine", "country": "AU", "output": 17145}],
         "sites_measure": {"unit": "mtu WO3", "period": "2026-07/2026-09",
                           "source": "EQ Resources, rapport trimestriel du 28/10/2026"}},
        # Jiaxin : mine de Boguty (Kazakhstan), production commerciale depuis avril 2025 (HKEXnews)
        {"name": "Jiaxin International Resources", "country": "KZ", "role": "producer",
         "ticker_yf": "3858.HK", "ticker_ak": None, "market_cap": None},
        # Refiners/Transformers
        {"name": "Plansee Group", "country": "AT", "role": "refiner",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "large"},
        # Lianyou Metals (REMX, addendum 96) : tungstate de sodium, Pingtung (fiche de la société) ; raffinage ou
        # recyclage, non tranché : raffineur dans les deux cas
        {"name": "Lianyou Metals", "country": "TW", "role": "refiner",
         "ticker_yf": "7610.TW", "ticker_ak": None, "market_cap": None},
        {"name": "Sandvik", "country": "SE", "role": "transformer",
         "ticker_yf": "SAND.ST", "ticker_ak": None, "market_cap": "large"},
        {"name": "Kennametal", "country": "US", "role": "transformer",
         "ticker_yf": "KMT", "ticker_ak": None, "market_cap": "mid"},
        # End users
        {"name": "Rheinmetall", "country": "DE", "role": "end_user",
         "ticker_yf": "RHM.DE", "ticker_ak": None, "market_cap": "large"},
        {"name": "General Dynamics", "country": "US", "role": "end_user",
         "ticker_yf": "GD", "ticker_ak": None, "market_cap": "large"},
    ],

    "VANADIUM": [
        {"name": "Panzhihua Iron & Steel (PANGANG)", "country": "CN", "role": "producer",
         "ticker_yf": "000629.SZ", "ticker_ak": "000629", "market_cap": "mid"},
        {"name": "Largo Inc", "country": "CA", "role": "producer",
         "ticker_yf": "LGO.TO", "ticker_ak": None, "market_cap": "small"},
        {"name": "Bushveld Minerals", "country": "ZA", "role": "producer",
         "ticker_yf": "BMN.L", "ticker_ak": None, "market_cap": "small"},
        {"name": "EVRAZ", "country": "RU", "role": "producer",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "large"},
        # AMG (REMX, addendum 96) : vanadium tiré des catalyseurs usés, Zanesville (Ohio) (site de la société)
        {"name": "AMG Critical Materials (vanadium, États-Unis)", "country": "US", "role": "refiner",
         "ticker_yf": "AMG.AS", "ticker_ak": None, "market_cap": None},
        # VRFB end users
        {"name": "Invinity Energy Systems", "country": "GB", "role": "end_user",
         "ticker_yf": "IES.L", "ticker_ak": None, "market_cap": "small"},
        {"name": "Sumitomo Electric", "country": "JP", "role": "end_user",
         "ticker_yf": "5802.T", "ticker_ak": None, "market_cap": "large"},
    ],

    "TITANIUM": [
        {"name": "VSMPO-AVISMA", "country": "RU", "role": "producer",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "large"},
        {"name": "Baoji Titanium Industry", "country": "CN", "role": "producer",
         "ticker_yf": "600456.SS", "ticker_ak": "600456", "market_cap": "mid"},
        {"name": "Timet (PCC Forged Products)", "country": "US", "role": "refiner",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "large"},
        {"name": "Allegheny Technologies (ATI)", "country": "US", "role": "refiner",
         "ticker_yf": "ATI", "ticker_ak": None, "market_cap": "mid"},
        # Positions de REMX (addendum 96). Iluka : rutile et rutile synthétique, Australie (le zircon n'est pas dans le
        # graphe ; la raffinerie de terres rares d'Eneabba est en construction : pas de terres rares)
        {"name": "Iluka Resources", "country": "AU", "role": "producer",
         "ticker_yf": "ILU.AX", "ticker_ak": None, "market_cap": None},
        # IperionX : poudre de titane HAMR tirée de chutes, Virginie ; 8,7 t au 3T26 (rapport trimestriel du
        # 29/10/2026, lu dans ses reprises) ; métal comme Timet et ATI : raffineur
        {"name": "IperionX", "country": "US", "role": "refiner",
         "ticker_yf": "IPX", "ticker_ak": None, "market_cap": None},
        {"name": "Tronox", "country": "US", "role": "transformer",
         "ticker_yf": "TROX", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Chemours", "country": "US", "role": "transformer",
         "ticker_yf": "CC", "ticker_ak": None, "market_cap": "mid"},
        # End users aero/defense
        {"name": "Boeing", "country": "US", "role": "end_user",
         "ticker_yf": "BA", "ticker_ak": None, "market_cap": "large"},
        {"name": "Airbus", "country": "FR", "role": "end_user",
         "ticker_yf": "AIR.PA", "ticker_ak": None, "market_cap": "large"},
        {"name": "Safran", "country": "FR", "role": "end_user",
         "ticker_yf": "SAF.PA", "ticker_ak": None, "market_cap": "large"},
    ],

    "BISMUTH": [
        {"name": "Hunan Bismuth Industry", "country": "CN", "role": "producer",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "small"},
        {"name": "Yunnan Tin Group", "country": "CN", "role": "producer",
         "ticker_yf": "000960.SZ", "ticker_ak": "000960", "market_cap": "mid"},
        {"name": "5N Plus", "country": "CA", "role": "refiner",
         "ticker_yf": "VNP.TO", "ticker_ak": None, "market_cap": "small"},
        # End users pharma
        {"name": "Procter & Gamble", "country": "US", "role": "end_user",
         "ticker_yf": "PG", "ticker_ak": None, "market_cap": "large"},
    ],

    "FLUORSPAR": [
        {"name": "China Kings Resources", "country": "CN", "role": "producer",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "mid"},
        {"name": "Mexichem (Orbia)", "country": "MX", "role": "producer",
         "ticker_yf": "ORBIA.MX", "ticker_ak": None, "market_cap": "large"},
        {"name": "Ares Strategic Mining", "country": "CA", "role": "producer",
         "ticker_yf": "ARS.V", "ticker_ak": None, "market_cap": "small"},
        # HF downstream (semiconductors)
        {"name": "Honeywell", "country": "US", "role": "transformer",
         "ticker_yf": "HON", "ticker_ak": None, "market_cap": "large"},
        {"name": "Solvay", "country": "BE", "role": "transformer",
         "ticker_yf": "SOLB.BR", "ticker_ak": None, "market_cap": "large"},
        # End users
        {"name": "ASML", "country": "NL", "role": "end_user",
         "ticker_yf": "ASML", "ticker_ak": None, "market_cap": "large"},
    ],

    "HAFNIUM": [
        {"name": "Framatome (EDF)", "country": "FR", "role": "producer",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "large"},
        {"name": "Westinghouse (Cameco)", "country": "US", "role": "producer",
         "ticker_yf": "CCJ", "ticker_ak": None, "market_cap": "large"},
        {"name": "CNNC (China National Nuclear)", "country": "CN", "role": "producer",
         "ticker_yf": "601985.SS", "ticker_ak": "601985", "market_cap": "large"},
        {"name": "ATI (Allegheny Technologies)", "country": "US", "role": "transformer",
         "ticker_yf": "ATI", "ticker_ak": None, "market_cap": "mid"},
        # End users nuclear + semiconductors
        {"name": "EDF", "country": "FR", "role": "end_user",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "large"},
        {"name": "Intel", "country": "US", "role": "end_user",
         "ticker_yf": "INTC", "ticker_ak": None, "market_cap": "large"},
        # Nvidia (addendum 98) : diélectrique à l'oxyde d'hafnium des nœuds de gravure avancés de ses fonderies
        {"name": "NVIDIA", "country": "US", "role": "end_user",
         "ticker_yf": "NVDA", "ticker_ak": None, "market_cap": "large"},
    ],

    "SCANDIUM": [
        {"name": "Clean TeQ (Sunrise Energy Metals)", "country": "AU", "role": "producer",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "small"},
        {"name": "Rio Tinto (scandium byproduct)", "country": "AU", "role": "producer",
         "ticker_yf": "RIO", "ticker_ak": None, "market_cap": "large"},
        {"name": "RUSAL", "country": "RU", "role": "producer",
         "ticker_yf": None, "ticker_ak": None, "market_cap": "large"},
        {"name": "Bloom Energy", "country": "US", "role": "end_user",
         "ticker_yf": "BE", "ticker_ak": None, "market_cap": "mid"},
        {"name": "Airbus", "country": "FR", "role": "end_user",
         "ticker_yf": "AIR.PA", "ticker_ak": None, "market_cap": "large"},
    ],
}


# ==================== HELPER FUNCTIONS ====================

def get_actors(material_code):
    """Return list of actors for a material."""
    return ACTORS_CRITICALITY.get(material_code.upper(), [])


def get_actors_by_role(material_code, role):
    """Return actors filtered by role (producer/refiner/transformer/end_user)."""
    return [a for a in get_actors(material_code) if a["role"] == role]


def get_all_tickers():
    """Return deduplicated list of all tickers across all materials."""
    tickers_yf = set()
    tickers_ak = set()
    for actors in ACTORS_CRITICALITY.values():
        for a in actors:
            if a["ticker_yf"]:
                tickers_yf.add(a["ticker_yf"])
            if a["ticker_ak"]:
                tickers_ak.add(a["ticker_ak"])
    return {"yfinance": sorted(tickers_yf), "akshare": sorted(tickers_ak)}


def get_actors_for_application(material_code, application_name):
    """
    Return actors relevant for a specific application in the chain.
    Producers + refiners always shown, transformers/end_users filtered by relevance.
    """
    actors = get_actors(material_code)
    # All producers and refiners are relevant to any application
    upstream = [a for a in actors if a["role"] in ("producer", "refiner")]
    downstream = [a for a in actors if a["role"] in ("transformer", "end_user")]
    return upstream + downstream


def get_cn_actors():
    """Return all Chinese actors with AKShare tickers (for batch price fetching)."""
    result = {}
    for mat_code, actors in ACTORS_CRITICALITY.items():
        cn = [a for a in actors if a["ticker_ak"]]
        if cn:
            result[mat_code] = cn
    return result


def get_unique_companies():
    """Return deduplicated company list with all their material associations."""
    companies = {}
    for mat_code, actors in ACTORS_CRITICALITY.items():
        for a in actors:
            key = a["ticker_yf"] or a["name"]
            if key not in companies:
                companies[key] = {
                    "name": a["name"],
                    "country": a["country"],
                    "ticker_yf": a["ticker_yf"],
                    "ticker_ak": a["ticker_ak"],
                    "market_cap": a["market_cap"],
                    "materials": [],
                }
            companies[key]["materials"].append({
                "code": mat_code,
                "role": a["role"],
            })
    return companies


def actor_stats():
    """Return summary statistics about the actors database."""
    all_tickers = get_all_tickers()
    unique = get_unique_companies()
    cn_count = sum(1 for c in unique.values() if c["country"] == "CN")
    return {
        "total_entries": sum(len(v) for v in ACTORS_CRITICALITY.values()),
        "materials_covered": len(ACTORS_CRITICALITY),
        "unique_companies": len(unique),
        "unique_tickers_yf": len(all_tickers["yfinance"]),
        "unique_tickers_ak": len(all_tickers["akshare"]),
        "cn_companies": cn_count,
        "roles": {
            "producers": sum(1 for actors in ACTORS_CRITICALITY.values()
                           for a in actors if a["role"] == "producer"),
            "refiners": sum(1 for actors in ACTORS_CRITICALITY.values()
                          for a in actors if a["role"] == "refiner"),
            "transformers": sum(1 for actors in ACTORS_CRITICALITY.values()
                              for a in actors if a["role"] == "transformer"),
            "end_users": sum(1 for actors in ACTORS_CRITICALITY.values()
                           for a in actors if a["role"] == "end_user"),
        },
    }
