"""
O2 — le câblage du graphe OMEGA (audit OMEGA du 22/10/2026, plan révisé validé par l'auteur ; décisions du soir :
lien par l'acteur réel, zones géographiques, demi-vie de 7 jours avec sursaut, quotas d'entrée).

Constats sur le serveur et l'export réel du 22/10/2026 : 13 des 15 événements retenus étaient des anomalies radio ;
Gaza et Israël faisaient deux sources pour une guerre ; tout conflit rejoignait le LSI et le LSI tous les flux (lien
d'association, sans sens) ; une même source pesait autant de fois qu'elle avait de chemins vers un actif. Les tests de
comportement échouent sur l'ancien code (les fonctions nouvelles n'y existent pas ; les autres sont marqués « avant »).
Graphes et événements sont des doublures : ils prouvent la logique, pas les données du serveur (commande dans la PR).
"""

from Flask.lib import omega_directions as od
from Flask.lib import omega_graph as og
from Flask.lib import omega_zones as oz
from Flask.lib.omega_knowledge import PRODUCERS
from Flask.modules.economic.logistics_stress_index import TRADE_CORRIDORS


# ── Zones ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_zones_follow_the_place_not_a_shared_word():
    assert oz.zone_of('Gaza') == oz.zone_of('Israël') == 'ISRAEL_PALESTINE'
    assert oz.zone_of('Mer de Chine') == 'TAIWAN_STRAIT' and oz.zone_of('Chine') == 'CN'
    assert oz.zone_of('Global') == oz.GLOBAL and oz.countries_of(oz.GLOBAL) == []
    assert oz.zone_of('Atlantique Nord') is None                       # inconnu : pas de zone devinée


def test_only_the_actor_zone_reaches_a_strait():
    # Décision de l'auteur : Gaza ne touche pas Suez directement ; le Yémen (Houthis) borde la route de Suez
    assert oz.chokepoints_of(oz.zone_of('Gaza')) == []
    assert oz.chokepoints_of(oz.zone_of('Houthis')) == ['Suez']
    assert oz.chokepoints_of(oz.zone_of('Iran')) == ['Hormuz']


def test_one_story_is_one_source():
    events = [{'id': 7023, 'type': 'conflict_escalation', 'location': 'Gaza', 'label': 'Conflit à Gaza', 'e': 0.9},
              {'id': 7024, 'type': 'conflict_escalation', 'location': 'Israel', 'label': 'Conflit en Israël', 'e': 0.9},
              {'id': 7139, 'type': 'conflict_escalation', 'location': 'Ukraine', 'label': 'Ukraine', 'e': 0.85}]
    merged = oz.merge_events(events, 'e')
    assert len(merged) == 2                                            # avant : trois sources
    head = next(m for m in merged if m['zone'] == 'ISRAEL_PALESTINE')
    assert [m['id'] for m in head['merged']] == [7024]


# ── Entrée et fraîcheur des événements ───────────────────────────────────────────────────────────────────────────────

def test_an_old_war_fades_unless_its_signals_surge():
    fresh, _ = og.event_evidence(0.9, 0.0)
    old, basis = og.event_evidence(0.9, 21.0, signals_24h=0, signals_prev_7d=7)
    assert fresh == 0.9 and old == 0.113 and basis == 'decroissance'       # avant : 0,9 pendant 30 jours
    surge, basis = og.event_evidence(0.9, 21.0, signals_24h=10, signals_prev_7d=7)
    assert surge == 0.9 and basis == 'sursaut'                           # escalade soudaine d'une histoire ancienne
    assert og.event_evidence(None, 3.0) == (None, 'absent')


