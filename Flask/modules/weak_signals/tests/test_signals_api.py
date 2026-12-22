"""
API et interface des signaux faibles : routes en lecture, mise en forme des séries, traductions en cinq langues, onglet, redirection
de l'ancienne page. Les clés de traduction utilisées par le JavaScript et le gabarit doivent exister dans les cinq langues.
"""

import csv
import io
import json
import math
import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

flask = pytest.importorskip('flask')

from Flask.modules.weak_signals import detect, registry, routes, runner, stats, view   # noqa: E402
from Flask.modules.weak_signals.store import MemorySignalStore, Observation               # noqa: E402

ROOT = Path(__file__).resolve().parents[4]
LANGS = ('fr', 'en', 'es', 'ru', 'zh')
TODAY = date.today()


def load(lang):
    return json.loads((ROOT / 'static' / 'i18n' / f'{lang}.json').read_text(encoding='utf-8'))


def flat(node, prefix=''):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from flat(v, f'{prefix}{k}.')
    else:
        yield prefix[:-1], node


# --- traductions ------------------------------------------------------------------------------------------------------------

def test_the_five_languages_have_exactly_the_same_signal_keys():
    keys = {lang: {k for k, _ in flat(load(lang)['signals'])} | {'security.tab_signals'} for lang in LANGS}
    assert len(keys['fr']) > 100
    for lang in LANGS[1:]:
        assert keys[lang] == keys['fr'], (lang, sorted(keys['fr'] ^ keys[lang])[:5])


def test_no_translation_is_empty_and_other_languages_are_really_translated():
    fr = dict(flat(load('fr')['signals']))
    for lang in LANGS:
        for key, value in flat(load(lang)['signals']):
            assert isinstance(value, str) and value.strip(), (lang, key)
    for lang in ('en', 'es', 'ru', 'zh'):
        other = dict(flat(load(lang)['signals']))
        # mots identiques d'une langue à l'autre : « Percentile », « observations » (anglais) ; rien d'autre
        allowed = {'ui.col_pct', 'ui.percentile', 'ui.observations'} if lang == 'en' else set()
        same = [k for k in fr if other[k] == fr[k] and not k.startswith('level.none') and k not in allowed]
        assert same == [], (lang, same[:5])


def test_the_french_dictionary_is_the_registry_text():
    """Le registre est la source du français : les deux ne peuvent pas diverger."""
    fr = load('fr')['signals']
    assert set(fr['metrics']) == {m.i18n_key for m in registry.METRICS} and set(fr['limits']) == set(registry.LIMITS_FR)
    for metric in registry.METRICS:
        assert fr['metrics'][metric.i18n_key] == {'label': metric.label, 'method': metric.method}
    assert fr['limits'] == registry.LIMITS_FR


def test_units_are_translated_codes_with_a_french_text_in_the_registry():
    used = {m.unit_key for m in registry.METRICS}
    assert used == set(registry.UNITS_FR)                                           # aucune unité orpheline ni manquante
    for lang in LANGS:
        assert set(load(lang)['signals']['units']) == used, lang
    assert load('fr')['signals']['units'] == registry.UNITS_FR
    assert registry.BY_ID['log.ais_transit'].unit == 'navires par jour'


def test_translation_keys_never_contain_a_dot():
    """Le moteur d'i18n coupe les clés sur les points : `log.ais_transit` serait cherché dans log -> ais_transit et jamais trouvé
    (défaut vu dans Chromium : les libellés restaient en français)."""
    keys = [m.i18n_key for m in registry.METRICS]
    assert len(keys) == len(set(keys)) and all('.' not in k and re.fullmatch(r'[a-z_]+', k) for k in keys)
    for lang in LANGS:
        for group in ('metrics', 'limits', 'recorder', 'status', 'level', 'dir', 'ui', 'units', 'family', 'stance', 'flag', 'shift',
                      'corro', 'result'):
            assert all('.' not in k for k in load(lang)['signals'][group]), (lang, group)


