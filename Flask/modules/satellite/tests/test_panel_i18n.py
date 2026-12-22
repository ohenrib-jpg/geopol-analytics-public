"""
Textes propres au panneau satellite dans les langues du site (audit satellite de décembre 2026, 3.10 ; S26, § 34).

Constat sur l'ancien code (`3ef3f5c`) : badges, barres, messages, fenêtres de lecture et de feux, santé des sources,
liens et détection étaient écrits en français dans `static/js/satellite.js`, hors des dictionnaires du site : un
visiteur anglais, espagnol, chinois ou russe les lisait en français. Ces tests y échouent (aucun `satT`, aucune section
`sat_ui`).

Chaque texte passe par `satT('clé', 'texte français', {valeurs})` : le français reste écrit dans le code, comme source
et repli. Ce que les tests gardent, puisque la CI lance pytest et non les tests Node :
- le français du code est celui que les dictionnaires traduisent (copie de référence dans `fr.json`) : un texte changé
  sans sa traduction fait échouer le test, au lieu de laisser une traduction dire autre chose ;
- chaque clé a sa traduction dans les quatre autres langues, avec les mêmes valeurs insérées ({n}, {date}…) et les
  mêmes nombres ;
- un texte français écrit en plusieurs morceaux (« '…' + '…' ») est lu en entier.
La justesse des traductions ne se prouve pas par un test : relues à l'écriture (§ 34.4).
"""

import json
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
JS = os.path.join(ROOT, 'static', 'js', 'satellite.js')
TEMPLATE = os.path.join(ROOT, 'templates', 'satellite_panel.html')
LANGS = ('fr', 'en', 'es', 'zh', 'ru')

_LIT = r"'(?:[^'\\]|\\.)*'"
_CALL = re.compile(r"satT\(\s*'([\w.]+)'\s*,\s*(" + _LIT + r"(?:\s*\+\s*" + _LIT + r")*)\s*[,)]")


def _unquote(chunk: str) -> str:
    parts = re.findall(_LIT, chunk)
    return ''.join(p[1:-1].replace("\\'", "'").replace('\\\\', '\\') for p in parts)


@pytest.fixture(scope='module')
def code_texts():
    with open(JS, encoding='utf-8') as f:
        src = f.read()
    with open(TEMPLATE, encoding='utf-8') as f:
        src += f.read()                                             # le script du gabarit appelle aussi satT
    calls = _CALL.findall(src)
    total = len(re.findall(r'\bsatT\(', src)) - 1                 # moins la définition de la fonction
    assert len(calls) == total, "un appel à satT n'a pas sa clé et son français en littéraux : le test ne le lit pas"
    texts = {}
    for key, chunk in calls:
        fr = _unquote(chunk)
        assert texts.setdefault(key, fr) == fr, f'clé {key} employée avec deux textes français différents'
    return texts


@pytest.fixture(scope='module')
def dicts():
    out = {}
    for lang in LANGS:
        with open(os.path.join(ROOT, 'static', 'i18n', f'{lang}.json'), encoding='utf-8') as f:
            out[lang] = json.load(f).get('sat_ui', {})
    return out


def _template_keys():
    with open(TEMPLATE, encoding='utf-8') as f:
        return set(re.findall(r'data-i18n="sat_ui\.([\w.]+)"', f.read()))


def test_le_francais_du_code_est_celui_que_les_dictionnaires_traduisent(code_texts, dicts):
    assert len(code_texts) > 200                                   # le panneau entier, pas quelques textes
    for key, fr in code_texts.items():
        assert dicts['fr'].get(key) == fr, f'{key} : le français a changé, ses traductions sont à reprendre'


def test_chaque_cle_a_ses_cinq_langues_et_rien_d_orphelin(code_texts, dicts):
    used = set(code_texts) | _template_keys()
    for lang in LANGS:
        assert set(dicts[lang]) == used, (lang, sorted(set(dicts[lang]) ^ used))
        assert all(str(v).strip() for v in dicts[lang].values()), lang


def test_memes_valeurs_inserees_et_memes_nombres_dans_chaque_langue(dicts):
    holes = lambda s: sorted(re.findall(r'\{(\w+)\}', s))                                    # noqa: E731
    nums = lambda s: sorted(re.findall(r'\d+(?:\.\d+)?', re.sub(r'\{\w+\}', '', s.replace(',', '.'))))   # noqa: E731
    assert len(dicts['fr']) > 200                                  # rien à comparer ne vaut pas réussite
    for key, fr in dicts['fr'].items():
        for lang in LANGS[1:]:
            tr = dicts[lang][key]
            assert holes(tr) == holes(fr), (key, lang, tr)
            assert nums(tr) == nums(fr), (key, lang, tr)
