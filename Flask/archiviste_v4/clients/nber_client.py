# Flask/archiviste_v4/clients/nber_client.py
"""
Client pour NBER (National Bureau of Economic Research)
Utilise nber-cli (package Python) en primaire avec fallback HTTP brut.

Deux modes :
  1. Recherche temps-reel (search_by_period_theme) — pour OMEGA III-3
  2. Enrichissement continu (enrich_and_ingest) — Celery background,
     telecharge les PDFs et les injecte dans document_ingester

"L'histoire ne se repete pas, mais elle rime" — Mark Twain
"""

from typing import List, Dict, Any, Optional
import logging
import requests
import asyncio
import re
import os
from pathlib import Path
from .base_client import BaseArchiveClient, strip_html

logger = logging.getLogger(__name__)

# nber-cli disponible ?
try:
    from nber_cli import search_nber, get_nber, search_results, info
    from nber_cli import download_paper, download_multiple_papers
    NBER_CLI_AVAILABLE = True
    logger.info("[OK] nber-cli disponible — mode enrichi actif")
except ImportError:
    NBER_CLI_AVAILABLE = False
    logger.warning("[WARN] nber-cli non installe — fallback HTTP brut")

# Mots-cles de recherche pour l'enrichissement automatique continu
NBER_SEED_QUERIES = [
    'financial crisis contagion',
    'oil shock macroeconomic',
    'trade war sanctions tariff',
    'sovereign debt crisis',
    'currency crisis devaluation',
    'supply chain disruption',
    'geopolitical risk investment',
    'inflation monetary policy',
    'commodity price volatility',
    'banking crisis systemic risk',
    'capital flight emerging markets',
    'exchange rate regime collapse',
    'protectionism retaliation',
    'war economic impact',
    'energy security geopolitics',
    'sanctions economic warfare',
    'pandemic economic shock',
    'housing bubble crash',
    'gold standard monetary',
    'hyperinflation political instability',
]


