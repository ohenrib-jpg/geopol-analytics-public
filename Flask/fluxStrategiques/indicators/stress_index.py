"""
Cross-Source Stress Index — Widget composite standalone.

Combine 4 signaux hétérogènes en un score unique 0-100 :
  1. VIX / Fear & Greed (sentiment marché)        — poids 30%
  2. Yield curve spread T10Y2Y (signal récession)  — poids 25%
  3. Ton GDELT des fichiers ouverts (relations entre pays-clés, module Relations) — poids 25%
  4. Price volatility matériaux (choc supply chain) — poids 20%

Chaque composant est normalisé 0→100 avant pondération. Une composante dont la source manque est publiée absente
(`available: False`, `raw` et `normalized` à None) : jamais 50, jamais 0. Sans aucune source il n'y a pas de score
(`success: False`, `score: None`, niveau `UNKNOWN`). Avec des sources partielles, les poids sont renormalisés sur les
sources présentes et `data_quality` le dit. La composante « VIX / Fear & Greed » lit le Fear & Greed CRYPTO
(`economic:fear_greed:latest`, alternative.me), pas celui des actions (`economic:market_fear_greed:latest`).
Le score final est interprété :
  0-20 CALM, 20-40 LOW, 40-60 ELEVATED, 60-80 HIGH, 80-100 EXTREME.

Pattern réutilisable :
  - Lecture Redis uniquement (cache-only) — aucun appel API direct
  - Celery pré-calcule 4×/jour
  - Widget JS autonome consomme /api/stress-index
"""

import json
import logging
from datetime import datetime
from typing import Any, Dict, Optional


def _num(*values) -> Optional[float]:
    """Premier nombre fini parmi les valeurs ; None si aucune. Un 0 est une valeur (pas de `or`)."""
    for v in values:
        if v is None or v == '':
            continue
        try:
            n = float(v)
        except (TypeError, ValueError):
            continue
        if n == n and n not in (float('inf'), float('-inf')):
            return n
    return None


def _absent(source: str) -> Dict[str, Any]:
    return {'raw': None, 'normalized': None, 'available': False, 'source': source}

logger = logging.getLogger(__name__)


