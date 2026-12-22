# omega_knowledge.py — GeopolAnalytics · OMEGA
# Fichier de connaissances analytiques pour le module OMEGA
# À intégrer dans Flask/lib/omega_knowledge.py
# Compilation de seconde main, à vérifier contre les sources : USGS, BRGM, IEA, OECD, BGS (2023-2024)
# Clés techniques en anglais, labels humains en français

# =============================================================================
# SUPPLY_CHAINS
# Chaque matériau → étapes de sa chaîne d'usage industriel (raffinage → usage final)
# sector normalisé parmi :
#   automotive, defense, energy, energy_storage, semiconductors, telecom,
#   aerospace, medical, construction, consumer_tech, industrial, green_energy
# =============================================================================

SUPPLY_CHAINS = {
    'COBALT': [
        {'stage': 'Extraction & raffinage (hydroxyde)',  'sector': 'industrial'},
        {'stage': 'Cathodes batteries Li-ion (NMC/NCA)', 'sector': 'energy_storage'},
        {'stage': 'Propulsion véhicules électriques',    'sector': 'automotive'},
        {'stage': 'Électronique portable',               'sector': 'consumer_tech'},
    ],
    'LITHIUM': [
        {'stage': 'Extraction saumure / spodumène',      'sector': 'industrial'},
        {'stage': 'Carbonate / hydroxyde de lithium',    'sector': 'industrial'},
        {'stage': 'Batteries Li-ion & LFP',              'sector': 'energy_storage'},
        {'stage': 'Stockage réseau & VE',                'sector': 'green_energy'},
    ],
    'GALLIUM': [
        {'stage': 'Sous-produit raffinage aluminium/zinc','sector': 'industrial'},
        {'stage': 'Semi-conducteurs GaAs / GaN',         'sector': 'semiconductors'},
        {'stage': 'Défense & systèmes radar',            'sector': 'defense'},
        {'stage': 'Télécoms 5G / 6G',                   'sector': 'telecom'},
    ],
    'GERMANIUM': [
        {'stage': 'Sous-produit affinage zinc',          'sector': 'industrial'},
        {'stage': 'Fibre optique (GeO2)',                'sector': 'telecom'},
        {'stage': 'Optique infrarouge & vision nocturne','sector': 'defense'},
        {'stage': 'Cellules photovoltaïques haute eff.', 'sector': 'green_energy'},
    ],
    'TERBIUM': [
        {'stage': 'Séparation terres rares (SX/IX)',     'sector': 'industrial'},
        {'stage': 'Dopage aimants NdFeB (tenue thermique)','sector': 'industrial'},
        {'stage': 'Moteurs éoliens offshore',            'sector': 'green_energy'},
        {'stage': 'Systèmes sonar naval (terfenol-D)',   'sector': 'defense'},
    ],
    'NEODYMIUM': [
        {'stage': 'Séparation terres rares',             'sector': 'industrial'},
        {'stage': 'Aimants permanents NdFeB',            'sector': 'industrial'},
        {'stage': 'Moteurs électriques VE & hybrides',   'sector': 'automotive'},
        {'stage': 'Turbines éoliennes à entraînement direct','sector': 'green_energy'},
    ],
    'DYSPROSIUM': [
        {'stage': 'Séparation terres rares lourdes',     'sector': 'industrial'},
        {'stage': 'Aimants NdDyFe haute température',   'sector': 'industrial'},
        {'stage': 'Moteurs VE performance (>120 °C)',    'sector': 'automotive'},
        {'stage': 'Réacteurs nucléaires (barres de contrôle)','sector': 'energy'},
    ],
    'PRASEODYMIUM': [
        {'stage': 'Séparation terres rares légères',     'sector': 'industrial'},
        {'stage': 'Aimants NdPr (substitut partiel Nd)', 'sector': 'industrial'},
        {'stage': 'Turbines éoliennes',                  'sector': 'green_energy'},
        {'stage': 'Alliages magnésium-praséodyme (aéro)','sector': 'aerospace'},
    ],
    'EUROPIUM': [
        {'stage': 'Séparation terres rares (chromatographie)','sector': 'industrial'},
        {'stage': 'Luminophores rouge LED / écrans OLED','sector': 'consumer_tech'},
        {'stage': 'Marqueurs de sécurité billets de banque','sector': 'industrial'},
    ],
    'NIOBIUM': [
        {'stage': 'Extraction pyrochlore (Brésil ~88%)', 'sector': 'industrial'},
        {'stage': 'Acier microallié haute résistance',   'sector': 'construction'},
        {'stage': 'Superalliages aéronautiques (Inconel)','sector': 'aerospace'},
        {'stage': 'Supraconducteurs IRM / accélérateurs','sector': 'energy'},
    ],
    'TANTALUM': [
        {'stage': 'Extraction coltan (Afrique centrale)', 'sector': 'industrial'},
        {'stage': 'Condensateurs tantale (électronique)','sector': 'consumer_tech'},
        {'stage': 'Implants chirurgicaux & prothèses',   'sector': 'medical'},
        {'stage': 'Superalliages aéronautiques résistants','sector': 'aerospace'},
    ],
    'TUNGSTEN': [
        {'stage': 'Extraction scheelite / wolframite',   'sector': 'industrial'},
        {'stage': 'Carbures cimentés (outils de coupe)', 'sector': 'industrial'},
        {'stage': 'Pénétrateurs cinétiques & blindages',  'sector': 'defense'},
        {'stage': 'Électrodes & filaments haute-T°',     'sector': 'industrial'},
    ],
    'TITANIUM': [
        {'stage': 'Extraction ilménite / rutile',        'sector': 'industrial'},
        {'stage': 'Chloruration → éponge de titane',     'sector': 'industrial'},
        {'stage': 'Structures aéronautiques & spatiales','sector': 'aerospace'},
        {'stage': 'Blindages militaires & implants médicaux','sector': 'defense'},
    ],
    'VANADIUM': [
        {'stage': 'Sous-produit acier / extraction patronite','sector': 'industrial'},
        {'stage': 'Acier à haute résistance (HSLA)',     'sector': 'construction'},
        {'stage': 'Batteries flux vanadium (stockage réseau)','sector': 'energy_storage'},
        {'stage': 'Alliages titane-vanadium (aéronautique)','sector': 'aerospace'},
    ],
    'MANGANESE': [
        {'stage': 'Extraction oxyde de manganèse',       'sector': 'industrial'},
        {'stage': 'Acier (désoxydant, ~90% de la demande)','sector': 'construction'},
        {'stage': 'Cathodes batteries NMC / LMO',        'sector': 'energy_storage'},
        {'stage': 'Piles alcalines & électronique',      'sector': 'consumer_tech'},
    ],
    'GRAPHITE': [
        {'stage': 'Extraction naturelle ou synthèse',    'sector': 'industrial'},
        {'stage': 'Anodes batteries Li-ion (graphite sphérique)','sector': 'energy_storage'},
        {'stage': 'Réfractaires & moules aciérie',       'sector': 'industrial'},
        {'stage': 'Lubrifiants haute-T° & dissipateurs', 'sector': 'industrial'},
    ],
    'RARE_EARTHS': [
        {'stage': 'Extraction & séparation REE (Chine ~70%)','sector': 'industrial'},
        {'stage': 'Aimants permanents (NdFeB, SmCo)',    'sector': 'industrial'},
        {'stage': 'Catalyseurs raffinage pétrolier (La, Ce)','sector': 'energy'},
        {'stage': 'Optique laser & guidage défense',     'sector': 'defense'},
    ],
    'PLATINUM': [
        {'stage': 'Extraction PGM (Bushveld, Afrique du Sud)','sector': 'industrial'},
        {'stage': 'Catalyseurs pots diesel & essence',   'sector': 'automotive'},
        {'stage': 'Électrolyseurs PEM & piles à combustible','sector': 'green_energy'},
        {'stage': 'Joaillerie & réserve de valeur',      'sector': 'industrial'},
    ],
    'PALLADIUM': [
        {'stage': 'Extraction PGM (Russie + Afrique du Sud)','sector': 'industrial'},
        {'stage': 'Catalyseurs pots catalytiques essence','sector': 'automotive'},
        {'stage': 'Contacts électroniques & condensateurs','sector': 'consumer_tech'},
        {'stage': 'Dentisterie, instruments médicaux',   'sector': 'medical'},
    ],
    'INDIUM': [
        {'stage': 'Sous-produit affinage zinc',          'sector': 'industrial'},
        {'stage': 'ITO (oxyde indium-étain, écrans LCD/tactile)','sector': 'consumer_tech'},
        {'stage': 'Cellules solaires CIGS',              'sector': 'green_energy'},
        {'stage': 'Semi-conducteurs III-V (lasers)',     'sector': 'semiconductors'},
    ],
    'ANTIMONY': [
        {'stage': 'Extraction stibnite (Sb2S3)',         'sector': 'industrial'},
        {'stage': 'Ignifugeants (retardateurs de flamme)','sector': 'industrial'},
        {'stage': 'Munitions traçantes & alliages plomb','sector': 'defense'},
        {'stage': 'Semi-conducteurs & diodes infrarouge','sector': 'semiconductors'},
    ],
}