def test_radio_anomalies_cannot_crowd_out_the_wars():
    radio = [{'id': i, 'type': 'radio_surge_military', 'location': 'Europe', 'persistence_score': 0.8}
             for i in range(13)]
    wars = [{'id': 100, 'type': 'conflict_escalation', 'location': 'Gaza', 'confidence': 0.9, 'age_days': 9},
            {'id': 101, 'type': 'conflict_escalation', 'location': 'Israel', 'confidence': 0.9, 'age_days': 9},
            {'id': 102, 'type': 'conflict_escalation', 'location': 'Yémen', 'confidence': 0.8, 'age_days': 1}]
    kept = og.select_events(radio + wars)
    geo = [e for e in kept if not og._is_sensor_event(e['type'])]
    assert len(geo) == 2 and geo[0]['id'] == 102                       # le plus frais d'abord ; Gaza et Israël fusionnés
    assert sum(og._is_sensor_event(e['type']) for e in kept) == og.MAX_SENSOR_EVENTS


# ── Corridors : des chemins signés ───────────────────────────────────────────────────────────────────────────────────

def _flux(material, value=0.9):
    return {'id': f'flux_{material}_AMERICAS', 'type': 'logistics', 'label': f'{material} (AMERICAS · ASIAPAC · EU27)',
            'value': value, 'delta': 0.9, 'location': 'AMERICAS', 'regions': ['AMERICAS', 'ASIAPAC', 'EU27']}


def _event(nid, location, delta=0.8):
    return {'id': nid, 'type': 'event', 'label': nid, 'location': location, 'delta': delta, 'value': 0.6,
            '_etype': 'conflict_escalation', 'zone': oz.zone_of(location)}


def test_a_war_reaches_a_corridor_only_through_a_strait_it_borders():
    nodes = [_event('evt_ye', 'Yémen'), _event('evt_gaza', 'Gaza'), _flux('GALLIUM')]
    new_nodes, links = og.corridor_wiring(nodes, TRADE_CORRIDORS, PRODUCERS)
    hits = {(l['source'], l['target']) for l in links if l['type'] == 'corridor_disruption'}
    assert ('evt_ye', 'corridor_cn_eu') in hits                        # Yémen → route de Suez → Chine → Europe
    assert not any(src == 'evt_gaza' for src, _ in hits)
    # Addendum 83 : la route atteint l'approvisionnement de l'UE-27, part de la Chine (USGS, 0,8) × dépendance (97 %)
    supply = next(l for l in links if l['type'] == 'regional_supply' and l['source'] == 'corridor_cn_eu')
    assert supply['target'] == 'appro_EU27_flux_GALLIUM_AMERICAS' and supply['weight'] == 0.78
    corridor = next(n for n in new_nodes if n['id'] == 'corridor_cn_eu')
    assert corridor['value'] is None and corridor['stress'] is None    # sans LSI : stress non disponible, pas inventé


def test_the_corridor_path_carries_a_direction():
    nodes = [_event('evt_ye', 'Yémen'), _flux('GALLIUM'),
             {'id': 'sector_semiconductors', 'type': 'demand', 'label': 'Semiconductors', 'delta': 0}]
    new_nodes, links = og.corridor_wiring(nodes, TRADE_CORRIDORS, PRODUCERS)
    links.append({'source': 'flux_GALLIUM_AMERICAS', 'target': 'sector_semiconductors', 'type': 'feeds', 'weight': 0.9})
    acc = od.propagate({'nodes': nodes + new_nodes, 'links': links})
    # avant : lien d'association (LSI → flux), exposition sans pression signée
    assert acc['appro_EU27_flux_GALLIUM_AMERICAS']['pressure'] > 0
    assert acc['flux_GALLIUM_AMERICAS']['pressure'] > 0
    # Addendum 83 : la région s'intercale, le chemin vers le secteur dépasse MAX_HOPS ; l'action le lit directement
    out = od.compute_directions({'nodes': nodes + new_nodes, 'links': links},
                                {'X': {'class': 'stock', 'sector': 'semi', 'country_expo': ['DE']}},
                                regime={'signals': []}, refuge={})
    assert out['assets']['X']['intelligence']['direction'] == 'down'


