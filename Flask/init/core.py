"""
Flask/init/core.py
Initialisation du noyau de l'application GEOPOL

Ce module contient la fonction init_core() qui :
1. Charge les variables d'environnement (.env)
2. Crée l'application Flask
3. Configure les dossiers (templates, static, data)
4. Charge la configuration
5. Crée et retourne AppContext

Architecture basée sur la méthodologie mini.txt
"""

import os
import sys
import logging
import secrets
from pathlib import Path
from typing import Dict, Any
from flask import Flask, abort, jsonify, send_from_directory
from werkzeug.security import safe_join
from dotenv import load_dotenv
from datetime import datetime # Import datetime

from Flask.context import AppContext
from Flask.cache_manager import CacheManager # Import CacheManager

logger = logging.getLogger(__name__)


def load_environment() -> Path:
    """
    Loads environment variables from .env

    Returns:
        Path: Path to the loaded .env file
    """
    # Determine the path of the .env file at the project root
    current_dir = Path(__file__).parent.parent  # Flask/
    project_root = current_dir.parent  # GEOPOL/
    env_path = project_root / '.env'

    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=True)
        logger.info(f"[ENV] .env file loaded from: {env_path}")
    else:
        logger.warning(f"[WARN] .env file not found: {env_path}")
        # Fallback: load from current directory
        load_dotenv()
        logger.info("[ENV] Loading .env from current directory (fallback)")

    return env_path


def log_api_keys():
    """Displays the status of API keys loaded from .env"""
    api_keys_to_check = [
        ('ALPHA_VANTAGE_API_KEY', 'Alpha Vantage'),
        ('FRED_API_KEY', 'FRED'),
        ('COMTRADE_API_KEY', 'UN Comtrade'),
        ('COMTRADE_SECONDARY_KEY', 'UN Comtrade (secondary)'),
        ('GOOGLE_CUSTOM_SEARCH_API_KEY', 'Google Custom Search'),
        ('EUROPEANA_API_KEY', 'Europeana'),
        ('YOUTUBE_API_KEY', 'YouTube Data API'),
        ('COPERNICUS_CLIENT_ID', 'Copernicus Dataspace'),
        ('PLANET_API_KEY', 'Planet'),
        ('ACLED_EMAIL', 'ACLED'),
        ('ACLED_PASSWORD', 'ACLED'),
        ('ANTHROPIC_API_KEY', 'Anthropic Claude'),
        ('DEEPSEEK_API_KEY', 'DeepSeek'),
    ]

    logger.info("[ENV] Checking API keys loaded from .env:")
    for env_var, service in api_keys_to_check:
        value = os.getenv(env_var)
        if value:
            masked = value[:8] + '...' + value[-4:] if len(value) > 12 else '***'
            logger.info(f"  [OK] {service}: {masked}")
        else:
            logger.warning(f"  [MISSING] {service}: variable {env_var} not defined")


def setup_directories() -> Dict[str, Path]:
    """
    Configures and creates necessary folders

    Returns:
        Dict[str, Path]: Dictionary of paths {flask_dir, base_dir, template_dir, static_dir, data_dir}
    """
    flask_dir = Path(__file__).parent.parent
    base_dir = flask_dir.parent
    template_dir = base_dir / 'templates'
    static_dir = base_dir / 'static'
    data_dir = static_dir / 'data'
    cache_dir = base_dir / 'cache' # Define cache directory

    # Create folders if they don't exist
    dirs_to_create = [
        (template_dir, 'templates'),
        (static_dir, 'static'),
        (data_dir, 'data'),
        (cache_dir, 'cache') # Add cache directory to be created
    ]

    for dir_path, dir_name in dirs_to_create:
        if not dir_path.exists():
            logger.info(f"[WARN] Creating folder {dir_name}: {dir_path}")
            dir_path.mkdir(parents=True, exist_ok=True)

    logger.info(f"\n[FOLDERS] Configuring folders:")
    logger.info(f"   Base dir: {base_dir}")
    logger.info(f"   Flask dir: {flask_dir}")
    logger.info(f"   Static dir: {static_dir}")
    logger.info(f"   Template dir: {template_dir}")
    logger.info(f"   Data dir: {data_dir}")
    logger.info(f"   Cache dir: {cache_dir}") # Log cache directory

    return {
        'flask_dir': flask_dir,
        'base_dir': base_dir,
        'template_dir': template_dir,
        'static_dir': static_dir,
        'data_dir': data_dir,
        'cache_dir': cache_dir # Add cache_dir to the returned dictionary
    }


