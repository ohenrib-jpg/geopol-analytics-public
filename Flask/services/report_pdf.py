"""
Flask/services/report_pdf.py
Export PDF des rapports IA, côté serveur, avec WeasyPrint (décision du 8 octobre 2026 : « (b) j'accepte l'installation »).

Pourquoi WeasyPrint plutôt que l'impression du navigateur seule : texte sélectionnable et recherchable, SVG conservés (jauge),
numéros de page et pied de page courant, signets, métadonnées du document, rendu identique quel que soit le navigateur ou
l'imprimante PDF de l'utilisateur. L'impression du navigateur reste disponible (`/rapport/<id>?print=1`) et sert de REPLI :
si WeasyPrint ou ses bibliothèques système (Pango, Cairo) manquent, `render_pdf` lève PdfUnavailable et la route renvoie
vers l'impression au lieu d'une erreur.

Sécurité : le rendu n'a le droit de charger que des images `data:` et des fichiers du dossier `static/` du site. Toute autre
adresse (http, https, file hors static) est refusée : le HTML d'un rapport contient du texte issu d'articles et du modèle, un
lien d'image ne doit jamais faire lire un fichier du serveur ni appeler une adresse interne.

Les PDF sont mis en cache (`instance/reports/pdf/<id>.pdf`) : un rapport archivé ne change plus.
"""

import html as _html
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

try:
    from Flask.services import report_theme
    from Flask.services.report_labels import labels
except ImportError:                                                  # exécution depuis le dossier Flask/
    from services import report_theme
    from services.report_labels import labels

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
STATIC_ROOT = ROOT / 'static'
CACHE_DIR = ROOT / 'instance' / 'reports' / 'pdf'


class PdfUnavailable(RuntimeError):
    """WeasyPrint (ou une de ses bibliothèques système) n'est pas utilisable sur ce serveur."""


def available() -> bool:
    try:
        import weasyprint  # noqa: F401
        return True
    except Exception:                                                 # ImportError, OSError (bibliothèque Pango absente)
        return False


def _fetcher(url: str):
    from weasyprint import default_url_fetcher
    if url.startswith('data:'):
        return default_url_fetcher(url)
    if url.startswith('file:///static/'):
        path = (STATIC_ROOT / url[len('file:///static/'):]).resolve()
        if STATIC_ROOT.resolve() in path.parents and path.is_file():
            return default_url_fetcher(path.as_uri())
    raise ValueError(f'ressource refusée dans un rapport : {url[:80]}')


def _page(article_html: str, title: str, lang: str, date_text: str) -> str:
    """Document HTML complet autour de l'<article> du rapport : titre, métadonnées, feuille de style PDF."""
    article = re.sub(r'<style\b[^>]*>[\s\S]*?</style>', '', article_html, count=1)      # la feuille PDF remplace celle de l'écran
    L = labels(lang)
    full_title = f'{title} — {date_text}' if date_text else title
    return ('<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8"><title>%s</title>'
            '<meta name="author" content="GEOPOL Analytics"><meta name="description" content="%s">'
            '<meta name="generator" content="GEOPOL Analytics — WeasyPrint"><style>%s</style></head><body>%s</body></html>') % (
        _html.escape(lang), _html.escape(full_title), _html.escape(L['brand_tagline']),
        report_theme.pdf_stylesheet(title, date_text), article)


def render_pdf(article_html: str, title: str, lang: str = 'fr', date_text: str = '') -> bytes:
    """PDF (octets) du document de rapport. Lève PdfUnavailable si WeasyPrint n'est pas utilisable."""
    try:
        from weasyprint import HTML
    except Exception as e:
        raise PdfUnavailable(str(e))
    html = _page(article_html, title, lang, date_text)
    try:
        return HTML(string=html, base_url=ROOT.as_uri() + '/', url_fetcher=_fetcher).write_pdf()
    except (OSError, ImportError) as e:                                # bibliothèque système chargée à la demande
        raise PdfUnavailable(str(e))


def filename(report: dict) -> str:
    day = str(report.get('generated_at') or '')[:10] or datetime.utcnow().strftime('%Y-%m-%d')
    return f"geopol_{report.get('domain', 'rapport')}_{report.get('lang', 'fr')}_{day}.pdf"


def _cache_path(report_id: int, cache_dir: Optional[Path] = None) -> Path:
    return (cache_dir or CACHE_DIR) / f'{int(report_id)}.pdf'


def cached(report_id: int, cache_dir: Optional[Path] = None) -> Optional[bytes]:
    path = _cache_path(report_id, cache_dir)
    try:
        return path.read_bytes() if path.is_file() and path.stat().st_size > 1000 else None
    except OSError:
        return None


def pdf_for_report(report: dict, cache_dir: Optional[Path] = None) -> bytes:
    """PDF d'un rapport archivé : depuis le cache, sinon rendu puis mis en cache. Lève PdfUnavailable."""
    hit = cached(report['id'], cache_dir)
    if hit:
        return hit
    L = labels(report.get('lang') or 'fr')
    date_text = str(report.get('generated_at') or '')[:16].replace('T', ' ') + ' UTC'
    pdf = render_pdf(report['html'], report.get('title') or L['type_default'], report.get('lang') or 'fr', date_text)
    path = _cache_path(report['id'], cache_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_bytes(pdf)
        os.replace(tmp, path)                                          # écriture atomique : jamais de PDF à moitié écrit
    except OSError as e:
        logger.warning("[REPORT-PDF] cache non écrit (%s) : %s", path, e)
    return pdf


def ensure_pdf(report: dict, cache_dir: Optional[Path] = None) -> bool:
    """Prépare le PDF après l'archivage (worker de génération), pour que la première consultation soit instantanée.
    Ne lève jamais : True si un PDF est disponible."""
    try:
        pdf_for_report(report, cache_dir)
        return True
    except PdfUnavailable as e:
        logger.info("[REPORT-PDF] WeasyPrint indisponible, PDF non préparé : %s", e)
    except Exception as e:
        logger.warning("[REPORT-PDF] préparation impossible : %s", e)
    return False


def _main() -> int:
    """python -m Flask.services.report_pdf : vérifie que le PDF serveur fonctionne sur CETTE machine (à lancer après l'installation)."""
    import shutil
    try:
        import weasyprint
        print(f'WeasyPrint {weasyprint.__version__} importé')
    except Exception as e:
        print(f'ECHEC : WeasyPrint inutilisable ({e})')
        print('  pip install weasyprint==63.1')
        print('  sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core fonts-liberation fonts-noto-cjk')
        return 1
    html = ('<article class="gp-report" lang="fr"><header class="gp-cover"><h1 class="gp-title">Contrôle</h1></header>'
            '<section class="gp-sec"><h2>1. Texte</h2><p>Été, œuvre, ça — 経済 — экономика — اقتصاد</p></section></article>')
    try:
        pdf = render_pdf(html, 'Contrôle GEOPOL', 'fr', 'maintenant')
    except PdfUnavailable as e:
        print(f'ECHEC : bibliothèque système manquante ({e})')
        return 1
    print(f'OK : PDF de {len(pdf)} octets produit')
    if shutil.which('fc-list'):
        import subprocess
        cjk = subprocess.run(['fc-list', ':lang=zh'], capture_output=True, text=True).stdout.strip()
        print('Polices chinoises : ' + ('présentes' if cjk else 'ABSENTES (titres chinois en carrés) : sudo apt install fonts-noto-cjk'))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
