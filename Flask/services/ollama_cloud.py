"""
Flask/services/ollama_cloud.py
Ollama Cloud : dernier recours distant des rapports (RemoteLLMService) et des briefs DS_Agent (chantier LLM, lot 4, 15 octobre 2026).

Pourquoi ce module : le modèle `qwen3.5`, écrit en dur à deux endroits, a été retiré du catalogue d'Ollama Cloud ; l'API répond
« 410 Gone » à chaque appel (9 sur 9 en 24 h dans le journal du démon). Le maillon ne servait plus à rien, sans que rien ne le signale.
Le modèle se règle désormais par `OLLAMA_CLOUD_MODEL` (défaut : gpt-oss:120b, ouvert sur le compte de l'administrateur le 15 octobre) ;
`python -m Flask.services.ollama_cloud --probe` interroge les candidats avec un prompt de brief et dit lesquels répondent, en combien
de temps, et si leur réflexion consomme la réponse (un modèle à raisonnement peut épuiser `max_tokens` avant d'écrire).

Appel : API compatible OpenAI (`/v1/chat/completions`), clé `OLLAMA_CLOUD_API_KEY` en en-tête. Chaque appel est compté dans `llm_usage`
(fournisseur `ollama_cloud`) avec sa cause d'échec : un retrait de modèle (410) s'y lit comme `client_error`.
"""

import os
import re
import time
from typing import Iterable, List, Optional

import requests

try:
    from Flask.services import llm_usage
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services import llm_usage

BASE_URL = 'https://ollama.com/v1'
DEFAULT_MODEL = 'gpt-oss:120b'
# Candidats de la sonde : ouverts sur le compte au 15 octobre 2026 (réponse de /api/tags), du plus généraliste au plus léger
PROBE_CANDIDATES = ('gpt-oss:120b', 'gpt-oss:20b', 'nemotron-3-super', 'gemma4:31b', 'glm-5.3-flash', 'minimax-m2.7',
                    'deepseek-v4.1-flash')
_THINK_BLOCK = re.compile(r'<(think|thought)>.*?</\1>', re.DOTALL | re.IGNORECASE)


class OllamaCloudError(requests.exceptions.HTTPError):
    """Erreur d'Ollama Cloud. Le message commence par le code HTTP : `llm_usage.outcome_of` le lit (410 → client_error)."""

    def __init__(self, status: int, model: str, message: str = '', response=None):
        self.status = int(status)
        self.model = model
        super().__init__(f'{self.status} {model}: {message}'.strip(), response=response)


def model() -> str:
    return os.environ.get('OLLAMA_CLOUD_MODEL', '').strip() or DEFAULT_MODEL


def _message_parts(data: dict):
    """(texte, réflexion, finish_reason) de la première réponse. La réflexion (`reasoning`, `reasoning_content`) n'est jamais
    renvoyée comme réponse ; un bloc <think> resté dans le texte est retiré."""
    choice = ((data or {}).get('choices') or [{}])[0] or {}
    message = choice.get('message') or {}
    text = _THINK_BLOCK.sub('', message.get('content') or '').strip()
    reasoning = message.get('reasoning') or message.get('reasoning_content') or ''
    return text, str(reasoning), str(choice.get('finish_reason') or '')


