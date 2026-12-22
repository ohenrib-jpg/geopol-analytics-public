from flask import Blueprint, jsonify
import logging
from .api_monitor import get_monitor
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def create_api_monitoring_blueprint(api_monitor):
    """
    Crée le blueprint Flask pour le monitoring des APIs

    Args:
        api_monitor: Instance d'APIMonitor

    Returns:
        Blueprint Flask configuré
    """
    bp = Blueprint('api_monitoring', __name__, url_prefix='/api/monitoring')

    @bp.route('/dashboard', methods=['GET'])
    def get_dashboard():
        """Dashboard de monitoring - URL: /api/monitoring/dashboard"""
        try:
            monitor = get_monitor()
            dashboard_data = monitor.get_dashboard_data()
            return jsonify(dashboard_data), 200
        except Exception as e:
            logger.error(f"Erreur dashboard: {e}")
            return jsonify({'error': str(e)}), 500

    @bp.route('/health/<api_name>', methods=['GET'])
    def get_api_health(api_name):
        """Santé d'une API spécifique"""
        try:
            monitor = get_monitor()
            health = monitor.get_health_status(api_name)
            return jsonify(health), 200
        except Exception as e:
            logger.error(f"Erreur santé {api_name}: {e}")
            return jsonify({'error': str(e)}), 500

    @bp.route('/health', methods=['GET'])
    def get_all_health():
        """Santé de toutes les APIs"""
        try:
            monitor = get_monitor()
            health = monitor.get_health_status()
            return jsonify(health), 200
        except Exception as e:
            logger.error(f"Erreur santé: {e}")
            return jsonify({'error': str(e)}), 500

    @bp.route('/reset', methods=['POST'])
    @superadmin_required
    def reset_stats():
        """Réinitialise les stats"""
        try:
            monitor = get_monitor()
            monitor.reset_stats()
            return jsonify({'success': True, 'message': 'Stats réinitialisées'}), 200
        except Exception as e:
            logger.error(f"Erreur reset: {e}")
            return jsonify({'error': str(e)}), 500

    @bp.route('/sources')
    def get_sources():
        """
        État agrégé de toutes les sources OSINT connues (P6 — source health grid).

        Agrège :
        - APIMonitor stats (world_bank, eurostat, yfinance)
        - QuotaBudgetTracker (gdelt, acled, opensanctions, nasa_firms, celestrak, who, safecast)
        - Catalogue statique pour les sources sans monitoring actif
        """
        from datetime import datetime

        # ── APIMonitor stats ──────────────────────────────────────────────
        try:
            monitor = get_monitor()
            api_health = monitor.get_health_status()
        except Exception:
            api_health = {}

        # ── QuotaBudgetTracker stats ──────────────────────────────────────
        try:
            from Flask.lib.quota_tracker import quota_tracker
            quota_all = quota_tracker.get_all_status()
        except Exception:
            quota_all = {}

        # ── Catalogue (id, display, category, api_mon_key, quota_key) ────
        CATALOG = [
            ('gdelt',         'GDELT',         'geo',      None,          'gdelt'),
            ('acled',         'ACLED',         'geo',      None,          'acled'),
            ('opensky',       'OpenSky',        'geo',      None,          None),
            ('usgs',          'USGS',           'geo',      None,          None),
            ('openmeteo',     'OpenMeteo',      'geo',      None,          None),
            ('opensanctions', 'OpenSanctions',  'security', None,          'opensanctions'),
            ('ofac',          'OFAC',           'security', None,          None),
            ('who',           'WHO',            'security', None,          'who'),
            ('safecast',      'Safecast',       'security', None,          'safecast'),
            ('yfinance',      'yFinance',       'economic', 'yfinance',    None),
            ('eurostat',      'Eurostat',       'economic', 'eurostat',    None),
            ('world_bank',    'World Bank',     'economic', 'world_bank',  None),
            ('fred',          'FRED',           'economic', None,          None),
            ('comtrade',      'COMTRADE',       'economic', None,          None),
            ('nasa_firms',    'NASA FIRMS',     'satellite', None,         'nasa_firms'),
            ('celestrak',     'CelesTrak',      'satellite', None,         'celestrak'),
            ('gibs',          'NASA GIBS',      'satellite', None,         None),
            ('copernicus',    'Copernicus',     'satellite', None,         None),
            ('adsb',          'ADS-B Exch.',    'social',   None,          'adsb_exchange'),
            ('rss',           'RSS Feeds',      'social',   None,          None),
            ('osome',         'OSoME',          'social',   None,          None),
            ('rag',           'RAG / FAISS',    'internal', None,          None),
            ('omega',         'Omega Engine',   'internal', None,          None),
        ]

        CAT_ORDER    = ['geo', 'security', 'economic', 'satellite', 'social', 'internal']
        STATUS_ORDER = {'err': 0, 'warn': 1, 'ok': 2, 'unknown': 3}
        sources = []
        summary = {'ok': 0, 'warn': 0, 'err': 0, 'unknown': 0}

        for src_id, name, category, mon_key, quot_key in CATALOG:
            score     = None
            quota_pct = None
            details   = []

            # APIMonitor
            if mon_key and mon_key in api_health:
                h = api_health[mon_key]
                score = h.get('health_score', 100)
                total = h.get('total_requests', 0)
                if total:
                    details.append(f"{int(h.get('success_rate', 100))}% succès ({total} req)")

            # QuotaBudget
            if quot_key and quot_key in quota_all:
                qs        = quota_all[quot_key]
                max_ratio = 0.0
                for wtype, wdata in qs.get('windows', {}).items():
                    limit = wdata.get('limit')
                    if limit:
                        used      = wdata.get('used', 0)
                        max_ratio = max(max_ratio, used / limit)
                        details.append(f"{used}/{limit} {wtype[0].upper()}")
                quota_pct = int(max_ratio * 100)
                if not qs.get('can_request', True):
                    score = 0  # budget épuisé → erreur

            # Statut final
            if score is None and quota_pct is None:
                status = 'unknown'
            else:
                s = score     if score     is not None else 100
                q = quota_pct if quota_pct is not None else 0
                if   s < 50 or q >= 95:
                    status = 'err'
                elif s < 80 or q >= 70:
                    status = 'warn'
                else:
                    status = 'ok'

            summary[status] += 1
            sources.append({
                'id':        src_id,
                'name':      name,
                'category':  category,
                'status':    status,
                'score':     score,
                'quota_pct': quota_pct,
                'detail':    ' · '.join(details) if details else None,
            })

        # Tri : catégorie prédéfinie, puis erreurs en premier dans chaque catégorie
        sources.sort(key=lambda s: (
            CAT_ORDER.index(s['category']) if s['category'] in CAT_ORDER else 99,
            STATUS_ORDER.get(s['status'], 3),
        ))

        return jsonify({
            'sources':   sources,
            'summary':   summary,
            'timestamp': datetime.utcnow().isoformat() + 'Z',
        })

    return bp
