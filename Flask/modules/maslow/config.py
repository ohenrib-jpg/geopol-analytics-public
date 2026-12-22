"""
Flask/modules/maslow/config.py
Configuration Maslow Souverain — niveaux, poids, seuils, profils pays.
"""

# ── Profils pays ──────────────────────────────────────────────────────────

MASLOW_COUNTRIES = {
    'FR': {'label': 'France', 'currency': 'EUR', 'active': True},
    'US': {'label': 'United States', 'currency': 'USD', 'active': True},
    'JP': {'label': 'Japan', 'currency': 'JPY', 'active': True},
    'DE': {'label': 'Germany', 'currency': 'EUR', 'active': True},
    'CN': {'label': 'China', 'currency': 'CNY', 'active': True},
    # Phase future G7 + Russie
    # 'GB': {'label': 'United Kingdom', 'currency': 'GBP', 'active': False},
    # 'IT': {'label': 'Italy', 'currency': 'EUR', 'active': False},
    # 'CA': {'label': 'Canada', 'currency': 'CAD', 'active': False},
    # 'RU': {'label': 'Russia', 'currency': 'RUB', 'active': False},
}

# ── Niveaux de la pyramide ────────────────────────────────────────────────

MASLOW_LEVELS = {
    1: {
        'name': 'SUBSISTANCE',
        'label_fr': 'Subsistance (Physiologique)',
        'label_en': 'Subsistence (Physiological)',
        'description_fr': 'Survie materielle : alimentation, energie, sante, emploi minimum',
        'sources': {
            # Phase 1 (existantes)
            'icr_fr':                {'weight': 0.25, 'redis_key': 'economic:icr:FR:signals', 'field': 'icr_index', 'phase': 1},
            'fao_food_index':        {'weight': 0.15, 'redis_key': 'flux:prices:yf:all_materials', 'field': '_composite_food', 'phase': 1},
            'fuel_index':            {'weight': 0.15, 'redis_key': 'economic:icr:FR:signals', 'field': 'components.energy.index', 'phase': 1},
            'eurostat_unemployment': {'weight': 0.20, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'FR.unemployment', 'phase': 2},  # WEO n'a pas unemployment
            # Phase 2 (DARES, DREES, Ameli)
            'dares_chomage_abc':     {'weight': 0.10, 'redis_key': 'maslow:fr:dares', 'field': 'chomage_abc_total', 'phase': 1},
            'drees_cmu_beneficiaries': {'weight': 0.08, 'redis_key': 'maslow:fr:drees_sante', 'field': 'cmu_beneficiaries', 'phase': 2},
            'insee_rsa':             {'weight': 0.07, 'redis_key': 'maslow:fr:dares', 'field': 'rsa_beneficiaries', 'phase': 2},
        },
    },
    2: {
        'name': 'SECURITE',
        'label_fr': 'Securite (physique et economique)',
        'label_en': 'Safety (physical and economic)',
        'description_fr': 'Securite des personnes, du logement, stabilite economique',
        'sources': {
            # Phase 1
            'bis_property_prices': {'weight': 0.30, 'redis_key': 'economic:bis:property_prices', 'field': 'FR', 'phase': 1},
            'bis_credit_total':    {'weight': 0.20, 'redis_key': 'economic:bis:credit_total', 'field': 'FR', 'phase': 1},
            'icr_fr':              {'weight': 0.20, 'redis_key': 'economic:icr:FR:signals', 'field': 'icr_index', 'phase': 1},
            # Phase 2 (SSMSI securite, DVF immobilier)
            'ssmsi_insecurity':    {'weight': 0.15, 'redis_key': 'maslow:fr:ssmsi', 'field': 'global_insecurity_index', 'phase': 2},
            'dvf_affordability':   {'weight': 0.15, 'redis_key': 'maslow:fr:dvf', 'field': 'affordability_index', 'phase': 1},
        },
    },
    3: {
        'name': 'APPARTENANCE',
        'label_fr': 'Appartenance / Liens sociaux',
        'label_en': 'Belonging / Social bonds',
        'description_fr': 'Cohesion sociale, liens familiaux, integration, mouvements sociaux',
        'sources': {
            # Phase 1
            'social_sentiment_fr': {'weight': 0.30, 'redis_key': 'maslow:fr:social_sentiment', 'field': 'avg_sentiment', 'phase': 1},
            'gdelt_tone_fr':       {'weight': 0.20, 'redis_key': 'flux:macro:gdelt:risk', 'field': '_tone_fr', 'phase': 1},
            'rss_cohesion_score':  {'weight': 0.15, 'redis_key': 'maslow:fr:rss_social', 'field': 'cohesion_score', 'phase': 1},
            # Phase 2 (etat civil, greves, toxicomanie)
            'insee_nuptialite':    {'weight': 0.10, 'redis_key': 'maslow:fr:etat_civil', 'field': 'nuptialite_index', 'phase': 1},
            'insee_natalite':      {'weight': 0.10, 'redis_key': 'maslow:fr:etat_civil', 'field': 'natalite_index', 'phase': 1},
            'greves_amplitude':    {'weight': 0.10, 'redis_key': 'maslow:fr:greves', 'field': 'stress_index', 'phase': 2},
            'ofdt_toxicomanie':    {'weight': 0.05, 'redis_key': 'maslow:fr:ofdt', 'field': 'prevalence_index', 'phase': 2},
        },
    },
    4: {
        'name': 'ESTIME',
        'label_fr': 'Estime de soi / Reconnaissance',
        'label_en': 'Esteem / Recognition',
        'description_fr': 'Dignite au travail, sante mentale, reconnaissance sociale',
        'sources': {
            # Phase 1
            'eurostat_gini':       {'weight': 0.25, 'redis_key': 'economic:bis:property_prices', 'field': '_gini_fr', 'phase': 1},
            'imf_debt_gdp':        {'weight': 0.20, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'FR.debt_gdp', 'phase': 2},  # WEO n'a pas debt_gdp
            'bis_credit_gap':      {'weight': 0.20, 'redis_key': 'economic:bis:credit_gap', 'field': 'FR', 'phase': 1},
            # Phase 2 (arrets maladie, anxiolytiques)
            'arrets_maladie':      {'weight': 0.20, 'redis_key': 'maslow:fr:sante_travail', 'field': 'arrets_index', 'phase': 2},
            'sante_mentale':       {'weight': 0.15, 'redis_key': 'maslow:fr:drees_sante', 'field': 'psychotropes_index', 'phase': 2},
        },
    },
    5: {
        'name': 'REALISATION',
        'label_fr': 'Realisation / Projection dans l\'avenir',
        'label_en': 'Self-actualization / Future projection',
        'description_fr': 'Position internationale, innovation, autonomie strategique, confiance collective',
        'sources': {
            # Phase 1
            'sovereign_rating':       {'weight': 0.25, 'redis_key': None, 'field': None, 'phase': 1},
            'cac40_trend':            {'weight': 0.30, 'redis_key': 'flux:prices:yf:all_indices', 'field': '^FCHI', 'phase': 1},
            'eurostat_trade_balance': {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'FR.current_account', 'phase': 1},
            # Phase 2
            'innovation_index':       {'weight': 0.20, 'redis_key': 'maslow:fr:innovation', 'field': 'composite', 'phase': 2},
        },
    },
}

