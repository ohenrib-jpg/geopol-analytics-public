"""
Territoires rattachés à leur État, et repères de souveraineté (décisions de l'auteur du 29/11/2026, addendum 122).

Constat : les territoires étaient comptés comme des pays (Groenland GL, Martinique MQ, Curaçao CW, Macao MO), ou situés
nulle part (« Nouvelle-Calédonie : nouvelles violences », Mayotte, Porto Rico, Gibraltar, Malouines : « Global »). Un
événement à Nouméa ne touchait pas la France ; à Nuuk, un pays « GL » qu'aucun marché ni aucun moteur ne suit.

Règles de l'auteur : souveraineté de droit (Groenland : Danemark) ; si elle est disputée, l'État qui administre de fait
(Malouines, Chagos, Sahara occidental) ; îles Cook et Niue : Nouvelle-Zélande ; un repère sépare le de jure du de facto,
sans changer le rattachement.

Tables réelles du système (omega_zones, registre mondial des lieux) : ces tests vérifient la lecture des titres, pas les
articles du serveur (commande de l'addendum 122).
"""

import pytest
from flask import Flask

from Flask.lib import omega_zones as z


def _where(title):
    loc = z.locate(title, '')
    return loc, z.countries_named(loc), z.zone_of(loc)


@pytest.mark.parametrize('title, label, countries', [
    ('Émeutes à Nouméa : couvre-feu prolongé', 'Nouvelle-Calédonie', ['FR']),
    ('Nouvelle-Calédonie : nouvelles violences', 'Nouvelle-Calédonie', ['FR']),
    ('Incendies en Guyane : Cayenne touchée', 'Guyane', ['FR']),
    ('Mayotte : violences à Mamoudzou', 'Mayotte', ['FR']),
    ('Polynésie française : élections territoriales', 'Polynésie française', ['FR']),
    ('Protests in Nuuk against US presence', 'Groenland', ['DK']),
    ('Hurricane hits Puerto Rico', 'Porto Rico', ['US']),
    ('American Samoa storm', 'Samoa américaines', ['US']),
    ('Willemstad, Curaçao: unrest', 'Curaçao', ['NL']),
    ('Macau casinos hit by crackdown', 'Macao', ['CN']),
    ('Gibraltar border talks', 'Gibraltar', ['GB']),
    ('Falkland Islands patrol', 'Malouines', ['GB']),
    ('Chagos handover stalls', 'Chagos', ['GB']),
    ('Clashes reported in Western Sahara', 'Sahara occidental', ['MA']),
    ('Cook Islands sign deal with China', 'Îles Cook', ['NZ']),
])
def test_a_territory_counts_for_its_state(title, label, countries):
    loc, named, zone = _where(title)
    assert (loc, named) == (label, countries)
    assert zone == countries[0]


def test_hong_kong_stays_with_china():                     # décision du 11/11/2026, addendum 103
    assert _where('Protests in Hong Kong')[1:] == (['CN'], 'CN')


@pytest.mark.parametrize('title, countries', [
    ('La réunion des ministres européens à Bruxelles', ['BE']),     # « la réunion » n'est pas La Réunion
    ('Storms in South Georgia leave thousands without power', []),   # l'État américain, pas l'île
    ('Tanker seized in the Strait of Gibraltar', []),                # un détroit n'est pas le territoire
])
def test_a_common_word_or_a_strait_is_not_a_territory(title, countries):
    assert _where(title)[1] == countries


