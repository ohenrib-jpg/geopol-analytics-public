"""Identifiants stables pour les posts sociaux (audit OSoME, C16).

Le `hash()` intégré de Python est salé au démarrage de chaque processus (PYTHONHASHSEED aléatoire) : un identifiant
construit avec lui change à chaque redémarrage du service. Les enfants d'un worker Celery (fork) héritent du sel de leur
parent, donc l'identifiant ne change pas à chaque recyclage d'enfant, mais il change à chaque redémarrage d'un worker
ou de gunicorn : le même article reçoit alors un nouvel identifiant, est enregistré une seconde fois, et le détecteur de
propagation voit deux posts identiques.

Ces fonctions donnent le même résultat dans tous les processus et à tous les redémarrages.
"""

import hashlib
from typing import Dict, Iterable, List, Tuple

RSS_ID_DIGITS = 12                # l'ancien schéma avait au plus 10 chiffres : un identifiant à 12 chiffres ne peut jamais coïncider


def _digest(text: str, size: int) -> bytes:
    return hashlib.blake2b((text or '').encode('utf-8', 'replace'), digest_size=size).digest()


def stable_int(text: str, digits: int = RSS_ID_DIGITS) -> int:
    """Entier de `digits` chiffres décimaux au plus, déterministe."""
    return int.from_bytes(_digest(text, 8), 'big') % (10 ** digits)


def stable_hex(text: str, nbytes: int = 4) -> str:
    """Empreinte hexadécimale déterministe de `2 * nbytes` caractères."""
    return _digest(text, nbytes).hex()


def rss_post_id(source_id, raw_id: str) -> str:
    """`rss_<source>_<12 chiffres>`, calculé sur le lien (ou le titre, ou la date à défaut)."""
    return 'rss_%s_%0*d' % (source_id, RSS_ID_DIGITS, stable_int(raw_id))


def reuse_known_ids(posts: Iterable[dict], known: Dict[Tuple[str, str], str]) -> List[Tuple[str, str]]:
    """Réutilise l'identifiant déjà enregistré pour un même article de la même source.

    `known` associe (source, lien) à l'identifiant existant. Un article déjà en base sous un ancien identifiant
    (schéma salé, ou autre) garde cet identifiant au lieu d'être enregistré une seconde fois ; l'insertion le met alors à
    jour (engagement) au lieu de créer un doublon. Seuls les articles de la même source sont rapprochés : deux flux
    qui publient le même lien restent deux posts distincts, comme avant.

    Modifie les posts en place ; renvoie la liste des remplacements (ancien, nouvel identifiant).
    """
    renamed = []
    for post in posts:
        link = post.get('link') or ''
        if not link:
            continue
        existing = known.get((post.get('source') or '', link))
        if existing and existing != post.get('id'):
            renamed.append((post.get('id'), existing))
            post['id'] = existing
    return renamed
