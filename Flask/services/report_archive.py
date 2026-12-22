"""
Flask/services/report_archive.py
Archive permanente des rapports IA : table PostgreSQL `ia_reports` + mise à disposition de l'Archiviste.

Avant (audit rapports D5) : UN seul fichier `latest_<domaine>[_<langue>].json` par domaine, écrasé à chaque génération : pas
d'historique, pas d'identifiant, pas de lien permanent, aucune comparaison dans le temps. Décision du 8 octobre 2026 :
conservation SANS limite de durée, et rapports consultables par l'Archiviste.

  - `ia_reports` : un enregistrement par rapport (HTML complet, texte Markdown, sections, sources citées, chaînes causales,
    mesures de qualité, statistiques du corpus, instantané de marché) ; clé d'unicité (domaine, langue, date de génération) :
    rejouer l'enregistrement d'un même rapport ne crée pas de doublon ;
  - Archiviste : le texte du rapport est versé dans `document_content` (SQLite `archiviste_v4.db`) sous
    `source_file = 'rapport-ia:<domaine>:<langue>:<AAAAMMJJHHMM>'`, une section par section du rapport. Le texte est donc
    trouvé par la recherche documentaire de l'Archiviste. L'indexation RAG des documents (rag_indexer) IGNORE ces lignes :
    un rapport ne doit pas servir de source au rapport suivant (le modèle citerait ses propres conclusions comme faits).

Résilience (décision du 8 octobre 2026 : « résiliente, interrogeable par l'Archiviste, exclue du RAG ») :
  - CHAQUE rapport est d'abord écrit sur disque (`instance/reports/archive/pending/…json.gz`, atomique), PUIS inséré en base ;
    l'insertion réussie déplace le fichier vers `archive/stored/AAAA/MM/`. Une base indisponible au moment de la génération ne
    fait donc perdre aucun rapport : les fichiers restés dans `pending/` sont rejoués à la génération suivante
    (`replay_pending`) ;
  - `restore_from_files` reconstruit la table à partir des fichiers (base perdue, migration) sans doublon ;
  - `verify` compare la base et les fichiers ; ligne de commande : `python -m Flask.services.report_archive verify|restore`.
  La sauvegarde hors serveur (module backup) contient déjà la table `ia_reports` (pg_dump complet) et `archiviste_v4.db`.

Le module ne lève jamais vers l'appelant (la génération du rapport ne doit pas échouer parce que l'archive est indisponible) :
les fonctions retournent None / [] et journalisent.
"""

import gzip
import json
import logging
import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

ARCHIVISTE_PREFIX = 'rapport-ia:'
ARCHIVE_DIR = Path(__file__).resolve().parents[2] / 'instance' / 'reports' / 'archive'

DDL = [
    """CREATE TABLE IF NOT EXISTS ia_reports (
        id            SERIAL PRIMARY KEY,
        domain        TEXT NOT NULL,
        lang          TEXT NOT NULL,
        report_type   TEXT,
        query         TEXT,
        generated_at  TIMESTAMP NOT NULL,
        title         TEXT,
        model         TEXT,
        provider      TEXT,
        html          TEXT,
        markdown      TEXT,
        takeaways     TEXT,
        sections      TEXT,
        citations     TEXT,
        chains        TEXT,
        quality       TEXT,
        corpus        TEXT,
        snapshot      TEXT,
        articles_used INTEGER DEFAULT 0,
        rag_docs      INTEGER DEFAULT 0,
        created_at    TIMESTAMP DEFAULT NOW(),
        UNIQUE (domain, lang, generated_at)
    )""",
    "ALTER TABLE ia_reports ADD COLUMN IF NOT EXISTS query TEXT",
    "CREATE INDEX IF NOT EXISTS idx_ia_reports_dom_lang ON ia_reports (domain, lang, generated_at DESC)",
]

LIST_COLUMNS = ('id', 'domain', 'lang', 'report_type', 'query', 'generated_at', 'title', 'model', 'provider', 'articles_used',
                'rag_docs', 'takeaways', 'quality', 'corpus')
JSON_COLUMNS = ('sections', 'citations', 'chains', 'quality', 'corpus', 'snapshot')


def _utc_naive(value) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    except (TypeError, ValueError):
        return datetime.utcnow()


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


_table_ready = False


def ensure_table(conn) -> None:
    """Crée la table au premier usage du processus (les ordres DDL ne sont pas rejoués à chaque requête)."""
    global _table_ready
    if _table_ready:
        return
    cur = conn.cursor()
    for statement in DDL:
        cur.execute(statement)
    conn.commit()
    _table_ready = True