def test_one_source_weighs_once_per_direction():
    contributions = [(-0.78, 'terbium', 3), (-0.58, 'gallium', 3), (-0.57, 'germanium', 3), (0.3, 'autre', 1)]
    kept, exposure = od.one_evidence_per_source(contributions, ['evt_ye', 'evt_ye', 'evt_ye', 'evt_ye'], 2.23)
    assert [c[1] for c in kept] == ['terbium', 'autre']               # avant : −1,93 pour une seule attaque
    assert round(exposure, 2) == 1.08


def test_an_event_in_a_theatre_reaches_assets_of_its_countries():
    graph = {'nodes': [_event('evt_gaza', 'Gaza', delta=0.9)] + _at_war('IL', 'PS'), 'links': []}
    out = od.compute_directions(graph, {'TA35': {'class': 'equity_index', 'country_expo': ['IL']}},
                                regime={'regime': 'EXPANSION', 'transitions': [], 'signals': []}, refuge={})
    # avant : « Gaza » ne nommait aucun pays, l'événement n'atteignait aucun actif
    assert out['assets']['TA35']['intelligence']['direction'] == 'down'


# ── Pas de valeur, pas de lien ───────────────────────────────────────────────────────────────────────────────────────

def test_a_missing_value_gives_no_weight():
    import math
    assert math.isnan(og._val({'id': 'x'})) and og._val({'value': 0.4}) == 0.4
    assert math.isnan(round(min(og._val({}) * 0.7, 0.8), 2))         # un plafond ne masque pas l'absence


# ── Conflit → demande de défense ─────────────────────────────────────────────────────────────────────────────────────

def test_an_active_war_lifts_defence_demand():
    nodes = [_event('evt_ua', 'Ukraine', delta=0.9), {'id': 'evt_x', 'type': 'event', 'label': 'Sanctions',
                                                     'location': 'Iran', 'delta': 0.8, '_etype': 'sanctions_pressure'}]
    new_nodes, links = og.conflict_demand_wiring(nodes)
    assert [l['source'] for l in links] == ['evt_ua']                  # les conflits seulement, pas les sanctions
    out = od.compute_directions({'nodes': nodes + new_nodes, 'links': links},
                                {'GD': {'class': 'stock', 'sector': 'defense'}},
                                regime={'regime': 'EXPANSION', 'transitions': [], 'signals': []}, refuge={})
    # avant : aucun lien conflit → défense ; une guerre ne donnait aucun sens aux valeurs de défense
    assert out['assets']['GD']['intelligence']['direction'] == 'up'


def test_spellings_of_the_oracle_merge_into_one_zone():
    # Relevé de l'Oracle du 22/10/2026 : les mêmes lieux en anglais et en français (« Sudan » 23, « Soudan » 9)
    for a, b in (('Sudan', 'Soudan'), ('Russia', 'Russie'), ('China', 'Chine'), ('Middle East', 'Moyen-Orient'),
                 ('RDC', 'Kivu'), ('North Korea', 'Corée')):
        assert oz.zone_of(a) == oz.zone_of(b) is not None, (a, b)
    assert oz.countries_of(oz.zone_of('Middle East')) == []           # une région entière ne touche aucun pays


# ── Correctif O2 (22/10/2026, soir) : un événement touche le pays qu'il nomme, pas tout son théâtre ─────────────────────
# Relevé du serveur après la bascule O2 : « Risque de conflit en Iran » orientait à la baisse l'indice saoudien (2222.SR)
# et les actifs exposés au Qatar ou au Koweït, parce que l'événement touchait tous les pays du théâtre du Golfe.

