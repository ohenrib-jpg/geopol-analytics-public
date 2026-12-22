"""
Routes Main - Pages principales HTML
Migré depuis Flask/routes.py
"""

from flask import Blueprint, render_template, jsonify, make_response, redirect, request
import logging
import os

logger = logging.getLogger(__name__)


def create_main_blueprint(ctx):
    """
    Crée le blueprint pour les pages principales

    Args:
        ctx: AppContext avec l'application Flask

    Returns:
        Blueprint configuré avec les routes de pages
    """
    bp = Blueprint('main', __name__)

    # ========================================================================
    # PAGE D'ACCUEIL
    # ========================================================================
    @bp.route('/')
    def index():
        """
        Page principale de l'application

        Returns:
            Template index.html
        """
        return render_template('index.html')

    # ========================================================================
    # METHODOLOGY
    # ========================================================================
    @bp.route('/methodology')
    def methodology():
        """Page de méthodologie et architecture du système"""
        return render_template('methodology.html')

    # ========================================================================
    # ABOUT
    # ========================================================================
    @bp.route('/about')
    def about():
        """Page À propos — auteur et vision du projet"""
        return render_template('about.html')

    @bp.route('/account')
    def account():
        """Page « Mon compte » (profil, mot de passe, notifications, alertes, profils de carte, export, suppression).
        Publique : la page elle-même ne contient aucune donnée, tout passe par les API /auth/* (protégées) ;
        un visiteur y voit l'invitation à se connecter."""
        return render_template('account.html')

    def _secret_link_page(template):
        """Page ouverte depuis un lien reçu par e-mail : le jeton secret est dans l'adresse, donc jamais de Referer vers un
        service tiers, jamais indexée, jamais mise en cache."""
        resp = make_response(render_template(template))
        resp.headers['Referrer-Policy'] = 'no-referrer'
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return resp

    @bp.route('/reset-password')
    def reset_password_page():
        """Choisir un nouveau mot de passe (lien « mot de passe oublié » reçu par e-mail). Publique : le jeton fait foi."""
        return _secret_link_page('reset_password.html')

    @bp.route('/confirm-email')
    def confirm_email_page():
        """Confirmer son adresse e-mail, ou confirmer la nouvelle adresse du compte. Publique : le jeton fait foi."""
        return _secret_link_page('confirm_email.html')

    @bp.route('/privacy')
    def privacy():
        """Politique de confidentialité RGPD"""
        return render_template('privacy.html')

    # ========================================================================
    # API EDITORIAL NOTES
    # ========================================================================
    @bp.route('/api/editorial/latest')
    def api_editorial_latest():
        """Retourne les N dernières notes éditoriales (JSON)."""
        limit = min(int(request.args.get('limit', 5)), 20)
        try:
            import psycopg2
            db_url = os.environ.get('DATABASE_URL', '')
            if not db_url:
                return jsonify({'notes': [], 'error': 'no_db'}), 200

            conn = psycopg2.connect(db_url)
            try:
                with conn.cursor() as cur:
                    # Vérifier que la table existe
                    cur.execute("""
                        SELECT EXISTS (
                            SELECT FROM information_schema.tables
                            WHERE table_name = 'editorial_notes'
                        )
                    """)
                    if not cur.fetchone()[0]:
                        return jsonify({'notes': []}), 200

                    cur.execute("""
                        SELECT id, title, content, published_at
                        FROM editorial_notes
                        WHERE is_visible = TRUE
                        ORDER BY published_at DESC
                        LIMIT %s
                    """, (limit,))
                    cols = [d[0] for d in cur.description]
                    rows = cur.fetchall()
            finally:
                conn.close()

            # Noms de mois en français (indépendant de la locale serveur)
            _MOIS_FR = ['', 'janvier', 'février', 'mars', 'avril', 'mai', 'juin',
                        'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']

            notes = []
            for row in rows:
                d = dict(zip(cols, row))
                if d['published_at']:
                    dt = d['published_at']
                    d['published_at'] = f'{dt.day} {_MOIS_FR[dt.month]} {dt.year}'
                else:
                    d['published_at'] = ''
                notes.append(d)

            return jsonify({'notes': notes}), 200

        except Exception as e:
            logger.error("[EDITORIAL] API error: %s", e)
            return jsonify({'notes': [], 'error': str(e)}), 200

    # ========================================================================
    # DASHBOARD ANALYSES & STATISTIQUES RSS
    # ========================================================================
    @bp.route('/dashboard')
    def dashboard():
        """
        Tableau de bord Analyses & Statistiques RSS

        Returns:
            Template dashboard_analyses.html
        """
        return render_template('dashboard_analyses.html')

    # ========================================================================
    # PAGE ANALYSE IA
    # ========================================================================
    @bp.route('/ia-analysis')
    def ia_analysis():
        """
        Page d'analyse IA avec génération de rapports

        Returns:
            Template ia_analysis.html
        """
        return render_template('ia_analysis.html')

    # ========================================================================
    # PAGE WEAK INDICATORS
    # ========================================================================
    @bp.route('/weak-indicators')
    @bp.route('/weak-indicators/')
    def serve_weak_indicators_page():
        """
        Ancienne page des signaux faibles (coquille vide : elle appelait une route inexistante). Les signaux faibles vivent
        désormais dans l'onglet SIGNAUX FAIBLES de la page Sécurité & Gouvernance ; l'ancienne adresse y renvoie (302 : à
        passer en 301 quand l'onglet sera stabilisé).
        """
        return redirect('/security-governance#signaux', code=302)

    # ========================================================================
    # PAGE VEILLE RESEAUX SOCIAUX
    # ========================================================================
    @bp.route('/social')
    @bp.route('/social/')
    def social_dashboard():
        """
        Page de veille des reseaux sociaux (OSoME integration)

        Returns:
            Template social.html
        """
        return render_template('social.html')

    # ========================================================================
    # PAGE SECURITE & GOUVERNANCE
    # ========================================================================
    @bp.route('/security-governance')
    @bp.route('/security-governance/')
    def security_governance():
        """
        Page Securite & Gouvernance (sanctions, menaces, corruption)

        Returns:
            Template security_governance.html
        """
        return render_template('security_governance.html')

    # ========================================================================
    # PAGE IMAGERIE SATELLITE
    # ========================================================================
    @bp.route('/satellite')
    @bp.route('/satellite/')
    def satellite_dashboard():
        """
        Page d'imagerie satellite (Copernicus, YOLO detection)

        Returns:
            Template satellite_panel.html
        """
        return render_template('satellite_panel.html')

    # ========================================================================
    # PAGE PARAMÈTRES
    # ========================================================================
    @bp.route('/settings')
    @bp.route('/settings/')
    def settings_page():
        return render_template('settings.html')

    # PAGE FLUX STRATEGIQUES : geree par le blueprint FluxStrategiques
    # (Flask/fluxStrategiques/app_integration.py, url_prefix=/flux-strategiques)

    # ========================================================================
    # PAGE OSOME DASHBOARD (Propagation virale)
    # ========================================================================
    @bp.route('/osome')
    @bp.route('/osome/')
    def osome_dashboard():
        """
        Page OSoME - Analyse de propagation virale

        Returns:
            Template osome_dashboard.html
        """
        return render_template('osome_dashboard.html')

    # ========================================================================
    # PAGE CARTOGRAPHIE GEOPOLITIQUE
    # ========================================================================
    @bp.route('/map')
    @bp.route('/map/')
    @bp.route('/cartographie')
    @bp.route('/cartographie/')
    def geopolitical_map():
        """
        Page de cartographie geopolitique interactive

        Returns:
            Template geopol_data_map.html
        """
        return render_template('geopol_data_map.html')

    # ========================================================================
    # PAGE SHUTDOWN COMPLETE
    # ========================================================================
    @bp.route('/shutdown-complete')
    def shutdown_complete():
        """
        Page de confirmation d'arrêt du système

        Returns:
            HTML de confirmation avec styles Tailwind
        """
        return """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Arrêt réussi - GEOPOL</title>
            <link href="https://cdn.jsdelivr.net/npm/tailwindcss@2.2.19/dist/tailwind.min.css" rel="stylesheet">
            <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        </head>
        <body class="bg-gray-100 flex items-center justify-center min-h-screen">
            <div class="bg-white p-8 rounded-lg shadow-md text-center max-w-md">
                <div class="text-green-500 text-6xl mb-4">
                    <i class="fas fa-check-circle"></i>
                </div>
                <h1 class="text-2xl font-bold text-gray-800 mb-4">Système arrêté</h1>
                <p class="text-gray-600 mb-6">
                    L'application GEOPOL Analytics a été arrêtée proprement.
                    Vous pouvez fermer cette fenêtre.
                </p>
                <button onclick="window.close()"
                        class="bg-blue-500 hover:bg-blue-600 text-white px-6 py-2 rounded-lg">
                    Fermer la fenêtre
                </button>
            </div>
        </body>
        </html>
        """

    logger.info("[OK] Blueprint main créé avec 11 routes de pages")
    return bp
