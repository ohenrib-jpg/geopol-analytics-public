import os
#!/usr/bin/env python
"""
Monitoring Telegram : affiche tous les updates reçus par le bot.
"""
import json
import requests
import sys

token = os.environ.get("TELEGRAM_BOT_TOKEN", "")  # jamais écrit dans le code
url = f"https://api.telegram.org/bot{token}/getUpdates"

print("=== Monitoring Telegram Updates ===")
print("Appuyez sur Ctrl+C pour arrêter\n")

offset = None

try:
    while True:
        params = {'timeout': 30}
        if offset:
            params['offset'] = offset

        try:
            resp = requests.get(url, params=params, timeout=40)
            data = resp.json()

            if data.get('ok') and data.get('result'):
                for update in data['result']:
                    offset = update['update_id'] + 1
                    print(f"\n--- Update #{offset-1} ---")

                    # Message privé
                    if 'message' in update:
                        msg = update['message']
                        chat = msg.get('chat', {})
                        print(f"Type: PRIVÉ")
                        print(f"Chat: {chat.get('title', chat.get('first_name', 'N/A'))} (ID: {chat.get('id')})")
                        print(f"De: {msg.get('from', {}).get('first_name')}")
                        print(f"Texte: {msg.get('text', '[MEDIA]')}")

                    # Message de canal
                    if 'channel_post' in update:
                        msg = update['channel_post']
                        chat = msg.get('chat', {})
                        print(f"Type: CANAL")
                        print(f"Canal: {chat.get('title', 'N/A')} (ID: {chat.get('id')})")
                        print(f"Texte: {msg.get('text', '[MEDIA]')}")

                    print("-" * 40)
        except KeyboardInterrupt:
            print("\nArrêt demandé.")
            sys.exit(0)
        except Exception as e:
            print(f"Erreur: {e}")
            time.sleep(5)

except KeyboardInterrupt:
    print("\nArrêt.")
