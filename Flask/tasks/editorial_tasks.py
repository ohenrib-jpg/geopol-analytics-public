"""
Tâche Celery — Récupération des articles éditoriaux depuis IMAP (Gmail).

Règle : tout mail FROM ohenri.b@gmail.com TO contact@geopolanalytics.fr
= article éditorial à publier sur la homepage.

Sujet → titre, Corps → contenu (nettoyé), Date → horodatage.
Stockage PostgreSQL table editorial_notes.

Pas de _get_app() — connexion directe psycopg2 + imaplib (léger).
"""

import os
import re
import imaplib
import email
import email.utils
import logging
from datetime import datetime
from email.header import decode_header
from functools import wraps

from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# ── Config ──────────────────────────────────────────────────────────────────

IMAP_HOST = os.environ.get('EDITORIAL_IMAP_HOST', 'mail.gandi.net')
IMAP_PORT = 993
# Connexion IMAP à la boîte Gandi (contact@geopolanalytics.fr)
IMAP_USER = os.environ.get('EDITORIAL_IMAP_USER', 'contact@geopolanalytics.fr')
IMAP_PASS = os.environ.get('EDITORIAL_IMAP_PASSWORD', '')
SENDER_EMAIL = 'ohenri.b@gmail.com'


# ── DB helpers ──────────────────────────────────────────────────────────────

def _get_pg_conn():
    """Connexion PostgreSQL directe (pas de Flask context)."""
    import psycopg2
    db_url = os.environ.get('DATABASE_URL', '')
    if not db_url:
        raise RuntimeError("DATABASE_URL non configurée")
    return psycopg2.connect(db_url)


def _ensure_table():
    """Crée la table editorial_notes si elle n'existe pas."""
    conn = _get_pg_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS editorial_notes (
                    id SERIAL PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    published_at TIMESTAMP NOT NULL DEFAULT NOW(),
                    email_message_id TEXT UNIQUE,
                    is_visible BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMP NOT NULL DEFAULT NOW()
                )
            """)
            # Index pour le tri par date
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_editorial_published
                ON editorial_notes (published_at DESC)
                WHERE is_visible = TRUE
            """)
        conn.commit()
    finally:
        conn.close()


# ── Email parsing helpers ───────────────────────────────────────────────────

def _decode_subject(msg):
    """Décode le sujet de l'email (gère encodages RFC2047)."""
    raw = msg.get('Subject', '(sans titre)')
    parts = decode_header(raw)
    decoded = []
    for part, charset in parts:
        if isinstance(part, bytes):
            decoded.append(part.decode(charset or 'utf-8', errors='replace'))
        else:
            decoded.append(part)
    return ' '.join(decoded).strip()


def _extract_text_body(msg):
    """Extrait le corps texte brut de l'email, nettoyé des signatures."""
    body = ''

    if msg.is_multipart():
        for part in msg.walk():
            ct = part.get_content_type()
            cd = str(part.get('Content-Disposition', ''))
            if ct == 'text/plain' and 'attachment' not in cd:
                charset = part.get_content_charset() or 'utf-8'
                payload = part.get_payload(decode=True)
                if payload:
                    body = payload.decode(charset, errors='replace')
                    break
            elif ct == 'text/html' and not body and 'attachment' not in cd:
                charset = part.get_content_charset() or 'utf-8'
                payload = part.get_payload(decode=True)
                if payload:
                    body = _html_to_text(payload.decode(charset, errors='replace'))
    else:
        ct = msg.get_content_type()
        charset = msg.get_content_charset() or 'utf-8'
        payload = msg.get_payload(decode=True)
        if payload:
            if ct == 'text/html':
                body = _html_to_text(payload.decode(charset, errors='replace'))
            else:
                body = payload.decode(charset, errors='replace')

    # Nettoyage : supprimer signature Gmail classique (-- \n...)
    body = re.split(r'\n--\s*\n', body, maxsplit=1)[0]

    # Supprimer les lignes "Envoyé depuis..." / "Sent from..."
    body = re.sub(r'(?i)\n\s*(envoy[ée] depuis|sent from).*$', '', body, flags=re.DOTALL)

    return body.strip()


