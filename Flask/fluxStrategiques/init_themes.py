#!/usr/bin/env python3
"""
Initialisation des thèmes Flux Strategiques

Crée deux thèmes dans la table `themes` :
- rare_earth : "Terres Rares" avec tous les matériaux de terres rares comme mots-clés
- semiconductor : "Semi-conducteurs" avec tous les matériaux de semi-conducteurs comme mots-clés

Ces thèmes permettent au dashboard Flux Strategiques d'utiliser api.getThemes()
pour générer dynamiquement les boutons de filtre.
"""

import sys
import os
import json
import logging
import sqlite3
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Mots-clés par matériau (copiés depuis rss_enricher.py)
MATERIAL_RSS_KEYWORDS = {
    # Terres Rares
    "NEODYMIUM": ["neodymium", "néodyme", "rare earth", "terre rare", "aimant permanent"],
    "DYSPROSIUM": ["dysprosium", "heavy rare earth", "terre rare lourde"],
    "TERBIUM": ["terbium", "terre rare", "rare earth"],
    "EUROPIUM": ["europium", "terre rare", "phosphore"],
    "LANTHANUM": ["lanthanum", "lanthane", "terre rare"],
    "CERIUM": ["cerium", "cérium", "terre rare"],
    "PRASEODYMIUM": ["praseodymium", "praséodyme", "terre rare"],

    # Semi-conducteurs
    "SILICON": ["silicon", "silicium", "semiconductor", "semi-conducteur", "wafer", "puce"],
    "GALLIUM": ["gallium", "gallium nitride", "nitrure de gallium", "GaN"],
    "GERMANIUM": ["germanium", "infrarouge", "optique"],
    "INDIUM": ["indium", "ITO", "écran tactile", "touchscreen"],
    "ARSENIC": ["gallium arsenide", "arséniure de gallium", "GaAs"],
    "SELENIUM": ["selenium", "sélénium", "photovoltaïque", "solaire"],
    "TELLURIUM": ["tellurium", "tellure", "CdTe"],
}

def get_db_path():
    """Retourne le chemin de la base de données principale (geopol.db)"""
    # Ce fichier est dans Flask/fluxStrategiques/
    current_file = Path(__file__).resolve()
    # Remonter à GEO/
    project_root = current_file.parents[2]  # fluxStrategiques -> Flask -> GEO
    # La base est dans instance/geopol.db
    db_path = project_root / 'instance' / 'geopol.db'
    return str(db_path)

def init_flux_strategiques_themes():
    """Crée les thèmes Flux Strategiques s'ils n'existent pas"""

    db_path = get_db_path()
    if not os.path.exists(db_path):
        logger.error(f"Base de données non trouvée: {db_path}")
        return False

    # Définir les thèmes à créer
    themes_to_create = [
        {
            'id': 'rare_earth',
            'name': 'Terres Rares',
            'keywords': [
                "NEODYMIUM", "DYSPROSIUM", "TERBIUM", "EUROPIUM",
                "LANTHANUM", "CERIUM", "PRASEODYMIUM"
            ],
            'color': '#f59e0b',  #ambre
            'description': 'Matériaux critiques pour aimants permanents et défense'
        },
        {
            'id': 'semiconductor',
            'name': 'Semi-conducteurs',
            'keywords': [
                "SILICON", "GALLIUM", "GERMANIUM", "INDIUM",
                "ARSENIC", "SELENIUM", "TELLURIUM"
            ],
            'color': '#3b82f6',  #bleu
            'description': 'Matériaux pour électronique et puces'
        }
    ]

    success = True
    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # S'assurer que la table themes existe
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS themes (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                keywords TEXT,
                color TEXT DEFAULT '#6366f1',
                description TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()

        for theme in themes_to_create:
            try:
                # Vérifier si le thème existe déjà
                cursor.execute("SELECT id FROM themes WHERE id = ?", (theme['id'],))
                if cursor.fetchone():
                    logger.info(f"Thème '{theme['id']}' existe déjà, mise à jour des keywords...")
                    # Mettre à jour les keywords
                    keywords_json = json.dumps(theme['keywords'], ensure_ascii=False)
                    cursor.execute("""
                        UPDATE themes
                        SET name = ?, keywords = ?, color = ?, description = ?
                        WHERE id = ?
                    """, (
                        theme['name'],
                        keywords_json,
                        theme['color'],
                        theme['description'],
                        theme['id']
                    ))
                    conn.commit()
                    logger.info(f"[OK] Thème '{theme['id']}' mis à jour")
                else:
                    # Créer le thème
                    keywords_json = json.dumps(theme['keywords'], ensure_ascii=False)
                    cursor.execute("""
                        INSERT INTO themes (id, name, keywords, color, description)
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        theme['id'],
                        theme['name'],
                        keywords_json,
                        theme['color'],
                        theme['description']
                    ))
                    conn.commit()
                    logger.info(f"[OK] Thème '{theme['id']}' créé")
            except Exception as e:
                logger.error(f"[ERROR] Échec création thème '{theme['id']}': {e}")
                success = False

        conn.close()
    except Exception as e:
        logger.error(f"[ERROR] Connexion à la base: {e}")
        success = False

    if success:
        logger.info("\n[SUCCESS] Tous les thèmes Flux Strategiques sont initialisés")
        logger.info("  IDs disponibles: rare_earth, semiconductor")
        logger.info("  Le dashboard peut maintenant utiliser api.getThemes()")
    else:
        logger.error("\n[FAIL] Certains thèmes n'ont pas pu être créés")

    return success

if __name__ == '__main__':
    success = init_flux_strategiques_themes()
    sys.exit(0 if success else 1)
