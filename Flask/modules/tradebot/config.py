"""
Configuration Trade-Bot P0.
33 actifs sur 3 couches d'inertie, seuils, poids des signaux.
"""

# ── Couches d'inertie ───────────────────────────────────────────────────────
# Chaque couche a ses propres seuils de declenchement
INERTIA_LAYERS = {
    'fast': {
        'label': 'Rapide',
        'horizon': 'jours',
        'tension_threshold': 38,
        'delta_threshold': 5,
        'critical_threshold': 65,
        'max_allocation_pct': 30,
    },
    'medium': {
        'label': 'Medium',
        'horizon': 'semaines',
        'tension_threshold': 42,
        'delta_threshold': 8,
        'critical_threshold': 70,
        'max_allocation_pct': 50,
    },
    'slow': {
        'label': 'Lent',
        'horizon': 'mois',
        'tension_threshold': 40,
        'delta_threshold': 6,
        'critical_threshold': 65,
        'max_allocation_pct': 20,
    },
}

# ── Actifs suivis — 33 actifs sur 3 couches ─────────────────────────────────

TRACKED_ASSETS = {
    # ═══════════════════════════════════════════════════════════════════════
    # COUCHE RAPIDE — horizon jours, reevaluation chaque scan 30min
    # Volatilite intrinseque elevee, reaction rapide aux evenements
    # ═══════════════════════════════════════════════════════════════════════
    'BTC': {
        'label': 'Bitcoin',
        'tickers': ['BTC-USD'],
        'class': 'crypto',
        'layer': 'fast',
        'correlated': ['ETH-USD', '^GSPC', 'SOL-USD'],
        'quant_weight': 0.8,
    },
    'ETH': {
        'label': 'Ethereum',
        'tickers': ['ETH-USD'],
        'class': 'crypto',
        'layer': 'fast',
        'correlated': ['BTC-USD', 'SOL-USD'],
        'quant_weight': 0.7,
    },
    'SOL': {
        'label': 'Solana',
        'tickers': ['SOL-USD'],
        'class': 'crypto',
        'layer': 'fast',
        'correlated': ['BTC-USD', 'ETH-USD'],
        'quant_weight': 0.6,
    },
    'GOLD': {
        'label': 'Or Futures',
        'tickers': ['GC=F'],
        'class': 'commodity_future',
        'layer': 'fast',
        'correlated': ['DX-Y.NYB', '^TNX', 'SI=F'],
        'quant_weight': 1.0,
    },
    'WTI': {
        'label': 'Petrole WTI',
        'tickers': ['CL=F'],
        'class': 'commodity_future',
        'layer': 'fast',
        'correlated': ['BZ=F', 'NG=F', 'DX-Y.NYB'],
        'quant_weight': 1.0,
    },
    'BRENT': {
        'label': 'Petrole Brent',
        'tickers': ['BZ=F'],
        'class': 'commodity_future',
        'layer': 'fast',
        'correlated': ['CL=F', 'NG=F', 'DX-Y.NYB'],
        'quant_weight': 1.0,
    },
    'NAT_GAS': {
        'label': 'Gaz Naturel',
        'tickers': ['NG=F'],
        'class': 'commodity_future',
        'layer': 'fast',
        'correlated': ['CL=F', 'BZ=F'],
        'quant_weight': 0.9,
    },
    'EUR_USD': {
        'label': 'Euro/Dollar',
        'tickers': ['EURUSD=X'],
        'class': 'forex',
        'layer': 'fast',
        'correlated': ['DX-Y.NYB', '^TNX', 'GC=F'],
        'quant_weight': 0.9,
    },
    'EUR_JPY': {
        'label': 'Euro/Yen',
        'tickers': ['EURJPY=X'],
        'class': 'forex',
        'layer': 'fast',
        'correlated': ['EURUSD=X', '^N225', 'DX-Y.NYB'],
        'quant_weight': 0.8,
    },

    # ═══════════════════════════════════════════════════════════════════════
    # COUCHE MEDIUM — horizon semaines, reevaluation quotidienne
    # Indices mondiaux + actions strategiques — le coeur geopolitique
    # ═══════════════════════════════════════════════════════════════════════
    'SP500': {
        'label': 'S&P 500',
        'tickers': ['^GSPC'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['^DJI', '^IXIC', '^VIX'],
        'quant_weight': 1.0,
    },
    'NASDAQ': {
        'label': 'NASDAQ',
        'tickers': ['^IXIC'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['^GSPC', 'SOXX', 'NVDA'],
        'quant_weight': 1.0,
    },
    'DOW': {
        'label': 'Dow Jones',
        'tickers': ['^DJI'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['^GSPC', '^IXIC'],
        'quant_weight': 0.9,
    },
    'CAC40': {
        'label': 'CAC 40',
        'tickers': ['^FCHI'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['^GDAXI', '^FTSE', 'EURUSD=X'],
        'quant_weight': 1.0,
    },
    'DAX': {
        'label': 'DAX',
        'tickers': ['^GDAXI'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['^FCHI', '^FTSE', 'EURUSD=X'],
        'quant_weight': 1.0,
    },
    'FTSE': {
        'label': 'FTSE 100',
        'tickers': ['^FTSE'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['^FCHI', '^GDAXI', 'EURGBP=X'],
        'quant_weight': 0.9,
    },
    'NIKKEI': {
        'label': 'Nikkei 225',
        'tickers': ['^N225'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['^HSI', 'EURJPY=X', '^GSPC'],
        'quant_weight': 1.0,
    },
    'HSI': {
        'label': 'Hang Seng',
        'tickers': ['^HSI'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['^N225', 'sh000300', 'sh000001'],
        'quant_weight': 1.0,
    },
    'CSI300': {
        'label': 'CSI 300',
        'tickers': ['sh000300'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['sh000001', '^HSI', 'sz399006'],
        'quant_weight': 1.0,
        'source': 'akshare',
    },
    'SHANGHAI': {
        'label': 'Shanghai Composite',
        'tickers': ['sh000001'],
        'class': 'equity_index',
        'layer': 'medium',
        'correlated': ['sh000300', 'sz399001', '^HSI'],
        'quant_weight': 0.9,
        'source': 'akshare',
    },
    'SOXX': {
        'label': 'Semiconducteurs ETF',
        'tickers': ['SOXX'],
        'class': 'etf_sector',
        'layer': 'medium',
        'correlated': ['NVDA', 'TSM', '^IXIC'],
        'quant_weight': 0.9,
    },
    'NVDA': {
        'label': 'NVIDIA',
        'tickers': ['NVDA'],
        'class': 'strategic_stock',
        'layer': 'medium',
        'correlated': ['SOXX', 'TSM', '^IXIC'],
        'quant_weight': 0.8,
    },
    'TSM': {
        'label': 'TSMC',
        'tickers': ['TSM'],
        'class': 'strategic_stock',
        'layer': 'medium',
        'correlated': ['SOXX', 'NVDA', '^HSI'],
        'quant_weight': 0.9,
    },
    'DXY': {
        'label': 'Dollar Index',
        'tickers': ['DX-Y.NYB'],
        'class': 'forex_index',
        'layer': 'medium',
        'correlated': ['EURUSD=X', 'GC=F', '^TNX'],
        'quant_weight': 1.0,
    },

    # ═══════════════════════════════════════════════════════════════════════
    # COUCHE LENTE — horizon mois, reevaluation hebdomadaire
    # Matieres premieres agricoles, metaux industriels, ETF strategiques
    # ═══════════════════════════════════════════════════════════════════════
    'SILVER': {
        'label': 'Argent',
        'tickers': ['SI=F'],
        'class': 'commodity',
        'layer': 'slow',
        'correlated': ['GC=F', 'HG=F', 'DX-Y.NYB'],
        'quant_weight': 0.8,
    },
    'COPPER': {
        'label': 'Cuivre',
        'tickers': ['HG=F'],
        'class': 'commodity',
        'layer': 'slow',
        'correlated': ['SI=F', '^GSPC'],
        'quant_weight': 0.9,
    },
    'WHEAT': {
        'label': 'Ble',
        'tickers': ['ZW=F'],
        'class': 'commodity',
        'layer': 'slow',
        'correlated': ['ZC=F', 'ZS=F'],
        'quant_weight': 0.8,
    },
    'CORN': {
        'label': 'Mais',
        'tickers': ['ZC=F'],
        'class': 'commodity',
        'layer': 'slow',
        'correlated': ['ZW=F', 'ZS=F'],
        'quant_weight': 0.7,
    },
    'SOYBEAN': {
        'label': 'Soja',
        'tickers': ['ZS=F'],
        'class': 'commodity',
        'layer': 'slow',
        'correlated': ['ZW=F', 'ZC=F'],
        'quant_weight': 0.7,
    },
    'COCOA': {
        'label': 'Cacao',
        'tickers': ['CC=F'],
        'class': 'commodity',
        'layer': 'slow',
        'correlated': ['KC=F', 'SB=F'],
        'quant_weight': 0.7,
    },
    'COFFEE': {
        'label': 'Cafe Arabica',
        'tickers': ['KC=F'],
        'class': 'commodity',
        'layer': 'slow',
        'correlated': ['CC=F', 'SB=F'],
        'quant_weight': 0.7,
    },
    'URA': {
        'label': 'Uranium ETF',
        'tickers': ['URA'],
        'class': 'etf_strategic',
        'layer': 'slow',
        'correlated': ['GC=F'],
        'quant_weight': 0.8,
    },
    'LIT': {
        'label': 'Lithium ETF',
        'tickers': ['LIT'],
        'class': 'etf_strategic',
        'layer': 'slow',
        'correlated': ['REMX', 'BATT'],
        'quant_weight': 0.7,
    },
    'REMX': {
        'label': 'Terres Rares ETF',
        'tickers': ['REMX'],
        'class': 'etf_strategic',
        'layer': 'slow',
        'correlated': ['LIT', 'BATT'],
        'quant_weight': 0.7,
    },
}

# ── Seuils de declenchement par defaut ──────────────────────────────────────
# Utilises si l'actif n'a pas de couche (fallback)
TENSION_THRESHOLD = 42
TENSION_DELTA_THRESHOLD = 8
TENSION_CRITICAL = 70

# ── Mapping actif -> cles Redis yfinance ────────────────────────────────────
# Pour chaque actif, les cles Redis a tenter (dans l'ordre) pour obtenir le prix
# Les actifs AKShare (CSI300, SHANGHAI) n'ont pas de cle yfinance
YFINANCE_REDIS_KEYS = {
    # Couche rapide
    'BTC':     ['yfinance_any_BTC-USD'],
    'ETH':     ['yfinance_any_ETH-USD'],
    'SOL':     ['yfinance_any_SOL-USD'],
    'GOLD':    ['yfinance_commodity_GC=F', 'yfinance_any_GC=F'],
    'WTI':     ['yfinance_commodity_CL=F', 'yfinance_any_CL=F'],
    'BRENT':   ['yfinance_commodity_BZ=F', 'yfinance_any_BZ=F'],
    'NAT_GAS': ['yfinance_commodity_NG=F', 'yfinance_any_NG=F'],
    'EUR_USD': ['yfinance_index_EURUSD=X', 'yfinance_any_EURUSD=X'],
    'EUR_JPY': ['yfinance_index_EURJPY=X', 'yfinance_any_EURJPY=X'],
    # Couche medium
    'SP500':   ['yfinance_index_^GSPC', 'yfinance_any_^GSPC'],
    'NASDAQ':  ['yfinance_index_^IXIC', 'yfinance_any_^IXIC'],
    'DOW':     ['yfinance_index_^DJI', 'yfinance_any_^DJI'],
    'CAC40':   ['yfinance_index_^FCHI', 'yfinance_any_^FCHI'],
    'DAX':     ['yfinance_index_^GDAXI', 'yfinance_any_^GDAXI'],
    'FTSE':    ['yfinance_index_^FTSE', 'yfinance_any_^FTSE'],
    'NIKKEI':  ['yfinance_index_^N225', 'yfinance_any_^N225'],
    'HSI':     ['yfinance_index_^HSI', 'yfinance_any_^HSI'],
    # Correspondance AKShare → yFinance (market_service._YFINANCE_TO_AKSHARE) :
    # sh000001 est publie par le batch yFinance sous 000001.SS
    'SHANGHAI': ['yfinance_index_000001.SS', 'yfinance_any_000001.SS'],
    'SOXX':    ['yfinance_any_SOXX', 'yfinance_stock_SOXX'],
    'NVDA':    ['yfinance_stock_NVDA', 'yfinance_any_NVDA'],
    'TSM':     ['yfinance_stock_TSM', 'yfinance_any_TSM'],
    'DXY':     ['yfinance_any_DX-Y.NYB'],
    # Couche lente
    'SILVER':  ['yfinance_commodity_SI=F', 'yfinance_any_SI=F'],
    'COPPER':  ['yfinance_commodity_HG=F', 'yfinance_any_HG=F'],
    'WHEAT':   ['yfinance_commodity_ZW=F', 'yfinance_any_ZW=F'],
    'CORN':    ['yfinance_commodity_ZC=F', 'yfinance_any_ZC=F'],
    'SOYBEAN': ['yfinance_commodity_ZS=F', 'yfinance_any_ZS=F'],
    'COCOA':   ['yfinance_commodity_CC=F', 'yfinance_any_CC=F'],
    'COFFEE':  ['yfinance_commodity_KC=F', 'yfinance_any_KC=F'],
    'URA':     ['yfinance_commodity_URA', 'yfinance_any_URA'],
    'LIT':     ['yfinance_commodity_LIT', 'yfinance_any_LIT'],
    'REMX':    ['yfinance_commodity_REMX', 'yfinance_any_REMX'],
    'CSI300':  ['yfinance_index_000300.SS', 'yfinance_any_000300.SS'],
}

# ── Mapping actif -> symbole dans ta:summary ────────────────────────────────
# ta:summary stocke les donnees dans assets[symbol] (15 actifs seulement)
TA_SUMMARY_SYMBOLS = {
    'GOLD': 'GC=F',
    'SILVER': 'SI=F',
    'WTI': 'CL=F',
    'BRENT': 'BZ=F',
    'OIL_BRENT': 'BZ=F',
    'NAT_GAS': 'NG=F',
    'COPPER': 'HG=F',
    'WHEAT': 'ZW=F',
    'CORN': 'ZC=F',
    'SOYBEAN': 'ZS=F',
    'COCOA': 'CC=F',
    'COFFEE': 'KC=F',
    'SP500': '^GSPC',
    'NASDAQ': '^IXIC',
    'DOW': '^DJI',
    'CAC40': '^FCHI',
    'DAX': '^GDAXI',
    'FTSE': '^FTSE',
    'NIKKEI': '^N225',
    'HSI': '^HSI',
    'BTC': 'BTC-USD',
    'ETH': 'ETH-USD',
    'SOL': 'SOL-USD',
    'EUR_USD': 'EURUSD=X',
    'EUR_JPY': 'EURJPY=X',
    'DXY': 'DX-Y.NYB',
    'SOXX': 'SOXX',
    'NVDA': 'NVDA',
    'TSM': 'TSM',
    'URA': 'URA',
    'LIT': 'LIT',
    'REMX': 'REMX',
    'CSI300': 'sh000300',
    'SHANGHAI': 'sh000001',
}

# ── Poids des composantes dans le score de tension ───────────────────────────
TENSION_WEIGHTS = {
    'price_momentum': 0.15,     # variation prix recente (yfinance)
    'technical_score': 0.20,    # ta:summary score (triangle, fibonacci, S/R)
    'regime_stress': 0.15,      # market_regime composite
    'quant_signals': 0.20,      # carry + cascade + correlation + bonds
    'fear_greed': 0.10,         # FNG index
    'media_sentiment': 0.10,    # OMEGA media_sentiment + facteur_z
    'geopolitical': 0.10,       # OMEGA risk_level + flux gdelt
}

# ── Redis keys consommees par le SignalAggregator ───────────────────────────
REDIS_KEYS = {
    # Quant-Lab interpreteurs
    'carry_trade': 'economic:carry_trade:signals',
    'cascade_index': 'economic:cascade_index:signals',
    'bonds': 'economic:bonds:signals',
    'bond_equity_div': 'economic:bond_equity_divergence:signals',
    'correlations': 'economic:correlations:signals',
    'breadth': 'economic:breadth:signals',
    'concentration': 'economic:concentration:signals',
    'refuge_flow': 'economic:refuge_flow:signals',
    'market_regime': 'economic:market_regime:signals',
    'fear_greed': 'economic:fear_greed:latest',
    'technical': 'ta:summary',
    'real_cost': 'economic:icr:FR:signals',
    'logistics_stress': 'economic:logistics_stress:signals',
    'sector_rotation': 'economic:sector_rotation:score',
    # OMEGA
    'omega_latest': 'omega:latest',
    'omega_risk_level': 'omega:risk_level:last',
    'omega_resonance': 'omega:resonance:score',
    # Signaux faibles
    'facteur_z': 'investo:facteur_z',
    # CB-13 : investo:latest supprime (jamais ecrit, donnees dans heatmap/facteur_z)
    # Energie
    'energy_esi': 'energy:esi:all',
    # Flux Strategiques
    'flux_risk_global': 'omega:resonance:series:flux_risk_global',
    # Super-cycle / China
    'flux_hhi': 'flux:hhi:latest',
    'gdelt_strategic': 'gdelt:tone:strategic_access',
    # CB-10 : ais:tanker:anomalies supprime (feature jamais implementee)
    # Le squelette _check_ais_anomaly(), qui lisait cette cle sans ecrivain, est supprime (S3b)
    # ── Geopolitique enrichie (v2 2026-09-04) ──────────────────────────────
    'space_weather': 'sdr:space_weather:latest',
    'acled_summary': 'sec:acled:summary',
    'sanctions_summary': 'sec:sanctions:summary',
    'death_7d': 'sec:death:days7',
    'ocha_data': 'sec:ocha:data',
    # S3c : 'corruption_summary' (sec:corruption:summary) retire : decrit par nom de pays en francais, il n'etait jamais
    # lu ; la corruption vient de l'Investo-Meter (investo:countries, code ISO), lue a part par SignalAggregator.scan
    # Phase B — nouveaux signaux (Maslow, Politico, OSoME)
    'maslow_fr': 'maslow:fr:pyramid',
    'maslow_us': 'maslow:us:pyramid',
    'politico_net': 'politico:net_opinion:latest',
    'osome_dashboard': 'osome:dashboard:latest',
}

# ── Historiques Redis (couche Lente) ─────────────────────────────────────────
REDIS_HISTORY_KEYS = {
    'carry_history': 'economic:carry_trade:history',
    'cascade_history': 'economic:cascade_index:history',
    'bond_div_history': 'economic:bond_equity_divergence:history',
    'correlation_history': 'economic:correlations:history',
    'breadth_history': 'economic:breadth:history',
    'refuge_history': 'economic:refuge_flow:history',
    'regime_history': 'economic:market_regime:history',
    'logistics_history': 'economic:logistics_stress:history',
    'omega_node_history': 'omega:node_history',
    'lsi_transit': 'lsi:transit:history',
    'facteur_z_history': 'investo:facteur_z:history',
    'scan_history': 'tradebot:scan_history',
}

# ── Seuils d'acceleration temporelle ───────────────────────────────────────
# Utilises par le SignalAggregator pour detecter le delta du delta
ACCELERATION_CONFIG = {
    # Nombre minimum d'entrees historiques pour calculer une tendance
    'min_history_points': 3,
    # Fenetre courte (jours) pour la pente recente
    'short_window': 3,
    # Fenetre longue (jours) pour la pente de reference
    'long_window': 7,
    # Seuil d'acceleration : |slope_courte - slope_longue| > seuil = acceleration
    'acceleration_threshold': 5.0,
    # Seuil de coherence cross-asset : si >60% des actifs bougent dans le meme sens
    'cross_asset_coherence_pct': 0.60,
}

# ── Profils de risque ────────────────────────────────────────────────────────
RISK_PROFILES = {
    'conservative': {
        'label': 'Prudent',
        'min_confidence': 0.75,
        'max_simultaneous': 2,
        'prefer_highest_probability': True,
    },
    'moderate': {
        'label': 'Equilibre',
        'min_confidence': 0.60,
        'max_simultaneous': 3,
        'prefer_highest_probability': True,
    },
    'aggressive': {
        'label': 'Offensif',
        'min_confidence': 0.45,
        'max_simultaneous': 5,
        'prefer_highest_probability': False,
    },
}

# ── Detection Super-Cycle ────────────────────────────────────────────────────
# Pattern historique : flux massifs sur ressources strategiques rares
# Boyer (2002-2006) : Southern Copper +269%, First Quantum +331%
# 2026 : EDM Resources +660%, Mogot Metals +276% en 2 semaines
#
# Mecanisme : investisseurs cherchent l'ACCES a une ressource strategique,
# pas le rendement → acheteurs se multiplient, vendeurs se rarefient
# → compression des gains extraordinaire sur 6-12 mois
SUPER_CYCLE_DETECTION = {
    # Phase 1 : Detection d'entree en super-cycle
    'entry_criteria': {
        # Vitesse anormale de gains sur un actif
        'price_velocity_threshold': 100.0,   # +100% en 6 mois = signal fort
        'price_velocity_fast': 200.0,        # +200% en 12 mois = super-cycle confirme
        'price_velocity_window_days': 180,    # fenetre glissante 6 mois
        # Concentration sectorielle (HHI Herfindahl)
        'hhi_threshold': 0.25,               # HHI > 0.25 = marche concentre
        # Volume anormal
        'volume_spike_ratio': 3.0,           # volume > 3x moyenne 90j
        # Contango/backwardation (futures vs spot)
        'contango_threshold': 0.05,          # spread futures/spot > 5%
        'backwardation_threshold': -0.03,    # backwardation = penurie physique
    },
    # Phase 2 : Confirmation par signaux croisés
    'confirmation_signals': {
        'comtrade_volume_spike': True,        # hausse imports matieres > 20%
        # CB-10 : ais_tanker_anomaly retire (feature pas implementee, readd quand AIS anomaly detection sera cable)
        'gdelt_narrative_shift': True,        # narratif "strategic access" GDELT
        'fred_credit_expansion': True,        # credit en expansion (Boyer)
        'rare_earth_restriction': True,       # restrictions export terres rares
    },
    # Actifs candidats au super-cycle
    'eligible_assets': [
        'COPPER', 'URA', 'LIT', 'REMX', 'GOLD', 'SILVER',
        'WHEAT', 'COFFEE', 'COCOA', 'WTI', 'BRENT', 'NAT_GAS',
    ],
    # Seuils de confiance
    'min_signals_for_alert': 3,               # minimum 3 signaux convergents
    'min_signals_for_conviction': 5,          # 5+ = conviction forte
}

# ── Indicateurs precurseurs Boyer/Lamfalussy ────────────────────────────────
# Pattern invariant des bulles (400 ans d'historique) :
# Innovation → Anticipations → Credit → Explosion prix → Mimetisme →
# Fragilite → Krach → Intervention publique → Nouveau cycle
# Mesurés et publiés par Flask/modules/economic/precursors.py (clé economic:precursors), sans entrée moteur (décision de
# l'auteur du 20/12/2026). Avant le lot 8, ce tableau n'était lu par aucun code ; il citait une série FRED « CAPE »
# inexistante (le CAPE est publié par R. Shiller) et le TED, arrêté en 2022. Les seuils sont des repères publiés.
PRECURSOR_INDICATORS = {
    # Lamfalussy 2005 (a predit 2008) :
    'valuation_excess': {
        'pe_ratio_sp500': {'threshold': 25, 'source': 'yfinance', 'ticker': 'SPY'},
        'shiller_cape': {'threshold': 30, 'source': 'shiller', 'file': 'ie_data.xls'},
    },
    'external_imbalance': {
        'us_current_account': {'source': 'fred', 'series': 'NETFI'},
        'us_trade_balance': {'source': 'fred', 'series': 'BOPGSTB'},
    },
    'credit_cycle': {
        'credit_to_gdp': {'source': 'bis', 'series': 'WS_TC Q.US.P.A.M.770.A', 'danger_above': 180},
        'bank_credit_growth': {'source': 'fred', 'series': 'TOTBKCR'},
    },
    'risk_appetite': {
        'vix': {'threshold_below': 15, 'source': 'fred', 'series': 'VIXCLS'},
        'cp_tbill_spread': {'source': 'fred', 'series': 'DCPF3M - DTB3'},     # successeur du TED (credit_spread.py)
        'credit_spread_hy': {'source': 'fred', 'series': 'BAMLH0A0HYM2'},
    },
}

# ── Séries historiques pour backtest 20 ans (2005-2025) ─────────────────────
# Source → serie → description, disponibilite
HISTORICAL_BACKTEST_SERIES = {
    'fred': {
        # Taux et spreads (predicateurs de crise, disponibles 20+ ans)
        'DFF': 'Federal Funds Rate',
        'T10Y2Y': 'Spread 10Y-2Y (inversion = recession)',
        'T10Y3M': 'Spread 10Y-3M',
        'TEDRATE': 'TED Spread (stress interbancaire ; arrêté le 21/01/2022)',
        'DCPF3M': 'Papier commercial financier 3 mois (successeur du TED avec DTB3)',
        'DTB3': 'Bon du Trésor 3 mois',
        'BAMLH0A0HYM2': 'Spread High Yield (appetit pour le risque)',
        'BAMLC0A0CM': 'Spread Corporate Investment Grade',
        'DGS10': 'Taux 10 ans US',
        'DGS2': 'Taux 2 ans US',
        # Credit et masse monetaire
        'TOTBKCR': 'Credit bancaire total',
        'M2SL': 'Masse monetaire M2',
        'WALCL': 'Bilan Fed (QE tracker)',
        # Emploi et activite
        'UNRATE': 'Taux chomage US',
        'ICSA': 'Inscriptions chomage hebdo',
        'INDPRO': 'Production industrielle',
        'PAYEMS': 'Emplois non-agricoles (NFP)',
        # Inflation
        'CPIAUCSL': 'CPI (inflation US)',
        'PCEPI': 'PCE (inflation preferee Fed)',
        'T5YIE': 'Breakeven inflation 5Y',
        'T10YIE': 'Breakeven inflation 10Y',
        # Immobilier (precurseur 2008)
        'CSUSHPISA': 'Case-Shiller Home Price Index',
        'HOUST': 'Housing Starts',
        'MORTGAGE30US': 'Taux hypothecaire 30 ans',
        # Dollar
        'DTWEXBGS': 'Trade Weighted Dollar Index',
        # Petrole et energie
        'DCOILWTICO': 'WTI spot price',
        'DCOILBRENTEU': 'Brent spot price',
        'DHHNGSP': 'Henry Hub Natural Gas',
        # Or
        'GOLDAMGBD228NLBM': 'Gold London PM Fix',
        # Balance commerciale
        'BOPGSTB': 'Balance commerciale US',
        'NETFI': 'Net Financial Investment',
    },
    'yfinance': {
        # Indices majeurs (20 ans)
        '^GSPC': 'S&P 500',
        '^IXIC': 'NASDAQ',
        '^DJI': 'Dow Jones',
        '^FCHI': 'CAC 40',
        '^GDAXI': 'DAX',
        '^FTSE': 'FTSE 100',
        '^N225': 'Nikkei 225',
        '^HSI': 'Hang Seng',
        '^VIX': 'VIX (volatilite implicite)',
        # Commodites futures
        'GC=F': 'Gold Futures',
        'SI=F': 'Silver Futures',
        'CL=F': 'WTI Crude Futures',
        'BZ=F': 'Brent Crude Futures',
        'HG=F': 'Copper Futures',
        'NG=F': 'Natural Gas Futures',
        'ZW=F': 'Wheat',
        'ZC=F': 'Corn',
        'ZS=F': 'Soybeans',
        'KC=F': 'Coffee Arabica',
        'CC=F': 'Cocoa',
        # ETF strategiques
        'URA': 'Uranium ETF',
        'LIT': 'Lithium ETF',
        'REMX': 'Rare Earths ETF',
        'SOXX': 'Semiconductors ETF',
        # Dollar
        'DX-Y.NYB': 'Dollar Index',
        # Forex
        'EURUSD=X': 'EUR/USD',
        'EURJPY=X': 'EUR/JPY',
        # Tresors US (ETF proxies, historique 20 ans)
        'TLT': 'US 20+ Year Treasury ETF',
        'SHY': 'US 1-3 Year Treasury ETF',
    },
    'imf_ifs': {
        # Series decennales, crises souveraines
        'NGDP_R': 'PIB reel (multi-pays)',
        'BCA_BP6_USD': 'Balance courante',
        'GGXWDG_NGDP': 'Dette publique % PIB',
        'PCPIPCH': 'Inflation CPI annuelle',
    },
    'comtrade': {
        # Flux commerciaux (1996+), super-cycle tracker
        'rare_earths': {'hs_code': '2846', 'partners': ['CN', 'US', 'EU']},
        'crude_oil': {'hs_code': '2709', 'partners': ['CN', 'US', 'SA', 'RU']},
        'copper_ores': {'hs_code': '2603', 'partners': ['CN', 'CL', 'PE', 'AU']},
        'lithium': {'hs_code': '283691', 'partners': ['CN', 'AU', 'CL', 'AR']},
        'semiconductors': {'hs_code': '8542', 'partners': ['CN', 'US', 'TW', 'KR']},
    },
    'bis': {
        # Credit (2000+), precurseur crises
        'credit_gdp_gap': 'Credit-to-GDP gap (alerte > 10pp)',
        'total_credit': 'Credit total secteur prive',
        'cross_border_claims': 'Creances transfrontieres bancaires',
    },
}

# ── Types de crises (Boyer, taxonomie 6 types) ─────────────────────────────
# Utilisé par le backtest pour classifier les périodes historiques
CRISIS_TAXONOMY = {
    'change': {
        'label': 'Crise de change',
        'precursors': ['current_account_deficit', 'reserve_depletion', 'carry_unwinding'],
        'examples': ['Asie 1997', 'Mexique 1994', 'Livre Sterling 1992'],
    },
    'banking': {
        'label': 'Crise bancaire',
        'precursors': ['credit_growth_excessive', 'asset_price_bubble', 'leverage_ratio'],
        'examples': ['2008 Subprimes', '2011 EU Sovereign', 'S&L 1989'],
    },
    'sovereign_debt': {
        'label': 'Crise de dette souveraine',
        'precursors': ['debt_gdp_ratio', 'spread_widening', 'rating_downgrade'],
        'examples': ['Grece 2010', 'Argentine 2001', 'PIIGS 2011-2012'],
    },
    'capital_flight': {
        'label': 'Fuite des capitaux',
        'precursors': ['portfolio_outflows', 'reserve_drawdown', 'currency_depreciation'],
        'examples': ['Russie 1998', 'Turquie 2018', 'Argentine 2018'],
    },
    'real_estate': {
        'label': 'Crise immobiliere',
        'precursors': ['housing_price_acceleration', 'mortgage_credit_growth', 'construction_overinvestment'],
        'examples': ['US 2007-2008', 'Espagne 2008', 'Japon 1991'],
    },
    'sectoral': {
        'label': 'Crise sectorielle',
        'precursors': ['pe_ratio_extreme', 'concentration_excessive', 'revenue_disconnect'],
        'examples': ['Dot-com 2000', 'Telecom 2001', 'Crypto 2022'],
    },
}

# ── Cycles economiques historiques (Juglar/Kondratieff) ─────────────────────
ECONOMIC_CYCLES = {
    'juglar': {
        'label': 'Cycle Juglar (credit)',
        'period_years': (8, 10),
        'phases': ['expansion', 'crise', 'liquidation'],
        'key_variable': 'credit_growth',
    },
    'kondratieff': {
        'label': 'Cycle Kondratieff (innovation)',
        'period_years': (40, 60),
        'phases': ['printemps', 'ete', 'automne', 'hiver'],
        'key_variable': 'tech_paradigm_shift',
    },
    'kitchin': {
        'label': 'Cycle Kitchin (stocks)',
        'period_years': (3, 5),
        'phases': ['accumulation', 'liquidation'],
        'key_variable': 'inventory_cycle',
    },
}

# ── Mode fantome ─────────────────────────────────────────────────────────────
import os as _os
GHOST_MODE = _os.environ.get('TRADEBOT_GHOST_MODE', 'true').lower() in ('true', '1', 'yes')


def _env_float(name, default, lo=None, hi=None):
    try:
        value = float(_os.environ.get(name, default))
    except (TypeError, ValueError):
        value = float(default)
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


# ── Capital initial (source unique) ──────────────────────────────────────────
# TRADEBOT_CAPITAL fixe le capital d'un carnet a sa creation ; chaque carnet memorise ensuite le sien
# (tradebot_portfolio.initial_capital), si bien qu'un changement de la variable ne fausse pas les rendements d'un carnet
# existant. Les carnets crees avant le 15/10/2026 ont ete ouverts avec LEGACY_CAPITAL.
LEGACY_CAPITAL = 100_000.0
INITIAL_CAPITAL = _env_float('TRADEBOT_CAPITAL', LEGACY_CAPITAL, 1_000.0)


# ── Modele de couts (audit du 2026-10-14, D-1 ; arbitrage : sans effet de levier) ──
# Voir costs.py. Les trades portent la version du modele (colonne cost_model).


COST_MODEL = {
    'version': 'c1',
    'fees_bps': _env_float('TRADEBOT_FEES_BPS', 5.0, 0.0),
    'slippage_bps': _env_float('TRADEBOT_SLIPPAGE_BPS', 10.0, 0.0),
    'borrow_bps_day': _env_float('TRADEBOT_BORROW_BPS_DAY', 2.0, 0.0),
    # Garantie d'une vente a decouvert, en part de sa valeur : 1,0 = aucun effet de levier
    'short_collateral': _env_float('TRADEBOT_SHORT_COLLATERAL', 1.0, 0.1, 1.0),
}

# ── Budget LLM journalier (source unique, importe par quota_governor) ────────
# gemini-3.5-flash-lite = 500 RPD, TB ~114/j + OMEGA ~20 + trad ~30 = ~170
LLM_DAILY_BUDGET = 200

# ── Arbitrage du 2026-10-01 (page « Audit du Trade-Bot ») ───────────────────
# Version du moteur inscrite sur chaque decision et chaque trade. Les lignes
# anterieures sont etiquetees LEGACY_ENGINE_VERSION par la migration.
# v1.2 (PR 3) : le sens des decisions vient des directions OMEGA (omega_directions),
# plus du climat de marche (« calme → achat »).
# v1.3 (2026-10-14) : taille de position par la regle du v2 (0,5 % du capital risque
# jusqu'au stop, module par la confiance) ; resultats nets de couts (costs.py).
ENGINE_VERSION = 'v1.3'
LEGACY_ENGINE_VERSION = 'v1.0'

# Le LLM arbitre les seuls conflits : au-dela de cette part, alerte au tableau de bord
LLM_TARGET_SHARE_PCT = 25.0

# Cadence : une decision seulement sur changement significatif propre a l'actif,
# et au plus MAX_DECISIONS_PER_ASSET_PER_DAY par actif et par jour UTC.
MAX_DECISIONS_PER_ASSET_PER_DAY = 4
TRIGGER_CONFIG = {
    # Ecart a la moyenne propre de l'actif, en ecarts-types, pour declencher
    'z_trigger': 2.0,
    # Depuis la derniere decision, la tension doit avoir bouge d'au moins
    # novelty_sigma ecarts-types pour justifier une nouvelle decision
    'novelty_sigma': 1.0,
    # Plancher de l'ecart-type (points de tension) : evite qu'un actif tres
    # stable declenche sur un bruit de 0,3 point
    'sigma_floor': 1.5,
    # Moyenne et variance exponentielles : demi-vie en scans (96 x 30 min = 2 jours)
    'ewma_half_life_scans': 96,
    # Scans necessaires avant de juger un ecart (12 h) : pendant ce temps,
    # seul le seuil critique absolu declenche
    'warmup_scans': 24,
    # Part minimale des poids de tension renseignee pour declencher
    'min_coverage': 0.4,
}

# ── Moteur v2 (PR 2) ─────────────────────────────────────────────────────────
# Moteur qui pilote le portefeuille publie : 'v1' pendant la periode fantome
# (le v2 tourne a cote sur le carnet 'v2', sans effet sur le portefeuille),
# 'v2' apres la bascule. Reversible : il suffit de changer la variable.
TRADEBOT_ENGINE = _os.environ.get('TRADEBOT_ENGINE', 'v1').strip().lower()
if TRADEBOT_ENGINE not in ('v1', 'v2'):
    TRADEBOT_ENGINE = 'v1'
# Appels LLM distants reserves a l'arbitrage du carnet fantome (le v1 garde le reste
# du budget journalier). Au-dela, le petit modele local sert de dernier recours.
V2_SHADOW_LLM_DAILY = 40
# Criteres de bascule, fixes a l'avance et portant sur le fonctionnement (le gain
# ou la perte sur quelques jours releve du bruit et n'est pas un critere)
V2_SWITCH_CRITERIA = {
    'shadow_trading_days': 10,
    'max_llm_share_pct': LLM_TARGET_SHARE_PCT,
    'min_priced_pct': 95.0,
    'min_decisions': 30,
    'require_both_directions': True,
}

# Prix : le cache yFinance vit 1 h ; au-dela, on garde le dernier prix connu
# (marches fermes, nuit, week-end) jusqu'a cet age.
LAST_PRICE_MAX_AGE_S = 4 * 86400

# ── Mapping dynamique class → secteurs Facteur Z ─────────────────────────────
# Permet d'associer n'importe quel actif a ses secteurs FZ pertinents
# via sa 'class' dans ASSETS (pas de hardcode par ticker).
# Un actif inconnu (ticker arbitraire) recevra tous les secteurs en fallback.
ASSET_CLASS_TO_FZ_SECTORS = {
    'crypto':           ['semi', 'energy'],         # mining = GPU + elec
    'commodity_future': {                            # specifique par sous-categorie
        '_default':     ['energy', 'metals'],
        'GC=F':         ['metals'],
        'SI=F':         ['metals'],
        'HG=F':         ['metals'],
        'CL=F':         ['energy'],
        'BZ=F':         ['energy'],
        'NG=F':         ['energy'],
        'ZW=F':         ['agri'],
        'ZC=F':         ['agri'],
        'ZS=F':         ['agri'],
        'KC=F':         ['agri'],
        'CC=F':         ['agri'],
    },
    'forex':            ['energy', 'metals', 'agri'],  # macro-sensible
    'equity':           ['semi', 'defense', 'health'],
    'etf':              ['rare', 'semi', 'metals', 'energy'],
    'etf_strategic':    ['rare', 'semi', 'metals'],
    'index':            ['semi', 'energy', 'metals'],
}

# Producteurs/raffineurs strategiques a surveiller par secteur FZ
# Cotations yFinance pour enrichir le dossier Trade-Bot
STRATEGIC_PRODUCERS = {
    'rare':   ['MP', 'LYSDY', 'ILU.AX'],      # Iluka Resources : ILU.AX chez Yahoo (ILUKA.AX n'existe pas)
    'semi':   ['TSM', 'ASML', 'NVDA', 'INTC', 'AMAT'],
    'metals': ['FCX', 'BHP', 'RIO', 'VALE', 'GLEN.L'],
    'energy': ['XOM', 'CVX', 'SHEL', 'TTE', 'BP', 'CEG', 'NEE', 'CCJ', 'NXE', 'AI.PA', 'LIN', 'ENGI.PA'],
    'agri':   ['ADM', 'BG', 'CTVA', 'DE'],
    'defense':['LMT', 'RTX', 'NOC', 'BA', 'GD'],
    'health': ['JNJ', 'PFE', 'UNH', 'ABBV'],
}

# ── Mots-cles RSS par actif pour scoring geopolitique ──────────────────────
# Utilises pour requeter la base articles (PostgreSQL) et calculer un
# sentiment RSS specifique a chaque actif. Maximum 5 mots-cles par actif.
# Recherche mot a mot (utils.keyword_matcher) ; les mots courants ambigus ont
# ete retires : « or » (conjonction), « mais » (≠ maïs), « ble » sans accent,
# « City » seul, « puces », « batterie ».
ASSET_RSS_KEYWORDS = {
    # Couche rapide
    'BTC':     ['bitcoin', 'BTC', 'cryptocurrency', 'cryptomonnaie'],
    'ETH':     ['ethereum', 'ether', 'ETH'],
    'SOL':     ['solana', 'SOL'],
    'GOLD':    ['gold', "l'or", 'l’or', 'valeur refuge', 'bullion'],
    'WTI':     ['WTI', 'crude oil', 'petrole', 'pétrole', 'OPEC'],
    'BRENT':   ['brent', 'crude oil', 'petrole', 'pétrole', 'OPEC'],
    'NAT_GAS': ['natural gas', 'gaz naturel', 'LNG', 'GNL'],
    'EUR_USD': ['euro dollar', 'EUR/USD', 'BCE', 'ECB', 'Fed'],
    'EUR_JPY': ['euro yen', 'BOJ', 'banque du Japon'],
    # Couche medium
    'SP500':   ['S&P 500', 'Wall Street', 'bourse americaine', 'bourse américaine'],
    'NASDAQ':  ['NASDAQ', 'tech stocks', 'valeurs technologiques'],
    'DOW':     ['Dow Jones', 'industrielles americaines'],
    'CAC40':   ['CAC 40', 'bourse de Paris', 'Euronext'],
    'DAX':     ['DAX', 'bourse de Francfort', 'economie allemande', 'économie allemande'],
    'FTSE':    ['FTSE', 'bourse de Londres', 'City of London'],
    'NIKKEI':  ['Nikkei', 'bourse de Tokyo', 'economie japonaise', 'économie japonaise'],
    'HSI':     ['Hang Seng', 'bourse de Hong Kong'],
    'CSI300':  ['CSI 300', 'bourse chinoise', 'bourse de Shanghai'],
    'SHANGHAI':['Shanghai composite', 'bourse de Shanghai', 'bourse chinoise'],
    'SOXX':    ['semiconductor', 'semiconductors', 'semi-conducteur', 'semi-conducteurs'],
    'NVDA':    ['NVIDIA', 'GPU', 'AI chip', 'puces IA'],
    'TSM':     ['TSMC', 'Taiwan semiconductor', 'foundry'],
    'DXY':     ['dollar index', 'greenback', 'dollar fort'],
    # Couche lente
    'SILVER':  ['silver', 'argent metal', 'argent métal'],
    'COPPER':  ['copper', 'cuivre'],
    'WHEAT':   ['wheat', 'blé', 'cereales', 'céréales'],
    'CORN':    ['corn', 'maïs', 'ethanol', 'éthanol'],
    'SOYBEAN': ['soybean', 'soybeans', 'soja', 'oleagineux', 'oléagineux'],
    'COCOA':   ['cocoa', 'cacao'],
    'COFFEE':  ['coffee', 'café', 'arabica', 'robusta'],
    'URA':     ['uranium', 'nucleaire', 'nucléaire', 'nuclear'],
    'LIT':     ['lithium', 'EV battery'],
    'REMX':    ['rare earth', 'rare earths', 'terres rares', 'neodyme', 'néodyme'],
}

# ── Zones geopolitiques d'exposition par actif ─────────────────────────────
# Pays dont les conflits/sanctions impactent directement l'actif.
# Utilise pour filtrer les evenements ACLED et sanctions par pertinence.
GEO_EXPOSURE_ZONES = {
    # Energie
    'WTI':     ['US', 'SA', 'RU', 'IR', 'IQ', 'VE'],
    'BRENT':   ['GB', 'NO', 'SA', 'RU', 'IR', 'LY', 'NG'],
    'NAT_GAS': ['US', 'RU', 'QA', 'NO', 'AU', 'DZ'],
    'URA':     ['KZ', 'AU', 'CA', 'NE', 'RU', 'UZ'],
    # Metaux / Matieres premieres
    'GOLD':    ['AU', 'ZA', 'RU', 'CN', 'US'],
    'SILVER':  ['MX', 'PE', 'CN', 'AU', 'RU'],
    'COPPER':  ['CL', 'PE', 'CD', 'CN', 'AU'],
    'WHEAT':   ['UA', 'RU', 'US', 'FR', 'AU', 'IN'],
    'CORN':    ['US', 'BR', 'AR', 'UA', 'CN'],
    'SOYBEAN': ['US', 'BR', 'AR', 'CN'],
    'COCOA':   ['CI', 'GH', 'CM', 'NG', 'ID'],
    'COFFEE':  ['BR', 'VN', 'CO', 'ET', 'HN'],
    'LIT':     ['AU', 'CL', 'AR', 'CN', 'CD'],
    'REMX':    ['CN', 'AU', 'MM', 'CD', 'US'],
    # Indices — expo macro
    'SP500':   ['US'],
    'NASDAQ':  ['US', 'TW', 'CN'],
    'CAC40':   ['FR', 'EU'],
    'DAX':     ['DE', 'EU', 'RU'],
    'FTSE':    ['GB'],
    'NIKKEI':  ['JP', 'CN'],
    'HSI':     ['HK', 'CN'],
    'CSI300':  ['CN'],
    'SHANGHAI':['CN'],
    # Tech strategique
    'SOXX':    ['TW', 'KR', 'US', 'CN', 'NL'],
    'NVDA':    ['US', 'TW', 'CN'],
    'TSM':     ['TW', 'CN', 'US', 'JP'],
    # Crypto — global, pas de zone specifique
    'BTC':     [],
    'ETH':     [],
    'SOL':     [],
    # Forex — paires de devises
    'EUR_USD': ['EU', 'US'],
    'EUR_JPY': ['EU', 'JP'],
    'DXY':     ['US'],
}


# ── Fonctions dynamiques — registre comme source de verite ──────────────────
# TRACKED_ASSETS, YFINANCE_REDIS_KEYS, TA_SUMMARY_SYMBOLS restent definis
# ci-dessus comme seed/fallback. Le runtime utilise get_tracked_assets() etc.

import logging as _logging
import time as _time

_logger = _logging.getLogger(__name__)

# Cache memoire (evite de lire Redis a chaque scan de 30s)
_registry_cache = {'data': None, 'ts': 0, 'ttl': 300}  # 5 min


def _load_registry():
    """Charge le registre dynamique Redis avec cache memoire 5 min."""
    now = _time.time()
    if _registry_cache['data'] is not None and (now - _registry_cache['ts']) < _registry_cache['ttl']:
        return _registry_cache['data']

    try:
        from Flask.modules.economic.services.ticker_registry import get_active_tickers
        registry = get_active_tickers(max_age_days=90)
        if registry:
            _registry_cache['data'] = registry
            _registry_cache['ts'] = now
            return registry
    except Exception as e:
        _logger.debug("[TRADEBOT] Registre indisponible: %s", e)

    return None


def _build_ticker_to_asset_id():
    """Mapping inverse : ticker yFinance -> asset_id stable (depuis TRACKED_ASSETS).
    Ex: '^IXIC' -> 'NASDAQ', 'BTC-USD' -> 'BTC', 'EURJPY=X' -> 'EUR_JPY'."""
    mapping = {}
    for asset_id, cfg in TRACKED_ASSETS.items():
        for t in cfg.get('tickers', []):
            mapping[t] = asset_id
            # Le registre met les symboles en majuscules : 'sh000001' y devient 'SH000001' (audit du 10/10/2026 : SHANGHAI
            # et CSI300 n'etaient plus scannes, remplaces par deux tickers sans cours)
            mapping.setdefault(t.upper(), asset_id)
    return mapping


_TICKER_TO_ASSET_ID = _build_ticker_to_asset_id()


def get_tracked_assets() -> dict:
    """Construit un dict TRACKED_ASSETS-compatible depuis le registre dynamique.
    Cle = asset_id stable (NASDAQ, BTC, EUR_JPY...) quand connu, ticker sinon.
    Fallback sur TRACKED_ASSETS statique si registre vide."""
    registry = _load_registry()
    if not registry:
        return dict(TRACKED_ASSETS)

    # Sources du Trade-Bot : ses strategies de decouverte, son socle, le super-administrateur (inscriptions et recherches
    # validees). Une recherche de l'Investo-Meter en quarantaine ou non validee n'y entre jamais (F-1, 15/10/2026)
    from Flask.modules.economic.services.ticker_registry import BOT_SOURCES as TRADEBOT_SOURCES

    result = {}
    for entry in registry:
        ticker = entry['ticker']
        source = entry.get('source', '')
        layer = entry.get('inertia_layer', 'medium')
        asset_class = entry.get('asset_class', 'stock')
        sector = entry.get('sector', 'other')

        if source not in TRADEBOT_SOURCES:
            continue

        # Exclure les tickers non classifies
        if not layer and not sector:
            continue

        # Normaliser la cle : utiliser l'asset_id stable si connu
        asset_id = _TICKER_TO_ASSET_ID.get(ticker, ticker)

        # Ticker en erreur (amorcage impossible, symbole inconnu de Yahoo, sans cours depuis plusieurs jours) : jamais
        # evalue, sauf s'il designe un actif du tableau statique, qui a ses propres cles de prix (SH000001 -> SHANGHAI)
        if entry.get('status') == 'error' and asset_id not in TRACKED_ASSETS:
            continue

        # Si l'asset_id est deja present (doublon), garder la config existante
        if asset_id in result:
            continue

        # Enrichir avec les donnees statiques si disponibles
        static_cfg = TRACKED_ASSETS.get(asset_id, {})

        result[asset_id] = {
            'label': entry.get('name', static_cfg.get('label', ticker)),
            'tickers': static_cfg.get('tickers', [ticker]),
            'class': static_cfg.get('class', asset_class),
            'layer': static_cfg.get('layer', layer or 'medium'),
            'correlated': static_cfg.get('correlated', []),
            'quant_weight': static_cfg.get('quant_weight', 1.0),
            'sector': sector,
            # Exposition classee avant F-2 sans verification (['US'] par defaut, ['DE'] d'origine inconnue) : ecartee
            # tant que la tache de classification ne l'a pas revue (addendum 63, regle 8 ; les deux moteurs et OMEGA)
            'country_expo': [] if entry.get('expo_status') == 'unverified' else entry.get('country_expo', []),
        }

    if not result:
        return dict(TRACKED_ASSETS)

    _logger.debug("[TRADEBOT] %d actifs charges depuis le registre dynamique", len(result))
    return result


# ── Mapping pays → tickers investissables (reverse de GEO_EXPOSURE_ZONES) ──
# Utilise par ticker_discovery pour suggerer des producteurs quand un pays
# est en crise (ACLED), sanctionne, ou signale par OMEGA.
COUNTRY_PRODUCERS = {
    # Russie : aucune cotation de la Bourse de Moscou chez Yahoo depuis 2022 (GAZP.ME, ROSN.ME restaient sans cours) ;
    # l'exposition russe passe par les matieres premieres (Brent, gaz, ble)
    'RU': [],
    'SA': ['2222.SR'],
    'AU': ['BHP', 'RIO', 'FMG.AX'],
    'CL': ['SQM', 'SCCO'],
    'BR': ['VALE', 'PBR'],
    'ZA': ['ANG.JO', 'IMP.JO'],
    'KZ': ['CCJ'],
    'TW': ['TSM'],
    'NO': ['EQNR'],
    'PE': ['BVN'],
    'MX': ['MAG'],
    'AR': ['YPF'],
    'CA': ['CCJ', 'NTR', 'CNQ'],
    'US': ['XOM', 'CVX', 'NVDA', 'LMT'],
    'CN': ['BABA', 'JD'],
    'JP': ['7203.T'],
    'DE': ['SIE.DE', 'BAS.DE'],
    'FR': ['TTE', 'AI.PA'],
    'GB': ['SHEL', 'BP'],
    'IN': ['RELIANCE.NS'],
    'ID': ['TLKM.JK'],
}

# ── Mapping matiere premiere → secteur STRATEGIC_PRODUCERS ───────────────
# Utilise par ticker_discovery pour lier HHI concentration a des producteurs.
MATERIAL_TO_SECTOR = {
    'NEODYMIUM': 'rare', 'DYSPROSIUM': 'rare', 'GALLIUM': 'rare',
    'GERMANIUM': 'rare', 'LITHIUM': 'rare', 'TERBIUM': 'rare',
    'COPPER': 'metals', 'COBALT': 'metals', 'NICKEL': 'metals',
    'ZINC': 'metals', 'TIN': 'metals', 'MANGANESE': 'metals',
    'GRAPHITE': 'metals', 'TITANIUM': 'metals',
    'SILICON': 'semi', 'SILICON_WAFER': 'semi',
    'URANIUM': 'energy', 'OIL': 'energy', 'GAS': 'energy',
    'WHEAT': 'agri', 'CORN': 'agri', 'SOYBEAN': 'agri',
    'COCOA': 'agri', 'COFFEE': 'agri', 'RICE': 'agri',
    'PHOSPHATE': 'agri',
}


def get_yfinance_redis_keys() -> dict:
    """Construit YFINANCE_REDIS_KEYS depuis le registre + map statique.

    Le registre dynamique cle par ticker (CL=F), la map statique par
    asset_id (WTI). On fusionne les deux pour que resolve_asset_id()
    et le ticker brut trouvent tous les deux leurs cles.
    """
    tracked = get_tracked_assets()
    if tracked is TRACKED_ASSETS:
        return dict(YFINANCE_REDIS_KEYS)  # fallback statique

    # Demarrer avec la map statique (asset_id -> cles completes)
    result = dict(YFINANCE_REDIS_KEYS)
    # Ajouter les tickers du registre dynamique
    for asset_id in tracked:
        if asset_id not in result:
            result[asset_id] = [f'yfinance_any_{asset_id}']
    return result


def get_ta_summary_symbols() -> dict:
    """{asset_id: symbole de ta:summary} : le ticker yFinance declare de l'actif (premier ticker, codes AKShare convertis),
    celui sous lequel l'archive des prix et l'analyse technique le rangent. Avant (constat du 31/10/2026), le registre
    donnait l'identifiant lui-meme : GOLD, SP500 ou CAC40 ne trouvaient jamais leur analyse (GC=F, ^GSPC, ^FCHI)."""
    from .market_hours import yf_symbol
    out = {}
    for asset_id, cfg in get_tracked_assets().items():
        tickers = (cfg or {}).get('tickers') or []
        out[asset_id] = yf_symbol(tickers[0]) if tickers else TA_SUMMARY_SYMBOLS.get(asset_id, asset_id)
    return out


def yf_cache_key(identifier: str) -> str:
    """Reproduit cache_manager._get_cache_key('yfinance', identifier).

    Les donnees yfinance sont stockees en Redis sous la cle hashee
    yfinance_{md5('yfinance:' + identifier)}.
    Source unique — signal_aggregator et decision_framework importent d'ici.
    """
    import hashlib
    return f"yfinance_{hashlib.md5(f'yfinance:{identifier}'.encode(), usedforsecurity=False).hexdigest()}"


def resolve_asset_id(identifier: str) -> str:
    """Resout un identifiant vers l'asset ID canonique de TRACKED_ASSETS.

    Le registre dynamique cle par ticker ('BTC-USD', 'CL=F') alors que les
    maps statiques (GEO_EXPOSURE_ZONES, ASSET_RSS_KEYWORDS) sont clees par
    asset ID ('BTC', 'WTI'). Cette fonction mappe les deux espaces :
      - 'BTC'     -> 'BTC'    (deja un asset ID)
      - 'BTC-USD' -> 'BTC'    (ticker -> asset ID via TRACKED_ASSETS['tickers'])
    Retourne l'identifiant inchange si introuvable (ticker decouvert).
    """
    if identifier in TRACKED_ASSETS:
        return identifier
    return ASSET_ALIASES.get(identifier, identifier)


def _build_asset_aliases() -> dict:
    """Alias -> identifiant canonique : tickers yFinance des actifs suivis
    (BZ=F -> BRENT, ^IXIC -> NASDAQ...) et anciens noms internes."""
    aliases = {'OIL_BRENT': 'BRENT'}
    for aid, cfg in TRACKED_ASSETS.items():
        for t in cfg.get('tickers', []):
            if t != aid:
                aliases[t] = aid
                aliases.setdefault(t.upper(), aid)       # symboles du registre en majuscules (SH000001)
    return aliases


# Un meme sous-jacent sous deux noms contournait « une position par actif » et
# dispersait les statistiques (BRENT et BZ=F, WTI et CL=F, GOLD et GC=F...).
ASSET_ALIASES = _build_asset_aliases()


# ── Instruments observés, jamais négociés (décision de l'auteur du 05/12/2026, addendum 142) ─────────────────────────────
# Les rendements obligataires et les indices de volatilité de l'univers déclaré de l'archive (familles « rates » et
# « volatility » de Flask/modules/archive/prices.py) restent des entrées : tension, facteurs, appréciations d'OMEGA. Mais
# aucun moteur ne les négocie et aucune mesure ne les range parmi les actions. Un rendement n'est pas un prix : sa
# variation en pourcentage n'est le rendement d'aucun placement (le v1 a vendu ^TNX le 10/11, perte inscrite sur le taux
# lui-même). Le VIX au comptant ne s'achète pas : ses contrats à terme ne le suivent pas un pour un. Le classificateur
# range tout symbole en ^ dans « equity_index » ; cette classe n'est pas changée, elle sert de clé à leurs calculs
# d'entrée (composantes de la tension, tables du v2).
OBSERVED_ONLY_FAMILIES = ('rates', 'volatility')


def observed_only_family(asset_id=None, cfg=None):
    """'rates' ou 'volatility' si l'actif (son identifiant ou l'un de ses tickers) est un rendement ou un indice de
    volatilité de l'univers déclaré de l'archive ; None sinon. Sans cfg, les tickers du tableau statique."""
    from Flask.modules.archive.prices import BY_SYMBOL
    from .market_hours import yf_symbol
    if cfg is None and asset_id:
        cfg = TRACKED_ASSETS.get(asset_id)
    for symbol in [asset_id, *((cfg or {}).get('tickers') or [])]:
        asset = BY_SYMBOL.get(yf_symbol(symbol)) if symbol else None
        if asset is not None and asset.family in OBSERVED_ONLY_FAMILIES:
            return asset.family
    return None


def tradable(asset_id, cfg=None) -> bool:
    """Un moteur peut-il décider d'un pari ou ouvrir une position sur cet actif ? Non pour un rendement ou un indice de
    volatilité (observed_only_family)."""
    return observed_only_family(asset_id, cfg) is None
