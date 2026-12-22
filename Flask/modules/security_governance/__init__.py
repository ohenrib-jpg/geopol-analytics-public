"""
Module Security Governance
Intégration du module de production sécurité & gouvernance
"""
import logging
from Flask.context import AppContext

logger = logging.getLogger(__name__)


def init_security_governance(ctx: AppContext) -> AppContext:
    """
    Initialise le module Security Governance en enregistrant
    le blueprint de production depuis Flask.security_governance.

    Le code de production contient :
    - 71 routes API sous /security-governance/
    - 12 connecteurs (UCDP, ACLED, OCHA, OFAC, OpenSanctions, CPI, etc.)
    - Cache intelligent, circuit breaker, monitoring
    - 3 plugins newarchi (corruption, sanctions, threat)
    """
    logger.info("[MODULE] Initialisation module Security Governance...")

    try:
        # 1. Importer le blueprint de production (71 routes, 12 connecteurs)
        from Flask.security_governance import security_bp

        # 2. Initialiser les connecteurs avec le db_manager (ACLED, etc.)
        try:
            from Flask.security_governance import init_security_governance_connectors
            init_security_governance_connectors(ctx.db_manager)
            logger.info("  ✓ Connecteurs Security Governance initialisés (ACLED + db_manager)")
        except Exception as e:
            logger.warning(f"  [WARN] Init connecteurs partielle: {e}")

        # 3. Enregistrer le blueprint de production
        ctx.app.register_blueprint(security_bp)
        logger.info(f"  ✓ Blueprint security_governance enregistré ({len(security_bp.deferred_functions)} routes)")

        # 4. Stocker dans le contexte
        ctx.security_governance_module = {
            'initialized': True,
            'blueprint': 'security_governance',
            'url_prefix': '/security-governance'
        }

        logger.info("[OK] Module Security Governance initialisé avec succès")
        return ctx

    except Exception as e:
        logger.error(f"[ERROR] Échec init Security Governance: {e}", exc_info=True)
        ctx.security_governance_module = {'initialized': False, 'error': str(e)}
        return ctx
