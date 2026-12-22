"""
Flask/services/llm_routes.py
Aiguillage des appels Gemini par usage (chantier LLM, lot 1, 10 octobre 2026).

Pourquoi. La clé Google AI Studio ouvre plusieurs modèles, et chacun a SON quota gratuit (relevé AI Studio du 9 octobre 2026) :
    gemma-4-26b-a4b-it, gemma-4-31b-it     14 400 requêtes/jour, 30/min, 16 000 jetons d'entrée/min
    gemini-3.5-flash-lite, 3.1-flash-lite     500 requêtes/jour, 15/min, 250 000 jetons/min
    gemini-3.x-flash                           20 requêtes/jour,  5/min
Jusqu'ici presque tout partait sur gemini-3.5-flash-lite : les rapports et le Trade-Bot, mais aussi les petits appels fréquents —
briefs DS_Agent (toutes les 10 min dès que le modèle local échouait), validation du détecteur d'événements (48 fois par jour),
Oracle, notes éditoriales, digest, traductions. Chaque petit appel était une requête de moins pour un rapport.

Règle. Chaque usage a une chaîne de modèles, essayés dans l'ordre :
    reserved      rapports, Trade-Bot, Investo-Meter et tout appel non listé : modèle configuré (3.5-flash-lite), puis 3.1-flash-lite
    light         petits appels fréquents : Gemma 4 26B-A4B, puis 3.1-flash-lite sous plafond journalier (Gemma 4 31B retiré le
                  10 octobre : erreur 500, réponse en 29 s, puis délai dépassé, sur ses trois premiers appels réels)
    translation   traductions : 3.1-flash-lite puis 3.5-flash-lite (Gemma exclu : une traduction dépasse ses 16 000 jetons/min)
On passe au modèle suivant sur quota (429), modèle absent (404), surcharge ou panne (5xx, délai dépassé, réponse vide), et sur
requête refusée (400) par Gemma seulement : le refus peut tenir à la famille de modèles, alors qu'un 400 sur un Flash Lite tient au
prompt et se reproduirait sur son frère.

Limiteur local, par modèle : fenêtre glissante de 60 s dans Redis (requêtes ET jetons d'entrée estimés), à 80 % des limites
publiées. Marge pour les appels directs pas encore aiguillés (chat OMEGA, retiré au lot 2) et pour le décalage entre notre
fenêtre et celle de Google. Un prompt plus gros que le débit de jetons d'un modèle ne lui est jamais envoyé : on passe au suivant.

Plafond journalier des petits appels sur un modèle à 500 requêtes/jour : 150. Demande à plein régime si Gemma tombe toute une
journée : 144 briefs DS_Agent + 8 cycles Celery + 48 validations + 12 Oracle + 3 notes + 1 digest ≈ 216. Le plafond garde au moins
350 requêtes de 3.1-flash-lite pour les rapports (modèle frère) et les traductions. Valeur de sécurité, à réajuster après une
semaine de mesures (`python -m Flask.services.llm_usage --days 7`).

Surcharges (identifiants séparés par des virgules) : LLM_ROUTE_LIGHT, LLM_ROUTE_TRANSLATION, LLM_ROUTE_RESERVED ;
GEMINI_FALLBACK_MODELS garde son rôle (modèles frères de « reserved ») ; LLM_LIGHT_DAILY_CAP pour le plafond.

Aucune exception de comptage ou de limiteur ne sort d'ici : Redis injoignable = pas de limite locale, comme avant.
"""

import logging
import os
import random
import re
import time
from typing import Dict, Iterable, Optional, Tuple

import requests

try:
    from Flask.services import llm_usage
except ImportError:                                  # exécution depuis le dossier Flask/
    from services import llm_usage

logger = logging.getLogger(__name__)

BASE_URL = 'https://generativelanguage.googleapis.com/v1beta'

