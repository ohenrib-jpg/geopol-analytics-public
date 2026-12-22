"""
Vocabulaires melanges : francais / anglais, accents, sous-chaines, cles divergentes.

L'Archiviste (lexiques sans accents, textes accentues), le graphe OMEGA (chaines
en francais, noeuds en anglais), la validation III-3 et le Trade-Bot (classes
d'actifs) employaient des vocabulaires qui ne se rencontraient pas.
"""

import json

import pytest

from Flask.archiviste_v4.core import database as archiviste_db
from Flask.archiviste_v4.core import document_ingester as ingester
from Flask.archiviste_v4.core.causal_chains_seeder import seed_all_chains
from Flask.lib import omega_engine, omega_graph


@pytest.fixture
def arch(tmp_path, monkeypatch):
    db = archiviste_db.ArchivisteDatabaseV4(db_path=str(tmp_path / 'archiviste_v4.db'))
    seed_all_chains(db)
    monkeypatch.setattr(archiviste_db, 'ArchivisteDatabaseV4', lambda *a, **k: db)
    return db


def _section(title, text, **fields):
    return {'page': 1, 'section_title': title, 'text_content': text,
            'keywords': fields.get('keywords', []), 'asset_classes': fields.get('asset_classes', []),
            'crisis_types': fields.get('crisis_types', []), 'mechanisms': fields.get('mechanisms', [])}


# ── Archiviste : detecteurs, reclassement, recherches ────────────────────────

def test_detectors_ignore_accents_and_substrings():
    neutral = "Pour les transactions de la méthode européenne, le bilan reste stable."
    assert ingester._detect_keywords(neutral) == []
    assert ingester._detect_asset_classes(neutral) == []
    targeted = "Le choc pétrolier, la ruée vers l’or et les sanctions contre la Russie."
    assert 'commodities' in ingester._detect_keywords(targeted)
    assert 'commodity' in ingester._detect_asset_classes(targeted)
    assert ingester.classify_terms(['oil', 'brent', 'petrole'])['asset_classes'] == ['commodity']


def test_sections_already_ingested_are_reclassified_once(arch):
    arch.ingest_document('doc', 'SOURCES/doc.pdf', [
        _section('Notes', "Pour les transactions de la méthode, rien à signaler ici.",
                 keywords=['commodities', 'recherche persee'], asset_classes=['commodity']),
        _section('1973', "Le choc pétrolier de 1973 et la flambée des matières premières."),
    ])
    assert ingester.reclassify_sections(arch) == 2
    rows = {r[0]: r[1:] for r in arch._get_connection().execute(
        "SELECT section_title, keywords, asset_classes FROM document_content")}
    assert json.loads(rows['Notes'][0]) == ['recherche persee']       # categorie fausse retiree
    assert json.loads(rows['Notes'][1]) == []
    assert 'commodities' in json.loads(rows['1973'][0])
    assert json.loads(rows['1973'][1]) == ['commodity']
    assert ingester.reclassify_sections(arch) == 0                     # une fois par version


def test_searches_ignore_accents(arch):
    arch.save_causal_chain({'chain_id': 'acc', 'cause': 'Flambée du pétrole après la crise',
                            'effect': 'Récession', 'mechanism': 'E', 'confidence': 0.7,
                            'source_type': 'historical'})
    assert arch.search_causal_chains(chain_id='acc', cause_keyword='petrole')
    assert arch.search_causal_chains(chain_id='acc', cause_keyword='PÉTROLE')
    assert arch.search_causal_chains(chain_id='acc', effect_keyword='recession')
    arch.ingest_document('doc', 'SOURCES/doc.pdf', [_section('Gaz', "Le prix du gaz a décuplé.")])
    assert arch.search_documents(query='decuple')
    assert archiviste_db.fold_text('Énergie l’or') == "energie l'or"


def test_iii3_document_search_uses_the_archiviste_vocabulary(arch):
    arch.ingest_document('doc', 'SOURCES/doc.pdf', [
        _section('1973', "Le pétrole quadruple après l'embargo.",
                 keywords=['commodities'], asset_classes=['commodity']),
        _section('Fret', "Le coût du fret maritime et du diesel explose.",
                 keywords=['commodities'], asset_classes=['commodity']),
        _section('1929', "La Bourse de New York s'effondre.",
                 keywords=['crisis', 'finance'], asset_classes=['equity']),
    ])
    # Precedent direct, puis le domaine auquel la variation se propage
    brent = omega_engine._search_precedent_documents(arch, 'brent')
    assert [(d['section_title'], d['precedent']) for d in brent] == [('1973', 'direct'), ('Fret', 'domain')]
    assert [d['section_title'] for d in omega_engine._search_precedent_documents(arch, 'sp500')][0] == '1929'
    assert omega_engine._search_precedent_documents(arch, 'btc') == []


# ── Graphe : vocabulaire bilingue, cote cause / cote effet ───────────────────

