"""
Dev CLI Agent - Routes Flask
Blueprint pour l'interface web du CLI agent
"""
import os
import json
import uuid
import logging
from datetime import datetime
from flask import Blueprint, request, jsonify, render_template, current_app, abort

from Flask.utils.access import is_superadmin

logger = logging.getLogger(__name__)

# Blueprint
dev_cli_bp = Blueprint('dev_cli', __name__, url_prefix='/dev-cli')


@dev_cli_bp.before_request
def _superadmin_only():
    # Agent dote d'outils shell et fichiers (tools.run_cmd, write_file) : toute
    # tache soumise ici peut finir en commande sur le serveur. Invisible (404)
    # hors session super-admin, pages et API comprises.
    if not is_superadmin():
        abort(404)

# Répertoire de communication
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
LOG_DIR = os.path.join(PROJECT_ROOT, 'instance', 'dev_cli')
TASKS_DIR = os.path.join(LOG_DIR, 'tasks')
RESULTS_DIR = os.path.join(LOG_DIR, 'results')


@dev_cli_bp.route('/', methods=['GET'])
def dev_cli_page():
    """Page principale du CLI agent"""
    return render_template('dev_cli.html')


@dev_cli_bp.route('/status', methods=['GET'])
def agent_status():
    """État de l'agent CLI"""
    from Flask.dev_cli.launcher import get_status
    return jsonify(get_status())


@dev_cli_bp.route('/start', methods=['POST'])
def start_agent():
    """Démarre l'agent"""
    from Flask.dev_cli.launcher import start_agent as launcher_start
    result = launcher_start()
    return jsonify(result), 200 if result.get('success') else 400


@dev_cli_bp.route('/stop', methods=['POST'])
def stop_agent():
    """Arrête l'agent"""
    from Flask.dev_cli.launcher import stop_agent as launcher_stop
    result = launcher_stop()
    return jsonify(result), 200 if result.get('success') else 400


