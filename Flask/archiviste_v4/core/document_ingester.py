"""
Phase I-1 : Ingestion des documents SOURCES/ dans l'Archiviste.
Parse les PDFs, extrait le texte par page/section, detecte les mots-cles
et les mecanismes, stocke dans document_content.
"""

import os
import re
import hashlib
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# Mots-cles geopolitiques/economiques pour scoring automatique
KEYWORD_LEXICON = {
    'crisis': ['crise', 'crisis', 'krach', 'crash', 'effondrement', 'collapse',
               'recession', 'depression', 'bulle', 'bubble', 'contagion',
               'panique', 'panic', 'defaut', 'default', 'faillite', 'bankruptcy'],
    'finance': ['finance', 'financier', 'financiere', 'banque', 'bancaire', 'bank',
                'credit', 'dette', 'debt', 'obligation', 'obligataire', 'bond',
                'taux', 'rate', 'interet', 'interest', 'monetaire',
                'monnaie', 'currency', 'change', 'forex', 'liquidite',
                'liquidity', 'inflation', 'deflation', 'marche', 'market'],
    'geopolitics': ['geopolitique', 'geopolitical', 'sanction', 'embargo',
                    'guerre', 'war', 'conflit', 'conflict', 'alliance',
                    'diplomatie', 'diplomacy', 'traite', 'treaty',
                    'souverainete', 'sovereignty', 'hegemonie', 'hegemony'],
    'commodities': ['petrole', 'petrolier', 'petroliere', 'oil', 'gaz', 'gazier',
                    'gas', 'energie', 'energetique', 'energy', "l'or", 'gold', 'cuivre',
                    'copper', 'lithium', 'uranium', 'charbon', 'coal',
                    'matiere premiere', 'commodity', 'raw material',
                    'minerai', 'mineral', 'terre rare', 'rare earth'],
    'trade': ['commerce', 'trade', 'exportation', 'export', 'importation',
              'import', 'tarif', 'tariff', 'douane', 'customs', 'protectionnisme',
              'protectionism', 'libre-echange', 'free trade', 'OMC', 'WTO'],
}

# Mecanismes Boyer (A-E)
BOYER_MECHANISM_PATTERNS = {
    'A': ['marche de promesse', 'promesse', 'promise', 'anticipation',
          'speculation', 'forward', 'futures', 'contrat a terme',
          'titrisation', 'securitization', 'produit derive', 'derivative'],
    'B': ['procyclique', 'procyclical', 'risque croissant', 'levier',
          'leverage', 'endettement', 'surendettement', 'overleveraged',
          'exuberance', 'comportement moutonnier', 'herding',
          'alea moral', 'moral hazard'],
    'C': ['contagion', 'propagation', 'resonance', 'effet domino',
          'domino effect', 'spillover', 'transmission', 'inter-marche',
          'cross-market', 'correlation', 'covariance', 'systemic'],
    'D': ['resilience bancaire', 'banking resilience', 'solvabilite',
          'solvency', 'capital adequacy', 'ratio', 'bale', 'basel',
          'stress test', 'banque centrale', 'central bank',
          'preteur en dernier ressort', 'lender of last resort'],
    'E': ['regime', 'incoherence', 'regulation', 'deregulation',
          'supervision', 'gouvernance', 'governance', 'institution',
          'politique monetaire', 'monetary policy', 'politique budgetaire',
          'fiscal policy', 'coordination', 'reforme', 'reform'],
}

# Types de crises pour classification
CRISIS_TYPE_PATTERNS = {
    'financial': ['crise financiere', 'financial crisis', 'krach boursier',
                  'stock market crash', 'crise bancaire', 'banking crisis'],
    'sovereign_debt': ['dette souveraine', 'sovereign debt', 'crise de la dette',
                       'debt crisis', 'defaut souverain'],
    'currency': ['crise monetaire', 'currency crisis', 'devaluation',
                 'crise de change', 'effondrement monetaire'],
    'commodity': ['choc petrolier', 'oil shock', 'crise des matieres premieres',
                  'commodity crisis', 'choc energetique'],
    'geopolitical': ['crise geopolitique', 'geopolitical crisis', 'guerre commerciale',
                     'trade war', 'sanctions', 'blocus', 'blockade'],
    'systemic': ['crise systemique', 'systemic crisis', 'risque systemique',
                 'systemic risk', 'too big to fail'],
}

