# -*- coding: utf-8 -*-
"""
Data Collector - Collecte de données réelles depuis APIs externes
"""

from __future__ import annotations

import contextvars
import copy
import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

# Étapes bornées et données du matériau collectées une fois (décision de l'auteur du 07/12/2026, addendum 144, § 8).
# Relevé A9 : des calculs de 5 à 10 minutes (lithium, nickel, arsenic, manganèse) faisaient manquer au calcul horaire
# sa limite de temps. Chaque étape a désormais un délai, au-delà duquel elle est absente et le rapport le dit
# (`timeouts`) ; sa durée est publiée (`timings`). La production, la gouvernance et les prix ne dépendent pas de la
# région : ils sont collectés une fois par matériau et réutilisés une heure pour ses trois régions.
STAGE_TIMEOUT_S = 60        # un calcul normal complet prend 30 à 60 s : 30 s par étape couperait des étapes normales
MATERIAL_MEMO_S = 3600      # un passage horaire
_STAGE_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix='flux-stage')


def bounded_stage(stage: str, func: Callable, timings: Dict[str, float], timeouts: List[str],
                  timeout: Optional[float] = None):
    """Exécute une étape de la collecte dans son délai (STAGE_TIMEOUT_S). Au-delà, elle rend None et son nom entre dans
    `timeouts` : l'indicateur qu'elle nourrit est absent, et le rapport dit pourquoi. Sa durée entre dans `timings`.
    Un fil bloqué ne s'interrompt pas : il finit en arrière-plan et sa réponse tardive est ignorée. L'étape tourne dans
    le contexte de l'appelant (variables de contexte, dont le contexte d'application Flask du calcul horaire), qu'un fil
    ne reçoit pas de lui-même."""
    limit = STAGE_TIMEOUT_S if timeout is None else timeout
    start = time.monotonic()
    future = _STAGE_POOL.submit(contextvars.copy_context().run, func)
    try:
        return future.result(timeout=limit)
    except FutureTimeout:
        timeouts.append(stage)
        logger.warning("[FLUX] étape %s : délai de %s s dépassé, l'indicateur est absent", stage, limit)
        return None
    finally:
        timings[stage] = round(time.monotonic() - start, 1)

# Import du structured logger (disponible même si non configuré)
try:
    from .logging_config import get_structured_logger
    structured_logger = get_structured_logger(__name__)
except ImportError:
    structured_logger = None


def is_country_code(code) -> bool:
    """Code pays ISO (2 ou 3 lettres majuscules). Une part résiduelle (« other ») n'en est pas un (lot 8, 20/12/2026)."""
    import re as _re
    return isinstance(code, str) and bool(_re.fullmatch(r'[A-Z]{2,3}', code))

