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
from Flask.modules.core.shared.connectors import ConnectorBase

try:
    from ...optimized import BatchAPICaller, BatchRequest
except ImportError:
    BatchAPICaller = None
    BatchRequest = None

logger = logging.getLogger(__name__)


# Sous-indices de l'IPC américain lus par l'ICR des États-Unis : identifiant FRED -> composante de l'ICR.
# Identifiants FRED, pas ceux du BLS : le logement du BLS (CUSR0000SAH) s'appelle CPIHOSSL chez FRED ; sous l'ancien
# nom, FRED ne rendait rien et le logement manquait toujours (constaté sur le serveur le 17/10/2026).
US_CPI_COMPONENTS = {
    'CPIHOSSL': 'housing',
    'CPIUFDSL': 'food',
    'CPIENGSL': 'energy',
    'CPITRNSL': 'transport',
    'CPIMEDSL': 'health',
    'CUUR0000SEEE': 'digital',
    'CPIAPPSL': 'misc',               # habillement, rangé en « divers »
}


class FREDConnector(ConnectorBase):
    """Connecteur vers l'API FRED (Federal Reserve Economic Data)"""

    CONNECTOR_NAME = 'fred'
    BASE_URL = "https://api.stlouisfed.org/fred"
    REQUIRED_CONFIG = ['api_key']
    TIMEOUT_DEFAULT = 20  # augmente de 10s — FRED lent la nuit (timeouts constates 2026-08-26)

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
        "IPG2211A2N": "IPG2211A2N",            # Production electricite
        "GASREGCOVW": "GASREGCOVW",            # Prix essence reguliere ($/gallon)

        # Indicateurs de risque
        "VIXCLS": "VIXCLS",                    # VIX (volatilite)
        "TEDRATE": "TEDRATE",                  # TED Spread (risque credit)
        "T10Y2Y": "T10Y2Y",                    # Spread 10Y-2Y (recession)

        # NBER Business Cycle (recession dating depuis 1854)
        "USREC": "USREC",                      # Recession indicator 0/1 (peak+1 -> trough)
        "USRECM": "USRECM",                    # Recession indicator (peak -> trough)
        "USRECP": "USRECP",                    # Recession indicator (peak -> pre-trough)

        # Obligations souveraines (taux long terme OECD via FRED)
        "IRLTLT01FRM156N": "IRLTLT01FRM156N",  # OAT France 10 ans
        "IRLTLT01DEM156N": "IRLTLT01DEM156N",  # Bund Allemagne 10 ans
        "IRLTLT01JPM156N": "IRLTLT01JPM156N",  # JGB Japon 10 ans
        "IRLTLT01GBM156N": "IRLTLT01GBM156N",  # Gilt Royaume-Uni 10 ans
        "IRLTLT01ITM156N": "IRLTLT01ITM156N",  # BTP Italie 10 ans
        "IRLTLT01CAM156N": "IRLTLT01CAM156N",  # Canada 10 ans
        "IRLTLT01ESM156N": "IRLTLT01ESM156N",  # Bonos Espagne 10 ans

        # Taux court terme OECD (pour carry trade)
        "IRSTCI01GBM156N": "IRSTCI01GBM156N",  # UK short-term rate
        "ECBDFR": "ECBDFR",                    # ECB Deposit Facility Rate

        # Taux bancaires (Bankrate Monitor)
        "CD6NRNJ": "CD6NRNJ",                  # Taux CD 6 mois
        "MMNRNJ": "MMNRNJ",                    # Taux Money Market
        "DPRIME": "DPRIME",                     # Prime Rate
        "MORTGAGE30US": "MORTGAGE30US",         # Hypotheque 30 ans
        "MORTGAGE15US": "MORTGAGE15US",         # Hypotheque 15 ans
        "TERMCBCCALLNS": "TERMCBCCALLNS",       # Taux carte credit

        # Couts du travail
        "CES0500000003": "CES0500000003",       # Salaire horaire moyen
        "ECIWAG": "ECIWAG",                     # Indice cout emploi
        "ULCNFB": "ULCNFB",                    # Cout unitaire travail

        # Ratios dette federale
        "GFDEGDQ188S": "GFDEGDQ188S",          # Dette publique % PIB
        "FYGFDPUN": "FYGFDPUN",                # Dette federale brute ($Md)
        "FDHBFIN": "FDHBFIN",                  # Dette detenue par le public ($Md)

        # Courbe Treasury (completer)
        "DGS2": "DGS2",                        # Treasury 2 ans
        "DGS5": "DGS5",                        # Treasury 5 ans
        "DGS30": "DGS30",                      # Treasury 30 ans

        # Sous-indices CPI US (pour ICR US)
        "CPIHOSSL": "CPIHOSSL",                # CPI Housing (CUSR0000SAH chez le BLS, inconnu de FRED)
        "CPIUFDSL": "CPIUFDSL",                # CPI Food
        "CPIENGSL": "CPIENGSL",                # CPI Energy
        "CPITRNSL": "CPITRNSL",                # CPI Transportation
        "CPIMEDSL": "CPIMEDSL",                # CPI Medical Care
        "CUUR0000SEEE": "CUUR0000SEEE",        # CPI Education (tuition)
        "CPIAPPSL": "CPIAPPSL",                # CPI Apparel

        # Consommation menages
        "PCE": "PCE",                          # Personal Consumption Expenditures
        "DSPIC96": "DSPIC96",                  # Revenu disponible reel
        "PSAVERT": "PSAVERT",                  # Taux d'epargne
        "UMCSENT": "UMCSENT",                  # Michigan Consumer Sentiment
        "RSAFS": "RSAFS",                      # Ventes au detail

        # Activite manufacturiere
        "MANEMP": "MANEMP",                    # Emploi manufacturier
        "DGORDER": "DGORDER",                  # Commandes biens durables
        "NEWORDER": "NEWORDER",                # Nouvelles commandes manufacturieres

        # Credit consommateur
        "TOTALSL": "TOTALSL",                  # Credit consommateur total
        "REVOLSL": "REVOLSL",                  # Credit revolving (cartes)
        "BUSLOANS": "BUSLOANS",                # Prets commerciaux

        # Treasury International Capital (TIC)
        "FDHBFIGN": "FDHBFIGN",                # Avoirs etrangers en Treasuries
        "BOGZ1FL263061105Q": "BOGZ1FL263061105Q",  # Flux nets capitaux etrangers

        # Immobilier US
        "CSUSHPINSA": "CSUSHPINSA",            # Case-Shiller Home Price Index
        "MSPUS": "MSPUS",                      # Prix median vente maisons

        # Taux reels TIPS (inflation-adjusted, marche-derive)
        "DFII5": "DFII5",                      # TIPS 5 ans (taux reel)
        "DFII10": "DFII10",                    # TIPS 10 ans (taux reel)
        "DFII20": "DFII20",                    # TIPS 20 ans (taux reel)
        "DFII30": "DFII30",                    # TIPS 30 ans (taux reel)

        # Breakeven inflation (anticipations marche)
        "T5YIE": "T5YIE",                      # Breakeven inflation 5 ans
        "T10YIE": "T10YIE",                    # Breakeven inflation 10 ans
        "T5YIFR": "T5YIFR",                    # Forward 5Y-5Y inflation expectation

        # FED balance sheet et liquidite
        "WALCL": "WALCL",                      # Actifs totaux FED (QE/QT tracker)
        "RRPONTSYD": "RRPONTSYD",              # Reverse repo overnight (drainage liquidite)
        "WRESBAL": "WRESBAL",                  # Reserves bancaires aupres de la FED
        "SOFR": "SOFR",                        # Secured Overnight Financing Rate

        # Term premium (prime de risque)
        "ACMTP10": "ACMTP10",                  # Term premium 10 ans (modele ACM)
    }

    # Groupes thematiques
    SERIES_GROUPS = {
        "macro": ["GDP", "GDPC1", "UNRATE", "CPIAUCSL", "FEDFUNDS"],
        "industrial": ["INDPRO", "IPMAN", "CAPUTLG3111A2S"],
        "trade": ["BOPGSTB", "IMPGS", "EXPGS"],
        "commodities": ["PPIACO", "WPU101", "WPU1022", "PPIIDC"],
        "energy": ["DCOILWTICO", "DCOILBRENTEU", "DHHNGSP", "IPG2211A2N", "GASREGCOVW"],
        # TEDRATE (arrêté le 21/01/2022 avec le LIBOR) remplacé par ses deux composantes successeures, DCPF3M − DTB3
        # (lot 8 de l'audit fonctionnel, 20/12/2026 ; Flask/modules/economic/credit_spread.py)
        "risk": ["VIXCLS", "DCPF3M", "DTB3", "T10Y2Y", "IRLTLT01FRM156N", "IRLTLT01DEM156N"],
        "sovereign_bonds": [
            "IRLTLT01FRM156N", "IRLTLT01DEM156N", "IRLTLT01JPM156N",
            "IRLTLT01GBM156N", "IRLTLT01ITM156N", "IRLTLT01CAM156N",
            "IRLTLT01ESM156N",
        ],
        "carry_rates": ["FEDFUNDS", "ECBDFR", "IRSTCI01GBM156N"],
        "bankrate": ["CD6NRNJ", "MMNRNJ", "DPRIME", "MORTGAGE30US", "MORTGAGE15US", "TERMCBCCALLNS"],
        "labor": ["CES0500000003", "ECIWAG", "ULCNFB"],
        "debt": ["GFDEGDQ188S", "FYGFDPUN", "FDHBFIN"],
        "treasury_curve": ["DGS2", "DGS5", "DGS10", "DGS30"],
        "cpi_components": list(US_CPI_COMPONENTS),
        "consumer": ["PCE", "DSPIC96", "PSAVERT", "UMCSENT", "RSAFS"],
        "manufacturing": ["MANEMP", "DGORDER", "NEWORDER"],
        "credit": ["TOTALSL", "REVOLSL", "BUSLOANS"],
        "tic": ["FDHBFIGN", "BOGZ1FL263061105Q"],
        "housing": ["CSUSHPINSA", "MSPUS"],
        "real_rates": ["DFII5", "DFII10", "DFII20", "DFII30"],
        "breakeven_inflation": ["T5YIE", "T10YIE", "T5YIFR"],
        "fed_policy": ["WALCL", "RRPONTSYD", "WRESBAL", "SOFR", "ACMTP10"],
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """
        Initialise le connecteur FRED

        Args:
            config: Dict avec api_key et autres paramètres
        """
        # Extraire api_key de config ou environnement
        api_key = config.get('api_key') if config else None
        api_key = api_key or os.getenv("FRED_API_KEY")

        # Mettre à jour config avec api_key
        config = config or {}
        config['api_key'] = api_key

        # Initialiser la classe parente
        super().__init__(config, **kwargs)

        self.session = requests.Session()
        self.batch_caller = None  # Initialisé si BatchAPICaller disponible

        if not api_key:
            self.logger.warning("[FRED] Cle API non configuree")
        else:
            self.logger.info("[FRED] Connecteur initialise")

    def test_connection(self) -> bool:
        """Teste la connexion à l'API FRED"""
        if not self.config.get('api_key'):
            return False

        try:
            self._apply_rate_limit()
            response = self.session.get(
                f"{self.BASE_URL}/series",
                params={
                    "series_id": "GDP",
                    "api_key": self.config['api_key'],
                    "file_type": "json"
                },
                timeout=self.TIMEOUT_DEFAULT
            )
            return response.status_code == 200
        except Exception as e:
            self.logger.error(f"[FRED] Erreur test connexion: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """Retourne le statut de santé du connecteur"""
        return {
            'status': 'healthy' if self.test_connection() else 'unhealthy',
            'service': 'FRED',
            'api_key_configured': bool(self.config.get('api_key')),
            'base_url': self.BASE_URL
        }

    def get_series(self, series_id: str, limit: int = 12) -> Optional[Dict]:
        """
        Recupere une serie economique

        Args:
            series_id: Identifiant de la serie (GDP, UNRATE, etc.)
            limit: Nombre d'observations max

        Returns:
            Dict avec les observations et metadata
        """
        if not self.config.get('api_key'):
            error = {
                'success': False,
                'error': 'API key not configured',
                'error_type': 'config'
            }
            self.logger.error("[FRED] Cle API non configuree")
            return error

        series_id = series_id.upper()
        cache_key = f"series_{series_id}_{limit}"

        # Vérifier le cache centralisé
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[FRED] Cache hit: {cache_key}")
            return cached

        try:
            self._apply_rate_limit()
            self._log_request('GET', f'/series/{series_id}', {'limit': limit})

            # Recuperer metadata
            meta_url = f"{self.BASE_URL}/series"
            meta_params = {
                "series_id": series_id,
                "api_key": self.config['api_key'],
                "file_type": "json"
            }
            meta_resp = self.session.get(meta_url, params=meta_params, timeout=self.TIMEOUT_DEFAULT)
            meta_data = meta_resp.json()

            # Recuperer observations
            obs_url = f"{self.BASE_URL}/series/observations"
            obs_params = {
                "series_id": series_id,
                "api_key": self.config['api_key'],
                "file_type": "json",
                "limit": limit,
                "sort_order": "desc"
            }
            obs_resp = self.session.get(obs_url, params=obs_params, timeout=self.TIMEOUT_DEFAULT)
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
                error_msg = f"No observations data for {series_id}"
                self.logger.error(f"[FRED] {error_msg}")
                return self._handle_error(Exception(error_msg), f"get_series({series_id})")

        except Exception as e:
            return self._handle_error(e, f"get_series({series_id})")

    def get_multiple_series(self, series_ids: List[str], limit: int = 12) -> Dict[str, Any]:
        """
        Recupere plusieurs series economiques

        Args:
            series_ids: Liste d'identifiants
            limit: Nombre d'observations par serie

        Returns:
            Dict avec toutes les series
        """
        results = {}
        for series_id in series_ids:
            data = self.get_series(series_id, limit=limit)
            if data and 'series_id' in data:  # Vérifier que c'est un résultat valide
                results[series_id] = data
        return results

    def get_group(self, group_name: str, limit: int = 12) -> Dict[str, Any]:
        """
        Recupere un groupe thematique de series

        Args:
            group_name: Nom du groupe (macro, industrial, trade, etc.)

        Returns:
            Dict avec toutes les series du groupe
        """
        if group_name not in self.SERIES_GROUPS:
            self.logger.warning(f"[FRED] Groupe {group_name} inconnu")
            return {}

        return self.get_multiple_series(self.SERIES_GROUPS[group_name], limit=limit)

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

    def get_bankrate_monitor(self) -> Dict[str, Any]:
        """Taux bancaires retail (Bankrate Monitor) : CD, Money Market, Prime, Hypotheques, Carte credit"""
        return self.get_group("bankrate")

    def get_labor_and_debt(self) -> Dict[str, Any]:
        """Couts du travail + ratios dette federale"""
        return {
            "labor": self.get_group("labor"),
            "debt": self.get_group("debt")
        }

    def get_treasury_curve(self) -> Dict[str, Any]:
        """Courbe Treasury (2Y, 5Y, 10Y, 30Y)"""
        return self.get_group("treasury_curve")

    def get_us_cpi_components(self) -> Dict[str, Any]:
        """Sous-indices CPI US (Housing, Food, Energy, Transport, Medical, Education, Apparel).
        13 observations : le meme mois un an plus tot est necessaire au glissement annuel."""
        return self.get_group("cpi_components", limit=13)

    def get_consumer_indicators(self) -> Dict[str, Any]:
        """Indicateurs consommation menages (PCE, revenu, epargne, sentiment, ventes detail)"""
        return self.get_group("consumer")

    def get_manufacturing(self) -> Dict[str, Any]:
        """Activite manufacturiere (emploi, commandes durables, nouvelles commandes)"""
        return self.get_group("manufacturing")

    def get_consumer_credit(self) -> Dict[str, Any]:
        """Credit consommateur (total, revolving, prets commerciaux)"""
        return self.get_group("credit")

    def get_tic_flows(self) -> Dict[str, Any]:
        """Treasury International Capital — avoirs etrangers et flux nets"""
        return self.get_group("tic")

    def get_housing(self) -> Dict[str, Any]:
        """Immobilier US (Case-Shiller index, prix median)"""
        return self.get_group("housing")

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
            self.logger.info(f"[FRED] Fallback individuel pour {len(series_ids)} séries")
            results = {}
            for series_id in series_ids:
                results[series_id] = self.get_series(series_id)
            return results

        try:
            # Exécuter la méthode asynchrone
            return asyncio.run(self._get_series_batch_async(series_ids))
        except Exception as e:
            self.logger.error(f"[FRED] Erreur batch: {e}")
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
            self.logger.warning("[FRED] Batch échoué, fallback individuel")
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

        self.logger.info(f"[FRED] Batch traité: {len(results)} séries")
        return results

    def get_group_batch(self, group_name: str) -> Dict[str, Any]:
        """
        Récupère un groupe de séries en utilisant BatchAPICaller.
        """
        if group_name not in self.SERIES_GROUPS:
            self.logger.warning(f"[FRED] Groupe {group_name} non reconnu")
            return {}

        series_ids = self.SERIES_GROUPS[group_name]
        return self.get_series_batch(series_ids)