"""
Telegram Alerter — EMMA Intelligence Platform
Envoie des alertes push Telegram depuis l'Omega Engine.
Supporte 3 tiers (FLASH/PRIORITY/ROUTINE), cooldowns, et 9 commandes bot.

Configuration (.env) :
    TELEGRAM_BOT_TOKEN = 123456:ABCdef...
    TELEGRAM_CHAT_ID   = -100123456789  (canal/groupe) ou 123456789 (user)

Usage :
    telegram_alerter.init_app(app)
    telegram_alerter.start_polling()       # thread daemon
    telegram_alerter.send_alert(decision)  # depuis job_omega_sweep
"""
import json
import logging
import os
import socket
import threading
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timedelta
from typing import Optional

from .alert_evaluator import AlertDecision, TIER_FLASH, TIER_PRIORITY, TIER_ROUTINE, TIER_EMOJI

logger = logging.getLogger(__name__)

# Un seul lecteur des commandes pour tous les processus (workers gunicorn et Celery, commandes manuelles) :
# Telegram n'accepte qu'un getUpdates à la fois (les autres reçoivent « Conflict ») ; le verrou Redis expire si son
# porteur meurt
POLLER_KEY = 'telegram:poller'
POLLER_TTL_S = 30
# État « muet » partagé : un /mute reçu par un worker gunicorn doit couper aussi les alertes envoyées par Celery
MUTE_KEY = 'telegram:muted_until'


def _redis():
    try:
        from Flask.utils.redis_cache import redis_conn
        return redis_conn()
    except Exception:
        return None


# ── Cooldowns par tier ────────────────────────────────────────────────────────
COOLDOWN_SECONDS = {
    TIER_FLASH:    5  * 60,   #  5 min
    TIER_PRIORITY: 30 * 60,   # 30 min
    TIER_ROUTINE:  60 * 60,   # 60 min
}
# Max alertes / heure par tier
MAX_PER_HOUR = {
    TIER_FLASH:    6,
    TIER_PRIORITY: 4,
    TIER_ROUTINE:  2,
}

_TG_API = 'https://api.telegram.org/bot{token}/{method}'


