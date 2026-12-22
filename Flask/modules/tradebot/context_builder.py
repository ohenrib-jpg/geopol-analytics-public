"""
Trade-Bot P0 — Context Builder (Flux 2)
Construit le dossier JSON structure pour le Meta Analyst.
Convoque uniquement quand le SignalAggregator detecte un trigger.
Enrichit avec : Quant-Lab details, OMEGA, historiques, analogies Oracle.
"""

import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from Flask.lib import facteur_z

from .config import (REDIS_KEYS, REDIS_HISTORY_KEYS,
                     ACCELERATION_CONFIG,
                     get_tracked_assets, get_ta_summary_symbols)
from .cache_contract import batch_read_contracted
from .utils import safe_json as _safe_json, safe_float as _safe_float
from ...fluxStrategiques.gdelt_severity import measured_score

logger = logging.getLogger(__name__)


def _summarize_investo_heatmap(heatmap) -> Dict:
    """Resume de investo:heatmap pour le dossier Trade-Bot.

    La heatmap est {CODE_PAYS: {secteur: 0-100}, '_enriched', '_omega', '_deltas'} :
    les cles 'global_score' / 'risk_level' / 'zones' lues auparavant n'existent pas
    (resume toujours vide). On en tire les pays et secteurs les plus exposes.
    """
    if not isinstance(heatmap, dict) or not heatmap:
        return {}
    countries, by_sector = [], {}
    for code, sectors in heatmap.items():
        if str(code).startswith('_') or not isinstance(sectors, dict):
            continue
        vals = {sec: float(v) for sec, v in sectors.items()
                if not str(sec).startswith('_') and isinstance(v, (int, float))}
        if not vals:
            continue
        top_sector = max(vals, key=vals.get)
        countries.append({'country': code,
                          'avg_exposure': round(sum(vals.values()) / len(vals), 1),
                          'top_sector': top_sector, 'top_score': round(vals[top_sector], 1)})
        for sec, v in vals.items():
            by_sector.setdefault(sec, []).append(v)
    if not countries:
        return {}
    countries.sort(key=lambda c: c['avg_exposure'], reverse=True)
    sector_avg = {sec: round(sum(v) / len(v), 1) for sec, v in by_sector.items()}
    omega = heatmap.get('_omega') if isinstance(heatmap.get('_omega'), dict) else {}
    deltas = heatmap.get('_deltas') if isinstance(heatmap.get('_deltas'), dict) else {}
    moves = sorted(((code, sec, d) for code, secs in deltas.items() if isinstance(secs, dict)
                    for sec, d in secs.items() if isinstance(d, (int, float))),
                   key=lambda m: abs(m[2]), reverse=True)
    return {
        'global_score': round(sum(c['avg_exposure'] for c in countries) / len(countries), 1),
        'risk_level': omega.get('risk_level'),
        'live_weighted': bool(heatmap.get('_enriched')),
        'most_exposed_countries': countries[:5],
        'sector_exposure': dict(sorted(sector_avg.items(), key=lambda x: x[1], reverse=True)),
        'recent_moves': [{'country': c, 'sector': sec, 'delta': d} for c, sec, d in moves[:5]],
    }


