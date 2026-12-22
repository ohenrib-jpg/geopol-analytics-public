"""
Dev CLI Agent - Registre des endpoints API
Scan le projet pour trouver et gérer les URLs d'API
"""
import os
import re
import json
import logging
import time
from typing import Dict, Any, List, Optional
from pathlib import Path

logger = logging.getLogger(__name__)

# Répertoire racine du projet
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
CACHE_DIR = os.path.join(PROJECT_ROOT, 'instance', 'dev_cli')
CACHE_FILE = os.path.join(CACHE_DIR, 'endpoint_registry.json')

# Patterns pour détecter les URLs d'API dans le code
URL_PATTERNS = [
    # BASE_URL = "https://..."
    (r'BASE_URL\s*=\s*["\']([^"\']+)["\']', 'BASE_URL'),
    # API_URL = "https://..."
    (r'API_URL\s*=\s*["\']([^"\']+)["\']', 'API_URL'),
    # base_url = "https://..."
    (r'base_url\s*=\s*["\']([^"\']+)["\']', 'base_url'),
    # api_url = "https://..."
    (r'api_url\s*=\s*["\']([^"\']+)["\']', 'api_url'),
    # _URL = "https://..."
    (r'_URL\s*=\s*["\']([^"\']+)["\']', '_URL'),
    # url = "https://..." (dans __init__ ou connecteur)
    (r'self\.url\s*=\s*["\']([^"\']+)["\']', 'self.url'),
    # _BASE_URL = "https://..."
    (r'_BASE_URL\s*=\s*["\']([^"\']+)["\']', '_BASE_URL'),
    # API_BASE = "https://..."
    (r'API_BASE\s*=\s*["\']([^"\']+)["\']', 'API_BASE'),
    # ENDPOINT = "https://..."
    (r'ENDPOINT\s*=\s*["\']([^"\']+)["\']', 'ENDPOINT'),
]

# Extensions de fichiers à scanner
SCAN_EXTENSIONS = {'.py'}

# Dossiers à exclure
EXCLUDED_DIRS = {'.git', 'node_modules', '__pycache__', 'venv', '.venv', 'instance'}


def _is_valid_url(url: str) -> bool:
    """Vérifie si une chaîne est une URL valide"""
    url_pattern = re.compile(
        r'^https?://'  # http:// ou https://
        r'(?:(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,6}\.?|'  # domain
        r'localhost|'  # localhost
        r'\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})'  # ou IP
        r'(?::\d+)?'  # port optionnel
        r'(?:/?|[/?]\S+)$', re.IGNORECASE)
    return bool(url_pattern.match(url))


