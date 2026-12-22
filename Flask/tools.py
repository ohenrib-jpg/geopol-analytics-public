"""
Tools - Outils de manipulation de fichiers et commandes
"""
import os
import subprocess
import glob
import logging
from typing import Dict, Any, List

logger = logging.getLogger(__name__)


class Tools:
    """Outils pour le Dev Assistant"""
    
    def __init__(self, project_root: str = '.'):
        self.project_root = os.path.abspath(project_root)
    
    def read_file(self, path: str) -> str:
        """Lit le contenu d un fichier avec journalisation"""
        try:
            full_path = os.path.join(self.project_root, path) if not os.path.isabs(path) else path
            if not os.path.exists(full_path):
                error_msg = f'[Erreur: Fichier non trouve: {path}]'
                logger.warning(f"Lecture fichier échouée: {error_msg}")
                return error_msg

            with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()

            # Journalisation de la lecture réussie
            logger.info(f"Lecture fichier réussie: {path}")
            return content
        except Exception as e:
            error_msg = f'[Erreur lecture: {e}]'
            logger.error(f"Erreur lecture fichier {path}: {e}")
            return error_msg
    
    def write_file(self, path: str, content: str) -> Dict[str, Any]:
        """Ecrit dans un fichier avec journalisation"""
        try:
            full_path = os.path.join(self.project_root, path) if not os.path.isabs(path) else path
            os.makedirs(os.path.dirname(full_path), exist_ok=True)

            with open(full_path, 'w', encoding='utf-8') as f:
                f.write(content)

            # Journalisation de l'écriture réussie
            logger.info(f"Écriture fichier réussie: {path} (taille: {len(content)} octets)")
            return {'success': True, 'path': full_path}
        except Exception as e:
            logger.error(f"Erreur écriture fichier {path}: {e}")
            return {'success': False, 'error': str(e)}
    
    def run_cmd(self, cmd: str, timeout: int = 30) -> Dict[str, Any]:
        """Execute une commande shell"""
        try:
            result = subprocess.run(
                cmd, shell=True, capture_output=True, text=True,
                timeout=timeout, cwd=self.project_root
            )
            return {
                'success': result.returncode == 0,
                'stdout': result.stdout[:5000],
                'stderr': result.stderr[:1000],
                'returncode': result.returncode
            }
        except subprocess.TimeoutExpired:
            return {'success': False, 'error': 'Timeout'}
        except Exception as e:
            return {'success': False, 'error': str(e)}
    
    def list_dir(self, path: str = '.') -> Dict[str, Any]:
        """Liste le contenu d un repertoire"""
        try:
            full_path = os.path.join(self.project_root, path) if not os.path.isabs(path) else path
            if not os.path.isdir(full_path):
                return {'success': False, 'error': 'Pas un repertoire'}
            entries = []
            for entry in os.listdir(full_path):
                entry_path = os.path.join(full_path, entry)
                entries.append({
                    'name': entry,
                    'type': 'dir' if os.path.isdir(entry_path) else 'file',
                    'size': os.path.getsize(entry_path) if os.path.isfile(entry_path) else 0
                })
            return {'success': True, 'entries': entries}
        except Exception as e:
            return {'success': False, 'error': str(e)}
    
    def search_code(self, pattern: str, path: str = '.') -> Dict[str, Any]:
        """Recherche dans le code"""
        try:
            full_path = os.path.join(self.project_root, path) if not os.path.isabs(path) else path
            matches = []
            for root, dirs, files in os.walk(full_path):
                dirs[:] = [d for d in dirs if d not in ['.git', 'node_modules', '__pycache__', 'venv']]
                for file in files:
                    if file.endswith(('.py', '.js', '.html', '.css', '.json')):
                        file_path = os.path.join(root, file)
                        try:
                            with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                                for i, line in enumerate(f, 1):
                                    if pattern.lower() in line.lower():
                                        matches.append({
                                            'file': os.path.relpath(file_path, self.project_root),
                                            'line': i,
                                            'content': line.strip()[:100]
                                        })
                                        if len(matches) >= 50:
                                            return {'success': True, 'matches': matches, 'truncated': True}
                        except:
                            pass
            return {'success': True, 'matches': matches}
        except Exception as e:
            return {'success': False, 'error': str(e)}