def _html_to_text(html):
    """Conversion HTML → texte brut basique."""
    # Supprimer les balises style et script
    text = re.sub(r'<(style|script)[^>]*>.*?</\1>', '', html, flags=re.DOTALL | re.IGNORECASE)
    # <br> → newline
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
    # <p> → double newline
    text = re.sub(r'</p>', '\n\n', text, flags=re.IGNORECASE)
    # Supprimer toutes les balises restantes
    text = re.sub(r'<[^>]+>', '', text)
    # Décoder entités courantes
    text = text.replace('&nbsp;', ' ').replace('&amp;', '&')
    text = text.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"')
    # Consolider les lignes vides multiples
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _parse_date(msg):
    """Extrait la date de l'email."""
    date_str = msg.get('Date', '')
    if date_str:
        parsed = email.utils.parsedate_to_datetime(date_str)
        return parsed.replace(tzinfo=None)  # naive datetime pour PostgreSQL
    return datetime.utcnow()


# ── Dedup helper ────────────────────────────────────────────────────────────

def _task_dedup(lock_ttl=300):
    """Verrou Redis dedup — identique au pattern scheduled_tasks."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            from Flask.utils.redis_cache import redis_conn
            lock_key = f"celery:lock:{fn.__name__}"
            _redis = None
            try:
                _redis = redis_conn()
                if _redis:
                    acquired = _redis.set(lock_key, '1', nx=True, ex=lock_ttl)
                    if not acquired:
                        return {'success': True, 'skipped': True, 'reason': 'dedup'}
            except Exception:
                pass
            try:
                return fn(*args, **kwargs)
            finally:
                try:
                    if _redis:
                        _redis.delete(lock_key)
                except Exception:
                    pass
        return wrapper
    return decorator


# ── Celery task ─────────────────────────────────────────────────────────────

@celery_app.task(name='Flask.tasks.editorial_tasks.fetch_editorial_emails',
                 time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=120)
def fetch_editorial_emails():
    """
    Vérifie la boîte IMAP pour de nouveaux articles éditoriaux.
    FROM: ohenri.b@gmail.com → TO: contact@geopolanalytics.fr = publier.
    """
    if not IMAP_USER or not IMAP_PASS:
        logger.warning("[EDITORIAL] IMAP credentials non configurées (EDITORIAL_IMAP_USER / EDITORIAL_IMAP_PASSWORD)")
        return {'success': False, 'reason': 'no_credentials'}

    _ensure_table()

    try:
        # Connexion IMAP SSL
        mail = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT)
        mail.login(IMAP_USER, IMAP_PASS)
        mail.select('INBOX')

        # Chercher les mails non lus de l'expéditeur (on est déjà dans la boîte cible)
        search_criteria = f'(UNSEEN FROM "{SENDER_EMAIL}")'
        status, message_ids = mail.search(None, search_criteria)

        if status != 'OK' or not message_ids[0]:
            mail.logout()
            return {'success': True, 'new_articles': 0}

        ids = message_ids[0].split()
        logger.info("[EDITORIAL] %d email(s) éditorial(aux) trouvé(s)", len(ids))

        conn = _get_pg_conn()
        new_count = 0

        try:
            for msg_id in ids:
                status, msg_data = mail.fetch(msg_id, '(RFC822)')
                if status != 'OK':
                    continue

                raw_email = msg_data[0][1]
                msg = email.message_from_bytes(raw_email)

                # Extraire les champs
                message_id = msg.get('Message-ID', '')
                title = _decode_subject(msg)
                content = _extract_text_body(msg)
                published_at = _parse_date(msg)

                if not content:
                    logger.warning("[EDITORIAL] Email sans contenu, ignoré: %s", title)
                    continue

                # Filtrer les alertes système (ne pas publier comme éditorial)
                if title.startswith('Alerte GEOPOL') or 'Alerte GEOPOL' in title:
                    logger.info("[EDITORIAL] Alerte système ignorée: %s", title)
                    mail.store(msg_id, '+FLAGS', '\\Seen')
                    continue

                # Insérer en base (ON CONFLICT = dedup par message_id)
                with conn.cursor() as cur:
                    cur.execute("""
                        INSERT INTO editorial_notes (title, content, published_at, email_message_id)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (email_message_id) DO NOTHING
                    """, (title, content, published_at, message_id))

                    if cur.rowcount > 0:
                        new_count += 1
                        logger.info("[EDITORIAL] Publié: %s", title)

                # Marquer comme lu
                mail.store(msg_id, '+FLAGS', '\\Seen')

            conn.commit()
        finally:
            conn.close()

        mail.logout()

        return {'success': True, 'new_articles': new_count}

    except imaplib.IMAP4.error as e:
        logger.error("[EDITORIAL] Erreur IMAP: %s", e)
        return {'success': False, 'error': str(e)}
    except Exception as e:
        logger.error("[EDITORIAL] Erreur inattendue: %s", e, exc_info=True)
        return {'success': False, 'error': str(e)}


# ══════════════════════════════════════════════════════════════════════════════
# Tâche 2 — Génération automatique LLM "Notes de la Rédaction"
# ══════════════════════════════════════════════════════════════════════════════

FOCUS_HISTORY_KEY = 'editorial:focus:history'     # sujets principaux des dernières notes (le plus récent en tête)
FOCUS_HISTORY_LEN = 10


def _gather_editorial_context():
    """Faits par domaine (`Flask/lib/editorial_context.py`), sujets récents et titres des dernières notes.
    None si Redis est injoignable ou si aucun domaine n'a de valeur."""
    from Flask.lib import editorial_context
    try:
        from Flask.utils.redis_cache import redis_conn
        r = redis_conn()
        if not r:
            return None
    except Exception:
        return None

    try:
        domains = editorial_context.read(r)
    except RuntimeError as e:
        logger.error("[EDITORIAL-LLM] %s", e)
        return None
    if not domains:
        return None
    try:
        recent = [x.decode() if isinstance(x, bytes) else x for x in r.lrange(FOCUS_HISTORY_KEY, 0, FOCUS_HISTORY_LEN - 1)]
    except Exception:
        recent = []
    return {'domains': domains, 'recent_focus': recent, 'recent_titles': _recent_note_titles(), 'redis': r}


