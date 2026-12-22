"""
Lecture des couches GIBS par leurs tables de couleurs officielles (audit satellite de décembre 2026, feuille de route
3.8 ; S24, § 32 de l'audit).

Constat sur l'ancien code (`4ef2bca`) : aucune valeur ne se lisait sur les couches GIBS ; l'heuristique de « fraction de
vert » retirée en S11 (0.8) n'avait pas été remplacée. Ces tests y échouent : le module `gibs_colormap` et la route
`/satellite/api/gibs/value` n'existent pas, le catalogue ne porte aucune table.

Valeurs d'entrée : extraits mot pour mot des tables officielles de GIBS lues le 09/12/2026 (température de surface de la
mer GHRSST, SO₂ OMPS avec ses couleurs partagées, inondations, NDVI, brillance I5 de VIIRS). Les tuiles sont des
doublures (PNG à palette fabriqués par le test, aux couleurs de ces tables) : elles prouvent la logique, pas ce que GIBS
sert. Les essais sur des tuiles réelles (14 produits, 100 % des pixels opaques dans la table) sont au § 32.4, avec la
commande de contrôle du § 8.6.
"""

import io
from types import SimpleNamespace

import pytest
from PIL import Image

from Flask.modules.satellite.services.gibs_colormap import (GIBSColormapReader, parse_colormap, parse_interval,
                                                            pixel_size_m, tile_pixel)
from Flask.modules.satellite.services.layer_catalog import LayerCatalog

# ── Extraits des tables officielles (09/12/2026), mot pour mot (lignes de plus de 120 caractères) ────────────

SST = """<?xml version="1.0" encoding="UTF-8"?>
<ColorMaps>
  <ColorMap title="No Data">
    <Entries>
      <ColorMapEntry rgb="0,0,0" transparent="true" nodata="true" ref="0"/>
    </Entries>
    <Legend type="classification"><LegendEntry rgb="0,0,0" tooltip="No Data" id="0"/></Legend>
  </ColorMap>
  <ColorMap title="Sea Surface Temperature" units="°C">
    <Entries>
      <ColorMapEntry rgb="43,0,26" transparent="false" sourceValue="[-INF,0.00)" value="[-INF,0.00)" ref="1"/>
      <ColorMapEntry rgb="45,187,1" transparent="false" sourceValue="[18.90,19.05)" value="[18.90,19.05)" ref="128"/>
    </Entries>
    <Legend type="continuous">
      <LegendEntry rgb="43,0,26" tooltip="&lt; 0.00" id="1"/>
      <LegendEntry rgb="45,187,1" tooltip="18.90 – 19.05" id="128"/>
    </Legend>
  </ColorMap>
</ColorMaps>""".encode('utf-8')

SO2 = """<?xml version="1.0" encoding="UTF-8"?>
<ColorMaps>
  <ColorMap title="Sulfur Dioxide" units="DU">
    <Entries>
      <ColorMapEntry rgb="8,40,100" transparent="false" sourceValue="[-INF,1.5000)" value="[-INF,1.5000)" ref="1"/>
      <ColorMapEntry rgb="199,219,239" transparent="false" sourceValue="[3.7500,3.7625)" value="[3.7500,3.7625)" ref="182"/>
      <ColorMapEntry rgb="199,219,239" transparent="false" sourceValue="[3.7625,3.7750)" value="[3.7625,3.7750)" ref="183"/>
    </Entries>
    <Legend type="continuous">
      <LegendEntry rgb="8,40,100" tooltip="&lt; 1.5000" id="1"/>
      <LegendEntry rgb="199,219,239" tooltip="3.7500 – 3.7625" showTick="true" id="182"/>
    </Legend>
  </ColorMap>
</ColorMaps>""".encode('utf-8')

FLOOD = b"""<?xml version="1.0" encoding="UTF-8"?>
<ColorMaps>
  <ColorMap title="Water Product">
    <Entries>
      <ColorMapEntry rgb="0,0,0" transparent="true" nodata="true" ref="0"/>
      <ColorMapEntry rgb="0,0,1" transparent="true" sourceValue="0" ref="1"/>
      <ColorMapEntry rgb="50,210,245" transparent="false" sourceValue="1" ref="2"/>
      <ColorMapEntry rgb="255,255,0" transparent="false" sourceValue="2" ref="3"/>
      <ColorMapEntry rgb="250,30,36" transparent="false" sourceValue="3" ref="4"/>
      <ColorMapEntry rgb="175,175,175" transparent="false" sourceValue="255" ref="5"/>
    </Entries>
    <Legend type="classification">
      <LegendEntry rgb="0,0,1" tooltip="No Water" id="1"/>
      <LegendEntry rgb="50,210,245" tooltip="Surface Water" id="2"/>
      <LegendEntry rgb="255,255,0" tooltip="Recurring Flood" id="3"/>
      <LegendEntry rgb="250,30,36" tooltip="Flood" id="4"/>
      <LegendEntry rgb="175,175,175" tooltip="Insufficient Data" id="5"/>
    </Legend>
  </ColorMap>
</ColorMaps>"""

