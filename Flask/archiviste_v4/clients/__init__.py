"""
Archive clients for multiple sources

- base_client.py: BaseArchiveClient (classe abstraite)
- google_custom_search.py: GoogleCustomSearchClient (recherche web)
- chronicling_america.py: ChroniclingAmericaClient (archives US)
- europeana_newspapers.py: EuropeanaNewspapersClient (archives européennes)
- wayback_machine.py: WaybackMachineClient (Internet Archive)
- wikidata_events.py: WikidataEventsClient (événements structurés)
- dbpedia_events.py: DBpediaEventsClient (Wikipedia/DBpedia)
Note: GDELT retiré — quota API limité, réservé aux autres modules (cartographie, flux stratégiques)
"""

from .base_client import BaseArchiveClient

# Clients actifs
from .google_custom_search import GoogleCustomSearchClient
from .chronicling_america import ChroniclingAmericaClient
from .europeana_newspapers import EuropeanaNewspapersClient
from .wayback_machine import WaybackMachineClient
from .wikidata_events import WikidataEventsClient
from .dbpedia_events import DBpediaEventsClient
from .energy_history_client import EnergyHistoryClient
from .nber_client import NBERClient
from .imf_elibrary_client import IMFeLibraryClient
from .herodote_client import HerodoteClient
from .persee_client import PerseeClient

__all__ = [
    'BaseArchiveClient',
    'GoogleCustomSearchClient',
    'ChroniclingAmericaClient',
    'EuropeanaNewspapersClient',
    'WaybackMachineClient',
    'WikidataEventsClient',
    'DBpediaEventsClient',
    'EnergyHistoryClient',
    'NBERClient',
    'IMFeLibraryClient',
    'HerodoteClient',
    'PerseeClient',
]
