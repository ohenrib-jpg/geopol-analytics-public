"""
Moteur v2.5 : niveaux structurels hors de la conviction (décision de l'auteur du 03/11/2026, option (b) ; audit,
addendum 72).

Rejeu de la période du v2.3 : le taux réel TIPS 10 ans (2,63 %), lu contre un « neutre » fixe de 1,25 %, donnait −1 à
l'or à chaque scan pendant dix jours (96 % des lectures du taux réel négatives), −0,5 aux cryptos, +0,5 au dollar ; ICR
et LSI contre 50, HHI contre 0,25, de même. Ces neutres ne sont pas des mesures (règle 3) ; les lectures sont publiées à
titre d'observation, en attendant leur retour en écart à leur propre histoire (option (a)).

Entrées synthétiques : elles prouvent la logique, pas les convictions réelles (rejeu de l'addendum 72 sur le serveur).
"""

from datetime import datetime, timezone

from Flask.modules.tradebot import engine_v2 as e
from Flask.modules.tradebot import v2_inputs

GOLD = {'class': 'commodity_future'}
STRUCTURAL = {'real_rates', 'real_cost', 'logistics', 'supply_concentration'}


def _inputs(**over):
    base = {'ta': None, 'change_pct': None, 'news': None, 'z': {}, 'geo_z': None, 'scenarios': {},
            'icr_tension': None, 'lsi_score': None, 'real_rate_10y': None, 'supply_hhi': None}
    base.update(over)
    return base


LEVELS = dict(real_rate_10y=2.63, icr_tension=39.0, lsi_score=46.0, supply_hhi=0.5)


def test_structural_levels_no_longer_push_the_conviction():
    contributions = e.compute_contributions('GOLD', GOLD, _inputs(**LEVELS))
    assert not STRUCTURAL & {c['key'] for c in contributions}          # avant : real_rates −1 à chaque scan
    assert e.conviction(contributions)['conviction'] == 0.0               # avant : négative


def test_the_levels_are_still_published_as_observations():
    ev = v2_inputs.assess('GOLD', GOLD, dict(_inputs(**LEVELS), rhythm=None, omega={'status': 'absent'}),
                          None, lambda cs: None, None, datetime(2026, 11, 3, tzinfo=timezone.utc))
    observed = {c['key']: c['value'] for c in ev['structural_observed']}
    assert observed['real_rates'] == -1.0 and 'real_rates' not in {c['key'] for c in ev['contributions']}
