"""
Alertes et lectures dérivées du score GDELT (relevé réel du 25/10/2026, `fixtures/gdelt_risk_2026-10-25.json`).

Cinq alertes « Risque GDELT CRITICAL » valaient 70/100 : 50 (volume) + 0 (ton absent lu comme 0) + 20 (pays « Unknown » lu comme
concentration), avec 20 articles sans rapport (presse locale chinoise, véhicules, actions de pacotille). Elles étaient aussi lues par
le Trade-Bot (alertes critiques de 24 h, classement des risques). Les doublures prouvent la logique, pas les données de GDELT.
"""
import json
import pathlib
import types

import pytest

from Flask.fluxStrategiques import alerts_generator as ag
from Flask.fluxStrategiques.alerts_generator import FluxAlertsGenerator
from Flask.fluxStrategiques.gdelt_severity import measured_score, measured_tone, severity_from_tone, severity_score

FIXTURE = json.loads((pathlib.Path(__file__).parent / 'fixtures' / 'gdelt_risk_2026-10-25.json').read_text(encoding='utf-8'))


class FakeService:
    def __init__(self):
        self.published = []

    def publish_alert(self, **kw):
        self.published.append(kw)
        return len(self.published)

    def get_db_connection(self):
        raise RuntimeError('pas de base : aucun doublon')       # `_is_duplicate` répond alors False


def generator(monkeypatch, cached):
    g = FluxAlertsGenerator(types.SimpleNamespace(config={}))
    g._alerts_service = FakeService()
    g._gdelt_client = types.SimpleNamespace(get_geopolitical_risk=lambda code, days=7: cached)
    monkeypatch.setattr(ag, '_rc_get', lambda key: cached)
    return g


def measured(score=70.0, tone=-6.0):
    """Sortie de `get_geopolitical_risk` après correction : toutes les composantes mesurées."""
    return {'success': True, 'material': 'LITHIUM', 'risk_score': score, 'risk_class': 'computed', 'missing': [], 'reason': None,
            'components': {'volume': {'value': 50, 'max': 50, 'n': 30}, 'tone': {'value': 18, 'max': 30, 'n': 30}, 'geo': {'value': 2, 'max': 20, 'n': 30}},
            'avg_tone': tone, 'events_count': 30, 'countries': [('China', 20)],
            'details': [{'title': 'Mine halt', 'country': 'China', 'tone': -6.5, 'source_url': 'u', 'date': '2026-10-25'},
                        {'title': 'Calm article', 'country': 'China', 'tone': 0.4, 'source_url': 'u2', 'date': '2026-10-25'}]}


def test_the_real_cached_payload_of_25_october_no_longer_raises_a_critical_alert(monkeypatch):
    """Avant : ce payload exact (score 70, ton 0.0, pays Unknown) publiait « Risque GDELT CRITICAL: LITHIUM »."""
    g = generator(monkeypatch, FIXTURE['risk_data'])
    assert g._scan_gdelt('LITHIUM') == 0
    assert g._alerts_service.published == []
    assert 'antérieure' in g._skipped_gdelt['LITHIUM']


def test_an_absent_score_publishes_nothing_and_says_why(monkeypatch):
    absent = measured(score=None)
    absent.update(risk_class='absent', missing=['tone'], reason='composantes absentes : tone')
    absent['components']['tone'] = None
    absent['avg_tone'] = None
    for d in absent['details']:
        d['tone'] = None                                                  # cohérent : sans ton mesuré, aucun article n'en porte
    g = generator(monkeypatch, absent)
    assert g._scan_gdelt('LITHIUM') == 0 and g._alerts_service.published == []
    assert g._skipped_gdelt['LITHIUM'] == 'composantes absentes : tone'


