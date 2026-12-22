"""
Couche « Anomalies marché » de /map.

Lot 1 (audit C1-C3) : la tâche Celery créait l'indicateur sans client yFinance ; sans client, aucun z-score, la couche
restait vide en production. Seconde cause : les catalogues étaient lus sous de mauvais noms (aucun proxy chargé).
Lot 3 (A2) : la MÉTHODE est revue — z robuste (médiane / MAD) sur le rendement du jour contre l'année écoulée,
médiane des proxys d'un matériau, un seul seuil (3,5). Mesuré : l'ancienne règle (niveau du cours contre les 20 jours
précédents, |z| ≥ 1,2) signalait 46 % des séries un jour donné ; la production montrait 8 matériaux sur 16.

Les séries de test sont déterministes (graine fixe), à rendements à queues lourdes (Student, 4 degrés de liberté).
"""

import ast
import importlib.util
import math
import pathlib
import random
from datetime import date, datetime, timedelta

import pytest

from Flask.modules.geopolitical.geo_coding import COUNTRY_COORDS as REAL_COORDS
from Flask.modules.geopolitical import market_anomalies as ma
from Flask.modules.geopolitical.market_anomalies import (
    CATALOGS, MIN_REFERENCE, NOTABLE_Z, REASON_EMPTY_CATALOG, REASON_NO_PRICES, STATUS_NO_DATA, STATUS_OK,
    WINDOW_DAYS, Z_THRESHOLD, analyze_closes, compute_market_anomalies, invert_country_materials, load_material_tickers,
    log_returns, material_tickers_from_catalogs, robust_z)

COORDS = {'CN': [35.86, 104.19], 'CD': [-4.04, 21.76], 'ZA': [-30.56, 22.94], 'AU': [-25.27, 133.78]}
COUNTRY_TO_MATERIALS = {'CD': ['COBALT'], 'CN': ['COBALT', 'LITHIUM', 'GERMANIUM'], 'AU': ['LITHIUM'], 'ZA': ['MANGANESE']}
TICKERS = {'COBALT': ['LIT', 'PICK'], 'LITHIUM': ['LIT'], 'GERMANIUM': [], 'MANGANESE': [],
           'TUNGSTEN': ['PICK']}       # TUNGSTEN : un proxy mais aucun pays -> ne peut rien produire sur la carte
START = date(2025, 6, 2)


def make_closes(n=300, seed=1, last_move=0.0, scale=0.015, df=4):
    """n clôtures : marche aléatoire à rendements de Student (écart-type ≈ scale), dernier rendement imposé."""
    rng = random.Random(seed)
    price, out = 100.0, []
    for _ in range(n - 1):
        t = rng.gauss(0, 1) / math.sqrt(rng.gammavariate(df / 2, 2 / df))
        price *= math.exp(t * scale / math.sqrt(df / (df - 2)))
        out.append(price)
    out.append(out[-1] * math.exp(last_move))
    return out


def rows(closes):
    return [{'date': (START + timedelta(days=i)).isoformat(), 'close': c} for i, c in enumerate(closes)]


class FakeYF:
    def __init__(self, by_ticker, fail=()):
        self.by_ticker, self.fail, self.calls = by_ticker, set(fail), []

    def get_historical_data(self, ticker, start_date=None, end_date=None, **kw):
        self.calls.append(ticker)
        if ticker in self.fail:
            raise RuntimeError('Yahoo indisponible')
        closes = self.by_ticker.get(ticker)
        if closes is None:
            return {'success': False}
        return {'success': True, 'data': rows(closes)}


def run(client, tickers=TICKERS, c2m=COUNTRY_TO_MATERIALS):
    return compute_market_anomalies(client, invert_country_materials(c2m), tickers, COORDS,
                                    now=datetime(2026, 10, 6, 12, 0))


# ── Statistique ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_log_returns_skips_corrupt_prices():
    assert log_returns([100, 110, 0, 120, -5, 130]) == [pytest.approx(math.log(1.1))]
    assert log_returns([100.0]) == [] and log_returns([]) == []


def test_robust_z_known_value():
    ref = [0.01, -0.01] * 100                      # médiane 0, MAD 0,01 -> échelle 0,014826
    assert robust_z(0.0519, ref) == pytest.approx(0.0519 / (1.4826 * 0.01), rel=1e-6)
    assert robust_z(-0.0519, ref) == pytest.approx(-0.0519 / (1.4826 * 0.01), rel=1e-6)


