# auto_corrector.py
import os
import subprocess
from pathlib import Path
from executor import apply

# -------------------- CONFIG --------------------
PROJECT_ROOT = Path(__file__).parent
MODULE_NAME = "Archiviste V4"
PROMPT = f"Corrige toutes les erreurs du module {MODULE_NAME} et propose les fichiers corrigés"
MAX_FILES = 100  # limite le nombre de fichiers à charger pour un projet volumineux
# -------------------------------------------------

def git_commit_backup():
    """Crée un commit de sauvegarde avant modification"""
    print("[INFO] Création d'un commit de sauvegarde Git...")
    try:
        subprocess.run(["git", "add", "."], cwd=PROJECT_ROOT, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", f"Backup avant corrections IA [{MODULE_NAME}]"], cwd=PROJECT_ROOT, check=True, capture_output=True)
        print("[OK] Commit de sauvegarde créé.")
    except subprocess.CalledProcessError as e:
        print(f"[WARN] Git commit echoue: {e}")
        print("[INFO] Continuation sans commit de sauvegarde.")

def run_agent(prompt):
    """Exécute l'agent et récupère la réponse"""
    result_file = PROJECT_ROOT / "last_response.txt"
    print("[INFO] Lancement de l'agent...")
    subprocess.run(["python", "agent.py", prompt], cwd=PROJECT_ROOT)
    if not result_file.exists():
        raise RuntimeError("Erreur : last_response.txt introuvable après exécution de l'agent")
    with open(result_file, "r", encoding="utf-8") as f:
        return f.read()

def preview_files_to_write(content):
    """Affiche un résumé des fichiers qui seront modifiés"""
    files = []
    for line in content.splitlines():
        if line.startswith("=== WRITE FILE:"):
            path = line.split(":")[1].strip()
            files.append(path)
    print(f"[INFO] Fichiers qui seront modifiés ({len(files)}):")
    for f in files:
        print("   -", f)
    return files

def apply_corrections(content):
    """Applique les corrections via executor.py"""
    print("[INFO] Application des corrections...")
    apply(content)
    print("[OK] Corrections appliquées.")

def main():
    print(f"=== AUTO-CORRECTEUR FULL-STACK pour {MODULE_NAME} ===")
    # 1. Commit Git de sauvegarde
    git_commit_backup()

    # 2. Lancer l'agent et récupérer la réponse
    content = run_agent(PROMPT)

    # 3. Aperçu des fichiers modifiés
    preview_files_to_write(content)

    # 4. Confirmation avant application
    confirm = input("Appliquer les corrections ? (o/N) : ").strip().lower()
    if confirm != "o":
        print("[ERROR] Corrections annulées.")
        return

    # 5. Appliquer les corrections
    apply_corrections(content)
    print("[TARGET] Auto-correction terminee !")

if __name__ == "__main__":
    main()
