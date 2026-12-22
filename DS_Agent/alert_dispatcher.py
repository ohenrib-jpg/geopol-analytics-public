"""
alert_dispatcher.py — DS_Agent / EMMA Intelligence Platform

Distribute les alertes de phenomena émergents vers:
- Table flux_strategiques_alerts de la base QUE LIT LE SITE : PostgreSQL quand DATABASE_BACKEND=postgresql (même règle que
  Flask/init/database.py), sinon instance/geopol.db (SQLite)
- Notifications Telegram (optionnel)
- Notifications Discord (optionnel)

Correctif du 10 octobre 2026 : le démon écrivait toujours dans SQLite, au chemin « ../instance/geopol.db » résolu depuis le
dossier courant du processus (« unable to open database file » sous systemd). Et même ouvert, ce fichier n'est plus lu par le
site depuis la migration vers PostgreSQL (mars 2026) : aucune alerte « DS_Agent » n'y était jamais parvenue.

Usage:
    from alert_dispatcher import AlertDispatcher
    dispatcher = AlertDispatcher()
    dispatcher.dispatch(alert)  # alert = EmergentAlert object
"""

import os
import sqlite3
import logging
import json
import requests
from typing import List, Dict, Any, Optional
from pathlib import Path
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

# EmergentAlert sera importé dynamiquement dans les méthodes pour éviter circular import
# On Utilise 'Any' dans les signatures pour l'instant

DEDUP_HOURS = 12                    # même fenêtre que Flask/fluxStrategiques/alerts_generator.py
_DS_AGENT_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _DS_AGENT_DIR.parent

# Même schéma que Flask/database_pg.py (la table est d'ordinaire créée par le site à son démarrage)
_PG_SCHEMA = """
    CREATE TABLE IF NOT EXISTS flux_strategiques_alerts (
        id              SERIAL PRIMARY KEY,
        material_code   TEXT,
        title           TEXT NOT NULL,
        description     TEXT,
        severity        TEXT DEFAULT 'warning',
        category        TEXT DEFAULT 'supply_chain',
        source          TEXT DEFAULT 'GDELT',
        region          TEXT DEFAULT 'EU27',
        score           REAL,
        metadata        TEXT,
        created_at      TIMESTAMP DEFAULT NOW(),
        acknowledged    BOOLEAN DEFAULT FALSE,
        acknowledged_at TIMESTAMP
    )"""


def resolve_sqlite_path(db_path: Optional[str] = None) -> Path:
    """Chemin du fichier SQLite. Un chemin relatif l'est au dossier DS_Agent (la convention « ../instance/geopol.db » des
    réglages), jamais au dossier courant du processus : systemd, Celery et un lancement à la main n'ont pas le même."""
    path = Path(db_path) if db_path else Path('../instance/geopol.db')
    if not path.is_absolute():
        path = _DS_AGENT_DIR / path
    return path.resolve()


def site_database_url() -> Optional[str]:
    """URL de la base PostgreSQL du site quand il tourne sur PostgreSQL (DATABASE_BACKEND=postgresql et DATABASE_URL), sinon
    None. Le .env du projet est lu si l'environnement ne dit rien (démon lancé seul)."""
    if not os.environ.get('DATABASE_BACKEND'):
        try:
            from dotenv import load_dotenv
            load_dotenv(_PROJECT_ROOT / '.env')
        except Exception:
            pass
    if os.environ.get('DATABASE_BACKEND', 'sqlite').strip().lower() == 'postgresql':
        return os.environ.get('DATABASE_URL', '').strip() or None
    return None