NDVI = b"""<?xml version="1.0" encoding="UTF-8"?>
<ColorMaps>
  <ColorMap title="No Data">
    <Entries>
      <ColorMapEntry rgb="0,26,105" transparent="true" sourceValue="[-3000,-2000)" value="[-0.3,-0.2)" nodata="true" ref="0"/>
    </Entries>
    <Legend type="classification"><LegendEntry rgb="0,26,105" tooltip="Fill" id="0"/></Legend>
  </ColorMap>
  <ColorMap title="Vegetation Indices" >
    <Entries>
      <ColorMapEntry rgb="225,225,225" transparent="true" sourceValue="[-2000,-999)" value="[-0.2000,-0.0999)" ref="1"/>
      <ColorMapEntry rgb="225,225,226" transparent="true" sourceValue="[-999,1)" value="[-0.0999,0.0001)" ref="2"/>
      <ColorMapEntry rgb="241,236,236" transparent="false" sourceValue="[1,51)" value="[0.0001,0.0051)" ref="3"/>
    </Entries>
  </ColorMap>
</ColorMaps>"""

I5 = """<?xml version="1.0" encoding="UTF-8"?>
<ColorMaps>
  <ColorMap title="Brightness Temperature" units="K">
    <Entries>
      <ColorMapEntry rgb="214,153,146" transparent="false" sourceValue="(37123,37322]" value="(280.3,281.0]" ref="161"/>
    </Entries>
    <Legend type="continuous"><LegendEntry rgb="214,153,146" tooltip="280.3 – 281.0" id="161"/></Legend>
  </ColorMap>
</ColorMaps>""".encode('utf-8')


# ── Intervalles et tables ────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('text,expected', [
    ('[0.0001,0.0051)', {'min': 0.0001, 'max': 0.0051, 'min_closed': True, 'max_closed': False}),
    ('(280.3,281.0]', {'min': 280.3, 'max': 281.0, 'min_closed': False, 'max_closed': True}),
    ('[100]', {'min': 100.0, 'max': 100.0, 'min_closed': True, 'max_closed': True}),
    ('[-INF,0.00)', {'min': None, 'max': 0.0, 'min_closed': True, 'max_closed': False}),
    ('[32.00,+INF)', {'min': 32.0, 'max': None, 'min_closed': True, 'max_closed': False}),
    ('3', None), ('', None), (None, None), ('[a,b)', None),
])
def test_intervalles_de_la_table_lus_tels_quels(text, expected):
    assert parse_interval(text) == expected


def test_table_continue_couleur_vers_intervalle_unite_et_legende():
    t = parse_colormap(SST)
    assert t['colors'][(45, 187, 1)] == {'kind': 'interval', 'quantity': 'Sea Surface Temperature', 'units': '°C',
                                         'min': 18.9, 'max': 19.05, 'min_closed': True, 'max_closed': False,
                                         'label': '18.90 – 19.05'}
    assert t['colors'][(43, 0, 26)]['min'] is None                       # « < 0.00 » : pas de borne basse inventée
    assert t['transparent'] == [{'kind': 'nodata', 'label': 'No Data'}]


def test_couleur_partagee_par_deux_intervalles_contigus_leur_reunion():
    reading = parse_colormap(SO2)['colors'][(199, 219, 239)]
    assert (reading['min'], reading['max'], reading['merged'], reading['label']) == (3.75, 3.775, 2, None)


def test_couleur_partagee_par_des_valeurs_non_contigues_non_lue():
    gap = SO2.replace(b'value="[3.7625,3.7750)"', b'value="[4.0000,4.0125)"')
    assert (199, 219, 239) not in parse_colormap(gap)['colors']


def test_table_de_classes_et_valeurs_transparentes_dites():
    flood = parse_colormap(FLOOD)
    assert flood['colors'][(250, 30, 36)] == {'kind': 'class', 'quantity': 'Water Product', 'label': 'Flood'}
    assert flood['colors'][(175, 175, 175)]['label'] == 'Insufficient Data'
    ndvi = parse_colormap(NDVI)
    assert [t.get('interval') for t in ndvi['transparent']] == [
        None, {'min': -0.2, 'max': -0.0999, 'min_closed': True, 'max_closed': False},
        {'min': -0.0999, 'max': 0.0001, 'min_closed': True, 'max_closed': False}]


