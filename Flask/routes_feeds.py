# Flask/routes_feeds.py
"""
Routes API pour la gestion des flux RSS configurables
"""

from flask import Blueprint, jsonify, request, current_app, Response
import logging
import csv
import io
from datetime import datetime
from Flask.utils.access import superadmin_required

logger = logging.getLogger(__name__)


def feed_country(data: dict):
    """Pays déclaré d'un flux (décision de l'auteur du 29/10/2026) : un code pays ISO 3166-1 à deux lettres, ou None
    (pas encore renseigné : pays absent). Le pays d'un flux est celui de son édition, déclaré flux par flux (deux
    éditions d'un même média sont deux flux). Rend (valeur, erreur)."""
    raw = (data or {}).get('country')
    if raw is None or str(raw).strip() == '':
        return None, None
    from Flask.lib.feed_countries import country_error
    code = str(raw).strip().upper()
    error = country_error(code)
    return (None, f'Pays : {error}, ou vide') if error else (code, None)


def feed_bloc(data: dict, codes=None):
    """Bloc d'un flux institutionnel transnational ou supranational (décision de l'auteur du 29/10/2026) : le code d'un
    bloc connu (EU, UN...), ou None (aucun). Une institution n'a pas de pays d'édition : un bloc et un pays ensemble sont
    refusés. Rend (présent, valeur, erreur) ; présent est faux si la requête ne parle pas du bloc."""
    if 'bloc' not in (data or {}):
        return False, None, None
    from Flask.lib.blocs import is_bloc
    code = str(data.get('bloc') or '').strip().upper()
    if not code:
        return True, None, None
    if not is_bloc(code, codes):
        return True, None, f'Bloc : « {code} » n\'est pas un bloc connu (EU, UN...), ou vide'
    if str(data.get('country') or '').strip():
        return True, None, 'Un flux institutionnel porte un bloc, pas de pays : vider le pays'
    return True, code, None


