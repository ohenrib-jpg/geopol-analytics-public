"""
Conflits UCDP pour la théorie des jeux (addendum 89) : belligérants, guerres extérieures, engagements d'alliance, seuil
et plafond des onglets. Les lignes reprennent les colonnes réelles de l'ACD 26.1 et des événements « candidate »
v26.0.9 (relevées le 06/11/2026) ; leurs valeurs sont des doublures : elles prouvent la logique, pas les conflits du
serveur (commande dans la PR). Module nouveau : aucun ancien comportement à faire échouer.
"""

from datetime import datetime

from Flask.lib import blocs as B
from Flask.modules.game_theory import conflicts as C

ROWS = [(b, c, s, u) for b, c, s, u, _src in B.SEED_MEMBERS]
NOW = datetime(2026, 11, 6, 22, 0)


def _acd(cid, location, loc, side_a, side_b, kind, intensity, year=2025, side_a_2nd='', side_b_2nd=''):
    return {'conflict_id': cid, 'location': location, 'gwno_loc': loc, 'side_a': side_a, 'side_a_2nd': side_a_2nd,
            'side_b': side_b, 'side_b_2nd': side_b_2nd, 'year': str(year), 'intensity_level': str(intensity),
            'type_of_conflict': str(kind)}


ACD = [
    _acd('13243', 'Russia (Soviet Union), Ukraine', '365, 369', 'Government of Russia (Soviet Union)',
         'Government of Ukraine', 2, 2, side_a_2nd='Government of North Korea'),
    _acd('259', 'Iraq', '645', 'Government of Iraq', 'IS', 4, 1,
         side_a_2nd='Government of France, Government of United Kingdom, Government of United States of America'),
    _acd('218', 'India, Pakistan', '750, 770', 'Government of India', 'Government of Pakistan', 2, 1),
    _acd('400', 'Colombia', '100', 'Government of Colombia', 'ELN', 3, 1, year=2024),      # année antérieure
]


def _event(eid, cid, side_a, side_b, country_id, best, start='2026-09-12', kind='1', name='', status='Clear'):
    return {'id': eid, 'conflict_new_id': cid, 'type_of_violence': kind, 'side_a': side_a, 'side_b': side_b,
            'country_id': country_id, 'best': best, 'date_start': start, 'conflict_name': name,
            'code_status': status}


IRAN = ('Government of Iran', 'Government of Israel, Government of United States of America')
RU_UA = ('Government of Russia (Soviet Union)', 'Government of Ukraine')
EVENTS = [
    _event('e1', '16905', *IRAN, '630', '120', name='Iran - Israel, United States of America'),
    _event('e2', '16905', *IRAN, '696', '', start='2026-08-30', status='Check deaths'),       # Émirats, mort inconnu
    _event('e3', '13243', *RU_UA, '369', '1500', start='2026-08-02'),
    _event('e4', '13243', *RU_UA, '369', '10'),
    _event('e5', '13243', *RU_UA, '365', '2'),
    _event('e3', '13243', *RU_UA, '369', '1600', start='2026-08-02'),     # correction du mois suivant
    _event('e6', '500', 'Patriotic Front of Ukraine', 'Civilians', '369', '3', kind='3'),     # violence unilatérale
    _event('e7', '119', 'XXX475', 'XXX475', '475', '2126', name='XXX475'),                     # pas encore codé
]


def test_a_state_is_a_party_only_as_government_and_by_the_ucdp_name():
    p = C.parties('Government of Russia (Soviet Union), Government of North Korea', 'principale')
    assert [(x['country'], x['state']) for x in p] == [('RU', True), ('KP', True)]
    assert C.parties('Patriotic Front of Ukraine', 'principale')[0] == {
        'name': 'Patriotic Front of Ukraine', 'label': 'Patriotic Front of Ukraine', 'state': False, 'country': None,
        'role': 'principale'}
    assert C.parties('Government of Atlantis', 'principale')[0]['country'] is None          # hors vocabulaire
    assert C.gw_countries('811, 483, 999') == ['KH', 'TD']                                    # code inconnu : écarté


