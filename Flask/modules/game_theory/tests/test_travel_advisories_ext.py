"""
Émetteurs d'avis aux voyageurs du lot 6b-3 : Nouvelle-Zélande, Japon, Chine (rappels datés, niveau déduit), France (rouge
seulement) ; agrégat de base et agrégat étendu ; changements des émetteurs de couverture partielle.

Les extraits (`tests/fixtures/advisories_{nz,jp,cn}.html`, `advisories_fr.json`) sont RÉELS, pris le 7 octobre 2026 sur les
sites officiels. Aucun test n'ouvre de connexion réseau.
"""

import json
import os
from datetime import date

import pytest

import Flask.modules.game_theory.travel_advisory_connector as tac
from Flask.modules.game_theory import advisory_ext as x
from Flask.modules.game_theory.advisory_common import COVERAGE_EVENTS, COVERAGE_FULL, COVERAGE_RED_ONLY
from Flask.modules.game_theory.advisory_geo_ext import (FR_NAME_TO_ISO2, JP_CODE_TO_ISO2, ZH_NAME_TO_ISO2, fr_slug,
                                                        zh_countries)

FIXTURES = os.path.join(os.path.dirname(__file__), 'fixtures')
TODAY = date(2026, 10, 7)


def read(name):
    with open(os.path.join(FIXTURES, name), encoding='utf-8') as fh:
        return fh.read()


NZ_PAGE, JP_PAGE, CN_PAGE = read('advisories_nz.html'), read('advisories_jp.html'), read('advisories_cn.html')
FR_PAGES = json.loads(read('advisories_fr.json'))['pages']


def e(level, partial=False, regional=None):
    return {'level': level, 'partial': partial, 'regional_level': regional, 'updated': None}


# ---------------------------------------------------------------------------------------------------------------
# Tables de rattachement
# ---------------------------------------------------------------------------------------------------------------

def test_every_table_only_holds_known_iso_codes_and_nothing_is_guessed():
    for iso in set(JP_CODE_TO_ISO2.values()) | set(ZH_NAME_TO_ISO2.values()):
        assert iso in tac.VALID_ISO2, iso
    for value in FR_NAME_TO_ISO2.values():
        for iso in (value if isinstance(value, tuple) else (value,)):
            assert iso in tac.VALID_ISO2, iso
    assert len(JP_CODE_TO_ISO2) == 205 and len(FR_NAME_TO_ISO2) == 202
    assert len(set(JP_CODE_TO_ISO2.values())) == len(JP_CODE_TO_ISO2), 'deux codes japonais pour un même pays'
    assert '226' not in JP_CODE_TO_ISO2 and '298' not in JP_CODE_TO_ISO2            # Hawaï (un État américain), « non précisé »
    assert FR_NAME_TO_ISO2['Israël/Palestine'] == ('IL', 'PS')


def test_french_slugs_follow_the_site_including_the_iraq_quirk():
    assert fr_slug("Côte d'Ivoire") == 'cote-d-ivoire' and fr_slug('Israël/Palestine') == 'israel-palestine'
    assert fr_slug('Vatican (Saint-Siège)') == 'vatican-saint-siege' and fr_slug('Îles Cook') == 'iles-cook'
    assert fr_slug('Irak') == 'irak'      # la redirection de l'identifiant de la fiche mène à « iraq », sans page Sécurité


@pytest.mark.parametrize('title,expected', [
    ('提醒中国公民近期谨慎前往刚果（金）', ['CD']),
    ('提醒中国公民近期暂勿前往刚果（布）', ['CG']),
    ('提醒中国公民避免前往南苏丹和苏丹', ['SS', 'SD']),              # « 南苏丹 » avant « 苏丹 » : son texte est consommé
    ('提醒中国公民近期暂勿前往几内亚比绍', ['GW']),
    ('提醒中国公民暂勿前往赤道几内亚', ['GQ']),
    ('提醒中国公民暂勿前往印度尼西亚', ['ID']),
    ('提醒中国公民暂勿前往塔吉克斯坦和阿富汗边境地区', ['TJ', 'AF']),
    ('提醒中国公民谨慎前往巴布亚新几内亚', ['PG']),
])
def test_chinese_country_names_longest_first_and_consumed(title, expected):
    assert [iso for iso, _s, _e in zh_countries(title) if iso != 'CN'] == expected


# ---------------------------------------------------------------------------------------------------------------
# Nouvelle-Zélande
# ---------------------------------------------------------------------------------------------------------------

