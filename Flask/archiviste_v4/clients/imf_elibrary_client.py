# Flask/archiviste_v4/clients/imf_elibrary_client.py
"""
Client IMF eLibrary pour l'Archiviste — catalogue Excel 27k+ publications.

Strategie :
  1. Catalogue local (Excel telecharge hebdo) — recherche instantanee
  2. Matching JEL codes + keywords → scoring pertinence
  3. Enrichissement continu : dl Excel + PDFs cibles → document_ingester

Pas d'API REST pour les publications IMF : le fichier Excel
IMF_Main_MetaData.xlsx (mis a jour hebdo) est la seule source exhaustive.

"The curious task of economics is to demonstrate to men how little
they really know about what they imagine they can design." — Hayek
"""

from typing import List, Dict, Any, Optional, Set
import logging
import os
import re
import asyncio
import requests
from pathlib import Path
from datetime import datetime

from .base_client import BaseArchiveClient, strip_html

logger = logging.getLogger(__name__)

# Tentative openpyxl (lecture Excel)
try:
    import openpyxl
    OPENPYXL_AVAILABLE = True
except ImportError:
    OPENPYXL_AVAILABLE = False
    logger.warning("[WARN] openpyxl non installe — IMF eLibrary desactive")

# Categories pertinentes pour l'intelligence economique
IMF_RELEVANT_CATEGORIES = {
    'IMF Working Papers',
    'Policy Papers',
    'Staff Discussion Notes',
    'Occasional Papers',
    'IMF Staff Papers',
    'Departmental Papers',
    'Books',
    'Economic Issues',
    'World Economic Outlook',
    'Regional Economic Outlook',
    'Global Financial Stability Report',
    'Fiscal Monitor',
    'Staff Climate Notes',
}

# JEL codes pertinents pour la detection de crises / patterns geopolitiques
JEL_CRISIS_CODES = {
    'E50', 'E52', 'E58',  # Politique monetaire, banque centrale
    'E31',                 # Inflation
    'E62', 'E63',          # Politique fiscale, dette souveraine
    'F31', 'F32', 'F34',  # Change, balance des paiements, dette externe
    'F10', 'F13', 'F14',  # Commerce international, protectionnisme
    'F21',                 # Investissement international
    'F41', 'F42',          # Macro ouverte
    'G01',                 # Crises financieres
    'G10', 'G11', 'G12',  # Marches financiers
    'G15',                 # Finance internationale
    'G21', 'G23',          # Banques, institutions financieres
    'G28',                 # Regulation financiere
    'H63',                 # Dette publique
    'L71',                 # Petrole, gaz
    'O11', 'O16',          # Developpement, croissance
    'Q10', 'Q41', 'Q43',  # Agriculture, energie
}

# Mots-cles seed pour le matching thematique (alignes NBER)
IMF_SEED_KEYWORDS = [
    'financial crisis', 'contagion', 'systemic risk',
    'oil shock', 'commodity price', 'energy security',
    'trade war', 'sanctions', 'tariff', 'protectionism',
    'sovereign debt', 'debt crisis', 'fiscal sustainability',
    'currency crisis', 'devaluation', 'exchange rate',
    'supply chain', 'disruption', 'shock transmission',
    'geopolitical risk', 'conflict', 'war',
    'inflation', 'monetary policy', 'central bank',
    'banking crisis', 'bank run', 'liquidity',
    'capital flight', 'emerging markets', 'capital flow',
    'pandemic', 'economic shock', 'recession',
]

# URL du fichier Excel IMF
IMF_EXCEL_URL = (
    "https://www.elibrary.imf.org/fileasset/MARC/IMF_Main_MetaData.xlsx"
)