class AlertDispatcher:
    """
    Dispatch les alertes vers différents canaux.
    Gère l'injection dans la base de données et les notifications push.
    """

    def __init__(
        self,
        db_path: str = '../instance/geopol.db',
        telegram_config: Optional[Dict[str, str]] = None,
        discord_webhook_url: Optional[str] = None,
        database_url: Optional[str] = None
    ):
        """
        Initialise le dispatcher.

        Args:
            db_path: Fichier SQLite (geopol.db), utilisé seulement quand le site n'est pas sur PostgreSQL ; relatif au
                     dossier DS_Agent
            telegram_config: Dict avec 'bot_token' et 'chat_id' (si None, Telegram désactivé)
            discord_webhook_url: URL du webhook Discord (si None, Discord désactivé)
            database_url: None = la base du site (site_database_url) ; '' = SQLite imposé ; sinon l'URL PostgreSQL donnée
        """
        self.database_url = site_database_url() if database_url is None else (database_url or None)
        self.db_path = resolve_sqlite_path(db_path)
        self.telegram_config = telegram_config
        self.discord_webhook_url = discord_webhook_url

        # Vérifier/connexion DB — ne pas crasher si DB corrompue
        self._db_ok = False
        try:
            self._ensure_schema()
            self._db_ok = True
        except Exception as e:
            logger.error("[AlertDispatcher] DB inaccessible (%s) — alertes DB désactivées, briefs continuent", e)

        logger.info("[AlertDispatcher] Initialisé — DB: %s (%s) — Telegram: %s — Discord: %s",
                    'PostgreSQL (base du site)' if self.database_url else self.db_path,
                    "OK" if self._db_ok else "INDISPONIBLE",
                    "OK" if telegram_config else "Désactivé",
                    "OK" if discord_webhook_url else "Désactivé")

    # ============== PUBLIC API ==============

    def dispatch(self, alert: Any) -> bool:
        """
        Dispatch une alerte vers tous les canaux configurés.

        Args:
            alert: Objet EmergentAlert à distribuer.

        Returns:
            True si au moins un canal a réussi, False sinon.
        """
        success = False

        # 1. Injection dans flux_strategiques_alerts
        if self._db_ok:
            try:
                self._inject_to_flux_alerts(alert)
                success = True
            except Exception as e:
                logger.error("[AlertDispatcher] Échec injection DB: %s", e)
        else:
            logger.warning("[AlertDispatcher] DB corrompue — skip injection, canaux push seulement")

        # 2. Notification Telegram (si configuré)
        if self.telegram_config:
            try:
                self._notify_telegram(alert)
                success = True
            except Exception as e:
                logger.error("[AlertDispatcher] Échec Telegram: %s", e)

        # 3. Notification Discord (si configuré)
        if self.discord_webhook_url:
            try:
                self._notify_discord(alert)
                success = True
            except Exception as e:
                logger.error("[AlertDispatcher] Échec Discord: %s", e)

        if success:
            logger.info("[AlertDispatcher] Alerte dispatchée: %s [%s]", alert.title, alert.level)
        else:
            logger.warning("[AlertDispatcher] Aucun canal n'a pu recevoir l'alerte")

        return success

    def dispatch_many(self, alerts: List[Any]) -> int:
        """
        Dispatch plusieurs alertes en batch.

        Returns:
            Nombre d'alertes dispatchées avec succès (au moins un canal).
        """
        success_count = 0
        for alert in alerts:
            if self.dispatch(alert):
                success_count += 1
        return success_count

    # ============== DB INJECTION ==============

    @property
    def backend(self) -> str:
        return 'postgresql' if self.database_url else 'sqlite'

    def _connect(self):
        if self.database_url:
            import psycopg2
            return psycopg2.connect(self.database_url, connect_timeout=10)
        return sqlite3.connect(self.db_path, timeout=10)

    def _ensure_schema(self):
        """Vérifie que la table flux_strategiques_alerts existe, la crée sinon."""
        if self.database_url:
            conn = self._connect()
            try:
                with conn.cursor() as cur:
                    cur.execute(_PG_SCHEMA)
                conn.commit()
            finally:
                conn.close()
            return
        conn = sqlite3.connect(self.db_path, timeout=10)
        cursor = conn.cursor()

        # Vérifier existence
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='flux_strategiques_alerts'")
        if not cursor.fetchone():
            logger.warning("[AlertDispatcher] Table flux_strategiques_alerts absente, création...")
            cursor.execute('''
                CREATE TABLE flux_strategiques_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    material_code TEXT,
                    title TEXT NOT NULL,
                    description TEXT,
                    severity TEXT DEFAULT 'warning',
                    category TEXT DEFAULT 'supply_chain',
                    source TEXT DEFAULT 'GDELT',
                    region TEXT DEFAULT 'EU27',
                    score REAL,
                    metadata TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    acknowledged BOOLEAN DEFAULT 0,
                    acknowledged_at TIMESTAMP
                )
            ''')
            # Index pour recherches courantes
            cursor.execute('CREATE INDEX idx_alerts_created_at ON flux_strategiques_alerts(created_at DESC)')
            cursor.execute('CREATE INDEX idx_alerts_category ON flux_strategiques_alerts(category)')
            conn.commit()
            logger.info("[AlertDispatcher] Table créée avec index")

        conn.close()

    def _inject_to_flux_alerts(self, alert: Any):
        """
        Insère l'alerte dans la table flux_strategiques_alerts.

        Mapping:
            alert.title → title
            alert.description → description
            alert.level → severity
            alert.category → category
            alert.evidence → metadata (JSON)
            alert.metadata['risk_score'] → score
            source → 'DS_Agent'
        """
        # Préparer les champs
        title = alert.title[:200]  # tronquer si trop long
        description = alert.description[:1000]
        severity = alert.level.lower()  # info/warning/critical
        category = alert.category
        source = 'DS_Agent'
        region = self._guess_region(alert)  # déduire région depuis topic
        material_code = self._guess_material_code(alert)  # déduire matériel

        # metadata: combiner evidence + metadata
        metadata = {
            'evidence': alert.evidence,
            'risk_score': alert.metadata.get('risk_score'),
            'topics': alert.metadata.get('topics', []),
            'sources': alert.sources,
            'confidence': alert.metadata.get('confidence')
        }
        metadata_json = json.dumps(metadata, ensure_ascii=False)

        score = alert.metadata.get('risk_score')

        created_at = datetime.fromtimestamp(alert.timestamp)
        values = (material_code, title, description, severity, category, source, region, score, metadata_json)
        columns = '(material_code, title, description, severity, category, source, region, score, metadata, created_at)'
        mark = '%s' if self.database_url else '?'
        since = created_at - timedelta(hours=DEDUP_HOURS)
        conn = self._connect()
        try:
            cursor = conn.cursor()
            # Même règle que le générateur d'alertes du site (alerts_generator.DEDUP_HOURS) : le démon tourne toutes les
            # 10 minutes et ses titres sont fixes ; sans elle, une même alerte serait republiée 72 fois en 12 heures
            cursor.execute(f'SELECT 1 FROM flux_strategiques_alerts WHERE source = {mark} AND title = {mark} '
                           f'AND created_at >= {mark} LIMIT 1',
                           (source, title, since if self.database_url else since.strftime('%Y-%m-%d %H:%M:%S')))
            if cursor.fetchone():
                logger.info("[AlertDispatcher] Alerte déjà publiée depuis moins de %d h : %s", DEDUP_HOURS, title)
                return False
            if self.database_url:
                # TIMESTAMP natif et RETURNING : psycopg2 n'a pas de lastrowid
                cursor.execute(f'INSERT INTO flux_strategiques_alerts {columns} '
                               f'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id', values + (created_at,))
                new_id = cursor.fetchone()[0]
            else:
                # Même format de date que CURRENT_TIMESTAMP de SQLite, celui des alertes écrites par le site
                cursor.execute(f'INSERT INTO flux_strategiques_alerts {columns} VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                               values + (created_at.strftime('%Y-%m-%d %H:%M:%S'),))
                new_id = cursor.lastrowid
            conn.commit()
        finally:
            conn.close()

        logger.debug("[AlertDispatcher] Alerte insérée dans %s (ID: %s)", self.backend, new_id)
        return True

    def _guess_region(self, alert: Any) -> str:
        """Déduit la région depuis le topic ou les evidence."""
        title_lower = alert.title.lower()
        # Liste de régions connues (à compléter)
        regions = {
            'ukraine': 'Eastern Europe',
            'russia': 'Eastern Europe',
            'china': 'East Asia',
            'taiwan': 'East Asia',
            'middle east': 'Middle East',
            'lebanon': 'Middle East',
            'israel': 'Middle East',
            'gaza': 'Middle East',
            'rca': 'Central Africa',
            'central african': 'Central Africa',
            'mali': 'West Africa',
            'niger': 'West Africa',
            'burkina': 'West Africa',
            'lithium': 'Global',
            'cobalt': 'Global'
        }
        for kw, region in regions.items():
            if kw in title_lower or kw in alert.description.lower():
                return region
        return 'Global'  # défaut

    def _guess_material_code(self, alert: Any) -> Optional[str]:
        """Déduit un matériau critique depuis le topic."""
        # Mapping matériaux → codes standard (ex: LI pour Lithium)
        material_map = {
            'lithium': 'LI',
            'cobalt': 'CO',
            'nickel': 'NI',
            'copper': 'CU',
            'rare earth': 'REE',
            'terres rares': 'REE',
            'graphite': 'GR',
            'magnesium': 'MG'
        }
        text = (alert.title + ' ' + alert.description).lower()
        for name, code in material_map.items():
            if name in text:
                return code
        return None

    # ============== TELEGRAM NOTIFICATION ==============

    def _notify_telegram(self, alert: Any):
        """Envoie une notification via bot Telegram."""
        if not self.telegram_config:
            return

        bot_token = self.telegram_config.get('bot_token')
        chat_id = self.telegram_config.get('chat_id')
        if not bot_token or not chat_id:
            logger.warning("[AlertDispatcher] Config Telegram incomplète")
            return

        # Formater message
        emoji = self._level_emoji(alert.level)
        message = (
            f"{emoji} *{alert.title}*\n\n"
            f"**Niveau**: {alert.level}\n"
            f"**Catégorie**: {alert.category}\n"
            f"**Description**: {alert.description}\n"
            f"**Sources**: {', '.join(alert.sources)}\n"
            f"**Risk score**: {alert.metadata.get('risk_score', 'N/A')}"
        )

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = {
            'chat_id': chat_id,
            'text': message,
            'parse_mode': 'Markdown',
            'disable_web_page_preview': True
        }

        resp = requests.post(url, json=payload, timeout=10)
        if resp.status_code != 200:
            raise Exception(f"Telegram API error {resp.status_code}: {resp.text}")

        logger.info("[AlertDispatcher] Notification Telegram envoyée")

    def _level_emoji(self, level: str) -> str:
        """Retourne l'emoji correspondant au niveau."""
        return {
            'CRITICAL': '🚨',
            'WARNING': '⚠️',
            'INFO': 'ℹ️'
        }.get(level.upper(), '🔔')

    # ============== DISCORD NOTIFICATION ==============

    def _notify_discord(self, alert: Any):
        """Envoie une notification via webhook Discord."""
        if not self.discord_webhook_url:
            return

        # Formater embed Discord
        color = self._level_color(alert.level)
        embed = {
            'title': alert.title,
            'description': alert.description,
            'color': color,
            'fields': [
                {'name': 'Niveau', 'value': alert.level, 'inline': True},
                {'name': 'Catégorie', 'value': alert.category, 'inline': True},
                {'name': 'Sources', 'value': ', '.join(alert.sources), 'inline': False},
                {'name': 'Risk Score', 'value': str(alert.metadata.get('risk_score', 'N/A')), 'inline': True}
            ],
            'timestamp': datetime.fromtimestamp(alert.timestamp).isoformat()
        }

        payload = {'embeds': [embed]}
        resp = requests.post(self.discord_webhook_url, json=payload, timeout=10)
        if resp.status_code not in (200, 204):
            raise Exception(f"Discord webhook error {resp.status_code}: {resp.text}")

        logger.info("[AlertDispatcher] Notification Discord envoyée")

    def _level_color(self, level: str) -> int:
        """Retourne la couleur Discord (integer) selon niveau."""
        return {
            'CRITICAL': 0xFF0000,  # rouge
            'WARNING': 0xFFAA00,   # orange
            'INFO': 0x0066FF       # bleu
        }.get(level.upper(), 0x808080)  # gris par défaut

    # ============== CLEANUP ==============

    def close(self):
        """Ferme les ressources (rien pour l'instant)."""
        pass


# ============== FACTORY ==============

def get_alert_dispatcher(config: Optional[Dict[str, Any]] = None) -> Optional[AlertDispatcher]:
    """
    Factory pour créer un AlertDispatcher avec configuration.

    Args:
        config: Dictionnaire optionnel:
            - ALERTS_DB_PATH (str)
            - TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
            - DISCORD_WEBHOOK_URL
            - ENABLE_ALERTS (bool)

    Returns:
        Instance AlertDispatcher ou None si désactivé.
    """
    if config and not config.get('ENABLE_ALERTS', True):
        logger.warning("[AlertDispatcher] Alertes désactivées par configuration")
        return None

    db_path = '../instance/geopol.db'
    telegram_cfg = None
    discord_webhook = None

    if config:
        db_path = config.get('ALERTS_DB_PATH', db_path)
        if config.get('TELEGRAM_BOT_TOKEN') and config.get('TELEGRAM_CHAT_ID'):
            telegram_cfg = {
                'bot_token': config['TELEGRAM_BOT_TOKEN'],
                'chat_id': config['TELEGRAM_CHAT_ID']
            }
        discord_webhook = config.get('DISCORD_WEBHOOK_URL')

    return AlertDispatcher(db_path=db_path, telegram_config=telegram_cfg, discord_webhook_url=discord_webhook)


# ============== TESTS ==============

if __name__ == '__main__':
    import tempfile
    import time

    # Créer une DB temporaire pour test
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, 'test_alerts.db')
        print(f"Test DB: {test_db}")

        # Créer dispatcher
        dispatcher = AlertDispatcher(db_path=test_db, database_url='')   # jamais la base du site
        print("Dispatcher initialisé")

        # Vérifier schéma
        conn = sqlite3.connect(test_db)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='flux_strategiques_alerts'")
        table = cursor.fetchone()
        print(f"Table existe: {table is not None}")
        conn.close()

        # Tester injection (créer un mock EmergentAlert si import échoue)
        try:
            from emergent_detector import EmergentAlert
        except:
            class EmergentAlert:
                def __init__(self, level, category, title, description, sources, evidence, timestamp, metadata):
                    self.level = level
                    self.category = category
                    self.title = title
                    self.description = description
                    self.sources = sources
                    self.evidence = evidence
                    self.timestamp = timestamp
                    self.metadata = metadata

        test_alert = EmergentAlert(
            level='WARNING',
            category='combination',
            title='Test alerte combinatoire SDR+thermal',
            description='Test description de l\'alerte',
            sources=['omega', 'indicators'],
            evidence={'sdr_online': 28, 'thermal_total': 8420},
            timestamp=time.time(),
            metadata={'risk_score': 0.85, 'topics': ['SDR', 'thermal']}
        )

        success = dispatcher.dispatch(test_alert)
        print(f"Alerte dispatchée: {success}")

        # Vérifier insertion DB
        conn = sqlite3.connect(test_db)
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM flux_strategiques_alerts")
        count = cursor.fetchone()[0]
        print(f"Alertes en DB: {count}")
        conn.close()

        dispatcher.close()
        print("Dispatcher fermé — OK")