def test_nz_real_page_gives_a_level_per_destination_with_iso_codes():
    out, unmapped = x.parse_nz(NZ_PAGE)
    assert len(out) == 222 and unmapped == ['Netherlands Antilles (AN)']            # ancien code, jamais deviné
    assert sorted({v['level'] for v in out.values()}) == [1, 2, 3, 4]
    assert (out['KW']['level'], out['IL']['level'], out['PS']['level']) == (4, 4, 4)  # Israël et Territoires palestiniens : un seul avis
    assert out['XK']['level'] == 2                                                   # code vide dans la liste : rattaché par le nom
    assert all(v['updated'] and len(v['updated']) == 10 for v in out.values())
    assert out['KW']['updated'] == '2026-07-31'


def test_nz_levels_normal_and_low_are_both_level_one():
    assert x.NZ_LEVELS == {'normal': 1, 'low': 1, 'medium': 2, 'high': 3, 'avoid': 4}


def test_nz_unknown_level_is_reported_never_turned_into_a_level():
    payload = json.dumps({'adviceLevels': [], 'data': [{'code': 'fr', 'link': {'title': 'France'}, 'adviceLevel': 'extreme',
                                                        'updatedDate': '1 July 2026'}] +
                          [{'code': 'us', 'link': {'title': 'USA'}, 'adviceLevel': 'low', 'updatedDate': '1 July 2026'}] * 120})
    import html
    page = f'<div data-d="{html.escape(payload, quote=True)}"></div>'
    out, unmapped = x.parse_nz(page)
    assert 'FR' not in out and 'France (niveau « extreme »)' in unmapped and out['US']['level'] == 1


@pytest.mark.parametrize('page', ['<html></html>', '<div data-d="&quot;adviceLevels&quot;: broken"></div>',
                                  '<div data-d="{&quot;adviceLevels&quot;:[],&quot;data&quot;:[]}"></div>'])
def test_nz_broken_page_is_a_failure_not_an_empty_reading(page):
    with pytest.raises(ValueError):
        x.parse_nz(page)


# ---------------------------------------------------------------------------------------------------------------
# Japon
# ---------------------------------------------------------------------------------------------------------------

def test_jp_real_page_national_level_comes_from_the_whole_country_mention_only():
    out, unmapped = x.parse_jp(JP_PAGE)
    assert len(out) == 205 and unmapped == []
    assert (out['AF']['level'], out['UA']['level'], out['LY']['level'], out['IQ']['level'], out['LB']['level']) == (4, 4, 4, 4, 4)
    # Russie : « … ウクライナとの国境周辺地域以外のロシア全土 » au niveau 3 japonais (ne pas voyager) = 4 ; frontière au niveau 4
    assert out['RU']['level'] == 4 and out['RU']['partial'] is False
    # Inde : le reste du pays au niveau 1 japonais (= 2), des zones aux niveaux supérieurs
    assert (out['IN']['level'], out['IN']['partial'], out['IN']['regional_level']) == (2, True, 4)
    assert (out['KH']['level'], out['KH']['regional_level']) == (2, 4)
    # Israël : le pays entier hors zones de niveau 4 est au niveau 2 japonais (= 3) ; Gaza et frontières au niveau 4
    assert (out['IL']['level'], out['IL']['regional_level']) == (3, 4)
    assert 'PS' not in out, "l'entrée japonaise « Israël, Palestine » est attribuée à Israël seulement"
    # Chine : seules des zones (Xinjiang, Tibet) au niveau 1 japonais ; pas de mention du pays entier : niveau national 1
    assert (out['CN']['level'], out['CN']['partial'], out['CN']['regional_level']) == (1, True, 2)
    assert (out['PK']['level'], out['PK']['regional_level']) == (1, 4)             # des provinces énumérées, pas de pays entier
    assert (out['TJ']['level'], out['TJ']['regional_level']) == (2, 4)             # « …自治州全土 » (région) ne fait pas le pays entier
    # pays sans consigne : niveau 1, entrée explicite (comme les autres émetteurs à couverture complète)
    assert out['US']['level'] == 1 and out['FR']['level'] == 1 and out['FR']['partial'] is False
    assert out['AF']['updated'] == '2026-07-13'                                    # date de la liste, pas d'aujourd'hui