# ── Chaînes par usage ────────────────────────────────────────────────────────────────────────────────────────────
RESERVED, LIGHT, TRANSLATION = 'reserved', 'light', 'translation'
ROUTES: Dict[str, Tuple[str, ...]] = {
    RESERVED: ('gemini-3.5-flash-lite', 'gemini-3.1-flash-lite'),
    LIGHT: ('gemma-4-26b-a4b-it', 'gemini-3.1-flash-lite'),
    TRANSLATION: ('gemini-3.1-flash-lite', 'gemini-3.5-flash-lite'),
}
# Origine d'un appel (report_type de RemoteLLMService, ou `origin` du compteur llm_usage) → usage. Toute origine absente = reserved.
ORIGIN_USAGE: Dict[str, str] = {
    'ds_agent_brief': LIGHT,       # brief bilingue de 8 phrases, DS_Agent (démon toutes les 10 min + cycle Celery toutes les 3 h)
    'event_detector': LIGHT,       # validation JSON de quelques candidats, toutes les 45 min
    'oracle': LIGHT,               # 3 scénarios JSON, toutes les 2 h
    'editorial': LIGHT,            # note de la rédaction, 3 par jour
    'digest': LIGHT,               # digest OMEGA quotidien, 5 à 8 phrases
    'translation': TRANSLATION,
}

# ── Limites publiées (relevé AI Studio du 9 octobre 2026) : (motif du modèle, requêtes/min, jetons d'entrée/min) ─────
# Premier motif trouvé dans l'identifiant ; None = limite non publiée, non appliquée.
PUBLISHED_LIMITS = (
    ('gemma-4', 30, 16_000),
    ('flash-lite', 15, 250_000),
    ('flash', 5, None),
    ('gemini', 5, None),           # Gemini inconnu : la limite la plus basse de la famille
)
LOCAL_SHARE = 0.8
WINDOW_SECONDS = 60
RPM_KEY = 'llm:rpm:{model}'

LIGHT_DAILY_CAP_DEFAULT = 150
SCARCE_DAILY_LIMIT = 500           # un modèle à 500 requêtes/jour ou moins est « rare » : les petits appels y sont plafonnés

RETRYABLE_STATUS = (404, 408, 429, 500, 502, 503, 504)

# Gemma 4 (journal du démon, 24 h au 15 octobre 2026 : 67 échecs) : 79 % de « 500 Internal error encountered », 19 % de délais de 30 s
# dépassés, 1 « 503 high demand ». Les 500 et 503 reviennent vite et ne coûtent presque rien sur un quota de 14 400 requêtes/jour : une
# seule reprise du même modèle, après une courte pause, avant de passer au suivant. Un délai dépassé n'est pas repris (le temps
# manquerait au modèle suivant), mais borné plus court pour Gemma, qui répond d'ordinaire en 3 à 4 s. Les journaux disent si la reprise
# réussit (« réponse obtenue à la reprise »).
GEMMA_RETRY_STATUS = (500, 503)
GEMMA_RETRY_PAUSE = 1.5
GEMMA_TIMEOUT_DEFAULT = 20.0


class GeminiHTTPError(requests.exceptions.HTTPError):
    """Erreur de l'API native. Le message commence par le code HTTP (« 429 … ») : les replis existants le lisent dans le texte."""

    def __init__(self, status: int, model: str, message: str = '', response=None):
        self.status = int(status)
        self.model = model
        super().__init__(f'{self.status} {model}: {message}'.strip(), response=response)


class LLMRouteError(RuntimeError):
    """Tous les modèles de la chaîne ont échoué ou ont été écartés ; le message les liste."""


# ── Aiguillage ───────────────────────────────────────────────────────────────────────────────────────────────────

def is_gemma(model: str) -> bool:
    return 'gemma' in (model or '').lower()


def usage_of(origin: Optional[str]) -> str:
    return ORIGIN_USAGE.get(str(origin or '').strip(), RESERVED)


def _env_models(name: str) -> Tuple[str, ...]:
    raw = os.environ.get(name, '').strip()
    return tuple(m.strip() for m in raw.split(',') if m.strip())


