"""
RAG Indexer v2 — GEOPOL Analytics
===================================
Indexeur multi-source avec BGE-M3 via micro-service ONNX UNIQUEMENT.
PAS de fallback local (SentenceTransformer/PyTorch) — le service HTTP est requis.
"""

import os
import gc
import hashlib
import json
import logging
import sqlite3
import time
import re
from contextlib import contextmanager
from typing import List, Dict, Optional, Tuple, Any
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

try:
    import fcntl
except ImportError:                 # poste Windows : pas de verrou entre processus
    fcntl = None

logger = logging.getLogger(__name__)

# ── Pré-chargement faiss (avant que la RAM soit saturée par RoBERTa/spaCy) ───
_faiss_module = None
try:
    import faiss as _faiss_module
    logger.info(f"[FAISS] Module chargé: {_faiss_module.__file__}")
except ImportError as _e:
    logger.warning(f"[FAISS] Import initial échoué: {_e} — retry possible via importlib")

# ── Configuration depuis rag_config.json (avec fallbacks hardcodés) ───────────

def _load_rag_config() -> dict:
    """Charge la config RAG depuis Flask/config/rag_config.json."""
    config_path = os.path.join(
        os.path.dirname(__file__), "config", "rag_config.json"
    )
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

_RAG_CONFIG = _load_rag_config()
_CHUNKING = _RAG_CONFIG.get('chunking', {})
_FAISS_CFG = _RAG_CONFIG.get('faiss', {})
_EMBEDDER_CFG = _RAG_CONFIG.get('embedder', {})

# ── Constantes ─────────────────────────────────────────────────────────────────
EMBEDDING_DIM   = _EMBEDDER_CFG.get('dimension', 1024)
CHUNK_CHARS     = _CHUNKING.get('chunk_chars', 2048)
OVERLAP_CHARS   = _CHUNKING.get('overlap_chars', 256)
MIN_CHUNK_CHARS = _CHUNKING.get('min_chunk_chars', 50)
EMBED_BATCH     = _EMBEDDER_CFG.get('batch_size', 16)
PREFER_ONNX     = _EMBEDDER_CFG.get('prefer_onnx_fp16', True)
FRESHNESS_SKIP_H = _FAISS_CFG.get('freshness_skip_hours', 2)

CHUNK_META_LIMIT = 1200     # texte d'un morceau gardé dans les métadonnées (et base de son empreinte)
# Attente du verrou d'écriture d'un domaine : une reconstruction attend la fin d'une passe incrémentale (au plus
# environ 15 min) ; une passe incrémentale n'attend pas, elle laisse le domaine au cycle suivant.
WRITE_WAIT_FULL_S = 1800
WRITE_WAIT_DEDUPE_S = 600


def chunk_key(source: str, text: str) -> str:
    """Empreinte d'un morceau : même source et même texte = même morceau. Un morceau déjà indexé n'est pas ajouté une
    seconde fois (mesure du 26/10/2026 sur le serveur : 90 % de morceaux identiques dans `security`, 50 % dans
    `archive`)."""
    return hashlib.sha1(f"{source}\x1f{(text or '')[:CHUNK_META_LIMIT]}".encode('utf-8')).hexdigest()[:20]


def first_occurrences(metadata: List[Dict]) -> List[int]:
    """Positions à garder pour dédoublonner un index existant : la première occurrence de chaque empreinte."""
    seen, keep = set(), []
    for i, m in enumerate(metadata):
        h = m.get('h') or chunk_key(m.get('source', ''), m.get('text', ''))
        if h not in seen:
            seen.add(h)
            keep.append(i)
    return keep


INDEX_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "instance", "rag_indexes"
)
STATE_FILE = os.path.join(INDEX_DIR, "indexer_state.json")

DOMAIN_INITIAL_LIMITS = _FAISS_CFG.get('initial_limits', {
    'rss':          30_000,
    'economic':     10_000,
    'conflict':      5_000,
    'social':       15_000,
    'sdr':           1_000,
    'demo':          5_000,
    'archive':       2_000,
    'security':        500,
    'intelligence':    350,
})


# ══════════════════════════════════════════════════════════════════════════════
# RagEmbedder — Singleton BGE-M3 via micro-service UNIQUEMENT
# ══════════════════════════════════════════════════════════════════════════════

