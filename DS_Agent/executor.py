import re
import os

def apply(response):
    matches = re.findall(
        r"=== WRITE FILE: (.*?) ===\n([\s\S]*?)(?=== WRITE FILE:|$)",
        response
    )

    # Get the name of the current project directory
    project_root_name = os.path.basename(os.getcwd())

    for path, content in matches:
        clean_path = path.strip().replace("/", os.sep).replace("\\", os.sep)
        
        # Construct the prefix to check for (e.g., "GEO\")
        prefix_to_check = project_root_name + os.sep

        # If the path starts with the project root name, strip it
        if clean_path.lower().startswith(prefix_to_check.lower()):
            clean_path = clean_path[len(prefix_to_check):]

        try:
            # Ensure the directory for the file exists before writing
            dir_name = os.path.dirname(clean_path)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
                
            with open(clean_path, "w", encoding="utf-8") as f:
                f.write(content.rstrip())
            print(f"[OK] ecrit {clean_path}")

        except FileNotFoundError:
            print(f"[ERROR] Chemin non trouve pour ecrire le fichier : '{clean_path}' (chemin original de l'IA: '{path.strip()}')")
        except Exception as e:
            print(f"[ERROR] Erreur inattendue en ecrivant le fichier '{clean_path}': {e}")

