"""
web_fetcher.py — DS_Agent / EMMA Intelligence Platform

Fetch proactif depuis Internet (urllib only, zéro dépendance externe).
Récupère des données de GDELT et de flux RSS mondiaux avant qu'elles
n'arrivent dans les pipelines RSS d'EMMA — accélère la mise à jour.

Usage:
    from web_fetcher import fetch_gdelt, fetch_multi_rss, fetch_topic

    articles = fetch_topic("Ukraine ceasefire")
    # [{'title': '...', 'content': '...', 'link': '...', 'pub_date': '...', 'feed_url': '...'}, ...]
"""

import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET
import json
import re
import logging
from html import unescape
from datetime import datetime

logger = logging.getLogger(__name__)

_TIMEOUT     = 8.0
_UA          = 'Mozilla/5.0 (EMMA-DS-Agent/1.0; +geopolitics-research)'
_MAX_RESULTS = 20

# ── Sources RSS mondiales ────────────────────────────────────────────
RSS_SOURCES = [
    {
        'name': 'Reuters World',
        'url': 'https://feeds.reuters.com/Reuters/worldNews',
        'lang': 'en',
        'region': 'global'
    },
    {
        'name': 'BBC World',
        'url': 'http://feeds.bbci.co.uk/news/world/rss.xml',
        'lang': 'en',
        'region': 'global'
    },
    {
        'name': 'Al Jazeera',
        'url': 'https://www.aljazeera.com/xml/rss/all.xml',
        'lang': 'en',
        'region': 'middle_east'
    },
    {
        'name': 'France24 EN',
        'url': 'https://www.france24.com/en/rss',
        'lang': 'en',
        'region': 'europe'
    },
    {
        'name': 'Le Monde',
        'url': 'https://www.lemonde.fr/rss/une.xml',
        'lang': 'fr',
        'region': 'europe'
    },
    {
        'name': 'DW World',
        'url': 'https://rss.dw.com/rdf/rss-en-world',
        'lang': 'en',
        'region': 'global'
    },
    {
        'name': 'RTBF Info',
        'url': 'https://www.rtbf.be/info/rss',
        'lang': 'fr',
        'region': 'europe'
    },
    {
        'name': 'NPR World',
        'url': 'https://feeds.npr.org/1004/rss.xml',
        'lang': 'en',
        'region': 'global'
    },
]


# ── Utilitaires ──────────────────────────────────────────────────────

def _strip_html(text: str) -> str:
    """Nettoie le HTML d'un texte RSS."""
    text = re.sub(r'<!\[CDATA\[|\]\]>', '', text)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = unescape(text)
    return re.sub(r'\s+', ' ', text).strip()


def _parse_feed_date(entry_date_str: str) -> str:
    """Tente de parser une date RSS en ISO format."""
    if not entry_date_str:
        return datetime.utcnow().isoformat()

    # Formats RSS courants
    for fmt in [
        '%a, %d %b %Y %H:%M:%S %z',
        '%a, %d %b %Y %H:%M:%S GMT',
        '%Y-%m-%dT%H:%M:%S%z',
        '%Y-%m-%dT%H:%M:%SZ',
        '%Y-%m-%d %H:%M:%S',
        '%Y-%m-%d',
    ]:
        try:
            dt = datetime.strptime(entry_date_str.strip(), fmt)
            return dt.isoformat()
        except ValueError:
            continue

    return datetime.utcnow().isoformat()


# ── GDELT ────────────────────────────────────────────────────────────

