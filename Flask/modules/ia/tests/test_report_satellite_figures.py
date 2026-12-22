"""
Figures « observation satellite » des rapports IA (audit satellite du 07/12/2026, constat B5 ; PR S5).

Constats sur l'ancien code (`00e4636`) : la figure demandait la bande jour/nuit de Suomi NPP (arrêtée le 02/11/2026) et,
en repli, MODIS Terra 7-2-1 (arrêté le 01/12/2026). Le WMS de GIBS ne répond pas d'erreur pour une date sans image : il
sert une image vide, que le contrôle de taille (plus de 2 000 octets) laissait passer. Relevé du 08/12/2026, détroit
d'Ormuz, date du 07/12, 768 × 768 px : Suomi NPP, PNG de 2 367 octets entièrement transparent ; Terra 7-2-1, JPEG de
3 740 octets entièrement noir. Les rapports publiaient donc ces images vides comme observations, sous leur légende.

Doublures : réponses HTTP aux formes de celles du WMS (images construites ici avec les mêmes caractéristiques que les
réponses relevées). Elles prouvent la logique, pas ce que GIBS sert : commande de contrôle au § 8.6 de l'audit.
"""

import io
from types import SimpleNamespace

from PIL import Image

import Flask.services.chart_generator as cg


def blank_image(mode, color, fmt, size):
    """Image uniforme de 768 × 768 px, portée à la taille de la réponse relevée (octets nuls après la fin de l'image,
    que les décodeurs ignorent) : l'ancien contrôle, qui ne regardait que la taille, la laissait passer."""
    buf = io.BytesIO()
    Image.new(mode, (768, 768), color).save(buf, fmt)
    data = buf.getvalue()
    return data + b'\0' * max(0, size - len(data))


def answer(content, content_type):
    return SimpleNamespace(ok=True, status_code=200, content=content, headers={'Content-Type': content_type})


def fake_get(resp, calls):
    def get(url, params=None, timeout=None):
        calls.append(params)
        return resp
    return get


def test_png_entierement_transparent_n_est_pas_une_observation(monkeypatch):
    import requests
    blank = blank_image('RGBA', (0, 0, 0, 0), 'PNG', 2367)          # Suomi NPP, 07/12
    calls = []
    monkeypatch.setattr(requests, 'get', fake_get(answer(blank, 'image/png'), calls))
    assert cg.fetch_gibs_snapshot(26.5, 56.3, layer='VIIRS_NOAA20_DayNightBand_At_Sensor_Radiance',
                                  img_format='image/png', date='2026-12-07') is None
    assert calls


def test_jpeg_entierement_noir_n_est_pas_une_observation(monkeypatch):
    import requests
    black = blank_image('RGB', (0, 0, 0), 'JPEG', 3740)             # Terra 7-2-1, 07/12
    monkeypatch.setattr(requests, 'get', fake_get(answer(black, 'image/jpeg'), []))
    assert cg.fetch_gibs_snapshot(26.5, 56.3, layer='VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1',
                                  date='2026-12-07') is None


def test_une_image_reelle_est_publiee(monkeypatch):
    import requests
    img = Image.new('RGB', (768, 768), (20, 60, 110))       # mer
    for x in range(300):
        for y in range(768):
            img.putpixel((x, y), (190, 170, 140))          # côte
    buf = io.BytesIO()
    img.save(buf, 'JPEG')
    monkeypatch.setattr(requests, 'get', fake_get(answer(buf.getvalue(), 'image/jpeg'), []))
    out = cg.fetch_gibs_snapshot(26.5, 56.3, layer='VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1', date='2026-12-07')
    assert out and out.startswith('data:image/jpeg;base64,')


def test_la_figure_demande_des_produits_vivants(monkeypatch):
    calls = []
    monkeypatch.setattr(cg, '_geocode_location', lambda name: (26.5, 56.3, "Détroit d'Ormuz", None))
    # S19 : la figure lit `gibs_snapshot` (image et raison d'une absence) ; le chemin Sentinel-2 SWIR, qui ne
    # trouvait jamais de jeton (audit satellite, § 27), est retiré.
    monkeypatch.setattr(cg, 'gibs_snapshot',
                        lambda lat, lon, **k: calls.append(k['layer']) or {
                            'image': 'data:image/png;base64,iVBORw0KGgo=', 'date': k['date'], 'reason': None})
    html = cg.generate_satellite_block("Détroit d'Ormuz", date='2026-12-07')
    assert calls == ['VIIRS_NOAA20_DayNightBand_At_Sensor_Radiance',
                     'VIIRS_NOAA20_CorrectedReflectance_BandsM3-I3-M11',
                     'VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1']
    for dead in ('SNPP', 'Terra', 'MODIS'):
        assert dead not in html, dead
    assert 'VIIRS NOAA-20' in html and 'VIIRS NOAA-21' in html
