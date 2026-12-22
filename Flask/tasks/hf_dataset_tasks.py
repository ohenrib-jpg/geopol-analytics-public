"""
Taches Celery -- Ingestion datasets HuggingFace dans document_content.

Les datasets sont telecharges en streaming (pas de RAM burst),
decoupes en sections, puis inseres dans document_content.
Le RAG incremental (archive domain) les indexe ensuite dans FAISS.

Beat : mardi + vendredi a 3h, queue slow.
"""

import logging
import time
import hashlib
from Flask.celery_app import celery_app

logger = logging.getLogger(__name__)

# ── Catalogue des datasets a ingerer ──────────────────────────────────────

HF_DATASETS = [
    {
        'name': 'winddude/wikipedia-finance-articles',
        'split': 'train',
        'text_field': 'text',
        'title_field': 'title',
        'source_tag': 'hf:wikipedia-finance',
        'max_docs': 5000,
        'min_text_len': 100,
    },
    {
        'name': 'ccdv/govreport-summarization',
        'split': 'train',
        'text_field': 'report',
        'title_field': None,
        'source_tag': 'hf:govreport',
        'max_docs': 3000,
        'min_text_len': 200,
    },
]


def _doc_hash(source_tag: str, idx: int, title: str) -> str:
    """Hash unique pour dedup dans document_content."""
    raw = f"{source_tag}:{idx}:{title or ''}"
    return hashlib.md5(raw.encode()).hexdigest()[:16]


def _chunk_text(text: str, max_chars: int = 3000) -> list:
    """Decoupe un texte long en sections de max_chars caracteres sur limites de phrases."""
    if len(text) <= max_chars:
        return [text]

    chunks = []
    current = []
    current_len = 0

    for sentence in text.replace('\n', ' ').split('. '):
        sentence = sentence.strip()
        if not sentence:
            continue
        slen = len(sentence) + 2
        if current_len + slen > max_chars and current:
            chunks.append('. '.join(current) + '.')
            current = [sentence]
            current_len = slen
        else:
            current.append(sentence)
            current_len += slen

    if current:
        chunks.append('. '.join(current))

    return chunks


@celery_app.task(name='geopol.hf.ingest_datasets', bind=True,
                 time_limit=3600, soft_time_limit=3300,
                 max_retries=1)
def ingest_hf_datasets(self):
    """
    Ingere les datasets HuggingFace dans document_content.
    Streaming mode pour eviter surcharge RAM.
    Dedup par source_file unique (hf:<dataset>:<hash>).
    """
    try:
        from datasets import load_dataset
    except ImportError:
        logger.error("[HF] pip package 'datasets' non installe")
        return {'success': False, 'error': 'datasets package missing'}

    try:
        app = _get_app()
    except Exception as e:
        logger.error(f"[HF] Erreur init app: {e}")
        return {'success': False, 'error': str(e)}

    with app.app_context():
        total_inserted = 0
        results = {}

        for ds_config in HF_DATASETS:
            ds_name = ds_config['name']
            source_tag = ds_config['source_tag']
            text_field = ds_config['text_field']
            title_field = ds_config['title_field']
            max_docs = ds_config['max_docs']
            min_text_len = ds_config['min_text_len']

            logger.info(f"[HF] Demarrage ingestion: {ds_name}")
            t0 = time.time()

            try:
                ds = load_dataset(ds_name, split=ds_config['split'], streaming=True)
            except Exception as e:
                logger.error(f"[HF] Erreur chargement {ds_name}: {e}")
                results[ds_name] = f"error: {e}"
                continue

            # Connexion a la DB archiviste
            try:
                from Flask.archiviste_v4.core.database import ArchivisteDatabaseV4
                db = ArchivisteDatabaseV4()
                conn = db._get_connection()
                cursor = conn.cursor()
            except Exception as e:
                logger.error(f"[HF] Erreur connexion DB: {e}")
                results[ds_name] = f"db_error: {e}"
                continue

            # Compter les existants pour ce source_tag (dedup)
            cursor.execute(
                "SELECT COUNT(*) FROM document_content WHERE source_file LIKE ?",
                (f"{source_tag}:%",)
            )
            existing_count = cursor.fetchone()[0]
            if existing_count >= max_docs:
                logger.info(f"[HF] {ds_name}: deja {existing_count}/{max_docs} docs, skip")
                results[ds_name] = f"skip ({existing_count} existants)"
                conn.close()
                continue

            remaining = max_docs - existing_count
            inserted = 0
            batch = []
            BATCH_SIZE = 100

            for idx, item in enumerate(ds):
                if inserted >= remaining:
                    break

                text = item.get(text_field, '')
                if not text or len(text) < min_text_len:
                    continue

                title = item.get(title_field, '') if title_field else ''
                if not title:
                    title = text[:80].strip()

                doc_id = _doc_hash(source_tag, idx, title)
                source_file = f"{source_tag}:{doc_id}"

                # Chunker les textes longs
                chunks = _chunk_text(text, max_chars=3000)

                for ci, chunk in enumerate(chunks):
                    section_title = title if ci == 0 else f"{title} (part {ci+1})"
                    batch.append((
                        f"{source_tag}_{doc_id}_{ci}",  # document_id
                        source_file,                     # source_file
                        ci + 1,                          # page (chunk index)
                        section_title,                   # section_title
                        chunk,                           # text_content
                    ))

                inserted += 1

                # Flush batch
                if len(batch) >= BATCH_SIZE:
                    cursor.executemany("""
                        INSERT OR IGNORE INTO document_content
                        (document_id, source_file, page, section_title, text_content)
                        VALUES (?, ?, ?, ?, ?)
                    """, batch)
                    conn.commit()
                    batch = []

                # Log progression
                if inserted % 500 == 0:
                    logger.info(f"[HF] {ds_name}: {inserted}/{remaining} docs ingeres")

            # Flush dernier batch
            if batch:
                cursor.executemany("""
                    INSERT OR IGNORE INTO document_content
                    (document_id, source_file, page, section_title, text_content)
                    VALUES (?, ?, ?, ?, ?)
                """, batch)
                conn.commit()

            conn.close()
            elapsed = time.time() - t0
            total_inserted += inserted
            results[ds_name] = f"{inserted} docs en {elapsed:.1f}s"
            logger.info(f"[HF] {ds_name}: {inserted} docs ingeres en {elapsed:.1f}s")

        import gc
        gc.collect()

        logger.info(f"[HF] Ingestion terminee: {total_inserted} docs au total")
        return {
            'success': True,
            'total_inserted': total_inserted,
            'datasets': results,
        }


def _get_app():
    """Cree/recupere l'app Flask."""
    from Flask.tasks.task_utils import _get_app as _shared_get_app
    return _shared_get_app()
