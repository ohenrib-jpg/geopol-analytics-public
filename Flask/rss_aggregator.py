# Flask/rss_aggregator.py
"""
RSS Aggregator - Think tanks, médias, et flux géopolitiques
Pas d'authentification - 100% portable et stable
"""

import feedparser
import logging
import requests
import sys
import io
from datetime import datetime
from typing import List, Dict, Any, Optional
from urllib.parse import quote_plus
try:
    from article_dates import resolve_pub_date
except ImportError:           # lancé comme paquet
    from Flask.article_dates import resolve_pub_date

# Fix Windows console encoding for Unicode characters
# Note: We set error handlers instead of rewrapping to avoid I/O conflicts
if sys.platform == 'win32':
    try:
        sys.stdout.errors = 'replace'
        sys.stderr.errors = 'replace'
    except Exception:
        pass

logger = logging.getLogger(__name__)


class RSSAggregator:
    """
    Agrégateur de flux RSS géopolitiques
    """

    # Catalogue de feeds RSS géopolitiques — ~200 flux
    # Distribution: ~110 FR / ~90 EN | thinktank / media / social / institution / data
    FEEDS_CATALOG = {

        # ====================================================================
        # THINK TANKS & INSTITUTIONS INTERNATIONALES
        # ====================================================================
        'cfr': {
            'name': 'Council on Foreign Relations',
            'url': 'https://www.cfr.org/rss-feeds',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'carnegie': {
            'name': 'Carnegie Endowment',
            'url': 'https://carnegieendowment.org/feed',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'rand': {
            'name': 'RAND Corporation',
            'url': 'https://www.rand.org/pubs.rss',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'chatham': {
            'name': 'Chatham House',
            'url': 'https://www.chathamhouse.org/rss.xml',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'csis': {
            'name': 'Center for Strategic Studies',
            'url': 'https://www.csis.org/analysis/feed',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'brookings': {
            'name': 'Brookings Institution',
            'url': 'https://www.brookings.edu/feed/',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'atlantic_council': {
            'name': 'Atlantic Council',
            'url': 'https://www.atlanticcouncil.org/feed/',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'wilson_center': {
            'name': 'Wilson Center',
            'url': 'https://www.wilsoncenter.org/rss.xml',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'ecfr': {
            'name': 'European Council on Foreign Relations',
            'url': 'https://ecfr.eu/feed/',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'crisisgroup': {
            'name': 'International Crisis Group',
            'url': 'https://www.crisisgroup.org/rss',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'sipri': {
            'name': 'SIPRI - Peace and Security',
            'url': 'https://www.sipri.org/rss.xml',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'iiss': {
            'name': 'IISS - Global Conflict Monitor',
            'url': 'https://www.iiss.org/rss',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'understandingwar': {
            'name': 'Institute for the Study of War',
            'url': 'https://www.understandingwar.org/rss.xml',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },
        'smallarmssurvey': {
            'name': 'Small Arms Survey',
            'url': 'https://www.smallarmssurvey.org/rss.xml',
            'category': 'thinktank', 'quality': 'high', 'language': 'en'
        },

        # Think tanks FR
        'iris_france': {
            'name': 'IRIS France',
            'url': 'https://www.iris-france.org/feed/',
            'category': 'thinktank', 'quality': 'high', 'language': 'fr'
        },
        'ifri': {
            'name': 'IFRI',
            'url': 'https://www.ifri.org/fr/rss.xml',
            'category': 'thinktank', 'quality': 'high', 'language': 'fr'
        },
        'frs': {
            'name': 'Fondation pour la Recherche Stratégique',
            'url': 'https://www.frstrategie.org/feed',
            'category': 'thinktank', 'quality': 'high', 'language': 'fr'
        },
        'institut_montaigne': {
            'name': 'Institut Montaigne',
            'url': 'https://www.institutmontaigne.org/feed',
            'category': 'thinktank', 'quality': 'high', 'language': 'fr'
        },

        # Institutions internationales
        'unocha': {
            'name': 'UN OCHA Crises',
            'url': 'https://www.unocha.org/rss.xml',
            'category': 'institution', 'quality': 'high', 'language': 'en'
        },
        'relief_web': {
            'name': 'ReliefWeb - Crises Humanitaires',
            'url': 'https://reliefweb.int/updates/rss.xml',
            'category': 'institution', 'quality': 'high', 'language': 'en'
        },
        'who_news': {
            'name': 'WHO - Disease Outbreaks',
            'url': 'https://www.who.int/feeds/entity/don/en/rss.xml',
            'category': 'institution', 'quality': 'high', 'language': 'en'
        },
        'acled_rss': {
            'name': 'ACLED Conflict Data',
            'url': 'https://acleddata.com/feed/',
            'category': 'data', 'quality': 'high', 'language': 'en'
        },

        # Sources gouvernementales russes (posture diplomatique)
        'mid_ru': {
            'name': 'MID Russie - Ministère Affaires Étrangères',
            'url': 'https://mid.ru/ru/rss.php',
            'category': 'institution', 'quality': 'high', 'language': 'ru'
        },
        'tass_world': {
            'name': 'TASS - Agence officielle russe (World)',
            'url': 'https://tass.com/rss/v2.xml',
            'category': 'institution', 'quality': 'high', 'language': 'en'
        },
        'kremlin_events': {
            'name': 'Kremlin - Événements présidentiels',
            'url': 'http://kremlin.ru/events/all/feed',
            'category': 'institution', 'quality': 'high', 'language': 'ru'
        },

        # ====================================================================
        # MÉDIAS SPÉCIALISÉS GÉOPOLITIQUE / DÉFENSE (EN)
        # ====================================================================
        'foreignpolicy': {
            'name': 'Foreign Policy',
            'url': 'https://foreignpolicy.com/feed/',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'warontherocks': {
            'name': 'War on the Rocks',
            'url': 'https://warontherocks.com/feed/',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'theintercept': {
            'name': 'The Intercept',
            'url': 'https://theintercept.com/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'en'
        },
        'diplomat': {
            'name': 'The Diplomat',
            'url': 'https://thediplomat.com/feed/',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'defense_one': {
            'name': 'Defense One',
            'url': 'https://www.defenseone.com/rss/',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'warisboring': {
            'name': 'War Is Boring',
            'url': 'https://warisboring.com/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'en'
        },
        'monde_diplo': {
            'name': 'Le Monde Diplomatique',
            'url': 'https://www.monde-diplomatique.fr/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },

        # ====================================================================
        # MÉDIAS INTERNATIONAUX ANGLOPHONES
        # ====================================================================
        'reuters_world': {
            'name': 'Reuters - World (via Google News)',
            'url': 'https://news.google.com/rss/search?q=when:24h+allinurl:reuters.com&ceid=US:en&hl=en-US&gl=US',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'bbc_world': {
            'name': 'BBC News - World',
            'url': 'https://feeds.bbci.co.uk/news/world/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'bbc_europe': {
            'name': 'BBC News - Europe',
            'url': 'https://feeds.bbci.co.uk/news/world/europe/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'bbc_middle_east': {
            'name': 'BBC News - Middle East',
            'url': 'https://feeds.bbci.co.uk/news/world/middle_east/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'bbc_asia': {
            'name': 'BBC News - Asia',
            'url': 'https://feeds.bbci.co.uk/news/world/asia/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'bbc_africa': {
            'name': 'BBC News - Africa',
            'url': 'https://feeds.bbci.co.uk/news/world/africa/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'bbc_afrique': {
            'name': 'BBC Afrique',
            'url': 'https://feeds.bbci.co.uk/afrique/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'guardian_world': {
            'name': 'The Guardian - World',
            'url': 'https://www.theguardian.com/world/rss',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'guardian_middle_east': {
            'name': 'The Guardian - Middle East',
            'url': 'https://www.theguardian.com/world/middleeast/rss',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'guardian_africa': {
            'name': 'The Guardian - Africa',
            'url': 'https://www.theguardian.com/world/africa/rss',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'aljazeera': {
            'name': 'Al Jazeera English',
            'url': 'https://www.aljazeera.com/xml/rss/all.xml',
            'category': 'media', 'quality': 'medium', 'language': 'en'
        },
        'france24_en': {
            'name': 'France 24 English',
            'url': 'https://www.france24.com/en/rss',
            'category': 'media', 'quality': 'medium', 'language': 'en'
        },

        # ====================================================================
        # MÉDIAS RÉGIONAUX ANGLOPHONES (Asie, Moyen-Orient, Afrique)
        # ====================================================================
        'al_monitor': {
            'name': 'Al-Monitor - Middle East',
            'url': 'https://www.al-monitor.com/rss',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'middle_east_eye': {
            'name': 'Middle East Eye',
            'url': 'https://www.middleeasteye.net/rss',
            'category': 'media', 'quality': 'medium', 'language': 'en'
        },
        'scmp': {
            'name': 'South China Morning Post',
            'url': 'https://www.scmp.com/rss/91/feed',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'nikkei_asia': {
            'name': 'Nikkei Asia',
            'url': 'https://asia.nikkei.com/rss',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },

        # ====================================================================
        # LE MONDE (FR) — rubriques géopolitiques
        # ====================================================================
        'lemonde_international': {
            'name': 'Le Monde - International',
            'url': 'https://www.lemonde.fr/international/rss_full.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lemonde_europe': {
            'name': 'Le Monde - Europe',
            'url': 'https://www.lemonde.fr/europe/rss_full.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lemonde_moyen_orient': {
            'name': 'Le Monde - Moyen-Orient',
            'url': 'https://www.lemonde.fr/moyen-orient/rss_full.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lemonde_afrique': {
            'name': 'Le Monde - Afrique',
            'url': 'https://www.lemonde.fr/afrique/rss_full.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lemonde_ameriques': {
            'name': 'Le Monde - Amériques',
            'url': 'https://www.lemonde.fr/ameriques/rss_full.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lemonde_asie': {
            'name': 'Le Monde - Asie-Pacifique',
            'url': 'https://www.lemonde.fr/asie-pacifique/rss_full.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lemonde_idees': {
            'name': 'Le Monde - Idées',
            'url': 'https://www.lemonde.fr/idees/rss_full.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lemonde_economie': {
            'name': 'Le Monde - Économie',
            'url': 'https://www.lemonde.fr/economie/rss_full.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },

        # ====================================================================
        # FRANCE 24 (FR) — rubriques
        # ====================================================================
        'france24_fr': {
            'name': 'France 24 FR',
            'url': 'https://www.france24.com/fr/rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'france24_afrique': {
            'name': 'France 24 - Afrique',
            'url': 'https://www.france24.com/fr/afrique/rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'france24_moyen_orient': {
            'name': 'France 24 - Moyen-Orient',
            'url': 'https://www.france24.com/fr/moyen-orient/rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'france24_europe': {
            'name': 'France 24 - Europe',
            'url': 'https://www.france24.com/fr/europe/rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'france24_ameriques': {
            'name': 'France 24 - Amériques',
            'url': 'https://www.france24.com/fr/ameriques/rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'france24_asie': {
            'name': 'France 24 - Asie-Pacifique',
            'url': 'https://www.france24.com/fr/asie-pacifique/rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # RFI (FR) — rubriques
        # ====================================================================
        'rfi_monde': {
            'name': 'RFI - Monde',
            'url': 'https://www.rfi.fr/fr/monde/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'rfi_afrique': {
            'name': 'RFI - Afrique',
            'url': 'https://www.rfi.fr/fr/afrique/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'rfi_moyen_orient': {
            'name': 'RFI - Moyen-Orient',
            'url': 'https://www.rfi.fr/fr/moyen-orient/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'rfi_ameriques': {
            'name': 'RFI - Amériques',
            'url': 'https://www.rfi.fr/fr/ameriques/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'rfi_asie': {
            'name': 'RFI - Asie-Pacifique',
            'url': 'https://www.rfi.fr/fr/asie-pacifique/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'rfi_economie': {
            'name': 'RFI - Économie',
            'url': 'https://www.rfi.fr/fr/economie/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },

        # ====================================================================
        # COURRIER INTERNATIONAL (FR) — rubriques
        # ====================================================================
        'courrier_intl_europe': {
            'name': 'Courrier International - Europe',
            'url': 'https://www.courrierinternational.com/feed/rubrique/europe/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'courrier_intl_moyen_orient': {
            'name': 'Courrier International - Moyen-Orient',
            'url': 'https://www.courrierinternational.com/feed/rubrique/moyen-orient/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'courrier_intl_asie': {
            'name': 'Courrier International - Asie',
            'url': 'https://www.courrierinternational.com/feed/rubrique/asie/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'courrier_intl_ameriques': {
            'name': 'Courrier International - Amériques',
            'url': 'https://www.courrierinternational.com/feed/rubrique/ameriques/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'courrier_intl_afrique': {
            'name': 'Courrier International - Afrique',
            'url': 'https://www.courrierinternational.com/feed/rubrique/afrique/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'courrier_intl_etats_unis': {
            'name': 'Courrier International - États-Unis',
            'url': 'https://www.courrierinternational.com/feed/rubrique/etats-unis/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'courrier_intl_russie': {
            'name': 'Courrier International - Russie',
            'url': 'https://www.courrierinternational.com/feed/rubrique/russie/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },

        # ====================================================================
        # AUTRES MÉDIAS FRANÇAIS GÉNÉRALISTES
        # ====================================================================
        'lefigaro_international': {
            'name': 'Le Figaro - International',
            'url': 'https://www.lefigaro.fr/rss/figaro_international.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lefigaro_flash': {
            'name': 'Le Figaro - Flash Actu',
            'url': 'https://www.lefigaro.fr/rss/figaro_flash-actu.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'liberation_international': {
            'name': 'Libération - International',
            'url': 'https://www.liberation.fr/arc/outboundfeeds/rss/category/international/?outputType=xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'mediapart': {
            'name': 'Mediapart',
            'url': 'https://www.mediapart.fr/articles/feed',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lepoint_monde': {
            'name': 'Le Point - Monde',
            'url': 'https://www.lepoint.fr/monde/rss.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'lepoint_afrique': {
            'name': 'Le Point - Afrique',
            'url': 'https://www.lepoint.fr/afrique/rss.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'lepoint_debats': {
            'name': 'Le Point - Débats',
            'url': 'https://www.lepoint.fr/debats/rss.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'lexpress_monde': {
            'name': "L'Express - Monde",
            'url': 'https://www.lexpress.fr/arc/outboundfeeds/rss/monde.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'lexpress_idees': {
            'name': "L'Express - Idées et Débats",
            'url': 'https://www.lexpress.fr/arc/outboundfeeds/rss/idees-et-debats.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'nouvelobs_monde': {
            'name': "L'Obs - Monde",
            'url': 'https://www.nouvelobs.com/monde/rss.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'nouvelobs_moyen_orient': {
            'name': "L'Obs - Moyen-Orient",
            'url': 'https://www.nouvelobs.com/moyen-orient/rss.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # FRANCEINFO (FR) — rubriques géographiques
        # ====================================================================
        'franceinfo_monde': {
            'name': 'Franceinfo - Monde',
            'url': 'https://www.franceinfo.fr/monde.rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'franceinfo_afrique': {
            'name': 'Franceinfo - Afrique',
            'url': 'https://www.franceinfo.fr/monde/afrique.rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'franceinfo_europe': {
            'name': 'Franceinfo - Europe',
            'url': 'https://www.franceinfo.fr/monde/europe.rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'franceinfo_asie': {
            'name': 'Franceinfo - Asie',
            'url': 'https://www.franceinfo.fr/monde//asie.rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'franceinfo_ameriques': {
            'name': 'Franceinfo - Amériques',
            'url': 'https://www.franceinfo.fr/monde/ameriques.rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'franceinfo_proche_orient': {
            'name': 'Franceinfo - Proche-Orient',
            'url': 'https://www.franceinfo.fr/monde/proche-orient.rss',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # LA CROIX (FR) — rubriques internationales
        # ====================================================================
        'lacroix_international': {
            'name': 'La Croix - International',
            'url': 'https://www.la-croix.com/feeds/rss/international.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lacroix_afrique': {
            'name': 'La Croix - Afrique',
            'url': 'https://www.la-croix.com/feeds/rss/Monde/Afrique.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lacroix_moyen_orient': {
            'name': 'La Croix - Moyen-Orient',
            'url': 'https://www.la-croix.com/feeds/rss/Monde/Moyen-Orient.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lacroix_europe': {
            'name': 'La Croix - Europe',
            'url': 'https://www.la-croix.com/feeds/rss/Monde/Europe.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lacroix_ameriques': {
            'name': 'La Croix - Amériques',
            'url': 'https://www.la-croix.com/feeds/rss/Monde/Ameriques.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lacroix_asie': {
            'name': 'La Croix - Asie-Océanie',
            'url': 'https://www.la-croix.com/feeds/rss/Monde/Asie-Oceanie.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },

        # ====================================================================
        # BFMTV (FR) — rubriques internationales
        # ====================================================================
        'bfmtv_international': {
            'name': 'BFMTV - International',
            'url': 'https://www.bfmtv.com/rss/international/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'bfmtv_afrique': {
            'name': 'BFMTV - Afrique',
            'url': 'https://www.bfmtv.com/rss/international/afrique/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'bfmtv_moyen_orient': {
            'name': 'BFMTV - Moyen-Orient',
            'url': 'https://www.bfmtv.com/rss/international/moyen-orient/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'bfmtv_europe': {
            'name': 'BFMTV - Europe',
            'url': 'https://www.bfmtv.com/rss/international/europe/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'bfmtv_asie': {
            'name': 'BFMTV - Asie',
            'url': 'https://www.bfmtv.com/rss/international/asie/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'bfmtv_amerique_nord': {
            'name': 'BFMTV - Amérique du Nord',
            'url': 'https://www.bfmtv.com/rss/international/amerique-nord/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # EUROPE 1 (FR)
        # ====================================================================
        'europe1_international': {
            'name': 'Europe 1 - International',
            'url': 'https://www.europe1.fr/rss/international.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # L'HUMANITÉ (FR) — rubriques géopolitiques
        # ====================================================================
        'humanite_monde': {
            'name': "L'Humanité - Monde",
            'url': 'https://www.humanite.fr/sections/monde/feed',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'humanite_moyen_orient': {
            'name': "L'Humanité - Moyen-Orient",
            'url': 'https://www.humanite.fr/mot-cle/moyen-orient/feed',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'humanite_afrique': {
            'name': "L'Humanité - Afrique",
            'url': 'https://www.humanite.fr/mot-cle/afrique/feed',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # EURACTIV (FR/EN)
        # ====================================================================
        'euractiv_fr': {
            'name': 'Euractiv FR',
            'url': 'https://euractiv.fr/feed/',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'euractiv_capitals': {
            'name': 'Euractiv - The Capitals',
            'url': 'https://euractiv.fr/sections/the-capitals/feed/',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },

        # ====================================================================
        # MÉDIAS SUISSES (FR)
        # ====================================================================
        'letemps_monde': {
            'name': 'Le Temps - Monde',
            'url': 'https://www.letemps.ch/monde.rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'letemps_moyen_orient': {
            'name': 'Le Temps - Moyen-Orient',
            'url': 'https://www.letemps.ch/moyenorient.rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        '20min_monde': {
            'name': '20 Minutes Suisse - Monde',
            'url': 'https://partner-feeds.20min.ch/rss/20minutes/monde',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        '24heures_monde': {
            'name': '24 Heures - Monde',
            'url': 'https://partner-feeds.publishing.tamedia.ch/rss/24heures/monde',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # MÉDIAS BELGES (FR)
        # ====================================================================
        'rtbf_info': {
            'name': 'RTBF Info',
            'url': 'https://rss.rtbf.be/article/rss/rtbfinfo_homepage.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'rtbf_decrypte': {
            'name': 'RTBF Décrypté',
            'url': 'https://rss.rtbf.be/article/rss/highlight_rtbf_decrypte.xml?source=internal',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lalibre': {
            'name': 'La Libre Belgique',
            'url': 'https://www.lalibre.be/arc/outboundfeeds/rss/?outputType=xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'lalibre_ukraine': {
            'name': 'La Libre - Guerre Ukraine',
            'url': 'https://www.lalibre.be/arc/outboundfeeds/rss/section/international/europe/guerre-ukraine-russie/?outputType=xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'levif_international': {
            'name': 'Le Vif - International',
            'url': 'https://www.levif.be/international/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'levif_afrique': {
            'name': 'Le Vif - Afrique',
            'url': 'https://www.levif.be/international/afrique/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'levif_moyen_orient': {
            'name': 'Le Vif - Moyen-Orient',
            'url': 'https://www.levif.be/international/moyen-orient/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'levif_asie': {
            'name': 'Le Vif - Asie',
            'url': 'https://www.levif.be/international/asie/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'levif_europe': {
            'name': 'Le Vif - Europe',
            'url': 'https://www.levif.be/international/europe/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        '7sur7_belgique': {
            'name': '7sur7 Belgique',
            'url': 'https://www.7sur7.be/home/rss.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # MÉDIAS CANADIENS (FR)
        # ====================================================================
        'lapresse_international': {
            'name': 'La Presse - International',
            'url': 'https://www.lapresse.ca/international/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lapresse_moyen_orient': {
            'name': 'La Presse - Moyen-Orient',
            'url': 'https://www.lapresse.ca/international/moyen-orient/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lapresse_afrique': {
            'name': 'La Presse - Afrique',
            'url': 'https://www.lapresse.ca/international/afrique/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lapresse_europe': {
            'name': 'La Presse - Europe',
            'url': 'https://www.lapresse.ca/international/europe/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lapresse_asie': {
            'name': 'La Presse - Asie et Océanie',
            'url': 'https://www.lapresse.ca/international/asie-et-oceanie/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'lapresse_amerique_latine': {
            'name': 'La Presse - Amérique latine',
            'url': 'https://www.lapresse.ca/international/amerique-latine/rss',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'ledevoir_monde': {
            'name': 'Le Devoir - Monde',
            'url': 'https://www.ledevoir.com/rss/section/monde.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'ledevoir_afrique': {
            'name': 'Le Devoir - Afrique',
            'url': 'https://www.ledevoir.com/rss/section/monde/afrique.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'ledevoir_europe': {
            'name': 'Le Devoir - Europe',
            'url': 'https://www.ledevoir.com/rss/section/monde/europe.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'radiocanada_international': {
            'name': 'Radio-Canada - International',
            'url': 'https://ici.radio-canada.ca/info/rss/international/en-continu',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },

        # ====================================================================
        # MÉDIAS AFRICAINS (FR)
        # ====================================================================
        'africanews_fr': {
            'name': 'Africanews FR',
            'url': 'https://fr.africanews.com/feed/rss?themes=news',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'africanews_sahara': {
            'name': 'Africanews - Sahara occidental',
            'url': 'https://fr.africanews.com/feed/rss?tag=sahara-occidental',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'afrique_xxi': {
            'name': 'Afrique XXI',
            'url': 'https://afriquexxi.info/?page=backend&lang=fr',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'allafrica_latest': {
            'name': 'AllAfrica - Dernières nouvelles',
            'url': 'https://fr.allafrica.com/tools/headlines/rdf/latest/headlines.rdf',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'allafrica_senegal': {
            'name': 'AllAfrica - Sénégal',
            'url': 'https://fr.allafrica.com/tools/headlines/rdf/senegal/headlines.rdf',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'burkina24': {
            'name': 'Burkina 24',
            'url': 'https://burkina24.com/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'actu_maroc': {
            'name': 'Actu Maroc',
            'url': 'https://actu-maroc.com/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'algerie360': {
            'name': 'Algérie 360',
            'url': 'https://www.algerie360.com/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'aps_monde': {
            'name': 'APS Algérie - Monde',
            'url': 'http://feeds.aps.dz/aps-monde',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # MÉDIAS ITALIENS
        # ====================================================================
        'ansa_mondo': {
            'name': 'ANSA - Mondo',
            'url': 'https://www.ansa.it/sito/notizie/mondo/mondo_rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'it'
        },
        'ansa_europa': {
            'name': 'ANSA - Nuova Europa',
            'url': 'https://www.ansa.it/nuova_europa/it/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'it'
        },
        'ansamed': {
            'name': 'ANSAmed - Méditerranée',
            'url': 'https://www.ansa.it/ansamed/it/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'it'
        },
        'agi_estero': {
            'name': 'AGI - Estero',
            'url': 'https://www.agi.it/estero/rss',
            'category': 'media', 'quality': 'high', 'language': 'it'
        },

        # ====================================================================
        # SOURCES SPÉCIALISÉES & INVESTIGATION (FR)
        # ====================================================================
        'forbidden_stories': {
            'name': 'Forbidden Stories',
            'url': 'https://forbiddenstories.org/fr/feed/',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'brut_international': {
            'name': 'Brut - International',
            'url': 'https://www.brut.media/rss/fr/international.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'blast_info': {
            'name': 'Blast Info',
            'url': 'https://api.blast-info.fr/rss.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'basta_media': {
            'name': 'Basta!',
            'url': 'https://basta.media/spip.php?page=backend',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'arret_sur_images': {
            'name': 'Arrêt sur Images',
            'url': 'https://api.arretsurimages.net/api/public/rss/all-content',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'atlantico': {
            'name': 'Atlantico',
            'url': 'https://rss.atlantico.fr/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'chronique_palestine': {
            'name': 'Chronique de Palestine',
            'url': 'https://www.chroniquepalestine.com/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        'agence_media_palestine': {
            'name': 'Agence Média Palestine',
            'url': 'https://agencemediapalestine.fr/feed/',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # PRESSE ÉCONOMIQUE (FR)
        # ====================================================================
        'latribune_economie': {
            'name': 'La Tribune - Économie',
            'url': 'https://www.latribune.fr/rss/rubriques/economie-2',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'challenges': {
            'name': 'Challenges',
            'url': 'https://feeds.feedburner.com/challenges/Jk2yE9irzqn',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # AFP (FR)
        # ====================================================================
        'afp_actualite': {
            'name': 'AFP - Actualité',
            'url': 'https://www.afp.com/fr/actus/afp_actualite/792,31,9,7,33/feed',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },

        # ====================================================================
        # SCIENCES, TECHNOLOGIE, ESPACE
        # ====================================================================
        'futura_sciences_sante': {
            'name': 'Futura Sciences - Santé',
            'url': 'https://www.futura-sciences.com/rss/sante/actualites.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'sciencesetavenir_sante': {
            'name': 'Sciences et Avenir - Santé',
            'url': 'https://www.sciencesetavenir.fr/sante/rss.xml',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'cnrs_presse': {
            'name': 'CNRS - Communiqués de presse',
            'url': 'https://www.cnrs.fr/fr/rss/press.rss',
            'category': 'institution', 'quality': 'high', 'language': 'fr'
        },
        'theconversation_espace': {
            'name': 'The Conversation - Espace',
            'url': 'https://theconversation.com/topics/espace-23828/articles.atom',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'theconversation_sante': {
            'name': 'The Conversation - Santé',
            'url': 'https://theconversation.com/fr/sante/articles.atom',
            'category': 'media', 'quality': 'high', 'language': 'fr'
        },
        'rtbf_sciences': {
            'name': 'RTBF - Sciences et Technologies',
            'url': 'https://rss.rtbf.be/article/rss/highlight_rtbf_sciences-et-technologies.xml?source=internal',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # RFE/RL — Europe de l'Est et ex-URSS (EN)
        # ====================================================================
        'rferl_1': {
            'name': 'RFE/RL - Feed 1',
            'url': 'https://www.rferl.org/api/zvoi_eogiy',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },
        'rferl_2': {
            'name': 'RFE/RL - Feed 2',
            'url': 'https://www.rferl.org/api/ztoiyeigiv',
            'category': 'media', 'quality': 'high', 'language': 'en'
        },

        # ====================================================================
        # PRESSE RÉGIONALE FR (20 Minutes, 24 Matins)
        # ====================================================================
        '20minutes_monde': {
            'name': '20 Minutes FR - Monde',
            'url': 'https://www.20minutes.fr/feeds/rss-monde.xml',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },
        '24matins': {
            'name': '24 Matins',
            'url': 'https://www.24matins.fr/feed',
            'category': 'media', 'quality': 'medium', 'language': 'fr'
        },

        # ====================================================================
        # SOCIAL / COMMUNAUTAIRE
        # ====================================================================
        'r_geopolitics': {
            'name': 'Reddit r/geopolitics',
            'url': 'https://www.reddit.com/r/geopolitics/.rss',
            'category': 'social', 'quality': 'medium', 'language': 'en'
        },
        'r_worldnews': {
            'name': 'Reddit r/worldnews',
            'url': 'https://www.reddit.com/r/worldnews/.rss',
            'category': 'social', 'quality': 'medium', 'language': 'en'
        },
        'r_credibledefense': {
            'name': 'Reddit r/CredibleDefense',
            'url': 'https://www.reddit.com/r/CredibleDefense/.rss',
            'category': 'social', 'quality': 'high', 'language': 'en'
        },
    }

    def __init__(self, feeds: Optional[Dict[str, Dict]] = None, db_manager=None):
        """
        Args:
            feeds: Catalogue de feeds personnalisé (optionnel)
            db_manager: DatabaseManager pour charger les flux depuis la DB (optionnel)
        """
        self.db_manager = db_manager

        # Charger les flux depuis la DB si db_manager est fourni
        if db_manager:
            self.feeds = self._load_feeds_from_db()
            logger.info(f"📦 Chargement de {len(self.feeds)} flux depuis la base de données")
        else:
            self.feeds = feeds or self.FEEDS_CATALOG
            logger.info(f"📦 Utilisation du catalogue par défaut ({len(self.feeds)} flux)")

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Geopol-Analytics-RSS-Aggregator/1.0'
        })
        # Timeout par defaut pour toutes les requetes de la session
        self.session.timeout = 15

        # Tor SOCKS5 session pour domaines bloques (.ru, .cn)
        self._tor_session = requests.Session()
        self._tor_session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; rv:128.0) Gecko/20100101 Firefox/128.0'
        })
        self._tor_session.proxies = {
            'http': 'socks5h://127.0.0.1:9050',
            'https': 'socks5h://127.0.0.1:9050',
        }
        # Domaines qui necessitent Tor (geoblocage)
        self._tor_domains = {'mid.ru', 'kremlin.ru', 'government.ru', 'tass.ru'}

    def _load_feeds_from_db(self) -> Dict[str, Dict]:
        """
        Charge les flux RSS depuis la base de données

        Returns:
            Dictionnaire des flux au format {feed_id: {name, url, category, quality, language}}
        """
        if not self.db_manager:
            return {}

        try:
            # Récupérer uniquement les flux activés
            db_feeds = self.db_manager.get_rss_feeds(enabled_only=True)

            feeds_dict = {}
            for feed in db_feeds:
                # Créer un feed_id unique à partir de l'ID de la DB
                feed_id = f"db_{feed['id']}"

                # Convertir au format RSSAggregator
                feeds_dict[feed_id] = {
                    'name': feed['name'],
                    'url': feed['url'],
                    'category': feed.get('category', 'general'),
                    'quality': feed.get('quality', 'medium'),
                    'language': feed.get('language', 'en')
                }

            return feeds_dict

        except Exception as e:
            logger.error(f"[ERROR] Erreur chargement flux depuis DB: {e}")
            # Fallback sur le catalogue par défaut
            return self.FEEDS_CATALOG

    def reload_feeds_from_db(self):
        """
        Recharge les flux depuis la base de données
        Utile après modification des flux via l'interface
        """
        if self.db_manager:
            self.feeds = self._load_feeds_from_db()
            logger.info(f"[MIGRATION] Flux rechargés depuis la DB: {len(self.feeds)} flux actifs")
        else:
            logger.warning("[WARN] Pas de db_manager configuré, rechargement impossible")

    def fetch(self, query: Optional[str] = None, limit: int = 50,
              categories: Optional[List[str]] = None,
              languages: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """
        Récupère posts depuis tous les feeds RSS

        Args:
            query: Mot-clé de filtrage (optionnel)
            limit: Nombre maximum de posts
            categories: Filtrer par catégories (thinktank, media, social)
            languages: Filtrer par langues (en, fr)

        Returns:
            Liste de posts
        """
        all_posts = []

        # Filtrer feeds selon critères
        feeds_to_fetch = self._filter_feeds(categories, languages)

        logger.info(f"📡 Récupération de {len(feeds_to_fetch)} feeds RSS...")

        for feed_id, feed_info in feeds_to_fetch.items():
            try:
                posts = self._fetch_feed(feed_id, feed_info, query)
                all_posts.extend(posts)
                logger.info(f"[OK] {feed_info['name']}: {len(posts)} posts")

            except Exception as e:
                logger.warning(f"[WARN] Échec {feed_info['name']}: {e}")
                continue

        # Trier par date décroissante
        all_posts.sort(key=lambda x: x['pub_date'], reverse=True)

        # Limiter
        return all_posts[:limit]

    def _filter_feeds(self, categories: Optional[List[str]],
                     languages: Optional[List[str]]) -> Dict[str, Dict]:
        """Filtre les feeds selon critères"""
        filtered = {}

        for feed_id, feed_info in self.feeds.items():
            # Filtrer par catégorie
            if categories and feed_info.get('category') not in categories:
                continue

            # Filtrer par langue
            if languages and feed_info.get('language') not in languages:
                continue

            filtered[feed_id] = feed_info

        return filtered

    def _fetch_feed(self, feed_id: str, feed_info: Dict, query: Optional[str]) -> List[Dict[str, Any]]:
        """
        Récupère un flux RSS spécifique

        Args:
            feed_id: ID du feed
            feed_info: Informations du feed
            query: Mot-clé de filtrage

        Returns:
            Liste de posts
        """
        url = feed_info['url']

        # Parser le feed avec timeout pour eviter les blocages en prod
        # Router via Tor pour les domaines geobloques (.ru)
        try:
            from urllib.parse import urlparse
            domain = urlparse(url).hostname or ''
            use_tor = any(domain.endswith(d) for d in self._tor_domains)
            session = self._tor_session if use_tor else self.session
            resp = session.get(url, timeout=20 if use_tor else 15)
            feed = feedparser.parse(resp.content)
        except requests.exceptions.RequestException as req_err:
            logger.warning(f"[WARN] Feed timeout/erreur reseau: {feed_id} ({req_err})")
            return []

        if feed.bozo:
            logger.warning(f"[WARN] Feed mal formé: {feed_id}")

        posts = []

        for entry in feed.entries[:50]:  # Max 50 par feed
            try:
                # Filtrer par query si fournie
                if query:
                    searchable = f"{entry.get('title', '')} {entry.get('summary', '')}".lower()
                    if query.lower() not in searchable:
                        continue

                post = self._parse_entry(entry, feed_id, feed_info)
                if post:
                    posts.append(post)

            except Exception as e:
                logger.debug(f"Erreur parsing entry {feed_id}: {e}")
                continue

        return posts

    def _parse_entry(self, entry, feed_id: str, feed_info: Dict) -> Optional[Dict[str, Any]]:
        """Parse une entrée RSS"""
        try:
            # Titre
            title = entry.get('title', 'No title')

            # Contenu/Summary
            content = entry.get('summary', entry.get('description', ''))

            # Nettoyer HTML si présent
            if '<' in content:
                from bs4 import BeautifulSoup
                soup = BeautifulSoup(content, 'html.parser')
                content = soup.get_text(strip=True)

            # Link
            link = entry.get('link', '')

            # Date
            pub_date = self._parse_date(entry)

            # Auteur
            author = entry.get('author', feed_info['name'])

            return {
                'id': f"rss_{feed_id}_{entry.get('id', link)}",
                'title': title,
                'content': content,
                'link': link,
                'pub_date': pub_date,
                'source': feed_info['name'],
                'source_type': 'rss',
                'category': feed_info.get('category', 'unknown'),
                'quality': feed_info.get('quality', 'medium'),
                'language': feed_info.get('language', 'en'),
                'author': author,
                'engagement': {'shares': 0}  # RSS n'a pas de métriques
            }

        except Exception as e:
            logger.debug(f"Erreur parsing entry: {e}")
            return None

    def _parse_date(self, entry) -> datetime:
        """Date de publication d'une entrée de flux, UTC sans fuseau (règle commune : article_dates.py).

        Champs analysés puis texte brut (dates russes, chinoises… que feedparser ne lit pas) ;
        une date future ou antérieure à 2000 donne l'heure courante."""
        return resolve_pub_date(entry)[0]

    def add_feed(self, feed_id: str, name: str, url: str,
                 category: str = 'custom', quality: str = 'medium', language: str = 'en'):
        """
        Ajoute un feed personnalisé

        Args:
            feed_id: Identifiant unique
            name: Nom du feed
            url: URL du flux RSS
            category: Catégorie
            quality: Qualité estimée
            language: Langue
        """
        self.feeds[feed_id] = {
            'name': name,
            'url': url,
            'category': category,
            'quality': quality,
            'language': language
        }
        logger.info(f"➕ Feed ajouté: {name}")

    def get_feeds_info(self) -> Dict[str, Any]:
        """
        Retourne les informations sur les feeds disponibles

        Returns:
            Stats et liste des feeds
        """
        by_category = {}
        by_language = {}

        for feed_id, feed_info in self.feeds.items():
            cat = feed_info.get('category', 'unknown')
            lang = feed_info.get('language', 'unknown')

            by_category[cat] = by_category.get(cat, 0) + 1
            by_language[lang] = by_language.get(lang, 0) + 1

        return {
            'total_feeds': len(self.feeds),
            'by_category': by_category,
            'by_language': by_language,
            'feeds': [
                {
                    'id': fid,
                    'name': finfo['name'],
                    'category': finfo.get('category'),
                    'quality': finfo.get('quality'),
                    'language': finfo.get('language')
                }
                for fid, finfo in self.feeds.items()
            ]
        }


class GoogleNewsRSS:
    """
    Générateur de flux RSS Google News par requête
    """

    BASE_URL = "https://news.google.com/rss/search"

    def __init__(self):
        pass

    def fetch(self, query: str, lang: str = 'en', limit: int = 50) -> List[Dict[str, Any]]:
        """
        Récupère news Google via RSS

        Args:
            query: Requête de recherche
            lang: Langue (en, fr, etc.)
            limit: Nombre maximum de résultats

        Returns:
            Liste de posts
        """
        url = f"{self.BASE_URL}?q={quote_plus(query)}&hl={lang}"

        logger.info(f"[SEARCH] Google News RSS: {query} (lang: {lang})")

        try:
            resp = requests.get(url, timeout=15, headers={'User-Agent': 'Geopol-Analytics/1.0'})
            feed = feedparser.parse(resp.content)

            posts = []
            for entry in feed.entries[:limit]:
                try:
                    post = {
                        'id': f"gnews_{entry.get('id', entry.link)}",
                        'title': entry.get('title', ''),
                        'content': entry.get('summary', ''),
                        'link': entry.get('link', ''),
                        'pub_date': self._parse_date(entry),
                        'source': entry.get('source', {}).get('title', 'Google News'),
                        'source_type': 'google_news',
                        'author': entry.get('source', {}).get('title', 'Unknown'),
                        'engagement': {}
                    }
                    posts.append(post)

                except Exception as e:
                    logger.debug(f"Erreur parsing Google News entry: {e}")
                    continue

            logger.info(f"[OK] Google News: {len(posts)} articles")
            return posts

        except Exception as e:
            logger.error(f"[ERROR] Erreur Google News RSS: {e}")
            return []

    def _parse_date(self, entry) -> datetime:
        """Date de publication d'une entrée (règle commune : article_dates.py)"""
        return resolve_pub_date(entry)[0]


# Export
__all__ = ['RSSAggregator', 'GoogleNewsRSS']