def archive_id(domain: str, lang: str, generated_at) -> str:
    return f"{domain}:{lang}:{_utc_naive(generated_at).strftime('%Y%m%d%H%M')}"


PAYLOAD_COLUMNS = ('domain', 'lang', 'report_type', 'query', 'generated_at', 'title', 'model', 'provider', 'html', 'markdown',
                   'takeaways', 'sections', 'citations', 'chains', 'quality', 'corpus', 'snapshot', 'articles_used', 'rag_docs')


def _payload(*, domain, lang, html, document, model='', provider='', articles_used=0, rag_docs=0, snapshot=None,
             corpus_stats=None, query='') -> dict:
    try:
        from Flask.services.report_labels import report_type_label
    except ImportError:
        from services.report_labels import report_type_label
    return {
        'domain': domain, 'lang': lang, 'report_type': document.get('report_type') or domain, 'query': (query or '')[:2000],
        'generated_at': _utc_naive(document.get('generated_at')).isoformat(),
        'title': report_type_label(document.get('report_type') or domain, lang), 'model': model, 'provider': provider,
        'html': html, 'markdown': document.get('markdown', ''), 'takeaways': document.get('takeaways', ''),
        'sections': _json(document.get('sections', [])), 'citations': _json(document.get('citations', [])),
        'chains': _json(document.get('chains', [])), 'quality': _json(document.get('quality', {})),
        'corpus': _json(corpus_stats or document.get('stats', {})), 'snapshot': _json(snapshot or {}),
        'articles_used': int(articles_used or 0), 'rag_docs': int(rag_docs or 0),
    }


def _file_name(payload: dict) -> str:
    return f"{payload['domain']}_{payload['lang']}_{_utc_naive(payload['generated_at']).strftime('%Y%m%d%H%M')}.json.gz"


def _stored_dir(payload: dict, root: Path) -> Path:
    when = _utc_naive(payload['generated_at'])
    return root / 'stored' / f'{when:%Y}' / f'{when:%m}'


def _write_gz(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    with gzip.open(tmp, 'wt', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, path)                                             # atomique : jamais de fichier à moitié écrit
    return path


def _read_gz(path: Path) -> Optional[dict]:
    try:
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) and data.get('html') and data.get('domain') else None
    except (OSError, ValueError, EOFError):
        return None


def _insert(cur, p: dict, overwrite: bool = True) -> Optional[int]:
    """INSERT idempotent sur (domaine, langue, date). Retourne l'identifiant (None si `overwrite` est faux et que la ligne existe)."""
    conflict = ("DO UPDATE SET html = EXCLUDED.html, markdown = EXCLUDED.markdown" if overwrite else "DO NOTHING")
    cur.execute(
        "INSERT INTO ia_reports (domain, lang, report_type, query, generated_at, title, model, provider, html, markdown, takeaways, "
        "sections, citations, chains, quality, corpus, snapshot, articles_used, rag_docs) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        f"ON CONFLICT (domain, lang, generated_at) {conflict} RETURNING id",
        tuple(_utc_naive(p[c]) if c == 'generated_at' else p[c] for c in PAYLOAD_COLUMNS))
    row = cur.fetchone()
    return row[0] if row else None


