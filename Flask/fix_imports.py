"""
Script pour fixer les imports relatifs dans app_factory.py
Ajoute un fallback try/except pour chaque import relatif
"""

import re

file_path = 'app_factory.py'

# Lire le fichier
with open(file_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Pattern pour détecter les imports relatifs
pattern = r'(\s+)(from \.[a-z_]+ import [^\n]+)'

# Fonction de remplacement
def replace_import(match):
    indent = match.group(1)
    import_line = match.group(2)

    # Extraire le module et ce qui est importé
    # Ex: "from .database import DatabaseManager" -> module="database", imports="DatabaseManager"
    import_match = re.match(r'from \.([a-z_]+) import (.+)', import_line)
    if not import_match:
        return match.group(0)

    module = import_match.group(1)
    imports = import_match.group(2)

    # Créer le bloc try/except
    replacement = f"""{indent}try:
{indent}    from .{module} import {imports}
{indent}except ImportError:
{indent}    from {module} import {imports}"""

    return replacement

# Remplacer tous les imports relatifs
new_content = re.sub(pattern, replace_import, content)

# Sauvegarder
with open(file_path, 'w', encoding='utf-8') as f:
    f.write(new_content)

print(f"[OK] Imports fixes dans {file_path}")
print(f"Nombre de remplacements: {content.count('from .') - new_content.count('from .')}")