def scan_endpoints(force_rescan: bool = False) -> Dict[str, Any]:
    """Scanne le projet pour trouver tous les endpoints API"""
    # Vérifier le cache
    if not force_rescan and os.path.exists(CACHE_FILE):
        try:
            with open(CACHE_FILE, 'r', encoding='utf-8') as f:
                cache = json.load(f)
                # Cache valide pendant 5 minutes
                if time.time() - cache.get('timestamp', 0) < 300:
                    return cache
        except (json.JSONDecodeError, IOError):
            pass

    endpoints = {}
    file_count = 0

    for root, dirs, files in os.walk(os.path.join(PROJECT_ROOT, 'Flask')):
        # Exclure certains répertoires
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]

        for filename in files:
            ext = os.path.splitext(filename)[1].lower()
            if ext not in SCAN_EXTENSIONS:
                continue

            filepath = os.path.join(root, filename)
            rel_path = os.path.relpath(filepath, PROJECT_ROOT).replace('\\', '/')

            try:
                with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()

                # Extraire le nom du connecteur/endpoint du nom de fichier
                connector_name = os.path.splitext(filename)[0]

                # Chercher les patterns d'URL
                for pattern, pattern_name in URL_PATTERNS:
                    matches = re.finditer(pattern, content)
                    for match in matches:
                        url = match.group(1)

                        # Filtrer les URLs valides
                        if not _is_valid_url(url):
                            continue

                        # Ignorer les URLs localhost (sauf développement)
                        if 'localhost' in url and '127.0.0.1' not in url:
                            continue

                        # Trouver le numéro de ligne
                        line_num = content[:match.start()].count('\n') + 1

                        # Chercher le nom de la classe contenant cette URL
                        class_name = _find_class_at_line(content, line_num)

                        endpoint_id = f"{connector_name}:{pattern_name}"
                        if class_name:
                            endpoint_id = f"{connector_name}.{class_name}:{pattern_name}"

                        endpoints[endpoint_id] = {
                            'connector': connector_name,
                            'variable': pattern_name,
                            'url': url,
                            'file': rel_path,
                            'line': line_num,
                            'class': class_name,
                            'scan_time': time.time()
                        }

                file_count += 1

            except (IOError, OSError) as e:
                logger.debug(f"Erreur lecture {filepath}: {e}")
                continue

    result = {
        'endpoints': endpoints,
        'timestamp': time.time(),
        'file_count': file_count,
        'endpoint_count': len(endpoints)
    }

    # Sauvegarder dans le cache
    os.makedirs(CACHE_DIR, exist_ok=True)
    try:
        with open(CACHE_FILE, 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
    except IOError as e:
        logger.warning(f"Erreur sauvegarde cache: {e}")

    logger.info(f"Scan terminé: {len(endpoints)} endpoints trouvés dans {file_count} fichiers")
    return result


def _find_class_at_line(content: str, line_num: int) -> Optional[str]:
    """Trouve le nom de la classe contenant une ligne donnée"""
    lines = content.split('\n')
    for i in range(line_num - 1, -1, -1):
        match = re.match(r'^class\s+(\w+)', lines[i])
        if match:
            return match.group(1)
    return None


def get_endpoint_info(connector_name: str) -> Optional[Dict[str, Any]]:
    """Récupère les informations sur un endpoint spécifique"""
    scan_result = scan_endpoints()
    endpoints = scan_result.get('endpoints', {})

    # Chercher par nom de connecteur
    for endpoint_id, info in endpoints.items():
        if info['connector'] == connector_name or endpoint_id.startswith(connector_name):
            return info

    return None


def update_endpoint(connector_name: str, new_url: str) -> Dict[str, Any]:
    """Met à jour l'URL d'un endpoint"""
    # Valider la nouvelle URL
    if not _is_valid_url(new_url):
        return {'success': False, 'error': f'URL invalide: {new_url}'}

    # Récupérer les infos sur l'endpoint
    endpoint_info = get_endpoint_info(connector_name)
    if not endpoint_info:
        return {'success': False, 'error': f'Endpoint non trouvé: {connector_name}'}

    filepath = os.path.join(PROJECT_ROOT, endpoint_info['file'])
    old_url = endpoint_info['url']
    line_num = endpoint_info['line']

    try:
        # Lire le fichier
        with open(filepath, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        # Vérifier que la ligne contient bien l'ancienne URL
        target_line = lines[line_num - 1]
        if old_url not in target_line:
            return {
                'success': False,
                'error': f'URL attendue non trouvée ligne {line_num}: {old_url}'
            }

        # Remplacer l'URL
        new_line = target_line.replace(old_url, new_url)
        lines[line_num - 1] = new_line

        # Écrire le fichier
        with open(filepath, 'w', encoding='utf-8') as f:
            f.writelines(lines)

        logger.info(f"Endpoint mis à jour: {connector_name} {old_url} -> {new_url}")

        # Invalider le cache
        _invalidate_cache()

        return {
            'success': True,
            'connector': connector_name,
            'old_url': old_url,
            'new_url': new_url,
            'file': endpoint_info['file'],
            'line': line_num
        }

    except Exception as e:
        logger.error(f"Erreur mise à jour endpoint {connector_name}: {e}")
        return {'success': False, 'error': str(e)}


def validate_url(url: str) -> Dict[str, Any]:
    """Valide une URL"""
    if not url:
        return {'valid': False, 'error': 'URL vide'}

    if not _is_valid_url(url):
        return {'valid': False, 'error': 'Format URL invalide'}

    return {'valid': True, 'url': url}


def test_endpoint(url: str, timeout: int = 10) -> Dict[str, Any]:
    """Teste la santé d'un endpoint (HEAD request)"""
    import urllib.request
    import urllib.error

    if not _is_valid_url(url):
        return {'success': False, 'error': 'URL invalide'}

    try:
        req = urllib.request.Request(url, method='HEAD')
        req.add_header('User-Agent', 'GEOPOL-DevCLI/1.0')

        with urllib.request.urlopen(req, timeout=timeout) as response:
            return {
                'success': True,
                'url': url,
                'status_code': response.status,
                'headers': dict(response.headers)
            }
    except urllib.error.HTTPError as e:
        return {
            'success': False,
            'url': url,
            'status_code': e.code,
            'error': str(e)
        }
    except urllib.error.URLError as e:
        return {
            'success': False,
            'url': url,
            'error': str(e.reason)
        }
    except Exception as e:
        return {'success': False, 'url': url, 'error': str(e)}


def _invalidate_cache():
    """Invalide le cache des endpoints"""
    try:
        if os.path.exists(CACHE_FILE):
            os.remove(CACHE_FILE)
    except IOError:
        pass


def get_endpoints_summary() -> str:
    """Génère un résumé textuel des endpoints pour l'IA"""
    scan_result = scan_endpoints()
    endpoints = scan_result.get('endpoints', {})

    if not endpoints:
        return "Aucun endpoint API trouvé."

    lines = [f"Endpoints API trouvés ({len(endpoints)}):\n"]

    for endpoint_id, info in sorted(endpoints.items()):
        lines.append(f"- {endpoint_id}")
        lines.append(f"  URL: {info['url']}")
        lines.append(f"  Fichier: {info['file']}:{info['line']}")
        if info.get('class'):
            lines.append(f"  Classe: {info['class']}")
        lines.append("")

    return "\n".join(lines)
