-- Créer la table telegram_messages
CREATE TABLE IF NOT EXISTS telegram_messages (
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

-- Index pour performances
CREATE INDEX IF NOT EXISTS idx_telegram_chat_id ON telegram_messages(chat_id DESC);
CREATE INDEX IF NOT EXISTS idx_telegram_date ON telegram_messages(date DESC);
CREATE INDEX IF NOT EXISTS idx_telegram_created ON telegram_messages(created_at DESC);
