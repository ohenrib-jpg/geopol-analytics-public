"""
Instance Copernicus sans valeur par défaut dans le code (Q14 de l'audit satellite, recommandation acceptée par l'auteur
le 11/12/2026 ; le `.env` du serveur porte `COPERNICUS_WMS_INSTANCE_ID`, vérifié par l'auteur le même jour).

Un identifiant d'instance Copernicus était écrit dans le code (`layer_catalog.py`, `port_occupancy.py`) et servait quand
la variable manquait. Sans elle, Copernicus est « non configuré » : aucune requête ne part, la raison est dite, et aucune
tuile n'est comptée dans le quota. La valeur n'est ni lue ni affichée ici ; un garde-fou refuse tout identifiant de cette
forme écrit à côté du nom de la variable.
"""
import re
from pathlib import Path

import pytest

from Flask.modules.satellite.services.layer_catalog import LayerCatalog

ROOT = Path(__file__).resolve().parents[4]
UUID = r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'


@pytest.fixture
def no_instance(monkeypatch):
    monkeypatch.delenv('COPERNICUS_WMS_INSTANCE_ID', raising=False)
    monkeypatch.delenv('COPERNICUS_CLIENT_ID', raising=False)
    monkeypatch.delenv('COPERNICUS_CLIENT_SECRET', raising=False)


def test_without_the_variable_the_catalog_has_no_copernicus_address(no_instance):
    assert LayerCatalog().copernicus_wms_base() is None


def test_with_the_variable_the_address_is_the_configured_instance(monkeypatch, no_instance):
    monkeypatch.setenv('COPERNICUS_WMS_INSTANCE_ID', 'instance-de-test')
    assert LayerCatalog().copernicus_wms_base() == 'https://sh.dataspace.copernicus.eu/ogc/wms/instance-de-test'


def test_without_an_instance_no_tile_is_requested_nor_counted(tmp_path):
    from Flask.modules.satellite.tests.test_copernicus_tiles import LAYER, PERIOD, FakeRedis, Session, Resp, quota
    from Flask.modules.satellite.services.copernicus_tiles import CopernicusTileService, TileCache
    redis, session = FakeRedis(), Session(Resp())
    svc = CopernicusTileService(token_provider=lambda: 'jeton', wms_base=lambda: None, cache=TileCache(str(tmp_path)),
                                quota=quota(redis), session=session)
    out = svc.get_tile('copernicus_s2_truecolor', LAYER, 9, 260, 180, 'u42', PERIOD)
    assert out['status'] == 'failed' and out['http_status'] == 503
    assert 'COPERNICUS_WMS_INSTANCE_ID' in out['reason']
    assert session.calls == [] and redis.values == {}


def test_the_port_preview_without_an_instance_requests_nothing(monkeypatch, no_instance):
    from Flask.modules.satellite import port_occupancy

    calls = []

    def record(*a, **k):
        calls.append(a)
        raise ConnectionError('doublure : aucune réponse')
    monkeypatch.setattr(port_occupancy.requests, 'get', record)
    port = {'code': 'NLRTM', 'bbox': [4.0, 51.9, 4.1, 52.0]}
    assert port_occupancy._fetch_wms_image(port, 'jeton', 'TRUE_COLOR') is None
    assert calls == []                                          # rien n'est demandé à Copernicus


def test_no_instance_identifier_is_written_in_the_code():
    pattern = re.compile(r"COPERNICUS_WMS_INSTANCE_ID['\"]\s*,\s*['\"]" + UUID)
    offenders = [str(p.relative_to(ROOT)) for p in (ROOT / 'Flask').rglob('*.py')
                 if '/tests/' not in str(p) and pattern.search(p.read_text(encoding='utf-8', errors='replace'))]
    multiline = re.compile(r"'COPERNICUS_WMS_INSTANCE_ID',\s*\n\s*'" + UUID)
    offenders += [str(p.relative_to(ROOT)) for p in (ROOT / 'Flask').rglob('*.py')
                  if '/tests/' not in str(p) and multiline.search(p.read_text(encoding='utf-8', errors='replace'))]
    assert sorted(set(offenders)) == []
