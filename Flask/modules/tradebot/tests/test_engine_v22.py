"""
Moteur v2.2 (S2, « alter ego ») : OMEGA dans la conviction sans veto, ignorance et taille des positions, rythme de chaque
actif (momentum à son horizon, conviction lissée, candidats, stops et horizons en σ), arbitre.
"""

import math
from datetime import date, datetime, timedelta, timezone

import pytest

from Flask.modules.tradebot import arbiter_v2, engine_v2 as e, rhythm as R, v2_inputs
from Flask.modules.tradebot.risk_v2 import RISK_PER_TRADE, RiskManagerV2

NOW = datetime(2026, 10, 14, 12, tzinfo=timezone.utc)
GOLD = {'class': 'commodity_future'}


def _inputs(**over):
    base = {'ta': None, 'change_pct': None, 'news': None, 'z': {}, 'geo_z': None, 'scenarios': {}, 'icr_tension': None,
            'lsi_score': None, 'real_rate_10y': None, 'supply_hhi': None}
    base.update(over)
    return base


def _c(key, layer, value, weight=None):
    return {'key': key, 'layer': layer, 'value': value,
            'weight': weight if weight is not None else e.CONTRIBUTION_WEIGHTS[layer][key], 'label': key}


def _omega(value, status='directed'):
    return {'key': 'omega', 'layer': 'omega', 'value': value, 'weight': e.OMEGA_WEIGHT, 'label': 'OMEGA'}


TABLES = [_c('technical', 'tactical', 0.6), _c('risk_regime', 'strategic', 0.5), _c('real_rates', 'structural', 0.4)]


# ── OMEGA dans la conviction ──────────────────────────────────────────────────────────────────────────────────────────────

def test_an_omega_appreciation_becomes_an_engine_input():
    assert e.omega_value(['up', 1.4, 0.9, 'medium', 'pays']) == {
        'status': 'directed', 'value': 1.0, 'score': 1.4, 'coherence': 0.9, 'layer': 'medium', 'kind': 'pays'}
    assert e.omega_value(['down', -0.4, 0.7, 'fast'])['value'] == -0.4
    assert e.omega_value([None, 0.1, 0.3, 'slow']) == {'status': 'neutral', 'value': 0.0, 'score': 0.1,
                                                        'coherence': 0.3, 'layer': 'slow', 'kind': None}
    assert e.omega_value(None) == {'status': 'uncovered', 'value': None}


def test_omega_weighs_a_quarter_of_the_conviction():
    tables = e.conviction(TABLES)
    assert tables['omega'] is None and tables['degraded'] == ['omega'] and tables['omega_status'] == 'absent'
    with_omega = e.conviction(TABLES + [_omega(-1.0)], omega_status='directed')
    assert with_omega['tables'] == tables['conviction']
    assert with_omega['conviction'] == pytest.approx(0.75 * tables['conviction'] - 0.25, abs=1e-4)
    assert with_omega['degraded'] == [] and with_omega['omega'] == -1.0


def test_a_neutral_omega_is_a_reading_not_an_absence():
    neutral = e.conviction(TABLES + [_omega(0.0)], omega_status='neutral')
    assert neutral['conviction'] == pytest.approx(0.75 * neutral['tables'], abs=1e-4) and neutral['degraded'] == []


def test_omega_is_added_by_compute_contributions_only_when_counted():
    cs = e.compute_contributions('GOLD', GOLD, _inputs(omega=e.omega_value(['up', 0.8, 0.9, 'fast', 'orientation'])))
    om = next(c for c in cs if c['key'] == 'omega')
    assert om['layer'] == 'omega' and om['value'] == 0.8 and 'orientation' in om['detail']
    for status in e.OMEGA_DEGRADED:
        cs = e.compute_contributions('GOLD', GOLD, _inputs(omega={'status': status, 'value': None}))
        assert not any(c['key'] == 'omega' for c in cs)


