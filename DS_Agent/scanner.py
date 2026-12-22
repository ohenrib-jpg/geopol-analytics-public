import os
import json

ALLOWED_EXT = {".py", ".html", ".css", ".js", ".jinja", ".sql"}

def scan(root):
    files = []
    for dirpath, _, filenames in os.walk(root):
        if any(x in dirpath for x in [".venv", "__pycache__", "node_modules", ".git"]):
            continue
        for f in filenames:
            ext = os.path.splitext(f)[1]
            if ext in ALLOWED_EXT:
                path = os.path.join(dirpath, f)
                files.append({
                    "path": path,
                    "size": os.path.getsize(path)
                })
    return files

if __name__ == "__main__":
    data = scan("..")
    with open("memory.json", "w") as f:
        json.dump(data, f, indent=2)

    print(f"[OK] {len(data)} fichiers indexés")