def fetch_gdelt(query: str, max_results: int = 20, lang: str = 'english') -> list[dict]:
    """
    Interroge l'API GDELT v2 (Event database / ARTICLES table).

    Args:
        query:       requête de recherche (ex: "Ukraine ceasefire")
        max_results: nombre max d'articles
        lang:        langue des résultats

    Returns:
        Liste de dicts: [{'title', 'content', 'link', 'pub_date', 'feed_url', 'source'}, ...]
    """
    params = urllib.parse.urlencode({
        'query':    query,
        'mode':     'artlist',
        'maxrecords': max_results,
        'format':   'json',
        'timespan': 6,       # 6 heures
        'sort':     'datedesc',
        'lang':     lang,
    })

    url = f"https://api.gdeltproject.org/api/v2/doc/doc?{params}"

    try:
        req = urllib.request.Request(url, headers={'User-Agent': _UA})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            raw = resp.read().decode('utf-8', errors='replace')

        data = json.loads(raw)
        articles_raw = data.get('articles', [])

        articles = []
        for item in articles_raw[:max_results]:
            title    = item.get('title', '').strip()
            url_link = item.get('url', '').strip()
            seendate = item.get('seendate', '')
            domain   = item.get('domain', '')

            if not title or not url_link:
                continue

            # Convertir GDELT date (YYYYMMDDTHHMMSS) → ISO
            pub_date = datetime.utcnow().isoformat()
            if seendate:
                try:
                    dt = datetime.strptime(seendate, '%Y%m%dT%H%M%SZ')
                    pub_date = dt.isoformat()
                except ValueError:
                    pass

            articles.append({
                'title':    title,
                'content':  '',  # GDELT API ne fournit pas le body
                'link':     url_link,
                'pub_date': pub_date,
                'feed_url': f'gdelt://{domain}' if domain else 'gdelt://api',
                'source':   'GDELT',
            })

        logger.info('[GDELT] %d articles pour "%s"', len(articles), query[:40])
        return articles

    except urllib.error.HTTPError as e:
        logger.warning('[GDELT] HTTP %d: %s', e.code, e.reason)
        return []
    except urllib.error.URLError as e:
        logger.warning('[GDELT] URL error: %s', e.reason)
        return []
    except json.JSONDecodeError:
        logger.warning('[GDELT] Réponse non-JSON')
        return []
    except Exception as e:
        logger.warning('[GDELT] Erreur: %s', e)
        return []


# ── RSS ──────────────────────────────────────────────────────────────

def fetch_single_rss(source: dict, timeout: float = 5.0) -> list[dict]:
    """
    Fetch un seul flux RSS et retourne les entrées normalisées.

    Args:
        source:  dict avec keys: name, url, lang, region
        timeout: timeout HTTP en secondes

    Returns:
        Liste de dicts normalisés
    """
    articles = []

    try:
        req = urllib.request.Request(source['url'], headers={'User-Agent': _UA})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode('utf-8', errors='replace')

        # Parser XML — gérer les namespace RSS variants
        root = ET.fromstring(raw)

        # Détecter le type de flux
        items = root.findall('.//item')
        if not items:
            items = root.findall('.//{http://www.w3.org/2005/Atom}entry')

        for item in items[:10]:  # max 10 par source
            title_el = item.find('title')
            link_el  = item.find('link')
            date_el  = item.find('pubDate')
            desc_el  = item.find('description')
            content_el = item.find('{http://www.w3.org/2005/Atom}content')

            title = title_el.text if title_el is not None and title_el.text else ''
            title = _strip_html(title)

            link = ''
            if link_el is not None:
                link = (link_el.text or link_el.get('href', '')).strip()

            pub_date = date_el.text if date_el is not None else ''

            # Contenu : description ou content, puis nettoyage HTML
            content = ''
            if content_el is not None and content_el.text:
                content = _strip_html(content_el.text)
            elif desc_el is not None and desc_el.text:
                content = _strip_html(desc_el.text)

            if not title or not link:
                continue

            articles.append({
                'title':    title[:500],
                'content':  content[:3000],
                'link':     link,
                'pub_date': _parse_feed_date(pub_date),
                'feed_url': source['url'],
                'source':   source['name'],
                'lang':     source.get('lang', 'en'),
                'region':   source.get('region', 'global'),
            })

        logger.info('[RSS][%s] %d articles', source['name'], len(articles))

    except ET.ParseError as e:
        logger.warning('[RSS][%s] Erreur XML: %s', source['name'], e)
    except urllib.error.URLError as e:
        logger.warning('[RSS][%s] Erreur réseau: %s', source['name'], e.reason)
    except Exception as e:
        logger.warning('[RSS][%s] Erreur: %s', source['name'], e)

    return articles


