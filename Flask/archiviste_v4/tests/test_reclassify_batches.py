"""Reclassement des sections par lots validés (lot 6 de l'audit fonctionnel, 20/12/2026).

Relevé A24 du serveur : `PRAGMA user_version` à 0 pour une version 2 attendue. Le reclassement lisait toutes les sections
d'un coup et ne validait qu'à la fin ; le pré-calcul l'interrompait à sa limite souple de 540 s à chaque passage, tout
était annulé et recommençait au passage suivant.

Base SQLite réelle (fichier temporaire), détecteurs réels ; l'interruption est simulée par une exception levée par un
détecteur, comme la limite souple de Celery pendant le calcul.
"""

import json

import pytest

from Flask.archiviste_v4.core import database as archiviste_db
from Flask.archiviste_v4.core import document_ingester as ingester


class _SoftLimit(Exception):
    """Tient lieu de SoftTimeLimitExceeded (une Exception, levée au milieu du calcul)."""


@pytest.fixture
def arch(tmp_path):
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    db.ingest_document('doc', 'SOURCES/doc.pdf', [
        {'page': i, 'section_title': f's{i}', 'text_content': "Le choc pétrolier de 1973 et l'or.",
         'keywords': ['commodities'], 'asset_classes': [], 'crisis_types': [], 'mechanisms': []}
        for i in range(10)])
    return db


def _user_version(db):
    return db._get_connection().execute("PRAGMA user_version").fetchone()[0]


def _classified(db):
    return sum(1 for (a,) in db._get_connection().execute("SELECT asset_classes FROM document_content")
               if 'commodity' in json.loads(a or '[]'))


def test_an_interrupted_reclassification_keeps_its_finished_batches_and_resumes(arch, monkeypatch):
    monkeypatch.setattr(ingester, 'RECLASSIFY_BATCH', 4, raising=False)
    real = ingester._detect_mechanisms
    calls = {'n': 0}

    def interrupted(text):
        calls['n'] += 1
        if calls['n'] == 6:                    # au milieu du deuxième lot
            raise _SoftLimit()
        return real(text)
    monkeypatch.setattr(ingester, '_detect_mechanisms', interrupted)
    with pytest.raises(_SoftLimit):
        ingester.reclassify_sections(arch)
    assert _user_version(arch) == 0
    assert _classified(arch) == 4              # le premier lot est validé, le deuxième annulé

    monkeypatch.setattr(ingester, '_detect_mechanisms', real)
    seen = []
    real_assets = ingester._detect_asset_classes
    monkeypatch.setattr(ingester, '_detect_asset_classes', lambda text: seen.append(text) or real_assets(text))
    assert ingester.reclassify_sections(arch) == 6          # reprend après le premier lot
    assert len(seen) == 6
    assert _classified(arch) == 10
    assert _user_version(arch) == ingester.CLASSIFIER_VERSION
    assert ingester.reclassify_sections(arch) == 0          # une fois par version


def test_no_batch_starts_once_the_budget_is_spent(arch, monkeypatch):
    monkeypatch.setattr(ingester, 'RECLASSIFY_BATCH', 4, raising=False)
    t = {'now': 0.0}

    def clock():
        return t['now']
    real = ingester._detect_keywords

    def slow(text):
        t['now'] += 10.0                       # 10 s par section
        return real(text)
    monkeypatch.setattr(ingester, '_detect_keywords', slow)
    assert ingester.reclassify_sections(arch, budget_s=30, clock=clock) == 4   # un lot de 4 sections, 40 s
    assert _user_version(arch) == 0
    assert _classified(arch) == 4
    assert ingester.reclassify_sections(arch, budget_s=1000, clock=clock) == 6
    assert _user_version(arch) == ingester.CLASSIFIER_VERSION
