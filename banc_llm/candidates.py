"""Modèles candidats : fichiers GGUF publiés sur Hugging Face."""

# Ordre de passage, du plus léger au plus lourd. « actuel » prend le fichier du
# llama-server de production quand il est détecté ; à défaut, celui relevé dans
# les décisions du Trade-Bot (model_used).
CANDIDATES = [
    {'key': 'actuel', 'label': 'Modèle actuel (production)', 'default': True,
     'repo': 'Qwen/Qwen2.5-1.5B-Instruct-GGUF', 'file': 'qwen2.5-1.5b-instruct-q8_0.gguf'},
    {'key': 'nexus', 'label': 'NEXUS-Finance 1,5B', 'default': False,
     'repo': 'King3Djbl/nexus-finance-GGUF', 'file': 'nexus-finance-q4_k_m.gguf'},
    {'key': 'ministral3b', 'label': 'Ministral 3 3B Instruct', 'default': True,
     'repo': 'mistralai/Ministral-3-3B-Instruct-2512-GGUF',
     'file': 'Ministral-3-3B-Instruct-2512-Q4_K_M.gguf'},
    {'key': 'phinance', 'label': 'Phinance (Phi-3.5-mini affiné finance)', 'default': True,
     'repo': 'mradermacher/Phinance-Phi-3.5-mini-instruct-finance-v0.3-GGUF',
     'file': 'Phinance-Phi-3.5-mini-instruct-finance-v0.3.Q4_K_M.gguf'},
    {'key': 'phi35', 'label': "Phi-3.5-mini Instruct d'origine", 'default': True,
     'repo': 'bartowski/Phi-3.5-mini-instruct-GGUF', 'file': 'Phi-3.5-mini-instruct-Q4_K_M.gguf'},
    {'key': 'qwen35_4b', 'label': 'Qwen3.5 4B', 'default': True,
     'repo': 'unsloth/Qwen3.5-4B-GGUF', 'file': 'Qwen3.5-4B-Q4_K_M.gguf'},
    {'key': 'ministral8b', 'label': 'Ministral 3 8B Instruct', 'default': False,
     'repo': 'mistralai/Ministral-3-8B-Instruct-2512-GGUF',
     'file': 'Ministral-3-8B-Instruct-2512-Q4_K_M.gguf'},
]

BY_KEY = {c['key']: c for c in CANDIDATES}


def select(extra=(), only=()):
    """Candidats retenus : ceux par défaut plus `extra`, ou exactement `only`."""
    unknown = [k for k in list(extra) + list(only) if k not in BY_KEY]
    if unknown:
        raise ValueError('Candidat inconnu : %s (connus : %s)'
                         % (', '.join(unknown), ', '.join(BY_KEY)))
    if only:
        return [c for c in CANDIDATES if c['key'] in only]
    return [c for c in CANDIDATES if c['default'] or c['key'] in extra]