def test_omega_never_vetoes_but_an_opposing_omega_is_a_conflict_for_the_llm():
    strong = [_c('technical', 'tactical', 0.9), _c('risk_regime', 'strategic', 0.8), _c('real_rates', 'structural', 0.8)]
    # Sans OMEGA : pari net, rien ne bloque (pas de veto de l'absence)
    alone = e.conviction(strong)
    assert e.decide(alone, strong)['action'] == 'BUY'
    # OMEGA neutre : la conviction baisse d'un quart mais le pari reste
    cs = strong + [_omega(0.0)]
    assert e.decide(e.conviction(cs, 'neutral'), cs)['action'] == 'BUY'
    # OMEGA s'oppose franchement : conflit soumis au LLM (pas un refus d'office)
    cs = strong + [_omega(-0.6)]
    d = e.decide(e.conviction(cs, 'directed'), cs)
    assert (d['action'], d['path'], d['stratum']) == ('WATCH', 'needs_llm', 'B')


def test_low_organisational_coherence_blocks_new_bets_only():
    conv = e.conviction(TABLES + [_omega(0.5)], 'directed')
    assert e.decide(conv, TABLES, coherence=0.8)['action'] == 'BUY'
    d = e.decide(conv, TABLES, coherence=0.1)
    assert (d['action'], d['reason']) == ('WATCH', 'low_coherence')
    # Une position ouverte se gère toujours (sortie sur retournement)
    assert e.decide(conv, TABLES, position_side=1, coherence=0.1)['reason'] == 'position_held'


def test_the_evidence_table_shows_omega_or_its_absence():
    cs = TABLES + [_omega(0.4)]
    conv = e.conviction(cs, 'directed')
    conv['raw'] = conv['conviction'] + 0.1
    text = e.evidence_table(cs, conv)
    assert 'OMEGA (25 %) : +0.40' in text and 'TABLES DU MOTEUR (75 % de la conviction)' in text and 'lissee' in text
    assert 'evaluation degradee' in e.evidence_table(TABLES, e.conviction(TABLES, 'stale'))


def test_the_arbiter_may_name_omega_as_the_supporting_reading():
    conv = {'conviction': 0.35, 'layers': {'tactical': -0.3, 'strategic': 0.1, 'structural': 0.1}, 'omega': 0.9}
    rec, why = arbiter_v2.validate({'action': 'BUY', 'confidence': 0.6, 'dominant_layer': 'omega',
                                    'rationale': 'OMEGA porte le sens'}, conv)
    assert why is None and rec['dominant_layer'] == 'omega'
    assert "25 %" in arbiter_v2.SYSTEM_PROMPT


# ── Ignorance (audit B-1) ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_ignorance_counts_missing_layers_scenario_ignorance_and_a_degraded_omega():
    full = TABLES + [_omega(0.2)]
    assert e.ignorance(e.conviction(full, 'directed'), full) == 0.0
    assert e.ignorance(e.conviction(TABLES), TABLES) == 0.25                       # OMEGA absent
    two = TABLES[:2] + [_omega(0.2)]                                                 # couche structurelle absente
    assert e.ignorance(e.conviction(two, 'directed'), two) == pytest.approx(0.75 * 0.30)
    gt = dict(_c('game_theory', 'strategic', 0.3), ignorance=0.6)
    cs = TABLES + [gt, _omega(0.2)]
    in_layer = e.CONTRIBUTION_WEIGHTS['strategic']['risk_regime'] + e.CONTRIBUTION_WEIGHTS['strategic']['game_theory']
    expected = 0.75 * 0.40 * (e.CONTRIBUTION_WEIGHTS['strategic']['game_theory'] / in_layer) * 0.6
    assert e.ignorance(e.conviction(cs, 'directed'), cs) == pytest.approx(expected, abs=1e-4)
    assert e.knowledge_scale(e.conviction(TABLES), TABLES) == 0.75


def test_the_game_theory_contribution_carries_its_scenario_ignorance():
    cs = e.compute_contributions('GOLD', GOLD, _inputs(scenarios={'taiwan': {'z': 2.0, 'ignorance': 0.5},
                                                                   'kashmir': {'z': 1.0, 'ignorance': 0.1}}))
    gt = next(c for c in cs if c['key'] == 'game_theory')
    assert gt['ignorance'] == pytest.approx((0.5 * 0.5 + 1.0 * 0.1) / 1.5, abs=1e-4)


