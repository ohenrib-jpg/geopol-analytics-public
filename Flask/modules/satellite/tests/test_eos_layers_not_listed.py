"""
Couches EOS (Q16 de l'audit satellite, recommandation acceptée par l'auteur le 11/12/2026).

Avec `EOS_API_KEY` sur le serveur, l'initialisation du module ajoutait au catalogue les cinq couches du connecteur EOS.
Elles ne s'affichent jamais : leur `requires_auth` les envoie sur le chemin Copernicus du panneau (§ 25.2, 2). Une façade
non branchée n'est pas montrée comme utilisable (REGLES_DU_PROJET.md, règle 6) : elles ne sont plus listées. Le connecteur reste,
pour le jour où elles seront branchées avec un quota tenu par le site.

L'initialisation tourne ici pour de vrai (application Flask de test, clé EOS factice, aucun appel réseau à EOS).
"""
import types
from unittest.mock import MagicMock

import pytest
from flask import Flask

FAKE_EOS_KEY = 'cle-eos-factice-0123456789'


@pytest.fixture
def initialised(monkeypatch):
    monkeypatch.setenv('EOS_API_KEY', FAKE_EOS_KEY)
    from Flask.modules.satellite import init_satellite
    app = Flask('satellite_eos_test')
    ctx = types.SimpleNamespace(app=app, config={'api_keys': {}}, cache_manager=MagicMock())
    init_satellite(ctx)
    return app, ctx


def test_the_eos_layers_are_not_in_the_catalog_even_with_a_key(initialised):
    app, ctx = initialised
    catalog = app.config['LAYER_CATALOG']
    assert not [k for k in catalog.get_all_layers() if k.startswith('eos_')]


def test_the_panel_list_offers_no_eos_layer(initialised):
    app, ctx = initialised
    layers = app.test_client().get('/satellite/api/layers?limit=500').get_json()['layers']
    assert layers, 'la liste des couches doit répondre'
    assert not [k for k in layers if k.startswith('eos_')]
    assert FAKE_EOS_KEY not in app.test_client().get('/satellite/api/layers?limit=500').get_data(as_text=True)


def test_the_eos_connector_stays_available_for_later(initialised):
    app, ctx = initialised
    connector = ctx.satellite_module['eos_connector']
    assert connector.is_available()
