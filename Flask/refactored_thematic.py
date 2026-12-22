# Flask/refactored/thematic.py
from theme_manager import ThemeManager
from theme_analyzer import ThemeAnalyzer
from theme_manager_advanced import AdvancedThemeManager

def init_thematic(app, db_manager):
    print("\n[INIT] Initialisation de vos managers existants...")

    theme_manager = None
    theme_analyzer = None
    advanced_theme_manager = None

    # 1. Theme Manager
    theme_manager = ThemeManager(db_manager)
    print("[OK] ThemeManager initialisé")

    # 2. Theme Analyzer
    theme_analyzer = ThemeAnalyzer(db_manager)
    print("[OK] ThemeAnalyzer initialisé")

    # 3. Advanced Theme Manager
    advanced_theme_manager = AdvancedThemeManager(db_manager)
    print("[OK] AdvancedThemeManager initialisé")

    # Store in app.config if needed by other modules
    app.config['THEME_MANAGER'] = theme_manager
    app.config['THEME_ANALYZER'] = theme_analyzer
    app.config['ADVANCED_THEME_MANAGER'] = advanced_theme_manager