# ── Rythme ────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _closes(n=30, start=date(2026, 9, 1), price=100.0):
    return [[(start + timedelta(days=i)).isoformat(), price] for i in range(n)]


def test_the_effective_horizon_follows_the_measured_rhythm():
    assert R.horizon_sessions(20, 'medium') == 20
    assert R.horizon_sessions(40, 'medium', steps=1) == 10          # accélérée : durée nominale de la couche
    assert R.horizon_sessions(2, 'fast', steps=1) == 2                # jamais plus long que h*
    assert R.horizon_sessions(None, 'slow') == 30 and R.horizon_sessions(None, None) == 10


def test_momentum_is_measured_over_the_own_horizon_or_switched_off():
    base = {'h_star': 10, 'momentum': True, 'sigma': 0.01, 'recent_closes': _closes()}
    m = R.momentum_input(base, 'medium', 0, 110.0, date(2026, 10, 2))
    assert m['h'] == 10 and m['ret'] == pytest.approx(math.log(1.1), abs=1e-6) and m['off'] is None
    cs = e.compute_contributions('GOLD', GOLD, _inputs(rhythm=m, change_pct=-3.0))
    mom = next(c for c in cs if c['key'] == 'momentum')
    assert mom['value'] == 1.0 and 'horizon propre' in mom['label']               # le jour (-3 %) ne compte plus
    assert R.momentum_input(dict(base, momentum=False, h_star=None), 'slow', 0, 110.0, date(2026, 10, 2))['off']
    assert R.momentum_input(base, 'medium', 0, 110.0, date(2026, 10, 30))['off'] == 'archive périmée'
    assert R.momentum_input(base, 'medium', 0, 300.0, date(2026, 10, 2))['off'].startswith('cours incoh')
    # Pas de persistance : pas de momentum du tout ; pas de base : momentum du jour (v2.1, dégradé)
    off = R.momentum_input(dict(base, momentum=False, h_star=None), 'slow', 0, 110.0, date(2026, 10, 2))
    assert not any(c['key'] == 'momentum' for c in e.compute_contributions('GOLD', GOLD, _inputs(rhythm=off, change_pct=2)))
    assert any(c['key'] == 'momentum' for c in e.compute_contributions('GOLD', GOLD, _inputs(rhythm=None, change_pct=2)))


def test_the_conviction_is_smoothed_at_the_pace_of_the_asset():
    hl = R.half_life_hours(10)                     # 10 séances = 14 jours ; demi-vie 3,5 jours
    assert hl == pytest.approx(0.25 * 14 * 24)
    first = R.smooth(None, 0.6, NOW, hl)
    assert first['value'] == 0.6
    later = R.smooth(first, 0.0, NOW + timedelta(hours=hl), hl)
    assert later['value'] == pytest.approx(0.3, abs=1e-4) and later['raw'] == 0.0
    # Un scan de bruit à 30 minutes d'écart déplace à peine la conviction lissée
    blip = R.smooth(first, -0.6, NOW + timedelta(minutes=30), hl)
    assert blip['value'] > 0.59
    # Après une longue interruption, la moyenne repart de la lecture du moment
    assert R.smooth(first, -0.2, NOW + timedelta(hours=4 * hl), hl)['value'] == -0.2


def test_candidates_are_chosen_at_the_pace_of_each_asset():
    act = e.V2_THRESHOLDS['act']
    entries = {'GOLD': {'conviction': 0.5, 'sessions': 10}, 'WTI': {'conviction': -0.4, 'sessions': 3},
               'TSM': {'conviction': 0.2, 'sessions': 10}, 'HELD': {'conviction': 0.9, 'sessions': 10},
               'NVDA': {'conviction': 0.45, 'sessions': 20, 'new_acceleration': True},
               'SOXX': {'conviction': 0.6, 'sessions': 20}}
    recent = (NOW - timedelta(hours=6)).isoformat()
    last = {'WTI': {'at': recent, 'conv': -0.4},                     # vu il y a 6 h, horizon 3 séances : pas encore
            'NVDA': {'at': recent, 'conv': 0.45},                    # accélération qui vient de s'activer
            'SOXX': {'at': recent, 'conv': act / 2}}                 # franchit le seuil depuis le dernier examen
    picked = R.select_candidates(entries, last, held=['HELD'], now=NOW)
    assert picked == [('SOXX', 'franchissement'), ('GOLD', 'nouveau'), ('NVDA', 'acceleration')]
    # Trois jours plus tard, le réexamen de WTI est dû (mi-horizon : 1,5 séance = 2,1 jours)
    assert R.candidate_reason(entries['WTI'], last['WTI'], NOW + timedelta(days=3)) == 'rythme'
    assert R.select_candidates(entries, {}, ['HELD'], NOW, max_n=2) == [('SOXX', 'nouveau'), ('GOLD', 'nouveau')]


