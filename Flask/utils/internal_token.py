"""
Jeton des appels internes (processus du serveur -> API Flask).

DS_Agent et les taches Celery appellent certaines routes protegees en HTTP depuis
le serveur lui-meme. Derriere nginx, remote_addr vaut toujours 127.0.0.1 : l'adresse
ne permet donc pas de distinguer ces appels de ceux d'internet. Ils presentent a la
place un jeton secret dans l'en-tete HEADER.

Le jeton vient de la variable d'environnement GEOPOL_INTERNAL_TOKEN, ou a defaut du
fichier instance/.internal_api_token (cree au demarrage, lisible par son seul
proprietaire). Si les services tournent sous des comptes differents, definir la
variable dans le .env.
"""

import hmac
import os
import secrets
from pathlib import Path

HEADER = 'X-Geopol-Internal-Token'
ENV_VAR = 'GEOPOL_INTERNAL_TOKEN'
TOKEN_FILE = Path(__file__).resolve().parents[2] / 'instance' / '.internal_api_token'


def _read_file() -> str:
    try:
        return TOKEN_FILE.read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def get_token() -> str:
    """Jeton courant, ou '' s'il n'existe pas encore."""
    return os.environ.get(ENV_VAR, '').strip() or _read_file()


def ensure_token() -> str:
    """Cree le fichier du jeton s'il manque (sans ecraser celui d'un autre processus)."""
    token = get_token()
    if token:
        return token
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(TOKEN_FILE), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _read_file()
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(secrets.token_urlsafe(32))
    return _read_file()


_warned = False


def auth_headers() -> dict:
    """En-tete a joindre aux appels internes ({} si aucun jeton).

    Sans jeton, l'appel interne sera refuse par la route protegee : on le dit une fois par processus (A05, plan T3 du
    15/10/2026), au lieu d'echouer en silence derriere nginx."""
    global _warned
    token = get_token()
    if not token and not _warned:
        _warned = True
        import logging
        logging.getLogger(__name__).error(
            "[INTERNAL_TOKEN] Aucun jeton interne (%s absent, %s illisible) : les appels internes seront refuses. "
            "Definir %s dans le .env si les services tournent sous des comptes differents.", ENV_VAR, TOKEN_FILE, ENV_VAR)
    return {HEADER: token} if token else {}


def is_internal_request() -> bool:
    """True si la requete Flask courante presente le jeton interne."""
    from flask import request
    sent = request.headers.get(HEADER, '')
    if not sent:
        return False
    token = get_token()
    return bool(token) and hmac.compare_digest(sent.encode(), token.encode())