# ── Niveaux de la pyramide US ─────────────────────────────────────────────

MASLOW_LEVELS_US = {
    1: {
        'name': 'SUBSISTANCE',
        'label_fr': 'Subsistance (Physiologique)',
        'label_en': 'Subsistence (Physiological)',
        'description_fr': 'Survie materielle US : alimentation, energie, emploi, confiance',
        'sources': {
            'icr_us':                {'weight': 0.35, 'redis_key': 'economic:icr:US:signals', 'field': 'icr_index', 'phase': 1},
            'fred_unemployment':     {'weight': 0.25, 'redis_key': 'flux:macro:fred:snapshot', 'field': 'UNRATE', 'phase': 1},
            'fred_umcsent':          {'weight': 0.20, 'redis_key': 'flux:macro:fred:consumer', 'field': 'UMCSENT', 'phase': 1},
            'fao_food_index':        {'weight': 0.20, 'redis_key': 'flux:prices:yf:all_materials', 'field': '_composite_food', 'phase': 1},
        },
    },
    2: {
        'name': 'SECURITE',
        'label_fr': 'Securite (physique et economique)',
        'label_en': 'Safety (physical and economic)',
        'description_fr': 'Logement, credit, dette publique, cout de la vie US',
        'sources': {
            'fred_case_shiller':     {'weight': 0.30, 'redis_key': 'flux:macro:fred:housing', 'field': 'CSUSHPINSA', 'phase': 1},
            'bis_credit_us':         {'weight': 0.25, 'redis_key': 'economic:bis:credit_total', 'field': 'US', 'phase': 1},
            'fred_debt_gdp':         {'weight': 0.25, 'redis_key': 'flux:macro:fred:labor_debt', 'field': 'GFDEGDQ188S', 'phase': 1},
            'icr_us':                {'weight': 0.20, 'redis_key': 'economic:icr:US:signals', 'field': 'icr_index', 'phase': 1},
        },
    },
    3: {
        'name': 'APPARTENANCE',
        'label_fr': 'Appartenance / Liens sociaux',
        'label_en': 'Belonging / Social bonds',
        'description_fr': 'Cohesion sociale, tone mediatique, sentiment consommateur US',
        'sources': {
            'gdelt_tone_us':         {'weight': 0.40, 'redis_key': 'flux:macro:gdelt:risk', 'field': '_tone_us', 'phase': 1},
            'social_sentiment_us':   {'weight': 0.35, 'redis_key': 'maslow:us:social_sentiment', 'field': 'avg_sentiment', 'phase': 1},
            'fred_umcsent':          {'weight': 0.25, 'redis_key': 'flux:macro:fred:consumer', 'field': 'UMCSENT', 'phase': 1},
        },
    },
    4: {
        'name': 'ESTIME',
        'label_fr': 'Estime de soi / Reconnaissance',
        'label_en': 'Esteem / Recognition',
        'description_fr': 'Endettement, credit gap, credit revolving US',
        'sources': {
            'fred_debt_gdp':         {'weight': 0.35, 'redis_key': 'flux:macro:fred:labor_debt', 'field': 'GFDEGDQ188S', 'phase': 1},
            'bis_credit_gap_us':     {'weight': 0.35, 'redis_key': 'economic:bis:credit_gap', 'field': 'US', 'phase': 1},
            'fred_revolving':        {'weight': 0.30, 'redis_key': 'flux:macro:fred:credit', 'field': 'REVOLSL', 'phase': 1},
        },
    },
    5: {
        'name': 'REALISATION',
        'label_fr': 'Realisation / Projection dans l\'avenir',
        'label_en': 'Self-actualization / Future projection',
        'description_fr': 'Position US: marches, balance commerciale, rating souverain',
        'sources': {
            'sp500_trend':           {'weight': 0.35, 'redis_key': 'flux:prices:yf:all_indices', 'field': '^GSPC', 'phase': 1},
            'fred_trade_balance':    {'weight': 0.25, 'redis_key': 'flux:macro:fred:trade', 'field': 'BOPGSTB', 'phase': 1},
            'sovereign_rating':      {'weight': 0.20, 'redis_key': None, 'field': None, 'phase': 1},
            'fred_debt_gdp':         {'weight': 0.20, 'redis_key': 'flux:macro:fred:labor_debt', 'field': 'GFDEGDQ188S', 'phase': 1},
        },
    },
}

