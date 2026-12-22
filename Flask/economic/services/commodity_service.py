"""
Service pour les commodites strategiques
Sources: yFinance (primaire), Alpha Vantage (renfort)
"""
import logging
from typing import Dict, List, Optional, Any

from .base_service import BaseEconomicService
from ..config import EconomicConfig

logger = logging.getLogger(__name__)

class CommodityService(BaseEconomicService):
    """Service pour les commodites et matieres premieres strategiques"""

    def __init__(self, db_manager, yfinance_connector, alpha_vantage_connector, akshare_connector=None):
        super().__init__(db_manager)
        self.yfinance = yfinance_connector
        self.alpha_vantage = alpha_vantage_connector
        self.akshare = akshare_connector
        logger.info("[COMMODITY] Service initialisé avec les connecteurs injectés")
        if not self.yfinance:
            logger.warning("[COMMODITY] Connecteur yFinance non fourni")
        if not self.alpha_vantage:
            logger.warning("[COMMODITY] Connecteur Alpha Vantage non fourni")
        if not self.akshare:
            logger.info("[COMMODITY] Connecteur AkShare non fourni (enrichissement désactivé)")

    def _alpha_vantage_available(self) -> bool:
        """Vérifie si le connecteur Alpha Vantage est configuré"""
        if not self.alpha_vantage:
            return False
        return bool(getattr(self.alpha_vantage, 'api_key', None) or
                     (hasattr(self.alpha_vantage, 'config') and self.alpha_vantage.config.get('api_key')))

    def get_all_commodities(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """
        Recupere toutes les commodites strategiques

        Args:
            force_refresh: Forcer rafraichissement
            cache_only: Si True, lecture cache DB uniquement (pas d'appel API)

        Returns:
            Liste des commodites
        """
        commodities = []

        # Metaux precieux
        precious_metals = self.get_precious_metals(force_refresh, cache_only=cache_only)
        commodities.extend(precious_metals)

        # Energie
        energy = self.get_energy_commodities(force_refresh, cache_only=cache_only)
        commodities.extend(energy)

        # Metaux industriels
        industrial = self.get_industrial_metals(force_refresh, cache_only=cache_only)
        commodities.extend(industrial)

        # ETFs matieres strategiques
        strategic_etfs = self.get_strategic_material_etfs(force_refresh, cache_only=cache_only)
        commodities.extend(strategic_etfs)

        return commodities

    def get_precious_metals(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """Recupere les metaux precieux (Or, Argent, Platine, Palladium)"""
        metals = []

        precious = [
            ('GC=F', 'Or', 'USD/oz'),
            ('SI=F', 'Argent', 'USD/oz'),
            ('PL=F', 'Platine', 'USD/oz'),
            ('PA=F', 'Palladium', 'USD/oz')
        ]

        for symbol, name, unit in precious:
            commodity = self._get_commodity_yfinance(
                symbol, name, unit, 'metaux_precieux', force_refresh, cache_only=cache_only
            )
            if commodity:
                metals.append(commodity)

        return metals

    def get_energy_commodities(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """Recupere les commodites energetiques"""
        energy = []

        # Essayer d'abord yFinance
        energy_list = [
            ('CL=F', 'Petrole WTI', 'USD/barrel'),
            ('BZ=F', 'Petrole Brent', 'USD/barrel'),
            ('NG=F', 'Gaz naturel', 'USD/MMBtu'),
            ('URA', 'Uranium (ETF)', 'USD/share'),
        ]

        for symbol, name, unit in energy_list:
            commodity = self._get_commodity_yfinance(
                symbol, name, unit, 'energie', force_refresh, cache_only=cache_only
            )
            if commodity:
                energy.append(commodity)

        # Renfort Alpha Vantage si disponible (skip en mode cache_only)
        if not cache_only and self._alpha_vantage_available():
            # WTI depuis Alpha Vantage (si yFinance a echoue)
            if not any(c['name'] == 'Petrole WTI' for c in energy):
                wti_av = self._get_commodity_alpha_vantage('WTI', 'Petrole WTI', force_refresh)
                if wti_av:
                    energy.append(wti_av)

            # Brent depuis Alpha Vantage
            if not any(c['name'] == 'Petrole Brent' for c in energy):
                brent_av = self._get_commodity_alpha_vantage('BRENT', 'Petrole Brent', force_refresh)
                if brent_av:
                    energy.append(brent_av)

            # Gaz naturel depuis Alpha Vantage
            if not any(c['name'] == 'Gaz naturel' for c in energy):
                gas_av = self._get_commodity_alpha_vantage('NATURAL_GAS', 'Gaz naturel', force_refresh)
                if gas_av:
                    energy.append(gas_av)

        return energy

    def get_industrial_metals(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """
        Recupere les metaux industriels strategiques
        Inclut les metaux critiques pour la transition energetique
        """
        metals = []

        # Métaux industriels de base (disponibles via yFinance Futures)
        # NI=F, ZN=F, ALI=F délistés de Yahoo Finance depuis 2024
        # → Nickel, Zinc, Aluminium récupérés via Alpha Vantage (fallback ci-dessous)
        industrial = [
            ('HG=F', 'Cuivre', 'USD/lb'),           # Essentiel: infrastructures électriques, VE
        ]

        for symbol, name, unit in industrial:
            commodity = self._get_commodity_yfinance(
                symbol, name, unit, 'metaux_industriels', force_refresh, cache_only=cache_only
            )
            if commodity:
                metals.append(commodity)

        # Renfort Alpha Vantage pour les métaux délistés de Yahoo Finance
        # En cache_only : lit le cache AV ; en refresh : tente AV si clé disponible
        # (sans condition externe : _get_commodity_alpha_vantage gère lui-même l'absence de clé)
        av_metals = [
            ('COPPER', 'Cuivre'),
            ('ALUMINUM', 'Aluminium'),
            # NICKEL/ZINC non supportes par Alpha Vantage API — couverts par AkShare ci-dessous
        ]
        for av_symbol, av_name in av_metals:
            if not any(c['name'] == av_name for c in metals):
                av_data = self._get_commodity_alpha_vantage(
                    av_symbol, av_name, force_refresh, cache_only=cache_only
                )
                if av_data:
                    metals.append(av_data)

        # Enrichissement via AkShare (futures chinoises base_metals)
        # En cache_only : lit le cache AkShare via fetch_with_cache
        _AK_NAMES_FR = {
            'copper': 'Cuivre', 'aluminum': 'Aluminium', 'nickel': 'Nickel',
            'zinc': 'Zinc', 'stainless': 'Acier inoxydable', 'tin': 'Étain', 'lead': 'Plomb',
        }
        if self.akshare or cache_only:
            try:
                ak_data = self._get_akshare_base_metals(force_refresh, cache_only)
                if ak_data and ak_data.get('futures'):
                    existing_names = {c['name'].lower() for c in metals}
                    for item in ak_data['futures']:
                        commodity_key = item.get('commodity', '')
                        display_name = _AK_NAMES_FR.get(commodity_key, item.get('name', commodity_key))
                        if display_name.lower() not in existing_names:
                            metals.append({
                                'name': f"{display_name} (CN)",
                                'symbol': commodity_key,
                                'current_price': item.get('price'),
                                'change_pct': item.get('change_percent'),
                                'unit': item.get('unit', 'CNY'),
                                'category': 'metaux_industriels',
                                'source': 'akshare',
                                'currency': 'CNY'
                            })
                            existing_names.add(display_name.lower())
            except Exception as e:
                logger.warning(f"[COMMODITY] Enrichissement AkShare métaux industriels échoué: {e}")

        return metals

    def get_strategic_material_etfs(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """
        Recupere les ETFs de materiaux strategiques
        Couvre: Lithium, Terres rares, Uranium, Cobalt, Metaux critiques
        """
        etfs = []

        strategic_etfs = [
            ('LIT', 'Lithium & Batteries ETF', 'USD'),      # Lithium + chaîne batteries
            ('REMX', 'Terres rares & Métaux stratégiques', 'USD'),  # Nd, Dy, Pr, etc.
            ('BATT', 'Battery Metals ETF', 'USD'),          # Cobalt, Lithium, Nickel
            ('COPX', 'Copper Miners ETF', 'USD'),           # Cuivre (proxy industriel)
        ]

        for symbol, name, unit in strategic_etfs:
            # En mode refresh : appel live via get_any_symbol_price (hors circuit breaker)
            # + persistance DB explicite pour que cache_only=True puisse lire la donnée
            if not cache_only and self.yfinance:
                try:
                    result = self.yfinance.get_any_symbol_price(symbol)
                    if result.get('success'):
                        data = {
                            'name': name,
                            'symbol': symbol,
                            'current_price': result.get('current_price'),
                            'change_pct': result.get('change_percent', 0),
                            'unit': unit,
                            'category': 'etf_strategique',
                            'source': 'yfinance'
                        }
                        # Stocker en DB (TTL 4h) pour les lectures cache_only des workers gunicorn
                        self.cache_manager.set_cached_data(
                            f'commodity_yf_{symbol}', data, 'yfinance', 'etf_strategique', 4
                        )
                        etfs.append(data)
                        continue
                except Exception as e:
                    logger.warning(f"[COMMODITY] ETF {symbol} get_any_symbol_price échoué: {e}")
            # En mode cache_only (ou si live échoue) : lecture DB
            commodity = self._get_commodity_yfinance(
                symbol, name, unit, 'etf_strategique', force_refresh, cache_only=cache_only
            )
            if commodity:
                etfs.append(commodity)

        # Renfort Alpha Vantage pour ETFs supplementaires (skip en cache_only)
        if not cache_only and self._alpha_vantage_available():
            # Uranium ETF
            ura = self._get_etf_alpha_vantage('URA', 'Uranium ETF', force_refresh)
            if ura:
                etfs.append(ura)

        return etfs

    def get_agricultural_commodities(self, force_refresh: bool = False, cache_only: bool = False) -> List[Dict[str, Any]]:
        """
        Recupere les commodites agricoles
        Source primaire: yFinance (temps réel, gratuit)
        Source secondaire: Alpha Vantage (données mensuelles, limité)
        """
        agricultural = []

        # Définir les commodités agricoles avec leurs symboles yFinance
        agricultural_yf = [
            ('ZW=F', 'Blé', 'USD/bushel'),
            ('ZC=F', 'Maïs', 'USD/bushel'),
            ('ZS=F', 'Soja', 'USD/bushel'),
            ('ZO=F', 'Avoine', 'USD/bushel'),
            ('CC=F', 'Cacao', 'USD/tonne'),
            ('KC=F', 'Café Arabica', 'USD/lb'),
            ('CT=F', 'Coton', 'USD/lb'),
            ('SB=F', 'Sucre #11', 'USD/lb'),
        ]

        # 1. Essayer yFinance en priorité (gratuit, temps réel)
        if self.yfinance:
            for symbol, name, unit in agricultural_yf:
                commodity = self._get_commodity_yfinance(
                    symbol, name, unit, 'agricole', force_refresh, cache_only=cache_only
                )
                if commodity:
                    agricultural.append(commodity)

        # 2. Si yFinance n'a rien retourné et cache_only désactivé, essayer Alpha Vantage
        if not agricultural and not cache_only and self._alpha_vantage_available():
            logger.info("[COMMODITY] yFinance sans résultat, fallback vers Alpha Vantage")
            av_crops = [
                ('WHEAT', 'Blé'),
                ('CORN', 'Maïs'),
                ('COTTON', 'Coton'),
                ('SUGAR', 'Sucre'),
                ('COFFEE', 'Café')
            ]

            for symbol, name in av_crops:
                commodity = self._get_commodity_alpha_vantage(symbol, name, force_refresh)
                if commodity:
                    agricultural.append(commodity)

        return agricultural

    def _get_commodity_yfinance(
        self,
        symbol: str,
        name: str,
        unit: str,
        category: str,
        force_refresh: bool,
        cache_only: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Recupere une commodite via yFinance"""
        if not self.yfinance:
            return None

        cache_key = f"commodity_yf_{symbol}"

        def fetch():
            try:
                result = self.yfinance.get_commodity_data(symbol)
                if result.get('success'):
                    return {
                        'name': name,
                        'symbol': symbol,
                        'current_price': result['current_price'],
                        'change_pct': result['change_percent'],
                        'unit': unit,
                        'category': category
                    }
            except Exception as e:
                logger.error(f"[COMMODITY] Erreur yFinance {symbol}: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='yfinance',
            data_type='commodity',
            expiry_hours=2,
            force_refresh=force_refresh,
            cache_only=cache_only
        )

    def _get_commodity_alpha_vantage(
        self,
        symbol: str,
        name: str,
        force_refresh: bool,
        cache_only: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Recupere une commodite via Alpha Vantage"""
        if not cache_only and not self._alpha_vantage_available():
            return None

        cache_key = f"commodity_av_{symbol}"

        def fetch():
            try:
                result = self.alpha_vantage.get_commodity_price(symbol, interval='monthly')
                if result and 'error' not in result:
                    # Calculer variation si possible
                    change_percent = None
                    if len(result.get('history', [])) >= 2:
                        current = float(result['history'][0]['value'])
                        previous = float(result['history'][1]['value'])
                        change_percent = ((current - previous) / previous) * 100 if previous != 0 else None

                    return {
                        'name': name,
                        'symbol': symbol,
                        'current_price': result['latest_value'],
                        'change_pct': change_percent,
                        'unit': result.get('unit', 'USD'),
                        'category': 'metaux_industriels',
                        'date': result['latest_date']
                    }
            except Exception as e:
                logger.error(f"[COMMODITY] Erreur Alpha Vantage {symbol}: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='alpha_vantage',
            data_type='commodity',
            expiry_hours=24,
            force_refresh=force_refresh,
            cache_only=cache_only
        )

    def _get_akshare_base_metals(self, force_refresh: bool, cache_only: bool = False):
        """Récupère les métaux de base via AkShare avec cache"""
        cache_key = "commodity_ak_base_metals"

        def fetch():
            if not self.akshare:
                return None
            try:
                result = self.akshare.get_all_commodity_futures(categories=['base_metals'])
                if result.get('success'):
                    return result
            except Exception as e:
                logger.error(f"[COMMODITY] Erreur AkShare base_metals: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='akshare',
            data_type='commodity',
            expiry_hours=4,
            force_refresh=force_refresh,
            cache_only=cache_only
        )

    def _get_etf_alpha_vantage(
        self,
        symbol: str,
        name: str,
        force_refresh: bool
    ) -> Optional[Dict[str, Any]]:
        """Recupere un ETF via Alpha Vantage"""
        if not self._alpha_vantage_available():
            return None

        cache_key = f"etf_av_{symbol}"

        def fetch():
            try:
                result = self.alpha_vantage.get_etf_quote(symbol)
                if result and 'error' not in result:
                    # Extraire le pourcentage de change_percent
                    change_pct = result.get('change_percent', '0%').replace('%', '')
                    try:
                        change_pct = float(change_pct)
                    except:
                        change_pct = None

                    return {
                        'name': name,
                        'symbol': symbol,
                        'current_price': result['price'],
                        'change_pct': change_pct,
                        'unit': 'USD',
                        'category': 'etf_strategique'
                    }
            except Exception as e:
                logger.error(f"[COMMODITY] Erreur Alpha Vantage ETF {symbol}: {e}")
            return None

        return self.fetch_with_cache(
            cache_key=cache_key,
            fetch_func=fetch,
            data_source='alpha_vantage',
            data_type='etf',
            expiry_hours=12,
            force_refresh=force_refresh
        )
