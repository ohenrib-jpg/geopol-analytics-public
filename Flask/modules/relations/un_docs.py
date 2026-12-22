"""
Flask/modules/relations/un_docs.py
Accès aux documents officiels de l'ONU par leur cote (`S/RES/2828(2026)`, `S/PV.10220`) : service public de l'ONU
(`documents.un.org/api/symbol/access`), sans clé. Les pages du site de l'ONU et la bibliothèque numérique sont, elles,
protégées par un anti-robot : cette porte-ci ne l'est pas.

- cote publiée : un PDF (rediriger vers le fichier) ; cote pas encore publiée ou inexistante : une page HTML de 1 Ko,
  rendue en `None` (ce n'est pas une panne) ;
- une panne de transport (délai, 4xx/5xx) lève `UNFetchError` : l'appelant arrête et ne fait pas avancer son état.
`session` et `sleep` sont injectables (tests hors ligne).
"""

import logging
import shutil
import subprocess  # nosec B404 : appel de `pdftotext` avec des arguments constants, jamais d'entrée externe en argument
import time
from io import BytesIO
from typing import Optional

logger = logging.getLogger(__name__)

URL = 'https://documents.un.org/api/symbol/access'
TIMEOUT = 60
RETRIES = 2


class UNFetchError(RuntimeError):
    """Panne de transport (réseau, protection anti-robot, erreur du serveur) : distincte d'une cote non publiée."""


def resolution_symbol(number: int, year: int) -> str:
    return f'S/RES/{number}({year})'


def meeting_symbol(meeting: int) -> str:
    return f'S/PV.{meeting}'


def fetch_symbol(session, symbol: str, sleep=time.sleep) -> Optional[bytes]:
    """Les octets du PDF de la cote, ou None si elle n'est pas (encore) publiée."""
    last = None
    for attempt in range(RETRIES + 1):
        try:
            resp = session.get(URL, params={'s': symbol, 'l': 'en', 't': 'pdf'}, timeout=TIMEOUT)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            data = resp.content
            return data if data[:5] == b'%PDF-' else None
        except Exception as exc:
            last = exc
            if attempt < RETRIES:
                sleep(1 + attempt)
    raise UNFetchError(f'{symbol} : {type(last).__name__}: {last}'[:200])


def pdf_text(data: bytes) -> str:
    """Texte d'un PDF : `pypdf` (Python pur) ; à défaut, `pdftotext` s'il est installé."""
    try:
        from pypdf import PdfReader
    except ImportError:
        PdfReader = None
    if PdfReader is not None:
        return '\n'.join((page.extract_text() or '') for page in PdfReader(BytesIO(data)).pages)
    binary = shutil.which('pdftotext')
    if binary:
        done = subprocess.run([binary, '-layout', '-', '-'], input=data, capture_output=True, timeout=60, check=True)  # nosec B603
        return done.stdout.decode('utf-8', 'replace')
    raise RuntimeError('aucune bibliothèque PDF : installer pypdf (requirements.txt) ou poppler-utils')


def fetch_text(session, symbol: str, sleep=time.sleep) -> Optional[str]:
    data = fetch_symbol(session, symbol, sleep=sleep)
    return None if data is None else pdf_text(data)