def test_the_marker_separates_de_jure_from_de_facto_without_changing_the_country():
    greenland = z.sovereignty_of('Groenland')
    assert (greenland['de_jure'], greenland['de_facto'], greenland['attached_to']) == (['DK'], ['DK', 'US'], ['DK'])
    falklands = z.sovereignty_of('Malouines')
    assert (falklands['de_jure'], falklands['de_facto'], falklands['claimants'], falklands['attached_to']) == (
        None, ['GB'], ['AR'], ['GB'])
    assert falklands['claimant_names'] == ['Argentine'] and falklands['as_of'] == '2026-11-29'
    crimea = z.sovereignty_of('Crimea')                    # lieu de théâtre : rattachement inchangé (24/11/2026)
    assert (crimea['de_jure'], crimea['de_facto'], crimea['attached_to']) == (['UA'], ['RU'], ['UA'])
    assert z.sovereignty_of('Crimée')['de_facto'] == ['RU']
    assert z.sovereignty_of('Nouvelle-Calédonie') is None and z.sovereignty_of('France') is None
    assert z.sovereignty_of('Global') is None and z.sovereignty_of('') is None


def test_the_events_api_carries_the_marker(monkeypatch):
    from Flask.oracle import oracle_db
    from Flask.oracle.routes import oracle_bp
    monkeypatch.setattr(oracle_db, 'get_active_events', lambda limit=20: [
        {'type': 'social_unrest', 'location': 'Groenland'}, {'type': 'election', 'location': 'France'}])
    monkeypatch.setattr(oracle_db, 'get_events_summary', lambda: {
        'total_active': 2, 'top_events': [{'type': 'conflict_escalation', 'location': 'Crimea'}]})
    app = Flask(__name__)
    app.register_blueprint(oracle_bp)
    data = app.test_client().get('/oracle/events').get_json()
    greenland, france = data['events']
    assert greenland['sovereignty']['de_jure'] == ['DK'] and greenland['sovereignty']['de_facto_names'] == [
        'Danemark', 'États-Unis']
    assert france['sovereignty'] is None
    assert data['summary']['top_events'][0]['sovereignty']['de_facto'] == ['RU']


# ── Registre mondial : villes des territoires admis le 29/11/2026 (tools/build_world_places.py, ADMITTED_2026_11_29) ──

@pytest.mark.parametrize('title, label, countries', [
    ('Violences à Mamoudzou, le préfet renforce les effectifs', 'Mayotte', ['FR']),
    ('Polisario attack near Laayoune', 'Sahara occidental', ['MA']),
    ('Explosion at Saint Helier harbour', 'Jersey', ['GB']),
    ('Storm hits Charlotte Amalie', 'Îles Vierges des États-Unis', ['US']),
    ('Protests in San Juan, Puerto Rico', 'Porto Rico', ['US']),
    ('Saint-Denis de La Réunion : émeutes', 'La Réunion', ['FR']),
])
def test_a_town_of_a_territory_counts_for_its_state(title, label, countries):
    loc, named, _zone = _where(title)
    assert (loc, named) == (label, countries)


@pytest.mark.parametrize('title, countries', [
    ('Émeutes à La Réunion après la hausse des prix', ['FR']),
    ('Le cyclone frappe la Réunion', ['FR']),
    ('La réunion des ministres a duré deux heures', []),       # « réunion » sans majuscule : pas l'île
])
def test_la_reunion_needs_its_capital(title, countries):
    assert _where(title)[1] == countries


@pytest.mark.parametrize('title, label, countries', [
    # Une division sans population d'un territoire (commune de Mayotte, île des Mariannes, village de Guam) effaçait
    # l'homonyme : ces divisions n'entrent pas au registre (mesure du 29/11/2026)
    ('Houthi missile hits Saada', 'Yemen', ['YE']),
    ('US Navy at Rota, Spain', 'Espagne', ['ES']),
    ('Fire in Asan, South Korea', 'Corée du Sud', ['KR']),
    # Le nom d'un lieu de territoire ne l'emporte pas seul sur un lieu d'un autre pays (La Marsa de Tunisie)
    ('Clashes in El Marsa near Tunis', 'Tunisie', ['TN']),
    # Des homonymes du même État le désignent, le lieu restant indécis (Seine-Saint-Denis ou La Réunion)
    ('Saint-Denis : le Stade de France évacué', 'France', ['FR']),
])
def test_the_towns_of_the_territories_do_not_take_another_place(title, label, countries):
    loc, named, _zone = _where(title)
    assert (loc, named) == (label, countries)