class ContextBuilder:
    """
    Assemble le dossier JSON complet pour un actif declencheur.
    Tout vient de Redis ou PostgreSQL — zero appel API externe.
    """

    def build(self, asset_id: str, trigger_data: dict, rc, db_manager=None) -> Dict:
        """
        Construit le dossier complet pour un actif.

        Args:
            asset_id: identifiant actif (GOLD, SP500, etc.)
            trigger_data: resultat du scan pour cet actif (tension, delta, components)
            rc: connexion Redis
            db_manager: optionnel, pour requetes PostgreSQL (indicator_timeseries, causal_snapshots)

        Returns:
            Dossier JSON structure pret pour le Meta Analyst
        """
        now = datetime.utcnow()
        asset_cfg = get_tracked_assets().get(asset_id, {})

        dossier = {
            'trigger': self._build_trigger(asset_id, trigger_data),
            'market_snapshot': self._build_market_snapshot(asset_id, asset_cfg, rc),
            'quant_lab': self._build_quant_lab(rc),
            'temporal_dynamics': self._build_temporal_dynamics(rc),
            'corroboration': self._build_corroboration(rc),
            'historical_analogies': self._build_analogies(asset_id, rc, db_manager),
            'risk_context': self._build_risk_context(rc),
            'archiviste': self._build_archiviste_context(
                asset_id, asset_cfg, trigger_data, rc),
            'discovery_context': self._build_discovery_context(asset_id, rc),
            'built_at': now.isoformat(),
            'asset_id': asset_id,
            'version': 'P0.5',
        }

        # Decision Framework — Oracle, Game Theory, Rapports IA
        try:
            from .decision_framework import DecisionFramework
            df = DecisionFramework()
            dossier['decision_framework'] = df.build(
                asset_id, rc, db_manager=db_manager
            )
        except Exception as e:
            logger.warning("DecisionFramework build failed: %s", e)
            dossier['decision_framework'] = {'available': False, 'error': str(e)}

        return dossier

    def _build_trigger(self, asset_id: str, trigger_data: dict) -> Dict:
        """Section declencheur."""
        return {
            'asset': asset_id,
            'tension_score': trigger_data.get('tension', 0),
            'delta': trigger_data.get('delta', 0),
            'reason': trigger_data.get('trigger_reason', 'unknown'),
            'components': trigger_data.get('components', {}),
            'asset_class': trigger_data.get('asset_class', ''),
            'label': trigger_data.get('label', asset_id),
        }

    def _build_market_snapshot(self, asset_id: str, cfg: dict, rc) -> Dict:
        """Section snapshot marche — prix, technique, volume."""
        # Technical Analysis — naviguer dans assets[symbol] (fix bug Seq 8)
        env = batch_read_contracted(rc, {'technical': REDIS_KEYS['technical']})
        ta_all = env.get('technical', {}).value or {}

        # Resoudre le symbole TA pour cet actif
        symbol = get_ta_summary_symbols().get(asset_id)
        ta = {}
        if symbol and ta_all.get('assets'):
            ta = ta_all['assets'].get(symbol, {})
        from Flask.modules.archive.technical import is_fresh
        if not is_fresh(ta):
            ta = {}                      # analyse absente ou périmée : le dossier n'en a pas

        # Extraire les donnees techniques pertinentes
        technical = {}
        if ta:
            triangle = ta.get('triangle', {})
            fib = ta.get('fibonacci', {})
            sr = ta.get('support_resistance', {})
            candle = ta.get('candlestick', {})
            technical = {
                'score': ta.get('score'),
                'severity': ta.get('severity'),
                'signals': ta.get('signals', [])[:8],
                'triangle': triangle if triangle.get('detected') else {'detected': False},
                'fibonacci': fib if fib.get('valid') else {'valid': False},
                'support_resistance': sr,
                'candlestick': candle,
                'volume_avg_5': ta.get('volume_avg_5'),
                'volume_avg_20': ta.get('volume_avg_20'),
                'volume_ratio': ta.get('volume_ratio'),
                'volume_trend': ta.get('volume_trend'),
                'trend': ta.get('trend_direction'),
                'trend_status': ta.get('trend_status'),
                'narrative': ta.get('narrative', ''),
            }

        return {
            'asset_id': asset_id,
            'correlated_assets': cfg.get('correlated', []),
            'technical': technical,
        }

    def _build_quant_lab(self, rc) -> Dict:
        """Section Quant-Lab — tous les interpreteurs (batch read)."""
        interpreters = {
            'carry_trade': REDIS_KEYS['carry_trade'],
            'cascade_index': REDIS_KEYS['cascade_index'],
            'bonds': REDIS_KEYS['bonds'],
            'bond_equity_divergence': REDIS_KEYS['bond_equity_div'],
            'correlations': REDIS_KEYS['correlations'],
            'breadth': REDIS_KEYS['breadth'],
            'concentration': REDIS_KEYS['concentration'],
            'refuge_flow': REDIS_KEYS['refuge_flow'],
            'market_regime': REDIS_KEYS['market_regime'],
            'logistics_stress': REDIS_KEYS['logistics_stress'],
            'sector_rotation': REDIS_KEYS['sector_rotation'],
            'fear_greed': REDIS_KEYS['fear_greed'],
        }

        envelopes = batch_read_contracted(rc, interpreters)
        result = {}

        for name, env in envelopes.items():
            if env.present and not env.stale and env.value:
                if name == 'fear_greed':
                    fng = env.value
                    result['fear_and_greed'] = {
                        'value': _safe_float(fng.get('value', fng.get('score'))),
                        'label': fng.get('label', fng.get('classification', '')),
                        'available': True,
                    }
                else:
                    result[name] = self._summarize_interpreter(name, env.value)
            else:
                if name == 'fear_greed':
                    result['fear_and_greed'] = {'available': False}
                else:
                    result[name] = {'available': False, 'stale': env.stale, 'age_s': env.age_s}

        return result

    def _summarize_interpreter(self, name: str, data: dict) -> Dict:
        """Resume un interpreteur pour le dossier (garde l'essentiel)."""
        summary = {'available': True}

        # Extraire les champs communs
        for field in ['composite_score', 'score', 'signal', 'regime',
                      'regime_label', 'trend', 'severity', 'direction',
                      'confidence', 'carry_pressure_index', 'cascade_index',
                      'stress_score', 'divergence_score', 'anomaly_score',
                      'breadth_score', 'refuge_score', 'hhi_score',
                      'rotation_score']:
            if field in data:
                summary[field] = data[field]

        # Garder les signaux (max 3)
        if 'signals' in data and isinstance(data['signals'], list):
            summary['top_signals'] = data['signals'][:3]

        # Timestamp
        for ts_field in ['timestamp', 'computed_at', 'updated_at']:
            if ts_field in data:
                summary[ts_field] = data[ts_field]
                break

        return summary

    def _build_temporal_dynamics(self, rc) -> Dict:
        """
        Section dynamique temporelle — tendances et acceleration des indicateurs.
        Lit les cles *:history pour fournir au LLM et a l'AlgoDecider
        le contexte de COMMENT les indicateurs evoluent, pas seulement leur valeur.

        Chaque indicateur produit :
        - current : valeur actuelle
        - trend : accelerating/decelerating/stable/reversing
        - at_high/at_low : a un extremum N-jours ?
        - slope_short/long : pentes courte et longue
        - acceleration : delta du delta (2eme derivee)
        """
        cfg = ACCELERATION_CONFIG
        min_pts = cfg['min_history_points']
        short_w = cfg['short_window']
        long_w = cfg['long_window']
        accel_threshold = cfg['acceleration_threshold']

        indicators = {}
        alerts = []

        # Mapping nom lisible pour le LLM
        labels = {
            'carry_history': 'Carry Trade',
            'cascade_history': 'Cascade Index',
            'bond_div_history': 'Bond-Equity Divergence',
            'correlation_history': 'Correlations',
            'breadth_history': 'Market Breadth',
            'refuge_history': 'Refuge Flow',
            'regime_history': 'Market Regime',
            'logistics_history': 'Logistics Stress',
            'facteur_z_history': 'Facteur Z (dissonance RSS/social)',
        }

        # Filtrer les clés à lire (exclure structures différentes)
        history_keys = {
            name: key for name, key in REDIS_HISTORY_KEYS.items()
            if name not in ('omega_node_history', 'lsi_transit', 'scan_history')
        }

        # Batch read
        envelopes = batch_read_contracted(rc, history_keys)

        for name, env in envelopes.items():
            label = labels.get(name, name)

            if not env.present or env.stale or not env.value:
                indicators[name] = {'available': False, 'label': label, 'stale': env.stale, 'age_s': env.age_s}
                continue

            raw = env.value
            # Extraire les scores
            entries = raw if isinstance(raw, list) else raw.get('entries', raw.get('history', []))
            if not isinstance(entries, list):
                indicators[name] = {'available': False, 'label': label}
                continue

            scores = []
            dates = []
            for e in entries:
                if not isinstance(e, dict):
                    continue
                s = e.get('score')
                if s is not None:
                    try:
                        scores.append(float(s))
                        dates.append(e.get('date', ''))
                    except (ValueError, TypeError):
                        continue

            if len(scores) < min_pts:
                indicators[name] = {
                    'available': True,
                    'label': label,
                    'current': round(scores[-1], 2) if scores else None,
                    'data_points': len(scores),
                    'insufficient_data': True,
                }
                continue

            current = scores[-1]
            n = len(scores)

            # Pentes
            short_slice = scores[-min(short_w, n):]
            slope_short = (short_slice[-1] - short_slice[0]) / max(1, len(short_slice) - 1)

            long_slice = scores[-min(long_w, n):]
            slope_long = (long_slice[-1] - long_slice[0]) / max(1, len(long_slice) - 1)

            acceleration = slope_short - slope_long

            # Extremums sur la fenetre longue
            window = scores[-min(long_w, n):]
            at_high = current >= max(window)
            at_low = current <= min(window)

            # Percentile sur 30 jours (ou toutes les donnees)
            hist_window = scores[-min(30, n):]
            sorted_hw = sorted(hist_window)
            rank = sum(1 for v in sorted_hw if v <= current)
            percentile = round(rank / len(sorted_hw) * 100, 0)

            # Trend
            if abs(acceleration) < accel_threshold * 0.3:
                trend = 'stable'
            elif acceleration > accel_threshold:
                trend = 'accelerating'
            elif acceleration < -accel_threshold:
                trend = 'decelerating'
            elif slope_short * slope_long < 0:
                trend = 'reversing'
            else:
                trend = 'stable'

            indicator = {
                'available': True,
                'label': label,
                'current': round(current, 2),
                'slope_short': round(slope_short, 3),
                'slope_long': round(slope_long, 3),
                'acceleration': round(acceleration, 3),
                'at_high': at_high,
                'at_low': at_low,
                'percentile_30d': percentile,
                'trend': trend,
                'data_points': n,
                'last_date': dates[-1] if dates else None,
            }
            indicators[name] = indicator

            # Alertes pour le LLM
            if trend == 'accelerating' and slope_short > 0:
                alerts.append(
                    f"{label} en ACCELERATION HAUSSIERE "
                    f"(pente {slope_short:+.2f}/j, accel {acceleration:+.2f})"
                )
            elif trend == 'accelerating' and slope_short < 0:
                alerts.append(
                    f"{label} en ACCELERATION BAISSIERE "
                    f"(pente {slope_short:+.2f}/j, accel {acceleration:+.2f})"
                )
            elif trend == 'reversing':
                alerts.append(
                    f"{label} en RETOURNEMENT "
                    f"(pente courte {slope_short:+.2f} vs longue {slope_long:+.2f})"
                )
            if at_high and n >= long_w:
                alerts.append(f"{label} au PLUS HAUT {long_w} jours ({current:.1f})")
            elif at_low and n >= long_w:
                alerts.append(f"{label} au PLUS BAS {long_w} jours ({current:.1f})")

        # Synthese pour le LLM
        n_accelerating = sum(
            1 for i in indicators.values()
            if isinstance(i, dict) and i.get('trend') == 'accelerating'
        )
        n_available = sum(
            1 for i in indicators.values()
            if isinstance(i, dict) and i.get('available') and not i.get('insufficient_data')
        )

        # Libelle calcule hors f-string : un \' dans une expression f-string est
        # une erreur de syntaxe avant Python 3.12 (le module ne s'importait pas)
        if n_accelerating >= 3:
            accel_label = "URGENCE: convergence d'acceleration detectee"
        elif n_accelerating >= 1:
            accel_label = 'situation a surveiller'
        else:
            accel_label = "pas d'acceleration notable"

        return {
            'indicators': indicators,
            'alerts': alerts,
            'summary': {
                'indicators_available': n_available,
                'accelerating_count': n_accelerating,
                'urgency': (
                    'high' if n_accelerating >= 3
                    else 'moderate' if n_accelerating >= 1
                    else 'low'
                ),
                'interpretation': (
                    f"{n_accelerating} indicateurs en acceleration sur {n_available} "
                    f"disponibles — {accel_label}"
                ) if n_available > 0 else 'Donnees historiques insuffisantes',
            },
        }

    # R-04 : mapping risk_level string → score (meme que signal_aggregator CB-07)
    _RISK_LEVEL_SCORES = {
        'STABLE': 20.0, 'ELEVATED': 40.0, 'HIGH': 70.0, 'CRITICAL': 100.0,
    }

    def _build_corroboration(self, rc) -> Dict:
        """Section corroboration — OMEGA, media, social, GDELT (batch read)."""
        corro_keys = {
            'omega_latest': REDIS_KEYS['omega_latest'],
            'omega_risk_level': REDIS_KEYS['omega_risk_level'],
            'omega_resonance': REDIS_KEYS['omega_resonance'],
            'facteur_z': REDIS_KEYS['facteur_z'],
        }

        envelopes = batch_read_contracted(rc, corro_keys)

        omega = envelopes.get('omega_latest', {}).value or {}
        omega_risk_raw = envelopes.get('omega_risk_level', {}).value
        resonance = envelopes.get('omega_resonance', {}).value or {}
        fz_env = envelopes.get('facteur_z')
        # I-1 : un Facteur Z perime n'est pas servi comme frais au dossier
        fz_raw = (fz_env.value or []) if (fz_env is not None and not getattr(fz_env, 'stale', False)) else []

        # R-04 : omega:risk_level:last = string brute ('STABLE'/'HIGH'/...)
        if isinstance(omega_risk_raw, str):
            risk_level_str = omega_risk_raw
            risk_level_score = self._RISK_LEVEL_SCORES.get(omega_risk_raw)
        elif isinstance(omega_risk_raw, dict):
            risk_level_str = omega_risk_raw.get('level', omega_risk_raw.get('risk_level'))
            risk_level_score = _safe_float(omega_risk_raw.get('score'))
        else:
            risk_level_str = None
            risk_level_score = None

        # R-04 : omega:resonance:score → champ 'amplitude' (0-1), pas 'score'
        resonance_amplitude = None
        if isinstance(resonance, dict):
            resonance_amplitude = _safe_float(resonance.get('amplitude'))

        # investo:facteur_z is a list of sectors [{id, z, rssVol, socVol, interp, diverge}, ...]
        fz_value = None
        fz_delta = None
        fz_available = False
        if isinstance(fz_raw, list) and fz_raw:
            fz_value = facteur_z.mean_abs_z(facteur_z.sectors(fz_raw))     # lecteur unique du Facteur Z
            fz_available = fz_value is not None
            # CB-13 : investo:latest n'existe pas → delta depuis facteur_z history
            fz_hist_env = batch_read_contracted(
                rc,
                {'facteur_z_history': REDIS_HISTORY_KEYS.get('facteur_z_history', '')},
            )
            fz_hist = fz_hist_env['facteur_z_history'].value
            # precompute_facteur_z ecrit {'avg_z', 'ts'} (moyenne des |z|, comme fz_value) ;
            # 'value' / 'mean_abs_z' n'existent pas → le delta restait toujours None.
            # La derniere entree est en general la mesure courante : on la saute alors.
            if isinstance(fz_hist, list) and fz_value is not None:
                hist_vals = [_safe_float(h.get('avg_z', h.get('value', h.get('mean_abs_z'))))
                             for h in fz_hist if isinstance(h, dict)]
                hist_vals = [v for v in hist_vals if v is not None]
                if hist_vals and abs(hist_vals[-1] - fz_value) < 1e-3:
                    hist_vals = hist_vals[:-1]
                if hist_vals:
                    fz_delta = round(fz_value - hist_vals[-1], 3)
        elif isinstance(fz_raw, dict):
            fz_value = _safe_float(fz_raw.get('value', fz_raw.get('facteur_z', fz_raw.get('score'))))
            fz_delta = fz_raw.get('delta', fz_raw.get('delta_badge'))
            fz_available = bool(fz_raw)

        return {
            'omega': {
                'risk_level': risk_level_str,
                'risk_level_score': risk_level_score,
                'resonance_score': resonance_amplitude,
                'top_resonances': omega.get('resonances', [])[:5] if isinstance(omega, dict) else [],
                'available': bool(omega or risk_level_str),
            },
            'facteur_z': {
                'value': fz_value,
                'delta': fz_delta,
                'available': fz_available,
            },
            'media_sentiment': {
                'tone': _safe_float(omega.get('media_sentiment')),
                'volume': omega.get('media_volume'),
                'available': 'media_sentiment' in omega,
            },
        }

    def _build_analogies(self, asset_id: str, rc, db_manager=None) -> Dict:
        """Section analogies historiques — Oracle + causal_snapshots PG."""
        result = {
            'oracle_scenarios': {'available': False},
            'similar_patterns': [],
        }

        # Oracle depuis Redis (si disponible)
        oracle_env = batch_read_contracted(
            rc, {'oracle_report': 'omega:report_causal_chains'}
        )
        oracle_report = oracle_env['oracle_report'].value
        if oracle_report:
            result['oracle_scenarios'] = {
                'available': True,
                'chains': oracle_report.get('chains', [])[:5],
            }

        # Causal snapshots depuis PostgreSQL (si db_manager disponible)
        if db_manager:
            try:
                recent = db_manager.execute_query(
                    """SELECT snapshot_data, created_at
                       FROM causal_snapshots
                       ORDER BY created_at DESC LIMIT 5"""
                )
                if recent:
                    result['recent_snapshots'] = [
                        {
                            'data': _safe_json(row[0]) if isinstance(row[0], str) else row[0],
                            'date': str(row[1]),
                        }
                        for row in recent
                    ]
            except Exception as e:
                logger.debug("causal_snapshots query failed: %s", e)

        # Indicator timeseries depuis PostgreSQL
        if db_manager:
            try:
                ts_data = db_manager.execute_query(
                    """SELECT indicator, value, recorded_at
                       FROM indicator_timeseries
                       WHERE recorded_at > NOW() - INTERVAL '7 days'
                       ORDER BY recorded_at DESC LIMIT 50"""
                )
                if ts_data:
                    result['recent_timeseries'] = {}
                    for row in ts_data:
                        ind = row[0]
                        if ind not in result['recent_timeseries']:
                            result['recent_timeseries'][ind] = []
                        result['recent_timeseries'][ind].append({
                            'value': _safe_json(row[1]) if isinstance(row[1], str) else row[1],
                            'at': str(row[2]),
                        })
            except Exception as e:
                logger.debug("indicator_timeseries query failed: %s", e)

        return result

    def _build_discovery_context(self, asset_id: str, rc) -> Dict:
        """Section contexte de decouverte — pourquoi ce ticker a ete ajoute.
        Lit la chaine causale stockee dans le metadata du ticker lors de
        l'ajout par ticker_discovery (Phase D)."""
        result = {
            'available': False,
            'source': None,
            'reason': None,
            'causal_chain': None,
            'causal_chain_text': None,
        }
        try:
            meta_key = f'economic:ticker_meta:{asset_id}'
            chain_raw = rc.hget(meta_key, 'discovery_chain')
            reason = rc.hget(meta_key, 'discovery_reason')
            source = rc.hget(meta_key, 'discovery_source')

            if chain_raw:
                if isinstance(chain_raw, bytes):
                    chain_raw = chain_raw.decode()
                chain = json.loads(chain_raw)
                result['available'] = True
                result['causal_chain'] = chain
                result['causal_chain_text'] = ' -> '.join(chain)

            if reason:
                if isinstance(reason, bytes):
                    reason = reason.decode()
                result['reason'] = reason
                result['available'] = True

            if source:
                if isinstance(source, bytes):
                    source = source.decode()
                result['source'] = source

        except Exception as e:
            logger.debug("Discovery context for %s: %s", asset_id, e)

        return result

    def _build_risk_context(self, rc) -> Dict:
        """Section contexte de risque — supply chain, energie, geopolitique (batch read)."""
        # Batch read des clés directes
        risk_keys = {
            'energy_esi': REDIS_KEYS['energy_esi'],
            'investo_heatmap': 'investo:heatmap',
            'logistics_stress': REDIS_KEYS['logistics_stress'],
        }
        envelopes = batch_read_contracted(rc, risk_keys)

        esi = envelopes.get('energy_esi', {}).value or {}
        investo = envelopes.get('investo_heatmap', {}).value or {}
        lsi = envelopes.get('logistics_stress', {}).value or {}

        # Flux Strategiques — risques supply chain (top materiaux) — SCAN requis
        flux_risks = {}
        try:
            cursor = 0
            while True:
                cursor, keys = rc.scan(cursor, match='flux:gdelt:risk:*', count=100)
                for k in keys:
                    key_str = k.decode() if isinstance(k, bytes) else k
                    material = key_str.split(':')[-1]
                    data = _safe_json(rc.get(k))
                    if data:
                        risk = measured_score(data)
                        if risk is not None:                 # score absent : le matériau n'est pas classé (avant : 0)
                            flux_risks[material] = risk
                if cursor == 0:
                    break
        except Exception as e:
            logger.debug("flux scan failed: %s", e)

        return {
            'energy_security': {
                'available': bool(esi),
                'summary': {k: v for k, v in esi.items()
                            if k in ('global_score', 'level', 'components')} if esi else {},
            },
            'supply_chain_risks': {
                'available': bool(flux_risks),
                'top_risks': dict(sorted(flux_risks.items(),
                                         key=lambda x: x[1], reverse=True)[:10]),
            },
            'investo_meter': {
                'available': bool(investo),
                'summary': _summarize_investo_heatmap(investo),
            },
            'logistics_stress': {
                'available': bool(lsi),
                'score': _safe_float(lsi.get('composite_score', lsi.get('score'))),
            },
        }

    def _build_archiviste_context(self, asset_id: str, asset_cfg: dict,
                                   trigger_data: dict = None, rc=None) -> Dict:
        """
        Interroge l'Archiviste via tradebot_tools pour trouver des precedents
        historiques et chaines causales pertinentes pour cet actif.
        Phase IV : recherche multi-angle (par trigger, par chaines, par Oracle).
        """
        result = {
            'available': False,
            'causal_chains': [],
            'source_documents': [],
            'oracle_track_record': {},
            'omega_correlations': {},
            'precedents_text': '',
        }

        try:
            from .tradebot_tools import (
                search_archiviste, get_causal_chains,
                get_oracle_history, query_omega_correlations,
            )

            asset_label = asset_cfg.get('label', asset_id)
            asset_class = asset_cfg.get('class', '')
            trigger_reason = (trigger_data or {}).get('trigger_reason', '')

            # ── Angle 1 : recherche par trigger reason ──────────────────
            trigger_docs = []
            if trigger_reason:
                trigger_docs = search_archiviste(
                    query=trigger_reason,
                    asset_class=asset_class or None,
                    limit=3,
                )

            # ── Angle 2 : recherche par actif + classe ──────────────────
            asset_docs = search_archiviste(
                keywords=[asset_label.lower()],
                asset_class=asset_class or None,
                limit=3,
            )

            # Deduplication documents
            seen_ids = set()
            all_docs = []
            for d in trigger_docs + asset_docs:
                did = d.get('document_id', '')
                if did not in seen_ids:
                    seen_ids.add(did)
                    all_docs.append(d)

            # ── Angle 3 : chaines causales par trigger ──────────────────
            all_chains = []
            search_terms = [asset_label.lower()]
            if trigger_reason:
                # Extraire mots-cles du trigger
                for word in trigger_reason.replace('_', ' ').replace(':', ' ').split():
                    if len(word) > 3 and word.lower() not in search_terms:
                        search_terms.append(word.lower())

            for term in search_terms[:3]:
                chains = get_causal_chains(
                    cause_keyword=term,
                    asset_class=asset_class or None,
                    min_confidence=0.3,
                    limit=5,
                )
                for c in chains:
                    if not any(existing['chain_id'] == c['chain_id']
                               for existing in all_chains):
                        all_chains.append(c)

            # ── Angle 4 : Oracle track record (Phase II) ────────────────
            if rc:
                result['oracle_track_record'] = get_oracle_history(rc, weeks_back=2)

            # ── Angle 5 : Correlations OMEGA (Phase III) ────────────────
            if rc:
                result['omega_correlations'] = query_omega_correlations(
                    rc, metric_a=asset_label.lower())

            # ── Assembler le resultat ───────────────────────────────────
            result['causal_chains'] = all_chains[:8]
            result['source_documents'] = all_docs[:5]
            result['available'] = len(all_chains) > 0 or len(all_docs) > 0

            # Resume textuel pour le LLM
            lines = []
            if all_chains:
                for c in all_chains[:5]:
                    mech = f" [Boyer {c['mechanism']}]" if c.get('mechanism') else ""
                    examples = ', '.join(c.get('historical_examples', [])[:2])
                    lines.append(
                        f"- {c['cause']} -> {c['effect']}{mech} "
                        f"(confiance {c['confidence']:.0%}, "
                        f"fiabilite {c.get('reliability', c['confidence']):.0%}, "
                        f"ex: {examples})"
                    )

            oracle = result['oracle_track_record']
            if oracle.get('reliability_summary'):
                lines.append(f"- {oracle['reliability_summary']}")

            omega = result['omega_correlations']
            if omega.get('strongest'):
                s = omega['strongest']
                lines.append(
                    f"- Correlation OMEGA la plus forte: {s['pair']} "
                    f"(r={s['correlation']:.2f}, lag={s['lag_days']}j)"
                )

            result['precedents_text'] = (
                f"Intelligence Archiviste pour {asset_label} "
                f"(trigger: {trigger_reason or 'N/A'}):\n"
                + '\n'.join(lines)
            ) if lines else ''

            logger.debug(
                "[TRADEBOT] Archiviste context %s: %d chains, %d docs, "
                "oracle=%s, omega=%s",
                asset_id, len(all_chains), len(all_docs),
                oracle.get('available', False),
                omega.get('available', False),
            )

        except Exception as e:
            logger.debug("[TRADEBOT] Archiviste context error: %s", e)

        return result
