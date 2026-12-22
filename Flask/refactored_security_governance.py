# Flask/refactored/security_governance.py
import traceback
from security_governance import security_bp, init_security_governance_connectors
from security_governance.hdx_routes import init_hdx_routes

def init_security_governance(app, db_manager):
    # ============================================================
    # MODULE SÉCURITÉ & GOUVERNANCE
    # ============================================================

    print("\n[SECURITY] Initialisation du module Sécurité & Gouvernance...")

    app.register_blueprint(security_bp)

    # Initialiser les connecteurs avec db_manager
    init_security_governance_connectors(db_manager)

    print("[OK] Module Sécurité & Gouvernance enregistré avec succès")

    # ============================================================
    # MODULE HDX PRIMAIRE - Données humanitaires et conflits
    # ============================================================

    print("\n🌍 Initialisation du module HDX Primaire...")

    init_hdx_routes(app)
    print("[OK] Module HDX Primaire enregistré avec succès")