def test_a_failed_collection_is_recorded_not_replaced_by_a_default_score(monkeypatch):
    """Avant : `risk_data.get('risk_score', 50) if risk_data else 50` — un score 50 pour une source muette."""
    g = generator(monkeypatch, {'success': False, 'error': 'HTTP 429 (limite de débit)', 'risk_score': None})
    assert g._scan_gdelt('LITHIUM') == 0 and g._alerts_service.published == []
    assert g._skipped_gdelt['LITHIUM'] == 'HTTP 429 (limite de débit)'


def test_a_fully_measured_score_still_raises_alerts_with_unchanged_thresholds(monkeypatch):
    g = generator(monkeypatch, measured(score=70.0))
    assert g._scan_gdelt('LITHIUM') == 2                                  # l'article à −6,5 (critique) + la synthèse (≥ 65)
    by_source = {p['source']: p for p in g._alerts_service.published}
    assert by_source['GDELT']['severity'] == 'critical' and by_source['GDELT']['metadata']['tone'] == -6.5
    assert by_source['GDELT_SYNTHESIS']['severity'] == 'critical' and by_source['GDELT_SYNTHESIS']['score'] == 70.0
    articles = [p for p in g._alerts_service.published if p['source'] == 'GDELT']
    assert [a['description'] for a in articles] == ['Mine halt']          # un ton de +0,4 n'est pas une alerte


def test_an_article_without_tone_has_no_severity_and_raises_no_alert(monkeypatch):
    payload = measured(score=30.0)
    payload['details'] = [{'title': 'Sans ton', 'country': 'China', 'tone': None, 'source_url': 'u', 'date': 'd'}]
    g = generator(monkeypatch, payload)
    assert g._scan_gdelt('LITHIUM') == 0 and g._alerts_service.published == []


@pytest.mark.parametrize('tone,expected', [(-5.1, 'CRITICAL'), (-5.0, 'HIGH'), (-2.1, 'HIGH'), (-2.0, 'MEDIUM'), (0.0, 'MEDIUM'),
                                           (None, None), ('n/a', None), (float('nan'), None), (True, None)])
def test_severity_thresholds_are_unchanged_and_an_absent_tone_has_no_severity(tone, expected):
    assert severity_from_tone(tone) == expected
    assert severity_score(expected) == {'CRITICAL': 9, 'HIGH': 7, 'MEDIUM': 5, None: None}[expected]


# ── Trade-Bot : lectures du score GDELT ─────────────────────────────────────

class RC:
    def __init__(self, data):
        self.data = data

    def get(self, key):
        v = self.data.get(key)
        return json.dumps(v) if v is not None else None

    def scan(self, cursor, match=None, count=100):
        prefix = match.rstrip('*')
        return 0, [k for k in self.data if k.startswith(prefix)]


def test_the_trade_bot_does_not_rank_a_material_whose_score_is_absent(monkeypatch):
    """Avant : `_safe_float(data.get('risk_score'), 0)` classait un score absent à 0 parmi les « risques ». Vrai code, faux Redis."""
    from Flask.modules.tradebot import context_builder as cb
    monkeypatch.setattr(cb, 'batch_read_contracted', lambda rc, keys: {k: types.SimpleNamespace(value={}) for k in keys})
    builder = cb.ContextBuilder.__new__(cb.ContextBuilder)
    rc = RC({'flux:gdelt:risk:LITHIUM': {'components': {}, 'risk_score': None}, 'flux:gdelt:risk:COBALT': {'components': {}, 'risk_score': 41.0},
             'flux:gdelt:risk:NICKEL': {'components': {}, 'risk_score': 0.0}})
    risks = builder._build_risk_context(rc)['supply_chain_risks']
    assert risks['top_risks'] == {'COBALT': 41.0, 'NICKEL': 0.0}          # LITHIUM absent ; un 0.0 mesuré reste une mesure
    assert risks['available'] is True


