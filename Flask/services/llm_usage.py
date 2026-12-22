"""
Flask/services/llm_usage.py
Compteur des appels LLM DISTANTS, par jour (UTC), fournisseur, modèle, origine et issue (décision du 9 octobre 2026).

Pourquoi : le quota gratuit de Gemini (500 requêtes par jour pour flash-lite) est partagé par une dizaine de consommateurs
— rapports, Trade-Bot, détecteur d'événements, Oracle, notes éditoriales, traductions, chat OMEGA… — dont plusieurs appellent
l'API directement, hors du budget du gouverneur de quotas du Trade-Bot. Aucun total n'existait : on le déduisait de commentaires.
Désormais chaque appel est compté là où il part, et `python -m Flask.services.llm_usage` affiche la mesure.

Stockage : une table de hachage Redis par jour (`llm:usage:AAAAMMJJ`), champ « fournisseur|modèle|origine|issue », conservée 9 jours.
Aucune exception ne sort d'ici : compter ne doit jamais empêcher un appel.
"""

import contextlib
import contextvars
import os
import re
import time
from typing import Dict, Optional

KEY = 'llm:usage:{day}'
TTL_SECONDS = 9 * 86400
# Issues d'un appel. Un échec est classé selon sa CAUSE (15 octobre 2026 : « error 54 » sur 103 appels à Gemma ne disait pas pourquoi) :
#   rate_limited  quota ou limite de débit (429)       timeout       délai dépassé
#   server_error  panne ou surcharge du fournisseur (5xx)   empty    réponse vide (aucun texte, coupée ou filtrée)
#   client_error  requête refusée (4xx hors 429 : modèle inconnu, format, clé)   error   autre (connexion, réponse illisible…)
OUTCOMES = ('ok', 'rate_limited', 'timeout', 'server_error', 'empty', 'client_error', 'error')

_kind: contextvars.ContextVar = contextvars.ContextVar('llm_usage_kind', default='unknown')
_down_until = 0.0                      # Redis injoignable : on ne réessaie pas à chaque appel LLM (chaque tentative coûterait ~2 s)
DOWN_SECONDS = 30


@contextlib.contextmanager
def kind(name: str):
    """Origine des appels faits dans ce bloc (ex. le `report_type` d'un rapport) : lue par `record` quand l'appelant ne la donne pas."""
    token = _kind.set(str(name or 'unknown')[:40])
    try:
        yield
    finally:
        _kind.reset(token)


def current_kind() -> str:
    return _kind.get()


def _redis():
    try:
        from Flask.utils.redis_cache import redis_conn
        return redis_conn()
    except Exception:
        pass
    try:
        import redis
        return redis.Redis.from_url(os.environ.get('REDIS_URL', 'redis://localhost:6379/0'), decode_responses=True, socket_timeout=2)
    except Exception:
        return None


def outcome_of(error: Optional[BaseException] = None, status: Optional[int] = None) -> str:
    """Issue d'un appel : 'ok', ou la cause de l'échec (voir OUTCOMES)."""
    if error is None and (status is None or 200 <= int(status) < 300):
        return 'ok'
    text = f'{status or ""} {error or ""}'
    low = text.lower()
    if '429' in text or 'rate limit' in low or 'quota' in low:
        return 'rate_limited'
    code = status or getattr(error, 'status', None) or getattr(getattr(error, 'response', None), 'status_code', None)
    if code is None:
        match = re.match(r'\s*(\d{3})\b', str(error or ''))
        code = int(match.group(1)) if match else None
    if 'réponse vide' in low or 'empty response' in low or 'no_candidate' in low:
        return 'empty'                                       # avant le 5xx : une réponse vide est signalée par un 502 interne
    if 'timeout' in type(error).__name__.lower() or 'timed out' in low or 'timeout' in low:
        return 'timeout'
    try:
        code = int(code) if code is not None else None
    except (TypeError, ValueError):
        code = None
    if code is not None and 500 <= code < 600:
        return 'server_error'
    if code is not None and 400 <= code < 500:
        return 'client_error'
    return 'error'


