# Flask/archiviste_v4/core/translation_utils.py
"""
Utilitaires de traduction pour les mots-clés
Traduction simple français → anglais pour la recherche
Routage linguistique par source (P1)
"""

FRENCH_TO_ENGLISH_KEYWORDS = {
    # Mots-clés géopolitiques
    'politique': 'politics',
    'gouvernement': 'government',
    'élection': 'election',
    'président': 'president',
    'ministre': 'minister',
    'parlement': 'parliament',
    'assemblée': 'assembly',
    'sénat': 'senate',
    'coalition': 'coalition',
    'opposition': 'opposition',

    # International
    'international': 'international',
    'diplomatie': 'diplomacy',
    'traité': 'treaty',
    'accord': 'agreement',
    'sommet': 'summit',
    'ambassade': 'embassy',
    'consul': 'consul',
    'relations': 'relations',
    'bilatéral': 'bilateral',
    'multilatéral': 'multilateral',

    # Conflit
    'guerre': 'war',
    'conflit': 'conflict',
    'crise': 'crisis',
    'tension': 'tension',
    'sanction': 'sanction',
    'embargo': 'embargo',
    'armée': 'army',
    'militaire': 'military',
    'défense': 'defense',
    'sécurité': 'security',

    # Économie
    'économie': 'economy',
    'commerce': 'trade',
    'exportation': 'export',
    'importation': 'import',
    'tarif': 'tariff',
    'douane': 'customs',
    'investissement': 'investment',
    'marché': 'market',
    'finance': 'finance',
    'monnaie': 'currency',

    # Géographie
    'pays': 'country',
    'nation': 'nation',
    'état': 'state',
    'frontière': 'border',
    'territoire': 'territory',
    'région': 'region',
    'zone': 'zone',
    'continent': 'continent',
    'alliance': 'alliance',
    'bloc': 'bloc',

    # Thèmes spécifiques
    'récession': 'recession',
    'inflation': 'inflation',
    'chômage': 'unemployment',
    'dette': 'debt',
    'budget': 'budget',
    'taxe': 'tax',
    'impôt': 'tax',
    'dépense': 'spending',

    # Énergie
    'pétrole': 'oil',
    'énergie': 'energy',
    'pétrolier': 'oil',
    'gaz': 'gas',
    'charbon': 'coal',
    'nucléaire': 'nuclear',
    'renouvelable': 'renewable',
    'climat': 'climate',
    'environnement': 'environment',

    # Fin Guerre Froide
    'communisme': 'communism',
    'capitalisme': 'capitalism',
    'démocratie': 'democracy',
    'dictature': 'dictatorship',
    'révolution': 'revolution',
    'chute': 'fall',
    'mur': 'wall',
    'berlin': 'berlin',
    'urss': 'ussr',
    'soviétique': 'soviet',

    # Mondialisation
    'mondialisation': 'globalization',
    'internet': 'internet',
    'technologie': 'technology',
    'digital': 'digital',
    'entreprise': 'company',
    'multinationale': 'multinational',
    'libre-échange': 'free trade',

    # Terrorisme
    'terrorisme': 'terrorism',
    'attentat': 'attack',
    'islamique': 'islamic',
    'radical': 'radical',
    'djihad': 'jihad',
    'al-qaïda': 'al-qaeda',
    'taliban': 'taliban',

    # Politique française
    'française': 'french',
    'français': 'french',
    'france': 'france',
    'république': 'republic',
    'réforme': 'reform',
    'loi': 'law',
    'constitution': 'constitution',
    'mandat': 'mandate',
    'quinquennat': 'five-year term',
    'cohabitation': 'cohabitation',

    # Réseaux sociaux
    'réseau social': 'social network',
    'numérique': 'digital',
    'donnée': 'data',
    'privacité': 'privacy',
    'information': 'information',
    'fake news': 'fake news'
}

# Sources qui préfèrent le français
FRENCH_SOURCES = {'europeana_newspapers', 'google_custom_search'}

# Sources qui préfèrent l'anglais
ENGLISH_SOURCES = {'gdelt_events', 'chronicling_america', 'wikidata_events', 'dbpedia_events', 'wayback_machine'}


def translate_keywords(keywords_fr):
    """
    Traduit les mots-clés et retourne un dict {fr: [...], en: [...]}
    Les noms propres (majuscule) sont gardés tels quels dans les deux listes.
    """
    keywords_en = []
    keywords_fr_clean = []

    for keyword in keywords_fr:
        keyword_stripped = keyword.strip()
        keyword_lower = keyword_stripped.lower()

        # Garder le mot FR original
        keywords_fr_clean.append(keyword_stripped)

        # Noms propres (commence par majuscule) → garder tel quel en EN aussi
        if keyword_stripped and keyword_stripped[0].isupper():
            keywords_en.append(keyword_stripped)
            continue

        # Traduire si possible
        if keyword_lower in FRENCH_TO_ENGLISH_KEYWORDS:
            keywords_en.append(FRENCH_TO_ENGLISH_KEYWORDS[keyword_lower])
        else:
            # Mot non traduit → garder tel quel
            keywords_en.append(keyword_stripped)

    # Dédupliquer en préservant l'ordre
    return {
        'fr': list(dict.fromkeys(keywords_fr_clean)),
        'en': list(dict.fromkeys(keywords_en))
    }


def get_keywords_for_source(translated_keywords, source_name):
    """
    Retourne la liste de mots-clés adaptée à une source donnée.
    - Sources FR → mots-clés français
    - Sources EN → mots-clés anglais
    - Source inconnue → mots-clés anglais (défaut international)
    """
    if isinstance(translated_keywords, list):
        # Fallback : si on reçoit une liste plate (ancien format)
        return translated_keywords

    if source_name in FRENCH_SOURCES:
        return translated_keywords.get('fr', translated_keywords.get('en', []))
    else:
        return translated_keywords.get('en', translated_keywords.get('fr', []))
