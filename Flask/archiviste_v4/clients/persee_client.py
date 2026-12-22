# Flask/archiviste_v4/clients/persee_client.py
"""
Client Persee.fr pour l'Archiviste -- 400k+ articles academiques francais.

Persee = patrimoine scientifique francais numerise. 1.1M publications, accas libre.
Collections cles : Annales (Braudel/Bloch, proto-cliodynamique), Politique etrangere,
Revue economique, Population, Revue Tiers Monde, etc.

Deux canaux d'acces :
  1. OAI-PMH (oai.persee.fr) -- catalogue structure par discipline
     Sets : discipline-106 (Economie), discipline-111 (Histoire),
            discipline-119 (Sci.Politique), discipline-104 (Demographie)
  2. Scrape HTML div.text -- texte OCR integral sur chaque page /doc/

Pipeline :
  OAI-PMH ListRecords(set, resumptionToken)
    -> Pour chaque article : GET /doc/{id}
      -> Extraire div.text + meta citation_*
        -> ingest_text_article()

Licence : CC BY-NC-SA 3.0 (metadonnees CC BY-SA 3.0)
"""

from typing import List, Dict, Any, Optional
import logging
import requests
import re
import os
import time
import hashlib
import xml.etree.ElementTree as ET
from datetime import datetime

from .base_client import BaseArchiveClient, strip_html

logger = logging.getLogger(__name__)

# OAI-PMH endpoint
OAI_BASE = 'https://oai.persee.fr/oai'
DOC_BASE = 'https://www.persee.fr/doc'

# Disciplines cibles pour notre approche cliodynamique
DISCIPLINES = {
    'economie': 'persee:discipline-106:doc',
    'histoire': 'persee:discipline-111:doc',
    'science_politique': 'persee:discipline-119:doc',
    'demographie': 'persee:discipline-104:doc',
}

# OAI-PMH XML namespace
OAI_NS = {
    'oai': 'http://www.openarchives.org/OAI/2.0/',
    'dc': 'http://purl.org/dc/elements/1.1/',
}


