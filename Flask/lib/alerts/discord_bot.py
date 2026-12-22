"""
Discord Alerter — EMMA Intelligence Platform
Envoie des alertes push Discord depuis l'Omega Engine via Webhook.
Pas de dépendance discord.py — utilise uniquement les webhooks HTTP.

Configuration (.env) :
    DISCORD_WEBHOOK_URL = https://discord.com/api/webhooks/...
    DISCORD_CHANNEL_ID  = (optionnel, pour référence)

Usage :
    discord_alerter.init_app(app)
    discord_alerter.send_alert(decision)   # depuis job_omega_sweep
"""
import json
import logging
import urllib.request
import urllib.error
from datetime import datetime
from typing import Optional

from .alert_evaluator import AlertDecision, TIER_FLASH, TIER_PRIORITY, TIER_ROUTINE, TIER_EMOJI

logger = logging.getLogger(__name__)

# ── Couleurs Discord par tier ─────────────────────────────────────────────────
TIER_COLOR = {
    TIER_FLASH:    0xFF4444,  # rouge
    TIER_PRIORITY: 0xFFB84C,  # orange
    TIER_ROUTINE:  0x44CCFF,  # bleu cyan
}

# Cooldowns identiques à Telegram
from .telegram_bot import COOLDOWN_SECONDS, MAX_PER_HOUR
from datetime import timedelta


class DiscordAlerter:
    """
    Envoie des alertes Discord via Webhook (pas de bot token requis).
    Même logique de cooldown/quota que TelegramAlerter.
    """

    def __init__(self, app=None):
        self._app          = app
        self._webhook_url  = None
        self._enabled      = False
        self._last_sent:   dict = {}
        self._hour_count:  dict = {}
        self._muted_until: Optional[datetime] = None

    def init_app(self, app):
        self._app = app
        with app.app_context():
            self._webhook_url = app.config.get('DISCORD_WEBHOOK_URL')
        if self._webhook_url:
            self._enabled = True
            logger.info('[DISCORD] Activé via webhook')
        else:
            logger.info('[DISCORD] Désactivé (DISCORD_WEBHOOK_URL non défini)')

    # ─── Envoi d'alerte ────────────────────────────────────────────────────

    def send_alert(self, decision: AlertDecision) -> bool:
        if not self._enabled or not decision.should_alert:
            return False
        if self._is_muted():
            return False
        if not self._check_cooldown(decision.tier):
            return False
        if not self._check_hourly_quota(decision.tier):
            return False

        payload = self._build_embed(decision)
        ok      = self._post_webhook(payload)
        if ok:
            now = datetime.utcnow()
            self._last_sent[decision.tier] = now
            self._hour_count.setdefault(decision.tier, []).append(now)
        return ok

    def _build_embed(self, decision: AlertDecision) -> dict:
        emoji = TIER_EMOJI.get(decision.tier, '🔵')
        color = TIER_COLOR.get(decision.tier, 0x44CCFF)
        ts    = datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')

        fields = []
        for line in decision.details.split('\n'):
            if line.startswith('•') and ':' in line:
                name, val = line[1:].split(':', 1)
                fields.append({'name': name.strip(), 'value': val.strip(), 'inline': True})

        return {
            'embeds': [{
                'title':       f'{emoji} EMMA — {decision.tier} : {decision.headline}',
                'description': decision.details,
                'color':       color,
                'fields':      fields[:5],
                'footer':      {'text': f'Source : {decision.source} · EMMA Intelligence'},
                'timestamp':   ts,
            }]
        }

    # ─── Webhook HTTP ──────────────────────────────────────────────────────

    def _post_webhook(self, payload: dict) -> bool:
        if not self._webhook_url:
            return False
        body = json.dumps(payload).encode()
        req  = urllib.request.Request(
            self._webhook_url, data=body,
            headers={'Content-Type': 'application/json', 'User-Agent': 'EMMA/1.0'},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status in (200, 204)
        except urllib.error.HTTPError as e:
            logger.warning('[DISCORD] HTTP %d : %s', e.code, e.read().decode(errors='replace')[:200])
        except Exception as e:
            logger.debug('[DISCORD] webhook error: %s', e)
        return False

    # ─── Cooldowns (réutilisés de telegram_bot) ────────────────────────────

    def _is_muted(self) -> bool:
        return bool(self._muted_until and datetime.utcnow() < self._muted_until)

    def _check_cooldown(self, tier: str) -> bool:
        last = self._last_sent.get(tier)
        if last is None:
            return True
        elapsed  = (datetime.utcnow() - last).total_seconds()
        cooldown = COOLDOWN_SECONDS.get(tier, 3600)
        return elapsed >= cooldown

    def _check_hourly_quota(self, tier: str) -> bool:
        now     = datetime.utcnow()
        cutoff  = now - timedelta(hours=1)
        history = [t for t in self._hour_count.get(tier, []) if t > cutoff]
        self._hour_count[tier] = history
        quota   = MAX_PER_HOUR.get(tier, 2)
        return len(history) < quota

    def mute(self, hours: float = 1.0):
        self._muted_until = datetime.utcnow() + timedelta(hours=hours)

    def unmute(self):
        self._muted_until = None

    @property
    def is_enabled(self) -> bool:
        return self._enabled


# Singleton global
discord_alerter = DiscordAlerter()