# =============================================================================
# PRODUCERS
# Chaque matériau → top producteurs mondiaux (codes ISO 3166-1 alpha-2)
# share : fraction de la production mondiale (mine/primaire, année de référence 2023)
# Sources : USGS Mineral Commodity Summaries 2024, BGS World Mineral Statistics
# =============================================================================

PRODUCERS = {
    'COBALT': [
        {'country': 'CD', 'country_name': 'RD Congo',       'share': 0.73},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.04},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.04},
        {'country': 'PH', 'country_name': 'Philippines',     'share': 0.03},
    ],
    'LITHIUM': [
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.47},
        {'country': 'CL', 'country_name': 'Chili',           'share': 0.26},
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.14},
        {'country': 'AR', 'country_name': 'Argentine',       'share': 0.07},
    ],
    'GALLIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.80},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.07},
        {'country': 'DE', 'country_name': 'Allemagne',       'share': 0.05},
        {'country': 'KZ', 'country_name': 'Kazakhstan',      'share': 0.04},
    ],
    'GERMANIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.68},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.10},
        {'country': 'CA', 'country_name': 'Canada',          'share': 0.07},
        {'country': 'BE', 'country_name': 'Belgique',        'share': 0.06},
    ],
    'TERBIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.90},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.04},
        {'country': 'MM', 'country_name': 'Myanmar',         'share': 0.03},
    ],
    'NEODYMIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.85},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.07},
        {'country': 'US', 'country_name': 'États-Unis',      'share': 0.04},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.02},
    ],
    'DYSPROSIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.92},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.04},
        {'country': 'MM', 'country_name': 'Myanmar',         'share': 0.02},
    ],
    'PRASEODYMIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.87},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.06},
        {'country': 'US', 'country_name': 'États-Unis',      'share': 0.03},
        {'country': 'MM', 'country_name': 'Myanmar',         'share': 0.02},
    ],
    'EUROPIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.88},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.05},
        {'country': 'IN', 'country_name': 'Inde',            'share': 0.03},
    ],
    'NIOBIUM': [
        {'country': 'BR', 'country_name': 'Brésil',          'share': 0.88},
        {'country': 'CA', 'country_name': 'Canada',          'share': 0.08},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.02},
    ],
    'TANTALUM': [
        {'country': 'CD', 'country_name': 'RD Congo',        'share': 0.42},
        {'country': 'RW', 'country_name': 'Rwanda',          'share': 0.21},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.13},
        {'country': 'BR', 'country_name': 'Brésil',          'share': 0.09},
    ],
    'TUNGSTEN': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.83},
        {'country': 'VN', 'country_name': 'Viêt Nam',        'share': 0.05},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.04},
        {'country': 'CA', 'country_name': 'Canada',          'share': 0.03},
    ],
    'TITANIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.42},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.22},
        {'country': 'JP', 'country_name': 'Japon',           'share': 0.14},
        {'country': 'KZ', 'country_name': 'Kazakhstan',      'share': 0.10},
    ],
    'VANADIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.62},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.18},
        {'country': 'ZA', 'country_name': 'Afrique du Sud',  'share': 0.11},
        {'country': 'BR', 'country_name': 'Brésil',          'share': 0.05},
    ],
    'MANGANESE': [
        {'country': 'ZA', 'country_name': 'Afrique du Sud',  'share': 0.35},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.17},
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.13},
        {'country': 'GA', 'country_name': 'Gabon',           'share': 0.12},
    ],
    'GRAPHITE': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.79},
        {'country': 'MZ', 'country_name': 'Mozambique',      'share': 0.06},
        {'country': 'BR', 'country_name': 'Brésil',          'share': 0.05},
        {'country': 'MG', 'country_name': 'Madagascar',      'share': 0.04},
    ],
    'RARE_EARTHS': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.70},
        {'country': 'US', 'country_name': 'États-Unis',      'share': 0.14},
        {'country': 'AU', 'country_name': 'Australie',       'share': 0.08},
        {'country': 'MM', 'country_name': 'Myanmar',         'share': 0.04},
    ],
    'PLATINUM': [
        {'country': 'ZA', 'country_name': 'Afrique du Sud',  'share': 0.72},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.13},
        {'country': 'ZW', 'country_name': 'Zimbabwe',        'share': 0.07},
        {'country': 'CA', 'country_name': 'Canada',          'share': 0.04},
    ],
    'PALLADIUM': [
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.40},
        {'country': 'ZA', 'country_name': 'Afrique du Sud',  'share': 0.37},
        {'country': 'CA', 'country_name': 'Canada',          'share': 0.08},
        {'country': 'US', 'country_name': 'États-Unis',      'share': 0.06},
    ],
    'INDIUM': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.55},
        {'country': 'KR', 'country_name': 'Corée du Sud',    'share': 0.14},
        {'country': 'JP', 'country_name': 'Japon',           'share': 0.09},
        {'country': 'CA', 'country_name': 'Canada',          'share': 0.08},
    ],
    'ANTIMONY': [
        {'country': 'CN', 'country_name': 'Chine',           'share': 0.55},
        {'country': 'RU', 'country_name': 'Russie',          'share': 0.13},
        {'country': 'TJ', 'country_name': 'Tadjikistan',     'share': 0.09},
        {'country': 'MM', 'country_name': 'Myanmar',         'share': 0.07},
    ],
}