_REGIME = {'regime': 'EXPANSION', 'transitions': [], 'signals': []}
_MARKETS = {'TASI': {'class': 'equity_index', 'country_expo': ['SA']},
            'IRX': {'class': 'equity_index', 'country_expo': ['IR']},
            'CSI': {'class': 'equity_index', 'country_expo': ['CN']},
            'TWSE': {'class': 'equity_index', 'country_expo': ['TW']},
            'RTS': {'class': 'equity_index', 'country_expo': ['RU']},
            'TA35': {'class': 'equity_index', 'country_expo': ['IL']},
            'BLOM': {'class': 'stock', 'country_expo': ['LB']}}


def _at_war(*codes):
    """Points chauds en guerre mesurée : depuis le 12/11/2026 (addendum 108), une histoire de conflit n'atteint les actions
    d'un pays qu'en guerre mesurée. Ces tests portent sur la lecture des lieux, pas sur l'existence d'une guerre : tous les
    pays de leurs marchés sont mis en guerre (un point chaud n'atteint lui-même aucun marché d'actions)."""
    return [{'id': f'hotspot_{cc}', 'type': 'event', 'label': f'Point chaud {cc}', 'location': cc, 'value': 0.6,
             'delta': 0.0, 'layer': 'fond', '_etype': 'conflict_escalation', 'territory_war': True} for cc in codes]


def _directions(*events):
    graph = {'nodes': [_event(f'evt_{i}', loc, delta=0.9) for i, loc in enumerate(events)]
             + _at_war(*{cc for spec in _MARKETS.values() for cc in spec['country_expo']}), 'links': []}
    out = od.compute_directions(graph, _MARKETS, regime=_REGIME, refuge={})
    return {a: v['intelligence']['direction'] for a, v in out['assets'].items()}


def test_a_war_in_iran_does_not_move_its_gulf_neighbours():
    seen = _directions('Iran')
    assert seen['IRX'] == 'down'
    assert seen['TASI'] is None                                        # avant : l'Arabie touchée par une guerre en Iran


def test_a_strait_or_a_sea_names_no_country():
    seen = _directions('Hormuz', 'Mer de Chine')
    # avant : Hormuz touchait les huit pays du Golfe, la mer de Chine Taïwan ; leurs effets passent par les corridors
    assert seen['TASI'] is None and seen['IRX'] is None and seen['TWSE'] is None and seen['CSI'] is None


def test_a_country_whose_name_is_also_a_theatre_place_is_reached():
    """Décision de l'auteur du 28/10/2026 (« un problème critique pour l'évaluation du moteur ») : Israël, Liban et Syrie
    sont aussi des lieux de théâtre (Israël-Palestine, Levant), traités comme des régions sans pays ; un conflit situé en
    Israël n'atteignait pas les actifs exposés à Israël, alors qu'un conflit situé à Gaza les atteignait."""
    seen = _directions('Israël', 'Liban')
    assert seen['TA35'] == 'down' and seen['BLOM'] == 'down'                   # avant : None
    assert seen['IRX'] is None and seen['TASI'] is None                         # le théâtre ne s'étend pas aux voisins
    assert oz.countries_named('Syrie') == ['SY'] and oz.countries_named('Korea') == []   # la péninsule : deux pays


def test_a_location_naming_two_countries_reaches_both():
    seen = _directions('Ukraine / Russie')
    assert seen['RTS'] == 'down'                                       # avant : la Russie ignorée (seule l'Ukraine lue)
    assert oz.countries_named('Ukraine / Russie') == ['UA', 'RU']
    assert oz.countries_named('Global') == oz.countries_named('Sahel') == []


# ── Correctif O2 (22/10/2026, nuit) : la fraîcheur se mesure sur l'histoire, pas sur son dernier doublon ──────────────
# Relevé de l'Oracle du 22/10/2026 : le détecteur crée un nouvel événement par jour pour la même guerre (Ukraine : 89
# événements actifs depuis le 3 juillet). Mesurée sur le dernier, la guerre paraissait née d'hier (demi-vie sans effet)
# et son rythme passé nul (« sursaut » pour l'Ukraine, la Russie et l'Iran à la fois).

