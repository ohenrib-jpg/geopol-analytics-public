"""
InvestoMeterService — Agregation des API existantes pour le dashboard investissement geopolitique.

Utilise : YFinanceConnector, CryptoService, SecurityAnalyticsDashboard,
          RemoteLLMService, FREDConnector, alertes RSS/GDELT, themes RSS.
"""

import json
import logging
import math
import re
import time
import uuid
import requests

from Flask.modules.investo_meter.wikidata_iso2 import WIKIDATA_ISO2 as _WIKIDATA_ISO2
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from . import press
from Flask.modules.economic.services.ticker_classifier import COUNTRY_NAME_TO_ISO

logger = logging.getLogger(__name__)

# --- Configuration statique ---

COUNTRIES = [
    {'code': 'FR', 'label': 'France', 'flag': 'FR', 'lat': 46.6, 'lon': 2.2},
    {'code': 'DE', 'label': 'Allemagne', 'flag': 'DE', 'lat': 51.2, 'lon': 10.4},
    {'code': 'US', 'label': 'États-Unis', 'flag': 'US', 'lat': 37.1, 'lon': -95.7},
    {'code': 'CN', 'label': 'Chine', 'flag': 'CN', 'lat': 35.9, 'lon': 104.2},
    {'code': 'RU', 'label': 'Russie', 'flag': 'RU', 'lat': 61.5, 'lon': 105.3},
    {'code': 'SA', 'label': 'Arabie saoudite', 'flag': 'SA', 'lat': 23.9, 'lon': 45.1},
    {'code': 'BR', 'label': 'Brésil', 'flag': 'BR', 'lat': -14.2, 'lon': -51.9},
    {'code': 'AU', 'label': 'Australie', 'flag': 'AU', 'lat': -25.3, 'lon': 133.8},
    {'code': 'CD', 'label': 'RD Congo', 'flag': 'CD', 'lat': -4.0, 'lon': 21.8},
    {'code': 'TW', 'label': 'Taïwan', 'flag': 'TW', 'lat': 23.7, 'lon': 120.9},
    {'code': 'GB', 'label': 'Royaume-Uni', 'flag': 'GB', 'lat': 55.4, 'lon': -3.4},
    {'code': 'JP', 'label': 'Japon', 'flag': 'JP', 'lat': 36.2, 'lon': 138.3},
    {'code': 'KR', 'label': 'Corée du Sud', 'flag': 'KR', 'lat': 35.9, 'lon': 127.8},
    {'code': 'IN', 'label': 'Inde', 'flag': 'IN', 'lat': 20.6, 'lon': 79.0},
    {'code': 'CA', 'label': 'Canada', 'flag': 'CA', 'lat': 56.1, 'lon': -106.3},
    {'code': 'CH', 'label': 'Suisse', 'flag': 'CH', 'lat': 46.8, 'lon': 8.2},
    {'code': 'SG', 'label': 'Singapour', 'flag': 'SG', 'lat': 1.4, 'lon': 103.8},
    {'code': 'HK', 'label': 'Hong Kong', 'flag': 'HK', 'lat': 22.4, 'lon': 114.1},
    {'code': 'NL', 'label': 'Pays-Bas', 'flag': 'NL', 'lat': 52.1, 'lon': 5.3},
    {'code': 'SE', 'label': 'Suède', 'flag': 'SE', 'lat': 60.1, 'lon': 18.6},
    {'code': 'NO', 'label': 'Norvège', 'flag': 'NO', 'lat': 60.5, 'lon': 8.5},
    {'code': 'DK', 'label': 'Danemark', 'flag': 'DK', 'lat': 56.3, 'lon': 9.5},
    {'code': 'IE', 'label': 'Irlande', 'flag': 'IE', 'lat': 53.1, 'lon': -7.7},
    {'code': 'ES', 'label': 'Espagne', 'flag': 'ES', 'lat': 40.5, 'lon': -3.7},
    {'code': 'IT', 'label': 'Italie', 'flag': 'IT', 'lat': 41.9, 'lon': 12.6},
    {'code': 'IL', 'label': 'Israël', 'flag': 'IL', 'lat': 31.0, 'lon': 34.9},
    {'code': 'AE', 'label': 'Émirats arabes unis', 'flag': 'AE', 'lat': 23.4, 'lon': 53.8},
    {'code': 'QA', 'label': 'Qatar', 'flag': 'QA', 'lat': 25.4, 'lon': 51.2},
    {'code': 'MX', 'label': 'Mexique', 'flag': 'MX', 'lat': 23.6, 'lon': -102.6},
    {'code': 'AR', 'label': 'Argentine', 'flag': 'AR', 'lat': -38.4, 'lon': -63.6},
    {'code': 'CL', 'label': 'Chili', 'flag': 'CL', 'lat': -35.7, 'lon': -71.5},
    {'code': 'ZA', 'label': 'Afrique du Sud', 'flag': 'ZA', 'lat': -30.6, 'lon': 22.9},
    {'code': 'NG', 'label': 'Nigeria', 'flag': 'NG', 'lat': 9.1, 'lon': 8.7},
    {'code': 'IR', 'label': 'Iran', 'flag': 'IR', 'lat': 32.4, 'lon': 53.7},
    {'code': 'PL', 'label': 'Pologne', 'flag': 'PL', 'lat': 51.9, 'lon': 19.1},
    {'code': 'GR', 'label': 'Grèce', 'flag': 'GR', 'lat': 39.1, 'lon': 21.8},
    {'code': 'FI', 'label': 'Finlande', 'flag': 'FI', 'lat': 61.9, 'lon': 25.7},
    {'code': 'BE', 'label': 'Belgique', 'flag': 'BE', 'lat': 50.5, 'lon': 4.5},
    {'code': 'AT', 'label': 'Autriche', 'flag': 'AT', 'lat': 47.5, 'lon': 14.6},
    {'code': 'PT', 'label': 'Portugal', 'flag': 'PT', 'lat': 39.4, 'lon': -8.2},
    {'code': 'ID', 'label': 'Indonésie', 'flag': 'ID', 'lat': -0.8, 'lon': 113.9},
    {'code': 'TH', 'label': 'Thaïlande', 'flag': 'TH', 'lat': 15.9, 'lon': 101.0},
    {'code': 'VN', 'label': 'Vietnam', 'flag': 'VN', 'lat': 14.1, 'lon': 108.3},
    {'code': 'PH', 'label': 'Philippines', 'flag': 'PH', 'lat': 12.9, 'lon': 121.8},
    {'code': 'MY', 'label': 'Malaisie', 'flag': 'MY', 'lat': 4.2, 'lon': 101.9},
    {'code': 'CO', 'label': 'Colombie', 'flag': 'CO', 'lat': 4.6, 'lon': -74.3},
    {'code': 'KW', 'label': 'Koweït', 'flag': 'KW', 'lat': 29.3, 'lon': 47.5},
    {'code': 'LU', 'label': 'Luxembourg', 'flag': 'LU', 'lat': 49.8, 'lon': 6.1},
    {'code': 'NZ', 'label': 'Nouvelle-Zélande', 'flag': 'NZ', 'lat': -40.9, 'lon': 174.9},
    # Zones d'exposition du Trade-Bot (GEO_EXPOSURE_ZONES), deja dans HEATMAP_BASE :
    # affichees et dotees d'un risque live depuis le 10 octobre 2026
    {'code': 'UA', 'label': 'Ukraine', 'flag': 'UA', 'lat': 48.4, 'lon': 31.2},
    {'code': 'IQ', 'label': 'Irak', 'flag': 'IQ', 'lat': 33.2, 'lon': 43.7},
    {'code': 'VE', 'label': 'Venezuela', 'flag': 'VE', 'lat': 6.4, 'lon': -66.6},
    {'code': 'LY', 'label': 'Libye', 'flag': 'LY', 'lat': 26.3, 'lon': 17.2},
    {'code': 'DZ', 'label': 'Algérie', 'flag': 'DZ', 'lat': 28.0, 'lon': 1.7},
    {'code': 'KZ', 'label': 'Kazakhstan', 'flag': 'KZ', 'lat': 48.0, 'lon': 66.9},
    {'code': 'UZ', 'label': 'Ouzbékistan', 'flag': 'UZ', 'lat': 41.4, 'lon': 64.6},
    {'code': 'MM', 'label': 'Birmanie', 'flag': 'MM', 'lat': 21.9, 'lon': 96.0},
    {'code': 'NE', 'label': 'Niger', 'flag': 'NE', 'lat': 17.6, 'lon': 8.1},
    {'code': 'CI', 'label': "Côte d'Ivoire", 'flag': 'CI', 'lat': 7.5, 'lon': -5.5},
    {'code': 'GH', 'label': 'Ghana', 'flag': 'GH', 'lat': 7.9, 'lon': -1.0},
    {'code': 'PE', 'label': 'Pérou', 'flag': 'PE', 'lat': -9.2, 'lon': -75.0},
    {'code': 'KY', 'label': 'Îles Caïmans', 'flag': 'KY', 'lat': 19.5, 'lon': -80.6},
    {'code': 'BM', 'label': 'Bermudes', 'flag': 'BM', 'lat': 32.3, 'lon': -64.8},
]

SECTORS = [
    {'id': 'energy',  'label': 'Énergie',             'short': 'ENRG', 'color': '#ffb84c'},
    {'id': 'metals',  'label': 'Métaux industriels',   'short': 'METL', 'color': '#8ec8e8'},
    {'id': 'rare',    'label': 'Terres rares',         'short': 'RARE', 'color': '#bda4ff'},
    {'id': 'semi',    'label': 'Semi-conducteurs',     'short': 'SEMI', 'color': '#44ccff'},
    {'id': 'agri',    'label': 'Agriculture',          'short': 'AGRI', 'color': '#64f0c8'},
    {'id': 'defense', 'label': 'Défense & Aéro',       'short': 'DEFN', 'color': '#ff5f63'},
    {'id': 'health',  'label': 'Santé & Pharma',       'short': 'HLTH', 'color': '#2dd4bf'},
    # Secteurs non-matieres : graphe de dependance DYNAMIQUE (Wikidata corporate)
    # heatmap=False car la heatmap mesure la dependance aux matieres premieres
    {'id': 'finance',     'label': 'Finance',          'short': 'FIN',  'color': '#f59e0b', 'heatmap': False},
    {'id': 'real_estate', 'label': 'Immobilier',       'short': 'RE',   'color': '#c084fc', 'heatmap': False},
    {'id': 'telecom',     'label': 'Télécom & Média',  'short': 'TEL',  'color': '#60a5fa', 'heatmap': False},
    {'id': 'consumer',    'label': 'Consommation',     'short': 'CONS', 'color': '#fb7185', 'heatmap': False},
    {'id': 'industrial',  'label': 'Industrie',        'short': 'INDU', 'color': '#94a3b8', 'heatmap': False},
    {'id': 'tech',        'label': 'Tech & Logiciel',  'short': 'TECH', 'color': '#818cf8', 'heatmap': False},
]

# Tickers a surveiller avec metadata statique
ASSETS_CONFIG = [
    {'ticker': 'BZ=F',  'name': 'Brent Crude',     'cls': 'commodity', 'ccy': 'USD/bbl',    'sector': 'energy',  'expo': ['RU', 'SA', 'US']},
    {'ticker': 'NG=F',  'name': 'Natural Gas',      'cls': 'commodity', 'ccy': 'USD/MMBtu',  'sector': 'energy',  'expo': ['RU', 'US', 'AU']},
    {'ticker': 'URA',   'name': 'Uranium ETF',      'cls': 'etf',      'ccy': 'USD',         'sector': 'energy',  'expo': ['AU', 'CD', 'RU']},
    {'ticker': 'HG=F',  'name': 'Copper',           'cls': 'commodity', 'ccy': 'USD/lb',     'sector': 'metals',  'expo': ['CN', 'CD', 'BR']},
    {'ticker': 'AA',    'name': 'Alcoa (Aluminium)', 'cls': 'stock',    'ccy': 'USD',         'sector': 'metals',  'expo': ['CN', 'RU', 'AU']},
    {'ticker': 'REMX',  'name': 'Rare Earth ETF',   'cls': 'etf',      'ccy': 'USD',         'sector': 'rare',    'expo': ['CN', 'AU', 'BR']},
    {'ticker': 'SOXX',  'name': 'Semiconductor ETF', 'cls': 'etf',     'ccy': 'USD',         'sector': 'semi',    'expo': ['TW', 'US', 'CN']},
    {'ticker': 'ITA',   'name': 'Defense & Aero ETF', 'cls': 'etf',    'ccy': 'USD',         'sector': 'defense', 'expo': ['US', 'FR', 'DE']},
    {'ticker': 'ZW=F',  'name': 'Wheat',            'cls': 'commodity', 'ccy': 'USX/bu',     'sector': 'agri',    'expo': ['RU', 'US', 'FR']},
    {'ticker': 'ZC=F',  'name': 'Corn',             'cls': 'commodity', 'ccy': 'USX/bu',     'sector': 'agri',    'expo': ['US', 'BR', 'CN']},
    {'ticker': 'GC=F',  'name': 'Gold',             'cls': 'commodity', 'ccy': 'USD/oz',     'sector': 'metals',  'expo': ['AU', 'RU', 'CN']},
    {'ticker': 'SI=F',  'name': 'Silver',           'cls': 'commodity', 'ccy': 'USD/oz',     'sector': 'metals',  'expo': ['AU', 'CN', 'BR']},
    {'ticker': 'LMT',   'name': 'Lockheed Martin',  'cls': 'stock',    'ccy': 'USD',         'sector': 'defense', 'expo': ['US']},
    {'ticker': 'XLV',   'name': 'Health Care ETF',  'cls': 'etf',      'ccy': 'USD',         'sector': 'health',  'expo': ['US', 'DE', 'CN']},
    {'ticker': 'PFE',   'name': 'Pfizer',           'cls': 'stock',    'ccy': 'USD',         'sector': 'health',  'expo': ['US', 'DE']},
    {'ticker': 'JNJ',   'name': 'Johnson & Johnson', 'cls': 'stock',   'ccy': 'USD',         'sector': 'health',  'expo': ['US', 'DE', 'CN']},
    {'ticker': 'BTC-USD', 'name': 'Bitcoin',          'cls': 'crypto',  'ccy': 'USD',         'sector': 'crypto',  'expo': []},
    {'ticker': 'ETH-USD', 'name': 'Ethereum',         'cls': 'crypto',  'ccy': 'USD',         'sector': 'crypto',  'expo': []},
    # Secteurs non-matieres (ETFs representatifs)
    {'ticker': 'XLF',   'name': 'Financial Select ETF', 'cls': 'etf',  'ccy': 'USD',         'sector': 'finance',     'expo': ['US', 'GB']},
    {'ticker': 'VNQ',   'name': 'Real Estate ETF',      'cls': 'etf',  'ccy': 'USD',         'sector': 'real_estate', 'expo': ['US']},
    {'ticker': 'XLC',   'name': 'Communication Svc ETF','cls': 'etf',  'ccy': 'USD',         'sector': 'telecom',     'expo': ['US', 'CN']},
    {'ticker': 'XLP',   'name': 'Consumer Staples ETF', 'cls': 'etf',  'ccy': 'USD',         'sector': 'consumer',    'expo': ['US', 'DE']},
    {'ticker': 'XLI',   'name': 'Industrials ETF',      'cls': 'etf',  'ccy': 'USD',         'sector': 'industrial',  'expo': ['US', 'DE', 'CN']},
    {'ticker': 'XLK',   'name': 'Technology Select ETF', 'cls': 'etf', 'ccy': 'USD',         'sector': 'tech',        'expo': ['US', 'TW', 'CN']},
]

CRYPTO_IDS = ['bitcoin', 'ethereum']

# Données macro de base par pays (enrichies live via FRED/World Bank quand disponible)
COUNTRY_MACRO = {
    'FR': {'gdp_b': 2780, 'debt_pct': 112, 'rating': 'AA', 'pop_m': 68,
            'gdp_sectors': {'industry': 17, 'services': 70, 'agri': 2, 'construction': 5, 'energy': 3, 'other': 3},
            'key_exports': ['aeronautics', 'pharma', 'wine', 'luxury']},
    'DE': {'gdp_b': 4070, 'debt_pct': 64, 'rating': 'AAA', 'pop_m': 84,
            'gdp_sectors': {'industry': 26, 'services': 62, 'agri': 1, 'construction': 6, 'energy': 2, 'other': 3},
            'key_exports': ['auto', 'machinery', 'chemicals', 'electronics']},
    'US': {'gdp_b': 25500, 'debt_pct': 124, 'rating': 'AA+', 'pop_m': 335,
            'gdp_sectors': {'industry': 18, 'services': 67, 'agri': 1, 'construction': 4, 'energy': 5, 'other': 5},
            'key_exports': ['tech', 'oil', 'aerospace', 'pharma']},
    'CN': {'gdp_b': 17700, 'debt_pct': 77, 'rating': 'A+', 'pop_m': 1410,
            'gdp_sectors': {'industry': 39, 'services': 45, 'agri': 7, 'construction': 5, 'energy': 2, 'other': 2},
            'key_exports': ['electronics', 'machinery', 'textiles', 'rare_earth']},
    'RU': {'gdp_b': 1860, 'debt_pct': 17, 'rating': 'NR', 'pop_m': 144,
            'gdp_sectors': {'industry': 32, 'services': 46, 'agri': 4, 'construction': 5, 'energy': 10, 'other': 3},
            'key_exports': ['oil', 'gas', 'metals', 'wheat']},
    'SA': {'gdp_b': 1110, 'debt_pct': 26, 'rating': 'A', 'pop_m': 36,
            'gdp_sectors': {'industry': 40, 'services': 46, 'agri': 3, 'construction': 5, 'energy': 3, 'other': 3},
            'key_exports': ['oil', 'petrochemicals', 'plastics']},
    'BR': {'gdp_b': 2130, 'debt_pct': 75, 'rating': 'BB', 'pop_m': 215,
            'gdp_sectors': {'industry': 20, 'services': 58, 'agri': 7, 'construction': 4, 'energy': 3, 'other': 8},
            'key_exports': ['soy', 'iron_ore', 'oil', 'meat']},
    'AU': {'gdp_b': 1690, 'debt_pct': 52, 'rating': 'AAA', 'pop_m': 26,
            'gdp_sectors': {'industry': 24, 'services': 62, 'agri': 3, 'construction': 7, 'energy': 2, 'other': 2},
            'key_exports': ['iron_ore', 'coal', 'gas', 'lithium']},
    'CD': {'gdp_b': 65, 'debt_pct': 22, 'rating': 'CCC+', 'pop_m': 105,
            'gdp_sectors': {'industry': 43, 'services': 32, 'agri': 20, 'construction': 2, 'energy': 1, 'other': 2},
            'key_exports': ['cobalt', 'copper', 'diamonds', 'gold']},
    'TW': {'gdp_b': 790, 'debt_pct': 28, 'rating': 'AA', 'pop_m': 24,
            'gdp_sectors': {'industry': 36, 'services': 56, 'agri': 2, 'construction': 3, 'energy': 1, 'other': 2},
            'key_exports': ['semiconductors', 'electronics', 'machinery', 'plastics']},
}

# Description textuelle secteur
SECTOR_DESCRIPTIONS = {
    'energy':      'Energie fossile et nucleaire — petrole, gaz naturel, uranium',
    'metals':      'Metaux industriels — cuivre, aluminium, or, argent, acier',
    'rare':        'Terres rares et metaux critiques — lithium, cobalt, neodyme',
    'semi':        'Semi-conducteurs et composants electroniques avances',
    'agri':        'Matieres premieres agricoles — cereales, oleagineux',
    'defense':     'Industrie de defense et aerospatiale',
    'health':      'Sante, pharmacie, biotechnologies et dispositifs medicaux',
    'finance':     'Services financiers — banques, assurances, gestion d\'actifs, marches de capitaux',
    'telecom':     'Telecommunications, medias et services internet',
    'consumer':    'Biens de consommation cycliques — automobile, luxe, distribution',
    'industrial':  'Industrie et transports — logistique, aerien, BTP, machinerie',
    'real_estate': 'Immobilier — REITs, promotion, gestion immobiliere',
    'tech':        'Logiciel, cloud, services informatiques, cybersecurite et materiel grand public',
}

# Mapping secteur → pays exposition (heatmap statique de base, enrichie live)
HEATMAP_BASE = {
    # finance: sanctions, controle capitaux, risque souverain, instabilite monetaire
    # telecom: regulation, censure, espionnage, infrastructure critique
    # consumer: tarifs douaniers, logistique, pouvoir d'achat, instabilite sociale
    # industrial: chaines logistiques, infrastructure, reglementations, protectionnisme
    # real_estate: bulles, controle etranger, taux, instabilite juridique
    'FR': {'energy': 38, 'metals': 22, 'rare': 12, 'semi': 28, 'agri': 64, 'defense': 71, 'health': 62, 'finance': 32, 'telecom': 28, 'consumer': 25, 'industrial': 30, 'real_estate': 35},
    'DE': {'energy': 52, 'metals': 41, 'rare': 18, 'semi': 44, 'agri': 38, 'defense': 58, 'health': 58, 'finance': 35, 'telecom': 25, 'consumer': 28, 'industrial': 38, 'real_estate': 30},
    'US': {'energy': 28, 'metals': 30, 'rare': 22, 'semi': 60, 'agri': 45, 'defense': 82, 'health': 85, 'finance': 42, 'telecom': 35, 'consumer': 22, 'industrial': 28, 'real_estate': 38},
    'CN': {'energy': 65, 'metals': 78, 'rare': 95, 'semi': 72, 'agri': 52, 'defense': 48, 'health': 68, 'finance': 82, 'telecom': 88, 'consumer': 55, 'industrial': 62, 'real_estate': 78},
    'RU': {'energy': 88, 'metals': 62, 'rare': 35, 'semi': 15, 'agri': 72, 'defense': 70, 'health': 22, 'finance': 92, 'telecom': 75, 'consumer': 65, 'industrial': 58, 'real_estate': 72},
    'SA': {'energy': 92, 'metals': 18, 'rare': 5,  'semi': 8,  'agri': 28, 'defense': 55, 'health': 15, 'finance': 68, 'telecom': 52, 'consumer': 35, 'industrial': 42, 'real_estate': 55},
    'BR': {'energy': 48, 'metals': 55, 'rare': 42, 'semi': 12, 'agri': 85, 'defense': 25, 'health': 35, 'finance': 52, 'telecom': 38, 'consumer': 42, 'industrial': 45, 'real_estate': 48},
    'AU': {'energy': 58, 'metals': 72, 'rare': 68, 'semi': 10, 'agri': 60, 'defense': 22, 'health': 45, 'finance': 28, 'telecom': 22, 'consumer': 20, 'industrial': 25, 'real_estate': 42},
    'CD': {'energy': 15, 'metals': 82, 'rare': 78, 'semi': 5,  'agri': 35, 'defense': 8,  'health': 5,  'finance': 72, 'telecom': 42, 'consumer': 55, 'industrial': 38, 'real_estate': 35},
    'TW': {'energy': 22, 'metals': 18, 'rare': 15, 'semi': 95, 'agri': 12, 'defense': 62, 'health': 42, 'finance': 58, 'telecom': 45, 'consumer': 32, 'industrial': 35, 'real_estate': 42},
    # Pays presents dans GEO_EXPOSURE_ZONES (tradebot/config) — ajout 2026-09-20
    'UA': {'energy': 18, 'metals': 35, 'rare': 12, 'semi': 8,  'agri': 82, 'defense': 45, 'health': 15, 'finance': 85, 'telecom': 62, 'consumer': 72, 'industrial': 55, 'real_estate': 68},
    'NO': {'energy': 78, 'metals': 22, 'rare': 8,  'semi': 5,  'agri': 18, 'defense': 32, 'health': 35, 'finance': 18, 'telecom': 15, 'consumer': 15, 'industrial': 22, 'real_estate': 25},
    'IR': {'energy': 85, 'metals': 28, 'rare': 8,  'semi': 5,  'agri': 22, 'defense': 55, 'health': 12, 'finance': 95, 'telecom': 85, 'consumer': 72, 'industrial': 58, 'real_estate': 65},
    'IQ': {'energy': 88, 'metals': 12, 'rare': 5,  'semi': 2,  'agri': 15, 'defense': 38, 'health': 8,  'finance': 82, 'telecom': 65, 'consumer': 68, 'industrial': 52, 'real_estate': 55},
    'VE': {'energy': 82, 'metals': 18, 'rare': 5,  'semi': 2,  'agri': 18, 'defense': 15, 'health': 8,  'finance': 92, 'telecom': 72, 'consumer': 78, 'industrial': 62, 'real_estate': 72},
    'KZ': {'energy': 72, 'metals': 48, 'rare': 35, 'semi': 5,  'agri': 35, 'defense': 15, 'health': 8,  'finance': 55, 'telecom': 48, 'consumer': 42, 'industrial': 38, 'real_estate': 42},
    'NG': {'energy': 78, 'metals': 15, 'rare': 5,  'semi': 2,  'agri': 28, 'defense': 12, 'health': 8,  'finance': 72, 'telecom': 55, 'consumer': 58, 'industrial': 42, 'real_estate': 48},
    'LY': {'energy': 82, 'metals': 8,  'rare': 2,  'semi': 2,  'agri': 8,  'defense': 22, 'health': 5,  'finance': 88, 'telecom': 72, 'consumer': 68, 'industrial': 45, 'real_estate': 55},
    'DZ': {'energy': 75, 'metals': 12, 'rare': 5,  'semi': 2,  'agri': 15, 'defense': 18, 'health': 8,  'finance': 65, 'telecom': 55, 'consumer': 52, 'industrial': 42, 'real_estate': 48},
    'QA': {'energy': 88, 'metals': 8,  'rare': 2,  'semi': 5,  'agri': 8,  'defense': 22, 'health': 12, 'finance': 38, 'telecom': 28, 'consumer': 22, 'industrial': 25, 'real_estate': 45},
    'KR': {'energy': 32, 'metals': 28, 'rare': 18, 'semi': 85, 'agri': 15, 'defense': 55, 'health': 52, 'finance': 42, 'telecom': 35, 'consumer': 28, 'industrial': 35, 'real_estate': 38},
    'JP': {'energy': 35, 'metals': 25, 'rare': 22, 'semi': 68, 'agri': 18, 'defense': 48, 'health': 72, 'finance': 32, 'telecom': 25, 'consumer': 22, 'industrial': 28, 'real_estate': 42},
    'NL': {'energy': 42, 'metals': 18, 'rare': 12, 'semi': 78, 'agri': 45, 'defense': 32, 'health': 55, 'finance': 28, 'telecom': 22, 'consumer': 20, 'industrial': 25, 'real_estate': 32},
    'GB': {'energy': 45, 'metals': 22, 'rare': 8,  'semi': 25, 'agri': 32, 'defense': 72, 'health': 68, 'finance': 38, 'telecom': 32, 'consumer': 25, 'industrial': 28, 'real_estate': 42},
    'HK': {'energy': 15, 'metals': 12, 'rare': 8,  'semi': 55, 'agri': 8,  'defense': 18, 'health': 35, 'finance': 72, 'telecom': 62, 'consumer': 38, 'industrial': 28, 'real_estate': 65},
    'ZA': {'energy': 38, 'metals': 68, 'rare': 52, 'semi': 8,  'agri': 42, 'defense': 22, 'health': 18, 'finance': 55, 'telecom': 42, 'consumer': 48, 'industrial': 38, 'real_estate': 42},
    'CL': {'energy': 18, 'metals': 82, 'rare': 35, 'semi': 5,  'agri': 25, 'defense': 8,  'health': 12, 'finance': 35, 'telecom': 25, 'consumer': 28, 'industrial': 22, 'real_estate': 28},
    'PE': {'energy': 15, 'metals': 75, 'rare': 22, 'semi': 2,  'agri': 28, 'defense': 8,  'health': 10, 'finance': 48, 'telecom': 35, 'consumer': 42, 'industrial': 32, 'real_estate': 35},
    'MX': {'energy': 52, 'metals': 58, 'rare': 8,  'semi': 12, 'agri': 45, 'defense': 15, 'health': 22, 'finance': 48, 'telecom': 42, 'consumer': 38, 'industrial': 35, 'real_estate': 42},
    'AR': {'energy': 35, 'metals': 38, 'rare': 28, 'semi': 5,  'agri': 78, 'defense': 12, 'health': 15, 'finance': 82, 'telecom': 55, 'consumer': 68, 'industrial': 52, 'real_estate': 62},
    'IN': {'energy': 55, 'metals': 42, 'rare': 18, 'semi': 35, 'agri': 72, 'defense': 48, 'health': 58, 'finance': 48, 'telecom': 42, 'consumer': 38, 'industrial': 42, 'real_estate': 45},
    'CI': {'energy': 8,  'metals': 12, 'rare': 2,  'semi': 2,  'agri': 85, 'defense': 5,  'health': 5,  'finance': 62, 'telecom': 45, 'consumer': 55, 'industrial': 35, 'real_estate': 38},
    'GH': {'energy': 12, 'metals': 22, 'rare': 5,  'semi': 2,  'agri': 78, 'defense': 5,  'health': 5,  'finance': 58, 'telecom': 42, 'consumer': 52, 'industrial': 32, 'real_estate': 35},
    'VN': {'energy': 18, 'metals': 15, 'rare': 12, 'semi': 22, 'agri': 72, 'defense': 8,  'health': 12, 'finance': 52, 'telecom': 55, 'consumer': 35, 'industrial': 38, 'real_estate': 42},
    'CO': {'energy': 42, 'metals': 22, 'rare': 5,  'semi': 5,  'agri': 68, 'defense': 15, 'health': 12, 'finance': 52, 'telecom': 38, 'consumer': 42, 'industrial': 35, 'real_estate': 38},
    'MM': {'energy': 12, 'metals': 18, 'rare': 45, 'semi': 2,  'agri': 38, 'defense': 8,  'health': 5,  'finance': 85, 'telecom': 72, 'consumer': 65, 'industrial': 42, 'real_estate': 52},
    'UZ': {'energy': 42, 'metals': 28, 'rare': 18, 'semi': 2,  'agri': 32, 'defense': 8,  'health': 5,  'finance': 55, 'telecom': 48, 'consumer': 42, 'industrial': 35, 'real_estate': 38},
    'NE': {'energy': 8,  'metals': 12, 'rare': 5,  'semi': 2,  'agri': 35, 'defense': 5,  'health': 2,  'finance': 62, 'telecom': 42, 'consumer': 52, 'industrial': 28, 'real_estate': 32},
    'CA': {'energy': 65, 'metals': 52, 'rare': 18, 'semi': 12, 'agri': 48, 'defense': 38, 'health': 52, 'finance': 25, 'telecom': 20, 'consumer': 18, 'industrial': 22, 'real_estate': 35},
    'EU': {'energy': 45, 'metals': 32, 'rare': 15, 'semi': 38, 'agri': 48, 'defense': 62, 'health': 58, 'finance': 35, 'telecom': 30, 'consumer': 25, 'industrial': 32, 'real_estate': 38},
    # Pays affiches (COUNTRIES) restes sans ligne : toutes leurs cases valaient 0
    # (ajout 2026-10-09). Memes echelle et criteres que ci-dessus ; le test
    # test_heatmap_coverage exige desormais une ligne complete par pays affiche.
    # Suisse : negoce des metaux et affinage de l'or, pharmacie, avoirs russes, droits US
    'CH': {'energy': 25, 'metals': 45, 'rare': 10, 'semi': 18, 'agri': 25, 'defense': 28, 'health': 78, 'finance': 40, 'telecom': 15, 'consumer': 35, 'industrial': 28, 'real_estate': 32},
    # Singapour : raffinage et soutage sur Malacca, fonderies sous controle a l'export, cables, dependance alimentaire
    'SG': {'energy': 40, 'metals': 22, 'rare': 12, 'semi': 55, 'agri': 35, 'defense': 22, 'health': 35, 'finance': 45, 'telecom': 32, 'consumer': 25, 'industrial': 40, 'real_estate': 45},
    # Suede : fer (LKAB), gisement de terres rares de Kiruna, Saab et adhesion a l'OTAN, Ericsson
    'SE': {'energy': 25, 'metals': 45, 'rare': 25, 'semi': 12, 'agri': 18, 'defense': 58, 'health': 45, 'finance': 25, 'telecom': 32, 'consumer': 22, 'industrial': 32, 'real_estate': 40},
    # Danemark : Groenland (terres rares, Arctique), Novo Nordisk, Maersk (mer Rouge), Baltique
    'DK': {'energy': 38, 'metals': 12, 'rare': 35, 'semi': 5,  'agri': 42, 'defense': 45, 'health': 72, 'finance': 20, 'telecom': 18, 'consumer': 22, 'industrial': 38, 'real_estate': 30},
    # Irlande : pharmacie exportee vers les US, fab Intel, sieges europeens du numerique, neutralite
    'IE': {'energy': 40, 'metals': 15, 'rare': 5,  'semi': 45, 'agri': 45, 'defense': 10, 'health': 70, 'finance': 35, 'telecom': 38, 'consumer': 20, 'industrial': 22, 'real_estate': 45},
    # Espagne : gaz algerien, agriculture exportatrice, banques exposees a l'Amerique latine et a la Turquie
    'ES': {'energy': 42, 'metals': 22, 'rare': 8,  'semi': 10, 'agri': 62, 'defense': 32, 'health': 38, 'finance': 32, 'telecom': 28, 'consumer': 30, 'industrial': 30, 'real_estate': 42},
    # Italie : dependance gaziere, ENI en Libye, Leonardo et Fincantieri, dette publique
    'IT': {'energy': 52, 'metals': 25, 'rare': 8,  'semi': 22, 'agri': 45, 'defense': 52, 'health': 45, 'finance': 48, 'telecom': 28, 'consumer': 35, 'industrial': 35, 'real_estate': 38},
    # Israel : guerre, gisements gaziers en mer, fabs et cybersecurite, mer Rouge
    'IL': {'energy': 45, 'metals': 15, 'rare': 5,  'semi': 62, 'agri': 25, 'defense': 85, 'health': 48, 'finance': 55, 'telecom': 55, 'consumer': 45, 'industrial': 45, 'real_estate': 52},
    # Emirats : Ormuz, negoce de l'or, puces d'IA sous licence US, capitaux russes
    'AE': {'energy': 80, 'metals': 35, 'rare': 5,  'semi': 25, 'agri': 30, 'defense': 48, 'health': 15, 'finance': 58, 'telecom': 45, 'consumer': 30, 'industrial': 40, 'real_estate': 60},
    # Pologne : charbon, KGHM (cuivre, argent), cereales ukrainiennes, flanc est de l'OTAN
    'PL': {'energy': 52, 'metals': 45, 'rare': 10, 'semi': 10, 'agri': 55, 'defense': 72, 'health': 25, 'finance': 35, 'telecom': 25, 'consumer': 32, 'industrial': 42, 'real_estate': 35},
    # Grece : GNL d'Alexandroupolis, Egee, armateurs (plafond du petrole russe), dette
    'GR': {'energy': 48, 'metals': 25, 'rare': 5,  'semi': 5,  'agri': 40, 'defense': 50, 'health': 18, 'finance': 52, 'telecom': 22, 'consumer': 35, 'industrial': 45, 'real_estate': 42},
    # Finlande : frontiere russe, nickel et cobalt, Nokia, cables de la Baltique
    'FI': {'energy': 35, 'metals': 45, 'rare': 22, 'semi': 12, 'agri': 15, 'defense': 62, 'health': 25, 'finance': 22, 'telecom': 42, 'consumer': 18, 'industrial': 30, 'real_estate': 30},
    # Belgique : Euroclear (avoirs russes geles), Umicore, vaccins, Anvers et Zeebrugge (GNL)
    'BE': {'energy': 42, 'metals': 35, 'rare': 22, 'semi': 18, 'agri': 32, 'defense': 28, 'health': 62, 'finance': 52, 'telecom': 22, 'consumer': 25, 'industrial': 35, 'real_estate': 30},
    # Autriche : ancienne dependance au gaz russe, Raiffeisen en Russie, Infineon, neutralite
    'AT': {'energy': 58, 'metals': 32, 'rare': 8,  'semi': 22, 'agri': 22, 'defense': 12, 'health': 30, 'finance': 50, 'telecom': 18, 'consumer': 22, 'industrial': 32, 'real_estate': 32},
    # Portugal : lithium (Barroso), tungstene, visas dores et crise du logement
    'PT': {'energy': 30, 'metals': 28, 'rare': 35, 'semi': 5,  'agri': 35, 'defense': 12, 'health': 20, 'finance': 38, 'telecom': 20, 'consumer': 25, 'industrial': 25, 'real_estate': 48},
    # Indonesie : nickel (interdiction d'export, fonderies chinoises), charbon, huile de palme, Natuna
    'ID': {'energy': 58, 'metals': 80, 'rare': 50, 'semi': 8,  'agri': 72, 'defense': 18, 'health': 12, 'finance': 52, 'telecom': 45, 'consumer': 45, 'industrial': 45, 'real_estate': 40},
    # Thailande : riz et caoutchouc, disques durs, automobile (VE chinois), frontiere cambodgienne
    'TH': {'energy': 40, 'metals': 15, 'rare': 15, 'semi': 35, 'agri': 65, 'defense': 30, 'health': 25, 'finance': 40, 'telecom': 38, 'consumer': 38, 'industrial': 42, 'real_estate': 45},
    # Philippines : mer de Chine meridionale, nickel, assemblage electronique, importations de riz
    'PH': {'energy': 45, 'metals': 52, 'rare': 25, 'semi': 40, 'agri': 45, 'defense': 42, 'health': 10, 'finance': 42, 'telecom': 40, 'consumer': 38, 'industrial': 38, 'real_estate': 42},
    # Malaisie : Lynas (terres rares), encapsulation de puces (reexportations surveillees), palme, Malacca
    'MY': {'energy': 55, 'metals': 28, 'rare': 52, 'semi': 65, 'agri': 55, 'defense': 15, 'health': 25, 'finance': 38, 'telecom': 35, 'consumer': 30, 'industrial': 40, 'real_estate': 40},
    # Koweit : petrole sans contournement d'Ormuz, dependance alimentaire
    'KW': {'energy': 88, 'metals': 5,  'rare': 2,  'semi': 2,  'agri': 15, 'defense': 35, 'health': 8,  'finance': 42, 'telecom': 32, 'consumer': 30, 'industrial': 30, 'real_estate': 40},
    # Luxembourg : domiciliation de fonds, Clearstream (avoirs russes), ArcelorMittal, SES
    'LU': {'energy': 25, 'metals': 28, 'rare': 5,  'semi': 5,  'agri': 5,  'defense': 8,  'health': 10, 'finance': 55, 'telecom': 30, 'consumer': 10, 'industrial': 18, 'real_estate': 38},
    # Nouvelle-Zelande : produits laitiers dependants de la Chine, Pacifique
    'NZ': {'energy': 30, 'metals': 15, 'rare': 8,  'semi': 5,  'agri': 62, 'defense': 20, 'health': 15, 'finance': 22, 'telecom': 18, 'consumer': 20, 'industrial': 25, 'real_estate': 42},
    # Iles Caimans : societes ecrans des groupes chinois cotes aux US, listes anti-blanchiment
    'KY': {'energy': 5,  'metals': 3,  'rare': 2,  'semi': 2,  'agri': 3,  'defense': 2,  'health': 5,  'finance': 55, 'telecom': 8,  'consumer': 8,  'industrial': 5,  'real_estate': 30},
    # Bermudes : reassurance, impot minimum mondial
    'BM': {'energy': 5,  'metals': 2,  'rare': 2,  'semi': 2,  'agri': 2,  'defense': 2,  'health': 5,  'finance': 45, 'telecom': 8,  'consumer': 8,  'industrial': 5,  'real_estate': 28},
}

