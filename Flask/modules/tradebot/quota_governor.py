"""
Trade-Bot P0 — Gouverneur de quotas API (Redis Atomique).

Budget à jetons par fournisseur (token bucket, recharge continue) — stocké dans Redis.
Chaque tâche d'ingestion passe par may_call() avant un appel externe.
Mode dégradé explicite : budget épuisé = appel reporté, jamais de valeur inventée.

Suivi LLM séparé : consommation atomique quotidienne (INCR + check) avec tracking par type.
Multi-worker safe : tous les workers partagent le même bucket Redis via Lua.
"""

import json
import logging
import time
from dataclasses import dataclass
from typing import Dict, Optional

from .config import LLM_DAILY_BUDGET

logger = logging.getLogger(__name__)


# ── Scripts Lua atomiques ─────────────────────────────────────────────────────

# Token Bucket Redis — recharge continue + consommation atomique
# KEYS[1] = bucket_key, ARGV[1] = capacity, ARGV[2] = rate_per_sec, ARGV[3] = now, ARGV[4] = cost
LUA_TOKEN_BUCKET = """
local bucket_key = KEYS[1]
local capacity = tonumber(ARGV[1])
local rate_per_sec = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])

local b = redis.call('HMGET', bucket_key, 'tokens', 'ts')
local tokens = tonumber(b[1])
local ts = tonumber(b[2])

if tokens == nil then
    tokens = capacity
    ts = now
end

local elapsed = math.max(0, now - ts)
tokens = math.min(capacity, tokens + elapsed * rate_per_sec)

local ok = 0
if tokens >= cost then
    tokens = tokens - cost
    ok = 1
end

redis.call('HMSET', bucket_key, 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', bucket_key, 3600)
return {ok, tokens}
"""

# LLM Budget — consommation atomique quotidienne (INCR + check en une opération)
# KEYS[1] = budget_key, ARGV[1] = max_calls, ARGV[2] = today_date, ARGV[3] = call_type
LUA_LLM_CONSUME = """
local budget_key = KEYS[1]
local max_calls = tonumber(ARGV[1])
local today = ARGV[2]
local call_type = ARGV[3]

local state = redis.call('HMGET', budget_key, 'calls', 'date', 'by_type')
local calls = tonumber(state[1])
local date = state[2]
local by_type_json = state[3]

if calls == nil then
    calls = 0
end

if date ~= today then
    calls = 0
    by_type_json = '{}'
end

local by_type = cjson.decode(by_type_json)

if calls >= max_calls then
    return {0, calls, cjson.encode(by_type)}
end

calls = calls + 1
by_type[call_type] = (by_type[call_type] or 0) + 1

redis.call('HMSET', budget_key, 'calls', calls, 'date', today, 'by_type', cjson.encode(by_type))
redis.call('EXPIRE', budget_key, 86400)
return {1, calls, cjson.encode(by_type)}
"""

# LLM Budget — lecture seule (pour stats/dashboard)
LUA_LLM_GET = """
local budget_key = KEYS[1]
local today = ARGV[1]

local state = redis.call('HMGET', budget_key, 'calls', 'date', 'by_type')
local calls = tonumber(state[1]) or 0
local date = state[2] or ''
local by_type_json = state[3] or '{}'

if date ~= today then
    calls = 0
    by_type_json = '{}'
end

return {calls, by_type_json}
"""


@dataclass(frozen=True)
class ProviderBudgetConfig:
    """Configuration statique d'un budget fournisseur (free tier réels)."""
    name: str
    capacity: int       # appels autorisés par fenêtre
    window_s: int       # durée de la fenêtre (ex: 86400 = /jour)


# ── Budgets déclarés (quotas gratuits réels) ──────────────────────────────────
# yfinance : pas de quota formel mais 2000/jour = raisonnable
# FRED : 1000/jour avec clé API
# ACLED : 500/jour (academic access)
# GDELT : pas de quota formel, 1000/jour par prudence
# Comtrade : 100/heure (tier gratuit)
# Alpha Vantage : 25/jour (tier gratuit 5/min)
# Recherche de Yahoo (yf.Search, recherche de tickers des visiteurs) : 500/jour, budget à part pour que des recherches
# ne prennent jamais les appels de la collecte des cours (addendum 121) ; réponses gardées 6 h par requête