@pytest.mark.parametrize('text,name,expected', [
    ('全土', 'スリランカ', True),
    ('全域', 'ニューカレドニア', True),
    ('レベル２発出地域以外のインドネシア全域（ジャカルタ首都特別州及びバリ島を含む。）', 'インドネシア', True),
    ('レベル３及びレベル２発出地域以外のカンボジア全土', 'カンボジア', True),
    ('トランスニストリア地域を除くモルドバ全土', 'モルドバ', True),
    ('全土（ミスラタ県ミスラタ市を除く）', 'リビア', True),
    ('バロチスタン州全域（アフガニスタンとの国境周辺地帯、クエッタ市を除く）', 'パキスタン', False),
    ('カサイ3州全域（カサイ州、中央カサイ州及び東カサイ州）、バ＝ズエレ州北部', 'コンゴ民主共和国', False),
    ('サイソンブン県全域、シェンクワン県のサイソンブン県との一部県境周辺地域', 'ラオス', False),
    ('シュニク州全域及びアララト州', 'アルメニア', False),
    ('東部11県及び南東部5県（バトマン、シールト、アドゥヤマンの全域、ガジアンテプ）', 'トルコ', False),
    ('ブータン南部（インド北東部諸州との国境付近）', 'ブータン', False),
    ('共和国直轄地：ログーン市以東、ソグド州：キルギスとの国境付近、ハトロン州：アフガニスタンとの国境を有する郡、'
     'ゴルノ・バダフシャン自治州全土（上記アフガニスタンとの国境付近を除く）', 'タジキスタン', False),      # « …州全土 » est une région
])
def test_jp_whole_country_rule_on_real_wordings(text, name, expected):
    assert x.jp_is_whole(text, name) is expected


def test_jp_truncated_page_is_a_failure():
    with pytest.raises(ValueError):                                                  # un niveau manque
        x.parse_jp(JP_PAGE.replace('id="level-3"', 'id="niveau-3"'))
    with pytest.raises(ValueError):                                                  # liste quasi vide
        x.parse_jp('<details id="level-1"></details><details id="level-2"></details>'
                   '<details id="level-3"></details><details id="level-4"></details>')


def test_jp_unknown_country_code_is_reported_not_guessed():
    page = JP_PAGE.replace('pcinfectionspothazardinfo_001.html', 'pcinfectionspothazardinfo_999.html', 1)
    out, unmapped = x.parse_jp(page)
    assert any('999' in item and 'インド' in item for item in unmapped)
    assert x.parse_jp(JP_PAGE)[1] == []


# ---------------------------------------------------------------------------------------------------------------
# Chine
# ---------------------------------------------------------------------------------------------------------------

def cn_page(*items):
    rows = ''.join(f'<li><a href="./x.shtml" title="{t}">{t}</a><span>{d}</span></li>' for d, t in items)
    return f'<ul class="news_list">{rows}</ul>'


def test_cn_real_list_gives_the_current_reminders_with_their_real_dates():
    out, unmapped = x.parse_cn(CN_PAGE, today=TODAY)
    assert unmapped == []
    assert {iso: (v['level'], v['regional_level'], v['updated']) for iso, v in out.items()} == {
        'AF': (4, None, '2026-09-14'), 'BI': (2, None, '2025-12-18'), 'CD': (2, 4, '2026-05-29'),
        'IR': (4, None, '2026-04-28'), 'JP': (3, None, '2026-03-26'), 'ML': (4, None, '2026-01-04'),
        'PW': (2, None, '2026-08-19'), 'SZ': (4, None, '2026-08-25'), 'TJ': (1, 4, '2026-09-14'),
        'VE': (2, None, '2026-07-27')}
    assert 'CN' not in out, "« 中国公民 » (citoyens chinois) n'est jamais un pays visé"


def test_cn_japan_reminder_of_26_march_keeps_its_real_date_next_to_the_japanese_view_of_china():
    """Cas d'étude 4 du plan (16.6) : l'avis chinois sur le Japon porte la date du rappel (26 mars 2026), pas une date de
    republication ; le niveau est déduit (« 避免前往 » : éviter de s'y rendre = 3), et le Japon voit la Chine au niveau 1."""
    cn, _ = x.parse_cn(CN_PAGE, today=TODAY)
    jp, _ = x.parse_jp(JP_PAGE)
    assert cn['JP'] == {'level': 3, 'partial': False, 'regional_level': None, 'updated': '2026-03-26'}
    assert jp['CN']['level'] == 1 and jp['CN']['regional_level'] == 2


