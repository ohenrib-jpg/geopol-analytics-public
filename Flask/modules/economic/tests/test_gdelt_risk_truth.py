"""
Score de risque GDELT par matériau (`GDELTStructuredConnector.get_geopolitical_risk`), relevé réel du 25/10/2026.

Constat : les 5 alertes « Risque GDELT CRITICAL » en base valent toutes 70/100, avec `avg_tone` = 0.0, `countries` = [['Unknown', 100]]
et 100 événements. Le score 70 = 50 (volume : 100 articles × 2, plafonné) + 0 (ton) + 20 (« concentration » sur le pays « Unknown »).
Le ton n'existe pas dans la réponse `mode=artlist` (l'appel `tonechart` a été retiré le 23/05/2026 et le ton « estimé à 0 »), et un pays
non résolu comptait comme une concentration : un risque « critique » constant, publié comme mesure, lu par le Trade-Bot et le pont Maslow.

Les doublures (fausse session HTTP) prouvent la logique, pas les données réelles de GDELT : voir la commande de contrôle dans le PR.
"""
import pytest

from Flask.modules.economic.connectors.gdelt import GDELTStructuredConnector


class Resp:
    def __init__(self, articles=None, status=200):
        self.status_code, self.ok, self.text, self._articles = status, status < 400, '', articles or []
        self.encoding = 'utf-8'

    def json(self):
        return {'articles': self._articles}


class Session:
    def __init__(self, resp):
        self.resp, self.calls = resp, []

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        if isinstance(self.resp, Exception):
            raise self.resp
        return self.resp


def art(i, tone=None, country=''):
    """Forme d'un article `mode=artlist` ; le champ `tone` n'y figure pas (relevé du 25/10)."""
    a = {'url': f'https://exemple.org/{i}', 'title': f'Titre {i}', 'seendate': '20261025T083000Z', 'domain': 'exemple.org',
         'language': 'English', 'sourcecountry': country}
    if tone is not None:
        a['tone'] = tone
    return a


def producers(avg, coverage=0.9, n=3):
    """Sortie de `producer_tone` : ton pondéré des pays producteurs (le ton du matériau)."""
    return {'avg_tone': avg, 'coverage': coverage, 'producers': {f'P{i}': {} for i in range(n)}, 'missing': []}


def connector(resp, tone=None):
    c = GDELTStructuredConnector()
    c.session = Session(resp)
    c.producer_tone_provider = lambda code: tone          # ton des pays producteurs : absent par défaut (aucune base en test)
    return c


def test_artlist_without_tone_and_country_publishes_no_score():
    """Cas de production : 100 articles, ni ton ni pays. Avant : 70.0 (50 + 0 + 20). Après : absent, avec ses composantes."""
    r = connector(Resp([art(i) for i in range(100)])).get_geopolitical_risk('LITHIUM', days=7)
    assert r['success'] is True
    assert r['risk_score'] is None
    assert r['avg_tone'] is None
    assert r['countries'] == []                                   # « Unknown » n'est pas un pays
    assert r['components']['volume'] == {'value': 50, 'max': 50, 'n': 100}   # le volume, lui, est une mesure
    assert r['components']['tone'] is None and r['components']['geo'] is None
    assert sorted(r['missing']) == ['geo', 'tone']
    assert all(d['tone'] is None for d in r['details'])


def test_the_published_coefficients_are_unchanged_when_every_input_is_measured():
    """Garde-fou de méthode : volume ×2 plafonné à 50, |ton| ×3 plafonné à 30, concentration × 20. Le ton est celui des pays producteurs."""
    arts = [art(i, country='US') for i in range(6)] + [art(i + 6, country='CN') for i in range(4)]
    r = connector(Resp(arts), tone=producers(-4.0)).get_geopolitical_risk('LITHIUM', days=7)
    assert r['components']['volume']['value'] == 20            # 10 × 2
    assert r['components']['tone']['value'] == 12.0            # |−4| × 3
    assert r['components']['tone']['source'] == 'producers' and r['components']['tone']['coverage'] == 0.9
    assert r['components']['geo']['value'] == 12               # int(0,6 × 20)
    assert r['risk_score'] == 44.0 and r['missing'] == []
    assert r['avg_tone'] == -4.0 and r['tone_source'] == 'producer_countries'


def test_a_missing_tone_leaves_the_score_absent_even_when_countries_resolve():
    r = connector(Resp([art(i, country='US') for i in range(10)])).get_geopolitical_risk('LITHIUM', days=7)
    assert r['risk_score'] is None and r['missing'] == ['tone']
    assert r['countries'] == [('United States', 10)]


def test_the_reason_for_an_absent_producer_tone_is_published():
    absent = {'avg_tone': None, 'reason': 'producteurs avec un ton mesuré : 15 % de la production listée (minimum 50 %)'}
    r = connector(Resp([art(i, country='US') for i in range(10)]), tone=absent).get_geopolitical_risk('LITHIUM', days=7)
    assert r['risk_score'] is None and '15 %' in r['reason'] and r['avg_tone'] is None


def test_a_missing_country_leaves_the_score_absent_even_when_the_tone_is_measured():
    r = connector(Resp([art(i) for i in range(10)]), tone=producers(-5.0)).get_geopolitical_risk('LITHIUM', days=7)
    assert r['risk_score'] is None and r['missing'] == ['geo']
    assert r['avg_tone'] == -5.0


def test_an_article_tone_never_enters_the_score():
    """`mode=artlist` n'en porte pas ; si elle en portait un, le ton du matériau reste celui des pays producteurs."""
    arts = [art(i, tone=-9.0, country='US') for i in range(10)]
    r = connector(Resp(arts), tone=producers(-1.0)).get_geopolitical_risk('LITHIUM', days=7)
    assert r['avg_tone'] == -1.0 and r['components']['tone']['value'] == 3.0


def test_a_failed_request_is_a_failure_not_a_zero():
    """Avant : réponse HTTP 429 → liste vide → `risk_score: 0`, `success: True`."""
    r = connector(Resp(status=429)).get_geopolitical_risk('LITHIUM', days=7)
    assert r['success'] is False and r['error']
    assert r.get('risk_score') is None


def test_a_network_error_is_a_failure():
    r = connector(Resp(RuntimeError('réseau'))).get_geopolitical_risk('LITHIUM', days=7)
    assert r['success'] is False and r.get('risk_score') is None


def test_a_genuinely_empty_answer_is_zero_articles_not_a_zero_score():
    r = connector(Resp([])).get_geopolitical_risk('LITHIUM', days=7)
    assert r['success'] is True and r['events_count'] == 0
    assert r['risk_score'] is None                                 # avant : 0, lu comme « risque nul »


def test_a_disabled_connector_says_so():
    c = connector(Resp([art(1)]))
    c.enabled = False
    r = c.get_geopolitical_risk('LITHIUM', days=7)
    assert r['success'] is False and 'désactiv' in r['error']


@pytest.mark.parametrize('raw,expected', [({'tone': '-3.5'}, -3.5), ({'tone': 'n/a'}, None), ({}, None)])
def test_a_parsed_article_never_invents_a_tone(raw, expected):
    assert connector(Resp()).__class__._parse_article(connector(Resp()), {'title': 't', **raw})['avgtone'] == expected
