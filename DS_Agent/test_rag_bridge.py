#!/usr/bin/env python3
"""
Test du RAG bridge pour vérifier la connectivité avec Flask.
"""
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

try:
    from rag_bridge import search_rag_domains, search_rag
    print("[OK] Import rag_bridge réussi")
except ImportError as e:
    print(f"[ERREUR] Import échoué: {e}")
    sys.exit(1)

# Test 1: RAG simple
print("\n=== Test 1: search_rag (single domain) ===")
result1 = search_rag("Ukraine", domain="rss", top_k=3)
print(f"Disponible: {result1['available']}")
print(f"Nombre de chunks: {len(result1['chunks'])}")
if result1['chunks']:
    print(f"Premier chunk: {result1['chunks'][0].get('content', '')[:100]}...")

# Test 2: RAG multi-domaines
print("\n=== Test 2: search_rag_domains (multi-domain) ===")
result2 = search_rag_domains("Ukraine Lithium Taiwan", domains=["rss", "economic", "conflict", "social"], top_k_each=3)
print(f"Disponible: {result2['available']}")
print(f"Nombre total de chunks: {len(result2['chunks'])}")
print(f"Contexte texte longueur: {len(result2['context_text'])}")
if result2['chunks']:
    print(f"Exemple de domaines trouvés: {list(set(chunk.get('domain', '?') for chunk in result2['chunks']))}")

# Test 3: Requête vide
print("\n=== Test 3: Requête vide ===")
result3 = search_rag_domains("", domains=["rss"])
print(f"Disponible: {result3['available']}")

print("\n=== Résumé ===")
if result1['available'] and result2['available']:
    print("[SUCCÈS] RAG bridge fonctionnel")
else:
    print("[ATTENTION] RAG bridge partiellement fonctionnel")
    if not result1['available']:
        print("  - search_rag() échoué")
    if not result2['available']:
        print("  - search_rag_domains() échoué")