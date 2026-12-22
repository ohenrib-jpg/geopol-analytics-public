"""
Posture navale (S3b-bis, 15 octobre 2026) : la présence d'un porte-avions américain et le renforcement naval sont
attestés par la presse (2 articles sur 7 jours, seuil validé) et corroborés par la persistance radio du SDR dans la zone
(3 jours d'activité militaire, marine ou aviation sur 7, seuil validé). Le SDR seul ne prouve rien.
Le fret de la mer Rouge vient de l'indice maison de tension du fret conteneurs.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.lib import sea_zones
from Flask.lib.data_catalog import store_reader
from Flask.modules.economic import rss_logistics_bridge as rb
from Flask.modules.game_theory.data_bridge import GameDataBridge
from Flask.modules.game_theory.projector import StrategicProjector
from Flask.modules.game_theory.scenarios.ormuz import OrmuzScenario

TODAY = datetime.now(timezone.utc).date()


def anomaly(lat, lon, category='military', conf=400):
    return {'category': category, 'triangulation': {'lat': lat, 'lon': lon, 'confidence_km': conf}}


def sdr_memory(zone, days, category='military'):
    return {zone: {(TODAY - timedelta(days=d)).isoformat(): {category: 2} for d in range(days)}}


def press(**themes):
    signals = {t: {'articles': 0, 'recent': 0, 'score': 0.0} for t in rb.EVENT_MARKERS}
    for t, n in themes.items():
        signals[t] = {'articles': n, 'recent': n, 'score': 30.0 * n}
    return {'article_count': 900, 'passage_scores': {}, 'event_signals': signals}


def bridge(store):
    return GameDataBridge(reader=store_reader(store))


def summarize(store, sid):
    projector = StrategicProjector()
    projector.data_bridge = bridge(store)
    projector.analyze(sid)
    return projector.get_summary(sid)


# ── Mémoire radio par zone ────────────────────────────────────────────────────────────────────────────────────────

def test_only_precise_military_marine_or_aviation_anomalies_count_in_a_zone():
    day = date(2026, 10, 15)
    mem = sea_zones.update_activity(None, [
        anomaly(26.5, 56.3),                                   # Ormuz
        anomaly(13.0, 48.0, 'marine'),                         # golfe d'Aden : mer Rouge et Golfe se recouvrent
        anomaly(24.0, 120.0, 'aviation'),                      # détroit de Taïwan
        anomaly(26.5, 56.3, 'broadcast'),                      # radiodiffusion : ignorée
        anomaly(26.5, 56.3, conf=3000),                        # triangulation trop imprécise
        {'category': 'military', 'triangulation': None},
    ], day)
    assert mem['gulf'][day.isoformat()] == {'military': 1, 'marine': 1}
    assert mem['red_sea'][day.isoformat()] == {'marine': 1}
    assert mem['west_pacific'][day.isoformat()] == {'aviation': 1}
    old = {'gulf': {(day - timedelta(days=20)).isoformat(): {'military': 4}}}
    assert sea_zones.update_activity(old, [], day) == {'gulf': {}}           # 14 jours gardés


def test_press_attests_and_sdr_only_corroborates():
    mem = sdr_memory('gulf', 4)
    assert sea_zones.naval_reading({'articles': 3}, mem, 'gulf', TODAY) == {
        'attested': True, 'press_articles': 3, 'sdr_days': 4, 'corroborated': True}
    assert sea_zones.naval_reading({'articles': 1}, mem, 'gulf', TODAY)['attested'] is False
    lone_sdr = sea_zones.naval_reading(None, mem, 'gulf', TODAY)
    assert lone_sdr['attested'] is None and lone_sdr['corroborated'] is False      # le SDR seul ne prouve rien
    assert sea_zones.naval_reading({'articles': 2}, sdr_memory('gulf', 2), 'gulf', TODAY)['corroborated'] is False


def test_the_press_detector_separates_us_carriers_from_other_warships():
    assert rb.match_event_themes('the uss gerald r. ford carrier strike group sails into the red sea', 'en') == [
        'carrier_red_sea', 'navy_red_sea']
    assert rb.match_event_themes('irgc navy fast attack craft swarm a tanker in the strait of hormuz', 'en') == [
        'navy_gulf']
    assert rb.match_event_themes('美国航母进入南海', 'zh') == ['carrier_west_pacific', 'navy_west_pacific']


# ── Effet sur les scénarios ───────────────────────────────────────────────────────────────────────────────────────

def test_an_attested_us_carrier_in_the_gulf_feeds_the_ormuz_modifier():
    store = {'lsi:rss:signals': press(carrier_gulf=3, navy_gulf=4), sea_zones.KEY_ACTIVITY: sdr_memory('gulf', 4)}
    data = bridge(store).collect_ormuz_data()
    assert data['carrier_present'] is True and data['naval_buildup'] is True and data['naval_corroborated'] is True
    assert data['_inputs']['carrier_present']['status'] == 'measured' and data['sdr_activity_days'] == 4
    scenario = OrmuzScenario()
    with_carrier, _ = scenario.build_payoff_matrix(data)
    without, _ = scenario.build_payoff_matrix(dict(data, carrier_present=False))
    assert with_carrier[3, 3] < without[3, 3]                    # fermeture totale contre frappe : plus coûteuse
    quiet = bridge({'lsi:rss:signals': press()}).collect_ormuz_data()
    assert quiet['carrier_present'] is False and quiet['naval_buildup'] is False


def test_a_naval_build_up_raises_escalation_and_sdr_corroboration_strengthens_it():
    base = {'lsi:rss:signals': press(navy_gulf=3)}
    calm = summarize({'lsi:rss:signals': press()}, 'ormuz')
    alone = summarize(base, 'ormuz')
    corroborated = summarize(dict(base, **{sea_zones.KEY_ACTIVITY: sdr_memory('gulf', 5)}), 'ormuz')
    assert calm['escalation_belief'] < alone['escalation_belief'] < corroborated['escalation_belief']
    assert 'naval_posture' not in alone['missing_sources']


def test_taiwan_reads_the_pacific_carrier_and_red_sea_reads_the_freight_index():
    taiwan = bridge({'lsi:rss:signals': press(carrier_west_pacific=2)}).collect_taiwan_data()
    assert taiwan['us_carrier_pacific'] is True
    store = {'logistics:freight_tension:latest': {'z': 2.6, 'level': 'crise', 'coverage': 1.0,
                                                  'zones': {'red_sea': {'disruption_hint': True}}}}
    red = bridge(store).collect_red_sea_data()
    assert red['freight_tension_z'] == 2.6 and red['freight_coverage'] == 1.0 and red['zone_disruption_hint'] is True
    tense = summarize(store, 'red_sea')
    calm = summarize({'logistics:freight_tension:latest': {'z': 0.1, 'coverage': 1.0}}, 'red_sea')
    assert tense['escalation_belief'] > calm['escalation_belief']
    assert 'shipping_rates' not in tense['missing_sources'] and 'shipping_rates' in summarize({}, 'red_sea')[
        'missing_sources']


def test_a_freight_index_built_on_little_data_weighs_less():
    def belief(coverage):
        return summarize({'logistics:freight_tension:latest': {'z': 2.6, 'coverage': coverage}}, 'red_sea')[
            'escalation_belief']
    assert belief(0.35) < belief(1.0)


def test_the_sdr_memory_key_is_the_one_the_scan_writes():
    import inspect
    pytest.importorskip('celery')
    from Flask.tasks import sdr_tasks
    assert f"'{sea_zones.KEY_ACTIVITY}'" in inspect.getsource(sdr_tasks)
    assert sea_zones.PRESS_MIN_ARTICLES == 2 and sea_zones.SDR_PERSISTENCE_DAYS == 3


@pytest.mark.parametrize('zone', sorted(sea_zones.ZONES))
def test_every_sea_zone_has_its_press_themes_and_ports(zone):
    from Flask.modules.economic import freight_tension as ft
    assert {f'carrier_{zone}', f'navy_{zone}'} <= set(rb.EVENT_MARKERS)
    assert zone in ft.ZONE_PORTS