def _recent_note_titles(limit=3):
    """Titres des dernières notes automatiques, pour que le modèle ne reprenne pas leur angle. [] si la base échoue."""
    try:
        conn = _get_pg_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT title FROM editorial_notes
                    WHERE email_message_id LIKE 'auto-editorial-%%'
                    ORDER BY published_at DESC LIMIT %s
                """, (limit,))
                return [row[0] for row in cur.fetchall() if row[0]]
        finally:
            conn.close()
    except Exception as e:
        logger.warning("[EDITORIAL-LLM] Titres récents illisibles : %s", e)
        return []


def _record_focus(r, focus):
    try:
        r.lpush(FOCUS_HISTORY_KEY, focus)
        r.ltrim(FOCUS_HISTORY_KEY, 0, FOCUS_HISTORY_LEN - 1)
    except Exception as e:
        logger.warning("[EDITORIAL-LLM] Historique des sujets non écrit : %s", e)


_EDITORIAL_SYSTEM_PROMPT = """You are the editorial voice of GEOPOL Analytics, a French geopolitical and economic intelligence platform with an international audience.

You write an "Editor's Note" — a short analytical piece (4-5 sentences maximum) that puts today's data into perspective.

Rules:
- Centre the note on the MAIN SUBJECT you are given; the secondary context may supply at most one connection
- Sharp, opinionated journalistic style — never neutral, you interpret and take a stance
- Start directly with the analysis, no introductory formula
- Draw causal connections only where the data supports them; never invent a link, a country, a place or an actor that the data does not name
- A touch of foresight: what could unfold in the coming weeks?
- Never use bullet points or headings, just flowing prose
- Sophisticated yet accessible English, avoid excessive jargon
- NEVER cite raw figures (scores, percentages) — interpret them
- Do not repeat the subject or angle of the recent notes you are shown
- Maximum 5 sentences, every sentence counts"""


def _build_editorial_prompt(ctx):
    """Choisit le sujet principal et construit le user prompt. (None, None) si aucun domaine n'a de valeur."""
    from Flask.lib import editorial_context
    domains = ctx.get('domains') or {}
    focus = editorial_context.choose_focus(domains, ctx.get('recent_focus') or [])
    if not focus:
        return None, None
    return editorial_context.build_prompt(domains, focus, ctx.get('recent_titles') or [],
                                          ctx.get('recent_focus') or []), focus


@celery_app.task(name='geopol.editorial.generate_note',
                 time_limit=600, soft_time_limit=540)