def test_table_illisible_refusee():
    with pytest.raises(ValueError):
        parse_colormap(b'<html>erreur</html')
    with pytest.raises(ValueError):
        parse_colormap(b'<ColorMaps><ColorMap title="x"><Entries/></ColorMap></ColorMaps>')


def test_pixel_d_un_point_et_sa_taille_au_sol():
    assert tile_pixel(0.0, 0.0, 1) == (1, 1, 0, 0)
    assert tile_pixel(-0.0001, -0.0001, 1)[:2] == (0, 1)
    assert round(pixel_size_m(0.0, 9)) == 306                             # 40 075 km / (256 × 512)
    assert round(pixel_size_m(60.0, 9)) == 153


# ── Lecture d'un point ───────────────────────────────────────────────────────────────────────────────────────────

def png(color, size=256, at=None):
    """Tuile à palette (comme celles de GIBS) : fond transparent, `color` (r, g, b, a) au pixel `at` (ou partout)."""
    im = Image.new('RGBA', (size, size), (0, 0, 0, 0) if at else color)
    if at:
        im.putpixel(at, color)
    buf = io.BytesIO()
    im.save(buf, format='PNG')
    return buf.getvalue()


class Http:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, timeout=None):
        self.calls.append(url)
        for key, answer in self.routes.items():
            if key in url:
                if isinstance(answer, Exception):
                    raise answer
                status, body = answer
                return SimpleNamespace(status_code=status, content=body, text=body.decode('latin-1'),
                                       headers={'Content-Type': 'text/xml' if body.startswith(b'<') else 'image/png'})
        return SimpleNamespace(status_code=404, content=b'', text='', headers={})


class Gibs:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def get_wmts_url_for_layer(self, layer, date=None):
        self.calls.append(date)
        return dict(self.answer)


SST_LAYER = {'type': 'gibs_wmts', 'gibs_product': 'GHRSST_L4_MUR_Sea_Surface_Temperature', 'gibs_max_zoom': 7,
             'gibs_colormap': 'GHRSST_Sea_Surface_Temperature', 'date_support': True}
SERVED = {'url_template': 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/GHRSST_L4_MUR_Sea_Surface_Temperature/'
                          'default/2026-12-08/GoogleMapsCompatible_Level7/{z}/{y}/{x}.png',
          'date': '2026-12-08', 'served_check': 'verified'}


def reader(tile_body, table=SST, served=SERVED):
    x, y, px, py = tile_pixel(36.0, 15.0, 7)
    http = Http({'colormaps/v1.3/GHRSST_Sea_Surface_Temperature.xml': (200, table),
                 f'/7/{y}/{x}.png': (200, tile_body)})
    return GIBSColormapReader(Gibs(served), session=http), http, (px, py)


def test_valeur_du_point_intervalle_de_la_table_avec_la_date_servie_et_la_taille_du_pixel():
    _, _, at = reader(b'')
    r, http, _ = reader(png((45, 187, 1, 255), at=at))
    out = r.read('gibs_ghrsst_sst', SST_LAYER, 36.0, 15.0, '2026-12-08')
    assert out['success'] is True and out['state'] == 'value'
    assert (out['reading']['min'], out['reading']['max'], out['reading']['units']) == (18.9, 19.05, '°C')
    assert (out['date'], out['zoom'], out['pixel_m']) == ('2026-12-08', 7, round(pixel_size_m(36.0, 7)))
    assert out['colormap']['url'] == 'https://gibs.earthdata.nasa.gov/colormaps/v1.3/GHRSST_Sea_Surface_Temperature.xml'
    r.read('gibs_ghrsst_sst', SST_LAYER, 36.0, 15.0, '2026-12-08')
    assert len(http.calls) == 2                                              # table et tuile gardées


def test_pixel_transparent_aucune_valeur_ce_qu_il_peut_etre_dit():
    r, _, _ = reader(png((0, 0, 0, 0)))
    out = r.read('gibs_ghrsst_sst', SST_LAYER, 36.0, 15.0)
    assert out['state'] == 'transparent' and 'reading' not in out
    assert out['transparent'] == [{'kind': 'nodata', 'label': 'No Data'}]


@pytest.mark.parametrize('color,code', [((12, 34, 56, 255), 'unknown_color'), ((45, 187, 1, 128), 'unknown_color')])
def test_couleur_absente_ou_semi_transparente_aucune_valeur_jamais_la_plus_proche(color, code):
    r, _, _ = reader(png(color))
    out = r.read('gibs_ghrsst_sst', SST_LAYER, 36.0, 15.0)
    assert out['success'] is False and out['error_code'] == code and 'reading' not in out


def test_couche_sans_table_exacte_ne_se_lit_pas_sans_rien_demander():
    r, http, _ = reader(png((45, 187, 1, 255)))
    dnb = {'type': 'gibs_wmts', 'gibs_product': 'VIIRS_NOAA20_DayNightBand', 'gibs_max_zoom': 7}
    out = r.read('gibs_viirs_n20_dnb', dnb, 30.0, 31.0)
    assert (out['success'], out['error_code']) == (False, 'not_readable') and http.calls == []


