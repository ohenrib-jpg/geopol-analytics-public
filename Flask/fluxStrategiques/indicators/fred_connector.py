"""
FRED Connector pour FluxStrategiques
Federal Reserve Economic Data - Indicateurs macro-economiques US
API gratuite avec limite genereuse (120 requetes/minute)
"""

import os
import requests
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
try:
    from ..optimized import BatchAPICaller, BatchRequest
except ImportError:
    BatchAPICaller = None
    BatchRequest = None

logger = logging.getLogger(__name__)


class FREDConnector:
    """Connecteur vers l'API FRED (Federal Reserve Economic Data)"""

    BASE_URL = "https://api.stlouisfed.org/fred"

    # Series economiques pertinentes pour FluxStrategiques
    ECONOMIC_SERIES = {
        # Indicateurs macro
        "GDP": "GDP",                          # PIB US
        "GDPC1": "GDPC1",                      # PIB reel
        "UNRATE": "UNRATE",                    # Taux de chomage
        "CPIAUCSL": "CPIAUCSL",                # Inflation (CPI)
        "FEDFUNDS": "FEDFUNDS",                # Taux Fed
        "DGS10": "DGS10",                      # Taux 10 ans Treasury

        # Indicateurs industriels
        "INDPRO": "INDPRO",                    # Production industrielle
        "IPMAN": "IPMAN",                      # Manufacturing
        "CAPUTLG3111A2S": "CAPUTLG3111A2S",    # Capacite utilisation

        # Commerce
        "BOPGSTB": "BOPGSTB",                  # Balance commerciale
        "IMPGS": "IMPGS",                      # Importations
        "EXPGS": "EXPGS",                      # Exportations

        # Materiaux et commodites
        "PPIACO": "PPIACO",                    # PPI All Commodities
        "WPU101": "WPU101",                    # PPI Iron & Steel
        "WPU1022": "WPU1022",                  # PPI Copper
        "PPIIDC": "PPIIDC",                    # PPI Industrial Commodities

        # Energie
        "DCOILWTICO": "DCOILWTICO",            # Petrole WTI
        "DCOILBRENTEU": "DCOILBRENTEU",        # Petrole Brent
        "DHHNGSP": "DHHNGSP",                  # Gaz naturel

        # Indicateurs de risque
        "VIXCLS": "VIXCLS",                    # VIX (volatilite)
        "TEDRATE": "TEDRATE",                  # TED Spread (risque credit)
        "T10Y2Y": "T10Y2Y",                    # Spread 10Y-2Y (recession)
    }

    # Groupes thematiques
    SERIES_GROUPS = {
        "macro": ["GDP", "GDPC1", "UNRATE", "CPIAUCSL", "FEDFUNDS"],
        "industrial": ["INDPRO", "IPMAN", "CAPUTLG3111A2S"],
        "trade": ["BOPGSTB", "IMPGS", "EXPGS"],
        "commodities": ["PPIACO", "WPU101", "WPU1022", "PPIIDC"],
        "energy": ["DCOILWTICO", "DCOILBRENTEU", "DHHNGSP"],
        "risk": ["VIXCLS", "DCPF3M", "DTB3", "T10Y2Y"]   # TEDRATE arrêté en 2022 (lot 8, 20/12/2026)
    }

    def __init__(self, api_key: Optional[str] = None, cache_ttl: int = 3600,
                 batch_caller: Optional[BatchAPICaller] = None):
        """
        Initialise le connecteur FRED

        Args:
            api_key: Cle API (defaut: variable d'environnement)
            cache_ttl: Duree de vie du cache en secondes
            batch_caller: Instance BatchAPICaller pour requetes groupees
        """
        self.api_key = api_key or os.getenv("FRED_API_KEY")
        self.cache = {}
        self.cache_ttl = cache_ttl
        self.batch_caller = batch_caller

        if not self.api_key:
            logger.warning("[FRED] Cle API non configuree")
        else:
            if batch_caller:
                logger.info("[FRED] Connecteur initialise avec BatchAPICaller")
            else:
                logger.info("[FRED] Connecteur initialise (mode individuel)")

    def _get_cached(self, cache_key: str) -> Optional[Any]:
        """Recupere une valeur du cache si valide"""
        if cache_key in self.cache:
            data, timestamp = self.cache[cache_key]
            if datetime.now() - timestamp < timedelta(seconds=self.cache_ttl):
                return data
        return None

    def _set_cache(self, cache_key: str, data: Any):
        """Stocke une valeur dans le cache"""
        self.cache[cache_key] = (data, datetime.now())

    def get_series(self, series_id: str, limit: int = 12) -> Optional[Dict]:
        """
        Recupere une serie economique

        Args:
            series_id: Identifiant de la serie (GDP, UNRATE, etc.)
            limit: Nombre d'observations max

        Returns:
            Dict avec les observations et metadata
        """
        if not self.api_key:
            return None

        series_id = series_id.upper()
        cache_key = f"series_{series_id}_{limit}"

        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            # Recuperer metadata
            meta_url = f"{self.BASE_URL}/series"
            meta_params = {
                "series_id": series_id,
                "api_key": self.api_key,
                "file_type": "json"
            }
            meta_resp = requests.get(meta_url, params=meta_params, timeout=10)
            meta_data = meta_resp.json()

            # Recuperer observations
            obs_url = f"{self.BASE_URL}/series/observations"
            obs_params = {
                "series_id": series_id,
                "api_key": self.api_key,
                "file_type": "json",
                "limit": limit,
                "sort_order": "desc"
            }
            obs_resp = requests.get(obs_url, params=obs_params, timeout=10)
            obs_data = obs_resp.json()

            if "observations" in obs_data:
                series_info = meta_data.get("seriess", [{}])[0] if "seriess" in meta_data else {}

                result = {
                    "series_id": series_id,
                    "title": series_info.get("title", series_id),
                    "units": series_info.get("units", ""),
                    "frequency": series_info.get("frequency", ""),
                    "latest_date": obs_data["observations"][0]["date"] if obs_data["observations"] else None,
                    "latest_value": float(obs_data["observations"][0]["value"]) if obs_data["observations"] and obs_data["observations"][0]["value"] != "." else None,
                    "observations": [
                        {
                            "date": o["date"],
                            "value": float(o["value"]) if o["value"] != "." else None
                        }
                        for o in obs_data["observations"]
                    ]
                }
                self._set_cache(cache_key, result)
                return result
            else:
                return None

        except Exception as e:
            logger.error(f"[FRED] Erreur serie {series_id}: {e}")
            return None

    def get_multiple_series(self, series_ids: List[str]) -> Dict[str, Any]:
        """
        Recupere plusieurs series economiques

        Args:
            series_ids: Liste d'identifiants

        Returns:
            Dict avec toutes les series
        """
        results = {}
        for series_id in series_ids:
            data = self.get_series(series_id)
            if data:
                results[series_id] = data
        return results

    def get_group(self, group_name: str) -> Dict[str, Any]:
        """
        Recupere un groupe thematique de series

        Args:
            group_name: Nom du groupe (macro, industrial, trade, etc.)

        Returns:
            Dict avec toutes les series du groupe
        """
        if group_name not in self.SERIES_GROUPS:
            logger.warning(f"[FRED] Groupe {group_name} inconnu")
            return {}

        return self.get_multiple_series(self.SERIES_GROUPS[group_name])

    def get_economic_snapshot(self) -> Dict[str, Any]:
        """
        Recupere un snapshot des indicateurs economiques cles

        Returns:
            Dict avec indicateurs principaux
        """
        key_series = ["GDP", "UNRATE", "CPIAUCSL", "FEDFUNDS", "INDPRO", "VIXCLS"]
        data = self.get_multiple_series(key_series)

        snapshot = {
            "timestamp": datetime.now().isoformat(),
            "indicators": {}
        }

        for series_id, series_data in data.items():
            if series_data:
                snapshot["indicators"][series_id] = {
                    "title": series_data["title"],
                    "value": series_data["latest_value"],
                    "date": series_data["latest_date"],
                    "units": series_data["units"]
                }

        return snapshot

    def get_commodity_indices(self) -> Dict[str, Any]:
        """
        Recupere les indices de commodites

        Returns:
            Dict avec indices PPI commodites
        """
        return self.get_group("commodities")

    def get_risk_indicators(self) -> Dict[str, Any]:
        """
        Recupere les indicateurs de risque

        Returns:
            Dict avec VIX, TED Spread, Yield Curve
        """
        return self.get_group("risk")

    def get_trade_balance(self) -> Optional[Dict]:
        """
        Recupere la balance commerciale US

        Returns:
            Dict avec balance et details
        """
        data = self.get_group("trade")

        if not data:
            return None

        return {
            "balance": data.get("BOPGSTB", {}).get("latest_value"),
            "imports": data.get("IMPGS", {}).get("latest_value"),
            "exports": data.get("EXPGS", {}).get("latest_value"),
            "date": data.get("BOPGSTB", {}).get("latest_date")
        }

    # ============================================================================
    # MÉTHODES BATCH (Phase 3)
    # ============================================================================

    def get_series_batch(self, series_ids: List[str]) -> Dict[str, Any]:
        """
        Récupère plusieurs séries FRED en utilisant BatchAPICaller.

        Args:
            series_ids: Liste des IDs de séries FRED

        Returns:
            Dict mapping series_id -> résultat de get_series
        """
        if not self.batch_caller or not BatchAPICaller:
            # Fallback: appels individuels
            logger.info(f"[FRED] Fallback individuel pour {len(series_ids)} séries")
            results = {}
            for series_id in series_ids:
                results[series_id] = self.get_series(series_id)
            return results

        try:
            # Exécuter la méthode asynchrone
            return asyncio.run(self._get_series_batch_async(series_ids))
        except Exception as e:
            logger.error(f"[FRED] Erreur batch: {e}")
            # Fallback individuel
            results = {}
            for series_id in series_ids:
                results[series_id] = self.get_series(series_id)
            return results

    async def _get_series_batch_async(self, series_ids: List[str]) -> Dict[str, Any]:
        """
        Version asynchrone de la récupération batch de séries.
        """
        if not self.batch_caller:
            return {}

        # Préparer les requêtes batch
        requests = []
        for series_id in series_ids:
            request = {
                'key': series_id,
                'series_id': series_id,
                'request_type': 'series'
            }
            requests.append(request)

        # Créer la requête batch
        batch_request = BatchRequest(
            api_type='fred',
            requests=requests,
            batch_key=f'fred_series_batch_{len(series_ids)}'
        )

        # Exécuter le batch
        batch_result = await self.batch_caller.call_batch(batch_request)

        if not batch_result.success:
            logger.warning("[FRED] Batch échoué, fallback individuel")
            return {}

        # Transformer les résultats bruts en format standard
        results = {}
        for series_id in series_ids:
            raw_data = batch_result.data.get(series_id)
            if not raw_data:
                results[series_id] = None
                continue

            # Convertir le format batch en format standard
            results[series_id] = {
                "series_id": series_id,
                "title": raw_data.get("title", series_id),
                "latest_date": raw_data.get("latest_date"),
                "latest_value": raw_data.get("latest_value"),
                "frequency": raw_data.get("frequency", "Monthly"),
                "units": raw_data.get("units", ""),
                "history": raw_data.get("history", []),
                "from_batch": True
            }

        logger.info(f"[FRED] Batch traité: {len(results)} séries")
        return results

    def get_group_batch(self, group_name: str) -> Dict[str, Any]:
        """
        Récupère un groupe de séries en utilisant BatchAPICaller.
        """
        if group_name not in self.SERIES_GROUPS:
            logger.warning(f"[FRED] Groupe {group_name} non reconnu")
            return {}

        series_ids = self.SERIES_GROUPS[group_name]
        return self.get_series_batch(series_ids)


# Export global
window_FREDConnector = FREDConnector