def test_the_trade_bot_flux_intelligence_says_when_gdelt_has_no_score(monkeypatch):
    from Flask.modules.tradebot import decision_framework as df
    monkeypatch.setattr(df.facteur_z, 'read', lambda rc, with_history=False: {'status': 'absent', 'sectors': {}})
    fw = df.DecisionFramework.__new__(df.DecisionFramework)
    rc = RC({'flux:gdelt:risk:LITHIUM': {'components': {}, 'risk_score': None, 'avg_tone': None, 'events_count': 100},
             'flux:gdelt:risk:COBALT': {'components': {}, 'risk_score': None, 'avg_tone': None, 'events_count': 80}})
    out = fw._build_flux_intelligence('LIT', rc)['gdelt_material_risk']
    assert out['available'] is False and 'absent' in out['interpretation']
    assert 'avg_risk' not in out                                           # avant : « Risque moyen modéré (0/100) »


def test_the_trade_bot_flux_intelligence_averages_only_real_scores(monkeypatch):
    from Flask.modules.tradebot import decision_framework as df
    monkeypatch.setattr(df.facteur_z, 'read', lambda rc, with_history=False: {'status': 'absent', 'sectors': {}})
    fw = df.DecisionFramework.__new__(df.DecisionFramework)
    rc = RC({'flux:gdelt:risk:LITHIUM': {'components': {}, 'risk_score': 60.0, 'avg_tone': -3.0, 'events_count': 40},
             'flux:gdelt:risk:COBALT': {'components': {}, 'risk_score': None, 'avg_tone': None, 'events_count': 80}})
    out = fw._build_flux_intelligence('LIT', rc)['gdelt_material_risk']
    assert out['available'] is True and out['avg_risk'] == 60.0
    detail = {d['material']: d for d in out['details']}
    assert detail['LITHIUM']['article_count'] == 40 and detail['COBALT']['article_count'] == 80    # avant : clé inexistante → 0


# ── Entrées de cache antérieures à la correction ────────────────────────────

def test_a_cache_entry_written_before_the_fix_is_never_read_as_a_measure():
    """Le relevé réel du 25/10 (score 70, ton 0.0, pays Unknown) n'a pas de composantes : ni score ni ton n'en sortent."""
    legacy = FIXTURE['risk_data']
    assert 'components' not in legacy and legacy['risk_score'] == 70.0 and legacy['avg_tone'] == 0.0
    assert measured_score(legacy) is None and measured_tone(legacy) is None


@pytest.mark.parametrize('value,expected', [(60, 60.0), (0, 0.0), (None, None), ('70', None), (True, None), (float('nan'), None)])
def test_a_verifiable_entry_gives_its_numbers_and_nothing_invented(value, expected):
    assert measured_score({'components': {}, 'risk_score': value}) == expected
    assert measured_tone({'components': {}, 'avg_tone': value}) == expected


def aggregator(cached, live):
    from Flask.fluxStrategiques.analytics import risk_aggregator as ra
    agg = ra.SupplyRiskAggregator.__new__(ra.SupplyRiskAggregator)
    agg.logger = types.SimpleNamespace(debug=lambda *a, **k: None)
    agg.calls = []
    agg.gdelt_client = types.SimpleNamespace(get_geopolitical_risk=lambda code, days=30: agg.calls.append(code) or live)
    agg.rss_enricher = types.SimpleNamespace(get_material_rss_signal=lambda code, days=30: {'metrics': {'risk_indicator': 40.0}})
    return agg, ra


def test_the_media_signal_ignores_the_legacy_gdelt_score_and_does_not_call_the_api_for_it(monkeypatch):
    """Avant : GDELT (70) pesait la moitié du signal médias (0,5 × 70 + 0,5 × RSS) de chaque matériau."""
    agg, ra = aggregator(FIXTURE['risk_data'], live=None)
    monkeypatch.setattr(ra, '_rc_get', lambda key: FIXTURE['risk_data'])
    out = agg._compute_media_intelligence('LITHIUM')
    assert out['data_source'] == 'RSS' and out['gdelt_score'] is None and out['risk_score'] == 40.0
    assert agg.calls == []                                                 # une entrée présente est une réponse : pas d'appel direct


