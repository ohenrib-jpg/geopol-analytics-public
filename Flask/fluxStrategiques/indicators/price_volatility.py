"""
Price Volatility Indicator - Volatilité des prix et risque financier

Architecture GEOPOL:
- Source principale: yFinance (déjà intégré) + module boursier
- Proxies: ETFs terres rares (REMX), semi-conducteurs (SOXX, SMH)
- Fabricants directs (MP Materials, Lynas, TSMC, NVDA)

Métriques calculées:
- Volatilité historique (écart-type returns)
- Drawdown maximum
- Coefficient de variation prix
- Corrélation avec indices géopolitiques
"""

from typing import Dict, List, Optional
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class PriceVolatilityIndicator:
    """Calcule la volatilité des prix comme proxy du risque d'approvisionnement"""

    def __init__(self, yfinance_client=None):
        """
        Args:
            yfinance_client: Client yFinance ou module boursier GEOPOL
        """
        self.yf_client = yfinance_client
        self.logger = logging.getLogger(__name__)

    def calculate_volatility(
        self,
        price_history: List[float],
        period_days: int = 252  # 1 année trading
    ) -> float:
        """
        Calcule la volatilité annualisée (méthode standard)

        Args:
            price_history: Liste de prix chronologique
            period_days: Période (252 jours = 1 an trading)

        Returns:
            float: Volatilité annualisée (%)
        """
        if len(price_history) < 2:
            return 0.0

        # Calculer les returns
        returns = []
        for i in range(1, len(price_history)):
            if price_history[i-1] > 0:
                ret = (price_history[i] - price_history[i-1]) / price_history[i-1]
                returns.append(ret)

        if not returns:
            return 0.0

        # Écart-type des returns
        mean_return = sum(returns) / len(returns)
        variance = sum((r - mean_return) ** 2 for r in returns) / len(returns)
        std_dev = variance ** 0.5

        # Annualiser (si période différente d'1 an)
        annualization_factor = (252 / period_days) ** 0.5
        annualized_volatility = std_dev * annualization_factor * 100  # En %

        return round(annualized_volatility, 2)

    def calculate_max_drawdown(self, price_history: List[float]) -> float:
        """
        Calcule le drawdown maximum (pire baisse depuis un pic)

        Args:
            price_history: Liste de prix

        Returns:
            float: Drawdown max (%)
        """
        if len(price_history) < 2:
            return 0.0

        max_price = price_history[0]
        max_drawdown = 0.0

        for price in price_history[1:]:
            if price > max_price:
                max_price = price
            else:
                drawdown = ((price - max_price) / max_price) * 100
                if drawdown < max_drawdown:
                    max_drawdown = drawdown

        return round(abs(max_drawdown), 2)

    def calculate_coefficient_variation(self, price_history: List[float]) -> float:
        """
        Coefficient de variation: std_dev / mean

        Args:
            price_history: Liste de prix

        Returns:
            float: Coefficient de variation (%)
        """
        if not price_history:
            return 0.0

        mean_price = sum(price_history) / len(price_history)
        if mean_price == 0:
            return 0.0

        variance = sum((p - mean_price) ** 2 for p in price_history) / len(price_history)
        std_dev = variance ** 0.5

        cv = (std_dev / mean_price) * 100
        return round(cv, 2)

    def get_volatility_level(self, volatility: float) -> str:
        """Interprète le niveau de volatilité"""
        if volatility < 15:
            return "LOW"
        elif volatility < 30:
            return "MODERATE"
        elif volatility < 50:
            return "HIGH"
        elif volatility < 75:
            return "VERY_HIGH"
        else:
            return "EXTREME"

    def calculate_zscore_anomaly(self, price_history: List[float], window: int = 20) -> Dict:
        """
        Detecte les variations de prix anormales via z-score.
        Compare le prix actuel a la moyenne mobile sur `window` jours.

        Args:
            price_history: Liste de prix chronologique
            window: Taille de la fenetre pour moyenne/ecart-type (defaut: 20 jours)

        Returns:
            Dict avec z_score, is_anomaly, direction, details
        """
        if len(price_history) < window + 1:
            return {
                "z_score": 0.0,
                "is_anomaly": False,
                "direction": "stable",
                "confidence": "LOW",
            }

        # Fenetre recente pour moyenne et ecart-type
        recent_window = price_history[-(window + 1):-1]
        current_price = price_history[-1]

        mean_price = sum(recent_window) / len(recent_window)
        if mean_price == 0:
            return {"z_score": 0.0, "is_anomaly": False, "direction": "stable", "confidence": "LOW"}

        variance = sum((p - mean_price) ** 2 for p in recent_window) / len(recent_window)
        std_dev = variance ** 0.5

        if std_dev == 0:
            return {"z_score": 0.0, "is_anomaly": False, "direction": "stable", "confidence": "LOW"}

        z_score = (current_price - mean_price) / std_dev

        # Anomalie si |z| > 2
        is_anomaly = abs(z_score) > 2.0
        if z_score > 2.0:
            direction = "hausse_anormale"
        elif z_score < -2.0:
            direction = "baisse_anormale"
        else:
            direction = "stable"

        # Confiance basee sur la taille de l'echantillon
        confidence = "HIGH" if len(price_history) > 100 else "MEDIUM" if len(price_history) > 30 else "LOW"

        return {
            "z_score": round(z_score, 2),
            "is_anomaly": is_anomaly,
            "direction": direction,
            "current_price": round(current_price, 4),
            "window_mean": round(mean_price, 4),
            "window_std": round(std_dev, 4),
            "confidence": confidence,
        }

    def get_risk_score(self, volatility: float, max_drawdown: float, z_score_abs: float = 0.0) -> float:
        """
        Calcule un score de risque composite

        Args:
            volatility: Volatilité annualisée (%)
            max_drawdown: Drawdown max (%)
            z_score_abs: Valeur absolue du z-score (0 si non calcule)

        Returns:
            float: Score 0-100
        """
        # Pondération: 50% volatilité, 30% drawdown, 20% anomalie z-score
        vol_score = min(volatility * 1.2, 100)  # Cap à 100
        dd_score = min(max_drawdown * 0.8, 100)
        zscore_score = min(z_score_abs * 25, 100)  # z=2 → 50pts, z=4 → 100pts

        if z_score_abs > 0:
            risk_score = (vol_score * 0.50) + (dd_score * 0.30) + (zscore_score * 0.20)
        else:
            # Pas de z-score disponible, poids classique
            risk_score = (vol_score * 0.6) + (dd_score * 0.4)

        return round(risk_score, 1)

    def analyze_material(
        self,
        material_code: str,
        ticker_symbols: Optional[List[str]] = None,
        price_history: Optional[List[float]] = None,
        fallback_volatility: Optional[str] = None
    ) -> Dict:
        """
        Analyse complète de la volatilité des prix

        Args:
            material_code: Code matériau
            ticker_symbols: Symboles yFinance (proxies)
            price_history: Historique de prix direct (optionnel)
            fallback_volatility: Niveau catalogue (HIGH, MEDIUM, etc.)

        Returns:
            Dict: Résultats analyse
        """
        result = {
            "material": material_code,
            "volatility_annual": None,
            "max_drawdown": None,
            "coefficient_variation": None,
            "volatility_level": None,
            "risk_score": None,
            "z_score_anomaly": None,
            "proxies_used": [],
            "data_source": None,
            "error": None
        }

        try:
            # 1. Utiliser historique de prix fourni
            if price_history and len(price_history) > 10:
                volatility = self.calculate_volatility(price_history)
                max_dd = self.calculate_max_drawdown(price_history)
                cv = self.calculate_coefficient_variation(price_history)
                z_anomaly = self.calculate_zscore_anomaly(price_history)

                result["volatility_annual"] = volatility
                result["max_drawdown"] = max_dd
                result["coefficient_variation"] = cv
                result["volatility_level"] = self.get_volatility_level(volatility)
                result["z_score_anomaly"] = z_anomaly
                result["risk_score"] = self.get_risk_score(
                    volatility, max_dd, abs(z_anomaly.get("z_score", 0))
                )
                result["data_source"] = "PRICE_HISTORY"

            # 2. Récupérer depuis yFinance si tickers fournis
            elif ticker_symbols and self.yf_client:
                prices = self.get_yfinance_prices(ticker_symbols)
                if prices:
                    volatility = self.calculate_volatility(prices)
                    max_dd = self.calculate_max_drawdown(prices)
                    cv = self.calculate_coefficient_variation(prices)
                    z_anomaly = self.calculate_zscore_anomaly(prices)

                    result["volatility_annual"] = volatility
                    result["max_drawdown"] = max_dd
                    result["coefficient_variation"] = cv
                    result["volatility_level"] = self.get_volatility_level(volatility)
                    result["z_score_anomaly"] = z_anomaly
                    result["risk_score"] = self.get_risk_score(
                        volatility, max_dd, abs(z_anomaly.get("z_score", 0))
                    )
                    result["data_source"] = "YFINANCE_REAL"
                    result["proxies_used"] = ticker_symbols
                    anomaly_flag = " [ANOMALIE]" if z_anomaly.get("is_anomaly") else ""
                    self.logger.info(f"[OK] yFinance: données prix réelles pour {material_code} (vol={volatility:.1f}%, dd={max_dd:.1f}%, z={z_anomaly.get('z_score', 0):.1f}{anomaly_flag})")
                elif fallback_volatility:
                    volatility_map = {
                        "LOW": (10, 15),
                        "MEDIUM": (25, 20),
                        "HIGH": (45, 35),
                        "VERY_HIGH": (65, 50),
                        "EXTREME": (90, 70)
                    }
                    vol, dd = volatility_map.get(fallback_volatility.upper(), (30, 25))
                    result["volatility_annual"] = vol
                    result["max_drawdown"] = dd
                    result["volatility_level"] = fallback_volatility.upper()
                    result["risk_score"] = self.get_risk_score(vol, dd)
                    result["data_source"] = "CATALOG_ESTIMATE"
                    result["proxies_used"] = ticker_symbols
                    self.logger.info(f"[FALLBACK] yFinance a échoué, utilisation catalogue pour {material_code}: {fallback_volatility}")
                else:
                    result["proxies_used"] = ticker_symbols
                    result["data_source"] = "YFINANCE_FAILED"
                    self.logger.warning(f"yFinance a échoué pour {ticker_symbols}, pas de fallback")

            # 3. Fallback: mapper niveau catalogue -> score
            elif fallback_volatility:
                volatility_map = {
                    "LOW": (10, 15),
                    "MEDIUM": (25, 20),
                    "HIGH": (45, 35),
                    "VERY_HIGH": (65, 50),
                    "EXTREME": (90, 70)
                }

                vol, dd = volatility_map.get(fallback_volatility.upper(), (30, 25))
                result["volatility_annual"] = vol
                result["max_drawdown"] = dd
                result["volatility_level"] = fallback_volatility.upper()
                result["risk_score"] = self.get_risk_score(vol, dd)
                result["data_source"] = "CATALOG_ESTIMATE"
                self.logger.info(f"[FALLBACK] Utilisation volatilite catalogue pour {material_code}: {fallback_volatility} -> score {self.get_risk_score(vol, dd)}")

            else:
                # Fallback ultime: volatilite moderee par defaut
                self.logger.warning(f"[WARN] Pas de donnees prix ni volatilite catalogue pour {material_code}, utilisation par defaut")
                result["volatility_annual"] = 30.0
                result["max_drawdown"] = 25.0
                result["volatility_level"] = "MODERATE"
                result["risk_score"] = self.get_risk_score(30.0, 25.0)
                result["data_source"] = "DEFAULT_ESTIMATE"
                result["note"] = "Donnees prix non disponibles - estimation par defaut utilisee"

        except Exception as e:
            self.logger.error(f"Erreur analyse volatilité pour {material_code}: {e}")
            result["error"] = str(e)

        return result

    def get_yfinance_prices(
        self,
        ticker_symbols: List[str],
        period: str = "1y"
    ) -> Optional[List[float]]:
        """
        Récupère prix depuis yFinance (agrégation multi-tickers)

        Args:
            ticker_symbols: Liste de tickers (ex: ["REMX", "MP"])
            period: Période ("1y", "6mo", etc.)

        Returns:
            List[float]: Prix agrégés ou None
        """
        if not self.yf_client:
            self.logger.warning("yFinance client non disponible")
            return None

        if not ticker_symbols:
            self.logger.warning("Aucun ticker fourni")
            return None

        try:
            # Récupérer les données pour chaque ticker
            prices_by_ticker = {}
            start_date = (datetime.now() - timedelta(days=365 if period == "1y" else 180)).strftime("%Y-%m-%d")
            end_date = datetime.now().strftime("%Y-%m-%d")

            for ticker in ticker_symbols:
                try:
                    response = self.yf_client.get_historical_data(
                        ticker,
                        start_date=start_date,
                        end_date=end_date
                    )

                    if response and response.get('success') and response.get('data'):
                        history = response['data']
                        # Extraire les prix de clôture
                        prices = [float(row.get("close", 0)) for row in history if row.get("close")]
                        if prices and len(prices) > 10:
                            prices_by_ticker[ticker] = prices
                            self.logger.debug(f"{ticker}: {len(prices)} prix récupérés")
                        else:
                            self.logger.debug(f"{ticker}: données insuffisantes ({len(prices) if prices else 0} points)")
                    else:
                        self.logger.debug(f"{ticker}: pas de données (success=False ou empty)")

                except Exception as e:
                    self.logger.debug(f"Erreur récupération {ticker}: {e}")
                    continue

            if not prices_by_ticker:
                self.logger.warning(f"Aucune donnée yFinance pour les tickers: {ticker_symbols}")
                return None

            # Stratégie d'agrégation: prendre le ticker avec le plus de données
            best_ticker = max(prices_by_ticker.items(), key=lambda x: len(x[1]))
            selected_prices = best_ticker[1]
            self.logger.info(f"[YFINANCE] Utilisation de {best_ticker[0]} ({len(selected_prices)} points) pour l'analyse de volatilité")

            # Pourrait être amélioré avec moyenne pondérée, mais ceci est simple et robuste
            return selected_prices

        except Exception as e:
            self.logger.error(f"Erreur yFinance API: {e}")
            return None


# Mapping niveaux volatilité -> paramètres
VOLATILITY_LEVEL_MAP = {
    "LOW": {"vol": 10, "dd": 15, "score": 15},
    "MEDIUM": {"vol": 25, "dd": 20, "score": 35},
    "HIGH": {"vol": 45, "dd": 35, "score": 60},
    "VERY_HIGH": {"vol": 65, "dd": 50, "score": 80},
    "EXTREME": {"vol": 90, "dd": 70, "score": 95}
}
