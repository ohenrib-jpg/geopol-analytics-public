"""
Mapping materiaux strategiques -> entreprises/indices chinois
Pour integration AkShare
"""

MATERIAL_TO_CHINESE_STOCKS = {
    # Terres rares - Principales compagnies chinoises
    'NEODYMIUM': {
        'stocks': ['600111'],  # China Northern Rare Earth Group
        'index': 'sh000001',
        'sector': 'Rare Earths Mining',
        'description': 'China Northern Rare Earth Group - principal producteur de terres rares'
    },
    'DYSPROSIUM': {
        'stocks': ['600111', '000758'],  # Northern RE + Jiangxi Copper
        'index': 'sh000001',
        'sector': 'Rare Earths',
        'description': 'Producteurs chinois de dysprosium'
    },
    'TERBIUM': {
        'stocks': ['600111'],
        'index': 'sh000001',
        'sector': 'Rare Earths',
        'description': 'China Northern Rare Earth Group - producteur de terbium'
    },
    'EUROPIUM': {
        'stocks': ['600111', '600259'],  # Northern RE + GuangDong Rising Assets
        'index': 'sh000001',
        'sector': 'Rare Earths',
        'description': 'Producteurs europium'
    },
    'LANTHANUM': {
        'stocks': ['600111'],
        'index': 'sh000001',
        'sector': 'Rare Earths Mining',
        'description': 'China Northern Rare Earth Group - lanthane'
    },
    'CERIUM': {
        'stocks': ['600111'],
        'index': 'sh000001',
        'sector': 'Rare Earths',
        'description': 'Producteurs cerium'
    },
    'PRASEODYMIUM': {
        'stocks': ['600111'],
        'index': 'sh000001',
        'sector': 'Rare Earths',
        'description': 'China Northern Rare Earth Group - praseodyme'
    },

    # Semi-conducteurs - Secteur tech chinois
    'GALLIUM': {
        'stocks': ['600584'],  # Jiangsu Changjiang Electronics
        'index': 'sz399006',   # ChiNext (tech)
        'sector': 'Semiconductors',
        'description': 'Jiangsu Changjiang Electronics - semi-conducteurs gallium'
    },
    'GERMANIUM': {
        'stocks': ['000969'],  # Anhui Conch Cement (proxy)
        'index': 'sz399006',
        'sector': 'Semiconductors Materials',
        'description': 'Anhui Conch Cement - proxy germanium (materiaux)'
    },
    'SILICON': {
        'stocks': ['601012'],  # Longi Green Energy (panneaux solaires)
        'index': 'sz399006',
        'sector': 'Silicon & Solar',
        'description': 'Longi Green Energy - silicium pour panneaux solaires'
    },
    'INDIUM': {
        'stocks': ['600711'],  # Chenzhou City Jingui Silver
        'index': 'sz399006',
        'sector': 'Semiconductors',
        'description': 'Chenzhou City Jingui Silver - indium'
    },
    'ARSENIC': {
        'stocks': ['600497'],  # Yunnan Chihong Zinc & Germanium
        'index': 'sz399006',
        'sector': 'Semiconductors',
        'description': 'Yunnan Chihong Zinc & Germanium - arsenic'
    },
    'SELENIUM': {
        'stocks': ['600497'],  # Yunnan Chihong Zinc & Germanium
        'index': 'sz399006',
        'sector': 'Semiconductors',
        'description': 'Yunnan Chihong Zinc & Germanium - selenium'
    },
    'TELLURIUM': {
        'stocks': ['600497'],  # Yunnan Chihong Zinc & Germanium
        'index': 'sz399006',
        'sector': 'Semiconductors',
        'description': 'Yunnan Chihong Zinc & Germanium - tellurium'
    },

    # Lithium - Secteur batteries
    'LITHIUM': {
        'stocks': ['002466', '300750'],  # Tianqi Lithium, CATL
        'index': 'sz399001',
        'sector': 'Lithium & Batteries',
        'description': 'Tianqi Lithium et CATL - lithium et batteries'
    },

    # Graphite
    'GRAPHITE': {
        'stocks': ['600478'],  # Heilongjiang Chenming Paper
        'index': 'sh000001',
        'sector': 'Graphite Mining',
        'description': 'Heilongjiang Chenming Paper - graphite'
    },

    # Cobalt
    'COBALT': {
        'stocks': ['603799'],  # Huayou Cobalt
        'index': 'sz399001',
        'sector': 'Cobalt Mining',
        'description': 'Huayou Cobalt - producteur cobalt'
    },

    # Nickel
    'NICKEL': {
        'stocks': ['600432'],  # Jilin Jien Nickel
        'index': 'sh000001',
        'sector': 'Nickel Mining',
        'description': 'Jilin Jien Nickel - nickel'
    },

    # Cuivre
    'COPPER': {
        'stocks': ['600362', '000630'],  # Jiangxi Copper, Tongling Nonferrous
        'index': 'sh000001',
        'sector': 'Copper Mining',
        'description': 'Principaux producteurs chinois de cuivre'
    },

    # Aluminium
    'ALUMINUM': {
        'stocks': ['601600', '000807'],  # Aluminum Corp of China, Yunnan Aluminium
        'index': 'sh000001',
        'sector': 'Aluminum',
        'description': 'Producteurs chinois d\'aluminium'
    },

    # Uranium
    'URANIUM': {
        'stocks': ['601899'],  # Zijin Mining
        'index': 'sh000001',
        'sector': 'Uranium Mining',
        'description': 'Zijin Mining - uranium'
    }
}


def get_chinese_stocks_for_material(material_code: str):
    """Retourne les informations de mapping pour un materiau"""
    return MATERIAL_TO_CHINESE_STOCKS.get(material_code.upper(), {})


def get_all_materials_with_mapping():
    """Retourne la liste de tous les materiaux ayant un mapping"""
    return list(MATERIAL_TO_CHINESE_STOCKS.keys())


if __name__ == "__main__":
    # Test du module
    print("Mapping materiaux strategiques -> actions chinoises")
    print(f"Materiaux supportes: {len(MATERIAL_TO_CHINESE_STOCKS)}")

    test_materials = ['NEODYMIUM', 'LITHIUM', 'GALLIUM', 'COPPER']
    for mat in test_materials:
        info = get_chinese_stocks_for_material(mat)
        if info:
            print(f"\n{mat}:")
            print(f"  Stocks: {info.get('stocks', [])}")
            print(f"  Index: {info.get('index', 'N/A')}")
            print(f"  Secteur: {info.get('sector', 'N/A')}")
        else:
            print(f"\n{mat}: Pas de mapping disponible")