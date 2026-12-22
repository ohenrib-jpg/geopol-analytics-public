"""
Connecteur AKShare pour les marchés asiatiques (Chine, Hong Kong)
Architecture similaire à yfinance_connector.py
Compatible avec cache_manager et indicators_data_collector

Refonte v2 (2026-02-15) :
- get_index_data() utilise les APIs spot batch (stock_zh_index_spot_sina + stock_hk_index_spot_em)
  au lieu de index_zh_a_hist (31s/indice → ~16s pour TOUS les indices)
- index_zh_a_hist conservé uniquement pour get_historical_data()
- Correction mapping CSI 500 (000905) et CSI New Energy (000941)
- Rate limiting : 2s entre appels batch, cache 10min pour spot data

Refonte v3 (2026-07-27) :
- 3 tiers d'indices stratégiques (geopolitical CN / macro global / HK presence)
- Filtrage dynamique par mots-clés sur 562 indices CN Sina + 56 indices globaux East Money
- East Money push2 bloqué (IPs non-CN) → Sina CN/HK fallback, global East Money OK
- get_strategic_indices() / get_global_indices() pour RAG/OMEGA/Investo-Meter
- sh000941 (absent Sina) redirigé vers sh000928 (CSI Energy)
"""

import logging
import os
import time
import akshare as ak
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from Flask.modules.core.shared.connectors import ConnectorBase

logger = logging.getLogger(__name__)


