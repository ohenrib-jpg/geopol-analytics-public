"""
RAG enrichi (décisions de l'auteur du 26/10/2026 : historique conservé, intrants puis actes et mesures puis OMEGA,
classe de chaque donnée citée) et correctifs constatés sur le serveur le même jour :

- morceaux identiques : 90 % de `security` (1697 sur 1890), 50 % d'`archive` (PDF NBER jusqu'à 816 fois) ;
- reconstruction du dimanche coupée avant `sdr` et `demo` (âgés d'environ 44 jours) ;
- `economic` figé depuis 49 jours sans un mot dans les journaux ;
- curseur des sections de PDF gardé après le vidage de l'index (PDF déjà indexés perdus).

Les actes sont les vrais XHTML de Cellar (fixtures) ; prix, flux et directions sont des doublures construites ici, au
format des clés Redis ; un faux index, un faux vectoriseur. FAISS n'est pas installé en intégration continue : la
logique est prouvée, pas les index du serveur (commande de contrôle dans la PR).
"""

import gzip
import json
import logging
import os
from contextlib import contextmanager
from datetime import datetime

import numpy as np
import pytest

from Flask import rag_indexer as ri
from Flask import rag_notes as rn
from Flask.lib.omega_graph import scheduled_measures
from Flask.modules.economic import eu_acts as ea
from Flask.modules.economic import eu_measures as em

_F = os.path.join(os.path.dirname(__file__), '..', '..', 'economic', 'tests', 'fixtures')
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))


def _act(celex, ref):
    with gzip.open(os.path.join(_F, f'cellar_{celex}.xhtml.gz'), 'rt', encoding='utf-8') as f:
        xhtml = f.read()
    ext = ea.extract(xhtml)
    ext.update(celex=celex, url=f'https://publications.europa.eu/resource/celex/{celex}', reference=ref)
    return xhtml, ext


X1227, E1227 = _act('32025R1227', '2025/1227')
X1455, E1455 = _act('32026R1455', '2026/1455')


# ── Notes datées et classées ─────────────────────────────────────────────────────────────────────────────────────

def test_every_note_opens_with_its_class_source_and_date():
    prices = {'prices': {'urea': {'value': 407.5, 'period': '2026-09', 'change_3m': 0.12, 'z_3m': 1.4},
                         'dap': {'value': None, 'period': '2026-09'}, 'brent': {'value': 80.0}}}
    notes = rn.notes_input_prices(prices)
    assert [n['text'] for n in notes] == [
        '[mesurée · Banque mondiale, Pink Sheet · 2026-09] Urée : 407,5 $/t en 2026-09 ; variation sur 3 mois '
        '+12,0 % ; soit +1,4 écart-type de sa propre histoire.']             # DAP sans valeur : pas de note
    assert notes[0]['data_class'] == 'mesurée' and notes[0]['date'] == '2026-09'


def test_a_measured_month_and_an_estimated_month_keep_their_classes():
    flows = {'blocs': {'eu': {'aggregate': {'3102': {'2025': {'share_rb': {'low': 0.217, 'high': 0.261},
                                                              'missing': ['LI']}}},
                              'change': {}}},
             'monthly': {'blocs': {'eu': {
                 '3102': {'latest': '2026-08', 'share_rb_3m': 0.063, 'share_rb_3m_prev_year': 0.277,
                          'delta_pts': -21.4},
                 '3105': {'latest': '2026-08', 'share_rb_3m': None, 'share_rb_3m_prev_year': 0.31, 'delta_pts': None,
                          'share_rb_3m_estimated': {'low': 0.05, 'high': 0.2, 'interpolated': '2026-06',
                                                    'note': 'estimation, pas une mesure'}}}}}}
    notes = {n['title']: n for n in rn.notes_bloc_flows(flows)}
    annual = notes['Bloc eu, engrais azotés (SH 3102), 2025']
    assert annual['text'].startswith('[mesurée (intervalle) · COMTRADE (ONU) · 2025]')
    assert 'entre 21,7 % (achats directs) et 26,1 %' in annual['text'] and 'LI' in annual['text']
    monthly = notes['Bloc eu, engrais azotés (SH 3102), trois mois à 2026-08']
    assert '6,3 %, contre 27,7 %' in monthly['text'] and '(-21,4 points)' in monthly['text']
    estimated = notes['Bloc eu, engrais composés (SH 3105), trois mois à 2026-08 (mois estimé)']
    assert estimated['data_class'] == 'estimée' and 'entre 5,0 % et 20,0 %' in estimated['text']
    assert not any('composés' in t and 'mesurée' in n['data_class'] for t, n in notes.items())   # mesure absente