def test_cn_latest_national_reminder_wins_and_a_regional_one_does_not_replace_it():
    out, _ = x.parse_cn(cn_page(('2026-01-03', '提醒中国公民近期暂勿前往委内瑞拉'), ('2026-07-27', '提醒在委内瑞拉中国公民加强安全防范'),
                                ('2026-01-26', '提醒中国公民暂勿前往阿富汗'),
                                ('2026-09-14', '提醒中国公民暂勿前往塔吉克斯坦和阿富汗边境地区'),
                                ('2026-02-01', '提醒中国公民谨慎前往秘鲁'), ('2026-02-02', '提醒中国公民谨慎前往智利'),
                                ('2026-02-03', '提醒中国公民谨慎前往厄瓜多尔')), today=TODAY)
    assert out['VE']['level'] == 2 and out['VE']['updated'] == '2026-07-27'           # le rappel récent abaisse le niveau
    assert out['AF']['level'] == 4 and out['AF']['partial'] is False                  # la zone frontalière ne remplace pas le pays
    assert (out['TJ']['level'], out['TJ']['regional_level']) == (1, 4)


def test_cn_neighbouring_regions_of_a_country_are_not_that_country():
    out, _ = x.parse_cn(cn_page(('2026-03-01', '提醒中国公民暂勿前往伊朗周边地区'), ('2026-03-11', '再次提醒中国公民暂勿前往伊朗及周边地区'),
                                ('2026-02-01', '提醒中国公民谨慎前往秘鲁'), ('2026-02-02', '提醒中国公民谨慎前往智利'),
                                ('2026-02-03', '提醒中国公民谨慎前往厄瓜多尔'), ('2026-02-04', '提醒中国公民谨慎前往哥伦比亚')),
                        today=TODAY)
    assert out['IR'] == {'level': 4, 'partial': False, 'regional_level': None, 'updated': '2026-03-11'}   # « 及周边 » : le pays y est
    only_surroundings, _ = x.parse_cn(cn_page(('2026-03-01', '提醒中国公民暂勿前往伊朗周边地区'), ('2026-02-01', '提醒中国公民谨慎前往秘鲁'),
                                              ('2026-02-02', '提醒中国公民谨慎前往智利'), ('2026-02-03', '提醒中国公民谨慎前往厄瓜多尔'),
                                              ('2026-02-04', '提醒中国公民谨慎前往哥伦比亚')), today=TODAY)
    assert 'IR' not in only_surroundings                                      # « 周边 » : les abords, pas le pays


def test_cn_a_reminder_older_than_a_year_is_no_longer_in_force():
    items = [('2026-09-14', '提醒中国公民暂勿前往斯威士兰'), ('2025-09-01', '提醒中国公民暂勿前往马里')] + \
            [(f'2026-0{n}-01', f'提醒中国公民谨慎前往{name}') for n, name in enumerate(['秘鲁', '智利', '哥伦比亚', '厄瓜多尔'], 1)]
    out, _ = x.parse_cn(cn_page(*items), today=TODAY)
    assert 'SZ' in out and 'ML' not in out
    later, _ = x.parse_cn(cn_page(*items), today=date(2027, 9, 20))                  # un an plus tard, le dernier a expiré aussi
    assert 'SZ' not in later


def test_cn_titles_without_a_known_phrase_are_reported():
    out, unmapped = x.parse_cn(cn_page(('2026-09-14', '提醒中国公民关注日本天气'), ('2026-02-01', '提醒中国公民谨慎前往秘鲁'),
                                       ('2026-02-02', '提醒中国公民谨慎前往智利'), ('2026-02-03', '提醒中国公民谨慎前往厄瓜多尔'),
                                       ('2026-02-04', '提醒中国公民谨慎前往哥伦比亚')), today=TODAY)
    assert 'JP' not in out and any('日本天气' in u for u in unmapped)


@pytest.mark.parametrize('title,level', [
    ('提醒中国公民暂勿前往伊朗', 4), ('提醒中国公民不得前往刚果（金）伊图里', 4), ('提醒中国公民切勿前往刚果（金）东部地区', 4),
    ('安全提醒：驻留刚果（金）东部地区中国公民应立即撤离', 4), ('提醒中国公民近期避免前往日本', 3),
    ('提醒中国公民谨慎赴帕劳旅游', 2), ('提醒在委内瑞拉中国公民加强安全防范', 2), ('提醒在尼泊尔中国公民和机构注意安全', 2),
    ('提醒中国公民避免卷入武装冲突', None)])
def test_cn_phrase_to_level_on_real_titles(title, level):
    assert x.cn_level(title) == level


def test_cn_too_few_items_is_a_failure():
    with pytest.raises(ValueError):
        x.parse_cn(cn_page(('2026-09-14', '提醒中国公民暂勿前往斯威士兰')), today=TODAY)
    with pytest.raises(ValueError):
        x.parse_cn('<html>page changée</html>', today=TODAY)


# ---------------------------------------------------------------------------------------------------------------
# France
# ---------------------------------------------------------------------------------------------------------------