def test_stops_and_horizons_follow_sigma_and_the_horizon():
    p = R.stop_and_horizon(0.01, 16)
    assert p == {'stop_pct': 0.08, 'horizon_days': 23}               # 2·1 %·√16 ; 16 séances ≈ 22,4 jours
    assert R.stop_and_horizon(0.001, 1)['stop_pct'] == R.STOP_MIN and R.stop_and_horizon(0.2, 60)['stop_pct'] == R.STOP_MAX
    assert R.stop_and_horizon(0.03, 5, crypto=True)['horizon_days'] == 5
    assert R.stop_and_horizon(None, 10) is None


class _PM:
    def get_state(self):
        return {'cash': 100_000.0, 'total_value': 100_000.0}

    def get_open_positions(self):
        return []


def test_the_size_follows_the_rhythm_and_shrinks_with_ignorance():
    rm = RiskManagerV2(_PM())
    paced = rm.size(100.0, 'medium', 1.0, rhythm={'sigma': 0.02, 'sessions': 4}, knowledge=1.0)
    assert paced['paced'] and paced['stop_pct'] == pytest.approx(8.0) and paced['horizon_days'] == 6
    assert paced['value'] == pytest.approx(100_000 * RISK_PER_TRADE / 0.08)
    half = rm.size(100.0, 'medium', 1.0, rhythm={'sigma': 0.02, 'sessions': 4}, knowledge=0.5)
    assert half['value'] == pytest.approx(paced['value'] / 2) and half['knowledge'] == 0.5
    legacy = rm.size(100.0, 'medium', 1.0)                           # sans base d'inertie : règles de la couche
    assert not legacy['paced'] and legacy['stop_pct'] == pytest.approx(5.0) and legacy['horizon_days'] == 7


def test_the_base_horizon_of_a_paced_position_rules_its_extension():
    rm = RiskManagerV2(_PM())
    trade = {'action': 'BUY', 'entry_price': 100.0, 'risk_per_unit': 8.0, 'stop_price': 92.0, 'layer': 'medium',
             'horizon_days': 6, 'horizon_base_days': 6, 'opened_at': datetime.now(timezone.utc) - timedelta(days=7)}
    assert rm.review(trade, 101.0, 0.4) == {'horizon_days': 12}
    assert rm.review(dict(trade, horizon_days=12, opened_at=datetime.now(timezone.utc) - timedelta(days=13)),
                     101.0, 0.4) == {'close': 'horizon_expiry'}


# ── Lecture OMEGA au scan ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_omega_publication_is_absent_stale_or_fresh():
    assert v2_inputs.omega_status(None, NOW) == 'absent'
    fresh = {'computed_at': (NOW - timedelta(minutes=20)).replace(tzinfo=None).isoformat(), 'assets': {}}
    assert v2_inputs.omega_status(fresh, NOW) == 'ok'
    old = {'computed_at': (NOW - timedelta(hours=2)).replace(tzinfo=None).isoformat(), 'assets': {}}
    assert v2_inputs.omega_status(old, NOW) == 'stale'
    reading = dict(fresh, assets={'GOLD': ['up', 0.7, 0.9, 'fast', 'orientation']})
    assert v2_inputs.omega_input(reading, 'ok', 'GOLD')['value'] == 0.7
    assert v2_inputs.omega_input(reading, 'ok', 'WTI')['status'] == 'uncovered'
    assert v2_inputs.omega_input(reading, 'stale', 'GOLD') == {'status': 'stale', 'value': None}