# ── Niveaux de la pyramide JP ─────────────────────────────────────────────

MASLOW_LEVELS_JP = {
    1: {
        'name': 'SUBSISTANCE',
        'label_fr': 'Subsistance (Physiologique)',
        'label_en': 'Subsistence (Physiological)',
        'description_fr': 'Survie materielle JP : emploi, prix producteurs, confiance industrielle',
        'sources': {
            'boj_tankan_mfg':        {'weight': 0.30, 'redis_key': 'economic:boj:tankan', 'field': 'mfg_di', 'phase': 1},
            'boj_tankan_nonmfg':     {'weight': 0.20, 'redis_key': 'economic:boj:tankan', 'field': 'non_mfg_di', 'phase': 1},
            'boj_ppi':               {'weight': 0.20, 'redis_key': 'economic:boj:ppi', 'field': 'yoy_change', 'phase': 1},
            'fao_food_index':        {'weight': 0.15, 'redis_key': 'flux:prices:yf:all_materials', 'field': '_composite_food', 'phase': 1},
            'boj_policy_rate':       {'weight': 0.15, 'redis_key': 'economic:boj:snapshot', 'field': 'policy_rate', 'phase': 1},
        },
    },
    2: {
        'name': 'SECURITE',
        'label_fr': 'Securite (physique et economique)',
        'label_en': 'Safety (physical and economic)',
        'description_fr': 'Stabilite monetaire, balance courante, masse monetaire JP',
        'sources': {
            'boj_neer':              {'weight': 0.25, 'redis_key': 'economic:boj:snapshot', 'field': 'neer', 'phase': 1},
            'boj_reer':              {'weight': 0.20, 'redis_key': 'economic:boj:snapshot', 'field': 'reer', 'phase': 1},
            'boj_current_account':   {'weight': 0.25, 'redis_key': 'economic:boj:bop', 'field': 'current_account', 'phase': 1},
            'boj_money_stock':       {'weight': 0.15, 'redis_key': 'economic:boj:money_stock', 'field': 'm2_yoy', 'phase': 1},
            'bis_credit_jp':         {'weight': 0.15, 'redis_key': 'economic:bis:credit_total', 'field': 'JP', 'phase': 1},
        },
    },
    3: {
        'name': 'APPARTENANCE',
        'label_fr': 'Appartenance / Liens sociaux',
        'label_en': 'Belonging / Social bonds',
        'description_fr': 'Tone mediatique, confiance services, dynamique interieure JP',
        'sources': {
            'gdelt_tone_jp':         {'weight': 0.40, 'redis_key': 'flux:macro:gdelt:risk', 'field': '_tone_jp', 'phase': 1},
            'boj_tankan_nonmfg':     {'weight': 0.30, 'redis_key': 'economic:boj:tankan', 'field': 'non_mfg_di', 'phase': 1},
            'sovereign_rating':      {'weight': 0.30, 'redis_key': None, 'field': None, 'phase': 1},
        },
    },
    4: {
        'name': 'ESTIME',
        'label_fr': 'Estime de soi / Reconnaissance',
        'label_en': 'Esteem / Recognition',
        'description_fr': 'Pouvoir d\'achat, competitivite reelle, credit JP',
        'sources': {
            'boj_ppi':               {'weight': 0.30, 'redis_key': 'economic:boj:ppi', 'field': 'yoy_change', 'phase': 1},
            'boj_reer':              {'weight': 0.25, 'redis_key': 'economic:boj:snapshot', 'field': 'reer', 'phase': 1},
            'bis_credit_gap_jp':     {'weight': 0.25, 'redis_key': 'economic:bis:credit_gap', 'field': 'JP', 'phase': 1},
            'boj_usdjpy':            {'weight': 0.20, 'redis_key': 'economic:boj:snapshot', 'field': 'usdjpy', 'phase': 1},
        },
    },
    5: {
        'name': 'REALISATION',
        'label_fr': 'Realisation / Projection dans l\'avenir',
        'label_en': 'Self-actualization / Future projection',
        'description_fr': 'Position JP: Nikkei, balance commerciale, rating souverain, excedent courant',
        'sources': {
            'nikkei_trend':          {'weight': 0.35, 'redis_key': 'flux:prices:yf:all_indices', 'field': '^N225', 'phase': 1},
            'sovereign_rating':      {'weight': 0.20, 'redis_key': None, 'field': None, 'phase': 1},
            'boj_current_account':   {'weight': 0.25, 'redis_key': 'economic:boj:bop', 'field': 'current_account', 'phase': 1},
            'boj_neer':              {'weight': 0.20, 'redis_key': 'economic:boj:snapshot', 'field': 'neer', 'phase': 1},
        },
    },
}