class AKShareConnector(ConnectorBase):
    """
    Connecteur pour les marchés asiatiques via AKShare
    Données: Shanghai, Shenzhen, Hong Kong, A-Shares
    """

    CONNECTOR_NAME = 'akshare'
    BASE_URL = "https://akshare.akfamily.xyz"
    REQUIRED_CONFIG = []  # Pas de clé API requise pour AKShare
    TIMEOUT_DEFAULT = 30  # Timeout adapté pour les marchés asiatiques

    # Table de traduction chinois -> anglais (colonnes AKShare)
    COLUMN_TRANSLATION = {
        # Identification
        '代码': 'code',
        '名称': 'name',
        '简称': 'short_name',
        '全称': 'full_name',
        '市场': 'market',
        '交易所': 'exchange',

        # Prix & variation
        '最新价': 'current_price',
        '收盘': 'close',
        '开盘': 'open',
        '最高': 'high',
        '最低': 'low',
        '今开': 'open_today',
        '昨收': 'prev_close',
        '涨跌幅': 'change_percent',
        '涨跌额': 'change',
        '涨跌': 'change_abs',

        # Volume & turnover
        '成交量': 'volume',
        '成交额': 'turnover',
        '量比': 'volume_ratio',

        # Dates
        '日期': 'date',
        '时间': 'time',
        '年份': 'year',
        '月份': 'month',
        '日': 'day',
        '时间戳': 'timestamp',

        # Ordre
        '序号': 'sequence',
        '内部编号': 'internal_id',

        # Spreads & ratios
        '振幅': 'amplitude',
        '换手率': 'turnover_rate',
        '市盈率': 'pe_ratio',
        '市盈率-动态': 'pe_ttm',
        '市净率': 'pb_ratio',
        '市销率': 'ps_ratio',
        '市现率': 'pcf_ratio',

        # Futures/commodities spécifiques
        '结算价': 'settlement',
        '昨结': 'prev_settlement',
        '持仓': 'open_interest',
        '仓差': 'position_change',
        '委买价': 'bid_price',
        '委卖价': 'ask_price',
        '买一': 'bid_1',
        '卖一': 'ask_1',
    }

    # ============================================================
    # Table de traduction des symboles asiatiques → AkShare
    # Clé interne (ex: 'sh000001') → infos pour lookup dans spot data
    # 'spot_code' = code tel qu'il apparaît dans stock_zh_index_spot_sina
    # 'symbol_ak' = code passé à index_zh_a_hist pour l'historique
    # ============================================================

    ASIAN_INDICES = {
        # --------------------------------------------------------
        # SSE — Shanghai Stock Exchange (上海证券交易所)
        # --------------------------------------------------------
        'sh000001': {'name': 'Shanghai Composite',  'symbol_ak': '000001', 'spot_code': 'sh000001', 'exchange': 'SSE'},
        'sh000005': {'name': 'SSE Commerce',        'symbol_ak': '000005', 'spot_code': 'sh000005', 'exchange': 'SSE'},
        'sh000010': {'name': 'SSE 180',             'symbol_ak': '000010', 'spot_code': 'sh000010', 'exchange': 'SSE'},
        'sh000016': {'name': 'SSE 50',              'symbol_ak': '000016', 'spot_code': 'sh000016', 'exchange': 'SSE'},
        'sh000030': {'name': 'Shanghai Tech',       'symbol_ak': '000030', 'spot_code': 'sh000030', 'exchange': 'SSE'},
        'sh000040': {'name': 'Shanghai Telecom',    'symbol_ak': '000040', 'spot_code': 'sh000040', 'exchange': 'SSE'},
        'sh000042': {'name': 'Shanghai SOE',        'symbol_ak': '000042', 'spot_code': 'sh000042', 'exchange': 'SSE'},
        'sh000045': {'name': 'Shanghai Small Cap',  'symbol_ak': '000045', 'spot_code': 'sh000045', 'exchange': 'SSE'},

        # --------------------------------------------------------
        # SZSE — Shenzhen Stock Exchange (深圳证券交易所)
        # --------------------------------------------------------
        'sz399001': {'name': 'Shenzhen Component',  'symbol_ak': '399001', 'spot_code': 'sz399001', 'exchange': 'SZSE'},
        'sz399004': {'name': 'SZSE 100',            'symbol_ak': '399004', 'spot_code': 'sz399004', 'exchange': 'SZSE'},
        'sz399005': {'name': 'SME Board Index',     'symbol_ak': '399005', 'spot_code': 'sz399005', 'exchange': 'SZSE'},
        'sz399006': {'name': 'ChiNext',             'symbol_ak': '399006', 'spot_code': 'sz399006', 'exchange': 'SZSE'},
        'sz399007': {'name': 'Shenzhen A-Share',    'symbol_ak': '399007', 'spot_code': 'sz399007', 'exchange': 'SZSE'},
        'sz399321': {'name': 'SZSE Small-Mid Cap',  'symbol_ak': '399321', 'spot_code': 'sz399321', 'exchange': 'SZSE'},

        # --------------------------------------------------------
        # CSI — China Securities Index (中证指数)
        # --------------------------------------------------------
        'sh000300': {'name': 'CSI 300',             'symbol_ak': '000300', 'spot_code': 'sh000300', 'exchange': 'CSI'},
        'sh000905': {'name': 'CSI 500',             'symbol_ak': '000905', 'spot_code': 'sh000905', 'exchange': 'CSI'},
        'sh000852': {'name': 'CSI 1000',            'symbol_ak': '000852', 'spot_code': 'sh000852', 'exchange': 'CSI'},
        'sh000688': {'name': 'CSI STAR Market',     'symbol_ak': '000688', 'spot_code': 'sh000688', 'exchange': 'CSI'},
        'sh000928': {'name': 'CSI Energy',          'symbol_ak': '000928', 'spot_code': 'sh000928', 'exchange': 'CSI'},
        'sh000906': {'name': 'CSI 800',             'symbol_ak': '000906', 'spot_code': 'sh000906', 'exchange': 'CSI'},

        # --------------------------------------------------------
        # HKEX — Hong Kong Stock Exchange (港交所)
        # Récupérés via stock_hk_index_spot_em (endpoint séparé)
        # --------------------------------------------------------
        'hsi':    {'name': 'Hang Seng Index',              'symbol_ak': 'HSI',    'spot_code': 'HSI',    'exchange': 'HKEX'},
        'hktech': {'name': 'Hang Seng Tech',               'symbol_ak': 'HSTECH', 'spot_code': 'HSTECH', 'exchange': 'HKEX'},
        'hkcei':  {'name': 'Hang Seng China Enterprises',  'symbol_ak': 'HSCEI',  'spot_code': 'HSCEI',  'exchange': 'HKEX'},
    }

    # Compatibilité : anciens codes redirigés vers les nouveaux
    _LEGACY_SYMBOL_MAP = {
        'sh000500': 'sh000905',  # CSI 500 : ancien code erroné
        'sh000907': 'sh000928',  # CSI Energy : ancien CSI New Energy redirigé
        'sh000941': 'sh000928',  # CSI New Energy absent Sina → CSI Energy
    }

    # ============================================================
    # Table des ETFs chinois (listés comme actions sur SSE / SZSE)
    # ============================================================
    ASIAN_ETFS = {
        '510300': {'name': 'CSI 300 ETF',            'tracks': 'CSI 300',            'exchange': 'SSE',  'sector': 'broad'},
        '510050': {'name': 'Shanghai 50 ETF',        'tracks': 'SSE 50',             'exchange': 'SSE',  'sector': 'broad'},
        '159949': {'name': 'ChiNext ETF',            'tracks': 'ChiNext',            'exchange': 'SZSE', 'sector': 'broad'},
        '515030': {'name': 'STAR 50 ETF',            'tracks': 'CSI STAR 50',        'exchange': 'SSE',  'sector': 'technology'},
        '515210': {'name': 'Semiconductor ETF',      'tracks': 'CSI Semiconductor',  'exchange': 'SSE',  'sector': 'semiconductors'},
        '515100': {'name': 'New Energy ETF',         'tracks': 'CSI New Energy',     'exchange': 'SSE',  'sector': 'energy_transition'},
        '515290': {'name': 'New Energy Vehicle ETF', 'tracks': 'CSI NEV',            'exchange': 'SSE',  'sector': 'energy_transition'},
        '518280': {'name': 'Gold ETF',               'tracks': 'Shanghai Gold',      'exchange': 'SSE',  'sector': 'commodities'},
        '512820': {'name': 'Banking ETF',            'tracks': 'CSI Banking',        'exchange': 'SSE',  'sector': 'finance'},
        '159661': {'name': 'Medical ETF',            'tracks': 'CSI Medical',        'exchange': 'SZSE', 'sector': 'healthcare'},
    }

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """Initialise le connecteur AKShare"""
        super().__init__(config, **kwargs)

        # Cache interne pour les données spot batch (évite les appels répétés)
        self._cn_spot_cache = None        # DataFrame stock_zh_index_spot_sina
        self._cn_spot_cache_time = None
        self._hk_spot_cache = None        # DataFrame stock_hk_index_spot_em
        self._hk_spot_cache_time = None
        self._spot_cache_ttl = 1800       # 30 minutes — réduit la pression AkShare

        # Cache pour stock_zh_a_spot_em (A-shares individuelles)
        self._a_spot_cache = None
        self._a_spot_cache_time = None
        self._a_spot_cache_ttl = 86400    # 24h — base permanente, evite les cooldowns AKShare

        # Cache indices globaux (East Money — non bloqué)
        self._global_spot_cache = None
        self._global_spot_cache_time = None

        self.logger.info("[AKSHARE] Connecteur v3 initialise (spot batch + strategic)")

    def _apply_rate_limit(self):
        """
        Rate limiting avec cool-down progressif pour l'API gratuite AkShare.
        Au lieu de bloquer brutalement, ralentit progressivement quand
        le quota se vide, pour lisser les appels sur la fenêtre 1 min.
        """
        if not self.rate_limiter:
            return

        # Vérifier le quota restant avant l'appel
        status = self.rate_limiter.get_status(self.CONNECTOR_NAME)
        remaining = status['remaining']
        limit = status['limit']

        if limit <= 0:
            # Pas de limite configurée
            self.rate_limiter.acquire(self.CONNECTOR_NAME)
            return

        usage_pct = 1.0 - (remaining / limit)

        # Cool-down progressif selon le niveau d'utilisation
        if usage_pct >= 0.9:
            # >90% utilisé : backoff sévère (1-3s)
            delay = 1.0 + (usage_pct - 0.9) * 20  # 1.0 → 3.0s
            self.logger.warning(f"[AKSHARE] Cool-down sévère: {delay:.1f}s (reste {remaining}/{limit})")
            time.sleep(delay)
        elif usage_pct >= 0.7:
            # >70% utilisé : ralentissement modéré (0.3-1s)
            delay = 0.3 + (usage_pct - 0.7) * 3.5  # 0.3 → 1.0s
            self.logger.info(f"[AKSHARE] Cool-down modéré: {delay:.1f}s (reste {remaining}/{limit})")
            time.sleep(delay)
        elif usage_pct >= 0.5:
            # >50% utilisé : léger ralentissement (0.1-0.3s)
            delay = 0.1 + (usage_pct - 0.5) * 1.0  # 0.1 → 0.3s
            time.sleep(delay)

        # Appel normal du rate limiter (bloque si vraiment à 0)
        self.rate_limiter.acquire(self.CONNECTOR_NAME)

    def _resolve_symbol(self, symbol: str) -> str:
        """Résout les anciens codes vers les nouveaux"""
        return self._LEGACY_SYMBOL_MAP.get(symbol, symbol)

    def _translate_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Traduit les colonnes chinoises en anglais (conserve les deux)"""
        if df is None or df.empty:
            return df
        result = df.copy()
        for cn_col, en_col in self.COLUMN_TRANSLATION.items():
            if cn_col in result.columns:
                result[en_col] = result[cn_col]
        return result

    # ============================================================
    # SPOT DATA BATCH - Chargement en masse rapide
    # ============================================================

    def _load_cn_spot_data(self) -> Optional[pd.DataFrame]:
        """
        Charge les données spot de tous les indices chinois (SSE + SZSE + CSI)
        via stock_zh_index_spot_sina (~8s pour 562 indices).
        Cache interne 30 minutes.
        Note: East Money (stock_zh_index_spot_em) bloqué depuis le VPS,
        seuls les indices présents dans Sina sont disponibles.
        """
        now = datetime.now()
        if (self._cn_spot_cache is not None and
            self._cn_spot_cache_time is not None and
            (now - self._cn_spot_cache_time).total_seconds() < self._spot_cache_ttl):
            return self._cn_spot_cache

        try:
            self._apply_rate_limit()
            self.logger.info("[AKSHARE] Chargement indices CN batch (stock_zh_index_spot_sina)...")
            df = ak.stock_zh_index_spot_sina()

            if df is not None and not df.empty:
                df = self._translate_columns(df)

                self._cn_spot_cache = df
                self._cn_spot_cache_time = now
                self.logger.info(f"[AKSHARE] {len(df)} indices CN charges en batch")
            return df

        except Exception as e:
            self.logger.error(f"[AKSHARE] Erreur chargement CN spot: {e}")
            return self._cn_spot_cache  # Retourner ancien cache si dispo

    def _load_hk_spot_data(self) -> Optional[pd.DataFrame]:
        """
        Charge les données spot de tous les indices HK.
        Essaie stock_hk_index_spot_em (East Money) puis fallback
        stock_hk_index_spot_sina (Sina) si East Money bloqué.
        Cache interne 30 minutes.
        """
        now = datetime.now()
        if (self._hk_spot_cache is not None and
            self._hk_spot_cache_time is not None and
            (now - self._hk_spot_cache_time).total_seconds() < self._spot_cache_ttl):
            return self._hk_spot_cache

        df = None

        # Tentative 1 : East Money (plus complet, ~346 indices)
        # Note: bloqué depuis le VPS (East Money refuse les IPs non-chinoises)
        # Conservé au cas où le blocage serait levé
        try:
            self._apply_rate_limit()
            self.logger.info("[AKSHARE] Chargement indices HK batch (stock_hk_index_spot_em)...")
            df = ak.stock_hk_index_spot_em()
            if df is not None and not df.empty:
                df = self._translate_columns(df)
                self.logger.info(f"[AKSHARE] {len(df)} indices HK charges (East Money)")
        except Exception as e:
            self.logger.warning(f"[AKSHARE] HK East Money échoué: {e}")

        # Tentative 2 : Sina (fallback, contient HSI/HSTECH via CES codes)
        if df is None or df.empty:
            try:
                self._apply_rate_limit()
                self.logger.info("[AKSHARE] Fallback HK Sina (stock_hk_index_spot_sina)...")
                df = ak.stock_hk_index_spot_sina()
                if df is not None and not df.empty:
                    df = self._translate_columns(df)
                    self.logger.info(f"[AKSHARE] {len(df)} indices HK charges (Sina)")
            except Exception as e2:
                self.logger.error(f"[AKSHARE] HK Sina fallback aussi échoué: {e2}")
                return self._hk_spot_cache

        if df is not None and not df.empty:
            self._hk_spot_cache = df
            self._hk_spot_cache_time = now
        return df if df is not None and not df.empty else self._hk_spot_cache

    def _lookup_cn_index(self, spot_code: str, df: pd.DataFrame) -> Optional[pd.Series]:
        """Cherche un indice CN par son spot_code dans le DataFrame Sina.
        Essaie plusieurs formats: 'sh000941', '000941', contient '000941'."""
        if df is None or df.empty:
            return None
        col_code = '代码' if '代码' in df.columns else df.columns[0]
        # Match exact
        match = df[df[col_code] == spot_code]
        if not match.empty:
            return match.iloc[0]
        # Sans préfixe sh/sz
        if spot_code.startswith(('sh', 'sz')):
            bare = spot_code[2:]
            match = df[df[col_code] == bare]
            if not match.empty:
                return match.iloc[0]
        # Recherche partielle (le code numérique est contenu)
        bare = spot_code.lstrip('shz')
        if len(bare) >= 6:
            match = df[df[col_code].astype(str).str.contains(bare, na=False)]
            if not match.empty:
                return match.iloc[0]
        return None

    # Mapping des codes HK internes vers les codes Sina alternatifs
    # stock_hk_index_spot_sina utilise des codes CES/HS différents de East Money
    _HK_SINA_ALIASES = {
        'HSI': ['HSI', 'hsi', '恒生指数'],
        'HSTECH': ['HSTECH', 'hstech', 'HSTECF2L', '恒生科技指数'],
        'HSCEI': ['HSCEI', 'hscei', '国企指数'],
    }

    def _lookup_hk_index(self, spot_code: str, df: pd.DataFrame) -> Optional[pd.Series]:
        """Cherche un indice HK par son spot_code dans le DataFrame EM ou Sina.
        Supporte les codes East Money (HSI) et les alias Sina (恒生指数, etc.)."""
        if df is None or df.empty:
            return None

        # Codes à chercher : le spot_code + ses alias
        search_codes = [spot_code]
        for code, aliases in self._HK_SINA_ALIASES.items():
            if spot_code == code or spot_code in aliases:
                search_codes = [code] + aliases
                break

        # Essayer les noms de colonnes code connus
        for col_name in ['代码', 'code', '指数代码', '名称', 'name']:
            if col_name not in df.columns:
                continue
            for sc in search_codes:
                match = df[df[col_name].astype(str) == sc]
                if not match.empty:
                    return match.iloc[0]
            # Recherche partielle (contient)
            for sc in search_codes:
                match = df[df[col_name].astype(str).str.contains(sc, case=False, na=False)]
                if not match.empty:
                    return match.iloc[0]

        # Fallback : scanner toutes les colonnes object
        for col in df.columns:
            try:
                if df[col].dtype == object:
                    for sc in search_codes:
                        match = df[df[col].astype(str).str.contains(sc, case=False, na=False)]
                        if not match.empty:
                            return match.iloc[0]
            except Exception:
                continue

        self.logger.warning(
            f"[AKSHARE] HK lookup échoué pour {spot_code} — "
            f"colonnes disponibles: {list(df.columns)}"
        )
        return None

    # ============================================================
    # API PUBLIQUE
    # ============================================================

    def test_connection(self) -> bool:
        """Teste la connexion à l'API AKShare (rapide via spot batch)"""
        try:
            df = self._load_cn_spot_data()
            return df is not None and len(df) > 0
        except Exception as e:
            self.logger.error(f"[AKSHARE] Erreur test connexion: {e}")
            return False

    def health_check(self) -> Dict[str, Any]:
        """Retourne le statut de santé du connecteur"""
        is_healthy = self.test_connection()
        return {
            'status': 'healthy' if is_healthy else 'unhealthy',
            'service': 'AKShare',
            'base_url': self.BASE_URL,
            'indices_count': len(self.ASIAN_INDICES),
            'cn_cached': self._cn_spot_cache is not None,
            'hk_cached': self._hk_spot_cache is not None,
            'source': 'Asian markets data (spot batch v2)'
        }

    def get_index_data(self, symbol: str, use_cache: bool = True) -> Dict[str, Any]:
        """
        Récupère les données d'un indice asiatique via les APIs spot batch.
        ~0ms si le cache batch est chaud, ~8-16s au premier appel.
        """
        symbol = self._resolve_symbol(symbol)
        cache_key = f"akshare_index_{symbol}"

        if use_cache:
            cached = self._get_cached(cache_key)
            if cached:
                return cached

        try:
            if symbol not in self.ASIAN_INDICES:
                return self._handle_error(
                    Exception(f"Indice non supporte: {symbol}"),
                    f"get_index_data({symbol})"
                )

            index_info = self.ASIAN_INDICES[symbol]
            spot_code = index_info['spot_code']
            exchange = index_info['exchange']

            row = None
            if exchange == 'HKEX':
                df_hk = self._load_hk_spot_data()
                row = self._lookup_hk_index(spot_code, df_hk)
            else:
                df_cn = self._load_cn_spot_data()
                row = self._lookup_cn_index(spot_code, df_cn)

            # Fallback : si pas trouvé dans le batch Sina, tenter index_zh_a_hist
            if row is None and exchange != 'HKEX':
                symbol_ak = index_info.get('symbol_ak', '')
                if symbol_ak:
                    self.logger.warning(
                        f"[AKSHARE] {symbol} absent du batch Sina — fallback index_zh_a_hist({symbol_ak})"
                    )
                    try:
                        hist = ak.index_zh_a_hist(symbol=symbol_ak, period='daily')
                        if hist is not None and not hist.empty:
                            hist = self._translate_columns(hist)
                            row = hist.iloc[-1]  # Dernière ligne = données les plus récentes
                    except Exception as fb_err:
                        self.logger.warning(f"[AKSHARE] Fallback échoué pour {symbol}: {fb_err}")

            if row is None:
                return self._handle_error(
                    Exception(f"Indice {symbol} ({spot_code}) non trouve dans les donnees spot ni historique"),
                    f"get_index_data({symbol})"
                )

            # Extraire les valeurs (colonnes chinoises garanties, anglaises optionnelles)
            def _val(cn_key, en_key=None, default=0):
                for key in [en_key, cn_key]:
                    if key and key in row.index:
                        try:
                            v = row[key]
                            return float(v) if v is not None and str(v) != '' else default
                        except (ValueError, TypeError):
                            pass
                return default

            current_price = _val('最新价', 'current_price') or _val('收盘', 'close')
            prev_close = _val('昨收', 'prev_close')
            change = _val('涨跌额', 'change')
            change_pct = _val('涨跌幅', 'change_percent')

            # Recalculer le % si la valeur semble aberrante (certains endpoints
            # retournent un cumul YTD au lieu du daily)
            if prev_close > 0 and abs(change_pct) > 20:
                change = current_price - prev_close
                change_pct = (change / prev_close) * 100

            result = {
                'success': True,
                'symbol': symbol,
                'name': index_info['name'],
                'exchange': exchange,
                'current_price': round(current_price, 2),
                'open': _val('今开', 'open_today') or _val('开盘', 'open'),
                'high': _val('最高', 'high'),
                'low': _val('最低', 'low'),
                'volume': int(_val('成交量', 'volume')),
                'change': round(change, 2),
                'change_percent': round(change_pct, 2),
                'prev_close': round(prev_close, 2),
                'date': datetime.now().strftime('%Y-%m-%d'),
                'timestamp': datetime.now().isoformat(),
                'source': 'AKShare'
            }

            self._set_cache(cache_key, result, ttl=600)
            self.logger.info(
                f"[AKSHARE] {index_info['name']} ({symbol}): "
                f"{current_price} ({change_pct:+.2f}%)"
            )
            return result

        except Exception as e:
            return self._handle_error(e, f"get_index_data({symbol})")

    def get_multiple_indices(self, symbols: List[str]) -> Dict[str, Dict[str, Any]]:
        """Récupère plusieurs indices (batch optimisé)"""
        # Pré-charger les caches batch pour éviter des appels répétés
        has_cn = any(self.ASIAN_INDICES.get(self._resolve_symbol(s), {}).get('exchange') != 'HKEX' for s in symbols)
        has_hk = any(self.ASIAN_INDICES.get(self._resolve_symbol(s), {}).get('exchange') == 'HKEX' for s in symbols)

        if has_cn:
            self._load_cn_spot_data()
        if has_hk:
            self._load_hk_spot_data()

        results = {}
        for symbol in symbols:
            try:
                results[symbol] = self.get_index_data(symbol)
            except Exception as e:
                self.logger.error(f"[AKSHARE] Error fetching {symbol}: {e}")
                results[symbol] = self._handle_error(e, f"get_multiple_indices({symbol})")
        return results

    def get_all_main_indices(self) -> Dict[str, Any]:
        """Récupère les 10 indices principaux asiatiques (~16s premier appel, ~0ms ensuite)"""
        cache_key = "akshare_all_main_indices"

        cached = self._get_cached(cache_key)
        if cached:
            return cached

        main_symbols = [
            'sh000001', 'sh000300', 'sh000905',  # Shanghai + CSI majeurs
            'sz399001', 'sz399006',               # Shenzhen principaux
            'sh000852', 'sh000688',               # CSI 1000, STAR Market
            'sh000928',                           # CSI Energy (stratégique, présent Sina)
            'hsi', 'hktech',                      # Hong Kong
        ]
        indices_data = self.get_multiple_indices(main_symbols)

        result = {
            'success': True,
            'indices': indices_data,
            'count': sum(1 for v in indices_data.values() if v.get('success')),
            'timestamp': datetime.now().isoformat(),
            'source': 'AKShare'
        }

        self._set_cache(cache_key, result, ttl=600)
        return result

    # ============================================================
    # A-SHARES (actions individuelles)
    # ============================================================

    def _get_spot_data_with_timeout(self, timeout: int = 120) -> Optional[pd.DataFrame]:
        """Charge toutes les A-shares (5810+, ~112s) — cache mémoire + Redis."""
        now = datetime.now()
        # 1. Cache mémoire (rapide)
        if (self._a_spot_cache is not None and
            self._a_spot_cache_time is not None and
            (now - self._a_spot_cache_time).total_seconds() < self._a_spot_cache_ttl):
            return self._a_spot_cache

        # 2. Cache Redis (persistant, partagé entre workers/restarts)
        redis_spot = self._deserialize_spot_index()
        if redis_spot is not None and not redis_spot.empty:
            self._a_spot_cache = redis_spot
            self._a_spot_cache_time = now
            self.logger.info(f"[AKSHARE] {len(redis_spot)} A-shares depuis Redis")
            return redis_spot

        import concurrent.futures

        # Rate limit UNIQUEMENT ici (au moment d'atteindre AKShare),
        # pas sur les cache hits mémoire/Redis — évite de consommer le quota
        # gratuit AKShare à chaque redémarrage/reboot.
        self._apply_rate_limit()

        def _fetch():
            # Essai 1 : East Money (rapide, mais bloque hors CN)
            try:
                self.logger.info("[AKSHARE] Chargement A-shares spot via East Money...")
                return ak.stock_zh_a_spot_em()
            except Exception as e1:
                self.logger.warning(f"[AKSHARE] East Money bloque: {e1}")
            # Essai 2 : Sina (fiable depuis VPS, meme infra que les indices)
            try:
                self.logger.info("[AKSHARE] Fallback Sina pour A-shares spot...")
                return ak.stock_zh_a_spot()
            except Exception as e2:
                self.logger.error(f"[AKSHARE] Sina aussi en echec: {e2}")
                raise e2

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_fetch)
                spot_data = future.result(timeout=timeout)

                if spot_data is not None and not spot_data.empty:
                    spot_data = self._translate_columns(spot_data)
                    # 3. Sérialiser en Redis (index d'accès direct, normalisé)
                    self._serialize_spot_index(spot_data)

                self._a_spot_cache = spot_data
                self._a_spot_cache_time = now
                self.logger.info(f"[AKSHARE] {len(spot_data)} A-shares chargees")
                return spot_data

        except concurrent.futures.TimeoutError:
            self.logger.error(f"[AKSHARE] Timeout A-shares apres {timeout}s")
            return None
        except Exception as e:
            self.logger.error(f"[AKSHARE] Erreur A-shares: {e}")
            return None

    def _serialize_spot_index(self, spot_data):
        """Sérialise le spot en dict {code: row} normalisé dans Redis (TTL 24h).

        Normalisation : clés code str, valeurs JSON-safe (NaN/None, scalaires
        numpy convertis). Accessible en O(1) par code, exploitable par le RAG.
        Redis-only (pas de tier-2 SQLite, payload volumineux).
        """
        try:
            import json as _json
            import math
            idx = {}
            for _, row in spot_data.iterrows():
                code = str(row.get('code', '') or '').strip()
                if not code:
                    continue
                rec = {}
                for k, v in row.items():
                    if v is None or (isinstance(v, float) and math.isnan(v)):
                        rec[str(k)] = None
                    elif hasattr(v, 'item'):  # numpy scalar
                        rec[str(k)] = v.item()
                    else:
                        rec[str(k)] = v
                idx[code] = rec
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
            if rc:
                rc.setex('akshare:a_spot:index', 86400,
                         _json.dumps(idx, ensure_ascii=False, default=str))
            self.logger.info(f"[AKSHARE] Spot serialise en Redis: {len(idx)} A-shares")
        except Exception as e:
            self.logger.warning(f"[AKSHARE] Serialisation spot Redis: {e}")

    def _deserialize_spot_index(self):
        """Lit le spot depuis Redis (index normalisé) et reconstruit un DataFrame."""
        try:
            import json as _json
            import pandas as pd
            from Flask.utils.redis_cache import redis_conn
            rc = redis_conn()
            if not rc:
                return None
            raw = rc.get('akshare:a_spot:index')
            if not raw:
                return None
            idx = _json.loads(raw) if isinstance(raw, (str, bytes)) else raw
            if not idx or not isinstance(idx, dict):
                return None
            records = [{'code': code, **vals} for code, vals in idx.items()]
            return pd.DataFrame(records)
        except Exception as e:
            self.logger.warning(f"[AKSHARE] Deserialisation spot Redis: {e}")
            return None

    def get_china_bond_yield(self, tenor: str = '10Y', limit: int = 30) -> Optional[Dict[str, Any]]:
        """Rendement des obligations souveraines chinoises (CGB) via AKShare.

        Args:
            tenor: Maturite ('2Y', '5Y', '10Y', '30Y')
            limit: Nombre de points historiques

        Returns:
            dict avec latest_value, latest_date, history
        """
        cache_key = f"akshare_cgb_{tenor}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        # Mapping tenor vers le nom chinois attendu par bond_china_yield
        tenor_map = {
            '2Y': '2年', '5Y': '5年', '10Y': '10年', '30Y': '30年',
        }
        try:
            df = ak.bond_china_yield(start_date=(datetime.now() - timedelta(days=365 * 3)).strftime('%Y%m%d'))
            if df is None or df.empty:
                return None

            # Colonnes : 日期, 中国国债收益率:X (ex: "中国国债收益率:10年")
            cn_label = tenor_map.get(tenor, '10年')
            col_name = None
            for c in df.columns:
                if cn_label in str(c):
                    col_name = c
                    break
            if not col_name:
                # Fallback anglais si AKShare change le format
                for c in df.columns:
                    if tenor.replace('Y', '') in str(c) and ('yield' in str(c).lower() or '收益' in str(c)):
                        col_name = c
                        break
            if not col_name:
                self.logger.info("[AKSHARE] CGB %s: colonne introuvable parmi %s", tenor, list(df.columns)[:5])
                return None

            # Nettoyer et extraire
            date_col = df.columns[0]  # Premiere colonne = dates
            df = df[[date_col, col_name]].dropna()
            df[col_name] = pd.to_numeric(df[col_name], errors='coerce')
            df = df.dropna().tail(limit)

            if df.empty:
                return None

            history = df[col_name].tolist()
            latest_val = history[-1]
            latest_date = str(df[date_col].iloc[-1])[:10]

            result = {
                'latest_value': float(latest_val),
                'latest_date': latest_date,
                'history': history,
                'tenor': tenor,
                'source': 'AKShare/ChinaBond',
            }
            self._set_cache(cache_key, result, ttl=3600 * 6)  # 6h — quotidien
            return result

        except Exception as e:
            self.logger.warning("[AKSHARE] CGB %s erreur: %s", tenor, e)
            return None

    def get_stock_data(self, symbol: str) -> Dict[str, Any]:
        """Récupère les données d'une action A-share chinoise"""
        cache_key = f"akshare_stock_{symbol}"

        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            spot_data = self._get_spot_data_with_timeout(timeout=120)

            if spot_data is None or len(spot_data) == 0:
                return self._handle_error(Exception("No A-share data"), f"get_stock_data({symbol})")

            stock_row = None
            if 'code' in spot_data.columns:
                stock_row = spot_data[spot_data['code'] == symbol]
            elif '代码' in spot_data.columns:
                stock_row = spot_data[spot_data['代码'] == symbol]

            if stock_row is None or stock_row.empty:
                return self._handle_error(Exception(f"Stock {symbol} not found"), f"get_stock_data({symbol})")

            stock = stock_row.iloc[0]

            def get_value(cn_key, en_key, default=0):
                for key in [en_key, cn_key]:
                    if key in stock.index:
                        try:
                            return stock[key]
                        except Exception:
                            pass
                return default

            result = {
                'success': True,
                'symbol': symbol,
                'name': get_value('名称', 'name', symbol),
                'current_price': float(get_value('最新价', 'current_price')),
                'change_percent': float(get_value('涨跌幅', 'change_percent')),
                'change': float(get_value('涨跌额', 'change')),
                'volume': int(get_value('成交量', 'volume')),
                'turnover': float(get_value('成交额', 'turnover')),
                'high': float(get_value('最高', 'high')),
                'low': float(get_value('最低', 'low')),
                'open': float(get_value('今开', 'open_today')),
                'prev_close': float(get_value('昨收', 'prev_close')),
                'timestamp': datetime.now().isoformat(),
                'source': 'AKShare'
            }

            self._set_cache(cache_key, result, ttl=86400)
            return result

        except Exception as e:
            return self._handle_error(e, f"get_stock_data({symbol})")

    def get_etf_data(self, symbol: str) -> Dict[str, Any]:
        """Récupère les données d'un ETF chinois listé sur SSE/SZSE"""
        if symbol not in self.ASIAN_ETFS:
            return self._handle_error(Exception(f"ETF non supporte: {symbol}"), f"get_etf_data({symbol})")

        etf_info = self.ASIAN_ETFS[symbol]
        stock_data = self.get_stock_data(symbol)

        if not stock_data.get('success'):
            return stock_data

        stock_data['type'] = 'etf'
        stock_data['name'] = etf_info['name']
        stock_data['tracks'] = etf_info['tracks']
        stock_data['sector'] = etf_info['sector']
        stock_data['exchange'] = etf_info['exchange']
        return stock_data

    # ============================================================
    # HISTORIQUE (conserve index_zh_a_hist pour les séries temporelles)
    # ============================================================

    def get_historical_data(self, symbol: str, days: int = 90) -> Optional[pd.DataFrame]:
        """Récupère les données historiques (lent ~30s, utiliser avec parcimonie)"""
        symbol = self._resolve_symbol(symbol)
        cache_key = f"akshare_historical_{symbol}_{days}"

        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        try:
            self._apply_rate_limit()

            if symbol not in self.ASIAN_INDICES:
                self.logger.warning(f"[AKSHARE] Index {symbol} not supported for historical")
                return None

            spot_code = self.ASIAN_INDICES[symbol].get('spot_code', symbol)

            self.logger.info(f"[AKSHARE] Chargement historique {symbol} via stock_zh_index_daily...")
            hist_data = ak.stock_zh_index_daily(symbol=spot_code)

            if hist_data is None or len(hist_data) == 0:
                self.logger.error(f"[AKSHARE] Pas de donnees historiques pour {symbol}")
                return None

            hist_data = hist_data.tail(days)
            hist_data = self._translate_columns(hist_data)

            for col in ['open', 'close', 'high', 'low']:
                if col in hist_data.columns:
                    hist_data[col] = pd.to_numeric(hist_data[col], errors='coerce')
            if 'volume' in hist_data.columns:
                hist_data['volume'] = pd.to_numeric(hist_data['volume'], errors='coerce')

            records = hist_data.to_dict(orient='records')
            for rec in records:
                for k, v in rec.items():
                    if hasattr(v, 'isoformat'):
                        rec[k] = v.isoformat()
            self._set_cache(cache_key, records, ttl=3600)
            return hist_data

        except Exception as e:
            self.logger.error(f"[AKSHARE] Erreur historique {symbol}: {e}")
            return None

    # ============================================================
    # COMMODITY FUTURES (contrats à terme chinois)
    # ============================================================

    # Mapping : clé interne → (nom chinois pour API, exchange, unité, devise, noms traduits)
    COMMODITY_FUTURES = {
        # --- Métaux de base (SHFE) ---
        'copper':       {'zh': '沪铜',   'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'base_metals',     'name_fr': 'Cuivre',              'name_en': 'Copper'},
        'aluminum':     {'zh': '沪铝',   'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'base_metals',     'name_fr': 'Aluminium',           'name_en': 'Aluminum'},
        'nickel':       {'zh': '沪镍',   'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'base_metals',     'name_fr': 'Nickel',              'name_en': 'Nickel'},
        'zinc':         {'zh': '沪锌',   'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'base_metals',     'name_fr': 'Zinc',                'name_en': 'Zinc'},
        'stainless':    {'zh': '不锈钢', 'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'base_metals',     'name_fr': 'Acier inoxydable',    'name_en': 'Stainless Steel'},
        'tin':          {'zh': '沪锡',   'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'base_metals',     'name_fr': 'Étain',               'name_en': 'Tin'},
        'lead':         {'zh': '沪铅',   'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'base_metals',     'name_fr': 'Plomb',               'name_en': 'Lead'},
        # --- Métaux précieux (SHFE) ---
        'gold':         {'zh': '黄金',   'exchange': 'SHFE', 'unit': 'CNY/g',   'category': 'precious_metals', 'name_fr': 'Or',                  'name_en': 'Gold'},
        'silver':       {'zh': '白银',   'exchange': 'SHFE', 'unit': 'CNY/kg',  'category': 'precious_metals', 'name_fr': 'Argent',              'name_en': 'Silver'},
        # --- Énergie ---
        'crude_oil':    {'zh': '原油',   'exchange': 'INE',  'unit': 'CNY/bbl', 'category': 'energy',          'name_fr': 'Pétrole brut',        'name_en': 'Crude Oil'},
        'coking_coal':  {'zh': '焦煤',   'exchange': 'DCE',  'unit': 'CNY/t',   'category': 'energy',          'name_fr': 'Charbon à coke',      'name_en': 'Coking Coal'},
        'coke':         {'zh': '焦炭',   'exchange': 'DCE',  'unit': 'CNY/t',   'category': 'energy',          'name_fr': 'Coke',                'name_en': 'Coke'},
        # --- Sidérurgie ---
        'rebar':        {'zh': '螺纹钢', 'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'steel',           'name_fr': 'Acier (barres)',      'name_en': 'Rebar'},
        'iron_ore':     {'zh': '铁矿石', 'exchange': 'DCE',  'unit': 'CNY/t',   'category': 'steel',           'name_fr': 'Minerai de fer',      'name_en': 'Iron Ore'},
        'glass':        {'zh': '玻璃',   'exchange': 'CZCE', 'unit': 'CNY/t',   'category': 'steel',           'name_fr': 'Verre',               'name_en': 'Glass'},
        # --- Chimie / industriel ---
        'rubber':       {'zh': '橡胶',   'exchange': 'SHFE', 'unit': 'CNY/t',   'category': 'industrial',      'name_fr': 'Caoutchouc',          'name_en': 'Rubber'},
        'pta':          {'zh': 'PTA',    'exchange': 'CZCE', 'unit': 'CNY/t',   'category': 'industrial',      'name_fr': 'PTA',                 'name_en': 'PTA'},
        'soda_ash':     {'zh': '纯碱',   'exchange': 'CZCE', 'unit': 'CNY/t',   'category': 'industrial',      'name_fr': 'Carbonate de sodium', 'name_en': 'Soda Ash'},
        # --- Semi-conducteurs / tech (GFEX/CZCE) ---
        'mn_silicon':        {'zh': '锰硅',   'exchange': 'CZCE', 'unit': 'CNY/t',   'category': 'tech_metals', 'name_fr': 'Silico-manganèse',    'name_en': 'Manganese Silicon'},
        'ferrosilicon':      {'zh': '硅铁',   'exchange': 'CZCE', 'unit': 'CNY/t',   'category': 'tech_metals', 'name_fr': 'Ferrosilicium',       'name_en': 'Ferrosilicon'},
        'lithium_carbonate': {'zh': '碳酸锂', 'exchange': 'GFEX', 'unit': 'CNY/t',   'category': 'tech_metals', 'name_fr': 'Carbonate de lithium','name_en': 'Lithium Carbonate'},
        # --- Agricole ---
        'soybean_meal': {'zh': '豆粕',   'exchange': 'DCE',  'unit': 'CNY/t',   'category': 'agriculture',     'name_fr': 'Tourteau de soja',    'name_en': 'Soybean Meal'},
        'soybean_oil':  {'zh': '豆油',   'exchange': 'DCE',  'unit': 'CNY/t',   'category': 'agriculture',     'name_fr': 'Huile de soja',       'name_en': 'Soybean Oil'},
        'rapeseed_oil': {'zh': '菜油',   'exchange': 'CZCE', 'unit': 'CNY/t',   'category': 'agriculture',     'name_fr': 'Huile de colza',      'name_en': 'Rapeseed Oil'},
        'cotton':       {'zh': '棉花',   'exchange': 'CZCE', 'unit': 'CNY/t',   'category': 'agriculture',     'name_fr': 'Coton',               'name_en': 'Cotton'},
    }

    # Mapping matériau stratégique → commodity future
    MATERIAL_TO_FUTURE = {
        'COPPER':    'copper',
        'ALUMINUM':  'aluminum',
        'NICKEL':    'nickel',
        'TIN':       'tin',
        'LEAD':      'lead',
        'ZINC':      'zinc',
        'SILICON':   'ferrosilicon',
        'GRAPHITE':  'coke',              # proxy : coke comme indicateur industrie carbone
        'LITHIUM':   'lithium_carbonate',  # carbonate de lithium (GFEX, lancé 2023)
    }

    # Cache interne pour les futures
    _futures_cache: Dict[str, Any] = {}
    _futures_cache_time: Dict[str, datetime] = {}
    _futures_cache_ttl = 1800  # 30 minutes — réduit les appels AkShare

    def _ensure_translated(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Applique la traduction FR/EN sur un résultat, même s'il vient du cache."""
        if not data or not data.get('success'):
            return data
        commodity = data.get('commodity', '')
        info = self.COMMODITY_FUTURES.get(commodity)
        if info and 'name_fr' in info:
            data['name_zh'] = data.get('name_zh') or data.get('name', '')
            data['name'] = info['name_fr']
            data['name_en'] = info['name_en']
        return data

    def get_commodity_future(self, commodity: str) -> Dict[str, Any]:
        """
        Récupère les données d'un contrat à terme chinois (contrat principal).

        Args:
            commodity: Clé interne (ex: 'copper', 'gold', 'iron_ore')

        Returns:
            Dict avec prix, variation, volume, etc.
        """
        cache_key = f"akshare_future_{commodity}"

        cached = self._get_cached(cache_key)
        if cached:
            return self._ensure_translated(cached)

        if commodity not in self.COMMODITY_FUTURES:
            return self._handle_error(
                Exception(f"Commodity future non supportée: {commodity}"),
                f"get_commodity_future({commodity})"
            )

        info = self.COMMODITY_FUTURES[commodity]
        zh_name = info['zh']

        try:
            self._apply_rate_limit()
            df = ak.futures_zh_realtime(symbol=zh_name)

            if df is None or df.empty:
                return self._handle_error(
                    Exception(f"Pas de données futures pour {zh_name}"),
                    f"get_commodity_future({commodity})"
                )

            # Traduire les colonnes chinoises → anglais (garde les deux)
            df = self._translate_columns(df)

            # Première ligne = contrat principal (连续 / main)
            row = df.iloc[0]

            # Champ absent ou illisible : None, jamais 0 (audit en ligne du 21/12/2026, S3 : le règlement, publié après la
            # clôture, valait 0 en séance pour 22 contrats sur 25 ; un prix absent donnait un succès à 0). Un 0 mesuré
            # est gardé : pas de `or` entre les colonnes.
            def _num(*keys):
                for k in keys:
                    v = row.get(k)
                    try:
                        if v is not None and v == v:          # NaN de pandas : absent
                            return float(v)
                    except (TypeError, ValueError):
                        continue
                return None

            def _price(*keys):
                # Un prix, un règlement ou un plus haut ne vaut jamais 0 : un 0 de la source veut dire « pas encore publié »
                v = _num(*keys)
                return v if v is not None and v > 0 else None

            trade = _price('trade', 'current_price', 'close')
            if trade is None or trade <= 0:
                return self._handle_error(
                    Exception(f"Pas de prix pour {zh_name}"),
                    f"get_commodity_future({commodity})"
                )
            prev_settlement = _price('prevsettlement', 'prev_settlement', 'presettlement')
            ratio = _num('changepercent', 'change_percent')
            # changepercent d'AkShare est un ratio (-0.023 = -2,3 %) ; à défaut, la variation se calcule sur le règlement
            # précédent
            if ratio is not None:
                change_pct = ratio * 100 if abs(ratio) < 1 else ratio
            elif prev_settlement:
                change_pct = (trade - prev_settlement) / prev_settlement * 100
            else:
                change_pct = None
            volume, position = _num('volume'), _num('position')

            result = {
                'success': True,
                'commodity': commodity,
                'name': info.get('name_fr', commodity.replace('_', ' ').title()),
                'name_en': info.get('name_en', commodity.replace('_', ' ').title()),
                'name_zh': str(row.get('name', zh_name)),
                'symbol': str(row.get('symbol', '')),
                'exchange': info['exchange'],
                'category': info['category'],
                'price': round(trade, 2),
                'open': _price('open'),
                'high': _price('high'),
                'low': _price('low'),
                'settlement': _price('settlement'),
                'prev_settlement': round(prev_settlement, 2) if prev_settlement is not None else None,
                'change': round(trade - prev_settlement, 2) if prev_settlement else None,
                'change_percent': round(change_pct, 2) if change_pct is not None else None,
                'volume': int(volume) if volume is not None else None,
                'open_interest': int(position) if position is not None else None,
                'unit': info['unit'],
                'currency': 'CNY',
                'timestamp': datetime.now().isoformat(),
                'source': 'AKShare'
            }

            self._set_cache(cache_key, result, ttl=1800)
            self.logger.info(
                f"[AKSHARE] Future {commodity} ({zh_name}): "
                f"{trade} {info['unit']} ({change_pct:+.2f}%)"
            )
            return result

        except Exception as e:
            return self._handle_error(e, f"get_commodity_future({commodity})")

    def _get_futures_spot_em_batch(self) -> Optional[Dict[str, Dict]]:
        """
        Récupère tous les futures via futures_zh_spot() — batch AkShare.
        Retourne un dict zh_name → row_data, ou None si échec.

        Note: futures_spot_em a été supprimé dans AKShare >= 1.18.43.
        Remplacé par futures_zh_spot qui couvre les mêmes données.
        """
        cache_key = "akshare_spot_em_batch"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        # futures_zh_spot n'est plus essayé (lot 8 de l'audit fonctionnel, 20/12/2026) : il attend des codes de contrats
        # Sina (« RB0,CU0 »), pas une catégorie ; appelé avec « 商品期货 », il échouait à chaque passage (« Length
        # mismatch », 1 821 fois en 30 jours, A18) et n'a jamais rendu de cours. Les contrats passent par la lecture
        # individuelle ci-dessous (futures_zh_realtime).
        for endpoint_name, endpoint_fn in [
            ('futures_spot_em', getattr(ak, 'futures_spot_em', None)),
        ]:
            if endpoint_fn is None:
                continue
            try:
                self._apply_rate_limit()
                df = endpoint_fn(symbol="商品期货")
                if df is None or df.empty:
                    continue

                df = self._translate_columns(df)

                # Construire un index par nom chinois pour lookup rapide
                name_col = next((c for c in ['name', 'commodity', '商品名称', '品种', '名称'] if c in df.columns), None)
                if not name_col:
                    self.logger.warning(f"[AKSHARE] {endpoint_name}: colonne nom introuvable dans {list(df.columns)}")
                    continue

                index: Dict[str, Dict] = {}
                for _, row in df.iterrows():
                    key = str(row.get(name_col, ''))
                    if key:
                        index[key] = row.to_dict()

                self._set_cache(cache_key, index, ttl=300)
                self.logger.info(f"[AKSHARE] {endpoint_name} batch: {len(index)} entrées")
                return index

            except Exception as e:
                self.logger.warning(f"[AKSHARE] {endpoint_name} batch échoué: {e}")

        # Aucun endpoint batch disponible — le fallback individuel prendra le relais
        return None

    def get_all_commodity_futures(self, categories: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Récupère tous les commodity futures (ou filtrés par catégorie).

        Args:
            categories: Liste de catégories ('base_metals', 'precious_metals',
                        'energy', 'steel', 'industrial', 'tech_metals', 'agriculture')
                        None = toutes

        Returns:
            Dict avec liste de futures et stats
        """
        cache_key = f"akshare_all_futures_{'-'.join(categories or ['all'])}"

        cached = self._get_cached(cache_key)
        if cached:
            # Traduire chaque future même si vient du cache
            if cached.get('futures'):
                cached['futures'] = [self._ensure_translated(f) for f in cached['futures']]
            return cached

        commodities = list(self.COMMODITY_FUTURES.keys())
        if categories:
            commodities = [
                k for k, v in self.COMMODITY_FUTURES.items()
                if v['category'] in categories
            ]

        results = []

        # ── Tentative 1 : batch futures_spot_em (1 seul appel HTTP) ──
        # Mappe les noms chinois courts du batch vers les clés internes
        _ZH_ALIASES = {
            # futures_spot_em retourne des noms sans préfixe "沪" (Shanghai)
            '铜': 'copper', '铝': 'aluminum', '镍': 'nickel', '锌': 'zinc',
            '不锈钢': 'stainless', '锡': 'tin', '铅': 'lead',
            '黄金': 'gold', '白银': 'silver',
            '原油': 'crude_oil', '焦煤': 'coking_coal', '焦炭': 'coke',
            '螺纹钢': 'rebar', '铁矿石': 'iron_ore', '玻璃': 'glass',
            '橡胶': 'rubber', 'PTA': 'pta', '纯碱': 'soda_ash',
            '锰硅': 'mn_silicon', '硅铁': 'ferrosilicon', '碳酸锂': 'lithium_carbonate',
            '豆粕': 'soybean_meal', '豆油': 'soybean_oil', '菜油': 'rapeseed_oil',
            '棉花': 'cotton',
        }
        spot_batch = self._get_futures_spot_em_batch()
        matched_from_batch = set()
        if spot_batch:
            for zh_key, row in spot_batch.items():
                commodity_key = _ZH_ALIASES.get(zh_key)
                if not commodity_key:
                    continue
                if commodity_key not in commodities:
                    continue
                info = self.COMMODITY_FUTURES[commodity_key]
                def _first(*keys):
                    for k in keys:
                        try:
                            if row.get(k) is not None and row.get(k) == row.get(k):
                                return float(row.get(k))
                        except (TypeError, ValueError):
                            continue
                    return None                 # absent : jamais 0 à la place (règle 3 ; lot 8)
                trade = _first('trade', 'current_price', 'close', '最新价')
                prev = _first('prev_settlement', 'prev_close', '昨收')
                # futures_spot_em retourne '涨跌幅' déjà en % (ex: -0.5 = -0.5%)
                # Ne PAS multiplier par 100 : cela transformerait -0.5% en -50%
                chg = _first('change_percent', 'changepercent', '涨跌幅')
                vol = _first('volume', '成交量')
                if trade is not None and trade > 0:
                    results.append({
                        'success': True,
                        'commodity': commodity_key,
                        'name': info.get('name_fr', commodity_key),
                        'name_en': info.get('name_en', commodity_key),
                        'name_zh': zh_key,
                        'exchange': info['exchange'],
                        'category': info['category'],
                        'price': round(trade, 2),
                        'prev_settlement': round(prev, 2) if prev is not None else None,
                        'change': round(trade - prev, 2) if prev else None,
                        'change_percent': round(chg, 2) if chg is not None else None,
                        'volume': int(vol) if vol is not None else None,
                        'unit': info['unit'],
                        'currency': 'CNY',
                        'timestamp': datetime.now().isoformat(),
                        'source': 'AKShare/spot_em',
                    })
                    matched_from_batch.add(commodity_key)

        # ── Tentative 2 : futures_zh_realtime individuel pour les non-matchés ──
        remaining = [c for c in commodities if c not in matched_from_batch]
        if remaining:
            self.logger.info(f"[AKSHARE] {len(matched_from_batch)} du batch, {len(remaining)} via realtime")
            with ThreadPoolExecutor(max_workers=6) as pool:
                futures_map = {pool.submit(self.get_commodity_future, c): c for c in remaining}
                for fut in as_completed(futures_map, timeout=60):
                    try:
                        data = fut.result()
                        if data.get('success'):
                            results.append(data)
                    except Exception as e:
                        self.logger.warning(f"[AKSHARE] Future fetch error: {e}")

        # Stats agrégées
        # Variation inconnue (None) comptée à part, jamais comme neutre (lot 8)
        known = [r['change_percent'] for r in results if isinstance(r.get('change_percent'), (int, float))]
        positive = sum(1 for v in known if v > 0)
        negative = sum(1 for v in known if v < 0)

        result = {
            'success': True,
            'futures': results,
            'count': len(results),
            'statistics': {
                'total': len(results),
                'positive': positive,
                'negative': negative,
                'neutral': len(known) - positive - negative,
                'unknown': len(results) - len(known),
            },
            'timestamp': datetime.now().isoformat(),
            'source': 'AKShare'
        }

        self._set_cache(cache_key, result, ttl=1800)
        return result

    def get_strategic_material_future(self, material_code: str) -> Optional[Dict[str, Any]]:
        """
        Récupère le future associé à un matériau stratégique.

        Args:
            material_code: Code matériau (ex: 'COPPER', 'NICKEL')

        Returns:
            Données du future ou None si pas de mapping
        """
        future_key = self.MATERIAL_TO_FUTURE.get(material_code.upper())
        if not future_key:
            return None
        return self.get_commodity_future(future_key)

    # ============================================================
    # RÉSUMÉ MARCHÉ
    # ============================================================

    def get_market_summary(self) -> Dict[str, Any]:
        """Résumé du marché asiatique (indices + aperçu futures)"""
        cache_key = "akshare_market_summary"

        cached = self._get_cached(cache_key)
        if cached:
            return cached

        try:
            indices = self.get_all_main_indices()

            indices_data = indices.get('indices', {})

            # Aperçu commodity futures (clés stratégiques seulement)
            key_futures = ['copper', 'gold', 'crude_oil', 'iron_ore', 'rebar']
            futures_snapshot = []
            for fut in key_futures:
                try:
                    data = self.get_commodity_future(fut)
                    if data.get('success'):
                        futures_snapshot.append({
                            'commodity': fut,
                            'name': data['name'],
                            'price': data['price'],
                            'change_percent': data['change_percent'],
                            'unit': data['unit'],
                        })
                except Exception:
                    pass

            summary = {
                'success': True,
                'timestamp': datetime.now().isoformat(),
                'market_status': 'open',
                'indices': indices,
                'futures_snapshot': futures_snapshot,
                'statistics': {
                    'total_indices': len(indices_data),
                    'successful': sum(1 for i in indices_data.values() if i.get('success')),
                    'positive': sum(1 for i in indices_data.values()
                                   if i.get('success') and i.get('change_percent', 0) > 0),
                    'negative': sum(1 for i in indices_data.values()
                                   if i.get('success') and i.get('change_percent', 0) < 0),
                    'futures_count': len(futures_snapshot),
                },
                'source': 'AKShare'
            }

            self._set_cache(cache_key, summary, ttl=600)
            return summary

        except Exception as e:
            return self._handle_error(e, "get_market_summary")

    # ============================================================
    # INDICES STRATÉGIQUES — 3 tiers d'analyse géopolitique
    # Tier 1 : Signaux faibles géopolitiques (CN Sina, filtrage mots-clés)
    # Tier 2 : Indices macro globaux (East Money index_global_spot_em)
    # Tier 3 : Présence chinoise HK (Sina HK sectoriels)
    # ============================================================

    # Secteurs stratégiques CN — filtrage dynamique dans stock_zh_index_spot_sina (562 indices)
    # 'inertia': 'low' = volatile (→ Beat 30min), 'medium' (→ 2h), 'high' (→ quotidien)
    # 'max': nombre max d'indices retenus par secteur (top par code)
    STRATEGIC_SECTORS = {
        'defense':       {'keywords': ['军工', '国防'], 'name_en': 'Defense & Military', 'name_fr': 'Défense & militaire', 'inertia': 'medium', 'max': 3},
        'rare_earth':    {'keywords': ['稀土', '稀有'], 'name_en': 'Rare Earth', 'name_fr': 'Terres rares', 'inertia': 'low', 'max': 2},
        'coal':          {'keywords': ['煤炭'], 'name_en': 'Coal', 'name_fr': 'Charbon', 'inertia': 'low', 'max': 2},
        'nev':           {'keywords': ['新能源车', '新能源汽车'], 'name_en': 'New Energy Vehicle', 'name_fr': 'Véhicules électriques', 'inertia': 'medium', 'max': 2},
        'semiconductor': {'keywords': ['半导', '芯片', '集成电路'], 'name_en': 'Semiconductors', 'name_fr': 'Semi-conducteurs', 'inertia': 'medium', 'max': 2},
        'ai':            {'keywords': ['人工智能', '智能'], 'name_en': 'Artificial Intelligence', 'name_fr': 'Intelligence artificielle', 'inertia': 'medium', 'max': 2},
        'cybersecurity': {'keywords': ['信息安全', '网络安全', '信息技术'], 'name_en': 'Cybersecurity & IT', 'name_fr': 'Cybersécurité & IT', 'inertia': 'medium', 'max': 2},
        'bri':           {'keywords': ['一带一路', '丝路'], 'name_en': 'Belt & Road', 'name_fr': 'Nouvelles Routes de la Soie', 'inertia': 'high', 'max': 2},
        'soe':           {'keywords': ['央企', '国企改革'], 'name_en': 'State-Owned Enterprises', 'name_fr': "Entreprises d'État", 'inertia': 'high', 'max': 2},
        'solar':         {'keywords': ['光伏', '太阳能', '太阳'], 'name_en': 'Photovoltaic', 'name_fr': 'Photovoltaïque', 'inertia': 'medium', 'max': 2},
        'steel':         {'keywords': ['钢铁'], 'name_en': 'Steel', 'name_fr': 'Sidérurgie', 'inertia': 'low', 'max': 2},
        'nonferrous':    {'keywords': ['有色金属', '有色'], 'name_en': 'Non-Ferrous Metals', 'name_fr': 'Métaux non ferreux', 'inertia': 'low', 'max': 2},
        'shipping':      {'keywords': ['航运', '港口', '运输', '物流'], 'name_en': 'Shipping & Logistics', 'name_fr': 'Maritime & logistique', 'inertia': 'medium', 'max': 2},
        'pharma':        {'keywords': ['医药', '生物医药'], 'name_en': 'Pharma & Biotech', 'name_fr': 'Pharma & biotech', 'inertia': 'medium', 'max': 2},
        'real_estate':   {'keywords': ['地产', '房地产'], 'name_en': 'Real Estate', 'name_fr': 'Immobilier', 'inertia': 'medium', 'max': 2},
        'agriculture':   {'keywords': ['农业', '粮食', '种业'], 'name_en': 'Agriculture', 'name_fr': 'Agriculture', 'inertia': 'high', 'max': 2},
        'wind':          {'keywords': ['风电', '风能', '风力'], 'name_en': 'Wind Power', 'name_fr': 'Éolien', 'inertia': 'medium', 'max': 2},
    }

    # Indices globaux cibles dans index_global_spot_em (East Money — non bloqué depuis VPS)
    # Clé = sous-chaîne à chercher dans le nom chinois
    GLOBAL_INDEX_TARGETS = {
        '波罗的海': {'name_en': 'Baltic Dry Index (BDI)', 'name_fr': 'Indice Baltic Dry', 'tier': 'macro', 'inertia': 'low'},
        'RTS':      {'name_en': 'MOEX Russia (RTS)', 'name_fr': 'MOEX Russie (RTS)', 'tier': 'geopolitical', 'inertia': 'low'},
        '孟买':     {'name_en': 'BSE Sensex (India)', 'name_fr': 'BSE Sensex (Inde)', 'tier': 'macro', 'inertia': 'low'},
        '日经':     {'name_en': 'Nikkei 225', 'name_fr': 'Nikkei 225', 'tier': 'macro', 'inertia': 'low'},
        '韩国':     {'name_en': 'KOSPI (Korea)', 'name_fr': 'KOSPI (Corée)', 'tier': 'macro', 'inertia': 'low'},
        'DAX':      {'name_en': 'DAX (Germany)', 'name_fr': 'DAX (Allemagne)', 'tier': 'macro', 'inertia': 'low'},
        'CAC':      {'name_en': 'CAC 40 (France)', 'name_fr': 'CAC 40 (France)', 'tier': 'macro', 'inertia': 'low'},
        '英国富时':  {'name_en': 'FTSE 100 (UK)', 'name_fr': 'FTSE 100 (R-U)', 'tier': 'macro', 'inertia': 'low'},
        '马来西亚':  {'name_en': 'KLSE (Malaysia)', 'name_fr': 'KLSE (Malaisie)', 'tier': 'macro', 'inertia': 'medium'},
        '台湾':     {'name_en': 'TAIEX (Taiwan)', 'name_fr': 'TAIEX (Taïwan)', 'tier': 'geopolitical', 'inertia': 'low'},
        '越南':     {'name_en': 'VN-Index (Vietnam)', 'name_fr': 'VN-Index (Vietnam)', 'tier': 'macro', 'inertia': 'medium'},
        '印尼':     {'name_en': 'IDX Composite (Indonesia)', 'name_fr': 'IDX (Indonésie)', 'tier': 'macro', 'inertia': 'medium'},
        'CRB':      {'name_en': 'CRB Commodity Index', 'name_fr': 'Indice CRB Matières premières', 'tier': 'macro', 'inertia': 'low'},
        '巴基斯坦':  {'name_en': 'KSE 100 (Pakistan)', 'name_fr': 'KSE 100 (Pakistan)', 'tier': 'geopolitical', 'inertia': 'medium'},
        '澳大利亚':  {'name_en': 'ASX 200 (Australia)', 'name_fr': 'ASX 200 (Australie)', 'tier': 'macro', 'inertia': 'low'},
        '欧洲斯托克': {'name_en': 'Euro Stoxx 50', 'name_fr': 'Euro Stoxx 50', 'tier': 'macro', 'inertia': 'low'},
    }

    # HK sectoriels pour présence chinoise à l'international (stock_hk_index_spot_sina)
    # Note: stock_hk_index_spot_sina contient ~38 indices, mais si East Money
    # répond (intermittent), on peut avoir 346+ indices → limiter par max
    HK_STRATEGIC_TARGETS = {
        '中国企业指数': {'name_en': 'H-Shares (HSCEI)', 'name_fr': 'H-Shares (HSCEI)', 'inertia': 'medium', 'max': 1},
        '红筹指数':     {'name_en': 'Red Chip Index', 'name_fr': 'Indice Red Chip', 'inertia': 'medium', 'max': 1},
        '恒生地产':     {'name_en': 'HK Property', 'name_fr': 'HK Immobilier', 'inertia': 'medium', 'max': 1},
        '恒生.*消费':   {'name_en': 'HK Consumer', 'name_fr': 'HK Consommation', 'inertia': 'high', 'max': 1},
        '恒生科技指数':  {'name_en': 'Hang Seng Tech', 'name_fr': 'Hang Seng Tech', 'inertia': 'medium', 'max': 1},
        '可持续发展企业指数': {'name_en': 'HK ESG/Sustainability', 'name_fr': 'HK ESG/Durabilité', 'inertia': 'high', 'max': 1},
    }

    # ETF proxies pour secteurs absents de stock_zh_index_spot_sina
    # Ces ETFs sont cotés comme actions sur SSE/SZSE → accessibles via fund_etf_hist_em
    # ou stock_zh_a_spot_em (serveur East Money différent de push2, non bloqué)
    ETF_SECTOR_PROXIES = {
        'semiconductor': [
            {'code': '512480', 'name_en': 'Semiconductor ETF (SSE)', 'name_fr': 'ETF Semi-conducteurs (SSE)', 'name_zh': '半导体ETF', 'exchange': 'SSE'},
            {'code': '159995', 'name_en': 'Chip ETF (SZSE)', 'name_fr': 'ETF Puces (SZSE)', 'name_zh': '芯片ETF', 'exchange': 'SZSE'},
        ],
        'rare_earth': [
            {'code': '516150', 'name_en': 'Rare Earth ETF', 'name_fr': 'ETF Terres rares', 'name_zh': '稀土产业ETF', 'exchange': 'SSE'},
            {'code': '159713', 'name_en': 'Rare Earth Industry ETF', 'name_fr': 'ETF Industrie terres rares', 'name_zh': '稀土ETF', 'exchange': 'SZSE'},
        ],
        'solar': [
            {'code': '515790', 'name_en': 'Photovoltaic ETF (SSE)', 'name_fr': 'ETF Photovoltaïque (SSE)', 'name_zh': '光伏ETF', 'exchange': 'SSE'},
            {'code': '159857', 'name_en': 'Photovoltaic ETF (SZSE)', 'name_fr': 'ETF Photovoltaïque (SZSE)', 'name_zh': '光伏产业ETF', 'exchange': 'SZSE'},
        ],
        'wind': [
            {'code': '159806', 'name_en': 'New Energy ETF (Wind proxy)', 'name_fr': 'ETF Nouvelle énergie (proxy éolien)', 'name_zh': '新能源ETF', 'exchange': 'SZSE'},
        ],
    }

    # ── Chargement indices globaux ──

    def _load_global_spot_data(self) -> Optional[pd.DataFrame]:
        """
        Charge les indices globaux via index_global_spot_em (East Money).
        Cet endpoint n'est PAS bloqué depuis le VPS (serveurs différents de push2).
        Cache interne 30 minutes.
        """
        now = datetime.now()
        if (self._global_spot_cache is not None and
            self._global_spot_cache_time is not None and
            (now - self._global_spot_cache_time).total_seconds() < self._spot_cache_ttl):
            return self._global_spot_cache

        # East Money global est intermittent depuis le VPS (geo-block) — Tor SOCKS5 proxy
        try:
            self._apply_rate_limit()
            self.logger.info("[AKSHARE] Chargement indices globaux (index_global_spot_em) via Tor...")

            import concurrent.futures
            def _fetch_global():
                # Route via Tor pour contourner le geo-block East Money
                tor_proxy = 'socks5h://127.0.0.1:9050'
                old_http = os.environ.get('HTTP_PROXY')
                old_https = os.environ.get('HTTPS_PROXY')
                try:
                    os.environ['HTTP_PROXY'] = tor_proxy
                    os.environ['HTTPS_PROXY'] = tor_proxy
                    return ak.index_global_spot_em()
                finally:
                    # Restaurer l'etat precedent
                    if old_http is None:
                        os.environ.pop('HTTP_PROXY', None)
                    else:
                        os.environ['HTTP_PROXY'] = old_http
                    if old_https is None:
                        os.environ.pop('HTTPS_PROXY', None)
                    else:
                        os.environ['HTTPS_PROXY'] = old_https

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_fetch_global)
                df = future.result(timeout=20)  # Tor ajoute ~5s de latence

            if df is not None and not df.empty:
                df = self._translate_columns(df)
                self._global_spot_cache = df
                self._global_spot_cache_time = now
                self.logger.info(f"[AKSHARE] {len(df)} indices globaux chargés")
                return df

        except concurrent.futures.TimeoutError:
            self.logger.warning("[AKSHARE] Indices globaux: timeout 15s (East Money intermittent)")
        except Exception as e:
            self.logger.warning(f"[AKSHARE] Indices globaux: {e}")

        return self._global_spot_cache  # Retourner ancien cache si dispo

    # ── API stratégique ──

    def _extract_index_from_row(self, row, name_col, code_col, price_col, change_col, extra: dict) -> dict:
        """Extrait un dict normalisé depuis une row DataFrame."""
        price = 0
        change = 0
        try:
            price = float(row.get(price_col, 0) or 0) if price_col else 0
        except (ValueError, TypeError):
            pass
        try:
            change = float(row.get(change_col, 0) or 0) if change_col else 0
        except (ValueError, TypeError):
            pass
        result = {
            'code': str(row.get(code_col, '') if code_col else ''),
            'name_cn': str(row.get(name_col, '') if name_col else ''),
            'price': round(price, 2),
            'change_percent': round(change, 2),
        }
        result.update(extra)
        return result

    def _find_col(self, df, candidates: list) -> Optional[str]:
        """Trouve la première colonne existante parmi les candidats."""
        for c in candidates:
            if c in df.columns:
                return c
        return None

    def _fetch_sina_etf_batch(self, codes_with_prefix: list) -> Dict[str, Dict]:
        """
        Appel direct à l'API Sina HQ pour ETFs en batch (un seul HTTP).
        Même infrastructure que stock_zh_index_spot_sina — fiable depuis le VPS.

        Args:
            codes_with_prefix: ['sh515210', 'sz159995', ...]

        Returns:
            Dict[code_with_prefix] → {name, price, prev_close, change_percent, ...}
        """
        import urllib.request

        cache_key = f"akshare_sina_etf_batch_{'_'.join(codes_with_prefix)}"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        symbols = ','.join(codes_with_prefix)
        url = f"https://hq.sinajs.cn/list={symbols}"
        try:
            req = urllib.request.Request(url, headers={
                'Referer': 'https://finance.sina.com.cn',
                'User-Agent': 'Mozilla/5.0 (compatible; GeopolAnalytics/1.0)',
            })
            # Bandit B310 : URL https fixe (hq.sinajs.cn)
            response = urllib.request.urlopen(req, timeout=15)  # nosec B310
            raw = response.read().decode('gbk')
        except Exception as e:
            self.logger.warning(f"[AKSHARE] Sina HQ ETF batch échoué: {e}")
            return {}

        results = {}
        for line in raw.strip().split('\n'):
            if '=' not in line or '=""' in line:
                continue
            try:
                # Format: var hq_str_sh515210="name,open,prev_close,price,high,low,buy,sell,vol,turnover,...";
                var_part, data_part = line.split('=', 1)
                symbol_key = var_part.strip().split('_')[-1]  # sh515210
                fields = data_part.strip().strip('"').strip(';').strip('"').split(',')
                if len(fields) < 10 or not fields[3]:
                    continue

                name = fields[0]
                price = float(fields[3])
                prev_close = float(fields[2]) if fields[2] else 0
                change_pct = ((price - prev_close) / prev_close * 100) if prev_close > 0 else 0

                results[symbol_key] = {
                    'name': name,
                    'price': price,
                    'prev_close': prev_close,
                    'change_percent': round(change_pct, 2),
                    'open': float(fields[1]) if fields[1] else 0,
                    'high': float(fields[4]) if fields[4] else 0,
                    'low': float(fields[5]) if fields[5] else 0,
                    'volume': int(float(fields[8])) if fields[8] else 0,
                }
            except Exception as e:
                self.logger.warning(f"[AKSHARE] Sina ETF parse: {e} — line: {line[:80]}")

        if results:
            self._set_cache(cache_key, results, ttl=1800)
            self.logger.info(f"[AKSHARE] Sina HQ ETF batch: {len(results)}/{len(codes_with_prefix)} ETFs")

        return results

    def _fetch_etf_proxies(self, sector_key: str) -> list:
        """
        Fallback ETF pour les secteurs absents de stock_zh_index_spot_sina.
        Priorité : API Sina HQ directe (batch, fiable, un seul appel HTTP).
        Fallback : fund_etf_hist_em (East Money historique).
        Cache 30 minutes par ETF.
        """
        proxies = self.ETF_SECTOR_PROXIES.get(sector_key, [])
        if not proxies:
            return []

        # Vérifier cache individuel d'abord
        results = []
        to_fetch = []
        for proxy in proxies:
            code = proxy['code']
            cached = self._get_cached(f"akshare_etf_proxy_{code}")
            if cached:
                results.append(cached)
            else:
                to_fetch.append(proxy)

        if not to_fetch:
            return results

        # ── Tentative 1 : Sina HQ batch (un seul appel HTTP, fiable) ──
        sina_codes = []
        for proxy in to_fetch:
            prefix = 'sh' if proxy.get('exchange') == 'SSE' else 'sz'
            sina_codes.append(f"{prefix}{proxy['code']}")

        sina_data = self._fetch_sina_etf_batch(sina_codes)

        for proxy in to_fetch:
            code = proxy['code']
            prefix = 'sh' if proxy.get('exchange') == 'SSE' else 'sz'
            sina_key = f"{prefix}{code}"

            quote = sina_data.get(sina_key)
            if quote and quote.get('price', 0) > 0:
                entry = {
                    'code': code,
                    'name_cn': quote.get('name', proxy.get('name_zh', code)),
                    'name_en': proxy['name_en'],
                    'name_fr': proxy['name_fr'],
                    'price': round(quote['price'], 4),
                    'change_percent': quote['change_percent'],
                    'sector': sector_key,
                    'exchange': proxy.get('exchange', ''),
                    'source': 'etf_proxy',
                    'open': quote.get('open', 0),
                    'high': quote.get('high', 0),
                    'low': quote.get('low', 0),
                    'volume': quote.get('volume', 0),
                }
                self._set_cache(f"akshare_etf_proxy_{code}", entry, ttl=1800)
                results.append(entry)
                self.logger.info(
                    f"[AKSHARE] ETF proxy {code} Sina: {quote['price']} "
                    f"({quote['change_percent']:+.2f}%)"
                )
                continue

            # ── Tentative 2 : fund_etf_hist_em (fallback East Money) ──
            try:
                self._apply_rate_limit()
                df = ak.fund_etf_hist_em(symbol=code, period="daily", adjust="")
                if df is not None and not df.empty:
                    df = self._translate_columns(df)
                    row = df.iloc[-1]
                    price = float(row.get('收盘', 0) or row.get('close', 0) or 0)
                    change_pct = 0
                    if len(df) >= 2:
                        prev = float(df.iloc[-2].get('收盘', 0) or df.iloc[-2].get('close', 0) or 0)
                        if prev > 0:
                            change_pct = ((price - prev) / prev) * 100

                    entry = {
                        'code': code,
                        'name_cn': proxy.get('name_zh', code),
                        'name_en': proxy['name_en'],
                        'name_fr': proxy['name_fr'],
                        'price': round(price, 4),
                        'change_percent': round(change_pct, 2),
                        'sector': sector_key,
                        'exchange': proxy.get('exchange', ''),
                        'source': 'etf_proxy',
                    }
                    self._set_cache(f"akshare_etf_proxy_{code}", entry, ttl=1800)
                    results.append(entry)
                    continue
            except Exception as e:
                self.logger.warning(f"[AKSHARE] ETF proxy {code} fallback EM: {e}")

        return results

    def get_strategic_indices(self) -> Dict[str, Any]:
        """
        Récupère les indices stratégiques organisés en 3 tiers :
        - geopolitical : secteurs CN via Sina (défense, terres rares, semi-conducteurs, etc.)
        - macro : indices globaux via East Money (BDI, RTS, Nikkei, KOSPI, etc.)
        - hk_presence : sectoriels HK via Sina (Red Chip, Finance, Immobilier, etc.)

        Filtrage dynamique par mots-clés — s'adapte automatiquement si de nouveaux
        indices apparaissent dans les sources Sina / East Money.
        """
        cache_key = "akshare_strategic_indices"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        result = {
            'success': True,
            'timestamp': datetime.now().isoformat(),
            'tiers': {
                'geopolitical': {'name': 'Signaux faibles géopolitiques (CN)', 'sectors': {}},
                'macro': {'name': 'Indices macro globaux', 'indices': []},
                'hk_presence': {'name': 'Présence chinoise HK', 'indices': []},
            },
            'total_count': 0,
            'source': 'AKShare',
        }

        # ── Tier 1 : Secteurs CN par mots-clés (stock_zh_index_spot_sina) ──
        df_cn = self._load_cn_spot_data()
        if df_cn is not None and not df_cn.empty:
            cn_name = self._find_col(df_cn, ['名称', 'name']) or df_cn.columns[1]
            cn_code = self._find_col(df_cn, ['代码', 'code']) or df_cn.columns[0]
            cn_price = self._find_col(df_cn, ['最新价', 'current_price'])
            cn_change = self._find_col(df_cn, ['涨跌幅', 'change_percent'])

            for sector_key, sector_info in self.STRATEGIC_SECTORS.items():
                matches = []
                seen_codes = set()

                for kw in sector_info['keywords']:
                    try:
                        mask = df_cn[cn_name].astype(str).str.contains(kw, na=False)
                        for _, row in df_cn[mask].iterrows():
                            code = str(row.get(cn_code, ''))
                            if code in seen_codes:
                                continue
                            seen_codes.add(code)
                            matches.append(self._extract_index_from_row(
                                row, cn_name, cn_code, cn_price, cn_change,
                                {'name_en': sector_info['name_en'], 'name_fr': sector_info['name_fr'], 'sector': sector_key}
                            ))
                    except Exception as e:
                        self.logger.warning(f"[AKSHARE] Strategic CN {sector_key}/{kw}: {e}")

                # Garder top N par code (plus courants = plus importants)
                max_n = sector_info.get('max', 3)
                matches = sorted(matches, key=lambda x: x['code'])[:max_n]

                if matches:
                    result['tiers']['geopolitical']['sectors'][sector_key] = {
                        'name_en': sector_info['name_en'],
                        'name_fr': sector_info['name_fr'],
                        'inertia': sector_info['inertia'],
                        'indices': matches,
                        'count': len(matches),
                    }
                    result['total_count'] += len(matches)

        # ── Fallback ETF proxies pour secteurs sans indice direct ──
        # Semi-conducteurs, terres rares, solaire, éolien : absents de Sina spot
        # mais disponibles via ETFs cotés SSE/SZSE (fund_etf_hist_em / stock_zh_a_daily)
        for sector_key, sector_info in self.STRATEGIC_SECTORS.items():
            if sector_key in result['tiers']['geopolitical']['sectors']:
                continue  # Déjà trouvé par mots-clés
            if sector_key not in self.ETF_SECTOR_PROXIES:
                continue  # Pas de proxy ETF configuré
            etf_results = self._fetch_etf_proxies(sector_key)
            if etf_results:
                result['tiers']['geopolitical']['sectors'][sector_key] = {
                    'name_en': sector_info['name_en'],
                    'name_fr': sector_info['name_fr'],
                    'inertia': sector_info['inertia'],
                    'indices': etf_results,
                    'count': len(etf_results),
                    'source': 'etf_proxy',
                }
                result['total_count'] += len(etf_results)
                self.logger.info(
                    f"[AKSHARE] Secteur {sector_key}: {len(etf_results)} ETF proxies "
                    f"(pas d'indice direct dans Sina)"
                )

        # ── Tier 2 : Indices globaux (index_global_spot_em) ──
        df_global = self._load_global_spot_data()
        if df_global is not None and not df_global.empty:
            gl_name = self._find_col(df_global, ['名称', 'name', '指数名称'])
            gl_code = self._find_col(df_global, ['代码', 'code'])
            gl_price = self._find_col(df_global, ['最新价', 'current_price'])
            gl_change = self._find_col(df_global, ['涨跌幅', 'change_percent'])

            if gl_name:
                for keyword, info in self.GLOBAL_INDEX_TARGETS.items():
                    try:
                        mask = df_global[gl_name].astype(str).str.contains(keyword, case=False, na=False)
                        matched = df_global[mask]
                        if not matched.empty:
                            row = matched.iloc[0]
                            result['tiers']['macro']['indices'].append(
                                self._extract_index_from_row(
                                    row, gl_name, gl_code, gl_price, gl_change,
                                    {'name_en': info['name_en'], 'name_fr': info['name_fr'], 'inertia': info['inertia']}
                                )
                            )
                            result['total_count'] += 1
                    except Exception as e:
                        self.logger.warning(f"[AKSHARE] Strategic global {keyword}: {e}")

        # ── Tier 3 : HK sectoriels (stock_hk_index_spot_sina) ──
        df_hk = self._load_hk_spot_data()
        if df_hk is not None and not df_hk.empty:
            hk_name = self._find_col(df_hk, ['名称', 'name', '指数名称'])
            hk_code = self._find_col(df_hk, ['代码', 'code'])
            hk_price = self._find_col(df_hk, ['最新价', 'current_price'])
            hk_change = self._find_col(df_hk, ['涨跌幅', 'change_percent'])

            if hk_name:
                seen_hk = set()
                for keyword, info in self.HK_STRATEGIC_TARGETS.items():
                    max_n = info.get('max', 1)
                    matched_count = 0
                    try:
                        mask = df_hk[hk_name].astype(str).str.contains(keyword, na=False)
                        for _, row in df_hk[mask].iterrows():
                            if matched_count >= max_n:
                                break
                            code = str(row.get(hk_code, ''))
                            if code in seen_hk:
                                continue
                            seen_hk.add(code)
                            result['tiers']['hk_presence']['indices'].append(
                                self._extract_index_from_row(
                                    row, hk_name, hk_code, hk_price, hk_change,
                                    {'name_en': info['name_en'], 'name_fr': info['name_fr'], 'inertia': info['inertia']}
                                )
                            )
                            result['total_count'] += 1
                            matched_count += 1
                    except Exception as e:
                        self.logger.warning(f"[AKSHARE] Strategic HK {keyword}: {e}")

        self._set_cache(cache_key, result, ttl=1800)
        self.logger.info(f"[AKSHARE] Indices stratégiques: {result['total_count']} indices en 3 tiers")
        return result

    def get_global_indices(self) -> Dict[str, Any]:
        """Récupère tous les indices globaux (56+) via East Money."""
        cache_key = "akshare_global_indices"
        cached = self._get_cached(cache_key)
        if cached:
            return cached

        df = self._load_global_spot_data()
        if df is None or df.empty:
            return self._handle_error(Exception("Pas de données globales"), "get_global_indices")

        gl_name = self._find_col(df, ['名称', 'name']) or df.columns[1]
        gl_code = self._find_col(df, ['代码', 'code']) or df.columns[0]
        gl_price = self._find_col(df, ['最新价', 'current_price'])
        gl_change = self._find_col(df, ['涨跌幅', 'change_percent'])

        indices = []
        for _, row in df.iterrows():
            indices.append(self._extract_index_from_row(
                row, gl_name, gl_code, gl_price, gl_change, {}
            ))

        result = {
            'success': True,
            'indices': indices,
            'count': len(indices),
            'timestamp': datetime.now().isoformat(),
            'source': 'AKShare/EastMoney'
        }
        self._set_cache(cache_key, result, ttl=1800)
        return result