def test_robust_z_refuses_a_short_or_frozen_history():
    assert robust_z(0.05, [0.01, -0.01] * 20) is None              # trop court : pas de verdict
    assert robust_z(0.05, [0.0] * 200) is None                      # série figée (donnée périmée) : jamais /0
    assert robust_z(0.05, [0.01] * 200) is None


def test_robust_z_is_not_fooled_by_past_shocks_unlike_the_standard_deviation():
    """Quatre chocs passés de ±20 % gonflent l'écart-type : un mouvement de 6 % y paraît banal (z ≈ 2). La médiane et la
    MAD l'ignorent : le mouvement reste anormal pour CE cours."""
    ref = [0.01, -0.01] * 120 + [0.2, -0.2, 0.2, -0.2]          # symétrique : médiane 0, MAD 0,01
    mean = sum(ref) / len(ref)
    std = math.sqrt(sum((r - mean) ** 2 for r in ref) / (len(ref) - 1))
    assert 0.06 / std < 3.5                                         # écart-type : pas d'alerte
    assert robust_z(0.06, ref) >= Z_THRESHOLD                       # z robuste : alerte


def test_analyze_closes_needs_enough_history():
    assert analyze_closes(make_closes(n=MIN_REFERENCE)) is None
    assert analyze_closes(make_closes(n=MIN_REFERENCE + 2)) is not None
    assert analyze_closes([100.0] * 300) is None                    # figé


def test_analyze_closes_reports_the_move_and_context():
    v = analyze_closes(make_closes(last_move=0.10))
    assert v['z'] >= Z_THRESHOLD and v['return_pct'] == pytest.approx((math.exp(0.10) - 1) * 100)
    assert v['n_reference'] == WINDOW_DAYS and 5 < v['volatility_annual_pct'] < 40
    assert v['move_20d_pct'] is not None


def test_a_quiet_day_is_not_an_anomaly_and_a_shock_is_symmetric():
    assert abs(analyze_closes(make_closes(last_move=0.0))['z']) < 1
    up, down = analyze_closes(make_closes(last_move=0.12))['z'], analyze_closes(make_closes(last_move=-0.12))['z']
    assert up >= Z_THRESHOLD and down <= -Z_THRESHOLD


def _old_level_z(closes, window=20):
    """L'ancienne règle (price_volatility.calculate_zscore_anomaly) : niveau du cours contre les 20 jours précédents."""
    recent = closes[-(window + 1):-1]
    mean = sum(recent) / len(recent)
    std = math.sqrt(sum((p - mean) ** 2 for p in recent) / len(recent))
    return (closes[-1] - mean) / std


def test_calibration_old_rule_flagged_nearly_half_of_quiet_series_new_rule_does_not():
    """Séries SANS aucune nouvelle (marche aléatoire, dernier jour ordinaire). Mesure à l'origine de la revue (A2)."""
    quiet = [make_closes(seed=s, last_move=0.0, scale=0.02) for s in range(300)]
    old = sum(abs(_old_level_z(c)) >= 1.2 for c in quiet) / len(quiet)
    new = sum(abs(analyze_closes(c)['z']) >= Z_THRESHOLD for c in quiet) / len(quiet)
    assert old > 0.30                  # production : 8 matériaux sur 16
    assert new < 0.02                  # aucune de ces séries ne devrait déclencher (jour ordinaire)


def test_false_alarm_rate_on_ordinary_days_stays_low_for_heavy_tails():
    """Jour tiré au hasard dans la même loi (pas un jour forcé) : taux de fausses alertes par proxy et par jour."""
    flags = 0
    n = 600
    for s in range(n):
        c = make_closes(n=300, seed=1000 + s)                       # dernier rendement tiré dans la même loi
        flags += abs(analyze_closes(c)['z']) >= Z_THRESHOLD
    assert flags / n < 0.04          # simulation : ≈ 1,7 % (t5) à 2,8 % (t3) ; Student à 4 d.d.l. ici


# ── Construction de la couche ───────────────────────────────────────────────────────────────────────────────────

def test_invert_country_materials():
    inv = invert_country_materials(COUNTRY_TO_MATERIALS)
    assert sorted(inv['COBALT']) == ['CD', 'CN'] and inv['MANGANESE'] == ['ZA']


def test_sans_client_la_couche_est_vide_et_le_dit():
    """Le défaut d'origine : sans client, aucun cours. Le statut doit dire « aucune donnée », pas « aucune anomalie »."""
    class Broken:
        def get_historical_data(self, *a, **k):
            raise RuntimeError('pas de réseau')
    out = run(Broken())
    assert out['features'] == []
    assert out['metadata']['status'] == STATUS_NO_DATA and out['metadata']['reason'] == REASON_NO_PRICES
    assert out['metadata']['materials_analyzed'] == 0