def create_feeds_blueprint(db_manager):
    """Crée le blueprint pour la gestion des flux RSS"""

    def _blocs_ref():
        from Flask.lib import blocs
        conn = db_manager.get_connection()
        try:
            return blocs.load(conn)
        finally:
            conn.close()

    def _write_bloc(url: str, bloc, old_url: str = None):
        """Associe le flux au bloc de son institution, ou l'en dissocie (bloc vide) ; une adresse modifiée emporte
        l'association de l'ancienne."""
        from Flask.lib import blocs
        conn = db_manager.get_connection()
        try:
            blocs.ensure(conn)
            if old_url and blocs.feed_key(old_url) != blocs.feed_key(url):
                blocs.set_feed_bloc(conn, old_url, None)
            blocs.set_feed_bloc(conn, url, bloc)
            conn.commit()
        finally:
            conn.close()

    feeds_bp = Blueprint('feeds', __name__, url_prefix='/api/feeds')

    # ============================================================================
    # GET /api/feeds - Liste tous les flux
    # ============================================================================

    @feeds_bp.route('', methods=['GET'])
    def get_feeds():
        """
        Récupère tous les flux RSS configurés

        Query params:
            - enabled_only: bool (default: false)
        """
        try:
            enabled_only = request.args.get('enabled_only', 'false').lower() == 'true'
            feeds = db_manager.get_rss_feeds(enabled_only=enabled_only)
            try:
                from Flask.lib.blocs import feed_key
                by_url = _blocs_ref().get('feed_blocs') or {}
                for f in feeds:
                    f['bloc'] = by_url.get(feed_key(f.get('url')))
            except Exception as e:
                logger.warning("[FEEDS] blocs des flux illisibles : %s", e)

            return jsonify({
                'success': True,
                'feeds': feeds,
                'count': len(feeds),
                'timestamp': datetime.utcnow().isoformat()
            })
        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération feeds: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    @feeds_bp.route('/blocs', methods=['GET'])
    def list_blocs():
        """Blocs connus (référence Flask/lib/blocs.py), pour le choix du bloc d'un flux institutionnel."""
        try:
            ref = _blocs_ref()
            return jsonify({'success': True, 'origin': ref['origin'],
                            'blocs': [{'code': c, 'label': v[0], 'kind': v[1]} for c, v in sorted(ref['codes'].items())]})
        except Exception as e:
            logger.error("[FEEDS] blocs : %s", e)
            return jsonify({'success': False, 'error': str(e)}), 500

    # ============================================================================
    # GET /api/feeds/export.csv - Export CSV des flux actifs
    # ============================================================================

    @feeds_bp.route('/export.csv', methods=['GET'])
    def export_feeds_csv():
        """Export CSV des flux RSS actifs pour transparence publique."""
        try:
            feeds = db_manager.get_rss_feeds(enabled_only=True)
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(['name', 'url', 'category', 'language', 'quality', 'country'])
            for f in feeds:
                writer.writerow([
                    f.get('name', ''),
                    f.get('url', ''),
                    f.get('category', ''),
                    f.get('language', ''),
                    f.get('quality', ''),
                    f.get('country') or '',
                ])
            csv_data = output.getvalue()
            return Response(
                csv_data,
                mimetype='text/csv',
                headers={'Content-Disposition': 'attachment; filename=geopol_rss_sources.csv'}
            )
        except Exception as e:
            logger.error("[FEEDS] CSV export error: %s", e)
            return jsonify({'success': False, 'error': str(e)}), 500

    # ============================================================================
    # POST /api/feeds - Ajoute un nouveau flux
    # ============================================================================

    @feeds_bp.route('', methods=['POST'])
    @superadmin_required
    def add_feed():
        """
        Ajoute un nouveau flux RSS

        Body JSON:
            {
                "url": "https://example.com/rss",
                "name": "Example Feed",
                "category": "news",  # optional
                "quality": "high",   # optional
                "language": "fr",    # optional
                "country": "FR"      # optional : code ISO, vide = non renseigné
            }
        """
        try:
            data = request.get_json()

            if not data or 'url' not in data or 'name' not in data:
                return jsonify({
                    'success': False,
                    'error': 'URL et nom requis'
                }), 400
            country, error = feed_country(data)
            has_bloc, bloc, bloc_error = feed_bloc(data, _blocs_ref()['codes'] if 'bloc' in data else None)
            if error or bloc_error:
                return jsonify({'success': False, 'error': error or bloc_error}), 400

            feed_id = db_manager.add_rss_feed(
                url=data['url'],
                name=data['name'],
                category=data.get('category', 'general'),
                quality=data.get('quality', 'medium'),
                language=data.get('language', 'fr'),
                country=country,
            )

            if feed_id and has_bloc and bloc:
                _write_bloc(data['url'], bloc)
            if feed_id:
                return jsonify({
                    'success': True,
                    'message': 'Flux ajouté avec succès',
                    'feed_id': feed_id
                }), 201
            else:
                return jsonify({
                    'success': False,
                    'error': 'Flux déjà existant ou erreur d\'ajout'
                }), 409

        except Exception as e:
            logger.error(f"[ERROR] Erreur ajout feed: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # PUT /api/feeds/<id> - Met à jour un flux
    # ============================================================================

    @feeds_bp.route('/<int:feed_id>', methods=['PUT'])
    @superadmin_required
    def update_feed(feed_id):
        """
        Met à jour un flux RSS

        Body JSON:
            {
                "name": "New Name",       # optional
                "category": "politics",   # optional
                "quality": "high",        # optional
                "language": "en",         # optional
                "country": "GB",          # optional : code ISO, vide = non renseigné
                "bloc": "EU",             # optional : flux institutionnel (vide le pays), vide = aucun
                "enabled": true           # optional
            }
        """
        try:
            data = request.get_json()

            if not data:
                return jsonify({
                    'success': False,
                    'error': 'Aucune donnée fournie'
                }), 400
            data = dict(data)
            has_bloc, bloc, bloc_error = feed_bloc(data, _blocs_ref()['codes'] if 'bloc' in data else None)
            if bloc_error:
                return jsonify({'success': False, 'error': bloc_error}), 400
            if has_bloc and bloc:
                data['country'] = None                       # une institution n'a pas de pays d'édition
            elif 'country' in data:
                data['country'], error = feed_country(data)
                if error:
                    return jsonify({'success': False, 'error': error}), 400
                if data['country'] and not has_bloc:
                    has_bloc = True                          # un pays d'édition écrit retire le bloc d'institution

            fields = {k: v for k, v in data.items() if k != 'bloc'}
            feed, current = None, None
            if has_bloc or fields.get('url'):
                from Flask.lib.blocs import feed_key
                feed = next((f for f in db_manager.get_rss_feeds() if f['id'] == feed_id), None)
                current = (_blocs_ref().get('feed_blocs') or {}).get(feed_key(feed['url'])) if feed else None
            success = db_manager.update_rss_feed(feed_id, **fields) if fields else feed is not None
            if success and feed:
                target = bloc if has_bloc else current
                new_url = fields.get('url') or feed['url']
                if target != current or (current and new_url != feed['url']):
                    _write_bloc(new_url, target, old_url=feed['url'])

            if success:
                return jsonify({
                    'success': True,
                    'message': 'Flux mis à jour avec succès'
                })
            else:
                return jsonify({
                    'success': False,
                    'error': 'Flux non trouvé ou erreur de mise à jour'
                }), 404

        except Exception as e:
            logger.error(f"[ERROR] Erreur mise à jour feed: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # DELETE /api/feeds/<id> - Supprime un flux
    # ============================================================================

    @feeds_bp.route('/<int:feed_id>', methods=['DELETE'])
    @superadmin_required
    def delete_feed(feed_id):
        """Supprime un flux RSS"""
        try:
            feed = next((f for f in db_manager.get_rss_feeds() if f['id'] == feed_id), None)
            success = db_manager.delete_rss_feed(feed_id)
            if success and feed:
                try:
                    from Flask.lib.blocs import feed_key
                    if (_blocs_ref().get('feed_blocs') or {}).get(feed_key(feed['url'])):
                        _write_bloc(feed['url'], None)       # l'association suit le flux supprimé
                except Exception as e:
                    logger.warning("[FEEDS] bloc du flux supprimé non retiré : %s", e)

            if success:
                return jsonify({
                    'success': True,
                    'message': 'Flux supprimé avec succès'
                })
            else:
                return jsonify({
                    'success': False,
                    'error': 'Flux non trouvé ou erreur de suppression'
                }), 404

        except Exception as e:
            logger.error(f"[ERROR] Erreur suppression feed: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # GET /api/feeds/health - Santé des flux : en panne, en quarantaine, inactifs, muets
    # ============================================================================

    @feeds_bp.route('/health', methods=['GET'])
    def feeds_health():
        """État de santé de chaque flux (voir Flask/rss_health.py), totaux et seuils en vigueur."""
        try:
            from Flask import rss_health
            out = rss_health.summary(db_manager.get_rss_feeds(), rss_health.load_states(db_manager))
            out['success'] = True
            return jsonify(out)
        except Exception as e:
            logger.error(f"[ERROR] Erreur santé des flux: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ============================================================================
    # POST /api/feeds/health/purge - Supprime les candidats (simulation par défaut)
    # ============================================================================

    @feeds_bp.route('/health/purge', methods=['POST'])
    @superadmin_required
    def purge_dead_feeds():
        """
        Supprime des flux candidats à la suppression : désactivés automatiquement depuis longtemps et toujours
        en échec, ou muets depuis très longtemps. **Simulation par défaut** (`dry_run`). Seuls les flux de la
        liste des candidats peuvent être supprimés, même si `ids` en désigne d'autres. Les articles déjà
        collectés sont conservés.

        Body : {"dry_run": true, "ids": [12, 34]}   (ids optionnel : tous les candidats)
        """
        try:
            from Flask import rss_health
            data = request.get_json(silent=True) or {}
            dry_run = data.get('dry_run', True) is not False
            wanted = {int(i) for i in (data.get('ids') or [])}
            report = rss_health.summary(db_manager.get_rss_feeds(), rss_health.load_states(db_manager))
            candidates = [f for f in report['feeds'] if f['delete_candidate'] and (not wanted or f['id'] in wanted)]
            deleted = []
            if not dry_run:
                for f in candidates:
                    if db_manager.delete_rss_feed(f['id']):
                        rss_health.delete_state(db_manager, f['url'])
                        deleted.append(f['id'])
                logger.warning("[RSS] Flux supprimés (nettoyage) : %s", deleted)
            return jsonify({'success': True, 'dry_run': dry_run, 'candidates': candidates,
                            'deleted': deleted, 'thresholds': report['thresholds']})
        except Exception as e:
            logger.error(f"[ERROR] Erreur nettoyage des flux: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ============================================================================
    # POST /api/feeds/<id>/suggest - Cherche le vrai flux d'un site
    # POST /api/feeds/<id>/replace-url - Remplace l'adresse d'un flux (après vérification)
    # ============================================================================

    def _feed_by_id(feed_id):
        return next((f for f in db_manager.get_rss_feeds() if f['id'] == feed_id), None)

    @feeds_bp.route('/<int:feed_id>/suggest', methods=['POST'])
    @superadmin_required
    def suggest_feed_url(feed_id):
        """
        Beaucoup d'adresses enregistrées sont des pages web, pas des flux (flux « page HTML » ou « accès refusé »).
        Cherche pour ce flux : le flux annoncé par la page, puis des adresses courantes (/feed/, /rss.xml…).
        Ne renvoie que des flux qui répondent avec au moins un article ; rien n'est modifié.
        """
        try:
            from Flask import rss_health
            feed = _feed_by_id(feed_id)
            if not feed:
                return jsonify({'success': False, 'error': 'Flux introuvable'}), 404
            out = rss_health.suggest_feed_urls(feed['url'])
            taken = {f['url'] for f in db_manager.get_rss_feeds()}
            for sug in out['suggestions']:
                sug['already_registered'] = sug['url'] in taken
            out.update({'success': True, 'feed_id': feed_id, 'url': feed['url']})
            return jsonify(out)
        except Exception as e:
            logger.error(f"[ERROR] Erreur recherche de flux: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    @feeds_bp.route('/<int:feed_id>/replace-url', methods=['POST'])
    @superadmin_required
    def replace_feed_url(feed_id):
        """Remplace l'adresse d'un flux par `url` **si elle répond réellement avec au moins un article**, et le réactive.
        Les articles déjà collectés restent rattachés à l'ancienne adresse ; l'état de santé repart de zéro."""
        try:
            from Flask import rss_health
            new_url = ((request.get_json(silent=True) or {}).get('url') or '').strip()
            if not rss_health.is_public_http_url(new_url):
                return jsonify({'success': False, 'error': 'Adresse http(s) publique attendue'}), 400
            feed = _feed_by_id(feed_id)
            if not feed:
                return jsonify({'success': False, 'error': 'Flux introuvable'}), 404
            if any(f['url'] == new_url for f in db_manager.get_rss_feeds()):
                return jsonify({'success': False, 'error': 'Cette adresse est déjà enregistrée'}), 409
            probe = rss_health.fetch_feed(new_url)
            if not (probe.ok and probe.entries):
                return jsonify({'success': False, 'error': 'La nouvelle adresse ne renvoie pas de flux valide (%s)' % probe.outcome}), 400
            if not db_manager.update_rss_feed(feed_id, url=new_url, enabled=True):
                return jsonify({'success': False, 'error': 'Mise à jour refusée'}), 500
            rss_health.delete_state(db_manager, feed['url'])
            logger.warning("[RSS] Adresse du flux %s remplacée : %s -> %s", feed_id, feed['url'], new_url)
            return jsonify({'success': True, 'old_url': feed['url'], 'new_url': new_url, 'entries': len(probe.entries)})
        except Exception as e:
            logger.error(f"[ERROR] Erreur remplacement d'adresse: {e}")
            return jsonify({'success': False, 'error': str(e)}), 500

    # ============================================================================
    # POST /api/feeds/reset - Réinitialise aux flux par défaut
    # ============================================================================

    @feeds_bp.route('/reset', methods=['POST'])
    @superadmin_required
    def reset_feeds():
        """Réinitialise les flux RSS aux valeurs par défaut"""
        try:
            success = db_manager.reset_rss_feeds_to_default()

            if success:
                feeds = db_manager.get_rss_feeds()
                return jsonify({
                    'success': True,
                    'message': 'Flux réinitialisés aux valeurs par défaut',
                    'feeds': feeds,
                    'count': len(feeds)
                })
            else:
                return jsonify({
                    'success': False,
                    'error': 'Erreur lors de la réinitialisation'
                }), 500

        except Exception as e:
            logger.error(f"[ERROR] Erreur réinitialisation feeds: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # POST /api/feeds/bulk - Ajoute plusieurs flux en une fois
    # ============================================================================

    @feeds_bp.route('/bulk', methods=['POST'])
    @superadmin_required
    def add_bulk_feeds():
        """
        Ajoute plusieurs flux RSS en une fois

        Body JSON:
            {
                "feeds": [
                    {"url": "...", "name": "..."},
                    {"url": "...", "name": "..."}
                ]
            }
        """
        try:
            data = request.get_json()

            if not data or 'feeds' not in data:
                return jsonify({
                    'success': False,
                    'error': 'Liste de flux requise'
                }), 400

            added = 0
            errors = []

            for feed_data in data['feeds']:
                if 'url' in feed_data and 'name' in feed_data:
                    country, error = feed_country(feed_data)
                    if error:
                        errors.append(f"{feed_data['url']} : {error}")
                        continue
                    feed_id = db_manager.add_rss_feed(
                        url=feed_data['url'],
                        name=feed_data['name'],
                        category=feed_data.get('category', 'general'),
                        quality=feed_data.get('quality', 'medium'),
                        language=feed_data.get('language', 'fr'),
                        country=country,
                    )
                    if feed_id:
                        added += 1
                    else:
                        errors.append(f"Flux déjà existant: {feed_data['url']}")

            return jsonify({
                'success': True,
                'message': f'{added} flux ajoutés',
                'added': added,
                'errors': errors if errors else None
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur ajout bulk feeds: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # GET /api/feeds/configured - Récupère les flux configurés actifs
    # ============================================================================

    @feeds_bp.route('/configured', methods=['GET'])
    def get_configured_feeds():
        """
        Récupère tous les flux RSS configurés et actifs avec leur pondération

        Returns:
            Liste des flux actifs avec métadonnées incluant la pondération
        """
        try:
            # Récupérer uniquement les flux actifs
            feeds = db_manager.get_rss_feeds(enabled_only=True)

            # Enrichir avec la pondération si disponible
            enriched_feeds = []
            for feed in feeds:
                enriched_feed = feed.copy()
                # Ajouter la pondération par défaut si non présente
                if 'weight' not in enriched_feed:
                    enriched_feed['weight'] = 1.0
                enriched_feeds.append(enriched_feed)

            return jsonify({
                'success': True,
                'feeds': enriched_feeds,
                'count': len(enriched_feeds),
                'timestamp': datetime.utcnow().isoformat(),
                'message': 'Flux configurés récupérés avec succès'
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération flux configurés: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # POST /api/update-feeds - Met à jour les flux RSS (route legacy)
    # ============================================================================

    @feeds_bp.route('/update-feeds', methods=['POST'])
    @superadmin_required
    def update_feeds():
        """
        Met à jour les flux RSS - Parse et stocke les articles

        Body JSON:
            {
                "feeds": ["url1", "url2", ...]
            }
        """
        try:
            data = request.get_json()
            feed_urls = data.get('feeds', [])

            if not feed_urls:
                return jsonify({
                    'success': False,
                    'error': 'Aucun flux fourni'
                }), 400

            # Récupérer le RSS Manager depuis la config de l'app
            rss_manager = current_app.config.get('RSS_MANAGER')

            if not rss_manager:
                logger.warning("[WARN] RSS_MANAGER non disponible, tentative import direct")
                try:
                    from Flask.rss_manager import RSSManager
                    rss_manager = RSSManager(db_manager)
                except Exception as e:
                    logger.error(f"[ERROR] Impossible de créer RSSManager: {e}")
                    return jsonify({
                        'success': False,
                        'error': 'RSS Manager non disponible'
                    }), 500

            # Appeler la vraie méthode de mise à jour
            results = rss_manager.update_feeds(feed_urls)

            return jsonify({
                'success': True,
                'results': results,
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur mise à jour flux: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # POST /api/test-feed - Test un flux RSS spécifique (route legacy)
    # ============================================================================

    @feeds_bp.route('/test-feed', methods=['POST'])
    @superadmin_required
    def test_feed():
        """
        Test un flux RSS spécifique - Route legacy pour compatibilité

        Body JSON:
            {
                "url": "https://example.com/rss"
            }
        """
        try:
            data = request.get_json()
            feed_url = data.get('url')

            if not feed_url:
                return jsonify({
                    'success': False,
                    'error': 'URL de flux requise'
                }), 400

            # Logique de test basique - vérifier si l'URL est valide
            import requests
            try:
                response = requests.get(feed_url, timeout=5)
                if response.status_code == 200:
                    # Vérifier si c'est du XML/RSS
                    content_type = response.headers.get('content-type', '')
                    is_rss = 'xml' in content_type.lower() or 'rss' in content_type.lower()

                    return jsonify({
                        'success': True,
                        'url': feed_url,
                        'status': 'valid',
                        'is_rss': is_rss,
                        'content_type': content_type,
                        'message': 'Flux RSS valide'
                    })
                else:
                    return jsonify({
                        'success': False,
                        'url': feed_url,
                        'status': 'invalid',
                        'error': f'HTTP {response.status_code}'
                    })
            except requests.RequestException as e:
                return jsonify({
                    'success': False,
                    'url': feed_url,
                    'status': 'error',
                    'error': str(e)
                })

        except Exception as e:
            logger.error(f"[ERROR] Erreur test flux RSS: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    # ============================================================================
    # GET /api/sources - Liste des sources RSS disponibles (route legacy)
    # ============================================================================

    @feeds_bp.route('/sources', methods=['GET'])
    def get_sources():
        """
        Liste des sources RSS disponibles - Route legacy pour compatibilité

        Returns:
            Liste des sources/catégories disponibles
        """
        try:
            # Récupérer les flux actifs
            feeds = db_manager.get_rss_feeds(enabled_only=True)

            # Extraire les sources uniques
            sources = {}
            for feed in feeds:
                category = feed.get('category', 'general')
                if category not in sources:
                    sources[category] = []
                sources[category].append({
                    'name': feed['name'],
                    'url': feed['url'],
                    'quality': feed.get('quality', 'medium')
                })

            return jsonify({
                'success': True,
                'sources': sources,
                'total_sources': len(sources),
                'total_feeds': len(feeds),
                'timestamp': datetime.utcnow().isoformat()
            })

        except Exception as e:
            logger.error(f"[ERROR] Erreur récupération sources: {e}")
            return jsonify({
                'success': False,
                'error': str(e)
            }), 500

    return feeds_bp
