"""
Lexique spécialisé pour la détection de conflits dans les articles RSS
Termes en français et anglais avec pondérations sémantiques
"""

CONFLICT_LEXICON = {
    # Catégorie: Violence armée et batailles
    'armed_conflict': {
        'weight': 1.0,
        'terms_fr': [
            'conflit armé', 'guerre', 'bataille', 'combat', 'affrontement', 'escarmouche',
            'offensive', 'contre-offensive', 'opération militaire', 'campagne militaire',
            'guerre civile', 'conflit interne', 'rébellion', 'insurrection', 'révolte',
            'lutte armée', 'hostilités', 'engagements militaires', 'frappes', 'raids',
            'assaut', 'attaque', 'assiéger', 'siège', 'percée', 'retraite', 'repli'
        ],
        'terms_en': [
            'armed conflict', 'war', 'battle', 'combat', 'clash', 'skirmish',
            'offensive', 'counter-offensive', 'military operation', 'military campaign',
            'civil war', 'internal conflict', 'rebellion', 'insurgency', 'revolt',
            'armed struggle', 'hostilities', 'military engagements', 'strikes', 'raids',
            'assault', 'attack', 'besiege', 'siege', 'breakthrough', 'retreat', 'withdrawal'
        ]
    },

    # Catégorie: Violences contre les civils
    'violence_against_civilians': {
        'weight': 0.9,
        'terms_fr': [
            'massacre', 'atrocité', 'crime de guerre', 'crime contre l\'humanité',
            'exécution sommaire', 'torture', 'détention arbitraire', 'disparition forcée',
            'violence sexuelle', 'viol collectif', 'mutilation', 'pillage', 'destruction',
            'bombardement de civils', 'frappe aérienne sur civils', 'artillerie sur zone habitée',
            'attaque contre hôpital', 'attaque contre école', 'attaque contre infrastructure civile',
            'déplacement forcé', 'nettoyage ethnique', 'génocide'
        ],
        'terms_en': [
            'massacre', 'atrocity', 'war crime', 'crime against humanity',
            'summary execution', 'torture', 'arbitrary detention', 'forced disappearance',
            'sexual violence', 'gang rape', 'mutilation', 'looting', 'destruction',
            'civilian bombing', 'airstrike on civilians', 'artillery on residential area',
            'attack on hospital', 'attack on school', 'attack on civilian infrastructure',
            'forced displacement', 'ethnic cleansing', 'genocide'
        ]
    },

    # Catégorie: Explosions et violence à distance
    'explosions_remote_violence': {
        'weight': 0.8,
        'terms_fr': [
            'explosion', 'bombe', 'engin explosif', 'IED', 'VBIED', 'attaque suicide',
            'attentat', 'attentat suicide', 'bombardement', 'frappe aérienne', 'drone',
            'missile', 'roquette', 'mortier', 'artillerie', 'tir de sniper',
            'tir de mortier', 'tir de roquette', 'tirs de missiles', 'frappe de drone',
            'bombardement aérien', 'bombardement naval', 'frappe chirurgicale'
        ],
        'terms_en': [
            'explosion', 'bomb', 'explosive device', 'IED', 'VBIED', 'suicide attack',
            'bombing', 'suicide bombing', 'airstrike', 'drone strike', 'drone',
            'missile', 'rocket', 'mortar', 'artillery', 'sniper fire',
            'mortar fire', 'rocket fire', 'missile strikes', 'drone strike',
            'air bombardment', 'naval bombardment', 'surgical strike'
        ]
    },

    # Catégorie: Terrorisme et extrémisme
    'terrorism_extremism': {
        'weight': 0.9,
        'terms_fr': [
            'terrorisme', 'terroriste', 'attaque terroriste', 'cellule terroriste',
            'réseau terroriste', 'organisation terroriste', 'djihadiste', 'salafiste',
            'extrémiste', 'radicalisation', 'recrutement terroriste', 'financement terroriste',
            'propagande terroriste', 'entraînement terroriste', 'camps d\'entraînement',
            'attaque au couteau', 'attaque à la voiture-bélier', 'prise d\'otages',
            'détournement d\'avion', 'attaque chimique', 'attaque biologique'
        ],
        'terms_en': [
            'terrorism', 'terrorist', 'terror attack', 'terror cell',
            'terror network', 'terrorist organization', 'jihadist', 'salafist',
            'extremist', 'radicalization', 'terror recruitment', 'terror financing',
            'terror propaganda', 'terror training', 'training camps',
            'knife attack', 'vehicle-ramming attack', 'hostage taking',
            'hijacking', 'chemical attack', 'biological attack'
        ]
    },

    # Catégorie: Armes et systèmes
    'weapons_systems': {
        'weight': 0.7,
        'terms_fr': [
            'char d\'assaut', 'blindé', 'véhicule blindé', 'hélicoptère de combat',
            'avion de chasse', 'bombardier', 'drone de combat', 'système de missile',
            'lance-roquettes', 'artillerie lourde', 'artillerie automotrice',
            'système de défense aérienne', 'DCA', 'missile sol-air', 'missile air-sol',
            'missile anti-char', 'missile balistique', 'missile de croisière',
            'arme chimique', 'arme biologique', 'arme nucléaire', 'ogive nucléaire',
            'sous-marin', 'navire de guerre', 'frégate', 'destroyer', 'porte-avions'
        ],
        'terms_en': [
            'tank', 'armored vehicle', 'armored personnel carrier', 'attack helicopter',
            'fighter jet', 'bomber', 'combat drone', 'missile system',
            'rocket launcher', 'heavy artillery', 'self-propelled artillery',
            'air defense system', 'AA gun', 'surface-to-air missile', 'air-to-surface missile',
            'anti-tank missile', 'ballistic missile', 'cruise missile',
            'chemical weapon', 'biological weapon', 'nuclear weapon', 'nuclear warhead',
            'submarine', 'warship', 'frigate', 'destroyer', 'aircraft carrier'
        ]
    },

    # Catégorie: Acteurs et groupes
    'actors_groups': {
        'weight': 0.6,
        'terms_fr': [
            'armée', 'forces armées', 'militaires', 'soldats', 'troupes',
            'rebelles', 'insurgés', 'milice', 'groupe armé', 'faction',
            'paramilitaire', 'mercenaires', 'contractors', 'gardes nationales',
            'gendarmerie', 'police militaire', 'forces spéciales', 'commandos',
            'OTAN', 'ONU', 'casques bleus', 'mission de paix', 'coalition',
            'alliance militaire', 'partenariat de défense'
        ],
        'terms_en': [
            'army', 'armed forces', 'military', 'soldiers', 'troops',
            'rebels', 'insurgents', 'militia', 'armed group', 'faction',
            'paramilitary', 'mercenaries', 'contractors', 'national guard',
            'gendarmerie', 'military police', 'special forces', 'commandos',
            'NATO', 'UN', 'peacekeepers', 'peace mission', 'coalition',
            'military alliance', 'defense partnership'
        ]
    },

    # Catégorie: Types de conflits
    'conflict_types': {
        'weight': 0.8,
        'terms_fr': [
            'conflit frontalier', 'conflit territorial', 'conflit maritime',
            'conflit religieux', 'conflit ethnique', 'conflit sectaire',
            'conflit interétatique', 'conflit intraétatique', 'conflit proxy',
            'guerre par procuration', 'guerre hybride', 'guerre asymétrique',
            'conflit de basse intensité', 'conflit de haute intensité',
            'crise politique', 'crise constitutionnelle', 'coup d\'État',
            'tentative de coup d\'État', 'instabilité politique', 'transition violente'
        ],
        'terms_en': [
            'border conflict', 'territorial conflict', 'maritime conflict',
            'religious conflict', 'ethnic conflict', 'sectarian conflict',
            'interstate conflict', 'intrastate conflict', 'proxy conflict',
            'proxy war', 'hybrid warfare', 'asymmetric warfare',
            'low-intensity conflict', 'high-intensity conflict',
            'political crisis', 'constitutional crisis', 'coup d\'état',
            'coup attempt', 'political instability', 'violent transition'
        ]
    },

    # Catégorie: Conséquences humanitaires
    'humanitarian_consequences': {
        'weight': 0.7,
        'terms_fr': [
            'victimes civiles', 'morts', 'blessés', 'disparus', 'réfugiés',
            'déplacés internes', 'crise humanitaire', 'catastrophe humanitaire',
            'besoins humanitaires', 'aide humanitaire', 'corridors humanitaires',
            'accès humanitaire', 'blocus humanitaire', 'siège humanitaire',
            'famine', 'malnutrition', 'épidémie', 'crise sanitaire',
            'infrastructures détruites', 'reconstruction', 'démineur', 'mines'
        ],
        'terms_en': [
            'civilian casualties', 'deaths', 'injured', 'missing', 'refugees',
            'internally displaced', 'humanitarian crisis', 'humanitarian disaster',
            'humanitarian needs', 'humanitarian aid', 'humanitarian corridors',
            'humanitarian access', 'humanitarian blockade', 'humanitarian siege',
            'famine', 'malnutrition', 'epidemic', 'health crisis',
            'destroyed infrastructure', 'reconstruction', 'deminer', 'mines'
        ]
    },

    # Catégorie: Diplomatie et résolution
    'diplomacy_resolution': {
        'weight': 0.5,
        'terms_fr': [
            'cessez-le-feu', 'trêve', 'accord de paix', 'négociations de paix',
            'médiation', 'bons offices', 'diplomatie', 'relations diplomatiques',
            'sanctions', 'embargo', 'pressions internationales', 'condamnation',
            'résolution ONU', 'Conseil de sécurité', 'Cour pénale internationale',
            'tribunal pénal', 'enquête pour crimes de guerre', 'justice transitionnelle',
            'réconciliation', 'désarmement', 'démobilisation', 'réintégration'
        ],
        'terms_en': [
            'ceasefire', 'truce', 'peace agreement', 'peace negotiations',
            'mediation', 'good offices', 'diplomacy', 'diplomatic relations',
            'sanctions', 'embargo', 'international pressure', 'condemnation',
            'UN resolution', 'Security Council', 'International Criminal Court',
            'criminal tribunal', 'war crimes investigation', 'transitional justice',
            'reconciliation', 'disarmament', 'demobilization', 'reintegration'
        ]
    }
}

