# Configuration Telegram - DS_Agent

**Date** : 2026-03-19
**Statut** : ✅ Bot opérationnel, collecteur prêt (webhook supprimé)

---

## 1. Bot Telegram créé

- **Username** : `@GeopolA_bot`
- **Token** : `<TELEGRAM_BOT_TOKEN>`
- **Chat ID** : `<CHAT_ID>` (conversation privée)

**Test de connexion réussi** : Le bot peut envoyer des messages.

---

## 2. Configuration daemon_config.json

Section `alerts.telegram` :
```json
"telegram": {
  "enabled": true,
  "bot_token": "<TELEGRAM_BOT_TOKEN>",
  "chat_id": "<CHAT_ID>"
}
```

Section `telegram_collector` ajoutée :
```json
"telegram_collector": {
  "enabled": true,
  "poll_interval": 5,
  "allowed_chat_ids": null
}
```

**Note** : `allowed_chat_ids: null` = surveiller tous les canaux où le bot est admin.

---

## 3. Base de données

**Table créée** : `telegram_messages` dans `instance/geopol.db`

Structure :
```sql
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
```

Index sur `chat_id`, `date`, `created_at`.

---

## 4. Fichiers créés

| Fichier | Description |
|---------|-------------|
| `DS_Agent/telegram_collector.py` | Collecteur principal (long polling) |
| `DS_Agent/monitor_telegram_updates.py` | Monitoring en temps réel |
| `DS_Agent/test_telegram_bot.py` | Test d'envoi de message |
| `create_telegram_table.py` | Script de création de table |

---

## 5. Webhook

**État** : Supprimé ✅
- `getWebhookInfo` montre `"url": ""`
- Le bot fonctionne en mode `getUpdates` (long polling)

**Pourquoi supprimer le webhook ?**
Le collecteur utilise `getUpdates`. Un webhook actif causerait une erreur 409 Conflict.

---

## 6. Canaux surveillés

Le bot est administrateur des canaux suivants (exemples) :
- CENTCOM
- NATO
- AFP
- (à compléter selon vos inscriptions)

Le bot **reçoit** automatiquement les messages de ces canaux, mais **ne peut pas poster** (lecture seule).

---

## 7. Procédure après redémarrage

### Étape 1 : Vérifier qu'aucun autre processus n'utilise getUpdates

```bash
# Vérifier les processus Python
tasklist | findstr python
```

Tuer tout processus suspect lié à Telegram.

### Étape 2 : Lancer le monitoring (test)

```bash
cd DS_Agent
python monitor_telegram_updates.py
```

Envoyez un message dans un canal où le bot est admin. Vous devriez voir apparaître :
```
--- Update #XXXX ---
Type: CANAL
Canal: NOM_DU_CANAL (ID: 123456)
Texte: ...
```

### Étape 3 : Lancer le collecteur en continu

Dans un autre terminal :

```bash
cd DS_Agent
python telegram_collector.py
```

Il stockera automatiquement les messages dans `telegram_messages`.

### Étape 4 : Vérifier les données collectées

```bash
python -c "
import sqlite3
conn = sqlite3.connect('../instance/geopol.db')
rows = conn.execute('SELECT chat_title, text, date FROM telegram_messages ORDER BY date DESC LIMIT 5').fetchall()
for r in rows:
    print(f'[{r[0]}] {r[2]}: {r[1][:80]}...')
conn.close()
"
```

---

## 8. Intégration au pipeline DS_Agent

Actuellement, le collecteur est un **processus séparé**. Pour l'intégrer au daemon :

- Ajouter `TelegramCollector` dans `daemon_analyzer.py` (comme composant optionnel)
- Lancer en thread séparé
- Ou déclencher analyse sur nouveaux messages

À faire ultérieurement si nécessaire.

---

## 9. Dépannage

### Erreur 409 Conflict
- **Cause** : Un autre client utilise déjà `getUpdates`
- **Solution** : Arrêter tous les autres scripts/processus utilisant le bot

### Aucun message reçu
- Vérifier que le bot est **admin** des canaux
- Vérifier que le canal envoie des messages (pas seulement des médias sans texte)
- Vérifier que `allowed_chat_ids` est `null` ou contient le chat_id du canal

### SSL errors
- Python a SSL fonctionnel (OpenSSL 3.0.16)
- Si errors, vérifier `cryptg` installé : `pip install cryptg`

---

## 10. Commandes utiles

```bash
# Supprimer webhook (au cas où)
curl "https://api.telegram.org/botVOTRE_TOKEN/deleteWebhook?drop_pending_updates=true"

# Vérifier webhook
curl "https://api.telegram.org/botVOTRE_TOKEN/getWebhookInfo"

# Voir updates brutes
curl "https://api.telegram.org/botVOTRE_TOKEN/getUpdates"

# Tester envoi message
python DS_Agent/test_telegram_bot.py
```

---

## 11. Prochaines étapes possibles

- [ ] Intégrer collecteur au daemon (thread parallèle)
- [ ] Ajouter traitement NLP des messages Telegram (comme RSS)
- [ ] Filtrer par mots-clés géopolitiques/matériaux
- [ ] Dashboard d'affichage des messages Telegram
- [ ] Export vers RAG

---

**Rappel** : Le bot reçoit les messages **en temps réel** sur votre smartphone/PC car il est admin des canaux. Le collecteur les récupère automatiquement via `getUpdates` et les stocke dans la base pour analyse.