WHOLE_RED = {'AF', 'BF', 'BY', 'HT', 'IR', 'KP', 'ML', 'NE', 'RU', 'SD', 'SY', 'UA', 'YE'}


def test_fr_zone_text_is_cut_between_the_two_markers():
    text = x.fr_zone_text(FR_PAGES['Afghanistan'])
    assert text.startswith('Dernière actualisation le 17/03/2026') and 'La totalité du territoire est formellement déconseillée' in text
    assert 'Risques encourus' not in text
    assert x.fr_zone_text('<main><p>Une page sans le bloc</p></main>') is None


def test_fr_real_pages_whole_territory_red_is_exactly_the_thirteen_read_by_hand():
    out, unreadable = x.parse_fr(FR_PAGES)
    assert unreadable == []
    whole = {iso for iso, v in out.items() if v['level'] == 4}
    assert whole == WHOLE_RED
    assert all(out[iso]['partial'] is False and out[iso]['updated'] for iso in whole)
    assert out['AF']['updated'] == '2026-03-17' and out['RU']['updated'] == '2026-03-12'


def test_fr_red_zones_without_a_whole_red_country_are_regional_only():
    out, _ = x.parse_fr(FR_PAGES)
    partial = {iso for iso, v in out.items() if v['partial']}
    assert {'GE', 'LY', 'SS', 'CF', 'IL', 'PS', 'IN', 'PK', 'TR', 'LB', 'IQ', 'BR', 'MX', 'SA', 'SO', 'TH', 'DZ', 'EG', 'VE'} == partial
    for iso in partial:
        assert out[iso]['level'] == 1 and out[iso]['regional_level'] == 4, iso      # niveau national NON lu, jamais « vert »
    assert out['IL']['regional_level'] == out['PS']['regional_level'] == 4         # une fiche, deux territoires


def test_fr_countries_with_no_red_statement_are_absent_not_green():
    out, _ = x.parse_fr(FR_PAGES)
    for name in ('Italie', 'Japon', 'Chine', 'États-Unis', 'Canada', 'Allemagne', 'Cuba'):
        assert FR_NAME_TO_ISO2[name] not in out, name


def test_fr_a_red_sentence_about_the_neighbour_is_not_a_red_country():
    """La fiche de la Géorgie dit « il est formellement déconseillé de se rendre dans l'ensemble du territoire de la Russie » :
    c'est la Russie qui est rouge, pas la Géorgie (régions séparatistes seulement)."""
    out, _ = x.parse_fr(FR_PAGES)
    assert out['GE']['level'] == 1 and out['GE']['partial'] is True
    assert x.fr_is_whole_red("Il est toutefois formellement déconseillé de se rendre dans l'ensemble du territoire de la Russie.",
                             'Géorgie') is False
    assert x.fr_is_whole_red("Il est formellement déconseillé de se rendre dans l'ensemble du territoire de la Russie.",
                             'Russie') is True


@pytest.mark.parametrize('sentence,name,expected', [
    ("La totalité du territoire est formellement déconseillée.", 'Afghanistan', True),
    ("L’intégralité du territoire nord-coréen est formellement déconseillée (rouge sur la carte des Conseils aux voyageurs).", 'Corée du Nord', True),
    ("Tout déplacement au Niger est formellement déconseillé.", 'Niger', True),
    ("Dans le contexte actuel de fortes tensions régionales, tout déplacement au Burkina Faso est formellement déconseillé.", 'Burkina-Faso', True),
    ("Il est formellement déconseillé de se rendre dans l’ensemble du territoire soudanais, y compris à Khartoum et à Port-Soudan.", 'Soudan', True),
    ("L’ensemble du pays est formellement déconseillé.", 'Syrie', True),
    ("L’ensemble du territoire iranien est placé en rouge sur la carte des conseils aux voyageurs.", 'Iran', True),
    ("Il est formellement déconseillé de se rendre au Mali, quel que soit le motif.", 'Mali', True),
    # exceptions : une zone rouge, pas le pays
    ("L’ensemble du territoire sud-soudanais, à l’exception de sa capitale et des villes de Wau, Yambio et Aweil, est placé en zone formellement déconseillée.", 'Soudan du Sud', False),
    ("Il est rappelé que tout déplacement en Libye est formellement déconseillé (hormis à Benghazi et Misrata).", 'Libye', False),
    ("L’intégralité du territoire est formellement déconseillée ou déconseillée sauf raison impérative.", 'République centrafricaine', False),
    ("Tout déplacement dans la zone frontalière avec l’Iran est formellement déconseillé.", 'Azerbaïdjan', False),
    ("Il est formellement déconseillé de se rendre dans la région de Najran, d’Abha, de Khamis Mushait et Djizan (Jazan), au sud du Royaume.", 'Arabie saoudite', False),
    ("Pour mémoire les voyages vers la Russie sont formellement déconseillés pour les ressortissants français.", 'Estonie', False),
    ("Il est formellement déconseillé de se rendre dans l’État du Tamaulipas.", 'Mexique', False),
])
def test_fr_whole_territory_rule_on_real_sentences(sentence, name, expected):
    assert x.fr_is_whole_red(sentence, name) is expected


