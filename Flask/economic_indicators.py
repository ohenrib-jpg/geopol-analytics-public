# Flask/economic_indicators.py
"""
Module de gestion des indicateurs économiques internationaux
Collecte de données depuis yFinance, Banque Mondiale, et OpenSanctions
"""

import sqlite3
import json
import requests
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

import logging

logger = logging.getLogger(__name__)


class EconomicDataService:
    """Service principal de gestion des indicateurs économiques"""

    def __init__(self, economic_db_manager, yfinance_connector, world_bank_connector, eurostat_connector):
        self.economic_db_manager = economic_db_manager
        self.yfinance = yfinance_connector
        self.world_bank = world_bank_connector
        self.eurostat = eurostat_connector

        logger.info("EconomicDataService initialisé avec les connecteurs injectés.")

    def _get_conn(self):
        """Connexion DB : PostgreSQL si db_path absent, sinon SQLite."""
        if self.economic_db_manager.db_path:
            conn = sqlite3.connect(self.economic_db_manager.db_path, timeout=30)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=15000")
            return conn
        return self.economic_db_manager.get_connection()
        

    
    # ==========================================
    # YFINANCE - INDICATEURS FINANCIERS
    # ==========================================
    
    def fetch_financial_data(self, symbols: List[str], period: str = "1mo") -> Dict:
        """
        Récupère les données financières via yFinance
        
        Args:
            symbols: Liste des symboles (ex: ['SPY', 'GLD', 'USDCNY=X'])
            period: Période ('1d', '5d', '1mo', '3mo', '6mo', '1y')
        """
        results = {}
        
        for symbol in symbols:
            try:
                # Utiliser le connecteur yFinance injecté
                data = self.yfinance.get_index_data(symbol) # Assumant que cela retourne un dict avec 'success'
                
                if data and data.get('success'):
                    results[symbol] = {
                        'current_price': data['current_price'],
                        'open': data.get('open', 0.0), # yfinance_connector peut ne pas avoir open/high/low/volume
                        'high': data.get('high', 0.0),
                        'low': data.get('low', 0.0),
                        'volume': data.get('volume', 0),
                        'timestamp': data['timestamp'],
                        'currency': data.get('currency', 'USD'),
                        'name': data['name'],
                        'change_percent': data['change_percent']
                    }
                    
                    # Sauvegarder en base (cette partie sera refactorisée plus tard)
                    # self._save_financial_indicator(symbol, results[symbol])
                    
                    logger.info(f"[OK] Données récupérées pour {symbol} via yFinance connector")
                else:
                    logger.warning(f"[WARN] Pas de données pour {symbol} via yFinance connector")
                    
            except Exception as e:
                logger.error(f"[ERROR] Erreur yFinance pour {symbol}: {e}")
                results[symbol] = {'error': str(e)}
        
        return results
    

    

    
    # ==========================================
    # BANQUE MONDIALE - INDICATEURS MACRO
    # ==========================================
    
    def fetch_world_bank_data(self, country_codes: List[str], indicator_code: str, 
                              years: int = 5) -> Dict:
        """
        Récupère des données de la Banque Mondiale via le connecteur injecté
        
        Args:
            country_codes: Liste de codes pays ISO ('CN', 'US', 'BR', etc.)
            indicator_code: Code indicateur (ex: 'NY.GDP.MKTP.CD' pour PIB)
            years: Nombre d'années à récupérer
        """
        results = {}
        
        if not self.world_bank:
            logger.warning("[WB] World Bank connector non disponible")
            return {'error': 'World Bank connector non disponible'}

        for country_code in country_codes:
            try:
                # Utiliser le connecteur World Bank injecté
                data = self.world_bank.fetch_indicators(country_code, [indicator_code])
                
                if data:
                    # Le connecteur World Bank retourne déjà des données formatées
                    # On ne sauvegarde pas directement en DB ici, mais on retourne la donnée
                    results[country_code] = data
                    logger.info(f"[OK] Données Banque Mondiale pour {country_code} via connecteur")
                else:
                    results[country_code] = []
                    logger.warning(f"[WARN] Pas de données WB pour {country_code} via connecteur")
                    
            except Exception as e:
                logger.error(f"[ERROR] Erreur Banque Mondiale {country_code}: {e}")
                results[country_code] = {'error': str(e)}
        
        return results
    

    

    # ==========================================
    # SÉRIES TEMPORELLES
    # ==========================================
    
    def save_time_series(self, indicator_key: str, indicator_type: str, 
                        date: str, value: float, metadata: Optional[Dict] = None):
        """Sauvegarde un point de série temporelle"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        try:
            cursor.execute('''
            INSERT OR REPLACE INTO indicator_time_series 
            (indicator_key, indicator_type, date, value, metadata)
            VALUES (?, ?, ?, ?, ?)
            ''', (
                indicator_key,
                indicator_type,
                date,
                value,
                json.dumps(metadata) if metadata else None
            ))
            conn.commit()
        except Exception as e:
            logger.error(f"[ERROR] Erreur sauvegarde série temporelle: {e}")
        finally:
            conn.close()
    
    def get_time_series(self, indicator_key: str, indicator_type: str, 
                       days: int = 30) -> List[Dict]:
        """Récupère une série temporelle"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cutoff_date = (datetime.now() - timedelta(days=days)).isoformat()
        
        cursor.execute('''
        SELECT date, value, metadata FROM indicator_time_series
        WHERE indicator_key = ? AND indicator_type = ? AND date >= ?
        ORDER BY date ASC
        ''', (indicator_key, indicator_type, cutoff_date))
        
        rows = cursor.fetchall()
        conn.close()
        
        return [
            {
                'date': row[0],
                'value': row[1],
                'metadata': json.loads(row[2]) if row[2] else {}
            }
            for row in rows
        ]
    
    # ==========================================
    # RÉCUPÉRATION DE DONNÉES
    # ==========================================
    
    def get_latest_financial_indicators(self, limit: int = 50) -> List[Dict]:
        """Récupère les derniers indicateurs financiers"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute('''
        SELECT symbol, indicator_type, value, currency, timestamp, metadata
        FROM financial_indicators
        ORDER BY created_at DESC
        LIMIT ?
        ''', (limit,))
        
        rows = cursor.fetchall()
        conn.close()
        
        return [
            {
                'symbol': row[0],
                'type': row[1],
                'value': row[2],
                'currency': row[3],
                'timestamp': row[4],
                'metadata': json.loads(row[5]) if row[5] else {}
            }
            for row in rows
        ]
    
    def get_wb_indicators_by_country(self, country_code: str, limit: int = 20) -> List[Dict]:
        """Récupère les indicateurs Banque Mondiale pour un pays"""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute('''
        SELECT country_name, indicator_code, indicator_name, year, value
        FROM world_bank_indicators
        WHERE country_code = ?
        ORDER BY year DESC, indicator_code ASC
        LIMIT ?
        ''', (country_code, limit))
        
        rows = cursor.fetchall()
        conn.close()
        
        return [
            {
                'country': row[0],
                'indicator_code': row[1],
                'indicator_name': row[2],
                'year': row[3],
                'value': row[4]
            }
            for row in rows
        ]
    

    
    # ==========================================
    # INDICATEURS PRÉDÉFINIS
    # ==========================================
    
    def get_major_indices(self) -> Dict:
        """Récupère les principaux indices mondiaux"""
        symbols = [
            '^GSPC',  # S&P 500
            '^DJI',   # Dow Jones
            '^IXIC',  # NASDAQ
            '^FCHI',  # CAC 40
            '^FTSE',  # FTSE 100
            '^GDAXI', # DAX
            '000001.SS',  # Shanghai Composite
            '^HSI',   # Hang Seng
            '^N225'   # Nikkei 225
        ]
        return self.fetch_financial_data(symbols, period='5d')
    
    def get_commodities(self) -> Dict:
        """Récupère les prix des matières premières"""
        symbols = [
            'GC=F',   # Or
            'SI=F',   # Argent
            'CL=F',   # Pétrole WTI
            'BZ=F',   # Pétrole Brent
            'NG=F',   # Gaz naturel
        ]
        return self.fetch_financial_data(symbols, period='1mo')
    
    def get_currencies(self) -> Dict:
        """Récupère les taux de change"""
        symbols = [
            'EURUSD=X',
            'GBPUSD=X',
            'JPYUSD=X',
            'CNYUSD=X',
            'RUBUSD=X'
        ]
        return self.fetch_financial_data(symbols, period='1mo')
    
    def get_brics_indicators(self) -> Dict:
        """Récupère les indicateurs des pays BRICS"""
        countries = ['BR', 'RU', 'IN', 'CN', 'ZA']  # Brésil, Russie, Inde, Chine, Afrique du Sud
        
        # PIB
        gdp_data = self.fetch_world_bank_data(countries, 'NY.GDP.MKTP.CD', years=5)
        
        # Inflation
        inflation_data = self.fetch_world_bank_data(countries, 'FP.CPI.TOTL.ZG', years=5)
        
        return {
            'gdp': gdp_data,
            'inflation': inflation_data
        }
