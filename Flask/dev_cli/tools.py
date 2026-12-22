"""
Dev CLI Agent - Outils standalone (sans dépendance Flask)
Réutilise le pattern de Flask/tools.py avec contraintes de sécurité
"""
import os
import re
import subprocess
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path

logger = logging.getLogger(__name__)

# Répertoire racine du projet
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))

# Dossiers autorisés pour la lecture/écriture
ALLOWED_DIRS = [
    'Flask/',
    'static/',
    'templates/',
    'scripts/',
    'migrations/',
    'tests/',
    'DS_Agent/',
    'instance/dev_cli/',
]

# Extensions autorisées
ALLOWED_EXTENSIONS = [
    '.py', '.js', '.html', '.css', '.json', '.txt',
    '.sql', '.md', '.yaml', '.yml', '.ini', '.cfg', '.cjs'
]

# Patterns interdits dans run_cmd
FORBIDDEN_CMD_PATTERNS = [
    'rm -rf /',
    'format ',
    'del /f /s /q',
    'DROP DATABASE',
    'shutdown',
    ':(){ :|:& };:',  # fork bomb
]

# Extensions de code pour search_code
CODE_EXTENSIONS = {'.py', '.js', '.html', '.css', '.json', '.sql', '.yaml', '.yml'}

# Dossiers exclus de la recherche
EXCLUDED_DIRS = {'.git', 'node_modules', '__pycache__', 'venv', '.venv', 'instance/rag_indexes'}


def _validate_path(path: str, must_exist: bool = True) -> Optional[str]:
    """Valide un chemin et retourne le chemin absolu, ou None si invalide"""
    # Normaliser le chemin
    normalized = os.path.normpath(path).replace('\\', '/')

    # Vérifier qu'il ne tente pas de sortir du projet
    abs_path = os.path.join(PROJECT_ROOT, normalized) if not os.path.isabs(path) else path
    abs_path = os.path.normpath(abs_path)

    if not abs_path.startswith(os.path.normpath(PROJECT_ROOT)):
        logger.warning(f"Path traversal détecté: {path}")
        return None

    # Vérifier l'extension
    ext = os.path.splitext(abs_path)[1].lower()
    if ext and ext not in ALLOWED_EXTENSIONS:
        logger.warning(f"Extension non autorisée: {ext} pour {path}")
        return None

    # Vérifier que le dossier est autorisé
    rel_path = os.path.relpath(abs_path, PROJECT_ROOT).replace('\\', '/')
    allowed = False
    for allowed_dir in ALLOWED_DIRS:
        if rel_path.startswith(allowed_dir) or rel_path == allowed_dir.rstrip('/'):
            allowed = True
            break

    if not allowed:
        # Autoriser aussi les fichiers à la racine (comme start_dev_cli.py)
        if '/' not in rel_path and '\\' not in rel_path:
            allowed = True

    if not allowed:
        logger.warning(f"Dossier non autorisé: {rel_path}")
        return None

    if must_exist and not os.path.exists(abs_path):
        return None

    return abs_path


def read_file(path: str) -> Dict[str, Any]:
    """Lit le contenu d'un fichier"""
    abs_path = _validate_path(path, must_exist=True)
    if not abs_path:
        return {'success': False, 'error': f'Chemin invalide ou fichier non trouvé: {path}'}

    try:
        with open(abs_path, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        logger.info(f"read_file: {path} ({len(content)} chars)")
        return {'success': True, 'path': path, 'content': content, 'size': len(content)}
    except Exception as e:
        logger.error(f"read_file error {path}: {e}")
        return {'success': False, 'error': str(e)}


def write_file(path: str, content: str) -> Dict[str, Any]:
    """Écrit dans un fichier avec validation"""
    abs_path = _validate_path(path, must_exist=False)
    if not abs_path:
        return {'success': False, 'error': f'Chemin invalide: {path}'}

    try:
        # Créer les répertoires si nécessaire
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)

        # Écrire le fichier
        with open(abs_path, 'w', encoding='utf-8') as f:
            f.write(content)

        logger.info(f"write_file: {path} ({len(content)} chars)")
        return {'success': True, 'path': path, 'size': len(content)}
    except Exception as e:
        logger.error(f"write_file error {path}: {e}")
        return {'success': False, 'error': str(e)}


