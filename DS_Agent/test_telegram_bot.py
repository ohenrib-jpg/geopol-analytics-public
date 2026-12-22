#!/usr/bin/env python
"""
Test de connexion Telegram pour le bot GEOPOL
"""
import json
import requests
import sys
from pathlib import Path

# Charger la configuration
config_path = Path('daemon_config.json')
with open(config_path, 'r') as f:
    config = json.load(f)

telegram_cfg = config['alerts']['telegram']

if not telegram_cfg['enabled']:
    print("Telegram non active dans la configuration")
    sys.exit(1)

bot_token = telegram_cfg['bot_token']
chat_id = telegram_cfg['chat_id']

print("=== Configuration Telegram ===")
print(f"   Bot Token: {bot_token[:10]}...{bot_token[-5:]}")
print(f"   Chat ID: {chat_id}")
print()

# Tester l'API Telegram
url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

test_message = "*Test Bot GEOPOL*\n\nLe bot Telegram est operationnel et pret a recevoir des alertes !"

payload = {
    'chat_id': chat_id,
    'text': test_message,
    'parse_mode': 'Markdown',
    'disable_web_page_preview': True
}

try:
    print("Envoi du message de test...")
    resp = requests.post(url, json=payload, timeout=10)

    if resp.status_code == 200:
        data = resp.json()
        print("Message envoye avec succes !")
        print(f"   Message ID: {data['result']['message_id']}")
        print(f"   Date: {data['result']['date']}")
    else:
        print(f"Erreur {resp.status_code}:")
        print(resp.text)
        sys.exit(1)

except requests.exceptions.RequestException as e:
    print(f"Erreur reseau: {e}")
    sys.exit(1)
except Exception as e:
    print(f"Erreur: {e}")
    sys.exit(1)

print("\nTest Telephone reussi ! Le bot est pret.")
