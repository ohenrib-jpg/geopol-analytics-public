"""
Routes GEOPOL Academy
- /academy          -> lobby (missions + campagnes)
- /academy/<cat>    -> page categorie (3 colonnes par niveau)
- /academy/<cat>/<id> -> lecteur de cours (briefing panel)
"""
import json
import os
from functools import wraps
from flask import render_template, abort
from flask_login import current_user


CATALOG_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..', '..', 'static', 'academy', 'catalog.json'
)

_catalog_cache = None


def _load_catalog():
    global _catalog_cache
    if _catalog_cache is None:
        with open(CATALOG_PATH, 'r', encoding='utf-8') as f:
            _catalog_cache = json.load(f)
    return _catalog_cache


def _require_superadmin(f):
    """Mode fantome : Academy accessible uniquement aux super-admins."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated or not getattr(current_user, 'is_superadmin', False):
            abort(404)
        return f(*args, **kwargs)
    return decorated


def register_routes(bp):

    @bp.route('/')
    @_require_superadmin
    def lobby():
        catalog = _load_catalog()
        return render_template('academy.html', catalog=catalog)

    @bp.route('/<category_id>')
    @_require_superadmin
    def category(category_id):
        catalog = _load_catalog()
        cat = None
        for c in catalog.get('categories', []):
            if c['id'] == category_id:
                cat = c
                break
        if cat is None:
            abort(404)
        return render_template('academy_category.html', category=cat, catalog=catalog)

    @bp.route('/<category_id>/<course_id>')
    @_require_superadmin
    def course(category_id, course_id):
        catalog = _load_catalog()
        cat = None
        for c in catalog.get('categories', []):
            if c['id'] == category_id:
                cat = c
                break
        if cat is None:
            abort(404)
        crs = None
        for c in cat.get('courses', []):
            if c['id'] == course_id:
                crs = c
                break
        if crs is None:
            abort(404)
        # Find prev/next in same level
        same_level = [x for x in cat['courses'] if x['level'] == crs['level']]
        idx = next((i for i, x in enumerate(same_level) if x['id'] == course_id), 0)
        prev_course = same_level[idx - 1] if idx > 0 else None
        next_course = same_level[idx + 1] if idx < len(same_level) - 1 else None
        # Campaign info
        campaign = None
        for camp in catalog.get('campaigns', []):
            if course_id in camp.get('course_ids', []):
                campaign = camp
                break
        return render_template(
            'academy_course.html',
            category=cat, course=crs, catalog=catalog,
            prev_course=prev_course, next_course=next_course,
            campaign=campaign
        )