def record(provider: str, model: str, outcome: str = 'ok', origin: Optional[str] = None, rc=None, day: Optional[str] = None) -> None:
    global _down_until
    if rc is None and time.monotonic() < _down_until:
        return
    try:
        r = rc if rc is not None else _redis()
        if r is None:
            _down_until = time.monotonic() + DOWN_SECONDS
            return
        key = KEY.format(day=day or time.strftime('%Y%m%d', time.gmtime()))
        field = f"{provider}|{model}|{origin or _kind.get()}|{outcome if outcome in OUTCOMES else 'error'}"
        r.hincrby(key, field, 1)
        r.expire(key, TTL_SECONDS)
    except Exception:
        _down_until = time.monotonic() + DOWN_SECONDS


def read(days: int = 2, rc=None) -> Dict[str, Dict[str, int]]:
    """{jour: {champ: nombre}} pour les `days` derniers jours (le plus récent en premier)."""
    r = rc if rc is not None else _redis()
    out: Dict[str, Dict[str, int]] = {}
    if r is None:
        return out
    now = time.time()
    for i in range(max(int(days), 1)):
        day = time.strftime('%Y%m%d', time.gmtime(now - i * 86400))
        try:
            raw = r.hgetall(KEY.format(day=day)) or {}
        except Exception:
            raw = {}
        out[day] = {(k.decode() if isinstance(k, bytes) else k): int(v) for k, v in raw.items()}
    return out


def summary(data: Dict[str, Dict[str, int]], daily_limits: Optional[Dict[str, int]] = None) -> str:
    """Tableau lisible : par jour, par modèle, par origine ; part du quota quand sa limite est connue."""
    daily_limits = daily_limits or {}
    lines = []
    for day, fields in data.items():
        lines.append(f'== {day[:4]}-{day[4:6]}-{day[6:]} (UTC)')
        if not fields:
            lines.append('   aucun appel compté')
            continue
        by_model: Dict[str, Dict[str, Dict[str, int]]] = {}
        for field, n in fields.items():
            provider, model, origin, outcome = (field.split('|') + ['', '', '', ''])[:4]
            by_model.setdefault(f'{provider}/{model}', {}).setdefault(origin, {})[outcome] = n
        for pm, origins in sorted(by_model.items()):
            total = sum(sum(o.values()) for o in origins.values())
            limit = daily_limits.get(pm.split('/', 1)[-1])
            lines.append(f'   {pm} : {total} appel(s)' + (f' sur {limit} par jour ({100 * total / limit:.0f} %)' if limit else ''))
            for origin, outs in sorted(origins.items(), key=lambda kv: -sum(kv[1].values())):
                detail = ', '.join(f'{o} {n}' for o, n in sorted(outs.items()))
                lines.append(f'      {origin:<28} {sum(outs.values()):>4}   ({detail})')
    return '\n'.join(lines)


# Limites gratuites connues (note `quota_note` du code ; à tenir à jour avec le tableau de bord Google AI Studio)
KNOWN_DAILY_LIMITS = {'gemini-3.5-flash-lite': 500, 'gemini-3.1-flash-lite': 500, 'gemini-3.8-flash': 20,
                      'gemma-4-26b-a4b-it': 14400, 'gemma-4-31b-it': 14400}


def _main(argv=None) -> int:
    """python -m Flask.services.llm_usage [--days N] [--env CHEMIN/.env]"""
    import argparse
    parser = argparse.ArgumentParser(description="Appels LLM distants comptés par jour, modèle et origine")
    parser.add_argument('--days', type=int, default=2)
    parser.add_argument('--env', default=None, help='chemin du fichier .env (REDIS_URL)')
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(args.env) if args.env else load_dotenv()
    except ImportError:
        pass
    data = read(args.days)
    if not any(data.values()):
        print("Aucun appel compté (compteur récent, ou Redis injoignable) : le comptage démarre au déploiement.")
        return 0
    print(summary(data, KNOWN_DAILY_LIMITS))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