FR_GUYANA = ("Dernière actualisation le 06/03/2026, information toujours valable à la date du jour Le Guyana figure en vigilance renforcée "
             "(en jaune sur la carte). Les voyageurs sont invités à faire preuve de vigilance dans plusieurs quartiers de Georgetown "
             "touchés par la criminalité (vols et agressions physiques ou verbales) : marché de Stabroek (centre-ville), Tiger Bay "
             "(centre-ville). De manière générale, il est recommandé d’éviter de se déplacer seul(e). Il est en outre formellement "
             "déconseillé de se déplacer à pied une fois la nuit tombée, quel que soit le quartier de la capitale. ")
FR_LITHUANIA = ("Dernière actualisation le 10/03/2026, information toujours valable à la date du jour L’ensemble du pays est placé en zone "
                "de vigilance normale. Par ailleurs, l’isthme de Courlande, classé au patrimoine mondial de l’UNESCO, est partagé entre "
                "la Lituanie et la Russie : la moitié nord se trouve en Lituanie et la moitié sud appartient à Kaliningrad, en Russie "
                "(zone rouge). Il convient donc d’être vigilant : la randonnée le long de l’isthme de Courlande, en territoire lituanien, "
                "rejoint ensuite le territoire russe. ")
FR_UAE = ("Dernière actualisation le 17/07/2026, information toujours valable à la date du jour L’intégralité du pays est en zone de "
          "vigilance renforcée, à l’exception des îles Grande Tomb et Petite Tomb et Abou Moussa qui font l’objet d’un contentieux "
          "territorial et sont formellement déconseillées en raison du risque d’arraisonnements et arrestations (cf. excursions et "
          "pêche en mer).")
FR_TAJIKISTAN = ("Dernière actualisation le 08/06/2026, information toujours valable à la date du jour Zones déconseillées (en rouge) "
                 "Zone frontalière avec l’Afghanistan : cette zone est formellement déconseillée en raison des nombreux trafics. "
                 "Il est formellement déconseillé aux ressortissants français, même munis d’un visa afghan, de franchir ces points "
                 "de passage et de se rendre en Afghanistan. ")


def test_fr_conduct_advice_and_the_neighbours_red_zone_are_not_a_red_zone_of_the_country():
    assert x.fr_classify(FR_GUYANA, 'Guyana') is None                  # consigne de conduite dans un pays « en jaune »
    assert x.fr_classify(FR_LITHUANIA, 'Lituanie') is None             # la zone rouge est russe (Kaliningrad)
    # le même texte sur la fiche de la Russie serait bien un rouge de la fiche : la règle suit le pays nommé, pas la phrase
    assert x.fr_classify(FR_LITHUANIA, 'Russie') is not None


def test_fr_genuine_red_zones_survive_the_filters():
    assert x.fr_classify(FR_UAE, 'Émirats arabes unis') == {
        'level': 1, 'partial': True, 'updated': '2026-07-17', 'evidence': x.fr_classify(FR_UAE, 'Émirats arabes unis')['evidence']}
    # la zone frontalière avec l'Afghanistan est une zone rouge du TADJIKISTAN, même si l'Afghanistan y est nommé
    verdict = x.fr_classify(FR_TAJIKISTAN, 'Tadjikistan')
    assert verdict and verdict['partial'] is True and verdict['level'] == 1


def test_fr_a_mostly_unreadable_site_or_a_changed_format_is_a_failure():
    unreadable = {name: None for name in FR_NAME_TO_ISO2}
    with pytest.raises(ValueError, match='lisibles'):
        x.parse_fr(unreadable)
    changed = {name: '<main><p>Dernière actualisation le 01/01/2026 tout va bien. Risques encourus</p></main>' for name in FR_NAME_TO_ISO2}
    with pytest.raises(ValueError, match='territoires entiers rouges'):
        x.parse_fr(changed)


def test_fr_unknown_page_name_is_reported_and_never_attributed():
    pages = dict(FR_PAGES)
    pages['Atlantide'] = FR_PAGES['Afghanistan']
    out, unreadable = x.parse_fr(pages)
    assert unreadable == ['Atlantide (nom inconnu)'] and len(out) == 32