class RagEmbedder:
    """
    Encapsule BGE-M3 via micro-service HTTP UNIQUEMENT.
    PAS de fallback local — le service est requis.

    Logique de resilience :
    - Sub-batch de 4 textes (adapte au CPU du VPS)
    - Timeout proportionnel : 15s par texte dans le sub-batch
    - Retry avec backoff sur timeout (le service est lent, pas mort)
    - Circuit breaker souple : 10 echecs consecutifs = pause 120s
    - Les sub-batches en echec sont sautes, pas fatals
    """

    _instance: Optional['RagEmbedder'] = None
    _SERVICE_URL = 'http://127.0.0.1:5099'
    _CB_MAX_FAILURES = 10
    _CB_COOLDOWN_SEC = 120
    _SUB_BATCH_SIZE = 4
    _TIMEOUT_PER_TEXT = 15  # secondes par texte dans un sub-batch
    _MAX_RETRIES = 2

    def __init__(self):
        self.model = None
        self._loaded = False
        self._backend = None
        self._service_available = None
        self._svc_consecutive_failures = 0
        self._svc_circuit_open_until = 0.0

        # Tenter la connexion — si echec, _ensure_loaded() reessayera plus tard
        if self._check_service():
            self._backend = 'service'
            logger.info("[EMBED] Micro-service BGE-M3 detecte sur %s", self._SERVICE_URL)
        else:
            self._backend = None
            logger.warning("[EMBED] BGE-M3 pas encore pret — reconnexion automatique au premier encode()")
        self._loaded = True

    def _check_service(self) -> bool:
        """Teste si le micro-service BGE-M3 repond sur localhost:5099."""
        try:
            import urllib.request
            req = urllib.request.Request(f'{self._SERVICE_URL}/health', method='GET')
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read())
                    if data.get('status') == 'ok':
                        self._service_available = True
                        return True
        except Exception:
            pass
        self._service_available = False
        return False

    @classmethod
    def get_instance(cls) -> 'RagEmbedder':
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _ensure_loaded(self):
        if self._backend == 'service':
            return
        # Retry avec attente progressive (BGE boot ~25s, create_app ~4min)
        for attempt in range(6):
            if self._check_service():
                self._backend = 'service'
                self._service_available = True
                self._svc_consecutive_failures = 0
                self._svc_circuit_open_until = 0.0
                logger.info("[EMBED] Micro-service BGE-M3 disponible (reconnexion)")
                return
            import time as _t
            _t.sleep(10)
        self._backend = None
        logger.error("[EMBED] Service BGE-M3 indisponible apres 60s — AUCUN fallback local")

    def _call_service(self, texts: List[str], timeout: float) -> Optional[np.ndarray]:
        """Appel HTTP unique au service BGE. Retourne les vecteurs ou None."""
        import urllib.request
        payload = json.dumps({
            'texts': texts,
            'batch_size': len(texts)
        }).encode('utf-8')
        req = urllib.request.Request(
            f'{self._SERVICE_URL}/embed',
            data=payload,
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
            if 'vectors' not in data:
                raise ValueError(f"Reponse sans vectors: {data.get('error', '?')}")
            return np.array(data['vectors'], dtype=np.float32)

    def _encode_via_service(self, texts: List[str], batch_size: int = EMBED_BATCH) -> Optional[np.ndarray]:
        """
        Encode via le micro-service avec resilience :
        - Sub-batches de _SUB_BATCH_SIZE textes
        - Retry avec backoff sur echec
        - Sub-batches en echec sont sautes (pas fatals)
        - Circuit breaker souple (10 echecs, 120s cooldown)
        """
        import time as _time

        if not texts:
            return None

        # Circuit breaker : pause apres trop d'echecs consecutifs
        now = _time.monotonic()
        if self._svc_consecutive_failures >= self._CB_MAX_FAILURES:
            if now < self._svc_circuit_open_until:
                remaining = int(self._svc_circuit_open_until - now)
                logger.warning(f"[EMBED] Circuit breaker OUVERT — retry dans {remaining}s")
                return None
            # Tenter de reconnecter
            logger.info("[EMBED] Circuit breaker: tentative de reconnexion...")
            if not self._check_service():
                self._svc_circuit_open_until = now + self._CB_COOLDOWN_SEC
                logger.warning("[EMBED] Circuit breaker: service toujours indisponible")
                return None
            self._svc_consecutive_failures = 0
            logger.info("[EMBED] Circuit breaker: service BGE retabli")

        SB = self._SUB_BATCH_SIZE
        timeout = SB * self._TIMEOUT_PER_TEXT
        all_vectors = []

        for i in range(0, len(texts), SB):
            sub = texts[i:i + SB]
            success = False

            for attempt in range(1, self._MAX_RETRIES + 1):
                try:
                    vecs = self._call_service(sub, timeout=timeout)
                    all_vectors.append(vecs)
                    self._svc_consecutive_failures = 0
                    success = True
                    break
                except Exception as e:
                    if attempt < self._MAX_RETRIES:
                        wait = attempt * 5
                        logger.warning(
                            f"[EMBED] Sub-batch {i}-{i+len(sub)} tentative {attempt}/{self._MAX_RETRIES} "
                            f"echouee ({e}), retry dans {wait}s..."
                        )
                        _time.sleep(wait)
                    else:
                        self._svc_consecutive_failures += 1
                        logger.error(
                            f"[EMBED] Sub-batch {i}-{i+len(sub)} ABANDONNE apres {self._MAX_RETRIES} "
                            f"tentatives (failures={self._svc_consecutive_failures})"
                        )

            if not success:
                # Un sub-batch a echoue : on ne peut pas sauter (desalignement metas)
                # Retourner None pour ce batch — le batch suivant repart proprement
                logger.warning(
                    f"[EMBED] Batch interrompu a {i}/{len(texts)} "
                    f"({len(all_vectors)*SB} textes encodes sur {len(texts)})"
                )
                return None

        if not all_vectors:
            return None
        return np.concatenate(all_vectors, axis=0)

    def encode(self, texts: List[str], batch_size: int = EMBED_BATCH) -> Optional[np.ndarray]:
        """
        Encode via le micro-service UNIQUEMENT.
        Retourne les vecteurs disponibles (peut etre partiel si sub-batches sautes).
        """
        if not texts:
            return None

        if self._backend != 'service':
            if not self._check_service():
                self._backend = None
                logger.error("[EMBED] Service BGE-M3 indisponible — indexation impossible")
                return None
            self._backend = 'service'
            self._svc_consecutive_failures = 0
            self._svc_circuit_open_until = 0.0
            logger.info("[EMBED] BGE-M3 reconnecte, circuit breaker reset")

        return self._encode_via_service(texts, batch_size)

    def is_available(self, force_load: bool = False) -> bool:
        """Verifie si l'embedder est utilisable (service disponible)."""
        if force_load:
            self._ensure_loaded()
        return self._backend == 'service'

    @property
    def dimension(self) -> int:
        return EMBEDDING_DIM


# ══════════════════════════════════════════════════════════════════════════════
# TextChunker — Découpage en chunks
# ══════════════════════════════════════════════════════════════════════════════

class TextChunker:
    """Découpe un texte en chunks de taille cible avec chevauchement."""

    def __init__(
        self,
        chunk_chars: int = CHUNK_CHARS,
        overlap_chars: int = OVERLAP_CHARS,
        min_chars: int = MIN_CHUNK_CHARS
    ):
        self.chunk_chars = chunk_chars
        self.overlap_chars = overlap_chars
        self.min_chars = min_chars

    def chunk(self, text: str) -> List[str]:
        """Retourne une liste de chunks à partir d'un texte."""
        text = self._clean(text)
        if not text or len(text) < self.min_chars:
            return []

        if len(text) <= self.chunk_chars:
            return [text]

        chunks = []
        start = 0
        while start < len(text):
            end = start + self.chunk_chars

            if end >= len(text):
                chunk = text[start:]
            else:
                cut = self._find_sentence_boundary(text, end)
                chunk = text[start:cut]
                end = cut

            chunk = chunk.strip()
            if len(chunk) >= self.min_chars:
                chunks.append(chunk)

            start = end - self.overlap_chars
            if start <= 0 or start >= len(text):
                break

        return chunks

    @staticmethod
    def _clean(text: str) -> str:
        if not text:
            return ""
        text = re.sub(r'<[^>]{1,100}>', ' ', text)
        text = re.sub(r'\s+', ' ', text)
        return text.strip()

    @staticmethod
    def _find_sentence_boundary(text: str, pos: int) -> int:
        search_start = max(0, pos - 200)
        for sep in ('.', '!', '?', '\n', ';'):
            idx = text.rfind(sep, search_start, pos)
            if idx > search_start:
                return idx + 1
        return pos


# ══════════════════════════════════════════════════════════════════════════════
# FaissIndex — Wrappeur FAISS par domaine
# ══════════════════════════════════════════════════════════════════════════════

class FaissIndex:
    """Index FAISS persistant pour un domaine donné."""

    def __init__(self, domain: str, index_dir: str = INDEX_DIR):
        self.domain = domain
        self.index_dir = Path(index_dir)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.index_path = self.index_dir / f"idx_{domain}.index"
        self.meta_path = self.index_dir / f"idx_{domain}_meta.json"
        self.lock_path = self.index_dir / f"idx_{domain}.lock"
        self.index = None
        self.metadata: List[Dict] = []
        self.hashes = set()
        self._faiss_mod = None
        self._disk_sig = None       # état des fichiers au dernier chargement ou à la dernière sauvegarde de ce processus
        self._load()

    def _import_faiss(self):
        if self._faiss_mod is not None:
            return self._faiss_mod
        if _faiss_module is not None:
            self._faiss_mod = _faiss_module
            return _faiss_module
        try:
            import faiss
            self._faiss_mod = faiss
            return faiss
        except ImportError:
            try:
                import importlib
                faiss = importlib.import_module('faiss')
                self._faiss_mod = faiss
                logger.info(f"[FAISS:{self.domain}] faiss chargé via importlib")
                return faiss
            except Exception:
                logger.error(f"[FAISS:{self.domain}] faiss-cpu import échoué")
                return None

    def _signature(self):
        try:
            st = os.stat(self.meta_path)
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size

    def _read(self, faiss):
        sig = self._signature()     # pris avant la lecture : une écriture concurrente se verra au contrôle suivant
        index = faiss.read_index(str(self.index_path))
        with open(self.meta_path, 'r', encoding='utf-8') as f:
            metadata = json.load(f)
        self.index, self.metadata, self._disk_sig = index, metadata, sig
        self.hashes = {m.get('h') or chunk_key(m.get('source', ''), m.get('text', '')) for m in metadata}

    def _load(self):
        faiss = self._import_faiss()
        if faiss is None:
            return
        try:
            if self.index_path.exists() and self.meta_path.exists():
                self._read(faiss)
                logger.info(f"[FAISS:{self.domain}] Index chargé — {self.index.ntotal} vecteurs")
            else:
                self._create_empty()
        except Exception as e:
            logger.warning(f"[FAISS:{self.domain}] Erreur chargement ({e}) — index vide")
            self._create_empty()

    def refresh(self) -> bool:
        """Relit l'index quand un autre processus l'a réécrit (shell, autre worker) : sans cela, ce processus
        réécrivait à sa sauvegarde suivante la copie chargée à son démarrage (constat du 26/10/2026 : dédoublonnage
        fait depuis un shell, défait par la passe incrémentale du worker). Une relecture en échec garde la copie en
        mémoire et le dit."""
        sig = self._signature()
        if sig is None or sig == self._disk_sig:
            return False
        faiss = self._import_faiss()
        if faiss is None:
            return False
        old = self.size
        try:
            self._read(faiss)
        except Exception as e:
            logger.warning(f"[FAISS:{self.domain}] Relecture impossible ({e}) — copie en mémoire gardée")
            return False
        logger.info(f"[FAISS:{self.domain}] Réécrit par un autre processus — relu ({old} → {self.size} vecteurs)")
        return True

    @contextmanager
    def writer(self, wait_s: float = 0):
        """Verrou d'écriture du domaine, partagé entre processus (fichier verrouillé) ; rend False si un autre
        processus écrit encore après wait_s secondes. L'index est relu depuis le disque une fois le verrou pris."""
        fd = None
        acquired = fcntl is None
        if fcntl is not None:
            fd = os.open(str(self.lock_path), os.O_RDONLY | os.O_CREAT, 0o666)
            deadline = time.time() + wait_s
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                    break
                except OSError:
                    if time.time() >= deadline:
                        break
                    time.sleep(1)
        try:
            if acquired:
                self.refresh()
            yield acquired
        finally:
            if fd is not None:
                if acquired:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    def _create_empty(self):
        faiss = self._import_faiss()
        if faiss is None:
            return
        self.index = faiss.IndexFlatIP(EMBEDDING_DIM)
        self.metadata = []

    def _ensure_index(self):
        if self.index is not None:
            return True
        self._faiss_mod = None
        self._create_empty()
        return self.index is not None

    def save(self):
        if self.index is None:
            return
        faiss = self._import_faiss()
        if faiss is None:
            return
        try:
            # fichiers temporaires puis remplacement : un lecteur ne voit jamais un fichier à moitié écrit ;
            # les métadonnées en dernier, leur date sert de signature (refresh)
            tmp_index = self.index_path.with_name(self.index_path.name + '.tmp')
            tmp_meta = self.meta_path.with_name(self.meta_path.name + '.tmp')
            faiss.write_index(self.index, str(tmp_index))
            with open(tmp_meta, 'w', encoding='utf-8') as f:
                json.dump(self.metadata, f, ensure_ascii=False, default=str, indent=None)
            os.replace(tmp_index, self.index_path)
            os.replace(tmp_meta, self.meta_path)
            self._disk_sig = self._signature()
            with open(str(self.index_path.with_suffix('.count')), 'w', encoding='utf-8') as f:
                f.write(str(self.index.ntotal))
            logger.info(f"[FAISS:{self.domain}] Sauvegardé — {self.index.ntotal} vecteurs")
        except Exception as e:
            logger.error(f"[FAISS:{self.domain}] Erreur sauvegarde : {e}")

    def reset(self):
        self._create_empty()
        self.metadata = []
        self.hashes = set()

    def dedupe(self) -> Dict[str, int]:
        """Retire les morceaux identiques d'un index existant, sans revectoriser (vecteurs reconstruits depuis l'index
        plat) ; garde la première occurrence de chaque empreinte."""
        with self.writer(WRITE_WAIT_DEDUPE_S) as ok:
            if not ok:
                logger.warning(f"[FAISS:{self.domain}] Dédoublonnage reporté : index en cours d'écriture ailleurs")
                return {'before': self.size, 'after': self.size, 'error': "index en cours d'écriture ailleurs"}
            return self._dedupe()

    def _dedupe(self) -> Dict[str, int]:
        faiss = self._import_faiss()
        if faiss is None or self.index is None or self.index.ntotal == 0:
            return {'before': self.size, 'after': self.size}
        before = self.index.ntotal
        keep = first_occurrences(self.metadata[:before])
        if len(keep) == before:
            return {'before': before, 'after': before}
        vectors = self.index.reconstruct_n(0, before)[keep]
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(np.ascontiguousarray(vectors, dtype=np.float32))
        self.index = index
        self.metadata = [self.metadata[i] for i in keep]
        self.hashes = {m.get('h') or chunk_key(m.get('source', ''), m.get('text', '')) for m in self.metadata}
        self.save()
        return {'before': before, 'after': len(keep)}

    def add(self, vectors: np.ndarray, metas: List[Dict]) -> int:
        if vectors is None or len(vectors) == 0:
            return 0
        if not self._ensure_index():
            logger.error(f"[FAISS:{self.domain}] Impossible de créer l'index")
            return 0
        self.index.add(vectors)
        self.metadata.extend(metas)
        self.hashes.update(m['h'] for m in metas if m.get('h'))
        return len(vectors)

    def search(self, query_vector: np.ndarray, k: int = 20) -> List[Dict]:
        if self.index is None or self.index.ntotal == 0:
            return []
        k = min(k, self.index.ntotal)
        scores, indices = self.index.search(query_vector.reshape(1, -1).astype(np.float32), k)
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if 0 <= idx < len(self.metadata):
                result = self.metadata[idx].copy()
                result['relevance_score'] = float(score)
                result['domain'] = self.domain
                results.append(result)
        return results

    @property
    def size(self) -> int:
        return self.index.ntotal if self.index else 0

    def get_freshness_hours(self) -> Optional[float]:
        if not self.meta_path.exists():
            return None
        age_sec = time.time() - os.path.getmtime(str(self.meta_path))
        return age_sec / 3600

    def is_available(self) -> bool:
        return self.index is not None


# ══════════════════════════════════════════════════════════════════════════════
# RagIndexer — Orchestrateur (version simplifiée pour l'exemple)
# ══════════════════════════════════════════════════════════════════════════════

class RagIndexer:
    """Orchestre l'indexation de toutes les sources vers FAISS."""

    DOMAINS = ['rss', 'economic', 'conflict', 'social', 'sdr', 'demo', 'archive',
               'security', 'intelligence', 'relations', 'mesures', 'actes', 'documentation']
    # Domaines dont l'historique ne vit que dans l'index (lectures Redis successives) : une reconstruction complète ne
    # les vide pas, elle n'ajoute que les valeurs nouvelles (décision de l'auteur du 26/10/2026 : historique conservé)
    HISTORY_DOMAINS = ('mesures', 'security', 'intelligence')

    def __init__(self, db_manager=None, economic_db_manager=None,
                 sdr_db_path: str = None, archiviste_db_path: str = None,
                 index_dir: str = INDEX_DIR):
        self.db_manager = db_manager
        self.economic_db = economic_db_manager
        self.sdr_db_path = sdr_db_path or os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "instance", "sdr.db"
        )
        self.archiviste_db_path = archiviste_db_path or os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "instance", "archiviste_v4.db"
        )

        self.embedder = RagEmbedder.get_instance()
        self.chunker = TextChunker()
        self.indexes = {domain: FaissIndex(domain, index_dir) for domain in self.DOMAINS}
        self._state = self._load_state()
        self._touched = set()

        import threading
        self._progress_lock = threading.Lock()
        self._progress: Dict[str, Dict] = {}

        # Router optionnel
        self.router = None
        try:
            from rag_router import RagRouter
            self.router = RagRouter()
        except ImportError:
            try:
                from Flask.rag_router import RagRouter
                self.router = RagRouter()
            except ImportError:
                pass

        logger.info(f"[INDEXER] Initialisé — embedder={'prêt' if self.embedder.is_available() else 'indisponible'}")

    # ── API publique ──────────────────────────────────────────────────────────

    def index_all(self, force: bool = False) -> Dict[str, int]:
        results = {}
        for domain in self.DOMAINS:
            try:
                results[domain] = self.index_domain(domain, force=force)
            except Exception as e:
                logger.error(f"[INDEXER] Erreur indexation {domain}: {e}")
                results[domain] = -1
        return results

    def index_domain(self, domain: str, force: bool = False) -> int:
        if domain not in self.DOMAINS:
            logger.warning(f"[INDEXER] Domaine inconnu: {domain}")
            return 0

        idx = self.indexes[domain]
        freshness = idx.get_freshness_hours()
        if not force and freshness is not None and freshness < FRESHNESS_SKIP_H:
            logger.info(f"[INDEXER:{domain}] Index récent ({freshness:.1f}h) — saut")
            return 0

        with idx.writer(WRITE_WAIT_FULL_S) as ok:
            if not ok:
                raise RuntimeError(f"index {domain} en cours d'écriture par un autre processus depuis plus de "
                                   f"{WRITE_WAIT_FULL_S} s")
            return self._index_domain_locked(domain, idx)

    def _index_domain_locked(self, domain: str, idx) -> int:
        logger.info(f"[INDEXER:{domain}] Démarrage indexation complète")
        t0 = time.time()

        if domain not in self.HISTORY_DOMAINS:
            idx.reset()
            gc.collect()
        if domain == 'archive':
            # index vidé : les sections de PDF doivent être relues depuis le début (le curseur gardé faisait perdre
            # tous les PDF déjà indexés à chaque reconstruction complète)
            self._put_state(archive_dc_last_id=0)

        docs = self._extract(domain)
        if not docs:
            logger.warning(f"[INDEXER:{domain}] Aucun document extrait")
            return 0

        logger.info(f"[INDEXER:{domain}] {len(docs)} documents extraits")

        n_added = self._encode_and_add(domain, docs)
        idx.save()
        self._save_state(domain, len(docs), n_added)

        elapsed = time.time() - t0
        rate = n_added / elapsed if elapsed > 0 else 0
        logger.info(f"[INDEXER:{domain}] Terminé — {n_added} chunks en {elapsed:.1f}s ({rate:.0f} chunks/s)")

        return n_added

    def get_progress(self) -> Dict[str, Dict]:
        with self._progress_lock:
            return dict(self._progress)

    def index_domain_incremental(self, domain: str) -> int:
        idx = self.indexes[domain]
        with idx.writer(0) as ok:
            if not ok:
                logger.info(f"[INDEXER:{domain}] Écriture en cours dans un autre processus — domaine laissé au cycle "
                            f"suivant")
                return 0
            self._state.update(self._load_state())     # curseurs écrits par un autre processus
            return self._index_incremental_locked(domain, idx)

    def _index_incremental_locked(self, domain: str, idx) -> int:
        last_id = self._state.get(f'{domain}_last_id', 0)
        logger.info(f"[INDEXER:{domain}] Indexation incrémentale depuis id={last_id}")

        docs = self._extract_incremental(domain, since_id=last_id)
        if not docs:
            return 0

        n_added = self._encode_and_add(domain, docs)
        idx.save()

        max_id = max((d.get('_row_id', 0) for d in docs), default=last_id)
        self._put_state(**{f'{domain}_last_id': max_id})
        self._save_state_file()

        logger.info(f"[INDEXER:{domain}] +{n_added} chunks (incrémental)")
        return n_added

    def search(self, query: str, domains: Optional[List[str]] = None, k: int = 20) -> List[Dict]:
        if not self.embedder.is_available():
            return []

        if domains is None and self.router:
            domains = self.router.classify(query)
            logger.info(f"[ROUTER] '{query[:50]}' → {domains}")

        vec = self.embedder.encode([query])
        if vec is None:
            return []
        query_vec = vec[0]

        target_domains = domains or self.DOMAINS
        all_results = []
        for domain in target_domains:
            if domain in self.indexes:
                self.indexes[domain].refresh()
                results = self.indexes[domain].search(query_vec, k=k)
                all_results.extend(results)

        all_results.sort(key=lambda x: x.get('relevance_score', 0), reverse=True)
        seen = set()
        deduped = []
        for r in all_results:
            key = (r.get('title', '')[:80], r.get('source', ''))
            if key not in seen:
                seen.add(key)
                deduped.append(r)

        results = deduped[:k]
        for r in results:
            if 'content' not in r and 'text' in r:
                r['content'] = r['text']

        return results

    def get_health(self) -> Dict[str, Any]:
        health = {
            'embedder': {
                'available': self.embedder.is_available(),
                'backend': self.embedder._backend,
                'dimension': self.embedder.dimension,
                'status': 'available' if self.embedder.is_available() else 'unavailable'
            },
            'config': {
                'chunk_chars': CHUNK_CHARS,
                'overlap_chars': OVERLAP_CHARS,
                'batch_size': EMBED_BATCH,
                'freshness_skip_h': FRESHNESS_SKIP_H
            },
            'indexes': {},
            'total_vectors': 0
        }
        for domain, idx in self.indexes.items():
            freshness = idx.get_freshness_hours()
            health['indexes'][domain] = {
                'available': idx.is_available(),
                'size': idx.size,
                'freshness_hours': round(freshness, 1) if freshness is not None else None,
                'status': 'ok' if (freshness is not None and freshness < 24) else 'stale'
            }
            health['total_vectors'] += idx.size
        return health

    # ── Extraction par domaine (extraits principaux) ─────────────────────────

    def _extract(self, domain: str) -> List[Dict]:
        extractors = {
            'rss': self._extract_rss,
            'economic': self._extract_economic,
            'conflict': self._extract_conflict,
            'social': self._extract_social,
            'sdr': self._extract_sdr,
            'demo': self._extract_demo,
            'archive': self._extract_archive,
            'security': self._extract_redis_security,
            'intelligence': self._extract_redis_intelligence,
            'relations': self._extract_relations,
            'mesures': self._extract_measures,
            'actes': self._extract_acts,
            'documentation': self._extract_documentation,
        }
        fn = extractors.get(domain)
        if fn:
            return fn(limit=DOMAIN_INITIAL_LIMITS.get(domain, 10_000))
        return []

    def _extract_incremental(self, domain: str, since_id: int) -> List[Dict]:
        lim = 1000
        if domain == 'rss':
            return self._extract_rss(since_id=since_id, limit=lim)
        elif domain == 'social':
            return self._extract_social(since_id=since_id, limit=lim)
        elif domain == 'economic':
            return self._extract_economic(since_id=since_id, limit=lim)
        elif domain == 'conflict':
            return self._extract_conflict(since_id=since_id, limit=lim)
        elif domain == 'relations':
            return self._extract_relations(since_id=since_id, limit=lim)
        elif domain == 'intelligence':
            # Redis ephemere — pas de watermark, rebuild complet a chaque cycle
            return self._extract_redis_intelligence(limit=lim)
        elif domain == 'security':
            # Redis ephemere — pas de watermark, rebuild complet a chaque cycle
            return self._extract_redis_security(limit=lim)
        elif domain == 'archive':
            return self._extract_archive(since_id=since_id, limit=lim)
        elif domain == 'mesures':
            # notes recalculées à chaque passage ; les empreintes n'ajoutent que les valeurs nouvelles (historique)
            return self._extract_measures()
        elif domain == 'actes':
            return self._extract_acts()
        elif domain == 'documentation':
            return self._extract_documentation()
        return []

    def _extract_rss(self, limit: int = 50_000, since_id: int = 0) -> List[Dict]:
        if not self.db_manager:
            return []
        docs = []
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, title, content, link, pub_date, feed_url,
                       sentiment_type, detailed_sentiment
                FROM articles
                WHERE id > ? AND content IS NOT NULL AND LENGTH(content) > 50
                ORDER BY pub_date DESC
                LIMIT ?
            """, (since_id, limit))
            for row in cursor.fetchall():
                row_id, title, content, link, pub_date, feed_url, sentiment, detailed = row
                source = feed_url.split('//')[-1].split('/')[0] if feed_url else 'rss'
                text = f"{title or ''}. {content or ''}"
                docs.append({
                    '_row_id': row_id,
                    'title': title or '',
                    'text': text,
                    'source': source,
                    'url': link or '',
                    'date': pub_date or '',
                    'sentiment': sentiment or '',
                    'theme': detailed or ''
                })
            conn.close()
        except Exception as e:
            logger.error(f"[INDEXER:rss] Erreur extraction: {e}")
        return docs

    def _extract_economic(self, limit: int = 10_000, since_id: int = 0) -> List[Dict]:
        """Extrait les données économiques — version simplifiée.
        Note: stock_data_cache est mis a jour par UPSERT, pas INSERT,
        donc since_id n'avance jamais. On ignore le watermark et on
        re-extrait les donnees actuelles a chaque cycle (table petite).
        """
        docs = []
        if not self.economic_db:
            # échec dit : sans base économique dans ce processus, le domaine ne peut pas être mis à jour (constat du
            # 26/10/2026 : index economic figé depuis 49 jours, sans un mot dans les journaux)
            logger.warning("[INDEXER:economic] base économique absente de ce processus : domaine non mis à jour")
            return docs

        # Stock data cache — ignore since_id (UPSERT pattern)
        try:
            conn = self.economic_db.get_connection()
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, symbol, name, asset_type, current_price,
                       change_percent, country, last_updated
                FROM stock_data_cache
                ORDER BY last_updated DESC LIMIT ?
            """, (limit // 3,))
            for row in cursor.fetchall():
                row_id, symbol, name, asset_type, price, chg, country, upd = row
                chg_str = f"{chg:+.2f}%" if chg is not None else "N/A"
                text = f"Instrument {name} ({symbol}) : {price} — variation {chg_str}. Pays: {country or 'N/A'}."
                docs.append({
                    '_row_id': row_id,
                    'title': f"{name} ({symbol})",
                    'text': text,
                    'source': 'stock_data',
                    'date': upd or '',
                })
            conn.close()
        except Exception as e:
            logger.warning(f"[INDEXER:economic] stock_data_cache: {e}")

        return docs

    def _extract_relations(self, limit: int = 5_000, since_id: int = 0) -> List[Dict]:
        """Événements de relation entre États (table PostgreSQL `relation_events`), un document par événement,
        avec leur charge utile JSON sérialisée dans le texte. Reprise incrémentale par identifiant."""
        try:
            from Flask.modules.relations.model import is_mirror, rag_document
            from Flask.modules.relations.store import PgStore
            # le sens miroir d'une bascule bilatérale (symétrique) n'est pas un fait de plus
            return [rag_document(row) for row in PgStore().fetch_after_id(since_id, limit) if not is_mirror(row)]
        except Exception as e:
            logger.error(f"[INDEXER:relations] Erreur extraction: {e}")
            return []

    def _extract_conflict(self, limit: int = 5_000, since_id: int = 0) -> List[Dict]:
        """Extrait les articles liés aux conflits — version simplifiée."""
        if not self.db_manager:
            return []
        docs = []
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            conflict_keywords = ['%conflit%', '%guerre%', '%attaque%', '%war%', '%conflict%', '%sanction%']
            like_clauses = ' OR '.join(['title LIKE ?' for _ in conflict_keywords])
            cursor.execute(f"""
                SELECT id, title, content, link, pub_date, feed_url
                FROM articles
                WHERE id > ? AND content IS NOT NULL AND ({like_clauses})
                ORDER BY pub_date DESC LIMIT ?
            """, (since_id, *conflict_keywords, limit))
            for row in cursor.fetchall():
                row_id, title, content, link, pub_date, feed_url = row
                source = feed_url.split('//')[-1].split('/')[0] if feed_url else 'conflict'
                text = f"{title or ''}. {content or ''}"
                docs.append({
                    '_row_id': row_id,
                    'title': title or '',
                    'text': text,
                    'source': source,
                    'url': link or '',
                    'date': pub_date or '',
                    'theme': 'conflict'
                })
            conn.close()
        except Exception as e:
            logger.error(f"[INDEXER:conflict] Erreur extraction: {e}")
        return docs

    def _extract_social(self, limit: int = 20_000, since_id: int = 0) -> List[Dict]:
        """Extrait les posts sociaux — version simplifiée."""
        if not self.db_manager:
            return []
        docs = []
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            if since_id > 0:
                cursor.execute("""
                    SELECT id, title, content, link, pub_date, source_type, sentiment_type
                    FROM social_posts
                    WHERE content IS NOT NULL AND LENGTH(content) > 30
                      AND pub_date > NOW() - INTERVAL '7 days'
                    ORDER BY pub_date DESC LIMIT ?
                """, (limit,))
            else:
                cursor.execute("""
                    SELECT id, title, content, link, pub_date, source_type, sentiment_type
                    FROM social_posts
                    WHERE content IS NOT NULL AND LENGTH(content) > 30
                    ORDER BY pub_date DESC LIMIT ?
                """, (limit,))
            row_counter = since_id
            for row in cursor.fetchall():
                post_id, title, content, link, pub_date, src_type, sentiment = row
                row_counter += 1
                text = f"Post {src_type or 'social'} : {title or content or ''}. Sentiment: {sentiment or 'neutral'}."
                docs.append({
                    '_row_id': row_counter,
                    'title': title or (content or '')[:80],
                    'text': text,
                    'source': src_type or 'social',
                    'url': link or '',
                    'date': pub_date or '',
                    'sentiment': sentiment or ''
                })
            conn.close()
        except Exception as e:
            logger.error(f"[INDEXER:social] Erreur extraction: {e}")
        return docs

    def _extract_sdr(self, limit: int = 1_000, since_id: int = 0) -> List[Dict]:
        """Extrait les données SDR — version simplifiée."""
        docs = []
        try:
            if not os.path.exists(self.sdr_db_path):
                return []
            conn = sqlite3.connect(self.sdr_db_path)
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    SELECT name, url, location, country, freq_range
                    FROM websdr_servers LIMIT ?
                """, (limit,))
                for row in cursor.fetchall():
                    name, url, location, country, freq_range = row
                    text = f"Station SDR: {name or 'N/A'}. Localisation: {location or 'N/A'} ({country or 'N/A'})."
                    docs.append({
                        '_row_id': 0,
                        'title': name or 'Station SDR',
                        'text': text,
                        'source': 'sdr_network',
                        'date': datetime.now().isoformat(),
                        'url': url or ''
                    })
            except Exception as e:
                logger.warning(f"[INDEXER:sdr] websdr_servers: {e}")
            conn.close()
        except Exception as e:
            logger.error(f"[INDEXER:sdr] Erreur extraction: {e}")
        return docs

    def _extract_demo(self, limit: int = 5_000, since_id: int = 0) -> List[Dict]:
        """Extrait les données démographiques — version simplifiée."""
        docs = []
        if not self.db_manager:
            return docs
        try:
            conn = self.db_manager.get_connection()
            cursor = conn.cursor()
            if self._table_exists(conn, 'demographic_data'):
                cursor.execute("""
                    SELECT country_code, country_name, indicator_id, value, year, source
                    FROM demographic_data
                    WHERE value IS NOT NULL
                    ORDER BY year DESC LIMIT ?
                """, (limit,))
                for row in cursor.fetchall():
                    cc, cn, ind_id, value, year, source = row
                    text = f"{cn or cc} — {ind_id} : {value} ({year or 'N/A'}). Source: {source or 'World Bank'}."
                    docs.append({
                        '_row_id': 0,
                        'title': f"{cn or cc} — {ind_id}",
                        'text': text,
                        'source': source or 'World Bank',
                        'date': str(year) if year else '',
                        'country': cn or cc,
                    })
            conn.close()
        except Exception as e:
            logger.warning(f"[INDEXER:demo] rss_analyzer.db: {e}")
        return docs

    def _extract_archive(self, limit: int = 2_000, since_id: int = 0) -> List[Dict]:
        """Extrait les données archivées depuis archived_articles + document_content."""
        docs = []
        try:
            if not os.path.exists(self.archiviste_db_path):
                return []
            conn = sqlite3.connect(self.archiviste_db_path)
            cursor = conn.cursor()

            # ── 1. archived_articles (métadonnées articles) ──
            half = limit // 2
            try:
                if since_id > 0:
                    cursor.execute("""
                        SELECT rowid, title, url, date, newspaper, description
                        FROM archived_articles
                        WHERE rowid > ? ORDER BY rowid ASC LIMIT ?
                    """, (since_id, half))
                else:
                    cursor.execute("""
                        SELECT rowid, title, url, date, newspaper, description
                        FROM archived_articles ORDER BY created_at DESC LIMIT ?
                    """, (half,))
                for row in cursor.fetchall():
                    row_id, title, url, date, newspaper, description = row
                    text = f"Article archivé: {title or 'Sans titre'}. Source: {newspaper or 'N/A'}. Date: {date or 'N/A'}."
                    if description:
                        text += f" {description}"
                    docs.append({
                        '_row_id': row_id,
                        'title': title or f"Archive #{row_id}",
                        'text': text,
                        'source': 'archiviste_v4',
                        'url': url or '',
                        'date': date or ''
                    })
            except Exception as e:
                logger.warning(f"[INDEXER:archive] archived_articles: {e}")

            # ── 2. document_content (PDFs, NBER, IMF, recherche résiliente) ──
            # Les rapports IA versés à l'Archiviste (source_file « rapport-ia:… ») sont exclus : un rapport ne doit pas
            # servir de source au rapport suivant (le modèle citerait ses propres conclusions comme des faits).
            try:
                # Offset basé sur le max _row_id déjà indexé pour archived_articles
                # Pour document_content, on utilise un offset séparé via id
                dc_since = self._state.get('archive_dc_last_id', 0)
                provenance = self._table_exists(conn, 'document_provenance')
                cursor.execute(f"""
                    SELECT dc.id, dc.document_id, dc.source_file, dc.section_title, dc.text_content,
                           {'p.source, p.collected_at' if provenance else 'NULL, NULL'}
                    FROM document_content dc
                    {'LEFT JOIN document_provenance p ON p.document_id = dc.document_id' if provenance else ''}
                    WHERE dc.id > ? AND LENGTH(dc.text_content) > 30
                      AND dc.source_file NOT LIKE 'rapport-ia:%'
                    ORDER BY dc.id ASC LIMIT ?
                """, (dc_since, half))
                dc_count = 0
                for row in cursor.fetchall():
                    dc_id, doc_id, source_file, section_title, text_content, prov_source, collected_at = row
                    # Utiliser un _row_id qui ne collisionne pas avec archived_articles
                    docs.append({
                        '_row_id': 1_000_000 + dc_id,
                        'title': section_title or doc_id or f"Doc #{dc_id}",
                        'text': text_content,
                        'source': source_file or 'document_content',
                        'url': '',
                        # provenance déposée (PROVENANCE.json, #132) : date de collecte et organisme ; sinon inconnue
                        'date': collected_at or '',
                        **({'provenance': prov_source} if prov_source else {}),
                    })
                    dc_count += 1
                    # Tracker le dernier id pour incrémental
                    self._put_state(archive_dc_last_id=dc_id)
                if dc_count > 0:
                    self._save_state_file()
                    logger.info(f"[INDEXER:archive] +{dc_count} sections document_content")
            except Exception as e:
                logger.warning(f"[INDEXER:archive] document_content: {e}")

            conn.close()
        except Exception as e:
            logger.error(f"[INDEXER:archive] Erreur extraction: {e}")
        return docs

    # ── Données calculées, actes de l'UE, documentation (rag_notes.py) ─────────────────────────────────────────────

    @staticmethod
    def _redis_json(key: str):
        try:
            from Flask.utils.redis_cache import redis_get
            return redis_get(key)
        except Exception as e:
            logger.warning(f"[INDEXER] clé {key} illisible : {e}")
            return None

    def _extract_measures(self, limit: int = 5_000, **_kw) -> List[Dict]:
        """Notes datées et classées : intrants (prix, flux par bloc), actes et mesures de l'UE, veille, OMEGA."""
        from Flask import rag_notes as rn
        docs = []
        for key, fn in (('economic:agri_inputs:signals', rn.notes_input_prices),
                        ('economic:agri_inputs:bloc_flows', rn.notes_bloc_flows),
                        ('economic:eu_acts:index', rn.notes_eu_acts),
                        ('economic:eu_measures:active', rn.notes_eu_measures),
                        ('economic:trade_measures:watch', rn.notes_trade_watch),
                        ('omega:directions', rn.notes_omega_directions)):
            try:
                docs.extend(fn(self._redis_json(key)))
            except Exception as e:                  # une source illisible ne bloque pas les autres
                logger.warning(f"[INDEXER:mesures] {key} : {e}")
        return docs[:limit]

    def _extract_acts(self, limit: int = 5_000, **_kw) -> List[Dict]:
        """Textes officiels des actes de l'UE déposés sous SOURCES/UE_Actes, un document par article."""
        from Flask import rag_notes as rn
        base = os.environ.get('GEOPOL_BASE_DIR', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        return rn.act_docs_from_store(base)[:limit]

    def _extract_documentation(self, limit: int = 5_000, **_kw) -> List[Dict]:
        """Méthodologie publique, audit des données et dossier O2, par section."""
        from Flask import rag_notes as rn
        return rn.documentation_docs(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))[:limit]

    def _extract_redis_security(self, limit: int = 500, **_kw) -> List[Dict]:
        """Extrait les données de sécurité depuis Redis — version simplifiée."""
        docs = []
        try:
            from Flask.utils.redis_cache import redis_get
        except ImportError:
            return docs

        now = datetime.now().isoformat()

        # Sanctions
        try:
            sanctions = redis_get('sec:sanctions:summary')
            if sanctions and sanctions.get('data'):
                items = sanctions['data']
                if isinstance(items, dict):
                    items = items.get('entries', [])
                for s in (items if isinstance(items, list) else [])[:100]:
                    entity = s.get('entity_name', s.get('name', 'N/A'))
                    country = s.get('country', 'N/A')
                    text = f"Sanction contre {entity} ({country})."
                    docs.append({
                        '_row_id': 0,
                        'title': f"Sanction: {entity}",
                        'text': text,
                        'source': 'sanctions',
                        'date': now,
                    })
        except Exception as e:
            logger.warning(f"[INDEXER:security] sanctions: {e}")

        # Corruption CPI
        try:
            corruption = redis_get('sec:corruption:summary')
            if corruption and corruption.get('data'):
                data = corruption['data']
                items = data if isinstance(data, list) else data.get('countries', [])
                for c in (items or [])[:50]:
                    country = c.get('country', c.get('name', 'N/A'))
                    score = c.get('score', c.get('cpi_score', 'N/A'))
                    text = f"CPI — {country}: score {score}/100."
                    docs.append({
                        '_row_id': 0,
                        'title': f"CPI {country}",
                        'text': text,
                        'source': 'transparency_international',
                        'date': now,
                    })
        except Exception as e:
            logger.warning(f"[INDEXER:security] corruption: {e}")

        # GDACS — Catastrophes naturelles (seismes, inondations, cyclones, feux)
        try:
            gdacs = redis_get('sec:gdacs:overview')
            if gdacs and gdacs.get('recent_events'):
                for ev in gdacs['recent_events'][:50]:
                    title = ev.get('title', 'Evenement GDACS')
                    country = ev.get('country', ev.get('iso3', ''))
                    alert = ev.get('alert_level', '?')
                    severity = ev.get('severity_text', '')
                    pop = ev.get('population_affected')
                    etype = ev.get('event_type_label', ev.get('event_type', ''))
                    date_str = ev.get('date', now)
                    parts = [f"Catastrophe naturelle ({etype}) — {title}."]
                    if country:
                        parts.append(f"Pays: {country}.")
                    if severity:
                        parts.append(f"Severite: {severity}.")
                    if alert:
                        parts.append(f"Alerte: {alert}.")
                    if pop:
                        parts.append(f"Population affectee: {pop:,}.")
                    docs.append({
                        '_row_id': 0,
                        'title': title,
                        'text': ' '.join(parts),
                        'source': 'gdacs',
                        'date': date_str,
                    })
        except Exception as e:
            logger.warning(f"[INDEXER:security] gdacs: {e}")

        # abuse.ch — Menaces cyber (malware, IOCs, URLs malveillantes)
        try:
            abuse = redis_get('sec:abuse_ch:overview')
            if abuse and abuse.get('success'):
                stats = abuse.get('stats', {})
                text = (f"Menaces cyber actives — {stats.get('iocs_last_3_days', 0)} IOCs detectes, "
                        f"{stats.get('malware_families_active', 0)} familles malware, "
                        f"{stats.get('malicious_urls_recent', 0)} URLs malveillantes, "
                        f"{stats.get('apt_groups_detected', 0)} groupes APT actifs.")
                docs.append({
                    '_row_id': 0,
                    'title': 'Bilan menaces cyber (abuse.ch)',
                    'text': text,
                    'source': 'abuse_ch',
                    'date': abuse.get('fetched_at', now),
                })
                # Top malware families
                for mw in (abuse.get('top_malware') or [])[:10]:
                    name = mw.get('malware_printable', mw.get('name', '?'))
                    count = mw.get('count', 0)
                    docs.append({
                        '_row_id': 0,
                        'title': f"Malware: {name}",
                        'text': f"Malware {name} — {count} IOCs actifs detectes par ThreatFox/MalwareBazaar.",
                        'source': 'abuse_ch',
                        'date': abuse.get('fetched_at', now),
                    })
        except Exception as e:
            logger.warning(f"[INDEXER:security] abuse_ch: {e}")

        # ICC/CPI — Cour Penale Internationale
        try:
            icc = redis_get('sec:icc:overview')
            if icc and icc.get('success'):
                stats = icc.get('stats', {})
                text = (f"Cour Penale Internationale — {stats.get('active_situations', 0)} situations actives, "
                        f"{stats.get('total_warrants', 0)} mandats emis, "
                        f"{stats.get('at_large', 0)} fugitifs recherches.")
                docs.append({
                    '_row_id': 0,
                    'title': 'Bilan ICC/CPI',
                    'text': text,
                    'source': 'icc',
                    'date': icc.get('fetched_at', now),
                })
                for fug in (icc.get('fugitives') or [])[:20]:
                    name = fug.get('name', '?')
                    situation = fug.get('situation', '')
                    docs.append({
                        '_row_id': 0,
                        'title': f"Fugitif ICC: {name}",
                        'text': f"Fugitif CPI recherche: {name}. Situation: {situation}.",
                        'source': 'icc',
                        'date': icc.get('fetched_at', now),
                    })
        except Exception as e:
            logger.warning(f"[INDEXER:security] icc: {e}")

        logger.info(f"[INDEXER:security] {len(docs)} documents extraits depuis Redis")
        return docs[:limit]

    def _extract_redis_intelligence(self, limit: int = 350, **_kw) -> List[Dict]:
        """Extrait les données d'intelligence depuis Redis — version simplifiée."""
        docs = []
        try:
            from Flask.utils.redis_cache import redis_get, redis_conn
        except ImportError:
            return docs

        now = datetime.now().isoformat()

        # DS_Agent brief
        try:
            r = redis_conn()
            if r:
                raw = r.get('omega:ds_agent_report')
                if raw:
                    entry = json.loads(raw) if isinstance(raw, str) else raw
                    content = entry.get('content', entry.get('report', ''))
                    if len(content) > 100:
                        docs.append({
                            '_row_id': 0,
                            'title': f"Brief DS_Agent ({now[:10]})",
                            'text': content[:3000],
                            'source': 'ds_agent',
                            'date': entry.get('timestamp', now),
                        })
        except Exception as e:
            logger.warning(f"[INDEXER:intelligence] ds_agent: {e}")

        # Investo insight
        try:
            insight = redis_get('investo:insight:daily')
            if insight:
                content = insight.get('content', insight.get('text', ''))
                if len(content) > 100:
                    docs.append({
                        '_row_id': 0,
                        'title': f"Investo Insight ({now[:10]})",
                        'text': content[:3000],
                        'source': 'investo_daily',
                        'date': insight.get('date', now),
                    })
        except Exception as e:
            logger.warning(f"[INDEXER:intelligence] investo_insight: {e}")

        # Facteur Z
        try:
            fz = redis_get('investo:facteur_z')
            if fz and isinstance(fz, list):
                z_vals = []
                for s in fz[:10]:
                    if isinstance(s, dict):
                        z = s.get('z')
                        if z is not None:
                            z_vals.append(float(z))
                if z_vals:
                    avg_z = sum(abs(v) for v in z_vals) / len(z_vals)
                    text = f"Facteur Z: moyenne |z|={avg_z:.2f} sur {len(z_vals)} secteurs."
                    docs.append({
                        '_row_id': 0,
                        'title': f"Facteur Z ({now[:10]})",
                        'text': text,
                        'source': 'facteur_z',
                        'date': now,
                    })
        except Exception as e:
            logger.warning(f"[INDEXER:intelligence] facteur_z: {e}")

        # Signaux OMEGA energie (ODRE)
        try:
            gas_sig = redis_get('omega:signal:gas_storage_france')
            if gas_sig and isinstance(gas_sig, dict):
                fill = gas_sig.get('fill_rate_pct', 0)
                trend = gas_sig.get('trend', 'stable')
                sev = gas_sig.get('severity', 'normal')
                total = gas_sig.get('total_gwh', 0)
                text = (f"Stockage gaz France: {fill}% de remplissage ({total:.0f} GWh), "
                        f"tendance {trend}, severite {sev}. "
                        f"Operateurs: {', '.join(gas_sig.get('operators', []))}.")
                docs.append({
                    '_row_id': 0,
                    'title': f"Stockage gaz France ({now[:10]})",
                    'text': text,
                    'source': 'odre_gas_storage',
                    'date': gas_sig.get('timestamp', now),
                })
        except Exception as e:
            logger.warning(f"[INDEXER:intelligence] gas_storage: {e}")

        try:
            co2_sig = redis_get('omega:signal:energy_france_co2')
            if co2_sig and isinstance(co2_sig, dict):
                co2 = co2_sig.get('latest_co2', 0)
                delta = co2_sig.get('delta_pct', 0)
                text = (f"Intensite carbone France: {co2:.0f} gCO2/kWh, "
                        f"variation {delta:+.1f}% vs jour precedent. Source ODRE eco2mix.")
                docs.append({
                    '_row_id': 0,
                    'title': f"Intensite carbone France ({now[:10]})",
                    'text': text,
                    'source': 'odre_carbon',
                    'date': co2_sig.get('timestamp', now),
                })
        except Exception as e:
            logger.warning(f"[INDEXER:intelligence] co2_signal: {e}")

        # Signaux OMEGA environnementaux (Open-WX-API) — alertes
        env_signals = {
            'water_stress': {
                'title': 'Stress hydrique',
                'fmt': lambda s: (
                    f"Stress hydrique: {s.get('total_critical', 0)} stations critiques "
                    f"({s.get('low_flow_count', 0)} debit faible, "
                    f"{s.get('high_level_count', 0)} niveau eleve). "
                    f"Severite: {s.get('severity', 'unknown')}. "
                    f"Stations: {', '.join(s.get('sample_stations', [])[:3])}."
                ),
            },
            'air_quality': {
                'title': 'Qualite air',
                'fmt': lambda s: (
                    f"Alerte qualite air: {s.get('alerts_count', 0)} alertes, "
                    f"severite max {s.get('severity', 'unknown')}, "
                    f"polluant dominant {s.get('dominant_pollutant', 'N/A')}. "
                    f"Zones: {', '.join(s.get('zones_affected', [])[:5])}."
                ),
            },
            'ocean_state': {
                'title': 'Etat de mer',
                'fmt': lambda s: (
                    f"Conditions oceaniques: {s.get('extremes_count', 0)} extremes, "
                    f"vagues max {s.get('max_wave_m', 'N/A')}m, "
                    f"vent max {s.get('max_wind_ms', 'N/A')}m/s, "
                    f"SST moy {s.get('avg_sst_c', 'N/A')}C."
                ),
            },
            'snowpack_anomaly': {
                'title': 'Anomalie manteau neigeux',
                'fmt': lambda s: (
                    f"Anomalie neige: SWE moyen {s.get('avg_swe_inches', 0)} inches "
                    f"(max {s.get('max_swe_inches', 0)}), "
                    f"{s.get('stations_count', 0)} stations. "
                    f"{s.get('detail', '')}."
                ),
            },
        }
        for sig_key, meta in env_signals.items():
            try:
                sig = redis_get(f'omega:signal:{sig_key}')
                if sig and isinstance(sig, dict):
                    text = meta['fmt'](sig)
                    docs.append({
                        '_row_id': 0,
                        'title': f"{meta['title']} ({now[:10]})",
                        'text': text,
                        'source': f'open_wx_{sig_key}',
                        'date': sig.get('timestamp', now),
                    })
            except Exception as e:
                logger.warning(f"[INDEXER:intelligence] {sig_key}: {e}")

        # Resumes environnementaux (situation normale — toujours indexes)
        env_summaries = {
            'env:water:summary': {
                'title': 'Hydrologie',
                'fmt': lambda d: (
                    f"Situation hydrologique: {d.get('stations_count', 0)} stations, "
                    f"{d.get('readings_count', 0)} mesures. "
                    f"Debit moyen {d.get('stats', {}).get('avg_flow_cfs', 'N/A')} cfs, "
                    f"min {d.get('stats', {}).get('min_flow_cfs', 'N/A')}, "
                    f"max {d.get('stats', {}).get('max_flow_cfs', 'N/A')} cfs. "
                    f"{len(d.get('critical', []))} stations en alerte. "
                    f"Sources: USGS NWIS, NOAA CO-OPS."
                ),
            },
            'env:airquality:summary': {
                'title': 'Qualite de l\'air',
                'fmt': lambda d: (
                    f"Qualite de l'air: {d.get('stations_count', 0)} stations, "
                    f"{d.get('readings_count', 0)} mesures. "
                    f"Zones: {', '.join(f'{z}={v}' for z, v in list(d.get('by_zone', {}).items())[:5])}. "
                    f"{len(d.get('alerts', []))} alertes actives. "
                    f"Sources: EPA AirNow, OpenAQ."
                ),
            },
            'env:ocean:summary': {
                'title': 'Etat de mer',
                'fmt': lambda d: (
                    f"Conditions oceaniques: {d.get('buoys_count', 0)} bouees NDBC. "
                    f"SST moyenne {d.get('stats', {}).get('avg_sst_c', 'N/A')}C, "
                    f"vagues max {d.get('stats', {}).get('max_wave_height_m', 'N/A')}m, "
                    f"vent max {d.get('stats', {}).get('max_wind_ms', 'N/A')} m/s. "
                    f"{len(d.get('extremes', []))} conditions extremes."
                ),
            },
            'env:snow:summary': {
                'title': 'Manteau neigeux',
                'fmt': lambda d: (
                    f"Manteau neigeux SNOTEL: {d.get('stations_count', 0)} stations. "
                    f"SWE moyen {d.get('stats', {}).get('avg_swe_inches', 'N/A')} inches, "
                    f"max {d.get('stats', {}).get('max_swe_inches', 'N/A')} inches. "
                    f"{len(d.get('anomalies', []))} anomalies detectees."
                ),
            },
        }
        for redis_key, meta in env_summaries.items():
            try:
                data = redis_get(redis_key)
                if data and isinstance(data, dict) and data.get('readings_count', data.get('buoys_count', 0)):
                    text = meta['fmt'](data)
                    docs.append({
                        '_row_id': 0,
                        'title': f"{meta['title']} ({now[:10]})",
                        'text': text,
                        'source': f'open_wx_{redis_key.split(":")[-1]}',
                        'date': data.get('timestamp', now),
                    })
            except Exception as e:
                logger.warning(f"[INDEXER:intelligence] {redis_key}: {e}")

        logger.info(f"[INDEXER:intelligence] {len(docs)} documents extraits depuis Redis")
        return docs[:limit]

    # ── Encodage + insertion FAISS ───────────────────────────────────────────

    def _encode_and_add(self, domain: str, docs: List[Dict]) -> int:
        idx = self.indexes[domain]
        BATCH = 64
        SAVE_EVERY = 20
        META_TEXT_LIMIT = CHUNK_META_LIMIT
        seen = set(idx.hashes)
        skipped = 0

        chunk_texts: List[str] = []
        chunk_metas: List[Dict] = []
        n_total = 0
        batch_count = 0
        t_start = time.time()

        def _log_memory():
            try:
                import psutil
                proc = psutil.Process(os.getpid())
                rss_mb = proc.memory_info().rss / (1024 * 1024)
                return f"RAM={rss_mb:.0f}MB"
            except ImportError:
                return ""

        def flush_batch():
            nonlocal n_total, batch_count
            if not chunk_texts:
                return
            batch_count += 1
            batch_size = len(chunk_texts)
            t0 = time.time()
            vecs = self.embedder.encode(chunk_texts)
            elapsed = time.time() - t0

            if vecs is not None:
                n_total += idx.add(vecs, chunk_metas)
                with self._progress_lock:
                    if domain in self._progress:
                        self._progress[domain]['chunks_done'] = n_total
                mem_info = _log_memory()
                logger.info(
                    f"[INDEXER:{domain}] Batch #{batch_count}: +{batch_size} chunks "
                    f"({n_total} total) en {elapsed:.1f}s {mem_info}"
                )
            else:
                logger.warning(f"[INDEXER:{domain}] Batch #{batch_count}: encode retourné None")

            chunk_texts.clear()
            chunk_metas.clear()
            del vecs
            gc.collect()

            if batch_count % SAVE_EVERY == 0:
                try:
                    idx.save()
                    logger.info(f"[INDEXER:{domain}] Sauvegarde intermédiaire — {idx.size} vecteurs")
                except Exception as e:
                    logger.warning(f"[INDEXER:{domain}] Erreur sauvegarde intermédiaire: {e}")

        for doc in docs:
            raw_text = doc.get('text', '')
            chunks = self.chunker.chunk(raw_text)
            for i, chunk in enumerate(chunks):
                h = chunk_key(doc.get('source', domain), chunk)
                if h in seen:                      # déjà indexé (ou deux fois dans ce lot) : pas de doublon
                    skipped += 1
                    continue
                seen.add(h)
                chunk_texts.append(chunk)
                meta = {
                    'h': h,
                    'title': doc.get('title', ''),
                    'text': chunk[:META_TEXT_LIMIT],
                    'source': doc.get('source', domain),
                    'url': doc.get('url', ''),
                    'date': doc.get('date', ''),
                    'chunk_index': i,
                    'total_chunks': len(chunks),
                }
                for k in ('sentiment', 'theme', 'category', 'region', 'country', 'data_class', 'provenance'):
                    if k in doc:
                        meta[k] = doc[k]
                chunk_metas.append(meta)

                if len(chunk_texts) >= BATCH:
                    flush_batch()

        flush_batch()
        if skipped:
            logger.info(f"[INDEXER:{domain}] {skipped} morceaux déjà indexés ignorés")
        return n_total

    # ── État ──────────────────────────────────────────────────────────────────

    def _load_state(self) -> Dict:
        try:
            if os.path.exists(STATE_FILE):
                with open(STATE_FILE, 'r') as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def _put_state(self, **values):
        self._state.update(values)
        self._touched.update(values)

    def _save_state(self, domain: str, n_docs: int, n_chunks: int):
        self._put_state(**{f'{domain}_last_indexed': datetime.now().isoformat(), f'{domain}_docs': n_docs,
                           f'{domain}_chunks': n_chunks})
        self._save_state_file()

    def _save_state_file(self):
        """Écrit les seules valeurs changées par ce processus par-dessus l'état du disque : un autre processus (shell,
        autre worker) ne voit plus ses curseurs écrasés par une copie ancienne."""
        try:
            os.makedirs(os.path.dirname(STATE_FILE) or '.', exist_ok=True)
            merged = self._load_state()
            merged.update({k: self._state[k] for k in self._touched if k in self._state})
            tmp = STATE_FILE + '.tmp'
            with open(tmp, 'w') as f:
                json.dump(merged, f, indent=2, default=str)
            os.replace(tmp, STATE_FILE)
            self._state, self._touched = merged, set()
        except Exception as e:
            logger.warning(f"[INDEXER] Erreur sauvegarde état: {e}")

    @staticmethod
    def _table_exists(conn, table_name: str) -> bool:
        is_pg = hasattr(conn, '_conn')
        if is_pg:
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_name = ? LIMIT 1", (table_name,)
                )
                return cur.fetchone() is not None
            except Exception:
                return False
        else:
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                    (table_name,)
                )
                return cur.fetchone() is not None
            except Exception:
                return False


# ── Factory ───────────────────────────────────────────────────────────────────

def create_rag_indexer(ctx) -> RagIndexer:
    sdr_db = os.path.join(os.path.dirname(os.path.dirname(__file__)), "instance", "sdr.db")
    archiviste_db = os.path.join(os.path.dirname(os.path.dirname(__file__)), "instance", "archiviste_v4.db")

    indexer = RagIndexer(
        db_manager=getattr(ctx, 'db_manager', None),
        economic_db_manager=getattr(ctx, 'economic_db_manager', None),
        sdr_db_path=sdr_db,
        archiviste_db_path=archiviste_db
    )

    is_celery_worker = os.environ.get('CELERY_WORKER', '') or 'celery' in os.environ.get('_', '')
    if not is_celery_worker:
        logger.info("[INDEXER] Vérification du micro-service BGE-M3...")
        if indexer.embedder.is_available(force_load=True):
            logger.info(f"[INDEXER] BGE-M3 disponible (backend: {indexer.embedder._backend})")
        else:
            logger.warning("[INDEXER] BGE-M3 INDISPONIBLE — RAG désactivé")

    return indexer