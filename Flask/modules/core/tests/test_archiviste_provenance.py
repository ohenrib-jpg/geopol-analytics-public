"""
Archiviste : documents déposés à la main dans SOURCES/ (notes BRICS collectées depuis la France, archive indienne
inaccessible depuis le serveur). Chaque dépôt porte sa provenance (PROVENANCE.json), deux fichiers homonymes de deux
catégories restent deux documents, un fichier déposé deux fois n'est ingéré qu'une fois, et l'ingestion d'un seul
sous-dossier ne relit pas tout SOURCES/.

Le lecteur de PDF est une doublure (une section par fichier, tirée de son contenu) : les tests prouvent la logique
d'ingestion, pas la lecture des vrais PDF (commande de contrôle dans la PR).
"""

import hashlib
import json

import pytest
from flask import Flask

from Flask.archiviste_v4.core import database as archiviste_db
from Flask.archiviste_v4.core import document_ingester as ingester


@pytest.fixture
def db(tmp_path):
    return archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))


@pytest.fixture(autouse=True)
def fake_pdf(monkeypatch):
    def parse(path):
        with open(path, encoding='utf-8') as f:
            text = f.read()
        return [{'page': 1, 'section_title': 'Note', 'text_content': text, 'keywords': [], 'mechanisms': []}]
    monkeypatch.setattr(ingester, 'parse_pdf', parse)


def _put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def _brics(sources):
    _put(sources / 'BRICS' / 'PROVENANCE.json', json.dumps({
        'source': 'BRICS India 2026', 'url': 'https://brics2026.gov.in/documents',
        'collected_at': '2026-10-24', 'method': 'téléchargement manuel depuis la France (DownThemAll)'}))
    _put(sources / 'BRICS' / 'Agriculture' / 'Joint Statement.pdf', 'agriculture ministers')
    _put(sources / 'BRICS' / 'Energy' / 'Joint Statement.pdf', 'energy ministers')


def _documents(db):
    rows = db._get_connection().execute(
        "SELECT document_id, source_file, text_content FROM document_content ORDER BY source_file").fetchall()
    return [tuple(r) for r in rows]


def test_two_homonymous_files_of_two_categories_stay_two_documents(db, tmp_path):
    sources = tmp_path / 'SOURCES'
    _brics(sources)
    report = ingester.ingest_sources_directory(db, str(sources))
    assert (report['ingested'], report['failed']) == (2, 0)
    docs = _documents(db)
    assert [d[1] for d in docs] == ['BRICS/Agriculture/Joint Statement.pdf', 'BRICS/Energy/Joint Statement.pdf']
    assert docs[0][0] != docs[1][0] and docs[0][2] == 'agriculture ministers' and docs[1][2] == 'energy ministers'


def test_the_provenance_is_recorded_with_its_category_and_fingerprint(db, tmp_path):
    sources = tmp_path / 'SOURCES'
    _brics(sources)
    _put(sources / 'BRICS' / 'Energy' / 'PROVENANCE.json', json.dumps({'url': 'https://brics2026.gov.in/energy'}))
    report = ingester.ingest_sources_directory(db, str(sources))
    by_file = {d['file']: d for d in report['details']}
    agri = by_file['BRICS/Agriculture/Joint Statement.pdf']['provenance']
    assert agri == {'source': 'BRICS India 2026', 'url': 'https://brics2026.gov.in/documents',
                    'collected_at': '2026-10-24', 'method': 'téléchargement manuel depuis la France (DownThemAll)',
                    'category': 'Agriculture',
                    'sha256': hashlib.sha256(b'agriculture ministers').hexdigest()}
    energy = by_file['BRICS/Energy/Joint Statement.pdf']['provenance']
    assert energy['url'] == 'https://brics2026.gov.in/energy' and energy['source'] == 'BRICS India 2026'
    assert energy['category'] == 'Energy'                  # le dossier du PDF, même quand il porte sa provenance
    rows = db._get_connection().execute(
        "SELECT source_file, category, collected_at FROM document_provenance ORDER BY source_file").fetchall()
    assert [tuple(r) for r in rows] == [('BRICS/Agriculture/Joint Statement.pdf', 'Agriculture', '2026-10-24'),
                                        ('BRICS/Energy/Joint Statement.pdf', 'Energy', '2026-10-24')]


