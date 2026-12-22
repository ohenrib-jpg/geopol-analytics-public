"""
Module d'Indicateurs Techniques Universels
Compatible avec toutes les sources de données (yFinance, AKShare, etc.)
Calculs: RSI, MACD, MA, Bollinger Bands, ATR, Stochastic, etc.

Inspiré de pythonstock/stock mais adapté à un contexte multi-marchés
"""

import pandas as pd
import numpy as np
from typing import Dict, Any, Optional, Tuple
import logging

logger = logging.getLogger(__name__)


class TechnicalIndicators:
    """
    Classe pour calculer les indicateurs techniques
    Agnostique de la source de données
    """

    @staticmethod
    def calculate_sma(data: pd.Series, period: int) -> pd.Series:
        """
        Simple Moving Average (Moyenne Mobile Simple)

        Args:
            data: Série de prix (généralement 'close')
            period: Période (ex: 20, 50, 200)

        Returns:
            Série avec la SMA
        """
        return data.rolling(window=period).mean()

    @staticmethod
    def calculate_ema(data: pd.Series, period: int) -> pd.Series:
        """
        Exponential Moving Average (Moyenne Mobile Exponentielle)

        Args:
            data: Série de prix
            period: Période

        Returns:
            Série avec l'EMA
        """
        return data.ewm(span=period, adjust=False).mean()

    @staticmethod
    def calculate_rsi(data: pd.Series, period: int = 14) -> pd.Series:
        """
        Relative Strength Index

        Args:
            data: Série de prix de clôture
            period: Période (défaut 14)

        Returns:
            Série avec le RSI (0-100)
        """
        delta = data.diff()

        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)

        avg_gain = gain.rolling(window=period).mean()
        avg_loss = loss.rolling(window=period).mean()

        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        return rsi

    @staticmethod
    def calculate_macd(data: pd.Series,
                      fast_period: int = 12,
                      slow_period: int = 26,
                      signal_period: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """
        Moving Average Convergence Divergence

        Args:
            data: Série de prix
            fast_period: Période EMA rapide (défaut 12)
            slow_period: Période EMA lente (défaut 26)
            signal_period: Période ligne de signal (défaut 9)

        Returns:
            Tuple (macd_line, signal_line, histogram)
        """
        ema_fast = data.ewm(span=fast_period, adjust=False).mean()
        ema_slow = data.ewm(span=slow_period, adjust=False).mean()

        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal_period, adjust=False).mean()
        histogram = macd_line - signal_line

        return macd_line, signal_line, histogram

    @staticmethod
    def calculate_bollinger_bands(data: pd.Series,
                                  period: int = 20,
                                  std_dev: float = 2.0) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """
        Bollinger Bands (Bandes de Bollinger)

        Args:
            data: Série de prix
            period: Période (défaut 20)
            std_dev: Nombre d'écarts-types (défaut 2)

        Returns:
            Tuple (upper_band, middle_band, lower_band)
        """
        middle_band = data.rolling(window=period).mean()
        std = data.rolling(window=period).std()

        upper_band = middle_band + (std * std_dev)
        lower_band = middle_band - (std * std_dev)

        return upper_band, middle_band, lower_band

    @staticmethod
    def calculate_atr(high: pd.Series, low: pd.Series, close: pd.Series,
                      period: int = 14) -> pd.Series:
        """
        Average True Range (Mesure de volatilité)

        Args:
            high: Série des prix les plus hauts
            low: Série des prix les plus bas
            close: Série des prix de clôture
            period: Période (défaut 14)

        Returns:
            Série avec l'ATR
        """
        high_low = high - low
        high_close = np.abs(high - close.shift())
        low_close = np.abs(low - close.shift())

        true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = true_range.rolling(window=period).mean()

        return atr

    @staticmethod
    def calculate_stochastic(high: pd.Series, low: pd.Series, close: pd.Series,
                            period: int = 14,
                            smooth_k: int = 3,
                            smooth_d: int = 3) -> Tuple[pd.Series, pd.Series]:
        """
        Stochastic Oscillator

        Args:
            high: Série des prix les plus hauts
            low: Série des prix les plus bas
            close: Série des prix de clôture
            period: Période (défaut 14)
            smooth_k: Lissage %K (défaut 3)
            smooth_d: Lissage %D (défaut 3)

        Returns:
            Tuple (%K, %D)
        """
        lowest_low = low.rolling(window=period).min()
        highest_high = high.rolling(window=period).max()

        stoch_k = 100 * (close - lowest_low) / (highest_high - lowest_low)
        stoch_k = stoch_k.rolling(window=smooth_k).mean()  # Lissage
        stoch_d = stoch_k.rolling(window=smooth_d).mean()

        return stoch_k, stoch_d

    @staticmethod
    def calculate_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
        """
        Calcule TOUS les indicateurs techniques sur un DataFrame

        Args:
            df: DataFrame avec colonnes: open, high, low, close, volume

        Returns:
            DataFrame enrichi avec tous les indicateurs
        """
        try:
            result = df.copy()

            # Vérifier colonnes requises
            required = ['close']
            if not all(col in df.columns for col in required):
                logger.error(f"Missing required columns. Required: {required}, Got: {df.columns.tolist()}")
                return df

            close = df['close']

            # Moyennes mobiles
            result['SMA_20'] = TechnicalIndicators.calculate_sma(close, 20)
            result['SMA_50'] = TechnicalIndicators.calculate_sma(close, 50)
            result['SMA_200'] = TechnicalIndicators.calculate_sma(close, 200)

            result['EMA_12'] = TechnicalIndicators.calculate_ema(close, 12)
            result['EMA_26'] = TechnicalIndicators.calculate_ema(close, 26)

            # RSI
            result['RSI_14'] = TechnicalIndicators.calculate_rsi(close, 14)

            # MACD
            macd, signal, hist = TechnicalIndicators.calculate_macd(close)
            result['MACD'] = macd
            result['MACD_Signal'] = signal
            result['MACD_Hist'] = hist

            # Bollinger Bands
            if len(df) >= 20:
                upper, middle, lower = TechnicalIndicators.calculate_bollinger_bands(close)
                result['BB_Upper'] = upper
                result['BB_Middle'] = middle
                result['BB_Lower'] = lower

            # Indicateurs nécessitant high/low
            if all(col in df.columns for col in ['high', 'low']):
                high = df['high']
                low = df['low']

                # ATR
                if len(df) >= 14:
                    result['ATR_14'] = TechnicalIndicators.calculate_atr(high, low, close, 14)

                # Stochastic
                if len(df) >= 14:
                    stoch_k, stoch_d = TechnicalIndicators.calculate_stochastic(high, low, close)
                    result['Stoch_K'] = stoch_k
                    result['Stoch_D'] = stoch_d

            logger.info(f"Calculated {len(result.columns) - len(df.columns)} technical indicators")
            return result

        except Exception as e:
            logger.error(f"Error calculating indicators: {e}", exc_info=True)
            return df