def test_acts_measures_and_rendezvous_are_said_unreviewed_or_official():
    index = {'2025/1227': ea.index_entry(E1227), '2026/1455': ea.index_entry(E1455)}
    acts = rn.notes_eu_acts(index)
    assert all(n['data_class'] == 'extrait automatiquement, non relu' for n in acts)
    assert '2029-12-31' in acts[1]['text'] and 'Rendez-vous' in acts[1]['text']
    payload, _ = em.build(index, {'urea': {'value': 407.5, 'period': '2026-09'}}, {'usd_per_eur': 1.1204},
                          scheduled_measures(), [], {}, now=datetime(2026, 10, 25))
    notes = rn.notes_eu_measures(payload)
    rdv = [n for n in notes if n['title'].startswith('Rendez-vous 2026-12-01')]
    assert rdv and 'aucune direction' in rdv[0]['text']
    first = next(n for n in notes if '2025-07-01' in n['title'] and 'azotés' in n['title'])
    assert first['data_class'] == 'lecture de l’auteur'
    assert 'retient 0.6' in first['text'] and 'poids 0.44' in first['text']
    articles = rn.act_article_docs(X1455, dict(E1455))
    assert len(articles) == 8 and articles[2]['text'].startswith(
        "[texte officiel · Journal officiel de l'UE, 32026R1455 · 2026-06-30] Article 3. Suspension")


def test_omega_gives_notes_only_for_assets_with_a_direction():
    directions = {'computed_at': '2026-10-25T18:30:00', 'assets': {
        'CF': {'direction': 'up', 'score': 0.5, 'coherence': 1.0, 'layer': 'slow',
               'explanation': [{'contribution': 0.5, 'path': 'Producteur d\'engrais : acte de l\'UE'}]},
        'WHEAT': {'direction': None, 'score': 0.9, 'coherence': 0.3}}}
    notes = rn.notes_omega_directions(directions)
    assert [n['title'] for n in notes] == ['Direction OMEGA CF 2026-10-25']
    assert notes[0]['data_class'] == 'estimée (graphe causal OMEGA)' and 'haussière' in notes[0]['text']


def test_the_methodology_and_the_audit_are_indexed_by_section():
    docs = rn.documentation_docs(ROOT)
    titles = [d['title'] for d in docs]
    assert any(t.startswith('Méthodologie : ') and 'RAG' in t for t in titles)
    addendum = next(d for d in docs if d['title'].startswith('Addendum du 25/10/2026 (37)'))
    assert addendum['date'] == '2026-10-25' and addendum['data_class'] == 'documentation'


def test_acts_are_read_from_the_store(tmp_path):
    ea.store_act(str(tmp_path), '32026R1455', X1455, E1455)
    docs = rn.act_docs_from_store(str(tmp_path))
    assert len(docs) == 8 and docs[0]['source'] == "Journal officiel de l'UE, 32026R1455"
    assert rn.act_docs_from_store(str(tmp_path / 'absent')) == []


# ── Indexeur : empreintes, curseur, échec dit ────────────────────────────────────────────────────────────────────

class _Index:
    def __init__(self):
        self.metadata, self.hashes, self.saved, self.reset_calls = [], set(), 0, 0

    def add(self, vectors, metas):
        self.metadata.extend(metas)
        self.hashes.update(m['h'] for m in metas)
        return len(metas)

    def save(self):
        self.saved += 1

    def reset(self):
        self.reset_calls += 1
        self.metadata, self.hashes = [], set()

    def get_freshness_hours(self):
        return None

    @contextmanager
    def writer(self, wait_s=0):
        yield True


class _Embedder:
    def encode(self, texts, batch_size=None):
        return np.zeros((len(texts), 4), dtype=np.float32)


def _indexer(domain='security'):
    ix = ri.RagIndexer.__new__(ri.RagIndexer)
    ix.indexes = {domain: _Index()}
    ix.embedder, ix.chunker = _Embedder(), ri.TextChunker()
    ix._state, ix._progress, ix._touched = {}, {}, set()
    import threading
    ix._progress_lock = threading.Lock()
    ix._save_state_file = lambda: None
    return ix


DOC = {'title': 'Sanctions', 'text': 'Résumé des régimes de sanctions en vigueur : ' + 'x' * 120, 'source': 'ofac'}


