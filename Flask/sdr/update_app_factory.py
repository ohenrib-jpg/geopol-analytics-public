#!/usr/bin/env python3
"""
Script pour mettre à jour app_factory.py avec la nouvelle section SDR modulaire
"""

import re
import sys
from pathlib import Path
from datetime import datetime

# Chemins des fichiers
app_factory_path = Path(__file__).parent.parent / 'app_factory.py'
sdr_section_path = Path(__file__).parent / 'app_factory_sdr_section.py'

print(f"[UPDATE] Lecture du fichier app_factory.py...")

# Lire le contenu actuel
with open(app_factory_path, 'r', encoding='utf-8') as f:
    content = f.read()

print(f"[UPDATE] Lecture de la nouvelle section SDR...")

# Lire la nouvelle section SDR
with open(sdr_section_path, 'r', encoding='utf-8') as f:
    new_sdr_section = f.read()

print(f"[UPDATE] Recherche des sections SDR existantes...")

# Trouver les 4 sections SDR à remplacer
# Nous allons chercher de "# ============================================================" avant "# MODULE SDR GLOBAL"
# jusqu'à la fin de la section SDR DASHBOARD

# Pattern pour trouver le début (la section avant SDR)
start_pattern = r'(# ============================================================\n# MODULE ALERTES.*?\n.*?)(?=# ============================================================\n# MODULE SDR GLOBAL)'

# Pattern pour trouver toutes les sections SDR
sdr_sections_pattern = r'# ============================================================\n# MODULE SDR GLOBAL.*?(?=# ============================================================\n# MODULE ALERTES|$)'

# Trouver et remplacer
match = re.search(sdr_sections_pattern, content, re.DOTALL)

if match:
    print(f"[UPDATE] Sections SDR trouvées (de ligne {content[:match.start()].count(chr(10))+1} à {content[:match.end()].count(chr(10))})")

    # Remplacer les sections SDR par la nouvelle section
    new_content = content[:match.start()] + new_sdr_section + content[match.end():]

    print(f"[UPDATE] Écriture du nouveau fichier app_factory.py...")

    # Sauvegarder une copie de l'ancien fichier
    backup_path = app_factory_path.with_suffix('.backup_' + datetime.now().strftime('%Y%m%d_%H%M%S'))
    with open(backup_path, 'w', encoding='utf-8') as f:
        f.write(content)

    print(f"[UPDATE] Sauvegarde créée: {backup_path}")

    # Écrire le nouveau contenu
    with open(app_factory_path, 'w', encoding='utf-8') as f:
        f.write(new_content)

    print(f"[UPDATE] Mise à jour terminée avec succès!")
    print(f"[UPDATE] Le fichier app_factory.py a été modifié.")

else:
    print(f"[UPDATE] ERREUR: Impossible de trouver les sections SDR dans app_factory.py")
    print(f"[UPDATE] Le fichier n'a pas été modifié.")
    sys.exit(1)