def test_every_translation_key_used_by_the_script_and_the_template_exists():
    script = (ROOT / 'static/js/signals_tab.js').read_text(encoding='utf-8')
    template = (ROOT / 'templates/security_governance.html').read_text(encoding='utf-8')
    fr = {k for k, _ in flat(load('fr')['signals'])}
    used = set(re.findall(r"'signals\.([a-z_]+(?:\.[a-z_]+)*)'", script)) | set(re.findall(r'data-i18n="signals\.([a-z_.]+)"', template))
    columns = set(re.findall(r"'((?:col|kpi)_[a-z_]+)'", script))                      # clés construites : t('signals.ui.' + k)
    used |= {f'ui.{c}' for c in columns}
    dynamic = {'metrics', 'limits', 'level', 'status', 'dir', 'recorder', 'units'}
    missing = sorted(k for k in used if k not in fr and k not in dynamic)
    assert missing == [] and len(used) > 40
    prefixes = set(re.findall(r"t\('signals\.([a-z]+)\.' \+", script))
    assert prefixes - {'ui'} <= dynamic and prefixes >= {'metrics', 'limits', 'level', 'status', 'dir', 'recorder', 'ui', 'units'}
    for level in ('watch', 'active', 'extreme'):
        assert f'level.{level}' in fr
    for status in (detect.OK, detect.BUILDING, detect.NO_DISPERSION, detect.NO_VALUE, detect.LOW_LEVEL, 'stale'):
        assert f'status.{status}' in fr
    assert {'archive', 'facteur_z', 'investo_sectors', 'omega_births', 'measures_rhythm', 'media_themes'} <= {k.split('.')[1] for k in fr if k.startswith('recorder.')}
    assert 'tab_signals' in load('fr')['security']


def test_the_translated_vocabularies_cover_what_the_producers_can_write():
    """Les groupes que le script construit à la volée (famille, sens, mesure lue dans le texte, mesure de bascule, corroboration,
    résultat de vote) doivent avoir une entrée pour TOUT ce que les producteurs peuvent écrire : sinon l'écran affiche le code brut.
    Les ensembles viennent du code de production, pas d'une liste recopiée."""
    from Flask.modules.relations import bilateral_shift, un_parse
    from Flask.modules.relations.model import STANCES
    families = {view._family({'source': s}) for s in view.DATED_SOURCES} | {view._family({'kind': k}) for k in view.DATED_KINDS}
    producers = {'family': families, 'stance': set(STANCES), 'flag': set(un_parse.resolution_flags('')),
                 'shift': set(bilateral_shift.METRICS), 'corro': set(bilateral_shift.FAMILY_LABELS),
                 'result': {'adopted', 'rejected', 'vetoed', 'not_adopted', 'unknown'}}              # un_parse.parse_vote : `result`
    assert families == {'un_resolution', 'un_vote', 'bilateral_shift', 'advisory'}
    for lang in LANGS:
        signals = load(lang)['signals']
        for group, produced in producers.items():
            assert produced <= set(signals[group]), (lang, group, sorted(produced - set(signals[group])))
    script = (ROOT / 'static/js/signals_tab.js').read_text(encoding='utf-8')
    assert set(re.findall(r"dated\('([a-z]+)'", script)) == set(producers)                            # aucun groupe oublié ni inventé


# --- onglet et redirection --------------------------------------------------------------------------------------------------

def test_the_tab_is_wired_into_the_security_governance_page():
    html = (ROOT / 'templates/security_governance.html').read_text(encoding='utf-8')
    assert "showTab('signals',this)" in html and 'id="tab-signals"' in html and 'data-i18n="security.tab_signals"' in html
    assert "if (tab==='signals' && window.SignalsTab) window.SignalsTab.load();" in html
    assert 'js/signals_tab.js' in html
    # ouverture directe : le bloc DOMContentLoaded lit l'ancre #signaux puis ouvre l'onglet avec son bouton
    opening = re.search(r"addEventListener\('DOMContentLoaded', function \(\) \{\s*if \(location\.hash === '#signaux'\) \{\s*"
                        r"var b = document\.getElementById\('btn-tab-signals'\);\s*if \(b\) showTab\('signals', b\);", html)
    assert opening is not None and 'id="btn-tab-signals"' in html
    assert "history.replaceState(null, '', '#signaux')" in html                         # l'onglet inscrit son ancre dans l'adresse
    assert html.count('chart.js@') == 0                                              # un seul chargement de Chart.js, celui de la base
    assert 'chart.js@' in (ROOT / 'templates/base_emma.html').read_text(encoding='utf-8')
    for ident in ('sig-kpis', 'sig-events', 'sig-dated', 'sig-series', 'sig-recorders', 'sig-show-watch', 'sig-show-building'):
        assert f'id="{ident}"' in html