class FluxStrategiquesDataCollector:
    def __init__(
        self,
        world_bank_client=None,
        eurostat_client=None,
        yfinance_client=None,
        comtrade_client=None,
        akshare_client=None,  # NOUVEAU: support marchés asiatiques
        api_caller=None,  # NOUVEAU: PrioritizedAPICaller pour optimisations
    ):
        self.wb_client = world_bank_client
        self.eurostat_client = eurostat_client
        self.yfinance_client = yfinance_client
        self.comtrade_client = comtrade_client
        self.akshare_client = akshare_client  # NOUVEAU
        self.api_caller = api_caller  # NOUVEAU
        # Cours par ticker, réutilisés une heure (MATERIAL_MEMO_S) entre les matériaux d'un même passage :
        # {ticker: (instant, cours ou None)}. Sans date, l'instance vivant autant que le worker, un cours était
        # réutilisé des jours et un échec n'était jamais retenté (addendum 145)
        self._ticker_session_cache = {}
        self._material_memo = {}  # Données du matériau (production, gouvernance, prix), réutilisées pour ses régions
        self.logger = logging.getLogger(__name__)
        self.structured_logger = structured_logger  # Logger structuré si disponible

    def _call_api(self, api_name: str, func: Callable, args: tuple = (), kwargs: Optional[dict] = None, cache_key: Optional[str] = None):
        """
        Appelle une API via le PrioritizedAPICaller si disponible, sinon directement.

        Args:
            api_name: Nom de l'API (world_bank, yfinance, etc.)
            func: Fonction à appeler
            args, kwargs: Arguments de la fonction
            cache_key: Clé de cache personnalisée (générée automatiquement si None)

        Returns:
            Résultat de l'appel

        Raises:
            Exception: Si l'appel échoue (propage l'erreur)
        """
        if self.api_caller:
            if cache_key is None:
                # Générer une clé basée sur func et arguments
                import hashlib
                key_str = f"{func.__name__}:{args}:{sorted(kwargs.items()) if kwargs else ''}"
                cache_key = hashlib.md5(key_str.encode()).hexdigest()[:16]
            result = self.api_caller.call_api(
                api_name=api_name,
                func=func,
                args=args,
                kwargs=kwargs or {},
                use_cache=True,
                cache_key=cache_key
            )
            if result.success:
                return result.data
            else:
                raise Exception(f"API {api_name} error: {result.error}")
        else:
            # Fallback: appel direct
            return func(*args, **(kwargs or {}))

    def get_mineral_production_data(
        self,
        material_code: str,
        wb_indicator: Optional[str] = None,
        countries: Optional[List[str]] = None,
    ) -> Optional[Dict[str, float]]:
        if not self.wb_client:
            self.logger.warning("World Bank client non disponible")
            if self.structured_logger:
                self.structured_logger.warning("World Bank client non disponible",
                                              material_code=material_code,
                                              api_type="world_bank")
            return None

        if not wb_indicator:
            wb_indicator = self._guess_wb_indicator(material_code)
            if not wb_indicator:
                msg = f"Aucun indicateur WB connu pour {material_code}, utilisation fallback"
                self.logger.info(msg)
                if self.structured_logger:
                    self.structured_logger.info(msg, material_code=material_code, api_type="world_bank")
                return None

        try:
            production_data = {}

            if not countries:
                countries = ["CN", "US", "AU", "RU", "BR", "IN", "ZA", "CL", "PE", "CD"]

            # === OPTIMISATION BATCH WORLD BANK ===
            # Tenter un appel batch multi-pays en 1 requête HTTP si disponible
            if hasattr(self.wb_client, 'fetch_indicators_multi'):
                try:
                    batch_data = self._call_api(
                        api_name='world_bank',
                        func=self.wb_client.fetch_indicators_multi,
                        args=(countries, wb_indicator),
                        cache_key=f"wb_prod_batch:{','.join(sorted(countries))}:{wb_indicator}"
                    )
                    if batch_data:
                        # Filtrer les valeurs positives
                        production_data = {k: float(v) for k, v in batch_data.items() if v is not None and v > 0}
                        msg = f"[WB-BATCH] {len(production_data)} pays récupérés en 1 appel HTTP"
                        self.logger.info(msg)
                        if self.structured_logger:
                            self.structured_logger.info(msg,
                                                       material_code=material_code,
                                                       api_type="world_bank",
                                                       response_time_ms=None)  # À mesurer
                except Exception as e:
                    msg = f"[WB-BATCH] Échec, fallback appels individuels: {e}"
                    self.logger.warning(msg)
                    if self.structured_logger:
                        self.structured_logger.warning(msg,
                                                      material_code=material_code,
                                                      api_type="world_bank",
                                                      error_type=type(e).__name__)

            # Fallback: appels individuels par pays si batch non dispo ou échoué
            if not production_data:
                msg = f"Appels individuels World Bank pour {material_code}"
                self.logger.debug(msg)
                if self.structured_logger:
                    self.structured_logger.debug(msg, material_code=material_code, api_type="world_bank")

                for country_code in countries:
                    try:
                        data = self._call_api(
                            api_name='world_bank',
                            func=self.wb_client.fetch_indicators,
                            args=(country_code,),
                            kwargs={'indicators': [wb_indicator]},
                            cache_key=f"wb_prod:{country_code}:{wb_indicator}"
                        )
                        if data:
                            latest = max(data, key=lambda x: x.get("date", "0"))
                            value = latest.get("value")
                            if value is not None and value > 0:
                                production_data[country_code] = float(value)
                                self.logger.debug(f"{country_code}: {value} ({wb_indicator})")
                    except Exception as e:
                        self.logger.debug(f"Erreur WB pour {country_code}: {e}")
                        continue

            if production_data:
                msg = f"[OK] World Bank: {len(production_data)} pays avec données pour {material_code}"
                self.logger.info(msg)
                if self.structured_logger:
                    self.structured_logger.info(msg,
                                               material_code=material_code,
                                               api_type="world_bank",
                                               data_source="world_bank")
                return production_data
            else:
                msg = f"Aucune donnée World Bank trouvée pour {material_code}"
                self.logger.info(msg)
                if self.structured_logger:
                    self.structured_logger.info(msg,
                                               material_code=material_code,
                                               api_type="world_bank")
                return None

        except Exception as e:
            msg = f"Erreur collecte World Bank {material_code}: {e}"
            self.logger.error(msg)
            if self.structured_logger:
                self.structured_logger.error(msg,
                                            material_code=material_code,
                                            api_type="world_bank",
                                            error_type=type(e).__name__)
            return None

    # WGI indicators mapping (shared across methods)
    WGI_INDICATORS = {
        "GOV_WGI_CC.EST": "control_corruption",
        "GOV_WGI_GE.EST": "government_effectiveness",
        "GOV_WGI_PV.EST": "political_stability",
        "GOV_WGI_RQ.EST": "regulatory_quality",
        "GOV_WGI_RL.EST": "rule_of_law",
        "GOV_WGI_VA.EST": "voice_accountability"
    }
    _WGI_CACHE_TTL = 7 * 86400  # 7 jours (données annuelles)

    def get_wgi_governance_scores(
        self, countries: List[str], year: int = 2022
    ) -> Dict[str, Dict[str, float]]:
        try:
            governance_scores = {}

            skipped = [c for c in countries if not is_country_code(c)]
            if skipped:
                self.logger.info(f"[WGI] ignorés, ce ne sont pas des codes pays : {skipped}")
            for country_code in [c for c in countries if is_country_code(c)]:
                country_detailed_scores = {}
                api_ok = False

                # Tenter l'API World Bank (si client disponible)
                if self.wb_client:
                    try:
                        all_indicator_codes = list(self.WGI_INDICATORS.keys())
                        data = self._call_api(
                            api_name='world_bank',
                            func=self.wb_client.fetch_indicators,
                            args=(country_code,),
                            kwargs={'indicators': all_indicator_codes},
                            cache_key=f"wb_wgi:{country_code}:all"
                        )

                        if data:
                            # Construire un mapping indicateur -> dernière donnée
                            latest_by_indicator = {}
                            for entry in data:
                                ind_code = entry.get('indicator', {}).get('id')
                                if ind_code:
                                    latest_by_indicator[ind_code] = entry

                            # Extraire les valeurs selon le mapping WGI
                            for indicator_code, indicator_name in self.WGI_INDICATORS.items():
                                entry = latest_by_indicator.get(indicator_code)
                                if entry:
                                    value = entry.get('value')
                                    if value is not None:
                                        country_detailed_scores[indicator_name] = round(float(value), 3)

                            if country_detailed_scores:
                                api_ok = True
                                # Sauvegarder en Redis (last-known-good, TTL 7j)
                                self._wgi_cache_store(country_code, country_detailed_scores)

                    except Exception as e:
                        self.logger.debug(f"Erreur WGI API pour {country_code}: {e}")

                # Fallback Redis si API échouée ou vide
                if not api_ok:
                    cached = self._wgi_cache_load(country_code)
                    if cached:
                        country_detailed_scores = cached
                        self.logger.info(f"[WGI] {country_code}: fallback cache Redis (API indisponible)")

                # Fallback CPI si API + Redis vides (CC.EST seulement)
                if not country_detailed_scores:
                    cpi_scores = self._wgi_cpi_fallback(country_code)
                    if cpi_scores:
                        country_detailed_scores = cpi_scores

                if country_detailed_scores:
                    governance_scores[country_code] = country_detailed_scores

            self.logger.info(
                f"[OK] WGI détaillé récupéré pour {len(governance_scores)} pays"
            )
            return governance_scores

        except Exception as e:
            self.logger.error(f"Erreur collecte WGI: {e}")
            return {}

    # ISO2 → ISO3 mapping for CPI fallback lookup
    _ISO2_TO_ISO3 = {
        'AF': 'AFG', 'AL': 'ALB', 'DZ': 'DZA', 'AO': 'AGO', 'AR': 'ARG',
        'AM': 'ARM', 'AU': 'AUS', 'AT': 'AUT', 'AZ': 'AZE', 'BD': 'BGD',
        'BY': 'BLR', 'BE': 'BEL', 'BR': 'BRA', 'BG': 'BGR', 'CA': 'CAN',
        'CL': 'CHL', 'CN': 'CHN', 'CO': 'COL', 'CD': 'COD', 'CG': 'COG',
        'HR': 'HRV', 'CU': 'CUB', 'CZ': 'CZE', 'DK': 'DNK', 'EG': 'EGY',
        'ET': 'ETH', 'FI': 'FIN', 'FR': 'FRA', 'DE': 'DEU', 'GH': 'GHA',
        'GR': 'GRC', 'HU': 'HUN', 'IN': 'IND', 'ID': 'IDN', 'IR': 'IRN',
        'IQ': 'IRQ', 'IE': 'IRL', 'IL': 'ISR', 'IT': 'ITA', 'JP': 'JPN',
        'JO': 'JOR', 'KZ': 'KAZ', 'KE': 'KEN', 'KR': 'KOR', 'KW': 'KWT',
        'LB': 'LBN', 'LY': 'LBY', 'MY': 'MYS', 'MX': 'MEX', 'MA': 'MAR',
        'MZ': 'MOZ', 'MM': 'MMR', 'NG': 'NGA', 'NO': 'NOR', 'NZ': 'NZL',
        'PK': 'PAK', 'PE': 'PER', 'PH': 'PHL', 'PL': 'POL', 'PT': 'PRT',
        'QA': 'QAT', 'RO': 'ROU', 'RU': 'RUS', 'SA': 'SAU', 'SN': 'SEN',
        'RS': 'SRB', 'SG': 'SGP', 'ZA': 'ZAF', 'ES': 'ESP', 'SD': 'SDN',
        'SE': 'SWE', 'CH': 'CHE', 'SY': 'SYR', 'TW': 'TWN', 'TH': 'THA',
        'TR': 'TUR', 'UA': 'UKR', 'AE': 'ARE', 'GB': 'GBR', 'US': 'USA',
        'VE': 'VEN', 'VN': 'VNM', 'YE': 'YEM', 'ZM': 'ZMB', 'ZW': 'ZWE',
        'NL': 'NLD', 'LU': 'LUX', 'CY': 'CYP', 'EE': 'EST', 'LV': 'LVA',
        'LT': 'LTU', 'MT': 'MLT', 'SK': 'SVK', 'SI': 'SVN',
    }

    def _wgi_cpi_fallback(self, country_code: str) -> Optional[Dict[str, float]]:
        """Fallback CPI quand API WB + cache Redis sont vides.
        Convertit CPI 0-100 → WGI CC.EST -2.5 à +2.5 (seul control_corruption)."""
        try:
            from Flask.security_governance.transparency_cpi_connector import get_transparency_cpi_connector
            cpi = get_transparency_cpi_connector()
            result = cpi.get_cpi_data()
            if not result.get('success') or not result.get('data'):
                return None

            # Chercher le pays par ISO3
            iso3 = self._ISO2_TO_ISO3.get(country_code)
            if not iso3:
                return None

            for entry in result['data']:
                if entry.get('country_code') == iso3:
                    cpi_score = entry.get('cpi_score')
                    if cpi_score is not None:
                        # CPI 0-100 → WGI -2.5 à +2.5
                        wgi_cc = round((float(cpi_score) / 100.0) * 5.0 - 2.5, 3)
                        scores = {'control_corruption': wgi_cc}
                        # Stocker en Redis pour les prochains appels
                        self._wgi_cache_store(country_code, scores)
                        self.logger.info(
                            f"[WGI] {country_code}: fallback CPI→CC.EST "
                            f"(CPI={cpi_score} → WGI={wgi_cc})"
                        )
                        return scores
        except Exception as e:
            self.logger.debug(f"[WGI] CPI fallback error for {country_code}: {e}")
        return None

    def _wgi_cache_store(self, country_code: str, scores: Dict[str, float]):
        """Stocke les scores WGI en Redis (last-known-good)."""
        try:
            from Flask.utils.redis_cache import redis_set as _rs
            _rs(f"wgi:scores:{country_code}", scores, ttl=self._WGI_CACHE_TTL)
        except Exception:
            pass

    def _wgi_cache_load(self, country_code: str) -> Optional[Dict[str, float]]:
        """Charge les scores WGI depuis Redis (fallback)."""
        try:
            from Flask.utils.redis_cache import redis_get as _rg
            data = _rg(f"wgi:scores:{country_code}")
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return None

    def get_price_history(
        self,
        ticker_symbols: Optional[List[str]],
        days: int = 365,
        material_code: Optional[str] = None,  # NOUVEAU: pour fallback AKShare
    ) -> Optional[Dict[str, List[float]]]:
        if not self.yfinance_client and not self.akshare_client:
            self.logger.warning("Aucun client prix (yFinance/AKShare) disponible")
            return None

        if not ticker_symbols and not material_code:
            self.logger.info("Aucun ticker proxy fourni")
            return None

        # Stratégie fallback cascade:
        # 1. Essayer yFinance avec tickers fournis
        # 2. Si échec et matériau fourni, essayer AKShare (pour proxies chinois)
        # 3. Sinon, retourner None

        try:
            # === ÉTAPE 1: yFinance (avec PrioritéBatch si disponible) ===
            if self.yfinance_client and ticker_symbols:
                price_data = {}
                tickers_to_fetch = []
                # Réutiliser les résultats de l'heure (succès comme échecs) ; au-delà, l'appel est refait
                session = self.__dict__.setdefault("_ticker_session_cache", {})   # aussi sans __init__
                now = time.monotonic()
                for ticker in ticker_symbols:
                    entry = session.get(ticker)
                    if isinstance(entry, tuple) and now - entry[0] < MATERIAL_MEMO_S:
                        cached = entry[1]
                        if cached is not None:
                            price_data[ticker] = cached
                            self.logger.debug(f"[CACHE-HIT] {ticker}: {len(cached)} jours (heure en cours)")
                    else:
                        tickers_to_fetch.append(ticker)

                for ticker in tickers_to_fetch:
                    try:
                        end_date = datetime.now()
                        start_date = end_date - timedelta(days=days)

                        response = self._call_api(
                            api_name='yfinance',
                            func=self.yfinance_client.get_historical_data,
                            args=(ticker,),
                            kwargs={
                                'start_date': start_date.strftime("%Y-%m-%d"),
                                'end_date': end_date.strftime("%Y-%m-%d")
                            },
                            cache_key=f"yf:{ticker}:{start_date.strftime('%Y%m%d')}:{end_date.strftime('%Y%m%d')}"
                        )

                        if response and response.get('success') and response.get('data'):
                            history = response['data']
                            prices = [float(row.get("close", 0)) for row in history if row.get("close")]

                            if prices:
                                price_data[ticker] = prices
                                session[ticker] = (time.monotonic(), prices)
                                self.logger.debug(f"{ticker}: {len(prices)} jours de données")
                            else:
                                session[ticker] = (time.monotonic(), None)
                        else:
                            session[ticker] = (time.monotonic(), None)

                    except Exception as e:
                        self.logger.warning(f"Erreur yFinance pour {ticker}: {e}")
                        session[ticker] = (time.monotonic(), None)
                        continue

                if price_data:
                    self.logger.info(f"[OK] yFinance: Prix récupérés pour {len(price_data)} tickers ({len(tickers_to_fetch)} fetchés, {len(ticker_symbols)-len(tickers_to_fetch)} cache)")
                    return price_data
                else:
                    self.logger.info(f"yFinance: Aucune données pour les tickers fournis")

            # === ÉTAPE 2: AKShare fallback (si matériau spécifié) ===
            if material_code and self.akshare_client:
                self.logger.info(f"[FALLBACK] Tentative AKShare pour {material_code}")
                akshare_data = self.get_akshare_prices(material_code, days)
                if akshare_data:
                    self.logger.info(f"[OK] AKShare: Prix récupérés pour {material_code} ({len(akshare_data)} tickers)")
                    return akshare_data
                else:
                    self.logger.info(f"AKShare: Aucune donnée pour {material_code}")

            return None

        except Exception as e:
            self.logger.error(f"Erreur collecte prix: {e}")
            return None

    def get_akshare_prices(
        self,
        material_code: str,
        days: int = 365
    ) -> Optional[Dict[str, List[float]]]:
        """
        Récupère les prix d'un matériau via AKShare (marchés asiatiques).

        Args:
            material_code: Code du matériau
            days: Nombre de jours d'historique (non utilisé pour AKShare spot)

        Returns:
            Dict avec listes de prix par ticker chinois, ou None
        """
        if not self.akshare_client:
            self.logger.debug("AKShare client non disponible")
            return None

        # Mapping matériau → tickers AKShare (ETFs chinois, indices)
        # Ces proxies sont spécifiques aux marchés asiatiques
        material_to_akshare = {
            # Terres rares
            "NEODYMIUM": ["sh000905"],  # CSI 500 (proxy général industrie)
            "DYSPROSIUM": ["sh000905"],
            "TERBIUM": ["sh000905"],
            "GALLIUM": ["515210"],  # Semiconductor ETF SSE
            "GERMANIUM": ["sh000905"],
            "INDIUM": ["sh000905"],
            "EUROPIUM": ["sh000905"],
            "LANTHANUM": ["sh000905"],
            "CERIUM": ["sh000905"],
            "PRASEODYMIUM": ["sh000941"],  # CSI New Energy

            # Métaux batteries / transition énergétique
            "LITHIUM": ["515290"],  # New Energy Vehicle ETF
            "COBALT": ["sh000905"],
            "GRAPHITE": ["sh000905"],
            "NICKEL": ["sh000905"],
            "COPPER": ["sh000905"],
            "MANGANESE": ["sh000905"],

            # Semi-conducteurs
            "SILICON": ["515100"],  # New Energy ETF (proxy solar/semi)
            "ARSENIC": ["sh000905"],
            "SELENIUM": ["sh000905"],
            "TELLURIUM": ["sh000941"],  # CSI New Energy
        }

        tickers = material_to_akshare.get(material_code.upper())
        if not tickers:
            self.logger.debug(f"Aucun ticker AKShare défini pour {material_code}")
            return None

        try:
            # Lire d'abord le cache Redis pré-calculé par precompute_flux_akshare
            # (évite tout appel API live et retourne un historique réel si disponible)
            price_data = self._get_akshare_from_redis(material_code, tickers)
            if price_data:
                return price_data

            # Fallback : appel live AKShare via get_historical_data si disponible
            price_data = {}
            for ticker in tickers:
                try:
                    if hasattr(self.akshare_client, 'get_historical_data'):
                        response = self._call_api(
                            api_name='akshare',
                            func=self.akshare_client.get_historical_data,
                            args=(ticker,),
                            kwargs={},
                            cache_key=f"akshare_hist:{ticker}"
                        )
                        if response and response.get('success') and response.get('data'):
                            prices = [
                                float(row.get('close', 0))
                                for row in response['data']
                                if row.get('close')
                            ]
                            if len(prices) >= 10:
                                price_data[ticker] = prices
                                self.logger.info(
                                    f"[AKSHARE] {material_code}: {len(prices)} jours pour {ticker}"
                                )
                except Exception as e:
                    self.logger.debug(f"[AKSHARE] Erreur historique {ticker}: {e}")
                    continue

            if price_data:
                return price_data

            self.logger.debug(f"[AKSHARE] Aucun historique disponible pour {material_code} — retour None")
            return None

        except Exception as e:
            self.logger.error(f"Erreur collecte AKShare pour {material_code}: {e}")
            return None

    def _get_akshare_from_redis(
        self,
        material_code: str,
        tickers: list,
    ):
        """Lit l'historique AKShare pré-calculé depuis Redis (tier-2 fallback)."""
        try:
            from Flask.utils.redis_cache import redis_get as _rg

            # Essayer flux:prices:ak:futures:all (futures SHFE — métaux industriels)
            futures_data = _rg('flux:prices:ak:futures:all')
            if futures_data:
                data = futures_data.get('data', {})
                # Mapping matériau → clés possibles dans le snapshot AKShare
                material_futures_map = {
                    'COPPER': ['copper', 'cu', '铜'],
                    'ALUMINUM': ['aluminum', 'al', 'aluminium', '铝'],
                    'NICKEL': ['nickel', 'ni', '镍'],
                    'ZINC': ['zinc', 'zn', '锌'],
                    'LEAD': ['lead', 'pb', '铅'],
                    'TIN': ['tin', 'sn', '锡'],
                    'GOLD': ['gold', 'au', '黄金'],
                    'SILVER': ['silver', 'ag', '白银'],
                }
                keys = material_futures_map.get(material_code.upper(), [])
                for key in keys:
                    if key in data:
                        entry = data[key]
                        # Les futures SHFE donnent un prix spot unique —
                        # insuffisant pour calculer une volatilité historique.
                        # On retourne None ici et on laisse yfinance ou le catalogue prendre le relais.
                        self.logger.debug(
                            f"[AKSHARE-REDIS] {material_code}: prix SHFE trouvé ({entry}) "
                            "mais historique absent — skip"
                        )
                        return None  # Un seul point = volatilité impossible

            # Essayer flux:prices:ak:main_indices (ETFs/indices CSI)
            indices_data = _rg('flux:prices:ak:main_indices')
            if indices_data and tickers:
                data = indices_data.get('data', {})
                for ticker in tickers:
                    if ticker in data:
                        entry = data[ticker]
                        # Même logique : prix spot uniquement → pas d'historique
                        self.logger.debug(
                            f"[AKSHARE-REDIS] {ticker}: index trouvé mais historique absent — skip"
                        )
                        return None

        except Exception as e:
            self.logger.debug(f"[AKSHARE-REDIS] Redis indisponible: {e}")
        return None

    def get_trade_data(
        self,
        cn_code: Optional[str],
        region_code: str = "EU27",
        year: Optional[int] = None,
        prefer_comtrade: bool = True,
    ) -> Optional[Dict[str, Any]]:
        # Dernière année complète par défaut (l'année 2023 était figée, audit du 16/10/2026, F10)
        year = year or datetime.now().year - 1
        # Essaie COMTRADE en premier si disponible et préféré
        if prefer_comtrade and self.comtrade_client:
            try:
                self.logger.info(f"Tentative COMTRADE pour CN {cn_code}, région {region_code}")
                trade_result = self._call_api(
                    api_name='comtrade',
                    func=self.comtrade_client.get_trade_by_cn,
                    args=(),
                    kwargs={
                        'cn_code': cn_code,
                        'region': region_code,
                        'year': year
                    },
                    cache_key=f"comtrade:{cn_code}:{region_code}:{year}"
                )

                if trade_result and trade_result.get('success'):
                    self.logger.info(
                        f"[OK] COMTRADE: Commerce récupéré pour CN {cn_code} - "
                        f"Imports: {trade_result.get('imports')}, "
                        f"Exports: {trade_result.get('exports')}"
                    )
                    trade_result['data_source'] = 'comtrade'
                    return trade_result
                else:
                    self.logger.info(f"Aucune donnée COMTRADE pour CN {cn_code}, fallback Eurostat")
            except Exception as e:
                self.logger.warning(f"Erreur COMTRADE pour CN {cn_code}: {e}")
                # Continue avec Eurostat

        # Fallback Eurostat (SANS rappeler COMTRADE)
        if not self.eurostat_client:
            self.logger.warning("Eurostat client non disponible")
            return None

        if not cn_code:
            self.logger.info("Aucun code CN fourni pour Eurostat")
            return None

        try:
            # Passer skip_comtrade=True pour éviter la boucle infinie
            trade_result = self._call_api(
                api_name='eurostat',
                func=self.eurostat_client.get_trade_by_cn,
                args=(),
                kwargs={
                    'cn_code': cn_code,
                    'region': region_code,
                    'year': year,
                    'skip_comtrade': True
                },
                cache_key=f"eurostat:{cn_code}:{region_code}:{year}"
            )

            # Eurostat client retourne aussi un dict avec 'success'?
            if trade_result and trade_result.get('success'):
                self.logger.info(
                    f"[OK] Eurostat: Commerce récupéré pour CN {cn_code} - "
                    f"Imports: {trade_result.get('imports')}, "
                    f"Exports: {trade_result.get('exports')}"
                )
                trade_result['data_source'] = 'eurostat'
                return trade_result
            else:
                self.logger.info(f"Aucune donnée commerce Eurostat pour CN {cn_code}")
                return None

        except Exception as e:
            self.logger.error(f"Erreur collecte Eurostat: {e}")
            return None

    def get_trade_data_batch(
        self,
        cn_codes: List[str],
        region: str = "EU27",
        year: int = 2023
    ) -> Dict[str, Any]:
        """
        Récupère les données de commerce pour plusieurs codes CN en parallèle.
        Utilise BatchAPICaller si disponible pour optimiser les appels COMTRADE/Eurostat.

        Args:
            cn_codes: Liste des codes CN (ex: ['280530', '280519'])
            region: Code région (défaut: EU27)
            year: Année (défaut: 2023)

        Returns:
            Dict[cn_code, trade_data] - trade_data contient 'imports', 'exports', etc.
        """
        if not cn_codes:
            return {}

        results = {}

        # === Tentative COMTRADE batch ===
        if self.comtrade_client and self.api_caller:
            try:
                self.logger.info(f"[BATCH] COMTRADE pour {len(cn_codes)} codes CN")
                requests = []
                for cn in cn_codes:
                    requests.append({
                        'key': cn,
                        'cn_code': cn,
                        'region': region,
                        'year': year
                    })

                batch_req = self.api_caller.create_batch_request(
                    api_type='comtrade',
                    requests=requests,
                    batch_key=f"comtrade_batch:{region}:{year}"
                )

                import asyncio
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                try:
                    batch_result = loop.run_until_complete(self.api_caller.call_batch(batch_req))
                finally:
                    loop.close()

                # Extraire les résultats réussis
                if batch_result.success:
                    for key, data in batch_result.data.items():
                        if data and data.get('success'):
                            results[key] = data
                    self.logger.info(f"[BATCH] COMTRADE: {len(results)}/{len(cn_codes)} réussis")
            except Exception as e:
                self.logger.warning(f"[BATCH] COMTRADE échoué: {e}, fallback individuel")

        # === Fallback individuel pour les CN manquants ===
        missing_cns = [cn for cn in cn_codes if cn not in results]
        if missing_cns:
            self.logger.debug(f"[BATCH] Fallback individuel pour {len(missing_cns)} CN")
            for cn_code in missing_cns:
                try:
                    trade_data = self.get_trade_data(cn_code, region, year, prefer_comtrade=True)
                    if trade_data:
                        results[cn_code] = trade_data
                except Exception as e:
                    self.logger.debug(f"Erreur trade batch pour {cn_code}: {e}")

        return results

    def _guess_wb_indicator(self, material_code: str) -> Optional[str]:
        """La Banque mondiale ne publie pas de production par minerai. L'ancienne table prenait le total des
        exportations de marchandises (TX.VAL.MRCH.CD.WT) pour la production du cuivre, de l'or et du fer, et des
        consommations d'énergie pour celle du charbon, du pétrole et du gaz (audit du 16/10/2026, F2) : aucune
        correspondance plutôt qu'une mesure d'autre chose."""
        return None

    def get_comprehensive_data(
        self, material_code: str, material_info: Dict[str, Any], region: str = "EU27"
    ) -> Dict[str, Any]:
        timings: Dict[str, float] = {}
        timeouts: List[str] = []
        comprehensive_data = {
            "material_code": material_code,
            "region": region,
            "timestamp": datetime.now().isoformat(),
            "production_data": None,
            "governance_data": None,
            "price_data": None,
            "trade_data": None,
            "data_sources": [],
            "timings": timings,
            "timeouts": timeouts,
            "material_memo": False,
        }

        wb_indicator = material_info.get("world_bank_indicator")
        countries = material_info.get("main_producers", [])
        tickers = material_info.get("yfinance_proxies", [])

        # Données du matériau : une fois par matériau et par passage, pour ses trois régions (absences comprises, pour
        # que les trois régions lisent les mêmes indicateurs)
        memo_key = (material_code, wb_indicator, tuple(countries or ()), tuple(tickers or ()))
        store = self.__dict__.setdefault("_material_memo", {})       # aussi pour une instance créée sans __init__
        memo = store.get(memo_key)
        if memo and time.monotonic() - memo["at"] < MATERIAL_MEMO_S:
            production, governance, prices_dict = copy.deepcopy(memo["data"])
            timeouts.extend(memo["timeouts"])
            comprehensive_data["material_memo"] = True
        else:
            m_timeouts: List[str] = []
            production = bounded_stage(
                "production", lambda: self.get_mineral_production_data(material_code, wb_indicator, countries),
                timings, m_timeouts)
            governance = bounded_stage(
                "gouvernance", lambda: self.get_wgi_governance_scores(countries), timings, m_timeouts) if countries else None
            prices_dict = bounded_stage(
                "prix", lambda: self.get_price_history(tickers, material_code=material_code), timings, m_timeouts)
            store[memo_key] = {"at": time.monotonic(), "timeouts": list(m_timeouts),
                                              "data": copy.deepcopy((production, governance, prices_dict))}
            timeouts.extend(m_timeouts)

        if production:
            comprehensive_data["production_data"] = production
            comprehensive_data["data_sources"].append("world_bank_production")

        if governance:
            comprehensive_data["governance_data"] = governance
            comprehensive_data["data_sources"].append("world_bank_wgi")

        if prices_dict:
            # Extraire la première série de prix pour l'analyse de volatilité
            # (on pourrait aussi agréger, mais pour l'instant on prend le premier)
            first_ticker = next(iter(prices_dict))
            price_history = prices_dict[first_ticker]

            comprehensive_data["price_data"] = price_history
            # Ajouté à la trace (il l'écrasait, effaçant la Banque mondiale ; audit du 16/10/2026, F11)
            comprehensive_data["data_sources"].append(f"yfinance:{first_ticker}")
            self.logger.debug(f"Prix {material_code}: utilisation {first_ticker} ({len(price_history)} points)")

        cn_code = material_info.get("eurostat_cn_code")
        trade = bounded_stage(
            "commerce", lambda: self.get_trade_data(cn_code, region, year=datetime.now().year - 1), timings, timeouts)
        if trade:
            comprehensive_data["trade_data"] = trade
            comprehensive_data["data_sources"].append(trade.get("data_source") or "trade")

        self.logger.info(
            f"Collecte complète {material_code}: {len(comprehensive_data['data_sources'])} sources actives"
        )

        return comprehensive_data


    @staticmethod
    def _calculate_returns(prices: List[float]) -> List[float]:
        """Calcule les rendements (%) à partir d'une liste de prix."""
        if not prices or len(prices) < 2:
            return []
        returns = []
        for i in range(1, len(prices)):
            prev = prices[i - 1]
            if prev and prev != 0:
                returns.append((prices[i] - prev) / prev * 100)
            else:
                returns.append(0.0)
        return returns

    def get_real_material_prices(
        self,
        material_code: str,
        days: int = 365
    ) -> Optional[Dict[str, List[float]]]:
        """
        Récupère les prix réels d'un matériau stratégique.
        Utilise des sources spécifiques selon le matériau.
        """
    
        material_specific_sources = {
        # Terres Rares
            "NEODYMIUM": {
                "sources": ["MP", "LYNAS.AX", "REMX"],
                "description": "MP Materials, Lynas Corp, ETF terres rares"
            },
            "DYSPROSIUM": {
                "sources": ["REMX", "MP"],
                "description": "ETF terres rares + MP Materials"
            },
        # Semi-conducteurs
            "SILICON": {
                "sources": ["SOXX", "SMH", "TSM", "ASML"],
                "description": "Indices semi-conducteurs + fabricants"
            },
            "GALLIUM": {
                "sources": ["FREY", "WOLF"],  # Proxies pour GaN — CREE renommé WOLF
                "description": "Fabricants GaN/électronique"
            },
            "GERMANIUM": {
                "sources": ["SOXX", "TSM"],  # Proxy via semi-conducteurs
                "description": "Indice semi-conducteurs comme proxy"
            }
        }
    
    # Configuration pour le matériau
        config = material_specific_sources.get(material_code.upper())
        if not config:
            self.logger.warning(f"Aucune source prix configurée pour {material_code}")
            return None
    
    # Récupérer l'historique des prix
        price_data = {}
        for ticker in config['sources']:
            try:
                end_date = datetime.now()
                start_date = end_date - timedelta(days=days)

                response = self.yfinance_client.get_historical_data(
                    ticker,
                    start_date=start_date.strftime("%Y-%m-%d"),
                    end_date=end_date.strftime("%Y-%m-%d"),
                )

                # Vérifier le succès de la réponse et accéder à response['data']
                if response and response.get('success') and response.get('data'):
                    history = response['data']  # CORRECTION: Accès aux données
                    prices = [float(row.get("close", 0)) for row in history if row.get("close")]
                    if prices:
                        price_data[ticker] = {
                            'prices': prices,
                            'returns': self._calculate_returns(prices),
                            'description': config['description']
                        }

            except Exception as e:
                self.logger.debug(f"Erreur prix {ticker} pour {material_code}: {e}")
                continue

        return price_data if price_data else None