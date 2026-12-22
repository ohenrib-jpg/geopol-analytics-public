"""
BOJ Connector — Bank of Japan Time-Series Data Search API
Donnees macro-economiques japonaises : taux directeur, marche monetaire,
taux de change, TANKAN, prix, balance des paiements, masse monetaire.

API publique sans authentification.
Documentation : https://www.boj.or.jp/en/statistics/outline/notice_2026/not260218a.html
Limites : 250 codes serie/requete, 60 000 points/requete.
"""

import requests
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class BOJConnector(ConnectorBase):
    """Connecteur vers l'API BOJ Time-Series Data Search"""

    CONNECTOR_NAME = 'boj'
    BASE_URL = "https://www.stat-search.boj.or.jp/api/v1"
    REQUIRED_CONFIG = []  # Pas de cle API requise
    TIMEOUT_DEFAULT = 30

    # ================================================================
    # Bases de donnees disponibles
    # ================================================================
    DATABASES = {
        'FM01': 'Call Rates (Daily)',
        'FM02': 'Money Market Rates (Monthly)',
        'FM08': 'Exchange Rates (Daily, Monthly)',
        'FM09': 'Effective Exchange Rates (Monthly)',
        'IR01': 'Basic Discount/Loan Rate (Official Policy Rate)',
        'IR02': 'Interest Rates Complementary Lending/Deposit',
        'PR01': 'Corporate Goods Price Index (CGPI)',
        'CO':   'Short-Term Economic Survey (TANKAN)',
        'BP01': 'Balance of Payments',
        'MD02': 'Money Stock',
        'BS01': 'Flow of Funds',
    }

    # ================================================================
    # Series cles — codes verifies contre l'API reelle
    # ================================================================
    KEY_SERIES = {
        # --- Taux directeur & marche monetaire ---
        'call_rate_daily': {
            'db': 'FM01', 'code': 'STRDCLUCON',
            'label': 'Call Rate Uncollateralized Overnight Average (Daily)',
            'unit': '%', 'freq': 'daily',
        },
        'call_rate_monthly': {
            'db': 'FM02', 'code': 'STRECLUCON',
            'label': 'Call Rate Uncollateralized Overnight End-of-Month',
            'unit': '%', 'freq': 'monthly',
        },
        'policy_rate': {
            'db': 'IR01', 'code': 'MADR1M',
            'label': 'Basic Discount Rate (Policy Rate)',
            'unit': '%', 'freq': 'monthly',
        },

        # --- Taux de change ---
        'usdjpy_eom': {
            'db': 'FM08', 'code': 'FXERM06',
            'label': 'USD/JPY Spot 17h JST End-of-Month',
            'unit': 'JPY/USD', 'freq': 'monthly',
        },
        'eurjpy_eom': {
            'db': 'FM08', 'code': 'FXERM01',
            'label': 'EUR/JPY Spot End-of-Month',
            'unit': 'JPY/EUR', 'freq': 'monthly',
        },

        # --- Taux de change effectif (BIS broad) ---
        'neer': {
            'db': 'FM09', 'code': 'FX180110001',
            'label': 'Nominal Effective Exchange Rate',
            'unit': 'index', 'freq': 'monthly',
        },
        'reer': {
            'db': 'FM09', 'code': 'FX180110002',
            'label': 'Real Effective Exchange Rate',
            'unit': 'index', 'freq': 'monthly',
        },

        # --- Prix (CGPI / Producer Price Index) ---
        'ppi_all': {
            'db': 'PR01', 'code': 'PRCG20_2200000000',
            'label': 'Producer Price Index All Commodities',
            'unit': 'index', 'freq': 'monthly',
        },
        'export_price_yen': {
            'db': 'PR01', 'code': 'PRCG20_2400000000',
            'label': 'Export Price Index (Yen basis)',
            'unit': 'index', 'freq': 'monthly',
        },
        'import_price_yen': {
            'db': 'PR01', 'code': 'PRCG20_2600000000',
            'label': 'Import Price Index (Yen basis)',
            'unit': 'index', 'freq': 'monthly',
        },

        # --- TANKAN ---
        'tankan_large_mfg': {
            'db': 'CO', 'code': 'TK99F1000601GCQ01000',
            'label': 'TANKAN Large Manufacturing DI (Business Conditions)',
            'unit': '%pt', 'freq': 'quarterly',
        },
        'tankan_large_nonmfg': {
            'db': 'CO', 'code': 'TK99F2000601GCQ01000',
            'label': 'TANKAN Large Non-Manufacturing DI',
            'unit': '%pt', 'freq': 'quarterly',
        },
        'tankan_all_industries': {
            'db': 'CO', 'code': 'TK99F0000601GCQ01000',
            'label': 'TANKAN Large All Industries DI',
            'unit': '%pt', 'freq': 'quarterly',
        },

        # --- Balance des paiements ---
        'current_account': {
            'db': 'BP01', 'code': 'BPBP6JYNCB',
            'label': 'Current Account Net Balance',
            'unit': 'JPY 100M', 'freq': 'monthly',
        },
        'trade_balance': {
            'db': 'BP01', 'code': 'BPBP6JYNTB',
            'label': 'Goods Trade Balance (Net)',
            'unit': 'JPY 100M', 'freq': 'monthly',
        },
        'goods_services_balance': {
            'db': 'BP01', 'code': 'BPBP6JYNTS',
            'label': 'Goods & Services Net Balance',
            'unit': 'JPY 100M', 'freq': 'monthly',
        },

        # --- Masse monetaire ---
        'money_stock_m2': {
            'db': 'MD02', 'code': 'MAM1NAM2M2MO',
            'label': 'Money Stock M2 (Average Outstanding)',
            'unit': 'JPY 100M', 'freq': 'monthly',
        },
        'money_stock_m3': {
            'db': 'MD02', 'code': 'MAM1NAM3M3MO',
            'label': 'Money Stock M3 (Average Outstanding)',
            'unit': 'JPY 100M', 'freq': 'monthly',
        },
    }

    # Groupes thematiques
    SERIES_GROUPS = {
        'policy_rates': ['call_rate_daily', 'call_rate_monthly', 'policy_rate'],
        'forex': ['usdjpy_eom', 'eurjpy_eom'],
        'effective_rates': ['neer', 'reer'],
        'prices': ['ppi_all', 'export_price_yen', 'import_price_yen'],
        'tankan': ['tankan_large_mfg', 'tankan_large_nonmfg', 'tankan_all_industries'],
        'balance_of_payments': ['current_account', 'trade_balance', 'goods_services_balance'],
        'money_stock': ['money_stock_m2', 'money_stock_m3'],
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        config = config or {}
        super().__init__(config, **kwargs)
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'Accept-Encoding': 'gzip',
            'User-Agent': 'GeopolAnalytics/1.0',
        })
        self.logger.info("[BOJ] Connecteur initialise (pas de cle API requise)")

    # ================================================================
    # ConnectorBase abstract methods
    # ================================================================

    def test_connection(self) -> bool:
        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/getMetadata",
                params={'format': 'json', 'lang': 'en', 'db': 'IR01'},
                timeout=self.TIMEOUT_DEFAULT
            )
            data = resp.json()
            return data.get('STATUS') == 200
        except Exception as e:
            self.logger.error(f"[BOJ] Erreur test connexion: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        return {
            'status': 'healthy' if self.test_connection() else 'unhealthy',
            'service': 'BOJ',
            'api_key_configured': True,
            'base_url': self.BASE_URL,
        }

    # ================================================================
    # Methode API brute
    # ================================================================

    def get_data(self, db: str, code: str,
                 start_date: Optional[str] = None,
                 end_date: Optional[str] = None) -> Optional[Dict]:
        """
        Recupere des donnees via /getDataCode.

        Args:
            db: Base de donnees (FM01, IR01, CO, etc.)
            code: Code serie BOJ (ex: STRDCLUCON)
            start_date: Date debut format YYYYMM (ex: 202401)
            end_date: Date fin format YYYYMM

        Returns:
            Dict avec observations et metadata, ou None
        """
        cache_key = f"data_{db}_{code}_{start_date}_{end_date}"
        cached = self._get_cached(cache_key)
        if cached:
            self.logger.debug(f"[BOJ] Cache hit: {cache_key}")
            return cached

        params = {
            'format': 'json',
            'lang': 'en',
            'db': db,
            'code': code,
        }
        if start_date:
            params['startDate'] = start_date
        if end_date:
            params['endDate'] = end_date

        try:
            self._apply_rate_limit()
            self._log_request('GET', '/getDataCode', params)

            resp = self.session.get(
                f"{self.BASE_URL}/getDataCode",
                params=params,
                timeout=self.TIMEOUT_DEFAULT
            )
            resp.raise_for_status()
            data = resp.json()

            if data.get('STATUS') != 200:
                self.logger.warning(
                    f"[BOJ] Status {data.get('STATUS')} pour {db}/{code}: "
                    f"{data.get('MESSAGE', '')}"
                )
                return None

            result = self._parse_resultset(data, db, code)

            # Pagination
            next_pos = data.get('NEXTPOSITION')
            result['has_more'] = next_pos is not None
            if next_pos:
                result['next_position'] = next_pos

            self._set_cache(cache_key, result, ttl=3600)
            return result

        except requests.exceptions.Timeout:
            self.logger.warning(f"[BOJ] Timeout {db}/{code}")
            return None
        except requests.exceptions.HTTPError as e:
            self.logger.error(f"[BOJ] HTTP {e.response.status_code} pour {db}/{code}")
            return None
        except Exception as e:
            self.logger.error(f"[BOJ] Erreur {db}/{code}: {e}")
            return None

    def get_data_paginated(self, db: str, code: str,
                           start_date: Optional[str] = None,
                           end_date: Optional[str] = None,
                           max_pages: int = 5) -> Optional[Dict]:
        """
        Recupere toutes les pages de donnees (pagination automatique).
        """
        all_observations = []
        position = None

        for page in range(max_pages):
            params = {
                'format': 'json', 'lang': 'en',
                'db': db, 'code': code,
            }
            if start_date:
                params['startDate'] = start_date
            if end_date:
                params['endDate'] = end_date
            if position:
                params['startPosition'] = position

            try:
                self._apply_rate_limit()
                resp = self.session.get(
                    f"{self.BASE_URL}/getDataCode",
                    params=params,
                    timeout=self.TIMEOUT_DEFAULT
                )
                resp.raise_for_status()
                data = resp.json()

                if data.get('STATUS') != 200:
                    break

                parsed = self._parse_resultset(data, db, code)
                all_observations.extend(parsed.get('observations', []))

                next_pos = data.get('NEXTPOSITION')
                if not next_pos:
                    break
                position = next_pos

            except Exception as e:
                self.logger.error(f"[BOJ] Pagination page {page}: {e}")
                break

        if not all_observations:
            return None

        return {
            'success': True,
            'db': db,
            'code': code,
            'observations': all_observations,
            'total_count': len(all_observations),
        }

    def get_metadata(self, db: str) -> Optional[Dict]:
        """Recupere les metadonnees d'une base (liste des series)."""
        cache_key = f"metadata_{db}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            self._apply_rate_limit()
            resp = self.session.get(
                f"{self.BASE_URL}/getMetadata",
                params={'format': 'json', 'lang': 'en', 'db': db},
                timeout=self.TIMEOUT_DEFAULT
            )
            resp.raise_for_status()
            data = resp.json()

            if data.get('STATUS') != 200:
                return None

            series_list = []
            for s in data.get('RESULTSET', []):
                if s.get('SERIES_CODE'):
                    series_list.append({
                        'code': s['SERIES_CODE'],
                        'name': s.get('NAME_OF_TIME_SERIES', ''),
                        'unit': s.get('UNIT', ''),
                        'frequency': s.get('FREQUENCY', ''),
                        'category': s.get('CATEGORY', ''),
                    })

            result = {
                'success': True,
                'db': db,
                'series_count': len(series_list),
                'series': series_list,
            }
            self._set_cache(cache_key, result, ttl=86400)
            return result

        except Exception as e:
            self.logger.error(f"[BOJ] Erreur metadata {db}: {e}")
            return None

    # ================================================================
    # Methodes thematiques (interface haut-niveau)
    # ================================================================

    def get_policy_rate(self, months_back: int = 24) -> Optional[Dict]:
        """Taux directeur BOJ (Basic Discount Rate)"""
        start = self._months_ago(months_back)
        result = self.get_data('IR01', 'MADR1M', start_date=start)
        return self._with_latest(result)

    def get_call_rate(self, months_back: int = 6) -> Optional[Dict]:
        """Call Rate Uncollateralized Overnight (daily average)"""
        start = self._months_ago(months_back)
        return self._with_latest(self.get_data('FM01', 'STRDCLUCON', start_date=start))

    def get_usdjpy(self, months_back: int = 12) -> Optional[Dict]:
        """USD/JPY spot end-of-month (Tokyo 17h)"""
        start = self._months_ago(months_back)
        return self._with_latest(self.get_data('FM08', 'FXERM06', start_date=start))

    def get_eurjpy(self, months_back: int = 12) -> Optional[Dict]:
        """EUR/JPY spot end-of-month"""
        start = self._months_ago(months_back)
        return self._with_latest(self.get_data('FM08', 'FXERM01', start_date=start))

    def get_effective_exchange_rates(self, months_back: int = 60) -> Optional[Dict]:
        """NEER et REER (BIS broad)"""
        start = self._months_ago(months_back)
        neer = self._with_latest(self.get_data('FM09', 'FX180110001', start_date=start))
        reer = self._with_latest(self.get_data('FM09', 'FX180110002', start_date=start))
        return {'success': True, 'neer': neer, 'reer': reer}

    def get_tankan(self, quarters_back: int = 12) -> Optional[Dict]:
        """
        TANKAN — enquete trimestrielle de sentiment des entreprises.
        Large Manufacturing DI = indicateur leader emotionnel.
        startDate format YYYYQQ (ex: 202401 = Q1 2024).
        """
        start = self._quarters_ago(quarters_back)
        mfg = self._with_latest(
            self.get_data('CO', 'TK99F1000601GCQ01000', start_date=start))
        nonmfg = self._with_latest(
            self.get_data('CO', 'TK99F2000601GCQ01000', start_date=start))
        all_ind = self._with_latest(
            self.get_data('CO', 'TK99F0000601GCQ01000', start_date=start))
        return {
            'success': True,
            'large_manufacturing': mfg,
            'large_non_manufacturing': nonmfg,
            'all_industries': all_ind,
        }

    def get_ppi(self, months_back: int = 24) -> Optional[Dict]:
        """Producer Price Index (CGPI)"""
        start = self._months_ago(months_back)
        return {
            'success': True,
            'all_commodities': self._with_latest(
                self.get_data('PR01', 'PRCG20_2200000000', start_date=start)),
            'export_prices': self._with_latest(
                self.get_data('PR01', 'PRCG20_2400000000', start_date=start)),
            'import_prices': self._with_latest(
                self.get_data('PR01', 'PRCG20_2600000000', start_date=start)),
        }

    def get_balance_of_payments(self, months_back: int = 24) -> Optional[Dict]:
        """Balance des paiements : compte courant + balance commerciale"""
        start = self._months_ago(months_back)
        return {
            'success': True,
            'current_account': self._with_latest(
                self.get_data('BP01', 'BPBP6JYNCB', start_date=start)),
            'trade_balance': self._with_latest(
                self.get_data('BP01', 'BPBP6JYNTB', start_date=start)),
        }

    def get_money_stock(self, months_back: int = 24) -> Optional[Dict]:
        """Masse monetaire M2 et M3"""
        start = self._months_ago(months_back)
        return {
            'success': True,
            'm2': self._with_latest(
                self.get_data('MD02', 'MAM1NAM2M2MO', start_date=start)),
            'm3': self._with_latest(
                self.get_data('MD02', 'MAM1NAM3M3MO', start_date=start)),
        }

    # ================================================================
    # Snapshot composite pour OMEGA/Trade-Bot
    # ================================================================

    def get_japan_snapshot(self) -> Dict[str, Any]:
        """
        Snapshot complet Japon pour le moteur d'intelligence.
        Retourne les dernieres valeurs de chaque indicateur cle.
        """
        snapshot = {
            'source': 'boj',
            'timestamp': datetime.utcnow().isoformat(),
            'indicators': {},
        }

        fetchers = [
            ('boj_policy_rate', 'IR01', 'MADR1M', 'BOJ Policy Rate (%)', 6),
            ('usdjpy', 'FM08', 'FXERM06', 'USD/JPY', 3),
            ('call_rate', 'FM01', 'STRDCLUCON', 'Call Rate Overnight (%)', 3),
            ('neer', 'FM09', 'FX180110001', 'NEER Index', 6),
            ('reer', 'FM09', 'FX180110002', 'REER Index', 6),
            ('ppi_all', 'PR01', 'PRCG20_2200000000', 'PPI All Commodities', 3),
        ]

        for key, db, code, label, mb in fetchers:
            try:
                result = self._with_latest(
                    self.get_data(db, code, start_date=self._months_ago(mb)))
                if result and result.get('latest_value') is not None:
                    snapshot['indicators'][key] = {
                        'value': result['latest_value'],
                        'date': result.get('latest_date'),
                        'label': label,
                    }
            except Exception as e:
                self.logger.debug(f"[BOJ] Snapshot {key}: {e}")

        # TANKAN (dernier trimestre)
        try:
            tankan = self.get_data(
                'CO', 'TK99F1000601GCQ01000',
                start_date=self._quarters_ago(4))
            tankan = self._with_latest(tankan)
            if tankan and tankan.get('latest_value') is not None:
                # Le trimestre précédent aussi : OMEGA juge le TANKAN sur sa variation, pas sur son niveau (O1)
                valid = [o for o in tankan.get('observations') or [] if o.get('value') is not None]
                previous = valid[-2] if len(valid) >= 2 else {}
                snapshot['indicators']['tankan_mfg'] = {
                    'value': tankan['latest_value'],
                    'date': tankan.get('latest_date'),
                    'previous': previous.get('value'),
                    'previous_date': previous.get('date'),
                    'label': 'TANKAN Large Mfg DI',
                }
        except Exception as e:
            self.logger.debug(f"[BOJ] Snapshot tankan: {e}")

        return snapshot

    # ================================================================
    # Interface compatible FRED : get_group / get_series
    # ================================================================

    def get_group(self, group_name: str, months_back: int = 24) -> Optional[Dict]:
        """Recupere toutes les series d'un groupe thematique."""
        if group_name not in self.SERIES_GROUPS:
            self.logger.warning(f"[BOJ] Groupe inconnu: {group_name}")
            return None

        results = {}
        start = self._months_ago(months_back)

        for key in self.SERIES_GROUPS[group_name]:
            spec = self.KEY_SERIES.get(key)
            if not spec:
                continue
            data = self._with_latest(
                self.get_data(spec['db'], spec['code'], start_date=start))
            results[key] = {
                'data': data,
                'label': spec['label'],
                'unit': spec['unit'],
                'freq': spec['freq'],
            }

        return {'success': True, 'group': group_name, 'series': results}

    def get_series(self, series_key: str, months_back: int = 24) -> Optional[Dict]:
        """Recupere une serie par sa cle logique."""
        spec = self.KEY_SERIES.get(series_key)
        if not spec:
            self.logger.warning(f"[BOJ] Serie inconnue: {series_key}")
            return None

        start = self._months_ago(months_back)
        result = self._with_latest(
            self.get_data(spec['db'], spec['code'], start_date=start))

        if result:
            result['label'] = spec['label']
            result['unit'] = spec['unit']
            result['freq'] = spec['freq']

        return result

    # ================================================================
    # Parsing — structure reelle de la reponse BOJ JSON
    #
    # {
    #   "STATUS": 200,
    #   "RESULTSET": [
    #     {
    #       "SERIES_CODE": "...",
    #       "NAME_OF_TIME_SERIES": "...",
    #       "UNIT": "...",
    #       "FREQUENCY": "...",
    #       "CATEGORY": "...",
    #       "LAST_UPDATE": 20260827,
    #       "VALUES": {
    #         "SURVEY_DATES": [202601, 202602, ...],
    #         "VALUES": [1.25, 1.25, ...]
    #       }
    #     }
    #   ]
    # }
    # ================================================================

    def _parse_resultset(self, data: Dict, db: str, code: str) -> Dict:
        """Parse la reponse BOJ en format standard."""
        observations = []
        series_meta = {}

        resultset = data.get('RESULTSET', [])

        # Prendre la premiere serie qui correspond
        series = resultset[0] if resultset else None

        if series:
            series_meta = {
                'series_code': series.get('SERIES_CODE', ''),
                'name': series.get('NAME_OF_TIME_SERIES', ''),
                'unit': series.get('UNIT', ''),
                'frequency': series.get('FREQUENCY', ''),
                'category': series.get('CATEGORY', ''),
                'last_update': series.get('LAST_UPDATE'),
            }

            values_block = series.get('VALUES', {})
            dates = values_block.get('SURVEY_DATES', [])
            values = values_block.get('VALUES', [])

            for dt, val in zip(dates, values):
                value = None
                if val is not None:
                    try:
                        value = float(val)
                    except (ValueError, TypeError):
                        pass

                observations.append({
                    'date': str(dt),
                    'value': value,
                })

        return {
            'success': True,
            'db': db,
            'code': code,
            'metadata': series_meta,
            'observations': observations,
            'count': len(observations),
        }

    # ================================================================
    # Utilitaires
    # ================================================================

    @staticmethod
    def _months_ago(months: int) -> str:
        """Retourne YYYYMM pour N mois en arriere."""
        d = datetime.now() - timedelta(days=months * 30)
        return d.strftime('%Y%m')

    @staticmethod
    def _quarters_ago(quarters: int) -> str:
        """Retourne YYYYQQ pour N trimestres en arriere (format BOJ quarterly)."""
        now = datetime.now()
        current_q = (now.month - 1) // 3 + 1
        target_q = current_q - quarters
        target_year = now.year
        while target_q <= 0:
            target_q += 4
            target_year -= 1
        return f"{target_year}{target_q:02d}"

    @staticmethod
    def _with_latest(result: Optional[Dict]) -> Optional[Dict]:
        """Ajoute latest_value/latest_date si observations non vides."""
        if not result or not result.get('observations'):
            return result
        # Filtrer les None
        valid = [o for o in result['observations'] if o.get('value') is not None]
        if valid:
            latest = valid[-1]
            result['latest_value'] = latest['value']
            result['latest_date'] = latest['date']
        return result