def fetch_multi_rss(
    topic: str = None,
    sources: list[dict] = None,
    max_per_source: int = 5
) -> list[dict]:
    """
    Fetch plusieurs flux RSS et retourne les entrées.

    Si topic est fourni, filtre les articles dont le titre ou le contenu
    contiennent les mots du topic (match partiel, ≥1 mot).

    Args:
        topic:           topic de filtrage (optionnel)
        sources:         liste de sources RSS (défaut: RSS_SOURCES)
        max_per_source:  max articles par source

    Returns:
        Liste de dicts normalisés
    """
    sources = sources or RSS_SOURCES
    all_articles = []

    for source in sources:
        articles = fetch_single_rss(source)
        all_articles.extend(articles[:max_per_source])

    # Filtrage par topic si fourni
    if topic:
        keywords = [w.lower() for w in topic.split() if len(w) > 2]
        if keywords:
            filtered = []
            for art in all_articles:
                searchable = (art['title'] + ' ' + art.get('content', '')).lower()
                if any(kw in searchable for kw in keywords):
                    filtered.append(art)
            all_articles = filtered
            logger.info('[RSS-FILTER] %d/%d articles matchent "%s"',
                        len(filtered), len(all_articles) + len(filtered), topic[:40])

    return all_articles


# ── Fetch combiné ────────────────────────────────────────────────────

def fetch_topic(
    topic: str,
    max_gdelt: int = 15,
    max_rss: int = 15
) -> list[dict]:
    """
    Fetch combiné GDELT + RSS pour un topic, avec dedup par URL.

    Args:
        topic:     requête de recherche
        max_gdelt: max articles GDELT
        max_rss:   max articles RSS total

    Returns:
        Liste de dicts combinés, dédupliqués, triés par date
    """
    # Fetch en parallèle conceptuel (séquentiel mais rapide)
    gdelt_articles = fetch_gdelt(topic, max_results=max_gdelt)
    rss_articles   = fetch_multi_rss(topic=topic, max_per_source=max_rss // len(RSS_SOURCES) + 1)

    # Dedup par URL
    seen_urls = set()
    combined = []

    for art in gdelt_articles + rss_articles:
        url = art.get('link', '')
        if not url:
            continue
        # Normaliser l'URL (strip trailing slash, lowercase host)
        normalized = url.rstrip('/').lower()
        if normalized in seen_urls:
            continue
        seen_urls.add(normalized)
        combined.append(art)

    # Trier par date (plus récent en premier)
    combined.sort(key=lambda a: a.get('pub_date', ''), reverse=True)

    logger.info('[FETCH-TOPIC] "%s" → %d GDELT + %d RSS = %d uniques',
                topic[:40], len(gdelt_articles), len(rss_articles), len(combined))

    return combined[:_MAX_RESULTS]


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='[%(levelname)s] %(message)s')

    # Test rapide
    print("=== Test GDELT ===")
    gdelt = fetch_gdelt("Ukraine", max_results=3)
    for a in gdelt[:3]:
        print(f"  [{a['source']}] {a['title'][:80]}")

    print("\n=== Test RSS (3 sources) ===")
    rss = fetch_multi_rss(sources=RSS_SOURCES[:3], max_per_source=2)
    for a in rss[:3]:
        print(f"  [{a['source']}] {a['title'][:80]}")

    print("\n=== Test fetch_topic ===")
    combined = fetch_topic("Middle East conflict", max_gdelt=5, max_rss=5)
    for a in combined[:5]:
        print(f"  [{a['source']}] {a['title'][:80]}")