def save_report(db_manager, *, domain: str, lang: str, html: str, document: dict, model: str = '', provider: str = '',
                articles_used: int = 0, rag_docs: int = 0, snapshot: Optional[dict] = None,
                corpus_stats: Optional[dict] = None, query: str = '', archive_dir: Optional[Path] = None) -> Optional[int]:
    """Enregistre un rapport : fichier d'abord (`pending/`), base ensuite ; l'insertion réussie range le fichier dans `stored/`.
    Idempotent sur domaine + langue + date de génération. Retourne l'identifiant en base, ou None (le fichier reste alors dans
    `pending/` et sera rejoué par `replay_pending`)."""
    if not html or not document:
        return None
    root = archive_dir or ARCHIVE_DIR
    payload = _payload(domain=domain, lang=lang, html=html, document=document, model=model, provider=provider,
                       articles_used=articles_used, rag_docs=rag_docs, snapshot=snapshot, corpus_stats=corpus_stats, query=query)
    pending = None
    try:
        pending = _write_gz(root / 'pending' / _file_name(payload), payload)
    except OSError as e:
        logger.warning("[REPORT-ARCHIVE] copie sur disque impossible : %s", e)
    if db_manager is None:
        return None
    conn = None
    try:
        conn = db_manager.get_connection()
        ensure_table(conn)
        report_id = _insert(conn.cursor(), payload)
        conn.commit()
        logger.info("[REPORT-ARCHIVE] %s [%s] archivé (id=%s)", domain, lang, report_id)
        if pending is not None:
            try:
                target = _stored_dir(payload, root) / pending.name
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(pending, target)
            except OSError as e:
                logger.warning("[REPORT-ARCHIVE] fichier non rangé dans stored/ : %s", e)
        return report_id
    except Exception as e:
        logger.warning("[REPORT-ARCHIVE] base indisponible, le rapport reste dans pending/ (rejoué plus tard) : %s", e)
        try:
            if conn is not None:
                conn.rollback()
        except Exception:
            pass
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def replay_pending(db_manager, archive_dir: Optional[Path] = None) -> int:
    """Rejoue les rapports restés dans `pending/` (base indisponible lors de leur génération). Retourne le nombre inséré."""
    root = archive_dir or ARCHIVE_DIR
    files = sorted((root / 'pending').glob('*.json.gz')) if db_manager is not None else []
    done = 0
    for path in files:
        payload = _read_gz(path)
        if payload is None:
            logger.warning("[REPORT-ARCHIVE] fichier illisible laissé en place : %s", path)
            continue
        conn = None
        try:
            conn = db_manager.get_connection()
            ensure_table(conn)
            _insert(conn.cursor(), payload)
            conn.commit()
            target = _stored_dir(payload, root) / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)
            done += 1
        except Exception as e:
            logger.warning("[REPORT-ARCHIVE] rejeu impossible (%s) : %s", path.name, e)
            break                                                       # base toujours indisponible : inutile d'insister
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    if done:
        logger.info("[REPORT-ARCHIVE] %d rapport(s) rejoué(s) depuis pending/", done)
    return done


def restore_from_files(db_manager, archive_dir: Optional[Path] = None, archiviste: bool = False) -> dict:
    """Reconstruit la table `ia_reports` à partir des fichiers (pending + stored) : base perdue ou migrée. Sans doublon.
    `archiviste=True` reverse aussi le texte dans l'Archiviste. Retourne {'files', 'inserted', 'already', 'unreadable'}."""
    root = archive_dir or ARCHIVE_DIR
    result = {'files': 0, 'inserted': 0, 'already': 0, 'unreadable': 0}
    if db_manager is None:
        return result
    conn = db_manager.get_connection()
    try:
        ensure_table(conn)
        cur = conn.cursor()
        for path in sorted(root.glob('**/*.json.gz')):
            result['files'] += 1
            payload = _read_gz(path)
            if payload is None:
                result['unreadable'] += 1
                continue
            if _insert(cur, payload, overwrite=False) is None:
                result['already'] += 1
                continue
            result['inserted'] += 1
            if archiviste:
                ingest_into_archiviste(payload['domain'], payload['lang'], payload['generated_at'],
                                       {'markdown': payload['markdown']})
        conn.commit()
    finally:
        conn.close()
    return result


def verify(db_manager, archive_dir: Optional[Path] = None) -> dict:
    """Compare la base et les fichiers : {'db', 'files', 'pending', 'missing_in_db', 'missing_files'} (clés domaine:langue:date)."""
    root = archive_dir or ARCHIVE_DIR
    files = {}
    for path in root.glob('**/*.json.gz'):
        payload = _read_gz(path)
        if payload:
            files[f"{payload['domain']}:{payload['lang']}:{_utc_naive(payload['generated_at']).strftime('%Y%m%d%H%M')}"] = path
    in_db = set()
    if db_manager is not None:
        conn = db_manager.get_connection()
        try:
            ensure_table(conn)
            cur = conn.cursor()
            cur.execute("SELECT domain, lang, generated_at FROM ia_reports")
            in_db = {f"{d}:{l}:{_utc_naive(g).strftime('%Y%m%d%H%M')}" for d, l, g in cur.fetchall()}
        finally:
            conn.close()
    return {'db': len(in_db), 'files': len(files), 'pending': len(list((root / 'pending').glob('*.json.gz'))),
            'missing_in_db': sorted(set(files) - in_db), 'missing_files': sorted(in_db - set(files))}


def _row_to_dict(columns, row) -> dict:
    out = {}
    for col, val in zip(columns, row):
        if col in JSON_COLUMNS and isinstance(val, str):
            try:
                val = json.loads(val)
            except ValueError:
                pass
        elif isinstance(val, datetime):
            val = val.isoformat()
        out[col] = val
    return out


