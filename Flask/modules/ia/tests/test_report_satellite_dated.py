"""
Figures « observation satellite » des rapports IA : chaque image datée, produit sans image nommé avec sa raison (audit
satellite du 07/12/2026, feuille de route 4.2 ; PR S19).

Constats sur l'ancien code (`2069333`) :
- une image absente (image vide de GIBS, erreur du service, GIBS injoignable) était écartée sans rien dire : la figure
  montrait deux images sur trois sans dire laquelle manquait, ni pourquoi ; sans aucune image, le lieu disparaissait
  du rapport sans un mot ;
- la date n'était écrite qu'une fois, dans la note, sans dire de quoi elle était la date ; les légendes des images
  n'en portaient aucune ;
- une longitude ouest s'écrivait « -5.35°E ».

Relevé du 09/12/2026 (WMS de GIBS, emprise du détroit d'Ormuz, 768 × 768 px) : la bande jour/nuit de NOAA-20
(`VIIRS_NOAA20_DayNightBand_At_Sensor_Radiance`) sert une image le 06/12 (110 721 octets) et le 07/12 (90 470 octets),
une image vide le 08/12 (PNG transparent de 2 367 octets : le détroit tombe entre deux fauchées ce jour-là), sans se
replier sur un autre jour. Les fausses couleurs de NOAA-20 et NOAA-21 du 08/12 y sont servies (67 572 et 56 357 octets).

Doublures : réponses HTTP aux formes de celles du WMS de GIBS. Elles prouvent la logique, pas ce que GIBS sert :
commande de contrôle au § 8.6 de l'audit.
"""

import io
import random
from types import SimpleNamespace

import pytest
from PIL import Image

import Flask.services.chart_generator as cg

DNB = 'VIIRS_NOAA20_DayNightBand_At_Sensor_Radiance'
FC = 'VIIRS_NOAA20_CorrectedReflectance_BandsM3-I3-M11'
M11 = 'VIIRS_NOAA21_CorrectedReflectance_BandsM11-I2-I1'


def blank_png():
    """PNG entièrement transparent, porté à la taille relevée le 08/12 (2 367 octets)."""
    buf = io.BytesIO()
    Image.new('RGBA', (768, 768), (0, 0, 0, 0)).save(buf, 'PNG')
    data = buf.getvalue()
    return data + b'\0' * max(0, 2367 - len(data))


def real_jpeg():
    """Image opaque et variée (mer, côte, bruit), au-dessus du seuil de taille."""
    rnd = random.Random(7)
    img = Image.new('RGB', (256, 256), (20, 60, 110))
    for x in range(256):
        for y in range(256):
            if x < 100:
                img.putpixel((x, y), (190 + rnd.randint(-30, 30), 170, 140))
            else:
                img.putpixel((x, y), (20, 60 + rnd.randint(-20, 20), 110))
    buf = io.BytesIO()
    img.save(buf, 'JPEG')
    return buf.getvalue()


def answer(content, content_type, status=200):
    return SimpleNamespace(ok=200 <= status < 300, status_code=status, content=content,
                           headers={'Content-Type': content_type})


def gibs_by_layer(table, calls):
    """Faux `requests.get` : réponse choisie par produit (LAYERS) ; une exception de la table est levée."""
    def get(url, params=None, timeout=None, **kw):
        calls.append((url, dict(params or {})))
        out = table[params['LAYERS']]
        if isinstance(out, Exception):
            raise out
        return out
    return get


@pytest.fixture
def ormuz(monkeypatch):
    def setup(table):
        import requests
        calls = []
        monkeypatch.setattr(requests, 'get', gibs_by_layer(table, calls))
        return calls
    return setup


def test_un_produit_sans_image_est_nomme_dans_la_figure_avec_sa_raison(ormuz):
    ormuz({DNB: answer(blank_png(), 'image/png'), FC: answer(real_jpeg(), 'image/jpeg'),
           M11: answer(real_jpeg(), 'image/jpeg')})
    html = cg.generate_satellite_block('hormuz', date='2026-12-08', lang='fr')
    assert html.count('<img ') == 2
    note = html.split('class="gp-fig-note">', 1)[1]
    assert 'Indisponible' in note
    assert 'VIIRS — lumières nocturnes' in note
    assert 'aucune image sur cette zone ce jour-là' in note
    assert 'fausses couleurs (M3-I3-M11)' not in note          # servie : pas dite indisponible


def test_chaque_image_porte_sa_date(ormuz):
    ormuz({DNB: answer(blank_png(), 'image/png'), FC: answer(real_jpeg(), 'image/jpeg'),
           M11: answer(real_jpeg(), 'image/jpeg')})
    html = cg.generate_satellite_block('hormuz', date='2026-12-08', lang='fr')
    captions = [part.split('</figcaption>', 1)[0] for part in html.split('<figcaption>')[1:]]
    assert len(captions) == 2
    assert all('2026-12-08' in c for c in captions), captions
    assert 'journée UTC' in html                                # ce que la date désigne, dit une fois


def test_sans_aucune_image_le_lieu_reste_dans_le_rapport_et_la_figure_dit_pourquoi(ormuz):
    service_exception = b'<?xml version="1.0"?><ServiceException/>' * 60
    calls = ormuz({DNB: answer(blank_png(), 'image/png'),
                   FC: answer(service_exception, 'application/vnd.ogc.se_xml'),
                   M11: answer(b'', 'text/html', status=503)})
    html = cg.generate_satellite_block('hormuz', date='2026-12-08', lang='fr')
    assert html, "le lieu cité disparaissait du rapport sans un mot"
    assert '<img ' not in html
    assert '@@FIGN@@' not in html                               # pas de numéro de figure pour un avis sans image
    assert "Détroit d&#x27;Ormuz" in html                       # titre échappé
    assert 'Aucune image' in html and '2026-12-08' in html
    assert 'aucune image sur cette zone ce jour-là' in html     # vide
    assert 'erreur du service' in html                          # ServiceException
    assert 'le service a répondu 503' in html
    assert len(calls) == 3


def test_gibs_injoignable_est_dit_injoignable(ormuz):
    import requests
    down = requests.ConnectionError('boom')
    ormuz({DNB: down, FC: down, M11: down})
    html = cg.generate_satellite_block('hormuz', date='2026-12-08', lang='en')
    assert 'No image' in html
    assert html.count('GIBS unreachable') == 3
    assert 'boom' not in html                                    # pas de texte d'exception publié


def test_longitude_ouest_ecrite_avec_son_hemisphere(ormuz):
    ormuz({DNB: answer(real_jpeg(), 'image/png'), FC: answer(real_jpeg(), 'image/jpeg'),
           M11: answer(real_jpeg(), 'image/jpeg')})
    fr = cg.generate_satellite_block('gibraltar', date='2026-12-08', lang='fr')
    en = cg.generate_satellite_block('gibraltar', date='2026-12-08', lang='en')
    assert '36.14°N, 5.35°O' in fr and '-5.35' not in fr
    assert '36.14°N, 5.35°W' in en and '-5.35' not in en