class IMFeLibraryClient(BaseArchiveClient):
    """Client IMF eLibrary — catalogue Excel + telechargement PDF"""

    def __init__(self, catalog_path: str = None):
        self._catalog: List[Dict[str, Any]] = []
        self._catalog_loaded = False
        self._catalog_path = catalog_path or self._default_catalog_path()
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (compatible; GeoPolAnalyzer/1.0; Research)',
        })
        super().__init__()

    def get_source_name(self) -> str:
        return "imf_elibrary"

    def get_reliability_score(self) -> float:
        return 0.95

    @staticmethod
    def _default_catalog_path() -> str:
        """Chemin par defaut du catalogue Excel"""
        base = os.environ.get('GEOPOL_DATA_DIR', 'SOURCES')
        return os.path.join(base, 'imf', 'IMF_Main_MetaData.xlsx')

    # ================================================================
    # CHARGEMENT DU CATALOGUE
    # ================================================================

    def _ensure_catalog(self):
        """Charge le catalogue si pas encore fait"""
        if self._catalog_loaded:
            return
        self._load_catalog()

    def _load_catalog(self):
        """Charge et indexe le catalogue Excel en memoire"""
        if not OPENPYXL_AVAILABLE:
            logger.error("[IMF] openpyxl requis pour charger le catalogue")
            self._catalog_loaded = True
            return

        path = Path(self._catalog_path)
        if not path.exists():
            logger.warning(f"[IMF] Catalogue introuvable: {path}")
            self._catalog_loaded = True
            return

        try:
            logger.info(f"[IMF] Chargement catalogue: {path}")
            wb = openpyxl.load_workbook(str(path), read_only=True)
            ws = wb['WeeklyMetadataReport']

            count = 0
            kept = 0
            for row in ws.iter_rows(min_row=2, values_only=True):
                count += 1
                cat_desc = row[16] if len(row) > 16 else ''

                # Filtrer sur categories pertinentes
                if cat_desc not in IMF_RELEVANT_CATEGORIES:
                    continue

                entry = self._parse_excel_row(row)
                if entry:
                    self._catalog.append(entry)
                    kept += 1

            wb.close()
            self._catalog_loaded = True
            logger.info(
                f"[IMF] Catalogue charge: {kept} publications retenues "
                f"sur {count} totales"
            )

        except Exception as e:
            logger.error(f"[IMF] Erreur chargement catalogue: {e}")
            self._catalog_loaded = True

    def _parse_excel_row(self, row) -> Optional[Dict[str, Any]]:
        """Parse une ligne Excel en entree catalogue"""
        try:
            title = str(row[6] or row[7] or '').strip()  # Full Title ou Title
            if not title:
                return None

            subtitle = str(row[8] or '').strip()
            description = str(row[13] or '').strip()
            pub_date = str(row[12] or '').strip()
            category = str(row[16] or '').strip()
            elib_link = str(row[31] or '').strip()
            pdf_isbn = str(row[4] or '').strip()
            paper_id = str(row[87] or '').strip() if len(row) > 87 else ''
            pub_id = str(row[1] or '').strip()

            # JEL codes
            jel_raw = str(row[80] or '').strip() if len(row) > 80 else ''
            jel_codes = set(jel_raw.split(';')) if jel_raw else set()

            # Keywords
            keywords_raw = str(row[82] or '').strip() if len(row) > 82 else ''

            # Auteurs
            author = str(row[9] or row[10] or '').strip()
            contributors = []
            for ci in [32, 35, 38, 41, 43]:
                if len(row) > ci and row[ci]:
                    contributors.append(str(row[ci]).strip())

            # Pays
            country = str(row[47] or '').strip() if len(row) > 47 else ''
            region = str(row[50] or '').strip() if len(row) > 50 else ''

            # Extraire annee
            year = self._extract_year_from_date(pub_date)
            if not year:
                return None

            return {
                'pub_id': pub_id,
                'paper_id': paper_id,
                'title': title,
                'subtitle': subtitle,
                'description': description,
                'year': year,
                'pub_date': pub_date,
                'category': category,
                'elib_link': elib_link,
                'pdf_isbn': pdf_isbn,
                'jel_codes': jel_codes,
                'keywords_raw': keywords_raw,
                'author': author,
                'contributors': contributors,
                'country': country,
                'region': region,
            }

        except Exception as e:
            logger.debug(f"[IMF] Parse error: {e}")
            return None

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
        """Recherche dans le catalogue IMF par periode + mots-cles"""
        self._increment_request_count()

        try:
            if not self._validate_years(start_year, end_year):
                return []

            # Charger catalogue si besoin (lazy)
            await asyncio.to_thread(self._ensure_catalog)

            if not self._catalog:
                logger.warning("[IMF] Catalogue vide ou non charge")
                return []

            logger.info(
                f"[IMF] Recherche: {keywords} ({start_year}-{end_year}) "
                f"dans {len(self._catalog)} publications"
            )

            # Filtrer par annee
            year_filtered = [
                e for e in self._catalog
                if start_year - 3 <= e['year'] <= end_year + 3
            ]

            # Scorer et trier par pertinence
            scored = []
            keywords_lower = [kw.lower() for kw in keywords]

            for entry in year_filtered:
                score, kw_found = self._score_entry(entry, keywords_lower)
                if score > 0.1:
                    scored.append((score, kw_found, entry))

            # Trier par score decroissant
            scored.sort(key=lambda x: x[0], reverse=True)

            # Convertir en format Archiviste
            results = []
            for score, kw_found, entry in scored[:max_results]:
                results.append(self._to_archiviste_format(entry, score, kw_found))

            logger.info(f"[IMF] {len(results)} resultats (sur {len(year_filtered)} filtres)")
            return results

        except Exception as e:
            logger.error(f"[IMF] Erreur recherche: {e}")
            self._increment_error_count()
            return []

    def _score_entry(
        self,
        entry: Dict[str, Any],
        keywords_lower: List[str]
    ) -> tuple:
        """Score de pertinence 0.0-1.0 pour une entree catalogue"""
        score = 0.0
        keywords_found = []

        title_lower = entry['title'].lower()
        desc_lower = entry['description'].lower()
        kw_raw_lower = entry['keywords_raw'].lower()
        search_text = f"{title_lower} {desc_lower} {kw_raw_lower}"

        # Matching mots-cles
        for kw in keywords_lower:
            if kw in search_text:
                keywords_found.append(kw)
                if kw in title_lower:
                    score += 0.25  # Titre = tres pertinent
                elif kw in desc_lower:
                    score += 0.15
                else:
                    score += 0.08

        # Bonus JEL codes pertinents
        jel_overlap = entry['jel_codes'] & JEL_CRISIS_CODES
        if jel_overlap:
            score += len(jel_overlap) * 0.05

        # Bonus categories premium
        if entry['category'] in ('IMF Working Papers', 'Staff Discussion Notes'):
            score += 0.05

        # Normaliser
        if keywords_lower:
            match_ratio = len(keywords_found) / len(keywords_lower)
            score = min(score * (0.5 + match_ratio * 0.5), 1.0)

        return round(score, 3), keywords_found

    def _to_archiviste_format(
        self,
        entry: Dict[str, Any],
        score: float,
        keywords_found: List[str]
    ) -> Dict[str, Any]:
        """Convertit une entree catalogue en format standard Archiviste"""
        full_title = entry['title']
        if entry['subtitle']:
            full_title = f"{entry['title']}: {entry['subtitle']}"

        return {
            'id': f"imf_{entry['pub_id']}",
            'title': full_title[:300],
            'url': entry['elib_link'],
            'date': f"{entry['year']}-01-01",
            'year': entry['year'],
            'newspaper': f"IMF {entry['category']}",
            'description': entry['description'][:800],
            'source': 'imf_elibrary',
            'relevance_score': score,
            'keywords_found': keywords_found,
            'metadata': {
                'paper_id': entry['paper_id'],
                'pub_id': entry['pub_id'],
                'pdf_isbn': entry['pdf_isbn'],
                'category': entry['category'],
                'jel_codes': list(entry['jel_codes']),
                'author': entry['author'],
                'contributors': entry['contributors'][:5],
                'country': entry['country'],
                'region': entry['region'],
                'type': 'imf_publication',
            }
        }

    # ================================================================
    # ENRICHISSEMENT CONTINU — Celery background
    # ================================================================

    async def refresh_catalog(self, dest_dir: str = None) -> Dict[str, Any]:
        """
        Telecharge la derniere version du catalogue Excel IMF.
        Appele par Celery Beat (hebdomadaire).
        """
        dest_dir = dest_dir or os.path.dirname(self._catalog_path)
        dest = Path(dest_dir)
        dest.mkdir(parents=True, exist_ok=True)

        target = dest / 'IMF_Main_MetaData.xlsx'

        try:
            logger.info("[IMF] Telechargement catalogue Excel...")
            response = await asyncio.to_thread(
                self.session.get,
                IMF_EXCEL_URL,
                timeout=120,
                stream=True,
            )

            if response.status_code != 200:
                return {
                    'status': 'error',
                    'http_code': response.status_code,
                }

            # Ecrire en streaming
            total_bytes = 0
            with open(str(target), 'wb') as f:
                for chunk in response.iter_content(chunk_size=65536):
                    f.write(chunk)
                    total_bytes += len(chunk)

            # Recharger le catalogue
            self._catalog = []
            self._catalog_loaded = False
            self._catalog_path = str(target)
            self._ensure_catalog()

            logger.info(
                f"[IMF] Catalogue mis a jour: {total_bytes/1024/1024:.1f} Mo, "
                f"{len(self._catalog)} publications"
            )

            return {
                'status': 'ok',
                'size_mb': round(total_bytes / 1024 / 1024, 1),
                'publications': len(self._catalog),
                'path': str(target),
            }

        except Exception as e:
            logger.error(f"[IMF] Erreur telechargement catalogue: {e}")
            return {'status': 'error', 'reason': str(e)}

    async def enrich_and_ingest(
        self,
        keywords: List[str] = None,
        max_papers: int = 50,
        download_dir: str = None,
        already_ingested: Set[str] = None,
    ) -> Dict[str, Any]:
        """
        Pipeline d'enrichissement :
        1. Filtre le catalogue sur keywords/JEL codes pertinents
        2. Score les publications
        3. Telecharge les PDFs des plus pertinentes
        4. Retourne la liste pour ingestion

        Concu pour tache Celery (queue data).
        """
        keywords = keywords or [kw for kw in IMF_SEED_KEYWORDS]
        download_dir = download_dir or 'SOURCES/imf'
        dest = Path(download_dir)
        dest.mkdir(parents=True, exist_ok=True)

        already_ingested = already_ingested or set()

        # Charger catalogue
        await asyncio.to_thread(self._ensure_catalog)

        if not self._catalog:
            return {'status': 'skip', 'reason': 'catalog empty or not loaded'}

        stats = {
            'catalog_size': len(self._catalog),
            'papers_scored': 0,
            'papers_new': 0,
            'pdfs_downloaded': 0,
            'pdfs_failed': 0,
            'enriched_papers': [],
        }

        # Scorer toutes les publications
        keywords_lower = [kw.lower() for kw in keywords]
        scored = []

        for entry in self._catalog:
            score, kw_found = self._score_entry(entry, keywords_lower)
            if score > 0.2:
                scored.append((score, kw_found, entry))
                stats['papers_scored'] += 1

        scored.sort(key=lambda x: x[0], reverse=True)

        # Telecharger les PDFs des plus pertinents (non deja ingeres)
        for score, kw_found, entry in scored:
            if stats['papers_new'] >= max_papers:
                break

            pub_id = entry['pub_id']
            if pub_id in already_ingested:
                continue

            pdf_isbn = entry['pdf_isbn']
            if not pdf_isbn:
                continue

            stats['papers_new'] += 1

            # Tentative de telechargement PDF
            pdf_path = dest / f"imf_{pub_id}.pdf"
            if pdf_path.exists():
                stats['pdfs_downloaded'] += 1
                continue

            try:
                # URL PDF via ISBN
                pdf_url = (
                    f"https://www.elibrary.imf.org/downloadpdf/"
                    f"book/{pdf_isbn}"
                )
                success = await self._download_pdf(pdf_url, str(pdf_path))
                if success:
                    stats['pdfs_downloaded'] += 1
                    stats['enriched_papers'].append({
                        'id': pub_id,
                        'title': entry['title'],
                        'year': entry['year'],
                        'score': score,
                        'category': entry['category'],
                    })
                else:
                    stats['pdfs_failed'] += 1

                # Throttle
                await asyncio.sleep(1.5)

            except Exception as e:
                logger.debug(f"[IMF:dl] Echec {pub_id}: {e}")
                stats['pdfs_failed'] += 1

        logger.info(
            f"[IMF:enrich] Termine — {stats['papers_scored']} scores, "
            f"{stats['papers_new']} nouveaux, {stats['pdfs_downloaded']} PDFs"
        )
        return stats

    async def _download_pdf(self, url: str, dest_path: str) -> bool:
        """Telecharge un PDF depuis eLibrary"""
        try:
            response = await asyncio.to_thread(
                self.session.get,
                url,
                timeout=60,
                allow_redirects=True,
            )

            if response.status_code != 200:
                return False

            content_type = response.headers.get('Content-Type', '')
            if 'pdf' not in content_type and len(response.content) < 1000:
                return False

            with open(dest_path, 'wb') as f:
                f.write(response.content)

            return True

        except Exception as e:
            logger.debug(f"[IMF:dl] HTTP error: {e}")
            return False

    # ================================================================
    # UTILITAIRES
    # ================================================================

    def _extract_year_from_date(self, date_str: str) -> Optional[int]:
        """Extrait l'annee depuis 'MM/DD/YYYY' ou 'YYYY'"""
        if not date_str:
            return None

        # Format MM/DD/YYYY
        match = re.search(r'(\d{4})', date_str)
        if match:
            year = int(match.group(1))
            if 1940 <= year <= 2030:
                return year
        return None

    def get_catalog_stats(self) -> Dict[str, Any]:
        """Stats du catalogue charge"""
        self._ensure_catalog()

        if not self._catalog:
            return {'loaded': False, 'count': 0}

        from collections import Counter
        cats = Counter(e['category'] for e in self._catalog)
        years = Counter(e['year'] for e in self._catalog)

        return {
            'loaded': True,
            'count': len(self._catalog),
            'categories': dict(cats.most_common(10)),
            'year_range': (min(years.keys()), max(years.keys())),
            'path': self._catalog_path,
        }