def test_a_cached_absent_score_does_not_trigger_a_live_call_per_read(monkeypatch):
    agg, ra = aggregator(None, live=None)
    cached = {'components': {}, 'risk_score': None, 'avg_tone': None}
    monkeypatch.setattr(ra, '_rc_get', lambda key: cached)
    assert agg._compute_media_intelligence('LITHIUM')['data_source'] == 'RSS'
    assert agg.calls == []


def test_a_measured_gdelt_score_is_still_fused_with_rss_at_equal_weight(monkeypatch):
    agg, ra = aggregator(None, live=None)
    monkeypatch.setattr(ra, '_rc_get', lambda key: {'components': {}, 'risk_score': 60.0})
    out = agg._compute_media_intelligence('LITHIUM')
    assert out['data_source'] == 'GDELT+RSS' and out['risk_score'] == 50.0      # 0,5 × 60 + 0,5 × 40


def test_without_any_cache_entry_the_live_call_still_happens_once(monkeypatch):
    live = {'components': {}, 'risk_score': 30.0}
    agg, ra = aggregator(None, live=live)
    monkeypatch.setattr(ra, '_rc_get', lambda key: None)
    assert agg._compute_media_intelligence('LITHIUM')['gdelt_score'] == 30.0 and agg.calls == ['LITHIUM']


# ── Anciennes alertes de synthèse : non servies, non supprimées ─────────────

def _service_with_alerts(tmp_path):
    from Flask.fluxStrategiques import alerts_integration as ai
    svc = ai.FluxStrategiquesAlertsService(db_path=str(tmp_path / 'alerts.db'))
    svc.publish_alert(title='Risque GDELT CRITICAL: LITHIUM', material_code='LITHIUM', severity='critical', category='geopolitical',
                      source='GDELT_SYNTHESIS', score=70.0, metadata=FIXTURE['risk_data'])          # relevé réel : sans `components`
    svc.publish_alert(title='Risque GDELT CRITICAL: COBALT', material_code='COBALT', severity='critical', category='geopolitical',
                      source='GDELT_SYNTHESIS', score=70.0, metadata=measured(70.0))                  # format corrigé
    svc.publish_alert(title='Synthèse sans métadonnées', material_code='NICKEL', severity='critical', category='geopolitical',
                      source='GDELT_SYNTHESIS', score=70.0)
    svc.publish_alert(title='Signal RSS CRITICAL: LITHIUM', material_code='LITHIUM', severity='critical', category='supply_chain',
                      source='RSS_INTERNAL', score=61.4, metadata={'article_count': 200})
    return svc


def test_the_service_no_longer_serves_the_unverifiable_synthesis_alerts(tmp_path):
    """Avant : les 5 alertes à 70/100 étaient servies à l'écran des flux et au Trade-Bot (`flux_alerts`, critiques sur 24 h)."""
    svc = _service_with_alerts(tmp_path)
    titles = sorted(a['title'] for a in svc.get_alerts(hours=24))
    assert titles == ['Risque GDELT CRITICAL: COBALT', 'Signal RSS CRITICAL: LITHIUM']
    assert svc.get_alerts_count(hours=24)['critical'] == 2
    conn = svc.get_db_connection()
    assert conn.execute('SELECT COUNT(*) FROM flux_strategiques_alerts').fetchone()[0] == 4      # les lignes restent en base
    conn.close()


def test_omega_does_not_count_the_unverifiable_synthesis_alerts(tmp_path):
    from Flask.lib.omega_collector import OmegaCollector
    svc = _service_with_alerts(tmp_path)

    class Manager:
        def get_connection(self):
            return svc.get_db_connection()

    collector = OmegaCollector.__new__(OmegaCollector)
    collector._get_ctx = lambda: types.SimpleNamespace(economic_db_manager=Manager())
    assert collector._collect_flux_alerts() == {'flux_alerts': 2}