@dev_cli_bp.route('/task', methods=['POST'])
def submit_task():
    """Soumet une tâche à l'agent"""
    data = request.get_json()
    if not data:
        return jsonify({'success': False, 'error': 'Données JSON manquantes'}), 400

    try:
        # Générer un ID de tâche unique
        task_id = f"task_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"

        # Préparer la tâche
        task = {
            'id': task_id,
            'type': data.get('type', 'error_analysis'),
            'context': data.get('context', ''),
            'errors': data.get('errors', []),
            'page_info': data.get('page_info', {}),
            'submitted_at': datetime.now().isoformat(),
            'submitted_by': data.get('submitted_by', 'web')
        }

        # Sauvegarder la tâche
        os.makedirs(TASKS_DIR, exist_ok=True)
        task_file = os.path.join(TASKS_DIR, f'{task_id}.json')
        with open(task_file, 'w', encoding='utf-8') as f:
            json.dump(task, f, indent=2, ensure_ascii=False)

        logger.info(f"Tâche soumise: {task_id} (type: {task['type']})")

        return jsonify({
            'success': True,
            'task_id': task_id,
            'message': 'Tâche soumise avec succès'
        })

    except Exception as e:
        logger.error(f"Erreur soumission tâche: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


@dev_cli_bp.route('/result/<task_id>', methods=['GET'])
def get_result(task_id):
    """Récupère le résultat d'une tâche"""
    try:
        result_file = os.path.join(RESULTS_DIR, f'{task_id}.json')

        if not os.path.exists(result_file):
            # Vérifier si la tâche existe
            task_file = os.path.join(TASKS_DIR, f'{task_id}.json')
            if os.path.exists(task_file):
                return jsonify({
                    'success': True,
                    'status': 'pending',
                    'message': 'Tâche en cours de traitement'
                })
            else:
                return jsonify({'success': False, 'error': 'Tâche non trouvée'}), 404

        with open(result_file, 'r', encoding='utf-8') as f:
            result = json.load(f)

        return jsonify({
            'success': True,
            'status': result.get('status', 'unknown'),
            'result': result
        })

    except Exception as e:
        logger.error(f"Erreur récupération résultat {task_id}: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@dev_cli_bp.route('/results', methods=['GET'])
def list_results():
    """Liste les résultats récents"""
    try:
        limit = request.args.get('limit', 20, type=int)
        results = []

        os.makedirs(RESULTS_DIR, exist_ok=True)

        # Lister les fichiers de résultats
        result_files = []
        for filename in os.listdir(RESULTS_DIR):
            if filename.endswith('.json'):
                filepath = os.path.join(RESULTS_DIR, filename)
                result_files.append((filepath, os.path.getmtime(filepath)))

        # Trier par date de modification (plus récent en premier)
        result_files.sort(key=lambda x: x[1], reverse=True)

        for filepath, mtime in result_files[:limit]:
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    result = json.load(f)
                    results.append({
                        'task_id': result.get('task_id', os.path.splitext(os.path.basename(filepath))[0]),
                        'status': result.get('status', 'unknown'),
                        'summary': result.get('summary', ''),
                        'completed_at': result.get('completed_at'),
                        'actions_count': len(result.get('actions', []))
                    })
            except (json.JSONDecodeError, IOError):
                continue

        return jsonify({
            'success': True,
            'results': results,
            'total': len(results)
        })

    except Exception as e:
        logger.error(f"Erreur liste résultats: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@dev_cli_bp.route('/endpoints', methods=['GET'])
def list_endpoints():
    """Liste tous les endpoints API"""
    from Flask.dev_cli.endpoint_registry import scan_endpoints

    try:
        force_rescan = request.args.get('rescan', 'false').lower() == 'true'
        scan_result = scan_endpoints(force_rescan=force_rescan)

        return jsonify({
            'success': True,
            'endpoints': scan_result.get('endpoints', {}),
            'count': scan_result.get('endpoint_count', 0),
            'scanned_files': scan_result.get('file_count', 0),
            'timestamp': scan_result.get('timestamp')
        })

    except Exception as e:
        logger.error(f"Erreur liste endpoints: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@dev_cli_bp.route('/endpoint/test', methods=['POST'])
def test_endpoint():
    """Teste un endpoint"""
    from Flask.dev_cli.endpoint_registry import test_endpoint as registry_test

    data = request.get_json()
    if not data or not data.get('url'):
        return jsonify({'success': False, 'error': 'URL manquante'}), 400

    try:
        result = registry_test(data['url'], timeout=data.get('timeout', 10))
        return jsonify(result)

    except Exception as e:
        logger.error(f"Erreur test endpoint: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@dev_cli_bp.route('/endpoint/update', methods=['POST'])
def update_endpoint():
    """Met à jour un endpoint"""
    from Flask.dev_cli.endpoint_registry import update_endpoint as registry_update

    data = request.get_json()
    if not data:
        return jsonify({'success': False, 'error': 'Données manquantes'}), 400

    connector_name = data.get('connector_name', '')
    new_url = data.get('new_url', '')

    if not connector_name or not new_url:
        return jsonify({'success': False, 'error': 'connector_name et new_url requis'}), 400

    try:
        result = registry_update(connector_name, new_url)

        if result.get('success'):
            return jsonify(result)
        else:
            return jsonify(result), 400

    except Exception as e:
        logger.error(f"Erreur update endpoint: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@dev_cli_bp.route('/endpoint/<connector_name>', methods=['GET'])
def get_endpoint(connector_name):
    """Récupère les infos sur un endpoint"""
    from Flask.dev_cli.endpoint_registry import get_endpoint_info

    try:
        info = get_endpoint_info(connector_name)
        if info:
            return jsonify({'success': True, 'endpoint': info})
        else:
            return jsonify({'success': False, 'error': 'Endpoint non trouvé'}), 404

    except Exception as e:
        logger.error(f"Erreur get endpoint: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


@dev_cli_bp.route('/poll/<task_id>', methods=['GET'])
def poll_result(task_id):
    """Long-poll pour attendre un résultat (max 30s)"""
    import time

    max_wait = min(request.args.get('timeout', 30, type=int), 60)
    poll_interval = 1
    waited = 0

    result_file = os.path.join(RESULTS_DIR, f'{task_id}.json')

    while waited < max_wait:
        if os.path.exists(result_file):
            try:
                with open(result_file, 'r', encoding='utf-8') as f:
                    result = json.load(f)
                return jsonify({
                    'success': True,
                    'status': result.get('status', 'unknown'),
                    'result': result,
                    'waited': waited
                })
            except (json.JSONDecodeError, IOError) as e:
                return jsonify({'success': False, 'error': str(e)}), 500

        time.sleep(poll_interval)
        waited += poll_interval

    # Timeout
    task_file = os.path.join(TASKS_DIR, f'{task_id}.json')
    if os.path.exists(task_file):
        return jsonify({
            'success': True,
            'status': 'pending',
            'message': 'Toujours en cours de traitement',
            'waited': waited
        })
    else:
        return jsonify({'success': False, 'error': 'Tâche non trouvée'}), 404


CONFIG_FILE = os.path.join(LOG_DIR, 'agent_config.json')

# Modèles gratuits OpenRouter (pricing.prompt = 0) — vérifiés le 2026-03-15
# Triés par capacité pour tâches de debug/code
FREE_MODELS = [
    # --- Meilleurs pour le code ---
    {'id': 'qwen/qwen3-coder:free',                             'name': 'Qwen3 Coder 480B ★ (1M ctx)',        'provider': 'openrouter'},
    {'id': 'nousresearch/hermes-3-llama-3.1-405b:free',        'name': 'Hermes 3 Llama 405B (131k ctx)',     'provider': 'openrouter'},
    {'id': 'nvidia/nemotron-3-super-120b-a12b:free',           'name': 'Nemotron 3 Super 120B (1M ctx)',     'provider': 'openrouter'},
    {'id': 'openai/gpt-oss-120b:free',                         'name': 'OpenAI gpt-oss 120B (131k ctx)',     'provider': 'openrouter'},
    {'id': 'meta-llama/llama-3.3-70b-instruct:free',           'name': 'Llama 3.3 70B (131k ctx)',           'provider': 'openrouter'},
    {'id': 'qwen/qwen3-next-80b-a3b-instruct:free',            'name': 'Qwen3 Next 80B (262k ctx)',          'provider': 'openrouter'},
    # --- Bons modèles moyens ---
    {'id': 'mistralai/mistral-small-3.1-24b-instruct:free',    'name': 'Mistral Small 3.1 24B (128k ctx)',   'provider': 'openrouter'},
    {'id': 'google/gemma-3-27b-it:free',                       'name': 'Gemma 3 27B (131k ctx)',             'provider': 'openrouter'},
    {'id': 'arcee-ai/trinity-large-preview:free',              'name': 'Arcee Trinity Large (131k ctx)',     'provider': 'openrouter'},
    {'id': 'stepfun/step-3.5-flash:free',                      'name': 'StepFun Step 3.5 Flash (256k ctx)', 'provider': 'openrouter'},
    {'id': 'openai/gpt-oss-20b:free',                          'name': 'OpenAI gpt-oss 20B (131k ctx)',      'provider': 'openrouter'},
    {'id': 'nvidia/nemotron-3-nano-30b-a3b:free',              'name': 'Nemotron Nano 30B (256k ctx)',       'provider': 'openrouter'},
    # --- Modèles légers ---
    {'id': 'google/gemma-3-12b-it:free',                       'name': 'Gemma 3 12B (131k ctx)',             'provider': 'openrouter'},
    {'id': 'arcee-ai/trinity-mini:free',                       'name': 'Arcee Trinity Mini (131k ctx)',      'provider': 'openrouter'},
    {'id': 'google/gemma-3-4b-it:free',                        'name': 'Gemma 3 4B (131k ctx)',              'provider': 'openrouter'},
    {'id': 'meta-llama/llama-3.2-3b-instruct:free',            'name': 'Llama 3.2 3B (131k ctx)',            'provider': 'openrouter'},
    # --- Anthropic (clé API séparée) ---
    {'id': 'claude-haiku-4-5-20251001',                        'name': 'Claude Haiku 4.5 [Anthropic]',      'provider': 'anthropic'},
    {'id': 'claude-sonnet-4-20250514',                         'name': 'Claude Sonnet 4 [Anthropic]',       'provider': 'anthropic'},
]


@dev_cli_bp.route('/models', methods=['GET'])
def list_models():
    """Liste les modèles disponibles pour le dev-cli"""
    # Lire le modèle actuel depuis la config runtime
    current_model = 'meta-llama/llama-3.3-70b-instruct:free'
    current_provider = 'openrouter'
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
            current_model = cfg.get('model', current_model)
            current_provider = cfg.get('provider', current_provider)
        except (json.JSONDecodeError, IOError):
            pass

    return jsonify({
        'success': True,
        'models': FREE_MODELS,
        'current_model': current_model,
        'current_provider': current_provider
    })


@dev_cli_bp.route('/model', methods=['POST'])
def set_model():
    """Change le modèle utilisé par l'agent (pris en compte à la prochaine tâche)"""
    data = request.get_json()
    if not data or not data.get('model'):
        return jsonify({'success': False, 'error': 'Champ "model" manquant'}), 400

    model_id = data['model']
    # Déterminer le provider depuis la liste ou depuis la requête
    provider = data.get('provider')
    if not provider:
        match = next((m for m in FREE_MODELS if m['id'] == model_id), None)
        provider = match['provider'] if match else 'openrouter'

    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        cfg = {'model': model_id, 'provider': provider, 'updated_at': datetime.now().isoformat()}
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=2)

        logger.info(f"Modèle dev-cli mis à jour: {model_id} (provider: {provider})")
        return jsonify({
            'success': True,
            'model': model_id,
            'provider': provider,
            'message': 'Modèle mis à jour — actif à la prochaine tâche'
        })
    except Exception as e:
        logger.error(f"Erreur set model: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500


def init_dev_cli_routes(app):
    """Initialise les routes du CLI agent"""
    try:
        app.register_blueprint(dev_cli_bp)
        logger.info('[OK] Dev CLI routes initialisées (/dev-cli)')
        return True
    except Exception as e:
        logger.error(f'[ERROR] Dev CLI routes: {e}')
        return False