# ---------------------------------------------------------------------------------------------------------------
# Agrégat : base inchangée, vue étendue à part
# ---------------------------------------------------------------------------------------------------------------

def test_coverage_of_every_issuer_is_declared():
    assert set(tac.COVERAGE) == set(tac.ISSUERS) == set(tac.CORE_ISSUERS) | set(tac.EXTENDED_ISSUERS)
    assert tac.COVERAGE['CN'] == COVERAGE_EVENTS and tac.COVERAGE['FR'] == COVERAGE_RED_ONLY
    assert {tac.COVERAGE[i] for i in tac.CORE_ISSUERS + ('JP', 'NZ')} == {COVERAGE_FULL}
    assert tac.EU_MEMBERS == ('DE', 'NL'), "la France (rouge seulement) n'entre pas dans la vue UE"


def test_core_fields_do_not_move_when_extended_issuers_are_added():
    """Le calibrage d'Omega, d'Investo et de la théorie des jeux (lot 6a) ne doit pas bouger en silence."""
    core = {'US': {'KW': e(2), 'IR': e(4)}, 'CA': {'KW': e(2), 'IR': e(4)}, 'GB': {'KW': e(1), 'IR': e(3)}}
    extra = {'NZ': {'KW': e(4), 'IR': e(4)}, 'JP': {'KW': e(4), 'IR': e(4)}, 'FR': {'IR': e(4)}, 'CN': {'IR': e(4), 'KW': e(1, True, 4)}}
    base = tac.aggregate(core, 'now')
    both = tac.aggregate({**core, **extra}, 'now')
    for iso in ('KW', 'IR'):
        for key in ('risk_level', 'consensus_level', 'n_issuers', 'n_high', 'sources', 'details'):
            assert both[iso][key] == base[iso][key], (iso, key)
    assert set(both['KW']['issuers']) == {'US', 'CA', 'GB', 'NZ', 'JP', 'CN'}      # le détail montre tous les émetteurs


def test_extended_view_counts_every_voice_that_says_something_about_the_whole_country():
    agg = tac.aggregate({'US': {'KW': e(2)}, 'CA': {'KW': e(2)}, 'GB': {'KW': e(1)}, 'NZ': {'KW': e(4)}, 'JP': {'KW': e(4)},
                         'CN': {'KW': e(1, True, 4)}, 'FR': {'KW': e(1, True, 4)}}, 'now')
    kw = agg['KW']
    assert (kw['risk_level'], kw['consensus_level']) == (2, 2)                    # base : trois émetteurs
    ext = kw['extended']
    # votes étendus : NZ 4, JP 4, US 2, CA 2, GB 1 ; CN et FR (consigne régionale, niveau national 1) ne votent pas
    assert (ext['risk_level'], ext['consensus_level'], ext['n_issuers']) == (4, 4, 5)
    assert ext['n_high'] == 2


def test_a_partial_coverage_issuer_votes_only_with_a_national_statement():
    agg = tac.aggregate({'US': {'IR': e(3)}, 'FR': {'IR': e(4)}, 'CN': {'IR': e(1, True, 4)}}, 'now')
    ext = agg['IR']['extended']
    assert (ext['risk_level'], ext['consensus_level'], ext['n_issuers']) == (4, 3, 2)   # FR vote ; CN non


def test_a_country_only_known_to_extended_issuers_keeps_neutral_core_fields():
    agg = tac.aggregate({'US': {'FR': e(2)}, 'NZ': {'KM': e(3)}}, 'now')
    km = agg['KM']
    assert (km['risk_level'], km['consensus_level'], km['n_issuers'], km['sources']) == (1, 1, 0, [])
    assert km['extended']['risk_level'] == 3 and km['extended']['n_issuers'] == 1


# ---------------------------------------------------------------------------------------------------------------
# Changements : un rappel qui expire n'est pas un assouplissement
# ---------------------------------------------------------------------------------------------------------------

def snap(day, ok, **countries):
    return {'date': day, 'ok': sorted(ok), 'c': {c: {i: list(v) for i, v in row.items()} for c, row in countries.items()}}


def ev(events, country, issuer):
    return [x_ for x_ in events if x_['country'] == country and x_['issuer'] == issuer]


def test_a_chinese_reminder_leaving_its_window_produces_no_event():
    events = tac.diff_snapshots(snap('2026-10-06', ['CN', 'US'], ML={'CN': (4, 0)}), snap('2026-10-07', ['CN', 'US']))
    assert events == []