class TelegramAlerter:
    """
    Envoie des alertes Telegram et répond aux commandes bot.
    """

    def __init__(self, app=None):
        self._app          = app
        self._token        = None
        self._chat_id      = None
        self._enabled      = False
        self._last_sent:   dict[str, datetime] = {}   # tier → dernière envoi
        self._hour_count:  dict[str, list]     = {}   # tier → [timestamps cette heure]
        self._muted_until: Optional[datetime]  = None
        self._last_update_id: int              = 0
        self._lock = threading.Lock()

    def init_app(self, app):
        self._app = app
        with app.app_context():
            self._token   = app.config.get('TELEGRAM_BOT_TOKEN')
            self._chat_id = app.config.get('TELEGRAM_CHAT_ID')
        if self._token and self._chat_id:
            self._enabled = True
            logger.info('[TELEGRAM] Activé — chat_id=%s', self._chat_id)
        else:
            logger.info('[TELEGRAM] Désactivé (TELEGRAM_BOT_TOKEN ou TELEGRAM_CHAT_ID non définis)')

    # ─── Envoi d'alerte ────────────────────────────────────────────────────

    def send_alert(self, decision: AlertDecision) -> bool:
        """
        Envoie une alerte si les cooldowns et quotas le permettent.
        Retourne True si l'alerte a été envoyée.
        """
        if not self._enabled or not decision.should_alert:
            return False
        if self._is_muted():
            logger.debug('[TELEGRAM] Muet jusqu\'à %s', self._mute_until())
            return False
        if not self._check_cooldown(decision.tier):
            return False
        if not self._check_hourly_quota(decision.tier):
            return False

        text = self._format_alert(decision)
        ok   = self._send_message(text)
        if ok:
            with self._lock:
                now = datetime.utcnow()
                self._last_sent[decision.tier] = now
                self._hour_count.setdefault(decision.tier, []).append(now)
            # Marquer les signaux dans omega_memory pour éviter le re-spam
            self._mark_alerted(decision.signals)
        return ok

    def send_notice(self, text: str) -> bool:
        """Avis en texte brut (sans mise en forme) hors du circuit des alertes OMEGA : ni palier ni quota, mais le
        mode muet est respecté. Retourne True si le message est parti."""
        if not self._enabled or self._is_muted():
            return False
        return self._send_message(text, parse_mode=None)

    def _format_alert(self, decision: AlertDecision) -> str:
        emoji = TIER_EMOJI.get(decision.tier, '🔵')
        ts    = datetime.utcnow().strftime('%Y-%m-%d %H:%MZ')
        lines = [
            f"{emoji} *EMMA — {decision.tier}*",
            f"*{self._escape_md(decision.headline)}*",
            '',
            self._escape_md(decision.details),
            '',
            f"_Source : {decision.source} · {ts}_",
        ]
        return '\n'.join(lines)

    # ─── Commandes bot ─────────────────────────────────────────────────────

    def start_polling(self):
        """Lance le thread de polling des commandes en arrière-plan."""
        if not self._enabled:
            return
        t = threading.Thread(target=self._poll_loop, daemon=True, name='tg-poll')
        t.start()
        logger.info('[TELEGRAM] Polling démarré')

    def _poll_loop(self):
        while True:
            try:
                if self._hold_poller():
                    self._poll_once()
            except Exception as e:
                logger.debug('[TELEGRAM] poll error: %s', e)
            time.sleep(5)

    def _hold_poller(self) -> bool:
        """Vrai si ce processus est le lecteur élu (verrou Redis pris ou renouvelé). Sans Redis : un seul processus
        est supposé (développement local)."""
        rc = _redis()
        if rc is None:
            return True
        me = f'{socket.gethostname()}:{os.getpid()}'
        if rc.set(POLLER_KEY, me, nx=True, ex=POLLER_TTL_S):
            return True
        holder = rc.get(POLLER_KEY)
        holder = holder.decode() if isinstance(holder, bytes) else holder
        if holder == me:
            rc.expire(POLLER_KEY, POLLER_TTL_S)
            return True
        return False

    def _poll_once(self):
        params = {'offset': self._last_update_id + 1, 'timeout': 4, 'limit': 10}
        data   = self._api_call('getUpdates', params)
        if not data or not data.get('ok'):
            return
        for update in data.get('result', []):
            self._last_update_id = max(self._last_update_id, update['update_id'])
            msg = update.get('message') or update.get('edited_message')
            if not msg:
                continue
            # Seul le chat configuré commande le bot : sinon n'importe quel utilisateur de Telegram qui trouve le bot
            # pourrait lancer un sweep (/sweep) ou couper les alertes de tout le monde (/mute 72)
            chat_id = str((msg.get('chat') or {}).get('id', ''))
            if not self._chat_id or chat_id != str(self._chat_id):
                logger.warning('[TELEGRAM] commande ignorée : chat %s non autorisé', chat_id or '?')
                continue
            text = (msg.get('text') or '').strip()
            if text.startswith('/'):
                self._handle_command(text, msg)

    def _handle_command(self, text: str, msg: dict):
        parts = text.split(None, 1)
        cmd   = parts[0].split('@')[0].lower()  # /cmd@BotName → /cmd
        arg   = parts[1] if len(parts) > 1 else ''

        handlers = {
            '/brief':    self._cmd_brief,
            '/status':   self._cmd_status,
            '/sweep':    self._cmd_sweep,
            '/alerts':   self._cmd_alerts,
            '/signals':  self._cmd_signals,
            '/portfolio':self._cmd_portfolio,
            '/mute':     lambda a: self._cmd_mute(a),
            '/unmute':   lambda a: self._cmd_unmute(),
            '/help':     lambda a: self._cmd_help(),
        }
        handler = handlers.get(cmd)
        if handler:
            try:
                reply = handler(arg)
            except Exception as e:
                reply = f'⚠ Erreur : {e}'
            if reply:
                self._send_message(reply)
        else:
            self._send_message(f'Commande inconnue : {cmd}\nTape /help pour la liste.')

    # ─── Handlers commandes ────────────────────────────────────────────────

    def _cmd_brief(self, _) -> str:
        """Briefing IA depuis le snapshot Omega actuel."""
        try:
            from Flask.lib.omega_memory import omega_memory
            runs = omega_memory.get_last_n_runs(1)
            if not runs:
                return '📋 Aucun snapshot disponible — attendre le prochain sweep.'
            snap = runs[0].get('snapshot', {})
            # Essai LLM
            if self._app:
                with self._app.app_context():
                    try:
                        from Flask.services.remote_llm_service import RemoteLLMService
                        llm = RemoteLLMService()
                        if llm.is_available():
                            snap_txt = '\n'.join(
                                f'{k}: {v}' for k, v in snap.items()
                                if not k.startswith('_') and v is not None
                            )
                            brief = llm.generate(
                                f'Briefing OSINT en 3-4 phrases courtes sur ces métriques :\n{snap_txt}',
                                max_tokens=250, temperature=0.3, timeout=15,
                            )
                            if brief:
                                return f'📋 *BRIEF IA*\n\n{brief}'
                    except Exception:
                        pass
            # Fallback textuel
            lines = ['📋 *SNAPSHOT EMMA*\n']
            for k, v in snap.items():
                if not k.startswith('_') and v is not None:
                    lines.append(f'• {k}: `{v}`')
            return '\n'.join(lines[:20])
        except Exception as e:
            return f'⚠ Erreur brief : {e}'

    def _cmd_status(self, _) -> str:
        """Statut des sources et métriques clés."""
        try:
            from Flask.lib.omega_memory import omega_memory
            stats = omega_memory.get_stats()
            runs  = omega_memory.get_last_n_runs(1)
            last  = runs[0] if runs else {}
            snap  = last.get('snapshot', {})
            lines = [
                '📊 *STATUT EMMA*\n',
                f'🔁 Hot runs : `{stats.get("hot_runs", 0)}`',
                f'📁 Archives : `{stats.get("cold_files", 0)}` fichiers',
                f'⚠ Signaux suivis : `{stats.get("alerted_signals", 0)}`',
                f'🕐 Dernier sweep : `{stats.get("last_run", "—")}`',
                '',
                '*Métriques clés :*',
            ]
            for k in ('vix', 'wti', 'conflict_events', 'weak_signals', 'news_count', 'sdr_online'):
                if k in snap:
                    lines.append(f'• {k}: `{snap[k]}`')
            until = self._mute_until()
            muted_str = (f'🔇 Muet jusqu\'à {until.strftime("%H:%MZ")}'
                         if self._is_muted() else '🔔 Alertes actives')
            lines.append(f'\n{muted_str}')
            return '\n'.join(lines)
        except Exception as e:
            return f'⚠ Erreur status : {e}'

    def _cmd_sweep(self, _) -> str:
        """Déclenche un sweep manuel."""
        def _run():
            try:
                if self._app:
                    with self._app.app_context():
                        from Flask.lib.omega_collector import omega_collector
                        result = omega_collector.run_sweep()
                        from Flask.modules.core.omega_routes import notify_sse_clients
                        notify_sse_clients(result)
                        self._send_message(
                            f'✅ Sweep terminé — direction: `{result.get("direction","?")}` '
                            f'critical: `{result.get("critical_count",0)}`'
                        )
            except Exception as e:
                self._send_message(f'⚠ Sweep error : {e}')
        threading.Thread(target=_run, daemon=True).start()
        return '⟳ Sweep Omega lancé en arrière-plan…'

    def _cmd_alerts(self, _) -> str:
        """5 dernières alertes Omega."""
        try:
            from Flask.lib.omega_memory import omega_memory
            runs = omega_memory.get_last_n_runs(3)
            lines = ['🔔 *DERNIERS SWEEPS*\n']
            for r in runs[-3:]:
                d = r.get('delta') or {}
                ts = r.get('timestamp', '')[:16]
                dir_ = d.get('direction', 'STABLE')
                nc   = d.get('critical_count', 0)
                nh   = d.get('high_count', 0)
                lines.append(f'`{ts}` — {dir_} | C:{nc} H:{nh}')
            return '\n'.join(lines) if len(lines) > 1 else 'Aucun historique disponible.'
        except Exception as e:
            return f'⚠ Erreur alerts : {e}'

    def _cmd_signals(self, _) -> str:
        """Top signaux faibles actifs."""
        try:
            if not self._app:
                return '⚠ App non disponible'
            with self._app.app_context():
                import sqlite3, os
                db_path = os.path.join(self._app.instance_path, 'rss_analyzer.db')
                if not os.path.exists(db_path):
                    return 'Base RSS non disponible'
                conn = sqlite3.connect(db_path)
                rows = conn.execute(
                    "SELECT signal_type, severity, score FROM weak_indicators "
                    "WHERE status='active' ORDER BY score DESC LIMIT 5"
                ).fetchall()
                conn.close()
                if not rows:
                    return '✅ Aucun signal faible actif'
                lines = ['📡 *TOP SIGNAUX FAIBLES*\n']
                for r in rows:
                    lines.append(f'• {r[0]} — {r[1]} (score: {r[2]:.2f})')
                return '\n'.join(lines)
        except Exception as e:
            return f'⚠ Erreur signals : {e}'

    def _cmd_portfolio(self, _) -> str:
        """Marchés et deltas depuis le dernier snapshot."""
        try:
            from Flask.lib.omega_memory import omega_memory
            runs = omega_memory.get_last_n_runs(1)
            if not runs:
                return '📈 Pas de snapshot disponible'
            snap = runs[0].get('snapshot', {})
            keys = ('vix', 'wti', 'brent', 'natgas', 'gold', 'btc', '10y_yield')
            lines = ['📈 *MARCHÉS*\n']
            for k in keys:
                if k in snap:
                    lines.append(f'• {k.upper()}: `{snap[k]}`')
            return '\n'.join(lines) if len(lines) > 1 else 'Données indisponibles'
        except Exception as e:
            return f'⚠ Erreur portfolio : {e}'

    def _cmd_mute(self, arg: str) -> str:
        """Silencer les alertes pour N heures."""
        try:
            hours = float(arg.strip()) if arg.strip() else 1.0
            hours = max(0.1, min(hours, 72))
            self._muted_until = datetime.utcnow() + timedelta(hours=hours)
            rc = _redis()
            if rc is not None:                       # partagé avec les autres processus, expire de lui-même
                rc.setex(MUTE_KEY, int(hours * 3600), self._muted_until.isoformat())
            return f'🔇 Alertes silencées pour {hours:.1f}h (jusqu\'à {self._muted_until.strftime("%H:%MZ")})'
        except ValueError:
            return '⚠ Usage : /mute [heures]  ex: /mute 2'

    def _cmd_unmute(self) -> str:
        self._muted_until = None
        rc = _redis()
        if rc is not None:
            rc.delete(MUTE_KEY)
        return '🔔 Alertes réactivées'

    def _cmd_help(self) -> str:
        return (
            '🤖 *EMMA Bot — Commandes*\n\n'
            '/brief — Briefing IA du snapshot actuel\n'
            '/status — Statut sources + métriques\n'
            '/sweep — Déclencher un sweep manuel\n'
            '/alerts — 3 derniers sweeps\n'
            '/signals — Top signaux faibles actifs\n'
            '/portfolio — Marchés (VIX, WTI, or, BTC…)\n'
            '/mute [Nh] — Silencer N heures\n'
            '/unmute — Réactiver les alertes\n'
            '/help — Cette aide'
        )

    # ─── Cooldowns & quotas ────────────────────────────────────────────────

    def _mute_until(self) -> Optional[datetime]:
        """Fin du silence, lue dans Redis (partagée entre processus) ; mémoire locale sans Redis."""
        rc = _redis()
        if rc is not None:
            raw = rc.get(MUTE_KEY)
            raw = raw.decode() if isinstance(raw, bytes) else raw
            try:
                return datetime.fromisoformat(raw) if raw else None
            except ValueError:
                return None
        return self._muted_until

    def _is_muted(self) -> bool:
        until = self._mute_until()
        return bool(until and datetime.utcnow() < until)

    def _check_cooldown(self, tier: str) -> bool:
        last = self._last_sent.get(tier)
        if last is None:
            return True
        elapsed = (datetime.utcnow() - last).total_seconds()
        cooldown = COOLDOWN_SECONDS.get(tier, 3600)
        if elapsed < cooldown:
            logger.debug('[TELEGRAM] Cooldown %s : %.0fs restantes', tier, cooldown - elapsed)
            return False
        return True

    def _check_hourly_quota(self, tier: str) -> bool:
        now      = datetime.utcnow()
        cutoff   = now - timedelta(hours=1)
        history  = [t for t in self._hour_count.get(tier, []) if t > cutoff]
        self._hour_count[tier] = history
        quota    = MAX_PER_HOUR.get(tier, 2)
        if len(history) >= quota:
            logger.debug('[TELEGRAM] Quota horaire %s atteint (%d/%d)', tier, len(history), quota)
            return False
        return True

    # ─── API Telegram ──────────────────────────────────────────────────────

    def _send_message(self, text: str, parse_mode: Optional[str] = 'Markdown') -> bool:
        """Envoie un message au chat configuré."""
        if not self._token or not self._chat_id:
            return False
        params = {
            'chat_id':    str(self._chat_id),
            'text':       text[:4096],  # limite Telegram
        }
        if parse_mode:
            params['parse_mode'] = parse_mode
        data = self._api_call('sendMessage', params)
        ok   = bool(data and data.get('ok'))
        if not ok:
            logger.warning('[TELEGRAM] sendMessage échoué : %s', data)
        return ok

    def _api_call(self, method: str, params: dict) -> Optional[dict]:
        """Appel HTTP à l'API Telegram Bot (pas de dépendance python-telegram-bot)."""
        if not self._token:
            return None
        url  = _TG_API.format(token=self._token, method=method)
        body = json.dumps(params).encode()
        req  = urllib.request.Request(
            url, data=body,
            headers={'Content-Type': 'application/json', 'User-Agent': 'EMMA/1.0'},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            body_err = e.read().decode(errors='replace')
            logger.debug('[TELEGRAM] HTTP %d : %s', e.code, body_err[:200])
        except Exception as e:
            logger.debug('[TELEGRAM] API error: %s', e)
        return None

    @staticmethod
    def _escape_md(text: str) -> str:
        """Échappe les caractères spéciaux Markdown Telegram (v1)."""
        for c in ('_', '*', '`', '['):
            text = text.replace(c, '\\' + c)
        return text

    # ─── Helpers ───────────────────────────────────────────────────────────

    def _mark_alerted(self, signal_keys: list):
        try:
            from Flask.lib.omega_memory import omega_memory
            for key in signal_keys:
                omega_memory.mark_signal_alerted(key)
        except Exception:
            pass

    @property
    def is_enabled(self) -> bool:
        return self._enabled


# Singleton global
telegram_alerter = TelegramAlerter()
