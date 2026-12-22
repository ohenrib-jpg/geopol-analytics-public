"""
V1.d « vérité » — Investo-Meter et OMEGA (audit des données du 16/10/2026, constats I1, I2, I3, O1 ;
Flask/modules/economic/AUDIT_DONNEES_2026-10-16.md).

Chaque test décrit un comportement du code avant correction et échouait sur ce code (REGLES_DU_PROJET.md). Le faux Redis prouve
la logique, pas les données réelles du serveur.
"""

import json

from Flask.modules.investo_meter.service import HEATMAP_BASE, InvestoMeterService


class _Redis:
    def __init__(self, store=None):
        self.store = dict(store or {})

    def get(self, key):
        return json.dumps(self.store[key]) if key in self.store else None

    def setex(self, key, ttl, value):
        self.store[key] = json.loads(value) if isinstance(value, str) else value

    def set(self, key, value, *a, **k):
        self.setex(key, None, value)


def _service(store=None):
    svc = InvestoMeterService.__new__(InvestoMeterService)
    svc._redis = _Redis(store)
    return svc


# ── I1 : le risque pays de repli n'entre plus « à 50 » pour un pays inconnu ─────────────────────────────────────────

def test_an_unknown_country_does_not_enter_the_geo_score_at_50():
    assert _service()._compute_blended_geo_score(['XX'], 'energy') is None      # avant : 0 × 0,4 + 50 × 0,4 = 20


def test_the_geo_score_uses_only_countries_it_can_read():
    svc = _service({'investo:countries': [{'code': 'FR', 'risk': 40, 'risk_source': 'live'}]})
    fr_only = svc._compute_blended_geo_score(['FR'], 'energy')
    assert svc._compute_blended_geo_score(['FR', 'XX'], 'energy') == fr_only    # avant : XX comptait (0, 50)


# ── I2 : la base structurelle servie en repli le dit ───────────────────────────────────────────────────────────────

def test_the_structural_heatmap_served_as_fallback_is_marked():
    heatmap = _service()._heatmap()
    assert heatmap.get('_nature') == 'STRUCTURELLE' and heatmap.get('_enriched') is False   # avant : sans marque
    assert heatmap['FR'] == HEATMAP_BASE['FR'] and '_nature' not in HEATMAP_BASE              # la base n'est pas modifiée


# ── I3 : le pouls macro n'invente plus de cours ────────────────────────────────────────────────────────────────────

def test_an_unavailable_macro_indicator_has_no_value():
    for indicator in ('vix', 'curve', 'hy', 'pmi', 'dxy', 'eurusd', 'reer', 'indicateur_inconnu'):
        fb = InvestoMeterService._macro_fallback(indicator)
        assert fb['value'] is None, indicator                                   # avant : VIX 18,5 « Calme », etc.
        assert fb['available'] is False and fb['source'] == 'unavailable'


# ── O1 : OMEGA ne remplace plus un régime absent par 50 ─────────────────────────────────────────────────────────────

def test_omega_reads_an_absent_regime_as_absent(monkeypatch):
    import Flask.utils.redis_cache as rcache
    from Flask.lib import omega_engine
    monkeypatch.setattr(rcache, 'redis_get', lambda key: None)
    assert omega_engine._get_market_regime()['score'] is None                   # avant : 50
    monkeypatch.setattr(rcache, 'redis_get',
                        lambda key: {'regime': 'UNKNOWN', 'composite_score': None} if 'regime' in key else None)
    out = omega_engine._get_market_regime()                                     # contrat élargi par O2 (17/10)
    assert out['score'] is None                                                # avant : float(None) → 50
    assert out['detector_regime'] == 'UNKNOWN' and out['regime'] == 'unknown'   # aucune modulation