BUDGET_CONFIGS: Dict[str, ProviderBudgetConfig] = {
    'yfinance':       ProviderBudgetConfig('yfinance',       capacity=2000, window_s=86400),
    'fred':           ProviderBudgetConfig('fred',           capacity=1000, window_s=86400),
    'acled':          ProviderBudgetConfig('acled',          capacity=500,  window_s=86400),
    'gdelt':          ProviderBudgetConfig('gdelt',          capacity=1000, window_s=86400),
    'comtrade':       ProviderBudgetConfig('comtrade',       capacity=100,  window_s=3600),
    'alpha_vantage':  ProviderBudgetConfig('alpha_vantage',  capacity=25,   window_s=86400),
    'yahoo_search':   ProviderBudgetConfig('yahoo_search',   capacity=500,  window_s=86400),
}


class QuotaGovernor:
    """
    Gouverneur de quotas multi-worker safe via Redis Lua.

    Usage:
        from Flask.utils.redis_cache import redis_conn
        from .quota_governor import QuotaGovernor

        rc = redis_conn()
        gov = QuotaGovernor(rc)

        if gov.may_call('yfinance'):
            # appel API autorisé
            data = fetch_yfinance(...)
    """

    def __init__(self, rc):
        self._rc = rc
        self._bucket_sha = None
        self._llm_consume_sha = None
        self._llm_get_sha = None

        if rc:
            try:
                self._bucket_sha = rc.script_load(LUA_TOKEN_BUCKET)
                self._llm_consume_sha = rc.script_load(LUA_LLM_CONSUME)
                self._llm_get_sha = rc.script_load(LUA_LLM_GET)
                logger.debug("[QUOTA] Scripts Lua chargés: bucket=%s, llm_consume=%s, llm_get=%s",
                             self._bucket_sha[:8] if self._bucket_sha else None,
                             self._llm_consume_sha[:8] if self._llm_consume_sha else None,
                             self._llm_get_sha[:8] if self._llm_get_sha else None)
            except Exception as e:
                logger.warning("[QUOTA] Échec chargement scripts Lua: %s", e)

    # ── API principale : point d'entrée unique pour TOUS les appels externes ─────

    def may_call(self, provider: str, critical: bool = False, cost: int = 1) -> bool:
        """
        Vérifie et consomme le budget pour un fournisseur.

        Args:
            provider: nom du fournisseur (clé de BUDGET_CONFIGS)
            critical: si True, autorise même si budget épuisé (avec log WARNING)
            coût: nombre de jetons à consommer (défaut 1)

        Returns:
            True si l'appel est autorisé
        """
        if not self._rc or not self._bucket_sha:
            return True  # Redis indisponible = fail-open

        cfg = BUDGET_CONFIGS.get(provider)
        if not cfg:
            return True  # fournisseur non gouverné = pas de limite

        key = f'tradebot:quota:{provider}'
        rate_per_sec = cfg.capacity / cfg.window_s
        now = time.time()

        try:
            result = self._rc.evalsha(
                self._bucket_sha, 1, key,
                cfg.capacity, rate_per_sec, now, cost
            )
            ok = bool(result[0])
            tokens_remaining = float(result[1])

            if not ok:
                if critical:
                    logger.warning(
                        '[QUOTA] %s épuisé sur appel CRITIQUE — appel forcé (remaining=%.1f)',
                        provider, tokens_remaining
                    )
                    return True
                logger.info(
                    '[QUOTA] %s épuisé (remaining=%.1f, capacity=%d/%ds) — appel reporté',
                    provider, tokens_remaining, cfg.capacity, cfg.window_s
                )
                return False

            return True

        except Exception as e:
            logger.warning("[QUOTA] Erreur evalsha %s (fail-open): %s", provider, e)
            return True  # fail-open en cas d'erreur Redis

    # ── LLM Budget — consommation atomique ─────────────────────────────────────

    def try_consume_llm(self, call_type: str = 'analysis') -> bool:
        """
        Tente de consommer un slot LLM du budget quotidien (max 12/jour).
        Opération atomique : INCR + check en un seul appel Redis Lua.

        Args:
            call_type: 'analysis' | 'rebuttal' | 'other'

        Returns:
            True si le budget LLM permet l'appel
        """
        if not self._rc or not self._llm_consume_sha:
            return True  # fail-open

        today = time.strftime('%Y-%m-%d')
        max_calls = LLM_DAILY_BUDGET

        try:
            result = self._rc.evalsha(
                self._llm_consume_sha, 1,
                'tradebot:llm_budget',
                max_calls, today, call_type
            )
            ok = bool(result[0])
            calls_used = int(result[1])

            if not ok:
                logger.warning(
                    '[QUOTA] LLM budget épuisé (%d/%d) — type=%s',
                    calls_used, max_calls, call_type
                )
                return False

            logger.debug('[QUOTA] LLM budget consommé: %d/%d (type=%s)', calls_used, max_calls, call_type)
            return True

        except Exception as e:
            logger.warning("[QUOTA] LLM try_consume erreur (fail-open): %s", e)
            return True

    def get_llm_stats(self) -> dict:
        """Lit les stats LLM budget depuis Redis (lecture seule)."""
        if not self._rc or not self._llm_get_sha:
            return {'max_calls': LLM_DAILY_BUDGET, 'calls_today': 0, 'by_type': {}, 'headroom': 1.0, 'date': time.strftime('%Y-%m-%d')}

        today = time.strftime('%Y-%m-%d')
        try:
            result = self._rc.evalsha(self._llm_get_sha, 1, 'tradebot:llm_budget', today)
            calls = int(result[0])
            by_type = json.loads(result[1]) if result[1] else {}
            max_calls = LLM_DAILY_BUDGET

            return {
                'max_calls': max_calls,
                'calls_today': calls,
                'by_type': by_type,
                'headroom': round(max(0.0, 1.0 - calls / max_calls), 3),
                'date': today,
            }
        except Exception as e:
            logger.debug("[QUOTA] LLM get stats error: %s", e)
            return {'max_calls': LLM_DAILY_BUDGET, 'calls_today': 0, 'by_type': {}, 'headroom': 1.0, 'date': today}

    # ── Observabilité ──────────────────────────────────────────────────────────

    def get_all_stats(self) -> Dict[str, dict]:
        """Stats de tous les budgets fournisseurs (pour dashboard/monitoring)."""
        stats = {}
        if not self._rc:
            return {name: {'error': 'redis_unavailable'} for name in BUDGET_CONFIGS}

        for name, cfg in BUDGET_CONFIGS.items():
            key = f'tradebot:quota:{name}'
            try:
                data = self._rc.hmget(key, 'tokens', 'ts')
                tokens = float(data[0]) if data[0] else float(cfg.capacity)
                ts = float(data[1]) if data[1] else time.time()
                rate = cfg.capacity / cfg.window_s
                elapsed = max(0, time.time() - ts)
                current_tokens = min(cfg.capacity, tokens + elapsed * rate)

                stats[name] = {
                    'name': name,
                    'capacity': cfg.capacity,
                    'window_s': cfg.window_s,
                    'tokens_remaining': round(current_tokens, 1),
                    'headroom': round(current_tokens / cfg.capacity, 3) if cfg.capacity > 0 else 0,
                    'rate_per_sec': round(rate, 6),
                }
            except Exception as e:
                stats[name] = {'name': name, 'error': str(e)}

        # Ajouter stats LLM
        stats['llm'] = self.get_llm_stats()
        return stats


