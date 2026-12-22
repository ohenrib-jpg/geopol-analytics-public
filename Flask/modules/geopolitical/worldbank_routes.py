"""
Routes World Bank pour la carte géopolitique
Endpoint /api/geopol/country/<code> — snapshot pays avec indicateurs
"""

import logging
from flask import Blueprint, jsonify
from datetime import datetime

logger = logging.getLogger(__name__)

# Mapping indicateur World Bank → clé snapshot
INDICATOR_MAP = {
    'NY.GDP.MKTP.CD': 'gdp',
    'NY.GDP.PCAP.CD': 'gdp_per_capita',
    'NY.GDP.MKTP.KD.ZG': 'gdp_growth',
    'SP.POP.TOTL': 'population',
    'SP.URB.TOTL.IN.ZS': 'urban_population',
    'SP.DYN.LE00.IN': 'life_expectancy',
    'SL.UEM.TOTL.ZS': 'unemployment',
    'MS.MIL.XPND.GD.ZS': 'military_spending_pct',
    'EN.ATM.PM25.MC.M3': 'pm25',
}

SNAPSHOT_INDICATORS = list(INDICATOR_MAP.keys())


def _format_number(value, indicator_key):
    """Formate un nombre pour affichage"""
    if value is None:
        return 'N/A'
    try:
        v = float(value)
        if indicator_key == 'gdp':
            if v >= 1e12:
                return f"${v/1e12:.2f}T"
            elif v >= 1e9:
                return f"${v/1e9:.1f}B"
            elif v >= 1e6:
                return f"${v/1e6:.0f}M"
            return f"${v:,.0f}"
        elif indicator_key == 'population':
            if v >= 1e9:
                return f"{v/1e9:.2f} Mrd"
            elif v >= 1e6:
                return f"{v/1e6:.1f} M"
            return f"{v:,.0f}"
        elif indicator_key == 'gdp_per_capita':
            return f"${v:,.0f}"
        return f"{v:,.1f}"
    except (ValueError, TypeError):
        return 'N/A'


def _score_military(pct):
    """Score d'intensité militaire"""
    if pct is None:
        return None
    if pct >= 4.0:
        return 'CRITICAL'
    elif pct >= 2.5:
        return 'HIGH'
    elif pct >= 1.5:
        return 'MODERATE'
    return 'LOW'


def _score_environment(pm25):
    """Score de risque environnemental"""
    if pm25 is None:
        return None
    if pm25 >= 50:
        return 'CRITICAL'
    elif pm25 >= 25:
        return 'HIGH'
    elif pm25 >= 15:
        return 'MODERATE'
    return 'LOW'


def create_worldbank_country_routes(wb_connector=None) -> Blueprint:
    """Crée le blueprint pour les données pays World Bank"""

    bp = Blueprint('geopol_country', __name__, url_prefix='/api/geopol')

    @bp.route('/country/<country_code>')
    def get_country_snapshot(country_code):
        """
        Snapshot pays avec indicateurs World Bank
        Appelé par geopol_map.js au clic sur un pays
        """
        country_code = country_code.upper().strip()

        if len(country_code) < 2 or len(country_code) > 3:
            return jsonify({'success': False, 'error': 'Code pays invalide'}), 400

        connector = wb_connector
        if not connector:
            try:
                from .connectors.world_bank import WorldBankConnector
                connector = WorldBankConnector()
            except Exception as e:
                logger.error(f"[WorldBank] Impossible d'initialiser le connecteur: {e}")
                return jsonify({'success': False, 'error': 'Connecteur World Bank indisponible'}), 503

        try:
            raw_data = connector.fetch_indicators(country_code, SNAPSHOT_INDICATORS)

            # Extraire la valeur la plus récente pour chaque indicateur
            latest = {}
            data_year = None

            for entry in raw_data:
                indicator_id = entry.get('indicator', {}).get('id', '')
                value = entry.get('value')
                year = entry.get('date', '')

                if value is None:
                    continue

                key = INDICATOR_MAP.get(indicator_id)
                if not key:
                    continue

                # Garder la valeur la plus récente
                if key not in latest or (year and year > latest[key].get('year', '')):
                    latest[key] = {'value': value, 'year': year}

            # Construire le snapshot
            snapshot = {
                'country_code': country_code,
                'country_name': '',
                'data_year': None,
            }

            # Extraire le nom du pays depuis les données
            for entry in raw_data:
                country_info = entry.get('country', {})
                if country_info.get('value'):
                    snapshot['country_name'] = country_info['value']
                    break

            # Remplir les valeurs
            for key in INDICATOR_MAP.values():
                if key in latest:
                    snapshot[key] = latest[key]['value']
                    if latest[key]['year'] and (data_year is None or latest[key]['year'] > data_year):
                        data_year = latest[key]['year']
                else:
                    snapshot[key] = None

            snapshot['data_year'] = data_year

            # Scores dérivés
            snapshot['scores'] = {
                'military_intensity': _score_military(snapshot.get('military_spending_pct')),
                'environmental_risk': _score_environment(snapshot.get('pm25')),
            }

            # Valeurs formatées
            snapshot['formatted'] = {
                'gdp': _format_number(snapshot.get('gdp'), 'gdp'),
                'population': _format_number(snapshot.get('population'), 'population'),
                'gdp_per_capita': _format_number(snapshot.get('gdp_per_capita'), 'gdp_per_capita'),
            }

            return jsonify({
                'success': True,
                'snapshot': snapshot,
                'source': 'world_bank',
                'timestamp': datetime.utcnow().isoformat(),
            })

        except Exception as e:
            logger.error(f"[WorldBank] Erreur snapshot {country_code}: {e}")
            return jsonify({
                'success': False,
                'error': f'Erreur récupération données: {str(e)}'
            }), 500

    @bp.route('/status')
    def geopol_status():
        """Statut du module géopolitique"""
        connector = wb_connector
        healthy = False
        if connector:
            try:
                healthy = connector.test_connection()
            except Exception:
                pass

        return jsonify({
            'success': True,
            'world_bank': {'available': healthy},
            'timestamp': datetime.utcnow().isoformat(),
        })

    return bp