def test_un_choc_sur_le_proxy_apparait_sur_les_pays_producteurs():
    out = run(FakeYF({'LIT': make_closes(seed=1, last_move=0.15), 'PICK': make_closes(seed=2, last_move=0.15)}))
    meta = out['metadata']
    assert meta['status'] == STATUS_OK and meta['materials_analyzed'] == 2 and meta['as_of'] is not None
    props = [f['properties'] for f in out['features']]
    assert {(p['material'], p['country']) for p in props} == {
        ('COBALT', 'CD'), ('COBALT', 'CN'), ('LITHIUM', 'CN'), ('LITHIUM', 'AU')}
    p = next(p for p in props if p['material'] == 'LITHIUM' and p['country'] == 'AU')
    assert p['z_score'] >= Z_THRESHOLD and p['direction'] == 'hausse_anormale' and p['color'] == '#ef4444'
    assert p['proxies'] == ['LIT'] and p['reference_days'] == WINDOW_DAYS and 'is_top_mover' not in p
    assert p['return_pct'] == pytest.approx((math.exp(0.15) - 1) * 100, abs=0.01)
    assert p['proxies_detail'][0]['ticker'] == 'LIT' and p['proxies_detail'][0]['z'] >= Z_THRESHOLD
    assert meta['proxy_based'] is True and meta['threshold'] == Z_THRESHOLD and meta['method'] == ma.METHOD
    assert meta['anomalies'] == 2 and meta['countries_affected'] == 3         # CD, CN, AU


def test_deux_materiaux_sur_le_meme_proxy_ne_font_qu_un_signal_independant():
    """Cinq terres rares sur MP Materials, six matériaux sur PICK : un choc = UN signal, pas plusieurs."""
    out = run(FakeYF({'LIT': make_closes(seed=1, last_move=0.15), 'PICK': make_closes(seed=2, last_move=0.15)}))
    assert {f['properties']['material'] for f in out['features']} == {'COBALT', 'LITHIUM'}
    assert out['metadata']['independent_signals'] == 2             # LIT et PICK, pas 3 ni 4


def test_un_seul_proxy_agite_ne_suffit_pas_pour_un_materiau_a_deux_proxys():
    """COBALT = médiane de LIT et PICK : LIT à +6 % (z ≈ 4) alors que PICK ne bouge pas -> pas d'anomalie COBALT ;
    LITHIUM (LIT seul) l'est."""
    lit, pick = make_closes(seed=1, last_move=0.06), make_closes(seed=2, last_move=0.0)
    assert analyze_closes(lit)['z'] >= Z_THRESHOLD > abs(analyze_closes(pick)['z'])      # prémisse
    out = run(FakeYF({'LIT': lit, 'PICK': pick}))
    mats = {f['properties']['material'] for f in out['features'] if not f['properties'].get('is_top_mover')}
    assert mats == {'LITHIUM'}


def test_une_chute_est_bleue():
    out = run(FakeYF({'LIT': make_closes(seed=1, last_move=-0.15), 'PICK': make_closes(seed=2, last_move=-0.15)}))
    assert out['features'] and all(f['properties']['color'] == '#3b82f6' for f in out['features'])
    assert all(f['properties']['direction'] == 'baisse_anormale' and f['properties']['z_score'] < 0 for f in out['features'])


def test_aucune_anomalie_est_distincte_de_aucune_donnee():
    out = run(FakeYF({'LIT': make_closes(seed=1), 'PICK': make_closes(seed=2)}))
    assert out['metadata']['status'] == STATUS_OK and out['metadata']['materials_analyzed'] == 2
    assert out['features'] == [] and out['metadata']['anomalies'] == 0


def test_mouvements_notables_sous_le_seuil_en_orange_quand_rien_ne_depasse():
    lit, pick = make_closes(seed=1, last_move=0.03), make_closes(seed=2, last_move=0.03)
    zs = [analyze_closes(c)['z'] for c in (lit, pick)]
    assert all(NOTABLE_Z <= z < Z_THRESHOLD for z in zs), zs                                  # prémisse
    out = run(FakeYF({'LIT': lit, 'PICK': pick}))
    tops = [f['properties'] for f in out['features']]
    assert tops and all(p['is_top_mover'] and p['color'] == '#ff9800' for p in tops)
    assert all(NOTABLE_Z <= abs(p['z_score']) < Z_THRESHOLD for p in tops)
    # sous le seuil : aucune ANOMALIE, deux mouvements notables (le popup précise « sous le seuil »)
    assert out['metadata']['anomalies'] == 0 and out['metadata']['notable_movers'] == 2