def create_flask_app(dirs: Dict[str, Path]) -> Flask:
    """
    Creates and configures the Flask application

    Args:
        dirs: Dictionary of paths (from setup_directories())

    Returns:
        Flask: Configured Flask application
    """
    app = Flask(
        __name__,
        template_folder=str(dirs['template_dir']),
        static_folder=str(dirs['static_dir']),
        static_url_path='/static'
    )

    # Forcer le rechargement automatique des templates même si app.debug n'est
    # pas encore True à ce stade (il sera activé par app.run(debug=True) plus tard)
    app.config['TEMPLATES_AUTO_RELOAD'] = True

    # Configure SECRET_KEY for Flask sessions
    secret_key = os.getenv('FLASK_SECRET_KEY')
    if secret_key:
        app.config['SECRET_KEY'] = secret_key
    else:
        # Generate a temporary key in development
        app.config['SECRET_KEY'] = secrets.token_hex(32)
        logger.warning("[WARN] SECRET_KEY automatically generated - define FLASK_SECRET_KEY in production")

    # Push notifications — Telegram / Discord
    app.config['TELEGRAM_BOT_TOKEN']  = os.getenv('TELEGRAM_BOT_TOKEN')
    app.config['TELEGRAM_CHAT_ID']    = os.getenv('TELEGRAM_CHAT_ID')
    app.config['DISCORD_WEBHOOK_URL'] = os.getenv('DISCORD_WEBHOOK_URL')

    # Database configuration
    # Import config.py to retrieve DB_PATH
    try:
        # Add Flask directory to path for config import
        flask_dir_str = str(dirs['flask_dir'])
        if flask_dir_str not in sys.path:
            sys.path.insert(0, flask_dir_str)

        try:
            from Flask.config import Config
            DB_PATH = Config.DB_PATH
        except ImportError:
            # Fallback: define a default path
            DB_PATH = str(dirs['base_dir'] / 'instance' / 'rss_analyzer.db')
            logger.warning(f"[WARN] config.DB_PATH not found, using: {DB_PATH}")

        app.config['DATABASE_PATH'] = DB_PATH
    except Exception as e:
        logger.error(f"[ERROR] Error configuring DATABASE_PATH: {e}")

    # Specialized route for GeoJSON files
    @app.route('/static/data/<path:filename>')
    def serve_geojson(filename):
        """Explicit route to serve GeoJSON files"""
        data_dir = Path(app.static_folder) / 'data'
        data_dir.mkdir(parents=True, exist_ok=True)

        # send_from_directory leve werkzeug NotFound, pas FileNotFoundError : la carte
        # vide de secours n'etait jamais servie. On teste donc l'existence avant
        # (safe_join refuse tout chemin sortant de static/data).
        path = safe_join(str(data_dir), filename)
        if path is None:
            abort(404)
        if not os.path.isfile(path):
            # Fond de carte absent (installation neuve : static/data/ est hors git)
            if filename in ('countries.geojson', 'countries_simplified.geojson'):
                return jsonify({"type": "FeatureCollection", "features": []})
            abort(404)

        return send_from_directory(data_dir, filename, mimetype='application/geo+json')

    logger.info(f"[APP] Flask application created")
    return app


