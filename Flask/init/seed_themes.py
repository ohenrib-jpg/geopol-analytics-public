# Flask/init/seed_themes.py
"""
Seed des themes geopolitiques avec keywords ponderes.
Peuple : themes + theme_keywords_weighted + theme_synonyms.
Idempotent : INSERT OR IGNORE / ON CONFLICT DO NOTHING.
"""
import logging

logger = logging.getLogger(__name__)

# ── Catalogue des themes ─────────────────────────────────────────────────────

THEMES = [
    {
        'id': 'rare_earth',
        'name': 'Terres Rares',
        'color': '#f59e0b',
        'description': 'Elements de terres rares : extraction, raffinage, chaine de valeur, dependances',
        'keywords': [
            # Materiaux primaires (poids fort)
            {'word': 'neodymium',       'weight': 2.5, 'category': 'primary'},
            {'word': 'neodyme',         'weight': 2.5, 'category': 'primary'},
            {'word': 'dysprosium',      'weight': 2.5, 'category': 'primary'},
            {'word': 'terbium',         'weight': 2.0, 'category': 'primary'},
            {'word': 'europium',        'weight': 2.0, 'category': 'primary'},
            {'word': 'lanthanum',       'weight': 2.0, 'category': 'primary'},
            {'word': 'lanthane',        'weight': 2.0, 'category': 'primary'},
            {'word': 'cerium',          'weight': 2.0, 'category': 'primary'},
            {'word': 'praseodymium',    'weight': 2.0, 'category': 'primary'},
            {'word': 'praseodyme',      'weight': 2.0, 'category': 'primary'},
            {'word': 'yttrium',         'weight': 2.0, 'category': 'primary'},
            {'word': 'scandium',        'weight': 1.8, 'category': 'primary'},
            {'word': 'gadolinium',      'weight': 2.0, 'category': 'primary'},
            {'word': 'samarium',        'weight': 2.0, 'category': 'primary'},
            {'word': 'holmium',         'weight': 1.8, 'category': 'primary'},
            # Termes generiques (poids moyen)
            {'word': 'rare earth',      'weight': 2.0, 'category': 'generic'},
            {'word': 'terre rare',      'weight': 2.0, 'category': 'generic'},
            {'word': 'rare earth element', 'weight': 2.0, 'category': 'generic'},
            {'word': 'minerai critique', 'weight': 2.0, 'category': 'generic'},
            {'word': 'critical mineral', 'weight': 2.0, 'category': 'generic'},
            {'word': 'metaux critiques', 'weight': 2.0, 'category': 'generic'},
            {'word': 'critical raw material', 'weight': 2.0, 'category': 'generic'},
            {'word': 'raffinage',       'weight': 1.5, 'category': 'generic'},
            {'word': 'refining',        'weight': 1.5, 'category': 'generic'},
            # Applications / chaine de valeur
            {'word': 'aimant permanent','weight': 1.5, 'category': 'application'},
            {'word': 'permanent magnet','weight': 1.5, 'category': 'application'},
            {'word': 'wind turbine',    'weight': 0.8, 'category': 'application'},
            {'word': 'eolienne',        'weight': 0.8, 'category': 'application'},
            {'word': 'mine de terres rares', 'weight': 2.0, 'category': 'application'},
            {'word': 'rare earth mining', 'weight': 2.0, 'category': 'application'},
            # Acteurs / geopolitique
            {'word': 'baotou',          'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'lynas',           'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'mp materials',    'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'China Rare Earth', 'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'Eramet',          'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'Critical Raw Materials Act', 'weight': 2.0, 'category': 'geopolitical'},
        ],
    },
    {
        'id': 'semiconductor',
        'name': 'Semi-conducteurs',
        'color': '#3b82f6',
        'description': 'Industrie des puces : fonderies, materiaux, tensions geopolitiques',
        'keywords': [
            {'word': 'semiconductor',   'weight': 2.5, 'category': 'primary'},
            {'word': 'semi-conducteur', 'weight': 2.5, 'category': 'primary'},
            {'word': 'microchip',       'weight': 2.5, 'category': 'primary'},
            {'word': 'micropuce',       'weight': 2.5, 'category': 'primary'},
            {'word': 'microprocesseur', 'weight': 2.5, 'category': 'primary'},
            {'word': 'wafer',           'weight': 2.0, 'category': 'primary'},
            {'word': 'silicon',         'weight': 1.5, 'category': 'primary'},
            {'word': 'silicium',        'weight': 1.5, 'category': 'primary'},
            {'word': 'gallium',         'weight': 2.0, 'category': 'primary'},
            {'word': 'germanium',       'weight': 2.0, 'category': 'primary'},
            {'word': 'gallium nitride', 'weight': 2.0, 'category': 'primary'},
            {'word': 'nitrure de gallium', 'weight': 2.0, 'category': 'primary'},
            {'word': 'GaN',             'weight': 1.8, 'category': 'primary'},
            {'word': 'GaAs',            'weight': 1.8, 'category': 'primary'},
            {'word': 'EUV',             'weight': 1.8, 'category': 'primary'},
            {'word': 'gravure extreme ultraviolet', 'weight': 1.8, 'category': 'primary'},
            # Termes generiques
            {'word': 'puce electronique', 'weight': 2.0, 'category': 'generic'},
            {'word': 'chip shortage',   'weight': 2.0, 'category': 'generic'},
            {'word': 'penurie de puces', 'weight': 2.0, 'category': 'generic'},
            # Fonderies / acteurs
            {'word': 'TSMC',            'weight': 2.5, 'category': 'geopolitical'},
            {'word': 'Samsung Foundry', 'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'Intel Foundry',   'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'ASML',            'weight': 2.5, 'category': 'geopolitical'},
            {'word': 'SMIC',            'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'chips act',       'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'Nvidia',          'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'ARM',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'STMicroelectronics', 'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'GlobalFoundries', 'weight': 1.8, 'category': 'geopolitical'},
            # Applications
            {'word': 'foundry',         'weight': 1.5, 'category': 'application'},
            {'word': 'fonderie',        'weight': 1.5, 'category': 'application'},
            {'word': 'fab',             'weight': 1.0, 'category': 'application'},
            {'word': 'nanometre',       'weight': 1.2, 'category': 'application'},
            {'word': 'circuit integre', 'weight': 1.5, 'category': 'application'},
            {'word': 'integrated circuit', 'weight': 1.5, 'category': 'application'},
        ],
    },
    {
        'id': 'energy_transition',
        'name': 'Transition Energetique',
        'color': '#10b981',
        'description': 'Energies renouvelables, batteries, hydrogene, decarbonation',
        'keywords': [
            {'word': 'lithium',         'weight': 2.5, 'category': 'primary'},
            {'word': 'cobalt',          'weight': 2.5, 'category': 'primary'},
            {'word': 'nickel battery',  'weight': 2.0, 'category': 'primary'},
            {'word': 'batterie lithium', 'weight': 2.5, 'category': 'primary'},
            {'word': 'batterie',        'weight': 2.0, 'category': 'primary'},
            {'word': 'battery',         'weight': 2.0, 'category': 'primary'},
            {'word': 'electric vehicle','weight': 1.8, 'category': 'primary'},
            {'word': 'vehicule electrique','weight': 1.8, 'category': 'primary'},
            {'word': 'hydrogen',        'weight': 2.0, 'category': 'primary'},
            {'word': 'hydrogene',       'weight': 2.0, 'category': 'primary'},
            {'word': 'hydrogene vert',  'weight': 2.5, 'category': 'primary'},
            {'word': 'green hydrogen',  'weight': 2.5, 'category': 'primary'},
            {'word': 'solar panel',     'weight': 1.5, 'category': 'primary'},
            {'word': 'panneau solaire', 'weight': 1.5, 'category': 'primary'},
            {'word': 'photovoltaic',    'weight': 1.5, 'category': 'primary'},
            {'word': 'photovoltaique',  'weight': 1.5, 'category': 'primary'},
            {'word': 'wind energy',     'weight': 1.5, 'category': 'primary'},
            {'word': 'energie eolienne','weight': 1.5, 'category': 'primary'},
            {'word': 'stockage energie','weight': 1.8, 'category': 'primary'},
            {'word': 'energy storage',  'weight': 1.8, 'category': 'primary'},
            # Generiques
            {'word': 'decarbonation',   'weight': 1.8, 'category': 'generic'},
            {'word': 'decarbonization', 'weight': 1.8, 'category': 'generic'},
            {'word': 'net zero',        'weight': 1.5, 'category': 'generic'},
            {'word': 'neutralite carbone', 'weight': 1.5, 'category': 'generic'},
            {'word': 'carbon neutrality', 'weight': 1.5, 'category': 'generic'},
            {'word': 'transition energetique', 'weight': 2.0, 'category': 'generic'},
            {'word': 'energy transition', 'weight': 2.0, 'category': 'generic'},
            {'word': 'mix energetique', 'weight': 1.5, 'category': 'generic'},
            {'word': 'energie renouvelable', 'weight': 1.8, 'category': 'generic'},
            {'word': 'renewable energy','weight': 1.8, 'category': 'generic'},
            # Acteurs / geopolitique
            {'word': 'green deal',      'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'CATL',            'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'BYD',             'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'Tesla',           'weight': 1.0, 'category': 'geopolitical'},
            {'word': 'Northvolt',       'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'TotalEnergies',   'weight': 1.0, 'category': 'geopolitical'},
            {'word': 'EDF',             'weight': 1.0, 'category': 'geopolitical'},
            {'word': 'IRENA',           'weight': 1.5, 'category': 'geopolitical'},
        ],
    },
    {
        'id': 'conflict_security',
        'name': 'Conflits & Securite',
        'color': '#ef4444',
        'description': 'Conflits armes, tensions militaires, securite internationale',
        'keywords': [
            {'word': 'armed conflict',  'weight': 2.5, 'category': 'primary'},
            {'word': 'conflit arme',    'weight': 2.5, 'category': 'primary'},
            {'word': 'military',        'weight': 1.5, 'category': 'primary'},
            {'word': 'militaire',       'weight': 1.5, 'category': 'primary'},
            {'word': 'warfare',         'weight': 2.5, 'category': 'primary'},
            {'word': 'guerre civile',   'weight': 2.5, 'category': 'primary'},
            {'word': 'civil war',       'weight': 2.5, 'category': 'primary'},
            {'word': 'missile',         'weight': 2.0, 'category': 'primary'},
            {'word': 'drone strike',    'weight': 2.5, 'category': 'primary'},
            {'word': 'frappe aerienne', 'weight': 2.5, 'category': 'primary'},
            {'word': 'airstrike',       'weight': 2.5, 'category': 'primary'},
            {'word': 'bombardement',    'weight': 2.5, 'category': 'primary'},
            {'word': 'bombardment',     'weight': 2.5, 'category': 'primary'},
            {'word': 'offensive',       'weight': 1.5, 'category': 'primary'},
            {'word': 'ceasefire',       'weight': 2.0, 'category': 'primary'},
            {'word': 'cessez-le-feu',   'weight': 2.0, 'category': 'primary'},
            {'word': 'insurgency',      'weight': 2.0, 'category': 'primary'},
            {'word': 'insurrection',    'weight': 2.0, 'category': 'primary'},
            {'word': 'terrorism',       'weight': 2.0, 'category': 'primary'},
            {'word': 'terrorisme',      'weight': 2.0, 'category': 'primary'},
            {'word': 'attentat',        'weight': 2.5, 'category': 'primary'},
            {'word': 'arme chimique',   'weight': 2.5, 'category': 'primary'},
            {'word': 'chemical weapon', 'weight': 2.5, 'category': 'primary'},
            # Generiques
            {'word': 'peacekeeping',    'weight': 1.5, 'category': 'generic'},
            {'word': 'maintien de la paix', 'weight': 1.5, 'category': 'generic'},
            {'word': 'escalade militaire', 'weight': 2.0, 'category': 'generic'},
            {'word': 'military escalation', 'weight': 2.0, 'category': 'generic'},
            {'word': 'armement',        'weight': 1.8, 'category': 'generic'},
            {'word': 'arms race',       'weight': 2.0, 'category': 'generic'},
            {'word': 'course aux armements', 'weight': 2.0, 'category': 'generic'},
            # Acteurs / geopolitique
            {'word': 'NATO',            'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'OTAN',            'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'sanctions',       'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'arms embargo',    'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'embargo sur les armes', 'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'embargo',         'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'Conseil de securite', 'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'Security Council', 'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'casques bleus',   'weight': 1.8, 'category': 'geopolitical'},
        ],
    },
    {
        'id': 'trade_war',
        'name': 'Guerre Commerciale',
        'color': '#8b5cf6',
        'description': 'Tarifs douaniers, protectionnisme, tensions commerciales, supply chain',
        'keywords': [
            {'word': 'tariff',          'weight': 2.5, 'category': 'primary'},
            {'word': 'tarifs douaniers','weight': 2.5, 'category': 'primary'},
            {'word': 'trade war',       'weight': 2.5, 'category': 'primary'},
            {'word': 'guerre commerciale','weight': 2.5, 'category': 'primary'},
            {'word': 'protectionism',   'weight': 2.0, 'category': 'primary'},
            {'word': 'protectionnisme', 'weight': 2.0, 'category': 'primary'},
            {'word': 'supply chain',    'weight': 1.8, 'category': 'primary'},
            {'word': 'chaine approvisionnement','weight': 1.8, 'category': 'primary'},
            {'word': 'export control',  'weight': 2.0, 'category': 'primary'},
            {'word': 'controle export', 'weight': 2.0, 'category': 'primary'},
            {'word': 'dumping',         'weight': 2.0, 'category': 'primary'},
            {'word': 'droits de douane','weight': 2.5, 'category': 'primary'},
            {'word': 'customs duty',    'weight': 2.5, 'category': 'primary'},
            {'word': 'barriere commerciale', 'weight': 2.0, 'category': 'primary'},
            {'word': 'trade barrier',   'weight': 2.0, 'category': 'primary'},
            {'word': 'represailles commerciales', 'weight': 2.5, 'category': 'primary'},
            {'word': 'trade retaliation', 'weight': 2.5, 'category': 'primary'},
            {'word': 'subvention publique', 'weight': 1.5, 'category': 'primary'},
            {'word': 'state subsidy',   'weight': 1.5, 'category': 'primary'},
            # Generiques
            {'word': 'trade deficit',   'weight': 1.8, 'category': 'generic'},
            {'word': 'deficit commercial','weight': 1.8, 'category': 'generic'},
            {'word': 'nearshoring',     'weight': 1.8, 'category': 'generic'},
            {'word': 'reshoring',       'weight': 1.8, 'category': 'generic'},
            {'word': 'friendshoring',   'weight': 1.8, 'category': 'generic'},
            {'word': 'relocalisation',  'weight': 1.8, 'category': 'generic'},
            {'word': 'souverainete industrielle', 'weight': 1.8, 'category': 'generic'},
            {'word': 'industrial sovereignty', 'weight': 1.8, 'category': 'generic'},
            {'word': 'balance commerciale', 'weight': 1.5, 'category': 'generic'},
            {'word': 'trade balance',   'weight': 1.5, 'category': 'generic'},
            # Acteurs / geopolitique
            {'word': 'WTO',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'OMC',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'decoupling',      'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'decouplage',      'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'de-risking',      'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'guerre tarifaire', 'weight': 2.5, 'category': 'geopolitical'},
            {'word': 'accord commercial', 'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'trade agreement', 'weight': 1.5, 'category': 'geopolitical'},
        ],
    },
    {
        'id': 'cyber_info',
        'name': 'Cyber & Info Warfare',
        'color': '#06b6d4',
        'description': 'Cyberattaques, desinformation, guerre informationnelle, influence',
        'keywords': [
            {'word': 'cyberattack',     'weight': 2.5, 'category': 'primary'},
            {'word': 'cyberattaque',    'weight': 2.5, 'category': 'primary'},
            {'word': 'ransomware',      'weight': 2.5, 'category': 'primary'},
            {'word': 'rancongiciel',    'weight': 2.5, 'category': 'primary'},
            {'word': 'hacking',         'weight': 2.0, 'category': 'primary'},
            {'word': 'piratage informatique', 'weight': 2.0, 'category': 'primary'},
            {'word': 'data breach',     'weight': 2.0, 'category': 'primary'},
            {'word': 'fuite de donnees','weight': 2.0, 'category': 'primary'},
            {'word': 'disinformation',  'weight': 2.5, 'category': 'primary'},
            {'word': 'desinformation',  'weight': 2.5, 'category': 'primary'},
            {'word': 'fake news',       'weight': 2.0, 'category': 'primary'},
            {'word': 'infox',           'weight': 2.0, 'category': 'primary'},
            {'word': 'propaganda',      'weight': 2.0, 'category': 'primary'},
            {'word': 'propagande',      'weight': 2.0, 'category': 'primary'},
            {'word': 'influence operation','weight': 2.5, 'category': 'primary'},
            {'word': 'operation influence', 'weight': 2.5, 'category': 'primary'},
            {'word': 'information warfare','weight': 2.5, 'category': 'primary'},
            {'word': 'guerre informationnelle', 'weight': 2.5, 'category': 'primary'},
            {'word': 'APT',             'weight': 2.0, 'category': 'primary'},
            {'word': 'zero day',        'weight': 2.0, 'category': 'primary'},
            {'word': 'faille zero day', 'weight': 2.0, 'category': 'primary'},
            {'word': 'cyberdefense',    'weight': 2.0, 'category': 'primary'},
            {'word': 'cyberdefence',    'weight': 2.0, 'category': 'primary'},
            {'word': 'cybersecurite',   'weight': 2.0, 'category': 'primary'},
            {'word': 'cybersecurity',   'weight': 2.0, 'category': 'primary'},
            {'word': 'espionnage numerique', 'weight': 2.5, 'category': 'primary'},
            {'word': 'cyber espionage', 'weight': 2.5, 'category': 'primary'},
            # Applications
            {'word': 'critical infrastructure','weight': 1.5, 'category': 'application'},
            {'word': 'infrastructure critique','weight': 1.5, 'category': 'application'},
            {'word': 'ingerence etrangere', 'weight': 2.5, 'category': 'application'},
            {'word': 'foreign interference', 'weight': 2.5, 'category': 'application'},
            # Acteurs / geopolitique
            {'word': 'ANSSI',           'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'CISA',            'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'Viginum',         'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'troll farm',      'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'usine a trolls',  'weight': 2.0, 'category': 'geopolitical'},
        ],
    },
    {
        'id': 'food_water',
        'name': 'Securite Alimentaire & Eau',
        'color': '#84cc16',
        'description': 'Securite alimentaire, stress hydrique, agriculture, famines',
        'keywords': [
            {'word': 'food security',   'weight': 2.5, 'category': 'primary'},
            {'word': 'securite alimentaire','weight': 2.5, 'category': 'primary'},
            {'word': 'food crisis',     'weight': 2.5, 'category': 'primary'},
            {'word': 'crise alimentaire', 'weight': 2.5, 'category': 'primary'},
            {'word': 'famine',          'weight': 2.5, 'category': 'primary'},
            {'word': 'malnutrition',    'weight': 2.0, 'category': 'primary'},
            {'word': 'drought',         'weight': 2.0, 'category': 'primary'},
            {'word': 'secheresse',      'weight': 2.0, 'category': 'primary'},
            {'word': 'water scarcity',  'weight': 2.0, 'category': 'primary'},
            {'word': 'penurie eau',     'weight': 2.0, 'category': 'primary'},
            {'word': 'stress hydrique', 'weight': 2.0, 'category': 'primary'},
            {'word': 'water stress',    'weight': 2.0, 'category': 'primary'},
            {'word': 'crop failure',    'weight': 2.0, 'category': 'primary'},
            {'word': 'recolte perdue',  'weight': 2.0, 'category': 'primary'},
            {'word': 'wheat export',    'weight': 2.0, 'category': 'primary'},
            {'word': 'exportation cereales', 'weight': 2.0, 'category': 'primary'},
            {'word': 'grain',           'weight': 1.5, 'category': 'primary'},
            {'word': 'cereales',        'weight': 1.5, 'category': 'primary'},
            {'word': 'fertilizer',      'weight': 1.5, 'category': 'primary'},
            {'word': 'engrais',         'weight': 1.5, 'category': 'primary'},
            {'word': 'insecurite alimentaire', 'weight': 2.5, 'category': 'primary'},
            {'word': 'food insecurity', 'weight': 2.5, 'category': 'primary'},
            # Generiques
            {'word': 'desertification', 'weight': 1.8, 'category': 'generic'},
            {'word': 'souverainete alimentaire', 'weight': 2.0, 'category': 'generic'},
            {'word': 'food sovereignty', 'weight': 2.0, 'category': 'generic'},
            {'word': 'irrigation',      'weight': 1.2, 'category': 'generic'},
            {'word': 'nappe phreatique', 'weight': 1.5, 'category': 'generic'},
            {'word': 'aquifer',         'weight': 1.5, 'category': 'generic'},
            {'word': 'agroalimentaire', 'weight': 1.0, 'category': 'generic'},
            {'word': 'agribusiness',    'weight': 1.0, 'category': 'generic'},
            # Acteurs / geopolitique
            {'word': 'FAO',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'WFP',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'PAM',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'corridor cerealier', 'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'grain corridor',  'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'Black Sea grain', 'weight': 2.0, 'category': 'geopolitical'},
        ],
    },
    {
        'id': 'migration',
        'name': 'Migrations & Refugies',
        'color': '#f97316',
        'description': 'Flux migratoires, refugies, crises humanitaires, frontieres',
        'keywords': [
            {'word': 'migration',       'weight': 2.0, 'category': 'primary'},
            {'word': 'flux migratoire', 'weight': 2.5, 'category': 'primary'},
            {'word': 'migratory flow',  'weight': 2.5, 'category': 'primary'},
            {'word': 'refugee',         'weight': 2.5, 'category': 'primary'},
            {'word': 'refugie',         'weight': 2.5, 'category': 'primary'},
            {'word': 'asylum',          'weight': 2.0, 'category': 'primary'},
            {'word': 'asile',           'weight': 2.0, 'category': 'primary'},
            {'word': 'demandeur asile', 'weight': 2.5, 'category': 'primary'},
            {'word': 'asylum seeker',   'weight': 2.5, 'category': 'primary'},
            {'word': 'displaced',       'weight': 2.0, 'category': 'primary'},
            {'word': 'deplaces',        'weight': 2.0, 'category': 'primary'},
            {'word': 'deplaces internes', 'weight': 2.5, 'category': 'primary'},
            {'word': 'internally displaced', 'weight': 2.5, 'category': 'primary'},
            {'word': 'humanitarian crisis','weight': 2.5, 'category': 'primary'},
            {'word': 'crise humanitaire','weight': 2.5, 'category': 'primary'},
            {'word': 'border crisis',   'weight': 2.0, 'category': 'primary'},
            {'word': 'crise frontaliere', 'weight': 2.0, 'category': 'primary'},
            {'word': 'crise migratoire','weight': 2.5, 'category': 'primary'},
            {'word': 'trafficking',     'weight': 1.8, 'category': 'primary'},
            {'word': 'passeurs',        'weight': 1.8, 'category': 'primary'},
            {'word': 'traite humaine',  'weight': 2.0, 'category': 'primary'},
            {'word': 'human trafficking', 'weight': 2.0, 'category': 'primary'},
            {'word': 'naufrage migrants', 'weight': 2.5, 'category': 'primary'},
            {'word': 'migrant shipwreck', 'weight': 2.5, 'category': 'primary'},
            # Generiques
            {'word': 'camp de refugies', 'weight': 2.0, 'category': 'generic'},
            {'word': 'refugee camp',    'weight': 2.0, 'category': 'generic'},
            {'word': 'aide humanitaire', 'weight': 1.5, 'category': 'generic'},
            {'word': 'humanitarian aid', 'weight': 1.5, 'category': 'generic'},
            {'word': 'politique migratoire', 'weight': 1.8, 'category': 'generic'},
            {'word': 'immigration policy', 'weight': 1.8, 'category': 'generic'},
            # Acteurs / geopolitique
            {'word': 'UNHCR',           'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'HCR',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'Frontex',         'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'OIM',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'IOM',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'Pacte migratoire europeen', 'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'EU migration pact', 'weight': 2.0, 'category': 'geopolitical'},
        ],
    },
    {
        'id': 'nuclear',
        'name': 'Nucleaire & Proliferation',
        'color': '#eab308',
        'description': 'Nucleaire civil et militaire, proliferation, traites, enrichissement',
        'keywords': [
            {'word': 'nuclear',         'weight': 2.0, 'category': 'primary'},
            {'word': 'nucleaire',       'weight': 2.0, 'category': 'primary'},
            {'word': 'uranium',         'weight': 2.5, 'category': 'primary'},
            {'word': 'enrichment',      'weight': 2.5, 'category': 'primary'},
            {'word': 'enrichissement',  'weight': 2.5, 'category': 'primary'},
            {'word': 'uranium enrichi', 'weight': 2.5, 'category': 'primary'},
            {'word': 'enriched uranium', 'weight': 2.5, 'category': 'primary'},
            {'word': 'plutonium',       'weight': 2.5, 'category': 'primary'},
            {'word': 'nuclear warhead', 'weight': 2.5, 'category': 'primary'},
            {'word': 'ogive nucleaire', 'weight': 2.5, 'category': 'primary'},
            {'word': 'tete nucleaire',  'weight': 2.5, 'category': 'primary'},
            {'word': 'reactor',         'weight': 1.5, 'category': 'primary'},
            {'word': 'reacteur',        'weight': 1.5, 'category': 'primary'},
            {'word': 'reacteur nucleaire', 'weight': 2.0, 'category': 'primary'},
            {'word': 'nuclear reactor', 'weight': 2.0, 'category': 'primary'},
            {'word': 'centrifuge',      'weight': 2.0, 'category': 'primary'},
            {'word': 'centrifugeuse',   'weight': 2.0, 'category': 'primary'},
            {'word': 'fission',         'weight': 1.5, 'category': 'primary'},
            {'word': 'fusion nucleaire', 'weight': 1.5, 'category': 'primary'},
            {'word': 'nuclear fusion',  'weight': 1.5, 'category': 'primary'},
            {'word': 'bombe atomique',  'weight': 2.5, 'category': 'primary'},
            {'word': 'atomic bomb',     'weight': 2.5, 'category': 'primary'},
            {'word': 'missile balistique', 'weight': 2.5, 'category': 'primary'},
            {'word': 'ballistic missile', 'weight': 2.5, 'category': 'primary'},
            {'word': 'dissuasion nucleaire', 'weight': 2.5, 'category': 'primary'},
            {'word': 'nuclear deterrence', 'weight': 2.5, 'category': 'primary'},
            # Generiques
            {'word': 'nonproliferation','weight': 2.0, 'category': 'generic'},
            {'word': 'non-proliferation', 'weight': 2.0, 'category': 'generic'},
            {'word': 'desarmement nucleaire', 'weight': 2.0, 'category': 'generic'},
            {'word': 'nuclear disarmament', 'weight': 2.0, 'category': 'generic'},
            {'word': 'essai nucleaire', 'weight': 2.5, 'category': 'generic'},
            {'word': 'nuclear test',    'weight': 2.5, 'category': 'generic'},
            # Acteurs / geopolitique
            {'word': 'IAEA',            'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'AIEA',            'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'JCPOA',           'weight': 2.0, 'category': 'geopolitical'},
            {'word': 'Rosatom',         'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'Orano',           'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'programme nucleaire iranien', 'weight': 2.5, 'category': 'geopolitical'},
            {'word': 'Iran nuclear program', 'weight': 2.5, 'category': 'geopolitical'},
            {'word': 'ITER',            'weight': 1.5, 'category': 'geopolitical'},
        ],
    },
    {
        'id': 'climate_risk',
        'name': 'Risques Climatiques',
        'color': '#14b8a6',
        'description': 'Changement climatique, evenements extremes, adaptation, biodiversite',
        'keywords': [
            {'word': 'climate change',  'weight': 2.0, 'category': 'primary'},
            {'word': 'changement climatique','weight': 2.0, 'category': 'primary'},
            {'word': 'global warming',  'weight': 2.0, 'category': 'primary'},
            {'word': 'rechauffement climatique', 'weight': 2.0, 'category': 'primary'},
            {'word': 'extreme weather', 'weight': 2.0, 'category': 'primary'},
            {'word': 'evenement climatique extreme', 'weight': 2.0, 'category': 'primary'},
            {'word': 'flooding',        'weight': 1.8, 'category': 'primary'},
            {'word': 'inondation',      'weight': 1.8, 'category': 'primary'},
            {'word': 'wildfire',        'weight': 1.8, 'category': 'primary'},
            {'word': 'feu de foret',    'weight': 1.8, 'category': 'primary'},
            {'word': 'megafeu',         'weight': 2.0, 'category': 'primary'},
            {'word': 'megafire',        'weight': 2.0, 'category': 'primary'},
            {'word': 'sea level rise',  'weight': 1.8, 'category': 'primary'},
            {'word': 'montee des eaux', 'weight': 1.8, 'category': 'primary'},
            {'word': 'canicule',        'weight': 1.8, 'category': 'primary'},
            {'word': 'heat wave',       'weight': 1.8, 'category': 'primary'},
            {'word': 'vague de chaleur', 'weight': 1.8, 'category': 'primary'},
            {'word': 'cyclone',         'weight': 1.8, 'category': 'primary'},
            {'word': 'hurricane',       'weight': 1.8, 'category': 'primary'},
            {'word': 'ouragan',         'weight': 1.8, 'category': 'primary'},
            {'word': 'fonte des glaces', 'weight': 2.0, 'category': 'primary'},
            {'word': 'ice melting',     'weight': 2.0, 'category': 'primary'},
            {'word': 'permafrost',      'weight': 1.8, 'category': 'primary'},
            {'word': 'pergelisol',      'weight': 1.8, 'category': 'primary'},
            # Generiques
            {'word': 'carbon emission', 'weight': 1.5, 'category': 'generic'},
            {'word': 'emission carbone','weight': 1.5, 'category': 'generic'},
            {'word': 'gaz a effet de serre', 'weight': 1.8, 'category': 'generic'},
            {'word': 'greenhouse gas',  'weight': 1.8, 'category': 'generic'},
            {'word': 'biodiversity',    'weight': 1.5, 'category': 'generic'},
            {'word': 'biodiversite',    'weight': 1.5, 'category': 'generic'},
            {'word': 'adaptation climatique', 'weight': 1.8, 'category': 'generic'},
            {'word': 'climate adaptation', 'weight': 1.8, 'category': 'generic'},
            {'word': 'catastrophe naturelle', 'weight': 1.5, 'category': 'generic'},
            {'word': 'natural disaster', 'weight': 1.5, 'category': 'generic'},
            # Acteurs / geopolitique
            {'word': 'IPCC',            'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'GIEC',            'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'COP',             'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'Accord de Paris', 'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'Paris Agreement', 'weight': 1.8, 'category': 'geopolitical'},
            {'word': 'credit carbone',  'weight': 1.5, 'category': 'geopolitical'},
            {'word': 'carbon credit',   'weight': 1.5, 'category': 'geopolitical'},
        ],
    },
]


def seed_themes(db_manager):
    """Peuple les themes et keywords ponderes. Idempotent."""
    conn = db_manager.get_connection()
    cursor = conn.cursor()
    created = 0
    kw_count = 0

    try:
        for theme in THEMES:
            # Inserer le theme (ignore si existe deja)
            keywords_json = ','.join(kw['word'] for kw in theme['keywords'])
            cursor.execute(
                "INSERT OR IGNORE INTO themes (id, name, keywords, color, description) VALUES (?, ?, ?, ?, ?)",
                (theme['id'], theme['name'], keywords_json, theme['color'], theme['description'])
            )
            if cursor.rowcount > 0:
                created += 1

            # Inserer les keywords ponderes
            for kw in theme['keywords']:
                cursor.execute(
                    "INSERT OR IGNORE INTO theme_keywords_weighted (theme_id, keyword, weight, category) VALUES (?, ?, ?, ?)",
                    (theme['id'], kw['word'], kw['weight'], kw['category'])
                )
                if cursor.rowcount > 0:
                    kw_count += 1

        conn.commit()
        logger.info(f"[SEED] {created} theme(s) cree(s), {kw_count} keyword(s) insere(s) ({len(THEMES)} themes au total)")
    except Exception as e:
        logger.error(f"[SEED] Erreur seed_themes: {e}")
        conn.rollback()
    finally:
        conn.close()

    # Seed des sources avec credibilite
    seed_sources(db_manager)

    return created, kw_count


# ── Credibilite par categorie de source ──────────────────────────────────────

CREDIBILITY_BY_QUALITY = {
    'high': 0.90,
    'medium': 0.70,
    'low': 0.50,
}

CREDIBILITY_BY_CATEGORY = {
    'thinktank': 0.92,
    'institution': 0.90,
    'data': 0.88,
    'media': 0.75,
    'social': 0.55,
}


def seed_sources(db_manager):
    """Peuple rss_sources depuis FEEDS_CATALOG avec credibilite calculee. Idempotent."""
    try:
        try:
            from Flask.rss_aggregator import RSSAggregator
        except ImportError:
            from rss_aggregator import RSSAggregator
    except Exception as e:
        logger.warning(f"[SEED] RSSAggregator non disponible, skip seed_sources: {e}")
        return

    conn = db_manager.get_connection()
    cursor = conn.cursor()
    inserted = 0

    try:
        catalog = RSSAggregator.FEEDS_CATALOG
        for key, feed in catalog.items():
            quality = feed.get('quality', 'medium')
            category = feed.get('category', 'general')
            # Credibilite = moyenne entre quality et category
            cred_q = CREDIBILITY_BY_QUALITY.get(quality, 0.70)
            cred_c = CREDIBILITY_BY_CATEGORY.get(category, 0.70)
            credibility = round((cred_q + cred_c) / 2, 2)

            cursor.execute(
                "INSERT OR IGNORE INTO rss_sources (name, url, credibility, category, language) VALUES (?, ?, ?, ?, ?)",
                (feed['name'], feed['url'], credibility, category, feed.get('language', 'en'))
            )
            if cursor.rowcount > 0:
                inserted += 1

        conn.commit()
        logger.info(f"[SEED] {inserted} source(s) inseree(s) ({len(catalog)} au catalogue)")
    except Exception as e:
        logger.error(f"[SEED] Erreur seed_sources: {e}")
        conn.rollback()
    finally:
        conn.close()