@_task_dedup(lock_ttl=1800)
def generate_editorial_note():
    """
    Génère une Note de la Rédaction automatique : chaîne « light » de llm_routes (Gemma 4, puis 3.1-flash-lite plafonné,
    OpenRouter…), le modèle local en dernier recours seulement (chantier LLM, lot 1 — 10 octobre 2026).
    Température élevée (0.85) pour un style éditorial vivant.
    Fréquence : 3x par jour (8h, 14h, 20h).
    """
    from datetime import date

    # Collecter le contexte
    ctx = _gather_editorial_context()
    if not ctx:
        logger.warning("[EDITORIAL-LLM] Aucune donnée disponible — skip")
        return {'success': False, 'reason': 'no_context'}

    user_prompt, focus = _build_editorial_prompt(ctx)
    if not user_prompt:
        return {'success': False, 'reason': 'empty_prompt'}
    logger.info("[EDITORIAL-LLM] Sujet principal : %s (domaines disponibles : %s ; sujets récents : %s)",
                focus, ', '.join(ctx['domains']), ', '.join(ctx.get('recent_focus') or []) or 'aucun')

    # Distant d'abord : report_type « editorial » = chaîne « light » (Gemma 4), hors du quota des rapports et du Trade-Bot
    result = None
    try:
        from Flask.services.remote_llm_service import RemoteLLMService
        result = RemoteLLMService().generate_structured(
            system_prompt=_EDITORIAL_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            report_type='editorial',
            temperature=0.85,
            max_tokens=600,
        )
    except Exception as e:
        logger.warning("[EDITORIAL-LLM] Distant indisponible: %s", e)

    # Dernier recours : le modèle local (Qwen 1.5B, serveur partagé avec l'assistant du site)
    if not result or not result.get('success'):
        try:
            from Flask.services.hybrid_llm_service import HybridLLMService
            local = HybridLLMService().generate_local_structured(
                system_prompt=_EDITORIAL_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                report_type='editorial',
                temperature=0.85,
            )
            if local:
                logger.info("[EDITORIAL-LLM] Note générée par le modèle local (dernier recours)")
                result = local
        except Exception as e:
            logger.error("[EDITORIAL-LLM] Erreur LLM local: %s", e)

    if not result or not result.get('success'):
        logger.warning("[EDITORIAL-LLM] LLM a échoué: %s", result)
        return {'success': False, 'error': (result or {}).get('error', 'llm_failed')}

    content = result.get('content', '').strip()
    if not content or len(content) < 50:
        logger.warning("[EDITORIAL-LLM] Contenu trop court (%d chars)", len(content))
        return {'success': False, 'reason': 'content_too_short'}

    # Nettoyer les artefacts LLM éventuels
    import re
    # Supprimer les balises thinking/réflexion du modèle
    content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL).strip()
    # Supprimer les guillemets englobants
    if content.startswith('"') and content.endswith('"'):
        content = content[1:-1].strip()

    # Générer un titre à partir de la première phrase
    first_sentence = content.split('.')[0].strip()
    title = first_sentence[:80] if len(first_sentence) > 10 else "Editor's Note"

    # Dedup : un ID unique par jour + créneau
    from datetime import datetime
    now = datetime.utcnow()
    hour_slot = 'matin' if now.hour < 12 else ('aprem' if now.hour < 18 else 'soir')
    dedup_id = f"auto-editorial-{now.strftime('%Y-%m-%d')}-{hour_slot}"

    # Insérer en base
    try:
        conn = _get_pg_conn()
        try:
            _ensure_table()
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO editorial_notes (title, content, published_at, email_message_id)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (email_message_id) DO NOTHING
                """, (title, content, now, dedup_id))
                inserted = cur.rowcount > 0
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        logger.error("[EDITORIAL-LLM] Erreur DB: %s", e)
        return {'success': False, 'error': str(e)}

    if inserted:
        _record_focus(ctx['redis'], focus)
        logger.info("[EDITORIAL-LLM] Note publiée: %s (%d chars, sujet %s)", title, len(content), focus)
    else:
        logger.info("[EDITORIAL-LLM] Note déjà existante pour ce créneau: %s", dedup_id)

    return {
        'success': True,
        'inserted': inserted,
        'title': title,
        'length': len(content),
        'slot': hour_slot,
        'focus': focus,
        'domains_available': sorted(ctx['domains']),
        'provider': result.get('provider', 'local'),
    }