# Fonctions utilitaires pour travailler avec le lexique
def get_all_terms(language='fr'):
    """
    Retourne tous les termes du lexique dans la langue spécifiée
    Args:
        language: 'fr' pour français, 'en' pour anglais
    Returns:
        Liste de termes uniques
    """
    terms = set()
    for category, data in CONFLICT_LEXICON.items():
        if language == 'fr':
            terms.update(data['terms_fr'])
        elif language == 'en':
            terms.update(data['en'])
    return list(terms)

def get_terms_by_category(category, language='fr'):
    """
    Retourne les termes d'une catégorie spécifique
    Args:
        category: Clé de catégorie (ex: 'armed_conflict')
        language: 'fr' ou 'en'
    Returns:
        Liste de termes
    """
    if category not in CONFLICT_LEXICON:
        return []

    if language == 'fr':
        return CONFLICT_LEXICON[category]['terms_fr']
    elif language == 'en':
        return CONFLICT_LEXICON[category]['terms_en']
    return []

def get_category_weight(category):
    """
    Retourne le poids sémantique d'une catégorie
    """
    return CONFLICT_LEXICON.get(category, {}).get('weight', 0.5)

def detect_conflict_keywords(text, language='fr', min_matches=2):
    """
    Détecte la présence de mots-clés de conflit dans un texte
    Args:
        text: Texte à analyser
        language: 'fr' ou 'en'
        min_matches: Nombre minimum de correspondances pour considérer comme positif
    Returns:
        Tuple (has_conflict, matched_terms, confidence_score)
    """
    text_lower = text.lower()
    matched_terms = []

    for category, data in CONFLICT_LEXICON.items():
        terms = data['terms_fr'] if language == 'fr' else data['terms_en']
        for term in terms:
            if term.lower() in text_lower:
                matched_terms.append({
                    'term': term,
                    'category': category,
                    'weight': data['weight']
                })

    if len(matched_terms) >= min_matches:
        # Calculer un score de confiance basé sur le nombre et poids des termes
        total_weight = sum(term['weight'] for term in matched_terms)
        avg_weight = total_weight / len(matched_terms) if matched_terms else 0
        confidence = min(1.0, len(matched_terms) * 0.2 + avg_weight * 0.3)

        # Catégories détectées
        categories = {term['category'] for term in matched_terms}

        return True, matched_terms, confidence, list(categories)

    return False, [], 0.0, []

# Export pour utilisation facile
__all__ = [
    'CONFLICT_LEXICON',
    'get_all_terms',
    'get_terms_by_category',
    'get_category_weight',
    'detect_conflict_keywords'
]