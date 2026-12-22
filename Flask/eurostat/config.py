# Constantes Eurostat
BASE_URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
METADATA_URL = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0"

# Pays EU suivis (code ISO2 → label)
EU_COUNTRIES = {
    'FR': 'France',
    'DE': 'Allemagne',
    'IT': 'Italie',
    'ES': 'Espagne',
    'NL': 'Pays-Bas',
    'BE': 'Belgique',
    'PL': 'Pologne',
    'EU27_2020': 'EU-27',
}

# Nombre de périodes à récupérer par fréquence
PERIODS_BY_FREQUENCY = {
    'monthly': 12,    # 12 mois d'historique
    'quarterly': 8,   # 8 trimestres (2 ans)
    'annual': 5,      # 5 ans
}

# Datasets clés avec leurs dimensions
KEY_DATASETS = {
    'gdp': {
        'code': 'namq_10_gdp',
        'name': 'GDP and main components',
        'dimensions': {
            'unit': ['CP_MEUR', 'CLV10_MEUR', 'CLV_PCH_PRE'],
            's_adj': ['SCA', 'NSA'],
            'na_item': ['B1GQ', 'B1G'],
            'geo': ['FR', 'DE', 'IT', 'ES', 'EU27_2020']
        }
    },
    'inflation': {
        'code': 'prc_hicp_manr',
        'name': 'HICP - monthly annual rate of change',
        'dimensions': {
            'coicop': ['CP00', 'FOOD', 'NRG'],
            'geo': ['FR', 'DE', 'IT', 'ES', 'EU27_2020']
        }
    },
    'unemployment': {
        'code': 'une_rt_m',
        'name': 'Unemployment rate',
        'dimensions': {
            's_adj': ['SA', 'NSA'],
            'age': ['TOTAL', 'Y15-24', 'Y25-74'],
            'sex': ['T', 'M', 'F'],
            'geo': ['FR', 'DE', 'IT', 'ES', 'EU27_2020']
        }
    },
    'trade': {
        'code': 'ext_lt_intratrd',
        'name': 'Intra and Extra-EU trade by Member State and by product group',
        'dimensions': {
            'freq': ['A'],  # Annual
            'indic_et': ['PC_TOT_IMP', 'PC_TOT_EXP', 'MIO_BAL_VAL'],  # Import share, export share, balance value
            'sitc06': ['TOTAL', 'SITC0_1', 'SITC2_4', 'SITC3', 'SITC5', 'SITC6_8', 'SITC7', 'SITC9'],
            'partner': ['EU27_2020', 'EXT_EU27_2020', 'WORLD'],
            'geo': ['FR', 'DE', 'IT', 'ES', 'EU27_2020'],
            'time': []  # Will be filled automatically
        }
    },
    'gini': {
        'code': 'tessi190',
        'name': 'Gini coefficient of equivalised disposable income',
        'dimensions': {
            'geo': ['FR', 'DE', 'IT', 'ES', 'EU27_2020']
        }
    },
    # --- Eau & Environnement ---
    'water_abstraction': {
        'code': 'env_wat_abs',
        'name': 'Water abstraction by source and sector',
        'dimensions': {
            'wat_proc': ['ABS', 'ABS_PWS', 'ABS_AGR', 'ABS_MAN', 'ABS_ELC', 'ABS_HH'],
            'wat_src': ['FRW', 'FRW_SUP', 'FRW_GW'],
            'unit': ['MIO_M3', 'M3_HAB'],
            'geo': ['FR', 'DE', 'IT', 'ES', 'NL', 'BE', 'PL', 'EU27_2020']
        }
    },
    'water_resources': {
        'code': 'env_wat_res',
        'name': 'Renewable freshwater resources',
        'dimensions': {
            'wat_proc': ['PREC', 'EVT', 'INTFL', 'INF_ACT', 'OUTFL_T', 'RFW'],
            'unit': ['MIO_M3', 'M3_HAB'],
            'geo': ['FR', 'DE', 'IT', 'ES', 'NL', 'BE', 'PL', 'EU27_2020']
        }
    },
    'water_use': {
        'code': 'env_wat_use',
        'name': 'Water made available for use',
        'dimensions': {
            'wat_proc': ['USE', 'ABS', 'ABS_PWS', 'IMP', 'EXP', 'LOSS', 'RES'],
            'wat_src': ['TOTAL', 'NFRW', 'DES', 'REUS'],
            'unit': ['MIO_M3', 'M3_HAB'],
            'geo': ['FR', 'DE', 'IT', 'ES', 'NL', 'BE', 'PL', 'EU27_2020']
        }
    }
}