def test_graph_vocabulary_is_bilingual():
    tok = omega_graph._match_tokens
    assert tok('Energy') == tok('énergétique') == {'energie'}
    assert tok('Strait of Hormuz') >= {'detroit', 'ormuz'}
    assert tok('prix du gaz et du blé') >= {'gaz', 'ble'}
    assert 'gold' in tok("la ruée vers l'or") and 'gold' not in tok('or la Fed monte ses taux')
    assert tok('chinoise') == tok('China') == {'chine'}


def test_each_side_of_a_chain_prefers_its_own_words():
    nodes = [
        {'id': 'producer_CN', 'type': 'event', 'value': 0.4, 'label': 'Chine',
         'blurb': 'Chine: producteur majeur (≥10%) de 3 matériaux (GALLIUM, NEODYMIUM, TERBIUM).'},
        {'id': 'sector_semiconductors', 'type': 'demand', 'value': 0.1, 'label': 'Semiconductors',
         'blurb': 'Secteur semi-conducteurs puces électroniques (semiconductors) : dépend de 1 '
                  'matériaux critiques (GALLIUM) — Semi-conducteurs GaAs / GaN.'},
    ]
    m = omega_graph._NodeMatcher(nodes)
    kw = ['Taiwan', 'Chine', 'semi-conducteur', 'TSMC', 'chip']
    assert m.best('Escalade militaire chinoise autour de Taiwan', keywords=kw) == 'producer_CN'
    assert m.best('Rupture chaine semi-conducteurs → crash tech mondial', keywords=kw) == 'sector_semiconductors'


class _FluxRedis:
    def __init__(self, risks):
        self.risks = risks

    def keys(self, pattern):
        return [k.encode() for k in self.risks]

    def get(self, key):
        return json.dumps(self.risks.get(key))


def test_chains_cross_on_the_series_omega_correlates(arch, monkeypatch):
    """Ukraine 2022 → gaz ; Ormuz → Brent ; OMEGA correle Brent et gaz : les chaines
    se croisent. Le choc energetique atteint le stockage d'energie et les
    renouvelables en second ordre ; Taiwan → Chine → semi-conducteurs."""
    import Flask.utils.redis_cache as rcache
    store = {
        'omega:latest': {'metrics': {'natgas': {'level': 'HIGH', 'pct_change': 7.5,
                                                'label': 'Natural Gas'}}},
        'omega:resonance:correlations': [{'series_a': 'oil_brent', 'series_b': 'natural_gas',
                                          'rho': 0.82, 'lag_days': 0}],
        'energy:esi:all': {'DE': {'score': 75, 'level_label': 'Eleve'}},
    }
    flux = _FluxRedis({f'flux:risk:{m}:{r}': {'risk_score': 90, 'hhi': 0.6}
                       for m, r in (('GALLIUM', 'EU27'), ('MANGANESE', 'AMERICAS'),
                                    ('NEODYMIUM', 'ASIAPAC'))})
    monkeypatch.setattr(rcache, 'redis_get', lambda key: store.get(key))
    monkeypatch.setattr(rcache, 'redis_set', lambda *a, **k: True)
    monkeypatch.setattr(rcache, 'redis_conn', lambda: flux)

    g = omega_graph.build_omega_graph()
    nodes = {n['id']: n for n in g['nodes']}
    links = g['links']

    def targets(src, ltype):
        return {l['target'] for l in links if l['source'] == src and l['type'] == ltype}

    assert nodes['mkt_natgas']['label'] == 'Gaz naturel'                # cle du moteur OMEGA
    assert targets('causal_crisis_ukraine_2022', 'causal_effect') == {'mkt_natgas'}
    assert {'sector_energy_storage', 'sector_green_energy'} <= targets(
        'causal_crisis_ukraine_2022', 'causal_indirect')
    assert targets('causal_op_ormuz_oil', 'causal_effect') == {'res_oil_brent'}
    assert any(l['type'] == 'resonates_with' and {l['source'], l['target']} == {'res_oil_brent', 'mkt_natgas'}
               for l in links)
    assert any(l['source'] == 'producer_CN' and l['target'] == 'causal_op_china_taiwan'
               and l['type'] == 'causal_trigger' for l in links)
    assert targets('causal_op_china_taiwan', 'causal_effect') == {'sector_semiconductors'}
    assert 'Semi-conducteurs GaAs' in nodes['sector_semiconductors']['blurb']
    assert g['meta']['causal_indirect_count'] >= 2
    assert 'causal_indirect' in g['link_visuals']
    assert not any(k.startswith('_') for n in g['nodes'] for k in n)
    json.dumps(g)


# ── Trade-Bot : classes d'actifs → classes de l'Archiviste ───────────────────

def test_tradebot_asset_classes_reach_archiviste_precedents(arch):
    from Flask.modules.tradebot import config, tradebot_tools
    known = {'equity', 'bond', 'commodity', 'forex', 'crypto'}
    for cfg in config.TRACKED_ASSETS.values():
        assert tradebot_tools._archiviste_asset_class(cfg['class']) in known
    chains = tradebot_tools.get_causal_chains(cause_keyword='Ukraine', asset_class='commodity_future')
    assert any(c['chain_id'] == 'crisis_ukraine_2022' for c in chains)
