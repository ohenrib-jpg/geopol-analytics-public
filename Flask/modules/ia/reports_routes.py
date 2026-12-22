"""
Flask/modules/ia/reports_routes.py
Archive des rapports IA : pages /rapports (liste) et /rapport/<id> (document, impression) + API /api/ia/reports.

Décision du 8 octobre 2026 : l'export PDF passe par l'impression du navigateur (aucune dépendance serveur), depuis une page
qui porte une VRAIE adresse et un titre (fini la fenêtre « about:blank » et son en-tête d'impression). La page du document
embarque la feuille d'impression du rapport (A4, fonds forcés, coupures maîtrisées) ; `?print=1` lance l'impression à
l'ouverture. `/rapport/<id>.pdf` sert le PDF produit par WeasyPrint (décision du 8 octobre 2026 : « (b) j'accepte l'installation »),
avec repli sur l'impression si la bibliothèque manque. Les rapports sont publics en lecture, comme le dernier rapport du
tableau de bord.
"""

import logging

from flask import Blueprint, Response, current_app, jsonify, redirect, render_template, request

logger = logging.getLogger(__name__)

DOMAINS = ('economique-strategique', 'geopolitique-securite', 'economique', 'geopolitique', 'securite', 'synthese')


def create_reports_blueprint(ctx=None):
    bp = Blueprint('ia_reports_archive', __name__)

    def _db():
        manager = current_app.config.get('db_manager')
        if manager is None and ctx is not None:
            manager = getattr(ctx, 'db_manager', None)
        return manager

    def _service():
        try:
            from Flask.services import report_archive
        except ImportError:
            from services import report_archive
        return report_archive

    @bp.route('/rapports')
    def reports_page():
        """Archive : liste filtrable de tous les rapports générés."""
        return render_template('rapports_ia.html')

    @bp.route('/rapport/<int:report_id>')
    def report_page(report_id):
        """Document d'un rapport, prêt à l'impression (?print=1 : ouvre la fenêtre d'impression)."""
        archive = _service()
        db = _db()
        report = archive.get_report(db, report_id)
        if not report:
            return render_template('rapport_ia.html', report=None, title='Rapport introuvable', print_now=False,
                                   nav={}, twin=None), 404
        try:
            from Flask.services.report_labels import labels
        except ImportError:
            from services.report_labels import labels
        L = labels(report['lang'])
        date = (report.get('generated_at') or '')[:16].replace('T', ' ')
        title = f"GEOPOL — {report.get('title') or ''} — {date} UTC ({report['lang'].upper()})"
        return render_template('rapport_ia.html', report=report, title=title, L=L,
                               print_now=request.args.get('print') == '1',
                               nav=archive.neighbours(db, report), twin=archive.twin(db, report))

    @bp.route('/rapport/<int:report_id>.pdf')
    def report_pdf(report_id):
        """PDF du rapport (WeasyPrint, texte sélectionnable, numéros de page, signets). ?download=1 : téléchargement.
        Si WeasyPrint ou ses bibliothèques système manquent, renvoie vers l'impression du navigateur (jamais d'erreur)."""
        report = _service().get_report(_db(), report_id)
        if not report:
            return jsonify({'success': False, 'error': 'Rapport introuvable'}), 404
        try:
            from Flask.services import report_pdf as pdf_service
        except ImportError:
            from services import report_pdf as pdf_service
        try:
            data = pdf_service.pdf_for_report(report)
        except pdf_service.PdfUnavailable as e:
            logger.info("[REPORT-PDF] WeasyPrint indisponible (%s) : repli sur l'impression du navigateur", e)
            return redirect(f'/rapport/{report_id}?print=1')
        except Exception as e:
            logger.warning("[REPORT-PDF] rendu impossible pour le rapport %s : %s", report_id, e)
            return redirect(f'/rapport/{report_id}?print=1')
        disposition = 'attachment' if request.args.get('download') == '1' else 'inline'
        return Response(data, mimetype='application/pdf',
                        headers={'Content-Disposition': f'{disposition}; filename="{pdf_service.filename(report)}"',
                                 'Cache-Control': 'public, max-age=86400'})

    @bp.route('/api/ia/reports', methods=['GET'])
    def api_list_reports():
        """?domain=&lang=&q=&limit=&offset= : métadonnées des rapports (sans HTML), du plus récent au plus ancien."""
        domain = request.args.get('domain') or None
        lang = request.args.get('lang') or None
        if domain and domain not in DOMAINS:
            return jsonify({'success': False, 'error': 'domaine inconnu'}), 400
        if lang and lang not in ('fr', 'en'):
            return jsonify({'success': False, 'error': 'langue inconnue'}), 400
        try:
            limit = int(request.args.get('limit', 30))
            offset = int(request.args.get('offset', 0))
        except ValueError:
            return jsonify({'success': False, 'error': 'limit/offset invalides'}), 400
        found = _service().list_reports(_db(), domain=domain, lang=lang, q=request.args.get('q', ''), limit=limit, offset=offset)
        return jsonify({'success': True, **found})

    @bp.route('/api/ia/report/<int:report_id>', methods=['GET'])
    def api_get_report(report_id):
        """Rapport complet en JSON ; ?format=md : texte Markdown à télécharger (citations renumérotées, sections)."""
        report = _service().get_report(_db(), report_id)
        if not report:
            return jsonify({'success': False, 'error': 'Rapport introuvable'}), 404
        if request.args.get('format') == 'md':
            name = f"geopol_{report['domain']}_{report['lang']}_{(report.get('generated_at') or '')[:10]}.md"
            return Response(report.get('markdown') or '', mimetype='text/markdown; charset=utf-8',
                            headers={'Content-Disposition': f'attachment; filename="{name}"'})
        return jsonify({'success': True, 'report': report})

    return bp
