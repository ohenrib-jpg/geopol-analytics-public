"""
Flask/modules/relations/collectors/common.py
Outils communs des collecteurs : lecture HTTP avec nouvelles tentatives, résultat d'un collecteur.
`session` et `sleep` sont injectables (tests hors ligne).
"""

import io
import logging
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date
from typing import List

import requests

from Flask.modules.relations.model import RelationEvent

logger = logging.getLogger(__name__)

HEADERS = {'User-Agent': 'GeopolAnalytics/1.0 (+https://geopolanalytics.fr)', 'Accept': 'application/json, text/html, */*'}
TIMEOUT = 60


def new_session():
    session = requests.Session()
    session.headers.update(HEADERS)
    return session


def fetch(session, url, params=None, retries=2, sleep=time.sleep, as_json=False, timeout=TIMEOUT):
    """GET avec nouvelles tentatives ; remonte la dernière erreur."""
    last = None
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, params=params, timeout=timeout)
            resp.raise_for_status()
            return resp.json() if as_json else resp.content
        except Exception as exc:
            last = exc
            if attempt < retries:
                sleep(1 + attempt)
    raise last


@dataclass
class CollectResult:
    """Ce qu'un collecteur rend : les événements lus, et de quoi juger de la qualité de la lecture."""
    events: List[RelationEvent] = field(default_factory=list)
    scanned: int = 0                 # éléments source examinés
    skipped: int = 0                 # écartés (hors sujet)
    since: date = None


MAX_XML_BYTES = 80 * 1024 * 1024


def iter_xml_end_events(xml_bytes: bytes, max_bytes: int = MAX_XML_BYTES):
    """Lecture au fil de l'eau d'un XML de source officielle. Garde-fous contre les attaques par entités (« billion
    laughs ») sans dépendance de plus : un document qui déclare un DOCTYPE ou des entités, ou qui dépasse la taille
    attendue, est refusé (les listes officielles lues ici n'en déclarent aucun)."""
    if len(xml_bytes) > max_bytes:
        raise ValueError(f'XML trop gros ({len(xml_bytes)} octets, maximum {max_bytes})')
    head = xml_bytes[:4096].lower()
    if b'<!doctype' in head or b'<!entity' in head:
        raise ValueError('XML refusé : déclaration DOCTYPE ou ENTITY')
    return ET.iterparse(io.BytesIO(xml_bytes), events=('end',))   # nosec B314 : garde-fous ci-dessus
