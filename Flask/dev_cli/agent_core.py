"""
Dev CLI Agent - Boucle principale de l'agent autonome
Process séparé de Flask, communique via fichiers
"""
import os
import sys
import json
import time
import logging
import glob
import re
from typing import Dict, Any, List, Optional
from datetime import datetime

# Ajouter le chemin du projet
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Configuration du logging
LOG_DIR = os.path.join(PROJECT_ROOT, 'instance', 'dev_cli')
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(LOG_DIR, 'agent.log')),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Import des modules locaux
from Flask.dev_cli.tools import read_file, write_file, search_code, run_cmd, list_dir, get_tool, list_tools
from Flask.dev_cli.endpoint_registry import (
    scan_endpoints, update_endpoint, validate_url, test_endpoint,
    get_endpoint_info, get_endpoints_summary
)
from Flask.dev_cli.system_prompt import get_system_prompt, get_system_prompt_with_context


# Répertoires de communication
TASKS_DIR = os.path.join(LOG_DIR, 'tasks')
RESULTS_DIR = os.path.join(LOG_DIR, 'results')
PID_FILE = os.path.join(LOG_DIR, 'agent.pid')

# Polling interval
POLL_INTERVAL = 2

# Configuration IA
DEFAULT_PROVIDER = os.getenv('DEV_CLI_PROVIDER', 'openrouter')
DEFAULT_MODEL_OPENROUTER = os.getenv('DEV_CLI_MODEL', 'qwen/qwen3-coder:free')
DEFAULT_MODEL_ANTHROPIC = os.getenv('DEV_CLI_MODEL_ANTHROPIC', 'claude-haiku-4-5-20251001')

# Fichier de config runtime (lu à chaque tâche pour permettre le changement à chaud)
CONFIG_FILE = os.path.join(LOG_DIR, 'agent_config.json')