class StressIndex:
    """Moteur de calcul du Stress Index composite."""

    WEIGHTS = {
        'vix': 0.30,
        'yield_curve': 0.25,
        'gdelt_tone': 0.25,
        'volatility': 0.20,
    }

    LEVELS = [
        (20, 'CALM',     'Marchés calmes, tensions faibles'),
        (40, 'LOW',      'Stress modéré, vigilance standard'),
        (60, 'ELEVATED', 'Stress élevé, signaux multiples'),
        (80, 'HIGH',     'Stress fort, risques significatifs'),
        (100, 'EXTREME', 'Stress extrême, crise potentielle'),
    ]

    def __init__(self, redis_client=None):
        self.r = redis_client

    # ── Collecte composants depuis Redis ──

    def _get_vix_component(self) -> Dict[str, Any]:
        """Lit le Fear & Greed crypto depuis Redis (la clé s'appelle `fear_greed`, l'indice est celui de la crypto)."""
        try:
            raw = self.r.get('economic:fear_greed:latest') if self.r else None
            if raw:
                data = json.loads(raw)
                # Fear & Greed : 0 = peur extrême, 100 = cupidité extrême
                # On inverse : peur → stress haut. Sans valeur, la source est absente (pas de 50 inventé).
                fg_value = _num(data.get('value'))
                if fg_value is not None:
                    normalized = max(0, min(100, 100 - fg_value))
                    return {
                        'raw': fg_value,
                        'normalized': round(normalized, 1),
                        'label': data.get('value_classification', ''),
                        'source': 'fear_greed_crypto',
                        'available': True,
                    }
        except Exception as e:
            logger.debug(f"[STRESS] VIX component error: {e}")
        return _absent('fear_greed_crypto')

    def _get_yield_curve_component(self) -> Dict[str, Any]:
        """Lit le spread T10Y2Y depuis Redis (FRED macro snapshot)."""
        try:
            raw = self.r.get('flux:macro:fred:risk') if self.r else None
            if raw:
                data = json.loads(raw)
                # Chercher T10Y2Y dans les séries
                series = data.get('data', data) if isinstance(data, dict) else data
                spread = None
                if isinstance(series, dict):
                    t10y2y = series.get('T10Y2Y')
                    if isinstance(t10y2y, dict):
                        spread = _num(t10y2y.get('latest_value'), t10y2y.get('value'))
                    elif t10y2y is not None:
                        spread = _num(t10y2y)
                elif isinstance(series, list):
                    for s in series:
                        if s.get('id') == 'T10Y2Y' or s.get('series_id') == 'T10Y2Y':
                            spread = _num(s.get('latest_value'), s.get('value'))
                            break

                if spread is not None:
                    spread = float(spread)
                    # T10Y2Y : positif = normal, négatif = inversion (récession)
                    # Normalisation : -1.0 → 100 (stress max), +2.5 → 0 (stress min)
                    normalized = max(0, min(100, (2.5 - spread) / 3.5 * 100))
                    return {
                        'raw': spread,
                        'normalized': round(normalized, 1),
                        'label': 'inversée' if spread < 0 else 'normale',
                        'source': 'fred_t10y2y',
                        'available': True,
                    }
        except Exception as e:
            logger.debug(f"[STRESS] Yield curve component error: {e}")
        return _absent('fred_t10y2y')

    def _get_gdelt_tone_component(self) -> Dict[str, Any]:
        """Ton GDELT des fichiers d'événements ouverts (module Relations), publié par le pont `compute_gdelt_macro_bridge` dans
        `flux:macro:gdelt:risk` : ton moyen des événements entre pays-clés sur les 7 derniers jours valides, pondéré par les
        événements. Ce n'est PAS un ton de conflit : les quatre classes d'événements sont agrégées ensemble. Une entrée sans
        `tone_source` est antérieure à ce pont (ton 0.0 des articles) : ignorée."""
        try:
            raw = self.r.get('flux:macro:gdelt:risk') if self.r else None
            if raw:
                data = json.loads(raw)
                avg_tone = _num(data.get('avg_tone')) if data.get('tone_source') else None      # un ton de 0.0 est une mesure
                if avg_tone is not None:
                    # GDELT tone : -10 (très négatif) à +10 (très positif)
                    # Normalisation : -5 → 100 (stress max), +5 → 0 (stress min)
                    normalized = max(0, min(100, (5 - avg_tone) / 10 * 100))
                    return {
                        'raw': round(avg_tone, 2),
                        'normalized': round(normalized, 1),
                        'n_events': data.get('n_events'),
                        'days_used': data.get('days_used'),
                        'window': data.get('window'),
                        'computed_at': data.get('computed_at'),
                        'source': 'gdelt_open_files',
                        'available': True,
                    }
        except Exception as e:
            logger.debug(f"[STRESS] GDELT tone component error: {e}")
        return _absent('gdelt_open_files')

    def _get_volatility_component(self) -> Dict[str, Any]:
        """Lit la volatilité matériaux depuis les anomalies de marché."""
        try:
            raw = self.r.get('map:market_anomalies:geojson') if self.r else None
            if raw:
                geojson = json.loads(raw)
                features = geojson.get('features', [])
                z_scores = []
                volatilities = []
                for f in features:
                    props = f.get('properties', {})
                    z = props.get('z_score')
                    vol = props.get('volatility')
                    if z is not None:
                        try:
                            z_scores.append(abs(float(z)))
                        except (ValueError, TypeError):
                            pass
                    if vol is not None:
                        try:
                            volatilities.append(float(vol))
                        except (ValueError, TypeError):
                            pass

                if z_scores:
                    avg_z = sum(z_scores) / len(z_scores)
                    # Z-score moyen : 0 = calme, 3+ = extrême
                    normalized = max(0, min(100, avg_z / 3 * 100))
                    return {
                        'raw': round(avg_z, 2),
                        'normalized': round(normalized, 1),
                        'n_materials': len(z_scores),
                        'avg_volatility': round(sum(volatilities) / len(volatilities), 1) if volatilities else None,
                        'source': 'market_anomalies',
                        'available': True,
                    }
        except Exception as e:
            logger.debug(f"[STRESS] Volatility component error: {e}")
        return _absent('market_anomalies')

    # ── Calcul composite ──

    def compute(self) -> Dict[str, Any]:
        """Calcule le Stress Index composite."""
        components = {
            'vix': self._get_vix_component(),
            'yield_curve': self._get_yield_curve_component(),
            'gdelt_tone': self._get_gdelt_tone_component(),
            'volatility': self._get_volatility_component(),
        }

        # Score pondéré — seules les sources disponibles contribuent
        score = 0.0
        total_weight = 0.0
        for key, comp in components.items():
            if comp.get('available'):
                w = self.WEIGHTS[key]
                score += comp['normalized'] * w
                total_weight += w

        available_count = sum(1 for c in components.values() if c.get('available'))
        data_quality = {
            'available_sources': available_count,
            'total_sources': len(components),
            'coverage': round(total_weight, 2),                  # part des poids qui repose sur une source présente
            'confidence': 'high' if available_count >= 3 else 'medium' if available_count >= 2 else 'low',
        }

        if total_weight == 0:
            # Aucune source : pas de score (un 0 se lirait « calme »), l'échec est dit
            return {
                'success': False,
                'error': 'aucune source disponible',
                'score': None,
                'level': 'UNKNOWN',
                'interpretation': 'Aucune source disponible : pas de score',
                'components': components,
                'weights': self.WEIGHTS,
                'data_quality': data_quality,
                'timestamp': datetime.now().isoformat(),
            }

        # Renormaliser si certaines sources manquent
        if total_weight < 1.0:
            score = score / total_weight
        score = round(max(0, min(100, score)), 1)

        # Niveau
        level = 'UNKNOWN'
        interpretation = ''
        for threshold, lvl, interp in self.LEVELS:
            if score <= threshold:
                level = lvl
                interpretation = interp
                break

        return {
            'success': True,
            'score': score,
            'level': level,
            'interpretation': interpretation,
            'components': components,
            'weights': self.WEIGHTS,
            'data_quality': data_quality,
            'timestamp': datetime.now().isoformat(),
        }

    @staticmethod
    def get_level(score: float) -> str:
        """Retourne le niveau pour un score donné."""
        for threshold, lvl, _ in StressIndex.LEVELS:
            if score <= threshold:
                return lvl
        return 'EXTREME'
