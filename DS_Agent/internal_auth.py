"""
internal_auth.py — DS_Agent / EMMA Intelligence Platform

En-tête d'authentification des appels DS_Agent vers l'API Flask du même serveur.
Les routes protégées (recherche RAG, sweep et seuils Omega, rapport DS_Agent)
acceptent ce jeton à la place d'une session. Il est lu dans la variable
GEOPOL_INTERNAL_TOKEN, sinon dans instance/.internal_api_token, créé par Flask
au démarrage (voir Flask/utils/internal_token.py).
"""

import os

HEADER = 'X-Geopol-Internal-Token'
TOKEN_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          'instance', '.internal_api_token')


def internal_headers() -> dict:
    """{HEADER: jeton}, ou {} si le jeton est introuvable."""
    token = os.environ.get('GEOPOL_INTERNAL_TOKEN', '').strip()
    if not token:
        try:
            with open(TOKEN_FILE, encoding='utf-8') as f:
                token = f.read().strip()
        except OSError:
            token = ''
    return {HEADER: token} if token else {}
