"""
Analyse technique automatique : S/R + Triangle + Trendlines + Fibonacci.
Calcul côté serveur pour alimenter OMEGA, Investo, Oracle.
Dépendances : math, datetime uniquement (pas de numpy).
"""
import math
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────────────
SWING_WINDOW = 3          # N voisins pour fractal pivot
CLUSTER_PCT = 1.0          # % seuil de clustering S/R
MAX_SR_LEVELS = 8          # Niveaux S/R retournés
MIN_PIVOTS_TRIANGLE = 3    # Min swing highs/lows pour régression
SLOPE_ZERO_THRESH = 0.0005 # Slope considéré "plat" (normalisé)
MIN_R_SQUARED = 0.25       # R² minimum pour trendline valide
TRIANGLE_LOOKBACK = 60     # Bougies analysées pour le triangle
TRENDLINE_TOUCH_PCT = 0.5  # % tolérance pour compter un "touch"
FIB_RATIOS = [0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0]
FIB_LABELS = ['0%', '23.6%', '38.2%', '50%', '61.8%', '78.6%', '100%']


class TechnicalAnalyzer:
    """Détecte S/R et triangle patterns à partir de données OHLCV."""

    def analyze(self, ohlcv, current_price=None):
        """Point d'entrée principal.

        Args:
            ohlcv: list[dict] avec {date, open, high, low, close, volume}
            current_price: float, prix courant (défaut = dernier close)

        Returns:
            dict avec support_resistance, triangle, score, severity, signals
        """
        if not ohlcv or len(ohlcv) < 10:
            return self._empty_result()

        if current_price is None:
            current_price = ohlcv[-1].get('close', 0)

        # Détection des pivots
        swing_highs = self._find_swing_highs(ohlcv)
        swing_lows = self._find_swing_lows(ohlcv)

        # S/R
        sr_data = self._detect_support_resistance(
            ohlcv, swing_highs, swing_lows, current_price)

        # Triangle
        triangle_data = self._detect_triangle(
            ohlcv, swing_highs, swing_lows)

        # Trendlines (Phase 3)
        trendline_data = self._detect_trendlines(
            ohlcv, swing_highs, swing_lows, current_price)

        # Fibonacci (Phase 3)
        fibonacci_data = self._detect_fibonacci(
            ohlcv, swing_highs, swing_lows, current_price)

        # Volume profile (Phase 3b)
        volume_data = self._analyze_volume(ohlcv)

        # Candlestick patterns (Seq 8)
        candle_data = self._detect_candlestick_patterns(ohlcv)

        # GAP detection (prix)
        gap_data = self._detect_gaps(ohlcv)

        # Score composite + signaux
        score, severity = self._compute_composite_score(
            sr_data, triangle_data, current_price, trendline_data, fibonacci_data,
            volume_data)
        signals = self._generate_signals(
            sr_data, triangle_data, current_price, trendline_data, fibonacci_data,
            volume_data)

        # Ajouter signaux chandeliers
        for cp in candle_data.get('patterns', []):
            if cp.get('significance', '') in ('high', 'critical'):
                signals.append({
                    'code': f"CANDLE_{cp['name'].upper().replace(' ', '_')}",
                    'text': f"Chandelier {cp['name']} ({cp['bias']})",
                    'severity': cp['significance'],
                })

        # Ajouter signaux GAP
        for g in gap_data.get('recent_open', []):
            sig = 'high' if g['size_pct'] >= 1.0 else 'medium'
            signals.append({
                'code': f"GAP_{g['type'].upper()}",
                'text': f"GAP {'haussier' if g['type'] == 'gap_up' else 'baissier'} "
                        f"{g['size_pct']:.2f}% ({g['date']}) non comble",
                'severity': sig,
            })

        # Narratif interprétatif (Phase 4)
        narrative = self._generate_narrative(
            sr_data, triangle_data, trendline_data, fibonacci_data,
            volume_data, score, severity, signals, current_price)

        return {
            'support_resistance': sr_data,
            'triangle': triangle_data,
            'trendlines': trendline_data,
            'fibonacci': fibonacci_data,
            'volume_profile': volume_data,
            'candlestick': candle_data,
            'gaps': gap_data,
            'score': score,
            'severity': severity,
            'signals': signals,
            'narrative': narrative,
            'computed_at': datetime.utcnow().isoformat(),
        }

    # ── Swing detection ──────────────────────────────────────────────

    def _find_swing_highs(self, ohlcv, window=SWING_WINDOW):
        """Fractal highs : high > high des N voisins de chaque côté."""
        results = []
        for i in range(window, len(ohlcv) - window):
            h = ohlcv[i].get('high', 0)
            is_swing = True
            for j in range(1, window + 1):
                if ohlcv[i - j].get('high', 0) >= h or ohlcv[i + j].get('high', 0) >= h:
                    is_swing = False
                    break
            if is_swing:
                results.append({
                    'index': i,
                    'price': round(h, 4),
                    'date': ohlcv[i].get('date', ''),
                })
        return results

    def _find_swing_lows(self, ohlcv, window=SWING_WINDOW):
        """Fractal lows : low < low des N voisins de chaque côté."""
        results = []
        for i in range(window, len(ohlcv) - window):
            lo = ohlcv[i].get('low', 0)
            is_swing = True
            for j in range(1, window + 1):
                if ohlcv[i - j].get('low', 0) <= lo or ohlcv[i + j].get('low', 0) <= lo:
                    is_swing = False
                    break
            if is_swing:
                results.append({
                    'index': i,
                    'price': round(lo, 4),
                    'date': ohlcv[i].get('date', ''),
                })
        return results

    # ── Support / Resistance ─────────────────────────────────────────

    def _detect_support_resistance(self, ohlcv, swing_highs, swing_lows, current_price):
        """Clustering des pivots en niveaux S/R scorés."""
        if not swing_highs and not swing_lows:
            return {'levels': [], 'nearest_support': None, 'nearest_resistance': None}

        total_bars = len(ohlcv)

        # Combiner tous les pivots
        all_pivots = []
        for p in swing_highs:
            all_pivots.append({
                'price': p['price'], 'date': p['date'],
                'index': p['index'], 'pivot_type': 'high'
            })
        for p in swing_lows:
            all_pivots.append({
                'price': p['price'], 'date': p['date'],
                'index': p['index'], 'pivot_type': 'low'
            })

        # Trier par prix
        all_pivots.sort(key=lambda x: x['price'])

        # Clustering : fusionner les niveaux à <CLUSTER_PCT%
        clusters = []
        current_cluster = [all_pivots[0]]

        for i in range(1, len(all_pivots)):
            cluster_mean = sum(p['price'] for p in current_cluster) / len(current_cluster)
            if cluster_mean > 0 and abs(all_pivots[i]['price'] - cluster_mean) / cluster_mean * 100 <= CLUSTER_PCT:
                current_cluster.append(all_pivots[i])
            else:
                clusters.append(current_cluster)
                current_cluster = [all_pivots[i]]
        clusters.append(current_cluster)

        # Scorer chaque cluster
        levels = []
        for cluster in clusters:
            if not cluster:
                continue
            mean_price = sum(p['price'] for p in cluster) / len(cluster)
            touches = len(cluster)
            dates = [p['date'] for p in cluster if p['date']]
            indices = [p['index'] for p in cluster]

            # Bonus récence
            recency_bonus = 0
            if indices:
                latest_idx = max(indices)
                pct_position = latest_idx / total_bars if total_bars > 0 else 0
                if pct_position >= 0.90:
                    recency_bonus = 2
                elif pct_position >= 0.75:
                    recency_bonus = 1

            strength = touches * 2 + recency_bonus

            # Type S/R
            if current_price > 0:
                sr_type = 'support' if mean_price < current_price else 'resistance'
            else:
                sr_type = 'neutral'

            levels.append({
                'price': round(mean_price, 2),
                'type': sr_type,
                'strength': strength,
                'touches': touches,
                'first_touch': min(dates) if dates else '',
                'last_touch': max(dates) if dates else '',
            })

        # Trier par strength, garder top MAX_SR_LEVELS
        levels.sort(key=lambda x: x['strength'], reverse=True)
        levels = levels[:MAX_SR_LEVELS]

        # Nearest S/R
        nearest_support = None
        nearest_resistance = None
        if current_price > 0:
            supports = [l for l in levels if l['type'] == 'support']
            resistances = [l for l in levels if l['type'] == 'resistance']

            if supports:
                closest_s = min(supports, key=lambda l: abs(l['price'] - current_price))
                dist_pct = (closest_s['price'] - current_price) / current_price * 100
                nearest_support = {'price': closest_s['price'], 'distance_pct': round(dist_pct, 2)}

            if resistances:
                closest_r = min(resistances, key=lambda l: abs(l['price'] - current_price))
                dist_pct = (closest_r['price'] - current_price) / current_price * 100
                nearest_resistance = {'price': closest_r['price'], 'distance_pct': round(dist_pct, 2)}

        return {
            'levels': levels,
            'nearest_support': nearest_support,
            'nearest_resistance': nearest_resistance,
        }

    # ── Triangle detection ───────────────────────────────────────────

    def _detect_triangle(self, ohlcv, swing_highs, swing_lows):
        """Détection de triangle par régression linéaire sur les swing points."""
        empty = {
            'detected': False, 'type': None, 'type_label': None,
            'confidence': 0, 'upper_trendline': None, 'lower_trendline': None,
            'convergence_angle_deg': 0, 'apex_date': None,
            'bars_to_apex': None, 'breakout_bias': None, 'breakout_probability': 0,
        }

        if len(ohlcv) < 15:
            return empty

        # Limiter au lookback
        lookback_start = max(0, len(ohlcv) - TRIANGLE_LOOKBACK)

        # Filtrer les pivots dans la fenêtre
        highs_in_window = [h for h in swing_highs if h['index'] >= lookback_start]
        lows_in_window = [l for l in swing_lows if l['index'] >= lookback_start]

        if len(highs_in_window) < MIN_PIVOTS_TRIANGLE or len(lows_in_window) < MIN_PIVOTS_TRIANGLE:
            return empty

        # Régression linéaire sur les highs
        high_points = [(h['index'], h['price']) for h in highs_in_window]
        slope_h, intercept_h, r2_h = self._linear_regression(high_points)

        # Régression linéaire sur les lows
        low_points = [(l['index'], l['price']) for l in lows_in_window]
        slope_l, intercept_l, r2_l = self._linear_regression(low_points)

        if slope_h is None or slope_l is None:
            return empty

        # R² minimum
        if r2_h < MIN_R_SQUARED or r2_l < MIN_R_SQUARED:
            return empty

        # Normaliser les slopes par le prix moyen
        prices = [d.get('close', 0) for d in ohlcv[lookback_start:] if d.get('close')]
        if not prices:
            return empty
        mean_price = sum(prices) / len(prices)
        if mean_price <= 0:
            return empty

        slope_h_norm = slope_h / mean_price
        slope_l_norm = slope_l / mean_price

        # Classification
        pattern_type = None
        type_label = None
        breakout_bias = 'neutral'
        breakout_prob = 0.50

        if slope_h_norm < -SLOPE_ZERO_THRESH and slope_l_norm > SLOPE_ZERO_THRESH:
            pattern_type = 'symmetric'
            type_label = 'Triangle Symétrique'
            breakout_bias = 'neutral'
            breakout_prob = 0.53
        elif abs(slope_h_norm) <= SLOPE_ZERO_THRESH and slope_l_norm > SLOPE_ZERO_THRESH:
            pattern_type = 'ascending'
            type_label = 'Triangle Ascendant'
            breakout_bias = 'up'
            breakout_prob = 0.70
        elif slope_h_norm < -SLOPE_ZERO_THRESH and abs(slope_l_norm) <= SLOPE_ZERO_THRESH:
            pattern_type = 'descending'
            type_label = 'Triangle Descendant'
            breakout_bias = 'down'
            breakout_prob = 0.65
        elif slope_h_norm > SLOPE_ZERO_THRESH and slope_l_norm < -SLOPE_ZERO_THRESH:
            pattern_type = 'expanding'
            type_label = 'Mégaphone (Expanding)'
            breakout_bias = 'neutral'
            breakout_prob = 0.50
        else:
            # Pas de pattern clair
            return empty

        # Angle de convergence
        angle_h = math.degrees(math.atan(slope_h / mean_price * 100))
        angle_l = math.degrees(math.atan(slope_l / mean_price * 100))
        convergence_angle = abs(angle_h - angle_l)

        # Apex (intersection des deux trendlines)
        apex_bar = None
        apex_date = None
        bars_to_apex = None

        if abs(slope_h - slope_l) > 1e-10:
            apex_x = (intercept_l - intercept_h) / (slope_h - slope_l)
            last_bar = len(ohlcv) - 1
            bars_to_apex = int(apex_x - last_bar)

            if bars_to_apex < 0:
                # Apex dans le passé → lignes divergent maintenant
                if pattern_type != 'expanding':
                    return empty
            elif bars_to_apex > 200:
                # Triangle trop lâche
                bars_to_apex = None

            # Estimer la date de l'apex
            if bars_to_apex is not None and bars_to_apex > 0:
                try:
                    last_date = ohlcv[-1].get('date', '')
                    if last_date:
                        from datetime import timedelta
                        ld = datetime.strptime(last_date, '%Y-%m-%d')
                        # Approximation : 1 bar ≈ 1 jour ouvré ≈ 1.4 jours calendaires
                        apex_dt = ld + timedelta(days=int(bars_to_apex * 1.4))
                        apex_date = apex_dt.strftime('%Y-%m-%d')
                except Exception:
                    pass

        # Confidence
        confidence = self._compute_triangle_confidence(
            r2_h, r2_l, len(highs_in_window), len(lows_in_window), bars_to_apex)

        # Coordonnées des trendlines pour le rendu
        first_bar = lookback_start
        last_bar = len(ohlcv) - 1
        # Étendre de 10 bars au-delà des données
        extend_bar = last_bar + min(bars_to_apex or 15, 15)

        upper_trendline = {
            'start': {
                'time': ohlcv[first_bar].get('date', ''),
                'price': round(slope_h * first_bar + intercept_h, 2),
            },
            'end': {
                'time': ohlcv[last_bar].get('date', ''),
                'price': round(slope_h * last_bar + intercept_h, 2),
            },
        }
        lower_trendline = {
            'start': {
                'time': ohlcv[first_bar].get('date', ''),
                'price': round(slope_l * first_bar + intercept_l, 2),
            },
            'end': {
                'time': ohlcv[last_bar].get('date', ''),
                'price': round(slope_l * last_bar + intercept_l, 2),
            },
        }

        return {
            'detected': True,
            'type': pattern_type,
            'type_label': type_label,
            'confidence': round(confidence, 2),
            'upper_trendline': upper_trendline,
            'lower_trendline': lower_trendline,
            'convergence_angle_deg': round(convergence_angle, 1),
            'apex_date': apex_date,
            'bars_to_apex': bars_to_apex,
            'breakout_bias': breakout_bias,
            'breakout_probability': round(breakout_prob, 2),
            'r_squared': {'upper': round(r2_h, 3), 'lower': round(r2_l, 3)},
            'swing_points': {
                'highs': len(highs_in_window),
                'lows': len(lows_in_window),
            },
        }

    def _compute_triangle_confidence(self, r2_upper, r2_lower, n_highs, n_lows, bars_to_apex):
        """Score de confiance du triangle (0-1)."""
        base = (r2_upper + r2_lower) / 2
        pivot_bonus = min((n_highs + n_lows - 6) * 0.05, 0.20)
        apex_penalty = 0
        if bars_to_apex is not None and bars_to_apex > 50:
            apex_penalty = min((bars_to_apex - 50) * 0.005, 0.20)
        return max(min(base + pivot_bonus - apex_penalty, 0.95), 0.10)

    # ── Linear regression (manual) ───────────────────────────────────

    @staticmethod
    def _linear_regression(points):
        """Régression linéaire y = slope*x + intercept.

        Args:
            points: list[(x, y)]

        Returns:
            (slope, intercept, r_squared) ou (None, None, None) si impossible
        """
        n = len(points)
        if n < 2:
            return None, None, None

        sum_x = sum(p[0] for p in points)
        sum_y = sum(p[1] for p in points)
        sum_xy = sum(p[0] * p[1] for p in points)
        sum_x2 = sum(p[0] ** 2 for p in points)
        sum_y2 = sum(p[1] ** 2 for p in points)

        denom = n * sum_x2 - sum_x ** 2
        if abs(denom) < 1e-12:
            return None, None, None

        slope = (n * sum_xy - sum_x * sum_y) / denom
        intercept = (sum_y - slope * sum_x) / n

        # R² (coefficient de détermination)
        mean_y = sum_y / n
        ss_tot = sum((p[1] - mean_y) ** 2 for p in points)
        ss_res = sum((p[1] - (slope * p[0] + intercept)) ** 2 for p in points)

        r_squared = 1 - (ss_res / ss_tot) if ss_tot > 1e-12 else 0

        return slope, intercept, max(0, r_squared)

    # ── GAP Detection ──────────────────────────────────────────────

    def _detect_gaps(self, ohlcv, lookback=60):
        """Detecte les gaps de prix (up/down) et leur statut (comble ou ouvert).

        Gap Up  : low du jour > high de la veille (zone vide haussiere)
        Gap Down: high du jour < low de la veille (zone vide baissiere)

        ~80% des gaps finissent par se combler — un gap ouvert est une zone
        d'attraction magnetique pour le prix. Un gap non comble depuis longtemps
        signale une conviction directionnelle forte.

        Returns:
            dict avec all_gaps, recent_open (non combles), stats
        """
        if len(ohlcv) < 2:
            return {'all_gaps': [], 'recent_open': [], 'stats': {}}

        start = max(0, len(ohlcv) - lookback)
        gaps = []

        for i in range(max(start, 1), len(ohlcv)):
            prev = ohlcv[i - 1]
            curr = ohlcv[i]
            ph, pl = prev.get('high', 0), prev.get('low', 0)
            ch, cl = curr.get('high', 0), curr.get('low', 0)

            if ph == 0 or cl == 0:
                continue

            # Gap Up : low actuel au-dessus du high precedent
            if cl > ph and ph > 0:
                size_pct = (cl - ph) / ph * 100
                gaps.append({
                    'index': i,
                    'date': curr.get('date', ''),
                    'type': 'gap_up',
                    'gap_bottom': round(ph, 4),
                    'gap_top': round(cl, 4),
                    'size_pct': round(size_pct, 3),
                    'filled': False,
                    'fill_date': None,
                })

            # Gap Down : high actuel en-dessous du low precedent
            elif ch < pl and pl > 0:
                size_pct = (pl - ch) / pl * 100
                gaps.append({
                    'index': i,
                    'date': curr.get('date', ''),
                    'type': 'gap_down',
                    'gap_bottom': round(ch, 4),
                    'gap_top': round(pl, 4),
                    'size_pct': round(size_pct, 3),
                    'filled': False,
                    'fill_date': None,
                })

        # Verifier quels gaps sont combles
        for gap in gaps:
            for j in range(gap['index'] + 1, len(ohlcv)):
                candle = ohlcv[j]
                if gap['type'] == 'gap_up' and candle.get('low', 0) <= gap['gap_bottom']:
                    gap['filled'] = True
                    gap['fill_date'] = candle.get('date', '')
                    break
                elif gap['type'] == 'gap_down' and candle.get('high', 0) >= gap['gap_top']:
                    gap['filled'] = True
                    gap['fill_date'] = candle.get('date', '')
                    break

        open_gaps = [g for g in gaps if not g['filled']]
        total_up = sum(1 for g in gaps if g['type'] == 'gap_up')
        total_down = sum(1 for g in gaps if g['type'] == 'gap_down')
        filled = sum(1 for g in gaps if g['filled'])

        return {
            'all_gaps': gaps,
            'recent_open': open_gaps[-5:],  # 5 derniers gaps non combles
            'stats': {
                'total': len(gaps),
                'gap_up': total_up,
                'gap_down': total_down,
                'filled': filled,
                'open': len(open_gaps),
                'fill_rate': round(filled / len(gaps) * 100, 1) if gaps else 0,
            },
        }

    # ── Candlestick Patterns (Seq 8) ────────────────────────────────

    def _detect_candlestick_patterns(self, ohlcv, lookback=5):
        """Detecte les patterns de chandeliers japonais sur les N dernieres bougies.

        Patterns couverts (par ordre de fiabilite) :
        - Reversal : Hammer, Inverted Hammer, Shooting Star, Hanging Man
        - Engulfing : Bullish/Bearish Engulfing
        - Doji : Standard, Dragonfly, Gravestone
        - Continuation/Reversal : Harami, Morning Star, Evening Star
        - Force : Marubozu, Three White Soldiers, Three Black Crows

        Returns:
            dict avec patterns (list), trend_context, summary
        """
        if len(ohlcv) < 3:
            return {'patterns': [], 'trend_context': 'unknown', 'summary': ''}

        patterns = []
        n = len(ohlcv)
        end = n
        start = max(0, n - lookback)

        # Tendance courte (5 bougies) pour contextualiser
        closes_5 = [d.get('close', 0) for d in ohlcv[-min(5, n):]]
        if len(closes_5) >= 2 and closes_5[0] > 0:
            pct = (closes_5[-1] - closes_5[0]) / closes_5[0] * 100
            if pct > 1:
                trend_ctx = 'uptrend'
            elif pct < -1:
                trend_ctx = 'downtrend'
            else:
                trend_ctx = 'sideways'
        else:
            trend_ctx = 'unknown'

        for i in range(start, end):
            c = ohlcv[i]
            o, h, lo, cl = (c.get('open', 0), c.get('high', 0),
                            c.get('low', 0), c.get('close', 0))
            if h == 0 or lo == 0 or o == 0:
                continue

            body = abs(cl - o)
            full_range = h - lo
            if full_range < 1e-8:
                continue

            body_ratio = body / full_range
            upper_shadow = h - max(o, cl)
            lower_shadow = min(o, cl) - lo
            is_bull = cl >= o

            date = c.get('date', '')
            pos = i - start  # position dans la fenetre

            # --- Doji (body < 5% du range) ---
            if body_ratio < 0.05:
                if lower_shadow > upper_shadow * 2:
                    patterns.append(self._candle_entry(
                        'Dragonfly Doji', date, pos, 'bullish', 'high',
                        'Reversal haussier potentiel'))
                elif upper_shadow > lower_shadow * 2:
                    patterns.append(self._candle_entry(
                        'Gravestone Doji', date, pos, 'bearish', 'high',
                        'Reversal baissier potentiel'))
                else:
                    patterns.append(self._candle_entry(
                        'Doji', date, pos, 'neutral', 'medium',
                        'Indecision du marche'))

            # --- Hammer / Hanging Man (petit corps haut, longue meche basse) ---
            elif (body_ratio < 0.35
                  and lower_shadow >= body * 2
                  and upper_shadow < body * 0.5):
                if trend_ctx == 'downtrend':
                    patterns.append(self._candle_entry(
                        'Hammer', date, pos, 'bullish', 'high',
                        'Signal reversal haussier en bas de tendance'))
                else:
                    patterns.append(self._candle_entry(
                        'Hanging Man', date, pos, 'bearish', 'medium',
                        'Signal faiblesse en haut de tendance'))

            # --- Shooting Star / Inverted Hammer (petit corps bas, longue meche haute) ---
            elif (body_ratio < 0.35
                  and upper_shadow >= body * 2
                  and lower_shadow < body * 0.5):
                if trend_ctx == 'uptrend':
                    patterns.append(self._candle_entry(
                        'Shooting Star', date, pos, 'bearish', 'high',
                        'Signal reversal baissier en haut de tendance'))
                else:
                    patterns.append(self._candle_entry(
                        'Inverted Hammer', date, pos, 'bullish', 'medium',
                        'Signal reversal haussier potentiel'))

            # --- Marubozu (body > 90% du range, peu/pas de meches) ---
            elif body_ratio > 0.90:
                bias = 'bullish' if is_bull else 'bearish'
                patterns.append(self._candle_entry(
                    f'Marubozu {"haussier" if is_bull else "baissier"}',
                    date, pos, bias, 'high',
                    f'Force {"acheteuse" if is_bull else "vendeuse"} dominante'))

            # --- Patterns multi-bougies (i >= 1) ---
            if i >= 1:
                prev = ohlcv[i - 1]
                po, ph, plo, pcl = (prev.get('open', 0), prev.get('high', 0),
                                     prev.get('low', 0), prev.get('close', 0))
                prev_body = abs(pcl - po)
                prev_bull = pcl >= po

                # Engulfing (corps actuel englobe le corps precedent)
                if (prev_body > 0 and body > prev_body * 1.1
                        and not prev_bull and is_bull
                        and cl > po and o < pcl):
                    sig = 'critical' if trend_ctx == 'downtrend' else 'high'
                    patterns.append(self._candle_entry(
                        'Bullish Engulfing', date, pos, 'bullish', sig,
                        'Retournement haussier fort'))
                elif (prev_body > 0 and body > prev_body * 1.1
                      and prev_bull and not is_bull
                      and o > pcl and cl < po):
                    sig = 'critical' if trend_ctx == 'uptrend' else 'high'
                    patterns.append(self._candle_entry(
                        'Bearish Engulfing', date, pos, 'bearish', sig,
                        'Retournement baissier fort'))

                # Harami (corps actuel contenu dans le corps precedent)
                elif (prev_body > 0 and body < prev_body * 0.5
                      and min(o, cl) > min(po, pcl)
                      and max(o, cl) < max(po, pcl)):
                    if prev_bull and not is_bull:
                        patterns.append(self._candle_entry(
                            'Bearish Harami', date, pos, 'bearish', 'medium',
                            'Essoufflement haussier'))
                    elif not prev_bull and is_bull:
                        patterns.append(self._candle_entry(
                            'Bullish Harami', date, pos, 'bullish', 'medium',
                            'Essoufflement baissier'))

            # --- Triple patterns (i >= 2) ---
            if i >= 2:
                p1, p2 = ohlcv[i - 2], ohlcv[i - 1]
                c1_bull = p1.get('close', 0) >= p1.get('open', 0)
                c2_bull = p2.get('close', 0) >= p2.get('open', 0)
                c1_body = abs(p1.get('close', 0) - p1.get('open', 0))
                c2_body = abs(p2.get('close', 0) - p2.get('open', 0))

                # Three White Soldiers (3 haussieres consecutives, corps croissants)
                if (c1_bull and c2_bull and is_bull
                        and c2_body > c1_body * 0.8
                        and body > c2_body * 0.8
                        and p2.get('close', 0) > p1.get('close', 0)
                        and cl > p2.get('close', 0)):
                    patterns.append(self._candle_entry(
                        'Three White Soldiers', date, pos, 'bullish', 'critical',
                        'Forte pression acheteuse soutenue'))

                # Three Black Crows (3 baissieres consecutives)
                elif (not c1_bull and not c2_bull and not is_bull
                      and c2_body > c1_body * 0.8
                      and body > c2_body * 0.8
                      and p2.get('close', 0) < p1.get('close', 0)
                      and cl < p2.get('close', 0)):
                    patterns.append(self._candle_entry(
                        'Three Black Crows', date, pos, 'bearish', 'critical',
                        'Forte pression vendeuse soutenue'))

                # Morning Star (baissiere + petit corps + haussiere)
                elif (not c1_bull and c1_body > full_range * 0.3
                      and c2_body < c1_body * 0.3
                      and is_bull and body > c1_body * 0.5
                      and cl > (p1.get('open', 0) + p1.get('close', 0)) / 2):
                    patterns.append(self._candle_entry(
                        'Morning Star', date, pos, 'bullish', 'critical',
                        'Reversal haussier triple-bougie confirme'))

                # Evening Star (haussiere + petit corps + baissiere)
                elif (c1_bull and c1_body > full_range * 0.3
                      and c2_body < c1_body * 0.3
                      and not is_bull and body > c1_body * 0.5
                      and cl < (p1.get('open', 0) + p1.get('close', 0)) / 2):
                    patterns.append(self._candle_entry(
                        'Evening Star', date, pos, 'bearish', 'critical',
                        'Reversal baissier triple-bougie confirme'))

        # Dedup : garder le pattern le plus significatif par position
        seen = {}
        for p in patterns:
            key = p['position']
            if key not in seen or self._sig_rank(p['significance']) > self._sig_rank(seen[key]['significance']):
                seen[key] = p
        patterns = sorted(seen.values(), key=lambda x: -x['position'])

        # Summary
        bullish = sum(1 for p in patterns if p['bias'] == 'bullish')
        bearish = sum(1 for p in patterns if p['bias'] == 'bearish')
        summary = ''
        if patterns:
            top = patterns[0]
            summary = f"{top['name']} ({top['bias']}) detecte le {top['date']}"
            if bullish > bearish:
                summary += f" — biais haussier ({bullish}B/{bearish}S)"
            elif bearish > bullish:
                summary += f" — biais baissier ({bullish}B/{bearish}S)"

        return {
            'patterns': patterns,
            'trend_context': trend_ctx,
            'bullish_count': bullish,
            'bearish_count': bearish,
            'summary': summary,
        }

    @staticmethod
    def _candle_entry(name, date, position, bias, significance, description):
        return {
            'name': name,
            'date': date,
            'position': position,
            'bias': bias,
            'significance': significance,
            'description': description,
        }

    @staticmethod
    def _sig_rank(sig):
        return {'info': 0, 'medium': 1, 'high': 2, 'critical': 3}.get(sig, 0)

    # ── Volume Profile (Phase 3b) ──────────────────────────────────

    def _analyze_volume(self, ohlcv):
        """Analyse du volume : 5 dernières séances + moyenne 20j + tendance."""
        empty = {
            'last_5': [], 'avg_20': 0, 'avg_5': 0,
            'ratio_5_vs_20': 0, 'trend': 'stable', 'trend_label': 'Stable',
        }

        if len(ohlcv) < 5:
            return empty

        # Dernières 5 séances avec détail
        last_5 = []
        for d in ohlcv[-5:]:
            vol = d.get('volume', 0) or 0
            chg = d.get('close', 0) - d.get('open', 0)
            last_5.append({
                'date': d.get('date', ''),
                'volume': vol,
                'direction': 'up' if chg >= 0 else 'down',
            })

        # Moyenne 20 jours
        vols_20 = [d.get('volume', 0) or 0 for d in ohlcv[-min(20, len(ohlcv)):]]
        avg_20 = sum(vols_20) / len(vols_20) if vols_20 else 0

        # Moyenne 5 dernières séances
        vols_5 = [d.get('volume', 0) or 0 for d in ohlcv[-5:]]
        avg_5 = sum(vols_5) / len(vols_5) if vols_5 else 0

        # Ratio 5j vs 20j
        ratio = round(avg_5 / avg_20, 2) if avg_20 > 0 else 0

        # Tendance volume (croissant/décroissant sur 5 séances)
        if len(vols_5) >= 3:
            first_half = sum(vols_5[:2]) / 2
            second_half = sum(vols_5[-2:]) / 2
            if first_half > 0:
                vol_change = (second_half - first_half) / first_half
                if vol_change > 0.20:
                    trend = 'expanding'
                    trend_label = 'En expansion'
                elif vol_change < -0.20:
                    trend = 'contracting'
                    trend_label = 'En contraction'
                else:
                    trend = 'stable'
                    trend_label = 'Stable'
            else:
                trend = 'stable'
                trend_label = 'Stable'
        else:
            trend = 'stable'
            trend_label = 'Stable'

        return {
            'last_5': last_5,
            'avg_20': round(avg_20),
            'avg_5': round(avg_5),
            'ratio_5_vs_20': ratio,
            'trend': trend,
            'trend_label': trend_label,
        }

    # ── Trendlines (Phase 3) ────────────────────────────────────────

    def _detect_trendlines(self, ohlcv, swing_highs, swing_lows, current_price):
        """Détection de trendlines pivot-to-pivot (uptrend + downtrend)."""
        empty_trend = {
            'valid': False, 'start': None, 'end': None,
            'slope_pct_per_bar': 0, 'touches': 0, 'strength': 0,
            'price_position': None,
        }
        result = {
            'uptrend': dict(empty_trend),
            'downtrend': dict(empty_trend),
            'direction': 'sideways',
            'direction_label': 'Latéral',
        }

        if len(ohlcv) < 15 or current_price <= 0:
            return result

        total_bars = len(ohlcv)

        # ── Uptrend : best pair of swing lows with positive slope ──
        if len(swing_lows) >= 2:
            best_up = self._best_trendline_pair(
                swing_lows, ohlcv, total_bars, direction='up')
            if best_up:
                result['uptrend'] = best_up
                # Price position relative to uptrend line
                slope = best_up['_slope']
                intercept = best_up['_intercept']
                line_price = slope * (total_bars - 1) + intercept
                result['uptrend']['price_position'] = 'above' if current_price > line_price else 'below'
                # Remove internal keys
                result['uptrend'].pop('_slope', None)
                result['uptrend'].pop('_intercept', None)

        # ── Downtrend : best pair of swing highs with negative slope ──
        if len(swing_highs) >= 2:
            best_down = self._best_trendline_pair(
                swing_highs, ohlcv, total_bars, direction='down')
            if best_down:
                result['downtrend'] = best_down
                slope = best_down['_slope']
                intercept = best_down['_intercept']
                line_price = slope * (total_bars - 1) + intercept
                result['downtrend']['price_position'] = 'above' if current_price > line_price else 'below'
                result['downtrend'].pop('_slope', None)
                result['downtrend'].pop('_intercept', None)

        # ── Direction ──
        up_valid = result['uptrend']['valid']
        down_valid = result['downtrend']['valid']
        up_above = result['uptrend'].get('price_position') == 'above'
        down_below = result['downtrend'].get('price_position') == 'below'

        if up_valid and up_above and not (down_valid and down_below):
            result['direction'] = 'up'
            result['direction_label'] = 'Tendance Haussière'
        elif down_valid and down_below and not (up_valid and up_above):
            result['direction'] = 'down'
            result['direction_label'] = 'Tendance Baissière'
        else:
            result['direction'] = 'sideways'
            result['direction_label'] = 'Latéral'

        return result

    def _best_trendline_pair(self, pivots, ohlcv, total_bars, direction='up'):
        """Trouve la meilleure paire de pivots pour une trendline.

        Args:
            pivots: swing lows (for uptrend) or swing highs (for downtrend)
            direction: 'up' (positive slope) or 'down' (negative slope)
        Returns:
            dict or None
        """
        best = None
        best_score = -1

        # Limiter aux pivots récents (dernier 80% des données)
        min_idx = int(total_bars * 0.2)
        recent_pivots = [p for p in pivots if p['index'] >= min_idx]
        if len(recent_pivots) < 2:
            recent_pivots = pivots[-max(2, len(pivots)):]

        for i in range(len(recent_pivots)):
            for j in range(i + 1, len(recent_pivots)):
                p1, p2 = recent_pivots[i], recent_pivots[j]
                idx1, idx2 = p1['index'], p2['index']
                price1, price2 = p1['price'], p2['price']

                if idx1 == idx2:
                    continue

                slope = (price2 - price1) / (idx2 - idx1)
                intercept = price1 - slope * idx1

                # Vérifier la direction
                mean_price = (price1 + price2) / 2
                if mean_price <= 0:
                    continue
                slope_norm = slope / mean_price

                if direction == 'up' and slope_norm < 0:
                    continue
                if direction == 'down' and slope_norm > 0:
                    continue

                # Compter les touches (autres pivots proches de la ligne)
                touches = 0
                for k, p in enumerate(recent_pivots):
                    if k == i or k == j:
                        touches += 1
                        continue
                    expected = slope * p['index'] + intercept
                    if expected > 0 and abs(p['price'] - expected) / expected * 100 <= TRENDLINE_TOUCH_PCT:
                        touches += 1

                if touches < 2:
                    continue

                # Score : touches + bonus durée + bonus récence
                span = abs(idx2 - idx1)
                duration_bonus = min(span / total_bars * 3, 2.0)
                recency_bonus = 1.0 if max(idx1, idx2) > total_bars * 0.7 else 0
                score = touches * 2 + duration_bonus + recency_bonus

                if score > best_score:
                    best_score = score
                    # Extend line 10 bars beyond data
                    extend_idx = min(total_bars - 1 + 10, total_bars + 15)
                    end_price = slope * extend_idx + intercept

                    # Find dates
                    start_date = ohlcv[min(idx1, idx2)].get('date', '')
                    end_date = ohlcv[total_bars - 1].get('date', '')

                    best = {
                        'valid': True,
                        'start': {'time': start_date, 'price': round(price1 if idx1 < idx2 else price2, 2)},
                        'end': {'time': end_date, 'price': round(slope * (total_bars - 1) + intercept, 2)},
                        'slope_pct_per_bar': round(slope_norm * 100, 4),
                        'touches': touches,
                        'strength': round(best_score),
                        'price_position': None,
                        '_slope': slope,
                        '_intercept': intercept,
                    }

        return best

    # ── Fibonacci Retracement (Phase 3) ──────────────────────────────

    def _detect_fibonacci(self, ohlcv, swing_highs, swing_lows, current_price):
        """Fibonacci retracement entre swing high/low les plus significatifs."""
        empty = {
            'valid': False,
            'swing_high': None, 'swing_low': None,
            'direction': None, 'levels': [], 'current_level': None,
            'nearest_fib': None,
        }

        if len(ohlcv) < 15 or current_price <= 0:
            return empty

        # Fenêtre : dernières 60 bougies (ou toutes si moins)
        lookback_start = max(0, len(ohlcv) - TRIANGLE_LOOKBACK)

        highs_in = [h for h in swing_highs if h['index'] >= lookback_start]
        lows_in = [l for l in swing_lows if l['index'] >= lookback_start]

        if not highs_in or not lows_in:
            return empty

        # Prendre le swing high le plus haut et le swing low le plus bas
        sh = max(highs_in, key=lambda h: h['price'])
        sl = min(lows_in, key=lambda l: l['price'])

        high_price = sh['price']
        low_price = sl['price']

        if high_price <= low_price or high_price <= 0:
            return empty

        diff = high_price - low_price

        # Direction : le plus récent détermine le sens du mouvement
        # Si high est plus récent → mouvement baissier (retracement d'une hausse puis chute)
        # Si low est plus récent → mouvement haussier (retracement d'une baisse puis hausse)
        if sh['index'] > sl['index']:
            direction = 'down'  # Le prix a monté puis redescend
        else:
            direction = 'up'    # Le prix a baissé puis remonte

        # Calculer les niveaux
        levels = []
        for ratio, label in zip(FIB_RATIOS, FIB_LABELS):
            if direction == 'up':
                # Retracement d'une baisse : niveaux du bas vers le haut
                price = low_price + diff * ratio
            else:
                # Retracement d'une hausse : niveaux du haut vers le bas
                price = high_price - diff * ratio

            levels.append({
                'ratio': ratio,
                'price': round(price, 2),
                'label': label,
            })

        # Déterminer dans quel intervalle Fibonacci se situe le prix
        sorted_levels = sorted(levels, key=lambda l: l['price'])
        current_level = None
        for k in range(len(sorted_levels) - 1):
            if sorted_levels[k]['price'] <= current_price <= sorted_levels[k + 1]['price']:
                current_level = f"{sorted_levels[k]['label']}-{sorted_levels[k + 1]['label']}"
                break

        if current_level is None:
            if current_price < sorted_levels[0]['price']:
                current_level = f"< {sorted_levels[0]['label']}"
            else:
                current_level = f"> {sorted_levels[-1]['label']}"

        # Niveau Fibonacci le plus proche
        nearest = min(levels, key=lambda l: abs(l['price'] - current_price))
        distance_pct = (current_price - nearest['price']) / current_price * 100 if current_price > 0 else 0

        return {
            'valid': True,
            'swing_high': {'price': round(high_price, 2), 'date': sh['date']},
            'swing_low': {'price': round(low_price, 2), 'date': sl['date']},
            'direction': direction,
            'levels': levels,
            'current_level': current_level,
            'nearest_fib': {
                'ratio': nearest['ratio'],
                'price': nearest['price'],
                'label': nearest['label'],
                'distance_pct': round(distance_pct, 2),
            },
        }

    # ── Composite score ──────────────────────────────────────────────

    def _compute_composite_score(self, sr_data, triangle_data, current_price,
                                 trendline_data=None, fibonacci_data=None,
                                 volume_data=None):
        """Score technique composite 0-100 + severity."""
        score = 0

        # Proximité S/R
        if sr_data.get('nearest_support'):
            dist = abs(sr_data['nearest_support']['distance_pct'])
            if dist < 0.5:
                score += 30
            elif dist < 1.0:
                score += 20
            elif dist < 2.0:
                score += 10

        if sr_data.get('nearest_resistance'):
            dist = abs(sr_data['nearest_resistance']['distance_pct'])
            if dist < 0.5:
                score += 25
            elif dist < 1.0:
                score += 15
            elif dist < 2.0:
                score += 8

        # Triangle
        if triangle_data.get('detected'):
            conf = triangle_data.get('confidence', 0)
            score += int(conf * 40)  # max +38

            bars = triangle_data.get('bars_to_apex')
            if bars is not None and bars < 10:
                score += 15
            elif bars is not None and bars < 20:
                score += 8

        # Congestion S/R (plusieurs niveaux proches)
        levels = sr_data.get('levels', [])
        if len(levels) >= 3 and current_price > 0:
            close_levels = [l for l in levels
                            if abs(l['price'] - current_price) / current_price * 100 < 3]
            if len(close_levels) >= 3:
                score += 10

        # Trendline (Phase 3)
        if trendline_data:
            for trend_key in ('uptrend', 'downtrend'):
                trend = trendline_data.get(trend_key, {})
                if trend.get('valid'):
                    score += min(trend.get('touches', 0) * 3, 12)
                    # Bonus si prix teste la trendline
                    if trend.get('end') and current_price > 0:
                        line_price = trend['end']['price']
                        dist_pct = abs(current_price - line_price) / current_price * 100
                        if dist_pct < 0.5:
                            score += 8  # prix sur la trendline

        # Fibonacci (Phase 3)
        if fibonacci_data and fibonacci_data.get('valid'):
            nearest = fibonacci_data.get('nearest_fib', {})
            dist = abs(nearest.get('distance_pct', 100))
            if dist < 0.5:
                score += 10  # prix exactement sur un niveau Fib
            elif dist < 1.0:
                score += 5
            # Bonus golden ratio (61.8%)
            if nearest.get('ratio') == 0.618 and dist < 1.5:
                score += 5

        # Volume (Phase 3b)
        if volume_data:
            ratio = volume_data.get('ratio_5_vs_20', 1.0)
            if ratio >= 1.5:
                score += 8  # volume en forte hausse vs moyenne
            elif ratio <= 0.5:
                score += 5  # volume anormalement bas (atonie)

        score = min(score, 100)

        # Severity
        if score >= 81:
            severity = 'critical'
        elif score >= 56:
            severity = 'high'
        elif score >= 31:
            severity = 'medium'
        else:
            severity = 'info'

        return score, severity

    # ── Signal generation ────────────────────────────────────────────

    def _generate_signals(self, sr_data, triangle_data, current_price,
                          trendline_data=None, fibonacci_data=None,
                          volume_data=None):
        """Génère la liste des signaux techniques."""
        signals = []

        # S/R proximity
        if sr_data.get('nearest_support'):
            dist = sr_data['nearest_support']['distance_pct']
            price = sr_data['nearest_support']['price']
            if abs(dist) < 2:
                sev = 'high' if abs(dist) < 0.5 else ('medium' if abs(dist) < 1 else 'info')
                signals.append({
                    'code': 'NEAR_SUPPORT',
                    'text': f"Prix à {abs(dist):.1f}% du support {price:,.0f}",
                    'severity': sev,
                })

        if sr_data.get('nearest_resistance'):
            dist = sr_data['nearest_resistance']['distance_pct']
            price = sr_data['nearest_resistance']['price']
            if abs(dist) < 2:
                sev = 'high' if abs(dist) < 0.5 else ('medium' if abs(dist) < 1 else 'info')
                signals.append({
                    'code': 'NEAR_RESISTANCE',
                    'text': f"Prix à {abs(dist):.1f}% de la résistance {price:,.0f}",
                    'severity': sev,
                })

        # Breakout signals
        levels = sr_data.get('levels', [])
        if levels and current_price > 0:
            resistances = [l for l in levels if l['type'] == 'resistance']
            supports = [l for l in levels if l['type'] == 'support']

            if resistances and all(current_price > r['price'] for r in resistances):
                signals.append({
                    'code': 'SR_BREAKOUT_ABOVE',
                    'text': "Prix au-dessus de toutes les résistances détectées",
                    'severity': 'high',
                })
            if supports and all(current_price < s['price'] for s in supports):
                signals.append({
                    'code': 'SR_BREAKOUT_BELOW',
                    'text': "Prix en-dessous de tous les supports détectés",
                    'severity': 'high',
                })

        # Congestion
        if len(levels) >= 3 and current_price > 0:
            close_levels = [l for l in levels
                            if abs(l['price'] - current_price) / current_price * 100 < 3]
            if len(close_levels) >= 3:
                signals.append({
                    'code': 'SR_CONGESTION',
                    'text': f"{len(close_levels)} niveaux S/R dans une zone de 3%",
                    'severity': 'medium',
                })

        # Triangle
        if triangle_data.get('detected'):
            t_type = triangle_data.get('type', '')
            t_label = triangle_data.get('type_label', '')
            bars = triangle_data.get('bars_to_apex')
            conf = triangle_data.get('confidence', 0)
            bias = triangle_data.get('breakout_bias', 'neutral')

            code = f"TRIANGLE_{t_type.upper()}" if t_type else 'TRIANGLE_DETECTED'
            sev = 'high' if conf >= 0.7 else 'medium'

            text = f"{t_label} détecté (confiance {conf:.0%})"
            if bars is not None:
                text += f", apex dans ~{bars} séances"
            if bias != 'neutral':
                direction = 'haussier' if bias == 'up' else 'baissier'
                text += f", biais {direction}"

            signals.append({'code': code, 'text': text, 'severity': sev})

            if bars is not None and bars < 5:
                signals.append({
                    'code': 'TRIANGLE_APEX_IMMINENT',
                    'text': f"Apex du triangle dans <5 séances — breakout imminent",
                    'severity': 'critical',
                })

        # Trendlines (Phase 3)
        if trendline_data:
            for trend_key, label, code_prefix in [
                ('uptrend', 'haussière', 'UPTREND'),
                ('downtrend', 'baissière', 'DOWNTREND')
            ]:
                trend = trendline_data.get(trend_key, {})
                if not trend.get('valid'):
                    continue

                touches = trend.get('touches', 0)
                strength = trend.get('strength', 0)
                sev = 'high' if strength >= 6 else 'medium'

                signals.append({
                    'code': f'{code_prefix}_VALID',
                    'text': f"Tendance {label} ({touches} touches, force {strength})",
                    'severity': sev,
                })

                # Test de la trendline (prix proche)
                if trend.get('end') and current_price > 0:
                    line_price = trend['end']['price']
                    dist_pct = abs(current_price - line_price) / current_price * 100
                    if dist_pct < 0.5:
                        signals.append({
                            'code': 'TREND_TEST',
                            'text': f"Prix teste la trendline {label} ({line_price:,.0f})",
                            'severity': 'high',
                        })
                    # Cassure
                    pos = trend.get('price_position')
                    if trend_key == 'uptrend' and pos == 'below':
                        signals.append({
                            'code': 'TREND_BREAK',
                            'text': f"Cassure de la trendline haussière — signal baissier",
                            'severity': 'critical',
                        })
                    elif trend_key == 'downtrend' and pos == 'above':
                        signals.append({
                            'code': 'TREND_BREAK',
                            'text': f"Cassure de la trendline baissière — signal haussier",
                            'severity': 'critical',
                        })

        # Fibonacci (Phase 3)
        if fibonacci_data and fibonacci_data.get('valid'):
            nearest = fibonacci_data.get('nearest_fib', {})
            dist = abs(nearest.get('distance_pct', 100))
            fib_label = nearest.get('label', '')
            fib_price = nearest.get('price', 0)
            fib_ratio = nearest.get('ratio', 0)

            if dist < 1.5:
                # Golden ratio spécial
                if fib_ratio == 0.618:
                    signals.append({
                        'code': 'FIB_GOLDEN',
                        'text': f"Prix au ratio d'or 61.8% ({fib_price:,.0f}) — niveau clé",
                        'severity': 'high',
                    })
                elif fib_ratio in (0.382, 0.5, 0.786):
                    signals.append({
                        'code': 'FIB_LEVEL_NEAR',
                        'text': f"Prix à {dist:.1f}% du Fibonacci {fib_label} ({fib_price:,.0f})",
                        'severity': 'medium',
                    })

        # Volume (Phase 3b)
        if volume_data:
            ratio = volume_data.get('ratio_5_vs_20', 1.0)
            trend = volume_data.get('trend', 'stable')
            avg_5 = volume_data.get('avg_5', 0)

            if ratio >= 1.5:
                signals.append({
                    'code': 'VOLUME_SURGE',
                    'text': f"Volume 5j {ratio:.1f}x la moyenne 20j ({avg_5:,.0f}/j) — activité intense",
                    'severity': 'high',
                })
            elif ratio <= 0.5:
                signals.append({
                    'code': 'VOLUME_DRY',
                    'text': f"Volume 5j à {ratio:.1f}x la moyenne 20j ({avg_5:,.0f}/j) — atonie",
                    'severity': 'medium',
                })

            if trend == 'expanding':
                signals.append({
                    'code': 'VOLUME_EXPANDING',
                    'text': f"Volume en expansion sur 5 séances",
                    'severity': 'info',
                })
            elif trend == 'contracting':
                signals.append({
                    'code': 'VOLUME_CONTRACTING',
                    'text': f"Volume en contraction sur 5 séances",
                    'severity': 'info',
                })

        return signals

    # ── Narrative generation (Phase 4) ─────────────────────────────────

    def _generate_narrative(self, sr_data, triangle_data, trendline_data,
                            fibonacci_data, volume_data, score, severity,
                            signals, current_price):
        """Génère un narratif interprétatif court (2-4 phrases) combinant
        géométrie, volume et dynamique directionnelle.

        Principes:
        - Triangle isocèle = stabilité / équilibre des forces
        - Largeur du triangle = horizon prospectif (nombre de séances avant apex)
        - Volume contextualise la conviction : expansion = mouvement crédible,
          contraction = mouvement suspect
        - Trendlines + Fibonacci = dynamique directionnelle
        """
        parts = []

        # ── 1. Dynamique directionnelle (trendlines)
        direction = 'latéral'
        if trendline_data:
            td_dir = trendline_data.get('direction', 'sideways')
            if td_dir == 'up':
                direction = 'haussier'
                trend = trendline_data.get('uptrend', {})
                touches = trend.get('touches', 0)
                parts.append(f"Tendance haussière confirmée ({touches} touches)")
            elif td_dir == 'down':
                direction = 'baissier'
                trend = trendline_data.get('downtrend', {})
                touches = trend.get('touches', 0)
                parts.append(f"Tendance baissière active ({touches} touches)")
            else:
                parts.append("Marché en phase latérale")

        # ── 2. Triangle (géométrie = structure prospective)
        if triangle_data and triangle_data.get('detected'):
            t_type = triangle_data.get('type', '')
            bars = triangle_data.get('bars_to_apex')
            conf = triangle_data.get('confidence', 0)
            bias = triangle_data.get('breakout_bias', 'neutral')
            angle = triangle_data.get('convergence_angle_deg', 0)

            if t_type == 'symmetrical':
                # Isocèle = forces en équilibre
                tri_text = "triangle symétrique (forces en équilibre)"
            elif t_type == 'ascending':
                tri_text = "triangle ascendant (pression acheteuse croissante)"
            elif t_type == 'descending':
                tri_text = "triangle descendant (pression vendeuse dominante)"
            else:
                tri_text = f"figure de compression ({t_type})"

            # Horizon prospectif basé sur la largeur (bars_to_apex)
            if bars is not None:
                if bars <= 3:
                    horizon = "résolution imminente (≤3 séances)"
                elif bars <= 10:
                    horizon = f"résolution à court terme (~{bars} séances)"
                else:
                    horizon = f"horizon élargi (~{bars} séances avant décision)"
                parts.append(f"Compression en {tri_text} — {horizon}")
            else:
                parts.append(f"Compression en {tri_text}")

            # Biais directionnel du triangle
            if bias == 'up' and direction != 'haussier':
                parts.append("Biais haussier probable sur la sortie")
            elif bias == 'down' and direction != 'baissier':
                parts.append("Biais baissier probable sur la sortie")

        # ── 3. Fibonacci (position dans le retracement)
        if fibonacci_data and fibonacci_data.get('valid'):
            nearest = fibonacci_data.get('nearest_fib', {})
            fib_label = nearest.get('label', '')
            dist = abs(nearest.get('distance_pct', 100))
            fib_ratio = nearest.get('ratio', 0)

            if dist < 1.5:
                if fib_ratio == 0.618:
                    parts.append(f"Prix au ratio d'or (61.8%) — niveau décisif")
                elif fib_ratio in (0.382, 0.5):
                    parts.append(f"Retracement au niveau {fib_label} — zone de réaction")

        # ── 4. Volume (contextualise la crédibilité du mouvement)
        if volume_data and volume_data.get('avg_5', 0) > 0:
            ratio = volume_data.get('ratio_5_vs_20', 1.0)
            vol_trend = volume_data.get('trend', 'stable')

            if ratio >= 2.0:
                vol_text = f"Volume exceptionnel ({ratio:.1f}x la moyenne) — forte conviction"
            elif ratio >= 1.5:
                vol_text = f"Volume en expansion ({ratio:.1f}x) — mouvement soutenu"
            elif ratio <= 0.5:
                vol_text = "Volume atone — mouvement actuel fragile, susceptible de reversal"
            elif ratio <= 0.7 and vol_trend == 'contracting':
                vol_text = "Volume en assèchement — attente de catalyseur"
            else:
                vol_text = None

            if vol_text:
                parts.append(vol_text)
            else:
                # Contextualisation implicite selon la direction
                if direction == 'haussier' and vol_trend == 'expanding':
                    parts.append("Volume accompagne la hausse — mouvement crédible")
                elif direction == 'haussier' and vol_trend == 'contracting':
                    parts.append("Hausse sur volume décroissant — essoufflement possible")
                elif direction == 'baissier' and vol_trend == 'expanding':
                    parts.append("Pression vendeuse avec volume croissant — poursuite probable")
                elif direction == 'baissier' and vol_trend == 'contracting':
                    parts.append("Baisse sur volume décroissant — capitulation en cours ou rebond proche")

        # ── 5. Support/Résistance (zones clés)
        sr_parts = []
        if sr_data.get('nearest_support'):
            s = sr_data['nearest_support']
            d = abs(s['distance_pct'])
            if d < 2:
                sr_parts.append(f"support à {s['price']:,.0f} ({d:.1f}%)")
        if sr_data.get('nearest_resistance'):
            r = sr_data['nearest_resistance']
            d = abs(r['distance_pct'])
            if d < 2:
                sr_parts.append(f"résistance à {r['price']:,.0f} ({d:.1f}%)")

        if sr_parts:
            parts.append(f"Zones proches : {', '.join(sr_parts)}")

        # ── 6. Conclusion (score + synthèse)
        if score >= 81:
            parts.append("⚠ Configuration technique critique — décision de marché imminente")
        elif score >= 56:
            parts.append("Tension technique élevée — surveiller les signaux de rupture")

        narrative = '. '.join(parts) + '.' if parts else ''
        return narrative

    # ── Empty result ─────────────────────────────────────────────────

    @staticmethod
    def _empty_result():
        return {
            'support_resistance': {
                'levels': [],
                'nearest_support': None,
                'nearest_resistance': None,
            },
            'triangle': {
                'detected': False, 'type': None, 'type_label': None,
                'confidence': 0, 'upper_trendline': None, 'lower_trendline': None,
                'convergence_angle_deg': 0, 'apex_date': None,
                'bars_to_apex': None, 'breakout_bias': None, 'breakout_probability': 0,
            },
            'trendlines': {
                'uptrend': {'valid': False},
                'downtrend': {'valid': False},
                'direction': 'sideways',
                'direction_label': 'Latéral',
            },
            'fibonacci': {
                'valid': False,
                'swing_high': None, 'swing_low': None,
                'direction': None, 'levels': [], 'current_level': None,
                'nearest_fib': None,
            },
            'volume_profile': {
                'last_5': [], 'avg_20': 0, 'avg_5': 0,
                'ratio_5_vs_20': 0, 'trend': 'stable', 'trend_label': 'Stable',
            },
            'score': 0,
            'severity': 'info',
            'signals': [],
            'narrative': '',
            'computed_at': datetime.utcnow().isoformat(),
        }
