"""Archiviste : les rapports sont retrouvés par la recherche documentaire, et ignorés par l'indexation RAG
(décision du 8 octobre 2026 : « interrogeable par l'Archiviste, mais exclu du RAG »). Sans PostgreSQL."""

import sqlite3
from datetime import datetime, timezone

from Flask.archiviste_v4.core import database as archiviste_db
from Flask.modules.ia.tests import report_fixtures as fx
from Flask.rag_indexer import RagIndexer
from Flask.services import report_archive as ra, report_corpus as rc, report_document as rd

WHEN = datetime(2026, 10, 8, 16, 0, tzinfo=timezone.utc)


def make_doc():
    corpus = rc.select_corpus(fx.articles(), 'synthese', now=fx.NOW, context_length=1_048_576)
    return rd.render_report(raw_text=fx.REPORT_FR, report_type='synthese', lang='fr', corpus=corpus, snapshot=fx.SNAPSHOT,
                            model='stub', generated_at=WHEN)


def test_report_text_is_ingested_one_section_per_report_section_and_found_by_the_archiviste(tmp_path):
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    doc = make_doc()
    n = ra.ingest_into_archiviste('economique-strategique', 'fr', WHEN, doc, db_path=str(tmp_path / 'archiviste_v4.db'))
    assert n == 8                                                          # Points clés + 7 sections
    source = 'rapport-ia:economique-strategique:fr:202610081600'
    conn = sqlite3.connect(tmp_path / 'archiviste_v4.db')
    rows = conn.execute("SELECT document_id, source_file, section_title FROM document_content WHERE source_file LIKE 'rapport-ia:%' ORDER BY page").fetchall()
    conn.close()
    assert {r[0] for r in rows} == {source} and {r[1] for r in rows} == {source}
    assert rows[0][2] == 'Points clés' and rows[1][2].startswith('1. Synthèse exécutive')
    hits = db.search_documents_text(['Brent'])                            # recherche documentaire de l'Archiviste
    assert hits and all(h['source_file'] == source for h in hits)
    assert any('Brent' in h['text_content'] for h in hits)


def test_ingestion_is_idempotent(tmp_path):
    archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    doc = make_doc()
    for _ in range(2):
        ra.ingest_into_archiviste('economique-strategique', 'fr', WHEN, doc, db_path=str(tmp_path / 'archiviste_v4.db'))
    conn = sqlite3.connect(tmp_path / 'archiviste_v4.db')
    assert conn.execute("SELECT COUNT(*) FROM document_content WHERE source_file LIKE 'rapport-ia:%'").fetchone()[0] == 8
    conn.close()


def test_missing_archiviste_database_is_not_an_error(tmp_path):
    assert ra.ingest_into_archiviste('economique-strategique', 'fr', WHEN, make_doc(), db_path=str(tmp_path / 'absente.db')) == 0


def test_rag_indexing_ignores_the_reports_but_keeps_other_documents(tmp_path):
    path = tmp_path / 'archiviste_v4.db'
    archiviste_db.ArchivisteDatabaseV4(db_path=str(path))
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO document_content (document_id, source_file, page, section_title, text_content) VALUES "
                 "('nber_w1', 'nber:w1.pdf', 1, 'Intro', 'Un document de recherche économique suffisamment long pour être indexé.')")
    conn.commit()
    conn.close()
    ra.ingest_into_archiviste('economique-strategique', 'fr', WHEN, make_doc(), db_path=str(path))

    indexer = RagIndexer.__new__(RagIndexer)
    indexer.archiviste_db_path = str(path)
    indexer._state, indexer._touched = {}, set()
    indexer._save_state_file = lambda: None
    docs = indexer._extract_archive(limit=2000)
    sources = {d['source'] for d in docs}
    assert 'nber:w1.pdf' in sources                                          # les autres documents restent indexés
    assert not any(str(s).startswith('rapport-ia:') for s in sources)         # un rapport ne devient pas la source du suivant