def search_code(pattern: str, path: str = '.', max_results: int = 50) -> Dict[str, Any]:
    """Recherche un pattern dans le code"""
    search_root = _validate_path(path, must_exist=True)
    if not search_root:
        # Si le chemin n'est pas valide, essayer le racine du projet
        search_root = PROJECT_ROOT

    if not os.path.isdir(search_root):
        return {'success': False, 'error': f'Pas un répertoire: {path}'}

    matches = []
    try:
        regex = re.compile(pattern, re.IGNORECASE)
    except re.error:
        # Fallback en recherche littérale
        pattern_lower = pattern.lower()

        def contains_pattern(line):
            return pattern_lower in line.lower()
    else:
        def contains_pattern(line):
            return regex.search(line) is not None

    try:
        for root, dirs, files in os.walk(search_root):
            # Exclure certains répertoires
            dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]

            for filename in files:
                ext = os.path.splitext(filename)[1].lower()
                if ext not in CODE_EXTENSIONS:
                    continue

                filepath = os.path.join(root, filename)
                try:
                    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                        for line_num, line in enumerate(f, 1):
                            if contains_pattern(line):
                                rel_path = os.path.relpath(filepath, PROJECT_ROOT).replace('\\', '/')
                                matches.append({
                                    'file': rel_path,
                                    'line': line_num,
                                    'content': line.strip()[:150]
                                })
                                if len(matches) >= max_results:
                                    return {
                                        'success': True,
                                        'matches': matches,
                                        'truncated': True,
                                        'total': len(matches)
                                    }
                except (IOError, OSError):
                    continue

        return {'success': True, 'matches': matches, 'total': len(matches)}
    except Exception as e:
        logger.error(f"search_code error: {e}")
        return {'success': False, 'error': str(e)}


def run_cmd(cmd: str, timeout: int = 30) -> Dict[str, Any]:
    """Exécute une commande shell avec restrictions de sécurité"""
    # Vérifier les patterns interdits
    cmd_lower = cmd.lower()
    for forbidden in FORBIDDEN_CMD_PATTERNS:
        if forbidden.lower() in cmd_lower:
            logger.warning(f"Commande interdite détectée: {forbidden}")
            return {'success': False, 'error': f'Commande interdite: {forbidden}'}

    try:
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=PROJECT_ROOT
        )
        return {
            'success': result.returncode == 0,
            'stdout': result.stdout[:5000],
            'stderr': result.stderr[:2000],
            'returncode': result.returncode
        }
    except subprocess.TimeoutExpired:
        return {'success': False, 'error': f'Timeout ({timeout}s)'}
    except Exception as e:
        return {'success': False, 'error': str(e)}


def list_dir(path: str = '.') -> Dict[str, Any]:
    """Liste le contenu d'un répertoire"""
    dir_path = _validate_path(path, must_exist=True)
    if not dir_path:
        dir_path = PROJECT_ROOT

    if not os.path.isdir(dir_path):
        return {'success': False, 'error': f'Pas un répertoire: {path}'}

    try:
        entries = []
        for entry in sorted(os.listdir(dir_path)):
            entry_path = os.path.join(dir_path, entry)
            entries.append({
                'name': entry,
                'type': 'dir' if os.path.isdir(entry_path) else 'file',
                'size': os.path.getsize(entry_path) if os.path.isfile(entry_path) else 0
            })
        return {'success': True, 'path': path, 'entries': entries[:100]}
    except Exception as e:
        return {'success': False, 'error': str(e)}


# Mapping des outils disponibles
TOOLS = {
    'read_file': read_file,
    'write_file': write_file,
    'search_code': search_code,
    'run_cmd': run_cmd,
    'list_dir': list_dir,
}


def get_tool(name: str):
    """Récupère un outil par son nom"""
    return TOOLS.get(name)


def list_tools() -> List[str]:
    """Liste les outils disponibles"""
    return list(TOOLS.keys())
