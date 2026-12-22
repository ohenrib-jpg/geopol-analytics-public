"""
Normalisation des textes (`omega_zones._norm`) : l'alphabet cyrillique est gardé (addendum 115). Avant, « Война на
Украине » devenait une chaîne vide : aucun nom ni aucun mot-clé russe ne pouvait être reconnu. Un texte latin se
normalise exactement comme avant : vérifié le 23/11/2026 sur 237 883 textes réels sans cyrillique (fichiers relevés du
serveur, relevé Wikidata, chaînes du code), aucune différence ; les cas ci-dessous en gardent la trace. Les tests du
cyrillique échouent sur l'ancien code.
"""

import re
import unicodedata

import pytest

from Flask.lib.omega_zones import _norm


def _old(text):
    """La normalisation d'avant le 23/11/2026, recopiée pour la comparaison."""
    text = re.sub(r"[’‘'`´]", ' ', text or '')
    plain = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    return ' '.join(re.findall(r'[a-z0-9]+', plain.lower()))


def test_cyrillic_is_kept_lower_case_without_diacritics():
    assert _norm('Война на Украине: удары по Киеву') == 'воина на украине удары по киеву'     # avant : ''
    assert _norm('Ёлка') == _norm('елка') == 'елка'                                          # ё et е confondus


@pytest.mark.parametrize('text', [
    'France’s cœur', 'İstanbul', 'São Paulo', 'Côte d’Ivoire', 'Straße', 'Ærø', 'Saudi Arabia says debris…',
    '"Projet d\'attentat" sur la base anglaise de Fairford', '中国 حرب', 'Nach der Parlamentswahl in Israel',
])
def test_a_latin_or_other_text_is_normalised_as_before(text):
    assert _norm(text) == _old(text)