def load_configuration(app: Flask, dirs: Dict[str, Path]) -> Dict[str, Any]:
    """
    Loads application configuration

    Args:
        app: Flask application
        dirs: Dictionary of paths

    Returns:
        Dict[str, Any]: Complete application configuration
    """
    config = {
        # Paths
        'base_dir': str(dirs['base_dir']),
        'flask_dir': str(dirs['flask_dir']),
        'template_dir': str(dirs['template_dir']),
        'static_dir': str(dirs['static_dir']),
        'data_dir': str(dirs['data_dir']),
        'cache_dir': str(dirs['cache_dir']), # Add cache_dir to config
        'instance_dir': str(dirs['base_dir'] / 'instance'),

        # Flask configuration
        'secret_key': app.config['SECRET_KEY'],
        'database_path': app.config.get('DATABASE_PATH'),

        # Environment variables
        'api_keys': {
            'alpha_vantage': os.getenv('ALPHA_VANTAGE_API_KEY'),
            'fred': os.getenv('FRED_API_KEY'),
            'comtrade': os.getenv('COMTRADE_API_KEY'),
            'comtrade_secondary': os.getenv('COMTRADE_SECONDARY_KEY'),
            'google_custom_search': os.getenv('GOOGLE_CUSTOM_SEARCH_API_KEY'),
            'europeana': os.getenv('EUROPEANA_API_KEY'),
            'youtube': os.getenv('YOUTUBE_API_KEY'),
            'copernicus_client_id': os.getenv('COPERNICUS_CLIENT_ID'),
            'planet': os.getenv('PLANET_API_KEY'),
            'acled_email': os.getenv('ACLED_EMAIL'),
            'acled_password': os.getenv('ACLED_PASSWORD'),
            'anthropic': os.getenv('ANTHROPIC_API_KEY'),
            'deepseek': os.getenv('DEEPSEEK_API_KEY'),
        },

        # Module configuration
        'modules_enabled': {
            'geopolitical': True,
            'economic': True,
            'satellite': True,
            'social': True,
            'demographic': True,
            'sdr': True,
            'security_governance': True,
            'rss': True,
            'thematic': True,
            'ia': True,
        }
    }

    return config


def init_core() -> AppContext:
    """
    Initializes the GEOPOL application core

    This function:
    1. Loads environment variables
    2. Configures logging
    3. Creates necessary folders
    4. Creates the Flask application
    5. Loads configuration
    6. Creates and returns AppContext

    Returns:
        AppContext: Initialized application context with app and config

    Usage:
        ctx = init_core()
        ctx.db_manager = init_database(ctx)
        ctx.geo_analyzer = init_analyzers(ctx)
        ...
    """
    # Banner
    print("=" * 70)
    print("GEOPOL ANALYTICS - System Initialization")
    print("=" * 70)

    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # 1. Load environment
    env_path = load_environment()
    log_api_keys()

    # 2. Configure directories
    dirs = setup_directories()

    # 3. Create Flask application
    app = create_flask_app(dirs)

    # 4. Load configuration
    config = load_configuration(app, dirs)

    # 5. Create CacheManager and add it to config
    # Configuration Redis depuis les variables d'environnement
    redis_host = os.getenv('REDIS_HOST', 'localhost')
    redis_port = int(os.getenv('REDIS_PORT', '6379'))
    redis_password = os.getenv('REDIS_PASSWORD')
    redis_db = int(os.getenv('REDIS_DB', '0'))

    use_redis = bool(os.getenv('REDIS_HOST'))  # Active Redis si REDIS_HOST défini

    cache_manager = CacheManager(
        cache_dir=Path(config['cache_dir']),
        use_redis=use_redis,
        redis_host=redis_host,
        redis_port=redis_port,
        redis_password=redis_password,
        redis_db=redis_db
    )
    config['cache_manager'] = cache_manager
    app.config['cache_manager'] = cache_manager  # Accessible via current_app.config dans les fallbacks

    # 6. Create AppContext
    ctx = AppContext(app=app, config=config)
    ctx.cache_manager = cache_manager # Add cache_manager to AppContext

    logger.info("[CORE] AppContext initialized successfully")
    logger.info(f"[CORE] Enabled modules: {len([m for m in config['modules_enabled'].values() if m])}/{len(config['modules_enabled'])}")

    return ctx