def test_an_identical_chunk_is_never_indexed_twice():
    ix = _indexer()
    assert ix._encode_and_add('security', [DOC, dict(DOC)]) == 1           # deux fois dans le même lot
    assert ix._encode_and_add('security', [DOC]) == 0                      # déjà indexé : rien de plus
    changed = dict(DOC, text=DOC['text'] + ' Nouveau régime.')
    assert ix._encode_and_add('security', [changed]) == 1                  # valeur nouvelle : historique
    assert len(ix.indexes['security'].metadata) == 2
    other_source = dict(DOC, source='uk')
    assert ix._encode_and_add('security', [other_source]) == 1             # même texte, autre source


def test_existing_duplicates_are_located_without_reembedding():
    metas = [{'source': 'a', 'text': 't1'}, {'source': 'a', 'text': 't1'}, {'source': 'b', 'text': 't1'},
             {'source': 'a', 'text': 't2', 'h': ri.chunk_key('a', 't2')}, {'source': 'a', 'text': 't2'}]
    assert ri.first_occurrences(metas) == [0, 2, 3]


def test_a_full_rebuild_of_archive_reads_the_pdfs_from_the_start():
    ix = _indexer('archive')
    ix._state['archive_dc_last_id'] = 98_765
    seen = {}
    ix._extract = lambda domain: seen.setdefault('cursor', ix._state['archive_dc_last_id']) and [] or []
    ix._save_state = lambda *a: None
    ix.index_domain('archive', force=True)
    assert seen['cursor'] == 0 and ix.indexes['archive'].reset_calls == 1


def test_a_missing_economic_database_is_said(caplog):
    ix = _indexer('economic')
    ix.economic_db = None
    with caplog.at_level(logging.WARNING):
        assert ix._extract_economic() == []
    assert 'base économique absente' in caplog.text


def test_the_new_domains_are_routed_and_rebuilt_small_first():
    from Flask.rag_router import RagRouter
    from Flask.tasks import rag_tasks
    router = RagRouter()
    assert 'mesures' in router.classify('part russe des engrais azotés importés par l\'UE')
    assert 'actes' in router.classify('que dit l\'article 3 du règlement (UE) 2026/1455 ?')
    assert 'documentation' in router.classify('comment est calculé le poids d\'une mesure datée ?')
    assert {'mesures', 'actes', 'documentation'} <= set(ri.RagIndexer.DOMAINS) <= set(rag_tasks.FULL_ORDER)
    assert rag_tasks.FULL_ORDER[:2] == ['sdr', 'demo'] and rag_tasks.FULL_ORDER[-2:] == ['rss', 'social']


def test_a_failed_domain_does_not_stop_the_weekly_chain(monkeypatch):
    from Flask.tasks import rag_tasks

    def broken():
        raise RuntimeError('worker sans application')

    monkeypatch.setattr(rag_tasks, '_get_app', broken)
    out = rag_tasks.reindex_one_domain('sdr')
    assert out == {'success': False, 'domain': 'sdr', 'error': 'worker sans application'}


def test_a_full_rebuild_keeps_the_history_of_the_measures():
    ix = _indexer('mesures')
    ix._save_state = lambda *a: None
    note_v1 = rn.note('Prix urée 2026-09', 'mesurée', 'Banque mondiale, Pink Sheet', '2026-09', 'Urée : 407,5 $/t.')
    note_v2 = rn.note('Prix urée 2026-10', 'mesurée', 'Banque mondiale, Pink Sheet', '2026-10', 'Urée : 431,0 $/t.')
    ix._extract = lambda domain: [note_v1]
    ix.index_domain('mesures', force=True)
    ix._extract = lambda domain: [note_v1, note_v2]                       # lecture suivante : une valeur nouvelle
    ix.index_domain('mesures', force=True)
    index = ix.indexes['mesures']
    assert index.reset_calls == 0 and [m['title'] for m in index.metadata] == ['Prix urée 2026-09', 'Prix urée 2026-10']


# ── Index partagés entre processus (constat du 26/10/2026) ───────────────────────────────────────────────────────
# Le dédoublonnage lancé depuis un shell réécrit les fichiers ; le worker `slow`, qui garde en mémoire la copie
# chargée à son démarrage, la réécrivait à sa passe incrémentale suivante (doublons revenus), et les deux processus
# pouvaient écrire le même domaine en même temps. FAISS n'est pas installé en intégration continue : une doublure
# d'index plat (numpy) y prend sa place ; sur un poste où faiss-cpu est installé, le vrai module est utilisé.

class _FakeFlatIP:
    def __init__(self, d):
        self.x = np.zeros((0, d), dtype=np.float32)

    @property
    def ntotal(self):
        return len(self.x)

    def add(self, v):
        self.x = np.vstack([self.x, np.asarray(v, dtype=np.float32)])

    def reconstruct_n(self, i, n):
        return self.x[i:i + n].copy()