# =============================================================================
# PROPAGATION_MATRIX
# Matrice de propagation inter-domaines
#   weight      : intensité de transmission du signal (0.0 → 1.0)
#   latency_h   : délai d'apparition de l'impact (heures)
#   half_life_d : demi-vie du signal dans le domaine cible (jours)
#
# Domaines : conflict | strategic | financial | media | social | demand
#
# Raisonnement directionnel :
#   - Un conflit frappe les marchés en 2h (HFT + anticipation) mais
#     les marchés ne déclenchent pas un conflit directement.
#   - Les chaînes stratégiques (matières) mettent des semaines à se répercuter
#     sur la demande finale (horizons contractuels, stocks tampons).
#   - Media ↔ social est quasi-bidirectionnel (cycles de résonance narrative).
# =============================================================================

PROPAGATION_MATRIX = {

    # ── CONFLICT ───────────────────────────────────────────────────────────────
    # Déclencheur primaire : choc exogène, rapide, durée variable
    ('conflict', 'media'):       {'weight': 0.95, 'latency_h': 1,    'half_life_d': 3},
    # Couverture immédiate, cycle court (3 jours avant saturation narrative)

    ('conflict', 'financial'):   {'weight': 0.75, 'latency_h': 2,    'half_life_d': 5},
    # HFT + anticipation → repricing en 2h ; mean-reversion sous 5 jours si pas d'escalade

    ('conflict', 'strategic'):   {'weight': 0.90, 'latency_h': 24,   'half_life_d': 15},
    # Interruption physique supply chain (ports, routes) → 24h pour signal, 15j de tension

    ('conflict', 'social'):      {'weight': 0.65, 'latency_h': 6,    'half_life_d': 10},
    # Mobilisation citoyenne, peur, sentiment anti-guerre → 6h après premières images

    # ── STRATEGIC (matières premières, supply chains) ──────────────────────────
    ('strategic', 'financial'):  {'weight': 0.60, 'latency_h': 72,   'half_life_d': 10},
    # Rareté matière → repricing commodities en 3 jours (délai logistique + stocks)

    ('strategic', 'demand'):     {'weight': 0.45, 'latency_h': 336,  'half_life_d': 45},
    # Contrainte offre → contraction demande en 2 semaines (délai contractuel + stocks)

    ('strategic', 'conflict'):   {'weight': 0.30, 'latency_h': 720,  'half_life_d': 90},
    # Tensions ressources → risque conflit long terme (30 jours min, très lent)

    # ── FINANCIAL (marchés, indices, devises) ──────────────────────────────────
    ('financial', 'media'):      {'weight': 0.40, 'latency_h': 6,    'half_life_d': 3},
    # Mouvement de marché notable → couverture économique en 6h

    ('financial', 'social'):     {'weight': 0.45, 'latency_h': 48,   'half_life_d': 14},
    # Impact portefeuilles, épargne → anxiété populaire en 48h

    ('financial', 'demand'):     {'weight': 0.30, 'latency_h': 168,  'half_life_d': 30},
    # Hausse prix (inflation) → compression demande en 1 semaine, long tail 30j

    ('financial', 'strategic'):  {'weight': 0.25, 'latency_h': 240,  'half_life_d': 20},
    # Coût capital → arbitrages production, réallocation mines (10 jours min)

    # ── MEDIA (narratifs, clusters médiatiques) ────────────────────────────────
    ('media', 'social'):         {'weight': 0.70, 'latency_h': 6,    'half_life_d': 7},
    # Narratif dominant → changement sentiment public en 6h (réseaux sociaux)

    ('media', 'financial'):      {'weight': 0.40, 'latency_h': 12,   'half_life_d': 3},
    # Narrative risk (géopolitique) → prime de risque marché en 12h

    ('media', 'conflict'):       {'weight': 0.20, 'latency_h': 120,  'half_life_d': 60},
    # Escalade narrative → escalade réelle, délai très long (5 jours min)

    # ── SOCIAL (opinion publique, sentiment) ───────────────────────────────────
    ('social', 'media'):         {'weight': 0.55, 'latency_h': 3,    'half_life_d': 5},
    # Tendances sociales → reprise par médias professionnels en 3h

    ('social', 'demand'):        {'weight': 0.40, 'latency_h': 72,   'half_life_d': 21},
    # Changement comportement consommateur → signal demande en 3 jours

    ('social', 'financial'):     {'weight': 0.20, 'latency_h': 24,   'half_life_d': 10},
    # Sentiment → marchés via retail investing, pétitions, boycotts (indirect)

    # ── DEMAND (consommation, dissonance RSS/social) ───────────────────────────
    ('demand', 'strategic'):     {'weight': 0.50, 'latency_h': 720,  'half_life_d': 60},
    # Demande structurelle → décisions d'investissement mines / capacité (30 jours)

    ('demand', 'financial'):     {'weight': 0.25, 'latency_h': 240,  'half_life_d': 30},
    # Signal de demande → impact cours matières premières (10 jours)

    ('demand', 'media'):         {'weight': 0.15, 'latency_h': 168,  'half_life_d': 14},
    # Effondrement consommation visible → couverture récession (1 semaine)
}


