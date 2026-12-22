"""
Noms et descriptions des couches dans les langues du site (audit satellite de décembre 2026, feuille de route 3.9 ;
S25, § 33 de l'audit).

Constat sur l'ancien code (`b85cdb1`) : les 49 couches n'avaient que leur nom et leur description en français, quelle
que soit la langue du site. Ces tests y échouent : `layer_i18n.json` n'existe pas, le catalogue ne joint aucune
traduction.

Ce que les tests gardent : chaque couche servie a ses quatre traductions (en, es, zh, ru) ; chaque traduction porte
l'empreinte du français qu'elle rend, et une traduction dont le français a changé n'est pas servie (le panneau garde le
français) : une traduction ne peut pas dire autre chose que le texte d'origine. La justesse des traductions elles-mêmes
ne se prouve pas par un test : relue à l'écriture (§ 33.4).
"""

import json

import pytest

from Flask.modules.satellite.services.layer_catalog import LayerCatalog

LANGS = ('en', 'es', 'zh', 'ru')


@pytest.fixture
def catalog(monkeypatch):
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET', 'COPERNICUS_WMS_INSTANCE_ID'):
        monkeypatch.delenv(var, raising=False)
    return LayerCatalog()


def test_chaque_couche_a_ses_quatre_traductions_du_francais_actuel(catalog):
    with open(LayerCatalog.I18N_FILE, encoding='utf-8') as f:
        table = json.load(f)['layers']
    layers = catalog.get_all_layers()
    assert set(table) == set(layers)                           # ni couche sans traduction, ni traduction orpheline
    for lid, layer in layers.items():
        assert table[lid]['fr_sha1'] == LayerCatalog.french_fingerprint(layer), (
            f'{lid} : le français a changé, la traduction est à reprendre')
        assert set(layer['i18n']) == set(LANGS), lid
        for lang in LANGS:
            tr = layer['i18n'][lang]
            assert tr['name'].strip() and tr['description'].strip(), (lid, lang)


def test_les_chiffres_du_francais_se_retrouvent_dans_chaque_traduction(catalog):
    """Garde-fou de relecture : les nombres d'une description (résolutions, longueurs d'onde, délais, années) sont
    les mêmes dans chaque langue ; une traduction qui en perd ou en ajoute un dit autre chose."""
    import re
    norm = lambda s: sorted(re.findall(r'\d+(?:\.\d+)?', s.replace(',', '.')))   # noqa: E731
    # Même nombre, autre unité d'écriture : en chinois, 12,5 millions s'écrit « 1250 万 » (万 = dix mille)
    same = {('gibs_gpw_population_2020', 'zh'): {'1250': '12.5'}}
    for lid, layer in catalog.get_all_layers().items():
        fr = norm(layer['name'] + ' | ' + layer['description'])
        for lang in LANGS:
            tr = layer['i18n'][lang]
            alias = same.get((lid, lang), {})
            got = sorted(alias.get(n, n) for n in norm(tr['name'] + ' | ' + tr['description']))
            assert got == fr, (lid, lang)


def test_traduction_perimee_non_servie(monkeypatch, tmp_path):
    with open(LayerCatalog.I18N_FILE, encoding='utf-8') as f:
        doc = json.load(f)
    doc['layers']['gibs_hls_s30']['fr_sha1'] = '000000000000'        # le français a changé depuis la traduction
    path = tmp_path / 'layer_i18n.json'
    path.write_text(json.dumps(doc), encoding='utf-8')
    monkeypatch.setattr(LayerCatalog, 'I18N_FILE', str(path))
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET', 'COPERNICUS_WMS_INSTANCE_ID'):
        monkeypatch.delenv(var, raising=False)
    layers = LayerCatalog().get_all_layers()
    assert 'i18n' not in layers['gibs_hls_s30']
    assert layers['gibs_hls_l30']['i18n']['en']['name'] == 'HLS Landsat 8 and 9 natural colour (30 m)'


def test_fichier_absent_noms_en_francais_sans_erreur(monkeypatch, tmp_path):
    monkeypatch.setattr(LayerCatalog, 'I18N_FILE', str(tmp_path / 'absent.json'))
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET', 'COPERNICUS_WMS_INSTANCE_ID'):
        monkeypatch.delenv(var, raising=False)
    layers = LayerCatalog().get_all_layers()
    assert not any('i18n' in layer for layer in layers.values())