def test_chaque_proxy_n_est_lu_qu_une_fois_et_les_materiaux_sans_pays_ne_coutent_rien():
    client = FakeYF({'LIT': make_closes(seed=1), 'PICK': make_closes(seed=2)})
    out = run(client)
    assert sorted(client.calls) == ['LIT', 'PICK']                  # LIT sert COBALT et LITHIUM : une requête
    assert out['metadata']['materials_total'] == 4 and out['metadata']['tickers_total'] == 2


def test_materiaux_sans_proxy_signales_pas_devines():
    out = run(FakeYF({'LIT': make_closes(seed=1), 'PICK': make_closes(seed=2)}))
    assert out['metadata']['materials_without_proxy'] == ['GERMANIUM', 'MANGANESE']


def test_un_ticker_en_echec_ne_fait_pas_tomber_les_autres():
    out = run(FakeYF({'LIT': make_closes(seed=1, last_move=0.15), 'PICK': make_closes(seed=2, last_move=0.15)}, fail={'LIT'}))
    meta = out['metadata']
    assert meta['status'] == STATUS_OK and meta['tickers_failed'] == ['LIT'] and meta['tickers_analyzed'] == 1
    assert 'LITHIUM' in meta['materials_failed'] and 'COBALT' not in meta['materials_failed']
    # COBALT n'est plus jugé que sur PICK (un seul proxy) : l'entrée dit lesquels ont servi
    cobalt = [f['properties'] for f in out['features'] if f['properties']['material'] == 'COBALT']
    assert cobalt and cobalt[0]['proxies'] == ['PICK']


def test_historique_trop_court_ou_fige_n_est_pas_une_fausse_anomalie():
    out = run(FakeYF({'LIT': [100.0] * 10, 'PICK': [100.0] * 300}))
    assert out['features'] == [] and out['metadata']['status'] == STATUS_NO_DATA
    assert sorted(out['metadata']['tickers_failed']) == ['LIT', 'PICK']


def test_la_tache_celery_donne_le_client_yfinance_au_calcul():
    """Garde-fou de code : le calcul reçoit le connecteur (plus d'indicateur sans client, plus de proxy ignoré)."""
    src = (pathlib.Path(__file__).resolve().parents[3] / 'tasks' / 'scheduled_tasks.py').read_text(encoding='utf-8')
    start = src.index('def fetch_market_anomalies_snapshot')
    body = src[start:src.index("name='Flask.tasks.scheduled_tasks.fetch_who_snapshot'", start)]
    assert 'PriceVolatilityIndicator' not in body
    assert 'compute_market_anomalies(\n                yf_client,' in body


# ── Second défaut (constaté en production le 6 octobre : 72 avertissements / 4 passages = 18 par passage) ────────
# La tâche lisait CRITICAL_MINERALS / RARE_EARTHS / SEMICONDUCTORS (noms inexistants, getattr(mod, var, {})) :
# aucun matériau n'avait de ticker. Les tests ci-dessus injectaient leurs propres proxys et ne pouvaient pas le voir.
FLUX = pathlib.Path(__file__).resolve().parents[3] / 'fluxStrategiques'