# ── Instance globale paresseuse (pour compatibilité code existant) ────────────

_governor_instance: Optional[QuotaGovernor] = None


def _get_governor() -> QuotaGovernor:
    """Retourne l'instance globale, la crée si nécessaire."""
    global _governor_instance
    if _governor_instance is None:
        try:
            from Flask.utils.redis_cache import redis_conn
            _governor_instance = QuotaGovernor(redis_conn())
        except Exception:
            _governor_instance = QuotaGovernor(None)
    return _governor_instance


def may_call(provider: str, critical: bool = False) -> bool:
    """
    API de compatibilité — point d'entrée unique historique.
    Toute tâche d'ingestion DOIT passer par ici avant un appel externe.

    Args:
        provider: nom du fournisseur (clé de BUDGET_CONFIGS)
        critical: si True, autorise même si budget épuisé (avec log WARNING)

    Returns:
        True si l'appel est autorisé
    """
    return _get_governor().may_call(provider, critical)


def get_all_stats() -> Dict[str, dict]:
    """Stats de tous les budgets (pour dashboard/monitoring). API compat."""
    return _get_governor().get_all_stats()


# ── Classe LLMBudget — API de compatibilité pour code existant ────────────────

class LLMBudget:
    """
    Wrapper de compatibilité pour l'ancien code utilisant LLMBudget.can_call()/record_call().

    ATTENTION: L'ancienne API n'est PAS atomique (TOCTOU).
    Nouveau code DOIT utiliser QuotaGovernor.try_consume_llm() directement.
    """

    DEFAULT_MAX_CALLS = 12
    REDIS_KEY = 'tradebot:llm_budget'

    def __init__(self, rc=None, max_calls: int = None):
        self._rc = rc
        self._max_calls = max_calls or self.DEFAULT_MAX_CALLS
        self._gov = QuotaGovernor(rc) if rc else None

    def can_call(self) -> bool:
        """Vérifie si le budget LLM quotidien est disponible (NON ATOMIQUE - legacy)."""
        if self._gov:
            return self._gov.try_consume_llm('analysis')
        # Fallback legacy si pas de governor
        return self._legacy_can_call()

    def record_call(self, call_type: str = 'analysis', tokens_used: int = 0):
        """Enregistre un appel LLM (legacy - utilise try_consume_llm atomique)."""
        if self._gov:
            self._gov.try_consume_llm(call_type)
        else:
            self._legacy_record_call(call_type, tokens_used)

    @property
    def calls_today(self) -> int:
        if self._gov:
            return self._gov.get_llm_stats().get('calls_today', 0)
        return self._legacy_get_state()['calls']

    @property
    def headroom(self) -> float:
        if self._gov:
            return self._gov.get_llm_stats().get('headroom', 1.0)
        state = self._legacy_get_state()
        return max(0.0, 1.0 - state['calls'] / self._max_calls)

    def stats(self) -> dict:
        if self._gov:
            return self._gov.get_llm_stats()
        state = self._legacy_get_state()
        return {
            'max_calls': self._max_calls,
            'calls_today': state['calls'],
            'by_type': state.get('by_type', {}),
            'total_tokens': state.get('total_tokens', 0),
            'headroom': round(self.headroom, 3),
            'date': state.get('date', ''),
        }

    # ── Legacy fallbacks (si Redis indisponible) ──────────────────────────────

    def _legacy_get_state(self) -> dict:
        if not self._rc:
            return {'calls': 0, 'by_type': {}, 'date': '', 'total_tokens': 0}
        raw = self._rc.get(self.REDIS_KEY)
        if raw:
            try:
                state = json.loads(raw)
                today = time.strftime('%Y-%m-%d')
                if state.get('date') == today:
                    return state
            except (json.JSONDecodeError, TypeError):
                pass
        return {'calls': 0, 'by_type': {}, 'date': time.strftime('%Y-%m-%d'), 'total_tokens': 0}

    def _legacy_can_call(self) -> bool:
        state = self._legacy_get_state()
        return state['calls'] < self._max_calls

    def _legacy_record_call(self, call_type: str = 'analysis', tokens_used: int = 0):
        state = self._legacy_get_state()
        state['calls'] += 1
        by_type = state.get('by_type', {})
        by_type[call_type] = by_type.get(call_type, 0) + 1
        state['by_type'] = by_type
        if tokens_used:
            state['total_tokens'] = state.get('total_tokens', 0) + tokens_used
        if self._rc:
            self._rc.setex(self.REDIS_KEY, 86400, json.dumps(state, default=str, ensure_ascii=False))