class SignalGenerator:
    """
    Générateur de signaux d'achat/vente basés sur les indicateurs techniques
    """

    @staticmethod
    def generate_rsi_signals(rsi: pd.Series,
                            oversold: float = 30,
                            overbought: float = 70) -> Dict[str, Any]:
        """
        Génère des signaux basés sur le RSI

        Args:
            rsi: Série RSI
            oversold: Niveau de survente (défaut 30)
            overbought: Niveau de surachat (défaut 70)

        Returns:
            Dict avec signal et force du signal
        """
        if rsi.empty or pd.isna(rsi.iloc[-1]):
            return {'signal': 'NEUTRAL', 'strength': 0, 'value': None}

        current_rsi = rsi.iloc[-1]

        if current_rsi < oversold:
            strength = int((oversold - current_rsi) / oversold * 100)
            return {'signal': 'BUY', 'strength': min(strength, 100), 'value': current_rsi, 'reason': 'Survente'}
        elif current_rsi > overbought:
            strength = int((current_rsi - overbought) / (100 - overbought) * 100)
            return {'signal': 'SELL', 'strength': min(strength, 100), 'value': current_rsi, 'reason': 'Surachat'}
        else:
            return {'signal': 'NEUTRAL', 'strength': 0, 'value': current_rsi, 'reason': 'Zone neutre'}

    @staticmethod
    def generate_macd_signals(macd: pd.Series, signal: pd.Series) -> Dict[str, Any]:
        """
        Génère des signaux basés sur le MACD

        Args:
            macd: Ligne MACD
            signal: Ligne de signal

        Returns:
            Dict avec signal
        """
        if len(macd) < 2 or len(signal) < 2:
            return {'signal': 'NEUTRAL', 'strength': 0}

        # Croisements
        macd_current = macd.iloc[-1]
        macd_prev = macd.iloc[-2]
        signal_current = signal.iloc[-1]
        signal_prev = signal.iloc[-2]

        # Croisement haussier (MACD croise signal vers le haut)
        if macd_prev <= signal_prev and macd_current > signal_current:
            return {'signal': 'BUY', 'strength': 75, 'reason': 'Croisement haussier MACD'}

        # Croisement baissier (MACD croise signal vers le bas)
        elif macd_prev >= signal_prev and macd_current < signal_current:
            return {'signal': 'SELL', 'strength': 75, 'reason': 'Croisement baissier MACD'}

        # Tendance
        elif macd_current > signal_current:
            return {'signal': 'HOLD_BUY', 'strength': 50, 'reason': 'MACD au-dessus du signal'}
        else:
            return {'signal': 'HOLD_SELL', 'strength': 50, 'reason': 'MACD en-dessous du signal'}

    @staticmethod
    def generate_combined_signals(df: pd.DataFrame) -> Dict[str, Any]:
        """
        Génère un signal combiné basé sur plusieurs indicateurs

        Args:
            df: DataFrame avec indicateurs calculés

        Returns:
            Dict avec signal final et détails
        """
        signals = []
        total_strength = 0

        # Signal RSI
        if 'RSI_14' in df.columns:
            rsi_signal = SignalGenerator.generate_rsi_signals(df['RSI_14'])
            signals.append(rsi_signal)
            if rsi_signal['signal'] == 'BUY':
                total_strength += rsi_signal['strength']
            elif rsi_signal['signal'] == 'SELL':
                total_strength -= rsi_signal['strength']

        # Signal MACD
        if 'MACD' in df.columns and 'MACD_Signal' in df.columns:
            macd_signal = SignalGenerator.generate_macd_signals(df['MACD'], df['MACD_Signal'])
            signals.append(macd_signal)
            if macd_signal['signal'] == 'BUY':
                total_strength += macd_signal['strength']
            elif macd_signal['signal'] == 'SELL':
                total_strength -= macd_signal['strength']

        # Signal Stochastic
        if 'Stoch_K' in df.columns:
            stoch_k = df['Stoch_K'].iloc[-1]
            if not pd.isna(stoch_k):
                if stoch_k < 20:
                    signals.append({'signal': 'BUY', 'strength': 60, 'reason': 'Stochastic survente'})
                    total_strength += 60
                elif stoch_k > 80:
                    signals.append({'signal': 'SELL', 'strength': 60, 'reason': 'Stochastic surachat'})
                    total_strength -= 60

        # Déterminer le signal final
        if total_strength > 100:
            final_signal = 'STRONG_BUY'
        elif total_strength > 50:
            final_signal = 'BUY'
        elif total_strength < -100:
            final_signal = 'STRONG_SELL'
        elif total_strength < -50:
            final_signal = 'SELL'
        else:
            final_signal = 'NEUTRAL'

        return {
            'final_signal': final_signal,
            'strength': abs(total_strength),
            'individual_signals': signals,
            'timestamp': pd.Timestamp.now().isoformat()
        }


# Instances globales
tech_indicators = TechnicalIndicators()
signal_generator = SignalGenerator()