# Configuration des indicateurs (geo/country substituable dynamiquement)
# 'frequency' contrôle lastTimePeriod via PERIODS_BY_FREQUENCY
INDICATORS_CONFIG = {
    'gdp': {
        'frequency': 'quarterly',
        'eurostat': {
            'dataset': 'namq_10_gdp',
            'params': {'geo': 'FR', 'unit': 'CLV_PCH_PRE', 's_adj': 'SCA', 'na_item': 'B1GQ'}
        },
        'world_bank': {'indicator': 'NY.GDP.MKTP.KD.ZG', 'country': 'FR'},
        'oecd': {'dataset': 'QNA', 'subject': 'GDP', 'measure': 'CQRSA'}
    },
    'inflation': {
        'frequency': 'monthly',
        'eurostat': {
            'dataset': 'prc_hicp_manr',
            'params': {'geo': 'FR', 'coicop': 'CP00'}
        },
        'world_bank': {'indicator': 'FP.CPI.TOTL.ZG', 'country': 'FR'},
        'oecd': {'dataset': 'CPI', 'subject': 'TOT', 'measure': 'GY'}
    },
    'unemployment': {
        'frequency': 'monthly',
        'eurostat': {
            'dataset': 'une_rt_m',
            'params': {'geo': 'FR', 's_adj': 'SA', 'age': 'TOTAL', 'sex': 'T', 'unit': 'PC_ACT'}
        },
        'world_bank': {'indicator': 'SL.UEM.TOTL.ZS', 'country': 'FR'},
        'oecd': {'dataset': 'LFS', 'subject': 'UNR', 'measure': 'PC_LF'}
    },
    'trade_balance': {
        'frequency': 'annual',
        'eurostat': {
            'dataset': 'ext_lt_intratrd',
            'params': {'geo': 'FR', 'partner': 'WORLD', 'indic_et': 'MIO_BAL_VAL', 'sitc06': 'TOTAL', 'freq': 'A'}
        },
        'world_bank': {'indicator': 'NE.RSB.GNFS.CD', 'country': 'FR'},
        'oecd': {'dataset': 'EO', 'subject': 'TB', 'measure': 'PC_GDP'}
    },
    'gini': {
        'frequency': 'annual',
        'eurostat': {
            'dataset': 'tessi190',
            'params': {'geo': 'FR'}
        },
        'world_bank': {'indicator': 'SI.POV.GINI', 'country': 'FR'},
        'oecd': {'dataset': 'IDD', 'subject': 'GINI', 'measure': 'A'}
    },
    # --- Eau & Environnement ---
    'water_abstraction': {
        'frequency': 'annual',
        'eurostat': {
            'dataset': 'env_wat_abs',
            'params': {'geo': 'FR', 'wat_proc': 'ABS', 'wat_src': 'FRW', 'unit': 'MIO_M3'}
        },
        'world_bank': {'indicator': 'ER.H2O.FWTL.K3', 'country': 'FR'}
    },
    'water_resources': {
        'frequency': 'annual',
        'eurostat': {
            'dataset': 'env_wat_res',
            'params': {'geo': 'FR', 'wat_proc': 'RFW', 'unit': 'M3_HAB'}
        },
        'world_bank': {'indicator': 'ER.H2O.INTR.PC', 'country': 'FR'}
    },
    'water_use': {
        'frequency': 'annual',
        'eurostat': {
            'dataset': 'env_wat_use',
            'params': {'geo': 'FR', 'wat_proc': 'USE', 'wat_src': 'TOTAL', 'unit': 'MIO_M3'}
        },
        'world_bank': {'indicator': 'ER.H2O.FWTL.ZS', 'country': 'FR'}
    }
}

# ISO2 → World Bank country code mapping
ISO2_TO_WB = {
    'FR': 'FR', 'DE': 'DE', 'IT': 'IT', 'ES': 'ES',
    'NL': 'NL', 'BE': 'BE', 'PL': 'PL', 'EU27_2020': 'EU',
}

# Paramètres de cache
DEFAULT_CACHE_TTL = 86400
METADATA_CACHE_TTL = 604800