# ── Niveaux de la pyramide DE ─────────────────────────────────────────────

MASLOW_LEVELS_DE = {
    1: {
        'name': 'SUBSISTANCE',
        'label_fr': 'Subsistance (Physiologique)',
        'label_en': 'Subsistence (Physiological)',
        'description_fr': 'Survie materielle DE : inflation, prix alimentaires, cout reel, immobilier',
        'sources': {
            'icr_de':                {'weight': 0.30, 'redis_key': 'economic:icr:DE:signals', 'field': 'icr_index', 'phase': 1},
            'fao_food_index':        {'weight': 0.20, 'redis_key': 'flux:prices:yf:all_materials', 'field': '_composite_food', 'phase': 1},
            'weo_inflation_de':      {'weight': 0.30, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'DE.inflation', 'phase': 1},
            'bis_property_prices_de': {'weight': 0.20, 'redis_key': 'economic:bis:property_prices', 'field': 'DE', 'phase': 1},
        },
    },
    2: {
        'name': 'SECURITE',
        'label_fr': 'Securite (physique et economique)',
        'label_en': 'Safety (physical and economic)',
        'description_fr': 'Logement, credit, croissance, stabilite monetaire DE',
        'sources': {
            'bis_property_prices_de': {'weight': 0.25, 'redis_key': 'economic:bis:property_prices', 'field': 'DE', 'phase': 1},
            'bis_credit_de':         {'weight': 0.25, 'redis_key': 'economic:bis:credit_total', 'field': 'DE', 'phase': 1},
            'icr_de':                {'weight': 0.25, 'redis_key': 'economic:icr:DE:signals', 'field': 'icr_index', 'phase': 1},
            'weo_gdp_growth_de':     {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'DE.gdp_growth', 'phase': 1},
        },
    },
    3: {
        'name': 'APPARTENANCE',
        'label_fr': 'Appartenance / Liens sociaux',
        'label_en': 'Belonging / Social bonds',
        'description_fr': 'Cohesion sociale, tone mediatique, sentiment consommateur DE',
        'sources': {
            'gdelt_tone_de':         {'weight': 0.40, 'redis_key': 'flux:macro:gdelt:risk', 'field': '_tone_de', 'phase': 1},
            'social_sentiment_de':   {'weight': 0.25, 'redis_key': 'maslow:de:social_sentiment', 'field': 'avg_sentiment', 'phase': 1},
            'weo_gdp_growth_de':     {'weight': 0.15, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'DE.gdp_growth', 'phase': 1},
            'sovereign_rating':      {'weight': 0.20, 'redis_key': None, 'field': None, 'phase': 1},
        },
    },
    4: {
        'name': 'ESTIME',
        'label_fr': 'Estime de soi / Reconnaissance',
        'label_en': 'Esteem / Recognition',
        'description_fr': 'Endettement, credit gap, inflation, competitivite DE',
        'sources': {
            'weo_inflation_de':      {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'DE.inflation', 'phase': 1},
            'bis_credit_gap_de':     {'weight': 0.35, 'redis_key': 'economic:bis:credit_gap', 'field': 'DE', 'phase': 1},
            'bis_credit_de':         {'weight': 0.25, 'redis_key': 'economic:bis:credit_total', 'field': 'DE', 'phase': 1},
            'weo_gdp_growth_de':     {'weight': 0.15, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'DE.gdp_growth', 'phase': 1},
        },
    },
    5: {
        'name': 'REALISATION',
        'label_fr': 'Realisation / Projection dans l\'avenir',
        'label_en': 'Self-actualization / Future projection',
        'description_fr': 'Position DE: DAX, excedent commercial, rating souverain AAA',
        'sources': {
            'dax_trend':             {'weight': 0.30, 'redis_key': 'flux:prices:yf:all_indices', 'field': '^GDAXI', 'phase': 1},
            'sovereign_rating':      {'weight': 0.20, 'redis_key': None, 'field': None, 'phase': 1},
            'weo_trade_balance_de':  {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'DE.current_account', 'phase': 1},
            'weo_gdp_growth_de':     {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'DE.gdp_growth', 'phase': 1},
        },
    },
}