def chain(usage: str) -> Tuple[str, ...]:
    """Modèles de l'usage, dans l'ordre d'essai. Surcharge : LLM_ROUTE_<USAGE> ; pour reserved, GEMINI_FALLBACK_MODELS remplace
    les modèles frères (comportement historique de RemoteLLMService)."""
    usage = usage if usage in ROUTES else RESERVED
    override = _env_models(f'LLM_ROUTE_{usage.upper()}')
    if override:
        return override
    models = ROUTES[usage]
    if usage == RESERVED:
        siblings = _env_models('GEMINI_FALLBACK_MODELS')
        if siblings:
            models = (models[0],) + tuple(m for m in siblings if m != models[0])
    return models


def estimate_tokens(text: str) -> int:
    """Même estimation que RemoteLLMService.estimate_prompt_tokens : 3,2 caractères par jeton, plus les consignes du format."""
    return int(len(text or '') / 3.2) + 200


def local_limits(model: str) -> Tuple[Optional[int], Optional[int]]:
    """(requêtes/min, jetons d'entrée/min) appliqués localement à ce modèle ; (None, None) = pas de limite connue."""
    mid = (model or '').lower()
    for pattern, rpm, tpm in PUBLISHED_LIMITS:
        if pattern in mid:
            return (max(1, int(rpm * LOCAL_SHARE)) if rpm else None,
                    int(tpm * LOCAL_SHARE) if tpm else None)
    return None, None


def light_daily_cap() -> int:
    try:
        return max(0, int(os.environ.get('LLM_LIGHT_DAILY_CAP', LIGHT_DAILY_CAP_DEFAULT)))
    except ValueError:
        return LIGHT_DAILY_CAP_DEFAULT


def _is_scarce(model: str) -> bool:
    limit = llm_usage.KNOWN_DAILY_LIMITS.get(model)
    if limit is not None:
        return limit <= SCARCE_DAILY_LIMIT
    return not is_gemma(model)


def daily_calls(usage: str, model: str, rc=None) -> int:
    """Appels du jour (UTC) envoyés à `model` par les origines de `usage`, toutes issues confondues (le compteur llm_usage)."""
    origins = {o for o, u in ORIGIN_USAGE.items() if u == usage}
    today = next(iter(llm_usage.read(1, rc=rc).values()), {})
    total = 0
    for field, n in today.items():
        parts = field.split('|')
        if len(parts) >= 3 and parts[1] == model and parts[2] in origins:
            total += int(n)
    return total


def within_daily_cap(usage: str, model: str, rc=None) -> bool:
    if usage != LIGHT or not _is_scarce(model):
        return True
    try:
        return daily_calls(usage, model, rc=rc) < light_daily_cap()
    except Exception:
        return True


# ── Limiteur par modèle : fenêtre glissante de 60 s (requêtes et jetons) ───────────────────────────────────────────

def _redis():
    return llm_usage._redis()


def throttle(model: str, prompt_tokens: int = 0, rc=None, now: Optional[float] = None) -> Optional[str]:
    """Réserve une place dans la fenêtre du modèle. None = accordé ; sinon le motif du refus (« rpm », « tpm », « prompt »).
    Ajout PUIS contrôle, en une transaction : deux processus concurrents ne dépassent jamais la limite (au pire, l'un des deux
    renonce à tort)."""
    rpm, tpm = local_limits(model)
    if rpm is None and tpm is None:
        return None
    prompt_tokens = max(0, int(prompt_tokens or 0))
    if tpm is not None and prompt_tokens > tpm:
        return 'prompt'                                   # ne passerait jamais, même fenêtre vide
    r = rc if rc is not None else _redis()
    if r is None:
        return None
    now = time.time() if now is None else float(now)
    key = RPM_KEY.format(model=model)
    member = f'{now:.6f}|{prompt_tokens}|{os.getpid()}-{random.random():.9f}'
    try:
        pipe = r.pipeline()
        pipe.zremrangebyscore(key, 0, now - WINDOW_SECONDS)
        pipe.zadd(key, {member: now})
        pipe.zrange(key, 0, -1)
        pipe.expire(key, WINDOW_SECONDS + 5)
        members = pipe.execute()[2]
    except Exception:
        return None
    count, tokens = 0, 0
    for m in members or []:
        m = m.decode() if isinstance(m, bytes) else str(m)
        count += 1
        try:
            tokens += int(m.split('|')[1])
        except (IndexError, ValueError):
            pass
    reason = 'rpm' if (rpm is not None and count > rpm) else ('tpm' if (tpm is not None and tokens > tpm) else None)
    if reason:
        try:
            r.zrem(key, member)
        except Exception:
            pass
    return reason