@pytest.mark.skipif(not shutil.which('node'), reason='node absent')
def test_the_tab_script_has_valid_syntax():
    done = subprocess.run(['node', '--check', str(ROOT / 'static/js/signals_tab.js')], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def test_the_old_page_redirects_to_the_tab_and_its_dead_files_are_gone():
    from Flask.modules.main.routes import create_main_blueprint
    app = flask.Flask(__name__, template_folder=str(ROOT / 'templates'))
    app.register_blueprint(create_main_blueprint(SimpleNamespace(app=app)))
    for path in ('/weak-indicators', '/weak-indicators/'):
        response = app.test_client().get(path)
        assert response.status_code == 302 and response.headers['Location'].endswith('/security-governance#signaux')
    for gone in ('templates/weak_indicators.html', 'static/js/weak-indicators.js', 'static/js/weak-indicators-unified.js'):
        assert not (ROOT / gone).exists()


def test_i18n_cache_tag_was_bumped_with_the_new_keys():
    # Les navigateurs gardent le dictionnaire en cache : chaque ajout de clés doit faire avancer l'étiquette de version
    # (20261014 : clés des signaux ; 20261015 : archives des rapports ; 20261016 : relations et décisions ; 20261017 : médias). Les deux fichiers
    # portent la MÊME étiquette.
    import re
    in_js = re.search(r'/static/i18n/\$\{lang\}\.json\?v=(\d+)', (ROOT / 'static/js/i18n.js').read_text(encoding='utf-8')).group(1)
    in_base = re.search(r"js/i18n\.js'\) \}\}\?v=(\d+)", (ROOT / 'templates/base_emma.html').read_text(encoding='utf-8')).group(1)
    assert in_js == in_base and int(in_js) >= 20261017


# --- mise en forme des séries -----------------------------------------------------------------------------------------------

def stored_series(metric_id='mkt.cascade_index', subject='system:cascade', values=None, end=TODAY):
    values = values if values is not None else [50.0 + (i % 5) * 0.5 for i in range(60)]
    store = MemorySignalStore()
    store.upsert_observations([Observation(metric_id, subject, end - timedelta(days=len(values) - 1 - i), v, 1, {}) for i, v in enumerate(values)])
    return store, store.series(metric_id, subject)


def test_series_payload_gives_each_day_its_own_reference_band():
    metric = registry.BY_ID['mkt.cascade_index']
    _, series = stored_series()
    payload = view.series_payload(metric, 'system:cascade', series, days=30)
    pts = payload['points']
    assert len(pts) == 31 and pts[-1]['day'] == TODAY.isoformat()                       # 30 jours en arrière, jour courant inclus
    assert all(p['lower'] < p['median'] < p['upper'] for p in pts if p['median'] is not None)
    day = TODAY
    ref = detect.read_day(series, day, **metric.detect_kwargs()).ref
    half = detect.WATCH_Z * ref.mad_effective / stats.Z_FACTOR
    assert pts[-1]['median'] == pytest.approx(ref.median) and pts[-1]['upper'] == pytest.approx(ref.median + half)
    assert payload['latest']['status'] == detect.OK and payload['latest']['level'] == 'none'


def test_the_band_of_a_log_transformed_metric_is_given_back_in_the_original_unit():
    ref = stats.reference([math.log1p(v) for v in (100, 110, 95, 105, 98, 102, 100, 108, 97, 103, 101, 99, 104, 96)], floor_rel=0.0)
    median, lower, upper = view.band(ref, 'log1p')
    assert 95 < median < 110 and lower < median < upper and lower > 0                    # positif : un nombre de navires
    plain = view.band(stats.reference([1, 2, 3, 4, 5], floor_rel=0.0), None)
    assert plain[0] == 3.0 and plain[2] - plain[0] == pytest.approx(detect.WATCH_Z * 1.0 / stats.Z_FACTOR)


def test_a_young_series_has_points_but_no_band_and_says_it_is_building():
    metric = registry.BY_ID['mkt.cascade_index']
    _, series = stored_series(values=[50.0 + i for i in range(8)])
    payload = view.series_payload(metric, 'system:cascade', series, days=90)
    assert len(payload['points']) == 8 and all(p['median'] is None for p in payload['points'])
    assert payload['latest']['status'] == detect.BUILDING and payload['latest']['needed'] == 14 and payload['latest']['level'] == 'none'
    assert view.series_payload(metric, 'system:cascade', {}, 90)['points'] == []


def test_a_persistent_shift_shows_up_as_active_in_the_latest_reading():
    metric = registry.BY_ID['mkt.cascade_index']
    _, series = stored_series(values=[50.0 + (i % 5) * 0.5 for i in range(40)] + [80.0, 81.0, 82.0])
    latest = view.series_payload(metric, 'system:cascade', series, 90)['latest']
    assert latest['level'] in ('active', 'extreme') and latest['direction'] == 'up' and latest['persistence'][0] >= 2 and latest['z'] > 10


def test_csv_export_has_one_row_per_day_with_the_reference():
    metric = registry.BY_ID['mkt.cascade_index']
    _, series = stored_series()
    payload = view.series_payload(metric, 'system:cascade', series, days=10)
    rows = list(csv.reader(io.StringIO(view.to_csv(payload))))
    assert rows[0] == ['metric', 'subject', 'unit', 'day', 'value', 'reference_median', 'band_lower', 'band_upper', 'z', 'status']
    assert len(rows) == 12 and rows[-1][3] == TODAY.isoformat() and rows[-1][0] == 'mkt.cascade_index' and rows[-1][9] == 'ok'
    for row, point in zip(rows[1:], payload['points']):
        assert row[4:8] == [str(point['value']), str(point['median']), str(point['lower']), str(point['upper'])]
        assert row[5] != '' and float(row[6]) < float(row[5]) < float(row[7])           # la bande de référence est bien exportée
        assert float(row[8]) == pytest.approx(point['z'])
    young = view.series_payload(metric, 'system:cascade', stored_series(values=[50.0 + i for i in range(8)])[1], 90)
    assert all(row[5] == '' and row[6] == '' and row[7] == '' for row in list(csv.reader(io.StringIO(view.to_csv(young))))[1:])


def test_non_finite_values_never_leave_the_view():
    metric = registry.BY_ID['mkt.cascade_index']
    _, series = stored_series()
    series[TODAY - timedelta(days=3)] = float('nan')
    series[TODAY - timedelta(days=2)] = float('inf')
    payload = view.series_payload(metric, 'system:cascade', series, days=10)
    json.dumps(payload, allow_nan=False)                                                  # ValueError si un NaN ou un infini subsiste
    by_day = {p['day']: p for p in payload['points']}
    for back in (3, 2):
        point = by_day[(TODAY - timedelta(days=back)).isoformat()]
        assert point['value'] is None and point['z'] is None and point['status'] == detect.NO_VALUE
    assert view._clean(float('-inf')) is None and view._clean(True) is None and view._clean('3') is None and view._clean(2) == 2.0
    # un relevé sans valeur n'affiche jamais un niveau : le dernier jour sans écart ne peut pas être classé
    series[TODAY] = float('nan')
    latest = view.series_payload(metric, 'system:cascade', series, days=10)['latest']
    assert latest['status'] == detect.NO_VALUE and latest['level'] == 'none' and latest['z'] is None and latest['direction'] is None


@pytest.mark.skipif(not shutil.which('node'), reason='node absent')
def test_the_script_builds_the_same_translation_key_as_the_registry():
    script = (ROOT / 'static/js/signals_tab.js').read_text(encoding='utf-8')
    function = re.search(r'function keyOf\(id\) \{.*?\}', script).group(0)
    ids = json.dumps([m.id for m in registry.METRICS])
    program = function + f"; console.log(JSON.stringify({ids}.map(keyOf)));"
    done = subprocess.run(['node', '-e', program], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [m.i18n_key for m in registry.METRICS]
    assert any('.' in m.id for m in registry.METRICS) and all('.' not in k for k in json.loads(done.stdout))


# --- routes -----------------------------------------------------------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    app = flask.Flask(__name__)
    app.register_blueprint(routes.create_signals_blueprint())
    store, _ = stored_series()
    app.config['SIGNALS_STORE'] = store
    data = {}
    monkeypatch.setattr(routes, '_read', lambda key: data.get(key))
    return app.test_client(), data, store


def event(metric='mkt.cascade_index', level='watch', z=2.7, **kw):
    return dict({'metric': metric, 'subject': 'system:cascade', 'day': TODAY.isoformat(), 'level': level, 'direction': 'up', 'z': z,
                 'percentile': 99.0, 'value': 50.0, 'raw': 50.0, 'reference': {'method': 'median_mad', 'n': 28, 'median': 50.0},
                 'hits': 1, 'reads': 3, 'quality': {}}, **kw)


def test_status_is_warming_until_a_pass_has_run(client):
    c, data, _ = client
    body = c.get('/signals/api/status').get_json()
    assert body == {'success': True, 'warming': True, 'status': None}
    data[runner.KEY_STATUS] = {'ok': True, 'levels': {'watch': 1}}
    body = c.get('/signals/api/status').get_json()
    assert body['warming'] is False and body['status']['levels'] == {'watch': 1}


def test_signals_are_sorted_by_level_then_by_size_and_carry_their_measure_description(client):
    c, data, _ = client
    assert c.get('/signals/api/signals').get_json()['warming'] is True
    data[runner.KEY_SIGNALS] = {'generated_at': 'x', 'events': [
        event(level='watch', z=2.6), event(metric='log.lsi_score', level='extreme', z=-5.5), event(level='active', z=3.8),
        event(level='active', z=-4.4), event(metric='unknown.metric', level='extreme', z=99)]}
    events = c.get('/signals/api/signals').get_json()['events']
    assert [(e['level'], e['z']) for e in events] == [('extreme', -5.5), ('active', -4.4), ('active', 3.8), ('watch', 2.6)]
    info = events[0]['info']
    assert info['id'] == 'log.lsi_score' and info['i18n_key'] == 'log_lsi_score' and info['derived'] is True and info['limits'] == ['derived', 'lsi_dead_components']
    assert info['limits_fr']['derived'] == registry.LIMITS_FR['derived'] and info['panel'] == 'flows'


def test_non_finite_numbers_never_reach_the_json(client):
    c, data, _ = client
    data[runner.KEY_SIGNALS] = {'generated_at': 'x', 'events': [event(z=float('nan'), reference={'median': float('inf')})]}
    response = c.get('/signals/api/signals')
    assert response.status_code == 200 and 'NaN' not in response.get_data(as_text=True) and 'Infinity' not in response.get_data(as_text=True)


def test_metrics_lists_the_whole_registry(client):
    c, _, _ = client
    body = c.get('/signals/api/metrics').get_json()
    assert [m['id'] for m in body['metrics']] == [m.id for m in registry.METRICS] and body['limits'] == registry.LIMITS_FR


def test_series_route_validates_its_parameters(client):
    c, _, _ = client
    for query in ('', 'metric=nope&subject=system:cascade', 'metric=mkt.cascade_index&subject=Ormuz', 'metric=mkt.cascade_index&subject=zone:'):
        assert c.get(f'/signals/api/series?{query}').status_code == 400
    assert c.get('/signals/api/series?metric=mkt.cascade_index&subject=system:cascade&format=xml').status_code == 400
    assert c.get('/signals/api/series?metric=mkt.cascade_index&subject=system:cascade&days=abc').status_code == 200   # repli : 90


def test_series_route_returns_points_and_reference(client):
    c, _, _ = client
    body = c.get('/signals/api/series?metric=mkt.cascade_index&subject=system:cascade&days=20').get_json()
    assert body['success'] and len(body['series']['points']) == 21 and body['info']['id'] == 'mkt.cascade_index'
    assert body['series']['latest']['reference']['n'] == 28 and body['series']['latest']['status'] == 'ok'
    huge = c.get('/signals/api/series?metric=mkt.cascade_index&subject=system:cascade&days=999999').get_json()
    assert len(huge['series']['points']) == 60                                                                  # bornée par ce qui existe


def test_series_route_csv_export(client):
    c, _, _ = client
    response = c.get('/signals/api/series?metric=mkt.cascade_index&subject=system:cascade&days=10&format=csv')
    assert response.status_code == 200 and response.mimetype == 'text/csv'
    assert 'attachment; filename="mkt.cascade_index_system-cascade.csv"' == response.headers['Content-Disposition']
    assert response.get_data(as_text=True).splitlines()[0].startswith('metric,subject,unit,day,value,reference_median')


def test_a_store_failure_is_a_clean_500_without_details(client):
    c, _, store = client
    store.series = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('mot de passe: secret'))
    response = c.get('/signals/api/series?metric=mkt.cascade_index&subject=system:cascade')
    assert response.status_code == 500 and 'secret' not in response.get_data(as_text=True)


def test_the_module_registers_its_blueprint():
    from Flask.modules.weak_signals import init_weak_signals
    app = flask.Flask(__name__)
    init_weak_signals(SimpleNamespace(app=app))
    assert {r.rule for r in app.url_map.iter_rules()} >= {'/signals/api/status', '/signals/api/signals', '/signals/api/metrics', '/signals/api/series'}
    factory = (ROOT / 'Flask/app_factory.py').read_text(encoding='utf-8')
    assert "_init_module('weak_signals', init_weak_signals, ctx)" in factory