# =============================================================================
# LINK_VISUAL_SPEC
# Spécification visuelle pour chaque type de lien dans le graphe 3D.
#
# Suite à la décision de remplacer les particules circulantes par des
# LIGNES ONDULANTES animées (sinusoïdes), les paramètres sont :
#
#   color       : couleur hexadécimale du lien
#   width       : épaisseur de trait (px ou unité Three.js)
#   wave_freq   : nombre de cycles complets le long du lien (oscill./unité de longueur)
#                 → élevé = relation rapide/urgente, bas = relation structurelle/lente
#   wave_amp    : amplitude de base de l'onde (unités relatives)
#                 → modulée ensuite par le slider "Amplitude" de l'interface
#   wave_speed  : vitesse d'avance de phase (cycles/s à speed×1.0)
#                 → reflète la latency : lien latency=1h → wave_speed élevé
#   dash        : True = tireté (relation structurelle/géographique passive)
#
# Pour Three.js : construire la courbe comme TubeGeometry sur CatmullRomCurve3
# dont les points sont calculés par sin(t × freq × 2π − phase) × amp × env(t)
# avec env(t) = sin(t × π) pour annuler l'onde aux extrémités (raccord nœuds propre).
# =============================================================================

LINK_VISUALS = {

    # ── Liens causaux Intelligence Engine ─────────────────────────────────────
    'causal': {
        'color': '#ff4d2e', 'width': 3.0,
        'wave_freq': 8,  'wave_amp': 5.0, 'wave_speed': 3.5,
        'dash': False,
        'note': 'événement→événement ; propagation directe, haute fréquence'
    },

    # ── Liens géographiques / co-région ────────────────────────────────────────
    'co_region': {
        'color': '#ffffff20', 'width': 1.0,
        'wave_freq': 2,  'wave_amp': 1.0, 'wave_speed': 0.5,
        'dash': True,
        'note': 'proximité géographique ; relation passive, onde très lente'
    },

    # ── Liens médiatiques ──────────────────────────────────────────────────────
    'narrative_overlap': {
        'color': '#8b6dff', 'width': 2.0,
        'wave_freq': 5,  'wave_amp': 3.0, 'wave_speed': 2.0,
        'dash': False,
        'note': 'entités médiatiques partagées ; cycle narratif ~6h'
    },
    'media_logistics': {
        'color': '#c490ff', 'width': 1.5,
        'wave_freq': 4,  'wave_amp': 2.5, 'wave_speed': 1.5,
        'dash': False,
        'note': 'narratif mentionne un matériau ; lien indirect, fréquence modérée'
    },

    # ── Liens sentimentaux ─────────────────────────────────────────────────────
    'sentiment_impact': {
        'color': '#ff9f1c', 'width': 2.0,
        'wave_freq': 6,  'wave_amp': 3.5, 'wave_speed': 2.5,
        'dash': False,
        'note': 'Fear & Greed → nœud critique ; signal émotionnel, propagation rapide'
    },

    # ── Liens supply chain ─────────────────────────────────────────────────────
    'feeds': {
        'color': '#00e5ff', 'width': 2.0,
        'wave_freq': 5,  'wave_amp': 3.0, 'wave_speed': 2.0,
        'dash': False,
        'note': 'matériau → usage industriel ; flux de chaîne'
    },
    'depends_on': {
        'color': '#ff9f1c', 'width': 2.0,
        'wave_freq': 3,  'wave_amp': 2.0, 'wave_speed': 1.0,
        'dash': True,
        'note': 'vulnérabilité structurelle (matériau → pays) ; lente, tireté'
    },
    'produces': {
        'color': '#2fd968', 'width': 2.0,
        'wave_freq': 4,  'wave_amp': 2.5, 'wave_speed': 1.8,
        'dash': False,
        'note': 'pays → matériau ; flux de production'
    },

    # ── Liens événement-marché ─────────────────────────────────────────────────
    'event_market': {
        'color': '#ff4d2e', 'width': 2.5,
        'wave_freq': 9,  'wave_amp': 4.5, 'wave_speed': 4.0,
        'dash': False,
        'note': 'événement → impact marché ; latency ~2h, onde très rapide'
    },

    # ── Onde de propagation temporelle (nouveau) ───────────────────────────────
    'propagation': {
        'color': '#5fe0ff', 'width': 2.0,
        'wave_freq': 12, 'wave_amp': 6.0, 'wave_speed': 5.0,
        'dash': False,
        'note': 'onde temporelle de propagation causale ; fréquence maximale'
    },

    # ── Types de liens actuels du graphe (mapping direct) ─────────────────────
    'geo_media': {
        'color': '#ff4d2e', 'width': 2.5,
        'wave_freq': 8,  'wave_amp': 4.0, 'wave_speed': 3.5,
        'dash': False,
        'note': 'conflit géopolitique → amplification médiatique ; latency ~1h'
    },
    'media_market': {
        'color': '#8b6dff', 'width': 2.0,
        'wave_freq': 6,  'wave_amp': 3.0, 'wave_speed': 2.5,
        'dash': False,
        'note': 'narratif médiatique → réaction marché ; latency ~12h'
    },
    'market_finance': {
        'color': '#2fd968', 'width': 1.8,
        'wave_freq': 4,  'wave_amp': 2.5, 'wave_speed': 2.0,
        'dash': False,
        'note': 'prix marché → repricing financier ; latency ~6h'
    },
    'market_logistics': {
        'color': '#2fd968', 'width': 2.0,
        'wave_freq': 5,  'wave_amp': 3.0, 'wave_speed': 2.2,
        'dash': False,
        'note': 'prix pétrole → surcoût transport ; latency ~24h'
    },
    'logistics_demand': {
        'color': '#ffd23d', 'width': 1.6,
        'wave_freq': 3,  'wave_amp': 2.0, 'wave_speed': 1.5,
        'dash': False,
        'note': 'coûts transport → compression demande ; latency ~7 jours'
    },
    'geo_market': {
        'color': '#ff4d2e', 'width': 3.0,
        'wave_freq': 10, 'wave_amp': 5.0, 'wave_speed': 4.0,
        'dash': False,
        'note': 'choc géopolitique direct → marchés ; latency ~2h, lien fort'
    },

    # ── Résonance temporelle (corrélation Spearman cross-domaine) ─────────
    'resonates_with': {
        'color': '#00ffaa', 'width': 2.5,
        'wave_freq': 7,  'wave_amp': 4.0, 'wave_speed': 3.0,
        'dash': False,
        'note': 'corrélation temporelle cross-domaine observée (Spearman ρ≥0.65, 14j)'
    },

    # ── Causalité rapport IA (EMMA Intelligence Phase 4) ─────────────────
    'causal_report': {
        'color': '#c084fc', 'width': 2.0,
        'wave_freq': 6,  'wave_amp': 3.5, 'wave_speed': 2.5,
        'dash': False,
        'note': 'chaîne causale identifiée par EMMA Intelligence dans un rapport IA'
    },

    # ── Chaines causales Archiviste (seedees + decouvertes par OMEGA) ───
    'causal_trigger': {
        'color': '#e040fb', 'width': 2.5,
        'wave_freq': 5,  'wave_amp': 3.5, 'wave_speed': 2.0,
        'dash': False,
        'note': 'declencheur → chaine causale ; lien Archiviste seed/discovered'
    },
    'causal_effect': {
        'color': '#ea80fc', 'width': 2.0,
        'wave_freq': 5,  'wave_amp': 3.0, 'wave_speed': 2.0,
        'dash': False,
        'note': 'chaine causale → effet ; propagation documentee Archiviste'
    },

    # ── Effet de second ordre : chaine → noeud atteint par son vocabulaire ──
    'causal_indirect': {
        'color': '#ea80fc', 'width': 1.2,
        'wave_freq': 3,  'wave_amp': 2.0, 'wave_speed': 1.0,
        'dash': True,
        'note': "chaine causale → effet de second ordre (mots-cles de la chaine) ; a confirmer par les correlations OMEGA"
    },

    # ── Heritage historique : chaine actuelle → analogue (OMEGA III-3) ──
    'causal_historical': {
        'color': '#c9a04a', 'width': 2.0,
        'wave_freq': 2,  'wave_amp': 1.5, 'wave_speed': 0.6,
        'dash': True,
        'note': "analogie : chaine actuelle → precedent historique reconnu par l'Archiviste"
    },

    # ── Precurseur (correlations lag Phase III) ──────────────────────────
    'precursor': {
        'color': '#ffab40', 'width': 2.0,
        'wave_freq': 4,  'wave_amp': 3.0, 'wave_speed': 1.5,
        'dash': True,
        'note': 'signal precurseur ; A precede B de N jours (correlation lag Spearman)'
    },

    # ── Pression Quant Lab (carry/cascade/corrélation/régime) ──────────
    'carry_pressure': {
        'color': '#ff9f1c', 'width': 2.5,
        'wave_freq': 7,  'wave_amp': 4.0, 'wave_speed': 3.0,
        'dash': False,
        'note': 'carry trade → repricing ; unwinding yen/franc → volatilité'
    },
    'cascade_pressure': {
        'color': '#ff6b3d', 'width': 2.8,
        'wave_freq': 9,  'wave_amp': 5.0, 'wave_speed': 4.0,
        'dash': False,
        'note': 'cascade multi-vecteur → contagion financière ; haute fréquence'
    },
    'correlation_regime': {
        'color': '#e8a0ff', 'width': 2.0,
        'wave_freq': 6,  'wave_amp': 3.5, 'wave_speed': 2.5,
        'dash': False,
        'note': 'régime corrélations → anomalies cross-asset ; tail risk clustering'
    },
    'market_regime': {
        'color': '#00e5ff', 'width': 2.5,
        'wave_freq': 5,  'wave_amp': 3.0, 'wave_speed': 2.0,
        'dash': False,
        'note': 'composantes → régime marché ; synthèse macro expansion/contraction'
    },
    'bond_signal': {
        'color': '#4ecdc4', 'width': 2.2,
        'wave_freq': 4,  'wave_amp': 3.0, 'wave_speed': 1.8,
        'dash': False,
        'note': 'signaux obligataires (yield curve, spreads) → composantes Quant Lab'
    },

    # ── Stress logistique (LSI → finance/stratégique) ────────────────────
    'logistics_stress': {
        'color': '#ffd23d', 'width': 2.5,
        'wave_freq': 5,  'wave_amp': 3.5, 'wave_speed': 2.0,
        'dash': False,
        'note': 'stress logistique → impact financier/stratégique ; latency ~24h'
    },

    # ── Breadth + Refuge Flow (Quant Lab V2) ───────────────────────────
    'breadth_signal': {
        'color': '#38bdf8', 'width': 2.2,
        'wave_freq': 5,  'wave_amp': 3.0, 'wave_speed': 2.0,
        'dash': False,
        'note': 'divergence breadth → fragilité marché ; concentration mega-caps'
    },
    'refuge_signal': {
        'color': '#fbbf24', 'width': 2.5,
        'wave_freq': 7,  'wave_amp': 4.0, 'wave_speed': 3.0,
        'dash': False,
        'note': 'flux refuge (USD/Or/CHF) → aversion au risque ; flight-to-safety'
    },
    'concentration_signal': {
        'color': '#c084fc', 'width': 2.0,
        'wave_freq': 4,  'wave_amp': 2.5, 'wave_speed': 1.5,
        'dash': False,
        'note': 'concentration indices (HHI/Top-N) → fragilité structurelle ; single-stock risk'
    },

    # ── Types de liens implicites du graphe (mapping direct) ────────────
    'cross_domain': {
        'color': '#00ffaa', 'width': 2.0,
        'wave_freq': 6,  'wave_amp': 3.0, 'wave_speed': 2.5,
        'dash': False,
        'note': 'co-mouvement cross-domaine observé entre métriques OMEGA'
    },
    'event_finance': {
        'color': '#ff9f1c', 'width': 2.5,
        'wave_freq': 8,  'wave_amp': 4.0, 'wave_speed': 3.5,
        'dash': False,
        'note': 'choc géopolitique → sentiment marché (Fear & Greed) ; rapide'
    },
    'event_logistics': {
        'color': '#ff6b35', 'width': 2.2,
        'wave_freq': 5,  'wave_amp': 3.0, 'wave_speed': 2.0,
        'dash': False,
        'note': 'événement régional → stress logistique / flux stratégiques'
    },
    'media_event': {
        'color': '#8b6dff', 'width': 2.0,
        'wave_freq': 6,  'wave_amp': 3.5, 'wave_speed': 2.5,
        'dash': False,
        'note': 'couverture médiatique ↔ événement géopolitique'
    },
    'demand_media': {
        'color': '#4aa3ff', 'width': 1.8,
        'wave_freq': 4,  'wave_amp': 2.5, 'wave_speed': 1.8,
        'dash': False,
        'note': 'dissonance RSS/social → amplification narrative'
    },
    'energy_dependency': {
        'color': '#ff6b35', 'width': 2.2,
        'wave_freq': 5,  'wave_amp': 3.0, 'wave_speed': 2.0,
        'dash': False,
        'note': 'stress énergétique national → marchés / logistique'
    },

    # ── Boucle de rétroaction (cycle détecté dans le graphe) ─────────────
    'feedback_loop': {
        'color': '#ff00ff', 'width': 3.5,
        'wave_freq': 12, 'wave_amp': 6.0, 'wave_speed': 5.0,
        'dash': False,
        'note': 'boucle de rétroaction détectée — pulsation rapide, magenta'
    },
}