def test_a_chinese_reminder_changing_level_is_an_event():
    events = tac.diff_snapshots(snap('2026-10-06', ['CN'], VE={'CN': (4, 0)}), snap('2026-10-07', ['CN'], VE={'CN': (2, 0)}))
    assert [(v['kind'], v['from'], v['to']) for v in events] == [('easing', 4, 2)]


def test_france_no_longer_listing_a_red_country_is_lapsed_with_an_unknown_new_level():
    events = tac.diff_snapshots(snap('2026-10-06', ['FR'], ML={'FR': (4, 0)}), snap('2026-10-07', ['FR']))
    assert events == [{'country': 'ML', 'issuer': 'FR', 'from': 4, 'to': None, 'partial_from': False, 'partial_to': False,
                       'kind': 'lapsed'}]
    json.dumps(events)


def test_france_dropping_a_red_zone_only_is_a_regional_easing_and_a_new_red_is_an_escalation():
    old = snap('2026-10-06', ['FR'], TR={'FR': (1, 1)})
    new = snap('2026-10-07', ['FR'], ML={'FR': (4, 0)})
    events = {(v['country'], v['kind']) for v in tac.diff_snapshots(old, new)}
    assert events == {('TR', 'regional_down'), ('ML', 'escalation')}


def test_a_full_coverage_extended_issuer_leaving_the_list_is_still_an_easing():
    events = tac.diff_snapshots(snap('2026-10-06', ['JP'], SY={'JP': (4, 0)}), snap('2026-10-07', ['JP']))
    assert [(v['kind'], v['from'], v['to']) for v in events] == [('easing', 4, 1)]


def test_compact_snapshot_carries_the_extended_issuers():
    agg = tac.aggregate({'JP': {'IN': e(2, True, 4)}, 'CN': {'IR': e(4)}, 'FR': {'KP': e(4)}, 'NZ': {'KW': e(4)}}, 'now')
    s = tac.compact_snapshot(agg, ['JP', 'CN', 'FR', 'NZ'], '2026-10-07')
    assert s['c']['IN'] == {'JP': [2, 1]} and s['c']['IR'] == {'CN': [4, 0]} and s['c']['KP'] == {'FR': [4, 0]}
    assert s['c']['KW'] == {'NZ': [4, 0]}


# ---------------------------------------------------------------------------------------------------------------
# Connecteur : les neuf émetteurs ensemble
# ---------------------------------------------------------------------------------------------------------------

def test_nine_issuers_status_carries_their_coverage_and_the_extended_data_is_in_the_key(monkeypatch):
    from Flask.modules.game_theory.tests import test_travel_advisories as base
    monkeypatch.setitem(tac.MIN_COUNTRIES, 'NL', 10)
    monkeypatch.setattr(x, 'FR_MIN_READABLE', 0.15)
    store = base.MemStore()
    result = tac.refresh(base.connector(), store, base.NOW)
    assert result['success'] and len(result['issuers_ok']) == 9 and result['issuers_down'] == []
    status = store.data[tac.KEY_STATUS]['issuers']
    assert {i: s['coverage'] for i, s in status.items()} == tac.COVERAGE
    assert status['NZ']['count'] == 222 and status['JP']['count'] == 205 and status['CN']['count'] == 10
    latest = store.data[tac.KEY_LATEST]
    assert latest['IR']['issuers']['CN']['level'] == 4 and latest['IR']['issuers']['FR']['level'] == 4
    assert latest['KP']['issuers']['FR']['level'] == 4
    assert {'JP', 'NZ'} <= set(latest['IR']['issuers']) and 'extended' in latest['IR']
    assert latest['IR']['sources'] == [i for i in tac.CORE_ISSUERS if i in latest['IR']['issuers']]
    json.dumps(latest)


def test_one_extended_issuer_down_does_not_stop_the_other_eight(monkeypatch):
    from Flask.modules.game_theory.tests import test_travel_advisories as base
    monkeypatch.setitem(tac.MIN_COUNTRIES, 'NL', 10)
    monkeypatch.setattr(x, 'FR_MIN_READABLE', 0.15)
    routes = base.real_routes()
    routes[tac.CN_URL] = '<html>page changée</html>'
    routes[tac.NZ_URL] = base.requests.ConnectionError('hors service')
    out = base.connector(routes).fetch_issuers(now=base.NOW)
    assert out['CN']['ok'] is False and 'rappels chinois' in out['CN']['error']
    assert out['NZ']['ok'] is False and out['NZ']['entries'] == {}
    assert sum(1 for r in out.values() if r['ok']) == 7 and out['JP']['ok'] and out['FR']['ok']