def gate(model: str, prompt_tokens: int, origin: Optional[str] = None, rc=None) -> Optional[str]:
    """Contrôles locaux avant un appel : plafond journalier de l'usage, puis limiteur du modèle. None = l'appel peut partir."""
    usage = usage_of(origin if origin is not None else llm_usage.current_kind())
    if not within_daily_cap(usage, model, rc=rc):
        return f'plafond journalier {light_daily_cap()} ({usage})'
    reason = throttle(model, prompt_tokens, rc=rc)
    return f'limiteur {reason}' if reason else None


# ── Appel natif generateContent ──────────────────────────────────────────────────────────────────────────────────

_THINK_BLOCK = re.compile(r'<(think|thought)>.*?</\1>', re.DOTALL | re.IGNORECASE)

# Réflexion de Gemma 4. Sonde du 10 octobre 2026 sur gemma-4-26b-a4b-it (prompt de 50 jetons, 1 200 jetons de sortie permis) :
#   sans réglage             15,4 s ; 553 jetons de réflexion avant 104 jetons de réponse
#   thinkingBudget 0         refusé : « Thinking budget is not supported for this model »
#   thinkingLevel minimal     3,4 s ; aucune réflexion ; réponse complète
# Sur le prompt réel du brief DS_Agent (~1 500 jetons), la réflexion épuisait les 1 200 jetons de sortie : réponse vide
# (MAX_TOKENS). Les petits appels synthétisent des données fournies et n'en ont pas besoin. LLM_GEMMA_THINKING=low|medium|high
# la rétablit (prévoir alors plus de jetons de sortie et de temps) ; LLM_GEMMA_THINKING=off n'envoie aucun réglage.
GEMMA_THINKING_DEFAULT = 'minimal'


def gemma_thinking_level() -> Optional[str]:
    level = os.environ.get('LLM_GEMMA_THINKING', GEMMA_THINKING_DEFAULT).strip().lower()
    return None if level in ('', 'off', 'none', 'default') else level


def _extract_text(data: dict) -> Tuple[str, str]:
    """(texte, finishReason). Les parties de raisonnement (thought=true) et un bloc <think>…</think> éventuel sont retirés."""
    candidates = (data or {}).get('candidates') or []
    if not candidates:
        return '', str(((data or {}).get('promptFeedback') or {}).get('blockReason') or 'NO_CANDIDATE')
    first = candidates[0] or {}
    parts = (first.get('content') or {}).get('parts') or []
    text = ''.join(p.get('text', '') for p in parts if isinstance(p, dict) and not p.get('thought'))
    return _THINK_BLOCK.sub('', text).strip(), str(first.get('finishReason') or '')


