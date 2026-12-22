"""
Module Core - Tests

Fichier d'initialisation pour les tests du module core.
Ce module contient les tests unitaires et d'intégration pour le module core.
"""

import sys
import os

# Ajouter le chemin parent pour les imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..')))

# Imports pour les tests
from Flask.context import create_app_context


def create_test_context():
    """Crée un contexte de test minimal pour le module core.

    Returns:
        AppContext: Contexte configuré pour les tests
    """
    # Configurer les composants de base
    from flask import Flask
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SECRET_KEY'] = 'test-secret-key'
    app.config['STATIC_FOLDER'] = 'static/data'
    app.config['DATABASE_PATH'] = ':memory:'

    # Créer le contexte avec les paramètres requis
    ctx = create_app_context(app, app.config)

    return ctx


def create_minimal_context():
    """Crée un contexte minimal sans dépendances optionnelles.

    Returns:
        AppContext: Contexte minimal pour tester le mode dégradé
    """
    # Configuration minimale
    from flask import Flask
    app = Flask(__name__)
    app.config['TESTING'] = True
    app.config['SECRET_KEY'] = 'test-key'
    app.config['STATIC_FOLDER'] = 'static/data'

    # Créer le contexte avec les paramètres requis
    ctx = create_app_context(app, app.config)

    return ctx