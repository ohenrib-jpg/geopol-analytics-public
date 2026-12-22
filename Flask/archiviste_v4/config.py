"""
Configuration pour Archiviste v4.0
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ============================================================
# SOURCES D'ARCHIVES
# ============================================================

# Activation des sources
GOOGLE_CUSTOM_SEARCH_ENABLED = os.getenv('GOOGLE_CUSTOM_SEARCH_ENABLED', 'true').lower() == 'true'
CHRONICLING_AMERICA_ENABLED = os.getenv('CHRONICLING_AMERICA_ENABLED', 'true').lower() == 'true'
EUROPEANA_NEWSPAPERS_ENABLED = os.getenv('EUROPEANA_NEWSPAPERS_ENABLED', 'true').lower() == 'true'
WAYBACK_MACHINE_ENABLED = os.getenv('WAYBACK_MACHINE_ENABLED', 'true').lower() == 'true'
WIKIDATA_EVENTS_ENABLED = os.getenv('WIKIDATA_EVENTS_ENABLED', 'true').lower() == 'true'
GDELT_ENABLED = os.getenv('GDELT_ENABLED', 'true').lower() == 'true'
DBPEDIA_EVENTS_ENABLED = os.getenv('DBPEDIA_EVENTS_ENABLED', 'true').lower() == 'true'
ENERGY_HISTORY_ENABLED = os.getenv('ENERGY_HISTORY_ENABLED', 'true').lower() == 'true'

# Clés API
GOOGLE_CUSTOM_SEARCH_API_KEY = os.getenv('GOOGLE_CUSTOM_SEARCH_API_KEY', None)
GOOGLE_CUSTOM_SEARCH_CX = os.getenv('GOOGLE_CUSTOM_SEARCH_CX', None)
EUROPEANA_API_KEY = os.getenv('EUROPEANA_API_KEY', None)

# Configuration des sources
#   coverage        : années que la source peut servir (None : sans borne) ; une source
#                     n'est interrogée que si sa couverture recoupe la période, et
#                     seulement sur la partie commune
#   year_is_subject : l'année d'un résultat est celle de son sujet (presse du temps,
#                     événement daté, série de données) ; sinon c'est une date de
#                     publication (travaux sur la période, publiés après) : pas de filtre
#   timeout         : délai propre à la source (secondes)
SOURCE_TIMEOUT = 12
SOURCES_CONFIG = {
    'google_custom_search': {
        'year_is_subject': False,
        'enabled': GOOGLE_CUSTOM_SEARCH_ENABLED,
        'reliability': 0.95,
        'priority': 1,
        # Pages web : la date de publication n'est pas celle du sujet (pas de borne)
        'coverage': (None, None),
        'requires_api_key': True
    },
    'wayback_machine': {
        'year_is_subject': True,
        'enabled': WAYBACK_MACHINE_ENABLED,
        'reliability': 0.92,
        'priority': 2,
        'coverage': (1450, None),  # documents de l'Internet Archive, datés de leur publication
        'requires_api_key': False
    },
    'chronicling_america': {
        'year_is_subject': True,
        'enabled': CHRONICLING_AMERICA_ENABLED,
        'reliability': 0.90,
        'priority': 3,
        'coverage': (1770, 1963),  # presse américaine numérisée
    },
    'europeana_newspapers': {
        'year_is_subject': True,
        'enabled': EUROPEANA_NEWSPAPERS_ENABLED,
        'reliability': 0.85,
        'priority': 4,
        'coverage': (1600, None),  # presse européenne numérisée, dès le XVIIe siècle
    },
    'wikidata_events': {
        'year_is_subject': True,
        'timeout': 25,  # secondes (defaut : SOURCE_TIMEOUT)
        'enabled': WIKIDATA_EVENTS_ENABLED,
        'reliability': 0.88,
        'priority': 5,
        'coverage': (None, None),  # événements datés de leur propre date
        'requires_api_key': False
    },
    'dbpedia_events': {
        'year_is_subject': True,
        'timeout': 25,  # secondes (defaut : SOURCE_TIMEOUT)
        'enabled': DBPEDIA_EVENTS_ENABLED,
        'reliability': 0.80,
        'priority': 6,
        'coverage': (None, None),  # événements datés de leur propre date
        'requires_api_key': False
    },
    'energy_history_owid': {
        'year_is_subject': True,
        'enabled': ENERGY_HISTORY_ENABLED,
        'reliability': 0.95,
        'priority': 7,
        'coverage': (1900, None),  # séries OWID de l'énergie
        'requires_api_key': False
    },
    'nber': {
        'year_is_subject': False,
        'enabled': os.getenv('NBER_ENABLED', 'true').lower() == 'true',
        'reliability': 0.93,
        'priority': 8,
        'coverage': (1973, None),  # documents de travail NBER
        'requires_api_key': False
    },
    'imf_elibrary': {
        'year_is_subject': False,
        'enabled': os.getenv('IMF_ELIBRARY_ENABLED', 'true').lower() == 'true',
        'reliability': 0.95,
        'priority': 9,
        'coverage': (1984, None),  # publications du FMI
        'requires_api_key': False
    },
    'herodote': {
        'year_is_subject': False,
        'timeout': 20,  # secondes (defaut : SOURCE_TIMEOUT)
        'enabled': os.getenv('HERODOTE_ENABLED', 'true').lower() == 'true',
        'reliability': 0.88,
        'priority': 7,
        'coverage': (-3000, None),  # de l'Antiquité à nos jours
        'requires_api_key': False
    },
    'persee': {
        'year_is_subject': False,
        'timeout': 20,  # secondes (defaut : SOURCE_TIMEOUT)
        'enabled': os.getenv('PERSEE_ENABLED', 'true').lower() == 'true',
        'reliability': 0.92,
        'priority': 10,
        # Articles savants publiés depuis 1880 sur toutes les époques
        'coverage': (None, None),
        'requires_api_key': False
    }
}

# ============================================================
# TIMEOUTS ET RATE LIMITING
# ============================================================

REQUEST_TIMEOUT = 30  # secondes
RATE_LIMIT_PER_SECOND = 1  # requêtes par seconde
MAX_RETRIES = 3
RETRY_BACKOFF_FACTOR = 2  # Multiplicateur pour backoff exponentiel

# ============================================================
# CACHE ET MÉMOIRE
# ============================================================

CACHE_TTL = 3600  # 1 heure en secondes
CACHE_MAX_SIZE = 1000  # Taille maximale du cache
MEMORY_CLEANUP_DAYS = 90  # Nettoyer mémoires > 90 jours
MAX_MEMORY_SIZE = 10000  # Nombre max de mémoires stockées
ENHANCEMENT_THRESHOLD = 3  # Nombre d'utilisations avant amélioration

# ============================================================
# ROBERTA SENTIMENT ANALYSIS
# ============================================================

ROBERTA_MODEL = 'cardiffnlp/twitter-roberta-base-sentiment-latest'
ROBERTA_BATCH_SIZE = 8
ROBERTA_MAX_LENGTH = 512
ROBERTA_DEVICE = 'cpu'  # Sera automatiquement changé en 'cuda' si disponible

# ============================================================
# RECHERCHE ET SÉLECTION
# ============================================================

DEFAULT_MAX_RESULTS = 80
STRATEGIC_SELECTION_SIZE = 60  # Plus de résultats retenus pour meilleure couverture
RELEVANCE_THRESHOLD = 0.30  # Seuil abaissé — le ranking fait le tri ensuite

# Seuil minimum de mots-clés trouvés dans titre+description pour valider un résultat
MIN_KEYWORDS_FOUND = 1  # 1 suffit — le score de pertinence différencie les bons résultats

# Diversification
MAX_ARTICLES_PER_SOURCE = 8
MAX_ARTICLES_PER_DECADE = 12

# ============================================================
# TIERS DE SOURCES
# ============================================================
# Tier 1 = presse archivée primaire (journaux numérisés)
# Tier 2 = agrégateurs de presse (crawl automatique d'articles)
# Tier 3 = bases de connaissances encyclopédiques (pas de presse)

SOURCE_TIERS = {
    'chronicling_america':  {'tier': 1, 'score': 1.00, 'label': 'Presse primaire'},
    'europeana_newspapers': {'tier': 1, 'score': 1.00, 'label': 'Presse primaire'},
    'wayback_machine':      {'tier': 2, 'score': 0.75, 'label': 'Archive web presse'},
    'google_custom_search': {'tier': 2, 'score': 0.65, 'label': 'Recherche web'},
    'wikidata_events':      {'tier': 3, 'score': 0.45, 'label': 'Base de connaissances'},
    'dbpedia_events':       {'tier': 3, 'score': 0.40, 'label': 'Base de connaissances'},
    'energy_history_owid':  {'tier': 1, 'score': 0.90, 'label': 'Donnees structurees'},
    'nber':                 {'tier': 1, 'score': 0.93, 'label': 'Recherche economique academique'},
    'imf_elibrary':         {'tier': 1, 'score': 0.95, 'label': 'Publications FMI'},
    'herodote':             {'tier': 1, 'score': 0.88, 'label': 'Histoire macro-cliodynamique'},
    'persee':               {'tier': 1, 'score': 0.92, 'label': 'Recherche academique francaise'},
}

# Collections Internet Archive considérées comme presse
PRESS_COLLECTIONS_WHITELIST = [
    'newspapers', 'americana', 'periodicals', 'newspaper',
    'legaljournal', 'magazine', 'bulletin', 'gazette', 'herald', 'pub_'
]

# Domaines à bloquer (résumés films, livres, divertissement)
BLOCKED_DOMAINS = [
    'imdb.com', 'goodreads.com', 'amazon.com', 'netflix.com',
    'spotify.com', 'youtube.com', 'allocine.fr', 'senscritique.com',
    'babelio.com', 'filmaffinity.com', 'rottentomatoes.com',
]

# ============================================================
# PÉRIODES HISTORIQUES
# ============================================================

# Cycles séculaires de Peter Turchin et cycle dynastique chinois (voir periods.py) ;
# les anciennes périodes par décennies restent reconnues (periods.resolve_period)
from .periods import PERIODS as HISTORICAL_PERIODS  # noqa: E402

# ============================================================
# JOURNAUX PRIORITAIRES (pour Google News Archive)
# ============================================================

PRIORITY_FRENCH_NEWSPAPERS = [
    'Le Monde',
    'Le Figaro',
    'Libération',
    'Ouest-France',
    'La Croix',
    'Sud Ouest',
    'Le Parisien',
    'L\'Humanité',
    'Le Télégramme',
    'La Voix du Nord',
    'La Dépêche du Midi',
    'France-Soir'
]

PRIORITY_INTL_NEWSPAPERS = [
    'The New York Times',
    'The Guardian',
    'The Washington Post',
    'The Times',
    'Frankfurter Allgemeine',
    'Corriere della Sera',
    'El País'
]

# ============================================================
# ÉTATS PRIORITAIRES (pour Chronicling America)
# ============================================================

PRIORITY_US_STATES = [
    'New York',
    'Washington DC',
    'California',
    'Massachusetts',
    'Illinois',
    'Pennsylvania',
    'Virginia',
    'Florida'
]

# ============================================================
# PAYS PRIORITAIRES (pour Europeana Newspapers)
# ============================================================

PRIORITY_EUROPEAN_COUNTRIES = [
    'France',
    'Germany',
    'UK',
    'Italy',
    'Spain',
    'Belgium',
    'Netherlands',
    'Poland',
    'Austria',
    'Portugal'
]

# ============================================================
# MOTS-CLÉS GÉOPOLITIQUES (pour scoring de pertinence)
# ============================================================

GEOPOLITICAL_KEYWORDS = [
    # Politique
    'politique', 'gouvernement', 'élection', 'président', 'ministre',
    'parlement', 'assemblée', 'sénat', 'coalition', 'opposition',

    # International
    'international', 'diplomatie', 'traité', 'accord', 'sommet',
    'ambassade', 'consul', 'relations', 'bilatéral', 'multilatéral',

    # Conflit
    'guerre', 'conflit', 'crise', 'tension', 'sanction',
    'embargo', 'armée', 'militaire', 'défense', 'sécurité',

    # Économie
    'économie', 'commerce', 'exportation', 'importation', 'tarif',
    'douane', 'investissement', 'marché', 'finance', 'monnaie',

    # Géographie
    'pays', 'nation', 'état', 'frontière', 'territoire',
    'région', 'zone', 'continent', 'alliance', 'bloc'
]

# ============================================================
# BASE DE DONNÉES
# ============================================================

DB_PATH = os.getenv('ARCHIVISTE_DB_PATH', 'instance/archiviste_v4.db')
DB_CONNECTION_TIMEOUT = 30  # secondes

# ============================================================
# LOGGING
# ============================================================

LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
LOG_DATE_FORMAT = '%Y-%m-%d %H:%M:%S'

# ============================================================
# EXPORTS ET ALIASES POUR RÉTROCOMPATIBILITÉ
# ============================================================

# Configuration globale pour l'intégration
ARCHIVISTE_CONFIG = {
    'sources': SOURCES_CONFIG,
    'cache_ttl': CACHE_TTL,
    'cache_max_size': CACHE_MAX_SIZE,
    'memory_cleanup_days': MEMORY_CLEANUP_DAYS,
    'max_results': DEFAULT_MAX_RESULTS,
    'relevance_threshold': RELEVANCE_THRESHOLD
}

# Alias pour les périodes
PERIODS = HISTORICAL_PERIODS

# ============================================================
# VALIDATION
# ============================================================

def validate_config():
    """Valide la configuration et affiche les avertissements"""
    warnings = []

    # Vérifier les sources actives
    active_sources = [name for name, config in SOURCES_CONFIG.items() if config['enabled']]
    if not active_sources:
        warnings.append("[WARN] Aucune source d'archives n'est activée !")

    # Vérifier Europeana API Key
    if EUROPEANA_NEWSPAPERS_ENABLED and not EUROPEANA_API_KEY:
        warnings.append("[WARN] EUROPEANA_API_KEY manquante - source Europeana désactivée")

    # Vérifier les périodes
    if not HISTORICAL_PERIODS:
        warnings.append("[WARN] Aucune période historique définie !")

    return warnings


if __name__ == '__main__':
    # Test de configuration
    warnings = validate_config()

    print("=" * 70)
    print("CONFIGURATION ARCHIVISTE V4.0")
    print("=" * 70)

    print(f"\n📚 Sources actives:")
    for name, config in SOURCES_CONFIG.items():
        status = "[OK]" if config['enabled'] else "[ERROR]"
        print(f"  {status} {name} (fiabilité: {config['reliability']*100}%)")

    print(f"\n[CALENDAR] Périodes historiques: {len(HISTORICAL_PERIODS)}")
    for key, period in HISTORICAL_PERIODS.items():
        print(f"  - {key}: {period['name']}")

    print(f"\n[BRAIN] Mémoire:")
    print(f"  - TTL cache: {CACHE_TTL}s")
    print(f"  - Nettoyage: {MEMORY_CLEANUP_DAYS} jours")
    print(f"  - Taille max: {MAX_MEMORY_SIZE} mémoires")

    print(f"\n[SENTIMENT] RoBERTa:")
    print(f"  - Modèle: {ROBERTA_MODEL}")
    print(f"  - Batch size: {ROBERTA_BATCH_SIZE}")
    print(f"  - Device: {ROBERTA_DEVICE}")

    if warnings:
        print(f"\n[WARN] Avertissements:")
        for warning in warnings:
            print(f"  {warning}")
    else:
        print(f"\n[OK] Configuration valide")

    print("=" * 70)
