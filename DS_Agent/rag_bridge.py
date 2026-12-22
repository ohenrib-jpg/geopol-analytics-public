"""
rag_bridge.py — DS_Agent / EMMA Intelligence Platform

Lecture des index RAG FAISS2 via l'API Flask.
Retourne les chunks pertinents pour enrichir le contexte DeepSeek.

Usage:
    from rag_bridge import search_rag
    result = search_rag("Ukraine sanctions update", domain="rss", top_k=5)
    # result = {'available': bool, 'chunks': [...], 'context_text': str}
"""

import urllib.request
import urllib.parse
import json
import logging

from internal_auth import internal_headers

logger = logging.getLogger(__name__)

FLASK_BASE = 'http://localhost:5000'  # RAG intégré à Flask (pas sur port 5001)
TIMEOUT    = 2.5   # secondes — ne jamais bloquer l'agent
_UA        = 'EMMA-DS-Agent/1.0'


def search_rag(query: str, domain: str = None, top_k: int = 5) -> dict:
    """
    Interroge les index FAISS2 d'EMMA pour un topic.

    Args:
        query:  texte de recherche
        domain: 'rss' | 'social' | 'economic' | 'conflict' | None (tous)
        top_k:  nombre de chunks à récupérer

    Returns:
        {
          'available':    bool,       # False si Flask down ou erreur
          'chunks':       list[dict], # chunks bruts de l'API
          'context_text': str,        # texte formaté prêt à injecter dans le prompt
        }
    """
    # Construction du payload JSON (endpoint attend POST)
    payload_data = {'query': query, 'max_results': top_k}
    if domain:
        payload_data['domains'] = [domain]  # endpoint attend une liste
    payload = json.dumps(payload_data).encode('utf-8')

    url = f"{FLASK_BASE}/api/rag/search"

    try:
        req = urllib.request.Request(
            url,
            data=payload,
            headers={'User-Agent': _UA, 'Content-Type': 'application/json', **internal_headers()},
            method='POST'
        )
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))

        # L'API Flask retourne 'documents' (pas 'results' ou 'chunks')
        documents = data.get('documents', [])
        if not isinstance(documents, list):
            documents = []

        # Formate pour injection dans le prompt DeepSeek
        lines = []
        for i, doc in enumerate(documents[:top_k], 1):
            dom  = doc.get('domain', doc.get('source', '?'))
            text = doc.get('content', doc.get('text', doc.get('chunk', '')))[:450]
            score = doc.get('score', doc.get('similarity', None))
            score_str = f" [{score:.2f}]" if isinstance(score, (int, float)) else ''
            lines.append(f"[{i}][{dom}]{score_str} {text.strip()}")

        context_text = '\n\n'.join(lines)
        logger.info('[RAG] %d documents récupérés pour: "%s"', len(documents), query[:60])

        return {'available': True, 'chunks': documents, 'context_text': context_text}

    except urllib.error.URLError as e:
        logger.debug('[RAG] Flask non disponible (%s)', e.reason if hasattr(e, 'reason') else e)
        return {'available': False, 'chunks': [], 'context_text': ''}
    except Exception as e:
        logger.debug('[RAG] erreur: %s', e)
        return {'available': False, 'chunks': [], 'context_text': ''}


def search_rag_domains(query: str, domains: list = None, top_k_each: int = 3) -> dict:
    """
    Interroge plusieurs domaines et fusionne les résultats.
    domains: list de domaines à interroger (défaut: rss, economic, conflict)
    """
    domains = domains or ['rss', 'economic', 'conflict']
    all_chunks = []
    all_lines  = []

    for dom in domains:
        result = search_rag(query, domain=dom, top_k=top_k_each)
        if result['available']:
            all_chunks.extend(result['chunks'])
            if result['context_text']:
                all_lines.append(f"--- {dom.upper()} ---\n{result['context_text']}")

    return {
        'available':    bool(all_chunks),
        'chunks':       all_chunks,
        'context_text': '\n\n'.join(all_lines),
    }