# ── Niveaux de la pyramide CN ─────────────────────────────────────────────

MASLOW_LEVELS_CN = {
    1: {
        'name': 'SUBSISTANCE',
        'label_fr': 'Subsistance (Physiologique)',
        'label_en': 'Subsistence (Physiological)',
        'description_fr': 'Survie materielle CN : inflation, alimentation, immobilier, croissance',
        'sources': {
            'fao_food_index':        {'weight': 0.25, 'redis_key': 'flux:prices:yf:all_materials', 'field': '_composite_food', 'phase': 1},
            'weo_inflation_cn':      {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.inflation', 'phase': 1},
            'bis_property_prices_cn': {'weight': 0.25, 'redis_key': 'economic:bis:property_prices', 'field': 'CN', 'phase': 1},
            'weo_gdp_growth_cn':     {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.gdp_growth', 'phase': 1},
        },
    },
    2: {
        'name': 'SECURITE',
        'label_fr': 'Securite (physique et economique)',
        'label_en': 'Safety (physical and economic)',
        'description_fr': 'Credit, immobilier, croissance, stabilite financiere CN',
        'sources': {
            'bis_property_prices_cn': {'weight': 0.25, 'redis_key': 'economic:bis:property_prices', 'field': 'CN', 'phase': 1},
            'bis_credit_cn':         {'weight': 0.25, 'redis_key': 'economic:bis:credit_total', 'field': 'CN', 'phase': 1},
            'weo_gdp_growth_cn':     {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.gdp_growth', 'phase': 1},
            'weo_inflation_cn':      {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.inflation', 'phase': 1},
        },
    },
    3: {
        'name': 'APPARTENANCE',
        'label_fr': 'Appartenance / Liens sociaux',
        'label_en': 'Belonging / Social bonds',
        'description_fr': 'Tone mediatique, sentiment social, croissance, perception collective CN',
        'sources': {
            'gdelt_tone_cn':         {'weight': 0.35, 'redis_key': 'flux:macro:gdelt:risk', 'field': '_tone_cn', 'phase': 1},
            'social_sentiment_cn':   {'weight': 0.20, 'redis_key': 'maslow:cn:social_sentiment', 'field': 'avg_sentiment', 'phase': 1},
            'weo_gdp_growth_cn':     {'weight': 0.20, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.gdp_growth', 'phase': 1},
            'sovereign_rating':      {'weight': 0.25, 'redis_key': None, 'field': None, 'phase': 1},
        },
    },
    4: {
        'name': 'ESTIME',
        'label_fr': 'Estime de soi / Reconnaissance',
        'label_en': 'Esteem / Recognition',
        'description_fr': 'Credit gap, inflation, bulle immobiliere CN',
        'sources': {
            'bis_credit_gap_cn':     {'weight': 0.30, 'redis_key': 'economic:bis:credit_gap', 'field': 'CN', 'phase': 1},
            'weo_inflation_cn':      {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.inflation', 'phase': 1},
            'bis_credit_cn':         {'weight': 0.25, 'redis_key': 'economic:bis:credit_total', 'field': 'CN', 'phase': 1},
            'weo_gdp_growth_cn':     {'weight': 0.20, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.gdp_growth', 'phase': 1},
        },
    },
    5: {
        'name': 'REALISATION',
        'label_fr': 'Realisation / Projection dans l\'avenir',
        'label_en': 'Self-actualization / Future projection',
        'description_fr': 'Position CN: Shanghai Composite, excedent commercial, rating souverain, croissance',
        'sources': {
            'shanghai_trend':        {'weight': 0.30, 'redis_key': 'flux:prices:yf:all_indices', 'field': '000001.SS', 'phase': 1},
            'sovereign_rating':      {'weight': 0.15, 'redis_key': None, 'field': None, 'phase': 1},
            'weo_trade_balance_cn':  {'weight': 0.25, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.current_account', 'phase': 1},
            'weo_gdp_growth_cn':     {'weight': 0.30, 'redis_key': 'economic:imf:weo_snapshot', 'field': 'CN.gdp_growth', 'phase': 1},
        },
    },
}

# ── Seuils effet ciseau ───────────────────────────────────────────────────

SCISSOR_THRESHOLDS = {
    'STABLE':   {'gap_max': 25, 'velocity_max': 2.0},
    'TENSION':  {'gap_max': 40, 'velocity_max': 4.0},
    'STRESS':   {'gap_max': 50, 'velocity_max': 6.0},
    'CRITIQUE': {'gap_max': 999, 'velocity_max': 999},
}

# ── Normalisations (source_value → 0-100) ────────────────────────────────
# Format: (min_val, max_val, inverted)
# inverted=True signifie que la valeur basse = bon pour la population

NORMALIZATIONS = {
    # Phase 1 — sources existantes
    'icr_fr':                (95.0, 115.0, True),     # ICR bas = bon
    'fao_food_index':        (80.0, 180.0, True),     # prix alimentaires bas = bon
    'fuel_index':            (1.20, 2.40, True),      # carburant bas = bon
    'eurostat_unemployment': (3.0, 15.0, True),       # chomage bas = bon
    'bis_property_prices':   (80.0, 160.0, True),     # prix immo bas rel. revenus = bon
    'bis_credit_total':      (80.0, 250.0, True),     # dette privee basse = bon (FR~215, DE~110, US~160)
    'eurostat_gini':         (25.0, 40.0, True),      # Gini bas = bon
    'imf_debt_gdp':          (40.0, 140.0, True),     # dette publique basse = bon
    'bis_credit_gap':        (-5.0, 15.0, True),      # credit gap bas = bon
    'social_sentiment_fr':   (-1.0, 1.0, False),      # sentiment positif = bon
    'gdelt_tone_fr':         (-5.0, 5.0, False),      # tone positif = bon
    'rss_cohesion_score':    (0.0, 100.0, False),     # cohesion haute = bon
    'sovereign_rating':      (0.0, 100.0, False),     # rating haut = bon
    'cac40_trend':           (-20.0, 20.0, False),    # performance positive = bon
    'eurostat_trade_balance': (-5.0, 5.0, False),     # balance positive = bon

    # ── US sources ──
    'icr_us':                (95.0, 115.0, True),     # ICR bas = bon
    'fred_unemployment':     (3.0, 12.0, True),       # UNRATE bas = bon
    'fred_umcsent':          (50.0, 100.0, False),    # Michigan sentiment haut = bon
    'fred_case_shiller':     (150.0, 350.0, True),    # Case-Shiller index haut = logement cher = mauvais
    'bis_credit_us':         (100.0, 300.0, True),    # dette privee basse = bon
    'fred_debt_gdp':         (60.0, 140.0, True),     # dette publique % PIB basse = bon
    'gdelt_tone_us':         (-5.0, 5.0, False),      # tone positif = bon
    'social_sentiment_us':   (-1.0, 1.0, False),      # sentiment positif = bon
    'bis_credit_gap_us':     (-5.0, 15.0, True),      # credit gap bas = bon
    'fred_revolving':        (800.0, 1500.0, True),   # credit revolving (Mds $), bas = bon
    'sp500_trend':           (-20.0, 20.0, False),    # performance positive = bon
    'fred_trade_balance':    (-100.0, 0.0, False),    # deficit commercial (Mds $), moins négatif = bon

    # ── JP sources (BOJ) ──
    'boj_tankan_mfg':        (-30.0, 30.0, False),     # TANKAN DI mfg, positif = bon
    'boj_tankan_nonmfg':     (-20.0, 40.0, False),     # TANKAN DI non-mfg, positif = bon
    'boj_ppi':               (-3.0, 8.0, True),        # PPI YoY %, bas = bon (moins d'inflation)
    'boj_policy_rate':       (-0.5, 2.0, True),        # taux directeur bas = bon pour subsistance
    'boj_neer':              (70.0, 130.0, False),      # NEER haut = yen fort = stabilite (base 100)
    'boj_reer':              (60.0, 120.0, False),      # REER haut = competitivite reelle
    'boj_current_account':   (-5.0, 25.0, False),       # excedent courant (trillions JPY), haut = bon
    'boj_money_stock':       (0.0, 8.0, False),         # M2 YoY %, croissance moderee = bon
    'bis_credit_jp':         (100.0, 400.0, True),      # dette privee JP ~370% PIB, basse = bon
    'bis_credit_gap_jp':     (-10.0, 15.0, True),       # credit gap bas = bon
    'boj_usdjpy':            (100.0, 170.0, True),      # USD/JPY bas = yen fort = bon pouvoir achat
    'gdelt_tone_jp':         (-5.0, 5.0, False),        # tone positif = bon
    'nikkei_trend':          (-20.0, 20.0, False),      # performance positive = bon

    # ── DE sources ──
    'icr_de':                (95.0, 115.0, True),      # ICR bas = bon
    'weo_inflation_de':      (0.0, 8.0, True),         # inflation basse = bon (DE ~2.6%)
    'weo_gdp_growth_de':     (-2.0, 4.0, False),       # croissance positive = bon (DE ~0.8%)
    'bis_property_prices_de': (80.0, 200.0, True),     # prix immo DE=179.9, range elargi
    'bis_credit_de':         (80.0, 200.0, True),      # dette privee DE ~135% PIB, basse = bon
    'gdelt_tone_de':         (-5.0, 5.0, False),       # tone positif = bon
    'social_sentiment_de':   (-1.0, 1.0, False),       # sentiment positif = bon
    'bis_credit_gap_de':     (-5.0, 15.0, True),       # credit gap bas = bon
    'dax_trend':             (-20.0, 20.0, False),     # performance positive = bon
    'weo_trade_balance_de':  (-3.0, 10.0, False),      # excedent commercial DE, positif = bon

    # ── CN sources ──
    'weo_inflation_cn':      (0.0, 8.0, True),         # inflation basse = bon (CN ~1.2% = deflation risk)
    'weo_gdp_growth_cn':     (0.0, 8.0, False),        # croissance positive = bon (CN ~4.4%)
    'bis_property_prices_cn': (80.0, 200.0, True),     # prix immo CN=112.9 (crash -17%), bas = bon
    'bis_credit_cn':         (100.0, 350.0, True),     # dette privee CN ~204% PIB, tres elevee
    'gdelt_tone_cn':         (-5.0, 5.0, False),       # tone positif = bon
    'social_sentiment_cn':   (-1.0, 1.0, False),       # sentiment positif = bon
    'bis_credit_gap_cn':     (-10.0, 25.0, True),      # credit gap CN (historiquement volatil)
    'shanghai_trend':        (-20.0, 20.0, False),     # performance positive = bon
    'weo_trade_balance_cn':  (-2.0, 5.0, False),       # excedent commercial CN massif, positif = bon

    # Phase 2 — sources a integrer (PENSEE7)
    'dares_chomage_abc':     (2_000_000, 6_500_000, True),  # nb inscrits, bas = bon
    'drees_cmu_beneficiaries': (5_000_000, 10_000_000, True),  # CMU beneficiaires, bas = bon
    'insee_rsa':             (1_500_000, 3_000_000, True),  # RSA beneficiaires, bas = bon
    'ssmsi_insecurity':      (0.0, 100.0, True),      # indice insecurite, bas = bon
    'dvf_affordability':     (0.0, 100.0, False),     # affordability, haut = bon
    'insee_nuptialite':      (3.0, 8.0, False),       # mariages pour 1000 hab, haut = bon
    'insee_natalite':        (8.0, 14.0, False),      # naissances pour 1000, haut = bon
    'greves_amplitude':      (0.0, 100.0, True),      # stress greves, bas = bon
    'ofdt_toxicomanie':      (0.0, 100.0, True),      # prevalence, bas = bon
    'arrets_maladie':        (0.0, 100.0, True),      # indice arrets, bas = bon
    'sante_mentale':         (0.0, 100.0, True),      # psychotropes, bas = bon
    'innovation_index':      (0.0, 100.0, False),     # innovation, haut = bon
}

# ── Rating souverain (valeurs statiques) ──────────────────────────────────

SOVEREIGN_RATINGS = {
    'FR': 85,   # AA (S&P / Fitch)
    'DE': 100,  # AAA
    'US': 95,   # AA+ (S&P) / Aaa (Moody's)
    'GB': 85,   # AA
    'JP': 80,   # A+ (S&P)
    'CN': 75,   # A+ (S&P) / A1 (Moody's) — perspective stable
    'IT': 60,   # BBB
    'CA': 95,   # AA+ (S&P)
    'RU': 30,   # (sanctionne, non-note par les 3 grandes)
}

# ── Sources Phase 2 — connecteurs a creer ─────────────────────────────────

PHASE2_SOURCES = {
    'data_gouv_securite': {
        'label': 'SSMSI Insecurite & Delinquance',
        'url': 'https://www.data.gouv.fr/pages/donnees-securite',
        'format': 'API Opendatasoft / CSV',
        'frequency': 'annuel',
        'levels': [2],
    },
    'ofdt': {
        'label': 'OFDT Tendances toxicomaniques',
        'url': 'https://bdoc.ofdt.fr/',
        'format': 'scraping / PDF',
        'frequency': 'annuel',
        'levels': [3, 4],
    },
    'arrets_maladie': {
        'label': 'Arrets maladie France 2010-2025',
        'url': 'https://www.data.gouv.fr/datasets/arrets-maladie-en-france-2010-2025-analyse-statistique-economique-et-juridique',
        'format': 'CSV data.gouv.fr',
        'frequency': 'annuel',
        'levels': [4],
    },
    'telegram_greves': {
        'label': 'C\'est la greve (Telegram)',
        'url': 'https://t.me/cestlagrevefr',
        'format': 'Telegram bot (existant)',
        'frequency': 'temps reel',
        'levels': [1, 2, 3],
    },
    'radiofrance_greves': {
        'label': 'RadioFrance - Greves prevues',
        'url': 'https://www.radiofrance.fr/economie/emploi/greves',
        'format': 'RSS / scraping',
        'frequency': 'hebdo',
        'levels': [1, 2, 3],
    },
    'dares_conflits': {
        'label': 'DARES - Conflits au travail',
        'url': 'https://dares.travail-emploi.gouv.fr/',
        'format': 'API Opendatasoft',
        'frequency': 'trimestriel',
        'levels': [3, 4],
    },
    'drees_sante': {
        'label': 'DREES Donnees sante',
        'url': 'https://data.drees.solidarites-sante.gouv.fr/pages/accueil/',
        'format': 'API open data',
        'frequency': 'mensuel/annuel',
        'levels': [1],
    },
    'ameli_open_data': {
        'label': 'Ameli Open Data',
        'url': 'https://www.assurance-maladie.ameli.fr/etudes-et-donnees/donnees/liste-donnees-open-data',
        'format': 'CSV / API',
        'frequency': 'mensuel',
        'levels': [1, 4],
    },
    'insee_etat_civil': {
        'label': 'INSEE Etat civil (mariages, naissances, deces)',
        'url': 'https://www.insee.fr/fr/statistiques/8242363?sommaire=8242421',
        'format': 'Melodi / CSV',
        'frequency': 'mensuel',
        'levels': [3],
    },
    'dvf_cerema': {
        'label': 'DVF - Prix immobilier reel',
        'url': 'https://apidf-preprod.cerema.fr/dvf_opendata/mutations/',
        'format': 'API REST',
        'frequency': 'trimestriel',
        'levels': [2],
    },
    'banque_france': {
        'label': 'Banque de France WebStat (taux credit, epargne)',
        'url': 'https://api.webstat.banque-france.fr/webstat-fr/v1/',
        'format': 'SDMX',
        'frequency': 'mensuel',
        'levels': [2, 3],
    },
    'data_gouv_services': {
        'label': 'data.gouv.fr API Services (complement)',
        'url': 'https://www.data.gouv.fr/dataservices/',
        'format': 'divers',
        'frequency': 'variable',
        'levels': [1, 2, 3, 4, 5],
    },
}

# ── Telegram channel greves (a ajouter aux sources sociales) ──────────────

TELEGRAM_GREVES_CHANNEL = 'cestlagrevefr'

# ── Redis keys ────────────────────────────────────────────────────────────

REDIS_KEYS = {
    'pyramid': 'maslow:{country}:pyramid',
    'level':   'maslow:{country}:level_{n}',
    'history': 'maslow:{country}:history',
    'rss_social': 'maslow:{country}:rss_social',
}

REDIS_TTL = 86400  # 24h pour les niveaux
HISTORY_MAX_WEEKS = 52