def generate_content(model: str, prompt: str, system: Optional[str] = None, max_tokens: int = 1024,
                     temperature: float = 0.4, timeout: float = 60, api_key: Optional[str] = None) -> str:
    """Un appel à /models/{model}:generateContent, sans limiteur ni comptage. La clé part dans l'en-tête x-goog-api-key (jamais
    dans l'URL, qui finit dans les journaux d'erreur). Gemma n'accepte pas d'instruction système : elle est placée en tête du texte ;
    sa réflexion est réglée par gemma_thinking_level() (un modèle qui refuse ce réglage est rappelé une fois sans lui)."""
    key = (api_key or os.environ.get('GEMINI_API_KEY', '')).strip()
    if not key:
        raise GeminiHTTPError(401, model, 'GEMINI_API_KEY absent')
    text = prompt or ''
    body = {'generationConfig': {'maxOutputTokens': int(max_tokens), 'temperature': float(temperature)}}
    if system:
        if is_gemma(model):
            text = f'{system}\n\n{text}'
        else:
            body['systemInstruction'] = {'parts': [{'text': system}]}
    body['contents'] = [{'role': 'user', 'parts': [{'text': text}]}]
    level = gemma_thinking_level() if is_gemma(model) else None
    if level:
        body['generationConfig']['thinkingConfig'] = {'thinkingLevel': level}
    headers = {'Content-Type': 'application/json', 'x-goog-api-key': key}
    resp = requests.post(f'{BASE_URL}/models/{model}:generateContent', json=body, timeout=timeout, headers=headers)
    if level and resp.status_code == 400 and 'think' in (resp.text or '').lower():
        logger.info('[LLM-ROUTES] %s refuse thinkingLevel=%s : nouvel essai sans réglage de réflexion', model, level)
        body['generationConfig'].pop('thinkingConfig', None)
        resp = requests.post(f'{BASE_URL}/models/{model}:generateContent', json=body, timeout=timeout, headers=headers)
    if resp.status_code != 200:
        message = ''
        try:
            message = ((resp.json() or {}).get('error') or {}).get('message', '')
        except Exception:
            message = (resp.text or '')[:200]
        raise GeminiHTTPError(resp.status_code, model, message[:300], response=resp)
    out, finish = _extract_text(resp.json())
    if not out:
        raise GeminiHTTPError(502, model, f'réponse vide ({finish})', response=resp)
    if finish == 'MAX_TOKENS':
        logger.info('[LLM-ROUTES] %s : réponse coupée à %d jetons', model, max_tokens)
    return out


def gemma_timeout() -> float:
    """Délai maximal d'un appel à Gemma (LLM_GEMMA_TIMEOUT, en secondes ; défaut 20)."""
    try:
        return max(5.0, float(os.environ.get('LLM_GEMMA_TIMEOUT', GEMMA_TIMEOUT_DEFAULT)))
    except ValueError:
        return GEMMA_TIMEOUT_DEFAULT


def retry_same_model(error: BaseException, model: str) -> bool:
    """Une seule reprise immédiate, pour Gemma et seulement sur une erreur serveur 500 ou 503."""
    return is_gemma(model) and getattr(error, 'status', None) in GEMMA_RETRY_STATUS


def retryable(error: BaseException, model: str) -> bool:
    """Le modèle suivant a-t-il une chance de réussir là où `model` vient d'échouer ?"""
    if isinstance(error, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)):
        return True
    status = getattr(error, 'status', None)
    if status is None:
        response = getattr(error, 'response', None)
        status = getattr(response, 'status_code', None)
    if status is None:
        match = re.match(r'\s*(\d{3})\b', str(error))
        status = int(match.group(1)) if match else None
    if status in RETRYABLE_STATUS:
        return True
    return status == 400 and is_gemma(model)


def gemini_generate(origin: str, prompt: str, system: Optional[str] = None, max_tokens: int = 1024,
                    temperature: float = 0.4, timeout: float = 60, total_timeout: Optional[float] = None,
                    models: Optional[Iterable[str]] = None, api_key: Optional[str] = None) -> Tuple[str, str]:
    """Appelle la chaîne de l'usage de `origin` ; retourne (texte, modèle). Chaque appel parti vers l'API est compté dans
    llm_usage sous `origin`. `total_timeout` borne la durée de toute la chaîne (une tâche Celery a sa propre limite).
    Lève LLMRouteError si aucun modèle n'a répondu."""
    key = (api_key or os.environ.get('GEMINI_API_KEY', '')).strip()
    if not key:
        raise LLMRouteError('GEMINI_API_KEY absent')
    usage = usage_of(origin)
    tokens = estimate_tokens((system or '') + (prompt or ''))
    deadline = time.monotonic() + total_timeout if total_timeout else None
    errors = []
    for model in (tuple(models) if models else chain(usage)):
        failure: Optional[BaseException] = None
        out_of_time = False
        for attempt in range(2):                                   # un seul essai de plus, et seulement après un 500/503 de Gemma
            refused = gate(model, tokens, origin)
            if refused:
                logger.info('[LLM-ROUTES] %s : %s écarté (%s ; prompt ≈ %d jetons)', origin, model, refused, tokens)
                errors.append(f'{model} : {refused}')
                break
            attempt_timeout = min(timeout, gemma_timeout()) if is_gemma(model) else timeout
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining < 5:
                    errors.append(f'{model} : durée totale épuisée')
                    out_of_time = True
                    break
                attempt_timeout = min(attempt_timeout, remaining)
            try:
                text = generate_content(model, prompt, system=system, max_tokens=max_tokens, temperature=temperature,
                                        timeout=attempt_timeout, api_key=key)
            except Exception as e:
                llm_usage.record('gemini', model, llm_usage.outcome_of(error=e), origin=origin)
                errors.append(f'{model} : {str(e)[:160]}')
                failure = e
                if attempt == 0 and retry_same_model(e, model) \
                        and (deadline is None or deadline - time.monotonic() > GEMMA_RETRY_PAUSE + 10):
                    logger.info('[LLM-ROUTES] %s : %s échoue (%s) — nouvel essai', origin, model, str(e)[:80])
                    time.sleep(GEMMA_RETRY_PAUSE)
                    continue
                break
            llm_usage.record('gemini', model, 'ok', origin=origin)
            if attempt:
                logger.info('[LLM-ROUTES] %s : %s — réponse obtenue à la reprise', origin, model)
            return text, model
        if out_of_time:
            break
        if failure is not None:
            if not retryable(failure, model):
                break
            logger.info('[LLM-ROUTES] %s : %s échoue (%s) — modèle suivant', origin, model, str(failure)[:80])
    raise LLMRouteError(' ; '.join(errors) or 'aucun modèle')


