#!/usr/bin/env python
"""
Collecteur de messages Telegram pour les canaux où le bot est administrateur.

Récupère les messages via getUpdates (long polling) et les stocke dans la base de données.
"""
import json
import time
import sqlite3
import logging
import requests
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

class TelegramCollector:
    """Collecte les messages des canaux Telegram."""

    def __init__(
        self,
        bot_token: str,
        db_path: str = '../instance/geopol.db',
        allowed_chat_ids: Optional[list] = None,
        poll_interval: int = 5
    ):
        """
        Initialise le collecteur.

        Args:
            bot_token: Token du bot Telegram
            db_path: Chemin vers la base de données (geopol.db)
            allowed_chat_ids: Liste des chat_id à surveiller (None = tous)
            poll_interval: Intervalle de poll en secondes
        """
        self.bot_token = bot_token
        self.db_path = Path(db_path).resolve()
        self.allowed_chat_ids = allowed_chat_ids
        self.poll_interval = poll_interval
        self.base_url = f"https://api.telegram.org/bot{bot_token}"
        self.offset = None  # Pour éviter les doublons

        # Vérifier la table
        self._ensure_schema()

        logger.info(f"[TelegramCollector] Initialisé — DB: {self.db_path} — Filtre: {allowed_chat_ids or 'Tous'}")

    def _ensure_schema(self):
        """Vérifie que la table telegram_messages existe."""
        conn = sqlite3.connect(self.db_path, timeout=10)
        cur = conn.cursor()
        cur.execute("""
            SELECT name FROM sqlite_master
            WHERE type='table' AND name='telegram_messages'
        """)
        if not cur.fetchone():
            logger.warning("[TelegramCollector] Table telegram_messages absente, création...")
            cur.execute('''
                CREATE TABLE telegram_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL,
                    chat_title TEXT,
                    text TEXT,
                    sender_id INTEGER,
                    sender_name TEXT,
                    date TIMESTAMP NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    raw_json TEXT
                );
            ''')
            cur.execute('CREATE INDEX idx_telegram_chat_id ON telegram_messages(chat_id DESC)')
            cur.execute('CREATE INDEX idx_telegram_date ON telegram_messages(date DESC)')
            cur.execute('CREATE INDEX idx_telegram_created ON telegram_messages(created_at DESC)')
            conn.commit()
            logger.info("[TelegramCollector] Table créée")
        conn.close()

    def _fetch_updates(self, timeout: int = 30) -> list:
        """Récupère les updates depuis l'API Telegram."""
        params = {'timeout': timeout}
        if self.offset:
            params['offset'] = self.offset

        url = f"{self.base_url}/getUpdates"
        try:
            resp = requests.get(url, params=params, timeout=timeout + 10)
            resp.raise_for_status()
            data = resp.json()
            if data.get('ok'):
                return data.get('result', [])
            else:
                logger.error(f"[TelegramCollector] Erreur API: {data}")
                return []
        except requests.exceptions.RequestException as e:
            logger.error(f"[TelegramCollector] Erreur réseau: {e}")
            return []

    def _is_channel_post(self, update: Dict) -> bool:
        """Détermine si l'update contient un message de canal."""
        return 'channel_post' in update

    def _extract_message_data(self, update: Dict) -> Optional[Dict[str, Any]]:
        """Extrait les données d'un message de canal."""
        msg = update.get('channel_post')
        if not msg:
            return None

        chat = msg.get('chat', {})
        chat_id = chat.get('id')
        if self.allowed_chat_ids and chat_id not in self.allowed_chat_ids:
            return None  # Filtrer

        # Texte
        text = msg.get('text', '')
        if not text and msg.get('caption'):
            text = msg.get('caption', '')

        # Expéditeur (optionnel)
        from_user = msg.get('from', {})
        sender_id = from_user.get('id')
        sender_name = from_user.get('first_name', '')

        # Date (timestamp Unix)
        date_ts = msg.get('date')
        dt = datetime.fromtimestamp(date_ts) if date_ts else datetime.now()

        return {
            'message_id': msg.get('message_id'),
            'chat_id': chat_id,
            'chat_title': chat.get('title', ''),
            'text': text,
            'sender_id': sender_id,
            'sender_name': sender_name,
            'date': dt,
            'raw_json': json.dumps(msg, ensure_ascii=False)
        }

    def _store_message(self, msg_data: Dict[str, Any]):
        """Insère le message dans la base de données."""
        conn = sqlite3.connect(self.db_path, timeout=10)
        cur = conn.cursor()
        cur.execute('''
            INSERT INTO telegram_messages
            (message_id, chat_id, chat_title, text, sender_id, sender_name, date, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            msg_data['message_id'],
            msg_data['chat_id'],
            msg_data['chat_title'],
            msg_data['text'],
            msg_data['sender_id'],
            msg_data['sender_name'],
            msg_data['date'].isoformat(),
            msg_data['raw_json']
        ))
        conn.commit()
        conn.close()
        logger.info(f"[TelegramCollector] Message stocké: chat={msg_data['chat_title']} ({msg_data['chat_id']}) — texte={msg_data['text'][:50]}...")

    def run_once(self):
        """Exécute un cycle de collecte (une seule requête)."""
        updates = self._fetch_updates(timeout=1)
        for update in updates:
            self.offset = update['update_id'] + 1  # Pour la prochaine requête
            if self._is_channel_post(update):
                msg_data = self._extract_message_data(update)
                if msg_data:
                    self._store_message(msg_data)

    def run_forever(self):
        """Boucle principale de collecte continue."""
        logger.info("[TelegramCollector] Démarrage du collecteur (Ctrl+C pour arrêter)")
        try:
            while True:
                try:
                    self.run_once()
                except Exception as e:
                    logger.error(f"[TelegramCollector] Erreur dans la boucle: {e}")
                time.sleep(self.poll_interval)
        except KeyboardInterrupt:
            logger.info("[TelegramCollector] Arrêt demandé")
        except Exception as e:
            logger.error(f"[TelegramCollector] Crash: {e}", exc_info=True)

def main():
    """Point d'entrée pour exécuter le collecteur."""
    import sys

    # Charger la configuration
    config_path = Path('daemon_config.json')
    if not config_path.exists():
        print(f"Fichier de config introuvable: {config_path}")
        sys.exit(1)

    with open(config_path, 'r') as f:
        config = json.load(f)

    telegram_cfg = config.get('alerts', {}).get('telegram', {})
    if not telegram_cfg.get('enabled'):
        print("Telegram non activé dans daemon_config.json")
        sys.exit(1)

    bot_token = telegram_cfg.get('bot_token')
    if not bot_token:
        print("Bot token manquant dans daemon_config.json")
        sys.exit(1)

    # Optionnel: liste de canaux à surveiller (chat_ids)
    # Si vide, surveille tous les canaux où le bot est admin
    allowed_chats = config.get('telegram_collector', {}).get('allowed_chat_ids', None)

    collector = TelegramCollector(
        bot_token=bot_token,
        db_path=config.get('alerts', {}).get('db_path', '../instance/geopol.db'),
        allowed_chat_ids=allowed_chats,
        poll_interval=config.get('telegram_collector', {}).get('poll_interval', 5)
    )

    collector.run_forever()

if __name__ == '__main__':
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    main()
