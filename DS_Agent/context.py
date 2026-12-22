import os
from pathlib import Path

def load_project(root, max_chars=120_000):
    context = []
    total = 0

    for path in Path(root).rglob("*"):
        if not path.is_file():
            continue
        if any(p in str(path) for p in [".venv", "__pycache__", "node_modules"]):
            continue

        try:
            content = path.read_text(encoding="utf-8")
        except:
            continue

        block = f"\n### FILE: {path}\n{content}"
        if total + len(block) > max_chars:
            break

        context.append(block)
        total += len(block)

    return "\n".join(context)