# ── Ligne de commande : état de l'aiguillage, et sonde des modèles après un déploiement ─────────────────────────────

def describe(rc=None) -> str:
    lines = ['Aiguillage des appels Gemini (chaînes essayées dans l\'ordre)']
    for usage in (RESERVED, LIGHT, TRANSLATION):
        origins = sorted(o for o, u in ORIGIN_USAGE.items() if u == usage) or ['toute origine non listée']
        lines.append(f'  {usage:<12} {" → ".join(chain(usage))}')
        lines.append(f'  {"":<12} origines : {", ".join(origins)}')
    lines.append('Limiteur local (80 % des limites publiées)')
    for model in sorted({m for u in ROUTES for m in chain(u)}):
        rpm, tpm = local_limits(model)
        lines.append(f'  {model:<24} {rpm or "—"} requêtes/min, {tpm or "—"} jetons/min')
    try:
        for model in chain(LIGHT):
            if _is_scarce(model):
                lines.append(f'Petits appels sur {model} aujourd\'hui : {daily_calls(LIGHT, model, rc=rc)} sur {light_daily_cap()}')
    except Exception:
        pass
    return '\n'.join(lines)


def probe(models: Iterable[str]) -> str:
    """Une requête minuscule par modèle : vérifie l'accès réel (clé, nom du modèle, format de réponse). Comptée sous « probe »."""
    lines = []
    for model in models:
        start = time.monotonic()
        try:
            text = generate_content(model, 'Réponds uniquement : OK', max_tokens=64, temperature=0.0, timeout=30)
            llm_usage.record('gemini', model, 'ok', origin='probe')
            lines.append(f'  {model:<24} OK en {time.monotonic() - start:.1f} s : {text[:60]!r}')
        except Exception as e:
            llm_usage.record('gemini', model, llm_usage.outcome_of(error=e), origin='probe')
            lines.append(f'  {model:<24} ÉCHEC en {time.monotonic() - start:.1f} s : {str(e)[:120]}')
    return '\n'.join(lines)


def _main(argv=None) -> int:
    """python -m Flask.services.llm_routes [--probe] [--env CHEMIN/.env]"""
    import argparse
    parser = argparse.ArgumentParser(description="Aiguillage des appels Gemini par usage")
    parser.add_argument('--probe', action='store_true', help='une requête minuscule à chaque modèle des chaînes')
    parser.add_argument('--env', default=None, help='chemin du fichier .env (GEMINI_API_KEY, REDIS_URL)')
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(args.env) if args.env else load_dotenv()
    except ImportError:
        pass
    print(describe())
    if args.probe:
        print('Sonde des modèles')
        print(probe(sorted({m for u in ROUTES for m in chain(u)})))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