# Tech & Logiciel : score derive par pays, sans valeur saisie a la main.
#   tech = 0.6 x telecom (regulation numerique, souverainete des donnees,
#          censure, espionnage) + 0.4 x semi (controles a l'export, dependance
#          au materiel et aux fonderies).
# Une valeur 'tech' saisie dans HEATMAP_BASE pour un pays reste prioritaire.
for _scores in HEATMAP_BASE.values():
    if 'tech' not in _scores and 'telecom' in _scores and 'semi' in _scores:
        _scores['tech'] = round(0.6 * _scores['telecom'] + 0.4 * _scores['semi'])

RISK_FALLBACK = {
    'FR': 25, 'DE': 22, 'US': 35, 'CN': 58, 'RU': 78,
    'SA': 62, 'BR': 45, 'AU': 18, 'CD': 82, 'TW': 52,
    'UA': 85, 'NO': 12, 'IR': 82, 'IQ': 78, 'VE': 72,
    'KZ': 42, 'NG': 65, 'LY': 78, 'DZ': 48, 'QA': 25,
    'KR': 32, 'JP': 18, 'NL': 12, 'GB': 18, 'HK': 45,
    'ZA': 42, 'CL': 28, 'PE': 35, 'MX': 45, 'AR': 52,
    'IN': 38, 'CI': 55, 'GH': 42, 'VN': 35, 'CO': 48,
    'MM': 72, 'UZ': 45, 'NE': 58, 'CA': 15, 'EU': 22,
    'CH': 10, 'SG': 12, 'SE': 14, 'DK': 12, 'IE': 14,
    'ES': 24, 'IT': 30, 'IL': 68, 'AE': 35, 'PL': 30,
    'GR': 32, 'FI': 20, 'BE': 18, 'AT': 18, 'PT': 18,
    'ID': 42, 'TH': 42, 'PH': 48, 'MY': 35, 'KW': 38,
    'LU': 10, 'NZ': 10, 'KY': 20, 'BM': 18,
}


# ── Formule du score de risque pays, publiee (audit du 14 octobre 2026, E-1) ──────────────────────────────────────────
# Quand une composante manque, les poids des autres sont renormalises : les poids affiches (40/25/10...) n'etaient alors
# plus les poids effectifs, sans que rien ne le dise. Chaque score publie desormais, composante par composante, son poids
# nominal, son poids effectif, son etat (mesuree ou absente) et la couverture (somme des poids nominaux mesures).
# Toute modification des composantes ou des poids = nouvelle version, publiee avec chaque score.
RISK_FORMULA_VERSION = 'r1'

# ── Contrat Investo-Meter → Trade-Bot (I-1, 15 octobre 2026) ────────────────────────────────────────────────────────
# Chaque écriture lue par le Trade-Bot est datée et versionnée dans investo:stamps ; le catalogue commun des sources en
# tire l'âge réel, et le Trade-Bot retire la seule contribution dont la donnée est périmée.
INVESTO_CONTRACT_VERSION = 'i1'
INVESTO_STAMPS_KEY = 'investo:stamps'
INVESTO_STAMPED_KEYS = ('investo:facteur_z', 'investo:countries', 'investo:heatmap', 'investo:insight:daily')
RISK_COMPONENTS = (
    # (identifiant, libelle, poids nominal, propre au pays)
    ('secu', 'Securitaire : corruption (WGI) et regimes de sanctions', 0.40, True),
    ('macro', 'Macro : ecart de credit et taux de change reel (BRI), croissance et inflation (FMI)', 0.25, True),
    ('conflict', 'Conflits : ACLED, UCDP/PRIO, WGI (presse en secours)', 0.10, True),
    ('energy', 'Securite energetique (ESI)', 0.10, True),
    ('stress', 'Indice de stress (mondial)', 0.05, False),
    ('travel', 'Avis aux voyageurs (niveau 1 a 4)', 0.05, True),
    ('fear_greed', 'Fear & Greed inverse (mondial)', 0.05, False),
)
RISK_WEIGHTS = {cid: w for cid, _label, w, _own in RISK_COMPONENTS}


def _finite(*values):
    """Premier nombre fini parmi les valeurs, sinon None. Un 0 est une valeur : pas de `or`."""
    for v in values:
        if v is None or v == '':
            continue
        try:
            n = float(v)
        except (TypeError, ValueError):
            continue
        if n == n and n not in (float('inf'), float('-inf')):
            return n
    return None
RISK_FORMULA_NOTES = {
    'renormalisation': "Une composante absente sort du calcul ; les poids des autres sont renormalises (poids effectifs).",
    'facteur_z': "Modulateur Facteur Z : dissonance presse / reseaux sociaux, de 0 a +8 % (|z| moyen de 0,5 a 1,2).",
    'repli': ("Sans aucune composante propre au pays ni mesure de conflit, le score est une valeur de repli statique "
              "(risk_source 'fallback'), signalee comme estimation."),
    'sources': "live : au moins 4 composantes mesurees ; partial : moins de 4.",
}


def risk_formula_view(components: dict, source: str, z_modulator: float = 1.0) -> dict:
    """Detail publie d'un score de risque pays : composantes (poids nominal, effectif, etat, valeur), couverture.

    components : {identifiant: (score 0-100, poids nominal)} des composantes mesurees."""
    measured = sum(RISK_WEIGHTS[c] for c in components if c in RISK_WEIGHTS)
    fallback = source == 'fallback'
    rows = []
    for cid, label, weight, own in RISK_COMPONENTS:
        present = cid in components and not fallback
        rows.append({
            'id': cid, 'label': label, 'weight': weight, 'country_specific': own,
            'status': 'measured' if present else 'missing',
            'value': round(float(components[cid][0]), 1) if present else None,
            'effective_weight': round(weight / measured, 4) if present and measured else 0.0,
        })
    return {'version': RISK_FORMULA_VERSION, 'source': source, 'components': rows,
            'coverage': 0.0 if fallback else round(measured, 4), 'z_modulator': round(z_modulator, 4)}


TRAVEL_RISK_SCORE = {1: 10, 2: 35, 3: 65, 4: 95}   # niveau d'avis 1-4 -> score 0-100


def travel_advisory_score(entry):
    """Score 0-100 de la composante « avis aux voyageurs » (poids 5 %) pour un enregistrement de
    travel:advisories:latest. On lit le niveau de consensus (le deuxième niveau le plus haut parmi les émetteurs), pas le
    maximum : un seul émetteur à 4 ne fixe plus 95/100. Ancien format (sans consensus) : risk_level, ou entier brut."""
    if isinstance(entry, dict):
        level = entry.get('consensus_level', entry.get('risk_level', 1))
    else:
        level = int(entry)
    return TRAVEL_RISK_SCORE.get(level, 10)


def same_basket_history(snapshots):
    """Historique de l'indice de risque calcule sur le panier de pays actuel.

    L'indice du jour est la moyenne des pays affiches. Un pays ajoute au tableau
    (12 pays le 10 octobre 2026, dont l'Ukraine, l'Irak, la Libye) ferait monter la
    courbe d'un coup, sans rapport avec l'actualite. Pour les jours anterieurs a son
    ajout, il reprend donc son premier score connu : seuls les pays deja suivis font
    varier l'historique, et la derniere valeur reste la moyenne du tableau.
    Un pays retire ne compte plus ; un jour sans detail par pays reste tel quel.
    """
    detailed = [sn for sn in snapshots if isinstance(sn.get('by_country'), dict) and sn['by_country']]
    if not detailed:
        return snapshots
    basket = list(detailed[-1]['by_country'])
    first_known = {}
    for sn in detailed:
        for code, risk in sn['by_country'].items():
            first_known.setdefault(code, risk)
    out = []
    for sn in snapshots:
        by_country = sn.get('by_country')
        if not isinstance(by_country, dict) or not by_country:
            out.append(sn)
            continue
        vals = [by_country.get(code, first_known[code]) for code in basket]
        out.append({**sn, 'value': round(sum(vals) / len(vals), 1)})
    return out


