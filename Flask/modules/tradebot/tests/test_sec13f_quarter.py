"""13F : archive trimestrielle des agrégats par CUSIP (Trade-Bot v2.2, PR A1).

Les clés Redis ne gardent que le dernier trimestre ingéré ; une orientation institutionnelle demande deux trimestres. Le
jeu de données SEC mêle des retardataires d'autres trimestres : seul le trimestre dominant est agrégé.
"""

import json
from datetime import datetime, timezone

import pytest

pytest.importorskip('celery')

from Flask.modules.archive.store import MemoryArchiveStore
from Flask.tasks import sec_13f_tasks as T

Q2 = datetime(2026, 6, 30, tzinfo=timezone.utc)


def _tsv(path, header, rows):
    path.write_text('\t'.join(header) + '\n' + ''.join('\t'.join(r) + '\n' for r in rows), encoding='utf-8')


class _Pipe:
    def __init__(self, rc):
        self.rc = rc

    def setex(self, k, ttl, v):
        self.rc.kv[k] = v

    def execute(self):
        pass


class _Redis:
    def __init__(self):
        self.kv = {}

    def pipeline(self):
        return _Pipe(self)


def test_period_helpers():
    assert T.parse_period('30-JUN-2026') == Q2 and T.parse_period('') is None and T.parse_period('2026-06-30') is None
    assert T.dominant_period([Q2, Q2, None, datetime(2026, 3, 31, tzinfo=timezone.utc)]) == Q2
    assert T.dominant_period([None]) is None


def test_the_ingestion_archives_the_dominant_quarter_only(tmp_path, monkeypatch):
    _tsv(tmp_path / 'SUBMISSION.tsv', ['ACCESSION_NUMBER', 'SUBMISSIONTYPE', 'PERIODOFREPORT'], [
        ['A1', '13F-HR', '30-JUN-2026'], ['A2', '13F-HR', '30-JUN-2026'], ['A3', '13F-HR', '31-MAR-2026'],
        ['A4', '13F-NT', '30-JUN-2026']])
    _tsv(tmp_path / 'COVERPAGE.tsv', ['ACCESSION_NUMBER', 'REPORTTYPE', 'FILINGMANAGER_NAME', 'FILINGMANAGER_STATEORCOUNTRY'], [
        ['A1', '13F HOLDINGS REPORT', 'Alpha Capital', 'NY'], ['A2', '13F HOLDINGS REPORT', 'Beta Partners', 'X0'],
        ['A3', '13F HOLDINGS REPORT', 'Late Fund', 'CA']])
    _tsv(tmp_path / 'INFOTABLE.tsv', ['ACCESSION_NUMBER', 'CUSIP', 'NAMEOFISSUER', 'VALUE', 'SSHPRNAMT'], [
        ['A1', '039483102', 'ARCHER-DANIELS-MIDLAND', '1000', '12'], ['A2', '039483102', 'ARCHER DANIELS', '500', '6'],
        ['A3', '039483102', 'ARCHER-DANIELS-MIDLAND', '9999', '99'], ['A1', '149123101', 'CATERPILLAR', '700', '2']])
    monkeypatch.setattr(T, 'DATA_DIR', str(tmp_path))
    rc, store = _Redis(), MemoryArchiveStore()
    import Flask.celery_app as app
    import Flask.modules.archive.store as st
    monkeypatch.setattr(app, 'get_redis', lambda: rc, raising=False)
    monkeypatch.setattr(st, 'PgArchiveStore', lambda: store)
    meta = T.ingest_13f.run() if hasattr(T.ingest_13f, 'run') else T.ingest_13f()
    assert meta['quarter'] == '2026-06-30' and meta['archived']['inserted'] == 2
    adm = store.rows(T.ARCHIVE_SOURCE, 'cusip:039483102')
    assert len(adm) == 1 and adm[0]['ts'] == Q2
    assert adm[0]['value'] == {'issuer': 'ARCHER-DANIELS-MIDLAND', 'value': 1500, 'shares': 18, 'managers': 2}
    assert json.loads(rc.kv['sec:13f:meta'])['quarter'] == '2026-06-30'