def _real_catalogs():
    out = []
    for module_path, var in CATALOGS:
        path = FLUX / 'materials' / (module_path.rsplit('.', 1)[1] + '.py')
        spec = importlib.util.spec_from_file_location('cat_' + path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out.append(getattr(mod, var))              # AttributeError si le nom est faux : exactement le défaut d'origine
    return out


def _real_country_to_materials():
    tree = ast.parse((FLUX / 'intelligence_crossover.py').read_text(encoding='utf-8'))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', None) == 'COUNTRY_TO_MATERIALS' for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError('COUNTRY_TO_MATERIALS introuvable')


def test_les_noms_de_catalogues_existent_dans_les_modules():
    for module_path, var in CATALOGS:
        src = (FLUX / 'materials' / (module_path.rsplit('.', 1)[1] + '.py')).read_text(encoding='utf-8')
        names = {t.id for n in ast.parse(src).body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        assert var in names, f'{module_path} ne définit pas {var}'
    # les anciens noms n'existent nulle part : c'était le défaut
    for old in ('CRITICAL_MINERALS', 'RARE_EARTHS', 'SEMICONDUCTORS'):
        for module_path, _ in CATALOGS:
            src = (FLUX / 'materials' / (module_path.rsplit('.', 1)[1] + '.py')).read_text(encoding='utf-8')
            names = {t.id for n in ast.parse(src).body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
            assert old not in names


def test_les_vrais_catalogues_donnent_des_proxys():
    tickers = material_tickers_from_catalogs(_real_catalogs())
    assert len(tickers) >= 24
    assert tickers['LITHIUM'] == ['LIT', 'PICK']
    assert sum(1 for v in tickers.values() if v) >= 20
    assert tickers['GERMANIUM'] == [] and tickers['MANGANESE'] == []          # sans proxy : signalés comme tels


def test_toute_la_chaine_avec_les_vrais_catalogues_produit_des_points():
    """Vrais catalogues + vrai mapping pays + vraies coordonnées ; seul Yahoo est simulé (séries déterministes)."""
    seen = []

    class AnyYF:
        def get_historical_data(self, ticker, start_date=None, end_date=None, **kw):
            seen.append(ticker)
            shock = 0.15 if ticker in ('LIT', 'REMX', 'PICK') else 0.0
            return {'success': True, 'data': rows(make_closes(seed=sum(map(ord, ticker)), last_move=shock))}

    c2m = invert_country_materials(_real_country_to_materials())
    tickers = material_tickers_from_catalogs(_real_catalogs())
    out = compute_market_anomalies(AnyYF(), c2m, tickers, REAL_COORDS)
    meta = out['metadata']
    wanted = sorted({t for m, ts in tickers.items() if c2m.get(m) for t in ts})
    assert meta['status'] == STATUS_OK and meta['reason'] is None
    assert meta['materials_total'] == 18                      # les matériaux rattachés à un pays
    assert meta['materials_analyzed'] == 16                   # 18 moins GERMANIUM et MANGANESE (aucun proxy)
    assert sorted(meta['materials_without_proxy']) == ['GERMANIUM', 'MANGANESE']
    assert meta['tickers_total'] == len(wanted) and sorted(set(seen)) == wanted
    assert len(seen) == len(wanted), 'chaque proxy est interrogé une seule fois, même partagé par plusieurs matériaux'
    assert out['features'], 'la couche ne doit plus être vide'
    mats = {f['properties']['material'] for f in out['features'] if not f['properties'].get('is_top_mover')}
    assert {'LITHIUM', 'COBALT'} <= mats and 'GERMANIUM' not in mats
    # le choc porte sur LIT, REMX et PICK seulement : les matériaux dont AUCUN proxy n'a bougé ne sont pas signalés
    assert 'CERIUM' not in mats and 'SCANDIUM' not in mats
    assert meta['independent_signals'] <= 3                   # LIT, REMX, PICK : pas un signal par matériau


def test_catalogues_vides_ou_cours_absents_ne_sont_pas_confondus():
    c2m = invert_country_materials({'CN': ['COBALT']})
    out = compute_market_anomalies(FakeYF({}), c2m, {}, COORDS)                      # aucun ticker chargé
    assert out['metadata']['status'] == STATUS_NO_DATA and out['metadata']['reason'] == REASON_EMPTY_CATALOG
    out = compute_market_anomalies(FakeYF({}), c2m, {'COBALT': ['LIT']}, COORDS)     # Yahoo ne répond rien
    assert out['metadata']['status'] == STATUS_NO_DATA and out['metadata']['reason'] == REASON_NO_PRICES


def test_un_nom_de_catalogue_faux_est_journalise_pas_avale(monkeypatch):
    import Flask.modules.geopolitical.market_anomalies as ma
    monkeypatch.setattr(ma, 'CATALOGS', (('Flask.fluxStrategiques.materials.critical_minerals', 'CRITICAL_MINERALS'),))
    logged = []

    class Log:
        def error(self, msg):
            logged.append(msg)

    assert ma.load_material_tickers(Log()) == {}
    assert any('illisible' in m for m in logged) and any('aucun proxy' in m for m in logged)


def test_la_tache_utilise_load_material_tickers():
    src = (pathlib.Path(__file__).resolve().parents[3] / 'tasks' / 'scheduled_tasks.py').read_text(encoding='utf-8')
    start = src.index('def fetch_market_anomalies_snapshot')
    body = src[start:src.index("name='Flask.tasks.scheduled_tasks.fetch_who_snapshot'", start)]
    assert 'load_material_tickers(logger)' in body
    assert 'getattr(mod, var, {})' not in body                    # le repli silencieux d'origine