def _daily_story(location, days=21, per_day=10, last_24h=10):
    """Un événement par jour pour la même histoire, chacun portant les signaux de son jour (comme l'Oracle)."""
    events = []
    for d in range(days):
        age = d + 0.5
        events.append({'id': 9000 + d, 'type': 'conflict_escalation', 'location': location, 'confidence': 0.9,
                       'age_days': age, 'signals_24h': last_24h if d == 0 else 0,
                       'signals_prev_7d': per_day if 1 <= d <= 7 else 0})
    return events


def test_a_young_story_has_no_measurable_surge():
    # avant : rythme passé divisé par 7 jours qu'elle n'a pas vécus, donc nul ; le moindre signal faisait un sursaut
    assert og.event_evidence(0.9, 1.5, signals_24h=3, signals_prev_7d=0)[1] == 'decroissance'
    evidence, basis = og.event_evidence(0.9, 3.0, signals_24h=4, signals_prev_7d=8)   # 4 par jour, comme hier
    assert basis == 'decroissance' and evidence == round(0.9 * 2 ** (-3 / 7), 3)


def test_a_steady_war_fades_even_when_the_oracle_renews_it_daily():
    kept = og.select_events(_daily_story('Ukraine'))
    war = next(e for e in kept if e['zone'] == 'UKRAINE_WAR')
    # avant : 0,86, l'âge du doublon du jour (0,5 j) ; maintenant l'âge de l'histoire (20,5 j), rythme stable
    assert war['_evidence'] < 0.15 and war['_evidence_basis'] == 'decroissance'
    assert war['story_age_days'] == 20.5 and war['signals_prev_7d'] == 70


def test_a_real_escalation_of_an_old_war_keeps_its_weight():
    # garde : ce que le correctif ne doit pas perdre (passe aussi sur l'ancien code)
    kept = og.select_events(_daily_story('Iran', last_24h=40))
    war = next(e for e in kept if e['zone'] == 'GULF')
    assert war['_evidence'] == 0.9 and war['_evidence_basis'] == 'sursaut'   # 40 en 24 h contre 10 par jour


def test_the_whole_story_counts_not_only_the_events_received():
    # Le vivier de l'Oracle s'arrête à 30 jours ; l'histoire, elle, a commencé il y a 110 jours, sous deux graphies
    received = _daily_story('Russia', days=3)
    activity = [{'type': 'conflict_escalation', 'location': 'Russia', 'age_days': 110.0, 'signals_24h': 20,
                 'signals_prev_7d': 30},
                {'type': 'conflict_escalation', 'location': 'Russie', 'age_days': 95.0, 'signals_24h': 10,
                 'signals_prev_7d': 20}]
    war = og.select_events(received, activity)[0]
    assert war['_activity_scope'] == 'histoire' and war['story_age_days'] == 110.0
    assert war['signals_24h'] == 30 and war['signals_prev_7d'] == 50 and war['_evidence_basis'] == 'sursaut'
    assert og.select_events(received)[0]['_activity_scope'] == 'evenements_recus'   # à défaut, et il le dit