class InvestoMeterService:
    """Service d'agregation pour le module Investo-meter."""

    def __init__(self, ctx):
        self.ctx = ctx
        self._redis_client = None
        self._redis_retry_at = 0.0
        self._connect_redis()
        if self._redis_client is None:
            logger.warning("[INVESTO] Redis non disponible — nouvelle tentative a la prochaine lecture")

    def _connect_redis(self):
        """Connexion Redis avec timeouts : un Redis lent ne bloque plus un worker."""
        try:
            import redis
            client = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True,
                                 socket_connect_timeout=2, socket_timeout=5,
                                 health_check_interval=30)
            client.ping()
            self._redis_client = client
        except Exception:
            self._redis_client = None
            self._redis_retry_at = time.time() + 30

    @property
    def _redis(self):
        """Client Redis, reconnecte paresseusement (au plus toutes les 30 s).

        Un Redis indisponible au demarrage (preload gunicorn) desactivait le
        cache pour toute la vie du processus : toutes les routes cache-only
        restaient en « warming » jusqu'au redemarrage complet.
        """
        if self._redis_client is None and time.time() >= self._redis_retry_at:
            self._connect_redis()
        return self._redis_client

    @_redis.setter
    def _redis(self, client):
        self._redis_client = client

    # ------------------------------------------------------------------ helpers
    def _freight_reading(self):
        """Indice maison de tension du fret conteneurs (S3b-bis) : {z, level, coverage, cape_share} ou None."""
        ft = self._redis_read('logistics:freight_tension:latest')
        if not isinstance(ft, dict) or ft.get('z') is None:
            return None
        return {'z': ft['z'], 'level': ft.get('level'), 'coverage': ft.get('coverage'),
                'cape_share': ((ft.get('components') or {}).get('reroute') or {}).get('share')}

    def _redis_read(self, key):
        if not self._redis:
            return None
        try:
            raw = self._redis.get(key)
            return json.loads(raw) if raw else None
        except Exception:
            return None

    def _redis_write(self, key, data, ttl=7200):
        if not self._redis:
            logger.warning("[INVESTO] _redis_write(%s): Redis non disponible", key)
            return
        try:
            self._redis.setex(key, ttl, json.dumps(data, default=str))
        except Exception as e:
            logger.error("[INVESTO] _redis_write(%s) ECHEC: %s", key, e)
            return
        if key in INVESTO_STAMPED_KEYS:
            self._stamp(key, ttl)

    def _stamp(self, key, ttl):
        """I-1 : date et version de chaque écriture lue par le Trade-Bot (investo:stamps). Le lecteur en tire l'âge réel
        de la valeur, au lieu de l'estimer par le TTL restant."""
        try:
            self._redis.hset(INVESTO_STAMPS_KEY, key, json.dumps({
                'computed_at': datetime.now(timezone.utc).isoformat(),
                'version': f'{INVESTO_CONTRACT_VERSION}+{RISK_FORMULA_VERSION}', 'ttl': ttl}))
            self._redis.expire(INVESTO_STAMPS_KEY, 7 * 86400)
        except Exception as e:
            logger.debug("[INVESTO] date d'ecriture %s : %s", key, e)

    def _get_yfinance(self):
        return getattr(self.ctx, 'yfinance_connector', None)

    def _get_crypto_service(self):
        return getattr(self.ctx, 'crypto_service', None)

    def _get_llm_service(self):
        return getattr(self.ctx, 'remote_llm_service', None)

    # ------------------------------------------------------------------ countries
    def get_countries(self, force=False):
        """Retourne les pays cibles avec risk score composite."""
        cache = None if force else self._redis_read('investo:countries')
        if cache:
            return cache

        # Delta sur 7 jours (libelle « 7j » cote interface) : snapshot le plus recent
        # date d'au moins 7 jours, sinon le plus ancien anterieur a aujourd'hui.
        # snapshots[-2] changeait de reference a 06:00 (snapshot du jour).
        prev_risks = {}
        snapshots = self._redis_read('investo:risk_snapshots') or []
        today = datetime.utcnow().date()
        week_ago = (today - timedelta(days=7)).isoformat()
        earlier = [sn for sn in snapshots if (sn.get('date') or '') < today.isoformat()]
        baseline = next((sn for sn in reversed(earlier) if (sn.get('date') or '') <= week_ago), None)
        if baseline is None and earlier:
            baseline = earlier[0]
        if baseline:
            prev_risks = baseline.get('by_country', {})

        countries = []
        for c in COUNTRIES:
            assessment = self._country_risk_assessment(c['code'])
            risk, risk_source = assessment['score'], assessment['source']
            prev = prev_risks.get(c['code'])
            delta = round(risk - prev, 1) if prev is not None else 0
            # E-1 : formule versionnee, poids effectifs et couverture publies avec chaque score
            entry = {**c, 'risk': risk, 'riskDelta': delta, 'risk_source': risk_source,
                     'risk_formula': assessment['formula']}

            # Enrichir avec macro légère (IMF WEO + BIS)
            macro = dict(COUNTRY_MACRO.get(c['code'], {}))
            macro['_source'] = 'static'
            try:
                imf_data = self._get_imf_data(c['code'])
                if imf_data:
                    weo_gdp = imf_data.get('weo_gdp_growth', {})
                    if weo_gdp.get('current') is not None:
                        macro['gdp_growth_pct'] = round(float(weo_gdp['current']), 1)
                        macro['_source'] = 'live'
                    weo_infl = imf_data.get('weo_inflation', {})
                    if weo_infl.get('current') is not None:
                        macro['inflation'] = round(float(weo_infl['current']), 1)
                        macro['_source'] = 'live'
                    weo_ca = imf_data.get('weo_current_account', {})
                    if weo_ca.get('current') is not None:
                        macro['current_account_pct'] = round(float(weo_ca['current']), 1)
                bis_data = self._get_bis_data(c['code'])
                if bis_data:
                    cg = bis_data.get('bis_credit_gap', {})
                    if cg.get('value') is not None:
                        macro['credit_gap'] = round(float(cg['value']), 1)
                        macro['_source'] = 'live'
                    reer = bis_data.get('bis_reer', {})
                    if reer.get('value') is not None:
                        macro['reer'] = round(float(reer['value']), 1)
            except Exception as e:
                logger.debug("[INVESTO] macro enrich %s: %s", c['code'], e)
            entry['macro'] = macro
            # Risk breakdown pour le simulateur côté client
            try:
                entry['risk_breakdown'] = self._get_country_risk_breakdown(c['code'])
            except Exception as e:
                logger.warning("[INVESTO] risk_breakdown %s failed: %s", c['code'], e)
                entry['risk_breakdown'] = {
                    'corruption': None, 'sanctions': None, 'conflicts': None,
                    'governance': None, 'energy_security': None
                }
            countries.append(entry)

        # TTL = 3x la periode Beat : un retard de file ne doit pas vider le site
        self._redis_write('investo:countries', countries, ttl=10800)
        return countries

    # Mapping pays → mots-clés pour ConflictDetector (noms, capitales, zones).
    # Compares en mots entiers : 'usa' ne trouve plus "jerusalem".
    _COUNTRY_CONFLICT_ZONES = {
        'FR': ['france', 'paris'], 'DE': ['germany', 'berlin'],
        'US': ['united states', 'usa', 'washington'],
        'CN': ['china', 'beijing', 'south china sea', 'xinjiang', 'tibet'],
        'RU': ['russia', 'moscow', 'ukraine', 'donbas', 'crimea', 'kursk'],
        'SA': ['saudi arabia', 'saudi', 'riyadh'],
        'BR': ['brazil', 'brasilia', 'rio de janeiro'], 'AU': ['australia', 'canberra'],
        'CD': ['congo', 'kinshasa', 'drc', 'goma', 'kivu'], 'TW': ['taiwan', 'taipei', 'taiwan strait'],
        'GB': ['united kingdom', 'britain', 'london', 'northern ireland'],
        'JP': ['japan', 'tokyo', 'okinawa'], 'KR': ['south korea', 'seoul', 'korean peninsula'],
        'IN': ['india', 'new delhi', 'kashmir', 'manipur'], 'CA': ['canada', 'ottawa'],
        'CH': ['switzerland', 'bern', 'geneva'], 'SG': ['singapore'],
        'HK': ['hong kong'], 'NL': ['netherlands', 'amsterdam', 'the hague'],
        'SE': ['sweden', 'stockholm'], 'NO': ['norway', 'oslo'], 'DK': ['denmark', 'copenhagen', 'greenland'],
        'IE': ['ireland', 'dublin'], 'ES': ['spain', 'madrid', 'catalonia'], 'IT': ['italy', 'rome'],
        'IL': ['israel', 'jerusalem', 'tel aviv', 'gaza', 'west bank', 'golan'],
        'AE': ['united arab emirates', 'uae', 'abu dhabi', 'dubai'], 'QA': ['qatar', 'doha'],
        'MX': ['mexico', 'sinaloa', 'mexico city'], 'AR': ['argentina', 'buenos aires'],
        'CL': ['chile', 'santiago'], 'ZA': ['south africa', 'pretoria', 'johannesburg'],
        'NG': ['nigeria', 'abuja', 'lagos', 'borno'], 'IR': ['iran', 'tehran', 'strait of hormuz'],
        'PL': ['poland', 'warsaw'], 'GR': ['greece', 'athens'], 'FI': ['finland', 'helsinki'],
        'BE': ['belgium', 'brussels'], 'AT': ['austria', 'vienna'], 'PT': ['portugal', 'lisbon'],
        'ID': ['indonesia', 'jakarta', 'papua'], 'TH': ['thailand', 'bangkok'],
        'VN': ['vietnam', 'hanoi'], 'PH': ['philippines', 'manila', 'mindanao'],
        'MY': ['malaysia', 'kuala lumpur'], 'CO': ['colombia', 'bogota'],
        'KW': ['kuwait'], 'LU': ['luxembourg'], 'NZ': ['new zealand', 'wellington'],
        'KY': ['cayman islands'], 'BM': ['bermuda'],
        # Le front ukrainien reste aussi compte pour la Russie (belligerant)
        'UA': ['ukraine', 'kyiv', 'kiev', 'kharkiv', 'odesa', 'odessa', 'zaporizhzhia',
               'kherson', 'donetsk', 'luhansk', 'donbas', 'crimea'],
        'IQ': ['iraq', 'baghdad', 'mosul', 'basra', 'erbil', 'kirkuk', 'anbar'],
        'VE': ['venezuela', 'caracas', 'maracaibo'],
        'LY': ['libya', 'tripoli', 'benghazi', 'misrata', 'sirte'],
        'DZ': ['algeria', 'algiers'], 'KZ': ['kazakhstan', 'astana', 'almaty'],
        'UZ': ['uzbekistan', 'tashkent'],
        'MM': ['myanmar', 'burma', 'naypyidaw', 'yangon', 'rakhine', 'kachin', 'sagaing'],
        'NE': ['niger', 'niamey', 'agadez', 'tillaberi', 'tillabéri', 'diffa'],
        'CI': ['ivory coast', "cote d'ivoire", "côte d'ivoire", 'abidjan', 'yamoussoukro'],
        'GH': ['ghana', 'accra'], 'PE': ['peru', 'lima'],
    }

    # Composantes propres au pays : sans aucune d'elles, le score ne refleterait
    # que des indicateurs mondiaux (stress, Fear & Greed) identiques pour tous.
    _COUNTRY_SPECIFIC_COMPONENTS = {'secu', 'macro', 'energy', 'travel'}

    def _get_country_risk(self, code):
        """(score 0-100, source) : voir _country_risk_assessment."""
        assessment = self._country_risk_assessment(code)
        return assessment['score'], assessment['source']

    def _country_risk_assessment(self, code):
        """Calcule un score risk composite 0-100 pour un pays, avec le detail publie de sa formule (E-1).

        7 composantes pondérées :
          - Sécuritaire 40% (corruption WB/WGI + régimes de sanctions, 20 pts par autorité)
          - Macro 25% (BIS credit gap/REER + IMF GDP/inflation)
          - Conflits 10% (indice de conflit ACLED/UCDP/WGI, RSS en secours)
          - Énergie 10% (ESI)
          - Stress Index 5% (composite global)
          - Travel advisory 5% (niveau 1-4 → 0-100)
          - Fear & Greed inversé 5% (sentiment marché)

        Modulateur Facteur Z : dissonance RSS/social ±8% max.
        """
        components = {}  # {name: (score, weight)}
        n_live = 0
        conflict_found = False

        # ── 1. Sécuritaire (40%) — corruption + régimes de sanctions ──
        # Le score sanctions vient de la table des régimes (référence statique) : il n'entre
        # qu'avec la corruption, seule mesure propre au pays. Le compte OFAC du profil sécurité
        # n'est plus lu : il cherchait le code pays en sous-chaîne (« fr » dans « Africa »)
        # et donnait 100 à presque tous les pays.
        corruption = self._corruption_risk(code, self._security_profile(code))
        if corruption is not None:
            components['secu'] = ((corruption + self._sanctions_score(code)) / 2, RISK_WEIGHTS['secu'])
            n_live += 1

        # ── 2. Macro (25%) — BIS + IMF ──
        macro_scores = []
        try:
            bis = self._get_bis_connector()
            if bis:
                cg = bis.get_credit_gap(code)
                if cg and cg.get('latest_value') is not None:
                    macro_scores.append(min(100, abs(float(cg['latest_value'])) * 5))
                reer = bis.get_reer(code)
                if reer and reer.get('latest_value') is not None:
                    macro_scores.append(min(100, abs(float(reer['latest_value']) - 100) * 3))
        except Exception:
            pass
        try:
            imf = self._get_imf_connector()
            if imf:
                weo = imf.get_weo_forecasts(code)
                if weo:
                    gdp_val = (weo.get('gdp_growth', {}).get('current')
                               or weo.get('gdp_growth', {}).get('next'))
                    if gdp_val is not None:
                        macro_scores.append(max(0, min(100, 50 - float(gdp_val) * 13.3)))
                    infl_val = weo.get('inflation', {}).get('current')
                    if infl_val is not None:
                        macro_scores.append(max(0, min(100, float(infl_val) * 8)))
        except Exception:
            pass
        if macro_scores:
            components['macro'] = (sum(macro_scores) / len(macro_scores), RISK_WEIGHTS['macro'])
            n_live += 1

        # ── 3. Conflits (10%) — indice de conflit (ACLED, UCDP/PRIO, WGI), RSS en secours ──
        conflict = self._conflict_measure(code)
        if conflict is not None:
            score, conflict_found = conflict
            components['conflict'] = (score, RISK_WEIGHTS['conflict'])
            n_live += 1

        # ── 4. Énergie (10%) — ESI ──
        try:
            esi_all = self._redis_read('energy:esi:all')
            if esi_all and isinstance(esi_all, dict):
                country_esi = esi_all.get(code)
                if country_esi is not None:
                    val = float(country_esi.get('score', 50) if isinstance(country_esi, dict)
                                else country_esi)
                    components['energy'] = (max(0, min(100, val)), RISK_WEIGHTS['energy'])
                    n_live += 1
        except Exception as e:
            logger.debug("[INVESTO] Risk energy %s: %s", code, e)

        # ── 5. Stress Index (5%) — composite global ──
        try:
            stress_data = self._redis_read('stress:index')
            if stress_data and isinstance(stress_data, dict):
                # Une composante absente reste absente (le composite se renormalise) : pas de « or 50 », pas de score 0 d'un
                # indice sans source (success False, score None, ou ancien cache avec available_sources == 0).
                quality = stress_data.get('data_quality') or {}
                si_val = _finite(stress_data.get('score'), stress_data.get('value'))
                if si_val is not None and stress_data.get('success') is not False and quality.get('available_sources') != 0:
                    components['stress'] = (max(0, min(100, si_val)), RISK_WEIGHTS['stress'])
                    n_live += 1
        except Exception as e:
            logger.debug("[INVESTO] Risk stress %s: %s", code, e)

        # ── 6. Travel advisory (5%) — niveau 1-4 → 0-100 ──
        try:
            advisories = self._redis_read('travel:advisories:latest')
            if advisories and isinstance(advisories, dict):
                entry = advisories.get(code)
                if entry is not None:
                    components['travel'] = (travel_advisory_score(entry), RISK_WEIGHTS['travel'])
                    n_live += 1
        except Exception as e:
            logger.debug("[INVESTO] Risk travel %s: %s", code, e)

        # ── 7. Fear & Greed inversé (5%) — 0(fear)=high risk, 100(greed)=low ──
        try:
            fg = self._redis_read('economic:market_fear_greed:latest')
            if fg and isinstance(fg, dict):
                fg_val = _finite(fg.get('score'), fg.get('value'))    # un score de 0 (peur extrême) est une mesure ; sans valeur : composante absente
                if fg_val is not None:
                    # Inverser : fear(0)→risk 100, neutral(50)→50, greed(100)→0
                    components['fear_greed'] = (max(0, min(100, 100 - fg_val)), RISK_WEIGHTS['fear_greed'])
                    n_live += 1
        except Exception as e:
            logger.debug("[INVESTO] Risk fg %s: %s", code, e)

        # ── Score composite pondéré ──
        if not (self._COUNTRY_SPECIFIC_COMPONENTS & set(components)) and not conflict_found:
            return {'score': RISK_FALLBACK.get(code, 50), 'source': 'fallback',
                    'formula': risk_formula_view(components, 'fallback')}

        total_weight = sum(w for _, w in components.values())
        raw_score = sum(s * w for s, w in components.values()) / total_weight

        # ── Modulateur Facteur Z (±8% max) ──
        # La dissonance RSS/social amplifie le risque perçu
        z_modulator = 1.0
        try:
            fz_data = self._redis_read('investo:facteur_z')
            if fz_data and isinstance(fz_data, list):
                z_values = [abs(d.get('z', 0)) for d in fz_data
                            if isinstance(d, dict) and d.get('z') is not None and d.get('source') != 'unavailable']
                if z_values:
                    avg_abs_z = sum(z_values) / len(z_values)
                    if avg_abs_z >= 1.2:
                        z_modulator = 1.08  # dissonance forte → +8%
                    elif avg_abs_z >= 0.5:
                        z_modulator = 1.0 + (avg_abs_z - 0.5) * 0.1143  # interpolation linéaire 0→8%
        except Exception:
            pass

        final = max(0, min(100, round(raw_score * z_modulator, 1)))
        source = 'live' if n_live >= 4 else 'partial'
        return {'score': final, 'source': source, 'formula': risk_formula_view(components, source, z_modulator)}

    def _heatmap(self):
        """Retourne la heatmap enrichie (cache-first) ou HEATMAP_BASE en fallback."""
        cached = self._redis_read('investo:heatmap')
        if cached:
            return cached
        # Base structurelle (table interne, non enrichie par le risque pays live) : servie marquée comme telle
        # (audit du 16/10/2026, I2), sur une copie pour ne pas modifier la table.
        return {**HEATMAP_BASE, '_enriched': False, '_nature': 'STRUCTURELLE'}

    # Nombre d'autorites qui sanctionnent le pays, parmi SANCTION_AUTHORITIES (US OFAC,
    # UE, Royaume-Uni, ONU, Suisse) — copie des effectifs de
    # OpenSanctionsConnector.OFFLINE_SANCTIONED_COUNTRIES (verifiee le 10/10/2026),
    # tenue identique par test_sanctions_regimes.py.
    _SANCTIONED_COUNTRIES = {
        'RU': 4, 'IR': 5, 'KP': 5, 'SY': 3, 'BY': 4,
        'VE': 4, 'CU': 1, 'LY': 5, 'SD': 5, 'MM': 4,
        'AF': 5, 'IQ': 5, 'YE': 5, 'SO': 5, 'ML': 3,
        'CD': 5, 'CN': 1, 'HK': 1,
    }
    _SANCTION_AUTHORITY_COUNT = 5

    def _sanctions_score(self, code):
        """Score sanctions 0-100 : 20 points par autorite qui sanctionne le pays."""
        return round(100 * self._SANCTIONED_COUNTRIES.get(code, 0) / self._SANCTION_AUTHORITY_COUNT)

    def _conflict_measure(self, code):
        """Mesure « conflits » 0-100 du pays : (score, mesure_pays) ou None.

        Indice de conflit (conflict_index : ACLED, UCDP/PRIO, WGI), calcule chaque jour ;
        le RSS (ConflictDetector) ne sert qu'en secours, pour un pays sans donnees ACLED
        (Hong Kong) ou avant le premier calcul : il mele conflits, catastrophes et
        epidemies et depend de la ligne editoriale des sources.
        mesure_pays : vrai si le score repose sur une mesure propre au pays.
        """
        from .conflict_index import REDIS_KEY
        entry = ((self._redis_read(REDIS_KEY) or {}).get('countries') or {}).get(code) or {}
        if entry.get('score') is not None:
            return float(entry['score']), True
        return self._rss_conflict(code)

    def _rss_conflict(self, code):
        """Secours RSS : tension maximale des foyers du ConflictDetector situes dans le pays."""
        try:
            conflicts_data = self._redis_read('sec:local_conflicts:7_1')
            if not conflicts_data:
                return None
            features = []
            if isinstance(conflicts_data, dict):
                if 'features' in conflicts_data:
                    features = conflicts_data['features']
                elif 'geojson' in conflicts_data and isinstance(conflicts_data['geojson'], dict):
                    features = conflicts_data['geojson'].get('features', [])
            zones = self._COUNTRY_CONFLICT_ZONES.get(code, [])
            tensions = []
            for f in features:
                props = f.get('properties', {})
                loc = (props.get('location') or '').strip()
                if loc and any(press.word_match(loc, z) for z in zones):
                    t_score = props.get('tension_score', 0)
                    if isinstance(t_score, (int, float)):
                        tensions.append(t_score)
            if tensions:
                return min(100, max(tensions)), True
            if zones:
                # Pays couvert, aucun foyer détecté = score bas (mesure reelle)
                return 5, False
        except Exception as e:
            logger.debug("[INVESTO] Risk conflict %s: %s", code, e)
        return None

    def _security_profile(self, code):
        """Donnees du profil securite (SecurityAnalyticsDashboard), None si indisponible."""
        try:
            from flask import current_app
            dashboard = current_app.config.get('security_analytics_dashboard')
            if dashboard:
                profile = dashboard.get_country_profile(code)
                if profile.get('success') and profile.get('data'):
                    return profile['data']
        except Exception as e:
            logger.debug("[INVESTO] Profil securite %s: %s", code, e)
        return None

    def _corruption_risk(self, code, profile_data):
        """Risque corruption 0-100 (WGI CC.EST, -2,5 a +2,5, inverse) : profil securite
        (Banque mondiale), sinon dernier score WGI en cache. None sans donnee."""
        cc = ((profile_data or {}).get('corruption') or {}).get('current_score')
        if cc is None:
            wgi = self._redis_read(f'wgi:scores:{code}')
            cc = wgi.get('control_corruption') if isinstance(wgi, dict) else None
        if cc is None:
            return None
        try:
            return max(0, min(100, (2.5 - float(cc)) / 5.0 * 100))
        except (TypeError, ValueError):
            return None

    def _compute_blended_geo_score(self, expo, sector):
        """Score d'exposition geopolitique blended : heatmap + risque pays live + sanctions.

        Formule par pays :
          blended = heatmap_score * 0.4 + country_risk * 0.4 + sanctions_penalty * 0.67
        Score final = moyenne ponderee (pays d'origine x1.5, autres x1.0), clamp 0-100.
        """
        if not expo or sector == 'unknown':
            return 0
        heatmap = self._heatmap()
        cached_countries = self._redis_read('investo:countries') or []
        country_risk_map = {}
        for c in cached_countries:
            code = c.get('code', '')
            if code and isinstance(c.get('risk'), (int, float)):
                country_risk_map[code] = c['risk']

        total_w = 0.0
        total_score = 0.0
        for i, cc in enumerate(expo):
            hs = (heatmap.get(cc) or {}).get(sector)
            # Pays absent du cache : table de repli (statique) ; pays inconnu partout : exclu, pas compté (0, 50)
            # (audit du 16/10/2026, I1)
            cr = country_risk_map.get(cc, RISK_FALLBACK.get(cc))
            if hs is None or cr is None:
                continue
            regime_count = self._SANCTIONED_COUNTRIES.get(cc, 0)
            sanctions_penalty = min(30, regime_count * 8) if regime_count else 0
            blended = hs * 0.4 + cr * 0.4 + sanctions_penalty * 0.67
            blended = max(0, min(100, blended))
            weight = 1.5 if i == 0 else 1.0
            total_w += weight
            total_score += blended * weight

        return round(total_score / total_w, 1) if total_w > 0 else None

    # ------------------------------------------------------------------ heatmap
    # Modulateurs systémiques — facteurs d'amplification globale du risque heatmap
    # Extensible : d'autres indicateurs (régimes, carry, cascade...) viendront s'ajouter
    _OMEGA_FACTORS = {'CRITICAL': 1.15, 'HIGH': 1.08, 'ELEVATED': 1.03, 'STABLE': 1.0}

    def _get_omega_factor(self):
        """Lit omega:latest et retourne (factor, risk_level)."""
        try:
            # Niveau final (omega:risk_level:last), comme le Trade-Bot et l'enregistreur de situations. Niveau absent :
            # aucune modulation appliquée (facteur neutre), et le niveau publié est None, jamais « STABLE » (O0, audit
            # du 22/10/2026 : omega:latest porte un niveau provisoire pendant la reconstruction du graphe)
            from Flask.lib.omega_engine import final_risk_level
            rl = final_risk_level(self._redis) if self._redis else None
            if rl:
                return self._OMEGA_FACTORS[rl], rl
        except Exception:
            pass
        return 1.0, None

    def get_heatmap(self, force=False):
        """Matrice pays x 7 secteurs (0-100 exposition geopolitique).
        Base structurelle HEATMAP_BASE pondérée par le risk score live de chaque pays,
        puis amplifiée par le modulateur OMEGA (risque systémique global)."""
        cache = None if force else self._redis_read('investo:heatmap')
        if cache:
            return cache

        # Snapshot précédent pour calcul des deltas
        prev_heatmap = self._redis_read('investo:heatmap:prev')

        # Modulateur OMEGA — risque systémique global
        omega_factor, omega_risk_level = self._get_omega_factor()

        # Construire la heatmap enrichie : base × facteur pays × modulateur OMEGA
        # Risque live seulement : un score de repli (risk_source 'fallback') n'est pas une mesure.
        # Comparer la valeur a RISK_FALLBACK prenait le 50 par defaut d'un pays absent de la
        # table pour du live, et un score live egal a sa valeur de repli pour du statique.
        countries = self._redis_read('investo:countries') or []
        live_risk = {c['code']: c.get('risk', 50) for c in countries
                     if c.get('code') and c.get('risk_source') != 'fallback'}

        heatmap = {}
        enriched = False
        for code, sectors in HEATMAP_BASE.items():
            risk = live_risk.get(code)
            if risk is not None:
                # Pondérer : exposition_base × (0.6 + 0.4 × risk/100) × omega
                factor = 0.6 + 0.4 * (risk / 100)
                heatmap[code] = {
                    s: min(100, round(v * factor * omega_factor, 1)) for s, v in sectors.items()
                }
                enriched = True
            else:
                heatmap[code] = dict(sectors)
                if omega_factor > 1.0:
                    heatmap[code] = {
                        s: min(100, round(v * omega_factor, 1))
                        for s, v in heatmap[code].items() if not s.startswith('_')
                    }
                heatmap[code]['_static'] = True

        # Calcul des deltas (new - prev) pour clignotement frontend
        deltas = {}
        if prev_heatmap and isinstance(prev_heatmap, dict):
            for code in heatmap:
                if code.startswith('_'):
                    continue
                prev_sectors = prev_heatmap.get(code, {})
                if not isinstance(prev_sectors, dict):
                    continue
                for sector, new_val in heatmap[code].items():
                    if sector.startswith('_'):
                        continue
                    old_val = prev_sectors.get(sector)
                    if old_val is not None and isinstance(old_val, (int, float)) and isinstance(new_val, (int, float)):
                        d = round(new_val - old_val, 1)
                        if abs(d) >= 3:
                            deltas.setdefault(code, {})[sector] = d

        heatmap['_enriched'] = enriched
        heatmap['_omega'] = {'risk_level': omega_risk_level, 'factor': omega_factor}
        heatmap['_deltas'] = deltas

        # Sauvegarder snapshot actuel comme prev pour le prochain cycle
        clean_prev = {k: v for k, v in heatmap.items() if not k.startswith('_')}
        self._redis_write('investo:heatmap:prev', clean_prev, ttl=14400)

        self._redis_write('investo:heatmap', heatmap, ttl=7200)
        return heatmap

    # ------------------------------------------------------------------ assets
    # IDs des secteurs Investo valides (pour filtrer sector='other')
    _VALID_SECTORS = {s['id'] for s in SECTORS}

    def _load_registry_assets(self) -> list:
        """Charge les actifs depuis le registre dynamique Redis.
        Retourne une liste de dicts compatibles avec l'ancien ASSETS_CONFIG.
        Fallback sur ASSETS_CONFIG UNIQUEMENT si le registre est vide (fresh install)."""
        if not self._redis:
            logger.warning("[INVESTO] Redis indisponible — aucun actif charge")
            return []

        try:
            from Flask.modules.economic.services.ticker_registry import (
                get_active_tickers, ZSET_KEY
            )
            count = self._redis.zcard(ZSET_KEY)
            if count == 0:
                # Fresh install uniquement — le registre n'a jamais ete seed
                logger.info("[INVESTO] Registre vide (fresh install) — fallback ASSETS_CONFIG (%d assets)",
                            len(ASSETS_CONFIG))
                return [dict(a, expo=list(a.get('expo') or [])) for a in ASSETS_CONFIG]

            registry = get_active_tickers(max_age_days=90)

            # Convertir les champs du registre vers le format ASSETS_CONFIG
            assets = []
            for entry in registry:
                sector = entry.get('sector', '')
                # Non classifie au registre : profil yFinance cache, sinon 'other'
                if not sector or sector == 'other':
                    sector = self._resolve_ticker_sector(entry['ticker'])

                expo = entry.get('country_expo') or []
                if isinstance(expo, str):
                    # Valeur enregistree en chaine ("US") : ne pas l'iterer lettre par lettre
                    expo = [expo] if re.fullmatch(r'[A-Z]{2}', expo) else []
                # get_active_tickers renvoie '' pour un champ absent : `or` et non .get(k, defaut)
                assets.append({
                    'ticker': entry['ticker'],
                    'name': entry.get('name') or entry['ticker'],
                    'cls': entry.get('asset_class') or 'stock',
                    'ccy': entry.get('ccy') or 'USD',
                    'sector': sector,
                    'expo': [c for c in expo if isinstance(c, str)],
                    '_from_registry': True,
                })

            logger.debug("[INVESTO] %d actifs charges depuis le registre dynamique", len(assets))
            return assets

        except Exception as e:
            logger.warning("[INVESTO] Erreur lecture registre: %s — registre vide", e)
            return []

    def get_assets(self, sector=None, force=False):
        """Retourne les actifs avec prix live, delta, sparkline 30j.
        Source: registre dynamique Redis (fallback ASSETS_CONFIG si vide)."""
        if sector:
            # Filtre en memoire sur la liste complete (seule precalculee par Beat)
            return [a for a in self.get_assets(force=force) if a.get('sector') == sector]
        cache_key = 'investo:assets:all'
        cache = None if force else self._redis_read(cache_key)
        if cache:
            return cache

        configs = self._load_registry_assets()
        assets = []
        yf = self._get_yfinance()

        for cfg in configs:
            asset = {**cfg, 'price': None, 'chg': None, 'chg7d': None, 'spark': [], 'geoScore': 0}
            if yf:
                try:
                    data = yf.get_any_symbol_price(cfg['ticker'])
                    if data.get('success') and data.get('current_price'):
                        asset['price'] = data['current_price']
                        asset['chg'] = data.get('change_percent') or 0
                except Exception as e:
                    logger.debug("[INVESTO] yFinance %s: %s", cfg['ticker'], e)

            # GeoScore = moyenne des cases pays × secteur des pays comptés : siège social (exposition déclarée) et pays
            # des filiales connues de Wikidata, un pays une fois (même calcul que la fiche ; filiales comptées depuis
            # la décision de l'auteur du 20/12/2026). Seulement pour un secteur de la carte.
            expo_scores = []
            if cfg['sector'] in self._VALID_SECTORS:
                heatmap = self._heatmap()
                counted_cc = list(dict.fromkeys(list(cfg.get('expo') or [])
                                                + list(self._subsidiary_countries(cfg['ticker']))))
                for cc in counted_cc:
                    hm = heatmap.get(cc) if isinstance(heatmap.get(cc), dict) else {}
                    val = hm.get(cfg['sector'])
                    if isinstance(val, (int, float)):
                        expo_scores.append(val)
            # Sans pays d'exposition connu (F-2) : score inconnu (None, « — » a l'ecran), jamais 0
            asset['geoScore'] = round(sum(expo_scores) / len(expo_scores), 1) if expo_scores else None
            assets.append(asset)

        # Enrichir avec historique (spark + chg7d) depuis le cache Redis
        for asset in assets:
            tk = asset['ticker']
            history = self._redis_read(f'investo:history:{tk}')
            if history and len(history) > 5:
                closes = [h['close'] for h in history if h.get('close')]
                # Spark: derniers 30 points normalisés
                asset['spark'] = closes[-30:] if len(closes) >= 30 else closes
                # chg7d: variation sur 7 jours ouvrés (~5 derniers points)
                if len(closes) >= 6:
                    price_now = closes[-1]
                    price_7d = closes[-6]  # ~7 jours ouvrés en arrière
                    if price_7d > 0:
                        asset['chg7d'] = round((price_now - price_7d) / price_7d * 100, 2)

        # Rafraichi chaque heure par precompute_board (force=True) : 3h de marge
        self._redis_write(cache_key, assets, ttl=10800)
        return assets

    def _enrich_assets_with_history(self):
        """Re-charge le cache assets:all et l'enrichit avec spark/chg7d.
        Appelé par la tâche Celery precompute_history après avoir stocké les historiques."""
        # Recalculer — get_assets() lira les historiques depuis Redis
        self.get_assets(force=True)
        logger.info("[INVESTO] Assets enrichis avec spark/chg7d")

    # ------------------------------------------------------------------ alerts
    def get_alerts(self, severity=None, country=None, sector=None, limit=20):
        """Alertes geopolitiques filtrables depuis les sources existantes."""
        cache = self._redis_read('investo:alerts')
        if not cache:
            cache = self._fetch_alerts()
            self._redis_write('investo:alerts', cache, ttl=1800)

        result = cache
        if severity:
            result = [a for a in result if a.get('severity') == severity]
        if country:
            result = [a for a in result if a.get('country') == country]
        if sector:
            result = [a for a in result if a.get('sector') == sector]
        return result[:limit]

    def _fetch_alerts(self):
        """Recupere les alertes depuis les caches Redis existants (Flux, FZ, conflits)."""
        alerts = []
        if not self._redis:
            return alerts

        # 1) Alertes Flux Strategiques — scan flux:risk:*
        # Les cles Redis sont flux:risk:{MATERIAL}:{REGION} (ex: flux:risk:COBALT:EU27)
        # On les agrege par secteur Investo via un mapping materiau→secteur
        _MAT_TO_SECTOR = {
            'COBALT': 'metals', 'COPPER': 'metals', 'NICKEL': 'metals',
            'MANGANESE': 'metals', 'GRAPHITE': 'metals', 'ARSENIC': 'metals',
            'LITHIUM': 'rare', 'CERIUM': 'rare', 'DYSPROSIUM': 'rare',
            'EUROPIUM': 'rare', 'LANTHANUM': 'rare', 'NEODYMIUM': 'rare',
            'PRASEODYMIUM': 'rare', 'TERBIUM': 'rare',
            'GALLIUM': 'semi', 'GERMANIUM': 'semi', 'INDIUM': 'semi',
            'SILICON': 'semi', 'SELENIUM': 'semi', 'TELLURIUM': 'semi',
        }
        _sector_scores = {}  # {sector: [(score, material, ts, region)]}
        try:
            for key in self._redis.scan_iter('flux:risk:*', count=100):
                if isinstance(key, bytes):
                    key = key.decode()
                parts = key.split(':')  # flux:risk:MATERIAL:REGION
                if len(parts) < 4:
                    continue
                material = parts[2]
                region = parts[3]
                sector = _MAT_TO_SECTOR.get(material)
                if not sector:
                    continue
                raw = self._redis.get(key)
                if not raw:
                    continue
                payload = json.loads(raw) if isinstance(raw, str) else json.loads(raw.decode())
                score = payload.get('risk_score', payload.get('score', 0))
                if not isinstance(score, (int, float)) or score != score or score < 40:  # score != score catches NaN
                    continue
                ts = payload.get('updated_at', payload.get('timestamp', ''))
                _sector_scores.setdefault(sector, []).append((score, material, ts, region))
        except Exception as e:
            logger.debug("[INVESTO] Flux scan error: %s", e)

        for sector, items in _sector_scores.items():
            avg_score = sum(s for s, _, _, _ in items) / len(items)
            max_score = max(s for s, _, _, _ in items)
            top_mat = max(items, key=lambda x: x[0])
            severity = 'critical' if max_score >= 75 else 'high' if max_score >= 60 else 'moderate'
            label = next((s['label'] for s in SECTORS if s['id'] == sector), sector)
            regions_seen = sorted(set(r for _, _, _, r in items))
            alerts.append({
                'id': f"flux-{sector}",
                'ts': top_mat[2],
                'severity': severity,
                'country': '',
                'sector': sector,
                'title': f"Risque {label} : {avg_score:.0f}/100 (max {top_mat[1]} {max_score:.0f})",
                'impact': f"{len(items)} materiaux en alerte, zones: {', '.join(regions_seen)}",
                'conf': 0.8,
                'source': 'Flux Strategiques',
            })

        # 2) Facteur Z — divergences significatives (|z| >= 1.5)
        try:
            fz_raw = self._redis.get('investo:facteur_z')
            if fz_raw:
                fz_data = json.loads(fz_raw)
                fz_list = fz_data if isinstance(fz_data, list) else fz_data.get('facteur_z', [])
                for item in fz_list:
                    z_val = item.get('z')
                    # Secteur sans donnees (fallback z=None) : ignore, sans perdre les autres
                    if not isinstance(z_val, (int, float)) or z_val != z_val:
                        continue
                    if abs(z_val) >= 1.5:
                        label = next((s['label'] for s in SECTORS if s['id'] == item.get('id')), item.get('id', ''))
                        alerts.append({
                            'id': f"fz-{item.get('id', '')}",
                            'ts': datetime.utcnow().isoformat(),
                            'severity': 'high' if abs(z_val) >= 2 else 'moderate',
                            'country': '',
                            'sector': item.get('id', ''),
                            'title': f"Dissonance {label} : Facteur Z = {z_val:+.1f}\u03c3",
                            'impact': item.get('interp', ''),
                            'conf': 0.75,
                            'source': 'Facteur Z',
                        })
        except Exception as e:
            logger.debug("[INVESTO] Facteur Z alerts: %s", e)

        # 3) Conflits GDELT/ACLED recents — map:conflicts:geojson (1 evenement par pays,
        #    ecrit par la tache GDELT). sec:conflicts:latest n'a jamais eu de producteur :
        #    aucune alerte ne portait de pays et tous les filtres pays etaient vides.
        try:
            geo = self._redis_read('map:conflicts:geojson') or {}
            known = {c['code'] for c in COUNTRIES}
            conflict_alerts = []
            for feat in geo.get('features', []) if isinstance(geo, dict) else []:
                props = feat.get('properties') or {}
                cc = self._map_yf_country(props.get('country') or '')
                if not cc or cc not in known:
                    continue
                fatalities = props.get('fatalities') or 0
                tone = props.get('tone') or 0
                if not isinstance(fatalities, (int, float)):
                    fatalities = 0
                if not isinstance(tone, (int, float)):
                    tone = 0
                if fatalities >= 10 or tone <= -6:
                    severity = 'critical'
                elif fatalities > 0 or tone <= -3:
                    severity = 'high'
                else:
                    severity = 'moderate'
                title = props.get('title') or props.get('event_type') or 'Evenement de conflit'
                impact = props.get('event_type') or ''
                if fatalities:
                    impact = (impact + ' — ' if impact else '') + '%d victime%s' % (
                        fatalities, 's' if fatalities > 1 else '')
                conflict_alerts.append({
                    'id': f"conflict-{cc}-{props.get('id', '')}",
                    'ts': props.get('date', ''),
                    'severity': severity,
                    'country': cc,
                    'sector': self._guess_sector(title) or 'defense',
                    'title': title[:160],
                    'impact': impact,
                    'conf': round(float(props.get('confidence') or 0.7), 2),
                    'source': props.get('source') or 'GDELT',
                    '_rank': fatalities + abs(tone),
                })
            conflict_alerts.sort(key=lambda a: a['_rank'], reverse=True)
            for a in conflict_alerts[:12]:
                a.pop('_rank', None)
                alerts.append(a)
        except Exception as e:
            logger.debug("[INVESTO] Conflict alerts: %s", e)

        # 4) Signaux Quant-Lab — interpreteurs economiques Redis
        _QUANT_SIGNALS = {
            'economic:carry_trade:signals': {
                'id': 'carry', 'label': 'Carry Trade',
                'score_key': 'cpi', 'alt_keys': ['score', 'index', 'value'],
                'threshold': 60, 'sector': 'energy',
                'high_msg': 'Pression carry trade elevee',
                'critical_msg': 'Alerte carry trade — stress financier',
            },
            'economic:cascade_index:signals': {
                'id': 'cascade', 'label': 'Cascade Index',
                'score_key': 'cci', 'alt_keys': ['score', 'index', 'value'],
                'threshold': 50, 'sector': 'metals',
                'high_msg': 'Risque de contagion en hausse',
                'critical_msg': 'Cascade de crise — correlations critiques',
            },
            'economic:breadth:signals': {
                'id': 'breadth', 'label': 'Market Breadth',
                'score_key': 'bsi', 'alt_keys': ['score', 'index', 'value'],
                'threshold': 30, 'sector': '',
                'high_msg': 'Amplitude marche faible — fragilite',
                'critical_msg': 'Marche porte par trop peu de titres',
                'invert': True,  # BSI bas = danger
            },
            'economic:refuge_flow:signals': {
                'id': 'refuge', 'label': 'Flux Refuge',
                'score_key': 'rfi', 'alt_keys': ['score', 'index', 'value'],
                'threshold': 60, 'sector': 'metals',
                'high_msg': 'Fuite vers valeurs refuges detectee',
                'critical_msg': 'Fuite massive vers or/obligations/CHF',
            },
            'economic:market_regime:signals': {
                'id': 'regime', 'label': 'Regime de marche',
                'score_key': 'composite_score', 'alt_keys': ['score', 'regime_score'],
                'threshold': 60, 'sector': '',
                'high_msg': 'Changement de regime detecte',
                'critical_msg': 'Transition de regime — volatilite attendue',
            },
            'economic:concentration:signals': {
                'id': 'concentration', 'label': 'Concentration indices',
                'score_key': 'concentration_score', 'alt_keys': ['cri', 'score'],
                'threshold': 65, 'sector': 'semi',
                'high_msg': 'Concentration excessive — risque systemique',
                'critical_msg': 'Indices trop concentres sur quelques titres',
            },
        }
        for redis_key, meta in _QUANT_SIGNALS.items():
            try:
                raw = self._redis.get(redis_key)
                if not raw:
                    continue
                payload = json.loads(raw)
                # Extraire le score principal. Les interpreteurs ecrivent un dict
                # {'score', 'level', ...} sous 'cpi'/'cci'/'bsi'/'rfi'/'concentration_score'
                score = None
                for key in [meta['score_key']] + meta['alt_keys']:
                    val = payload.get(key)
                    if isinstance(val, dict):
                        val = val.get('score')
                    if isinstance(val, (int, float)) and val == val:
                        score = val
                        break
                if score is None:
                    continue
                # Pour breadth : score BAS = danger (inverser)
                is_alert = False
                if meta.get('invert'):
                    is_alert = score <= meta['threshold']
                else:
                    is_alert = score >= meta['threshold']
                if not is_alert:
                    continue
                if meta.get('invert'):
                    severity = 'critical' if score <= meta['threshold'] * 0.5 else 'high'
                else:
                    severity = 'critical' if score >= meta['threshold'] * 1.3 else 'high'
                alerts.append({
                    'id': f"quant-{meta['id']}",
                    'ts': payload.get('timestamp', payload.get('updated_at', datetime.utcnow().isoformat())),
                    'severity': severity,
                    'country': '',
                    'sector': meta['sector'],
                    'title': meta['critical_msg'] if severity == 'critical' else meta['high_msg'],
                    'impact': f"{meta['label']} = {score:.1f}",
                    'conf': 0.85,
                    'source': 'Quant-Lab',
                })
            except Exception:
                pass

        # 4b) Signaux bruts Quant-Lab — messages des signals arrays
        for redis_key, meta in _QUANT_SIGNALS.items():
            try:
                raw = self._redis.get(redis_key)
                if not raw:
                    continue
                payload = json.loads(raw)
                signals = payload.get('signals', [])
                if not signals or not isinstance(signals, list):
                    continue
                # Si le score global n'a pas declenche d'alerte, injecter les messages individuels
                already = any(a['id'] == f"quant-{meta['id']}" for a in alerts)
                if already:
                    continue
                for sig in signals[:2]:  # max 2 signaux bruts par interpreteur
                    msg = sig.get('description', sig.get('message', ''))
                    if not msg:
                        continue
                    stype = sig.get('severity', sig.get('type', 'info'))
                    if stype in ('warning', 'danger', 'critical', 'alert', 'high'):
                        severity = 'high' if stype in ('danger', 'critical', 'high') else 'moderate'
                    else:
                        severity = 'moderate'
                    alerts.append({
                        'id': f"quant-{meta['id']}-sig-{len(alerts)}",
                        'ts': payload.get('timestamp', payload.get('updated_at', datetime.utcnow().isoformat())),
                        'severity': severity,
                        'country': '',
                        'sector': meta['sector'],
                        'title': msg[:120],
                        'impact': f"{meta['label']}",
                        'conf': 0.75,
                        'source': 'Quant-Lab',
                    })
            except Exception:
                pass

        # 5) OMEGA Engine — risk level depuis omega:latest
        try:
            omega_raw = self._redis.get('omega:latest')
            if omega_raw:
                omega = json.loads(omega_raw) if isinstance(omega_raw, str) else json.loads(omega_raw.decode())
                from Flask.lib.omega_engine import final_risk_level
                risk_level = final_risk_level(self._redis)     # niveau final, pas le provisoire de omega:latest (O0)
                direction = omega.get('direction', '')
                critical_count = omega.get('critical_count', 0)
                high_count = omega.get('high_count', 0)
                if risk_level in ('CRITICAL', 'HIGH'):
                    severity = 'critical' if risk_level == 'CRITICAL' else 'high'
                    # Build impact text — avoid misleading "0 noeuds" when risk comes from resonance/archiviste
                    impact_parts = []
                    if critical_count > 0:
                        impact_parts.append(f"{critical_count} noeud{'s' if critical_count > 1 else ''} critique{'s' if critical_count > 1 else ''}")
                    if high_count > 0:
                        impact_parts.append(f"{high_count} noeud{'s' if high_count > 1 else ''} eleve{'s' if high_count > 1 else ''}")
                    if not impact_parts:
                        # Risk elevated by resonance/archiviste/correlations, not raw node counts
                        impact_parts.append("convergence resonance/correlations detectee")
                    impact_text = ', '.join(impact_parts)
                    alerts.append({
                        'id': 'omega-risk',
                        'ts': omega.get('snapshot_time', datetime.utcnow().isoformat()),
                        'severity': severity,
                        'country': '',
                        'sector': '',
                        'title': f"OMEGA : {risk_level} ({direction})",
                        'impact': impact_text,
                        'conf': 0.9,
                        'source': 'OMEGA Engine',
                    })
        except Exception as e:
            logger.debug("[INVESTO] OMEGA read error: %s", e)

        # Trier par severite
        sev_order = {'critical': 0, 'high': 1, 'moderate': 2, 'low': 3}
        alerts.sort(key=lambda a: sev_order.get(a.get('severity', 'low'), 3))
        return alerts

    def _tone_to_severity(self, tone):
        if tone < -5:
            return 'critical'
        if tone < -2:
            return 'high'
        if tone < 0:
            return 'moderate'
        return 'low'

    _GUESS_SECTOR_KEYWORDS = [
        ('energy', ['oil', 'gas', 'petroleum', 'pipeline', 'energy', 'nuclear', 'uranium', 'refinery', 'lng']),
        ('metals', ['copper', 'aluminium', 'aluminum', 'steel', 'metal', 'metals', 'gold', 'silver']),
        ('rare', ['rare earth', 'rare earths', 'cobalt', 'lithium', 'mining', 'mine', 'mines']),
        ('semi', ['chip', 'chips', 'semiconductor', 'semiconductors', 'tsmc', 'nvidia']),
        ('agri', ['wheat', 'grain', 'grains', 'food', 'corn', 'soy', 'soybean', 'fertilizer']),
        ('defense', ['defense', 'defence', 'military', 'weapon', 'weapons', 'missile', 'missiles', 'army']),
    ]

    def _guess_sector(self, text):
        """Secteur evoque par un titre (mots entiers), '' si aucun."""
        for sector, keywords in self._GUESS_SECTOR_KEYWORDS:
            if any(press.word_match(text, kw) for kw in keywords):
                return sector
        return ''

    # ------------------------------------------------------------------ insight
    def _insight_context(self):
        """Donnees live du tableau de bord pour ancrer l'insight quotidien.

        Sans elles, le prompt demandait au modele de citer pays, secteurs et
        actifs « de memoire » : le briefing ne refletait pas le board.
        """
        parts = []
        label_of = {x['id']: x['label'] for x in SECTORS}
        countries = self._redis_read('investo:countries') or []
        if countries:
            top = sorted(countries, key=lambda c: c.get('risk') or 0, reverse=True)[:5]
            parts.append("Pays au risque le plus eleve : " + ", ".join(
                f"{c.get('label')} {c.get('risk')}/100" for c in top))
            movers = sorted((c for c in countries if c.get('riskDelta')),
                            key=lambda c: abs(c['riskDelta']), reverse=True)[:3]
            if movers:
                parts.append("Plus fortes variations de risque (7 j) : " + ", ".join(
                    f"{c.get('label')} {c['riskDelta']:+.1f}" for c in movers))
        alerts = [a for a in (self._redis_read('investo:alerts') or [])
                  if a.get('severity') in ('critical', 'high')][:5]
        if alerts:
            parts.append("Alertes critiques/elevees : " + "; ".join(
                a.get('title', '') + (f" ({a['country']})" if a.get('country') else '')
                for a in alerts))
        signals = [x for x in (self._redis_read('investo:weak_signals') or []) if self.is_signal(x)]
        press_signals = [x for x in signals if not x.get('structural') and x.get('z') is not None]
        if press_signals:
            # lecture du module des signaux faibles (addendum 128) : part du secteur, écart à sa médiane de 28 jours
            words = {'watch': 'a surveiller', 'active': 'actif', 'extreme': 'extreme'}
            parts.append("Signaux faibles de presse par secteur : " + ", ".join(
                f"{label_of.get(x.get('sector'), x.get('sector'))} (part {x['share']:.2f} %, ecart {x['z']:+.1f}, "
                f"{words.get(x.get('level'), x.get('level'))})" for x in press_signals if x.get('share') is not None))
        structural = [x for x in signals if x.get('structural')]
        if structural:
            parts.append("Signaux structurels : " + ", ".join(x.get('title', '') for x in structural))
        fz = [x for x in (self._redis_read('investo:facteur_z') or [])
              if isinstance(x, dict) and x.get('diverge')]
        if fz:
            parts.append("Dissonance presse/reseaux (Facteur Z) : " + ", ".join(
                f"{label_of.get(x.get('id'), x.get('id'))} z={x.get('z'):+.1f}" for x in fz))
        pulse = self._redis_read('investo:macro_pulse') or []
        if isinstance(pulse, list):
            notable = [m for m in pulse if isinstance(m, dict) and m.get('source') not in ('fallback', 'unavailable')
                       and m.get('value') is not None
                       and m.get('color') in ('var(--inv-danger)', 'var(--inv-warn)')][:4]
            if notable:
                parts.append("Indicateurs macro sous tension : " + ", ".join(
                    f"{m.get('label')} {m.get('value')} ({m.get('status')})" for m in notable))
        return parts

    def get_daily_insight(self, force=False):
        """Briefing IA quotidien (cache Redis 8 h, regenere toutes les 6 h par Beat).

        force=True (tache Beat) : regeneration meme si le cache est valide. Le
        cache n'est ecrase qu'en cas de succes : un echec LLM laisse l'ancien.
        """
        cache = None if force else self._redis_read('investo:insight:daily')
        if cache:
            return cache

        llm = self._get_llm_service()
        if llm:
            try:
                context = self._insight_context()
                prompt = (
                    "Tu es un analyste geopolitique specialise dans les matieres premieres strategiques "
                    "et les marches financiers. Genere un briefing quotidien de 4-5 phrases maximum "
                    "couvrant les principaux risques geopolitiques affectant les investissements aujourd'hui. "
                    "Mentionne les pays, secteurs et actifs concernes. Sois factuel et concis. "
                    "Date: " + datetime.utcnow().strftime('%Y-%m-%d')
                )
                if context:
                    prompt += (
                        "\n\nDonnees du tableau de bord Investo-Meter (a utiliser en priorite, "
                        "sans inventer de chiffres) :\n- " + "\n- ".join(context)
                    )
                pid = None  # utilise le provider par défaut (OpenRouter) — Gemini free tier trop limité
                result = llm.generate(prompt, report_type='general', provider_id=pid)
                if result.get('success') and result.get('content'):
                    # Compter les sources réellement disponibles dans le cache
                    src_count = 0
                    src_tags = set()
                    for skey, stag in [
                        ('investo:countries', 'geopolitique'),
                        ('investo:assets:all', 'marches'),
                        ('investo:alerts', 'alertes'),
                        ('investo:weak_signals', 'signaux-faibles'),
                        ('investo:macro_pulse', 'macro'),
                        ('investo:facteur_z', 'facteur-z'),
                        ('investo:sector_sentiment', 'sentiment'),
                        ('investo:emerging_signals', 'emergents'),
                        ('economic:fear_greed:latest', 'fear-greed'),
                    ]:
                        if self._redis_read(skey):
                            src_count += 1
                            src_tags.add(stag)
                    # Dériver les tags des secteurs ayant des alertes actives
                    active_alerts = self._redis_read('investo:alerts') or []
                    for a in active_alerts[:5]:
                        s = a.get('sector')
                        if s:
                            src_tags.add(s)
                    # Confiance basée sur la couverture des sources (0-9 → 0-90)
                    confidence = min(90, src_count * 10)

                    insight = {
                        'generated': datetime.utcnow().isoformat(),
                        'model': result.get('model', 'unknown'),
                        'confidence': confidence,
                        'sources': src_count,
                        'text': result['content'][:2000],
                        'tags': sorted(src_tags)[:6],
                    }
                    # 8 h > periode Beat (6 h) : pas de trou si un run est en retard
                    self._redis_write('investo:insight:daily', insight, ttl=28800)
                    return insight
            except Exception as e:
                logger.warning("[INVESTO] LLM insight: %s", e)

        # Fallback statique
        return {
            'generated': datetime.utcnow().isoformat(),
            'model': 'fallback',
            'confidence': 0,
            'sources': 0,
            'text': "Briefing IA en cours de génération. Les données de marché sont disponibles en temps réel.",
            'tags': [],
        }

    # ------------------------------------------------------------------ country detail
    def get_country_detail(self, code):
        """Fiche pays detaillee avec macro, risk, assets lies, alertes."""
        code = code.upper()
        cache = self._redis_read(f'investo:country:{code}')
        if cache:
            return cache

        # Infos de base
        country_info = next((c for c in COUNTRIES if c['code'] == code), None)
        if not country_info:
            return None

        # Risk composite, avec le detail publie de sa formule (E-1)
        assessment = self._country_risk_assessment(code)
        risk, risk_source = assessment['score'], assessment['source']

        # Macro — base statique enrichie par IMF WEO + BIS live
        macro = dict(COUNTRY_MACRO.get(code, {}))
        macro['_source'] = 'static'  # sera mis à jour si enrichi

        # Données FRED live (US uniquement pour l'instant)
        fred_data = self._get_fred_snapshot(code)

        # Heatmap secteurs pour ce pays
        sector_scores = self._heatmap().get(code, {})

        # Assets exposés à ce pays (depuis registre dynamique)
        exposed_assets = []
        for cfg in self._load_registry_assets():
            if code in cfg.get('expo', []):
                exposed_assets.append({
                    'ticker': cfg['ticker'],
                    'name': cfg['name'],
                    'sector': cfg['sector'],
                    'cls': cfg['cls'],
                })

        # Alertes filtrées (cache-first)
        alerts = self._redis_read('investo:alerts')
        if alerts:
            alerts = [a for a in alerts if a.get('country') == code][:10]
        else:
            alerts = []

        # Risk breakdown
        risk_breakdown = self._get_country_risk_breakdown(code)

        # Données FMI (IFS + WEO) — tous pays
        imf_data = self._get_imf_data(code)

        # Données BRI (credit gap, REER, immobilier) — pays couverts
        bis_data = self._get_bis_data(code)

        # IDE entrant/sortant — World Bank
        fdi_data = self._get_fdi_data(code)

        # ── Enrichir macro avec données live IMF/BIS ──
        enriched = False
        if imf_data:
            # PIB growth → gdp_growth_pct (prévision courante)
            weo_gdp = imf_data.get('weo_gdp_growth', {})
            if weo_gdp.get('current') is not None:
                macro['gdp_growth_pct'] = round(float(weo_gdp['current']), 1)
                enriched = True
            if weo_gdp.get('next') is not None:
                macro['gdp_growth_next_pct'] = round(float(weo_gdp['next']), 1)
            # Inflation
            weo_infl = imf_data.get('weo_inflation', {})
            if weo_infl.get('current') is not None:
                macro['inflation'] = round(float(weo_infl['current']), 1)
                enriched = True
            # Current account
            weo_ca = imf_data.get('weo_current_account', {})
            if weo_ca.get('current') is not None:
                macro['current_account_pct'] = round(float(weo_ca['current']), 1)
        if bis_data:
            # Credit gap
            cg = bis_data.get('bis_credit_gap', {})
            if cg.get('value') is not None:
                macro['credit_gap'] = round(float(cg['value']), 1)
                enriched = True
            # REER
            reer = bis_data.get('bis_reer', {})
            if reer.get('value') is not None:
                macro['reer'] = round(float(reer['value']), 1)
            # Property prices
            pp = bis_data.get('bis_property_prices', {})
            if pp.get('value') is not None:
                macro['property_prices_idx'] = round(float(pp['value']), 1)
        if enriched:
            macro['_source'] = 'live'

        result = {
            **country_info,
            'risk': risk,
            'risk_source': risk_source,
            'risk_formula': assessment['formula'],
            'risk_breakdown': risk_breakdown,
            'macro': macro,
            'fred': fred_data,
            'imf': imf_data,
            'bis': bis_data,
            'fdi': fdi_data,
            'sector_scores': sector_scores,
            'exposed_assets': exposed_assets,
            'alerts': alerts,
        }

        self._redis_write(f'investo:country:{code}', result, ttl=3600)
        return result

    def _get_country_risk_breakdown(self, code):
        """Decomposition du risk score par indicateur."""
        breakdown = {'corruption': None, 'sanctions': None, 'conflicts': None, 'governance': None, 'energy_security': None}
        profile_data = self._security_profile(code)
        # Corruption : profil securite (Banque mondiale), sinon dernier score WGI en cache
        corruption = self._corruption_risk(code, profile_data)
        if corruption is not None:
            corruption_risk = round(corruption, 1)
            breakdown['corruption'] = corruption_risk
            # Gouvernance dérivée de CC.EST (WGI) — corrélation forte
            # Ajustement : governance = corruption ± 8 pts (bornée 0-100)
            breakdown['governance'] = round(max(0, min(100, corruption_risk * 0.9 + 5)), 1)
        # Sanctions : regimes en vigueur (meme valeur que dans le score de risque)
        breakdown['sanctions'] = self._sanctions_score(code)
        # Conflits : meme mesure que la composante du score de risque. L'ancien calcul (jeux
        # de donnees OCHA HDX x 2) restait vide : une cle en double dans le profil securite
        # remplacait le nombre par une liste.
        conflict = self._conflict_measure(code)
        if conflict is not None:
            breakdown['conflicts'] = round(conflict[0], 1)

        # ESI energy security
        try:
            esi_all = self._redis_read('energy:esi:all')
            if esi_all and isinstance(esi_all, dict):
                country_esi = esi_all.get(code)
                if country_esi is not None:
                    if isinstance(country_esi, dict):
                        breakdown['energy_security'] = round(max(0, min(100, float(country_esi.get('score', 50)))), 1)
                    else:
                        breakdown['energy_security'] = round(max(0, min(100, float(country_esi))), 1)
        except Exception as e:
            logger.debug("[INVESTO] Risk breakdown energy %s: %s", code, e)

        # Les indicateurs non renseignés restent None (pas de données inventées)
        return breakdown

    def _get_fred_snapshot(self, code):
        """Données FRED pour un pays (US principalement)."""
        if code != 'US':
            return {}
        try:
            # ctx.fred_connector n'est jamais assigne : meme resolution que le Macro Pulse
            fred = self._get_fred_connector()
            if not fred or not hasattr(fred, 'get_economic_snapshot'):
                return {}
            snapshot = fred.get_economic_snapshot()
            if snapshot and snapshot.get('indicators'):
                result = {}
                for sid, info in snapshot['indicators'].items():
                    result[sid] = {
                        'title': info.get('title', sid),
                        'value': info.get('value'),
                        'date': info.get('date'),
                        'units': info.get('units', ''),
                    }
                return result
        except Exception as e:
            logger.debug("[INVESTO] FRED snapshot: %s", e)
        return {}

    def _get_imf_data(self, code):
        """Donnees FMI (IFS + WEO) pour un pays — reserves, taux, CPI, previsions."""
        try:
            imf = self._get_imf_connector()
            if not imf:
                return {}
            result = {}

            # IFS : reserves, taux directeur, CPI
            macro = imf.get_country_macro(code)
            if macro:
                for key, data in macro.items():
                    result[f'imf_{key}'] = {
                        'label': data.get('label', key),
                        'value': data.get('latest_value'),
                        'date': data.get('latest_date'),
                        'unit': data.get('unit', ''),
                        'source': 'IMF IFS',
                    }

            # WEO : previsions
            weo = imf.get_weo_forecasts(code)
            if weo:
                for key in ('gdp_growth', 'inflation', 'current_account'):
                    if key in weo:
                        result[f'weo_{key}'] = {
                            'label': key.replace('_', ' ').title(),
                            'current': weo[key].get('current'),
                            'next': weo[key].get('next'),
                            'unit': weo[key].get('unit', '%'),
                            'source': 'IMF WEO',
                        }

            return result
        except Exception as e:
            logger.debug("[INVESTO] IMF data %s: %s", code, e)
            return {}

    def _get_bis_data(self, code):
        """Donnees BRI pour un pays — credit gap, REER, immobilier."""
        try:
            bis = self._get_bis_connector()
            if not bis:
                return {}
            result = {}
            macro = bis.get_country_macro_bis(code)
            if macro:
                for key, data in macro.items():
                    result[f'bis_{key}'] = {
                        'label': data.get('label', key),
                        'value': data.get('latest_value'),
                        'date': data.get('latest_date'),
                        'unit': data.get('unit', ''),
                        'description': data.get('description', ''),
                        'source': 'BIS',
                    }
            return result
        except Exception as e:
            logger.debug("[INVESTO] BIS data %s: %s", code, e)
            return {}

    def _get_imf_connector(self):
        """Lazy-load IMF connector avec Redis."""
        if getattr(self, '_imf_connector', None):
            return self._imf_connector
        try:
            from Flask.modules.economic.connectors.imf_connector import IMFConnector
            self._imf_connector = IMFConnector(redis_client=self._redis)
            return self._imf_connector
        except Exception as e:
            logger.debug("[INVESTO] IMF connector init: %s", e)
            return None

    def _get_bis_connector(self):
        """Lazy-load BIS connector avec Redis."""
        if getattr(self, '_bis_connector', None):
            return self._bis_connector
        try:
            from Flask.modules.economic.connectors.bis_connector import BISConnector
            self._bis_connector = BISConnector(redis_client=self._redis)
            return self._bis_connector
        except Exception as e:
            logger.debug("[INVESTO] BIS connector init: %s", e)
            return None

    def _get_akshare_connector(self):
        """Lazy-load AKShare connector."""
        if getattr(self, '_akshare_connector', None):
            return self._akshare_connector
        try:
            from Flask.modules.economic.connectors.akshare import AKShareConnector
            self._akshare_connector = AKShareConnector()
            return self._akshare_connector
        except Exception as e:
            logger.debug("[INVESTO] AKShare connector init: %s", e)
            return None

    def _get_fdi_data(self, code):
        """IDE entrant/sortant via World Bank API — historique 12 ans."""
        cache_key = f'investo:fdi:{code}'
        cached = self._redis_read(cache_key)
        if cached:
            return cached
        try:
            from flask import current_app
            wb = current_app.config.get('world_bank_connector')
            if not wb:
                return {}
            import requests
            base = "https://api.worldbank.org/v2"
            result = {}
            for key, indicator in [('inward', 'BX.KLT.DINV.CD.WD'), ('outward', 'BM.KLT.DINV.CD.WD')]:
                try:
                    resp = requests.get(
                        f"{base}/country/{code}/indicator/{indicator}",
                        params={'format': 'json', 'per_page': 12},
                        timeout=10
                    )
                    if resp.status_code != 200:
                        continue
                    data = resp.json()
                    if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list):
                        values = [d for d in data[1] if d.get('value') is not None]
                        values.sort(key=lambda x: int(x.get('date', 0)))
                        series = [round(v['value'] / 1e9, 1) for v in values]  # Convert to Md USD
                        latest = series[-1] if series else 0
                        result[key] = {'latest': latest, 'series': series}
                except Exception as e:
                    logger.debug("[INVESTO] FDI %s/%s: %s", code, key, e)
            if result:
                self._redis_write(cache_key, result, ttl=86400)
            return result
        except Exception as e:
            logger.debug("[INVESTO] FDI data %s: %s", code, e)
            return {}

    # ------------------------------------------------------------------ sector detail
    def get_sector_detail(self, sector_id, force=False):
        """Fiche secteur avec KPIs, ranking pays, assets, alertes.
        Utilise le cache board (countries/assets) pour eviter les appels API redondants.
        force=True (tache Beat) : recalcul puis ecrasement du cache."""
        cache = None if force else self._redis_read(f'investo:sector:{sector_id}')
        if cache:
            return cache

        sector_info = next((s for s in SECTORS if s['id'] == sector_id), None)
        if not sector_info:
            return None

        # Réutiliser le cache countries (déjà calculé par le board)
        cached_countries = self._redis_read('investo:countries')

        # Ranking pays par exposition sur ce secteur
        country_ranking = []
        heatmap = self._heatmap()
        for c in COUNTRIES:
            score = (heatmap.get(c['code']) or {}).get(sector_id)
            # Risque live si le cache l'a, sinon table de repli marquée « statique », sinon absent (avant : 50)
            risk, risk_source = RISK_FALLBACK.get(c['code']), 'statique'
            cc = next((x for x in (cached_countries or []) if x.get('code') == c['code']), None)
            if cc and isinstance(cc.get('risk'), (int, float)):
                risk, risk_source = cc['risk'], ('statique' if cc.get('risk_source') == 'fallback' else 'live')
            country_ranking.append({
                'code': c['code'],
                'label': c['label'],
                'flag': c['flag'],
                'score': score,
                'risk': risk,
                'risk_source': risk_source if risk is not None else None,
                'score_nature': 'STRUCTURELLE' if heatmap.get('_nature') == 'STRUCTURELLE' else None,
            })
        country_ranking.sort(key=lambda x: (x['score'] is not None, x['score'] or 0), reverse=True)

        # Assets du secteur — cache board (seule la liste complete est precalculee)
        cached_assets = [a for a in (self._redis_read('investo:assets:all') or [])
                         if isinstance(a, dict) and a.get('sector') == sector_id]
        # Si toujours pas de cache, construire sans appels yFinance
        if not cached_assets:
            cached_assets = []
            for cfg in self._load_registry_assets():
                if cfg['sector'] == sector_id:
                    hm = self._heatmap()
                    expo_scores = [hm.get(cc, {}).get(sector_id, 0) for cc in cfg.get('expo', [])]
                    cached_assets.append({
                        **cfg, 'price': None, 'chg': None, 'chg7d': None, 'spark': [],
                        'geoScore': round(sum(expo_scores) / len(expo_scores), 1) if expo_scores else None,
                    })

        # KPIs secteur
        scores = [cr['score'] for cr in country_ranking if cr['score'] > 0]
        avg_score = round(sum(scores) / max(len(scores), 1), 1) if scores else 0
        max_score = max(scores) if scores else 0

        # Volatilité depuis le cache assets (pas d'appel yFinance supplémentaire)
        changes = [abs(a.get('chg', 0)) for a in cached_assets if a.get('chg')]
        if changes:
            avg_chg = sum(changes) / len(changes)
            if avg_chg > 3:
                volatility = 'EXTREME'
            elif avg_chg > 1.5:
                volatility = 'HIGH'
            elif avg_chg > 0.5:
                volatility = 'MODERATE'
            else:
                volatility = 'LOW'
        else:
            volatility = 'N/A'

        # Alertes filtrées (utilise cache interne)
        alerts = self.get_alerts(sector=sector_id, limit=10)

        # Signaux faibles pour ce secteur (utilise cache interne)
        all_signals = self._redis_read('investo:weak_signals') or []
        sector_signal = next((s for s in all_signals if s.get('sector') == sector_id), None)

        result = {
            **sector_info,
            'description': SECTOR_DESCRIPTIONS.get(sector_id, ''),
            'kpis': {
                'avg_exposure': avg_score,
                'max_exposure': max_score,
                'nb_assets': len(cached_assets),
                'volatility': volatility,
            },
            'country_ranking': country_ranking,
            'assets': cached_assets,
            'alerts': alerts,
            'signal': sector_signal,
        }

        self._redis_write(f'investo:sector:{sector_id}', result, ttl=3600)
        return result

    # ------------------------------------------------------------------ risk history
    def get_risk_history(self, force=False):
        """Historique du risk index global (snapshots Redis quotidiens)."""
        cache = None if force else self._redis_read('investo:risk_history')
        if cache:
            return cache

        # Lire les snapshots quotidiens stockés par Beat
        snapshots = self._redis_read('investo:risk_snapshots') or []

        if snapshots and len(snapshots) >= 3:
            # Historique réel accumulé via snapshot_risk_daily, sur le panier de pays actuel
            history = same_basket_history(snapshots)
            self._redis_write('investo:risk_history', history, ttl=7200)
            return history

        # Pas assez de snapshots — retourner la valeur courante uniquement
        countries = self.get_countries()
        current_avg = sum(c.get('risk', 50) for c in countries) / max(len(countries), 1)
        history = [{
            'date': datetime.utcnow().strftime('%Y-%m-%d'),
            'value': round(current_avg, 1),
            'synthetic': True,
        }]

        self._redis_write('investo:risk_history', history, ttl=7200)
        return history

    def snapshot_risk_daily(self):
        """Stocke un snapshot quotidien du risk index moyen + par pays.
        Appelé par Beat 1x/jour — accumule dans Redis (max 180 jours)."""
        countries = self.get_countries()
        current_avg = sum(c.get('risk', 50) for c in countries) / max(len(countries), 1)
        today = datetime.utcnow().strftime('%Y-%m-%d')

        # Snapshot global
        snapshots = self._redis_read('investo:risk_snapshots') or []
        entry = {
            'date': today,
            'value': round(current_avg, 1),
            'by_country': {c['code']: c.get('risk', 50) for c in countries},
        }
        if snapshots and snapshots[-1].get('date') == today:
            snapshots[-1] = entry
        else:
            snapshots.append(entry)
        snapshots = snapshots[-180:]
        self._redis_write('investo:risk_snapshots', snapshots, ttl=86400 * 200)
        return snapshots

    # ------------------------------------------------------------------ asset detail
    def get_asset_detail(self, ticker):
        """Fiche actif avec prix, historique, geo exposure, alertes.

        Prix / variation inconnus : None (et non 0, affiche comme une vraie cotation).
        """
        ticker = (ticker or '').strip().upper()
        self._touch_tickers([ticker])
        cache = self._redis_read(f'investo:asset:{ticker}')
        if cache:
            return cache

        # Config de l'actif
        all_configs = self._load_registry_assets()
        cfg = next((a for a in all_configs if (a.get('ticker') or '').upper() == ticker), None)
        is_crypto = ticker.upper() in [c.upper() for c in CRYPTO_IDS] or (
            ticker.upper() in ['BTC', 'ETH', 'BITCOIN', 'ETHEREUM'])

        # Prix actuel depuis le cache board
        cached_assets = self._redis_read('investo:assets:all') or []
        cached = next((a for a in cached_assets if (a.get('ticker') or '').upper() == ticker), None)

        price = None
        chg = None
        name = ticker
        ccy = ''
        profile = None
        sector = 'unknown'
        cls = 'unknown'
        expo = []
        geo_score = 0

        if cached:
            price = cached.get('price')
            chg = cached.get('chg')
            name = cached.get('name') or ticker
            sector = cached.get('sector') or 'unknown'
            cls = cached.get('cls') or 'unknown'
            expo = list(cached.get('expo') or [])
            geo_score = cached.get('geoScore') or 0
            ccy = cached.get('ccy') or ''
        elif cfg:
            name = cfg.get('name') or ticker
            sector = cfg.get('sector') or 'unknown'
            cls = cfg.get('cls') or 'unknown'
            # Copie : en mode fresh-install, cfg['expo'] est une liste d'ASSETS_CONFIG
            expo = list(cfg.get('expo') or [])
            ccy = cfg.get('ccy') or ''
            # Tenter yFinance pour le prix
            yf = self._get_yfinance()
            if yf:
                try:
                    data = yf.get_any_symbol_price(ticker)
                    if data.get('success'):
                        price = data.get('current_price')
                        chg = data.get('change_percent')
                except Exception:
                    pass
        elif not is_crypto:
            # Ticker hors-registre : construire fiche depuis profil yFinance (Redis)
            profile = self._redis_read(f'ticker:profile:{ticker}')
            if not isinstance(profile, dict):
                profile = None
            if not profile:
                # Pas de profil cache — tenter un fetch prix minimal
                yf = self._get_yfinance()
                if yf:
                    try:
                        data = yf.get_any_symbol_price(ticker)
                        if data.get('success'):
                            price = data.get('current_price')
                            chg = data.get('change_percent')
                            name = data.get('name') or ticker
                    except Exception:
                        pass
            else:
                fund = profile.get('fundamentals', {})
                name = fund.get('name') or ticker
                ccy = fund.get('currency') or ''
                price_data = profile.get('price', {}) or {}
                price = price_data.get('current')
                chg = price_data.get('change_percent')
                # Mapper le secteur yFinance vers nos secteurs Investo
                yf_sector = (fund.get('sector') or '').lower()
                yf_industry = (fund.get('industry') or '').lower()
                sector = self._map_yf_sector(yf_sector, yf_industry)
                cls = self._map_yf_cls(fund.get('quote_type', ''))
                # Mapper le pays vers un code ISO pour l'exposition
                yf_country = fund.get('country', '')
                cc = self._map_yf_country(yf_country)
                if cc:
                    expo = [cc]

        # Pays d'exposition et explication du score (Investo-mètre, 20/12/2026 ; fiche HONA : 57,2 sans explication).
        # Pays comptés dans le score : l'exposition déclarée (siège social, registre ou profil Yahoo) et les pays des
        # filiales connues de Wikidata, comme le tableau et la méthodologie (geoScore = moyenne des cases pays ×
        # secteur). Les autres pays rattachés (maison mère, actionnaires Wikidata ; détenteurs institutionnels ;
        # déclarants 13F) sont montrés avec leur provenance, sans entrer dans le score.
        base_source = 'registre' if (cached or cfg) else ('profil Yahoo' if profile else None)
        if not expo and cfg and cfg.get('expo'):
            expo = list(cfg.get('expo'))          # registre classé depuis le dernier calcul du tableau
            base_source = 'registre'
        counted = [c for c in expo if isinstance(c, str) and re.fullmatch(r'[A-Z]{2}', c)]
        sources = {cc: [f"siège social ({base_source})" if base_source else 'siège social'] for cc in counted}
        # Filiales (Wikidata) : comptées avec le siège (décision de l'auteur du 20/12/2026), un pays une seule fois
        subsidiaries = self._subsidiary_countries(ticker)
        for cc, names in subsidiaries.items():
            sources.setdefault(cc, []).append('filiale (Wikidata) : ' + ', '.join(n for n in names[:3] if n))
            if cc not in counted:
                counted.append(cc)

        def _link(cc, label):
            if isinstance(cc, str) and re.fullmatch(r'[A-Z]{2}', cc):
                lst = sources.setdefault(cc, [])
                if label not in lst:
                    lst.append(label)

        sc_cache = self._redis_read(f'investo:supplychain:{ticker}')
        if sc_cache and isinstance(sc_cache, dict):
            relation_of = {}
            for e in sc_cache.get('edges') or []:
                if not isinstance(e, dict):
                    continue
                if e.get('target') == ticker:
                    relation_of[e.get('source')] = e.get('relation')
                elif e.get('source') == ticker:
                    relation_of[e.get('target')] = e.get('relation')
            labels = {'parent': 'maison mère (Wikidata)', 'subsidiary': 'filiale (Wikidata)',
                      'owner': 'actionnaire (Wikidata)'}
            for sn in sc_cache.get('nodes') or []:
                if isinstance(sn, dict) and sn.get('country') and sn.get('id') != ticker:
                    rel = relation_of.get(sn.get('id'))
                    if rel == 'subsidiary' and sn['country'] in subsidiaries:
                        continue                  # déjà compté (_subsidiary_countries), avec le nom de la filiale
                    _link(sn['country'], labels.get(rel, "chaîne d'approvisionnement"))
        for hc in self._resolve_holder_countries(ticker):
            _link(hc, 'détenteur institutionnel (pays du gérant)')
        for sc in self._resolve_13f_exposure(ticker):
            _link(sc, 'déclarant 13F (SEC)')

        # Ordre : pays comptés, puis les autres ; au plus 8 (les pays comptés d'abord, jamais coupés)
        others = [c for c in sources if c not in counted]
        expo = counted + others[:max(0, 8 - len(counted))]

        # Historique prix (cache dédié, rempli par Celery)
        history = self._redis_read(f'investo:history:{ticker}')
        if not history:
            history = self._fetch_price_history(ticker)
            if history:
                self._redis_write(f'investo:history:{ticker}', history, ttl=7200)

        # Pays exposés : risque, sanctions, et case pays × secteur avec sa décomposition
        exposed_countries = []
        cached_countries = self._redis_read('investo:countries') or []
        country_data_map = {c.get('code', ''): c for c in cached_countries if c.get('code')}
        heatmap = self._heatmap()
        omega = heatmap.get('_omega') if isinstance(heatmap.get('_omega'), dict) else {}
        omega_factor = omega.get('factor') if isinstance(omega.get('factor'), (int, float)) else None
        for cc in expo:
            country_info = next((c for c in COUNTRIES if c['code'] == cc), None)
            cr = country_data_map.get(cc, {})
            live = isinstance(cr.get('risk'), (int, float)) and cr.get('risk_source') != 'fallback'
            risk_val = cr['risk'] if live else RISK_FALLBACK.get(cc)        # avant : 50 pour un pays inconnu
            row = heatmap.get(cc) if isinstance(heatmap.get(cc), dict) else {}
            cell = row.get(sector) if isinstance(row.get(sector), (int, float)) else None
            base = (HEATMAP_BASE.get(cc) or {}).get(sector)
            static_row = bool(row.get('_static')) or not live
            entry = {
                'code': cc,
                'label': country_info['label'] if country_info else cc,
                'flag': country_info['flag'] if country_info else cc,
                'risk': risk_val,
                'risk_source': 'live' if live else ('statique' if risk_val is not None else None),
                'sector_score': cell,
                'counted': cc in counted,
                'sources': sources.get(cc, []),
                'cell': {
                    'base': base,                 # valeur de référence structurelle (écrite dans le code)
                    'risk_factor': round(0.6 + 0.4 * risk_val / 100, 3) if (live and not row.get('_static')) else None,
                    'omega_factor': omega_factor,
                    'static': static_row,
                } if cell is not None else None,
            }
            regime_count = self._SANCTIONED_COUNTRIES.get(cc, 0)
            if regime_count:
                entry['sanctioned'] = True
                entry['regime_count'] = regime_count
            breakdown = cr.get('risk_breakdown')
            if breakdown:
                entry['risk_breakdown'] = breakdown
            exposed_countries.append(entry)

        # Score : moyenne des cases pays × secteur des pays comptés (formule de la méthodologie, § 5.5). Avant : le
        # score du tableau, ou à défaut une formule mixte non documentée (carte 0,4 + risque 0,4 + sanctions) calculée
        # sur tous les pays rattachés, détenteurs compris.
        cells = [e['sector_score'] for e in exposed_countries if e['counted'] and e['sector_score'] is not None]
        if sector in self._VALID_SECTORS and cells:
            geo_score = round(sum(cells) / len(cells), 1)
        else:
            geo_score = None                    # pays d'exposition inconnu ou secteur hors carte : pas de score, et non 0
        sector_label = next((x['label'] for x in SECTORS if x['id'] == sector), sector)
        geo_explain = {
            'method': 'moyenne des cases pays × secteur des pays comptés (siège social et filiales), un pays une fois',
            'sector': sector,
            'sector_label': sector_label,
            'counted': [e['code'] for e in exposed_countries if e['counted']],
            'counted_with_cell': len(cells),
            'omega': {'factor': omega_factor, 'risk_level': omega.get('risk_level')},
            'heatmap_enriched': bool(heatmap.get('_enriched')),
            'score': geo_score,
        }

        # Alertes liées au secteur
        cached_alerts = self._redis_read('investo:alerts') or []
        related_alerts = [a for a in cached_alerts if a.get('sector') == sector][:5]

        # Actifs du même secteur (pour comparaison)
        peers = [a for a in cached_assets if a.get('sector') == sector and a.get('ticker') != ticker][:5]

        # Presse : liste d'articles et barre de sentiment issues du meme moteur
        press_data = self.get_asset_press(ticker, name)
        sentiment = press_data.get('sentiment')

        # Calculer chg7d et spark depuis l'historique
        chg7d = 0
        spark = []
        if history and len(history) > 5:
            closes = [h['close'] for h in history
                      if isinstance(h.get('close'), (int, float)) and math.isfinite(h['close']) and h['close'] > 0]
            spark = closes[-30:] if len(closes) >= 30 else closes
            if len(closes) >= 6:
                price_now = closes[-1]
                price_7d = closes[-6]
                if price_7d > 0:
                    chg7d = round((price_now - price_7d) / price_7d * 100, 2)

        result = {
            'ticker': ticker,
            'name': name,
            'cls': cls,
            'sector': sector,
            'price': price,
            'ccy': ccy,
            'chg': chg,
            'chg7d': chg7d,
            'geoScore': geo_score,
            'expo': expo,
            'spark': spark,
            'exposed_countries': exposed_countries,
            'geo_explain': geo_explain,
            'history': history or [],
            'alerts': related_alerts,
            'peers': peers,
            'sentiment': sentiment,
            'press': {k: press_data.get(k) for k in ('articles', 'terms', 'count_30d', 'count_total')},
        }

        # Fiche sans aucune source (ni board, ni registre, ni profil, ni prix) :
        # cache court, pour ne pas figer 30 min un ticker qu'on vient d'enregistrer
        known = bool(cached or cfg or profile or price is not None or is_crypto)
        result['unknown'] = not known
        # Action ou ETF sans pays encore classé (classification en cours à la sélection) : cache court, pour que les
        # pays apparaissent dès que le registre les a (avant : 30 min, après un tableau recalculé chaque heure)
        pending_expo = not counted and cls in ('stock', 'etf')
        self._redis_write(f'investo:asset:{ticker}', result, ttl=1800 if (known and not pending_expo) else 120)
        return result

    def _fetch_price_history(self, ticker):
        """Récupère l'historique de prix 3 mois via yFinance (OHLCV complet).
        Fallback: ticker_history_{TICKER} du bootstrap (1 an, derniers 90j)."""
        # 1. Essayer le cache bootstrap (OHLCV complet, stocke par ticker_tasks)
        bootstrap = self._redis_read(f'ticker_history_{ticker}')
        if bootstrap and isinstance(bootstrap, dict) and bootstrap.get('records'):
            records = [r for r in bootstrap['records'][-90:]  # derniers 90 jours
                       if isinstance(r, dict) and isinstance(r.get('close'), (int, float))
                       and math.isfinite(r['close'])]
            if len(records) > 5:
                return records

        # 2. Sinon, appel yFinance direct avec OHLCV complet
        yf = self._get_yfinance()
        if not yf or not hasattr(yf, 'get_historical_data'):
            return []
        try:
            data = yf.get_historical_data(ticker, period='3mo', timeout=15)
            if data.get('success') and data.get('data'):
                def _num(v):
                    # yFinance renvoie parfois NaN : servi tel quel, il rend le JSON invalide
                    return round(v, 4) if isinstance(v, (int, float)) and math.isfinite(v) else None
                return [{'date': d['date'],
                         'open': _num(d.get('open')),
                         'high': _num(d.get('high')),
                         'low': _num(d.get('low')),
                         'close': _num(d.get('close')),
                         'volume': d.get('volume') if isinstance(d.get('volume'), (int, float))
                         and math.isfinite(d.get('volume')) else 0}
                        for d in data['data'] if _num(d.get('close'))]
        except Exception as e:
            logger.debug("[INVESTO] History %s: %s", ticker, e)
        return []

    # ------------------------------------------------------------------ supply chain graph
    # Secteurs non-matieres : graphe corporate Wikidata (dynamique, pas de chaine materielle)
    _NON_MATERIAL_SECTORS = {'finance', 'real_estate', 'telecom', 'consumer', 'industrial', 'tech'}

    def _resolve_ticker_sector(self, ticker):
        """Resout le secteur Investo d'un ticker SANS appel yFinance live.

        1. Registre Redis economic:ticker_meta:{ticker} (champ 'sector' classifie)
        2. Fallback : profil cache ticker:profile:{ticker} → _map_yf_sector
        Retourne le secteur Investo ou 'other'.
        """
        try:
            tk = (ticker or '').upper()
            # 1. Registre (classification auto/manuelle deja faite par bootstrap)
            if self._redis:
                meta = self._redis.hgetall(f'economic:ticker_meta:{tk}') or {}
                sector = meta.get('sector') or meta.get(b'sector')
                if isinstance(sector, bytes):
                    sector = sector.decode()
                if sector and sector != 'other':
                    return sector
            # 2. Profil yFinance cache
            profile = self._redis_read(f'ticker:profile:{tk}')
            if profile and isinstance(profile, dict):
                fund = profile.get('fundamentals') or profile
                yf_sector = fund.get('sector') or ''
                yf_industry = fund.get('industry') or ''
                mapped = self._map_yf_sector(yf_sector, yf_industry)
                if mapped and mapped != 'unknown':
                    return mapped
        except Exception as e:
            logger.debug("[INVESTO] _resolve_ticker_sector(%s): %s", ticker, e)
        return 'other'

    def _ticker_display_name(self, ticker):
        """Nom d'entreprise du ticker (registre, puis profil yFinance cache)."""
        tk = (ticker or '').upper()
        try:
            if self._redis:
                name = self._redis.hget(f'economic:ticker_meta:{tk}', 'name')
                if isinstance(name, bytes):
                    name = name.decode()
                if name and name.upper() != tk:
                    return name
            profile = self._redis_read(f'ticker:profile:{tk}')
            if isinstance(profile, dict):
                fund = profile.get('fundamentals') or profile
                name = fund.get('name') or fund.get('longName') or fund.get('shortName')
                if name:
                    return name
        except Exception as e:
            logger.debug("[INVESTO] _ticker_display_name(%s): %s", ticker, e)
        return ticker

    def _identity_incomplete(self, ticker, sector):
        """Secteur ou nom encore inconnus (profil / classification pas encore
        arrives) : le graphe doit etre recalcule vite, pas fige 1h."""
        return sector == 'other' or self._ticker_display_name(ticker).upper() == (ticker or '').upper()

    def _sector_peers(self, ticker, sector, limit=8):
        """Pairs du meme secteur Investo, tires du registre dynamique."""
        if not sector or sector == 'other':
            return []
        tk_upper = (ticker or '').upper()
        peers = []
        for entry in self._load_registry_assets():
            ptk = entry.get('ticker', '')
            if not ptk or ptk.upper() == tk_upper:
                continue
            cls = entry.get('cls') or ''
            if not cls and not ptk.startswith('^') and not ptk.endswith(('=X', '=F')):
                cls = 'stock'
            if cls not in ('stock', 'etf', 'etf_strategic'):
                continue
            if entry.get('sector') != sector:
                continue
            expo = entry.get('expo') or []
            if isinstance(expo, str):
                try:
                    expo = json.loads(expo)
                except Exception:
                    expo = []
            name = entry.get('name') or ptk
            if name.upper() == ptk.upper():
                name = self._ticker_display_name(ptk)
            peers.append({
                'id': ptk, 'name': name, 'ticker': ptk, 'layer': 3,
                'country': expo[0] if expo else '', 'market_cap': 'mid',
                'materials': [], 'tension_score': 0, 'bottleneck': '',
                'is_current': False, 'source': 'sector_peer',
            })
        peers.sort(key=lambda p: 0 if p['name'] != p['ticker'] else 1)
        return peers[:limit]

    def get_supply_chain_graph(self, ticker):
        """Graphe supply-chain pour un ticker : noeuds, edges, tensions."""
        ticker = (ticker or '').strip().upper()
        cache_key = f'investo:supplychain:{ticker}'
        cached = self._redis_read(cache_key)
        if cached:
            return cached

        try:
            from Flask.fluxStrategiques.materials.actors_criticality import ACTORS_CRITICALITY
            from Flask.fluxStrategiques.materials.dependency_chains import DEPENDENCY_CHAINS
        except ImportError:
            logger.debug("[INVESTO] supply-chain: imports indisponibles")
            return {'success': True, 'ticker': ticker, 'limited': True,
                    'nodes': [], 'edges': [], 'tensions': {}, 'lsi': None}

        try:
            from Flask.modules.tradebot.config import STRATEGIC_PRODUCERS, MATERIAL_TO_SECTOR
        except ImportError:
            STRATEGIC_PRODUCERS = {}
            MATERIAL_TO_SECTOR = {}

        # ETF proxies (pour layer financier)
        etf_proxies = {}
        try:
            from Flask.fluxStrategiques.materials.critical_minerals import CRITICAL_MINERALS_CATALOG
            for mat_code, info in CRITICAL_MINERALS_CATALOG.items():
                for proxy in info.get('yfinance_proxies', []):
                    etf_proxies.setdefault(proxy, []).append(mat_code)
        except ImportError:
            pass

        tk_upper = ticker.upper()

        # Secteur Investo du ticker (registre ou profil cache — jamais yFinance live)
        sector = self._resolve_ticker_sector(ticker)

        # --- Step 1 : reverse-lookup ticker → materiaux ---
        ticker_materials = []  # [(material_code, role)]
        for mat_code, actors in ACTORS_CRITICALITY.items():
            for actor in actors:
                yf = (actor.get('ticker_yf') or '').upper()
                if yf and yf == tk_upper:
                    ticker_materials.append((mat_code, actor['role']))

        # Check ETF proxies
        asset_type = 'goods_producer'
        if not ticker_materials and tk_upper in etf_proxies:
            for mat_code in etf_proxies[tk_upper]:
                ticker_materials.append((mat_code, 'financial'))
            asset_type = 'financial_instrument'

        # Fallback : chercher dans STRATEGIC_PRODUCERS
        _sector_fallback = None
        if not ticker_materials:
            for sp_sector, tickers_list in STRATEGIC_PRODUCERS.items():
                if ticker in tickers_list or tk_upper in [t.upper() for t in tickers_list]:
                    _sector_fallback = sp_sector
                    # Trouver les materiaux du secteur
                    for mat, sec in MATERIAL_TO_SECTOR.items():
                        if sec == sp_sector:
                            ticker_materials.append((mat, 'end_user'))
                    if ticker_materials:
                        break

        if sector == 'other' and _sector_fallback:
            sector = _sector_fallback
        if sector == 'other' and ticker_materials:
            mat_sectors = [MATERIAL_TO_SECTOR.get(m) for m, _ in ticker_materials]
            mat_sectors = [s for s in mat_sectors if s]
            if mat_sectors:
                # sorted : departage stable entre workers (l'ordre d'un set varie)
                sector = max(sorted(set(mat_sectors)), key=mat_sectors.count)

        # Fallback ultime : secteur sans materiaux → graphe de pairs du secteur
        if not ticker_materials and _sector_fallback:
            ticker_materials = [('_SECTOR_' + _sector_fallback.upper(), 'producer')]

        # Sans materiau statique : graphe corporatif (Wikidata si dispo)
        # + pairs sectoriels du registre + presse + chaines causales du secteur
        if not ticker_materials:
            wiki_relations = self._fetch_wikidata_relations(ticker) or []
            nodes_map = {ticker: {
                'id': ticker, 'name': self._ticker_display_name(ticker), 'ticker': ticker,
                'layer': 2, 'country': '', 'market_cap': 'large',
                'materials': [], 'tension_score': 0, 'bottleneck': '',
                'is_current': True, 'source': 'registry'
            }}
            edges = []
            for rel in wiki_relations:
                rel_tk = rel.get('ticker', '')
                rel_id = rel_tk or rel['wikidata_id']
                if not rel_id:
                    continue
                layer = {'parent': 3, 'subsidiary': 1, 'owner': 3,
                         'product': 2}.get(rel['relation'], 0)
                if rel_id not in nodes_map:
                    nodes_map[rel_id] = {
                        'id': rel_id, 'name': rel['name'], 'ticker': rel_tk,
                        'layer': layer, 'country': rel.get('country', ''),
                        'market_cap': 'mid', 'materials': [],
                        'tension_score': 0, 'bottleneck': '',
                        'is_current': False, 'source': 'wikidata'
                    }
                if rel['relation'] in ('subsidiary', 'product'):
                    edges.append({'source': ticker, 'target': rel_id,
                                  'material': '_WIKI', 'criticality': 40,
                                  'relation': rel['relation']})
                else:
                    edges.append({'source': rel_id, 'target': ticker,
                                  'material': '_WIKI', 'criticality': 40,
                                  'relation': rel['relation']})

            # LSI global (disponible pour tous)
            lsi_data = self._redis_read('economic:logistics_stress:signals')
            lsi = None
            if lsi_data and isinstance(lsi_data, dict):
                lsi = {'score': lsi_data.get('score', 0), 'level': lsi_data.get('level', 'FLUIDE')}
            freight = self._freight_reading()

            nodes = list(nodes_map.values())
            peers = self._sector_peers(ticker, sector)

            cooccurrences = self._get_rss_cooccurrences(ticker, nodes + peers, sector)
            causal_chains = self._get_sector_causal_chains(sector, [], tension_score=0)

            result = {
                'success': True, 'ticker': ticker, 'asset_type': 'corporate',
                'sector': sector,
                'materials': [], 'nodes': nodes, 'edges': edges,
                'sector_peers': peers,
                'tensions': {}, 'lsi': lsi, 'freight': freight,
                'limited': not (wiki_relations or peers or cooccurrences or causal_chains),
                'wiki_enriched': bool(wiki_relations), 'wiki_only': True,
                'cooccurrences': cooccurrences,
                'causal_chains': causal_chains,
            }
            result['provisional'] = self._identity_incomplete(ticker, sector)
            self._redis_write(cache_key, result, ttl=300 if result['provisional'] else 3600)
            return result

        # Determiner asset_type depuis le role
        roles_found = set(r for _, r in ticker_materials)
        if 'financial' in roles_found:
            asset_type = 'financial_instrument'
        elif roles_found & {'producer', 'refiner'}:
            asset_type = 'goods_producer'
        elif roles_found & {'transformer', 'end_user'}:
            asset_type = 'goods_producer'

        # --- Step 2 : collecter les materiaux uniques ---
        # Ordre de premiere apparition (deterministe) : list(set(...)) choisissait
        # des materiaux differents selon le worker (hash randomise)
        materials = list(dict.fromkeys(m for m, _ in ticker_materials))
        # Limiter a 3 materiaux max pour ne pas surcharger le graphe
        materials = materials[:3]

        # --- Step 3 : construire noeuds + edges ---
        ROLE_LAYER = {'producer': 0, 'refiner': 1, 'transformer': 2, 'end_user': 3, 'financial': 4}
        nodes_map = {}  # ticker_yf -> node dict
        edges = []

        # Identifier le secteur du ticker pour le fallback pairs
        ticker_sector = None
        for sec, tks in STRATEGIC_PRODUCERS.items():
            if ticker in tks or tk_upper in [t.upper() for t in tks]:
                ticker_sector = sec
                break

        for mat_code in materials:
            actors = ACTORS_CRITICALITY.get(mat_code, [])
            chain = DEPENDENCY_CHAINS.get(mat_code, {})
            bottleneck = chain.get('bottleneck_type', '').replace('BOTTLENECK_', '')
            criticality = chain.get('criticality_score', 50)

            # Collecter acteurs avec ticker yFinance
            mat_actors_by_layer = {}  # layer -> [actor]
            for actor in actors:
                yf = actor.get('ticker_yf')
                if not yf:
                    continue
                layer = ROLE_LAYER.get(actor['role'], 3)
                mat_actors_by_layer.setdefault(layer, []).append(actor)

                # Ajouter/mettre a jour le noeud
                if yf not in nodes_map:
                    nodes_map[yf] = {
                        'id': yf, 'name': actor['name'], 'ticker': yf,
                        'layer': layer, 'country': actor.get('country', ''),
                        'market_cap': actor.get('market_cap', 'mid'),
                        'materials': [mat_code], 'tension_score': 0,
                        'bottleneck': bottleneck,
                        'is_current': yf.upper() == tk_upper
                    }
                else:
                    if mat_code not in nodes_map[yf]['materials']:
                        nodes_map[yf]['materials'].append(mat_code)

            # Fallback secteur : si pas d'acteurs materiaux, utiliser STRATEGIC_PRODUCERS comme pairs
            if not actors and ticker_sector:
                peers = STRATEGIC_PRODUCERS.get(ticker_sector, [])
                for peer_tk in peers:
                    mat_actors_by_layer.setdefault(0, []).append(
                        {'ticker_yf': peer_tk, 'role': 'producer'})
                    if peer_tk not in nodes_map:
                        nodes_map[peer_tk] = {
                            'id': peer_tk, 'name': peer_tk, 'ticker': peer_tk,
                            'layer': 0, 'country': '',
                            'market_cap': 'large',
                            'materials': [mat_code], 'tension_score': 0,
                            'bottleneck': bottleneck,
                            'is_current': peer_tk.upper() == tk_upper
                        }
                    elif mat_code not in nodes_map[peer_tk]['materials']:
                        nodes_map[peer_tk]['materials'].append(mat_code)

            # Ajouter ETF proxies comme layer financier
            try:
                from Flask.fluxStrategiques.materials.critical_minerals import CRITICAL_MINERALS_CATALOG
                cat = CRITICAL_MINERALS_CATALOG.get(mat_code, {})
                for proxy_tk in cat.get('yfinance_proxies', []):
                    if proxy_tk not in nodes_map:
                        nodes_map[proxy_tk] = {
                            'id': proxy_tk, 'name': proxy_tk + ' ETF', 'ticker': proxy_tk,
                            'layer': 4, 'country': 'US', 'market_cap': 'mid',
                            'materials': [mat_code], 'tension_score': 0,
                            'bottleneck': bottleneck,
                            'is_current': proxy_tk.upper() == tk_upper
                        }
                    elif mat_code not in nodes_map[proxy_tk]['materials']:
                        nodes_map[proxy_tk]['materials'].append(mat_code)
                    mat_actors_by_layer.setdefault(4, []).append(
                        {'ticker_yf': proxy_tk, 'role': 'financial'})
            except ImportError:
                pass

            # Construire edges entre couches adjacentes
            sorted_layers = sorted(mat_actors_by_layer.keys())
            for i in range(len(sorted_layers) - 1):
                src_layer = sorted_layers[i]
                tgt_layer = sorted_layers[i + 1]
                sources = mat_actors_by_layer[src_layer]
                targets = mat_actors_by_layer[tgt_layer]
                # Limiter : max 3 sources x 3 targets par lien
                for src in sources[:3]:
                    src_tk = src.get('ticker_yf')
                    if not src_tk:
                        continue
                    for tgt in targets[:3]:
                        tgt_tk = tgt.get('ticker_yf')
                        if not tgt_tk or src_tk == tgt_tk:
                            continue
                        edges.append({
                            'source': src_tk, 'target': tgt_tk,
                            'material': mat_code, 'criticality': criticality
                        })

        # --- Step 4 : enrichir tensions depuis Redis ---
        tensions = {}
        for mat_code in materials:
            risk_data = self._redis_read(f'flux:risk:{mat_code}:EU27')
            chain = DEPENDENCY_CHAINS.get(mat_code, {})
            risk_score = 50  # default
            if risk_data and isinstance(risk_data, dict):
                risk_score = risk_data.get('risk_score', risk_data.get('score', 50))
            tensions[mat_code] = {
                'risk_score': risk_score,
                'hhi_mining': chain.get('mining', {}).get('hhi', 0),
                'hhi_refining': chain.get('refining', {}).get('hhi', 0),
                'bottleneck': chain.get('bottleneck_type', '').replace('BOTTLENECK_', ''),
                'criticality': chain.get('criticality_score', 50)
            }

        # Attacher tension_score aux noeuds
        for node in nodes_map.values():
            scores = [tensions.get(m, {}).get('risk_score', 50) for m in node['materials']]
            node['tension_score'] = round(sum(scores) / len(scores)) if scores else 50

        # LSI global
        lsi_data = self._redis_read('economic:logistics_stress:signals')
        lsi = None
        if lsi_data and isinstance(lsi_data, dict):
            lsi = {'score': lsi_data.get('score', 0), 'level': lsi_data.get('level', 'FLUIDE')}
        freight = self._freight_reading()

        # --- Step 5 : enrichissement Wikidata (relations dynamiques) ---
        wiki_relations = self._fetch_wikidata_relations(ticker)
        wiki_edges = []
        if wiki_relations:
            for rel in wiki_relations:
                rel_tk = rel.get('ticker', '')
                rel_id = rel_tk or rel['wikidata_id']
                # Ajouter le noeud si nouveau
                if rel_id and rel_id not in nodes_map:
                    layer = {'parent': 3, 'subsidiary': 1, 'owner': 3,
                             'product': 2}.get(rel['relation'], 0)
                    nodes_map[rel_id] = {
                        'id': rel_id, 'name': rel['name'], 'ticker': rel_tk,
                        'layer': layer, 'country': rel.get('country', ''),
                        'market_cap': 'mid', 'materials': [],
                        'tension_score': 0, 'bottleneck': '',
                        'is_current': False, 'source': 'wikidata'
                    }
                # Creer l'edge
                if rel_id:
                    if rel['relation'] in ('subsidiary', 'product'):
                        wiki_edges.append({
                            'source': ticker, 'target': rel_id,
                            'material': '_WIKI', 'criticality': 40,
                            'relation': rel['relation']
                        })
                    else:
                        wiki_edges.append({
                            'source': rel_id, 'target': ticker,
                            'material': '_WIKI', 'criticality': 40,
                            'relation': rel['relation']
                        })
            edges.extend(wiki_edges)

        # Le ticker consulte n'est pas toujours un acteur des materiaux retenus
        # (ex. repli sur 3 materiaux du secteur) : noeud courant garanti, sinon
        # les edges Wikidata pointaient vers un noeud inexistant
        if not any(n.get('is_current') for n in nodes_map.values()):
            nodes_map[ticker] = {
                'id': ticker, 'name': self._ticker_display_name(ticker), 'ticker': ticker,
                'layer': 3, 'country': '', 'market_cap': 'mid',
                'materials': list(materials), 'tension_score': 0, 'bottleneck': '',
                'is_current': True, 'source': 'registry',
            }
            scores = [tensions.get(m, {}).get('risk_score', 50) for m in materials]
            nodes_map[ticker]['tension_score'] = round(sum(scores) / len(scores)) if scores else 50

        nodes = list(nodes_map.values())
        # Pairs STRATEGIC_PRODUCERS inseres avec name=ticker : vrai nom depuis le registre
        for node in nodes:
            if node.get('ticker') and node.get('name', '').upper() == node['ticker'].upper():
                node['name'] = self._ticker_display_name(node['ticker'])

        # Enrichissements RSS co-occurrences + chaines causales Boyer
        avg_tension = 0
        if tensions:
            t_scores = [v.get('risk_score', 50) for v in tensions.values()]
            avg_tension = round(sum(t_scores) / len(t_scores)) if t_scores else 50
        cooccurrences = self._get_rss_cooccurrences(ticker, nodes, sector)
        causal_chains = self._get_sector_causal_chains(sector, materials, tension_score=avg_tension)

        result = {
            'success': True, 'ticker': ticker, 'asset_type': asset_type,
            'sector': sector,
            'materials': materials, 'nodes': nodes, 'edges': edges,
            'tensions': tensions, 'lsi': lsi, 'freight': freight, 'limited': False,
            'wiki_enriched': len(wiki_edges) > 0,
            'cooccurrences': cooccurrences,
            'causal_chains': causal_chains,
        }
        result['provisional'] = self._identity_incomplete(ticker, sector)
        self._redis_write(cache_key, result, ttl=300 if result['provisional'] else 3600)
        return result

    # ------------------------------------------------------------------ causal graph (OMEGA-style 3D)

    def get_causal_graph(self, ticker):
        """Construit un graphe causal fusionne pour le ticker : chaines causales + supply chain + RSS events.

        Retourne un payload OMEGA-compatible {nodes, links, link_visuals, tension_summary}
        pour rendu 3d-force-graph dans le detail ticker.
        """
        ticker = (ticker or '').strip().upper()
        cache_key = 'investo:causalgraph:%s' % ticker
        cached = self._redis_read(cache_key)
        if cached:
            return cached

        # Reutiliser le supply chain graph (deja cache 3600s)
        sc = self.get_supply_chain_graph(ticker)
        if not sc or not sc.get('success'):
            return {'success': False, 'nodes': [], 'links': [], 'error': 'no_supply_chain'}

        sector = sc.get('sector', '')
        materials = sc.get('materials', [])
        tensions = sc.get('tensions', {})
        sc_nodes = sc.get('nodes', [])
        sc_edges = sc.get('edges', [])
        cooccurrences = sc.get('cooccurrences', [])
        causal_chains = sc.get('causal_chains', [])

        nodes = []
        links = []
        node_ids = set()

        # ── 1. Actor nodes (top 15 par tension_score, ticker courant toujours inclus)
        current_node = None
        sc_sorted = sorted(sc_nodes, key=lambda n: n.get('tension_score', 0), reverse=True)
        for n in sc_sorted[:15]:
            # Identifiant = id du noeud supply-chain (les edges s'y referent) ; les
            # entites Wikidata sans ticker ont 'ticker': None et etaient toutes
            # fusionnees en un seul noeud 'actor_None'
            key = n.get('id') or n.get('ticker') or n.get('name') or ''
            tk = n.get('ticker') or ''
            nid = 'actor_%s' % key
            if nid in node_ids:
                continue
            node_ids.add(nid)
            is_curr = n.get('is_current', False) or (tk and tk.upper() == ticker)
            node = {
                'id': nid,
                'label': (n.get('name') or key)[:30],
                'type': 'actor',
                'layer': n.get('layer', 3),
                'value': min(1.0, n.get('tension_score', 50) / 100.0),
                'tension_score': n.get('tension_score', 50),
                'country': n.get('country', ''),
                'ticker': tk,
                'is_current': is_curr,
            }
            nodes.append(node)
            if is_curr:
                current_node = node

        # Garantir que le ticker courant est present
        if not current_node:
            nid = 'actor_%s' % ticker
            node_ids.add(nid)
            current_node = {
                'id': nid, 'label': ticker, 'type': 'actor', 'layer': 3,
                'value': 0.5, 'tension_score': 50, 'country': '', 'ticker': ticker,
                'is_current': True,
            }
            nodes.append(current_node)

        # ── 1b. Pairs sectoriels (registre) : acteurs relies au ticker courant
        peer_links = []
        for p in (sc.get('sector_peers') or [])[:6]:
            nid = 'actor_%s' % p['ticker']
            if nid in node_ids:
                continue
            node_ids.add(nid)
            nodes.append({
                'id': nid, 'label': (p.get('name') or p['ticker'])[:30], 'type': 'actor',
                'layer': 3, 'value': 0.35, 'tension_score': 0,
                'country': p.get('country', ''), 'ticker': p['ticker'], 'is_current': False,
            })
            peer_links.append({'source': current_node['id'], 'target': nid,
                               'type': 'sector_peer', 'weight': 0.3})

        # ── 2. Material nodes (max 3)
        for mat in (materials or [])[:3]:
            nid = 'material_%s' % mat
            if nid in node_ids:
                continue
            node_ids.add(nid)
            t_score = tensions.get(mat, {}).get('risk_score', 50)
            nodes.append({
                'id': nid,
                'label': mat.replace('_', ' ').title(),
                'type': 'material',
                'value': min(1.0, t_score / 100.0),
                'tension_score': t_score,
            })

        # ── 3. Country nodes (max 5, les plus frequents)
        country_counts = {}
        for n in nodes:
            cc = n.get('country', '')
            if cc and len(cc) == 2:
                country_counts[cc] = country_counts.get(cc, 0) + 1
        for iso, _cnt in sorted(country_counts.items(), key=lambda x: -x[1])[:5]:
            nid = 'country_%s' % iso
            if nid in node_ids:
                continue
            node_ids.add(nid)
            nodes.append({
                'id': nid, 'label': iso, 'type': 'country', 'value': 0.4,
            })

        # ── 4. Causal nodes (top 5 par confidence)
        sorted_chains = sorted(causal_chains, key=lambda c: c.get('confidence', 0), reverse=True)
        for ch in sorted_chains[:5]:
            cid = ch.get('chain_id', '')
            if not cid:
                continue
            nid = 'causal_%s' % cid
            if nid in node_ids:
                continue
            node_ids.add(nid)
            nodes.append({
                'id': nid,
                'label': ch.get('cause', '')[:40],
                'type': 'causal',
                'value': ch.get('confidence', 0.5),
                'mechanism': ch.get('mechanism', ''),
                'cause': ch.get('cause', ''),
                'effect': ch.get('effect', ''),
                'confidence': ch.get('confidence', 0.5),
                'relevance': ch.get('relevance', ''),
            })

        # ── 5. Event nodes (top 8 co-occurrences, plus recents d'abord)
        negative_count = 0
        for co in (cooccurrences or [])[:8]:
            art_id = co.get('article_id', '')
            nid = 'event_%s' % art_id
            if nid in node_ids:
                continue
            node_ids.add(nid)
            roberta = co.get('roberta')
            val = abs(roberta - 0.5) * 2 if roberta is not None else 0.3
            if roberta is not None and roberta < 0.4:
                negative_count += 1
            nodes.append({
                'id': nid,
                'label': (co.get('title', '') or '')[:50],
                'type': 'event',
                'value': min(1.0, val),
                'sentiment': co.get('sentiment', ''),
                'roberta': roberta,
                'date': co.get('date', ''),
            })

        # ── 6. Build keyword index for causal linking (omega_graph.py technique)
        _kw_to_nodes = {}
        for n in nodes:
            if n['type'] == 'causal':
                continue  # don't match causals to causals
            for word in n.get('label', '').lower().split():
                if len(word) >= 4:
                    _kw_to_nodes.setdefault(word, []).append(n['id'])
            # Also index ticker symbol and country
            if n.get('ticker'):
                _kw_to_nodes.setdefault(n['ticker'].lower(), []).append(n['id'])
            if n.get('country'):
                _kw_to_nodes.setdefault(n['country'].lower(), []).append(n['id'])
        # Index sector keywords too
        for kw in self._SECTOR_SEARCH_KEYWORDS.get(sector, []):
            if kw.lower() in _kw_to_nodes:
                continue
            # map sector keywords to material nodes if they match
            for n in nodes:
                if n['type'] == 'material' and kw.lower() in n['label'].lower():
                    _kw_to_nodes.setdefault(kw.lower(), []).append(n['id'])

        # ── 7. Links
        links.extend(peer_links)

        # 7-0. Acteurs → pays (sinon les noeuds pays flottent)
        for n in nodes:
            cc = n.get('country', '') if n['type'] == 'actor' else ''
            if cc and ('country_%s' % cc) in node_ids:
                links.append({'source': n['id'], 'target': 'country_%s' % cc,
                              'type': 'located_in', 'weight': 0.2})

        # 7a. supply_chain links (from sc edges)
        for edge in sc_edges:
            src = 'actor_%s' % edge.get('source', '')
            tgt = 'actor_%s' % edge.get('target', '')
            if src in node_ids and tgt in node_ids:
                links.append({
                    'source': src, 'target': tgt, 'type': 'supply_chain',
                    'weight': round(edge.get('criticality', 50) / 100.0, 2),
                })

        # 7b. causal_trigger links (cause text → best matching node)
        for n in nodes:
            if n['type'] != 'causal':
                continue
            cause_text = n.get('cause', '')
            cause_matches = {}
            for word in cause_text.lower().split():
                if len(word) >= 4 and word in _kw_to_nodes:
                    for mid in _kw_to_nodes[word]:
                        cause_matches[mid] = cause_matches.get(mid, 0) + 1
            if cause_matches:
                best = max(cause_matches, key=cause_matches.get)
                links.append({
                    'source': best, 'target': n['id'], 'type': 'causal_trigger',
                    'weight': round(n.get('confidence', 0.5), 2),
                })

        # 7c. causal_effect links (effect text → best matching node)
        for n in nodes:
            if n['type'] != 'causal':
                continue
            effect_text = n.get('effect', '')
            effect_matches = {}
            for word in effect_text.lower().split():
                if len(word) >= 4 and word in _kw_to_nodes:
                    for mid in _kw_to_nodes[word]:
                        effect_matches[mid] = effect_matches.get(mid, 0) + 1
            if effect_matches:
                best = max(effect_matches, key=effect_matches.get)
                if best != n['id']:
                    links.append({
                        'source': n['id'], 'target': best, 'type': 'causal_effect',
                        'weight': round(n.get('confidence', 0.5), 2),
                    })

        # 7c-bis. Chaine sans ancrage lexical : retenue pour le secteur du ticker,
        # on la relie au ticker courant plutot que de la laisser flotter
        anchored = {lk['source'] for lk in links} | {lk['target'] for lk in links}
        for n in nodes:
            if n['type'] == 'causal' and n['id'] not in anchored:
                links.append({
                    'source': n['id'], 'target': current_node['id'], 'type': 'causal_effect',
                    'weight': round(n.get('confidence', 0.5) * 0.6, 2),
                })

        # 7d. news_mention links (event → actors it mentions)
        for co in (cooccurrences or [])[:8]:
            art_id = co.get('article_id', '')
            enid = 'event_%s' % art_id
            if enid not in node_ids:
                continue
            for actor_tk in co.get('actors', []):
                anid = 'actor_%s' % actor_tk
                if anid in node_ids:
                    links.append({
                        'source': enid, 'target': anid, 'type': 'news_mention',
                        'weight': 0.6,
                    })

        # 7e. material_actor links (material → actors that use it)
        for sc_n in sc_nodes:
            tk = sc_n.get('ticker', sc_n.get('name', ''))
            anid = 'actor_%s' % tk
            if anid not in node_ids:
                continue
            for mat in (sc_n.get('materials', []) or []):
                mnid = 'material_%s' % mat
                if mnid in node_ids:
                    links.append({
                        'source': mnid, 'target': anid, 'type': 'material_actor',
                        'weight': 0.5,
                    })

        # ── 8. Pruning (cap 40 nodes)
        if len(nodes) > 40:
            # Priority: is_current > material > causal > actor by tension > event > country
            def _priority(n):
                if n.get('is_current'):
                    return 100
                tp = n['type']
                if tp == 'material':
                    return 80 + n.get('tension_score', 0) / 100
                if tp == 'causal':
                    return 70 + n.get('confidence', 0)
                if tp == 'actor':
                    return 50 + n.get('tension_score', 0) / 100
                if tp == 'event':
                    return 30
                return 10  # country
            nodes.sort(key=_priority, reverse=True)
            kept_ids = {n['id'] for n in nodes[:40]}
            nodes = nodes[:40]
            links = [lk for lk in links if lk['source'] in kept_ids and lk['target'] in kept_ids]

        # ── 9. Cascade depth (BFS from negative events to current ticker)
        cascade_depth = 0
        if current_node:
            target_id = current_node['id']
            # Build adjacency
            adj = {}
            for lk in links:
                if lk['type'] in ('located_in', 'sector_peer'):
                    continue  # liens descriptifs, pas des chemins de propagation
                adj.setdefault(lk['source'], []).append(lk['target'])
                adj.setdefault(lk['target'], []).append(lk['source'])
            for n in nodes:
                if n['type'] == 'event' and n.get('roberta') is not None and n['roberta'] < 0.4:
                    # BFS
                    visited = {n['id']}
                    frontier = [n['id']]
                    depth = 0
                    found = False
                    while frontier and depth < 5:
                        next_frontier = []
                        for nid in frontier:
                            for neighbor in adj.get(nid, []):
                                if neighbor == target_id:
                                    found = True
                                    cascade_depth = max(cascade_depth, depth + 1)
                                    break
                                if neighbor not in visited:
                                    visited.add(neighbor)
                                    next_frontier.append(neighbor)
                            if found:
                                break
                        if found:
                            break
                        frontier = next_frontier
                        depth += 1

        # ── 10. Highest tension chain
        highest_chain = ''
        if sorted_chains:
            highest_chain = sorted_chains[0].get('chain_id', '')

        # ── 11. Max tension score
        max_tension = 0
        for n in nodes:
            ts = n.get('tension_score', 0)
            if ts > max_tension:
                max_tension = ts

        result = {
            'success': True,
            'ticker': ticker,
            'sector': sector,
            'nodes': nodes,
            'links': links,
            'link_visuals': {
                'supply_chain':   {'color': '#4fc3f7', 'dash': False},
                'causal_trigger': {'color': '#e040fb', 'dash': False},
                'causal_effect':  {'color': '#ff6b9d', 'dash': False},
                'news_mention':   {'color': '#ff4d2e', 'dash': True},
                'material_actor': {'color': '#ffb300', 'dash': False},
                'sector_peer':    {'color': '#90a4ae', 'dash': True},
                'located_in':     {'color': '#42a5f5', 'dash': True},
            },
            'tension_summary': {
                'max_score': max_tension,
                'active_chains': len([n for n in nodes if n['type'] == 'causal']),
                'negative_events': negative_count,
                'cascade_depth': cascade_depth,
                'highest_tension_chain': highest_chain,
            },
        }
        self._redis_write(cache_key, result, ttl=300 if sc.get('provisional') else 1800)
        return result

    # ------------------------------------------------------------------ supply chain: RSS co-occurrences

    # Mapping secteur Investo → mots-cles de recherche discriminants
    _SECTOR_SEARCH_KEYWORDS = {
        'energy': ['oil', 'crude', 'petrole', 'gas', 'lng', 'opec', 'drilling', 'refinery', 'pipeline', 'solar', 'wind', 'nuclear', 'uranium'],
        'metals': ['mining', 'copper', 'steel', 'aluminium', 'iron ore', 'zinc', 'nickel', 'smelter', 'fonderie'],
        'rare': ['lithium', 'cobalt', 'rare earth', 'terres rares', 'graphite', 'gallium', 'germanium', 'neodymium'],
        'semi': ['semiconductor', 'chip', 'wafer', 'foundry', 'TSMC', 'ASML', 'EUV', 'fab', 'nanometer'],
        'agri': ['wheat', 'corn', 'soybean', 'fertilizer', 'harvest', 'drought', 'recolte', 'cereales'],
        'defense': ['defense', 'military', 'missile', 'drone', 'arms', 'NATO', 'armement', 'procurement'],
        'health': ['pharma', 'vaccine', 'FDA', 'clinical trial', 'drug', 'medicament', 'biotech'],
        'finance': ['bank', 'interest rate', 'credit', 'default', 'yield', 'bond', 'taux'],
        'industrial': ['logistics', 'shipping', 'freight', 'supply chain', 'manufacturing', 'factory'],
    }

    # Secteur Investo → termes presents dans causal_chains (cause/keywords, FR/EN).
    # Pas de termes < 4 lettres : le LIKE les trouverait dans n'importe quel mot.
    _SECTOR_CHAIN_TERMS = {
        'energy':      ['petrole', 'OPEP', 'energie', 'Ormuz', 'oil_brent', 'Nord Stream'],
        'metals':      ['cuivre', 'copper', 'minerai', 'miniere', 'super-cycle', 'gold'],
        'rare':        ['terre rare', 'lithium', 'uranium', 'super-cycle', 'minerai'],
        'semi':        ['semi-conducteur', 'TSMC', 'Taiwan', 'NASDAQ', 'data center', 'dotcom'],
        'agri':        ['cereales', 'El Nino', 'soja', 'Ukraine', 'engrais'],
        'defense':     ['Taiwan', 'Ukraine', 'sanctions', 'Ormuz', 'blocus', 'militaire'],
        'health':      ['pandemie', 'Covid', 'confinement'],
        'finance':     ['shadow banking', 'too big to fail', 'credit crunch', 'fonds propres',
                        'levier', 'banque centrale', 'liquidite', 'yield curve', 'titrisation'],
        'real_estate': ['immobilier', 'subprime', 'MBS', 'yield curve', 'taux reel'],
        'telecom':     ['internet', 'dotcom', 'NASDAQ', 'sanctions'],
        'consumer':    ['inflation', 'stagflation', 'confinement', 'taux reel', 'lithium'],
        'industrial':  ['chaines', 'fret', 'embargo', 'confinement', 'super-cycle'],
        'crypto':      ['crypto', 'speculation', 'taux reel', 'liquidite'],
    }

    def _get_rss_cooccurrences(self, ticker, nodes, sector, days=14):
        """Cherche les co-occurrences entre acteurs du graphe dans les articles RSS recents.

        Discrimination : exige au moins 2 noms d'acteurs dans le meme article
        pour eviter les faux positifs (article qui mentionne un seul acteur
        n'est pas une co-occurrence).

        Retourne: [{'article_id', 'title', 'date', 'actors': [tk1, tk2...], 'sentiment'}]
        """
        db = getattr(self.ctx, 'db_manager', None)
        if not db or not nodes:
            return []

        tk_current = (ticker or '').upper()
        # Termes : ticker courant en premier, construits par le moteur presse
        # (press.build_terms : marque sensible a la casse, symbole en majuscules
        # exactes). Autres acteurs : nom nettoye + symbole >= 3 lettres.
        terms = []  # (pattern Python, ticker, regex PostgreSQL, sensible a la casse, texte)
        seen_terms = set()
        current = next((n for n in nodes if (n.get('ticker') or '').upper() == tk_current), None)
        current_name = (current or {}).get('name') or self._ticker_display_name(tk_current)
        for t in press.build_terms(tk_current, current_name,
                                   self.ASSET_SEARCH_KEYWORDS.get(tk_current)):
            seen_terms.add(t['text'].lower())
            terms.append((t['py'], tk_current, t['pg'], t['cs'], t['text']))
        for n in nodes:
            tk = (n.get('ticker') or n.get('id') or '').upper()
            if tk == tk_current:
                continue
            # Marque seule (1er mot) exclue : sur des filiales ("Chase Bank" →
            # "Chase") elle ramenerait du bruit
            for nm in self._name_variants(n.get('name') or '')[:1]:
                if len(nm) >= 4 and nm.upper() != tk and nm.lower() not in seen_terms:
                    seen_terms.add(nm.lower())
                    terms.append((press.py_word_pattern(nm), tk or nm,
                                  press.pg_word_pattern(nm), False, nm))
            if tk and len(tk) >= 3 and tk.isalpha() and tk.lower() not in seen_terms:
                seen_terms.add(tk.lower())
                terms.append((press.py_word_pattern(tk, case_sensitive=True), tk,
                              press.pg_word_pattern(tk), True, tk))

        search = terms[:20]
        if not search:
            return []

        since = (datetime.utcnow() - timedelta(days=days)).isoformat()
        select = "SELECT id, title, pub_date, sentiment_type, roberta_score FROM articles WHERE (%s) AND pub_date > %%s ORDER BY pub_date DESC LIMIT 300"

        # Frontieres de mots cote PostgreSQL : un LIKE '%ntr%' remplissait la limite
        # de "country"/"control" et les vrais articles n'etaient jamais examines.
        rows = None
        try:
            clauses = ' OR '.join('title ~ %s' if cs else 'title ~* %s' for _, _, _, cs, _ in search)
            params = [pg for _, _, pg, _, _ in search] + [since]
            rows = db.execute_query(select % clauses, tuple(params))
        except Exception as e:
            logger.debug("[INVESTO] RSS co-occurrences regex query: %s — repli LIKE", e)
            try:
                clauses = ' OR '.join(['LOWER(title) LIKE %s'] * len(search))
                params = ['%%%s%%' % text.lower() for _, _, _, _, text in search] + [since]
                rows = db.execute_query(select % clauses, tuple(params))
            except Exception as e2:
                logger.debug("[INVESTO] RSS co-occurrences query: %s", e2)
                return []
        if not rows:
            return []

        # Phase 2 : co-mentions (>= 2 acteurs) d'abord, puis articles citant
        # le ticker courant seul (evenement direct sur l'entreprise)
        cooccurrences, direct = [], []
        for row in rows:
            is_seq = isinstance(row, (list, tuple))
            art_id = row[0] if is_seq else row.get('id')
            raw_title = (row[1] if is_seq else row.get('title', '')) or ''
            pub_date = row[2] if is_seq else row.get('pub_date', '')
            sentiment = row[3] if is_seq else row.get('sentiment_type', '')
            roberta = row[4] if is_seq else row.get('roberta_score')

            found_actors = {tk for pattern, tk, _, _, _ in terms if pattern.search(raw_title)}
            if not found_actors:
                continue
            item = {
                'article_id': art_id,
                'title': raw_title,
                'date': str(pub_date)[:10] if pub_date else '',
                'actors': sorted(found_actors),
                'sentiment': sentiment,
                'roberta': round(float(roberta), 3) if roberta is not None else None,
            }
            if len(found_actors) >= 2:
                cooccurrences.append(item)
            elif tk_current in found_actors:
                direct.append(item)

            if len(cooccurrences) >= 20:
                break

        return (cooccurrences + direct)[:20]

    def _clean_company_name(self, name):
        """'GOLDMAN SACHS GROUP INC' → 'GOLDMAN SACHS', 'Tesla, Inc.' → 'Tesla'."""
        return press.clean_company_name(name)

    def _name_variants(self, name):
        """Nom nettoye + marque (1er mot) si distinctive (voir press.name_variants)."""
        return press.name_variants(name)

    # ------------------------------------------------------------------ supply chain: causal chains by sector

    def _get_sector_causal_chains(self, sector, materials, tension_score=50):
        """Extrait les chaines causales pertinentes pour le secteur/materiaux du ticker.

        Strategie de recherche :
        1. Par materiau (cause_keyword) si materiaux connus
        2. Par secteur (asset_class) comme fallback
        3. Filtre confiance >= 0.50 pour eviter le bruit

        Retourne: [{'chain_id', 'cause', 'effect', 'mechanism', 'confidence', 'relevance'}]
        """
        try:
            from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
            chain_db = ArchivisteDatabaseV4()
        except Exception:
            return []

        all_chains = []
        seen_ids = set()

        # 1. Recherche par materiaux (plus precise)
        for mat in (materials or [])[:3]:
            try:
                chains = chain_db.search_causal_chains(
                    cause_keyword=mat.lower().replace('_', ' '),
                    min_confidence=0.50,
                    limit=5
                )
                for c in chains:
                    cid = c.get('chain_id')
                    if cid and cid not in seen_ids:
                        seen_ids.add(cid)
                        c['relevance'] = 'material'
                        c['match_term'] = mat
                        all_chains.append(c)
            except Exception:
                pass

        def _collect(relevance, limit, **criteria):
            try:
                chains = chain_db.search_causal_chains(min_confidence=0.50, limit=limit, **criteria)
            except Exception:
                return
            for c in chains:
                cid = c.get('chain_id')
                if cid and cid not in seen_ids:
                    seen_ids.add(cid)
                    c['relevance'] = relevance
                    c['match_term'] = next(iter(criteria.values()))
                    all_chains.append(c)

        # 2. Recherche par secteur, sur le vocabulaire reel des chaines (cause + keywords)
        for term in self._SECTOR_CHAIN_TERMS.get(sector, []):
            if len(all_chains) >= 5:
                break
            _collect('sector', 3, cause_keyword=term)

        # 2b. Chaines macro valables pour toute action (asset_classes contient 'equity')
        if len(all_chains) < 3:
            _collect('macro', 3 - len(all_chains), asset_class='equity')

        # 3. Recherche par effet si tension haute (mecanismes de crise)
        if tension_score >= 65 and len(all_chains) < 5:
            try:
                chains = chain_db.search_causal_chains(
                    effect_keyword='prix' if sector in ('energy', 'metals', 'rare', 'agri') else 'marche',
                    min_confidence=0.60,
                    limit=3
                )
                for c in chains:
                    cid = c.get('chain_id')
                    if cid and cid not in seen_ids:
                        seen_ids.add(cid)
                        c['relevance'] = 'crisis'
                        c['match_term'] = 'tension'
                        all_chains.append(c)
            except Exception:
                pass

        # Formatter pour le frontend
        return [{
            'chain_id': c.get('chain_id', ''),
            'cause': c.get('cause', ''),
            'effect': c.get('effect', ''),
            'mechanism': c.get('mechanism', ''),
            'confidence': c.get('confidence', 0),
            'reliability': c.get('reliability', c.get('confidence', 0)),
            'relevance': c.get('relevance', ''),
            'match_term': c.get('match_term', ''),
            'examples': (c.get('historical_examples') or [])[:2],
        } for c in all_chains[:8]]

    # ------------------------------------------------------------------ 13F SEC exposure
    # Top tickers → CUSIP (positions 1-9 of ISIN US...)
    TICKER_TO_CUSIP = {
        'AAPL': '037833100', 'MSFT': '594918104', 'NVDA': '67066G104',
        'GOOGL': '02079K305', 'GOOG': '02079K107', 'AMZN': '023135106',
        'TSLA': '88160R101', 'META': '30303M102', 'BRK-B': '084670702',
        'JPM': '46625H100', 'V': '92826C839', 'UNH': '91324P102',
        'JNJ': '478160104', 'WMT': '931142103', 'PG': '742718109',
        'MA': '57636Q104', 'HD': '437076102', 'XOM': '30231G102',
        'CVX': '166764100', 'ABBV': '00287Y109', 'MRK': '58933Y105',
        'LLY': '532457108', 'PFE': '717081103', 'KO': '191216100',
        'PEP': '713448108', 'AVGO': '11135F101', 'COST': '22160K105',
        'TMO': '883556102', 'CSCO': '17275R102', 'ACN': 'G1151C101',
        'ABT': '002824100', 'MCD': '580135101', 'DHR': '235851102',
        'NKE': '654106103', 'TXN': '882508104', 'NEE': '65339F101',
        'BMY': '110122108', 'INTC': '458140100', 'AMD': '007903107',
        'QCOM': '747525103', 'GS': '38141G104', 'BLK': '09247X101',
        'MS': '617446448', 'C': '172967424', 'BAC': '060505104',
        'WFC': '949746101', 'SCHW': '808513105', 'AXP': '025816109',
        'BA': '097023105', 'CAT': '149123101', 'DE': '244199105',
        'DIS': '254687106', 'CRM': '79466L302', 'ORCL': '68389X105',
        'ADBE': '00724F101', 'NFLX': '64110L106', 'PYPL': '70450Y103',
        'IBM': '459200101', 'GE': '369604301', 'RTX': '75513E101',
        'LMT': '539830109', 'NOC': '666807102', 'GD': '369550108',
        'ACA.PA': 'F22797107', 'BNP.PA': 'F1058Q238',
        'SAN.PA': 'F5765K157', 'AI.PA': 'F0259E103',
        'ORA.PA': 'F6742V109', 'SU.PA': 'F8692F109',
        'MC.PA': 'F4S06Q109', 'OR.PA': 'F61684101',
        'TTE': 'F92124100', 'SAP': '803054204',
    }
    CUSIP_TO_TICKER = {v: k for k, v in TICKER_TO_CUSIP.items()}

    def _resolve_13f_exposure(self, ticker):
        """Pays des entites 13F qui detiennent ce ticker (depuis index CUSIP Redis)."""
        cusip = self.TICKER_TO_CUSIP.get(ticker) or self.TICKER_TO_CUSIP.get(ticker.split('.')[0])
        if not cusip:
            return []
        raw = self._redis_read(f'sec:13f:cusip:{cusip}')
        if not raw or not isinstance(raw, list):
            return []
        countries = []
        for holder in raw[:20]:
            for cc in (holder.get('countries') or []):
                if cc and cc not in countries:
                    countries.append(cc)
        return countries

    # ------------------------------------------------------------------ institutional holders → country mapping
    HOLDER_COUNTRY_MAP = {
        'vanguard': 'US', 'blackrock': 'US', 'state street': 'US',
        'fidelity': 'US', 'capital group': 'US', 't. rowe': 'US',
        'invesco': 'US', 'wellington': 'US', 'geode': 'US',
        'schwab': 'US', 'dimensional': 'US', 'northern trust': 'US',
        'morgan stanley': 'US', 'jpmorgan': 'US', 'goldman sachs': 'US',
        'citadel': 'US', 'bridgewater': 'US', 'renaissance': 'US',
        'norges bank': 'NO', 'government pension': 'NO',
        'china investment': 'CN', 'safe investment': 'CN',
        'gic': 'SG', 'temasek': 'SG',
        'abu dhabi investment': 'AE', 'qatar investment': 'QA',
        'mubadala': 'AE', 'saudi public investment': 'SA',
        'kuwait investment': 'KW',
        'bank of japan': 'JP', 'nippon life': 'JP', 'nomura': 'JP',
        'sumitomo': 'JP', 'daiwa': 'JP', 'mitsubishi': 'JP',
        'amundi': 'FR', 'bnp paribas': 'FR', 'axa': 'FR',
        'natixis': 'FR', 'societe generale': 'FR', 'credit agricole': 'FR',
        'allianz': 'DE', 'dws': 'DE', 'deutsche bank': 'DE',
        'ubs': 'CH', 'credit suisse': 'CH', 'pictet': 'CH',
        'hsbc': 'GB', 'barclays': 'GB', 'legal & general': 'GB',
        'schroders': 'GB', 'aberdeen': 'GB', 'baillie gifford': 'GB',
        'samsung': 'KR', 'national pension': 'KR',
        'canada pension': 'CA', 'caisse de depot': 'CA',
        'future fund': 'AU', 'commonwealth': 'AU', 'macquarie': 'AU',
    }

    def _resolve_holder_countries(self, ticker):
        """Extrait les pays des institutional holders depuis le profil ticker cache."""
        profile = self._redis_read(f'ticker:profile:{ticker.upper()}')
        if not profile or not isinstance(profile, dict):
            return []
        holders = profile.get('holders', [])
        if not holders:
            return []
        countries = []
        for h in holders:
            name = (h.get('Holder') or h.get('holder') or '').lower()
            for keyword, cc in self.HOLDER_COUNTRY_MAP.items():
                # Mot entier : 'gic' ne trouve plus "Strategic Advisers"
                if press.word_match(name, keyword):
                    if cc not in countries:
                        countries.append(cc)
                    break
        return countries

    # ------------------------------------------------------------------ wikidata relations parser
    WIKIDATA_PROPS = {
        'P749': 'parent',       # parent organization
        'P355': 'subsidiary',   # subsidiary
        'P127': 'owner',        # owned by
        'P1056': 'product',     # product/material produced
    }

    # Wikidata Q-ID → ISO-2 country code mapping
    QID_TO_ISO2 = {
        'Q30': 'US', 'Q142': 'FR', 'Q183': 'DE', 'Q145': 'GB', 'Q148': 'CN',
        'Q17': 'JP', 'Q159': 'RU', 'Q155': 'BR', 'Q408': 'AU', 'Q865': 'TW',
        'Q884': 'KR', 'Q668': 'IN', 'Q16': 'CA', 'Q96': 'MX', 'Q39': 'CH',
        'Q55': 'NL', 'Q29': 'ES', 'Q38': 'IT', 'Q35': 'DK', 'Q34': 'SE',
        'Q20': 'NO', 'Q36': 'PL', 'Q28': 'HU', 'Q213': 'CZ', 'Q218': 'RO',
        'Q212': 'UA', 'Q794': 'IR', 'Q796': 'IQ', 'Q846': 'QA', 'Q851': 'SA',
        'Q878': 'AE', 'Q813': 'KG', 'Q232': 'KZ', 'Q1033': 'NG', 'Q1016': 'LY',
        'Q262': 'DZ', 'Q717': 'VE', 'Q414': 'AR', 'Q298': 'CL', 'Q419': 'PE',
        'Q739': 'CO', 'Q736': 'EC', 'Q334': 'SG', 'Q8646': 'HK', 'Q869': 'TH', 'Q881': 'VN',
        'Q928': 'PH', 'Q833': 'MY', 'Q252': 'ID', 'Q664': 'NZ', 'Q258': 'ZA',
        'Q79': 'EG', 'Q1028': 'MA', 'Q114': 'KE', 'Q115': 'ET', 'Q117': 'GH', 'Q1032': 'NE',
        'Q1008': 'CI', 'Q27': 'IE', 'Q45': 'PT', 'Q40': 'AT', 'Q31': 'BE',
        'Q33': 'FI', 'Q191': 'EE', 'Q211': 'LV', 'Q37': 'LT', 'Q215': 'SI',
        'Q224': 'HR', 'Q229': 'CY', 'Q235': 'MC', 'Q347': 'LI', 'Q236': 'ME',
        'Q403': 'RS', 'Q225': 'BA', 'Q228': 'AD', 'Q233': 'MT', 'Q32': 'LU',
        'Q41': 'GR', 'Q219': 'BG', 'Q241': 'CU', 'Q574': 'TL', 'Q836': 'MM',
        'Q837': 'NP', 'Q902': 'BD', 'Q854': 'LK', 'Q917': 'BT', 'Q711': 'MN',
        'Q810': 'JO', 'Q842': 'OM', 'Q398': 'BH', 'Q817': 'KW', 'Q805': 'YE',
        'Q858': 'SY', 'Q801': 'IL', 'Q1049': 'SD', 'Q974': 'CD', 'Q657': 'TD', 'Q1029': 'MZ',
        'Q265': 'UZ', 'Q929': 'CF', 'Q843': 'PK', 'Q889': 'AF', 'Q1036': 'UG', 'Q1030': 'NA',
        'Q945': 'TG', 'Q1006': 'GN', 'Q1009': 'CM',
    }
    # Complétée par la table générée depuis Wikidata (P297, 20/12/2026) ; la table écrite à la main reste prioritaire
    QID_TO_ISO2 = {**_WIKIDATA_ISO2, **QID_TO_ISO2}

    def _subsidiary_countries(self, ticker):
        """Pays des filiales connues de Wikidata (P355 « subsidiary », pays P17), lus dans le cache des relations et dans
        le graphe de la chaîne, sans appel réseau : {code ISO-2: [noms des filiales]}. Comptés dans le score d'exposition avec le siège social
        (décision de l'auteur du 20/12/2026)."""
        tk = (ticker or '').upper()
        out = {}
        seen = set()

        def _add(cc, name, qid):
            if isinstance(cc, str) and re.fullmatch(r'[A-Z]{2}', cc) and (qid or name) not in seen:
                seen.add(qid or name)
                out.setdefault(cc, []).append(name or qid)

        rels = self._redis_read(f'investo:wikidata:{tk}')
        for r in rels if isinstance(rels, list) else []:
            if isinstance(r, dict) and r.get('relation') == 'subsidiary':
                _add(r.get('country'), r.get('name'), r.get('wikidata_id'))
        # Mêmes relations Wikidata relues dans le graphe de la chaîne (le cache des relations peut avoir expiré avant
        # lui) : le tableau et la fiche, qui appellent tous deux cette méthode, comptent les mêmes pays
        sc = self._redis_read(f'investo:supplychain:{tk}')
        if isinstance(sc, dict):
            nodes = {n.get('id'): n for n in sc.get('nodes') or [] if isinstance(n, dict)}
            for e in sc.get('edges') or []:
                if isinstance(e, dict) and e.get('relation') == 'subsidiary' and e.get('source') == tk:
                    n = nodes.get(e.get('target')) or {}
                    _add(n.get('country'), n.get('name'), e.get('target'))
        return out

    def _fetch_wikidata_relations(self, ticker):
        """Interroge Wikidata pour extraire les relations structurees d'une entreprise.

        Retourne une liste de dicts :
          [{'name': str, 'wikidata_id': str, 'relation': str,
            'ticker': str|None, 'country': str}]
        """
        cache_key = f'investo:wikidata:{ticker}'
        cached = self._redis_read(cache_key)
        if cached is not None:
            return cached if cached else []

        # Nom de l'entreprise : registre puis profil cache (yFinance live en dernier recours)
        company_name = self._ticker_display_name(ticker)

        if not company_name or company_name == ticker:
            # yFinance .info n'a pas de timeout : jamais dans une requete web
            # (gunicorn), seulement depuis les taches Celery (prehydrate_caches)
            try:
                from flask import has_request_context
                in_request = has_request_context()
            except Exception:
                in_request = False
            if not in_request:
                try:
                    import yfinance as yf
                    info = yf.Ticker(ticker).info or {}
                    company_name = info.get('longName') or info.get('shortName')
                except Exception:
                    pass

        if not company_name or company_name == ticker:
            # Nom pas encore connu (classification a venir) : retenter dans 5 min,
            # comme le graphe provisoire, sinon il serait recalcule sans relations
            self._redis_write(cache_key, [], ttl=300)
            return []

        try:
            # 1. Rechercher l'entite Wikidata par nom
            search_url = 'https://www.wikidata.org/w/api.php'
            # "GOLDMAN SACHS GROUP INC" ne matche pas l'entite "Goldman Sachs"
            resp = requests.get(search_url, params={
                'action': 'wbsearchentities',
                'search': self._clean_company_name(company_name) or company_name,
                'language': 'en',
                'type': 'item',
                'limit': 3,
                'format': 'json',
            }, timeout=8, headers={'User-Agent': 'GEOPOL-Analytics/1.0'})
            if resp.status_code != 200:
                self._redis_write(cache_key, [], ttl=3600)
                return []

            results = resp.json().get('search', [])
            if not results:
                self._redis_write(cache_key, [], ttl=86400)
                return []

            # Prendre le premier resultat (meilleur match)
            entity_id = results[0]['id']

            # 2. Recuperer les claims de l'entite
            props = '|'.join(self.WIKIDATA_PROPS.keys())
            entity_resp = requests.get(search_url, params={
                'action': 'wbgetentities',
                'ids': entity_id,
                'props': 'claims|labels',
                'languages': 'en|fr',
                'format': 'json',
            }, timeout=8, headers={'User-Agent': 'GEOPOL-Analytics/1.0'})
            if entity_resp.status_code != 200:
                self._redis_write(cache_key, [], ttl=3600)
                return []

            entity_data = entity_resp.json().get('entities', {}).get(entity_id, {})
            claims = entity_data.get('claims', {})

            # 3. Extraire les relations
            relations = []
            related_ids = []

            for prop_id, rel_type in self.WIKIDATA_PROPS.items():
                prop_claims = claims.get(prop_id, [])
                for claim in prop_claims[:10]:  # max 10 par type (5 jusqu'au 20/12/2026 : filiales comptées)
                    mainsnak = claim.get('mainsnak', {})
                    datavalue = mainsnak.get('datavalue', {})
                    if datavalue.get('type') != 'wikibase-entityid':
                        continue
                    related_qid = 'Q' + str(datavalue['value'].get('numeric-id', ''))
                    related_ids.append(related_qid)
                    relations.append({
                        'wikidata_id': related_qid,
                        'relation': rel_type,
                        'name': related_qid,  # placeholder, resolu ci-dessous
                        'ticker': None,
                        'country': '',
                    })

            if not relations:
                self._redis_write(cache_key, [], ttl=86400)
                return []

            # 4. Resoudre les labels des entites liees (batch)
            batch_ids = list(dict.fromkeys(related_ids))[:50]       # limite de wbgetentities
            if batch_ids:
                labels_resp = requests.get(search_url, params={
                    'action': 'wbgetentities',
                    'ids': '|'.join(batch_ids),
                    'props': 'labels|claims',
                    'languages': 'en|fr',
                    'format': 'json',
                }, timeout=10, headers={'User-Agent': 'GEOPOL-Analytics/1.0'})
                if labels_resp.status_code == 200:
                    entities = labels_resp.json().get('entities', {})
                    for rel in relations:
                        qid = rel['wikidata_id']
                        ent = entities.get(qid, {})
                        # Label : preferer EN, fallback FR
                        labels = ent.get('labels', {})
                        label = (labels.get('en', {}).get('value')
                                 or labels.get('fr', {}).get('value')
                                 or qid)
                        rel['name'] = label
                        # Chercher ticker boursier (P414=stock exchange + P249=ticker symbol)
                        ent_claims = ent.get('claims', {})
                        ticker_claims = ent_claims.get('P249', [])
                        for tc in ticker_claims:
                            tv = tc.get('mainsnak', {}).get('datavalue', {}).get('value')
                            if tv:
                                rel['ticker'] = tv
                                break
                        # Country (P17) — resolve Q-ID to ISO-2
                        country_claims = ent_claims.get('P17', [])
                        for cc in country_claims[:1]:
                            cv = cc.get('mainsnak', {}).get('datavalue', {})
                            if cv.get('type') == 'wikibase-entityid':
                                qid = 'Q' + str(cv['value'].get('numeric-id', ''))
                                rel['country_qid'] = qid
                                iso2 = self.QID_TO_ISO2.get(qid, '')
                                if iso2:
                                    rel['country'] = iso2

            logger.info("[INVESTO] Wikidata %s: %d relations trouvees", ticker, len(relations))
            self._redis_write(cache_key, relations, ttl=86400)
            return relations

        except Exception as e:
            logger.warning("[INVESTO] Wikidata %s erreur: %s", ticker, e)
            self._redis_write(cache_key, [], ttl=3600)
            return []

    # ------------------------------------------------------------------ user prefs (watchlist + portfolio + settings sync)
    VALID_TABS = {'situation', 'marches', 'portfolio'}
    VALID_MODES = {'pro', 'amateur'}
    VALID_PERIODS = {'7j', '30j', '90j', '1an'}
    VALID_THEMES = {'default', 'bloomberg', 'trading', 'light'}
    VALID_DENSITIES = {'compact', 'normal', 'comfortable'}
    VALID_ACCENTS = {
        '#64f0c8', '#3b82f6', '#f59e0b', '#ef4444',
        '#a78bfa', '#22c55e', '#ec4899', '#06b6d4',
    }

    def get_user_prefs(self, user_id):
        """Retourne watchlist + portfolio + settings stockes en Redis pour un utilisateur."""
        watchlist = self._redis_read(f'investo:user:{user_id}:watchlist')
        portfolio = self._redis_read(f'investo:user:{user_id}:portfolio')
        settings = self._redis_read(f'investo:user:{user_id}:settings')
        return {
            'watchlist': watchlist if isinstance(watchlist, list) else [],
            'portfolio': portfolio if isinstance(portfolio, list) else [],
            'settings': settings if isinstance(settings, dict) else {},
        }

    # Panneaux deplacables / masquables par onglet (identifiants du front-end)
    PANEL_IDS = {
        'situation': ['heatmap', 'signals', 'alerts', 'sentiment', 'facteur_z', 'emerging'],
        'marches': ['macro', 'watchlist', 'sectors'],
        'portfolio': ['positions', 'allocation', 'geo_expo', 'simulator', 'reports'],
    }

    @staticmethod
    def _bounded_int(value, lo, hi):
        """Entier borne, ou None si la valeur n'est pas un nombre fini."""
        try:
            f = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(f):
            return None
        return max(lo, min(hi, int(f)))

    def save_user_settings(self, user_id, settings):
        """Sauvegarde les preferences UI (tab, mode, sidebar, filters, panneaux)."""
        if not isinstance(settings, dict):
            return False
        clean = {}
        # Tab
        tab = settings.get('tab')
        if tab in self.VALID_TABS:
            clean['tab'] = tab
        # Mode
        mode = settings.get('mode')
        if mode in self.VALID_MODES:
            clean['mode'] = mode
        # Sidebar open
        if 'sidebarOpen' in settings:
            clean['sidebarOpen'] = bool(settings['sidebarOpen'])
        # Filters
        raw_f = settings.get('filters')
        if isinstance(raw_f, dict):
            f = {}
            # Countries: list of 2-char codes
            for key in ('countries', 'knownCountries'):
                if isinstance(raw_f.get(key), list):
                    f[key] = [str(c)[:3] for c in raw_f[key][:100] if isinstance(c, str)]
            # Sectors: list of sector ids
            for key in ('sectors', 'knownSectors'):
                if isinstance(raw_f.get(key), list):
                    f[key] = [str(s)[:20] for s in raw_f[key][:40] if isinstance(s, str)]
            # Risk range (valeur non numerique ou infinie : ignoree, pas d'erreur 500)
            for key in ('riskMin', 'riskMax'):
                val = self._bounded_int(raw_f.get(key), 0, 100) if key in raw_f else None
                if val is not None:
                    f[key] = val
            # Period
            if raw_f.get('period') in self.VALID_PERIODS:
                f['period'] = raw_f['period']
            if f:
                clean['filters'] = f
        # Theme
        theme = settings.get('theme')
        if theme in self.VALID_THEMES:
            clean['theme'] = theme
        # Density
        density = settings.get('density')
        if density in self.VALID_DENSITIES:
            clean['density'] = density
        # Accent color
        accent = settings.get('accentColor')
        if accent in self.VALID_ACCENTS:
            clean['accentColor'] = accent
        # Panneaux masques / ordre des panneaux (synchronises entre appareils)
        known_panels = {pid for ids in self.PANEL_IDS.values() for pid in ids}
        hidden = settings.get('hiddenPanels')
        if isinstance(hidden, list):
            clean['hiddenPanels'] = list(dict.fromkeys(
                p for p in hidden if isinstance(p, str) and p in known_panels))
        order = settings.get('panelOrder')
        if isinstance(order, dict):
            clean_order = {}
            for tab, ids in self.PANEL_IDS.items():
                if isinstance(order.get(tab), list):
                    clean_order[tab] = list(dict.fromkeys(
                        p for p in order[tab] if isinstance(p, str) and p in ids))
            if clean_order:
                clean['panelOrder'] = clean_order
        if not clean:
            return False
        self._redis_write(f'investo:user:{user_id}:settings', clean, ttl=86400 * 90)
        return True

    def _touch_tickers(self, tickers):
        """Marque des tickers du registre comme actifs (au plus 1 fois/heure chacun).

        get_active_tickers(max_age_days=90) ecarte les tickers dont le score ZSET
        (date d'activite) est ancien ; touch_ticker n'etait jamais appele, donc un
        ticker suivi disparaissait du board 90 jours apres son inscription.
        """
        r = self._redis
        if not r:
            return
        try:
            from Flask.modules.economic.services.ticker_registry import ZSET_KEY
        except Exception:
            return
        now = time.time()
        for tk in tickers:
            tk = (tk or '').strip().upper() if isinstance(tk, str) else ''
            if not tk:
                continue
            try:
                if r.set(f'investo:touch:{tk}', 1, nx=True, ex=3600):
                    r.zadd(ZSET_KEY, {tk: now}, xx=True)  # xx : jamais de reinscription
            except Exception as e:
                logger.debug("[INVESTO] touch %s: %s", tk, e)

    def save_user_watchlist(self, user_id, watchlist):
        """Sauvegarde la watchlist (liste de tickers)."""
        if not isinstance(watchlist, list):
            return False
        # Nettoyer : max 50 tickers, strings uniquement
        clean = list(dict.fromkeys(
            t.strip()[:20] for t in watchlist[:50] if isinstance(t, str) and t.strip()))
        self._redis_write(f'investo:user:{user_id}:watchlist', clean, ttl=86400 * 90)
        self._touch_tickers(clean)
        return True

    def save_user_portfolio(self, user_id, portfolio):
        """Sauvegarde le portfolio (liste de positions {ticker, qty, avg})."""
        if not isinstance(portfolio, list):
            return False
        # Nettoyer : max 50 positions, champs validés
        def _finite(v):
            # NaN / Infinity (acceptes par get_json) seraient resservis en JSON invalide
            try:
                f = float(v)
            except (TypeError, ValueError):
                return None
            return f if math.isfinite(f) else None

        clean = []
        for pos in portfolio[:50]:
            if isinstance(pos, dict) and isinstance(pos.get('ticker'), str) and pos['ticker'].strip():
                qty = _finite(pos.get('qty'))
                if qty is None or qty < 0:
                    continue
                avg = _finite(pos.get('avg'))  # None : prix de revient pas encore connu
                clean.append({
                    'ticker': pos['ticker'].strip()[:20],
                    'qty': qty,
                    'avg': avg if avg is None or avg >= 0 else None,
                })
        self._redis_write(f'investo:user:{user_id}:portfolio', clean, ttl=86400 * 90)
        self._touch_tickers([p['ticker'] for p in clean])
        return True

    # ------------------------------------------------------------------ FX (portefeuille en EUR)
    FX_CURRENCIES = ('USD', 'GBP', 'JPY', 'CNY', 'CHF', 'CAD', 'AUD', 'HKD', 'KRW', 'INR',
                     'SEK', 'NOK', 'DKK', 'SGD', 'TWD', 'BRL', 'MXN', 'ZAR', 'ILS', 'PLN', 'NZD')

    def get_fx_rates(self, force=False):
        """Valeur en EUR d'une unite de chaque devise : {'base': 'EUR', 'rates': {...}}.

        Paires yFinance EUR<CCY>=X (CCY par EUR), inversees. Une devise dont
        la paire echoue garde son dernier taux connu ; calcule par Beat
        (precompute_board), jamais dans une requete web.
        """
        previous = self._redis_read('investo:fx:eur') or {}
        if previous and not force:
            return previous
        rates = dict((previous or {}).get('rates') or {})
        rates['EUR'] = 1.0
        yf = self._get_yfinance()
        fresh = 0
        if yf:
            for ccy in self.FX_CURRENCIES:
                try:
                    data = yf.get_any_symbol_price(f'EUR{ccy}=X')
                    per_eur = data.get('current_price') if data.get('success') else None
                    if isinstance(per_eur, (int, float)) and math.isfinite(per_eur) and per_eur > 0:
                        rates[ccy] = round(1.0 / per_eur, 8)
                        fresh += 1
                except Exception as e:
                    logger.debug("[INVESTO] FX %s: %s", ccy, e)
        result = {'base': 'EUR', 'rates': rates,
                  'computed_at': datetime.utcnow().isoformat() + 'Z', 'fresh': fresh}
        if len(rates) > 1:
            self._redis_write('investo:fx:eur', result, ttl=6 * 3600)
        return result

    # ------------------------------------------------------------------ portfolio
    MAX_PORTFOLIO_TICKERS = 50

    def get_portfolio(self, tickers):
        """Agrège les données pour un portefeuille d'actifs.

        Les valeurs inconnues (prix, variation, score geo) restent None et sont
        exclues des moyennes : un actif sans cotation ne fait plus planter la
        somme ni ne tire la moyenne vers 0.
        """
        tickers = list(dict.fromkeys(
            (t or '').strip().upper() for t in tickers if (t or '').strip()
        ))[:self.MAX_PORTFOLIO_TICKERS]
        if not tickers:
            return {'assets': [], 'summary': {}}

        cache_key = 'investo:portfolio:' + ','.join(sorted(tickers))
        cache = self._redis_read(cache_key)
        if cache:
            return cache

        # Récupérer les assets depuis le cache board (registre charge une seule fois)
        cached_by_tk = {(a.get('ticker') or '').upper(): a
                        for a in (self._redis_read('investo:assets:all') or [])}
        cfg_by_tk = {(a.get('ticker') or '').upper(): a for a in self._load_registry_assets()}

        portfolio_assets = []
        sector_weights = {}
        country_expo = {}

        for ticker in tickers:
            cached = cached_by_tk.get(ticker)
            cfg = cfg_by_tk.get(ticker)
            src = cached or cfg or {}

            asset = {
                'ticker': ticker,
                'name': src.get('name') or ticker,
                'sector': src.get('sector') or 'unknown',
                'cls': src.get('cls') or 'unknown',
                'ccy': src.get('ccy') or '',
                'price': (cached or {}).get('price'),
                'chg': (cached or {}).get('chg'),
                'geoScore': (cached or {}).get('geoScore'),
            }
            portfolio_assets.append(asset)

            # Sector weights
            s = asset['sector']
            sector_weights[s] = sector_weights.get(s, 0) + 1

            # Country exposure
            for cc in src.get('expo') or []:
                country_expo[cc] = country_expo.get(cc, 0) + 1

        def _avg(key, digits):
            vals = [a[key] for a in portfolio_assets if isinstance(a[key], (int, float))]
            return round(sum(vals) / len(vals), digits) if vals else None

        # Top exposed countries
        top_countries = sorted(country_expo.items(), key=lambda x: x[1], reverse=True)[:5]
        top_countries = [{'code': cc, 'count': cnt,
                          'label': next((c['label'] for c in COUNTRIES if c['code'] == cc), cc)}
                         for cc, cnt in top_countries]

        result = {
            'assets': portfolio_assets,
            'summary': {
                'count': len(portfolio_assets),
                'avg_geo_risk': _avg('geoScore', 1),
                'avg_change': _avg('chg', 2),
                'sector_weights': sector_weights,
                'top_countries': top_countries,
                'diversification': len(sector_weights),
            },
        }

        self._redis_write(cache_key, result, ttl=900)
        return result

    # ------------------------------------------------------------------ keyword queries
    def _kw_query(self, db, sql, keywords, params_after=(), column='title'):
        """Execute `sql`, dont le filtre mots-cles est note {kw}, en MOTS ENTIERS
        (PostgreSQL ~* avec \\m...\\M) : 'gaz' ne trouve plus "Gaza", 'nato'
        plus "senator", 'war' plus "award". Repli LIKE (sous-chaine) si la base
        ne connait pas l'operateur ~*. Les erreurs du repli remontent a l'appelant."""
        kws = [k for k in keywords if k]
        try:
            return db.execute_query(sql.format(kw=f'{column} ~* %s'),
                                    (press.pg_keywords_pattern(kws), *params_after))
        except Exception as e:
            logger.debug("[INVESTO] regex query indisponible (%s) — repli LIKE", e)
        like = '(' + ' OR '.join([f'LOWER({column}) LIKE %s'] * len(kws)) + ')'
        return db.execute_query(sql.format(kw=like),
                                (*[f'%{k.lower()}%' for k in kws], *params_after))

    @staticmethod
    def _row_val(row, idx, name):
        """Colonne d'une ligne PgRow / sqlite3.Row / dict / tuple."""
        if isinstance(row, dict):
            return row.get(name)
        try:
            return row[idx]
        except (IndexError, KeyError, TypeError):
            return None

    # ------------------------------------------------------------------ weak signals
    # Signaux faibles par secteur : la lecture du module des signaux faibles (décision de l'auteur du 29/11/2026, addendum
    # 128), qui mesure la part de chaque secteur dans la presse analysée (`med.sector_share`) et son écart robuste à sa
    # propre médiane de 28 jours, avec ses niveaux (à surveiller, actif, extrême) et ses statuts (en constitution,
    # périmée…). Aucune valeur n'est calculée ici. Le panneau comptait des articles sur 3 jours, avec des seuils fixes et des
    # valeurs fabriquées (addendum 127).
    WEAK_SIGNALS_STATUS_KEY = 'weak_signals:status'
    SECTOR_SHARE_METRIC = 'med.sector_share'
    # Niveaux qui font un « signal » : ceux du module pour la presse ; ceux de leur seuil pour les signaux structurels
    SIGNAL_LEVELS = ('watch', 'active', 'extreme')
    STRUCTURAL_SIGNAL_LEVELS = ('high', 'critical')

    def get_weak_signals(self, force=False):
        """Par secteur : part dans la presse analysée (`share`, en %), écart (`z`), niveau, sens et statut du module des
        signaux faibles (`weak_signals:status`), puis les signaux structurels BRI/FMI. Un état non publié ou un secteur que
        le module ne mesure pas le disent (`error`)."""
        cache = None if force else self._redis_read('investo:weak_signals')
        if cache:
            return cache
        from Flask.modules.weak_signals import registry as ws_registry
        metric = ws_registry.BY_ID[self.SECTOR_SHARE_METRIC]
        limits = ' ; '.join(ws_registry.LIMITS_FR[c] for c in metric.limits)
        status = self._redis_read(self.WEAK_SIGNALS_STATUS_KEY)
        rows = {}
        if isinstance(status, dict):
            rows = {(r.get('metric'), r.get('subject')): r for r in status.get('series') or [] if isinstance(r, dict)}
        signals = []
        for sector_id in self.SECTOR_KEYWORDS:
            sector_label = next((s['label'] for s in SECTORS if s['id'] == sector_id), sector_id)
            entry = {'sector': sector_id, 'title': f'Part {sector_label} dans la presse', 'metric': metric.id,
                     'share': None, 'unit': '%', 'z': None, 'level': None, 'direction': None, 'status': None,
                     'day': None, 'limits': limits,
                     'generated_at': status.get('generated_at') if isinstance(status, dict) else None}
            if not isinstance(status, dict):
                entry['error'] = 'signaux faibles non publiés'
                signals.append(entry)
                continue
            row = rows.get((metric.id, ws_registry.subject('sector', sector_id)))
            if row is None:
                entry['error'] = 'secteur non mesuré par le module des signaux faibles'
                signals.append(entry)
                continue
            entry.update(share=row.get('raw'), z=row.get('z'), level=row.get('level'), direction=row.get('direction'),
                         status=row.get('status'), day=row.get('last_day'), n=row.get('n'), needed=row.get('needed'))
            signals.append(entry)

        # ── Signaux faibles structurels (BRI/FMI) — non-médiatiques ──
        self._inject_structural_signals(signals)

        self._redis_write('investo:weak_signals', signals, ttl=10800)
        return signals

    @classmethod
    def is_signal(cls, entry) -> bool:
        """Un signal du panneau : un niveau du module (presse) ou de son seuil (structurel)."""
        if not isinstance(entry, dict):
            return False
        levels = cls.STRUCTURAL_SIGNAL_LEVELS if entry.get('structural') else cls.SIGNAL_LEVELS
        return entry.get('level') in levels

    @staticmethod
    def _structural(title, value, unit, level, source, **extra):
        """Signal structurel : une valeur mesurée, son sens et son niveau ; ni compte d'articles ni tendance (absents)."""
        return {'sector': 'macro', 'title': title, 'count': None, 'trend': None, 'value': value, 'unit': unit,
                'direction': 'up' if value is not None and value > 0 else 'down', 'level': level,
                'structural': True, 'source': source, **extra}

    @staticmethod
    def _structural_failure(title, source, reason):
        return {'sector': 'macro', 'title': title, 'count': None, 'trend': None, 'level': None, 'structural': True,
                'source': source, 'error': reason}

    def _inject_structural_signals(self, signals):
        """Ajoute des signaux structurels BRI/FMI aux signaux RSS : un signal quand le seuil est franchi ; une source
        illisible le dit (`error`), au lieu de se taire."""
        # Credit gap BRI — alerte si |gap| > 9pp pour pays clés
        try:
            bis = self._get_bis_connector()
            if not bis:
                raise RuntimeError('connecteur BRI indisponible')
            read = 0
            for iso2, label in [('CN', 'Chine'), ('US', 'USA'), ('DE', 'Allemagne'), ('FR', 'France')]:
                cg = bis.get_credit_gap(iso2)
                if not cg or cg.get('latest_value') is None:
                    continue
                read += 1
                gap = float(cg['latest_value'])
                if abs(gap) > 9:
                    signals.append(self._structural(f'Credit gap {label} ({gap:+.1f}pp)', gap, 'pp',
                                                    'critical' if abs(gap) > 15 else 'high', 'BRI'))
                    break  # un seul signal credit gap
            if not read:
                signals.append(self._structural_failure('Credit gap BRI', 'BRI', 'aucun pays lisible'))
        except Exception as e:
            logger.warning("[INVESTO] Credit gap BRI illisible : %s", e)
            signals.append(self._structural_failure('Credit gap BRI', 'BRI', str(e)[:120]))

        # REER BRI — alerte si desequilibre > 15%
        try:
            bis = self._get_bis_connector()
            if not bis:
                raise RuntimeError('connecteur BRI indisponible')
            read = 0
            for iso2, label in [('CN', 'Chine'), ('US', 'USA'), ('JP', 'Japon'), ('EU', 'Zone Euro')]:
                reer = bis.get_reer(iso2)
                if not reer or reer.get('latest_value') is None:
                    continue
                read += 1
                val = float(reer['latest_value'])
                dev = abs(val - 100)
                if dev > 15:
                    direction = 'surévalué' if val > 100 else 'sous-évalué'
                    signals.append(self._structural(f'REER {label} {direction} ({val:.0f})', round(val - 100, 1),
                                                    'écart à 100', 'high' if dev > 20 else 'moderate', 'BRI',
                                                    reer=val))
                    break
            if not read:
                signals.append(self._structural_failure('REER BRI', 'BRI', 'aucun pays lisible'))
        except Exception as e:
            logger.warning("[INVESTO] REER BRI illisible : %s", e)
            signals.append(self._structural_failure('REER BRI', 'BRI', str(e)[:120]))

        # Stress Index — injection si niveau HIGH ou EXTREME
        try:
            stress = self._redis_read_raw('stress:index')
            if stress:
                import json
                si = json.loads(stress) if isinstance(stress, str) else stress
                if si.get('success') and si.get('level') in ('HIGH', 'EXTREME'):
                    signals.append(self._structural(
                        f'Stress Index {si["score"]}/100 ({si["level"]})', si['score'], 'points (0 à 100)',
                        'critical' if si['level'] == 'EXTREME' else 'high', 'stress:index', direction=None,
                        sources=si.get('data_quality', {}).get('available_sources')))
        except Exception as e:
            logger.warning("[INVESTO] Stress Index illisible : %s", e)
            signals.append(self._structural_failure('Stress Index', 'stress:index', str(e)[:120]))

    # ------------------------------------------------------------------ facteur z
    # Mots-clés par secteur : table unique, dans `press` (lue aussi par le module des signaux faibles, addendum 128)
    SECTOR_KEYWORDS = press.SECTOR_KEYWORDS

    def get_facteur_z(self, force=False):
        """Facteur Z : dissonance sentiment RSS vs Social par secteur.
        Z = (sentiment_social_norm - sentiment_rss_norm) / 20 : un ECART DE SENTIMENTS mis a l'echelle (sentiments sur 0-100,
        diviseur fixe), pas un ecart-type ni un z-score. Z > 0 : les reseaux sociaux sont plus positifs que la presse ;
        Z < 0 : moins positifs. Les textes `interp` suivent ce signe (corrige le 15 octobre 2026 : ceux de z < 0 disaient
        « presse plus negative que le social », l'inverse). Les cles i18n gardent leurs noms historiques (`fz_press_negative`,
        `fz_slight_press`) : elles designent « z negatif », pas la presse.
        force=True (tache Beat) : recalcul meme si le cache est encore valide."""
        cache = None if force else self._redis_read('investo:facteur_z')
        if cache:
            return cache

        db = getattr(self.ctx, 'db_manager', None)
        if not db:
            logger.error("[INVESTO] get_facteur_z: db_manager ABSENT du contexte")
            fallback = self._facteur_z_fallback()
            self._redis_write('investo:facteur_z', fallback, ttl=10800)
            return fallback

        results = []
        for sector_id, keywords in self.SECTOR_KEYWORDS.items():
            try:
                rss = self._sector_sentiment_rss(db, keywords)
                social = self._sector_sentiment_social(db, keywords)
                # Aucun article ou aucun post : pas de mesure (et non z = 0 « aligne »)
                if not rss['count'] or not social['count']:
                    fb = self._facteur_z_sector_fallback(sector_id)
                    fb.update({'rssVol': rss['count'], 'socVol': social['count']})
                    results.append(fb)
                    continue
                z = round((social['norm'] - rss['norm']) / 20, 2)

                # interp_key : cle i18n (inv.<cle>) — le texte francais reste le repli
                if z >= 1.2:
                    interp, interp_key = "Optimisme social en avance sur la presse — euphorie retail possible", 'fz_social_ahead'
                elif z <= -1.2:
                    interp, interp_key = "Réseaux sociaux nettement moins positifs que la presse — scepticisme du public possible", 'fz_press_negative'
                elif z >= 0.5:
                    interp, interp_key = "Léger excès d'optimisme social", 'fz_slight_social'
                elif z <= -0.5:
                    interp, interp_key = "Réseaux sociaux un peu moins positifs que la presse", 'fz_slight_press'
                else:
                    interp, interp_key = "Narratifs alignés — pas de dissonance notable", 'fz_aligned'

                results.append({
                    'id': sector_id,
                    'rss': rss['norm'],
                    'social': social['norm'],
                    'z': z,
                    'rssVol': rss['count'],
                    'socVol': social['count'],
                    'interp': interp,
                    'interp_key': interp_key,
                    'diverge': abs(z) >= 1.2,
                })
            except Exception as e:
                logger.warning("[INVESTO] Facteur Z %s: %s", sector_id, e)
                results.append(self._facteur_z_sector_fallback(sector_id))

        if not results:
            fallback = self._facteur_z_fallback()
            self._redis_write('investo:facteur_z', fallback, ttl=10800)
            return fallback

        self._redis_write('investo:facteur_z', results, ttl=10800)
        return results

    def _sector_sentiment_rss(self, db, keywords):
        """Sentiment moyen RSS (articles) sur 3 jours pour un jeu de mots-clés."""
        since = (datetime.utcnow() - timedelta(days=3)).isoformat()
        query = """
            SELECT AVG(sentiment_score) as avg_sent,
                   COUNT(*) as cnt
            FROM articles
            WHERE {kw}
              AND pub_date > %s
              AND sentiment_score IS NOT NULL
        """
        try:
            rows = self._kw_query(db, query, keywords, (since,))
            if rows and rows[0]:
                row = rows[0]
                avg = row[0] if isinstance(row, (list, tuple)) else row.get('avg_sent')
                cnt = row[1] if isinstance(row, (list, tuple)) else row.get('cnt', 0)
                if avg is not None and cnt > 0:
                    # Normaliser sentiment_score (-1..+1) → (0..100)
                    norm = max(0, min(100, round((float(avg) + 1) * 50)))
                    return {'norm': norm, 'count': int(cnt)}
        except Exception as e:
            logger.warning("[INVESTO] RSS sentiment query ECHEC: %s", e)

        return {'norm': 50, 'count': 0}

    def _sector_sentiment_social(self, db, keywords):
        """Sentiment moyen Social (social_posts) sur 3 jours pour un jeu de mots-clés."""
        since = (datetime.utcnow() - timedelta(days=3)).isoformat()
        query = """
            SELECT AVG(sentiment_score) as avg_sent,
                   COUNT(*) as cnt
            FROM social_posts
            WHERE {kw}
              AND pub_date > %s
              AND sentiment_score IS NOT NULL
        """
        try:
            rows = self._kw_query(db, query, keywords, (since,), column='content')
            if rows and rows[0]:
                row = rows[0]
                avg = row[0] if isinstance(row, (list, tuple)) else row.get('avg_sent')
                cnt = row[1] if isinstance(row, (list, tuple)) else row.get('cnt', 0)
                if avg is not None and cnt > 0:
                    norm = max(0, min(100, round((float(avg) + 1) * 50)))
                    return {'norm': norm, 'count': int(cnt)}
        except Exception as e:
            logger.warning("[INVESTO] Social sentiment query ECHEC: %s", e)

        return {'norm': 50, 'count': 0}

    def _facteur_z_sector_fallback(self, sector_id):
        """Fallback transparent — aucune donnée inventée."""
        return {
            'id': sector_id, 'rss': None, 'social': None, 'z': None,
            'rssVol': 0, 'socVol': 0,
            'interp': 'Données insuffisantes', 'interp_key': 'fz_insufficient',
            'diverge': False, 'source': 'unavailable',
        }

    def _facteur_z_fallback(self):
        """Fallback complet si pas de DB."""
        return [self._facteur_z_sector_fallback(sid) for sid in self.SECTOR_KEYWORDS]

    # ------------------------------------------------------------------ macro pulse
    def get_macro_pulse(self, force=False):
        """Indicateurs macro prospectifs : PMI, yield curve, VIX, Fear&Greed, DXY, HY spread.
        Agrège depuis FRED, yFinance et Redis (Fear&Greed Celery task).
        force=True (tache Beat) : recalcul puis ecrasement du cache."""
        cache = None if force else self._redis_read('investo:macro_pulse')
        if cache:
            return cache

        indicators = []

        # --- FRED series ---
        fred = self._get_fred_connector()
        fred_series = {
            'VIXCLS': {'id': 'vix', 'label': 'VIX', 'unit': 'vol', 'min': 10, 'max': 40},
            'T10Y2Y': {'id': 'curve', 'label': 'Courbe 10A-2A', 'unit': '%', 'min': -1, 'max': 1},
            'BAMLH0A0HYM2': {'id': 'hy', 'label': 'Crédit HY', 'unit': '% spread', 'min': 2, 'max': 8},
            'IPMAN': {'id': 'pmi', 'label': 'Prod. manuf. US', 'unit': 'idx', 'min': 85, 'max': 110},
        }
        fred_data = {}
        if fred:
            for sid in fred_series:
                try:
                    result = fred.get_series(sid, limit=30)
                    if result and result.get('latest_value') is not None:
                        fred_data[sid] = result
                    else:
                        logger.info("[INVESTO] FRED %s: pas de latest_value (result=%s)",
                                    sid, 'None' if result is None else list(result.keys()) if isinstance(result, dict) else type(result).__name__)
                except Exception as e:
                    logger.warning("[INVESTO] FRED %s erreur: %s", sid, e)

        for sid, meta in fred_series.items():
            data = fred_data.get(sid)
            if data:
                value = data['latest_value']
                obs = data.get('observations', [])
                history = self._fred_history(obs)
                fill = self._macro_fill(value, meta['min'], meta['max'])
                status, color, note, skey, nkey = self._macro_interpret(meta['id'], value)
                indicators.append({
                    'id': meta['id'], 'label': meta['label'], 'value': round(value, 2),
                    'unit': meta['unit'], 'min': meta['min'], 'max': meta['max'],
                    'fill': fill, 'status': status, 'color': color, 'note': note,
                    'status_key': skey, 'note_key': nkey,
                    'history': history, 'source': 'FRED', 'date': data.get('latest_date'),
                })
            else:
                # Fallback statique
                fb = self._macro_fallback(meta['id'])
                fb.update({'id': meta['id'], 'label': meta['label'], 'unit': meta['unit'],
                           'min': meta['min'], 'max': meta['max'], 'source': 'unavailable'})
                indicators.append(fb)

        # --- Fear & Greed Crypto (Redis cache from Celery task) ---
        fg_data = self._redis_read('economic:fear_greed:latest')
        if fg_data and fg_data.get('value') is not None:
            fg_val = fg_data['value']
            fg_hist = [e['value'] for e in fg_data.get('history', [])[:24]]
            fg_hist.reverse()
            fill = self._macro_fill(fg_val, 0, 100)
            status, color, note, skey, nkey = self._macro_interpret('fg', fg_val)
            indicators.append({
                'id': 'fg', 'label': 'Fear & Greed', 'value': fg_val,
                'unit': '/100', 'min': 0, 'max': 100,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': fg_hist, 'source': 'alternative.me',
                'date': fg_data.get('fetched_at', ''),
            })
        else:
            fb = self._macro_fallback('fg')
            fb.update({'id': 'fg', 'label': 'Fear & Greed', 'unit': '/100',
                       'min': 0, 'max': 100, 'source': 'unavailable'})
            indicators.append(fb)

        # --- Fear & Greed Market composite (Quant-Lab : VIX+breadth+refuge+momentum) ---
        fg_market = self._redis_read('economic:market_fear_greed:latest')
        if fg_market and (fg_market.get('score') is not None or fg_market.get('value') is not None):
            mfg_val = fg_market.get('score') or fg_market.get('value')
            mfg_hist = []
            ts_raw = self._redis.get('ts:fng_market') if self._redis else None
            if ts_raw:
                try:
                    ts_data = json.loads(ts_raw)
                    # persist_indicator ecrit un seul point (dict) ; une liste reste acceptee
                    points = ts_data if isinstance(ts_data, list) else (
                        ts_data.get('history') or [ts_data] if isinstance(ts_data, dict) else [])
                    mfg_hist = [v for v in (e.get('value', e.get('score')) for e in points[-24:]
                                            if isinstance(e, dict))
                                if isinstance(v, (int, float))]
                except Exception:
                    pass
            fill = self._macro_fill(mfg_val, 0, 100)
            status, color, note, skey, nkey = self._macro_interpret('fg', mfg_val)
            indicators.append({
                'id': 'fg_market', 'label': 'F&G Market', 'value': round(mfg_val, 1),
                'unit': '/100', 'min': 0, 'max': 100,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': mfg_hist, 'source': 'Quant-Lab',
                'date': fg_market.get('timestamp', fg_market.get('updated_at', '')),
            })

        # --- DXY : valeur ET historique issus de la meme serie (DX-Y.NYB, yFinance).
        #     L'historique venait de l'indice large Fed DTWEXBGS (~120-130) alors que
        #     la valeur etait le DXY (~100) : courbe et jauge ne correspondaient pas.
        yf = self._get_yfinance()
        dxy_val = None
        dxy_hist = []
        if yf:
            try:
                dxy = yf.get_any_symbol_price('DX-Y.NYB')
                if dxy.get('success') and dxy.get('current_price'):
                    dxy_val = dxy['current_price']
                    if hasattr(yf, 'get_historical_data'):
                        h = yf.get_historical_data('DX-Y.NYB', period='3mo', timeout=10)
                        if h.get('success') and h.get('data'):
                            closes = [d.get('close') for d in h['data']]
                            dxy_hist = [round(c, 2) for c in closes
                                        if isinstance(c, (int, float)) and math.isfinite(c)][-24:]
            except Exception as e:
                logger.debug("[INVESTO] DXY: %s", e)
        if dxy_val:
            fill = self._macro_fill(dxy_val, 90, 115)
            status, color, note, skey, nkey = self._macro_interpret('dxy', dxy_val)
            indicators.append({
                'id': 'dxy', 'label': 'Dollar (DXY)', 'value': round(dxy_val, 1),
                'unit': 'idx', 'min': 90, 'max': 115,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': dxy_hist, 'source': 'yFinance',
            })
        else:
            fb = self._macro_fallback('dxy')
            fb.update({'id': 'dxy', 'label': 'Dollar (DXY)', 'unit': 'idx',
                       'min': 90, 'max': 115, 'source': 'unavailable'})
            indicators.append(fb)

        # --- EUR/USD (FRED DEXUSEU pour historique, yFinance pour spot) ---
        eurusd_val = None
        eurusd_hist = []
        if fred:
            try:
                eu_fred = fred.get_series('DEXUSEU', limit=30)
                if eu_fred and eu_fred.get('observations'):
                    # FRED donne USD per EUR = meme sens que EURUSD
                    eurusd_hist = self._fred_history(eu_fred['observations'])
                    if eu_fred.get('latest_value') is not None:
                        eurusd_val = eu_fred['latest_value']
            except Exception:
                pass
        if yf:
            try:
                eu = yf.get_any_symbol_price('EURUSD=X')
                if eu.get('success') and eu.get('current_price'):
                    eurusd_val = eu['current_price']
            except Exception:
                pass
        if eurusd_val:
            fill = self._macro_fill(eurusd_val, 0.90, 1.25)
            status, color, note, skey, nkey = self._macro_interpret('eurusd', eurusd_val)
            indicators.append({
                'id': 'eurusd', 'label': 'EUR/USD', 'value': round(eurusd_val, 4),
                'unit': 'fx', 'min': 0.90, 'max': 1.25,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': eurusd_hist, 'source': 'FRED+yFinance',
            })
        else:
            fb = self._macro_fallback('eurusd')
            fb.update({'id': 'eurusd', 'label': 'EUR/USD', 'unit': 'fx',
                       'min': 0.90, 'max': 1.25, 'source': 'unavailable'})
            indicators.append(fb)

        # --- Bund 10Y — taux souverain EU de référence ---
        # FRED IRLTLT01DEM156N = Long-Term Interest Rate Germany (OECD via FRED)
        # Pas de ticker Yahoo direct pour le Bund 10Y
        bund_val = None
        bund_hist = []
        if fred:
            try:
                bund_fred = fred.get_series('IRLTLT01DEM156N', limit=30)
                if bund_fred and bund_fred.get('latest_value') is not None:
                    bund_val = bund_fred['latest_value']
                    obs = bund_fred.get('observations', [])
                    bund_hist = self._fred_history(obs)
            except Exception:
                pass
        if bund_val is not None:
            fill = self._macro_fill(bund_val, 0, 4)
            status, color, note, skey, nkey = self._macro_interpret('bund10y', bund_val)
            indicators.append({
                'id': 'bund10y', 'label': 'Bund 10Y', 'value': round(bund_val, 2),
                'unit': '%', 'min': 0, 'max': 4,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': bund_hist, 'source': 'FRED',
            })
        else:
            fb = self._macro_fallback('bund10y')
            fb.update({'id': 'bund10y', 'label': 'Bund 10Y', 'unit': '%',
                       'min': 0, 'max': 4, 'source': 'unavailable'})
            indicators.append(fb)

        # --- UST 10Y — taux souverain US de reference ---
        # FRED DGS10 = Market Yield on 10-Year Treasury (daily)
        ust_val = None
        ust_hist = []
        if fred:
            try:
                ust_fred = fred.get_series('DGS10', limit=30)
                if ust_fred and ust_fred.get('latest_value') is not None:
                    ust_val = ust_fred['latest_value']
                    obs = ust_fred.get('observations', [])
                    ust_hist = self._fred_history(obs)
            except Exception:
                pass
        if ust_val is not None:
            fill = self._macro_fill(ust_val, 0, 6)
            status, color, note, skey, nkey = self._macro_interpret('ust10y', ust_val)
            indicators.append({
                'id': 'ust10y', 'label': 'UST 10Y', 'value': round(ust_val, 2),
                'unit': '%', 'min': 0, 'max': 6,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': ust_hist, 'source': 'FRED',
                'date': ust_fred.get('latest_date') if ust_fred else None,
            })

        # --- OAT France 10Y ---
        # FRED IRLTLT01FRM156N = Long-Term Interest Rate France (OECD, monthly)
        oat_val = None
        oat_hist = []
        if fred:
            try:
                oat_fred = fred.get_series('IRLTLT01FRM156N', limit=30)
                if oat_fred and oat_fred.get('latest_value') is not None:
                    oat_val = oat_fred['latest_value']
                    obs = oat_fred.get('observations', [])
                    oat_hist = self._fred_history(obs)
            except Exception:
                pass
        if oat_val is not None:
            fill = self._macro_fill(oat_val, 0, 5)
            status, color, note, skey, nkey = self._macro_interpret('oat10y', oat_val)
            indicators.append({
                'id': 'oat10y', 'label': 'OAT 10Y', 'value': round(oat_val, 2),
                'unit': '%', 'min': 0, 'max': 5,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': oat_hist, 'source': 'FRED',
                'date': oat_fred.get('latest_date') if oat_fred else None,
            })

        # --- JGB Japan 10Y ---
        # FRED IRLTLT01JPM156N = Long-Term Interest Rate Japan (OECD, monthly)
        jgb_val = None
        jgb_hist = []
        if fred:
            try:
                jgb_fred = fred.get_series('IRLTLT01JPM156N', limit=30)
                if jgb_fred and jgb_fred.get('latest_value') is not None:
                    jgb_val = jgb_fred['latest_value']
                    obs = jgb_fred.get('observations', [])
                    jgb_hist = self._fred_history(obs)
            except Exception:
                pass
        if jgb_val is not None:
            fill = self._macro_fill(jgb_val, -0.5, 3)
            status, color, note, skey, nkey = self._macro_interpret('jgb10y', jgb_val)
            indicators.append({
                'id': 'jgb10y', 'label': 'JGB 10Y', 'value': round(jgb_val, 3),
                'unit': '%', 'min': -0.5, 'max': 3,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': jgb_hist, 'source': 'FRED',
                'date': jgb_fred.get('latest_date') if jgb_fred else None,
            })

        # --- CGB Chine 10Y via AKShare ---
        cgb_val = None
        cgb_hist = []
        akshare_conn = self._get_akshare_connector()
        if akshare_conn:
            try:
                cgb_data = akshare_conn.get_china_bond_yield('10Y', limit=30)
                if cgb_data and cgb_data.get('latest_value') is not None:
                    cgb_val = cgb_data['latest_value']
                    cgb_hist = cgb_data.get('history', [])[:24]
            except Exception as e:
                logger.debug("[INVESTO] CGB 10Y AKShare: %s", e)
        if cgb_val is not None:
            fill = self._macro_fill(cgb_val, 1, 5)
            status, color, note, skey, nkey = self._macro_interpret('cgb10y', cgb_val)
            indicators.append({
                'id': 'cgb10y', 'label': 'CGB 10Y', 'value': round(cgb_val, 3),
                'unit': '%', 'min': 1, 'max': 5,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': cgb_hist, 'source': 'AKShare',
            })

        # --- TIPS 10Y — taux reel anticipe (inflation-protected) ---
        # FRED DFII10 = 10-Year TIPS Yield (daily)
        tips_val = None
        tips_hist = []
        if fred:
            try:
                tips_fred = fred.get_series('DFII10', limit=30)
                if tips_fred and tips_fred.get('latest_value') is not None:
                    tips_val = tips_fred['latest_value']
                    obs = tips_fred.get('observations', [])
                    tips_hist = self._fred_history(obs)
            except Exception:
                pass
        if tips_val is not None:
            fill = self._macro_fill(tips_val, -1, 3)
            status, color, note, skey, nkey = self._macro_interpret('tips10y', tips_val)
            indicators.append({
                'id': 'tips10y', 'label': 'TIPS 10Y', 'value': round(tips_val, 2),
                'unit': '%', 'min': -1, 'max': 3,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': tips_hist, 'source': 'FRED',
                'date': tips_fred.get('latest_date') if tips_fred else None,
            })

        # --- Breakeven Inflation 10Y — anticipations marche ---
        # FRED T10YIE = 10-Year Breakeven Inflation Rate (daily)
        bei_val = None
        bei_hist = []
        if fred:
            try:
                bei_fred = fred.get_series('T10YIE', limit=30)
                if bei_fred and bei_fred.get('latest_value') is not None:
                    bei_val = bei_fred['latest_value']
                    obs = bei_fred.get('observations', [])
                    bei_hist = self._fred_history(obs)
            except Exception:
                pass
        if bei_val is not None:
            fill = self._macro_fill(bei_val, 1, 4)
            status, color, note, skey, nkey = self._macro_interpret('bei10y', bei_val)
            indicators.append({
                'id': 'bei10y', 'label': 'Breakeven 10Y', 'value': round(bei_val, 2),
                'unit': '%', 'min': 1, 'max': 4,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': bei_hist, 'source': 'FRED',
                'date': bei_fred.get('latest_date') if bei_fred else None,
            })

        # --- Production manufacturiere Eurostat (teiis090) ---
        # Source: ec.europa.eu/eurostat — base 2021=100, SCA, mensuel
        # Remplace le PMI EU via FRED (retarde, souvent vide)
        eurostat_manuf = self._get_eurostat_manufacturing()
        for em in eurostat_manuf:
            indicators.append(em)

        # --- BIS : Credit Gap US (indicateur macro-prudentiel Bale III) ---
        bis = self._get_bis_connector()
        credit_gap_val = None
        credit_gap_hist = []
        if bis:
            try:
                cg = bis.get_credit_gap('US')
                if cg and cg.get('latest_value') is not None:
                    credit_gap_val = cg['latest_value']
                    credit_gap_hist = [o['value'] for o in cg.get('observations', [])[-24:]]
            except Exception:
                pass
        if credit_gap_val is not None:
            fill = self._macro_fill(credit_gap_val, -15, 15)
            status, color, note, skey, nkey = self._macro_interpret('credit_gap', credit_gap_val)
            indicators.append({
                'id': 'credit_gap', 'label': 'Credit Gap US', 'value': round(credit_gap_val, 1),
                'unit': 'pp', 'min': -15, 'max': 15,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': credit_gap_hist, 'source': 'BIS',
            })
        else:
            fb = self._macro_fallback('credit_gap')
            fb.update({'id': 'credit_gap', 'label': 'Credit Gap US', 'unit': 'pp',
                       'min': -15, 'max': 15, 'source': 'unavailable'})
            indicators.append(fb)

        # --- BIS : REER (taux de change effectif reel US) ---
        # Primaire: BIS direct, fallback: FRED RBUSBIS (meme donnee BIS via FRED)
        reer_val = None
        reer_hist = []
        reer_src = 'BIS'
        if bis:
            try:
                reer = bis.get_reer('US')
                if reer and reer.get('latest_value') is not None:
                    reer_val = reer['latest_value']
                    reer_hist = [o['value'] for o in reer.get('observations', [])[-24:]]
            except Exception:
                pass
        # Fallback FRED si BIS echoue
        if reer_val is None and fred:
            try:
                reer_fred = fred.get_series('RBUSBIS', limit=30)
                if reer_fred and reer_fred.get('latest_value') is not None:
                    reer_val = reer_fred['latest_value']
                    obs = reer_fred.get('observations', [])
                    reer_hist = self._fred_history(obs)
                    reer_src = 'FRED (BIS)'
            except Exception:
                pass
        if reer_val is not None:
            fill = self._macro_fill(reer_val, 80, 130)
            status, color, note, skey, nkey = self._macro_interpret('reer', reer_val)
            indicators.append({
                'id': 'reer', 'label': 'REER US', 'value': round(reer_val, 1),
                'unit': 'idx', 'min': 80, 'max': 130,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': reer_hist, 'source': reer_src,
            })
        else:
            fb = self._macro_fallback('reer')
            fb.update({'id': 'reer', 'label': 'REER US', 'unit': 'idx',
                       'min': 80, 'max': 130, 'source': 'unavailable'})
            indicators.append(fb)

        # Trier dans l'ordre attendu par le frontend
        order = ['pmi', 'manuf_eu27', 'manuf_fr', 'manuf_de', 'curve', 'vix', 'fg',
                 'fg_market', 'dxy', 'eurusd',
                 'ust10y', 'bund10y', 'oat10y', 'jgb10y', 'cgb10y',
                 'tips10y', 'bei10y',
                 'hy', 'credit_gap', 'reer']
        indicators.sort(key=lambda x: order.index(x['id']) if x['id'] in order else 99)

        self._redis_write('investo:macro_pulse', indicators, ttl=9000)  # 2.5h > Beat 2h
        return indicators

    def _get_fred_connector(self):
        """FRED connector dedie Investo-meter (cle API isolee si disponible).
        Utilise FRED_API_KEY_INVESTO en priorite, sinon fallback vers le shared."""
        if getattr(self, '_fred_own', None):
            return self._fred_own

        import os
        own_key = os.getenv('FRED_API_KEY_INVESTO')
        if own_key:
            try:
                from Flask.modules.economic.connectors.fred import FREDConnector
                self._fred_own = FREDConnector({'api_key': own_key})
                logger.info("[INVESTO] FRED connector dedie initialise (FRED_API_KEY_INVESTO)")
                return self._fred_own
            except Exception as e:
                logger.warning("[INVESTO] FRED dedie fallback shared: %s", e)

        # Fallback : connecteur partage via economic_service ou ctx
        eco = getattr(self.ctx, 'economic_service', None)
        if eco and hasattr(eco, 'fred_connector') and eco.fred_connector:
            return eco.fred_connector
        return getattr(self.ctx, 'fred_connector', None)

    def _get_eurostat_manufacturing(self):
        """Production manufacturiere Eurostat teiis090 (base 2021=100, SCA, mensuel).
        Retourne une liste d'indicateurs macro-pulse pour EU27, FR, DE."""
        cache = self._redis_read('investo:eurostat_manuf')
        if cache:
            return cache

        GEOS = {
            'EU27_2020': {'id': 'manuf_eu27', 'label': 'Prod. manuf. EU27'},
            'FR': {'id': 'manuf_fr', 'label': 'Prod. manuf. FR'},
            'DE': {'id': 'manuf_de', 'label': 'Prod. manuf. DE'},
        }
        indicators = []

        try:
            url = 'https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/teiis090'
            params = {
                'format': 'JSON',
                'lang': 'EN',
                'geo': list(GEOS.keys()),
                'nace_r2': 'C',
                'unit': 'I21_SCA',
                'lastTimePeriod': 12,
            }
            resp = requests.get(url, params=params, timeout=20)
            if resp.status_code != 200:
                logger.warning("[INVESTO] Eurostat teiis090 HTTP %s", resp.status_code)
                return self._eurostat_manuf_fallback()

            data = resp.json()
            values = data.get('value', {})
            dims = data.get('dimension', {})

            # Parse dimension indices
            geo_idx = dims.get('geo', {}).get('category', {}).get('index', {})
            time_idx = dims.get('time', {}).get('category', {}).get('index', {})
            # Size of each dimension for flat index calculation
            dim_ids = data.get('id', [])
            dim_sizes = data.get('size', [])

            # Build reverse maps
            geo_labels = {v: k for k, v in geo_idx.items()}
            time_labels = {v: k for k, v in time_idx.items()}
            n_time = len(time_idx)

            # Compute multipliers for flat index (Eurostat JSON-stat format)
            # index = sum(dim_position_i * product(sizes after i))
            multipliers = []
            for i in range(len(dim_sizes)):
                m = 1
                for j in range(i + 1, len(dim_sizes)):
                    m *= dim_sizes[j]
                multipliers.append(m)

            geo_dim_pos = dim_ids.index('geo') if 'geo' in dim_ids else None
            time_dim_pos = dim_ids.index('time') if 'time' in dim_ids else None

            if geo_dim_pos is None or time_dim_pos is None:
                logger.warning("[INVESTO] Eurostat teiis090 missing geo/time dims")
                return self._eurostat_manuf_fallback()

            # For each geo, extract time series sorted by period
            for geo_code, meta in GEOS.items():
                gi = geo_idx.get(geo_code)
                if gi is None:
                    continue

                # Extract all values for this geo
                series = []
                for period, ti in sorted(time_idx.items(), key=lambda x: x[1]):
                    # Build flat index: set each dim to 0 except geo and time
                    flat_idx = gi * multipliers[geo_dim_pos] + ti * multipliers[time_dim_pos]
                    val = values.get(str(flat_idx))
                    if val is not None:
                        series.append({'period': period, 'value': round(float(val), 1)})

                if not series:
                    continue

                latest = series[-1]['value']
                history = [s['value'] for s in series]
                latest_period = series[-1]['period']

                fill = self._macro_fill(latest, 85, 115)
                status, color, note, skey, nkey = self._macro_interpret_eurostat_manuf(
                    meta['id'], latest, history
                )

                indicators.append({
                    'id': meta['id'],
                    'label': meta['label'],
                    'value': latest,
                    'unit': 'idx 2021',
                    'min': 85, 'max': 115,
                    'fill': fill,
                    'status': status, 'color': color, 'note': note,
                    'status_key': skey, 'note_key': nkey,
                    'history': history,
                    'source': 'Eurostat',
                    'date': latest_period,
                })

        except Exception as e:
            logger.warning("[INVESTO] Eurostat teiis090 erreur: %s", e)
            return self._eurostat_manuf_fallback()

        if not indicators:
            return self._eurostat_manuf_fallback()

        self._redis_write('investo:eurostat_manuf', indicators, ttl=21600)  # 6h
        return indicators

    def _macro_interpret_eurostat_manuf(self, indicator_id, value, history):
        """Interpretation de l'indice de production manufacturiere Eurostat (base 100=2021)."""
        # Calcul tendance (dernier vs avant-dernier)
        trend = ''
        if len(history) >= 2:
            delta = value - history[-2]
            if delta > 0.5:
                trend = ' (en hausse)'
            elif delta < -0.5:
                trend = ' (en baisse)'

        zone = indicator_id.replace('manuf_', '').upper()

        if value < 92:
            return ('Contraction forte', 'var(--inv-danger)',
                    f'Production industrielle {zone} en recul marque vs 2021{trend}',
                    f'{indicator_id}_contraction', f'{indicator_id}_contraction_note')
        if value < 98:
            return ('Sous reference', 'var(--inv-warn)',
                    f'Production {zone} sous le niveau de reference 2021{trend}',
                    f'{indicator_id}_below', f'{indicator_id}_below_note')
        if value < 103:
            return ('Stable', 'var(--inv-accent)',
                    f'Production {zone} proche du niveau 2021{trend}',
                    f'{indicator_id}_stable', f'{indicator_id}_stable_note')
        return ('Expansion', 'var(--inv-up)',
                f'Production {zone} au-dessus du niveau 2021{trend}',
                f'{indicator_id}_expansion', f'{indicator_id}_expansion_note')

    def _eurostat_manuf_fallback(self):
        """Fallback statique si Eurostat est indisponible."""
        result = []
        for mid, label, val in [('manuf_eu27', 'Prod. manuf. EU27', 101.6),
                                 ('manuf_fr', 'Prod. manuf. FR', 103.4),
                                 ('manuf_de', 'Prod. manuf. DE', 92.6)]:
            fill = self._macro_fill(val, 85, 115)
            status, color, note, skey, nkey = self._macro_interpret_eurostat_manuf(mid, val, [])
            result.append({
                'id': mid, 'label': label, 'value': val,
                'unit': 'idx 2021', 'min': 85, 'max': 115,
                'fill': fill, 'status': status, 'color': color, 'note': note,
                'status_key': skey, 'note_key': nkey,
                'history': [], 'source': 'fallback',
            })
        return result

    @staticmethod
    def _fred_history(obs, n=24):
        """FRED renvoie les observations de la plus recente a la plus ancienne
        (sort_order=desc) : garde les n plus recentes, en ordre chronologique.
        L'ancien [o for o in reversed(obs)][:24] gardait les 24 plus ANCIENNES
        des 30 : la courbe s'arretait 6 periodes avant la valeur affichee."""
        vals = [o['value'] for o in (obs or []) if o.get('value') is not None]
        return list(reversed(vals[:n]))

    @staticmethod
    def _macro_fill(value, vmin, vmax):
        """Calcule le remplissage 0-100 d'une gauge."""
        if vmax == vmin:
            return 50
        return max(0, min(100, round((value - vmin) / (vmax - vmin) * 100)))

    @staticmethod
    def _macro_interpret(indicator_id, value):
        """Retourne (status, color_css, note) pour un indicateur macro.
        Couleurs = tokens CSS var(--inv-*) pour cohérence avec les thèmes."""
        # Returns (status_fr, color, note_fr, status_key, note_key)
        # Frontend uses status_key/note_key for i18n, falls back to FR text
        if indicator_id == 'pmi':
            if value < 95:
                return ('Contraction', 'var(--inv-danger)', 'Production manufacturière en repli significatif', 'pmi_contraction', 'pmi_contraction_note')
            if value < 100:
                return ('Sous tendance', 'var(--inv-warn)', 'Production sous le niveau de référence 2017', 'pmi_below', 'pmi_below_note')
            if value < 105:
                return ('Expansion', 'var(--inv-up)', 'Production manufacturière en expansion modérée', 'pmi_expansion', 'pmi_expansion_note')
            return ('Expansion forte', 'var(--inv-up)', 'Croissance manufacturière soutenue', 'pmi_strong', 'pmi_strong_note')
        if indicator_id in ('curve', 'bund_curve'):
            if value < -0.2:
                return ('Inversée', 'var(--inv-danger)', 'Spread négatif — signal historique de ralentissement', 'curve_inverted', 'curve_inverted_note')
            if value < 0.1:
                return ('Plate', 'var(--inv-warn)', 'Courbe quasi-plate — vigilance', 'curve_flat', 'curve_flat_note')
            return ('Normale', 'var(--inv-up)', 'Courbe des taux normale — pas de stress', 'curve_normal', 'curve_normal_note')
        if indicator_id == 'vix':
            if value > 30:
                return ('Stress', 'var(--inv-danger)', 'Volatilité élevée — stress de marché', 'vix_stress', 'vix_stress_note')
            if value > 20:
                return ('Élevé', 'var(--inv-warn)', 'Volatilité au-dessus de la moyenne', 'vix_high', 'vix_high_note')
            return ('Calme', 'var(--inv-up)', 'Volatilité implicite contenue', 'vix_calm', 'vix_calm_note')
        if indicator_id == 'fg':
            if value < 25:
                return ('Peur extrême', 'var(--inv-danger)', 'Sentiment très négatif — opportunité contrarian', 'fg_extreme_fear', 'fg_extreme_fear_note')
            if value < 45:
                return ('Peur', 'var(--inv-warn)', 'Prudence sur les marchés', 'fg_fear', 'fg_fear_note')
            if value < 55:
                return ('Neutre', 'var(--inv-risk-mod)', 'Sentiment équilibré', 'fg_neutral', 'fg_neutral_note')
            if value < 75:
                return ('Avidité', 'var(--inv-warn)', 'Appétit pour le risque', 'fg_greed', 'fg_greed_note')
            return ('Avidité extrême', 'var(--inv-danger)', 'Euphorie — risque de correction', 'fg_extreme_greed', 'fg_extreme_greed_note')
        if indicator_id in ('dxy', 'eurusd'):
            if indicator_id == 'eurusd':
                if value > 1.12:
                    return ('Euro fort', 'var(--inv-up)', 'EUR/USD élevé — compétitivité EU réduite', 'eurusd_strong', 'eurusd_strong_note')
                if value > 1.05:
                    return ('Neutre', 'var(--inv-risk-mod)', 'EUR/USD dans sa fourchette moyenne', 'eurusd_neutral', 'eurusd_neutral_note')
                if value > 0.98:
                    return ('Euro faible', 'var(--inv-warn)', 'EUR/USD sous pression', 'eurusd_weak', 'eurusd_weak_note')
                return ('Parité/sous', 'var(--inv-danger)', 'EUR/USD sous la parité — stress', 'eurusd_parity', 'eurusd_parity_note')
            if value > 108:
                return ('Très ferme', 'var(--inv-warn)', 'Dollar fort — pression sur émergents & matières', 'dxy_very_strong', 'dxy_very_strong_note')
            if value > 100:
                return ('Ferme', 'var(--inv-risk-mod)', 'Dollar soutenu', 'dxy_strong', 'dxy_strong_note')
            if value > 95:
                return ('Neutre', 'var(--inv-up)', 'Dollar dans sa fourchette moyenne', 'dxy_neutral', 'dxy_neutral_note')
            return ('Faible', 'var(--inv-warn)', 'Dollar faible — soutien aux matières premières', 'dxy_weak', 'dxy_weak_note')
        if indicator_id == 'hy':
            if value > 6:
                return ('Stress', 'var(--inv-danger)', 'Spreads écartés — stress de crédit', 'hy_stress', 'hy_stress_note')
            if value > 4.5:
                return ('Élevé', 'var(--inv-warn)', 'Spreads au-dessus de la moyenne', 'hy_high', 'hy_high_note')
            if value > 3:
                return ('Modéré', 'var(--inv-risk-mod)', 'Spreads HY dans la norme', 'hy_moderate', 'hy_moderate_note')
            return ('Détendu', 'var(--inv-up)', 'Spreads serrés — peu de stress crédit', 'hy_relaxed', 'hy_relaxed_note')
        if indicator_id == 'pmi_eu':
            if value < 46:
                return ('Contraction', 'var(--inv-danger)', 'PMI manufacturing EU en zone de contraction', 'pmi_eu_contraction', 'pmi_eu_contraction_note')
            if value < 50:
                return ('Sous 50', 'var(--inv-warn)', 'PMI EU sous le seuil d\'expansion', 'pmi_eu_below', 'pmi_eu_below_note')
            if value < 55:
                return ('Expansion', 'var(--inv-up)', 'PMI EU en zone d\'expansion modérée', 'pmi_eu_expansion', 'pmi_eu_expansion_note')
            return ('Expansion forte', 'var(--inv-up)', 'PMI manufacturing EU dynamique', 'pmi_eu_strong', 'pmi_eu_strong_note')
        if indicator_id == 'bund10y':
            if value > 3.0:
                return ('Élevé', 'var(--inv-warn)', 'Taux Bund élevé — pression sur financement EU', 'bund_high', 'bund_high_note')
            if value > 2.0:
                return ('Modéré', 'var(--inv-risk-mod)', 'Bund 10Y dans sa fourchette récente', 'bund_moderate', 'bund_moderate_note')
            if value > 1.0:
                return ('Bas', 'var(--inv-up)', 'Taux Bund contenus', 'bund_low', 'bund_low_note')
            return ('Très bas', 'var(--inv-up)', 'Bund 10Y historiquement bas', 'bund_very_low', 'bund_very_low_note')
        if indicator_id == 'ust10y':
            if value > 5.0:
                return ('Très élevé', 'var(--inv-danger)', 'UST 10Y > 5% — stress obligataire majeur', 'ust_very_high', 'ust_very_high_note')
            if value > 4.0:
                return ('Élevé', 'var(--inv-warn)', 'UST 10Y élevé — pression sur valorisations', 'ust_high', 'ust_high_note')
            if value > 3.0:
                return ('Modéré', 'var(--inv-risk-mod)', 'UST 10Y dans sa fourchette récente', 'ust_moderate', 'ust_moderate_note')
            if value > 2.0:
                return ('Bas', 'var(--inv-up)', 'UST 10Y contenu', 'ust_low', 'ust_low_note')
            return ('Très bas', 'var(--inv-up)', 'UST 10Y historiquement bas — politique accommodante', 'ust_very_low', 'ust_very_low_note')
        if indicator_id == 'oat10y':
            if value > 4.0:
                return ('Élevé', 'var(--inv-danger)', 'OAT 10Y élevé — pression sur dette française', 'oat_high', 'oat_high_note')
            if value > 3.0:
                return ('Tendu', 'var(--inv-warn)', 'OAT France sous tension', 'oat_tense', 'oat_tense_note')
            if value > 2.0:
                return ('Modéré', 'var(--inv-risk-mod)', 'OAT 10Y dans sa fourchette récente', 'oat_moderate', 'oat_moderate_note')
            if value > 1.0:
                return ('Bas', 'var(--inv-up)', 'OAT 10Y contenus', 'oat_low', 'oat_low_note')
            return ('Très bas', 'var(--inv-up)', 'OAT historiquement bas', 'oat_very_low', 'oat_very_low_note')
        if indicator_id == 'jgb10y':
            if value > 1.5:
                return ('Historiquement haut', 'var(--inv-warn)', 'JGB 10Y en hausse — fin de la politique ZIRP', 'jgb_high', 'jgb_high_note')
            if value > 0.8:
                return ('En hausse', 'var(--inv-risk-mod)', 'JGB 10Y au-dessus du plafond YCC historique', 'jgb_rising', 'jgb_rising_note')
            if value > 0.2:
                return ('Modéré', 'var(--inv-up)', 'JGB 10Y dans la bande YCC élargie', 'jgb_moderate', 'jgb_moderate_note')
            if value > -0.1:
                return ('Bas', 'var(--inv-up)', 'JGB 10Y proche de zéro', 'jgb_low', 'jgb_low_note')
            return ('Négatif', 'var(--inv-risk-mod)', 'JGB 10Y en territoire négatif — NIRP actif', 'jgb_negative', 'jgb_negative_note')
        if indicator_id == 'cgb10y':
            if value > 3.5:
                return ('Élevé', 'var(--inv-warn)', 'CGB 10Y élevé — resserrement monétaire PBOC', 'cgb_high', 'cgb_high_note')
            if value > 2.8:
                return ('Modéré', 'var(--inv-risk-mod)', 'CGB 10Y dans sa fourchette récente', 'cgb_moderate', 'cgb_moderate_note')
            if value > 2.0:
                return ('Bas', 'var(--inv-up)', 'CGB 10Y contenu — stimulus monétaire', 'cgb_low', 'cgb_low_note')
            return ('Très bas', 'var(--inv-up)', 'CGB 10Y très bas — assouplissement agressif PBOC', 'cgb_very_low', 'cgb_very_low_note')
        if indicator_id == 'tips10y':
            if value > 2.5:
                return ('Restrictif', 'var(--inv-warn)', 'Taux réel élevé — frein croissance & valorisations', 'tips_restrictive', 'tips_restrictive_note')
            if value > 1.5:
                return ('Positif', 'var(--inv-risk-mod)', 'Taux réel positif — normalisation', 'tips_positive', 'tips_positive_note')
            if value > 0.5:
                return ('Modéré', 'var(--inv-up)', 'Taux réel modéré', 'tips_moderate', 'tips_moderate_note')
            if value > 0:
                return ('Faible', 'var(--inv-up)', 'Taux réel proche de zéro', 'tips_low', 'tips_low_note')
            return ('Négatif', 'var(--inv-risk-mod)', 'Taux réel négatif — politique ultra-accommodante', 'tips_negative', 'tips_negative_note')
        if indicator_id == 'bei10y':
            if value > 3.0:
                return ('Inflation anticipée', 'var(--inv-danger)', 'Marché anticipe une inflation élevée', 'bei_high', 'bei_high_note')
            if value > 2.5:
                return ('Au-dessus cible', 'var(--inv-warn)', 'Anticipations au-dessus de la cible Fed 2%', 'bei_above_target', 'bei_above_target_note')
            if value > 2.0:
                return ('Sur cible', 'var(--inv-up)', 'Anticipations proches de la cible 2%', 'bei_on_target', 'bei_on_target_note')
            if value > 1.5:
                return ('Sous cible', 'var(--inv-risk-mod)', 'Anticipations sous la cible Fed', 'bei_below_target', 'bei_below_target_note')
            return ('Déflation', 'var(--inv-danger)', 'Anticipations déflationnistes', 'bei_deflation', 'bei_deflation_note')
        if indicator_id == 'credit_gap':
            if value > 10:
                return ('Surchauffe', 'var(--inv-danger)', 'Credit gap élevé — risque de bulle Bâle III', 'cg_overheat', 'cg_overheat_note')
            if value > 2:
                return ('Au-dessus tendance', 'var(--inv-warn)', 'Crédit au-dessus de la tendance long terme', 'cg_above', 'cg_above_note')
            if value > -2:
                return ('Normal', 'var(--inv-up)', 'Credit gap dans la norme', 'cg_normal', 'cg_normal_note')
            return ('Sous tendance', 'var(--inv-risk-mod)', 'Crédit sous la tendance — désendettement', 'cg_below', 'cg_below_note')
        if indicator_id == 'reer':
            if value > 115:
                return ('Surévalué', 'var(--inv-warn)', 'Monnaie surévaluée en termes réels — perte compétitivité', 'reer_overvalued', 'reer_overvalued_note')
            if value > 105:
                return ('Fort', 'var(--inv-risk-mod)', 'REER au-dessus de la moyenne', 'reer_strong', 'reer_strong_note')
            if value > 95:
                return ('Neutre', 'var(--inv-up)', 'REER dans sa fourchette d\'équilibre', 'reer_neutral', 'reer_neutral_note')
            return ('Faible', 'var(--inv-warn)', 'Monnaie sous-évaluée — avantage compétitif', 'reer_weak', 'reer_weak_note')
        return ('N/A', 'var(--inv-risk-mod)', '', 'na', 'na')

    @staticmethod
    def _macro_fallback(indicator_id):
        """Indicateur dont la source n'a pas répondu : publié ABSENT (valeur None, « non disponible »).
        Jusqu'au 16/10/2026 (audit I3), des nombres arbitraires étaient servis à la place (VIX 18,5 « Calme »,
        courbe −0,42 « Inversée », HY 3,82 « Détendu »...), et un indicateur inconnu recevait ceux du VIX."""
        return {'value': None, 'fill': None, 'status': 'Non disponible', 'status_key': 'unavailable',
                'color': 'var(--inv-dim)', 'note': 'Source indisponible — aucune valeur publiée',
                'note_key': 'unavailable_note', 'donnees_reelles': False, 'available': False,
                'history': [], 'source': 'unavailable'}

    # ------------------------------------------------------------------ reports
    # ── Prompt templates par langue ──────────────────────────────
    _REPORT_PROMPTS = {
        'fr': {
            'system': (
                "Tu es un analyste geopolitique senior specialise en investissement "
                "matieres premieres strategiques. Tu rediges exclusivement en francais. "
                "Utilise des titres avec ## et des listes a puces. "
                "Ne reponds JAMAIS en anglais, meme partiellement."
            ),
            'general': (
                "Redige un rapport strategique de 300-500 mots couvrant :\n"
                "1) Situation geopolitique globale et risques majeurs\n"
                "2) Impact sur les matieres premieres et secteurs cles\n"
                "3) Recommandations de positionnement (secteurs a surveiller, pays a risque)\n"
                "4) Signaux faibles a surveiller cette semaine.\n"
            ),
            'sector': "Redige un rapport de 200-400 mots sur le secteur '{target}' : tendances geopolitiques, supply chain, risques, actifs a surveiller, scenarios a 30 jours.",
            'country': "Redige un rapport risque-pays de 200-400 mots sur '{target}' : stabilite politique, sanctions, risques economiques, impact investisseur, scenarios a 30 jours.",
            'reminder': "\n\nIMPORTANT: Tout le rapport doit etre redige en francais. Aucun passage en anglais.",
        },
        'en': {
            'system': (
                "You are a senior geopolitical analyst specialized in strategic commodities "
                "investment. You write exclusively in English. "
                "Use ## headings and bullet points. "
                "NEVER respond in any other language."
            ),
            'general': (
                "Write a strategic report of 300-500 words covering:\n"
                "1) Global geopolitical situation and major risks\n"
                "2) Impact on commodities and key sectors\n"
                "3) Positioning recommendations (sectors to watch, countries at risk)\n"
                "4) Weak signals to monitor this week.\n"
            ),
            'sector': "Write a 200-400 word report on the '{target}' sector: geopolitical trends, supply chain, risks, assets to watch, 30-day scenarios.",
            'country': "Write a 200-400 word country risk report on '{target}': political stability, sanctions, economic risks, investor impact, 30-day scenarios.",
            'reminder': "\n\nIMPORTANT: The entire report must be written in English.",
        },
        'es': {
            'system': (
                "Eres un analista geopolitico senior especializado en inversion en materias "
                "primas estrategicas. Escribes exclusivamente en espanol. "
                "Usa titulos con ## y listas con viñetas. "
                "NUNCA respondas en otro idioma."
            ),
            'general': (
                "Redacta un informe estrategico de 300-500 palabras cubriendo:\n"
                "1) Situacion geopolitica global y riesgos principales\n"
                "2) Impacto en materias primas y sectores clave\n"
                "3) Recomendaciones de posicionamiento\n"
                "4) Señales debiles a vigilar esta semana.\n"
            ),
            'sector': "Redacta un informe de 200-400 palabras sobre el sector '{target}': tendencias geopoliticas, cadena de suministro, riesgos, activos a vigilar, escenarios a 30 dias.",
            'country': "Redacta un informe de riesgo-pais de 200-400 palabras sobre '{target}': estabilidad politica, sanciones, riesgos economicos, impacto inversor, escenarios a 30 dias.",
            'reminder': "\n\nIMPORTANTE: Todo el informe debe estar redactado en espanol.",
        },
        'ru': {
            'system': (
                "Ты старший геополитический аналитик, специализирующийся на инвестициях "
                "в стратегическое сырье. Пишешь исключительно на русском языке. "
                "Используй заголовки ## и маркированные списки. "
                "НИКОГДА не отвечай на другом языке."
            ),
            'general': (
                "Напиши стратегический отчет на 300-500 слов, охватывающий:\n"
                "1) Глобальная геополитическая ситуация и основные риски\n"
                "2) Влияние на сырьевые товары и ключевые секторы\n"
                "3) Рекомендации по позиционированию\n"
                "4) Слабые сигналы для мониторинга на этой неделе.\n"
            ),
            'sector': "Напиши отчет на 200-400 слов о секторе '{target}': геополитические тенденции, цепочки поставок, риски, активы для наблюдения, сценарии на 30 дней.",
            'country': "Напиши страновой отчет на 200-400 слов о '{target}': политическая стабильность, санкции, экономические риски, влияние на инвесторов, сценарии на 30 дней.",
            'reminder': "\n\nВАЖНО: Весь отчет должен быть написан на русском языке.",
        },
        'zh': {
            'system': (
                "你是一位资深地缘政治分析师，专注于战略大宗商品投资。"
                "你只用中文撰写报告。使用##标题和项目符号列表。"
                "绝对不要用其他语言回答。"
            ),
            'general': (
                "撰写一份300-500字的战略报告，涵盖：\n"
                "1) 全球地缘政治形势和主要风险\n"
                "2) 对大宗商品和关键行业的影响\n"
                "3) 仓位建议（需关注的行业、高风险国家）\n"
                "4) 本周需监测的弱信号。\n"
            ),
            'sector': "撰写一份200-400字的'{target}'行业报告：地缘政治趋势、供应链、风险、需关注资产、30天情景分析。",
            'country': "撰写一份200-400字的'{target}'国家风险报告：政治稳定性、制裁、经济风险、投资者影响、30天情景分析。",
            'reminder': "\n\n重要：整篇报告必须用中文撰写。",
        },
    }

    # Mots indicateurs de langue pour validation post-generation
    _LANG_MARKERS = {
        'fr': ['le ', 'la ', 'les ', 'des ', 'une ', 'est ', 'sont ', 'dans ', 'pour ', 'avec '],
        'en': ['the ', 'and ', 'for ', 'with ', 'this ', 'that ', 'from ', 'are ', 'has '],
        'es': ['el ', 'la ', 'los ', 'las ', 'una ', 'del ', 'con ', 'para ', 'por '],
        'ru': ['и ', 'в ', 'на ', 'что ', 'для ', 'по ', 'от ', 'из ', 'это '],
        'zh': ['的', '了', '在', '是', '和', '与', '对', '于'],
    }

    def _validate_report_language(self, content, lang):
        """Verifie que le contenu est bien dans la langue attendue.
        Retourne True si >= 30% des marqueurs de la langue cible sont presents."""
        if not content or lang not in self._LANG_MARKERS:
            return True  # pas de validation possible
        text_lower = content.lower()
        markers = self._LANG_MARKERS[lang]
        hits = sum(1 for m in markers if m in text_lower)
        ratio = hits / len(markers)
        # Pour le chinois, un seul caractere suffit
        if lang == 'zh':
            return ratio >= 0.2
        return ratio >= 0.3

    def _enrich_report_macro(self, context_parts, topic, country):
        """Injecte donnees macro FMI/BRI/Stress/Eurostat dans le contexte du rapport."""
        # Stress Index composite
        try:
            stress = self._redis_read_raw('stress:index')
            if stress:
                import json
                si = json.loads(stress) if isinstance(stress, str) else stress
                if si.get('success') and si.get('score') is not None:
                    context_parts.append(
                        f"Stress Index global: {si['score']}/100 ({si.get('level','?')}), "
                        f"{si.get('data_quality',{}).get('available_sources',0)}/4 sources actives")
        except Exception:
            pass

        # Données FMI/BRI pour rapport pays ou general
        target_countries = []
        if topic == 'country' and country:
            target_countries = [country.upper()]
        else:
            # Top 3 pays a risque pour le rapport general
            cached = self._redis_read('investo:countries') or []
            target_countries = [c['code'] for c in sorted(
                cached, key=lambda c: c.get('risk', 0), reverse=True
            )[:3] if c.get('code')]

        for iso2 in target_countries[:3]:
            parts = []
            # FMI — previsions WEO
            try:
                imf = self._get_imf_connector()
                weo = imf.get_weo_forecasts(iso2) if imf else {}
                if weo:
                    gdp = weo.get('gdp_growth', {})
                    infl = weo.get('inflation', {})
                    ca = weo.get('current_account', {})
                    items = []
                    if gdp.get('current') is not None:
                        items.append(f"PIB {gdp['current']}%")
                        if gdp.get('next') is not None:
                            items.append(f"prev {gdp['next']}%")
                    if infl.get('current') is not None:
                        items.append(f"inflation {infl['current']}%")
                    if ca.get('current') is not None:
                        items.append(f"balance courante {ca['current']}% PIB")
                    if items:
                        parts.append("FMI WEO: " + ", ".join(items))
            except Exception:
                pass

            # BRI — credit gap + REER + immobilier + credit total
            try:
                bis = self._get_bis_connector()
                if bis:
                    cg = bis.get_credit_gap(iso2)
                    if cg and cg.get('latest_value') is not None:
                        val = cg['latest_value']
                        alert = " (ALERTE)" if abs(float(val)) > 10 else ""
                        parts.append(f"BRI credit gap: {val}pp{alert}")
                    reer = bis.get_reer(iso2)
                    if reer and reer.get('latest_value') is not None:
                        val = float(reer['latest_value'])
                        label = "surévalué" if val > 115 else ("sous-évalué" if val < 85 else "neutre")
                        parts.append(f"BRI REER: {val:.1f} ({label})")
                    prop = bis.get_series(iso2, 'property_prices', periods=4)
                    if prop and prop.get('latest_value') is not None:
                        val = float(prop['latest_value'])
                        alert = " (bulle?)" if val > 200 else ""
                        parts.append(f"BRI immobilier: {val:.0f}{alert}")
                    ct = bis.get_series(iso2, 'credit_total', periods=4)
                    if ct and ct.get('latest_value') is not None:
                        val = float(ct['latest_value'])
                        alert = " (dette elevee)" if val > 200 else ""
                        parts.append(f"BRI credit total: {val:.0f}% PIB{alert}")
            except Exception:
                pass

            if parts:
                context_parts.append(f"Macro {iso2}: " + " | ".join(parts))

        # Eurostat EU dashboard (rapport general uniquement)
        if topic == 'general':
            try:
                eu_data = self._redis_read_raw('eurostat:eu_dashboard')
                if eu_data:
                    import json
                    eu = json.loads(eu_data) if isinstance(eu_data, str) else eu_data
                    if isinstance(eu, dict) and eu.get('success'):
                        dashboard = eu.get('dashboard', {})
                        fr = dashboard.get('FR', {})
                        de = dashboard.get('DE', {})
                        items = []
                        for c, label in [(fr, 'FR'), (de, 'DE')]:
                            if not c:
                                continue
                            gdp = c.get('gdp', {}).get('value')
                            infl = c.get('inflation', {}).get('value')
                            unemp = c.get('unemployment', {}).get('value')
                            sub = []
                            if gdp is not None:
                                sub.append(f"PIB {gdp}%")
                            if infl is not None:
                                sub.append(f"infl {infl}%")
                            if unemp is not None:
                                sub.append(f"chom {unemp}%")
                            if sub:
                                items.append(f"{label}({', '.join(sub)})")
                        if items:
                            context_parts.append("Eurostat UE: " + " | ".join(items))
            except Exception:
                pass

    def _enrich_report_quant(self, context_parts, topic):
        """Injecte les signaux Quant Lab dans le contexte du rapport LLM.

        Une section par indicateur, chacune isolee : une donnee malformee ne
        supprime plus toutes les sections suivantes.
        """
        if not self._redis:
            return

        def read(key):
            raw = self._redis.get(key)
            if not raw:
                return None
            data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
            return data if isinstance(data, dict) else None

        def _fmt(v, spec):
            return format(v, spec) if isinstance(v, (int, float)) else '—'     # absent : « — », pas 0

        def score_of(payload, key):
            """Les interpreteurs ecrivent {'score', 'level', ...} sous cpi/cci/..."""
            val = payload.get(key)
            if isinstance(val, dict):
                return val.get('score'), val.get('level', ''), val
            return val, payload.get(key + '_level', ''), {}

        def carry():
            c = read('economic:carry_trade:signals')
            if c:
                cpi, lvl, _ = score_of(c, 'cpi')
                if isinstance(cpi, (int, float)):
                    n_sig = len(c.get('signals', []))
                    context_parts.append(f"Carry Trade Pressure Index: {cpi:.0f}/100 ({lvl}), {n_sig} signaux actifs")

        def cascade():
            c = read('economic:cascade_index:signals')
            if c:
                cci, lvl, detail = score_of(c, 'cci')
                if isinstance(cci, (int, float)):
                    comps = detail.get('components') or c.get('components') or {}
                    hot = []
                    for k, v in comps.items():
                        v = v.get('score') if isinstance(v, dict) else v
                        if isinstance(v, (int, float)) and v > 40:
                            hot.append(f"{k}:{v:.0f}")
                    txt = f"Crisis Cascade Index: {cci:.0f}/100 ({lvl})"
                    if hot:
                        txt += f" — composantes elevees: {', '.join(hot[:4])}"
                    context_parts.append(txt)

        def correlations():
            corr = read('economic:correlations:signals')
            reg = (corr or {}).get('regime')
            if isinstance(reg, dict) and reg.get('regime'):
                # Régime sous regime.regime, score sous regime_score.score (avant : le dictionnaire entier, sans score)
                score = (corr.get('regime_score') or {}).get('score')
                txt = f"Correlation Regime: {reg['regime']}"
                if isinstance(score, (int, float)):
                    txt += f" (score {score:.0f}/100)"
                anomalies = corr.get('anomalies', [])
                if anomalies:
                    txt += f" — anomalies: {', '.join(str(a.get('pair', '')) for a in anomalies[:3])}"
                context_parts.append(txt)

        def regime():
            r = read('economic:market_regime:signals')
            if r and r.get('regime'):
                r_score = r.get('composite_score', r.get('score'))
                conf = r.get('confidence')
                txt = f"Market Regime: {r.get('regime_label') or r['regime']}"
                details = []
                if isinstance(r_score, (int, float)):
                    details.append(f"score {r_score:.0f}/100")
                if isinstance(conf, (int, float)):
                    # confiance 0-1 cote detecteur
                    details.append(f"confiance {conf * 100 if conf <= 1 else conf:.0f}%")
                if details:
                    txt += f" ({', '.join(details)})"
                transitions = r.get('transitions', [])
                if transitions and isinstance(transitions[0], dict):
                    txt += f" — transition imminente: {transitions[0].get('label', '')}"
                context_parts.append(txt)

        def logistics():
            lsi = read('economic:logistics_stress:signals')
            if lsi and lsi.get('score') is not None:
                lvl = lsi.get('level_label', '')
                corridors = lsi.get('corridors', [])
                stressed = [c for c in corridors if isinstance(c, dict) and (c.get('stress') or 0) > 30]
                txt = f"Logistics Stress Index: {lsi['score']}/100 ({lvl})"
                if stressed:
                    txt += f" — corridors tendus: {', '.join(c.get('label', c.get('id', '')) for c in stressed[:3])}"
                context_parts.append(txt)

        def game_theory():
            gt_alerts = []
            for key, label in (('game_theory:ormuz:latest', 'Ormuz'),
                               ('game_theory:red_sea:latest', 'Mer Rouge'),
                               ('game_theory:taiwan:latest', 'Taiwan'),
                               ('game_theory:kashmir:latest', 'Cachemire')):
                gt = read(key)
                if gt and gt.get('overall_risk') in ('HIGH', 'CRITICAL'):
                    gt_alerts.append(f"{label} ({gt['overall_risk']}, escalation {gt.get('escalation_belief', '')})")
            if gt_alerts:
                context_parts.append("Game Theory alertes: " + "; ".join(gt_alerts))

        def icr():
            i = read('economic:icr:FR:signals')
            if i and isinstance(i.get('icr_index'), (int, float)):
                txt = (f"Indice Coût Réel (France): {i['icr_index']:.1f} ({i.get('level_label', '')}), "
                       f"divergence IPC {_fmt(i.get('divergence'), '+.1f')} pts, "
                       f"Engel {_fmt(i.get('engel_coefficient'), '.3f')}")
                high_sigs = [x for x in i.get('signals', []) if x.get('severity') == 'high']
                if high_sigs:
                    txt += f" — alertes: {', '.join(x.get('type', '') for x in high_sigs[:3])}"
                context_parts.append(txt)
            # Taux d'effort contraint par quintile (enquête HBS revalorisée, revenus EU-SILC), en intervalle
            eff = read('economic:icr:FR:effort:quintiles')
            if eff and eff.get('status') == 'ok':
                for qk in ('QU1', 'QU3'):
                    q = (eff.get('quintiles') or {}).get(qk)
                    if q and isinstance(q.get('effort_low'), (int, float)):
                        sq = ' ⚠ SQUEEZE' if q.get('squeeze_alert') else ''
                        context_parts.append(
                            f"Taux d'effort {q.get('label', qk)} : {q['effort_low']:.0f}-{q['effort_high']:.0f} % du "
                            f"revenu en dépenses contraintes ({q['change_low']:+.1f} à {q['change_high']:+.1f} pts "
                            f"depuis l'enquête){sq}")

        def bond_equity():
            bed = read('economic:bond_equity_divergence:signals')
            if bed and isinstance(bed.get('score'), (int, float)):
                txt = f"Divergence Bonds/Actions: {bed['score']:.0f}/100 ({bed.get('level_label', '')})"
                high_sigs = [x for x in bed.get('signals', []) if x.get('severity') == 'high']
                if high_sigs:
                    txt += f" — {', '.join(x.get('type', '') for x in high_sigs[:3])}"
                if isinstance(bed.get('vix'), (int, float)):
                    txt += f", VIX {bed['vix']:.1f}"
                context_parts.append(txt)

        def fear_greed():
            # economic:fear_greed:composite n'a pas de producteur : composite Quant-Lab
            fg = read('economic:market_fear_greed:latest')
            if fg:
                val = fg.get('value', fg.get('score'))
                if isinstance(val, (int, float)):
                    context_parts.append(f"Fear & Greed Market: {val:.0f}/100 ({fg.get('classification', '')})")

        def patterns():
            # Même garde qu'OMEGA et les autres contextes (P1, 17/10/2026) : une concordance n'entre dans un rapport
            # que si le moteur la déclare prête (modèle v2, chaînes et couverture suffisantes). Avant : seuil 0,50 seul.
            conc = read('pattern:concordance:latest')
            matches = (conc or {}).get('matches', [])
            if matches and (conc or {}).get('injection_ready') is True:
                top = matches[0]
                spy_out = (top.get('avg_outcome') or {}).get('spy_change')
                txt = (f"Pattern Concordance: {top.get('pattern_type', '')} "
                       f"(score={top['concordance_score']:.2f}, "
                       f"{top.get('chain_count', 0)} precedents)")
                if isinstance(spy_out, (int, float)):
                    txt += f" — outcome historique S&P {spy_out:+.1f}%"
                context_parts.append(txt)

        for section in (carry, cascade, correlations, regime, logistics, game_theory,
                        icr, bond_equity, fear_greed, patterns):
            try:
                section()
            except Exception as e:
                logger.debug("[INVESTO] Quant Lab enrichment %s: %s", section.__name__, e)

    def _redis_read_raw(self, key):
        """Lit une cle Redis brute (sans prefixe investo:)."""
        try:
            if self._redis:
                return self._redis.get(key)
        except Exception:
            pass
        return None

    REPORT_TOPICS = ('general', 'sector', 'country')

    def generate_investment_report(self, topic='general', sector=None, country=None, lang='fr'):
        """Genere un rapport IA geopolitique investissement dans la langue demandee."""
        # Entrees validees (la route est publique pour les comptes connectes)
        topic = topic if topic in self.REPORT_TOPICS else 'general'
        lang = lang if isinstance(lang, str) and lang in self._REPORT_PROMPTS else 'fr'
        sector_info = next((x for x in SECTORS if isinstance(sector, str) and x['id'] == sector), None)
        country = country.upper() if isinstance(country, str) else None
        country_info = next((c for c in COUNTRIES if c['code'] == country), None)
        sector = sector_info['id'] if sector_info else None
        country = country_info['code'] if country_info else None
        if topic == 'sector' and not sector_info:
            return {'success': False, 'error': 'Secteur inconnu'}
        if topic == 'country' and not country_info:
            return {'success': False, 'error': 'Pays inconnu'}
        context_parts = []

        # Enrichir le prompt avec les données live du board
        cached_countries = self._redis_read('investo:countries') or []
        if cached_countries:
            top_risk = sorted(cached_countries, key=lambda c: c.get('risk', 0), reverse=True)[:3]
            context_parts.append("Pays a plus haut risque: " + ", ".join(
                f"{c['label']} ({c.get('risk',0)})" for c in top_risk))

        cached_alerts = self._redis_read('investo:alerts') or []
        if cached_alerts:
            critical = [a for a in cached_alerts if a.get('severity') in ('critical', 'high')][:3]
            if critical:
                context_parts.append("Alertes recentes: " + "; ".join(
                    a.get('title', '') for a in critical))

        cached_signals = self._redis_read('investo:weak_signals') or []
        hot_signals = [s for s in cached_signals if self.is_signal(s)]
        if hot_signals:
            # presse : lecture du module des signaux faibles (addendum 128) ; structurel : son titre (addendum 127)
            context_parts.append("Signaux faibles: " + ", ".join(
                s.get('title', '') if s.get('structural') else f"{s.get('sector', '')} (ecart {s['z']:+.1f})"
                for s in hot_signals if s.get('structural') or s.get('z') is not None))

        # ── Enrichissement macro FMI/BRI/Stress/Eurostat ──
        self._enrich_report_macro(context_parts, topic, country)

        # ── Enrichissement Quant Lab (Carry, Cascade, Regime, LSI, Game Theory) ──
        self._enrich_report_quant(context_parts, topic)

        # ── Enrichissement temporel cross-module (Archiviste V5) ──
        try:
            from Flask.utils.temporal_helper import fetch_temporal_context, format_for_investo
            tq_query = country or sector or 'geopolitique mondiale'
            tq_data = fetch_temporal_context(tq_query, days=30)
            tq_text = format_for_investo(tq_data, topic=topic, country=country, sector=sector)
            if tq_text:
                context_parts.append(tq_text)
        except Exception:
            pass

        context = "\n".join(context_parts) if context_parts else ""

        # Selectionner les templates dans la langue cible
        tpl = self._REPORT_PROMPTS.get(lang, self._REPORT_PROMPTS['fr'])

        # Construire le prompt — system + instruction + contexte + rappel
        # Libelle lisible ("Semi-conducteurs", "Japon") plutot que l'identifiant
        target = (sector_info or {}).get('label') or (country_info or {}).get('label') or ''
        if topic == 'sector':
            instruction = tpl['sector'].format(target=target)
        elif topic == 'country':
            instruction = tpl['country'].format(target=target)
        else:
            instruction = tpl['general']

        date_str = datetime.utcnow().strftime('%Y-%m-%d')
        prompt_parts = [tpl['system'], '', instruction]
        if context:
            prompt_parts.append(f"\nDate: {date_str}. Contexte live:\n{context}")
        else:
            prompt_parts.append(f"\nDate: {date_str}.")
        prompt_parts.append(tpl['reminder'])
        prompt = "\n".join(prompt_parts)

        llm = self._get_llm_service()
        if not llm:
            return {'success': False, 'error': 'LLM non disponible'}

        try:
            result = llm.generate(prompt, report_type='geopolitical', provider_id=None)
            if result.get('success') and result.get('content'):
                content = result['content'][:5000]

                # Validation langue — si mauvaise langue, re-tenter une fois
                if not self._validate_report_language(content, lang):
                    logger.warning("[INVESTO] Report langue incorrecte (attendu=%s), retry", lang)
                    retry_prompt = tpl['reminder'].strip() + "\n\n" + prompt
                    retry = llm.generate(retry_prompt, report_type='geopolitical', provider_id=None)
                    if retry.get('success') and retry.get('content'):
                        retry_content = retry['content'][:5000]
                        if self._validate_report_language(retry_content, lang):
                            content = retry_content
                            result = retry
                        # sinon on garde le premier contenu

                report = {
                    # Secondes + suffixe aleatoire : deux rapports dans la meme minute
                    # partageaient l'identifiant
                    'id': f"inv-{topic}-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4]}",
                    'generated': datetime.utcnow().isoformat(),
                    'topic': topic,
                    'sector': sector,
                    'country': country,
                    'lang': lang,
                    'model': result.get('model', 'unknown'),
                    'provider': result.get('provider', 'unknown'),
                    'content': content,
                    'context_sources': len(context_parts),
                }
                self._store_report(report)
                return {'success': True, 'report': report}
            llm_error = result.get('error', 'Reponse LLM vide')
            logger.warning("[INVESTO] LLM echec: %s (provider=%s)", llm_error, result.get('provider'))
            return {'success': False, 'error': f'LLM: {llm_error}'}
        except Exception as e:
            logger.error("[INVESTO] Report generation exception: %s", e)
            return {'success': False, 'error': f'Exception: {e}'}

    REPORTS_HISTORY_MAX = 20

    def _store_report(self, report):
        """Stocke un rapport dans l'historique Redis (FIFO).

        Lecture-modification-ecriture sous WATCH : deux generations simultanees
        ne s'ecrasent plus mutuellement.
        """
        r = self._redis
        if not r:
            return
        key = 'investo:reports:history'
        for _ in range(5):
            try:
                with r.pipeline() as pipe:
                    pipe.watch(key)
                    raw = pipe.get(key)
                    history = json.loads(raw) if raw else []
                    if not isinstance(history, list):
                        history = []
                    history.insert(0, report)
                    pipe.multi()
                    pipe.setex(key, 86400 * 7,
                               json.dumps(history[:self.REPORTS_HISTORY_MAX], default=str))
                    pipe.execute()
                    return
            except Exception as e:
                if type(e).__name__ != 'WatchError':
                    logger.error("[INVESTO] _store_report: %s", e)
                    return
        logger.warning("[INVESTO] _store_report: conflit d'ecriture persistant")

    def get_reports_history(self):
        """Retourne l'historique des rapports (Investo + pipeline IA Beat)."""
        investo = self._redis_read('investo:reports:history') or []
        if investo:
            return investo
        # Fallback : lire les rapports IA Beat depuis instance/reports/
        try:
            from pathlib import Path
            reports_dir = Path(__file__).parent.parent.parent.parent / 'instance' / 'reports'
            if not reports_dir.exists():
                return []
            results = []
            for f in sorted(reports_dir.glob('latest_*.json'), key=lambda p: p.stat().st_mtime, reverse=True):
                try:
                    data = json.loads(f.read_text(encoding='utf-8'))
                    domain = data.get('domain', f.stem.replace('latest_', '').replace('_fr', ''))
                    lang = data.get('lang', 'fr' if '_fr' in f.stem else 'en')
                    generated = data.get('generated_at', '')
                    scope_map = {'global': 'Global', 'geopolitical': 'Geopolitique', 'economic': 'Economie',
                                 'satellite': 'Satellite', 'security': 'Securite', 'social': 'Social'}
                    results.append({
                        'id': f.stem,
                        'title': f"Rapport {scope_map.get(domain, domain)} [{lang.upper()}]",
                        'scope': scope_map.get(domain, domain),
                        'topic': 'general',
                        'date': generated[:16].replace('T', ' ') if generated else '',
                        'generated': generated,
                        'size': f"{len(data.get('html', '')) // 1024}KB",
                        'status': 'done',
                        'domain': domain,
                        'lang': lang,
                    })
                except Exception:
                    continue
            return results[:10]
        except Exception as e:
            logger.warning("[INVESTO] Fallback reports Beat: %s", e)
            return []

    # ------------------------------------------------------------------ sector sentiment
    def get_sector_sentiment(self, force=False):
        """Sentiment RSS par secteur sur 7j avec trend et volume.
        Retourne pour chaque secteur : avg sentiment, count, trend vs 7j precedents, top keywords."""
        cache = None if force else self._redis_read('investo:sector_sentiment')
        if cache:
            return cache

        db = getattr(self.ctx, 'db_manager', None)
        if not db:
            return self._sector_sentiment_fallback()

        results = []
        for sector in SECTORS:
            sid = sector['id']
            keywords = self.SECTOR_KEYWORDS.get(sid, [])
            if not keywords:
                continue
            try:
                # Sentiment 7 derniers jours
                current = self._sector_sentiment_period(db, keywords, days=7)
                # Sentiment 7 jours precedents (pour trend)
                previous = self._sector_sentiment_period(db, keywords, days=7, offset=7)

                trend = 0
                if previous['avg'] is not None and current['avg'] is not None:
                    trend = round(current['avg'] - previous['avg'], 3)

                # Top keywords dans les titres recents
                top_kw = self._sector_top_keywords(db, keywords, days=7)

                results.append({
                    'id': sid,
                    'label': sector['label'],
                    'color': sector['color'],
                    'sentiment': round(current['avg'], 3) if current['avg'] is not None else 0,
                    'count': current['count'],
                    'trend': trend,
                    'trend_label': 'up' if trend > 0.02 else ('down' if trend < -0.02 else 'stable'),
                    'prev_count': previous['count'],
                    'top_keywords': top_kw,
                })
            except Exception as e:
                logger.warning("[INVESTO] Sector sentiment %s: %s", sid, e)
                results.append({
                    'id': sid, 'label': sector['label'], 'color': sector['color'],
                    'sentiment': 0, 'count': 0, 'trend': 0, 'trend_label': 'stable',
                    'prev_count': 0, 'top_keywords': [],
                })

        self._redis_write('investo:sector_sentiment', results, ttl=9000)  # 2.5h > Beat 2h
        return results

    def _sector_sentiment_period(self, db, keywords, days=7, offset=0):
        """Sentiment moyen RSS pour un jeu de mots-cles sur une periode."""
        end_date = datetime.utcnow() - timedelta(days=offset)
        start_date = end_date - timedelta(days=days)
        query = """
            SELECT AVG(sentiment_score) as avg_sent,
                   COUNT(*) as cnt
            FROM articles
            WHERE {kw}
              AND pub_date > %s AND pub_date <= %s
              AND sentiment_score IS NOT NULL
        """
        try:
            rows = self._kw_query(db, query, keywords,
                                  (start_date.isoformat(), end_date.isoformat()))
            if rows and rows[0]:
                row = rows[0]
                avg = row[0] if isinstance(row, (list, tuple)) else row.get('avg_sent')
                cnt = row[1] if isinstance(row, (list, tuple)) else row.get('cnt', 0)
                if avg is not None and cnt and int(cnt) > 0:
                    return {'avg': float(avg), 'count': int(cnt)}
        except Exception as e:
            logger.debug("[INVESTO] Sentiment period query: %s", e)
        return {'avg': None, 'count': 0}

    def _sector_top_keywords(self, db, keywords, days=7):
        """Identifie les mots-cles les plus frequents dans les titres recents du secteur."""
        since = (datetime.utcnow() - timedelta(days=days)).isoformat()
        query = """
            SELECT title FROM articles
            WHERE {kw}
              AND pub_date > %s
            ORDER BY pub_date DESC LIMIT 200
        """
        try:
            rows = self._kw_query(db, query, keywords, (since,))
            if not rows:
                return []

            # Comptage des mots-cles (mots entiers) dans les titres
            patterns = [(kw, press.py_word_pattern(kw)) for kw in keywords]
            kw_counts = {}
            for row in rows:
                title = self._row_val(row, 0, 'title') or ''
                for kw, pat in patterns:
                    if pat.search(title):
                        kw_counts[kw] = kw_counts.get(kw, 0) + 1

            # Top 5 tries par frequence
            sorted_kw = sorted(kw_counts.items(), key=lambda x: x[1], reverse=True)
            return [{'keyword': k, 'count': v} for k, v in sorted_kw[:5]]
        except Exception as e:
            logger.debug("[INVESTO] Top keywords: %s", e)
            return []

    def _sector_sentiment_fallback(self):
        """Fallback statique si pas de DB."""
        return [{'id': s['id'], 'label': s['label'], 'color': s['color'],
                 'sentiment': 0, 'count': 0, 'trend': 0, 'trend_label': 'stable',
                 'prev_count': 0, 'top_keywords': []}
                for s in SECTORS]

    # ------------------------------------------------------------------ emerging signals
    EMERGING_PATTERNS = {
        'supply_disruption': {
            'label': 'Ruptures & tensions',
            'keywords': ['shortage', 'shortages', 'pénurie', 'penurie', 'embargo', 'disruption',
                         'disruptions', 'supply chain', 'rupture', 'blockade', 'grève', 'greve',
                         'suspends', 'suspended'],
        },
        'regulation': {
            'label': 'Régulation & sanctions',
            'keywords': ['sanction', 'sanctions', 'tariff', 'tariffs', 'ban', 'bans', 'restriction',
                         'restrictions', 'regulation', 'interdiction', 'customs', 'quota',
                         'quotas', 'export control', 'export controls'],
        },
        'price_signal': {
            'label': 'Signaux de prix',
            'keywords': ['record high', 'record low', 'surge', 'surges', 'crash', 'rally', 'rallies',
                         'plunge', 'plunges', 'soar', 'soars', 'collapse', 'all-time high',
                         'flambée', 'envolée', 'effondrement'],
        },
        'deal': {
            'label': 'Accords & investissements',
            'keywords': ['deal', 'deals', 'agreement', 'investment', 'investments', 'invests',
                         'contract', 'contracts', 'accord', 'partnership', 'joint venture',
                         'acquisition', 'merger'],
        },
        'conflicts': {
            'label': 'Conflits & sécurité',
            'keywords': ['attack', 'attacks', 'conflict', 'war', 'military', 'strike', 'strikes',
                         'attaque', 'conflit', 'guerre', 'troops', 'offensive'],
        },
        'transition': {
            'label': 'Transition énergétique',
            'keywords': ['renewable', 'renewables', 'solar', 'wind power', 'wind farm', 'battery',
                         'batteries', 'electric vehicle', 'electric vehicles', 'hydrogen', 'tesla',
                         'byd', 'green energy', 'carbon'],
        },
    }

    # ── Mapping yFinance → Investo pour tickers hors-registre ────────────
    _YF_SECTOR_MAP = {
        'energy': 'energy',
        'basic materials': 'metals',
        'industrials': 'industrial',
        # Technology : logiciel / services / materiel grand public → tech ; les
        # semi-conducteurs sont reconnus par l'industrie (table ci-dessous)
        'technology': 'tech',
        'healthcare': 'health',
        'consumer defensive': 'consumer',
        'consumer cyclical': 'consumer',
        'financial services': 'finance',
        'real estate': 'real_estate',
        'utilities': 'energy',
        'communication services': 'telecom',
    }
    _YF_INDUSTRY_SECTOR_MAP = {
        # Avant 'electronic' (substring) : jeux video → telecom & media, electronique
        # grand public (Apple, Sony) → tech
        'electronic gaming': 'telecom', 'consumer electronics': 'tech',
        'software': 'tech', 'information technology': 'tech', 'computer hardware': 'tech',
        'communication equipment': 'tech',
        'semiconductor': 'semi', 'chip': 'semi', 'electronic': 'semi',
        'aerospace': 'defense', 'defense': 'defense', 'military': 'defense',
        'pharmaceutical': 'health', 'biotech': 'health', 'medical': 'health',
        'mining': 'metals', 'steel': 'metals', 'alumin': 'metals', 'copper': 'metals',
        'gold': 'metals', 'silver': 'metals', 'platinum': 'metals',
        'rare earth': 'rare', 'lithium': 'rare', 'cobalt': 'rare',
        'oil': 'energy', 'gas': 'energy', 'solar': 'energy', 'nuclear': 'energy',
        'farm': 'agri', 'agricultural': 'agri', 'grain': 'agri', 'food': 'agri',
        # Secteurs non-matieres (substring) — dynamique, aucun ticker hardcode
        'bank': 'finance', 'insurance': 'finance', 'asset management': 'finance',
        'capital market': 'finance', 'credit': 'finance', 'mortgage': 'finance',
        'financial': 'finance', 'investment': 'finance', 'exchange': 'finance',
        'reit': 'real_estate', 'real estate': 'real_estate',
        'telecom': 'telecom', 'internet content': 'telecom', 'entertainment': 'telecom',
        'broadcast': 'telecom', 'media': 'telecom', 'advertis': 'telecom',
        'publish': 'telecom',
        'auto': 'consumer', 'restaurant': 'consumer', 'retail': 'consumer',
        'apparel': 'consumer', 'leisure': 'consumer', 'travel': 'consumer',
        'lodging': 'consumer', 'hotel': 'consumer', 'casino': 'consumer',
        'gambling': 'consumer', 'furnish': 'consumer', 'textile': 'consumer',
        'footwear': 'consumer', 'home improvement': 'consumer',
        'machinery': 'industrial', 'railroad': 'industrial', 'airline': 'industrial',
        'airport': 'industrial', 'shipping': 'industrial', 'freight': 'industrial',
        'logistics': 'industrial', 'construction': 'industrial',
        'engineering': 'industrial', 'waste': 'industrial',
        'conglomerate': 'industrial', 'staffing': 'industrial',
        'rental': 'industrial', 'industrial distribution': 'industrial',
    }
    # Table unique partagee avec le classifieur de tickers
    _COUNTRY_NAME_TO_CODE = COUNTRY_NAME_TO_ISO

    @staticmethod
    def _map_yf_sector(yf_sector, yf_industry=''):
        """Mappe un secteur yFinance vers un secteur Investo."""
        # Essayer d'abord par industrie (plus precis)
        yf_industry = yf_industry.lower()
        for keyword, inv_sector in InvestoMeterService._YF_INDUSTRY_SECTOR_MAP.items():
            if keyword in yf_industry:
                return inv_sector
        # Fallback par secteur
        return InvestoMeterService._YF_SECTOR_MAP.get(yf_sector.lower(), 'unknown')

    @staticmethod
    def _map_yf_cls(quote_type):
        """Mappe le quoteType yFinance vers une classe d'actif Investo."""
        qt = (quote_type or '').upper()
        if qt == 'EQUITY':
            return 'stock'
        elif qt == 'ETF':
            return 'etf'
        elif qt in ('FUTURE', 'COMMODITY'):
            return 'commodity'
        elif qt == 'CRYPTOCURRENCY':
            return 'crypto'
        elif qt in ('CURRENCY', 'FX'):
            return 'forex'
        elif qt in ('INDEX', 'MUTUALFUND'):
            return 'index'
        return 'unknown'

    @staticmethod
    def _map_yf_country(country_name):
        """Mappe un nom de pays yFinance vers un code ISO 2 lettres."""
        if not country_name:
            return None
        return InvestoMeterService._COUNTRY_NAME_TO_CODE.get(country_name.lower())

    # Mots-cles cures par actif (matieres premieres, ETF, crypto) : completent le
    # nom de l'actif. Compares en mots entiers ("chip" ne trouve plus "leadership").
    ASSET_SEARCH_KEYWORDS = {
        'BZ=F':    ['brent', 'crude oil', 'petrole brut', 'oil price'],
        'CL=F':    ['wti', 'crude oil', 'petrole brut', 'oil price'],
        'NG=F':    ['natural gas', 'gaz naturel', 'lng'],
        'URA':     ['uranium', 'nuclear energy', 'nucleaire'],
        'HG=F':    ['copper', 'cuivre'],
        'AA':      ['alcoa', 'aluminium', 'aluminum'],
        'REMX':    ['rare earth', 'rare earths', 'terres rares'],
        'SOXX':    ['semiconductor', 'semiconductors', 'semi-conducteurs', 'chipmaker', 'chipmakers'],
        'ITA':     ['defense stocks', 'defence stocks', 'aerospace'],
        'ZW=F':    ['wheat', 'blé'],
        'ZC=F':    ['corn', 'maïs', 'maize'],
        'GC=F':    ['gold price', 'gold prices', "cours de l'or", 'bullion'],
        'SI=F':    ['silver price', 'silver prices', "cours de l'argent"],
        'LMT':     ['lockheed', 'lockheed martin'],
        'BTC-USD': ['bitcoin'],
        'ETH-USD': ['ethereum', 'ether'],
        'XLV':     ['health care stocks', 'healthcare stocks', 'pharma stocks'],
        'PFE':     ['pfizer'],
        'JNJ':     ['johnson & johnson', 'j&j'],
    }

    def get_asset_press(self, ticker, name=None):
        """Articles de presse d'un actif + barre de sentiment sur ces MEMES articles.

        Moteur unique (press.py) : fiche actif, route profil, barre emotionnelle.
        Cache 30 min (nouveaux articles du parsing visibles rapidement), 5 min
        tant que l'identite du ticker (nom, secteur) n'est pas encore connue.
        """
        tk = (ticker or '').upper().strip()
        empty = {'articles': [], 'terms': [], 'count_30d': 0, 'count_total': 0,
                 'sentiment': None}
        if not tk:
            return empty
        cache_key = f'investo:press:{tk}'
        cached = self._redis_read(cache_key)
        if isinstance(cached, dict):
            return cached

        if not name or name.upper() == tk:
            name = self._ticker_display_name(tk)
        terms = press.build_terms(tk, name, self.ASSET_SEARCH_KEYWORDS.get(tk))
        db = getattr(self.ctx, 'db_manager', None)
        if not terms or not db:
            result = dict(empty, terms=[t['text'] for t in terms])
            self._redis_write(cache_key, result, ttl=300)
            return result

        now = datetime.utcnow()
        articles = press.search_articles(db, terms, now=now)
        social = press.search_social(db, terms, now=now)
        cutoff = (now - timedelta(days=press.SENTIMENT_DAYS)).isoformat()
        result = {
            'articles': [{k: v for k, v in a.items() if k not in ('relevance', 'id')}
                         for a in articles[:press.MAX_ARTICLES]],
            'terms': [t['text'] for t in terms],
            'count_30d': sum(1 for a in articles if (a.get('pub_date') or '') >= cutoff),
            'count_total': len(articles),
            'sentiment': press.sentiment_breakdown(articles, social, now=now),
            'computed_at': now.isoformat() + 'Z',
        }
        sector = self._resolve_ticker_sector(tk)
        ttl = 300 if self._identity_incomplete(tk, sector) else 1800
        self._redis_write(cache_key, result, ttl=ttl)
        return result

    def get_emerging_signals(self, force=False):
        """Scan du corpus d'articles (7 jours) pour des patterns d'investissement.
        Retourne les matches groupes par pattern avec contexte article."""
        cache = None if force else self._redis_read('investo:emerging_signals')
        if cache:
            return cache

        db = getattr(self.ctx, 'db_manager', None)
        if not db:
            return []

        since = (datetime.utcnow() - timedelta(days=7)).isoformat()
        results = []

        for pattern_id, pattern_cfg in self.EMERGING_PATTERNS.items():
            keywords = pattern_cfg['keywords']
            # Requete : articles des 7 jours contenant un des mots-cles (mots entiers)
            query = """
                SELECT title, feed_url, pub_date, sentiment_score, link
                FROM articles
                WHERE {kw}
                  AND pub_date > %s
                ORDER BY pub_date DESC
                LIMIT 10
            """
            try:
                rows = self._kw_query(db, query, keywords, (since,))
                if not rows:
                    continue

                for row in rows:
                    if isinstance(row, (list, tuple)):
                        title, feed_url, pub_date, sentiment, link = row[0], row[1], row[2], row[3], row[4]
                        source = feed_url
                    else:
                        title = row.get('title', '')
                        source = row.get('feed_url', '')
                        pub_date = row.get('pub_date', '')
                        sentiment = row.get('sentiment_score')
                        link = row.get('link', '')

                    # Identifier le mot-cle qui a matche
                    matched_kw = next((kw for kw in keywords if press.word_match(title, kw)), '')

                    # Identifier le secteur concerne
                    sector = self._detect_sector_from_title(title or '')

                    # Extraire un nom de source lisible depuis feed_url
                    source_label = source or ''
                    if source_label and '/' in source_label:
                        try:
                            source_label = urlparse(source_label).netloc.replace('www.', '')
                        except Exception:
                            pass

                    results.append({
                        'pattern': pattern_id,
                        'pattern_label': pattern_cfg['label'],
                        'keyword': matched_kw,
                        'title': title or '',
                        'source': source_label,
                        'date': str(pub_date) if pub_date else '',
                        'sentiment': round(float(sentiment), 2) if sentiment is not None else 0,
                        'sector': sector,
                        'url': link or '',
                    })
            except Exception as e:
                logger.warning("[INVESTO] Emerging signal %s: %s", pattern_id, e)

        # Trier par date desc, limiter a 30
        results.sort(key=lambda x: x.get('date', ''), reverse=True)
        results = results[:30]

        self._redis_write('investo:emerging_signals', results, ttl=9000)  # 2.5h > Beat 2h
        return results

    def _detect_sector_from_title(self, title):
        """Detecte le secteur le plus probable a partir du titre (mots entiers)."""
        best = ''
        best_count = 0
        for sid, keywords in self.SECTOR_KEYWORDS.items():
            count = sum(1 for kw in keywords if press.word_match(title, kw))
            if count > best_count:
                best_count = count
                best = sid
        return best

    # ------------------------------------------------------------------ alerts center
    def get_alerts_full(self, severity=None, country=None, sector=None,
                        sort_by='severity', limit=50):
        """Centre d'alertes complet avec filtres et tri."""
        # Lecture du cache SEULEMENT (calculé toutes les heures par la tâche Celery investo-precompute-board). Avant : un cache
        # vide faisait recalculer toutes les alertes dans la requête, sur une route publique sans limite de débit, alors que
        # la route voisine /api/alerts est « cache-only ».
        all_alerts = self._redis_read('investo:alerts') or []

        # Enrichir avec données pays
        cached_countries = self._redis_read('investo:countries') or []
        country_map = {c['code']: c for c in cached_countries}

        enriched = []
        for a in all_alerts:
            cc = a.get('country', '')
            country_info = country_map.get(cc, {})
            enriched.append({
                **a,
                'country_label': country_info.get('label', cc),
                'country_risk': country_info.get('risk', 0),
                'sector_label': next(
                    (s['label'] for s in SECTORS if s['id'] == a.get('sector')),
                    a.get('sector', '')),
            })

        # Filtres
        if severity:
            enriched = [a for a in enriched if a.get('severity') == severity]
        if country:
            enriched = [a for a in enriched if a.get('country') == country]
        if sector:
            enriched = [a for a in enriched if a.get('sector') == sector]

        # Tri
        sev_order = {'critical': 0, 'high': 1, 'moderate': 2, 'low': 3}
        if sort_by == 'severity':
            enriched.sort(key=lambda x: sev_order.get(x.get('severity', 'low'), 4))
        elif sort_by == 'country':
            enriched.sort(key=lambda x: x.get('country_label', ''))
        elif sort_by == 'sector':
            enriched.sort(key=lambda x: x.get('sector', ''))

        # Stats
        stats = {
            'total': len(all_alerts),
            'filtered': len(enriched),
            'by_severity': {},
            'by_country': {},
            'by_sector': {},
        }
        for a in all_alerts:
            sev = a.get('severity', 'low')
            stats['by_severity'][sev] = stats['by_severity'].get(sev, 0) + 1
            cc = a.get('country', 'N/A')
            stats['by_country'][cc] = stats['by_country'].get(cc, 0) + 1
            sec = a.get('sector', 'N/A')
            stats['by_sector'][sec] = stats['by_sector'].get(sec, 0) + 1

        meta = self._redis_read('investo:alerts:meta') or {}
        return {
            'alerts': enriched[:limit],
            'stats': stats,
            'warming': not all_alerts,                       # cache vide : calcul pas encore passé (≠ « aucune alerte »)
            'computed_at': meta.get('computed_at'),
        }
