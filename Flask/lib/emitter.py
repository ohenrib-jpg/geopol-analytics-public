"""
Émetteur d'un article : pays de son domaine et langue mesurée de son texte (décision de l'auteur du 28/10/2026).

Ces indices ne rattachent jamais un article à un pays : le contenu de l'article décide. Ils départagent seulement un nom
que l'article laisse ambigu (« Georgia » : la Géorgie ou l'État américain), parce que la presse locale omet la précision
que la presse internationale donne. Il en faut deux qui concordent ; sinon, le lieu reste absent.

- Pays de l'émetteur : le pays déclaré du flux (`rss_feeds.country`, code ISO de son édition, renseigné dans la
  configuration des flux ou par le Politico-Meter), sinon l'extension nationale du domaine du flux (.ge, .fr, .co.uk,
  .com.br). Un domaine générique (.com, .org) ne dit rien, ni une extension nationale détournée en marque (.io, .ly des
  raccourcisseurs, .tv, .ai...). Un flux non renseigné n'a pas de pays déclaré.
  La colonne `language` des flux n'est pas lue : 809 des 829 flux actifs portent la valeur par défaut `fr` (relevé du
  28/10/2026), ce n'est pas une mesure.
- Langue mesurée : `langdetect` (déjà utilisé par l'analyse de sentiment et le module social) sur le titre et le
  résumé, retenue seulement si sa probabilité atteint `MIN_PROB`. Essai du 28/10/2026 : sur un titre seul, « Brazil
  votes today… » sortait italien (0,86) et « Odessa, Texas… » afrikaans ; avec le résumé, anglais (1,0).
- spaCy (fr_core_news_lg, installé) n'est pas utilisé : même essai, « Georgia » y est une personne, « Brazil » une
  entité diverse, « Turkey » n'est pas reconnu ; le modèle anglais ne départage pas la Géorgie de l'État américain.
"""

import logging
import os
import re
import time
from typing import Dict, Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

MIN_PROB = 0.95
MIN_CHARS = 40

# Extensions nationales employées comme marques ou par des services mondiaux : elles ne disent pas le pays
VANITY_TLDS = {'io', 'ly', 'tv', 'ai', 'me', 'co', 'fm', 'to', 'cc', 'ws', 'gg', 'la', 'sh', 'so', 'am', 'im', 'eu',
               'su'}
TLD_COUNTRY = {'uk': 'GB'}                  # .uk : le Royaume-Uni (code ISO GB)
# Relais et hébergeurs : leur domaine n'est pas celui de l'éditeur (relevé des conflits du 29/10/2026 : conseil-etat.fr lu
# par morss.it, Radio Classique hébergée par audiomeans.fr, un pont rss-bridge, un profil Mastodon)
HOSTING_HOSTS = {'feeds.audiomeans.fr', 'feeds.acast.com', 'anchor.fm', 'rss.app', 'fetchrss.com', 'politepol.com',
                 'feeds.feedburner.com'}
DECLARED_TTL = 600                          # pays déclarés des flux relus toutes les 10 minutes
_declared: Dict[str, object] = {'at': 0.0, 'map': None}


def tld_country(url: Optional[str]) -> Optional[str]:
    """Pays de l'extension nationale du domaine, ou None (domaine générique, extension détournée, adresse illisible)."""
    parsed = urlparse(url or '')
    inner = re.search(r'https?:/+.+', parsed.path)   # adresse dans le chemin, pas dans une requête de recherche
    if inner and parsed.hostname:
        return tld_country(re.sub(r'^(https?:)/+', r'\1//', inner.group(0)))   # relais : le domaine de la source
    host = (parsed.hostname or '').lower().rstrip('.')
    if not host or '.' not in host or host in HOSTING_HOSTS or 'rss-bridge' in (host + parsed.path) \
            or parsed.path.startswith('/@'):
        return None                                  # hébergeur, pont ou profil d'une instance : pas l'éditeur
    tld = host.rsplit('.', 1)[1]
    if len(tld) != 2 or not tld.isalpha() or tld in VANITY_TLDS:
        return None
    return TLD_COUNTRY.get(tld, tld.upper())


def _key(url: Optional[str]) -> str:
    return (url or '').strip().rstrip('/')


def _load_declared() -> Optional[Dict[str, str]]:
    """{adresse du flux: pays déclaré} depuis PostgreSQL, ou None si la base est illisible."""
    db_url = os.environ.get('DATABASE_URL', '')
    if 'postgresql' not in db_url:
        return None
    try:
        import psycopg2
        conn = psycopg2.connect(db_url, connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT url, country FROM rss_feeds WHERE country IS NOT NULL AND country <> ''")
                return {_key(url): str(cc).strip().upper() for url, cc in cur.fetchall()}
        finally:
            conn.close()
    except Exception as e:
        logger.warning('[EMITTER] pays déclarés des flux illisibles : %s', e)
        return None


def declared_country(url: Optional[str]) -> Optional[str]:
    """Pays déclaré du flux (code ISO à deux lettres), ou None : flux non renseigné, valeur illisible, base absente."""
    now = time.monotonic()
    if _declared['map'] is None or now - float(_declared['at']) > DECLARED_TTL:
        loaded = _load_declared()
        _declared['at'] = now
        if loaded is not None or _declared['map'] is None:
            _declared['map'] = loaded or {}
    from Flask.lib.feed_countries import country_error
    cc = (_declared['map'] or {}).get(_key(url))
    return cc if cc and country_error(cc) is None else None      # EU (un bloc) ou un code hors ISO : aucun pays


def emitter_country(url: Optional[str]) -> Optional[str]:
    """Pays de l'émetteur : le pays déclaré du flux, sinon l'extension nationale de son domaine, sinon None."""
    return declared_country(url) or tld_country(url)


def _detect(text: str):
    """[(langue, probabilité)] par langdetect, ou None s'il n'est pas installé."""
    try:
        from langdetect import DetectorFactory, detect_langs
    except ImportError:
        return None
    DetectorFactory.seed = 0                # résultat reproductible
    try:
        return [(c.lang, c.prob) for c in detect_langs(text)]
    except Exception:
        return []


def language(text: Optional[str]) -> Optional[str]:
    """Langue mesurée du texte (code ISO 639-1), ou None : texte trop court, détecteur absent ou incertain."""
    text = re.sub(r'\s+', ' ', text or '').strip()[:1000]
    if len(text) < MIN_CHARS:
        return None
    found = _detect(text)
    if not found:
        return None
    lang, prob = max(found, key=lambda x: x[1])
    return lang.split('-')[0] if prob >= MIN_PROB else None