def test_names_are_translated_from_the_french_ministry_list_and_an_unknown_term_stays_as_is():
    assert C.name_fr('Russia - Ukraine') == 'Russie – Ukraine'
    assert C.name_fr('Burundi - DR Congo') == 'Burundi – République démocratique du Congo'     # nom abrégé par l'UCDP
    assert C.name_fr('Iran - Israel, United States of America') == 'Iran – Israël, États-Unis'
    assert C.name_fr('Mali: Government/Azawad') == 'Mali : gouvernement / Azawad'
    assert C.name_fr('Atlantis: Freedom') == 'Atlantis : Freedom' and C.name_fr('XXX475') == 'XXX475'
    assert C.parties('Government of France', 'secondaire')[0]['label'] == 'France'
    assert C.parties('Government of Israel', 'principale')[0]['label'] == 'Israël'          # pas « Israël/Palestine »
    assert all(C.country_fr(iso) for _name, iso in C.UCDP_STATES.values() if iso)


def test_the_state_table_agrees_with_the_conflict_index():
    from Flask.modules.investo_meter.conflict_index import GW_TO_ISO2
    assert all(C.UCDP_STATES[gw][1] == iso for gw, iso in GW_TO_ISO2.items())
    isos = [iso for _name, iso in C.UCDP_STATES.values() if iso]
    assert len(isos) == len(set(isos))


def test_the_acd_gives_the_last_year_with_secondary_parties_and_the_coded_location():
    conflicts, year = C.acd_conflicts(ACD, '26.1')
    assert year == 2025 and {c['id'] for c in conflicts} == {'13243', '259', '218'}
    iraq = next(c for c in conflicts if c['id'] == '259')
    assert iraq['type'] == 'interne internationalisé' and iraq['location_countries'] == ['IQ']
    assert [(p['country'], p['role']) for p in iraq['side_a']] == [('IQ', 'principale'), ('FR', 'secondaire'),
                                                                   ('GB', 'secondaire'), ('US', 'secondaire')]


def test_monthly_files_count_an_event_once_and_a_missing_death_is_not_zero():
    agg = C.candidate_conflicts(EVENTS, '26.0.9')
    assert set(agg) == {'16905', '13243', '119'}                       # violence unilatérale écartée
    assert agg['13243']['deaths'] == 1612 and agg['13243']['events'] == 3            # e3 corrigé, compté une fois
    assert agg['13243']['country_events'] == {'UA': 2, 'RU': 1}
    iran = agg['16905']
    assert iran['deaths'] == 120 and iran['deaths_missing'] == 1 and iran['unchecked'] == 1
    assert iran['months'] == ['2026-08', '2026-09'] and set(iran['countries']) == {'IR', 'AE'}


def test_external_war_is_a_majority_of_events_abroad_or_the_acd_location_never_a_guess():
    acd, _ = C.acd_conflicts(ACD, '26.1')
    wars = C.external_wars(C.merge(acd, C.candidate_conflicts(EVENTS, '26.0.9')))
    assert {(w['country'], w['conflict']) for w in wars} == {
        ('RU', '13243'), ('KP', '13243'), ('FR', '259'), ('GB', '259'), ('US', '259'), ('IL', '16905'),
        ('US', '16905')}
    ru = next(w for w in wars if w['country'] == 'RU')
    assert ru['share_outside'] == 0.667 and ru['basis'] == "événements de l'année" and ru['period'] == '2026-09'
    # Partie secondaire de l'ACD 2025 : jugée sur 2025, jamais sur les événements de 2026
    kp = next(w for w in wars if w['country'] == 'KP')
    assert kp['share_outside'] is None and kp['period'] == 2025 and kp['source'] == 'UCDP/PRIO Armed Conflict Dataset'
    # Ukraine (1 événement sur 3 en Russie), Iran (moitié exactement) : pas de majorité ; Inde et Pakistan, pays du lieu
    # d'un conflit interétatique sans événement de l'année : rien n'est établi
    assert not {w['country'] for w in wars} & {'UA', 'IR', 'IN', 'PK'}