# Asset classes pour classification
ASSET_CLASS_PATTERNS = {
    'equity': ['action', 'stock', 'indice', 'index', 'bourse', 'boursier',
               'boursiere', 'equity',
               'CAC', 'DAX', 'S&P', 'Dow Jones', 'NASDAQ', 'Nikkei'],
    'bond': ['obligation', 'obligataire', 'bond', 'treasury', 'taux souverain',
             'yield', 'spread', 'OAT', 'Bund', 'T-bill'],
    'commodity': ["l'or", 'gold', 'petrole', 'petrolier', 'petroliere', 'oil', 'WTI', 'Brent',
                  'cuivre', 'copper', 'gaz naturel', 'natural gas'],
    'forex': ['dollar', 'euro', 'yen', 'yuan', 'livre', 'franc',
              'EUR/USD', 'USD/JPY', 'devise', 'taux de change'],
    'crypto': ['bitcoin', 'BTC', 'ethereum', 'ETH', 'crypto',
               'blockchain', 'stablecoin'],
}


# Mapping des fichiers SOURCES/ vers des document_id lisibles
SOURCE_DOCUMENT_MAP = {
    'UPL5206252172482989399_Robert_Boyer._Seminaire_20120314.pdf': {
        'id': 'boyer_2012',
        'label': 'Robert Boyer - Seminaire 2012 - Les crises financieres',
    },
    'CAVALLARONINAmemoire.pdf': {
        'id': 'cavallaroni_memoire',
        'label': 'Cavallaroni - Memoire crises economiques',
    },
    '06._dezoom_crise_2008.pdf': {
        'id': 'dezoom_2008',
        'label': 'Dezoom - Crise 2008 analyse',
    },
    'Crisesconomiquesmondialesoriginesimpactsetissuesenvisageables.pdf': {
        'id': 'crises_mondiales',
        'label': 'Crises economiques mondiales - origines impacts issues',
    },
    'Chapter 9.pdf': {
        'id': 'chapter9_houches',
        'label': 'Chapter 9 - Les Houches 2024',
    },
    '2.PDF_1_M2DM_Les Houches 2024_Synthèse.pdf': {
        'id': 'houches_2024_synthese',
        'label': 'Les Houches 2024 - Synthese M2DM',
    },
    'Europe_Kahn_Verdier.pdf': {
        'id': 'kahn_verdier_europe',
        'label': 'Kahn & Verdier - Construction europeenne',
    },
    'PR360_Web_V1.pdf': {
        'id': 'pr360_afd',
        'label': 'PR360 AFD - Papier de recherche',
    },
    '044000560.pdf': {
        'id': 'doc_044000560',
        'label': 'Document economique 044000560',
    },
    'lamfalussy-2005-les-turbulences-financieres-des-annees-2000-2003.pdf': {
        'id': 'lamfalussy_2005',
        'label': 'Lamfalussy 2005 - Turbulences financieres 2000-2003',
    },
}


# Version des detecteurs ci-dessous : les sections deja ingerees sont reclassees
# une fois quand elle change (voir reclassify_sections).
CLASSIFIER_VERSION = 2

_TERM_PATTERNS: Dict[str, Any] = {}


def _fold(text: str) -> str:
    from .database import fold_text
    return fold_text(text)


def _has_term(folded_text: str, term: str) -> bool:
    """Terme present comme mot entier (pluriel admis), sans tenir compte des accents.

    La recherche par sous-chaine trouvait « or » dans « pour », « action » dans
    « transaction », « eth » dans « methode », et manquait « pétrole » faute
    d'accent dans le lexique (« petrole »). Les formes derivees francaises
    (« petrolier », « bancaire », « obligataire ») figurent dans les lexiques.
    """
    pattern = _TERM_PATTERNS.get(term)
    if pattern is None:
        # Pluriel admis sur chaque mot d'une expression (« matieres premieres »)
        words = [re.escape(w) + r"(?:s|x|es)?" for w in _fold(term).split()]
        pattern = re.compile(r"(?<![a-z0-9])" + r"\s+".join(words) + r"(?![a-z0-9])")
        _TERM_PATTERNS[term] = pattern
    return pattern.search(folded_text) is not None