def test_the_engine_version_is_v25():
    # v2.3 : audit du 21/10/2026 (décisions A1 et B1) ; v2.4 : facteur de précision de l'Oracle commun au v1 (01/11/2026) ;
    # v2.5 : niveaux structurels hors de la conviction (03/11/2026, addendum 72)
    assert e.ENGINE_V2_VERSION == 'v2.5'


# ── Décision v2.2 de bout en bout (tâche du carnet fantôme) ───────────────────────────────────────────────────────────

class _Redis:
    def __init__(self):
        self.kv, self.hashes = {}, {}

    def get(self, key):
        return self.kv.get(key)

    def hset(self, key, field, value):
        self.hashes.setdefault(key, {})[field] = value

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))

    def expire(self, *a):
        return True


def test_a_v22_decision_opens_a_paced_position_sized_by_knowledge_and_records_the_review(monkeypatch):
    import json
    pytest.importorskip('celery')
    from Flask.modules.tradebot.tests.test_costs import FakeDB
    from Flask.tasks import tradebot_tasks, tradebot_v2_tasks

    class DB(FakeDB):
        audits = []

        def execute_update(self, sql, params=()):
            if ' '.join(sql.split()).startswith('INSERT INTO tradebot_audit_log'):
                self.audits.append(params)
                return
            return super().execute_update(sql, params)

    strong = TABLES + [_omega(0.8)]
    conv = e.conviction(strong, 'directed')
    conv.update(raw=conv['conviction'], half_life_h=84.0)
    rc = _Redis()
    rc.kv[v2_inputs.V2_EVAL_KEY.format('GOLD')] = json.dumps({
        'contributions': strong, 'conviction': conv, 'layer': 'medium', 'coherence': 0.9, 'ignorance': 0.0,
        'rhythm': {'h': 16, 'sigma': 0.01, 'ret': 0.05, 'sessions': 16, 'crypto': False, 'off': None}})
    recorded = {}
    monkeypatch.setattr(tradebot_tasks, '_get_price_quote', lambda aid, rc: {'price': 100.0, 'age_s': 0, 'source': 'live'})
    monkeypatch.setattr(tradebot_tasks, '_insert_returning_id', lambda db, sql, params: recorded.setdefault('params', params) and 1)
    db = DB()
    # Mercredi 15 h UTC : séance du CME en cours (exécution immédiate, market_hours.py)
    out = tradebot_v2_tasks.decide_and_record(db, rc, 'GOLD', {'tension': 40.0, 'v2_candidate': 'nouveau'}, 'v2',
                                              now=datetime(2026, 10, 14, 15, tzinfo=timezone.utc))
    assert out['action'] == 'BUY' and out['executed'] == 'opened'
    trade = db.trades[0]
    # Stop à 2·1 %·√16 = 8 %, horizon 16 séances ≈ 23 jours, conservé comme horizon de base
    assert trade['stop_price'] == pytest.approx(92.0) and trade['horizon_days'] == 23 and trade['horizon_base_days'] == 23
    assert trade['engine_version'] == e.ENGINE_V2_VERSION == 'v2.5'
    evidence = json.loads(recorded['params'][-1])
    assert evidence['omega'] == 0.8 and evidence['omega_status'] == 'directed' and evidence['candidate'] == 'nouveau'
    assert evidence['coherence'] == 0.9 and evidence['ignorance'] == 0.0
    review = json.loads(rc.hashes[v2_inputs.LAST_REVIEW_KEY]['GOLD'])
    assert review['action'] == 'BUY' and review['conv'] == conv['conviction']


def test_the_scan_dispatches_the_v2_candidates_not_the_v1_triggers():
    pytest.importorskip('celery')
    from Flask.tasks import tradebot_tasks
    rc = _Redis()
    result = {'assets': {'GOLD': {'v2': {'conviction': 0.5, 'sessions': 10}},
                         'WTI': {'v2': {'conviction': 0.1, 'sessions': 3}},
                         'TSM': {'v2': {'conviction': -0.7, 'sessions': 20}},
                         'BTC': {'tension': 80.0}}}
    assert tradebot_tasks.v2_candidates(rc, result, held=['TSM']) == [('GOLD', 'nouveau')]