def test_oracle_ages_are_measured_in_the_clock_they_were_written_in(monkeypatch, tmp_path):
    # L'Oracle écrit l'heure locale du serveur (Paris) ; SQLite compare à l'UTC : 2 h d'âge en trop, et un signal
    # vieux de 25 h comptait encore dans les dernières 24 h
    import time
    from datetime import datetime, timedelta
    from Flask.oracle import oracle_db
    monkeypatch.setenv('TZ', 'Europe/Paris')
    time.tzset()
    try:
        monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
        monkeypatch.setattr(oracle_db, 'SIGNALS_COMPARABLE_SINCE', '2000-01-01T00:00:00')   # l'horloge seule
        oracle_db.init_db()
        eid, _ = oracle_db.upsert_event('conflict_escalation', 'Iran', 'Iran', 0.8, [], 'structurel')
        conn = oracle_db.get_connection()
        old = (datetime.now() - timedelta(hours=25)).isoformat()
        conn.execute("INSERT INTO event_signals (event_id, source_type, created_at) VALUES (?, 'rss', ?)", (eid, old))
        conn.commit()
        conn.close()
        evt = oracle_db.get_strategic_events(limit=5, max_age_days=30, min_persistence=0)[0]
        assert abs(evt['age_days']) < 0.01 and evt['signals_24h'] == 0  # avant : −0,08 et 1
        story = oracle_db.get_story_activity({'conflict_escalation'})[0]
        assert abs(story['age_days']) < 0.01                             # avant : −0,08 (deux heures dans le futur)
        assert story['signals_24h'] == 0 and story['signals_prev_7d'] == 1   # avant : compté dans les 24 h
    finally:
        monkeypatch.delenv('TZ')
        time.tzset()


# ── Correctif #122 bis (23/10/2026, soir) : une série de signaux ne se compare qu'à elle-même ─────────────────────────
# Relevé du serveur après le détecteur corrigé : Israël-Palestine, Russie, Chine, « Europe », « Global »… toutes en
# « sursaut » à pleine confiance. Les dernières 24 h comptent désormais tous les articles, une fois chacun ; les 7 jours
# précédents en comptaient au plus 5 par cycle. Ce n'était pas une escalade : un changement d'unité de mesure.

def test_a_change_of_counting_is_not_a_surge(monkeypatch, tmp_path):
    import time
    from datetime import datetime, timedelta
    from Flask.oracle import oracle_db
    monkeypatch.setenv('TZ', 'Europe/Paris')
    time.tzset()
    try:
        now = datetime.now()
        monkeypatch.setattr(oracle_db, 'DB_PATH', str(tmp_path / 'oracle.db'))
        monkeypatch.setattr(oracle_db, 'SIGNALS_COMPARABLE_SINCE', (now - timedelta(hours=12)).isoformat(),
                            raising=False)
        oracle_db.init_db()
        eid, _ = oracle_db.upsert_event('conflict_escalation', 'Russie', 'Guerre', 0.75, [], 'systemique')
        conn = oracle_db.get_connection()
        conn.execute('UPDATE events SET created_at = ? WHERE id = ?', ((now - timedelta(days=100)).isoformat(), eid))
        rows = [(eid, 'rss', f'old{i}', (now - timedelta(days=3)).isoformat()) for i in range(7)]     # ancienne série
        rows += [(eid, 'rss', f'new{i}', (now - timedelta(hours=2)).isoformat()) for i in range(60)]  # nouvelle série
        conn.executemany('INSERT INTO event_signals (event_id, source_type, reference_id, created_at) VALUES (?, ?, ?, ?)',
                         rows)
        conn.commit()
        conn.close()
        activity = oracle_db.get_story_activity({'conflict_escalation'})
        war = og.select_events([{'id': eid, 'type': 'conflict_escalation', 'location': 'Russie', 'confidence': 0.75,
                                 'age_days': 100.0}], activity)
        # avant : 60 contre un rythme de 1 par jour, « sursaut » à 0,75 ; la nouvelle série n'a pas encore un jour passé
        assert not war or war[0]['_evidence_basis'] == 'decroissance'
        assert activity[0].get('prev_window_days') == 0.0
    finally:
        monkeypatch.delenv('TZ')
        time.tzset()


def test_the_past_pace_counts_only_the_days_the_series_covers():
    # deux jours de série comparable : 20 signaux font un rythme de 10 par jour, pas de 20 / 7
    assert og.event_evidence(0.8, 100.0, signals_24h=10, signals_prev_7d=20, window_days=2.0)[1] == 'decroissance'
    assert og.event_evidence(0.8, 100.0, signals_24h=10, signals_prev_7d=20)[1] == 'sursaut'   # fenêtre de 7 jours