class AgentCore:
    """Agent CLI autonome pour la réparation de code"""

    def __init__(self):
        self.running = True
        self.api_key = None
        self.provider = DEFAULT_PROVIDER
        self.model = DEFAULT_MODEL_OPENROUTER if self.provider == 'openrouter' else DEFAULT_MODEL_ANTHROPIC
        self._load_api_key()
        logger.info(f"Agent initialisé (provider: {self.provider}, modèle: {self.model})")

    def _load_api_key(self):
        """Charge la clé API depuis la configuration"""
        # Essayer de charger depuis .env
        env_file = os.path.join(PROJECT_ROOT, '.env')
        if os.path.exists(env_file):
            with open(env_file, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line.startswith('#') or '=' not in line:
                        continue
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip().strip('"\'')

                    if self.provider == 'openrouter' and key == 'OPENROUTER_API_KEY':
                        self.api_key = value
                        break
                    elif self.provider == 'anthropic' and key == 'ANTHROPIC_API_KEY':
                        self.api_key = value
                        break

        if not self.api_key:
            logger.warning(f"Aucune clé API trouvée pour {self.provider}")

    def _read_runtime_config(self):
        """Lit la config runtime pour permettre le changement de modèle à chaud"""
        if not os.path.exists(CONFIG_FILE):
            return
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            new_model = cfg.get('model')
            if new_model and new_model != self.model:
                logger.info(f"Modèle mis à jour: {self.model} → {new_model}")
                self.model = new_model
            new_provider = cfg.get('provider')
            if new_provider and new_provider != self.provider:
                logger.info(f"Provider mis à jour: {self.provider} → {new_provider}")
                self.provider = new_provider
                self._load_api_key()
        except (json.JSONDecodeError, IOError) as e:
            logger.warning(f"Lecture config runtime échouée: {e}")

    def run(self):
        """Boucle principale de l'agent"""
        logger.info("Agent démarré, en attente de tâches...")

        while self.running:
            try:
                # Scanner les nouvelles tâches
                tasks = self._scan_tasks()

                for task_file in tasks:
                    self._process_task(task_file)

                # Attendre avant le prochain scan
                time.sleep(POLL_INTERVAL)

            except KeyboardInterrupt:
                logger.info("Interruption clavier, arrêt...")
                self.running = False
            except Exception as e:
                logger.error(f"Erreur dans la boucle principale: {e}", exc_info=True)
                time.sleep(5)

    def _scan_tasks(self) -> List[str]:
        """Scanne le répertoire des tâches pour les nouvelles"""
        os.makedirs(TASKS_DIR, exist_ok=True)

        tasks = []
        for filepath in glob.glob(os.path.join(TASKS_DIR, '*.json')):
            # Vérifier si la tâche est déjà en cours ou terminée
            task_id = os.path.splitext(os.path.basename(filepath))[0]
            result_file = os.path.join(RESULTS_DIR, f'{task_id}.json')

            if not os.path.exists(result_file):
                tasks.append(filepath)

        return sorted(tasks)

    def _process_task(self, task_file: str):
        """Traite une tâche"""
        task_id = os.path.splitext(os.path.basename(task_file))[0]
        logger.info(f"Traitement de la tâche: {task_id}")

        # Lire la config runtime (modèle potentiellement changé via l'UI)
        self._read_runtime_config()

        try:
            # Lire la tâche
            with open(task_file, 'r', encoding='utf-8') as f:
                task = json.load(f)

            # Marquer comme en cours
            task['status'] = 'processing'
            task['started_at'] = datetime.now().isoformat()

            # Exécuter la tâche
            result = self._execute_task(task)

            # Sauvegarder le résultat
            result['task_id'] = task_id
            result['completed_at'] = datetime.now().isoformat()
            result['status'] = 'completed'

            os.makedirs(RESULTS_DIR, exist_ok=True)
            result_file = os.path.join(RESULTS_DIR, f'{task_id}.json')
            with open(result_file, 'w', encoding='utf-8') as f:
                json.dump(result, f, indent=2, ensure_ascii=False)

            logger.info(f"Tâche {task_id} terminée")

        except Exception as e:
            logger.error(f"Erreur traitement tâche {task_id}: {e}", exc_info=True)

            # Sauvegarder l'erreur
            error_result = {
                'task_id': task_id,
                'status': 'error',
                'error': str(e),
                'completed_at': datetime.now().isoformat()
            }
            os.makedirs(RESULTS_DIR, exist_ok=True)
            result_file = os.path.join(RESULTS_DIR, f'{task_id}.json')
            with open(result_file, 'w', encoding='utf-8') as f:
                json.dump(error_result, f, indent=2, ensure_ascii=False)

    def _execute_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """Exécute une tâche avec l'IA"""
        task_type = task.get('type', 'error_analysis')
        context = task.get('context', '')
        errors = task.get('errors', [])
        page_info = task.get('page_info', {})

        # Construire le prompt
        user_context = self._build_context(task_type, context, errors, page_info)

        # Appeler l'IA en boucle tool-use
        return self._tool_use_loop(user_context)

    def _build_context(self, task_type: str, context: str, errors: List, page_info: Dict) -> str:
        """Construit le contexte pour l'IA"""
        parts = [f"Type de tâche: {task_type}\n"]

        if page_info:
            parts.append(f"Page: {page_info.get('url', 'N/A')}")
            parts.append(f"Titre: {page_info.get('title', 'N/A')}\n")

        if errors:
            parts.append(f"Erreurs détectées ({len(errors)}):")
            for i, error in enumerate(errors[:10], 1):
                parts.append(f"{i}. [{error.get('type', 'unknown')}] {error.get('message', error.get('messages', 'N/A'))}")
                if error.get('source'):
                    parts.append(f"   Source: {error['source']}:{error.get('lineno', '?')}")
            parts.append("")

        if context:
            parts.append("Contexte supplémentaire:")
            parts.append(context[:3000])

        return "\n".join(parts)

    def _tool_use_loop(self, user_context: str, max_iterations: int = 15) -> Dict[str, Any]:
        """Boucle tool-use avec l'IA"""
        if not self.api_key:
            return {
                'success': False,
                'error': f'Aucune clé API configurée pour {self.provider}',
                'actions': []
            }

        import urllib.request
        import urllib.error

        # Préparer le système prompt avec contexte
        system_prompt = get_system_prompt_with_context(user_context)

        # Historique des messages
        messages = [
            {"role": "user", "content": f"Analyse et corrige le problème suivant:\n\n{user_context}"}
        ]

        actions_taken = []
        summary = ""

        for iteration in range(max_iterations):
            logger.info(f"Tool-use iteration {iteration + 1}/{max_iterations}")

            try:
                # Appeler l'IA
                response = self._call_api(system_prompt, messages)

                if not response.get('success'):
                    return {
                        'success': False,
                        'error': response.get('error', 'Erreur API'),
                        'actions': actions_taken
                    }

                content = response.get('content', '')

                # Parser les appels de tools dans la réponse
                tool_calls = self._parse_tool_calls(content)

                if not tool_calls:
                    # Pas de tool call, vérifier si c'est un "done"
                    if '"tool": "done"' in content or '"tool":"done"' in content:
                        summary = self._extract_summary(content)
                        break

                    # Sinon, ajouter la réponse aux messages et continuer
                    messages.append({"role": "assistant", "content": content})
                    messages.append({"role": "user", "content": "Continue avec des appels de tools ou termine avec done."})
                    continue

                # Exécuter les tools
                tool_results = []
                for tool_call in tool_calls:
                    tool_name = tool_call.get('tool', '')
                    tool_args = tool_call.get('args', {})

                    if tool_name == 'done':
                        summary = tool_args.get('summary', 'Tâche terminée')
                        break

                    result = self._execute_tool(tool_name, tool_args)
                    tool_results.append({
                        'tool': tool_name,
                        'args': tool_args,
                        'result': result
                    })
                    actions_taken.append({
                        'tool': tool_name,
                        'args': tool_args,
                        'success': result.get('success', False)
                    })

                if tool_name == 'done':
                    break

                # Ajouter les résultats aux messages
                results_text = "\n".join([
                    f"Tool: {r['tool']}\nArgs: {json.dumps(r['args'])}\nResult: {json.dumps(r['result'])[:1000]}"
                    for r in tool_results
                ])
                messages.append({"role": "assistant", "content": content})
                messages.append({"role": "user", "content": f"Résultats des tools:\n{results_text}\n\nContinue ou termine avec done."})

            except Exception as e:
                logger.error(f"Erreur tool-use loop: {e}", exc_info=True)
                return {
                    'success': False,
                    'error': str(e),
                    'actions': actions_taken
                }

        return {
            'success': True,
            'summary': summary or 'Tâche complétée',
            'actions': actions_taken,
            'iterations': iteration + 1
        }

    def _call_api(self, system_prompt: str, messages: List[Dict]) -> Dict[str, Any]:
        """Appelle l'API de l'IA"""
        import urllib.request
        import urllib.error

        if self.provider == 'openrouter':
            url = 'https://openrouter.ai/api/v1/chat/completions'
            headers = {
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json',
                'HTTP-Referer': 'https://geopolanalytics.fr'
            }
            payload = {
                'model': self.model,
                'messages': [
                    {"role": "system", "content": system_prompt},
                    *messages
                ],
                'max_tokens': 4096,
                'temperature': 0.3
            }
        elif self.provider == 'anthropic':
            url = 'https://api.anthropic.com/v1/messages'
            headers = {
                'x-api-key': self.api_key,
                'anthropic-version': '2023-06-01',
                'Content-Type': 'application/json'
            }
            payload = {
                'model': self.model if self.provider == 'anthropic' else DEFAULT_MODEL_ANTHROPIC,
                'system': system_prompt,
                'messages': messages,
                'max_tokens': 4096
            }
        else:
            return {'success': False, 'error': f'Provider non supporté: {self.provider}'}

        try:
            data = json.dumps(payload).encode('utf-8')
            req = urllib.request.Request(url, data=data, headers=headers, method='POST')

            with urllib.request.urlopen(req, timeout=120) as response:
                result = json.loads(response.read().decode('utf-8'))

                if self.provider == 'openrouter':
                    content = result['choices'][0]['message']['content']
                else:  # anthropic
                    content = result['content'][0]['text']

                return {'success': True, 'content': content}

        except urllib.error.HTTPError as e:
            error_body = e.read().decode('utf-8', errors='ignore')[:500]
            logger.error(f"Erreur API {e.code}: {error_body}")
            return {'success': False, 'error': f'HTTP {e.code}: {error_body}'}
        except Exception as e:
            logger.error(f"Erreur API: {e}")
            return {'success': False, 'error': str(e)}

    def _parse_tool_calls(self, content: str) -> List[Dict]:
        """Parse les appels de tools depuis le contenu de l'IA"""
        tool_calls = []

        # Chercher les lignes JSON
        for line in content.split('\n'):
            line = line.strip()
            if not line:
                continue

            # Essayer de parser comme JSON
            try:
                obj = json.loads(line)
                if isinstance(obj, dict) and 'tool' in obj:
                    tool_calls.append(obj)
            except json.JSONDecodeError:
                # Essayer avec regex pour trouver du JSON inline
                match = re.search(r'\{[^{}]*"tool"\s*:\s*"[^"]+"[^{}]*\}', line)
                if match:
                    try:
                        obj = json.loads(match.group(0))
                        tool_calls.append(obj)
                    except json.JSONDecodeError:
                        pass

        return tool_calls

    def _extract_summary(self, content: str) -> str:
        """Extrait le summary du tool call 'done'"""
        for line in content.split('\n'):
            line = line.strip()
            try:
                obj = json.loads(line)
                if obj.get('tool') == 'done':
                    return obj.get('args', {}).get('summary', '')
            except json.JSONDecodeError:
                pass
        return ""

    def _execute_tool(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """Exécute un tool"""
        logger.info(f"Exécution tool: {tool_name}({json.dumps(args, ensure_ascii=False)[:100]})")

        # Tools de base
        if tool_name == 'read_file':
            return read_file(args.get('path', ''))
        elif tool_name == 'write_file':
            return write_file(args.get('path', ''), args.get('content', ''))
        elif tool_name == 'search_code':
            return search_code(args.get('pattern', ''), args.get('path', '.'))
        elif tool_name == 'run_cmd':
            return run_cmd(args.get('cmd', ''), args.get('timeout', 30))
        elif tool_name == 'list_dir':
            return list_dir(args.get('path', '.'))

        # Tools d'endpoints
        elif tool_name == 'update_endpoint':
            return update_endpoint(args.get('connector_name', ''), args.get('new_url', ''))
        elif tool_name == 'list_endpoints':
            scan_result = scan_endpoints()
            return {'success': True, 'endpoints': scan_result.get('endpoints', {})}
        elif tool_name == 'health_check_endpoint':
            return test_endpoint(args.get('url', ''), args.get('timeout', 10))
        elif tool_name == 'get_connector_info':
            info = get_endpoint_info(args.get('connector_name', ''))
            return info if info else {'success': False, 'error': 'Connecteur non trouvé'}

        else:
            return {'success': False, 'error': f'Tool inconnu: {tool_name}'}


def main():
    """Point d'entrée principal"""
    # Écrire le PID
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(PID_FILE, 'w') as f:
        f.write(str(os.getpid()))

    logger.info(f"Agent PID: {os.getpid()}")

    try:
        agent = AgentCore()
        agent.run()
    finally:
        # Nettoyer le PID
        try:
            os.remove(PID_FILE)
        except OSError:
            pass


if __name__ == '__main__':
    main()