def _detect(text: str, lexicon: Dict[str, List[str]]) -> List[str]:
    folded = _fold(text)
    return [category for category, terms in lexicon.items()
            if any(_has_term(folded, t) for t in terms)]


def _detect_keywords(text: str) -> List[str]:
    """Detecte les categories de mots-cles dans un texte."""
    return _detect(text, KEYWORD_LEXICON)


def _detect_mechanisms(text: str) -> List[str]:
    """Detecte les mecanismes Boyer (A-E) dans un texte."""
    return _detect(text, BOYER_MECHANISM_PATTERNS)


def _detect_crisis_types(text: str) -> List[str]:
    """Detecte les types de crises dans un texte."""
    return _detect(text, CRISIS_TYPE_PATTERNS)


def _detect_asset_classes(text: str) -> List[str]:
    """Detecte les classes d'actifs dans un texte."""
    return _detect(text, ASSET_CLASS_PATTERNS)


def classify_terms(terms: List[str]) -> Dict[str, List[str]]:
    """Traduit des termes libres (FR ou EN) dans les categories de l'Archiviste.

    Les recherches documentaires portent sur ces categories (crisis, finance,
    commodities... ; equity, bond, commodity... ; financial, commodity...) :
    un appelant qui cherche « oil » ou « energy » directement ne trouve rien.
    """
    text = ' ; '.join(str(t) for t in terms or [])
    return {
        'keywords': _detect_keywords(text),
        'asset_classes': _detect_asset_classes(text),
        'crisis_types': _detect_crisis_types(text),
        'mechanisms': _detect_mechanisms(text),
    }


# Reclassement par lots (lot 6 de l'audit fonctionnel, 20/12/2026). Relevé A24 du serveur : `user_version` à 0 pour une
# version 2 attendue. Le reclassement lisait les 81 111 sections d'un coup et ne validait qu'à la fin ; chaque passage
# du pré-calcul l'interrompait à sa limite souple de 540 s et tout était annulé, quatre fois par jour. Les sections
# gardaient donc les classes des anciens détecteurs, sur lesquelles OMEGA filtre ses recherches de précédents.
RECLASSIFY_BATCH = 500
_RECLASSIFY_META = "CREATE TABLE IF NOT EXISTS archiviste_meta (key TEXT PRIMARY KEY, value TEXT)"