def test_tabs_cross_a_threshold_are_capped_and_carry_alliances_without_belligerence():
    out = C.build(ACD, '26.1', EVENTS, '26.0.9', ROWS, now=NOW, cap=3)
    assert out['eligible'] == 4 and out['dropped'] == 1
    assert [c['id'] for c in out['conflicts']] == ['13243', '16905', '218']                 # par morts de l'année
    us = next(p for p in out['conflicts'][1]['side_b'] if p['country'] == 'US')
    assert {e['bloc'] for e in us['engagements']} == {'NATO', 'US-JP', 'US-PH', 'US-KR', 'ANZUS'}
    assert 'NATO' not in {p['country'] for c in out['conflicts'] for s in ('side_a', 'side_b') for p in c[s]}
    # RSII, éteinte : retirée de l'affichage par l'auteur (06/11/2026), gardée en référence
    russia = next(p for p in out['conflicts'][0]['side_a'] if p['country'] == 'RU')
    assert {e['bloc'] for e in russia['engagements']} == {'CSTO', 'RU-KP'}
    assert any(e['bloc'] == 'RSII' for e in B.ENGAGEMENTS)
    # Un conflit que l'UCDP n'a pas encore codé : pas d'onglet, mais il est dit
    assert out['provisional'] == [{'id': '119', 'name': 'XXX475', 'deaths': 2126, 'countries': ['NG']}]


def test_a_failing_source_says_so_and_invents_no_conflict():
    out = C.build([], None, EVENTS, '26.0.9', ROWS, now=NOW, acd_error='UCDP/PRIO Armed Conflict Dataset introuvable')
    assert out['sources']['acd'] == {'status': 'erreur', 'error': 'UCDP/PRIO Armed Conflict Dataset introuvable'}
    assert {c['id'] for c in out['conflicts']} == {'13243', '16905'}                       # l'année en cours seule
    empty = C.build([], None, [], None, ROWS, now=NOW, acd_error='x', candidate_error='y')
    assert empty['conflicts'] == [] and empty['external_wars'] == [] and empty['provisional'] == []


def test_the_cap_is_configurable(monkeypatch):
    monkeypatch.setenv('GAME_THEORY_MAX_CONFLICT_TABS', '18')
    assert C.max_tabs() == 18
    monkeypatch.setenv('GAME_THEORY_MAX_CONFLICT_TABS', 'beaucoup')
    assert C.max_tabs() == C.MAX_TABS == 15


class _Resp:
    def __init__(self, status, text=''):
        self.status_code, self.text = status, text


class _Session:
    """Doublure de l'UCDP : versions publiées 26.0.1 et 26.0.3 ; 26.0.2 manquante."""
    HEADER = 'id,conflict_new_id,type_of_violence,side_a,side_b,country_id,best,date_start,code_status\n'
    FILES = {'26_0_1': HEADER + 'j1,13243,1,a,b,369,4,2026-01-10,Clear\n',
             '26_0_3': HEADER + 'm1,13243,1,a,b,369,6,2026-03-03,Clear\n'}

    def __init__(self):
        self.urls = []

    def get(self, url, timeout=None, headers=None):
        self.urls.append(url)
        version = url.rsplit('_v', 1)[1][:-4]
        return _Resp(206 if headers else 200, self.FILES[version]) if version in self.FILES else _Resp(404)


def test_every_month_of_the_year_is_read_and_a_missing_month_is_said():
    events, version, missing = C.fetch_candidate(_Session(), NOW)
    assert version == '26.0.3' and missing == ['26.0.2'] and [e['id'] for e in events] == ['j1', 'm1']
