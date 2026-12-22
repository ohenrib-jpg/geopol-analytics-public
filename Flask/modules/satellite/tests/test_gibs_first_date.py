"""
Début des séries GIBS et bornes du sélecteur de dates (audit satellite de décembre 2026, reste de 0.4).

Constat sur l'ancien code : le panneau ne bornait pas le sélecteur de dates (sauf une borne inventée, le 08/05/2012,
dans une fonction jamais appelée). Une date antérieure au début d'une série demandait une tuile à GIBS, qui répondait
404, et le message ne disait que la dernière date servie. Le début de chaque série est maintenant lu dans son domaine
temporel (`DescribeDomains`), une fois par jour, dans un cache partagé entre les workers. Ces tests échouent sur
l'ancien code.

Entrées : réponses `DescribeDomains` réelles de GIBS, relevées le 08/12/2026 vers 21:35 UTC (VIIRS NOAA-20 et NOAA-21
en couleurs naturelles, NDVI Aqua de 16 jours, tronqué à ses premières et dernières périodes). Les doublures (fausse
session HTTP, faux cache) prouvent la logique, pas ce que GIBS sert demain : commande de contrôle au § 8.6 de l'audit.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from Flask.modules.satellite.services.gibs_service import GIBSService, first_date_of_domain

NOW = datetime(2026, 12, 8, 21, 35, tzinfo=timezone.utc)
NS = "<Domains xmlns:ows='http://www.opengis.net/ows/1.1'><SpaceDomain><BoundingBox crs='urn:ogc:def:crs:EPSG::3857' " \
     "minx='-20037508.342789' miny='-20037508.342789' maxx='20037508.342789' maxy='20037508.342789'/></SpaceDomain>"
N20_TC_DOMAIN = (NS + "<DimensionDomain><ows:Identifier>time</ows:Identifier><Domain>2018-01-05/2018-02-21/P1D,"
                 "2018-02-24/2018-03-12/P1D,2018-03-14/2019-12-31/P1D,2020-01-02/2022-01-12/P1D,"
                 "2022-01-14/2026-12-08/P1D</Domain><Size>5</Size></DimensionDomain></Domains>")
N21_TC_DOMAIN = (NS + "<DimensionDomain><ows:Identifier>time</ows:Identifier><Domain>2023-02-10/2023-02-23/P1D,"
                 "2023-02-25/2023-03-09/P1D,2023-03-11/2023-04-17/P1D,2023-04-19/2023-07-08/P1D,"
                 "2023-07-10/2023-08-26/P1D,2023-08-28/2023-11-21/P1D,2023-11-23/2024-01-14/P1D,"
                 "2024-01-16/2024-02-26/P1D,2024-02-29/2026-12-09/P1D"
                 "</Domain><Size>9</Size></DimensionDomain></Domains>")
AQUA_NDVI_DOMAIN = (NS + "<DimensionDomain><ows:Identifier>time</ows:Identifier><Domain>2002-07-04/2002-12-27/P16D,"
                    "2003-01-09/2003-12-27/P16D,2025-01-09/2025-12-27/P16D,2026-01-09/2026-11-09/P16D</Domain>"
                    "<Size>25</Size></DimensionDomain></Domains>")
INVALID_LAYER = ("<ExceptionReport xmlns:ows='http://www.opengis.net/ows/1.1' xml:lang='en' version='1.1.0'>"
                 "<Exception exceptionCode='InvalidParameterValue' locator=''><ExceptionText>Invalid Layer"
                 "</ExceptionText></Exception></ExceptionReport>")

N20_TC = {'gibs_product': 'VIIRS_NOAA20_CorrectedReflectance_TrueColor', 'gibs_format': 'jpg', 'gibs_tilematrixset':
          'GoogleMapsCompatible_Level9', 'gibs_max_zoom': 9, 'date_support': True, 'gibs_max_age_days': 3}
N21_TC = dict(N20_TC, gibs_product='VIIRS_NOAA21_CorrectedReflectance_TrueColor')
AQUA_NDVI = {'gibs_product': 'MODIS_Aqua_L3_NDVI_16Day', 'gibs_format': 'png', 'gibs_tilematrixset':
             'GoogleMapsCompatible_Level9', 'gibs_max_zoom': 9, 'date_support': True, 'gibs_max_age_days': 45}
GOES_E = {'gibs_product': 'GOES-East_ABI_FireTemp', 'gibs_format': 'png', 'gibs_tilematrixset':
          'GoogleMapsCompatible_Level7', 'gibs_max_zoom': 7, 'date_support': False, 'gibs_time_step': 'PT10M',
          'gibs_max_age_hours': 3}
N20_DEC7 = (N20_TC['gibs_product'], '2026-12-07')
BLACK_MARBLE = {'gibs_product': 'VIIRS_Black_Marble', 'gibs_format': 'png', 'gibs_tilematrixset':
                'GoogleMapsCompatible_Level8', 'gibs_max_zoom': 8, 'date_support': False}


class FakeGibs:
    """GIBS réduit à la tuile 0/0/0 (HEAD, en-tête `layer-time-actual`) et au domaine temporel (GET)."""

    def __init__(self, heads=None, domains=None):
        self.heads, self.domains = heads or {}, domains or {}
        self.head_calls, self.get_calls = [], []

    def head(self, url, timeout=None):
        product, time = url.split('/best/')[1].split('/')[0], url.split('/default/')[1].split('/')[0]
        self.head_calls.append((product, time))
        status, actual = self.heads.get((product, time), (404, None))
        return SimpleNamespace(status_code=status, headers={'layer-time-actual': actual} if actual else {})

    def get(self, url, timeout=None):
        product = url.split('/best/1.0.0/')[1].split('/')[0]
        self.get_calls.append(product)
        answer = self.domains.get(product, (404, INVALID_LAYER))
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(status_code=answer[0], text=answer[1])


class FakeRedis:
    """Cache partagé entre deux services (deux workers gunicorn)."""

    def __init__(self):
        self.values, self.ttls = {}, {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, ttl):
        self.values[key], self.ttls[key] = value, ttl


def latest(product, day='2026-12-08'):
    return {(product, 'default'): (200, f'{day}T00:00:00Z')}


# ── Lecture du domaine ───────────────────────────────────────────────────────────────────────────────────────────

def test_the_first_date_is_the_start_of_the_first_period_of_the_real_domain():
    assert first_date_of_domain(N20_TC_DOMAIN) == '2018-01-05'
    assert first_date_of_domain(N21_TC_DOMAIN) == '2023-02-10'
    assert first_date_of_domain(AQUA_NDVI_DOMAIN) == '2002-07-04'
    assert first_date_of_domain(INVALID_LAYER) is None
    assert first_date_of_domain('<html>maintenance</html') is None


def test_each_daily_layer_states_the_start_of_its_series():
    gibs = FakeGibs({**latest(N20_TC['gibs_product']), N20_DEC7: (200, '2026-12-07T00:00:00Z')},
                    {N20_TC['gibs_product']: (200, N20_TC_DOMAIN)})
    out = GIBSService(session=gibs, now=lambda: NOW).get_wmts_url_for_layer(N20_TC, '2026-12-07')
    assert (out['first_date'], out['latest_date'], out['date']) == ('2018-01-05', '2026-12-08', '2026-12-07')
    assert out['first_date_reason'] is None


def test_the_end_of_the_domain_is_not_taken_for_the_latest_image():
    """NOAA-21 : le domaine finit le 09/12 alors que, le 08/12 à 21:35 UTC, la dernière image servie est du 08/12."""
    gibs = FakeGibs(latest(N21_TC['gibs_product']), {N21_TC['gibs_product']: (200, N21_TC_DOMAIN)})
    out = GIBSService(session=gibs, now=lambda: NOW).get_wmts_url_for_layer(N21_TC, '2026-12-08')
    assert (out['first_date'], out['latest_date'], out['date']) == ('2023-02-10', '2026-12-08', '2026-12-08')


def test_a_date_before_the_series_is_refused_with_its_start_and_without_asking_gibs_for_a_tile():
    gibs = FakeGibs(latest(N21_TC['gibs_product']), {N21_TC['gibs_product']: (200, N21_TC_DOMAIN)})
    out = GIBSService(session=gibs, now=lambda: NOW).get_wmts_url_for_layer(N21_TC, '2022-06-01')
    assert out['error'] == 'no_data_for_date' and 'url_template' not in out
    assert out['message'] == 'Aucune image GIBS pour le 01/06/2022 : la série commence le 10/02/2023'
    assert (out['requested_date'], out['first_date'], out['latest_date']) == ('2022-06-01', '2023-02-10', '2026-12-08')
    assert (N21_TC['gibs_product'], '2022-06-01') not in gibs.head_calls


def test_a_composite_states_the_start_of_its_series():
    gibs = FakeGibs(latest(AQUA_NDVI['gibs_product'], '2026-11-09'),
                    {AQUA_NDVI['gibs_product']: (200, AQUA_NDVI_DOMAIN)})
    out = GIBSService(session=gibs, now=lambda: NOW).get_wmts_url_for_layer(AQUA_NDVI, '2026-12-07')
    assert (out['first_date'], out['date']) == ('2002-07-04', '2026-11-09')


def test_an_unreadable_domain_gives_no_start_and_says_why_and_the_rest_is_unchanged():
    for answer, reason in (((404, INVALID_LAYER), 'domaine temporel refusé par GIBS (404)'),
                           ((200, '<html>maintenance</html>'), 'domaine temporel de GIBS sans date lisible'),
                           (TimeoutError('délai'), 'GIBS injoignable (TimeoutError)')):
        store = FakeRedis()
        gibs = FakeGibs({**latest(N20_TC['gibs_product']), (N20_TC['gibs_product'], '2010-01-01'): (404, None)},
                        {N20_TC['gibs_product']: answer})
        out = GIBSService(session=gibs, now=lambda: NOW, store=store).get_wmts_url_for_layer(N20_TC, '2010-01-01')
        assert out['first_date'] is None and out['first_date_reason'] == reason
        assert out['error'] == 'no_data_for_date' and 'commence' not in out['message']      # la tuile a parlé
        assert store.values == {}                                                           # un échec n'est pas gardé


def test_geostationary_and_fixed_mosaics_do_not_read_a_domain():
    gibs = FakeGibs({('GOES-East_ABI_FireTemp', 'default'): (200, '2026-12-08T21:20:00Z'),
                     ('VIIRS_Black_Marble', 'default'): (200, '2016-01-01T00:00:00Z')})
    service = GIBSService(session=gibs, now=lambda: NOW)
    assert service.get_wmts_url_for_layer(GOES_E)['first_date'] is None
    assert service.get_wmts_url_for_layer(BLACK_MARBLE)['first_date'] is None
    assert gibs.get_calls == []


# ── Lecture quotidienne partagée entre les workers ───────────────────────────────────────────────────────────────

def test_the_domain_is_read_once_a_day_and_shared_between_workers():
    clock = [NOW]
    store = FakeRedis()
    gibs = FakeGibs({**latest(N20_TC['gibs_product']), N20_DEC7: (200, '2026-12-07T00:00:00Z')},
                    {N20_TC['gibs_product']: (200, N20_TC_DOMAIN)})
    worker_a = GIBSService(session=gibs, now=lambda: clock[0], store=store)
    worker_b = GIBSService(session=gibs, now=lambda: clock[0], store=store)
    worker_a.get_wmts_url_for_layer(N20_TC, '2026-12-07')
    out = worker_b.get_wmts_url_for_layer(N20_TC, '2026-12-07')
    assert out['first_date'] == '2018-01-05' and gibs.get_calls == [N20_TC['gibs_product']]
    key = 'sat:gibs:domain:VIIRS_NOAA20_CorrectedReflectance_TrueColor:GoogleMapsCompatible_Level9'
    assert store.values[key] == {'first_date': '2018-01-05', 'read_at': '2026-12-08T21:35:00Z'}
    assert store.ttls[key] == 24 * 3600
    clock[0] = NOW + timedelta(hours=23, minutes=59)
    worker_b.get_wmts_url_for_layer(N20_TC, '2026-12-07')
    assert len(gibs.get_calls) == 1
    clock[0] = NOW + timedelta(hours=24)
    worker_a.get_wmts_url_for_layer(N20_TC, '2026-12-07')
    assert len(gibs.get_calls) == 2


def test_a_reading_older_than_a_day_is_read_again_even_if_the_cache_still_serves_it():
    """Le cache partagé se replie sur SQLite jusqu'à trois fois sa durée : l'âge de la lecture est vérifié à part."""
    store = FakeRedis()
    key = 'sat:gibs:domain:VIIRS_NOAA20_CorrectedReflectance_TrueColor:GoogleMapsCompatible_Level9'
    store.values[key] = {'first_date': '2019-01-01', 'read_at': '2026-12-06T09:00:00Z'}
    gibs = FakeGibs(latest(N20_TC['gibs_product']), {N20_TC['gibs_product']: (200, N20_TC_DOMAIN)})
    out = GIBSService(session=gibs, now=lambda: NOW, store=store).get_wmts_url_for_layer(N20_TC, '2026-12-08')
    assert out['first_date'] == '2018-01-05' and gibs.get_calls == [N20_TC['gibs_product']]


# ── Route ────────────────────────────────────────────────────────────────────────────────────────────────────────

class _NoCache:
    def get(self, **kwargs):
        return None

    def set(self, **kwargs):
        pass


def _client(gibs_service):
    from flask import Flask
    from Flask.modules.satellite.routes import create_satellite_blueprint
    from Flask.modules.satellite.services.layer_catalog import LayerCatalog
    app = Flask(__name__)
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()),
                                                      layer_catalog=LayerCatalog(), gibs_service=gibs_service))
    return app.test_client()


def test_the_layer_address_carries_the_start_of_the_series_or_why_it_is_missing():
    from Flask.modules.satellite.services.layer_catalog import LayerCatalog
    lid = next(lid for lid, layer in LayerCatalog().get_all_layers().items()
               if layer.get('gibs_product') == 'VIIRS_NOAA21_CorrectedReflectance_TrueColor')
    gibs = FakeGibs(latest(N21_TC['gibs_product']), {N21_TC['gibs_product']: (200, N21_TC_DOMAIN)})
    client = _client(GIBSService(session=gibs, now=lambda: NOW))
    ok = client.get(f'/satellite/api/layer-url/{lid}?date=2026-12-08').get_json()
    assert (ok['success'], ok['first_date'], ok['latest_date']) == (True, '2023-02-10', '2026-12-08')
    before = client.get(f'/satellite/api/layer-url/{lid}?date=2022-06-01')
    body = before.get_json()
    assert before.status_code == 404 and body['error_code'] == 'no_data_for_date' and body['first_date'] == '2023-02-10'
    assert body['error'] == 'Aucune image GIBS pour le 01/06/2022 : la série commence le 10/02/2023'
    down = _client(GIBSService(session=FakeGibs(latest(N21_TC['gibs_product'])), now=lambda: NOW))
    unread = down.get(f'/satellite/api/layer-url/{lid}?date=2026-12-08').get_json()
    assert unread['first_date'] is None and unread['first_date_reason'] == 'domaine temporel refusé par GIBS (404)'


def test_a_date_before_2012_inside_the_series_is_served_not_replaced_by_yesterday():
    """Aqua est servi depuis 2002 ; l'ancienne validation (après le 08/05/2012 seulement) remplaçait en silence une date
    de 2005 par la veille."""
    gibs = FakeGibs({**latest(AQUA_NDVI['gibs_product'], '2026-11-09'),
                     (AQUA_NDVI['gibs_product'], '2005-06-15'): (200, '2005-06-10T00:00:00Z')},
                    {AQUA_NDVI['gibs_product']: (200, AQUA_NDVI_DOMAIN)})
    out = GIBSService(session=gibs, now=lambda: NOW).get_wmts_url_for_layer(AQUA_NDVI, '2005-06-15')
    assert (out['requested_date'], out['date'], out['served_check']) == ('2005-06-15', '2005-06-10', 'verified')


def test_a_date_after_today_utc_is_kept_and_the_latest_image_is_said():
    """GIBS sert une journée partielle du lendemain UTC (09/12 le 08/12 vers 21:40) : la date demandée n'est pas
    écartée ; la dernière image servie est donnée, et la demande dite."""
    gibs = FakeGibs(latest(N21_TC['gibs_product'], '2026-12-09'), {N21_TC['gibs_product']: (200, N21_TC_DOMAIN)})
    out = GIBSService(session=gibs, now=lambda: NOW).get_wmts_url_for_layer(N21_TC, '2026-12-09')
    assert (out['requested_date'], out['date'], out['latest_date']) == ('2026-12-09', '2026-12-09', '2026-12-09')


def test_the_gibs_product_route_carries_the_start_of_the_series_and_hides_exception_text():
    from flask import Flask
    from Flask.modules.satellite.routes_gibs import create_gibs_blueprint
    from Flask.modules.satellite.services.layer_catalog import LayerCatalog
    gibs = FakeGibs(latest(N21_TC['gibs_product']), {N21_TC['gibs_product']: (200, N21_TC_DOMAIN)})
    catalog = LayerCatalog()
    app = Flask(__name__)
    app.register_blueprint(create_gibs_blueprint(GIBSService(session=gibs, now=lambda: NOW), catalog))
    client = app.test_client()
    pid = N21_TC['gibs_product']                   # la route prend l'identifiant du produit GIBS
    body = client.get(f'/satellite/api/gibs/wmts-url/{pid}?date=2026-12-08').get_json()
    assert body['success'] is True and body['first_date'] == '2023-02-10'

    class Broken(GIBSService):
        def get_wmts_url_for_layer(self, *a, **k):
            raise RuntimeError('https://gibs.example/secret?key=XYZ')
    app2 = Flask(__name__)
    app2.register_blueprint(create_gibs_blueprint(Broken(), catalog))
    r = app2.test_client().get(f'/satellite/api/gibs/wmts-url/{pid}?date=2026-12-08')
    assert r.status_code == 500 and 'secret' not in r.get_data(as_text=True)