def list_reports(db_manager, domain: str = None, lang: str = None, q: str = None, limit: int = 50, offset: int = 0) -> dict:
    """{'items': [...sans HTML...], 'total': n}, du plus récent au plus ancien. `q` : mots présents dans le texte du rapport."""
    result = {'items': [], 'total': 0}
    if db_manager is None:
        return result
    conn = None
    try:
        conn = db_manager.get_connection()
        ensure_table(conn)
        cur = conn.cursor()
        where, params = [], []
        if domain:
            where.append('domain = ?')
            params.append(domain)
        if lang:
            where.append('lang = ?')
            params.append(lang)
        for word in [w for w in re.split(r'\s+', (q or '').strip()) if w][:6]:
            where.append("(LOWER(markdown) LIKE ? OR LOWER(title) LIKE ?)")
            params += [f'%{word.lower()}%'] * 2
        clause = (' WHERE ' + ' AND '.join(where)) if where else ''
        cur.execute(f'SELECT COUNT(*) FROM ia_reports{clause}', params)
        result['total'] = cur.fetchone()[0]
        cur.execute(f"SELECT {', '.join(LIST_COLUMNS)} FROM ia_reports{clause} ORDER BY generated_at DESC, id DESC LIMIT ? OFFSET ?",
                    params + [max(1, min(int(limit), 200)), max(0, int(offset))])
        result['items'] = [_row_to_dict(LIST_COLUMNS, r) for r in cur.fetchall()]
    except Exception as e:
        logger.warning("[REPORT-ARCHIVE] liste impossible : %s", e)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return result


def get_report(db_manager, report_id: int) -> Optional[dict]:
    """Rapport complet (HTML compris) ou None."""
    if db_manager is None:
        return None
    columns = ('id', 'domain', 'lang', 'report_type', 'query', 'generated_at', 'title', 'model', 'provider', 'html', 'markdown',
               'takeaways', 'sections', 'citations', 'chains', 'quality', 'corpus', 'snapshot', 'articles_used', 'rag_docs')
    conn = None
    try:
        conn = db_manager.get_connection()
        ensure_table(conn)
        cur = conn.cursor()
        cur.execute(f"SELECT {', '.join(columns)} FROM ia_reports WHERE id = ?", (int(report_id),))
        row = cur.fetchone()
        return _row_to_dict(columns, row) if row else None
    except Exception as e:
        logger.warning("[REPORT-ARCHIVE] lecture impossible : %s", e)
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def latest(db_manager, domain: str, lang: str) -> Optional[dict]:
    """Dernier rapport archivé d'un domaine dans une langue (HTML compris) ou None."""
    found = list_reports(db_manager, domain=domain, lang=lang, limit=1)
    return get_report(db_manager, found['items'][0]['id']) if found['items'] else None


def neighbours(db_manager, report: dict) -> dict:
    """Rapports précédent et suivant du même domaine et de la même langue ({'previous': id|None, 'next': id|None})."""
    out = {'previous': None, 'next': None}
    if db_manager is None or not report:
        return out
    conn = None
    try:
        conn = db_manager.get_connection()
        cur = conn.cursor()
        cur.execute("SELECT id FROM ia_reports WHERE domain = ? AND lang = ? AND generated_at < ? ORDER BY generated_at DESC LIMIT 1",
                    (report['domain'], report['lang'], _utc_naive(report['generated_at'])))
        row = cur.fetchone()
        out['previous'] = row[0] if row else None
        cur.execute("SELECT id FROM ia_reports WHERE domain = ? AND lang = ? AND generated_at > ? ORDER BY generated_at ASC LIMIT 1",
                    (report['domain'], report['lang'], _utc_naive(report['generated_at'])))
        row = cur.fetchone()
        out['next'] = row[0] if row else None
    except Exception as e:
        logger.debug("[REPORT-ARCHIVE] voisins impossibles : %s", e)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return out


def twin(db_manager, report: dict, max_hours: float = 4.0) -> Optional[dict]:
    """Version dans l'autre langue du même cycle ({'id', 'lang'}) : même domaine, écart de moins de `max_hours` heures."""
    if db_manager is None or not report:
        return None
    other = 'en' if report.get('lang') == 'fr' else 'fr'
    conn = None
    try:
        conn = db_manager.get_connection()
        cur = conn.cursor()
        ref = _utc_naive(report['generated_at'])
        cur.execute("SELECT id, generated_at FROM ia_reports WHERE domain = ? AND lang = ? "
                    "ORDER BY ABS(EXTRACT(EPOCH FROM (generated_at - ?))) ASC LIMIT 1", (report['domain'], other, ref))
        row = cur.fetchone()
        if row and abs((_utc_naive(row[1]) - ref).total_seconds()) <= max_hours * 3600:
            return {'id': row[0], 'lang': other}
    except Exception as e:
        logger.debug("[REPORT-ARCHIVE] jumeau impossible : %s", e)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
    return None