def reclassify_sections(db, force: bool = False, budget_s: Optional[float] = None, clock=None) -> int:
    """Reclasse les sections deja ingerees avec les detecteurs actuels.

    Ne s'execute que si la version des detecteurs a change (PRAGMA user_version de la base Archiviste), sauf
    force=True. Les categories de mots-cles sont recalculees ; les autres mots-cles d'une section (articles de
    recherche) sont conserves.

    Par lots de RECLASSIFY_BATCH sections, dans l'ordre des identifiants : chaque lot est valide avec la position
    atteinte (table archiviste_meta), et un appel suivant reprend apres elle. Avec `budget_s`, aucun lot ne commence
    une fois ce temps ecoule. La version n'est ecrite qu'une fois la derniere section traitee. Une exception au milieu
    d'un lot (limite souple de Celery comprise) annule ce seul lot et remonte. Retourne le nombre de sections
    reclassees par cet appel.
    """
    import json
    import time
    clock = clock or time.monotonic
    conn = db._get_connection()
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    if current >= CLASSIFIER_VERSION and not force:
        return 0
    conn.execute(_RECLASSIFY_META)
    progress_key = f'reclassify_v{int(CLASSIFIER_VERSION)}_last_id'
    if force:
        last_id = 0
    else:
        row = conn.execute("SELECT value FROM archiviste_meta WHERE key = ?", (progress_key,)).fetchone()
        last_id = int(row[0]) if row else 0
    conn.commit()
    categories = set(KEYWORD_LEXICON)
    started = clock()
    updated = 0
    while True:
        if budget_s is not None and clock() - started >= budget_s:
            logger.info("[ARCHIVISTE] Reclassement interrompu par son budget de %.0f s : %d sections cet appel, "
                        "reprise apres l'identifiant %d", budget_s, updated, last_id)
            return updated
        rows = conn.execute(
            "SELECT id, section_title, text_content, keywords FROM document_content WHERE id > ? ORDER BY id LIMIT ?",
            (last_id, RECLASSIFY_BATCH)).fetchall()
        if not rows:
            break
        try:
            for row_id, title, content, keywords_raw in rows:
                text = f"{title or ''}\n{content or ''}"
                try:
                    existing = json.loads(keywords_raw) if keywords_raw else []
                except (TypeError, ValueError):
                    existing = []
                if not isinstance(existing, list):
                    existing = [existing]
                kept = [k for k in existing if k not in categories]
                keywords = kept + [c for c in _detect_keywords(text) if c not in kept]
                conn.execute(
                    "UPDATE document_content SET keywords = ?, asset_classes = ?, crisis_types = ?, "
                    "mechanisms = ? WHERE id = ?",
                    (json.dumps(keywords, ensure_ascii=False),
                     json.dumps(_detect_asset_classes(text), ensure_ascii=False),
                     json.dumps(_detect_crisis_types(text), ensure_ascii=False),
                     json.dumps(_detect_mechanisms(text), ensure_ascii=False),
                     row_id))
            last_id = rows[-1][0]
            conn.execute("INSERT OR REPLACE INTO archiviste_meta (key, value) VALUES (?, ?)",
                         (progress_key, str(last_id)))
            conn.commit()
        except BaseException:
            conn.rollback()             # le lot en cours seulement : les lots precedents sont valides
            raise
        updated += len(rows)
    conn.execute(f"PRAGMA user_version = {int(CLASSIFIER_VERSION)}")
    conn.execute("DELETE FROM archiviste_meta WHERE key = ?", (progress_key,))
    conn.commit()
    logger.info("[ARCHIVISTE] Reclassement termine (detecteurs v%d) : %d sections cet appel",
                CLASSIFIER_VERSION, updated)
    return updated


def _split_into_sections(text: str, page: int) -> List[Dict[str, Any]]:
    """
    Decoupe le texte d'une page en sections basees sur les titres detectes.
    Si aucun titre n'est detecte, retourne le texte entier comme une section.
    """
    # Pattern pour detecter les titres (lignes courtes en majuscules ou numerotees)
    title_pattern = re.compile(
        r'^(?:'
        r'(?:\d+\.)+\s*.{3,80}$|'          # Titres numerotes: 1.2 Quelque chose
        r'[A-Z\u00C0-\u00DC][A-Z\u00C0-\u00DC\s\-:]{5,80}$|'  # TITRES EN MAJUSCULES
        r'(?:Chapitre|Section|Partie)\s+\d+.*$'  # Chapitre X
        r')',
        re.MULTILINE
    )

    matches = list(title_pattern.finditer(text))

    if not matches:
        # Pas de titres detectes — une seule section par page
        clean = text.strip()
        if len(clean) < 50:
            return []
        return [{
            'page': page,
            'section_title': f'Page {page}',
            'text_content': clean,
        }]

    sections = []
    for i, match in enumerate(matches):
        title = match.group().strip()
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        content = text[start:end].strip()

        if len(content) < 30:
            continue

        sections.append({
            'page': page,
            'section_title': title[:200],
            'text_content': content,
        })

    # Si des sections ont ete trouvees mais le texte avant le premier titre
    # est substantiel, l'ajouter aussi
    if matches and matches[0].start() > 100:
        preamble = text[:matches[0].start()].strip()
        if len(preamble) > 50:
            sections.insert(0, {
                'page': page,
                'section_title': f'Page {page} (introduction)',
                'text_content': preamble,
            })

    return sections