class PerseeClient(BaseArchiveClient):
    """Client Persee.fr -- OAI-PMH + scrape HTML texte integral"""

    def __init__(self):
        self.source_name = 'persee'
        self.reliability_score = 0.92  # academique, peer-reviewed
        super().__init__()
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics-Archiviste/1.0 (research; contact@geopolanalytics.fr)',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9',
        })
        self._rate_delay = 2.0  # secondes entre requetes (politesse)

    def get_source_name(self) -> str:
        return self.source_name

    def get_reliability_score(self) -> float:
        return self.reliability_score

    def _rate_limit(self):
        """Delai entre requetes pour ne pas surcharger Persee."""
        time.sleep(self._rate_delay)

    # ── OAI-PMH : catalogue structure ──────────────────────────────

    def oai_list_records(self, discipline: str = 'economie',
                         resumption_token: str = None,
                         max_records: int = 30) -> Dict[str, Any]:
        """Liste les articles via OAI-PMH pour une discipline.

        Args:
            discipline: cle dans DISCIPLINES (economie, histoire, etc.)
            resumption_token: token de pagination OAI-PMH (reprend ou on en etait)
            max_records: nombre max d'articles a retourner dans ce batch

        Returns:
            {
                'articles': [{id, title, author, year, doi, url, pages, type}, ...],
                'resumption_token': str or None,
                'complete_list_size': int or None,
            }
        """
        try:
            # Construire l'URL manuellement pour eviter l'encodage des ':'
            # requests encode set=persee:discipline-106:doc en persee%3A...
            # ce qui provoque un 400 cote OAI-PMH
            if resumption_token:
                url = f"{OAI_BASE}?verb=ListRecords&resumptionToken={resumption_token}"
            else:
                oai_set = DISCIPLINES.get(discipline, DISCIPLINES['economie'])
                url = f"{OAI_BASE}?verb=ListRecords&set={oai_set}&metadataPrefix=oai_dc"

            # Utiliser requests.get() brut (pas self.session)
            # Le Session a des headers Accept HTML qui cassent l'OAI-PMH XML
            resp = requests.get(url, timeout=30, headers={
                'User-Agent': 'GEOPOL-Analytics-Archiviste/1.0',
                'Accept': 'application/xml, text/xml',
            })
            if resp.status_code != 200:
                logger.error("[PERSEE:oai] HTTP %d — body: %s", resp.status_code, resp.text[:500])
            resp.raise_for_status()

            root = ET.fromstring(resp.content)

            articles = []
            for record in root.findall('.//oai:record', OAI_NS):
                article = self._parse_oai_record(record)
                if article:
                    articles.append(article)
                if len(articles) >= max_records:
                    break

            # Extraire le resumptionToken
            token_el = root.find('.//oai:resumptionToken', OAI_NS)
            next_token = None
            complete_size = None
            if token_el is not None:
                next_token = token_el.text
                if token_el.get('completeListSize'):
                    complete_size = int(token_el.get('completeListSize'))

            return {
                'articles': articles,
                'resumption_token': next_token,
                'complete_list_size': complete_size,
            }

        except Exception as e:
            logger.error("[PERSEE:oai] Erreur ListRecords: %s", e)
            return {'articles': [], 'resumption_token': None, 'complete_list_size': None}

    def _parse_oai_record(self, record) -> Optional[Dict[str, Any]]:
        """Parse un record OAI-PMH en dict article."""
        try:
            header = record.find('oai:header', OAI_NS)
            if header is None:
                return None

            # Skip deleted records
            if header.get('status') == 'deleted':
                return None

            identifier = header.findtext('oai:identifier', '', OAI_NS)
            if not identifier:
                return None

            metadata = record.find('.//oai:metadata', OAI_NS)
            if metadata is None:
                return None

            # Extraire les champs Dublin Core
            dc = metadata.find('.//{http://www.openarchives.org/OAI/2.0/oai_dc/}dc')
            if dc is None:
                # Essayer sans namespace prefix
                dc = metadata

            def dc_text(tag):
                el = dc.find(f'{{{OAI_NS["dc"]}}}{tag}')
                if el is None:
                    # Chercher aussi sans namespace
                    el = dc.find(tag)
                return el.text.strip() if el is not None and el.text else ''

            def dc_texts(tag):
                els = dc.findall(f'{{{OAI_NS["dc"]}}}{tag}')
                if not els:
                    els = dc.findall(tag)
                return [el.text.strip() for el in els if el.text]

            title = dc_text('title')
            if not title:
                return None

            # Construire l'URL Persee depuis l'identifiant OAI
            # oai:persee:article/ahess_0003-441x_1929_num_1_1_1032
            # -> https://www.persee.fr/doc/ahess_0003-441x_1929_num_1_1_1032
            doc_id = identifier.replace('oai:persee:article/', '')
            url = f"{DOC_BASE}/{doc_id}"

            creators = dc_texts('creator')
            author = creators[0] if creators else ''

            year = dc_text('date')

            # DOI depuis identifier Dublin Core
            identifiers = dc_texts('identifier')
            doi = ''
            for ident in identifiers:
                if '10.3406' in ident:
                    doi = ident
                    break

            # Type d'article
            types = dc_texts('type')
            article_type = types[0] if types else 'article'

            # Description (resume si disponible)
            descriptions = dc_texts('description')
            description = descriptions[0] if descriptions else ''

            return {
                'id': doc_id,
                'oai_identifier': identifier,
                'title': title,
                'author': author,
                'year': year,
                'doi': doi,
                'url': url,
                'type': article_type,
                'description': description,
            }

        except Exception as e:
            logger.debug("[PERSEE:oai] Skip record: %s", e)
            return None

    # ── Scrape HTML : texte integral ──────────────────────────────

    def fetch_article_text(self, url: str) -> Optional[Dict[str, Any]]:
        """Scrape le texte integral d'un article Persee.

        Le texte OCR est dans un <div class="text"> cache sur la page.
        Les metadonnees sont dans les meta tags citation_*.

        Returns:
            {
                'text': str,       # texte integral OCR
                'title': str,
                'author': str,
                'year': str,
                'doi': str,
                'journal': str,
                'pages': str,
                'volume': str,
                'issue': str,
            }
        """
        try:
            self._rate_limit()
            resp = self.session.get(url, timeout=30)
            resp.raise_for_status()

            return self._parse_article_html(resp.text, url)

        except Exception as e:
            logger.warning("[PERSEE:scrape] Erreur %s: %s", url[-60:], e)
            return None

    def _parse_article_html(self, html: str, url: str = '') -> Optional[Dict[str, Any]]:
        """Parse le HTML d'une page article Persee.

        Extrait:
        - div.text => texte OCR integral
        - meta citation_* => metadonnees structurees
        """
        # Extraire les meta tags citation_*
        meta_pattern = re.compile(
            r'<meta\s+name="(citation_\w+)"\s+content="([^"]*)"',
            re.IGNORECASE
        )
        metas = {}
        for match in meta_pattern.finditer(html):
            key = match.group(1)
            value = match.group(2).strip()
            if key not in metas:  # garder la premiere occurrence
                metas[key] = value

        # Extraire le texte depuis div.text
        text = ''
        text_match = re.search(
            r'<div[^>]*class="[^"]*\btext\b[^"]*"[^>]*>(.*?)</div>',
            html,
            re.DOTALL | re.IGNORECASE
        )
        if text_match:
            raw_text = text_match.group(1)
            # Nettoyer le HTML
            text = strip_html(raw_text).strip()

        if not text or len(text) < 100:
            return None

        return {
            'text': text,
            'title': metas.get('citation_title', ''),
            'author': metas.get('citation_author', ''),
            'year': metas.get('citation_year', ''),
            'doi': metas.get('citation_doi', ''),
            'journal': metas.get('citation_journal_title', ''),
            'pages': f"{metas.get('citation_firstpage', '')}-{metas.get('citation_lastpage', '')}",
            'volume': metas.get('citation_volume', ''),
            'issue': metas.get('citation_issue', ''),
        }

    # ── Interface BaseArchiveClient ───────────────────────────────

    async def search_by_period_theme(self, start_year: int, end_year: int,
                                     keywords: List[str],
                                     max_results: int = 10) -> List[Dict[str, Any]]:
        """Recherche d'articles Persee par periode et theme.

        Utilise l'OAI-PMH pour lister puis filtre par mots-cles.
        Note: recherche limitee car OAI-PMH n'a pas de full-text search.
        Pour la recherche semantique, utiliser les articles deja ingeres
        dans document_content via les requetes SQL standard.
        """
        results = []

        # Iterer sur les disciplines
        for discipline in DISCIPLINES:
            data = self.oai_list_records(discipline=discipline, max_records=100)

            for article in data.get('articles', []):
                # Année de publication : un article savant récent traite de toutes les
                # époques, elle ne filtre donc pas la période
                try:
                    year = int(article.get('year', '0')) or None
                except (ValueError, TypeError):
                    year = None

                # Matching keywords dans titre ou description
                title_lower = article.get('title', '').lower()
                desc_lower = article.get('description', '').lower()
                combined = title_lower + ' ' + desc_lower

                score = sum(1 for kw in keywords if kw.lower() in combined)
                if score > 0:
                    results.append({
                        'id': article.get('doi') or article['url'],
                        'title': article['title'],
                        'author': article.get('author', ''),
                        'year': year,
                        'url': article['url'],
                        'doi': article.get('doi', ''),
                        'description': article.get('description', ''),
                        'newspaper': 'Persée',
                        'source': 'persee',
                        'keywords_found': [kw for kw in keywords if kw.lower() in combined],
                        'relevance_score': score / len(keywords),
                    })

                if len(results) >= max_results:
                    break

        results.sort(key=lambda x: x.get('relevance_score', 0), reverse=True)
        return results[:max_results]

    async def enrich_and_ingest(self, db, discipline: str = 'economie',
                                resumption_token: str = None,
                                batch_size: int = 30,
                                already_ingested: set = None) -> Dict[str, Any]:
        """Pipeline complet : OAI-PMH -> scrape texte -> ingestion.

        Args:
            db: ArchivisteDatabaseV4
            discipline: discipline a traiter
            resumption_token: token OAI pour reprendre
            batch_size: nombre d'articles a traiter
            already_ingested: set de source_file deja connus

        Returns:
            {
                'articles_ingested': int,
                'sections_added': int,
                'next_token': str or None,
                'discipline': str,
            }
        """
        from Flask.archiviste_v4.core.document_ingester import ingest_text_article

        if already_ingested is None:
            already_ingested = set()

        # Phase 1 : lister les articles via OAI
        data = self.oai_list_records(
            discipline=discipline,
            resumption_token=resumption_token,
            max_records=batch_size * 2,  # marge car certains seront skips
        )

        articles = data.get('articles', [])
        next_token = data.get('resumption_token')

        total_ingested = 0
        total_sections = 0

        for article in articles:
            if total_ingested >= batch_size:
                break

            doc_id = article['id']
            source_key = f"persee:{doc_id}"

            # Skip si deja ingere
            if doc_id in already_ingested:
                continue

            # Phase 2 : scraper le texte integral
            text_data = self.fetch_article_text(article['url'])
            if not text_data or not text_data.get('text'):
                continue

            # Phase 3 : ingerer
            n_sections = ingest_text_article(
                db,
                document_id=doc_id,
                source_file=source_key,
                text=text_data['text'],
                title=text_data.get('title', article.get('title', '')),
            )

            if n_sections > 0:
                total_ingested += 1
                total_sections += n_sections
                already_ingested.add(doc_id)

        return {
            'articles_ingested': total_ingested,
            'sections_added': total_sections,
            'next_token': next_token,
            'discipline': discipline,
        }