# ── Archiviste ───────────────────────────────────────────────────────────────

def archiviste_sections(document: dict, markdown_text: str, lang: str) -> List[Dict]:
    """Sections du rapport au format `ingest_document` : une section par section du rapport (Points clés compris)."""
    pieces = re.split(r'(?m)^##\s+', markdown_text or '')
    sections = []
    for n, piece in enumerate(p for p in pieces if p.strip()):
        head, _, body = piece.partition('\n')
        sections.append({
            'page': n + 1, 'section_title': head.strip()[:200], 'text_content': (body.strip() or head.strip()),
            'keywords': [], 'asset_classes': [], 'crisis_types': [], 'mechanisms': [],
        })
    return sections


def ingest_into_archiviste(domain: str, lang: str, generated_at, document: dict, db_path: str = None) -> int:
    """Verse le texte du rapport dans `document_content` de l'Archiviste ; retourne le nombre de sections (0 si indisponible)."""
    try:
        if db_path is None:
            try:
                from Flask.database_paths import get_database_path
            except ImportError:
                from database_paths import get_database_path
            db_path = get_database_path('archiviste_v4.db')
        if not db_path or not os.path.exists(db_path):
            logger.debug("[REPORT-ARCHIVE] base de l'Archiviste absente (%s) : versement ignoré", db_path)
            return 0
        sections = archiviste_sections(document, document.get('markdown', ''), lang)
        if not sections:
            return 0
        source = f"{ARCHIVISTE_PREFIX}{archive_id(domain, lang, generated_at)}"
        conn = sqlite3.connect(db_path, timeout=10)
        try:
            for s in sections:
                conn.execute(
                    "INSERT OR REPLACE INTO document_content (document_id, source_file, page, section_title, text_content, "
                    "keywords, asset_classes, crisis_types, mechanisms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (source, source, s['page'], s['section_title'], s['text_content'], '[]', '[]', '[]', '[]'))
            conn.commit()
        finally:
            conn.close()
        logger.info("[REPORT-ARCHIVE] %s versé à l'Archiviste (%d sections)", source, len(sections))
        return len(sections)
    except Exception as e:
        logger.warning("[REPORT-ARCHIVE] versement à l'Archiviste impossible : %s", e)
        return 0


def _main(argv=None) -> int:
    """python -m Flask.services.report_archive verify|restore|replay [--env CHEMIN/.env] [--archiviste]"""
    import argparse
    parser = argparse.ArgumentParser(description="Archive des rapports IA : contrôle, rejeu, restauration depuis les fichiers")
    parser.add_argument('action', choices=('verify', 'replay', 'restore'))
    parser.add_argument('--env', default=None, help="chemin du fichier .env (DATABASE_URL)")
    parser.add_argument('--archiviste', action='store_true', help="restore : reverse aussi le texte dans l'Archiviste")
    args = parser.parse_args(argv)
    try:
        from dotenv import load_dotenv
        load_dotenv(args.env) if args.env else load_dotenv()
    except ImportError:
        pass
    url = os.environ.get('DATABASE_URL')
    if not url:
        print('DATABASE_URL absente : utilisez --env /chemin/.env')
        return 2
    import psycopg2
    from Flask.database_pg import PgConnection

    class _Db:
        def get_connection(self):
            return PgConnection(psycopg2.connect(url))
    db = _Db()
    if args.action == 'verify':
        report = verify(db)
        print(f"Base : {report['db']} rapports · fichiers : {report['files']} · en attente : {report['pending']}")
        print(f"Absents de la base ({len(report['missing_in_db'])}) : {', '.join(report['missing_in_db'][:10]) or '—'}")
        print(f"Sans fichier ({len(report['missing_files'])}) : {', '.join(report['missing_files'][:10]) or '—'}")
        return 0 if not report['missing_in_db'] else 1
    if args.action == 'replay':
        print(f"{replay_pending(db)} rapport(s) rejoué(s)")
        return 0
    print(restore_from_files(db, archiviste=args.archiviste))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