def chat(system: Optional[str], user: str, max_tokens: int = 1200, temperature: float = 0.4, timeout: float = 45,
         model_id: Optional[str] = None, api_key: Optional[str] = None, origin: Optional[str] = None) -> str:
    """Un appel à Ollama Cloud ; retourne le texte. Lève OllamaCloudError (réponse vide comprise) ; l'appel est compté sous `origin`
    (par défaut : l'origine du bloc `llm_usage.kind`)."""
    key = (api_key or os.environ.get('OLLAMA_CLOUD_API_KEY', '')).strip()
    mdl = (model_id or model()).strip()
    if not key:
        raise OllamaCloudError(401, mdl, 'OLLAMA_CLOUD_API_KEY absent')
    messages = ([{'role': 'system', 'content': system}] if system else []) + [{'role': 'user', 'content': user}]
    payload = {'model': mdl, 'messages': messages, 'max_tokens': int(max_tokens), 'temperature': float(temperature), 'stream': False}
    try:
        resp = requests.post(f'{BASE_URL}/chat/completions', json=payload, timeout=timeout,
                             headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'})
        if resp.status_code != 200:
            detail = ''
            try:
                detail = str(((resp.json() or {}).get('error') or {}).get('message', ''))
            except Exception:
                detail = (resp.text or '')[:200]
            raise OllamaCloudError(resp.status_code, mdl, detail[:300], response=resp)
        text, reasoning, finish = _message_parts(resp.json())
        if not text:
            raise OllamaCloudError(502, mdl, f'réponse vide ({finish or "?"}, réflexion {len(reasoning)} car.)', response=resp)
    except Exception as e:
        llm_usage.record('ollama_cloud', mdl, llm_usage.outcome_of(error=e), origin=origin)
        raise
    llm_usage.record('ollama_cloud', mdl, 'ok', origin=origin)
    return text


# ── Sonde : à lancer après un déploiement, ou quand le catalogue d'Ollama change ─────────────────────────────────

PROBE_SYSTEM = "Tu es EMMA, analyste d'une cellule de veille stratégique. Réponds en texte brut, sans markdown."
PROBE_USER = ("Données : VIX 15,08 ; S&P 500 +0,46 % ; or +1,20 % ; Brent 103,4 $ ; 3 secteurs en divergence presse/réseaux.\n"
              "Rédige le brief bilingue :\n[FR] 4 phrases : mouvements des marchés, alertes, faits saillants, niveau de vigilance.\n"
              "[EN] 4 sentences : same content in professional English.")


def probe(models: Iterable[str], max_tokens: int = 1200, timeout: float = 60) -> str:
    """Un appel par modèle avec un prompt de brief : état, durée, longueur de la réponse et de la réflexion, présence des deux langues.
    Chaque appel est compté sous l'origine `probe`."""
    lines: List[str] = []
    for mdl in models:
        start = time.time()
        try:
            text = chat(PROBE_SYSTEM, PROBE_USER, max_tokens=max_tokens, timeout=timeout, model_id=mdl, origin='probe')
            both = '[FR]' in text and '[EN]' in text
            lines.append(f"  OK      {mdl:<22} {time.time() - start:5.1f} s  {len(text):4d} car.  FR+EN {'oui' if both else 'NON'}")
        except Exception as e:
            lines.append(f"  ÉCHEC   {mdl:<22} {time.time() - start:5.1f} s  {llm_usage.outcome_of(error=e)} : {str(e)[:110]}")
    return '\n'.join(lines)


def _main(argv=None) -> int:
    """python -m Flask.services.ollama_cloud [--probe [MODÈLE …]] [--env CHEMIN/.env]"""
    import argparse
    parser = argparse.ArgumentParser(description="Ollama Cloud : modèle configuré, et sonde des modèles candidats")
    parser.add_argument('--probe', nargs='*', metavar='MODÈLE', help="sonde ces modèles (sans valeur : la liste des candidats)")
    parser.add_argument('--env', default=None, help='chemin du fichier .env (OLLAMA_CLOUD_API_KEY, REDIS_URL)')
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(args.env) if args.env else load_dotenv()
    except ImportError:
        pass
    print(f"Modèle configuré : {model()}" + ('' if os.environ.get('OLLAMA_CLOUD_MODEL', '').strip() else ' (défaut ; OLLAMA_CLOUD_MODEL pour le changer)'))
    if args.probe is None:
        return 0
    if not os.environ.get('OLLAMA_CLOUD_API_KEY', '').strip():
        print('OLLAMA_CLOUD_API_KEY absente de l\'environnement.')
        return 1
    candidates = args.probe or [model()] + [m for m in PROBE_CANDIDATES if m != model()]
    print(probe(candidates))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
