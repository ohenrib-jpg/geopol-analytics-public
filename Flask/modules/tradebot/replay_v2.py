"""
Trade-Bot — rejeu du moteur v2 sur l'archive des observations (tradebot_v2_observations).

Chaque scan périodique archive ses lectures brutes. Le rejeu les repasse dans le moteur, scan par scan, comme
v2_inputs.evaluate_all : mêmes écarts à la moyenne (_StatsBook, mis à jour à chaque scan archivé), mêmes contributions, même
conviction lissée (état propre au rejeu, à l'heure de chaque scan archivé), même décision (sans position ouverte). Les
lectures archivées du rythme (momentum à l'horizon propre) et de l'inertie (couche effective, cohérence) sont reprises telles
quelles ; une observation antérieure à la v2.2 n'en a pas : le moteur se rejoue alors comme sans base d'inertie.

Variantes : le même passage peut évaluer plusieurs variantes du moteur, chacune avec sa propre conviction lissée. La
variante sans OMEGA (conviction sur les tables seules) est le contrefactuel du bulletin d'OMEGA (omega_bulletin.py).

Utilisé par le banc d'essai des LLM (banc_llm/cases.py) et par le bulletin d'OMEGA. Module pur : les lignes viennent de
l'appelant.
"""

from datetime import datetime, timezone
from typing import Dict, Iterable, Iterator, Optional, Tuple

from . import engine_v2
from .utils import safe_json

WITH_OMEGA, WITHOUT_OMEGA = 'avec_omega', 'sans_omega'


class _NoStats:
    """Ce que v2_inputs._StatsBook lit de Redis au départ : aucune moyenne."""

    def hgetall(self, key):
        return {}


def as_dict(value) -> dict:
    if isinstance(value, dict):
        return value
    parsed = safe_json(value)
    return parsed if isinstance(parsed, dict) else {}


def parse_dt(value) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def ta_from_observation(a: dict) -> dict:
    """Les seules lectures de ta:summary que technical_reading utilise (observe_asset)."""
    bias = a.get('ta_triangle_bias')
    # Une observation antérieure au 31/10/2026 n'a pas de statut : son « sideways » (souvent une tendance non mesurée)
    # ne compte plus, comme en production
    return {'trend_direction': a.get('ta_trend'), 'trend_status': a.get('ta_trend_status'),
            'triangle': {'detected': bias is not None, 'breakout_bias': bias,
                         'breakout_probability': a.get('ta_triangle_prob')},
            'candlestick': {'bullish_count': a.get('ta_bullish'), 'bearish_count': a.get('ta_bearish')}}


def replay(rows: Iterable[dict], tracked: Dict[str, dict],
           variants: Optional[Dict[str, bool]] = None) -> Iterator[Tuple[str, str, dict, Dict[str, Tuple[dict, dict]], dict]]:
    """Rejoue l'archive. variants : {nom: OMEGA compté ?} (par défaut, le moteur tel qu'en production).

    Produit (observed_at, asset_id, lecture brute de l'actif, {variante: (évaluation, décision)}, appréciation OMEGA),
    où l'évaluation porte 'contributions' et 'conviction' (dont 'tables', 'omega', 'raw' et la conviction lissée), et
    l'appréciation OMEGA {'entry': forme compacte archivée ou None, 'status': état de la publication}."""
    from .v2_inputs import _StatsBook, assess, omega_input, omega_status

    variants = variants or {WITH_OMEGA: True}
    book = _StatsBook(_NoStats(), persist=False)
    smooth: Dict[Tuple[str, str], dict] = {}
    for row in rows:
        readings, assets = as_dict(row.get('readings')), as_dict(row.get('assets'))
        at = parse_dt(row.get('observed_at')) or datetime.now(timezone.utc)
        z = {name: book.z(name, readings.get(name)) for name in
             engine_v2.STRESS_SIGNALS + engine_v2.FRAGILITY_SIGNALS}
        scen = {}
        for sid, info in (readings.get('scenarios') or {}).items():
            scen[sid] = {'z': book.z('gt:%s' % sid, info.get('p')), 'ignorance': info.get('ignorance')}
        directions = readings.get('omega_directions')
        state = readings.get('omega_status') or omega_status(directions, at)
        for asset_id, a in assets.items():
            a = a if isinstance(a, dict) else {}
            # Une observation antérieure au 31/10/2026 n'a pas de ton de presse : sa presse ne compte pas, comme en production
            news = ({'total': a['news_total'], 'avg_sentiment': a.get('news_sentiment'),
                     'relative_sentiment': a.get('news_relative'), 'tone_z': a.get('news_tone_z')}
                    if a.get('news_total') is not None else None)
            inertia = a.get('inertia') if isinstance(a.get('inertia'), dict) else None
            base_inputs = {
                'ta': ta_from_observation(a), 'change_pct': a.get('change_pct'), 'news': news,
                'z': z, 'geo_z': book.z('geo:%s' % asset_id, a.get('geo')), 'scenarios': scen,
                'icr_tension': readings.get('icr_tension'), 'lsi_score': readings.get('lsi_score'),
                'real_rate_10y': readings.get('real_rate_10y'), 'supply_hhi': readings.get('supply_hhi'),
                'rhythm': a.get('rhythm'),
            }
            out = {}
            for name, with_omega in variants.items():
                inputs = dict(base_inputs, omega=(omega_input(directions, state, asset_id) if with_omega
                                                  else {'status': 'absent', 'value': None}))
                ev = assess(asset_id, tracked.get(asset_id, {}), inputs, inertia,
                            lambda _cs, r=inertia: (r or {}).get('coherence'), smooth.get((name, asset_id)), at,
                            readings.get('oracle_precision_factor'))
                smooth[(name, asset_id)] = ev['smoothed']
                out[name] = ({'contributions': ev['contributions'], 'conviction': ev['conviction']}, ev['decision'])
            yield row['observed_at'], asset_id, a, out, {
                'entry': ((directions or {}).get('assets') or {}).get(asset_id), 'status': state,
                'entry_full': ((directions or {}).get('assets_full') or {}).get(asset_id)}
        # Ce que la production réécrit dans Redis à la fin du scan périodique
        book.stats.update(book.updated)
        book.updated = {}


def replay_observations(rows: Iterable[dict], tracked: Dict[str, dict], with_omega: bool = True):
    """Une seule variante : (observed_at, asset_id, lecture brute, évaluation, décision)."""
    name = WITH_OMEGA if with_omega else WITHOUT_OMEGA
    for observed_at, asset_id, a, out, _omega in replay(rows, tracked, {name: with_omega}):
        evaluation, decision = out[name]
        yield observed_at, asset_id, a, evaluation, decision