class NBERClient(BaseArchiveClient):
    """Client NBER — nber-cli enrichi + fallback HTTP"""

    def __init__(self):
        super().__init__()
        # Fallback HTTP
        self.api_url = (
            "https://www.nber.org/api/v1/working_page_listing/"
            "contentType/working_paper/_/_/search"
        )
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (compatible; GeoPolAnalyzer/1.0; Research)',
            'Accept': 'application/json',
            'Referer': 'https://www.nber.org/papers',
        })
        self.request_delay = 0.8
        self.use_cli = NBER_CLI_AVAILABLE

    def get_source_name(self) -> str:
        return "nber"

    def get_reliability_score(self) -> float:
        return 0.93

    # ================================================================
    # INTERFACE ARCHIVISTE — recherche temps-reel (OMEGA III-3)
    # ================================================================

    async def search_by_period_theme(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int = 50
    ) -> List[Dict[str, Any]]:
        """Recherche NBER. Tente nber-cli, fallback HTTP si echec."""
        self._increment_request_count()

        try:
            if not self._validate_years(start_year, end_year):
                return []
            if end_year < 1973:
                return []

            logger.info(f"[NBER] Recherche: {keywords} ({start_year}-{end_year})")

            if self.use_cli:
                try:
                    return await self._search_via_cli(
                        start_year, end_year, keywords, max_results
                    )
                except Exception as e:
                    logger.warning(f"[NBER] nber-cli echec ({e}), fallback HTTP")

            return await self._search_via_http(
                start_year, end_year, keywords, max_results
            )

        except Exception as e:
            logger.error(f"[NBER] Erreur: {e}")
            self._increment_error_count()
            return []

    # ================================================================
    # nber-cli — recherche enrichie
    # ================================================================

    async def _search_via_cli(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int
    ) -> List[Dict[str, Any]]:
        """Recherche via nber-cli (abstracts + metadata enrichies)"""

        query_groups = self._build_query_groups(keywords)
        all_articles = []
        seen_ids = set()

        for query in query_groups:
            if len(all_articles) >= max_results:
                break

            results = await search_nber(query, per_page=100)
            payload = search_results(results)

            for paper in payload.get('results', []):
                paper_id = paper.get('url', '').split('/')[-1] if paper.get('url') else ''
                if not paper_id or paper_id in seen_ids:
                    continue
                seen_ids.add(paper_id)

                article = self._parse_cli_paper(paper, paper_id, keywords, start_year, end_year)
                if article:
                    all_articles.append(article)

            if len(query_groups) > 1:
                await asyncio.sleep(self.request_delay)

        logger.info(f"[NBER:cli] {len(all_articles)} papers trouves")
        return all_articles[:max_results]

    def _parse_cli_paper(
        self,
        paper: Dict,
        paper_id: str,
        keywords: List[str],
        start_year: int,
        end_year: int
    ) -> Optional[Dict[str, Any]]:
        """Convertit un resultat nber-cli en format Archiviste"""
        try:
            title = paper.get('title', '')
            if not title:
                return None

            abstract = paper.get('abstract', '')
            date_str = paper.get('date', '')
            authors = paper.get('authors', [])
            url = paper.get('url', '')

            year = self._extract_year(date_str)
            if not year or year < start_year - 3 or year > end_year + 3:
                return None

            search_text = f"{title} {abstract}".lower()
            keywords_found = [kw for kw in keywords if kw.lower() in search_text]
            relevance = self._score_relevance(title, abstract, keywords, keywords_found)

            full_url = f"https://www.nber.org/papers/{paper_id}" if not url.startswith('http') else url

            return {
                'id': f"nber_{paper_id}",
                'title': title[:300],
                'url': full_url,
                'date': f"{year}-01-01",
                'year': year,
                'newspaper': 'NBER Working Paper',
                'description': abstract[:800] if abstract else title,
                'source': 'nber',
                'relevance_score': relevance,
                'keywords_found': keywords_found,
                'metadata': {
                    'paper_code': paper_id,
                    'authors': authors[:10] if isinstance(authors, list) else [],
                    'type': 'working_paper',
                    'displaydate': date_str,
                    'via': 'nber-cli',
                }
            }
        except Exception as e:
            logger.debug(f"[NBER:cli] Erreur parsing: {e}")
            return None

    # ================================================================
    # ENRICHISSEMENT CONTINU — download PDF + ingestion
    # ================================================================

    async def enrich_and_ingest(
        self,
        queries: List[str] = None,
        max_papers_per_query: int = 20,
        download_dir: str = None,
        already_ingested: set = None,
    ) -> Dict[str, Any]:
        """
        Pipeline d'enrichissement continu :
        1. Recherche par seed queries
        2. Recupere les abstracts complets via get_nber()
        3. Telecharge les PDFs
        4. Retourne la liste des PDFs telecharges (ingestion par l'appelant)

        Concu pour etre appele par une tache Celery (queue data).
        """
        if not NBER_CLI_AVAILABLE:
            return {'status': 'skip', 'reason': 'nber-cli not installed'}

        queries = queries or NBER_SEED_QUERIES
        download_dir = download_dir or 'SOURCES/nber'
        dest = Path(download_dir)
        dest.mkdir(parents=True, exist_ok=True)

        already_ingested = already_ingested or set()
        stats = {
            'queries_run': 0,
            'papers_found': 0,
            'papers_new': 0,
            'pdfs_downloaded': 0,
            'pdfs_failed': 0,
            'enriched_papers': [],
        }

        for query in queries:
            try:
                results = await search_nber(query, per_page=100)
                payload = search_results(results)
                stats['queries_run'] += 1

                papers_in_query = payload.get('results', [])
                stats['papers_found'] += len(papers_in_query)

                # Filtrer les papers deja ingeres
                new_papers = []
                for p in papers_in_query[:max_papers_per_query]:
                    pid = p.get('url', '').split('/')[-1]
                    if pid and pid not in already_ingested:
                        new_papers.append(pid)

                if not new_papers:
                    continue

                stats['papers_new'] += len(new_papers)

                # Enrichir avec metadata complete (abstract long, topic, programs)
                for pid in new_papers:
                    try:
                        numeric_id = int(pid.replace('w', ''))
                        paper_detail = await get_nber(numeric_id)
                        paper_info = info(paper_detail)

                        stats['enriched_papers'].append({
                            'id': pid,
                            'title': paper_info.get('title', ''),
                            'authors': paper_info.get('authors', []),
                            'date': paper_info.get('date', ''),
                            'abstract': paper_info.get('abstract', ''),
                        })

                        # Throttle metadata requests
                        await asyncio.sleep(0.5)

                    except Exception as e:
                        logger.debug(f"[NBER:enrich] Skip metadata {pid}: {e}")

                # Batch download des PDFs
                try:
                    result = await download_multiple_papers(
                        new_papers,
                        dest,
                    )
                    stats['pdfs_downloaded'] += len(result.paths)
                    stats['pdfs_failed'] += len(result.failures)

                    for f in result.failures:
                        logger.debug(f"[NBER:dl] Echec {f.paper_id}: {f.error}")

                except Exception as e:
                    logger.warning(f"[NBER:dl] Batch download echec: {e}")

                # Throttle entre queries
                await asyncio.sleep(1.0)

            except Exception as e:
                logger.warning(f"[NBER:enrich] Query '{query}' echec: {e}")
                continue

        logger.info(
            f"[NBER:enrich] Termine — {stats['queries_run']} queries, "
            f"{stats['papers_new']} nouveaux, {stats['pdfs_downloaded']} PDFs"
        )
        return stats

    # ================================================================
    # FALLBACK HTTP — meme logique qu'avant
    # ================================================================

    async def _search_via_http(
        self,
        start_year: int,
        end_year: int,
        keywords: List[str],
        max_results: int
    ) -> List[Dict[str, Any]]:
        """Fallback HTTP brut si nber-cli indisponible"""

        query_groups = self._build_query_groups(keywords)
        all_articles = []
        seen_nids = set()

        for query in query_groups:
            if len(all_articles) >= max_results:
                break

            papers = await self._http_api_call(query)

            for paper in papers:
                nid = paper.get('nid')
                if nid and nid not in seen_nids:
                    seen_nids.add(nid)
                    article = self._parse_http_paper(paper, keywords, start_year, end_year)
                    if article:
                        all_articles.append(article)

            if len(query_groups) > 1:
                await asyncio.sleep(self.request_delay)

        logger.info(f"[NBER:http] {len(all_articles)} papers trouves")
        return all_articles[:max_results]

    async def _http_api_call(self, query: str) -> List[Dict]:
        """Appel HTTP brut a l'API NBER"""
        params = {'page': 1, 'perPage': 50, 'q': query}

        try:
            response = await asyncio.to_thread(
                self.session.get,
                self.api_url,
                params=params,
                timeout=15,
                allow_redirects=True,
            )

            if response.status_code != 200:
                logger.warning(f"[NBER:http] HTTP {response.status_code}")
                return []

            data = response.json()
            if isinstance(data, list):
                return data
            elif isinstance(data, dict):
                return data.get('results', data.get('items', []))
            return []

        except Exception as e:
            logger.warning(f"[NBER:http] Erreur: {e}")
            return []

    def _parse_http_paper(
        self,
        paper: Dict,
        keywords: List[str],
        start_year: int,
        end_year: int
    ) -> Optional[Dict[str, Any]]:
        """Parse un paper depuis l'API HTTP brute"""
        try:
            title = strip_html(paper.get('title', ''))
            if not title:
                return None

            abstract = strip_html(paper.get('abstract', ''))
            url_path = paper.get('url', '')
            nid = paper.get('nid', '')

            paper_code = ''
            if url_path:
                match = re.search(r'/(w\d+)', url_path)
                if match:
                    paper_code = match.group(1)

            year = self._extract_year(paper.get('displaydate', ''))
            if not year or year < start_year - 3 or year > end_year + 3:
                return None

            authors_raw = paper.get('authors', [])
            authors = []
            if isinstance(authors_raw, list):
                for a in authors_raw:
                    name = strip_html(str(a))
                    if name:
                        authors.append(name)

            search_text = f"{title} {abstract}".lower()
            keywords_found = [kw for kw in keywords if kw.lower() in search_text]
            relevance = self._score_relevance(title, abstract, keywords, keywords_found)

            full_url = f"https://www.nber.org{url_path}" if url_path.startswith('/') else url_path

            return {
                'id': f"nber_{paper_code or nid}",
                'title': title[:300],
                'url': full_url,
                'date': f"{year}-01-01",
                'year': year,
                'newspaper': 'NBER Working Paper',
                'description': abstract[:800] if abstract else title,
                'source': 'nber',
                'relevance_score': relevance,
                'keywords_found': keywords_found,
                'metadata': {
                    'paper_code': paper_code,
                    'nber_nid': nid,
                    'authors': authors[:10],
                    'type': 'working_paper',
                    'displaydate': paper.get('displaydate', ''),
                    'via': 'http-fallback',
                }
            }
        except Exception as e:
            logger.debug(f"[NBER:http] Erreur parsing: {e}")
            return None

    # ================================================================
    # UTILITAIRES PARTAGES
    # ================================================================

    def _extract_year(self, displaydate: str) -> Optional[int]:
        """Extrait l'annee depuis 'March 2008', '2022/05/02' ou '2008'"""
        if not displaydate:
            return None
        match = re.search(r'(\d{4})', str(displaydate))
        if match:
            year = int(match.group(1))
            if 1970 <= year <= 2030:
                return year
        return None

    def _score_relevance(
        self,
        title: str,
        abstract: str,
        keywords: List[str],
        keywords_found: List[str]
    ) -> float:
        """Score de pertinence 0.0-1.0"""
        if not keywords_found:
            return 0.15

        title_lower = title.lower()
        match_ratio = len(keywords_found) / max(len(keywords), 1)
        score = 0.3 + (match_ratio * 0.3)

        title_matches = sum(1 for kw in keywords_found if kw.lower() in title_lower)
        score += title_matches * 0.15

        if len(abstract) > 500:
            score += 0.05

        return round(min(score, 1.0), 3)

    def _build_query_groups(self, keywords: List[str]) -> List[str]:
        """Groupes de requetes optimises"""
        if not keywords:
            return []

        queries = []
        main_query = ' '.join(keywords[:4])
        queries.append(main_query)

        if len(keywords) > 4:
            for i in range(4, len(keywords), 2):
                pair = keywords[i:i+2]
                if pair:
                    queries.append(' '.join(pair))

        return queries[:5]