def test_the_same_file_deposited_twice_is_ingested_once(db, tmp_path):
    sources = tmp_path / 'SOURCES'
    _brics(sources)
    _put(sources / 'BRICS' / 'Trade' / 'Agri copy.pdf', 'agriculture ministers')
    report = ingester.ingest_sources_directory(db, str(sources))
    assert (report['ingested'], report['duplicates']) == (2, 1)
    twin = [d for d in report['details'] if d['status'] == 'doublon']
    assert twin == [{'file': 'BRICS/Trade/Agri copy.pdf', 'status': 'doublon',
                     'same_as': 'BRICS/Agriculture/Joint Statement.pdf'}]
    # Une réingestion du même dépôt n'est pas un doublon de lui-même
    again = ingester.ingest_sources_directory(db, str(sources), subdir='BRICS')
    assert (again['ingested'], again['duplicates']) == (2, 1)


def test_one_subfolder_is_ingested_alone_and_no_path_leaves_sources(db, tmp_path):
    sources = tmp_path / 'SOURCES'
    _brics(sources)
    _put(sources / 'nber' / 'w12345.pdf', 'nber paper')
    _put(tmp_path / 'secret' / 'outside.pdf', 'outside')
    report = ingester.ingest_sources_directory(db, str(sources), subdir='BRICS/Energy')
    assert report['total_files'] == 1 and [d[1] for d in _documents(db)] == ['BRICS/Energy/Joint Statement.pdf']
    for bad in ('../secret', '/etc', 'BRICS/../../secret', 'absent'):
        refused = ingester.ingest_sources_directory(db, str(sources), subdir=bad)
        assert refused['total_files'] == 0 and 'refuse ou introuvable' in refused['error']
    assert len(_documents(db)) == 1


def test_historical_sources_keep_their_identifier(db, tmp_path):
    """Sans PROVENANCE.json (y compris à la racine de SOURCES/), l'identifiant et le nom restent ceux d'avant."""
    sources = tmp_path / 'SOURCES'
    _put(sources / 'PROVENANCE.json', json.dumps({'source': 'racine'}))
    _put(sources / 'nber' / 'w12345.pdf', 'nber paper')
    report = ingester.ingest_sources_directory(db, str(sources))
    assert report['ingested'] == 1 and 'provenance' not in report['details'][0]
    assert _documents(db) == [(hashlib.md5(b'w12345.pdf').hexdigest()[:12], 'w12345.pdf', 'nber paper')]
    assert db._get_connection().execute("SELECT COUNT(*) FROM document_provenance").fetchone()[0] == 0


def test_a_failed_database_write_is_a_failure_not_an_empty_document(db, tmp_path, monkeypatch):
    sources = tmp_path / 'SOURCES'
    _brics(sources)
    monkeypatch.setattr(db, 'ingest_document', lambda *a: 0)      # ingest_document journalise et rend 0
    report = ingester.ingest_sources_directory(db, str(sources))
    assert (report['ingested'], report['failed']) == (0, 2)
    assert db._get_connection().execute("SELECT COUNT(*) FROM document_provenance").fetchone()[0] == 0


def test_the_route_ingests_the_requested_subfolder_and_refuses_the_rest(db, tmp_path, monkeypatch):
    from Flask.archiviste_v4.routes.api_routes import create_archiviste_routes
    from Flask.utils import access
    sources = tmp_path / 'SOURCES'
    _brics(sources)
    _put(sources / 'nber' / 'w12345.pdf', 'nber paper')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(access, '_is_internal', lambda: True)
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)
    app = Flask(__name__)
    app.register_blueprint(create_archiviste_routes(None), url_prefix='/archiviste-v4/api')
    client = app.test_client()
    ok = client.post('/archiviste-v4/api/ingest-sources', json={'subdir': 'BRICS'})
    assert ok.status_code == 200 and ok.get_json()['report']['ingested'] == 2
    assert all(d[1].startswith('BRICS/') for d in _documents(db))
    bad = client.post('/archiviste-v4/api/ingest-sources', json={'subdir': '../..'})
    assert bad.status_code == 400 and bad.get_json()['success'] is False