def test_image_absente_ou_table_injoignable_dites():
    r, _, _ = reader(png((45, 187, 1, 255)), served={'error': 'no_data_for_date',
                                                     'message': 'Aucune image GIBS pour le 01/01/2001'})
    assert r.read('gibs_ghrsst_sst', SST_LAYER, 36.0, 15.0, '2001-01-01') == {
        'success': False, 'error_code': 'no_data_for_date', 'reason': 'Aucune image GIBS pour le 01/01/2001'}
    x, y, _, _ = tile_pixel(36.0, 15.0, 7)
    down = GIBSColormapReader(Gibs(SERVED), session=Http({'colormaps/': ConnectionError('x')}))
    assert down.read('gibs_ghrsst_sst', SST_LAYER, 36.0, 15.0) == {
        'success': False, 'error_code': 'source_unavailable',
        'reason': 'table de couleurs de GIBS injoignable (ConnectionError)'}


# ── Catalogue et route ───────────────────────────────────────────────────────────────────────────────────────────

# Produits dont 100 % des pixels opaques des tuiles essayées le 09/12/2026 sont dans la table (§ 32.4)
VERIFIED = {
    'gibs_viirs_n20_ndvi': 'MODIS_NDVI', 'gibs_aqua_ndvi': 'MODIS_L3_NDVI',
    'gibs_ghrsst_sst': 'GHRSST_Sea_Surface_Temperature', 'gibs_ghrsst_sea_ice': 'GHRSST_Sea_Ice_Concentration',
    'gibs_viirs_n20_lst_day': 'MODIS_Land_Surface_Temp', 'gibs_viirs_n20_aod': 'MODIS_VIIRS_AOD',
    'gibs_viirs_n20_snow': 'MODIS_NDSI_Snow_Cover', 'gibs_aqua_water_vapor': 'MODIS_Water_Vapor',
    'gibs_viirs_flood_3day': 'MODIS_Flood', 'gibs_opera_dist_alert': 'OPERA_Vegetation_Disturbance_Status',
    'gibs_imerg_precipitation': 'GPM_Precipitation_Rate', 'gibs_omps_n20_so2_pbl': 'OMPS_SO2_Planetary_Boundary_Layer',
    'gibs_gpw_population_2020': 'GPW_Population_Density_2020',
    **{f'gibs_viirs_n{s}_i5_{p}': 'VIIRS_Brightness_Temp_BandI5' for s in ('20', '21') for p in ('day', 'night')},
}


@pytest.fixture
def layers(monkeypatch):
    for var in ('COPERNICUS_CLIENT_ID', 'COPERNICUS_CLIENT_SECRET', 'COPERNICUS_WMS_INSTANCE_ID'):
        monkeypatch.delenv(var, raising=False)
    return LayerCatalog().get_all_layers()


def test_seules_les_couches_essayees_portent_une_table(layers):
    assert {lid: l['gibs_colormap'] for lid, l in layers.items() if l.get('gibs_colormap')} == VERIFIED
    for lid in ('gibs_viirs_n20_dnb', 'gibs_himawari_ir', 'gibs_viirs_nightlights', 'gibs_goes_east_firetemp'):
        assert 'gibs_colormap' not in layers[lid]                             # couleurs hors table, ou sans table


def test_route_de_la_valeur(monkeypatch, layers):
    from flask import Flask
    from Flask.modules.satellite.routes import create_satellite_blueprint
    from Flask.modules.satellite.tests.test_copernicus_tiles import _NoCache
    catalog = LayerCatalog()
    r, _, _ = reader(png((45, 187, 1, 255)))
    app = Flask(__name__)
    app.register_blueprint(create_satellite_blueprint(SimpleNamespace(cache_manager=_NoCache()), layer_catalog=catalog,
                                                      gibs_reader=r))
    c = app.test_client()
    ok = c.get('/satellite/api/gibs/value?layer=gibs_ghrsst_sst&lat=36&lon=15&date=2026-12-08')
    assert ok.status_code == 200 and ok.get_json()['reading']['label'] == '18.90 – 19.05'
    assert c.get('/satellite/api/gibs/value?layer=gibs_inconnue&lat=36&lon=15').status_code == 404
    assert c.get('/satellite/api/gibs/value?layer=gibs_ghrsst_sst&lat=x&lon=15').status_code == 400
    dnb = c.get('/satellite/api/gibs/value?layer=gibs_viirs_n20_dnb&lat=30&lon=31')
    assert dnb.status_code == 422 and dnb.get_json()['error_code'] == 'not_readable'