def _parse_pdf_pdfplumber(filepath: str, filename: str) -> Optional[List[Dict[str, Any]]]:
    """Tentative de parsing avec pdfplumber. Retourne None si echec total."""
    try:
        import pdfplumber
    except ImportError:
        return None

    try:
        with pdfplumber.open(filepath) as pdf:
            n_pages = len(pdf.pages)
            logger.info("[ARCHIVISTE] pdfplumber: %s (%d pages)", filename, n_pages)
            all_sections = []
            skipped_pages = 0

            for page in pdf.pages:
                try:
                    text = page.extract_text()
                except Exception:
                    skipped_pages += 1
                    continue

                if not text or len(text.strip()) < 50:
                    continue

                page_num = getattr(page, 'page_number', 0)
                sections = _split_into_sections(text, page_num)
                for section in sections:
                    content = section['text_content']
                    section['keywords'] = _detect_keywords(content)
                    section['asset_classes'] = _detect_asset_classes(content)
                    section['crisis_types'] = _detect_crisis_types(content)
                    section['mechanisms'] = _detect_mechanisms(content)
                    all_sections.append(section)

            if skipped_pages:
                logger.warning("[ARCHIVISTE] %s: %d/%d pages ignorees (pdfplumber)",
                               filename, skipped_pages, n_pages)

            return all_sections

    except Exception as e:
        logger.warning("[ARCHIVISTE] pdfplumber echec sur %s: %s — tentative pypdf", filename, e)
        return None


