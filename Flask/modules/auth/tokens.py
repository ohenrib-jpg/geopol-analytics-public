"""
Flask/modules/auth/tokens.py
Jetons signés à durée limitée des liens envoyés par e-mail (réinitialisation du mot de passe, confirmation d'adresse,
changement d'adresse).

Sans table : le jeton est signé avec la clé secrète de l'application (itsdangerous) et porte sa propre date. Chaque usage a
son SEL : un jeton de confirmation ne peut pas servir de jeton de réinitialisation. L'usage unique et la validité contre un
état précis du compte sont obtenus par le CONTENU du jeton, vérifié à l'usage (voir `security_service.py`) :
  - réinitialisation : empreinte du hachage actuel du mot de passe → dès que le mot de passe change, le lien meurt ;
  - confirmation / changement d'adresse : l'adresse attendue → si le compte a changé d'adresse, le lien meurt.
"""

import hashlib
from typing import Optional

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

# Durée de validité (secondes) de chaque type de lien
PURPOSES = {
    'pwd-reset': 3600,          # 1 h : l'e-mail est lu tout de suite ou pas du tout
    'verify-email': 172800,     # 48 h
    'change-email': 86400,      # 24 h
}

MAX_TOKEN_LEN = 1500            # un jeton plus long n'est pas un de nos jetons : refusé avant tout calcul


def _serializer(secret, purpose: str) -> URLSafeTimedSerializer:
    if purpose not in PURPOSES:
        raise ValueError(f'type de jeton inconnu : {purpose!r}')
    if not secret:
        raise ValueError('clé secrète absente : aucun jeton ne peut être signé ni lu')
    return URLSafeTimedSerializer(secret, salt=f'geopol-auth:{purpose}')


def sign(secret, purpose: str, payload: dict) -> str:
    return _serializer(secret, purpose).dumps(payload)


def read(secret, purpose: str, token) -> Optional[dict]:
    """Contenu du jeton s'il est authentique, du bon type et non expiré ; None dans tous les autres cas (jamais d'exception)."""
    if not isinstance(token, str) or not token or len(token) > MAX_TOKEN_LEN:
        return None
    try:
        data = _serializer(secret, purpose).loads(token, max_age=PURPOSES[purpose])
    except (BadSignature, SignatureExpired):
        return None
    return data if isinstance(data, dict) else None


def fingerprint(password_hash: str) -> str:
    """Empreinte courte du hachage du mot de passe : change dès que le mot de passe change (sel aléatoire à chaque hachage)."""
    return hashlib.sha256(str(password_hash).encode('utf-8')).hexdigest()[:20]