class _FakeFaiss:
    IndexFlatIP = _FakeFlatIP

    @staticmethod
    def write_index(index, path):
        with open(path, 'wb') as f:
            np.save(f, index.x)

    @staticmethod
    def read_index(path):
        with open(path, 'rb') as f:
            x = np.load(f)
        index = _FakeFlatIP(x.shape[1])
        index.x = x
        return index


@pytest.fixture
def shared_dir(tmp_path, monkeypatch):
    try:
        import faiss
    except ImportError:
        faiss = _FakeFaiss
    monkeypatch.setattr(ri, '_faiss_module', faiss)
    monkeypatch.setattr(ri, 'EMBEDDING_DIM', 4)
    monkeypatch.setattr(ri, 'STATE_FILE', str(tmp_path / 'indexer_state.json'))
    return tmp_path


def _process(folder, domain='security'):
    """Un processus : son indexeur, ses index chargés depuis le disque à sa création."""
    ix = ri.RagIndexer.__new__(ri.RagIndexer)
    ix.indexes = {domain: ri.FaissIndex(domain, str(folder))}
    ix.embedder, ix.chunker = _Embedder(), ri.TextChunker()
    ix._state, ix._progress, ix._touched = ix._load_state(), {}, set()
    import threading
    ix._progress_lock = threading.Lock()
    return ix


def _vectors(n):
    return np.eye(4, dtype=np.float32)[:n]


def test_an_index_cleaned_by_another_process_is_not_rewritten_with_its_duplicates(shared_dir):
    seed = ri.FaissIndex('security', str(shared_dir))
    metas = [{'source': 'ofac', 'text': t, 'h': ri.chunk_key('ofac', t)} for t in ('régime A', 'régime A', 'régime B')]
    seed.add(_vectors(3), metas)
    seed.save()
    worker = _process(shared_dir)                                          # démarré avant le nettoyage
    shell = _process(shared_dir)
    assert shell.indexes['security'].dedupe() == {'before': 3, 'after': 2}
    worker._extract_incremental = lambda domain, since_id: [dict(DOC, text='Nouveau régime de sanctions. ' * 4)]
    assert worker.index_domain_incremental('security') == 1
    on_disk = ri.FaissIndex('security', str(shared_dir))
    assert on_disk.size == 3 and [m['text'] for m in on_disk.metadata][:2] == ['régime A', 'régime B']


def test_a_search_reads_an_index_rebuilt_by_another_process(shared_dir):
    reader = _process(shared_dir, 'actes')
    assert reader.indexes['actes'].size == 0
    writer = _process(shared_dir, 'actes')
    writer.indexes['actes'].add(_vectors(2), [{'source': 'cellar', 'text': 'Article 1'},
                                               {'source': 'cellar', 'text': 'Article 2'}])
    writer.indexes['actes'].save()
    assert reader.indexes['actes'].refresh() is True and reader.indexes['actes'].size == 2
    assert reader.indexes['actes'].refresh() is False                       # inchangé : pas de relecture


def test_two_processes_never_write_the_same_domain_at_once(shared_dir, monkeypatch):
    if ri.fcntl is None:
        pytest.fail('verrou entre processus indisponible sur ce système')
    shell, worker = _process(shared_dir), _process(shared_dir)
    worker._extract_incremental = lambda domain, since_id: [DOC]
    monkeypatch.setattr(ri, 'WRITE_WAIT_FULL_S', 0)
    with shell.indexes['security'].writer() as ok:                          # reconstruction en cours dans le shell
        assert ok
        assert worker.index_domain_incremental('security') == 0             # laissé au cycle suivant
        with pytest.raises(RuntimeError, match="en cours d'écriture"):
            worker.index_domain('security', force=True)
    assert not os.path.exists(shared_dir / 'idx_security_meta.json')       # rien écrit pendant le verrou
    assert worker.index_domain_incremental('security') == 1                 # verrou rendu : écriture


def test_the_cursors_written_by_another_process_are_kept(shared_dir):
    worker, shell = _process(shared_dir), _process(shared_dir)             # deux copies de l'état
    shell._save_state('actes', 101, 230)                                     # reconstruction dans le shell
    worker._save_state('rss', 40, 52)                                        # passe du worker, copie ancienne
    state = json.load(open(ri.STATE_FILE, encoding='utf-8'))
    assert (state['actes_docs'], state['actes_chunks'], state['rss_docs']) == (101, 230, 40)