def _parse_pdf_pypdf(filepath: str, filename: str) -> Optional[List[Dict[str, Any]]]:
    """Fallback parsing avec pypdf (gere mieux les MediaBox manquants)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        try:
            from PyPDF2 import PdfReader
        except ImportError:
            logger.warning("[ARCHIVISTE] Ni pypdf ni PyPDF2 disponible pour fallback")
            return None

    try:
        reader = PdfReader(filepath)
        n_pages = len(reader.pages)
        logger.info("[ARCHIVISTE] pypdf fallback: %s (%d pages)", filename, n_pages)
        all_sections = []
        skipped_pages = 0

        for i, page in enumerate(reader.pages):
            page_num = i + 1
            try:
                text = page.extract_text()
            except Exception:
                skipped_pages += 1
                continue

            if not text or len(text.strip()) < 50:
                continue

            sections = _split_into_sections(text, page_num)
            for section in sections:
                content = section['text_content']
                section['keywords'] = _detect_keywords(content)
                section['asset_classes'] = _detect_asset_classes(content)
                section['crisis_types'] = _detect_crisis_types(content)
                section['mechanisms'] = _detect_mechanisms(content)
                all_sections.append(section)

        if skipped_pages:
            logger.warning("[ARCHIVISTE] %s: %d/%d pages ignorees (pypdf)",
                           filename, skipped_pages, n_pages)

        return all_sections

    except Exception as e:
        logger.error("[ARCHIVISTE] pypdf echec sur %s: %s", filename, e)
        return None


def parse_pdf(filepath: str) -> List[Dict[str, Any]]:
    """
    Parse un PDF et retourne les sections avec metadonnees.
    Strategie : pdfplumber d'abord, pypdf en fallback si echec.
    """
    filename = os.path.basename(filepath)

    # 1. Essayer pdfplumber (meilleure qualite d'extraction)
    result = _parse_pdf_pdfplumber(filepath, filename)
    if result is not None:
        logger.info("[ARCHIVISTE] %s: %d sections extraites (pdfplumber)", filename, len(result))
        return result

    # 2. Fallback pypdf (plus tolerant avec MediaBox manquant)
    result = _parse_pdf_pypdf(filepath, filename)
    if result is not None:
        logger.info("[ARCHIVISTE] %s: %d sections extraites (pypdf fallback)", filename, len(result))
        return result

    logger.error("[ARCHIVISTE] %s: aucun parser n'a pu extraire le contenu", filename)
    return []


PROVENANCE_FILE = 'PROVENANCE.json'
PROVENANCE_FIELDS = ('source', 'url', 'category', 'collected_at', 'method')


def provenance_for(filepath: str, sources_dir: str) -> Optional[Dict[str, Any]]:
    """Provenance d'un PDF déposé : les fichiers PROVENANCE.json rencontrés en remontant de son dossier jusqu'au
    sous-dossier de premier niveau de SOURCES/ (le plus proche l'emporte, champ par champ ; un PROVENANCE.json posé à la
    racine de SOURCES/ est ignoré, il changerait l'identifiant des documents historiques). Sans catégorie déclarée, la
    catégorie est le nom du dossier qui contient le PDF, s'il est sous la racine du dépôt (le plus haut
    PROVENANCE.json). None si aucun fichier ne le couvre (documents historiques de SOURCES/, ingérés comme avant)."""
    import json
    root = os.path.realpath(sources_dir)
    folder = os.path.dirname(os.path.realpath(filepath))
    found, top = {}, None
    while folder.startswith(root + os.sep):
        candidate = os.path.join(folder, PROVENANCE_FILE)
        if os.path.isfile(candidate):
            try:
                with open(candidate, encoding='utf-8') as f:
                    data = json.load(f)
            except (OSError, ValueError) as e:
                logger.warning("[ARCHIVISTE] %s illisible : %s", candidate, e)
                data = {}
            for k in PROVENANCE_FIELDS:
                if data.get(k) and k not in found:
                    found[k] = str(data[k])
            top = folder            # le plus haut : racine du dépôt
        folder = os.path.dirname(folder)
    if top is None:
        return None
    parent = os.path.dirname(os.path.realpath(filepath))
    if 'category' not in found and parent != top:
        found['category'] = os.path.basename(parent)
    return found


def _sha256(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def ingest_sources_directory(db, sources_dir: str, subdir: Optional[str] = None) -> Dict[str, Any]:
    """
    Ingere les PDFs du repertoire SOURCES/ dans l'Archiviste (tout le repertoire, ou le seul sous-dossier `subdir`).

    Un PDF couvert par un PROVENANCE.json (depot manuel, par exemple les notes BRICS collectees depuis la France) est
    identifie par son chemin relatif (deux fichiers homonymes de deux categories restent deux documents), sa provenance
    est enregistree (source, URL, categorie, date de collecte, methode, empreinte SHA-256), et un fichier identique a un
    document deja depose est signale comme doublon au lieu d'etre ingere deux fois.

    Args:
        db: Instance de ArchivisteDatabaseV4
        sources_dir: Chemin vers le repertoire SOURCES/
        subdir: Sous-dossier de SOURCES/ a ingerer seul (chemin relatif, sans sortie de SOURCES/)

    Returns:
        Rapport d'ingestion
    """
    report = {
        'total_files': 0,
        'ingested': 0,
        'failed': 0,
        'duplicates': 0,
        'total_sections': 0,
        'details': [],
    }

    if not os.path.isdir(sources_dir):
        logger.error("[ARCHIVISTE] Repertoire SOURCES introuvable: %s", sources_dir)
        report['error'] = 'repertoire SOURCES introuvable'
        return report
    walk_dir = sources_dir
    if subdir:
        walk_dir = os.path.realpath(os.path.join(sources_dir, subdir))
        root = os.path.realpath(sources_dir)
        if not (walk_dir == root or walk_dir.startswith(root + os.sep)) or not os.path.isdir(walk_dir):
            logger.error("[ARCHIVISTE] Sous-dossier refuse ou introuvable: %s", subdir)
            report['error'] = f'sous-dossier refuse ou introuvable : {subdir}'
            return report

    # Parcourir recursivement tous les sous-dossiers
    pdf_files = []
    for root_dir, _dirs, files in os.walk(walk_dir):
        for f in files:
            if f.lower().endswith('.pdf'):
                pdf_files.append(os.path.join(root_dir, f))
    report['total_files'] = len(pdf_files)

    for filepath in sorted(pdf_files):
        filename = os.path.basename(filepath)
        provenance = provenance_for(filepath, sources_dir)

        # Determiner le document_id
        if provenance is not None:
            source_file = os.path.relpath(filepath, sources_dir)
            doc_info = {'id': hashlib.md5(source_file.encode()).hexdigest()[:12], 'label': filename}
        else:
            source_file = filename
            doc_info = SOURCE_DOCUMENT_MAP.get(filename, {
                'id': hashlib.md5(filename.encode()).hexdigest()[:12],
                'label': filename,
            })
        document_id = doc_info['id']

        try:
            if provenance is not None:
                provenance['sha256'] = _sha256(filepath)
                twin = db.provenance_by_sha256(provenance['sha256'])
                if twin and twin['document_id'] != document_id:
                    report['duplicates'] += 1
                    report['details'].append({'file': source_file, 'status': 'doublon', 'same_as': twin['source_file']})
                    continue

            sections = parse_pdf(filepath)
            if not sections:
                report['failed'] += 1
                report['details'].append({
                    'file': source_file, 'status': 'empty', 'sections': 0
                })
                continue

            count = db.ingest_document(document_id, source_file, sections)
            if not count:
                # ingest_document journalise l'erreur et rend 0 : un echec, pas un document ingere sans section
                report['failed'] += 1
                report['details'].append({'file': source_file, 'status': 'error', 'error': 'ecriture en base echouee'})
                continue
            if provenance is not None:
                db.record_provenance(document_id, source_file, provenance)
            report['ingested'] += 1
            report['total_sections'] += count
            detail = {
                'file': source_file,
                'document_id': document_id,
                'label': doc_info.get('label', filename),
                'status': 'ok',
                'sections': count,
                'keywords': list(set(
                    kw for s in sections for kw in s.get('keywords', [])
                )),
                'mechanisms': list(set(
                    m for s in sections for m in s.get('mechanisms', [])
                )),
            }
            if provenance is not None:
                detail['provenance'] = provenance
            report['details'].append(detail)

        except Exception as e:
            report['failed'] += 1
            report['details'].append({
                'file': source_file, 'status': 'error', 'error': str(e)
            })

    logger.info(
        "[ARCHIVISTE] Ingestion SOURCES terminee: %d/%d fichiers, %d sections, %d doublons",
        report['ingested'], report['total_files'], report['total_sections'], report['duplicates']
    )
    return report


def ingest_text_article(db, document_id: str, source_file: str,
                        text: str, title: str = '') -> int:
    """
    Ingere un article textuel (HTML scrape) dans document_content.
    Decoupe le texte en sections de ~2000 caracteres pour l'indexation.

    Args:
        db: Instance de ArchivisteDatabaseV4
        document_id: ID unique (ex: hash de l'URL)
        source_file: Identifiant source (ex: 'herodote:dossier-348/article-600')
        text: Contenu textuel brut
        title: Titre de l'article

    Returns:
        Nombre de sections ingerees
    """
    if not text or len(text) < 50:
        return 0

    # Decouper en sections (~2000 chars, sur les doubles sauts de ligne)
    sections = []
    paragraphs = text.split('\n\n')
    current_section = ''
    current_title = title or 'Introduction'
    page = 1

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        # Detecter les titres de section (## prefix ou ■)
        if para.startswith('## ') or para.startswith('\u25a0'):
            # Sauver la section en cours
            if current_section and len(current_section) > 50:
                sections.append({
                    'page': page,
                    'section_title': current_title,
                    'text_content': current_section.strip(),
                    'keywords': _detect_keywords(current_section),
                    'asset_classes': _detect_asset_classes(current_section),
                    'crisis_types': _detect_crisis_types(current_section),
                    'mechanisms': _detect_mechanisms(current_section),
                })
                page += 1
            current_title = para.lstrip('# \u25a0').strip()
            current_section = ''
        else:
            current_section += para + '\n\n'

            # Couper si trop long
            if len(current_section) > 2500:
                sections.append({
                    'page': page,
                    'section_title': current_title,
                    'text_content': current_section.strip(),
                    'keywords': _detect_keywords(current_section),
                    'asset_classes': _detect_asset_classes(current_section),
                    'crisis_types': _detect_crisis_types(current_section),
                    'mechanisms': _detect_mechanisms(current_section),
                })
                page += 1
                current_section = ''

    # Derniere section
    if current_section and len(current_section) > 50:
        sections.append({
            'page': page,
            'section_title': current_title,
            'text_content': current_section.strip(),
            'keywords': _detect_keywords(current_section),
            'asset_classes': _detect_asset_classes(current_section),
            'crisis_types': _detect_crisis_types(current_section),
            'mechanisms': _detect_mechanisms(current_section),
        })

    if not sections:
        return 0

    count = db.ingest_document(document_id, source_file, sections)
    logger.info(
        "[ARCHIVISTE] Ingestion texte '%s': %d sections",
        source_file[:60], count
    )
    return count
